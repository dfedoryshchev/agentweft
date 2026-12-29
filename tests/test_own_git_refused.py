"""a place whose config agentweft's own git refuses (`owngit.Refused`) is
refused once, before any step, and every caller that meets the refusal
later names it instead of a missing git or a traceback."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.evals import harness
from agentweft.guardrails import fence, owngit
from agentweft.providers import fake_provider
from agentweft.providers.base import Reply
from agentweft.runner import commits, engine, prompts, resume


def git(where, *args):
    r = subprocess.run(["git", "-C", str(where), "-c", "user.name=t",
                        "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
                       + list(args), capture_output=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return r.stdout


def refusing(place):
    """a repo whose config names a hook no `-c` can switch off."""
    place.mkdir(parents=True)
    git(place, "init", "-q")
    (place / "app.py").write_text("x = 1\n", encoding="utf-8")
    git(place, "add", "app.py")
    git(place, "commit", "-q", "-m", "start")
    git(place, "config", "hook.a=b.event", "post-commit")
    git(place, "config", "hook.a=b.command", "true")
    with pytest.raises(owngit.Refused):
        owngit.argv("-C", str(place), "status")
    return place


def a_flow(tmp_path, monkeypatch, calls):
    flow = tmp_path / "flows" / "placed"
    flow.mkdir(parents=True)
    for step in ["worker.md", "reviewer.md"]:
        (flow / step).write_text("# step\n\ndo the thing.\n", encoding="utf-8")
    (flow / "instructions.md").write_text("two steps.\n", encoding="utf-8")
    (flow / "flow.yaml").write_text(
        "name: placed\n"
        "steps:\n"
        "  - role: worker\n"
        "    prompt: worker.md\n"
        "  - role: reviewer\n"
        "    prompt: reviewer.md\n"
        "timeout: 120\n"
        "provider:\n"
        "  provider: fake\n"
        '  reply: "VERDICT: ok\\n"\n',
        encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")

    def ask(self, prompt, timeout=None):
        calls.append(prompt)
        (Path(self.where) / "made.txt").write_text("made\n", encoding="utf-8")
        return Reply("VERDICT: ok\n")

    monkeypatch.setattr(fake_provider.FakeProvider, "ask", ask)


def go(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["run.py", "placed", "--force"]
                        + list(args))
    return engine.main()


def test_a_place_whose_hooks_cannot_be_switched_off_is_refused_before_a_step(
        tmp_path, monkeypatch, capsys):
    place = refusing(tmp_path / "project")
    calls = []
    a_flow(tmp_path, monkeypatch, calls)
    assert go(monkeypatch, "--workdir", "project") == 1
    out = capsys.readouterr().out
    assert "hook.a=b" in out
    assert "not in a git work tree" not in out
    assert calls == []
    assert not (place / "made.txt").exists()


def test_a_place_with_a_fence_is_refused_cleanly_not_with_a_traceback(
        tmp_path, monkeypatch, capsys):
    place = refusing(tmp_path / "project")
    (place / "orchestrate").mkdir()
    (place / "orchestrate" / "project.yml").write_text(
        "project:\n  name: here\nfence: {}\n", encoding="utf-8")
    calls = []
    a_flow(tmp_path, monkeypatch, calls)
    assert go(monkeypatch, "--workdir", "project") == 1
    assert "hook.a=b" in capsys.readouterr().out
    assert calls == []


def test_a_place_with_no_git_is_not_refused_by_the_start_check(
        tmp_path, monkeypatch):
    (tmp_path / "plain").mkdir()
    monkeypatch.setattr(owngit, "argv", lambda *a: (_ for _ in ()).throw(
        FileNotFoundError("git")))
    owngit.check(tmp_path / "plain")


@pytest.mark.parametrize("repo", [True, False])
def test_a_run_in_a_repo_with_no_git_on_path_says_so_in_one_line(
        tmp_path, monkeypatch, capfd, repo):
    place = tmp_path / "project"
    place.mkdir()
    if repo:
        git(place, "init", "-q")
    calls = []
    a_flow(tmp_path, monkeypatch, calls)
    empty = tmp_path / "bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", os.pathsep.join([str(empty), "."]))
    assert go(monkeypatch, "--workdir", "project") == 0
    said = [l for l in capfd.readouterr().err.splitlines()
            if "git is not on PATH" in l]
    assert len(said) == (1 if repo else 0)
    assert len(calls) == 2


def test_the_start_check_passes_a_place_it_can_switch_every_hook_off_in(
        tmp_path):
    place = tmp_path / "fine"
    place.mkdir()
    git(place, "init", "-q")
    git(place, "config", "hook.x.event", "post-commit")
    git(place, "config", "hook.x.command", "true")
    owngit.check(place)


def test_the_fence_names_the_refusal(tmp_path):
    place = refusing(tmp_path / "project")
    with pytest.raises(ValueError, match="hook.a=b") as e:
        fence._git(place, "status")
    assert "not on PATH" not in str(e.value)


def test_the_fence_says_git_is_missing_only_when_it_is(tmp_path, monkeypatch):
    def missing(*a, **k):
        raise FileNotFoundError("git")
    monkeypatch.setattr(subprocess, "run", missing)
    with pytest.raises(ValueError, match="not on PATH"):
        fence._git(tmp_path, "status")


def test_the_evals_harness_names_the_refusal(tmp_path):
    place = refusing(tmp_path / "case")
    why = harness.committed(place)
    assert "hook.a=b" in why
    assert "not on PATH" not in why


def test_the_commits_git_names_the_refusal_not_a_missing_git(tmp_path):
    place = refusing(tmp_path / "project")
    code, out, err = commits._git(place, "status")
    assert code != 0 and out == ""
    assert "hook.a=b" in err
    assert "not on PATH" not in err


def test_the_commits_git_says_what_kept_git_from_starting(tmp_path,
                                                          monkeypatch):
    def denied(*a, **k):
        raise PermissionError("access is denied")
    monkeypatch.setattr(subprocess, "run", denied)
    code, _, err = commits._git(tmp_path, "status")
    assert code == 127
    assert "access is denied" in err and "not on PATH" not in err
