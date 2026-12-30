"""what a run is, written beside it, so the run can be picked up from itself.

`runs/<run id>/manifest.json` is written when a run starts, after every step
that passes, and when it stops or finishes. `--resume <run id>` reads the one
in that folder. it used to read the journal, which is one file for every run
of every flow: its newest line for the flow was taken as the stop of whichever
run was named, so with two parked runs the older one was picked up at the
newer one's step, and a finished run after them made the resume start the
whole flow again.

it holds:

- every step's state - passed, parked, parked for a ruling, failed, redo or
  not run - the run whose folder has what the step produced last, and a
  digest of that
- what the run has spent, so a resumed run starts there and not at nothing
- a digest of every file in the flow folder, so an edited flow is named
- HEAD and the files git calls changed in the place, a digest each
- the task, the models chosen, the place, and the run the task started as
- once it has ended, its outcome (`runner/stops.py`): null while it runs

a fanned-out step writes each task to `tasks.jsonl` as it finishes, so a step
that died part way is picked up with only the tasks it had not done.
"""
import contextlib
import errno
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from .errors import disk_full

FILE = "manifest.json"
TASKS = "tasks.jsonl"

PASSED = "passed"
PARKED = "parked"
# the step asked a question instead of doing the work, so it runs again,
# with the answer, when the run is carried on
RULING = "parked for a ruling"
FAILED = "failed"
REDO = "redo"
NOT_RUN = "not run"

RUNNING = "running"
STOPPED = "stopped"
FINISHED = "finished"

DONE = (PASSED, PARKED)

_writing = threading.Lock()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def of_text(text):
    return None if text is None else sha(text.encode("utf-8"))


def of_file(path):
    try:
        return sha(Path(path).read_bytes())
    except OSError:
        return None


def flow_digest(folder):
    """-> (one digest for the flow folder, {file: digest}).

    the line endings are taken out first: the same flow checked out with CRLF
    is the same flow.
    """
    files = {}
    root = Path(folder)
    for p in sorted(root.rglob("*")):
        if not p.is_file() or "__pycache__" in p.parts:
            continue
        files[p.relative_to(root).as_posix()] = sha(
            p.read_bytes().replace(b"\r\n", b"\n"))
    whole = sha("\n".join(k + " " + v for k, v in sorted(files.items()))
                .encode("utf-8"))
    return whole, files


def changed(before, now):
    """-> the names whose digest differs between two {name: digest}."""
    before, now = before or {}, now or {}
    return sorted(k for k in set(before) | set(now)
                  if k not in before or k not in now
                  or before[k] != now[k])


def _git(place, *args):
    from agentweft.guardrails import owngit

    try:
        r = subprocess.run(owngit.argv("-C", str(place), *args),
                           capture_output=True, encoding="utf-8",
                           errors="replace", env=owngit.env())
    except OSError:
        return None
    return r.stdout if r.returncode == 0 else None


def tree(place, own=None):
    """-> {"head": the commit or None, "dirty": {path: digest}} of the place.

    a place git does not know has neither. `own` is the runs folder, left out
    when it is inside the place: every step writes there.
    """
    here = Path(place).resolve()
    if not any((p / ".git").exists() for p in [here] + list(here.parents)):
        return {"head": None, "dirty": {}}
    top = _git(place, "rev-parse", "--show-toplevel")
    if top is None:
        return {"head": None, "dirty": {}}
    top = Path(top.strip())
    head = _git(place, "rev-parse", "--verify", "-q", "HEAD")
    skip = []
    if own is not None:
        try:
            rel = Path(own).resolve().relative_to(Path(place).resolve())
            skip = [":(exclude,glob)" + rel.as_posix() + "/**"]
        except ValueError:
            pass
    # an untracked folder is one line by default, and a folder has no
    # digest, so a file written inside one already there was never seen
    out = _git(place, "status", "--porcelain", "-z", "--untracked-files=all",
               "--", ".", *skip) or ""
    dirty = {}
    fields = iter(out.split("\0"))
    for entry in fields:
        if not entry:
            continue
        code, rel = entry[:2], entry[3:]
        if "R" in code or "C" in code:
            next(fields, None)
        dirty[rel] = of_file(top / rel)
    return {"head": head.strip() if head else None, "dirty": dirty}


FORCE_OWNER = "--force-owner"
LOCK = "resume.lock"


