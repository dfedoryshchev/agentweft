"""an answer whose leg is refused before it starts its work is never reported
answered: run_answer says what refused it, the run reads failed with that
line, not still waiting, and a wait never hands back the old leg's head while
the new leg has written nothing."""
import json
import sys
import threading

import pytest

sys.path.insert(0, ".")
from test_door import NL
from test_mcp_front import home  # noqa: F401

from agentweft.mcp import server
from agentweft.runner import door, manifest, state, stopping, taskstate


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
    here = {tmp_path.resolve(): ("f-1", taskstate.INPUT)}
    assert door.holds() == here
    took = []
    monkeypatch.setattr(door, "next_leg", lambda *a: took.append(a))
    door.answer("f-1", "answer", "red", question_id=q["id"])
    assert len(took) == 1
    # one that said why it was refused is not asked again
    (runs / door.LEGS / "f-2.out").write_text("f has changed since" + NL,
                                              encoding="utf-8")
    assert door.status("f-1")["status"] == taskstate.FAILED
    assert door.holds() == {}


def a_parked(runs, leg, asks, carries=None):
    record = manifest.Manifest.new(runs / leg, leg, "f", "f", ["a.md"],
                                   ("d", {}), workdir=str(runs.parent))
    if carries:
        record.data.update(resumes=carries, origin=carries)
    record.data["state"] = manifest.STOPPED
    record.data["stopped"] = {"step": "a.md", "cause": "parked", "why": "?",
                              "question": asks}
    record.data["steps"][0]["state"] = manifest.RULING
    record.save()


@pytest.fixture
def answer_s_task(tmp_path, monkeypatch):
    """-> poll(ends_at, last): the task of f-2, the leg that carries an answer
    to f-1, polled as f-2 does `last` and is gone at the `ends_at`th look at
    whether it is up."""
    runs, looks = tmp_path / "runs", []
    monkeypatch.setattr(state, "RUNS", runs)
    monkeypatch.setattr(server, "operator_mcp", lambda: {})
    a_parked(runs, "f-1", "which colour?")
    a_started_leg(runs, "f-2", "f-1")

    def poll(ends_at, last=lambda runs: None):
        def up(leg):
            if leg != "f-2":
                return False
            looks.append(leg)
            if len(looks) == ends_at:
                last(runs)
            return len(looks) < ends_at

        monkeypatch.setattr(door, "up", up)
        return server.task_get({"taskId": "f-2", "_meta": {
            server.META_CLIENT: {"name": "claude-code", "version": "1"},
            server.META_CAPS: {"extensions": {server.TASKS: {}}}}})
    return poll


@pytest.mark.parametrize("ends_at", [1, 2, 3])
def test_a_leg_refused_between_two_looks_ends_its_task_with_the_refusal(
        answer_s_task, ends_at):
    def refuses(runs):
        (runs / door.LEGS / "f-2.out").write_text("f has changed since" + NL,
                                                  encoding="utf-8")

    got = answer_s_task(ends_at, refuses)
    if got["status"] == "working":
        got = answer_s_task(ends_at)
    assert got["status"] == "completed", got
    assert got["result"]["isError"] is True, got
    assert "has changed since" in got["result"]["content"][0]["text"], got


@pytest.mark.parametrize("ends_at", [1, 2, 3])
def test_a_leg_that_asks_and_ends_between_two_looks_hands_its_own_question(
        answer_s_task, ends_at):
    got = answer_s_task(ends_at, lambda runs: a_parked(
        runs, "f-2", "which size?", carries="f-1"))
    if got["status"] == "working":
        got = answer_s_task(ends_at)
    assert got["status"] == "completed", got
    assert got["result"]["isError"] is False, got
    text = got["result"]["content"][0]["text"]
    assert "which size?" in text and "which colour?" not in text, got


@pytest.mark.parametrize("ends_at", [1, 2, 3])
def test_a_leg_that_ends_with_no_word_says_so_and_never_the_old_question(
        answer_s_task, ends_at):
    got = answer_s_task(ends_at)
    if got["status"] == "working":
        got = answer_s_task(ends_at)
    text = got["result"]["content"][0]["text"]
    assert got["status"] == "completed" and got["result"]["isError"] is True
    assert text == got["statusMessage"] == (
        "the answer did not carry f-1 on: leg f-2 ended before it wrote"
        " anything. it printed nothing. f-1 still waits on its question")


@pytest.mark.skipif(sys.platform != "win32", reason="only windows keeps a"
                    " file another process has open")
@pytest.mark.parametrize("held_for", [0.05, 1.0], ids=["a poll", "longer"])
def test_an_answer_refused_beside_a_cancel_leaves_no_leg_behind(
        tmp_path, monkeypatch, held_for):
    """a cancel reads every `.legs` file as it polls: one it has open cannot
    be unlinked, and names this process, which goes on, as the leg."""
    runs, place = tmp_path / "runs", tmp_path / "place"
    monkeypatch.setattr(state, "RUNS", runs)
    monkeypatch.setattr(door, "flow_args", lambda: [])
    place.mkdir()
    record = manifest.Manifest.new(runs / "f-1", "f-1", "f", "f", ["a.md"],
                                   ("d", {}), workdir=str(place))
    record.data["state"] = manifest.STOPPED
    record.data["stopped"] = {"step": "a.md", "cause": "parked", "why": "?"}
    record.save()
    (runs / door.LEGS).mkdir(exist_ok=True)
    real, polls = door.write_leg, []

    def beside(run_id, data):
        real(run_id, data)
        reader = open(str(door.kept(run_id)) + ".json", "rb")
        polls.append(threading.Timer(held_for, reader.close))
        polls[0].start()
        stopping.stop_run("f-1", "operator:cli")

    monkeypatch.setattr(door, "write_leg", beside)
    with pytest.raises(ValueError, match="cancelled"):
        door.next_leg("f-1", {"run": "f-1", "leg": "f-1", "flow": "f"}, [],
                      {}, True)
    assert door.pending("f-1") is None
    polls[0].join()
    assert door.status("f-1")["status"] == taskstate.CANCELLED
