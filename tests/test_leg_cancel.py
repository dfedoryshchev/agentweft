"""a cancel asks the run to stop and waits for it: the leg ends its own call
and saves its stop; a leg that does not stop has its tree ended from
outside past the deadline; the run is said to be cancelled only by settle,
once every leg of it is shown stopped, and a later save of the leg's own
copy of its record cannot take the cancel back. no process is started here
but the test's own threads."""
import json
import os
import sys
import threading
import time

import pytest

sys.path.insert(0, ".")
from agentweft.runner import door, manifest, stops, taskstate, tree
from agentweft.runner import state as runs_state


class Absent:
    def __getattr__(self, name):
        raise AssertionError("no runner/stopping.py")


try:
    from agentweft.runner import stopping
except ImportError:
    stopping = Absent()


@pytest.fixture
def runs(tmp_path, monkeypatch):
    monkeypatch.setattr(runs_state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(stopping, "ASKED_WAIT", 2, raising=False)
    monkeypatch.setattr(stopping, "KILLED_WAIT", 2, raising=False)
    monkeypatch.setattr("agentweft.runner.ending.journal",
                        lambda *a, **k: None)
    yield tmp_path / "runs"
    if not isinstance(stopping, Absent):
        stopping.quiet()


def a_leg(runs, name="f-2026-12-03-120000", **data):
    record = manifest.Manifest.new(runs / name, name, "f", "f",
                                   ["a.md", "b.md"], ("d", {}))
    record.data.update(data)
    record.save()
    return record


def test_a_leg_asked_to_stop_is_interrupted_and_quiet_stops_listening(runs):
    stopping.listen("f-1")
    stopping.ask("f-1", "operator:cli")
    with pytest.raises(KeyboardInterrupt):
        for _ in range(100):
            time.sleep(0.05)
    stopping.listen("f-2")
    stopping.quiet()
    stopping.ask("f-2", "operator:cli")
    time.sleep(3 * stopping.EVERY)


def test_a_leg_with_no_pid_that_stops_itself_is_cancelled(runs):
    record = a_leg(runs)

    def the_leg():
        while not stopping.held(record.run):
            time.sleep(0.05)
        record.data["state"] = manifest.STOPPED
        record.data["stopped"] = {"step": "a.md", "cause": stops.INTERRUPT,
                                  "why": "interrupted while a.md was running"}
        record.save()

    t = threading.Thread(target=the_leg)
    t.start()
    found = door.cancel(record.run)
    t.join(5)
    assert (found["status"], found["proof"]) == (taskstate.CANCELLED,
                                                 tree.LEG_EXIT)
    assert stopping.held(record.run)


def test_a_leg_with_no_pid_that_runs_on_is_not_called_cancelled(runs):
    record = a_leg(runs)
    with pytest.raises(door.StillRuns, match="still runs"):
        door.cancel(record.run)
    now = manifest.load(runs / record.run)
    assert taskstate.of_record(now)[0] == taskstate.WORKING
    assert not now.data.get("cancelled")
    assert door.status(record.run)["stopping"]["by"] == "operator:cli"


def registered(monkeypatch, leg, members):
    """the leg's tree as its registration reads: `members` until it is
    killed, which the returned list records."""
    said = {"pid": 4242, "born": "1", "run": leg, "kind": tree.JOB,
            "name": "agentweft-" + leg}
    killed = []
    monkeypatch.setattr(tree, "registered",
                        lambda name: dict(said) if name == leg else None)
    monkeypatch.setattr(tree, "members",
                        lambda name, said=None: list(members(killed)))
    monkeypatch.setattr(tree, "empty",
                        lambda name, said=None: not members(killed))
    monkeypatch.setattr(tree, "alive", lambda pid, born: bool(members(killed)))
    def kill(name, tries=50, said=None):
        killed.append(name)
        return not members(killed)

    monkeypatch.setattr(tree, "kill", kill)
    return killed


def test_a_leg_that_ignores_the_ask_has_its_tree_ended_before_it_is_cancelled(
        runs, monkeypatch):
    record = a_leg(runs)
    killed = registered(monkeypatch, record.run,
                        lambda killed: [] if killed else [4242, 4243])
    asked = time.monotonic()
    found = door.cancel(record.run)
    assert killed and set(killed) == {record.run}
    assert time.monotonic() - asked >= stopping.ASKED_WAIT - 0.5
    assert (found["status"], found["proof"]) == (taskstate.CANCELLED,
                                                 tree.JOB)


def test_a_leg_that_survives_the_kill_is_not_called_cancelled(runs,
                                                              monkeypatch):
    record = a_leg(runs)
    killed = registered(monkeypatch, record.run,
                        lambda killed: [4242, 4243])
    with pytest.raises(door.StillRuns, match="4243") as e:
        door.cancel(record.run)
    assert e.value.pids == [4242, 4243] and killed
    assert not manifest.load(runs / record.run).data.get("cancelled")
    assert door.status(record.run)["status"] == taskstate.WORKING


def test_a_tree_that_cannot_be_read_is_never_cancelled(runs, monkeypatch):
    record = a_leg(runs)
    monkeypatch.setattr(tree, "registered", lambda name: {
        "pid": 4242, "born": "1", "run": record.run, "kind": tree.JOB,
        "name": "x"} if name == record.run else None)
    monkeypatch.setattr(tree, "empty", lambda name, said=None: None)
    monkeypatch.setattr(tree, "kill", lambda name, tries=50, said=None: None)
    with pytest.raises(door.StillRuns):
        door.cancel(record.run)
    assert not manifest.load(runs / record.run).data.get("cancelled")


def test_a_short_wait_answers_a_run_still_stopping_as_working(runs):
    record = a_leg(runs)
    found = door.cancel(record.run, wait=0.3)
    assert found["status"] == taskstate.WORKING
    assert found["stopping"]["by"] == "operator:cli"
    record.data["state"] = manifest.STOPPED
    record.data["stopped"] = {"step": "a.md", "cause": stops.INTERRUPT,
                              "why": "asked to stop"}
    record.save()
    assert door.status(record.run)["status"] == taskstate.CANCELLED
    with pytest.raises(door.Ended) as e:
        door.cancel(record.run)
    assert e.value.found == door.status(record.run)


def test_settle_writes_nothing_for_a_run_no_one_asked_to_stop(runs):
    record = a_leg(runs, state=manifest.STOPPED,
                   stopped={"step": "a.md", "cause": stops.OUTAGE,
                            "why": "provider outage"},
                   outcome=stops.outcome(stops.OUTAGE))
    assert door.settle(record.run) is None
    assert door.status(record.run)["status"] == taskstate.FAILED
    assert not manifest.load(runs / record.run).data.get("cancelled")
    stopping.stop_run(record.run, "operator:cli")
    assert door.status(record.run)["status"] == taskstate.CANCELLED


def test_no_leg_starts_on_a_run_asked_to_stop(runs):
    record = a_leg(runs, state=manifest.STOPPED,
                   stopped={"step": "a.md", "cause": stops.OUTAGE,
                            "why": "provider outage"},
                   outcome=stops.outcome(stops.OUTAGE))
    stopping.stop_run(record.run, "operator:cli")
    with pytest.raises(ValueError, match="being cancelled"):
        door.resume(record.run)
    assert not list(door.kept("x").parent.glob("*.json"))


def test_a_pid_now_held_by_another_process_reads_gone():
    me = os.getpid()
    assert door.alive(me, tree.born(me)) is True
    assert door.alive(me, "another birth") is False
    assert door.alive(me) is True


def test_a_leg_lets_its_place_go_at_its_end(runs, tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    record = a_leg(runs, workdir=str(place))
    other = tmp_path / "other"
    other.mkdir()
    door.hold(place, record.run, os.getpid())
    door.hold(other, "g-1", os.getpid())
    stopping.LISTENING[record.run] = threading.Event()
    stopping.ended()
    assert not door.hold_path(place).exists()
    assert door.hold_path(other).exists()


def test_a_dead_leg_s_place_is_taken_only_once_its_tree_is_ended(
        runs, monkeypatch, tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    door.hold(place, "f-old", 4242)
    monkeypatch.setattr(door, "alive", lambda pid, born=None: False)
    left = [4243]
    killed = registered(monkeypatch, "f-old", lambda killed: left)
    monkeypatch.setattr(tree, "alive", lambda pid, born: False)
    with pytest.raises(ValueError, match="f-old"):
        door.take(place, "f-new", os.getpid())
    assert killed == ["f-old"]
    left[:] = []
    door.take(place, "f-new", os.getpid())
    assert json.loads(door.read_hold(place))["run"] == "f-new"


def test_a_later_save_of_the_leg_s_own_copy_keeps_the_cancel(runs):
    stale = a_leg(runs)
    fresh = manifest.load(runs / stale.run)
    fresh.data["cancelled"] = {"by": "operator:cli", "at": "now"}
    fresh.save()
    stale.data["state"] = manifest.FINISHED
    stale.data["outcome"] = stops.DONE
    stale.save()
    assert taskstate.of_record(manifest.load(runs / stale.run)) == (
        taskstate.CANCELLED, taskstate.INTERRUPTED)


def test_a_run_a_failed_leg_left_to_carry_on_can_be_cancelled(runs):
    record = a_leg(runs, state=manifest.STOPPED,
                   stopped={"step": "a.md", "cause": stops.OUTAGE,
                            "why": "provider outage"},
                   outcome=stops.outcome(stops.OUTAGE))
    assert taskstate.of_record(record)[0] == taskstate.FAILED
    found = door.cancel(record.run)
    assert found["status"] == taskstate.CANCELLED


def test_a_run_that_completed_cannot_be_cancelled(runs):
    record = a_leg(runs, state=manifest.FINISHED, outcome=stops.DONE)
    with pytest.raises(ValueError, match="already ended"):
        door.cancel(record.run)


def test_an_ask_made_before_the_clock_was_set_back_still_comes_due(
        tmp_path, monkeypatch):
    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    ended = []
    monkeypatch.setattr(door, "read_legs", lambda run: ({}, {run: [4242]}))
    monkeypatch.setattr(door, "ended_from_outside", ended.append)
    stopping.stop_run("f-1", "operator:cli")
    ahead = json.loads(stopping.run_path("f-1").read_text(encoding="utf-8"))
    ahead["at"] = ahead["at"] + 7200
    stopping.run_path("f-1").write_text(json.dumps(ahead), encoding="utf-8")
    monkeypatch.setattr(stopping, "ASKED_WAIT", 3600)
    assert door.settle("f-1") is None and ended == []
    asked = stopping.held("f-1")
    assert asked["at"] <= time.time() and asked["by"] == "operator:cli"
    monkeypatch.setattr(stopping, "ASKED_WAIT", 0)
    assert door.settle("f-1") is None
    assert ended == [{"f-1": [4242]}]


def test_a_leg_s_own_deadline_is_never_past_its_wait(monkeypatch):
    waits = []

    class Timer(object):
        def __init__(self, secs, fn):
            waits.append(secs)

        def start(self):
            pass

        def cancel(self):
            pass

    monkeypatch.setattr(stopping.threading, "Timer", Timer)
    monkeypatch.setattr(stopping, "TIMER", [])
    monkeypatch.setattr(stopping, "ASKED_WAIT", 30)
    stopping.arm(time.time() + 7200)
    assert waits == [30]
