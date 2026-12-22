"""a cancel on real legs: the run is asked to stop, every leg of it ends its
tree, and the run is called cancelled only once nothing of it runs. each
leg is this repo's agentweft on the fake provider in a process of its own,
its one slow step a gate command; a poller beside every test fails it if
the run ever reads cancelled while a process the test saw is up."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.runner import door, events, stopping, taskstate, tree
from agentweft.runner import state as runs_state
from test_budget_pause import a_flow
from test_door import NL, REPO, asks_then_answers, fake
import leg_stub
import test_real_leg_tree

pytestmark = pytest.mark.usefixtures("operator_home_for_legs")

OWNS_BY = tree.JOB if sys.platform == "win32" else tree.SESSION
# a leg that hears no ask (LEG_DEAF), one with no deadline of its own
# (LEG_NO_DEADLINE), one held before it begins until a file appears
# (LEG_HOLD)
BOOT = NL.join([
    "import os, sys, time",
    "from pathlib import Path",
    "from agentweft.runner import state",
    "state.RUNS = Path(sys.argv.pop(1))",
    "if os.environ.get('LEG_DEAF'):",
    "    import _thread",
    "    from agentweft.runner import stopping",
    "    stopping.check = lambda: None",
    "    _thread.interrupt_main = lambda *a: None",
    "if os.environ.get('LEG_NO_DEADLINE'):",
    "    from agentweft.runner import stopping",
    "    stopping.escalate = lambda: None",
    "hold = os.environ.get('LEG_HOLD')",
    "if hold:",
    "    open(hold + '.seen', 'a').write(str(os.getpid()) + chr(10))",
    "    while not os.path.exists(hold):",
    "        time.sleep(0.05)",
    "from agentweft.runner.cli import entrypoint",
    "sys.exit(entrypoint())",
    ""])
# the gate's command: it starts a child that starts a sleeping grandchild
# and exits, so the grandchild is an orphan, then sleeps itself
GATE = leg_stub.BORN + NL.join([
    "import os, subprocess, sys, time",
    "notes = sys.argv[1]",
    "flags = 0x08000000 if sys.platform == 'win32' else 0",
    "def note(what, pid):",
    "    when = born(pid) if pid > 0 else None",
    "    put(notes, what + ' ' + str(pid) + (' ' + when if when else '')",
    "        + chr(10))",
    "if len(sys.argv) > 2:",
    "    p = subprocess.Popen([sys.executable, '-c',",
    "                          'import time; time.sleep(120)'],",
    "                         creationflags=flags)",
    "    note('orphan', p.pid)",
    "    sys.exit(0)",
    "note('gate', os.getpid())",
    "subprocess.run([sys.executable, __file__, notes, 'parent'],",
    "               creationflags=flags)",
    "note('ready', 0)",
    "time.sleep(120)",
    ""])


class Watched(object):
    """the processes a test saw (each leg's own, from what it registered or
    a verb kept, and every pid its gate noted) and a poller that records a
    lie: the run read cancelled while one of them was up."""

    def __init__(self, notes):
        self.notes = notes
        self.runs = []
        self.lies = []
        self.kept = leg_stub.Kept()
        self.watching = True
        self.poller = threading.Thread(target=self.poll, daemon=True)
        self.poller.start()

    def noted(self, word=None):
        try:
            text = self.notes.read_text(encoding="utf-8")
        except OSError:
            return []
        out = []
        for pid, when in leg_stub.noted(text, words=None, word=word):
            self.kept.see(pid, when)
            out.append(pid)
        return out

    def legs(self):
        folder = tree.folder()
        if not folder.is_dir():
            return
        for path in folder.glob("*.json"):
            if path.name.endswith(".tree.json"):
                said = tree.registered(path.name[:-len(".tree.json")])
                if said is not None:
                    self.kept.see(said["pid"], said.get("born"))
            else:
                said = door.leg_of(Path(runs_state.RUNS)
                                   / path.name[:-len(".json")])
                self.kept.see(said.get("pid"), said.get("born"))

    def poll(self):
        while self.watching:
            self.noted()
            self.legs()
            for run in list(self.runs):
                found = door.looked(run)
                if found is not None and \
                        found["status"] == taskstate.CANCELLED:
                    live = self.kept.live()
                    if live:
                        self.lies.append((run, live))
            time.sleep(0.05)

    def wait(self, word, secs=60):
        end = time.monotonic() + secs
        while time.monotonic() < end:
            try:
                lines = self.notes.read_text(encoding="utf-8").split(NL)
            except OSError:
                lines = []
            if any(x.startswith(word + " ") for x in lines):
                return
            time.sleep(0.05)
        raise AssertionError("never noted " + word)

    def end(self):
        self.watching = False
        self.poller.join(5)
        assert not self.poller.is_alive()
        folder = tree.folder()
        if folder.is_dir():
            for path in folder.glob("*.tree.json"):
                tree.kill(path.name[:-len(".tree.json")])
        self.noted()
        self.legs()
        for pid in list(self.kept.born):
            self.kept.put_down(pid)
        end = time.monotonic() + 10
        while time.monotonic() < end and self.kept.live():
            time.sleep(0.05)
        assert self.kept.live() == []


@pytest.fixture
def stop_legs(tmp_path, monkeypatch):
    boot = tmp_path / "boot.py"
    boot.write_text(BOOT, encoding="utf-8")
    monkeypatch.setattr(door, "LAUNCH", [sys.executable, str(boot),
                                         str(tmp_path / "runs")])
    monkeypatch.setenv("PYTHONPATH", str(REPO))
    monkeypatch.delenv(events.ON, raising=False)
    events._KNOWN.clear()
    notes = tmp_path / "notes.txt"
    notes.write_text("", encoding="utf-8")
    watched = Watched(notes)
    yield tmp_path, watched
    watched.end()


def slow_flow(tmp_path, monkeypatch, watched):
    gate = tmp_path / "gate.py"
    gate.write_text(GATE, encoding="utf-8")
    a_flow(tmp_path, monkeypatch, "f", [("a", [
        "gates:", "  - gate: command",
        "    command: " + json.dumps([sys.executable, str(gate),
                                      str(watched.notes)])]), ("b", [])],
        tail=fake({"a.md": ["done a"], "b.md": ["done b"]}))
    place = tmp_path / "place"
    place.mkdir()
    return place


def test_a_cancel_ends_a_working_leg_s_tree_orphan_included(stop_legs,
                                                            monkeypatch):
    tmp_path, watched = stop_legs
    place = slow_flow(tmp_path, monkeypatch, watched)
    got = door.start("f", place=place, detached=True)
    watched.runs.append(got["run"])
    watched.wait("ready")
    [orphan] = watched.noted("orphan")
    assert orphan in tree.members(got["run"])
    asked = time.monotonic()
    found = door.cancel(got["run"])
    took = time.monotonic() - asked
    assert (found["status"], found["proof"]) == (taskstate.CANCELLED,
                                                 OWNS_BY), found
    assert took < 5
    # the leg wrote its own end, so nothing was ended from outside
    assert tree.ended(got["run"])["proof"] == OWNS_BY
    assert not leg_stub.up(orphan)
    assert tree.empty(got["run"]) is True
    assert door.in_progress(place) is None
    assert not door.hold_path(place).exists()
    assert watched.lies == []


def test_an_answer_leg_held_before_it_begins_is_gone_before_the_run_is_cancelled(
        stop_legs, monkeypatch):
    tmp_path, watched = stop_legs
    said = asks_then_answers(tmp_path, monkeypatch)
    place = tmp_path / "place"
    place.mkdir()
    got = door.start("f", place=place)
    run = got["run"]
    watched.runs.append(run)
    assert door.status(run)["status"] == taskstate.INPUT
    said.write_text("done b" + NL, encoding="utf-8")
    hold = tmp_path / "hold"
    monkeypatch.setenv("LEG_HOLD", str(hold))
    then = door.answer(run, "answer", "blue", detached=True)
    watched.legs()
    watched.kept.see(then["pid"])
    end = time.monotonic() + 30
    while not Path(str(hold) + ".seen").exists():
        assert time.monotonic() < end
        time.sleep(0.05)
    assert door.pending(run) == then["leg"]
    out = {}
    canceller = threading.Thread(
        target=lambda: out.update(found=door.cancel(run)), daemon=True)
    canceller.start()
    end = time.monotonic() + 10
    while stopping.held(run) is None:
        assert time.monotonic() < end
        time.sleep(0.05)
    time.sleep(1)
    assert canceller.is_alive()
    assert door.looked(run)["status"] != taskstate.CANCELLED
    hold.write_text("go", encoding="utf-8")
    canceller.join(30)
    assert out["found"]["status"] == taskstate.CANCELLED
    assert not (Path(runs_state.RUNS) / then["leg"]).exists()
    assert watched.kept.gone([then["pid"]])
    with pytest.raises(ValueError):
        door.answer(run, "answer", "blue")
    with pytest.raises(ValueError):
        door.resume(run)
    assert watched.lies == []


def test_a_fanned_leg_is_cancelled_once_every_worker_and_orphan_is_gone(
        tmp_path):
    leg = leg_stub.Leg(tmp_path, "listen fan orphans")
    watched = Watched(leg.notes)
    try:
        leg.wait("ready", 60)
        pid = leg.proc.pid
        door.write_leg(leg.leg, {"pid": pid, "born": tree.born(pid),
                                 "argv": ["f"]})
        watched.runs.append(leg.leg)
        orphans = leg.pids("orphan")
        assert len(orphans) == 2 and len(leg.pids("worker")) == 2
        found = door.cancel(leg.leg)
        assert (found["status"], found["proof"]) == (taskstate.CANCELLED,
                                                     OWNS_BY), found
        assert leg.proc.wait(10) == 130, leg.said()
        assert not [p for p in leg.pids() if leg_stub.up(p)]
        assert watched.lies == [] and leg.lies == []
    finally:
        try:
            watched.end()
        finally:
            leg.end()


def started_then_killed(tmp_path, monkeypatch, watched):
    """-> the run of a verb-started leg killed in its gate, its gate and
    orphan up when it was killed."""
    place = slow_flow(tmp_path, monkeypatch, watched)
    got = door.start("f", place=place, detached=True)
    run = got["run"]
    watched.runs.append(run)
    watched.wait("ready")
    assert len(watched.noted("orphan")) == 1
    pid = tree.registered(run)["pid"]
    leg_stub.put_down(pid)
    end = time.monotonic() + 15
    while time.monotonic() < end and leg_stub.up(pid):
        time.sleep(0.05)
    assert not leg_stub.up(pid)
    return run


def readies(watched):
    try:
        lines = watched.notes.read_text(encoding="utf-8").split(NL)
    except OSError:
        return 0
    return len([x for x in lines if x.startswith("ready ")])


def test_a_run_whose_leg_died_is_cancelled_once_its_tree_is_gone(
        stop_legs, monkeypatch):
    tmp_path, watched = stop_legs
    run = started_then_killed(tmp_path, monkeypatch, watched)
    found = door.cancel(run)
    assert (found["status"], found["proof"]) == (taskstate.CANCELLED,
                                                 OWNS_BY), found
    assert not [p for p in watched.noted() if leg_stub.up(p)]
    assert watched.lies == []


def test_a_dead_leg_s_run_resumed_is_cancelled_with_both_legs_gone(
        stop_legs, monkeypatch):
    tmp_path, watched = stop_legs
    run = started_then_killed(tmp_path, monkeypatch, watched)
    then = door.resume(run, detached=True)
    watched.legs()
    watched.kept.see(then["pid"])
    end = time.monotonic() + 60
    while readies(watched) < 2:
        assert time.monotonic() < end, door.status(run)
        time.sleep(0.05)
    found = door.cancel(run)
    assert (found["status"], found["proof"]) == (taskstate.CANCELLED,
                                                 OWNS_BY), found
    assert found["leg"] == then["leg"]
    assert not [p for p in watched.noted() if leg_stub.up(p)]
    assert tree.ended(then["leg"]) is not None
    # the end is the leg's last write, a moment before its process exits
    assert watched.kept.gone([then["pid"]])
    assert watched.lies == []


def real_leg(tmp_path, watched, env=None):
    leg = test_real_leg_tree.RealLeg(tmp_path, env=env)
    watched.notes = leg.notes
    watched.runs.append(test_real_leg_tree.RUN)
    return leg


@pytest.fixture
def no_verb(tmp_path):
    notes = tmp_path / "gate-pids.txt"
    watched = Watched(notes)
    started = []

    def start(env=None):
        leg = real_leg(tmp_path, watched, env)
        started.append(leg)
        return leg

    yield start, watched
    try:
        watched.end()
    finally:
        for leg in started:
            leg.end()


def test_a_leg_no_verb_started_is_cancelled_by_its_tree(no_verb):
    start, watched = no_verb
    leg = start()
    gate = leg.wait_for_gate()
    run = test_real_leg_tree.RUN
    assert door.leg_of(Path(runs_state.RUNS) / run) == {}
    found = door.cancel(run)
    assert (found["status"], found["proof"]) == (taskstate.CANCELLED,
                                                 OWNS_BY), found
    assert not leg_stub.up(gate)
    assert leg.proc.wait(10) is not None
    assert watched.lies == []


def test_a_leg_whose_registration_is_gone_is_never_called_cancelled(
        no_verb, monkeypatch):
    start, watched = no_verb
    monkeypatch.setattr(stopping, "ASKED_WAIT", 1)
    monkeypatch.setattr(stopping, "KILLED_WAIT", 1)
    leg = start(env={"LEG_DEAF": "1", "AGENTWEFT_ASKED_WAIT": "1"})
    leg.wait_for_gate()
    run = test_real_leg_tree.RUN
    watched.legs()
    tree.registration(run).unlink()
    with pytest.raises(door.StillRuns, match="still runs"):
        door.cancel(run)
    assert door.looked(run)["status"] != taskstate.CANCELLED
    assert watched.lies == []


def test_a_leg_killing_its_tree_at_its_deadline_lets_no_thread_go_on(
        monkeypatch):
    got = {}

    class Exited(Exception):
        pass

    def tried():
        for name in ("LAST", "BIRTH"):
            lock = getattr(stopping, name)
            got[name] = lock.acquire(blocking=False)
            if got[name]:
                lock.release()

    def kill(leg, said=None):
        # the kill wakes the thread that waited on a call: it tries to go on
        other = threading.Thread(target=tried)
        other.start()
        other.join()

    def exit_(code):
        raise Exited(code)

    monkeypatch.setattr(tree, "owned", lambda: "f-20261203-150000")
    monkeypatch.setattr(tree, "kill", kill)
    monkeypatch.setattr(stopping.os, "_exit", exit_)
    with pytest.raises(Exited):
        stopping.escalate()
    assert got == {"LAST": False, "BIRTH": False}


def test_a_canceller_killed_while_it_settles_leaves_status_to_settle(no_verb):
    start, watched = no_verb
    leg = start(env={"LEG_DEAF": "1", "AGENTWEFT_ASKED_WAIT": "1"})
    gate = leg.wait_for_gate()
    run = test_real_leg_tree.RUN
    stopping.stop_run(run, "operator:cli")
    assert leg.proc.wait(30) not in (0, None)
    end = time.monotonic() + 15
    while time.monotonic() < end and leg_stub.up(gate):
        time.sleep(0.05)
    assert not leg_stub.up(gate)
    # what a canceller killed inside `settle` leaves: its lock, its pid gone
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait(10)
    lock = Path(runs_state.RUNS) / door.LEGS / (run + ".settling")
    lock.write_text(str(gone.pid), encoding="utf-8")
    found = door.status(run)
    assert (found["status"], found.get("proof")) == (taskstate.CANCELLED,
                                                     OWNS_BY), found
    assert watched.lies == []


def test_a_canceller_killed_after_its_ask_leaves_status_to_settle(no_verb):
    start, watched = no_verb
    leg = start(env={"LEG_DEAF": "1", "AGENTWEFT_ASKED_WAIT": "1"})
    gate = leg.wait_for_gate()
    run = test_real_leg_tree.RUN
    tmp_path = leg.notes.parent
    env = dict(os.environ, PYTHONPATH=str(leg_stub.REPO))
    env.pop("AGENTWEFT_ASKED_WAIT", None)
    flags = leg_stub.NO_WINDOW if sys.platform == "win32" else 0
    canceller = subprocess.Popen(
        [sys.executable, str(tmp_path / "boot.py"), str(tmp_path / "runs"),
         "cancel", run], env=env, cwd=str(tmp_path),
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, creationflags=flags)
    try:
        end = time.monotonic() + 30
        while stopping.held(run) is None:
            assert time.monotonic() < end and canceller.poll() is None
            time.sleep(0.02)
    finally:
        canceller.kill()
        canceller.wait(10)
    assert leg.proc.wait(30) not in (0, None)
    end = time.monotonic() + 15
    while time.monotonic() < end and leg_stub.up(gate):
        time.sleep(0.05)
    assert not leg_stub.up(gate)
    found = door.status(run)
    assert (found["status"], found["proof"]) == (taskstate.CANCELLED,
                                                 OWNS_BY), found
    with pytest.raises(door.Ended) as again:
        door.cancel(run)
    assert again.value.found == door.status(run)
    assert watched.lies == []
