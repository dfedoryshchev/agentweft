import errno
import io
import os
import sys
import time
from pathlib import Path

from agentweft import providers
from agentweft.guardrails import redact, signoff  # noqa: F401
from agentweft.mcp import context, preflight  # noqa: F401

from .config import config, no_folder, steps  # noqa: F401
from .handoff import EMPTY  # noqa: F401
from . import errors, unknown
from .errors import Fatal, Outage, kind_of
from .settings import get as setting  # noqa: F401
from . import begin, loop
from . import stops
from . import warm
from . import worktrees
from .asking import lead_pass, rides, to_lead, worked_then_asked  # noqa: F401
from .begin import (Leg, caps_given, carried, first_reader,  # noqa: F401
                    given_project, new_run_id, valued)
from .ending import (CAPS, FLAG_OF, SEV, by_severity, cap_of,  # noqa: F401
                     finish, is_graded, items, journal, next_run_path, passes,
                     remember, resume_command, show, write_index)
from .fanout import fanned_verdict, run_fanout  # noqa: F401
from .gating import (NEWLINE, RED_MARKER, and_forged,  # noqa: F401
                     check_step, clocked, forged_by, forged_first, gate_told,
                     gate_why, held_after_stop, nothing_why, off_task,
                     outage_why, police_line, sent_back_times, shown, since,
                     times)
from .loop import completion, roles_of  # noqa: F401
from .once import run_once  # noqa: F401
from .run import Run, replays  # noqa: F401

HERE = Path(__file__).resolve().parent
# the longest a server's own Retry-After may hold one go back, in seconds
LONGEST_WAIT = 60


