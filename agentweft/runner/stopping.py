"""a leg stops itself when it is asked to.

`cancel` (runner/door.py) asks by writing `runs/.legs/<leg id>.cancel`; a
leg listens for that file from its first moment, on every face, so a leg
no verb started (no pid kept for it) is asked the same way. on POSIX a
SIGTERM asks too. asked, the leg is interrupted as a ctrl-c interrupts it:
the call in progress ends its process tree (`providers/cli_provider.py`
`end_tree`) and the run saves its stop as interrupted, so what it started
is gone before the leg is.
"""
import os
import threading
from pathlib import Path

from . import state

EVERY = 0.2
LISTENING = {}


def path(leg):
    return Path(state.RUNS) / ".legs" / (str(leg) + ".cancel")


def asked(leg):
    return path(leg).exists()


def ask(leg, by):
    p = path(leg)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(str(by), encoding="utf-8")


def listen(leg):
    """from now until `quiet`, a cancel asked of `leg` interrupts this
    process's main thread."""
    import _thread

    quiet()
    done = threading.Event()
    LISTENING[leg] = done
    where = path(leg)

    def watch():
        while not done.wait(EVERY):
            if where.exists():
                if not done.is_set():
                    done.set()
                    _thread.interrupt_main()
                return

    t = threading.Thread(target=watch, name="agentweft-cancel-" + str(leg))
    t.daemon = True
    t.start()
    if os.name != "nt" and threading.current_thread() is \
            threading.main_thread():
        import signal

        def stop(signum, frame):
            raise KeyboardInterrupt()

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
