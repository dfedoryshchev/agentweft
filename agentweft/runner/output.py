"""`--output-format`: what a run prints for a program.

- `text`, the default: as it always was
- `json`: one result object on stdout when the leg ends (`runner/result.py`);
  every line meant for a person goes to stderr
- `stream-json`: the leg's events as they are written, one per line, and
  the result object last; nothing else on stdout

the result object is printed on every ending, a refusal before the run
started included, and the process exits with the code it carries: the
JSON faces' codes (`taskstate.exit_of`), where a failed route is 4. a leg
that stopped because its run is being cancelled exits 130 with its run
still `working` and the ask in `stopping`: the run is called cancelled
only once every leg of it is shown stopped (`door.settle`). the practice
is Claude Code's own `-p --output-format json | stream-json`.
"""
import datetime
import json
import os
import sys
import threading
import time
import traceback

from . import events, result, state, stops, taskstate

FLAG = "--output-format"
FORMATS = ("text", "json", "stream-json")


def format_of(argv):
    """-> (the format, what is wrong or ""), the flag and its value taken
    out of `argv`."""
    if FLAG not in argv:
        return "text", ""
    i = argv.index(FLAG)
    said = argv[i + 1] if len(argv) > i + 1 else ""
    del argv[i:i + 2]
    if FLAG in argv:
        return "text", FLAG + " is given twice"
    if said not in FORMATS:
        return "text", FLAG + " takes one of: " + ", ".join(FORMATS)
    return said, ""


class Kept(object):
    """what a leg prints, sent on to stderr and kept, so a refusal's words
    can be its result's head."""

    encoding = "utf-8"

    def __init__(self, to):
        self.to = to
        self.said = []

    def isatty(self):
        return False

    def write(self, text):
        self.said.append(text)
        self.to.write(text)
        return len(text)

    def flush(self):
        self.to.flush()

    def last(self, n=6):
        lines = [l for l in "".join(self.said).split("\n") if l.strip()]
        return "\n".join(lines[-n:])


def emit(stream, obj):
    stream.write(json.dumps(obj, ensure_ascii=False) + "\n")
    stream.flush()


class Follow(threading.Thread):
    """prints each event of a leg's folder as it is written."""

    def __init__(self, folder, out):
        threading.Thread.__init__(self, daemon=True)
        self.folder = folder
        self.out = out
        self.done = threading.Event()
        self.seen = 0

    def pump(self):
        said = events.read(self.folder)
        for e in said[self.seen:]:
            emit(self.out, e)
        self.seen = len(said)

    def run(self):
        while not self.done.is_set():
            self.pump()
            time.sleep(0.2)

    def stop(self):
        self.done.set()
        self.join()
        self.pump()


def resumed_of(argv):
    if "--resume" not in argv:
        return None
    i = argv.index("--resume")
    said = argv[i + 1] if len(argv) > i + 1 else ""
    return None if not said or said.startswith("-") else said


def run(fmt, main):
    """-> the exit code of a run on a JSON face; `main` runs the leg."""
    from .begin import RUN_ID, given_wrong, let_go_ids, new_run_id
    from .engine import console, cut_short

    console()
    out = sys.stdout
    kept = Kept(sys.stderr)
    flow = sys.argv[1] if len(sys.argv) > 1 else None
    wrong = events.task_by_wrong(os.environ[events.TASK_BY]) \
        if os.environ.get(events.TASK_BY) else ""
    if not wrong and os.environ.get(events.ANSWER_BY):
        wrong = events.answer_by_wrong(os.environ[events.ANSWER_BY],
                                       source=True)
    wrong = wrong or given_wrong()
    if wrong or not flow:
        emit(out, result.refused(flow, wrong or "no flow named"))
        return 1
    try:
        leg = os.environ.get(RUN_ID) or new_run_id(flow,
                                                   datetime.datetime.now())
    except (OSError, ValueError) as e:
        emit(out, result.refused(flow, str(e)))
        return 1
    was = dict((k, os.environ.get(k)) for k in (events.ON, RUN_ID))
    os.environ[events.ON] = "1"
    os.environ[RUN_ID] = leg
    follow = Follow(state.RUNS / leg, out) if fmt == "stream-json" else None
    if follow is not None:
        follow.start()
    sys.stdout = kept
    code = None
    try:
        code = main()
    except KeyboardInterrupt:
        # landed after the run saved its stop: its record says what it is
        pass
    except Exception:
        traceback.print_exc(file=kept)
    finally:
        sys.stdout = out
        if follow is not None:
            follow.stop()
        let_go_ids()
        for k, v in was.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    for _ in range(2):
        try:
            found = ended_as(leg, flow, code, kept)
            emit(out, found)
            return found["exit"] or int(cut_short())
        except KeyboardInterrupt:
            continue
    return stops.EXIT_INTERRUPT


def ended_as(leg, flow, code, kept):
    """-> the result object of the leg this process ran, as its records
    say. a run whose stop the leg saved while its run's stop stands is
    still working, asked to stop, until `door.settle` calls it cancelled;
    the leg itself exits as interrupted."""
    from . import manifest, stopping

    found = result.of_run(leg) if (state.RUNS / leg / "manifest.json"
                                   ).is_file() else None
    if found is None and resumed_of(sys.argv):
        found = result.of_run(resumed_of(sys.argv))
    if found is None:
        if code == 0:
            found = result.refused(flow, kept.last(), code=0)
            found["status"], found["reason"] = taskstate.COMPLETED, None
        else:
            found = result.refused(flow, kept.last())
        return found
    asked = stopping.held(found["run"])
    now = taskstate.of_ask(found["status"], found["reason"], manifest.load(
        state.RUNS / str(found["leg"])), asked)
    if now != (found["status"], found["reason"]):
        found.update(status=now[0], reason=now[1], stopping=asked,
                     exit=stops.EXIT_INTERRUPT)
    elif found["status"] == taskstate.WORKING:
        # the leg is this process, which is past its run: no one works on it
        found["status"], found["reason"] = taskstate.of_leg(
            found["status"], found["reason"], False)
        result.cut_off(found)
        found["exit"] = taskstate.exit_of(found["status"], found["reason"])
    return found
