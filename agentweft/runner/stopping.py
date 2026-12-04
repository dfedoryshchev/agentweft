"""a leg stops itself when it is asked to.

`cancel` (runner/door.py) asks by writing `runs/.legs/<leg id>.cancel`; a
leg listens for that file from its first moment, on every face, so a leg
no verb started (no pid kept for it) is asked the same way. on POSIX a
SIGTERM asks too.

asked, the leg sets `STOP`, one flag for the whole process. from then on
no process is started (`tree.run` raises `Asked` instead), and every call
waiting on one, in any thread, ends its process tree and raises `Asked`
within one poll; `Asked` is a KeyboardInterrupt, so the run saves its stop
as interrupted, as a ctrl-c does. the main thread is also interrupted, as
a nudge; nothing depends on it.
"""
import json
import os
import threading
import time
from pathlib import Path

from . import state

EVERY = 0.2
LISTENING = {}
STOP = threading.Event()
# held while a process is started, and while STOP is set, so no process is
# born after STOP reads set
BIRTH = threading.Lock()


class Asked(KeyboardInterrupt):
    """the leg was asked to stop."""


def halt():
    with BIRTH:
        STOP.set()


def check():
    """raises Asked once the leg was asked to stop."""
    if STOP.is_set():
        raise Asked()


def path(leg):
    return Path(state.RUNS) / ".legs" / (str(leg) + ".cancel")


def asked(leg):
    return path(leg).exists()


def ask(leg, by):
    p = path(leg)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(str(by), encoding="utf-8")


def wait_of(name, default):
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return default


# how long a leg asked to stop is given to end its calls and save its stop
# before its tree is killed, from the ask's own stamp; and how long after a
# hard end it is given to be gone
ASKED_WAIT = wait_of("AGENTWEFT_ASKED_WAIT", 30)
KILLED_WAIT = wait_of("AGENTWEFT_KILLED_WAIT", 10)


def run_path(run):
    """the ask that stops every leg of the run named by its first leg's id,
    and keeps any more from starting."""
    return Path(state.RUNS) / ".legs" / (str(run) + ".stop")


def stop_run(run, by):
    """-> the ask standing for `run`, made now unless one stands already: a
    second ask keeps the first's stamp, so it does not move the deadline."""
    p = run_path(run)
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(p, "x", encoding="utf-8") as f:
            f.write(json.dumps({"by": str(by), "at": time.time()}))
    except FileExistsError:
        pass
    return held(run)


def held(run):
    """-> the ask standing for `run` ({by, at}), None when none does. one
    that cannot be read still stands, stamped by its file."""
    p = run_path(run)
    try:
        raw = p.read_text(encoding="utf-8")
        stamp = p.stat().st_mtime
    except OSError:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        data = {}
    at = data.get("at")
    return {"by": str(data.get("by") or "?"),
            "at": at if isinstance(at, (int, float)) else stamp}


def asked_at(leg, run):
    """-> when the ask this leg heard was made, None when none stands."""
    found = held(run) if run else None
    if found:
        return found["at"]
    try:
        return path(leg).stat().st_mtime
    except OSError:
        return None


TIMER = []


def arm(at):
    """the leg's own deadline: `ASKED_WAIT` after the ask, a process still up
    kills its own tree, with no canceller needed for it."""
    while TIMER:
        TIMER.pop().cancel()
    t = threading.Timer(max(0.0, at + ASKED_WAIT - time.time()), escalate)
    t.daemon = True
    TIMER.append(t)
    t.start()


def escalate():
    from . import tree

    leg = tree.owned()
    if leg is None:
        return
    tree.kill(leg, said=tree.OWNED.get("said"))
    os._exit(1)


def listen(leg, run=None):
    """from now until `quiet`, a cancel asked of `leg`, or a stop asked of
    the run it belongs to, stops this process."""
    import _thread

    quiet()
    done = threading.Event()
    LISTENING[leg] = done
    where = [path(leg)] + ([run_path(run)] if run else [])

    def watch():
        while not done.wait(EVERY):
            if SIGNALLED or any(p.exists() for p in where):
                if not done.is_set():
                    halt()
                    at = None if SIGNALLED else asked_at(leg, run)
                    arm(at if at is not None else time.time())
                    _thread.interrupt_main()
                return

    t = threading.Thread(target=watch, name="agentweft-cancel-" + str(leg))
    t.daemon = True
    t.start()
    if os.name != "nt" and threading.current_thread() is \
            threading.main_thread():
        import signal

        BEFORE.append(signal.signal(signal.SIGTERM, terminated))


BEFORE = []
SIGNALLED = []


def terminated(signum, frame):
    """a SIGTERM asks the leg to stop. a handler runs on the main thread
    between two of its steps, maybe while that thread holds BIRTH to start
    a process, so it takes no lock: it leaves a mark, and the listener's
    next poll stops the leg."""
    SIGNALLED.append(signum)


def ended():
    """the leg's last act, on any end: a leg that was asked to stop is saved
    as interrupted if its record still says running (a stop heard in a
    step that swallowed it, the retro's, still ends the run as asked), what
    is left of its tree is ended and its proof written (`tree.close`), then
    it stops listening."""
    from . import tree

    if STOP.is_set():
        for leg in list(LISTENING):
            saved(leg)
    tree.close()
    quiet()


def saved(leg):
    """the record of `leg`, while it says the run is still running, saved as
    stopped by the operator's ask. a run that finished stays finished: the
    ask came after its work, its result and its handoff were saved."""
    from . import manifest, stops

    record = manifest.load(Path(state.RUNS) / str(leg))
    if record is None or record.data.get("state") != manifest.RUNNING:
        return
    at = next((s.get("step") for s in record.data.get("steps") or []
               if s.get("state") not in manifest.DONE), None)
    record.data["state"] = manifest.STOPPED
    record.data["stopped"] = {"step": at, "cause": stops.INTERRUPT,
                              "why": "asked to stop"}
    record.data["outcome"] = stops.outcome(stops.INTERRUPT)
    record.save()


def quiet():
    for leg in list(LISTENING):
        LISTENING.pop(leg).set()
    while BEFORE:
        import signal

        signal.signal(signal.SIGTERM, BEFORE.pop())
    while TIMER:
        TIMER.pop().cancel()
    del SIGNALLED[:]
    STOP.clear()
