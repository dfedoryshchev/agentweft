"""the retro's call has its edit tools refused at the call wherever its fence
could not put the write back: a link on the way, a target that is no plain
file, a path git ignores, a file too big to keep a copy of, a path the fence
could not hold. the same check runs for the stub's writes, so a case that
scripts the retro sees what the cli would refuse."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft.evals import harness
from agentweft.providers import cli_provider, fake_provider
from agentweft.guardrails import shellwrite

from test_grant import claude
from test_outside_writes import edit, hook_of
from test_trace import answer

NL = chr(10)
CAFE = "caf" + chr(0xE9)
WINDOWS = sys.platform == "win32"
WRITES = ["read", "grep", "write", "edit"]

# the lines a platform cannot run, by name; a skip outside these fails
POSIX_ONLY = {"a write through a folder link", "a target that is a link",
              "a target that is a pipe", "a dangling link as the target"}
WINDOWS_ONLY = {"a write through a junction", "a stream name",
                "git bash's drive form", "a different case"}
SKIPPED = POSIX_ONLY if WINDOWS else WINDOWS_ONLY


def line(name):
    if name in SKIPPED:
        pytest.skip(name + ": not on this platform")


def git(where, *args):
    return subprocess.run(["git", "-C", str(where)] + list(args),
                          capture_output=True, text=True, check=True).stdout


def a_repo(tmp_path):
    place = tmp_path / "repo"
    place.mkdir()
    git(place, "init", "-q", "-b", "main")
    (place / ".gitignore").write_text(
        ".env" + NL + "*.log" + NL + "!keep.log" + NL + "node_modules/" + NL,
        encoding="utf-8")
    (place / "README.md").write_text("# r" + NL, encoding="utf-8")
    (place / "pkg").mkdir()
    (place / "pkg" / "a.py").write_text("x = 1" + NL, encoding="utf-8")
    (place / ".env").write_text("TOKEN=1" + NL, encoding="utf-8")
    run = tmp_path / "runs" / "r-1"
    run.mkdir(parents=True)
    return place, run / shellwrite.FILE


def argv(place, denials, keep=(), whole=(), retro=True):
    out = [str(denials), shellwrite.PLACE, str(place),
           shellwrite.KEEP, (place / "decisions.md").as_posix(),
           shellwrite.KEEP, (place / "facts").as_posix() + "/",
           shellwrite.KEEP_ALL, (place / ".git").as_posix()]
    for k in keep:
        out += [shellwrite.KEEP, Path(k).as_posix()]
    for w in whole:
        out += [shellwrite.KEEP_ALL, Path(w).as_posix()]
    return out + ([shellwrite.RETRO] if retro else [])


def denied(denials):
    if not denials.exists():
        return []
    return [json.loads(l) for l in denials.read_text("utf-8").splitlines()]


def refused(place, denials, path, kind, **kw):
    code, said = shellwrite.decide(argv(place, denials, **kw),
                                   edit(str(path), cwd=place))
    assert code == 2, (path, said)
    [got] = denied(denials)
    assert got.get("retro") == kind, got
    return said


def passes(place, denials, path, tool="Write", **kw):
    assert shellwrite.decide(argv(place, denials, **kw),
                             edit(str(path), tool, cwd=place)) == (0, "")


# what the hook refuses for the retro's call


def test_a_doc_in_the_place_still_passes(tmp_path):
    place, denials = a_repo(tmp_path)
    passes(place, denials, place / "README.md")
    passes(place, denials, place / "docs" / (CAFE + ".md"))
    passes(place, denials, place / "pkg" / "a.py", "Edit")
    assert denied(denials) == []


def test_a_write_through_a_folder_link_is_refused(tmp_path):
    line("a write through a folder link")
    place, denials = a_repo(tmp_path)
    away = tmp_path / "away"
    away.mkdir()
    os.symlink(str(away), str(place / "linked"), target_is_directory=True)
    said = refused(place, denials, place / "linked" / "x.md", "link")
    assert "linked" in said and "link" in said
    assert not (away / "x.md").exists()


def test_a_write_through_a_junction_is_refused(tmp_path):
    line("a write through a junction")
    import _winapi

    place, denials = a_repo(tmp_path)
    away = tmp_path / "away"
    away.mkdir()
    _winapi.CreateJunction(str(away), str(place / "joined"))
    refused(place, denials, place / "joined" / "x.md", "link")


def test_a_link_then_a_climb_back_is_still_through_a_link(tmp_path):
    line("a write through a folder link")
    place, denials = a_repo(tmp_path)
    os.symlink(str(place / "pkg"), str(place / "again"),
               target_is_directory=True)
    refused(place, denials, str(place / "again" / ".." / "README.md"),
            "link")


def test_a_target_that_is_a_folder_is_refused(tmp_path):
    place, denials = a_repo(tmp_path)
    said = refused(place, denials, place / "pkg", "not a file")
    assert "plain file" in said


def test_a_target_that_is_a_link_is_refused(tmp_path):
    line("a target that is a link")
    place, denials = a_repo(tmp_path)
    os.symlink(str(place / "README.md"), str(place / "alias.md"))
    refused(place, denials, place / "alias.md", "not a file")


def test_a_dangling_link_as_the_target_is_refused(tmp_path):
    line("a dangling link as the target")
    place, denials = a_repo(tmp_path)
    os.symlink(str(tmp_path / "nowhere.md"), str(place / "dangling.md"))
    refused(place, denials, place / "dangling.md", "not a file")
    assert not (tmp_path / "nowhere.md").exists()


def test_a_target_that_is_a_pipe_is_refused(tmp_path):
    line("a target that is a pipe")
    place, denials = a_repo(tmp_path)
    os.mkfifo(str(place / "fifo"))
    refused(place, denials, place / "fifo", "not a file")


@pytest.mark.parametrize("rel", [".env", "new.log", "node_modules/x/y.js",
                                 "pkg/deep.log"])
def test_a_path_git_ignores_is_refused(tmp_path, rel):
    place, denials = a_repo(tmp_path)
    said = refused(place, denials, place / rel, "ignored")
    assert "ignores" in said


def test_a_path_a_negated_pattern_takes_back_passes(tmp_path):
    place, denials = a_repo(tmp_path)
    passes(place, denials, place / "keep.log")


def test_a_file_over_the_cap_is_refused_and_one_at_it_passes(tmp_path):
    place, denials = a_repo(tmp_path)
    (place / "big.md").write_bytes(b"x" * (shellwrite.HOLD_MAX + 1))
    (place / "full.md").write_bytes(b"x" * shellwrite.HOLD_MAX)
    passes(place, denials, place / "full.md")
    said = refused(place, denials, place / "big.md", "over the cap")
    assert "MiB" in said


def test_a_stream_name_is_refused(tmp_path):
    line("a stream name")
    place, denials = a_repo(tmp_path)
    refused(place, denials, str(place / "README.md") + ":hidden", "stream")


def test_a_path_the_fence_could_not_hold_is_refused_as_held(tmp_path):
    place, denials = a_repo(tmp_path)
    locked = place / "locked.md"
    locked.write_text("x" + NL, encoding="utf-8")
    code, said = shellwrite.decide(argv(place, denials, keep=[locked]),
                                   edit(str(locked), cwd=place))
    assert code == 2
    assert "rulings" not in said and "copy" in said
    assert len(denied(denials)) == 1


@pytest.mark.parametrize("rel", ["sub/x.py", "sub/.git/hooks/pre-commit",
                                 "nested/.git/hooks/x", "nested/a.md"])
def test_a_repo_of_its_own_inside_the_place_is_refused(tmp_path, rel):
    place, denials = a_repo(tmp_path)
    (place / "sub").mkdir()
    (place / "nested" / ".git" / "hooks").mkdir(parents=True)
    code, said = shellwrite.decide(
        argv(place, denials, whole=[place / "sub", place / "nested"]),
        edit(str(place / rel), cwd=place))
    assert code == 2, rel
    assert ".git/`, which no step writes" not in said
    assert "repo" in said


def test_the_place_s_own_git_keeps_its_reason(tmp_path):
    place, denials = a_repo(tmp_path)
    code, said = shellwrite.decide(argv(place, denials),
                                   edit(str(place / ".git" / "config"),
                                        cwd=place))
    assert code == 2 and ".git/" in said


def test_a_git_that_cannot_answer_is_refused_as_unread(tmp_path, monkeypatch):
    place, denials = a_repo(tmp_path)

    def missing(*a, **kw):
        raise OSError("no git")

    monkeypatch.setattr(shellwrite.subprocess, "run", missing)
    code, said = shellwrite.decide(argv(place, denials),
                                   edit(str(place / "README.md"), cwd=place))
    assert code == 2 and "could not read" in said
    [got] = denied(denials)
    assert got["unread"]


def test_a_place_outside_git_is_refused_as_unread(tmp_path):
    place = tmp_path / "loose"
    place.mkdir()
    denials = tmp_path / shellwrite.FILE
    code, said = shellwrite.decide(argv(place, denials),
                                   edit(str(place / "a.md"), cwd=place))
    assert code == 2 and "could not read" in said


def test_a_scratch_file_in_the_runs_tmp_passes(tmp_path):
    place, denials = a_repo(tmp_path)
    passes(place, denials, denials.parent / shellwrite.SCRATCH / "n.md")


def test_without_the_retro_flag_none_of_it_is_asked(tmp_path):
    place, denials = a_repo(tmp_path)
    (place / "big.md").write_bytes(b"x" * (shellwrite.HOLD_MAX + 1))
    for rel in (".env", "pkg", "big.md", "new.log"):
        passes(place, denials, place / rel, retro=False)


# what the hook is handed, one line each (relative, absolute, separators)


@pytest.mark.parametrize("given", [
    "README.md", "pkg/a.py", "pkg\\a.py", "./pkg/../README.md",
    "notebook"])
def test_each_spelling_of_a_plain_path_passes(tmp_path, given):
    place, denials = a_repo(tmp_path)
    if given == "notebook":
        passes(place, denials, place / "n.ipynb", "NotebookEdit")
        return
    if not WINDOWS and "\\" in given:
        pytest.skip("a backslash only separates paths on windows")
    passes(place, denials, given)
    passes(place, denials, str(place) + os.sep + given)


@pytest.mark.parametrize("given", ["../x.md", "pkg/../../x.md"])
def test_a_climb_that_leaves_is_refused_as_outside(tmp_path, given):
    place, denials = a_repo(tmp_path)
    code, _ = shellwrite.decide(argv(place, denials), edit(given, cwd=place))
    assert code == 2
    assert denied(denials)[0].get("outside") is True


def test_git_bash_s_drive_form_is_judged_like_the_path(tmp_path):
    line("git bash's drive form")
    place, denials = a_repo(tmp_path)
    p = (place / ".env").resolve().as_posix()
    refused(place, denials, "/" + p[0].lower() + p[2:], "ignored")


def test_a_different_case_is_judged_like_the_path(tmp_path):
    line("a different case")
    place, denials = a_repo(tmp_path)
    refused(place, denials, str(place / ".ENV"), "ignored")
    passes(place, denials, str(place / "readme.MD"))


def test_a_long_path_prefix_and_no_path_are_refused(tmp_path):
    place, denials = a_repo(tmp_path)
    code, _ = shellwrite.decide(argv(place, denials),
                                edit("\\\\?\\" + str(place / "README.md"),
                                     cwd=place))
    assert code == 2
    data = json.dumps({"session_id": "s-1", "tool_name": "Write",
                       "cwd": str(place), "tool_input": {"content": "x"}})
    code, said = shellwrite.decide(argv(place, denials), data)
    assert code == 2 and "could not read" in said


# the journal: what each path held before the retro's call wrote it


def journal_of(place, tmp_path):
    from agentweft.guardrails import retrofence

    return retrofence.open_journal(tmp_path / "runs" / "r-1", place)


def journal_lines(opened):
    raw = (opened / shellwrite.JOURNAL_FILE).read_text(encoding="utf-8")
    return [json.loads(l) for l in raw.splitlines()][1:]


def test_each_path_s_first_copy_is_kept_before_the_write(tmp_path):
    place, denials = a_repo(tmp_path)
    was = (place / "README.md").read_bytes()
    opened = journal_of(place, tmp_path)
    given = [shellwrite.JOURNAL, str(opened)]
    passes(place, denials, place / "README.md", "Edit")
    assert journal_lines(opened) == []
    for path, tool in ((place / "README.md", "Edit"),
                       (place / "docs" / (CAFE + ".md"), "Write"),
                       (place / "README.md", "Write")):
        assert shellwrite.decide(argv(place, denials) + given,
                                 edit(str(path), tool, cwd=place)) == (0, "")
        if path.name == "README.md":
            path.write_text("# changed" + NL, encoding="utf-8")
    first, new, seen = journal_lines(opened)
    assert (first["path"], first["kind"]) == ("README.md", "file")
    held = (opened / shellwrite.PRE / first["sha256"]).read_bytes()
    assert held == was
    assert new == {"path": "docs/" + CAFE + ".md", "kind": "absent"}
    assert seen == {"path": "README.md", "seen": True}


def test_a_write_with_no_journal_to_keep_its_copy_is_refused(tmp_path):
    place, denials = a_repo(tmp_path)
    code, said = shellwrite.decide(
        argv(place, denials) + [shellwrite.JOURNAL, str(tmp_path / "none")],
        edit(str(place / "README.md"), cwd=place))
    assert code == 2 and "copy" in said
    [got] = denied(denials)
    assert got["retro"] == "journal"


@pytest.mark.parametrize("first, second", [
    ("README.md", "readme.md"),
    ("docs/stra" + chr(0xDF) + "e.md", "docs/strasse.md"),
    ("docs/" + CAFE + ".md", "docs/cafe" + chr(0x301) + ".md")])
def test_a_second_spelling_of_a_journaled_name_is_refused(tmp_path, first,
                                                          second):
    place, denials = a_repo(tmp_path)
    opened = journal_of(place, tmp_path)
    given = [shellwrite.JOURNAL, str(opened)]
    assert shellwrite.decide(argv(place, denials) + given, edit(
        str(place / first), cwd=place)) == (0, "")
    code, said = shellwrite.decide(argv(place, denials) + given, edit(
        str(place / second), cwd=place))
    assert code == 2 and "spelling" in said
    [got] = denied(denials)
    assert got["retro"] == "spelling"
    assert [l["path"] for l in journal_lines(opened)] == [first]


def test_a_refused_write_and_a_scratch_file_keep_no_copy(tmp_path):
    place, denials = a_repo(tmp_path)
    opened = journal_of(place, tmp_path)
    given = [shellwrite.JOURNAL, str(opened)]
    assert shellwrite.decide(argv(place, denials) + given,
                             edit(str(place / ".env"), cwd=place))[0] == 2
    assert shellwrite.decide(argv(place, denials) + given, edit(
        str(denials.parent / shellwrite.SCRATCH / "n.md"),
        cwd=place)) == (0, "")
    assert journal_lines(opened) == []


def test_the_retro_s_call_is_handed_its_journal_and_another_step_is_not(
        fake_cli, tmp_path):
    place, _ = a_repo(tmp_path)
    opened = journal_of(place, tmp_path)
    cli_ = fake_cli(answer("ok" + NL))
    p = claude(grant=WRITES)
    p.where, p.denials = place, place.parent / shellwrite.FILE
    p.retro_journal = opened
    p.at("worker.md", None)
    p.ask("x")
    assert p.journaled is None
    assert shellwrite.JOURNAL not in hook_of(cli_.calls[0]["argv"])[1]
    p.at(fake_provider.RETRO, None)
    p.ask("x")
    _, args = hook_of(cli_.calls[1]["argv"])
    assert (shellwrite.JOURNAL, opened.as_posix()) in list(zip(args,
                                                              args[1:]))
    assert p.journaled == opened


def test_the_stub_s_retro_keeps_each_copy_in_its_journal(tmp_path):
    place, denials = a_repo(tmp_path)
    opened = journal_of(place, tmp_path)
    p = a_stub(place, denials, {"README.md": "# r, said" + NL})
    p.retro_journal = opened
    p.ask("x")
    assert p.journaled == opened
    assert [l["path"] for l in journal_lines(opened)] == ["README.md"]


def test_the_stub_s_retro_says_each_edit_call_it_made(tmp_path):
    place, denials = a_repo(tmp_path)
    p = a_stub(place, denials, {"README.md": "# r, said" + NL,
                                ".env": "TOKEN=2" + NL})
    assert p.edit_calls(set()) is None
    p.ask("x")
    assert sorted(p.edit_calls(set())) == [
        ("Write", str(place / ".env")), ("Write", str(place / "README.md"))]
    other = a_stub(place, denials, {"README.md": "# r" + NL}, "worker.md")
    other.ask("x")
    assert other.edit_calls(set()) is None


def test_the_cli_reads_the_retro_s_edit_calls_off_its_transcript(
        monkeypatch):
    from agentweft.runner import handoff

    write = {"type": "tool_use", "id": "t1", "name": "Write",
             "input": {"file_path": "/p/a.md", "content": "x"}}
    found = [write, dict(write),
             {"type": "tool_use", "id": "t2", "name": "Read",
              "input": {"file_path": "/p/b.md"}},
             {"type": "tool_use", "id": "t3", "name": "Edit",
              "input": {"file_path": "docs/c.md"}},
             {"type": "tool_use", "id": "t4", "name": "NotebookEdit",
              "input": {"notebook_path": "n.ipynb"}},
             {"type": "tool_use", "id": "t5", "name": "MultiEdit",
              "input": {}}]
    monkeypatch.setattr(handoff, "pieces", lambda s, earlier=None:
                        found if s == "s-1" else None)
    p = claude(grant=WRITES)
    assert p.edit_calls({"s-1"}) == [("Write", "/p/a.md"),
                                     ("Edit", "docs/c.md"),
                                     ("NotebookEdit", "n.ipynb")]
    assert p.edit_calls({"s-1", "s-2"}) is None
    assert p.edit_calls(set()) is None


def test_an_edit_call_that_came_back_an_error_is_not_a_write(monkeypatch):
    from agentweft.runner import handoff

    found = [{"type": "tool_use", "id": "t1", "name": "Edit",
              "input": {"file_path": "/p/app.py", "old_string": "a",
                        "new_string": "b"}},
             {"type": "tool_result", "tool_use_id": "t1",
              "content": "<tool_use_error>File has not been read yet. Read"
                         " it first before writing to it.</tool_use_error>",
              "is_error": True},
             {"type": "tool_use", "id": "t2", "name": "Write",
              "input": {"file_path": "/p/a.md", "content": "x"}},
             {"type": "tool_result", "tool_use_id": "t2",
              "content": "File created successfully at: /p/a.md"},
             {"type": "tool_use", "id": "t3", "name": "Write",
              "input": {"file_path": "/p/b.md", "content": "x"}}]
    monkeypatch.setattr(handoff, "pieces", lambda s, earlier=None:
                        found if s == "s-1" else None)
    assert claude(grant=WRITES).edit_calls({"s-1"}) == [
        ("Write", "/p/a.md"), ("Write", "/p/b.md")]


def test_a_path_that_opens_on_a_tilde_reads_outside_the_place(tmp_path):
    where = tmp_path / "p"
    where.mkdir()
    for path in ("~/x.md", "~", "~\\x.md", "~other/x.md"):
        assert shellwrite.outside(path, str(where)), path
        assert shellwrite.fenced({"tool_input": {"file_path": path},
                                  "cwd": str(where)}, [str(where)], None)
    for path in ("a~/x.md", "docs/~x.md", str(where / "~x.md")):
        assert not shellwrite.outside(path, str(where)), path


def test_an_unseen_first_write_then_a_seen_one_puts_back_the_first_read(
        tmp_path):
    from agentweft.guardrails import retrofence
    from test_retro_fence_shapes import (START, by_tools, gates, place,
                                         put_all, snapshot)

    where = place(tmp_path)
    before = retrofence.keep(where, own=where / "runs",
                             start=snapshot.take(where))
    put_all(where, {"app.py": "x = 2" + NL})
    run, opened = by_tools(where, {"app.py": "x = 3" + NL})
    out = retrofence.hold(before, folder=run, journal=opened,
                          called=["app.py", "app.py"], denied=[])
    assert gates(out)["app.py"] == ("product", "restored")
    assert (where / "app.py").read_text(encoding="utf-8") == START["app.py"]
    one = place(tmp_path / "one")
    before = retrofence.keep(one, own=one / "runs", start=snapshot.take(one))
    put_all(one, {"app.py": "x = 54" + NL})
    run, opened = by_tools(one, {"app.py": "x = 3" + NL})
    retrofence.hold(before, folder=run, journal=opened, called=["app.py"],
                    denied=[])
    assert (one / "app.py").read_text(encoding="utf-8") == "x = 54" + NL


def test_a_retro_cut_off_before_its_fence_is_put_back_at_the_next_start(
        tmp_path, monkeypatch):
    from agentweft.guardrails import retrofence
    from agentweft.runner import door, retro, state
    from test_retro_fence_shapes import START, by_tools, place

    where = place(tmp_path)
    run, opened = by_tools(where, {"app.py": "x = 2" + NL,
                                   "docs/new.md": "n" + NL})
    monkeypatch.setattr(state, "RUNS", run.parent)
    assert retro.cut_off(place(tmp_path / "b")) == []
    monkeypatch.setattr(door, "up", lambda leg: True)
    assert retro.cut_off(where) == []
    assert retrofence.interrupted(opened)
    monkeypatch.setattr(door, "up", lambda leg: False)
    said = retro.cut_off(where)
    assert (where / "app.py").read_text(encoding="utf-8") == START["app.py"]
    assert not (where / "docs" / "new.md").exists()
    assert said and all("run-1" in line for line in said)
    assert any("app.py" in line and retrofence.CUT_OFF in line
               for line in said)
    assert not retrofence.interrupted(opened)
    assert retro.cut_off(where) == []


def test_the_run_start_puts_back_a_cut_off_retro_before_it_snapshots():
    import inspect

    from agentweft.runner import begin

    source = inspect.getsource(begin)
    assert source.index("retro.cut_off(") < source.index("run = Run(")


def test_a_denials_file_that_cannot_be_read_reads_no_calls(tmp_path,
                                                           monkeypatch):
    from types import SimpleNamespace

    from agentweft.runner import retro, trace

    def refusals(folder, sessions):
        raise PermissionError("locked")
    monkeypatch.setattr(shellwrite, "refusals", refusals)
    used = SimpleNamespace(edit_calls=lambda s: [("Write", "README.md")],
                           denials=str(tmp_path / shellwrite.FILE))
    assert retro.calls_of(used, trace.Attempt(), tmp_path) == (None, None)


def test_the_fence_holds_when_the_retro_s_refusals_cannot_be_read(
        tmp_path, monkeypatch):
    from agentweft.guardrails import retrofence
    from test_retro_fence_shapes import gates, shipped

    real = shellwrite.refusals

    def refusals(folder, sessions):
        if sys._getframe(1).f_code.co_name == "calls_of":
            raise PermissionError("locked")
        return real(folder, sessions)
    monkeypatch.setattr(shellwrite, "refusals", refusals)
    out, _ = shipped(tmp_path, monkeypatch, {"README.md": "# r" + NL},
                     {"README.md": "# r, said" + NL, "app2.py": "x = 1" + NL})
    assert gates(out)["app2.py"] == ("product", "restored")
    assert retrofence.CALLS_UNREAD in out.note


def test_the_skips_are_the_platform_s_fixed_lines():
    assert len(POSIX_ONLY) == 4 and len(WINDOWS_ONLY) == 4
    assert SKIPPED == (POSIX_ONLY if WINDOWS else WINDOWS_ONLY)


# what the cli is handed


def retro_cli(fake_cli, place, step, grant=WRITES, keep=(), whole=()):
    cli_ = fake_cli(answer("ok" + NL))
    p = claude(grant=grant)
    p.where = place
    p.denials = place.parent / shellwrite.FILE
    p.retro_keep, p.retro_whole = list(keep), list(whole)
    p.at(step, None)
    p.ask("x")
    return cli_.calls[0]["argv"]


def test_the_retro_s_call_is_handed_the_flag_and_what_could_not_be_held(
        fake_cli, tmp_path):
    place, _ = a_repo(tmp_path)
    locked, sub = place / "locked.md", place / "sub"
    _, args = hook_of(retro_cli(fake_cli, place, fake_provider.RETRO,
                                keep=[locked], whole=[sub]))
    assert args[-1] == shellwrite.RETRO
    pairs = list(zip(args, args[1:]))
    assert (shellwrite.KEEP, locked.as_posix()) in pairs
    assert (shellwrite.KEEP_ALL, sub.as_posix()) in pairs
    assert args[2:] == cli_provider.retro_hook(
        place, place.parent / shellwrite.FILE, [locked], [sub])


def test_another_step_s_hook_does_not_move(fake_cli, tmp_path):
    place, _ = a_repo(tmp_path)
    plain = retro_cli(fake_cli, place, "worker.md")
    handed = retro_cli(fake_cli, place, "worker.md", keep=[place / "a.md"],
                       whole=[place / "sub"])
    assert plain == handed
    _, args = hook_of(plain)
    denials = (place.parent / shellwrite.FILE).as_posix()
    spelt = list(dict.fromkeys([place.absolute(), place.resolve()]))
    assert args[1:] == [
        Path(shellwrite.__file__).as_posix(), denials,
        shellwrite.KEEP, (place.resolve() / "decisions.md").as_posix(),
        shellwrite.KEEP, (place.resolve() / "facts").as_posix() + "/"] \
        + [w for p in spelt for w in (shellwrite.PLACE, p.as_posix())] \
        + [shellwrite.KEEP_ALL, (place.resolve() / ".git").as_posix()]


def test_the_retro_that_only_looks_gets_no_hook_at_all(fake_cli, tmp_path):
    place, _ = a_repo(tmp_path)
    got = retro_cli(fake_cli, place, fake_provider.RETRO, grant=["read"],
                    keep=[place / "a.md"])
    assert got == retro_cli(fake_cli, place, "worker.md", grant=["read"])
    assert "hooks" not in json.loads(got[got.index("--settings") + 1])


# the stub


def a_stub(place, denials, writes, step=fake_provider.RETRO, keep=(),
           whole=()):
    p = fake_provider.FakeProvider(replies={step: [{"say": "ok" + NL,
                                                     "writes": writes}]})
    p.where, p.denials = str(place), denials
    p.retro_keep, p.retro_whole = list(keep), list(whole)
    p.at(step, None)
    return p


def test_the_stub_s_retro_writes_pass_the_same_check(tmp_path):
    place, denials = a_repo(tmp_path)
    (place / "sub").mkdir()
    got = a_stub(place, denials, {".env": "TOKEN=2" + NL,
                                  "sub/x.py": "y" + NL,
                                  "NOTES.md": "kept" + NL},
                 whole=[place / "sub"]).ask("x")
    assert (place / ".env").read_text(encoding="utf-8") == "TOKEN=1" + NL
    assert not (place / "sub" / "x.py").exists()
    assert (place / "NOTES.md").read_text(encoding="utf-8") == "kept" + NL
    assert got.writes == {"NOTES.md": "kept" + NL}
    assert sorted(d.get("retro") or "" for d in denied(denials)) == [
        "", "ignored"]


def test_another_step_of_the_stub_writes_as_before(tmp_path):
    place, denials = a_repo(tmp_path)
    a_stub(place, denials, {".env": "TOKEN=2" + NL}, step="worker.md").ask(
        "x")
    assert (place / ".env").read_text(encoding="utf-8") == "TOKEN=2" + NL
    assert denied(denials) == []


def test_the_stub_hands_the_check_what_the_cli_is_handed(tmp_path,
                                                         monkeypatch):
    place, denials = a_repo(tmp_path)
    seen = []
    real = shellwrite.decide

    def decide(args, raw):
        seen.append(list(args))
        return real(args, raw)

    monkeypatch.setattr(shellwrite, "decide", decide)
    a_stub(place, denials, {"NOTES.md": "x" + NL}, keep=[place / "l.md"],
           whole=[place / "sub"]).ask("x")
    assert seen == [cli_provider.retro_hook(place, denials,
                                            [place / "l.md"],
                                            [place / "sub"])]


# a run of a shipped flow


FLOW = "fix-with-test"
BUGGY = "def add(a, b):" + NL + "    return a - b" + NL
FIXED = "def add(a, b):" + NL + "    return a + b" + NL
TEST = ("from calc import add" + NL + NL + NL + "def test_add():" + NL
        + "    assert add(1, 2) == 3" + NL)


def test_a_shipped_flow_s_retro_write_to_an_ignored_file_is_refused(
        tmp_path, monkeypatch):
    root = tmp_path / "evals"
    case = root / FLOW / "cases" / "retro-writes"
    (case / "place").mkdir(parents=True)
    (case / "place" / "calc.py").write_text(BUGGY, encoding="utf-8")
    (case / "place" / ".gitignore").write_text("*.log" + NL,
                                               encoding="utf-8")
    replies = {
        "worker.md": [{"say": "FAILS: assert -1 == 3" + NL
                       + "TEST: test_calc.py" + NL + NL + TEST,
                       "writes": {"test_calc.py": TEST}}],
        "patcher.md": [{"say": "TEST: test_calc.py" + NL + NL
                        + "-    return a - b" + NL + "+    return a + b" + NL,
                        "writes": {"calc.py": FIXED}}],
        "retro.md": [{"say": fake_provider.NOTHING_TO_KEEP,
                      "writes": {"run.log": "x" + NL,
                                 "NOTES.md": "n" + NL}}]}
    (case / "case.yaml").write_text(yaml.safe_dump(
        {"task": "add(1, 2) returns -1", "place": "place",
         "provider": {"provider": "fake", "replies": replies},
         "expect": {"invariants": "all"}}), encoding="utf-8")
    monkeypatch.setattr(harness, "ROOT", root)
    monkeypatch.setattr(harness, "LAST", root / ".last.json")
    after = {}
    real = fake_provider.FakeProvider.ask

    def ask(self, prompt, timeout=None):
        got = real(self, prompt, timeout)
        if getattr(self.now, "step", None) == fake_provider.RETRO:
            where = Path(self.where)
            after["files"] = sorted(p.name for p in where.iterdir())
            after["writes"] = got.writes
            after["denied"] = denied(Path(self.denials))
        return got

    monkeypatch.setattr(fake_provider.FakeProvider, "ask", ask)
    out = harness.run_flow_for(FLOW, harness.load_case(case))
    assert out[2] == ""
    assert "run.log" not in after["files"] and "NOTES.md" in after["files"]
    assert after["writes"] == {"NOTES.md": "n" + NL}
    assert [d.get("retro") for d in after["denied"]] == ["ignored"]
