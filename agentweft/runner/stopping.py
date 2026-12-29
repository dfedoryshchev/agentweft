"""a leg stops itself when it is asked to.

`cancel` (runner/door.py) asks the run by writing `runs/.legs/<run>.stop`
(`stop_run`); a leg listens for that file, and for its own
`runs/.legs/<leg id>.cancel`, from its first moment, on every face, so a
leg no verb started (no pid kept for it) is asked the same way. on POSIX a
SIGTERM asks too.

asked, the leg sets `STOP`, one flag for the whole process. from then on
no process is started (`tree.run` raises `Asked` instead), and every call
waiting on one, in any thread, ends its process tree and raises `Asked`
within one poll; `Asked` is a KeyboardInterrupt, so the run saves its stop
as interrupted, as a ctrl-c does. the main thread is also interrupted, as
a nudge, never once the leg's last act (`ended`) has begun; nothing
depends on it, and once the leg has taken its stop (an `Asked` raised) the
nudge is let go where it lands (`nudged`), so the run's handoff and journal
line are written whole. an ask heard once every step has passed (`finishing`) is
not taken: the run writes its end and finishes.
"""
import contextlib
import json
import os
import threading
import time
from pathlib import Path

from . import state

EVERY = 0.2
LISTENING = {}
STOP = threading.Event()
# set as the leg's last act begins; under LAST, so no nudge is sent once it
# is set
ENDING = threading.Event()
LAST = threading.Lock()
# held while a process is started, and while STOP is set, so no process is
# born after STOP reads set
BIRTH = threading.Lock()
# set, under LAST, once every step has passed and the leg writes its end
FINISHING = threading.Event()
# set once the leg took its stop (an Asked was raised): the nudge after it is
# let go (`nudged`), so it never lands in the writing of the run's end
TAKEN = threading.Event()
LET_GO = []


class Asked(KeyboardInterrupt):
    """the leg was asked to stop."""

    def __init__(self, *args):
        KeyboardInterrupt.__init__(self, *args)
        TAKEN.set()


def nudged(signum, frame):
    """the main thread's interrupt while the leg listens: the listener's
    nudge, or a ctrl-c. once the leg has taken its stop, one is let go: the
    nudge sent with the ask can arrive after the stop was taken, while the
    run writes its handoff and journal line. any other is what it was
    before this was put in."""
    if TAKEN.is_set() and not LET_GO:
        LET_GO.append(signum)
        return
    before = INT_BEFORE[0] if INT_BEFORE else None
    import signal

    if before is signal.SIG_IGN:
        return
    if callable(before):
        return before(signum, frame)
    raise KeyboardInterrupt()


def halt():
    with BIRTH:
        STOP.set()


def check():
    """raises Asked once the leg was asked to stop."""
    if STOP.is_set():
        raise Asked()


def finishing():
    """every step of the leg has passed and it goes on to write its end (its
    handoff, acceptance checks and retro): an ask heard from now on is not
    taken, as `door.cancel` answers a run in its end that it is not
    cancelled. raises Asked when the leg was asked before this."""
    with LAST:
        if STOP.is_set():
            raise Asked()
        FINISHING.set()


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


HELD_TRIES = 25


def run_path(run):
    """the ask that stops every leg of the run named by its first leg's id,
    and keeps any more from starting."""
    return Path(state.RUNS) / ".legs" / (str(run) + ".stop")


def whole(f, path, text):
    """write `text` to `f`, a file just created at `path`; one the disk has
    no room for is taken away again: left empty, it would stand for what its
    maker was told could not be written."""
    try:
        f.write(text)
        f.flush()
    except OSError:
        # its close writes what is left again, and windows unlinks no file
        # that is open
        with contextlib.suppress(OSError):
            f.close()
        with contextlib.suppress(OSError):
            os.unlink(str(path))
        raise


def stop_run(run, by):
    """-> the ask standing for `run`, made now unless one stands already: a
    second ask keeps the first's stamp, so it does not move the deadline."""
    return ask_run(run, by)[0]


def ask_run(run, by):
    """-> (the ask standing for `run`, True when this call made it): the
    stamp is the same whichever call made it."""
    p = run_path(run)
    p.parent.mkdir(parents=True, exist_ok=True)
    made = False
    try:
        with open(p, "x", encoding="utf-8") as f:
            whole(f, p, json.dumps({"by": str(by), "at": time.time()}))
        made = True
    except FileExistsError:
        pass
    return held(run), made


def restamped(run, asked):
    """-> the ask `asked` standing for `run`, stamped again now when its
    stamp is ahead of the clock: it was made before the clock was set back,
    and its deadline would not come until the clock was past it again."""
    now = time.time()
    if asked is None or asked["at"] <= now:
        return asked
    asked = dict(asked, at=now)
    try:
        rewritten(run, asked)
    except OSError:
        pass
    return asked