def born(pid):
    """-> when process `pid` started, as the OS keeps it (`tree.born`, the
    one reader of it), or None when it is not running or cannot be read (no
    such process, no right to ask)."""
    from . import tree

    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return None
    # a process that has exited keeps its handle, and its times, while
    # anyone still holds one open
    if os.name == "nt" and not tree.running(pid):
        return None
    return tree.born(pid)


def owner():
    """-> who is driving the run from here: {"host", "user", "pid", "born"}."""
    import getpass
    import socket

    try:
        user = getpass.getuser()
    except (OSError, KeyError, ImportError):
        user = None
    return {"host": socket.gethostname(), "user": user, "pid": os.getpid(),
            "born": born(os.getpid())}


def driving(kept, here=None):
    """-> True when the process `kept` names ({"pid", "born"}) is alive and
    is not this one.

    a pid alone is not that process: an ended one's pid is given to the next
    process started. so the start time kept with it must still be the one
    the OS has for that pid. a pid with no start time kept, or one whose
    start time cannot be read now or compared (`tree.same`), is taken as
    alive.
    """
    from agentweft.guardrails.worktree import alive
    from . import tree

    here = here or owner()
    pid = kept.get("pid")
    if not isinstance(pid, int) or isinstance(pid, bool) or \
            pid == here["pid"] or not alive(pid):
        return False
    was, now = kept.get("born"), born(pid)
    if was is None or now is None:
        return True
    return tree.same(was, now) is not False


def override(run):
    return (". if no process of this run is alive, carry it on with --resume "
            + run + " " + FORCE_OWNER + " \"<why>\", written to decisions.md"
            " with who gave it")


def _drives(leg, kept, here, target):
    for key in ("host", "user"):
        if kept.get(key) != here[key]:
            return (leg + " is running, started by " + str(kept.get("user"))
                    + " on " + str(kept.get("host")) + ", and this is "
                    + str(here["user"]) + " on " + str(here["host"])
                    + ": its process cannot be asked about from here, so"
                    " --resume carries on only a running run of this host and"
                    " user" + override(target))
    if driving(kept, here):
        return (leg + " is still running, in process " + str(kept["pid"])
                + " on this machine: carried on from here as well, one place"
                " would be driven by two processes. let it end, or end that"
                " process, then --resume it" + override(target))
    return ""


def driven_elsewhere(found):
    """-> why `found` may not be carried on from this process, else "".

    only a leg still `running` is checked, as only it can have a driver to
    collide with: `found` itself, and every leg carried on from the same
    task (a parked run's carried leg stays the one running). a running leg
    of another host or user is refused, as its process cannot be asked
    about; one of this host in another live process too. a manifest that
    records no owner was written before it did, and is not checked.
    """
    here = owner()
    for leg in [found] + _legs_of(found):
        kept = leg.data.get("owner")
        if leg.state != RUNNING or not isinstance(kept, dict):
            continue
        said = _drives(leg.run, kept, here, found.run)
        if said:
            return said
    return ""


def _legs_of(found):
    """-> every other leg in `found`'s runs folder of the same task."""
    out = []
    try:
        folders = sorted(p for p in found.folder.parent.iterdir()
                         if p.is_dir() and p != found.folder)
    except OSError:
        return out
    for p in folders:
        if not (p / FILE).is_file():
            continue
        m = load(p)
        if m is not None and m.origin == found.origin:
            out.append(m)
    return out


def owner_moved(found):
    """-> one observed line when a run that is not running was recorded on
    another host or by another user, else "". a container's host name
    changes on every start over the same place, so it stops nothing."""
    kept = found.data.get("owner")
    if found.state == RUNNING or not isinstance(kept, dict):
        return ""
    here = owner()
    if all(kept.get(k) == here[k] for k in ("host", "user")):
        return ""
    return (found.run + " was started by " + str(kept.get("user")) + " on "
            + str(kept.get("host")) + ", and this is " + str(here["user"])
            + " on " + str(here["host"]) + "; it is not running, so it is"
            " carried on (observed only)")


def _read_lock(path):
    try:
        data = path.read_bytes()
    except OSError:
        return None, None
    try:
        kept = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        return data, {}
    return data, kept if isinstance(kept, dict) else {}


def lock_of(found):
    """-> the task's run lock: a file beside the run folders, never in one, so
    no leg's record folder is written by a later leg."""
    first = Path(legs(found.folder)[0][0])
    return first.parent / (first.name + "." + LOCK)


