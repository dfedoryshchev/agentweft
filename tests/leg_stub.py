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
# code that names `born(pid)`, the start time a noted pid is written with,
# and `put(path, line)`, the one way a stub process appends a note
BORN = ("import sys\n"
        "sys.path.insert(0, %r)\n"
        "sys.path.insert(0, %r)\n"
        "from leg_stub import put\n"
        "try:\n"
        "    from agentweft.runner.tree import born\n"
        "except Exception:\n"
        "    born = lambda pid: None\n"
        % (str(Path(__file__).resolve().parents[1]),
           str(Path(__file__).resolve().parent)))


def put(path, line):
    """append `line` to `path` so that no other process appending at the
    same moment can overwrite it."""
    data = line.encode("utf-8")
    if sys.platform != "win32":
        with open(path, "ab") as f:
            f.write(data)
        return
    # a python append on windows seeks to the end and then writes, so two
    # processes appending at once can land on one offset and one line is
    # lost; a handle opened for FILE_APPEND_DATA alone has every write put
    # at the end by the system
    import ctypes
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD,
                              wintypes.DWORD, ctypes.c_void_p,
                              wintypes.DWORD, wintypes.DWORD,
                              wintypes.HANDLE]
    k.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_char_p, wintypes.DWORD,
                            ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = k.CreateFileW(str(path), 0x0004, 0x0007, None, 4, 0x80, None)
    if handle is None or handle == wintypes.HANDLE(-1).value:
        raise OSError(ctypes.get_last_error(), "cannot open " + str(path))
    try:
        wrote = wintypes.DWORD(0)
        if not k.WriteFile(handle, data, len(data), ctypes.byref(wrote),
                           None) or wrote.value != len(data):
            raise OSError(ctypes.get_last_error(),
                          "cannot append to " + str(path))
    finally:
        k.CloseHandle(handle)


def note(notes, what, pid):
    from agentweft.runner import tree

    when = tree.born(pid) if pid > 0 else None
    put(notes, what + " " + str(pid) + (" " + when if when else "") + "\n")


def noted(text, words=("leg", "orphan", "worker"), word=None):
    """-> [(pid, born or None)] of the `name pid [born]` lines in `text`
    whose name is one of `words` (any name when None; `word` alone when
    given)."""
    out = []
    for line in text.split("\n"):
        parts = line.split(None, 2)
        if len(parts) >= 2 and parts[1].isdigit() and int(parts[1]) > 0 \
                and (words is None or parts[0] in words) \
                and (word is None or parts[0] == word):
            out.append((int(parts[1]),
                        parts[2].strip() if len(parts) == 3 else None))
    return out


def noted_in(path, word=None):
    """-> noted() of the file at `path`, any name, [] when it cannot be
    read."""
    try:
        return noted(Path(path).read_text(encoding="utf-8"), words=None,
                     word=word)
    except OSError:
        return []


def noting_gate(notes):
    """-> the code of a gate command that notes `gate <pid> <born>` in
    `notes` and sleeps."""
    return (BORN + "import os, time\n"
            "put(%r, 'gate %%d %%s\\n'"
            " %% (os.getpid(), born(os.getpid()) or ''))\n"
            "time.sleep(120)\n" % str(notes))


def spawner(notes, sleepers):
    """-> argv of a python that starts `sleepers` sleeping children, notes
    them, and then sleeps itself."""
    code = (BORN + "import subprocess, time\n"
            "for i in range(%d):\n"
            "    p = subprocess.Popen([sys.executable, '-c', %r],"
            " creationflags=%d)\n"
            "    put(%r, 'worker %%d %%s\\n'"
            " %% (p.pid, born(p.pid) or ''))\n"
            "time.sleep(120)\n" % (sleepers, SLEEPER, NO_WINDOW, notes))
    return [sys.executable, "-c", code]


def orphaner(notes):
    """-> argv of a python that starts a sleeping grandchild, notes it with
    whether it has a console window, and exits, so the grandchild is an
    orphan."""
    grand = (BORN + "import ctypes, time\n"
             "w = ctypes.windll.kernel32.GetConsoleWindow()"
             " if sys.platform == 'win32' else 0\n"
             "put(%r, 'window ' + str(w) + '\\n')\n"
             "time.sleep(120)\n" % notes)
    code = (BORN + "import subprocess\n"
            "p = subprocess.Popen([sys.executable, '-c', %r],"
            " creationflags=%d)\n"
            "put(%r, 'orphan %%d %%s\\n'"
            " %% (p.pid, born(p.pid) or ''))\n"
            % (grand, NO_WINDOW, notes))
    return [sys.executable, "-c", code]


WAIT_LIMIT = 600


