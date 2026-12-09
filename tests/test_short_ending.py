"""the operator's ending is short: `said` is the end's state and outcome (and
who wrote the task), the head comes once, only at the end, never again in
`said`, and a call while the run works or waits carries no head at all."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
import front1205
from agentweft.mcp import server
from agentweft.runner import door, events, prompts, state, taskstate

REPO = Path(__file__).resolve().parent.parent
HEAD = "# f f-1: cancelled\nchanged: calc.py\nthe gates: 3 passed"


@pytest.fixture
def at(tmp_path, monkeypatch):
    got = front1205.load(tmp_path)
    monkeypatch.setattr(state, "RUNS", got.runs)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(REPO / "flows")])
    return got


def escaped(line):
    return json.dumps(line)[1:-1]


def test_an_end_carries_the_head_once(at):
    found = door.status(front1205.FIX)
    assert found["status"] == taskstate.COMPLETED
    lines = [l for l in found["head"].split("\n") if len(l) > 20]
    assert lines
    text = server.shown(found)
    for line in lines:
        assert text.count(escaped(line)) == 1, line
    got = server.view(found)
    assert got["head"] == found["head"]
    for line in lines:
        assert line not in got["said"], line


def test_said_at_the_end_is_the_state_and_the_outcome(at):
    found = door.status(front1205.FIX)
    said = server.view(found)["said"]
    assert said.split("\n")[0].startswith("run " + front1205.FIX
                                          + " completed")
    assert "handoff: " not in said
    assert len(said.split("\n")) <= 2, said


def cancelled_run(monkeypatch):
    found = {"run": "f-1", "leg": "f-1", "flow": "f",
             "status": taskstate.CANCELLED, "reason": taskstate.INTERRUPTED,
             "exit": 130, "outcome": "cancelled by relayed:x", "head": HEAD,
             "handoff": {"md": "runs/f-1/handoff.md", "json": None},
             "questions": [], "decided_for_you": [], "cost": None}
    monkeypatch.setattr(door, "status", lambda run: dict(found))
    monkeypatch.setattr(door, "cancel", lambda run, by=None, wait=None:
                        dict(found))
    monkeypatch.setattr(door, "of_events", lambda run, since=0: [
        {"seq": 1, "type": events.RUN_ENDED,
         "data": {"state": "cancelled", "reason": "interrupted",
                  "outcome": "cancelled by relayed:x"}}])
    monkeypatch.setattr(server, "policed", lambda found: False)
    return found


def test_run_cancel_prints_the_head_once(monkeypatch):
    cancelled_run(monkeypatch)
    out = server.run_cancel({"run": "f-1"}, {}, False)
    text = out["content"][0]["text"]
    for line in HEAD.split("\n"):
        assert text.count(escaped(line)) == 1, (line, text)
    data = out["structuredContent"]
    assert data["head"] == HEAD
    assert data["said"].startswith("run f-1 cancelled")
    assert "changed: calc.py" not in data["said"]
    assert data["handoff"]["md"] == "runs/f-1/handoff.md"


def test_an_answer_carrying_the_run_on_is_said_while_it_works(monkeypatch):
    waiting = {"run": "f-1", "leg": "f-1", "flow": "f",
               "status": taskstate.INPUT, "reason": None, "exit": 5,
               "outcome": "asks", "head": HEAD, "handoff": None,
               "questions": [{"id": "f-1"}], "decided_for_you": [],
               "cost": None}
    monkeypatch.setattr(door, "status", lambda run: dict(waiting))
    monkeypatch.setattr(door, "pending", lambda run, leg: "f-2")
    monkeypatch.setattr(door, "of_events", lambda run, since=0: [])
    monkeypatch.setattr(server, "policed", lambda found: False)
    got = server.view(server.now_of("f-1"))
    assert got["status"] == taskstate.WORKING
    assert got["head"] is None
    assert got["said"] == server.CARRYING % "f-2"


@pytest.mark.parametrize("status", [taskstate.WORKING, taskstate.INPUT])
def test_a_call_while_the_run_works_or_waits_carries_no_head(at, status):
    found = dict(door.status(front1205.FIX), status=status, questions=[])
    got = server.view(found)
    assert got["head"] is None
    assert found["head"].split("\n")[0] not in server.shown(found)