def hold(found, force=False):
    """-> why this process may not carry `found` on, else "", once it holds
    the task's run lock.

    the lock is `<first leg's run id>.resume.lock` beside the run folders
    (`lock_of`), made by an exclusive create, so of two resumes started
    together one makes it and the other reads it held. it keeps the holder's
    pid and start time, so a holder that ended (or whose pid now names
    another process) is read as gone and the lock taken over; it is never
    removed by a leg that may still be running.
    """
    path = lock_of(found)
    # a third resume could make the lock while the first of two takers has
    # the second's aside, so one at a time reads and takes it
    with alone(path.with_name(path.name + ".taking"), TAKING_WAIT):
        return _held(found, path, force)


# how long a resume waits for another that is taking the run lock
TAKING_WAIT = 10.0


def _held(found, path, force):
    here = owner()
    mine = (json.dumps(here) + "\n").encode("utf-8")
    for _ in range(3):
        made = _make(path, mine)
        if made is None:
            return ""
        if made:
            _release_at_exit(path, mine)
            return ""
        data, kept = _read_lock(path)
        if data is None:
            continue
        if kept.get("pid") == here["pid"] and \
                kept.get("born") == here["born"]:
            return ""
        if driving(kept, here) and not force:
            return (found.run + " is being carried on by process "
                    + str(kept.get("pid")) + " on this machine (" + str(path)
                    + "): one place would be driven by two processes. let it"
                    " end, then --resume it" + override(found.run))
        # only one of two takers can move the stale lock aside; one that
        # moved a lock someone else had just made puts it back and yields
        aside = path.with_name(path.name + "." + str(here["pid"]))
        try:
            os.replace(str(path), str(aside))
        except OSError:
            continue
        moved = aside.read_bytes() if aside.is_file() else None
        if moved != data:
            try:
                os.rename(str(aside), str(path))
            except OSError:
                pass
            continue
        try:
            aside.unlink()
        except OSError:
            pass
    return (found.run + "'s run lock " + str(path) + " could not be taken: "
            "another resume is taking it now" + override(found.run))


def _make(path, mine):
    """-> True once `path` is made holding `mine`, False when it is there
    already, None when the folder takes no file."""
    tmp = path.with_name(path.name + "." + str(os.getpid()) + ".new")
    try:
        try:
            tmp.write_bytes(mine)
        except OSError:
            return None
        # a hard link makes the lock whole in one step, so a second taker
        # never reads one half written
        try:
            os.link(str(tmp), str(path))
            return True
        except FileExistsError:
            return False
        except OSError:
            pass
        try:
            fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return False
        except OSError:
            return None
        with os.fdopen(fd, "wb") as f:
            f.write(mine)
        return True
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


_HELD = []


def _release_at_exit(path, mine):
    import atexit

    if not _HELD:
        atexit.register(release)
    _HELD.append((path, mine))


def release():
    """let go of every run lock this process holds (`hold`), as its leg
    ends: one another process has taken over since is left as it is."""
    while _HELD:
        path, mine = _HELD.pop()
        try:
            if path.read_bytes() == mine:
                path.unlink()
        except OSError:
            pass


def same_tree(place, one, other):
    """whether the commits `one` and `other` of the place hold one tree."""
    if not one or not other:
        return False
    trees = [_git(place, "rev-parse", "-q", "--verify", c + "^{tree}")
             for c in (one, other)]
    return trees[0] is not None and trees[0] == trees[1]


def moved(before, now, place=None):
    """-> what is different in the place between two `tree`s, one line each.
    given the `place`, a HEAD moved to a commit holding the same tree (a
    squash of the run's own commits) is no move."""
    out = []
    was, head = (before or {}).get("head"), now.get("head")
    if was != head and not (place is not None and same_tree(place, was,
                                                            head)):
        out.append("HEAD " + str((before or {}).get("head"))[:12] + " -> "
                   + str(now.get("head"))[:12])
    for rel in changed((before or {}).get("dirty"), now.get("dirty")):
        out.append(rel)
    return out


