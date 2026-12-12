"""a run that ended failed is an ordinary result of run_wait, run_answer and
run_cancel, with status failed, never a tool error: a client shows a tool
error as one. an error stays for a real tool failure: no such run, a bad
argument."""
import sys

sys.path.insert(0, ".")
from agentweft.mcp import server
from agentweft.runner import door, taskstate


def failed(run="f-1"):
    return {"run": run, "leg": run, "flow": "f", "status": taskstate.FAILED,
            "reason": "gate_failed", "exit": 1, "outcome": "failed at patcher",
            "head": "# f f-1: failed", "handoff": {"md": None, "json": None},
            "questions": [], "decided_for_you": [], "cost": None}


def quiet(monkeypatch):
    monkeypatch.setattr(server, "policed", lambda found: False)
    monkeypatch.setattr(server, "words", lambda found, client=None: None)


def test_run_wait_returns_a_failed_run_as_a_result(monkeypatch):
    quiet(monkeypatch)
    monkeypatch.setattr(server, "waited", lambda run, until=None: failed(run))
    out = server.run_wait({"run": "f-1"}, {}, False)
    assert out["isError"] is False
    assert out["structuredContent"]["status"] == taskstate.FAILED


def test_a_plain_run_start_that_ends_failed_is_a_result(monkeypatch):
    quiet(monkeypatch)
    out = server.parked(failed(), {}, False)
    assert out["isError"] is False
    assert out["structuredContent"]["status"] == taskstate.FAILED


def test_run_cancel_of_a_failed_run_is_a_result(monkeypatch):
    quiet(monkeypatch)
    monkeypatch.setattr(door, "status", lambda run: failed(run))

    def cancel(run, by=None, wait=None):
        raise door.Ended("f-1 already ended", failed(run))
    monkeypatch.setattr(door, "cancel", cancel)
    out = server.run_cancel({"run": "f-1"}, {}, False)
    assert out["isError"] is False
    assert out["structuredContent"]["status"] == taskstate.FAILED


def test_no_such_run_stays_an_error(monkeypatch):
    monkeypatch.setattr(server, "waited", lambda run, until=None: None)
    monkeypatch.setattr(server, "roots", lambda: [])
    monkeypatch.setattr(door, "working", lambda: {})
    assert server.run_wait({"run": "nope"}, {}, False)["isError"] is True


def test_a_leg_refused_before_it_began_stays_an_error(monkeypatch):
    quiet(monkeypatch)
    for found in (dict(failed(), reason=taskstate.COULD_NOT_START),
                  dict(failed(), refused="--resume refused: a flag")):
        assert server.parked(found, {}, False)["isError"] is True
