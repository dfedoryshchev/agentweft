"""a stand-in leg for the tree tests: a python process that owns its tree as
a leg does and then starts children the way a step, a gate or a fan-out
does. run as `python leg_stub.py <runs> <leg> <what> <notes>`; every pid it
starts is written to <notes> as `name pid` lines, so the test can see each
one gone. it calls no model and opens no network."""
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
SLEEPER = "import time; time.sleep(120)"


def note(notes, what, pid):
    with open(notes, "a", encoding="utf-8") as f:
        f.write(what + " " + str(pid) + "\n")
        f.flush()


def spawner(notes, sleepers):
    """-> argv of a python that starts `sleepers` sleeping children, notes
    them, and then sleeps itself."""
    code = ("import subprocess, sys, time\n"
            "for i in range(%d):\n"
            "    p = subprocess.Popen([sys.executable, '-c', %r],"
            " creationflags=%d)\n"
            "    open(%r, 'a').write('worker ' + str(p.pid) + '\\n')\n"
            "time.sleep(120)\n" % (sleepers, SLEEPER, NO_WINDOW, notes))
    return [sys.executable, "-c", code]


def orphaner(notes):
    """-> argv of a python that starts a sleeping grandchild, notes it with
    whether it has a console window, and exits, so the grandchild is an
    orphan."""
    grand = ("import ctypes, sys, time\n"
             "w = ctypes.windll.kernel32.GetConsoleWindow()"
             " if sys.platform == 'win32' else 0\n"
             "open(%r, 'a').write('window ' + str(w) + '\\n')\n"
             "time.sleep(120)\n" % notes)
    code = ("import subprocess, sys\n"
            "p = subprocess.Popen([sys.executable, '-c', %r],"
            " creationflags=%d)\n"
            "open(%r, 'a').write('orphan ' + str(p.pid) + '\\n')\n"
            % (grand, NO_WINDOW, notes))
    return [sys.executable, "-c", code]


def wait_for(notes, word, n=1, secs=20):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        try:
            lines = Path(notes).read_text(encoding="utf-8").split("\n")
        except OSError:
            lines = []
        if len([x for x in lines if x.startswith(word + " ")]) >= n:
            return
        time.sleep(0.05)
    raise SystemExit("never saw " + word)


def main():
    runs, leg, what, notes = sys.argv[1:5]
    from agentweft.runner import state, stopping, tree

    state.RUNS = Path(runs)
    if "listen" in what:
        stopping.listen(leg, os.environ.get("STUB_RUN") or leg)
    tree.own(leg, os.environ.get("STUB_RUN") or leg)
    note(notes, "leg", os.getpid())
    if "nudge" in what:
        return nudged_in_the_last_act(leg, notes)
    if "plain-orphan" in what:
        subprocess.run(orphaner(notes), creationflags=NO_WINDOW, timeout=30)
        wait_for(notes, "window")
    if "called-orphan" in what:
        from agentweft.providers import cli_provider

        def start():
            try:
                cli_provider.call(orphaner(notes) + ["--", "x"], timeout=120)
            except BaseException:
                pass
        threading.Thread(target=start, daemon=True).start()
        wait_for(notes, "window")
    if "gate" in what:
        from agentweft.guardrails.gates.base import captured

        threading.Thread(target=lambda: wait_for(notes, "worker", 2)
                         or note(notes, "ready", 0), daemon=True).start()
        try:
            captured(spawner(notes, 2), timeout=120)
        except KeyboardInterrupt:
            note(notes, "asked", 0)
            stopping.ended()
            return 130
    if "fan" in what:
        return fanned(notes, orphans="orphans" in what)
    if "deaf" in what:
        note(notes, "ready", 0)
        while True:
            try:
                time.sleep(0.05)
            except KeyboardInterrupt:
                pass
    if "close" in what:
        note(notes, "closing", 0)
        stopping.ended()
        return 0
    note(notes, "ready", 0)
    time.sleep(120)
    return 0


def nudged_in_the_last_act(leg, notes):
    """the leg is asked to stop while it lets its place go, its last act,
    and waits there past the listener's poll."""
    from agentweft.runner import door, stopping

    let_go = door.let_go

    def asked_meanwhile(name):
        stopping.ask(name, "operator:cli")
        end = time.monotonic() + 4 * stopping.EVERY + 0.5
        while time.monotonic() < end:
            time.sleep(0.05)
        let_go(name)
        note(notes, "let-go", 0)

    door.let_go = asked_meanwhile
    stopping.ended()
    return 130


def worker_with_orphan(notes):
    """-> argv of a python that starts a child which starts a sleeping
    grandchild and exits, so the grandchild is an orphan, then notes itself
    and sleeps, as a gate's command can."""
    child = ("import subprocess, sys\n"
             "p = subprocess.Popen([sys.executable, '-c', %r],"
             " creationflags=%d)\n"
             "open(%r, 'a').write('orphan ' + str(p.pid) + '\\n')\n"
             % (SLEEPER, NO_WINDOW, notes))
    code = ("import os, subprocess, sys, time\n"
            "subprocess.run([sys.executable, '-c', %r], creationflags=%d,"
            " timeout=30)\n"
            "open(%r, 'a').write('worker ' + str(os.getpid()) + '\\n')\n"
            "time.sleep(120)\n" % (child, NO_WINDOW, notes))
    return [sys.executable, "-c", code]