def wait_for(notes, word, n=1, secs=WAIT_LIMIT):
    """wait until `notes` holds `n` lines of `word`. past `secs`, far beyond
    any test's own wait on a leg, the stub notes `never <word>`, says so on
    stderr and ends its whole process with exit 3, from any thread: a ready
    thread that only raised would die with no word to the test."""
    end = time.monotonic() + secs
    while time.monotonic() < end:
        try:
            lines = Path(notes).read_text(encoding="utf-8").split("\n")
        except OSError:
            lines = []
        if len([x for x in lines if x.startswith(word + " ")]) >= n:
            return
        time.sleep(0.05)
    said = "never " + word + " " + str(n) + " after " + str(secs) + "s\n"
    try:
        put(notes, said)
    finally:
        sys.stderr.write("leg_stub: " + said)
        sys.stderr.flush()
        os._exit(3)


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
        subprocess.run(orphaner(notes), creationflags=NO_WINDOW,
                       timeout=WAIT_LIMIT)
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
    child = (BORN + "import subprocess\n"
             "p = subprocess.Popen([sys.executable, '-c', %r],"
             " creationflags=%d)\n"
             "put(%r, 'orphan %%d %%s\\n'"
             " %% (p.pid, born(p.pid) or ''))\n"
             % (SLEEPER, NO_WINDOW, notes))
    code = (BORN + "import os, subprocess, time\n"
            "subprocess.run([sys.executable, '-c', %r], creationflags=%d,"
            " timeout=%d)\n"
            "put(%r, 'worker %%d %%s\\n'"
            " %% (os.getpid(), born(os.getpid()) or ''))\n"
            "time.sleep(120)\n" % (child, NO_WINDOW, WAIT_LIMIT, notes))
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
        pass
    # an orphan that ended stays a zombie until init reads it, and the init
    # of a container may read it late
    try:
        raw = Path("/proc/%d/stat" % pid).read_text(encoding="utf-8",
                                                     errors="replace")
    except OSError:
        return not Path("/proc/self/stat").is_file()
    return raw[raw.rindex(")") + 2:].split()[0] not in ("Z", "X")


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


class Kept(object):
    """the processes a test saw, each by pid and the start time it was
    noted with or first read at; one is killed or counted only while that
    pid still runs the process born then. under parallel workers a pid freed
    by a process of ours can be taken by another worker's leg or anything on
    the machine."""

    def __init__(self):
        self.born = {}

    def see(self, pid, when=None):
        from agentweft.runner import tree

        # a leg about to start is kept with the pid of who starts it: the
        # test itself, which is not to be put down
        if not isinstance(pid, int) or pid <= 0 or pid == os.getpid():
            return
        if self.born.get(pid) is None:
            self.born[pid] = when or (None if pid in self.born
                                      else tree.born(pid))

    def ours(self, pid):
        from agentweft.runner import tree

        when = self.born.get(pid)
        return bool(when) and tree.alive(pid, when) is True and up(pid)

    def live(self, pids=None):
        return [p for p in (list(self.born) if pids is None else pids)
                if self.ours(p)]

    def put_down(self, pid):
        if self.ours(pid):
            put_down(pid)

    def gone(self, pids=None, secs=15):
        """whether none of `pids` (every one kept when None) runs the
        process kept for it, waited for up to `secs`."""
        end = time.monotonic() + secs
        while self.live(pids):
            if time.monotonic() >= end:
                return False
            time.sleep(0.05)
        return True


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
        self.kept = Kept()
        self.kept.see(self.proc.pid)
        self.poller = threading.Thread(target=self.poll, daemon=True)
        self.poller.start()

    def pids(self, word=None):
        out = []
        for pid, when in noted(self.notes.read_text(encoding="utf-8"),
                               word=word):
            self.kept.see(pid, when)
            out.append(pid)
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
                live = self.kept.live(self.pids())
            elif proof is not None:
                live = self.kept.live([p for p in self.pids()
                                       if p not in leg])
            else:
                live = []
            if live:
                self.lies.append(("empty" if empty else "ended", live))
            time.sleep(0.05)

    def all_gone(self, secs=10):
        end = time.monotonic() + secs
        while time.monotonic() < end:
            if not self.kept.live(self.pids()):
                return True
            time.sleep(0.05)
        return False

    def end(self):
        """kill what this test started and confirm none of it is left."""
        self.watching = False
        self.poller.join(5)
        from agentweft.runner import tree

        said = tree.registered(self.leg) or {}
        reaper = [said["reaper"]] if isinstance(said.get("reaper"), int) \
            else []
        for pid in reaper:
            self.kept.see(pid)
        pids = self.pids()
        tree.kill(self.leg)
        for pid in pids + [self.proc.pid] + reaper:
            self.kept.put_down(pid)
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            pass
        self.out.close()
        left = self.kept.live(self.pids())
        assert left == [], "left running: " + str(left)


if __name__ == "__main__":
    sys.exit(main())