def files_moved(place, before, now):
    """-> the files of the place, as paths from it, that hold other bytes at
    the `tree` `now` than at `before`: a file only committed as it was is
    none. the runner's own records there (the rulings log, the facts) and
    what a test run writes on its own are left out."""
    from agentweft.guardrails import snapshot
    from agentweft.orchestrate import decisions, facts

    top = _git(place, "rev-parse", "--show-toplevel")
    if not before or top is None:
        return []
    top, here = Path(top.strip()).resolve(), Path(place).resolve()
    dirty = before.get("dirty") or {}
    names = set(changed(dirty, now.get("dirty")))
    was, head = before.get("head"), now.get("head")
    if was and head and was != head:
        said = _git(place, "diff", "--name-only", "--no-renames", "-z", was,
                    head, "--", ".")
        names.update(n for n in (said or "").split("\0") if n)
    out = []
    for name in names:
        if name in dirty and of_file(top / name) == dirty[name]:
            continue
        try:
            rel = (top / name).relative_to(here).as_posix()
        except ValueError:
            continue
        if rel != decisions.FILE and not facts.is_store(rel) \
                and not snapshot.is_litter(rel):
            out.append(rel)
    return sorted(out)


class Manifest(object):
    """one run's manifest.json, read and written whole."""

    def __init__(self, folder, data):
        self.folder = Path(folder)
        self.data = data

    @classmethod
    def new(cls, folder, run, flow, name, order, flow_files, task=None,
            models=None, workdir="", origin=None, resumes=None):
        whole, files = flow_files
        return cls(folder, {
            "run": run, "flow": flow, "name": name, "state": RUNNING,
            "origin": origin or run, "resumes": resumes, "task": task,
            "models": dict(models or {}), "workdir": str(workdir),
            "flow_digest": whole, "flow_files": files, "tree": None,
            "steps": [{"step": s, "state": NOT_RUN, "in": None,
                       "digest": None} for s in order],
            "stopped": None, "outcome": None, "spend": {},
            "owner": owner()})

    def carried(self, folder, run, order, flow_files, workdir=""):
        """-> the manifest of the run that picks this one up.

        a parked step was let through by the person who carried on, so it is
        passed from here.
        """
        out = Manifest.new(folder, run, self.data["flow"], self.data["name"],
                           order, flow_files, task=self.task,
                           models=self.data.get("models"),
                           workdir=workdir or self.data.get("workdir", ""),
                           origin=self.origin, resumes=self.data["run"])
        for s in out.data["steps"]:
            old = self.step(s["step"])
            if old is not None:
                s.update(old)
                if s["state"] == PARKED:
                    s["state"] = PASSED
        out.data["spend"] = dict(self.spend)
        if self.data.get("sessions"):
            out.data["sessions"] = dict(self.data["sessions"])
        if self.data.get("claims"):
            out.data["claims"] = list(self.data["claims"])
        return out

    @property
    def run(self):
        return self.data["run"]

    @property
    def state(self):
        return self.data.get("state")

    @property
    def origin(self):
        said = self.data.get("origin")
        return said if said and isinstance(said, str) else self.data["run"]

    @property
    def resumes(self):
        said = self.data.get("resumes")
        return said if isinstance(said, str) else None

    @property
    def task(self):
        return self.data.get("task")

    @property
    def spend(self):
        return self.data.get("spend") or {}

    def step(self, name):
        for s in self.data["steps"]:
            if s["step"] == name:
                return s
        return None

    def mark(self, name, state, run=None, output=None, place=None, own=None):
        """a passed step given its `place` keeps the place's `tree` as it
        left it, so a run killed in a later step can name what that step
        left behind. the digest is of the answer as its file holds it."""
        from agentweft.guardrails import redact

        output = redact.redact(output)
        s = self.step(name)
        if s is None:
            s = {"step": name}
            self.data["steps"].append(s)
        s.update({"state": state, "in": run, "digest": of_text(output)})
        if place is not None and state == PASSED:
            self.data["passed"] = {"step": name, "tree": tree(place, own)}

    def again(self, name):
        """a passed step goes again: a run killed in that go is carried on at
        it, not at the step that sent the work back."""
        s = self.step(name)
        if s is not None and s["state"] == PASSED:
            s["state"] = REDO

    def started_in(self, place, own=None):
        """the place's `tree` as the leg starts, which a run killed before
        its first passed step is compared with."""
        self.data["passed"] = {"step": None, "tree": tree(place, own)}

    def last_tree(self):
        """-> (the `tree` a carried-on run compares the place with, what it
        was taken at): the stop's or the finish's, else, for a run that never
        reached either, the one its last passed step kept."""
        if self.data.get("tree"):
            return self.data["tree"], None
        kept = self.data.get("passed") or {}
        if self.state == RUNNING and kept.get("tree"):
            return kept["tree"], kept.get("step")
        return None, None

    def start_at(self, order):
        """-> the first step in `order` with nothing passed for it, or None."""
        for name in order:
            s = self.step(name)
            if s is None or s["state"] not in DONE:
                return name
        return None

    def stop(self, step, cause, why, place, own=None, question=None,
             asked=None, held=False):
        """`asked` is what the runner keeps of a question it asked itself,
        under `runner`. `held` keeps the state running while the leg still
        writes its end (`stopped_now` says it stopped): a reader that sees
        the run stopped sees its handoff."""
        if not held:
            self.data["state"] = STOPPED
        self.data["stopped"] = {"step": step, "cause": cause, "why": why}
        if question is not None:
            self.data["stopped"]["question"] = question
        if asked is not None:
            self.data["stopped"]["runner"] = asked
        self.data["tree"] = tree(place, own)

    def stopped_now(self):
        """a stop kept `held` is said: the leg has written its end."""
        if self.data.get("stopped") and self.state == RUNNING:
            self.data["state"] = STOPPED

    @property
    def all_passed(self):
        """whether every step of the leg passed and it is not yet finished,
        stopped or cancelled: a dead leg so is one cut off in its end,
        whether or not it had kept its work's tree."""
        return self.state == RUNNING and self.data.get("stopped") is None \
            and not self.data.get("cancelled") and bool(self.data["steps"]) \
            and all(s.get("state") in DONE for s in self.data["steps"])

    @property
    def finishing(self):
        """whether every step of the leg passed and it is writing its end
        (its handoff, acceptance checks and retro): its work's `tree` is
        kept (`done_in`) and it is not yet finished."""
        return self.all_passed and self.data.get("tree") is not None

    @property
    def question(self):
        """-> what the run asked when it parked for a ruling, else None."""
        stopped = self.data.get("stopped") or {}
        s = self.step(stopped.get("step"))
        if s is None or s.get("state") != RULING:
            return None
        return stopped.get("question") or stopped.get("why") or ""

    def done_in(self, place, own=None):
        """the place's `tree` as the run's work ends, before its squash, its
        acceptance checks and its retro; the run is finished only once all
        of that is written (`finish`)."""
        self.data["stopped"] = None
        self.data["tree"] = tree(place, own)

    def finish(self, place=None, own=None):
        self.data["state"] = FINISHED
        self.data["stopped"] = None
        if place is not None:
            self.data["tree"] = tree(place, own)

    def ended(self, outcome):
        """the run's one outcome, the words its handoff opens with."""
        self.data["outcome"] = outcome

    def save(self, budget=None, secs=5.0):
        """`secs` is how long a swap another program holds up is tried."""
        if budget is not None:
            self.data["spend"] = budget.saved()
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / FILE
        if not self.data.get("cancelled"):
            # a cancel is written by another process into the file this
            # leg holds in memory; its next save must not drop it
            was = load(self.folder)
            if was is not None and was.data.get("cancelled"):
                self.data["cancelled"] = was.data["cancelled"]
        from agentweft.guardrails import redact

        tmp = writer_tmp(path)
        said = redact.redacted(self.data)
        if self.task is not None:
            # a resumed leg goes on with it, and is refused another
            said["task"] = self.task
        try:
            tmp.write_bytes((json.dumps(said, indent=2, ensure_ascii=False)
                             + "\n").encode("utf-8"))
            replaced(tmp, path, secs)
        finally:
            if tmp.exists():
                tmp.unlink()
        from . import events

        events.saved(self)
        return path