def fanned(notes, orphans=False):
    """a fanned step of three tasks, each a call whose process starts a
    sleeping child, the way a worker's cli starts its tools; with `orphans`
    two tasks, each a call whose process leaves an orphan."""
    from agentweft.runner import fan, fanout, handoff, stopping
    from agentweft.providers import cli_provider

    n = 2 if orphans else 3

    fan.hashes = lambda *a, **k: {}
    fan.check = lambda windows: ""

    class Run(object):
        fan = "work.md"
        workdir = None
        folder = None
        constraints = []
        questions = []
        produced = {}

        def role_for(self, step):
            return "worker"

        def width_for(self, step):
            return n

        def rulings(self):
            return []

        def step(self, step, previous=None, extra="", task=None):
            cli_provider.call(worker_with_orphan(notes) if orphans
                              else spawner(notes, 1), timeout=120)
            return handoff.Handoff("worker", "done " + str(task))

    plan = handoff.Handoff("planner", "\n".join(
        fan.TASK + " " + str(i) + "\n" + fan.FILES + "\n- f" + str(i)
        + ".py\n" for i in range(1, n + 1)))

    def ready():
        wait_for(notes, "worker", n)
        if orphans:
            wait_for(notes, "orphan", n)
        note(notes, "ready", 0)

    threading.Thread(target=ready, daemon=True).start()
    try:
        fanout.run_fanout(Run(), plan)
    except KeyboardInterrupt:
        note(notes, "asked", 0)
        stopping.ended()
        return 130
    note(notes, "finished", 0)
    return 0


REPO = Path(__file__).resolve().parents[1]
NEW_GROUP = 0x00000200


def up(pid):
    """-> whether the process `pid` runs."""
    if sys.platform == "win32":
        import ctypes

        k = ctypes.windll.kernel32
        handle = k.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(handle, ctypes.byref(code))
        k.CloseHandle(handle)
        return bool(ok) and code.value == 259
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        # a child of this test process that ended is a zombie until reaped
        done, _ = os.waitpid(pid, os.WNOHANG)
        return done == 0
    except ChildProcessError:
        return True


def put_down(pid):
    if sys.platform == "win32":
        import ctypes

        k = ctypes.windll.kernel32
        handle = k.OpenProcess(0x0001, False, pid)
        if handle:
            k.TerminateProcess(handle, 1)
            k.CloseHandle(handle)
        return
    import signal

    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass


class Leg(object):
    """one stand-in leg started for a test, with what it noted and a poller
    that fails the test if the leg's tree ever reads empty, or its end proof
    exists, while a process it noted still runs."""

    def __init__(self, tmp_path, what, leg="f-2026-12-03-120000", env=None,
                 session=True):
        from agentweft.runner import state

        self.leg = leg
        self.runs = Path(state.RUNS)
        self.notes = tmp_path / ("notes-" + leg + ".txt")
        self.notes.write_text("", encoding="utf-8")
        self.lies = []
        self.watching = True
        e = dict(os.environ, PYTHONPATH=str(REPO),
                 PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
        e.update(env or {})
        kw = {}
        if sys.platform == "win32":
            kw["creationflags"] = NO_WINDOW | NEW_GROUP
        elif session:
            kw["start_new_session"] = True
        self.out = open(tmp_path / ("out-" + leg + ".txt"), "wb")
        self.proc = subprocess.Popen(
            [sys.executable, str(Path(__file__)), str(self.runs), leg, what,
             str(self.notes)], env=e, stdin=subprocess.DEVNULL,
            stdout=self.out, stderr=subprocess.STDOUT, cwd=str(tmp_path),
            **kw)
        self.poller = threading.Thread(target=self.poll, daemon=True)
        self.poller.start()

    def pids(self, word=None):
        out = []
        for line in self.notes.read_text(encoding="utf-8").split("\n"):
            parts = line.split()
            if len(parts) == 2 and parts[1].isdigit() and int(parts[1]) > 0 \
                    and parts[0] in ("leg", "orphan", "worker") \
                    and (word is None or parts[0] == word):
                out.append(int(parts[1]))
        return out

    def saw(self, word):
        return any(line.startswith(word + " ") for line in
                   self.notes.read_text(encoding="utf-8").split("\n"))

    def wait(self, word, secs=30):
        end = time.monotonic() + secs
        while time.monotonic() < end:
            if self.saw(word):
                return
            if self.proc.poll() is not None and not self.saw(word):
                break
            time.sleep(0.05)
        raise AssertionError("the leg never noted " + word + ": "
                             + self.said())

    def said(self):
        self.out.flush()
        try:
            return (Path(self.out.name).read_text(encoding="utf-8",
                                                  errors="replace")[-3000:]
                    + " notes: " + self.notes.read_text(encoding="utf-8"))
        except OSError:
            return ""

    def poll(self):
        from agentweft.runner import tree

        while self.watching:
            empty = tree.empty(self.leg)
            proof = tree.proved(self.leg)
            leg = self.pids("leg")
            if empty is True:
                live = [p for p in self.pids() if up(p)]
            elif proof is not None:
                live = [p for p in self.pids() if p not in leg and up(p)]
            else:
                live = []
            if live:
                self.lies.append(("empty" if empty else "ended", live))
            time.sleep(0.05)

    def all_gone(self, secs=10):
        end = time.monotonic() + secs
        while time.monotonic() < end:
            if not [p for p in self.pids() if up(p)]:
                return True
            time.sleep(0.05)
        return False

    def end(self):
        """kill what this test started and confirm none of it is left."""
        self.watching = False
        self.poller.join(5)
        from agentweft.runner import tree

        said = tree.registered(self.leg) or {}
        tree.kill(self.leg)
        reaper = [said["reaper"]] if isinstance(said.get("reaper"), int) \
            else []
        for pid in self.pids() + [self.proc.pid] + reaper:
            if up(pid):
                put_down(pid)
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            pass
        self.out.close()
        left = [p for p in self.pids() if up(p)]
        assert left == [], "left running: " + str(left)


if __name__ == "__main__":
    sys.exit(main())
