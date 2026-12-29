"""an answer whose leg is refused before it starts its work is never reported
answered: run_answer says what refused it, the run reads failed with that
line, not still waiting, and a wait never hands back the old leg's head while
the new leg has written nothing."""
import json
import sys

import pytest

sys.path.insert(0, ".")
from test_door import NL
from test_mcp_front import home  # noqa: F401

from agentweft.mcp import server
from agentweft.runner import door, manifest, state, taskstate


def waiting_run(home):
    tmp_path, said, open_ = home
    c = open_()
    c.ok("initialize", {"protocolVersion": "2025-06-18"}, meta=False)
    got = c.ok("tools/call", {"name": "run_start", "arguments": {
        "flow": "f", "task": "paint it", "place": str(tmp_path / "place")}},
        meta=False)
    view = got["structuredContent"]
    assert view["status"] == "input_required"
    return c, view


def call(c, name, **args):
    return c.ok("tools/call", {"name": name, "arguments": args}, meta=False)


def test_an_answer_whose_leg_is_refused_is_not_reported_answered(home):
    tmp_path, said, _ = home
    c, view = waiting_run(home)
    [q] = view["questions"]
    said.write_text("done b" + NL, encoding="utf-8")
    (tmp_path / "flows" / "f" / "b.md").write_text("you are b, edited."
                                                    + NL, encoding="utf-8")
    got = call(c, "run_answer", run=view["run"], question=q["id"],
               option="answer", text="red")
    text = got["content"][0]["text"]
    assert got["isError"] is True, text
    assert "answered;" not in text
    assert "has changed since" in text
    waited = call(c, "run_wait", run=view["run"])["structuredContent"]
    assert waited["status"] == taskstate.FAILED
    assert waited["questions"] == []
    assert "has changed since" in waited["head"]
    assert waited["said"]
    again = call(c, "run_answer", run=view["run"], question=q["id"],
                 option="answer", text="red")
    assert again["isError"] is True
    assert "not waiting on a question" in again["content"][0]["text"]


def a_started_leg(runs, leg, carries, folder=False, record=False):
    (runs / door.LEGS).mkdir(parents=True, exist_ok=True)
    (runs / door.LEGS / (leg + ".json")).write_text(json.dumps({
        "pid": 1, "argv": ["f", "--resume", carries, "--answer", "red"]}),
        encoding="utf-8")
    if folder or record:
        (runs / leg).mkdir(parents=True)
    if record:
        (runs / leg / manifest.FILE).write_text("{}", encoding="utf-8")


@pytest.mark.parametrize("folder", [False, True],
                         ids=["no folder", "a folder and no record"])
def test_a_dead_leg_with_no_record_of_its_own_was_refused(tmp_path,
                                                          monkeypatch, folder):
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(door, "up", lambda leg: False)
    a_started_leg(tmp_path / "runs", "f-2", "f-1", folder=folder)
    refused = door.refused_after("f-1")
    assert refused is not None and refused[0] == "f-2"


def test_a_dead_leg_that_wrote_its_record_was_not_refused(tmp_path,
                                                          monkeypatch):
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(door, "up", lambda leg: False)
    a_started_leg(tmp_path / "runs", "f-2", "f-1", record=True)
    assert door.refused_after("f-1") is None


def test_a_leg_still_starting_when_the_wait_ends_is_reported_answered(
        tmp_path, monkeypatch):
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(server, "LANDED_S", 0.3)
    monkeypatch.setattr(door, "status", lambda run: {
        "run": "f-1", "leg": "f-1", "status": taskstate.INPUT})
    monkeypatch.setattr(door, "answer", lambda *a, **kw: {
        "run": "f-1", "leg": "f-2", "pid": 1})
    monkeypatch.setattr(door, "up", lambda leg: True)
    got = server.run_answer({"run": "f-1", "option": "answer"}, {}, False)
    assert got["isError"] is False, got
    assert got["content"][0]["text"].startswith("answered; f-2 carries f-1 on")


def test_a_wait_while_the_answer_leg_has_written_nothing_shows_no_old_head(
        monkeypatch):
    old = {"run": "f-1", "leg": "f-1", "status": taskstate.INPUT,
           "reason": None, "exit": 5, "head": "# f f-1: needs the operator",
           "questions": [{"id": "f-1"}], "outcome": "needs the operator"}
    monkeypatch.setattr(door, "status", lambda run: dict(old))
    monkeypatch.setattr(door, "pending", lambda run, leg=None: "f-2")
    found = server.now_of("f-1")
    assert found["status"] == taskstate.WORKING
    assert found["head"] != old["head"]
    assert "f-2" in found["head"]


def test_a_run_whose_answer_s_leg_was_killed_as_it_began_still_waits(
        tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    monkeypatch.setattr(state, "RUNS", runs)
    record = manifest.Manifest.new(runs / "f-1", "f-1", "f", "f", ["a.md"],
                                   ("d", {}), workdir=str(tmp_path))
    record.data["state"] = manifest.STOPPED
    record.data["stopped"] = {"step": "a.md", "cause": "parked", "why": "?",
                              "question": "which colour?"}
    record.data["steps"][0]["state"] = manifest.RULING
    record.save()
    monkeypatch.setattr(door, "up", lambda leg: False)
    a_started_leg(runs, "f-2", "f-1")
    found = door.status("f-1")
    assert found["status"] == taskstate.INPUT
    [q] = found["questions"]
    # as before, so a run started there since then is not refused
    assert door.holds() == {}
    took = []
    monkeypatch.setattr(door, "next_leg", lambda *a: took.append(a))
    door.answer("f-1", "answer", "red", question_id=q["id"])
    assert len(took) == 1
    # one that said why it was refused is not asked again
    (runs / door.LEGS / "f-2.out").write_text("f has changed since" + NL,
                                              encoding="utf-8")
    assert door.status("f-1")["status"] == taskstate.FAILED