# what a run leaves for a person to read: no program decides on one, so one
# that cannot be written is said and the run goes on. every other file
# written whole is read back for a decision, and its writer raises
HANDOFF = "handoff.md"
FOR_A_PERSON = (HANDOFF, "why.md", "question.md", "index.md")
PERSON_WAIT = 0.5
# the whole text a handoff that could not be written was to hold, beside it
# until it is written; its time is when the handoff first fell behind it
LATE = "handoff.late.md"
EARLIER = "handoff.late-%d.md"
EARLIER_NAME = re.compile(r"^handoff\.late-(\d+)\.md$")


@contextlib.contextmanager
def alone(gate, wait):
    """hold off, for `wait` seconds at most, every other process that asks
    for the lock file `gate`. the lock is the operating system's, on a file
    taken away again as it is let go."""
    from agentweft.guardrails import factsguard

    fh, end = None, time.monotonic() + wait
    while time.monotonic() < end:
        fh = factsguard.take(gate, wait=end - time.monotonic())
        if fh is None or os.name == "nt":
            break
        try:
            if os.path.samestat(os.fstat(fh.fileno()), os.stat(gate)):
                break
        except OSError:
            pass
        # its last holder took the file away as this one waited for it, so
        # another can hold a new file of the name
        factsguard.give(fh)
        fh = None
    try:
        yield
    finally:
        if fh is not None:
            # windows refuses it while it is open, here or by another, which
            # then takes it away; elsewhere it goes while the lock is held
            if os.name == "nt":
                factsguard.give(fh)
            with contextlib.suppress(OSError):
                gate.unlink()
            if os.name != "nt":
                factsguard.give(fh)