def withdrawn(run):
    """take back the ask standing for `run`: for an ask its maker was told
    was not taken, so it holds no next leg off."""
    try:
        run_path(run).unlink()
    except OSError:
        pass


def held(run):
    """-> the ask standing for `run` ({by, at}, and `cancelled` once a run
    that never wrote a record was closed on it), None when none does. one
    that cannot be read still stands, stamped by its file: a file another
    program holds is tried again for a moment first."""
    from . import manifest

    p = run_path(run)
    raw = ""
    for tries in range(HELD_TRIES):
        try:
            with manifest.opened_shared(p) as f:
                raw = f.read().decode("utf-8", errors="replace")
            break
        except FileNotFoundError:
            return None
        except PermissionError:
            time.sleep(0.02)
        except OSError:
            break
    try:
        stamp = p.stat().st_mtime
    except FileNotFoundError:
        return None
    except OSError:
        stamp = time.time()
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        data = {}
    at = data.get("at")
    out = {"by": str(data.get("by") or "?"),
           "at": at if isinstance(at, (int, float)) else stamp}
    if isinstance(data.get("cancelled"), dict):
        out["cancelled"] = data["cancelled"]
    return out


def closed(run, said):
    """record on the standing ask of `run` that the run was closed on it:
    for a run whose first leg never wrote a record to say so."""
    asked = held(run)
    if asked is not None:
        rewritten(run, {"by": asked["by"], "at": asked["at"],
                        "cancelled": said})


def rewritten(run, asked):
    from .manifest import replaced, writer_tmp

    p = run_path(run)
    fresh = writer_tmp(p)
    try:
        fresh.write_text(json.dumps(asked), encoding="utf-8")
        replaced(fresh, p)
    finally:
        if fresh.exists():
            fresh.unlink()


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
    # an ask made before the clock was set back is stamped ahead of it
    left = min(at + ASKED_WAIT - time.time(), ASKED_WAIT)
    t = threading.Timer(max(0.0, left), escalate)
    t.daemon = True
    TIMER.append(t)
    t.start()


def escalate():
    from . import tree

    leg = tree.owned()
    if leg is None:
        return
    # never let go: the kill wakes the thread that waited on a call, and it
    # must not start another or write the leg's end before the exit
    with LAST, BIRTH:
        tree.kill(leg, said=tree.OWNED.get("said"))
        os._exit(1)


def listen(leg, run=None):
    """from now until `quiet`, a cancel asked of `leg`, or a stop asked of
    the run it belongs to, stops this process."""
    import _thread

    # loaded now, not in `ended`: the nudge to the main thread can land
    # while `ended` runs, and a slow first import there widens that window
    from . import door  # noqa: F401

    quiet()
    ENDING.clear()
    done = threading.Event()
    LISTENING[leg] = done
    where = [path(leg)] + ([run_path(run)] if run else [])

    def watch():
        while not done.wait(EVERY):
            if SIGNALLED or any(p.exists() for p in where):
                with LAST:
                    if not done.is_set() and not ENDING.is_set() and \
                            not FINISHING.is_set():
                        halt()
                        at = None if SIGNALLED else asked_at(leg, run)
                        arm(at if at is not None else time.time())
                        _thread.interrupt_main()
                return

    t = threading.Thread(target=watch, name="agentweft-cancel-" + str(leg))
    t.daemon = True
    t.start()
    if threading.current_thread() is threading.main_thread():
        import signal

        INT_BEFORE.append(signal.signal(signal.SIGINT, nudged))
        if os.name != "nt":
            BEFORE.append(signal.signal(signal.SIGTERM, terminated))


BEFORE = []
INT_BEFORE = []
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
    is left of its tree is ended and its proof written (`tree.close`), the
    run lock it holds (`manifest.release`) and then the place it held are
    let go, then it stops listening. no nudge is sent from
    the moment it begins."""
    for _ in range(2):
        try:
            with LAST:
                ENDING.set()
            last_act()
            return
        except KeyboardInterrupt:
            # the one nudge sent just before ENDING was set lands here;
            # every act is safe to do again
            continue


def last_act():
    from . import door, manifest, tree

    if STOP.is_set():
        for leg in list(LISTENING):
            saved(leg)
    tree.close()
    # the next leg takes the place first and the run lock after it, so the
    # lock goes before the place: whoever holds the place finds it free
    manifest.release()
    for leg in list(LISTENING):
        try:
            door.let_go(leg)
        except (OSError, ValueError):
            pass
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
    while INT_BEFORE and threading.current_thread() is \
            threading.main_thread():
        import signal

        signal.signal(signal.SIGINT, INT_BEFORE.pop())
    while TIMER:
        TIMER.pop().cancel()
    del SIGNALLED[:]
    del LET_GO[:]
    TAKEN.clear()
    STOP.clear()
    FINISHING.clear()
