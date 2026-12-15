"""a leg's reaper ends the tree of its own leg, never that of a later leg
that took the same id: the reaper of a ledger leg killed alone is held
stopped while a new leg of that id claims the registration and notes a
call of its own, then let go. real processes, Linux only, no model."""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.runner import state, tree

import leg_stub

pytestmark = [
    pytest.mark.skipif(not sys.platform.startswith("linux"),
                       reason="a ledger leg and its reaper are read off"
                       " Linux's /proc here"),
    pytest.mark.usefixtures("operator_home_for_legs")]

LEG = "f-2026-12-14-090000"
NL = chr(10)
# a leg started from a terminal: not a session leader, so it owns its tree
# by a ledger, and each call it starts notes its group there
STUB = NL.join([
    "import os, subprocess, sys, time",
    "from pathlib import Path",
    "from agentweft.runner import state, tree",
    "runs, leg, notes = sys.argv[1:4]",
    "state.RUNS = Path(runs)",
    "kind = tree.own(leg, leg)",
    "p = tree.started([sys.executable, '-c', 'import time; time.sleep(120)'],",
    "                 subprocess.Popen, None, stdin=subprocess.DEVNULL,",
    "                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)",
    "tree.noted(p.pid)",
    "with open(notes, 'a', encoding='utf-8') as f:",
    "    f.write('kind %s' % kind + chr(10))",
    "    f.write('sleeper %d %s' % (p.pid, tree.born(p.pid)) + chr(10))",
    "    f.write('ready 0' + chr(10))",
    "time.sleep(120)",
    ""])


def running(pid, when):
    """-> whether `pid` is still the process born at `when` and not a
    zombie."""
    try:
        raw = (Path("/proc") / str(pid) / "stat").read_text(
            encoding="utf-8", errors="replace")
    except OSError:
        return False
    rest = raw[raw.rindex(")") + 2:].split()
    return rest[0] != "Z" and rest[19] == when


def wait_until(what, secs=30):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if what():
            return True
        time.sleep(0.05)
    return what()


class Stub(object):
    def __init__(self, tmp_path, name):
        script = tmp_path / "stub.py"
        script.write_text(STUB, encoding="utf-8")
        self.notes = tmp_path / ("notes-" + name + ".txt")
        self.notes.write_text("", encoding="utf-8")
        self.out = open(tmp_path / ("out-" + name + ".txt"), "wb")
        e = dict(os.environ, PYTHONPATH=str(leg_stub.REPO),
                 PYTHONDONTWRITEBYTECODE="1")
        self.proc = subprocess.Popen(
            [sys.executable, str(script), str(state.RUNS), LEG,
             str(self.notes)], env=e, stdin=subprocess.DEVNULL,
            stdout=self.out, stderr=subprocess.STDOUT, cwd=str(tmp_path))
        self.born = tree.born(self.proc.pid)

    def said(self):
        return self.notes.read_text(encoding="utf-8")

    def ready(self):
        if not wait_until(lambda: "ready 0" in self.said()):
            self.out.flush()
            raise AssertionError("the stub never got ready: " + Path(
                self.out.name).read_text(encoding="utf-8", errors="replace"))
        assert "kind " + tree.LEDGER in self.said()
        [(pid, when)] = leg_stub.noted(self.said(), words=("sleeper",))
        self.sleeper = (pid, when)
        assert wait_until(lambda: os.getpgid(pid) == pid, 10)
        said = tree.registered(LEG)
        assert said["pid"] == self.proc.pid
        self.reaper = (said["reaper"], tree.born(said["reaper"]))
        return self


def test_a_reaper_ends_its_own_leg_s_groups_and_not_a_later_leg_s_of_the_id(
        tmp_path):
    seen = []
    try:
        a = Stub(tmp_path, "a")
        seen.append(a)
        a.ready()
        reaper, reaper_born = a.reaper
        os.kill(reaper, signal.SIGSTOP)
        a.proc.kill()
        a.proc.wait(10)
        b = Stub(tmp_path, "b")
        seen.append(b)
        b.ready()
        os.kill(reaper, signal.SIGCONT)
        assert wait_until(lambda: not running(reaper, reaper_born)), \
            "the first leg's reaper never ended"
        # what the reaper ended, it ended before it exited
        a_sleeper = running(*a.sleeper)
        b_leg = b.proc.poll() is None and running(b.proc.pid, b.born)
        b_sleeper = running(*b.sleeper)
        assert (a_sleeper, b_leg, b_sleeper) == (False, True, True), (
            "first leg's call still runs: %s, later leg runs: %s, later"
            " leg's call runs: %s" % (a_sleeper, b_leg, b_sleeper))
    finally:
        for stub in seen:
            reaper = getattr(stub, "reaper", None)
            if reaper and running(*reaper):
                os.kill(reaper[0], signal.SIGCONT)
            sleeper = getattr(stub, "sleeper", None)
            if sleeper and running(*sleeper):
                os.killpg(sleeper[0], signal.SIGKILL)
            if stub.proc.poll() is None and running(stub.proc.pid,
                                                    stub.born):
                stub.proc.kill()
            stub.proc.wait(10)
            stub.out.close()
        for stub in seen:
            reaper = getattr(stub, "reaper", None)
            if reaper:
                wait_until(lambda: not running(*reaper), 10)
                if running(*reaper):
                    os.kill(reaper[0], signal.SIGKILL)
        left = [x for stub in seen
                for x in (getattr(stub, "sleeper", None),
                          getattr(stub, "reaper", None))
                if x and not wait_until(lambda: not running(*x), 10)]
        assert left == [], "left running: " + str(left)
