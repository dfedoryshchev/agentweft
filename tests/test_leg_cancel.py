"""a cancel asks the leg to stop and waits for it: the leg ends its own call
and saves its stop; a leg that does not stop is killed; the run is said to
be cancelled only once its leg is gone, and a later save of the leg's own
copy of its record cannot take the cancel back. no process is started here
but the test's own threads."""
import sys
import threading
import time

import pytest

sys.path.insert(0, ".")
from agentweft.runner import door, manifest, stops, taskstate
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
    monkeypatch.setattr(door, "ASKED_WAIT", 2, raising=False)
    monkeypatch.setattr(door, "KILLED_WAIT", 2, raising=False)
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
        while not stopping.asked(record.run):
            time.sleep(0.05)
        record.data["state"] = manifest.STOPPED
        record.data["stopped"] = {"step": "a.md", "cause": stops.INTERRUPT,
                                  "why": "interrupted while a.md was running"}
        record.save()

    t = threading.Thread(target=the_leg)
    t.start()
    found = door.cancel(record.run)
    t.join(5)
    assert found["status"] == taskstate.CANCELLED
    assert not stopping.asked(record.run)


def test_a_leg_with_no_pid_that_runs_on_is_not_called_cancelled(runs):
    record = a_leg(runs)
    with pytest.raises(ValueError, match="still runs"):
        door.cancel(record.run)
    now = manifest.load(runs / record.run)
    assert taskstate.of_record(now)[0] == taskstate.WORKING
    assert not now.data.get("cancelled")


def test_a_leg_that_ignores_the_ask_is_killed_before_it_is_called_cancelled(
        runs, monkeypatch):
    record = a_leg(runs)
    door.kept(record.run).parent.mkdir(parents=True, exist_ok=True)
    door.write_leg(record.run, {"pid": 4242, "apart": "session"})
    dead = []
    monkeypatch.setattr(door, "alive", lambda pid: not dead)
    monkeypatch.setattr(door, "kill", lambda pid: dead.append(pid))
    found = door.cancel(record.run)
    assert dead == [4242]
    assert found["status"] == taskstate.CANCELLED


def test_a_leg_that_survives_the_kill_is_not_called_cancelled(runs,
                                                              monkeypatch):
    record = a_leg(runs)
    door.kept(record.run).parent.mkdir(parents=True, exist_ok=True)
    door.write_leg(record.run, {"pid": 4242, "apart": "session"})
    monkeypatch.setattr(door, "alive", lambda pid: True)
    monkeypatch.setattr(door, "kill", lambda pid: None)
    with pytest.raises(ValueError, match="could not be stopped"):
        door.cancel(record.run)
    assert not manifest.load(runs / record.run).data.get("cancelled")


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