def put(path, text):
    """`text` as the whole of `path`, a file of a run's folder, with what no
    record keeps hidden in it (`redact.kept`)."""
    from agentweft.guardrails import redact

    Path(path).write_text(redact.kept_text(text, Path(path).name),
                          encoding="utf-8")


def add(path, text):
    """`text` at the end of `path`, a file of a run's folder, hidden the way
    `put` hides it."""
    from agentweft.guardrails import redact

    with open(path, "a", encoding="utf-8") as f:
        f.write(redact.kept_text(text, Path(path).name))


def in_runs(path):
    """whether `path` is under the folder the runs are kept in, and not in
    the place, whose own files are written as they are."""
    from . import state

    return os.path.abspath(str(path)).startswith(
        os.path.abspath(str(state.RUNS)) + os.sep)


def written_whole(path, data):
    """`data`, bytes, as the whole of `path`, with what no record keeps hidden
    in a run's folder (`redact.kept`): written beside it and swapped
    in, so a reader finds the old file or the new one and never a part, and
    a link at `path` is replaced, not written through. a file for a person
    (`FOR_A_PERSON`) whose swap another program holds up past `PERSON_WAIT`
    is written in place, and said on stderr when that fails too; a handoff's
    text is then kept beside it (`LATE`). -> whether it was written."""
    path = Path(path)
    if in_runs(path):
        from agentweft.guardrails import redact

        data = redact.kept(data, path.name)
    person = path.name in FOR_A_PERSON
    behind = handoff_behind(path.parent) if path.name == HANDOFF else ""
    tmp = writer_tmp(path)
    try:
        tmp.write_bytes(data)
        replaced(tmp, path, PERSON_WAIT if person else 5.0)
        return caught_up(path, behind)
    except OSError as e:
        if not person or disk_full(e):
            raise
    finally:
        if tmp.exists():
            tmp.unlink()
    try:
        in_place(path, data)
        return caught_up(path, behind)
    except OSError as e:
        if disk_full(e):
            raise
        if path.name != HANDOFF or not kept_late(path, data, behind):
            unwritten(path, e)
        return False


def caught_up(path, behind):
    """the handoff at `path`, `behind` (`handoff_behind`) before, was just
    written whole: a text kept for it is in it now, unless it was one changed
    by someone, which the kept text never went into. -> True."""
    if behind == HELD:
        dropped(path.parent, [LATE])
    return True


def drop_late(folder):
    """take away every handoff text kept in `folder`, as a leg writes its
    first one: none of them is the leg's own."""
    dropped(folder, [LATE] + earlier(folder))


def dropped(folder, names):
    for name in names:
        try:
            (Path(folder) / name).unlink()
        except OSError:
            pass


def kept_late(path, data, behind):
    """keep `data`, what the handoff at `path` was to hold, beside it. one
    kept before someone changed the handoff is not in `data`, which was built
    on that change, so it is moved to a name of its own first (`earlier`);
    where it cannot be moved, `data` takes that name. -> whether an earlier
    text of it was kept there already (`behind`), which was said then."""
    late = path.with_name(LATE)
    try:
        was = late.stat().st_mtime_ns if behind == HELD else None
        if behind == EDITED:
            n = 1
            while os.path.lexists(path.with_name(EARLIER % n)):
                n += 1
            aside = path.with_name(EARLIER % n)
            try:
                replaced(late, aside, PERSON_WAIT)
            except OSError:
                late = aside
        tmp = writer_tmp(late)
        try:
            tmp.write_bytes(data)
            replaced(tmp, late, PERSON_WAIT)
        finally:
            if tmp.exists():
                tmp.unlink()
        if was is not None:
            os.utime(str(late), ns=(was, was))
        return was is not None
    except OSError as e:
        unwritten(late, e)
        return False


