"""a leg begin starts owns its tree from before its first step, writes the
proof it was empty at its end, and kills its own tree at the deadline when
it does not stop: a real `agentweft` leg on the fake provider, in a process
of its own (the test process owns no tree), whose one step waits in a gate
command that sleeps."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.runner import begin, stopping, stops, tree

import leg_stub

NL = chr(10)
RUN = "f-2026-12-03-150000"
# the leg's stand-in for a call that never hears the ask: nothing in it
# raises the stop and the main thread is never nudged, so only the deadline
# can end it
BOOT = NL.join([
    "import os, sys",
    "from pathlib import Path",
    "from agentweft.runner import state",
    "state.RUNS = Path(sys.argv.pop(1))",
    "if os.environ.get('LEG_DEAF'):",
    "    import _thread",
    "    from agentweft.runner import stopping",
    "    stopping.check = lambda: None",
    "    _thread.interrupt_main = lambda *a: None",
    "from agentweft.runner.cli import entrypoint",
    "sys.exit(entrypoint())",
    ""])


class RealLeg(object):
    def __init__(self, tmp_path, env=None):
        flows = tmp_path / "flows" / "f"
        flows.mkdir(parents=True)
        self.notes = tmp_path / "gate-pids.txt"
        gate = NL.join([
            "import os, time",
            "with open(" + repr(str(self.notes)) + ", 'a') as f:",
            "    f.write(str(os.getpid()) + chr(10))",
            "time.sleep(120)"])
        (flows / "a.md").write_text("you are a." + NL, encoding="utf-8")
        (flows / "flow.yaml").write_text(NL.join([
            "name: f", "steps:", "  - role: a", "    prompt: a.md",
            "    gates:", "      - gate: command",
            "        command: " + json.dumps([sys.executable, "-c", gate]),
            "provider:", "  provider: fake", "  replies:",
            "    a.md:", "      - " + json.dumps("done a"), ""]),
            encoding="utf-8")
        place = tmp_path / "place"
        place.mkdir()
        boot = tmp_path / "boot.py"
        boot.write_text(BOOT, encoding="utf-8")
        e = dict(os.environ, PYTHONPATH=str(leg_stub.REPO))
        e[begin.RUN_ID] = RUN
        e.update(env or {})
        kw = {}
        if sys.platform == "win32":
            kw["creationflags"] = leg_stub.NO_WINDOW | leg_stub.NEW_GROUP
        else:
            # a leg a verb starts leads a session of its own
            kw["start_new_session"] = True
        self.out = tmp_path / "leg.out"
        self.held = open(self.out, "wb")
        self.proc = subprocess.Popen(
            [sys.executable, str(boot), str(tmp_path / "runs"), "f",
             "--force", "--workdir", str(place)], cwd=str(tmp_path), env=e,
            stdin=subprocess.DEVNULL, stdout=self.held,
            stderr=subprocess.STDOUT, **kw)

    def said(self):
        try:
            return self.out.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def gates(self):
        try:
            raw = self.notes.read_text(encoding="utf-8")
        except OSError:
            return []
        return [int(p) for p in raw.split() if p.isdigit()]

    def wait_for_gate(self, secs=60):
        end = time.monotonic() + secs
        while time.monotonic() < end:
            if self.gates():
                return self.gates()[0]
            if self.proc.poll() is not None:
                break
            time.sleep(0.1)
        raise AssertionError("the gate never ran: " + self.said())

    def end(self):
        if self.proc.poll() is None:
            tree.kill(RUN)
            self.proc.kill()
            self.proc.wait(10)
        self.held.close()
        for pid in self.gates():
            leg_stub.put_down(pid)
        end = time.monotonic() + 10
        while time.monotonic() < end and [
                p for p in self.gates() if leg_stub.up(p)]:
            time.sleep(0.05)
        assert not [p for p in self.gates() if leg_stub.up(p)]


@pytest.fixture
def real_leg(tmp_path):
    started = []

    def start(**kw):
        leg = RealLeg(tmp_path, **kw)
        started.append(leg)
        return leg

    yield start
    for leg in started:
        leg.end()


OWNS_BY = tree.JOB if sys.platform == "win32" else tree.SESSION


def test_a_begun_leg_owns_its_tree_before_its_first_step_and_proves_it_empty(
        real_leg, tmp_path):
    leg = real_leg()
    gate = leg.wait_for_gate()
    said = tree.registered(RUN)
    assert said is not None, leg.said()
    assert (said["kind"], said["pid"], said["run"]) == (OWNS_BY,
                                                       leg.proc.pid, RUN)
    assert gate in tree.members(RUN)
    stopping.stop_run(RUN, "operator:cli")
    assert leg.proc.wait(30) == stops.EXIT_INTERRUPT, leg.said()
    proof = tree.ended(RUN)
    assert proof is not None and proof["proof"] == OWNS_BY, leg.said()
    assert not leg_stub.up(gate)
    assert tree.empty(RUN) is True


def test_a_begun_leg_that_does_not_stop_kills_its_tree_at_its_deadline(
        real_leg, tmp_path):
    leg = real_leg(env={"LEG_DEAF": "1", "AGENTWEFT_ASKED_WAIT": "1"})
    gate = leg.wait_for_gate()
    asked = time.monotonic()
    stopping.stop_run(RUN, "operator:cli")
    code = leg.proc.wait(30)
    took = time.monotonic() - asked
    assert code not in (0, stops.EXIT_INTERRUPT), leg.said()
    assert 0.8 < took < 20
    end = time.monotonic() + 10
    while time.monotonic() < end and leg_stub.up(gate):
        time.sleep(0.05)
    assert not leg_stub.up(gate)
    assert tree.ended(RUN) is None
    assert tree.empty(RUN) is True