def load_env(place=".", held=None):
    """the operator's settings file (`settings.operator_env`), each name the
    shell does not set, then `.env` in the folder agentweft starts in,
    applied to its own environment: whole when that folder is outside
    `place`, the run's place, and outside the repo the place is in, and only
    what `settings.sorted_out` allows when it is either. `held` is the
    project file read in place of the place's own, if any. raises ValueError,
    before anything of that file is applied, for a line that is not
    NAME=value or a name refused."""
    # not worth a dependency for this
    from . import settings

    def applied(pairs, whose):
        for k, v in pairs:
            os.environ[k] = v
            settings.DOTENV[k] = whose

    settings.STARTED_IN_PLACE = settings.the_projects(".", place)
    own, path = settings.operator_env()
    # applied before the place's file is judged, which may then hold the
    # operator's value or a tighter one
    applied([(k, v) for k, v in own if k not in os.environ], str(path))
    if not os.path.exists(".env"):
        return
    # judged where it sits: a `.env` in the place that links out of it is
    # still the place's file, whatever the link points at
    whose = str(Path(".").resolve() / ".env")
    pairs = []
    try:
        text = Path(".env").read_bytes().decode("utf-8-sig")
    except OSError as e:
        raise ValueError(whose + " can't be read ("
                         + (e.strerror or type(e).__name__) + ")")
    except UnicodeDecodeError:
        raise ValueError(whose + " is not UTF-8 text")
    for n, line in enumerate(io.StringIO(text, newline=None), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        k, eq, v = line.partition("=")
        if not eq or not k:
            raise ValueError(whose + " line " + str(n)
                             + " is not NAME=value")
        pairs.append((k, v))
    keep, aside = settings.sorted_out(pairs, whose, place, held)
    applied(keep, whose)
    settings.PLACE_ENV.update(aside)


def given_place(argv):
    """-> the place `--workdir` names, else the folder agentweft started in:
    a place a flow file or a carried-on run names is not known yet, and a
    `.env` there is read as the project's."""
    if "--workdir" in argv and argv.index("--workdir") + 1 < len(argv):
        return argv[argv.index("--workdir") + 1]
    return "."


class Quiet(object):
    """a stream that is let go of once nothing takes what is written to it:
    a reader that went away (`| head -1`), a full disk under a log. the run
    was paid for and is written in its own folder, so it goes on in silence.
    `gone` says it was, and `full` why, unless its reader went away."""

    def __init__(self, stream):
        self.stream = stream
        self.gone = False
        self.full = ""

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def let_go(self, e):
        # the stream still holds the text it could not hand on and writes it
        # again as the process ends, so its file is what has to change
        self.gone = True
        if not self.full and not reader_left(e):
            self.full = errors.disk_full(e) or (
                "the output could not be written ("
                + (e.strerror or type(e).__name__) + ")")
        nowhere = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(nowhere, self.stream.fileno())
        finally:
            os.close(nowhere)

    def write(self, text):
        # what is printed to no terminal ends in a log. an object printed as
        # json is read by a program
        shown = redact.kept_text(text, ".json" if text.startswith("{")
                                 else ".txt")
        try:
            self.stream.write(shown)
        except OSError as e:
            self.let_go(e)
        return len(text)

    def flush(self):
        try:
            self.stream.flush()
        except OSError as e:
            self.let_go(e)


def reader_left(e):
    """whether the write that raised `e` had nobody left to read it."""
    # windows says EINVAL of a pipe whose other end is closed
    return isinstance(e, ConnectionError) or (os.name == "nt"
                                              and e.errno == errno.EINVAL)


def quiet(stream):
    """-> `stream` as Quiet, or itself where it is a terminal, has no file
    under it or is Quiet already. for one that was closed when the command
    was started, which python has None for, one that leads nowhere."""
    if stream is None:
        return open(os.devnull, "w", encoding="utf-8")
    try:
        if isinstance(stream, Quiet) or stream.isatty():
            return stream
        stream.fileno()
    except (AttributeError, OSError, ValueError):
        return stream
    return Quiet(stream)


def cut_short():
    """whether part of what a command printed was lost to anything but a
    reader that left (a full disk, a share that failed), said on stderr:
    whoever reads the rest must not take it for the whole answer."""
    if not isinstance(sys.stdout, Quiet):
        return False
    sys.stdout.flush()
    if sys.stdout.full:
        print(sys.stdout.full + ", so what was printed is cut short",
              file=sys.stderr)
    return bool(sys.stdout.full)


def console(keep=True):
    """output piped to a file or a program is UTF-8; on a terminal a
    character the console has no byte for is printed as `?`. with `keep` the
    command outlives the reader of its output (`Quiet`).

    a model answers in any script and a Windows console is often cp1252, so
    printing an answer raised after the run's work was done and written down.
    a PYTHONIOENCODING the person set is kept.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream.isatty() or os.environ.get("PYTHONIOENCODING"):
                stream.reconfigure(errors="replace")
            else:
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if keep:
        sys.stdout, sys.stderr = quiet(sys.stdout), quiet(sys.stderr)


def retry(fn, cap=3, sleep=time.sleep):
    tries = 0
    wait = 2
    cap = max(cap, 1)
    while tries < cap:
        ok, out = fn()
        if ok:
            return out
        tries = tries + 1
        if tries < cap:
            asked = getattr(fn, "asked", None)
            slept = wait if asked is None else max(wait, min(asked,
                                                             LONGEST_WAIT))
            print("cli failed, waiting " + str(slept) + "s")
            sleep(slept)
            wait = wait * 2
    print("giving up")
    return ""


class Answer(tuple):
    """(text, cached), the pair call has always handed back, plus every reply
    it took to get there and how many goes failed, by cause."""

    def __new__(cls, text, cached, replies=(), retries=None):
        self = tuple.__new__(cls, (text, cached))
        self.replies = list(replies)
        self.retries = retries or {}
        return self


def call(prompt, timeout=None, cap=3, step="?", provider=None):
    p = provider or providers.build({})
    heard = []
    failed = {}

    def once():
        once.asked = None
        before = unknown.before(p)
        reply = p.ask(prompt, timeout=timeout)
        for field in ("text", "detail"):
            said = getattr(reply, field, None)
            if redact.keys(said) is not said:
                setattr(reply, field, redact.keys(said))
        heard.append(reply)
        if reply:
            if getattr(reply, "ended", None):
                print("step " + step + ": " + reply.ended)
            return True, reply.text
        kind = kind_of(reply)
        print("step " + step + " failed (" + kind.__name__.lower() + "): "
              + reply.detail)
        cause = kind.__name__.lower()
        failed[cause] = failed.get(cause, 0) + 1
        moved = unknown.after(p, reply, before, step)
        if kind is Fatal:
            # going again will not help and it still costs
            raise (errors.Blocked if getattr(reply, "blocked", False)
                   else Fatal)(reply.detail, replies=heard, retries=failed)
        if kind is Outage:
            raise Outage(reply.detail,
                         reply.outage or errors.resets(reply.detail),
                         replies=heard, retries=failed)
        if moved and unknown.not_again(step):
            raise unknown.Cut()
        once.asked = getattr(reply, "retry_after", None)
        return False, reply.text

    try:
        answer = retry(once, cap)
    except unknown.Cut:
        print("step " + step + ": " + unknown.CUT)
        answer = ""
    return Answer(answer, False, heard, failed)


def main():
    unrecorded = []
    try:
        return run_flow(unrecorded)
    except BaseException as e:
        # a checkout made before the run's record names it is in no list
        # and under a name prune skips, so nothing would ever remove it
        for made in unrecorded:
            worktrees.discard(made)
        full = errors.disk_full(e)
        if not full:
            raise
        print(full + ", so the run stopped where it was: free some space"
              " before it runs again")
        return stops.EXIT_STOP
    finally:
        from . import stopping

        warm.stop_all()
        stopping.ended()


def run_flow(unrecorded):
    console()
    if len(sys.argv) < 2:
        from .cli import cmd_help

        return cmd_help()
    for flag in ("--flows", "--workdir"):
        if no_folder(flag, sys.argv):
            print(no_folder(flag, sys.argv))
            return 1
    try:
        load_env(given_place(sys.argv), given_project(sys.argv))
    except ValueError as e:
        print(str(e))
        return 1
    leg = begin.begin(unrecorded)
    if not isinstance(leg, Leg):
        return leg
    return loop.go(leg)


if __name__ == "__main__":
    sys.exit(main())
