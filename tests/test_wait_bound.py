"""run_wait returns before the client's own limit on a call: Claude Code moves
an MCP call still running after 120 seconds to a background task
(`CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS`, 120000 by default), so a wait comes
back inside that with the run still `working`, the step it is at and how
long it has run, and the supervisor calls it again."""
import datetime
import sys
import time

sys.path.insert(0, ".")
from agentweft.mcp import server
from agentweft.runner import door, events, said, taskstate

CLIENT_BACKGROUND_S = 120


def working(run="f-1"):
    return {"run": run, "leg": run, "flow": "f", "status": taskstate.WORKING,
            "reason": None, "exit": None, "outcome": "leg 1 running",
            "head": "# f f-1: working", "handoff": {"md": None, "json": None},
            "questions": [], "decided_for_you": [], "cost": None}


def started(monkeypatch, ago_s):
    at = datetime.datetime.now(datetime.timezone.utc) - \
        datetime.timedelta(seconds=ago_s)
    stamp = at.strftime("%Y-%m-%dT%H:%M:%SZ")
    monkeypatch.setattr(door, "of_events", lambda run, since=0: [
        {"seq": 1, "ts": stamp, "type": events.RUN_STARTED, "data": {}},
        {"seq": 2, "ts": stamp, "type": events.STEP_FINISHED,
         "step": "patcher.md", "data": {}}])
    monkeypatch.setattr(server, "policed", lambda found: False)


def test_run_wait_returns_inside_the_clients_background_limit(monkeypatch):
    started(monkeypatch, 200)
    seen = []

    def waited(run, until=None):
        seen.append(until)
        return working(run)
    monkeypatch.setattr(server, "waited", waited)
    before = time.monotonic()
    out = server.run_wait({"run": "f-1"}, {}, False)
    bound = getattr(server, "WAIT_TOOL_S", None)
    assert bound is not None and bound < CLIENT_BACKGROUND_S
    assert seen[0] is not None and seen[0] - before <= bound + 1
    data = out["structuredContent"]
    assert out["isError"] is False
    assert data["status"] == taskstate.WORKING
    assert "at patcher.md" in data["progress"]
    assert "3m" in data["progress"] and "working" in data["progress"]
    assert "run_wait" in data["progress"]


def test_the_progress_line_says_the_step_and_the_time_run(monkeypatch):
    started(monkeypatch, 65)
    line = said.progress(working())
    assert line.startswith("run f-1 working")
    assert "at patcher.md" in line and "1m 5s working" in line
    assert line.endswith("; run_wait f-1 picks it up")


def test_a_run_with_no_start_event_says_no_time(monkeypatch):
    monkeypatch.setattr(door, "of_events", lambda run, since=0: [])
    line = said.progress(working())
    assert line.startswith("run f-1 working") and "s working" not in line


BOUND_S = 0.3


def bounded(monkeypatch, first=None):
    """a run that works on past the call's bound, the bound cut to
    BOUND_S; `first` is what the first read of it returns."""
    seen = []

    def now_of(run):
        seen.append(time.monotonic())
        return dict(first) if first is not None and len(seen) == 1 \
            else working(run)
    monkeypatch.setattr(server, "now_of", now_of)
    monkeypatch.setattr(server, "WAIT_TOOL_S", BOUND_S)
    monkeypatch.setattr(server, "POLL_MS", 40)
    monkeypatch.setattr(server, "allowed", lambda: ["f"])
    monkeypatch.setattr(server, "placed", lambda place: place)
    monkeypatch.setattr(server, "at_start",
                        lambda task, params=None, waited=None: {})
    monkeypatch.setattr(door, "start", lambda *a, **k: {"run": "f-1"})
    return seen


def test_a_plain_run_start_returns_inside_the_limit(monkeypatch):
    started(monkeypatch, 30)
    bounded(monkeypatch)
    before = time.monotonic()
    out = server.run_start({"flow": "f", "task": "fix it", "place": "/p"},
                           {}, False)
    assert time.monotonic() - before < BOUND_S + 2
    data = out["structuredContent"]
    assert data["run"] == "f-1" and data["status"] == taskstate.WORKING
    assert "run_wait" in data["progress"]


def test_the_answer_a_retry_carries_returns_inside_the_limit(monkeypatch):
    started(monkeypatch, 30)
    bounded(monkeypatch, dict(working(), status=taskstate.INPUT,
                              questions=[{"id": "f-1"}]))
    monkeypatch.setattr(server, "dialog_by", lambda found=None:
                        "operator:dialog")
    monkeypatch.setattr(server, "answered", lambda found, got, by:
                        {"run": "f-1", "leg": "f-2"})
    before = time.monotonic()
    out = server.retried({"flow": "f"}, {
        "requestState": '{"run": "f-1", "question": "f-1"}',
        "inputResponses": {"f-1": {"action": "accept"}}}, False)
    assert time.monotonic() - before < BOUND_S + 2
    assert out["structuredContent"]["status"] == taskstate.WORKING


def test_a_client_that_polls_a_task_gets_the_task_at_once(monkeypatch):
    started(monkeypatch, 0)
    seen = bounded(monkeypatch)
    monkeypatch.setattr(server, "tasks_on", lambda params, legacy: True)
    out = server.run_start({"flow": "f", "task": "fix it", "place": "/p"},
                           {}, False)
    assert out["resultType"] == "task" and seen == []


def test_a_run_that_asked_or_ended_carries_no_progress(monkeypatch):
    started(monkeypatch, 10)
    for status in (taskstate.INPUT, taskstate.COMPLETED):
        assert "progress" not in server.view(dict(working(), status=status))
