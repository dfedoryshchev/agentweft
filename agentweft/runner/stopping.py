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
import os
import threading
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


def listen(leg):
    """from now until `quiet`, a cancel asked of `leg` stops this process."""
    import _thread

    quiet()
    done = threading.Event()
    LISTENING[leg] = done
    where = path(leg)

    def watch():
        while not done.wait(EVERY):
            if where.exists():
                if not done.is_set():
                    halt()
                    _thread.interrupt_main()
                return

    t = threading.Thread(target=watch, name="agentweft-cancel-" + str(leg))
    t.daemon = True
    t.start()
    if os.name != "nt" and threading.current_thread() is \
            threading.main_thread():
        import signal

        def stop(signum, frame):
            halt()
            raise Asked()

        BEFORE.append(signal.signal(signal.SIGTERM, stop))


BEFORE = []


def ended():
    """the leg's last act, on any end: what is left of its tree is ended and
    its proof written (`tree.close`), then it stops listening."""
    from . import tree

    tree.close()
    quiet()


def quiet():
    for leg in list(LISTENING):
        LISTENING.pop(leg).set()
    while BEFORE:
        import signal

        signal.signal(signal.SIGTERM, BEFORE.pop())
    STOP.clear()
