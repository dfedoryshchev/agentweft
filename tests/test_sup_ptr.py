"""a run started over MCP keeps a pointer to the session that started it:
the client, the session id and the session's transcript as a path with the
sha256 and length of its bytes at the start, never their text. it is a raw
source for whatever reads runs later, kept in the run's local record only,
never on the head, the handoff or decisions.md."""
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import redact
from agentweft.mcp import notice, server
from agentweft.runner import door, events, manifest, state
from test_mcp_front import home  # noqa: F401
from test_start_recorded import at, started, the_task  # noqa: F401

CLIENT = {"_meta": {server.META_CLIENT: {"name": "claude-code",
                                         "version": "2"}}}


def a_transcript(tmp_path):
    path = tmp_path / "session.jsonl"
    path.write_bytes(json.dumps({"type": "user", "message": {
        "role": "user", "content": "fix total for an empty list"}}).encode()
        + b"\n")
    return path


def test_a_start_after_the_notice_keeps_the_pointer(at, started, tmp_path):
    task = the_task(at)
    path = a_transcript(tmp_path)
    notice.stamp(task, {"session_id": "s-1", "transcript_path": str(path)})
    server.run_start({"flow": "fix-with-test", "task": task,
                      "place": str(at.place)}, CLIENT, False)
    body = path.read_bytes()
    assert started[0]["start"]["supervisor"] == {
        "client": "claude-code", "session": "s-1",
        "transcript": {"path": str(path),
                       "sha256": hashlib.sha256(body).hexdigest(),
                       "bytes": len(body)}}


def test_with_no_notice_it_keeps_the_client_alone_and_says_so(
        at, started):
    server.run_start({"flow": "fix-with-test", "task": the_task(at),
                      "place": str(at.place)}, CLIENT, False)
    said = started[0]["start"]["supervisor"]
    assert said == {"client": "claude-code", "why": server.NO_POINTER}


def test_a_second_start_on_the_same_task_finds_no_notice(
        at, started, tmp_path):
    task = the_task(at)
    notice.stamp(task, {"session_id": "s-1",
                        "transcript_path": str(a_transcript(tmp_path))})
    for _ in range(2):
        server.run_start({"flow": "fix-with-test", "task": task,
                          "place": str(at.place)}, CLIENT, False)
    assert started[0]["start"]["supervisor"]["session"] == "s-1"
    assert started[1]["start"] == {
        "task_shown": False, "guard": "not seen",
        "supervisor": {"client": "claude-code", "why": server.NO_POINTER}}


def test_a_transcript_that_cannot_be_read_keeps_its_path_and_says_so(
        at, started, tmp_path):
    task = the_task(at)
    notice.stamp(task, {"session_id": "s-1",
                        "transcript_path": str(tmp_path / "gone.jsonl")})
    server.run_start({"flow": "fix-with-test", "task": task,
                      "place": str(at.place)}, CLIENT, False)
    said = started[0]["start"]["supervisor"]
    assert said["transcript"] == {"path": str(tmp_path / "gone.jsonl"),
                                  "sha256": None, "bytes": None}
    assert said["why"] == server.UNREAD_TRANSCRIPT


@pytest.mark.parametrize("supervisor", [
    {"client": "c", "session": 3},
    {"client": "c", "transcript": {"path": "p", "sha256": "x", "bytes": 1}},
    {"client": "c", "text": "the transcript itself"},
    {"client": ""},
    "c"])
def test_a_pointer_off_its_shape_is_dropped_alone(monkeypatch, supervisor):
    monkeypatch.setenv(events.START, json.dumps({"task_shown": True,
                                                 "guard": "loaded",
                                                 "supervisor": supervisor}))
    assert events.start_said() == {"task_shown": True, "guard": "loaded"}


def test_a_key_in_the_pointer_is_redacted(monkeypatch):
    key = "sk-ant-" + "a" * 24
    monkeypatch.setenv(events.START, json.dumps({"supervisor": {
        "client": "c", "session": key}}))
    assert events.start_said()["supervisor"]["session"] == redact.SAID


def test_over_stdio_the_pointer_is_in_the_record_and_nowhere_it_is_shown(
        home):
    tmp_path, said, open_ = home
    c = open_()
    path = a_transcript(tmp_path)
    notice.stamp("paint it", {"session_id": "s-9",
                              "transcript_path": str(path)})
    run = c.call("run_start", flow="f", task="paint it",
                 place=str(tmp_path / "place"))["taskId"]
    c.poll(run, ("input_required",))
    [first] = [e for e in door.of_events(run) if e["type"] == "run.started"]
    pointer = first["data"]["supervisor"]
    assert (pointer["client"], pointer["session"]) == ("test-client", "s-9")
    assert pointer["transcript"]["path"] == str(path)
    record = manifest.load(state.RUNS / run)
    assert record.data["start"]["supervisor"] == pointer
    found = door.status(run)
    shown = json.dumps(server.view(found)) + (found["head"] or "")
    folder = state.RUNS / run
    for name in ("handoff.md", "handoff.json", "decisions.md"):
        if (folder / name).is_file():
            shown += (folder / name).read_text(encoding="utf-8")
    for f in (tmp_path / "place").rglob("*"):
        if f.is_file():
            shown += f.read_text(encoding="utf-8", errors="replace")
    assert str(path) not in shown and "s-9" not in shown
    assert "fix total for an empty list" not in (
        folder / "manifest.json").read_text(encoding="utf-8")
