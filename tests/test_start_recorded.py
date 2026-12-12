"""what a run started over MCP keeps of its start: whether the plugin's start
notice showed the operator the task first (its stamp), and so whether the
plugin's hooks, the guard among them, ran in the session that started it.
the head says plainly when either was not seen."""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
import front1205
from agentweft.mcp import notice, server
from agentweft.runner import door, events, manifest, prompts, result, state
from test_mcp_front import home  # noqa: F401

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def at(tmp_path, monkeypatch):
    got = front1205.load(tmp_path)
    monkeypatch.setattr(state, "RUNS", got.runs)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(REPO / "flows")])
    return got


def shown_of(start):
    """-> what a start keeps of its notice, the pointer to the session left
    aside (`test_sup_ptr`)."""
    return dict((k, v) for k, v in start.items() if k != "supervisor")


def the_task(at):
    """the task the session's model wrote in the operator's window."""
    said = dict((u["id"], u["prompt"]) for u in
                front1205.lines(at.window / "utterances.jsonl"))
    return said["u-0005"]


@pytest.fixture
def started(at, monkeypatch):
    calls = []
    monkeypatch.setattr(server, "allowed", lambda: ["fix-with-test"])
    monkeypatch.setattr(server, "roots", lambda: [at.place.resolve()])

    def start(flow, **kw):
        calls.append(kw)
        return {"run": "r-1", "pid": 1}

    monkeypatch.setattr(door, "start", start)
    monkeypatch.setattr(server, "waited", lambda run, until=None: None)
    return calls


def test_a_start_after_the_notice_records_the_task_shown_and_the_guard(
        at, started):
    task = the_task(at)
    notice.stamp(task, {"session_id": "s-1", "transcript_path": None})
    server.run_start({"flow": "fix-with-test", "task": task,
                      "place": str(at.place)}, {}, False)
    assert shown_of(started[0]["start"]) == {"task_shown": True,
                                             "guard": "loaded"}


def test_a_start_with_no_notice_records_neither(at, started):
    task = the_task(at)
    notice.stamp(task + " and more", {"session_id": "s-1"})
    server.run_start({"flow": "fix-with-test", "task": task,
                      "place": str(at.place)}, {}, False)
    assert shown_of(started[0]["start"]) == {"task_shown": False,
                                             "guard": "not seen"}


def test_a_start_with_no_task_reads_the_guard_off_the_notice_alone(
        at, started):
    import io

    out = io.BytesIO()
    notice.starting([], io.BytesIO(json.dumps({"tool_input": {
        "flow": "fix-with-test"}, "session_id": "s-1"}).encode()), out)
    assert out.getvalue() == b""
    server.run_start({"flow": "fix-with-test", "place": str(at.place)}, {},
                     False)
    assert shown_of(started[0]["start"]) == {"guard": "loaded"}


def test_a_notice_that_cannot_be_read_never_refuses_the_start(
        at, started, monkeypatch):
    def broken(task, now=None):
        raise OSError("no")

    from agentweft.clients import notices

    monkeypatch.setattr(notices, "stamped", broken)
    got = server.run_start({"flow": "fix-with-test", "task": "x",
                            "place": str(at.place)}, {}, False)
    assert started and started[0]["start"] == {}
    assert got["content"][0]["text"] == "no such run"


def test_one_notice_proves_one_start(at):
    notice.stamp("fix it", {"session_id": "s-1"})
    assert notice.at_start("fix it") == {"task_shown": True,
                                         "guard": "loaded"}
    assert notice.at_start("fix it") == {"task_shown": False,
                                         "guard": "not seen"}
    notice.stamp("", {"session_id": "s-1"})
    assert notice.at_start(None) == {"guard": "loaded"}
    assert notice.at_start(None) == {"guard": "not seen"}


@pytest.mark.parametrize("said, kept", [
    ('{"task_shown": true, "guard": "loaded"}',
     {"task_shown": True, "guard": "loaded"}),
    ('{"task_shown": "yes", "guard": "maybe", "other": 1}', {}),
    ("not json", {}),
    ("[1]", {}),
    ("", {})])
def test_what_a_start_says_is_kept_only_in_its_own_shapes(
        monkeypatch, said, kept):
    monkeypatch.setenv(events.START, said)
    assert events.start_said() == kept


def test_the_run_started_event_carries_what_the_manifest_kept(
        tmp_path, monkeypatch):
    monkeypatch.setenv(events.ON, "1")
    folder = tmp_path / "runs" / "f-1"
    record = manifest.Manifest.new(folder, "f-1", "f", "f", ["a.md"],
                                   ("d", {}), task="t")
    record.data["start"] = {"task_shown": False, "guard": "not seen"}
    record.save()
    [first] = [e for e in events.read(folder) if e["type"] == "run.started"]
    assert (first["data"]["task_shown"], first["data"]["guard"]) == \
        (False, "not seen")


def test_an_older_record_says_nothing_of_its_start(at):
    found = result.of_run(front1205.FIX)
    assert found["head"]
    assert result.NOT_SHOWN not in found["head"]
    assert result.NO_GUARD not in found["head"]
    [first] = [e for e in events.of_run(front1205.FIX)
               if e["type"] == "run.started"]
    assert "task_shown" not in first["data"]


def test_over_stdio_the_head_says_when_the_task_was_not_shown(home):
    tmp_path, said, open_ = home
    c = open_()
    shown = "paint it red"
    notice.stamp(shown, {"session_id": "s-1"})
    got = c.call("run_start", flow="f", task=shown,
                 place=str(tmp_path / "place"))
    run = got["taskId"]
    c.poll(run, ("input_required",))
    [first] = [e for e in door.of_events(run) if e["type"] == "run.started"]
    assert (first["data"]["task_shown"], first["data"]["guard"]) == \
        (True, "loaded")
    record = manifest.load(state.RUNS / run)
    assert shown_of(record.data["start"]) == {"task_shown": True,
                                              "guard": "loaded"}
    head = door.status(run)["head"]
    assert result.NOT_SHOWN not in head and result.NO_GUARD not in head

    (tmp_path / "other").mkdir()
    other = c.call("run_start", flow="g", task="paint it blue",
                   place=str(tmp_path / "other"))["taskId"]
    c.poll(other, ("input_required",))
    head = door.status(other)["head"]
    assert head.split("\n")[-2:] == [result.NOT_SHOWN, result.NO_GUARD]
    assert re.search(r"not shown to the operator before the start", head)