def earlier(folder):
    """-> the names of the handoff texts kept in `folder` that are never
    written in: each was held up before someone changed the handoff, and
    another was held up after it. the first kept is first."""
    found = [(int(m.group(1)), p.name) for p in Path(folder).glob(
        EARLIER.replace("%d", "*")) for m in [EARLIER_NAME.match(p.name)] if m]
    return [name for _, name in sorted(found)]


def newest_handoff(folder):
    """-> the file that holds the newest text of a leg's handoff: the one
    kept for a handoff that could not be written, else the handoff, which
    is the one to go on with once someone changed it."""
    return Path(folder) / (LATE if handoff_behind(folder) == HELD
                           else HANDOFF)


def handoff_behind(folder):
    """-> "" for a leg whose handoff holds its newest text, HELD for one
    that could not be written, EDITED for one changed by someone since, which
    the text kept for it is never written over."""
    late, path = Path(folder) / LATE, Path(folder) / HANDOFF
    try:
        at, text = late.stat().st_mtime_ns, late.read_bytes()
    except OSError:
        return ""
    try:
        # the kept text can outlive its own writing, held open itself
        if path.read_bytes() == text:
            return ""
        return EDITED if path.stat().st_mtime_ns > at else HELD
    except OSError:
        return HELD


HELD, EDITED = "held", "edited"


def in_place(path, data):
    """`data` over what `path` holds; refused for a link and for a file with
    a second name, which a step can point at any file."""
    from agentweft.guardrails import factsguard

    if factsguard.is_link(path) or (path.exists()
                                    and os.stat(str(path)).st_nlink > 1):
        raise PermissionError(errno.EACCES, "it has another name", str(path))
    with open(str(path), "wb") as f:
        f.write(data)


def unwritten(path, e):
    # stdout can be a server's transport or a run's result object
    sys.stderr.write("%s not written: %s: %s\n" % (path, type(e).__name__, e))


def writer_tmp(path):
    """-> a temporary name no other writer of `path` uses: a leg's save and
    a cancel's save from another process may run at once."""
    import secrets
    import threading

    return Path(path).with_name("%s.%d.%d.%s.tmp" % (
        Path(path).name, os.getpid(), threading.get_ident(),
        secrets.token_hex(4)))


def replaced(tmp, path, secs=5.0):
    """swap `tmp` in as `path`, atomically. on Windows the swap replaces a
    file our own readers hold (they open it shared for delete, `load`); a
    reader that did not (another program) refuses it for a moment, so past
    `secs` the refusal is raised."""
    import time

    end = time.monotonic() + secs
    while True:
        try:
            if os.name != "nt" or not posix_replaced(tmp, path):
                os.replace(str(tmp), str(path))
            return
        except PermissionError:
            if time.monotonic() >= end:
                raise
            time.sleep(0.02)


def kernel32():
    import ctypes
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD,
                              wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                              wintypes.DWORD, wintypes.HANDLE)
    k.SetFileInformationByHandle.restype = wintypes.BOOL
    k.SetFileInformationByHandle.argtypes = (wintypes.HANDLE, ctypes.c_int,
                                             ctypes.c_void_p, wintypes.DWORD)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    return k


def win_open(path, access):
    """-> a Windows handle on `path` shared for read, write and delete;
    raises the OSError Windows gave."""
    import ctypes
    from ctypes import wintypes

    k = kernel32()
    # 7: FILE_SHARE_READ | WRITE | DELETE; 3: OPEN_EXISTING
    h = k.CreateFileW(str(path), access, 7, None, 3, 0x80, None)
    if h is None or h == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return k, h


def posix_replaced(tmp, path):
    """rename `tmp` over `path` with POSIX semantics, which replaces a file
    held open shared for delete (classic os.replace refuses it then);
    -> False where the volume or the system does not offer it."""
    import ctypes
    from ctypes import wintypes

    k, h = win_open(tmp, 0x00010000)
    try:
        name = os.path.abspath(str(path))

        class Info(ctypes.Structure):
            _fields_ = [("flags", wintypes.DWORD), ("root", wintypes.HANDLE),
                        ("length", wintypes.DWORD),
                        ("name", wintypes.WCHAR * (len(name) + 1))]

        # 1 | 2: replace if it exists, POSIX semantics; 22: FileRenameInfoEx
        info = Info(0x1 | 0x2, None, len(name) * 2, name)
        if k.SetFileInformationByHandle(h, 22, ctypes.byref(info),
                                        ctypes.sizeof(info)):
            return True
        err = ctypes.get_last_error()
    finally:
        k.CloseHandle(h)
    # 1, 50, 87: not offered here (an older system, a FAT or network volume)
    if err in (1, 50, 87):
        return False
    raise ctypes.WinError(err)


