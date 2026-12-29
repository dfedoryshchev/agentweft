"""when a settle's lock is taken, left or taken over from a writer that
died, and when a pid reads as running, held exactly: each case here kills a
mutant the door's own tests let through."""
import os
import subprocess
import sys
import threading
import time

import pytest

from agentweft.runner import door


def dead_pid():
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def test_a_free_lock_is_taken_and_holds_this_process_s_pid(tmp_path):
    lock = tmp_path / "run.settling"
    assert door.took(lock) is True
    assert lock.read_text(encoding="utf-8") == str(os.getpid())


def test_a_fresh_lock_a_running_process_holds_is_left(tmp_path):
    lock = tmp_path / "run.settling"
    lock.write_text(str(os.getpid()), encoding="utf-8")
    assert door.took(lock) is False
    assert lock.read_text(encoding="utf-8") == str(os.getpid())


@pytest.mark.parametrize("said", ["", "not a pid"])
def test_a_fresh_lock_naming_no_pid_is_left(tmp_path, said):
    lock = tmp_path / "run.settling"
    lock.write_text(said, encoding="utf-8")
    assert door.took(lock) is False
    assert lock.read_text(encoding="utf-8") == said


def test_a_lock_whose_writer_died_is_taken_over(tmp_path):
    lock = tmp_path / "run.settling"
    lock.write_text(" " + str(dead_pid()) + "\n", encoding="utf-8")
    assert door.took(lock) is True
    assert lock.read_text(encoding="utf-8") == str(os.getpid())


@pytest.mark.skipif(sys.platform != "win32",
                    reason="signal 0 only asks elsewhere")
def test_a_lock_s_writer_is_never_signalled_on_windows(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(door.os, "kill", lambda *a: sent.append(a))
    lock = tmp_path / "run.settling"
    lock.write_text(str(os.getpid()), encoding="utf-8")
    assert door.took(lock) is False
    lock.write_text(str(dead_pid()), encoding="utf-8")
    assert door.took(lock) is True
    assert sent == []


def test_a_lock_older_than_the_stale_age_is_taken_over(tmp_path):
    lock = tmp_path / "run.settling"
    lock.write_text(str(os.getpid()), encoding="utf-8")
    old = time.time() - door.SETTLE_STALE - 5
    os.utime(str(lock), (old, old))
    assert door.took(lock) is True
    assert lock.read_text(encoding="utf-8") == str(os.getpid())


def test_a_lock_that_cannot_be_read_is_left(tmp_path):
    lock = tmp_path / "run.settling"
    lock.mkdir()
    assert door.took(lock) is False
    assert lock.is_dir()


def test_a_pid_that_ended_but_was_not_reaped_does_not_run():
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    deadline = time.time() + 10
    while time.time() < deadline and door.alive(p.pid) is not False:
        time.sleep(0.05)
    assert door.alive(p.pid) is False
    p.wait()


@pytest.mark.parametrize("pid", [0, -1, "1", None])
def test_no_pid_cannot_be_told(pid):
    assert door.alive(pid) is None


def test_a_pid_that_runs_runs():
    assert door.alive(os.getpid()) is True


def test_a_stale_lock_that_cannot_be_removed_is_left(tmp_path, monkeypatch):
    import pathlib

    lock = tmp_path / "run.settling"
    lock.write_text(str(dead_pid()), encoding="utf-8")

    def refused(self, missing_ok=False):
        raise PermissionError(13, "Permission denied", str(self))

    monkeypatch.setattr(pathlib.Path, "unlink", refused)
    assert door.took(lock) is False


def test_a_pid_that_ended_and_was_reaped_does_not_run():
    assert door.alive(dead_pid()) is False


@pytest.mark.skipif(sys.platform == "win32", reason="windows runs no process 1")
def test_the_first_process_runs():
    assert door.alive(1) is True


@pytest.mark.skipif(sys.platform == "win32", reason="windows is asked for a"
                    " handle, never sent a signal")
def test_a_pid_this_user_may_not_signal_runs(monkeypatch):
    def refused(pid, sig):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(door.os, "kill", refused)
    assert door.alive(4321) is True


def test_of_two_that_find_a_settle_s_lock_stale_one_takes_it(
        tmp_path, monkeypatch):
    lock = tmp_path / "f-1.settling"
    lock.write_text("writing", encoding="utf-8")
    os.utime(lock, (0, 0))
    real, took, other = door.Path.unlink, [], []

    def unlink(self, *a, **kw):
        # the first has found the lock stale: a second comes before it has
        # removed it
        if self == lock and not other:
            other.append(threading.Thread(
                target=lambda: took.append(door.took(lock))))
            other[0].start()
            other[0].join(1)
        return real(self, *a, **kw)

    monkeypatch.setattr(door.Path, "unlink", unlink)
    took.append(door.took(lock))
    other[0].join(60)
    assert sorted(took) == [False, True]
