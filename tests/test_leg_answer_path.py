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
        def __init__(self, argv, env=None, **kw):
            got.append((list(argv), dict(env or {})))
            self.pid = 4242

    def fake_run(argv, env=None, **kw):
        got.append((list(argv), dict(env or {})))
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    monkeypatch.setattr(subprocess, "run", fake_run)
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
