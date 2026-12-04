"""a test kills or counts only the processes it started: each pid it notes
is kept with its start time, and a pid that now reads another start time
(taken over by another process once ours ended) is neither killed at the
teardown nor counted as a process of the run. the stand-in for the reuse is
`tree.born` reading another start time for that pid."""
import subprocess
import sys
import time

import pytest

sys.path.insert(0, ".")
from agentweft.runner import door, taskstate, tree

import leg_stub

NL = chr(10)


@pytest.fixture
def stranger():
    """a sleeper this test did not note through any leg: the process a
    reused pid would name."""
    proc = subprocess.Popen([sys.executable, "-c", leg_stub.SLEEPER],
                            stdin=subprocess.DEVNULL,
                            creationflags=leg_stub.NO_WINDOW)
    yield proc
    proc.kill()
    proc.wait(10)


def reused(monkeypatch, pid):
    real = tree.born
    monkeypatch.setattr(tree, "born", lambda p: "another start" if p == pid
                        else real(p))


def test_a_pid_kept_with_another_start_time_is_not_ours(stranger):
    kept = leg_stub.Kept()
    kept.see(stranger.pid, "1")
    assert kept.live() == []
    kept.put_down(stranger.pid)
    assert leg_stub.up(stranger.pid)
    mine = leg_stub.Kept()
    mine.see(stranger.pid)
    assert mine.live() == [stranger.pid]


def test_gone_waits_out_a_process_of_ours_and_never_a_reused_pid(
        monkeypatch, stranger):
    kept = leg_stub.Kept()
    kept.see(stranger.pid)
    assert kept.gone([stranger.pid], secs=0.3) is False
    stranger.kill()
    assert kept.gone([stranger.pid], secs=10) is True
    other = subprocess.Popen([sys.executable, "-c", leg_stub.SLEEPER],
                             stdin=subprocess.DEVNULL,
                             creationflags=leg_stub.NO_WINDOW)
    try:
        kept.see(other.pid, "1")
        assert kept.gone([other.pid], secs=0.3) is True
        assert leg_stub.up(other.pid)
    finally:
        other.kill()
        other.wait(10)


def test_the_cancel_watch_neither_counts_nor_kills_a_reused_pid(
        tmp_path, monkeypatch, stranger):
    from test_door_stop import Watched

    notes = tmp_path / "notes.txt"
    notes.write_text("orphan " + str(stranger.pid) + NL, encoding="utf-8")
    watched = Watched(notes)
    try:
        assert watched.noted() == [stranger.pid]
        reused(monkeypatch, stranger.pid)
        monkeypatch.setattr(door, "looked", lambda run: {
            "status": taskstate.CANCELLED})
        watched.runs.append("f-2026-12-04-120000")
        time.sleep(0.5)
        assert watched.lies == []
    finally:
        watched.end()
    assert leg_stub.up(stranger.pid)


def test_a_stand_in_leg_s_teardown_leaves_a_reused_pid_alone(
        tmp_path, monkeypatch, stranger):
    leg = leg_stub.Leg(tmp_path, "idle")
    try:
        leg.wait("ready")
        with open(leg.notes, "a", encoding="utf-8") as f:
            f.write("worker " + str(stranger.pid) + NL)
        assert stranger.pid in leg.pids()
        reused(monkeypatch, stranger.pid)
    finally:
        leg.end()
    assert leg.lies == []
    assert leg_stub.up(stranger.pid)
