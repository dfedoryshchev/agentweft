"""one answer path: `door.answer`. a resume carries no answer, every leg a
verb starts is told how its answer came (never left to inherit it), the
lead's mark cannot be handed in from outside, and a verb's leg runs on the
JSON face, so it exits with the codes the result object carries. no process
is started here: the spawn is a stand-in."""
import json
import os
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import cli, door, events


@pytest.fixture
def seen(tmp_path, monkeypatch):
    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    got = []

    class FakePopen:
        returncode = 0

        def __init__(self, argv, env=None, **kw):
            got.append((list(argv), dict(env or {})))
            self.pid = 4242

        def communicate(self, timeout=None):
            return "", ""

    def fake_run(argv, env=None, **kw):
        got.append((list(argv), dict(env or {})))
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    monkeypatch.setattr(subprocess, "run", fake_run)
    # no process has the stand-in's pid: reading its birth would ask ps
    monkeypatch.setattr(door.tree, "born", lambda pid: None)
    return got


@pytest.mark.parametrize("detached", [True, False])
def test_every_leg_is_told_how_its_answer_came(seen, monkeypatch, detached):
    monkeypatch.setenv(events.ANSWER_BY, "lead")
    door.spawn(["f", "--resume", "f-1"], "f-2", {}, detached)
    door.spawn(["f", "--resume", "f-1"], "f-3",
               {events.ANSWER_BY: "relayed:codex"}, detached)
    assert [env[events.ANSWER_BY] for _, env in seen] == [
        "operator:cli", "relayed:codex"]


def test_a_verb_s_leg_runs_on_the_json_face(seen):
    door.spawn(["f", "--force"], "f-1", {}, True)
    argv, _ = seen[0]
    i = argv.index("--output-format")
    assert argv[i + 1] == "json"


@pytest.mark.parametrize("args", [["--answer", "blue"],
                                  ["--answer-file", "a.md"],
                                  ["--answer=blue"]])
def test_a_resume_carries_no_answer(monkeypatch, args):
    monkeypatch.setattr(door.result, "of_run", lambda run: {
        "status": "input_required", "flow": "f", "run": "f-1",
        "alive": None})
    started = []
    monkeypatch.setattr(door, "next_leg",
                        lambda *a, **k: started.append(a) or {})
    with pytest.raises(ValueError, match="answer"):
        door.resume("f-1", args)
    assert started == []


def test_the_lead_s_mark_cannot_come_from_the_environment(tmp_path,
                                                         monkeypatch, capsys):
    from test_budget_pause import a_flow

    a_flow(tmp_path, monkeypatch, "f", [("a", []), ("b", [])])
    monkeypatch.setenv(events.ANSWER_BY, "lead")
    monkeypatch.delenv(events.ON, raising=False)
    monkeypatch.setattr(sys, "argv", ["agentweft", "f", "--force",
                                      "--output-format", "json"])
    code = cli.entrypoint()
    said = json.loads([l for l in capsys.readouterr().out.split("\n")
                       if l.strip()][-1])
    assert code == 1 and said["reason"] == "could_not_start"
    assert "lead" in said["head"]
    assert not (tmp_path / "runs").exists() or not [
        p for p in (tmp_path / "runs").iterdir()
        if p.is_dir() and not p.name.startswith(".")]


def test_lead_is_kept_for_the_runner_and_out_of_every_answer_source():
    assert events.answer_by_wrong("lead", source=True)
    assert not events.answer_by_wrong("lead")
    for by in ("operator:dialog", "operator:cli", "relayed:codex"):
        assert not events.answer_by_wrong(by, source=True)


@pytest.mark.parametrize("argv,by", [
    ([], "operator:cli"),
    (["--relayed", "codex"], "relayed:codex"),
    (["--relayed", "operator:cli"], "relayed:operator-cli"),
    (["--relayed", "lead"], "relayed:lead")])
def test_an_answer_from_a_terminal_says_whether_it_was_relayed(monkeypatch,
                                                               argv, by):
    from agentweft.runner import doorcli

    got = []
    monkeypatch.setattr(door, "answer", lambda run, option, text, **k: (
        got.append(k.get("by", "operator:cli")) or {"run": run, "leg": "l",
                                                    "exit": 0}))
    monkeypatch.setattr(sys, "argv", ["agentweft", "answer", "f-1",
                                      "--option", "answer", "--text", "x"]
                        + argv)
    assert doorcli.cmd_answer() == 0
    assert got == [by]


def test_a_relay_with_no_client_named_is_refused(monkeypatch, capsys):
    from agentweft.runner import doorcli

    monkeypatch.setattr(door, "answer", lambda *a, **k: 1 / 0)
    monkeypatch.setattr(sys, "argv", ["agentweft", "answer", "f-1",
                                      "--option", "answer", "--relayed", ""])
    assert doorcli.cmd_answer() == 1


@pytest.mark.parametrize("verb", ["answer", "resume"])
def test_a_leg_that_ends_short_has_its_own_words_printed(tmp_path,
                                                         monkeypatch, capsys,
                                                         verb):
    from agentweft.runner import doorcli

    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    out = door.kept("f-2")
    out.parent.mkdir(parents=True)
    said = ("f has journal: false, so a run that finished is never written"
            " down and --resume cannot tell it from one that stopped")
    out.with_name("f-2.out").write_text(
        json.dumps({"type": "result", "status": "failed", "exit": 1}) + "\n"
        + said + "\n", encoding="utf-8")
    ended = {"run": "f-1", "leg": "f-2", "exit": 1}
    monkeypatch.setattr(door, "answer", lambda *a, **k: ended)
    monkeypatch.setattr(door, "resume", lambda *a, **k: ended)
    argv = ["agentweft", verb, "f-1"] + (["--option", "go"]
                                         if verb == "answer" else [])
    monkeypatch.setattr(sys, "argv", argv)
    got = doorcli.cmd_answer() if verb == "answer" else doorcli.cmd_resume()
    assert got == 1
    printed = capsys.readouterr().out
    assert said in printed
    assert '"type": "result"' not in printed