def opened_shared(path):
    """-> `path` open to read; on Windows shared for delete, so a writer's
    swap is never held up by this reader."""
    if os.name != "nt":
        return open(str(path), "rb")
    import msvcrt

    k, h = win_open(path, 0x80000000)
    try:
        return open(msvcrt.open_osfhandle(h, os.O_RDONLY), "rb")
    except BaseException:
        k.CloseHandle(h)
        raise


READ_WAIT = 0.5


def read_again(path, secs=None):
    """-> the bytes of `path`. on Windows a file another process is swapping
    in or holds open is refused for a moment, so a refusal is tried again
    until `secs` (READ_WAIT) are over and only then raised: it never says the
    file is not there. a folder, refused the same way, is raised at once."""
    import time

    end = time.monotonic() + (READ_WAIT if secs is None else secs)
    while True:
        try:
            with opened_shared(path) as f:
                return f.read()
        except PermissionError:
            if time.monotonic() >= end or Path(path).is_dir():
                raise
            time.sleep(0.02)


def load(folder):
    """-> the Manifest in a run folder, or None for a run that has none."""
    import time

    path = Path(folder) / FILE
    for tries in range(10):
        try:
            with opened_shared(path) as f:
                data = json.loads(f.read().decode("utf-8"))
            return Manifest(folder, data) if shaped(data) else None
        except PermissionError:
            # on Windows the file is briefly unreadable while the leg that
            # owns it swaps a new copy in; another process reads it then
            time.sleep(0.02)
        except (OSError, ValueError, RecursionError):
            return None
    return None


def shaped(data):
    """whether `data` has what every reader of a manifest takes for given:
    a run id and a list of step tables, each naming its step and state."""
    steps = data.get("steps") if isinstance(data, dict) else None
    return isinstance(data, dict) and isinstance(data.get("run"), str) \
        and isinstance(steps, list) and all(
            isinstance(s, dict) and "step" in s and "state" in s
            for s in steps)


def legs(folder):
    """-> (the run folders of every leg up to `folder`, first leg first; the
    run id of an earlier leg whose folder is gone, or None).

    a leg names the one it picked up in `resumes`; one written before that
    link names only the run the task started as, in `origin`.
    """
    folder = Path(folder)
    out = [folder]
    seen = set([folder.name])
    m = load(folder)
    while m is not None:
        back = m.resumes or (m.origin if m.origin != m.run else None)
        if not back or back in seen:
            break
        seen.add(back)
        m = load(folder.parent / back)
        if m is None:
            return out[::-1], back
        out.append(folder.parent / back)
    return out[::-1], None


def after_cut(path):
    """-> what a line appended to `path` starts with: the end of a line the
    disk or a kill cut short before it, which would take the new line into
    itself, "" where the last line is whole."""
    try:
        with open(str(path), "rb") as f:
            f.seek(-1, os.SEEK_END)
            return "" if f.read(1) == b"\n" else "\n"
    except OSError:
        return ""


def task_done(folder, step, task, line, handoff):
    """one task of a fanned-out step, written down the moment it finished."""
    from agentweft.guardrails import redact

    row = redact.redacted({
        "step": step, "task": task, "output": handoff.output,
        "verdict": handoff.verdict, "asked": handoff.meta.get("asked")})
    row["line"] = line
    with _writing:
        Path(folder).mkdir(parents=True, exist_ok=True)
        path = Path(folder) / TASKS
        add(path, after_cut(path) + json.dumps(row, ensure_ascii=False) + "\n")


def tasks_done(folder, step):
    """-> {(task, line): row} for every task of `step` the run finished. a
    task is matched on its line too: a plan edited since then is new work."""
    path = Path(folder) / TASKS
    if not path.exists():
        return {}
    out = {}
    for text in path.read_bytes().decode("utf-8", "replace").split("\n"):
        try:
            row = json.loads(text)
        except ValueError:
            continue
        if not isinstance(row, dict) or row.get("step") != step \
                or not row.get("output"):
            continue
        try:
            out[(row["task"], row["line"])] = row
        except (KeyError, TypeError):
            continue
    return out
