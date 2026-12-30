"""the six verbs of a run, one function each: start, status, events, answer,
cancel, resume. every face (the CLI's commands, the MCP server) is a wrapper
over these and adds nothing.

a run is a chain of legs, each one process, and nothing runs between them.
a verb that starts a leg starts `agentweft <flow> ...` with the run's events
on and the id the leg takes picked first, so it can say the id before the
leg has written anything. `detached` starts the leg apart from the caller:
in a process group of its own, out of the caller's job and on a console no
window shows on Windows, so it
runs to its park or its end with the caller gone. the leg's pid, when it was
born and how far apart it was started go in `runs/.legs/<leg id>.json`
(what it printed in `.out` beside it); the leg itself says what process tree
it owns (`runner/tree.py`). that is how `status` tells a leg that died from
one that runs, and how `cancel` knows nothing of a run still runs.

a cancel asks the run to stop (`runner/stopping.py`), so no leg of it starts
from then on, and the run is called cancelled by `settle` alone, once every
leg of it is shown stopped.

a run is named by its first leg's id; every verb takes that or any leg's.
"""
import contextlib
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import (events, manifest, question, result, state, stopping, stops,
               taskstate, tree)

LEGS = ".legs"
# CREATE_BREAKAWAY_FROM_JOB: the leg leaves the job its caller's console or
# host put it in, so closing that window does not end it
BREAKAWAY = 0x01000000


def launched(root, script=None):
    """-> what starts a leg: this interpreter running the agentweft under
    `root`, or the file `script` with that agentweft to import. not `-m`,
    which puts the folder the leg starts in first on its
    path, where a place's own agentweft folder, or a module of its own named
    as one of the standard library's, would be imported instead. `root` goes
    last on the path: it can be a site-packages folder, which python reads
    after the standard library."""
    return [sys.executable, "-c", "\n".join([
        "import sys",
        "sys.path[:] = [p for p in sys.path if p]",
        "import importlib.util, os, runpy",
        "root = " + ascii(str(root)),
        "home = os.path.join(root, 'agentweft')",
        "spec = importlib.util.spec_from_file_location('agentweft',"
        " os.path.join(home, '__init__.py'),"
        " submodule_search_locations=[home])",
        "sys.modules['agentweft'] = importlib.util.module_from_spec(spec)",
        "spec.loader.exec_module(sys.modules['agentweft'])",
        "if root not in sys.path:",
        "    sys.path.append(root)",
        "runpy.run_module('agentweft', run_name='__main__',"
        " alter_sys=True)" if script is None else
        "runpy.run_path(" + ascii(str(script)) + ", run_name='__main__')"])]


LAUNCH = launched(Path(__file__).resolve().parents[2])
# a verb's leg runs on the JSON face, so its exit is the result object's
JSON_FACE = ("--output-format", "json")


def newest(run):
    """-> the folder of the run's newest leg, None for no such run."""
    folders = events.legs_of(run)
    return folders[-1] if folders else None


def alive(pid, born=None):
    """-> whether a process with `pid` runs, None when it cannot be told.
    given when it was `born`, a pid another process now holds reads as
    gone."""
    if not isinstance(pid, int) or pid <= 0:
        return None
    if born:
        return tree.alive(pid, born)
    if sys.platform == "win32":
        import ctypes

        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = kernel.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel.CloseHandle(handle)
        return bool(ok) and code.value == 259
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return not tree.zombie(pid)


def kept(name):
    """-> the folder beside the runs a started leg's pid and output go in,
    named by the leg's id: a leg refused before it began leaves no run
    folder for `--resume` to take as a run."""
    return Path(state.RUNS) / LEGS / name


def leg_of(folder):
    path = Path(str(kept(Path(folder).name)) + ".json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def argv_of(data):
    """-> the argv a leg file `data` keeps, [] when it keeps none or one
    that is not a list."""
    argv = data.get("argv") if isinstance(data, dict) else None
    return argv if isinstance(argv, list) else []


def up(leg):
    """-> whether the leg named `leg` runs: read off what the leg itself
    registered (its own pid and birth: the pid a verb kept may be a
    launcher's), else off the pid a verb kept; None when neither tells."""
    reap()
    said = tree.registered(leg)
    if said is not None:
        return tree.alive(said["pid"], said.get("born"))
    data = leg_of(Path(state.RUNS) / str(leg))
    if not data.get("pid"):
        return None
    return alive(data.get("pid"), data.get("born"))


def working():
    """-> {the folder a run works in: that run's id} for every run working
    now, its leg alive or not known to be dead."""
    root = Path(state.RUNS)
    out = {}
    if not root.is_dir():
        return out
    for folder in root.iterdir():
        if folder.name.startswith(".") or not folder.is_dir():
            continue
        record = manifest.load(folder)
        if record is None or taskstate.of_record(record)[0] != \
                taskstate.WORKING:
            continue
        if up(folder.name) is False:
            continue
        try:
            out[Path(record.data.get("workdir") or "").resolve()] = \
                record.origin
        except (OSError, ValueError, TypeError):
            pass
    return out


def pending(run, after=None):
    """-> the id of a leg a verb started to carry on the run's leg `after`
    (its newest, by default), its process still up or its record already
    written, None when there is none: between an answer and the next leg's
    first record the run is working, not still waiting."""
    folder = Path(state.RUNS) / after if after else newest(run)
    if folder is None:
        return None
    legs = Path(state.RUNS) / LEGS
    if not legs.is_dir():
        return None
    for leg, carries in started_legs():
        if carries != folder.name:
            continue
        # a leg may write its record and end between the two looks
        if recorded(leg) or up(leg) is not False or recorded(leg):
            return leg
    return None


def recorded(leg):
    return (Path(state.RUNS) / leg / manifest.FILE).is_file()


REFUSED_LEG = "the leg that was to carry it on ended before it wrote anything"


def refused_after(leg):
    """-> (the id of a leg a verb started to carry on `leg`, what it printed
    before its end) for the newest one that ended with no record of its
    own: refused before it began (a check of the resume, a flag it did not
    take), so the answer it carried did not land. None when there is none,
    or when the one it ended at is still up or cannot be told dead."""
    found = None
    for other, carries in started_legs():
        if carries != str(leg) or recorded(other):
            continue
        if up(other) is not False:
            return None
        if recorded(other):
            continue
        if found is None or other > found:
            found = other
    if found is None:
        return None
    return found, printed(found) or REFUSED_LEG


def turned_down(leg):
    """-> `refused_after` for a leg that said why it was refused, else None:
    one that was killed as it began, or lost its machine, refused nothing,
    and the question it was to answer still waits."""
    refused = refused_after(leg)
    return None if refused is not None and refused[1] == REFUSED_LEG \
        else refused


def wordless(leg):
    """whether a leg a verb started to carry a run on is gone and wrote no
    record of its own."""
    return "--resume" in argv_of(leg_of(Path(state.RUNS) / str(leg))) and \
        not recorded(leg) and up(leg) is False and not recorded(leg)


def printed(leg):
    """-> the lines leg `leg` printed that are not its result object, ""
    when it printed none or they cannot be read."""
    try:
        text = Path(str(kept(leg)) + ".out").read_bytes().decode(
            "utf-8", "replace")
    except OSError:
        return ""
    out = []
    for line in text.split("\n"):
        line = line.rstrip("\r")
        if not line.strip() or line.lstrip().startswith("{"):
            continue
        out.append(line)
    return "\n".join(out)


def started_legs():
    """-> [(leg id, the leg it carries on or None)] for every leg a verb
    started, read off `.legs/<id>.json`."""
    legs = Path(state.RUNS) / LEGS
    if not legs.is_dir():
        return []
    out = []
    for path in legs.glob("*.json"):
        if path.name.endswith(".tree.json"):
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            continue
        argv = argv_of(data)
        if not argv:
            continue
        after = None
        if "--resume" in argv and argv.index("--resume") + 1 < len(argv):
            after = str(argv[argv.index("--resume") + 1])
        out.append((path.name[:-len(".json")], after))
    return out


def in_progress(place):
    """-> the id of a run working in `place` now, None when none is."""
    return working().get(Path(place).resolve())


def holds():
    """-> {the folder a run is in: (that run's id, its state)} for every run
    that holds its place: one whose newest leg works, its process alive or
    not known to be dead, or one waiting on the operator's answer. a run
    stopped, failed, cancelled or completed holds nothing. read off each
    run's newest leg alone: an older leg that waited on a question says
    nothing of the run once a later one carried it on."""
    root = Path(state.RUNS)
    if not root.is_dir():
        return {}
    loaded = {}
    for folder in root.iterdir():
        if folder.name.startswith(".") or not folder.is_dir():
            continue
        record = manifest.load(folder)
        if record is not None:
            loaded[folder.name] = record
    carried = set(r.resumes for r in loaded.values() if r.resumes)
    newest_of = {}
    for name, record in loaded.items():
        if name in carried:
            continue
        if name > newest_of.get(record.origin, ""):
            newest_of[record.origin] = name
    out = {}
    for origin, name in newest_of.items():
        record = loaded[name]
        was, _ = taskstate.of_record_asked(record)
        if was == taskstate.WORKING and up(name) is False:
            continue
        if was not in (taskstate.WORKING, taskstate.INPUT):
            continue
        if was == taskstate.INPUT and turned_down(name) is not None:
            continue
        try:
            out[Path(record.data.get("workdir") or "").resolve()] = (origin,
                                                                     was)
        except (OSError, ValueError, TypeError):
            pass
    return out


def run_of(leg):
    """-> the id of the run `leg` is a leg of: its record's, else the run
    the leg a verb started carries on, read back to a leg with a record;
    the furthest leg reached when nothing says more."""
    seen = set()
    while leg not in seen:
        seen.add(leg)
        record = manifest.load(Path(state.RUNS) / leg)
        if record is not None:
            return record.origin
        argv = argv_of(leg_of(Path(state.RUNS) / leg))
        if "--resume" not in argv or argv.index("--resume") + 1 >= len(argv):
            break
        leg = str(argv[argv.index("--resume") + 1])
    return leg


def now():
    return datetime.datetime.now()


def write_leg(run_id, data):
    manifest.written_whole(Path(str(kept(run_id)) + ".json"),
                           json.dumps(data).encode("utf-8"))


def new_id(flow):
    """-> a leg id no other leg has or will take: `runs/.legs/<id>.json` is
    created exclusively as it is picked, so two starts in one second, from
    one process or two, step on to -2, -3."""
    base = flow + "-" + now().strftime("%Y-%m-%d-%H%M%S")
    folder = Path(state.RUNS) / LEGS
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise ValueError(unwritten(folder, e))
    run_id, n = base, 1
    while True:
        if not os.path.lexists(str(Path(state.RUNS) / run_id)):
            try:
                put_new(str(kept(run_id)) + ".json", "{}")
                return run_id
            except FileExistsError:
                pass
            except OSError as e:
                raise ValueError(unwritten(folder, e))
        n = n + 1
        run_id = base + "-" + str(n)


class Unwritten(ValueError):
    """the runs folder takes no write for now: a full disk, or one mounted
    read-only."""


def unwritten(folder, e):
    """-> the one line for a verb that cannot write in `folder`."""
    return ("agentweft cannot write in " + str(folder) + ": "
            + (e.strerror or str(e)))


def put_new(path, text):
    """write `text` to a file created at `path` by this call alone; raises
    FileExistsError when something has that name already."""
    for again in (True, False):
        try:
            with open(path, "x", encoding="utf-8") as f:
                stopping.whole(f, path, text)
            return
        except PermissionError:
            # windows says this, not FileExistsError, of a folder that has the
            # name and of a file being deleted; one gone since is tried again
            if os.path.lexists(str(path)):
                raise FileExistsError(str(path) + " is there") from None
            if not again:
                raise


# how long a place's hold with no live pid behind it is still honoured: the
# gap between taking it and the leg's pid being written
HOLD_FRESH = 60


def within(secs, stamp):
    """whether the wall clock's `stamp` is no more than `secs` old. one that
    far ahead of the clock is from before the clock was set back, and counts
    as old: read as new, it would stand until the clock came round to it."""
    return abs(time.time() - stamp) < secs


def hold_path(place):
    import hashlib

    key = os.path.normcase(os.path.abspath(str(Path(place).resolve())))
    return Path(state.RUNS) / LEGS / ("place-" + hashlib.sha256(
        key.encode("utf-8")).hexdigest()[:16] + ".lock")


def hold(place, run_id, pid=None, origin=None):
    """take `place` for the leg `run_id` of the run `origin` (the leg's own
    id when it is the first), exclusively; raises FileExistsError when
    something holds it already."""
    path = hold_path(place)
    path.parent.mkdir(parents=True, exist_ok=True)
    put_new(path, json.dumps({"run": run_id, "origin": origin or run_id,
                              "pid": pid, "born": tree.born(pid),
                              "place": str(place)}))


def holder_run(place):
    """-> (the run holding `place`, the leg that holds it) as `holder` reads
    the hold, the run read off the hold's `origin` or the leg's own record;
    None when nothing holds it."""
    leg = holder(place)
    if leg is None:
        return None
    if not leg:
        return "", ""
    try:
        data = json.loads(hold_path(place).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        data = None
    origin = data.get("origin") if isinstance(data, dict) and \
        data.get("run") == leg else None
    if not isinstance(origin, str) or not origin or origin == leg:
        origin = run_of(leg)
    return origin, leg


def holder(place):
    """-> the run holding `place`, "" for a hold that cannot be read but is
    still fresh, None when nothing holds it."""
    path = hold_path(place)
    try:
        raw = path.read_text(encoding="utf-8")
        fresh = within(HOLD_FRESH, path.stat().st_mtime)
    except OSError:
        return None
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict) or not isinstance(data.get("run"), str):
        return "" if fresh else None
    pid = data.get("pid")
    if isinstance(pid, int):
        return data["run"] if alive(pid, data.get("born")) is not False \
            else None
    return data["run"] if fresh else None


def take(place, run_id, pid=None, after=None, origin=None):
    """hold `place` for `run_id`; raises ValueError while another leg
    holds it. a hold whose leg is gone is taken over once nothing of that
    leg's tree runs, and one held by `after` (the leg this one carries on,
    which may still be closing after it parked) is waited for first."""
    end = time.monotonic() + stopping.ASKED_WAIT
    for _ in range(2):
        try:
            return hold(place, run_id, pid, origin)
        except FileExistsError:
            seen, by = holding(place)
            while by is not None and after is not None and by == after and \
                    time.monotonic() < end:
                time.sleep(0.1)
                seen, by = holding(place)
            if by is not None:
                raise ValueError(str(place) + " has a run in progress: "
                                 + (by or "a leg starting"))
            gone = hold_of(seen)
            if gone and swept(gone) is False:
                raise ValueError(str(place) + " still has processes of " + gone
                                 + ", whose leg is gone, running")
            if seen is not None and not taken_over(place, seen):
                raise ValueError(str(place) + " has a run in progress: a leg"
                                 " that took it over just now")
    raise ValueError(str(place) + " has a run in progress: a leg starting")


def took_or_let_go(run_id, place, pid, **more):
    """`take` for a leg id just picked; an id refused its place is let go,
    since no leg ever has it."""
    try:
        take(place, run_id, pid, **more)
    except OSError as e:
        unpicked(run_id)
        raise ValueError(unwritten(kept(run_id).parent, e))
    except BaseException:
        unpicked(run_id)
        raise


def unpicked(run_id):
    named = Path(str(kept(run_id)) + ".json")
    if not removed(named):
        # left as written it names a process that goes on, and no cancel
        # sees the run end while that one lives
        with contextlib.suppress(OSError):
            named.write_text("{}", encoding="utf-8")
    for end in (".task.md", ".answer"):
        with contextlib.suppress(OSError):
            Path(str(kept(run_id)) + end).unlink()


def words_kept(run_id, end, text, place):
    """-> the file `text` is handed to the leg `run_id` in. a disk that takes
    no more lets the id and its `place` go, since no leg starts."""
    path = Path(str(kept(run_id)) + end)
    try:
        path.write_bytes(text.encode("utf-8"))
    except OSError as e:
        if place:
            release(place, run_id)
        unpicked(run_id)
        raise ValueError(unwritten(path.parent, e))
    return path


def holding(place):
    """-> (the hold's text as read, the run holding `place` or None): a
    hold read as stale still holds while the leg it names runs by what
    that leg registered, whether or not its pid was ever named on it."""
    seen = read_hold(place)
    by = holder(place)
    if by is None:
        named = hold_of(seen)
        said = tree.registered(named) if named else None
        if said is not None and tree.alive(said["pid"],
                                           said.get("born")) is True:
            by = named
    return seen, by


def read_hold(place):
    try:
        return hold_path(place).read_text(encoding="utf-8")
    except OSError:
        return None


def hold_of(seen):
    """-> the leg id a hold's text names, None when it names none."""
    try:
        data = json.loads(seen or "")
    except (ValueError, RecursionError):
        return None
    run = data.get("run") if isinstance(data, dict) else None
    return run if isinstance(run, str) and run else None


def swept(leg):
    """-> whether nothing of the tree of `leg`, a leg that is gone, runs
    after what was left of it is ended: True, False, or None when it cannot
    be told (a leg that registered nothing, or one not known to be gone: a
    leg still running is never ended here)."""
    said = tree.registered(leg)
    if said is None:
        return None
    if tree.proved(leg, said) is not None:
        return True
    if tree.alive(said["pid"], said.get("born")) is not False:
        return None
    empty = tree.empty(leg, said) is True or tree.kill(leg, said=said)
    if empty:
        # the leg's own end or its reaper takes it away, unless both were
        # killed
        shutil.rmtree(str(tree.scratch_path(leg)), ignore_errors=True)
    return empty


# how long a start waits for another's change of a hold: each holds the
# door only around a read and an unlink or a write
DOOR_WAIT = 5.0


@contextlib.contextmanager
def door_held(place):
    """-> whether this process holds the door of `place`, the one lock
    every change of its hold is made under: a stale hold taken over, a hold
    let go, a pid named on it. the lock is the operating system's, on a file
    never deleted, so a start killed holding it holds nothing."""
    from agentweft.guardrails import factsguard

    path = hold_path(place)
    fh = factsguard.take(path.with_name(path.name + ".door"), wait=DOOR_WAIT)
    try:
        yield fh is not None
    finally:
        if fh is not None:
            factsguard.give(fh)


def taken_over(place, seen):
    """remove the stale hold `seen` (its text as read) under the door; ->
    whether it was that hold, or no hold is there any more. no other change
    of the hold lands between its re-read and its unlink."""
    path = hold_path(place)
    with door_held(place) as held:
        if not held:
            return False
        try:
            now = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            # its leg let it go after it was read: nothing is in the way, and
            # the exclusive create after this still lets one start take it
            return True
        except OSError:
            return False
        return now == seen and removed(path)


def removed(path, tries=5):
    """unlink the hold or the leg file at `path`; -> whether it is gone."""
    for i in range(tries):
        try:
            path.unlink()
            return True
        except FileNotFoundError:
            return True
        except PermissionError:
            # on Windows one another process has open for its read cannot
            # be unlinked until that read closes it, a moment later
            if i + 1 < tries:
                time.sleep(0.05)
        except OSError:
            return False
    return False


def held_for(path, run_id):
    """whether the hold at `path` reads as taken for `run_id`."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return False
    return isinstance(data, dict) and data.get("run") == run_id


def not_for(path, run_id):
    """whether the hold at `path` is gone or names a run other than
    `run_id`; text that cannot be read as a hold is neither."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return True
    except (OSError, ValueError, RecursionError):
        return False
    run = data.get("run") if isinstance(data, dict) else None
    return isinstance(run, str) and run != run_id


def release(place, run_id):
    path = hold_path(place)
    # read once before the door, so a run that held no place makes no lock
    # file for it; a hold read while its pid is written in place reads
    # half-written and is judged again under the door
    if not_for(path, run_id):
        return
    with door_held(place) as held:
        if held and held_for(path, run_id):
            removed(path)


def held_by(place, run_id, pid):
    """name the started leg's pid on the hold `run_id` took, unless that leg
    has already ended and let it go."""
    path = hold_path(place)
    if not held_for(path, run_id):
        return
    born = tree.born(pid)
    with door_held(place) as held:
        if held and held_for(path, run_id):
            try:
                origin = json.loads(path.read_text(
                    encoding="utf-8")).get("origin")
            except (OSError, ValueError, AttributeError, RecursionError):
                origin = None
            # on a disk that filled since, the hold stands as it was taken:
            # the leg runs, and its own registration names it
            with contextlib.suppress(OSError):
                manifest.written_whole(path, json.dumps(
                    {"run": run_id, "origin": origin or run_id, "pid": pid,
                     "born": born, "place": str(place)}).encode("utf-8"))


def let_go(leg):
    """at the end of `leg`, any end: the place its run works in, and the
    place it was started in when that is another (a run in a worktree), are
    no longer held for it."""
    record = manifest.load(Path(state.RUNS) / str(leg))
    place = record.data.get("workdir") if record is not None else None
    if place:
        release(place, str(leg))
    argv = argv_of(leg_of(Path(state.RUNS) / str(leg)))
    if "--workdir" in argv[:-1]:
        started_in = argv[argv.index("--workdir") + 1]
        if started_in != place:
            release(started_in, str(leg))


def spawn(argv, run_id, env, detached):
    """start one leg; -> its pid, or (blocking) its exit code once done."""
    from .begin import RUN_ID

    base = kept(run_id)
    base.parent.mkdir(parents=True, exist_ok=True)
    by = env.get(events.ANSWER_BY) or "operator:cli"
    env = dict(os.environ, **env)
    env[events.ON] = "1"
    env[RUN_ID] = run_id
    env[events.ANSWER_BY] = by
    env["PYTHONIOENCODING"] = "utf-8"
    full = list(LAUNCH) + list(argv) + [JSON_FACE[0], JSON_FACE[1]]
    output = Path(str(base) + ".out")
    if not detached:
        p = subprocess.Popen(full, env=env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             encoding="utf-8", errors="replace")
        try:
            said, told = p.communicate()
        except BaseException:
            let_end(p, run_id, by)
            raise
        with contextlib.suppress(OSError):
            output.write_text(said + told, encoding="utf-8")
        return p.returncode
    try:
        out = open(output, "ab")
    except OSError as e:
        unpicked(run_id)
        raise ValueError(unwritten(output.parent, e))
    kw = {"env": env, "stdin": subprocess.DEVNULL, "stdout": out,
          "stderr": subprocess.STDOUT}
    apart = "session"
    try:
        if sys.platform == "win32":
            # a hidden console, not none: a leg with no console makes every
            # console program it starts open a window of its own
            flags = (subprocess.CREATE_NO_WINDOW
                     | subprocess.CREATE_NEW_PROCESS_GROUP)
            try:
                p = subprocess.Popen(full, creationflags=flags | BREAKAWAY,
                                     **kw)
                apart = "breakaway"
            except OSError:
                # a job that refuses breakaway still lets the leg start, in
                # a group of its own; it then ends when that job is closed
                p = subprocess.Popen(full, creationflags=flags, **kw)
                apart = "group"
        else:
            p = subprocess.Popen(full, start_new_session=True, **kw)
    finally:
        out.close()
    if sys.platform != "win32":
        with REAPING:
            STARTED.append(p)
    # the leg runs from here on, so a disk that filled since may not make its
    # start read as one that failed: what the leg registers names it as well
    with contextlib.suppress(OSError):
        write_leg(run_id, {"pid": p.pid, "born": tree.born(p.pid),
                           "apart": apart, "argv": list(argv)})
    return p.pid


def let_end(p, run_id, by):
    """the caller waiting on an attached leg was interrupted: the leg is
    asked to stop as a cancel asks it and waited for, so it ends its calls,
    removes what it made and writes its end; it is killed only once it is
    past the time a leg asked is given, or the caller is interrupted
    again."""
    try:
        stopping.ask(run_id, by)
        p.communicate(timeout=stopping.ASKED_WAIT + stopping.KILLED_WAIT)
    except BaseException:
        p.kill()
        p.wait()
    finally:
        try:
            stopping.path(run_id).unlink()
        except OSError:
            pass


# elsewhere than Windows a child that ended stays in the process table, and
# reads as running, until its parent reads its exit
STARTED = []
REAPING = threading.Lock()


def reap():
    """read the exit of every leg this process started apart from itself
    that has ended. -> their pids."""
    if sys.platform == "win32":
        return []
    out = []
    with REAPING:
        for p in list(STARTED):
            if p.poll() is not None:
                STARTED.remove(p)
                out.append(p.pid)
    return out


def flow_args():
    from .prompts import FLOW_ROOT

    out = ["--flows", str(Path(FLOW_ROOT[0]).resolve())]
    return out


def flows_of(kept, flow):
    """-> the --flows the next leg of a run of `flow` starts with: the folder
    this process was pointed at (--flows, or a server's own), else the folder
    the run's newest leg kept in its manifest (`kept`) while it still holds
    the flow, so a verb from any terminal finds the flow the run started
    from, else the one a start from here would read."""
    from .prompts import FLOW_ROOT

    if "--flows" in sys.argv or FLOW_ROOT[0] != "flows" or not kept \
            or not os.path.isdir(os.path.join(kept, flow)):
        return flow_args()
    return ["--flows", str(Path(kept).resolve())]


def off_day(flow):
    """whether `flow` keeps a schedule that is not due today: a start asked
    now runs it anyway (--force), and a flow due today starts without that
    flag, so the handoff's carry-on line and the leg an answer starts carry
    the same flags. False when the flow file cannot be read: the leg says
    why."""
    from .config import config, due

    try:
        return not due(config(flow))
    except (OSError, ValueError):
        return False


def start(flow, task=None, place=None, task_by="operator:cli", args=(),
          detached=False, start=None):
    """-> {"run", "exit" or "pid"}: start a run of `flow` on `task` in
    `place`. `start` is what the face that starts it saw of the start
    (`events.start_said`), kept on the run's manifest. raises ValueError
    for a flow name kept for a command, a `task_by` off its list, or a
    place a run already works in."""
    from .cli import reserved

    if reserved(flow):
        raise ValueError(reserved(flow))
    wrong = events.task_by_wrong(task_by)
    if wrong:
        raise ValueError(wrong)
    if place is not None:
        busy = in_progress(place)
        if busy:
            raise ValueError(str(place) + " has a run in progress: " + busy)
    run_id = new_id(flow)
    if place is not None:
        took_or_let_go(run_id, place, None if detached else os.getpid())
    argv = [flow] + (["--force"] if off_day(flow) else []) + flow_args()
    if place is not None:
        argv = argv + ["--workdir", str(place)]
    if task is not None:
        held = words_kept(run_id, ".task.md", task, place)
        argv = argv + ["--task-file", str(held)]
    argv = argv + list(args)
    got = None
    env = {events.TASK_BY: task_by,
           events.START: json.dumps(start) if start else ""}
    try:
        got = spawn(argv, run_id, env, detached)
    finally:
        if place is not None and (got is None or not detached):
            release(place, run_id)
    if place is not None and detached:
        held_by(place, run_id, got)
    return {"run": run_id, ("pid" if detached else "exit"): got}


def status(run):
    """-> the result object of the run, with `alive` for its newest leg
    (None when nothing tells: no pid kept and no tree registered) and
    `apart`, how far from its caller it was started; None for no such run.
    a run asked to stop is settled here when it can be (`settle`), so a
    poll completes a cancel whose canceller is gone; until then it carries
    `stopping`, the ask, and a cancelled run carries the `proof` it was
    closed on. a cancel cut off before its head and its journal line were
    written has them written here, and so has a handoff its leg could not
    write (`retold`)."""
    found = looked(run)
    if found is not None and found["status"] != taskstate.WORKING and \
            retold(found["run"], found["leg"]):
        found = looked(run)
    if found is None or found["status"] in (taskstate.COMPLETED,
                                            taskstate.CANCELLED):
        return proved(found)
    asked = stopping.held(found["run"])
    if asked is None:
        return found
    try:
        closed = settle(run)
    except Unwritten:
        # nothing can be written there for now, and a later poll closes it
        closed = None
    if closed is not None:
        found = looked(run)
        if found is not None and found["status"] in (taskstate.COMPLETED,
                                                     taskstate.CANCELLED):
            return proved(found)
    if found is not None:
        found["stopping"] = asked
    return found


def proved(found):
    """-> `found`, a cancelled run with the proof it was closed on, and
    `place`, what became of its place, and `unread`, the ledgers it could
    not read, when the close said (`closed_on`): the head says them too, but
    a leg that wrote no handoff has no head."""
    if found is None or found["status"] != taskstate.CANCELLED:
        return found
    record = manifest.load(Path(state.RUNS) / str(found["leg"]))
    said = (record.data.get("cancelled") if record is not None else None) \
        or (stopping.held(found["run"]) or {}).get("cancelled") or {}
    found["proof"] = said.get("proof") if isinstance(said, dict) else None
    for key in ("place", "unread"):
        if isinstance(said, dict) and said.get(key):
            found[key] = said[key]
    return found


CUT_END = ("every step passed, and the leg ended before its handoff,"
           " acceptance checks and retro were written; a resume writes them")
CUT_AFTER = ("the leg was cut off after %s, before it wrote its end; a resume"
             " carries it on")


def said_stop(run):
    """a leg that kept its stop held while it wrote its end (`Manifest.stop`)
    and died before it said it stopped is said stopped here, as its own
    `stopped_now` would have: the run reads as the stop it holds and the
    question it asked is emitted. a leg not known to be dead is left."""
    folder = newest(run)
    if folder is None:
        return
    record = manifest.load(folder)
    if record is None or record.data.get("state") != manifest.RUNNING or \
            not record.data.get("stopped") or record.data.get("cancelled"):
        return
    if up(folder.name) is not False:
        return
    record.stopped_now()
    with contextlib.suppress(OSError):
        record.save()


def looked(run):
    """-> the result object of the run as its records and its newest leg's
    process say, nothing settled but a dead leg's held stop (`said_stop`).
    a dead leg cut off in its end says so in `outcome` (CUT_END)."""
    for read in range(2):
        said_stop(run)
        found = result.of_run(run)
        if found is None:
            return unstarted(run)
        leg = leg_of(Path(state.RUNS) / str(found["leg"]))
        found["alive"] = up(found["leg"])
        found["apart"] = leg.get("apart")
        state_, reason = taskstate.of_ask(
            found["status"], found["reason"],
            manifest.load(Path(state.RUNS) / str(found["leg"])),
            stopping.held(found["run"]))
        if (state_, reason) != (found["status"], found["reason"]):
            found.update(status=state_, reason=reason, exit=None)
            return found
        if found["status"] == taskstate.INPUT:
            refused = turned_down(found["leg"])
            if refused is not None:
                return carried_on_refused(found, *refused)
        state_, reason = taskstate.of_leg(found["status"], found["reason"],
                                          found["alive"])
        if (state_, reason) == (found["status"], found["reason"]):
            return found
        # the leg may have saved its end and exited between the two reads:
        # it is dead only if its record still says running after it
        if read == 1:
            found.update(status=state_, reason=reason,
                         exit=taskstate.exit_of(state_, reason))
            record = manifest.load(Path(state.RUNS) / str(found["leg"]))
            after = result.cut_off(found)
            if found["outcome"] is None and record is not None and \
                    record.all_passed:
                found["outcome"] = CUT_END
            elif found["outcome"] is None and after:
                found["outcome"] = CUT_AFTER % after
    return found


def carried_on_refused(found, leg, said):
    """-> `found`, a run waiting on a question whose answer's leg `leg` was
    refused before it began, as failed: nothing carries it on from here
    without the operator, and the head is what refused it, said first."""
    found = dict(found)
    head = "the answer did not carry " + str(found["run"]) + " on: leg " \
        + str(leg) + " was refused before it began:\n" + said
    found.update(leg=leg, status=taskstate.FAILED,
                 reason=taskstate.COULD_NOT_START,
                 exit=taskstate.exit_of(taskstate.FAILED,
                                        taskstate.COULD_NOT_START),
                 outcome=head.split("\n")[0], head=head, questions=[],
                 alive=False, refused=said)
    return found


def unstarted(run):
    """-> the result object of a run a verb started whose first leg has not
    written its folder: working while its process is up, else what the leg
    printed as it was refused; None when no verb started a leg of that id."""
    if not isinstance(run, str) or not run or Path(run).name != run:
        return None
    data = leg_of(Path(state.RUNS) / run)
    argv = argv_of(data)
    if not argv:
        return None
    flow = str(argv[0])
    living = up(run)
    if living is not False:
        found = result.refused(flow, None)
        found.update(run=run, leg=run, status=taskstate.WORKING, reason=None,
                     exit=None, alive=living, apart=data.get("apart"))
        return found
    closed = (stopping.held(run) or {}).get("cancelled")
    if closed:
        found = result.refused(flow, None)
        found.update(run=run, leg=run, status=taskstate.CANCELLED,
                     reason=taskstate.INTERRUPTED,
                     exit=taskstate.exit_of(taskstate.CANCELLED),
                     outcome="cancelled by " + str(closed.get("by")),
                     alive=False, apart=data.get("apart"))
        return found
    said = None
    try:
        lines = Path(str(kept(run)) + ".out").read_bytes().decode(
            "utf-8", "replace").split("\n")
        for line in reversed(lines):
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict) and obj.get("type") == "result":
                said = obj
                break
    except OSError:
        pass
    found = said or result.refused(flow, "the leg ended before it wrote"
                                   " anything")
    found.update(run=run, leg=run, alive=False, apart=data.get("apart"))
    return found


def of_events(run, since=0):
    """-> the run's events with a seq above `since`."""
    return events.of_run(run, since)


def questions(run):
    said_stop(run)
    found = result.of_run(run)
    return None if found is None else found["questions"]


def answer(run, option, text="", question_id=None, by="operator:cli",
           detached=False):
    """-> {"run", "leg", "exit" or "pid"}: answer the run's open question
    and start its next leg. raises ValueError when the run waits on no
    question, `question_id` is not the open one, the option or text does
    not answer it, `by` is not how an answer comes, or the answer is relayed
    for a run whose folder's own settings carry a hook (`clients.refused_in`)."""
    if by == "lead" or events.answer_by_wrong(by):
        raise ValueError(events.answer_by_wrong(by) or "lead answers only"
                         " under the operator's you decide")
    said_stop(run)
    found = result.of_run(run)
    if found is None:
        raise ValueError(never_began(run, ", not waiting on a question"))
    refused = turned_down(found.get("leg")) \
        if found["status"] == taskstate.INPUT else None
    if refused is not None:
        found = carried_on_refused(found, *refused)
    if found["status"] != taskstate.INPUT or not found["questions"]:
        raise ValueError(str(run) + " is " + found["status"]
                         + ", not waiting on a question"
                         + (": " + found["outcome"] if refused else ""))
    q = found["questions"][0]
    if question_id is not None and question_id != q["id"]:
        raise ValueError(str(question_id) + " is not the open question: "
                         + q["id"])
    from .ending import cap_of

    kept = manifest.load(newest(run)).data
    if str(by).startswith("relayed:") and kept.get("workdir"):
        from agentweft import clients

        refused = clients.refused_in(
            kept["workdir"], run, [o.get("id") for o in q.get("options") or []])
        if refused:
            raise ValueError(refused)
    cap = cap_of((kept.get("stopped") or {}).get("why") or "")
    more = question.resume_args(q, option, text, cap=cap)
    return next_leg(run, found, more, {events.ANSWER_BY: by}, detached)


def next_leg(run, found, more, env, detached):
    """start the leg after the run's newest one, holding the place it works
    in while it runs. refused while the run is asked to stop, and while
    anything the newest leg left behind it still runs."""
    if stopping.held(found["run"]):
        raise ValueError(str(found["run"]) + " is being cancelled, so no leg"
                         " of it starts")
    folder = newest(run)
    if swept(folder.name) is False:
        raise ValueError(str(found["run"]) + ": what its leg " + folder.name
                         + " started still runs")
    retold(found["run"], folder.name)
    kept_ = manifest.load(folder).data
    place = kept_.get("workdir")
    run_id = new_id(found["flow"])
    if place:
        took_or_let_go(run_id, place, None if detached else os.getpid(),
                       after=folder.name, origin=found["run"])
    # read again now that no other leg of the run can start: what was asked
    # for was asked of the run as `found` says it
    by = newest(run)
    if by is not None and by.name != (found.get("leg") or folder.name):
        if place:
            release(place, run_id)
        unpicked(run_id)
        raise ValueError(str(found["run"]) + " was carried on by " + by.name
                         + " meanwhile, so this starts no leg: agentweft"
                         " status " + str(found["run"]) + " says how it"
                         " stands now")
    more = list(more)
    if "--answer" in more:
        # a pasted answer can exceed the command line's length limit, which
        # Windows reports as a missing file
        i = more.index("--answer")
        held = words_kept(run_id, ".answer", more[i + 1], place)
        more[i:i + 2] = ["--answer-file", str(held)]
    argv = [found["flow"], "--resume", folder.name] + flows_of(
        kept_.get("flows"), found["flow"]) + more
    got = None
    try:
        # named as coming before the ask is looked for once more: a cancel
        # then waits for this leg (`pending`), or its ask is seen here
        me = os.getpid()
        try:
            write_leg(run_id, {"pid": me, "born": tree.born(me),
                               "argv": argv})
        except OSError as e:
            raise ValueError(unwritten(kept(run_id).parent, e))
        if stopping.held(found["run"]):
            raise ValueError(asked_first(found["run"], folder))
        got = spawn(argv, run_id, env, detached)
    finally:
        if not detached:
            # the caller saw how it ended; kept, a leg refused before it
            # began would read as an answer no other can be given after
            with contextlib.suppress(OSError):
                write_leg(run_id, {})
        if got is None:
            unpicked(run_id)
        if place and (got is None or not detached):
            release(place, run_id)
    if place and detached:
        held_by(place, run_id, got)
    return {"run": found["run"], "leg": run_id,
            ("pid" if detached else "exit"): got}


def asked_first(run, folder):
    record = manifest.load(folder)
    if record is not None and record.data.get("cancelled"):
        return str(run) + " is cancelled, so no leg of it starts"
    return str(run) + " is being cancelled, so no leg of it starts"


def never_began(run, why):
    """-> why a verb refuses `run`, which has no record of its own: no such
    run, or one whose first leg a verb started and that never wrote its
    folder, said as `status` reads it."""
    early = unstarted(run)
    if early is None:
        return "no run called " + str(run)
    if early["status"] == taskstate.WORKING:
        return str(run) + " is working"
    return str(run) + " is " + early["status"] + why


def resume(run, args=(), detached=False):
    """-> {"run", "leg", "exit" or "pid"}: start the next leg of a run that
    died or was left waiting. raises ValueError for a run paused for its go
    or waiting at its cap: only an answer carries those on."""
    found = result.of_run(run)
    if found is None:
        raise ValueError(never_began(run, "; its first leg ended before it"
                                     " wrote anything, so there is nothing"
                                     " to carry on"))
    if found["status"] in (taskstate.COMPLETED, taskstate.CANCELLED):
        raise ValueError(str(run) + " is " + found["status"]
                         + "; there is nothing to carry on")
    if found["status"] == taskstate.WORKING and up(found["leg"]) is True:
        raise ValueError(str(run) + " is working")
    if any(str(a).startswith("--answer") for a in args):
        raise ValueError("a resume carries no answer: answer the run's"
                         " question with answer, which records how it came")
    waits = (found.get("questions") or [{}])[0] \
        if found["status"] == taskstate.INPUT else {}
    if waits.get("kind") == question.PAUSE:
        raise ValueError(str(run) + " is paused for the operator's go, and a"
                         " resume would pass for it with no answer recorded:"
                         " agentweft answer " + str(run) + " --option go")
    if waits.get("kind") == question.BUDGET:
        raise ValueError(str(run) + " is waiting at its cap, and a resume"
                         " with a higher cap would lift it as a decision"
                         " stamped operator:cli, not as the answer to its"
                         " question: agentweft answer " + str(run)
                         + " --option raise --text <the new cap>")
    return next_leg(run, found, list(args), {}, detached)


class Ended(ValueError):
    """the run had already ended (completed or cancelled) when it was asked
    to be cancelled; `found` is its result object."""

    def __init__(self, message, found=None):
        ValueError.__init__(self, message)
        self.found = found


class StillRuns(ValueError):
    """the run was asked to stop, its legs were ended from outside past the
    deadline, and something of it still runs, or its legs cannot be shown
    stopped; `pids` are the processes still seen."""

    def __init__(self, message, pids=()):
        ValueError.__init__(self, message)
        self.pids = sorted(set(pids))


FINISHING = ("%s is not cancelled: every step passed, and it is writing its"
             " handoff, acceptance checks and retro; it reads completed once"
             " they are written")


def finishing(found):
    """whether the run of the result object `found` is in its end, every
    step passed (`Manifest.finishing`)."""
    if found["status"] != taskstate.WORKING:
        return False
    record = manifest.load(Path(state.RUNS) / found["leg"])
    return record is not None and record.finishing


def legs_in(origin):
    """-> the id of every leg of the run `origin`: those with a record,
    those a verb started to carry it on, and those whose tree says it is
    theirs, written or not."""
    names = set(Path(f).name for f in events.legs_of(origin)) | {origin}
    started = started_legs()
    more = True
    while more:
        more = False
        for leg, after in started:
            if after in names and leg not in names:
                names.add(leg)
                more = True
    folder = tree.folder()
    if folder.is_dir():
        for path in folder.glob("*.tree.json"):
            leg = path.name[:-len(".tree.json")]
            said = tree.registered(leg)
            if said is not None and said.get("run") == origin:
                names.add(leg)
    return sorted(names)


def judged(leg):
    """-> (stopped, the proof or the pids still seen) of one leg: stopped is
    True once nothing of it runs, False while something does, None when it
    cannot be told. a leg's end proves it only when it proves the kind the
    leg registered (`tree.proved`); else its registered tree read empty
    does; a leg that registered nothing (it ran before trees were kept, or
    its registration is gone) is stopped once its pid is gone or, with no
    pid, once its record no longer says running."""
    said = tree.registered(leg)
    if tree.ended(leg) is not None and said is not None and \
            tree.alive(said["pid"], said.get("born")):
        # the end is written as the leg's last act, a moment before its
        # process is gone
        return False, [said["pid"]]
    proof = tree.proved(leg, said)
    if proof is not None:
        return True, proof
    if said is not None:
        empty = tree.empty(leg, said)
        if empty is True:
            return True, (tree.LEG_EXIT if said["kind"] == tree.NONE
                          else said["kind"])
        if empty is False:
            return False, tree.members(leg, said) or [said["pid"]]
        return None, [said["pid"]]
    data = leg_of(Path(state.RUNS) / leg)
    pid = data.get("pid")
    if isinstance(pid, int) and pid > 0:
        living = alive(pid, data.get("born"))
        if living is False:
            return True, tree.LEG_EXIT
        return (False if living else None), [pid]
    record = manifest.load(Path(state.RUNS) / leg)
    if record is None:
        return True, None
    if record.data.get("state") != manifest.RUNNING:
        return True, tree.LEG_EXIT
    return None, []


def read_legs(origin):
    """-> ({leg: proof} of the legs shown stopped, {leg: pids} of the rest)."""
    stopped, rest = {}, {}
    for leg in legs_in(origin):
        done, said = judged(leg)
        if done:
            stopped[leg] = said
        else:
            rest[leg] = said or []
    return stopped, rest


def ended_from_outside(rest):
    """end, from outside, the tree of every leg in `rest` that registered
    one and left no end proving it empty: for legs whose threads are all
    wedged past the deadline, and those whose close could not show it."""
    for leg in rest:
        said = tree.registered(leg)
        if said is not None and tree.proved(leg, said) is None:
            tree.kill(leg, said=said)


UNREAD_LEDGER = ("a leg of the run is gone and its list of processes could not"
                 " be read, so one it started may still run and none was"
                 " ended: %s")


def settle(run):
    """-> the proof a run asked to stop was closed on, writing `cancelled`
    on it: the one writer of `cancelled`. it is written only when every leg
    of the run is shown stopped (`judged`) and no leg a verb started to carry
    it on is pending; else -> None and nothing is written. past the ask's
    deadline what is left is ended from outside first, never a leg writing
    its end (`finishing`) while it lives. a leg that is gone and whose ledger
    still cannot be read then holds the run open no longer: the close names
    the file (`UNREAD_LEDGER`). idempotent. raises Unwritten when the close
    cannot be written."""
    found = result.of_run(run)
    origin = found["run"] if found is not None else run
    asked = stopping.held(origin)
    if asked is None:
        return None
    record = manifest.load(Path(state.RUNS) / found["leg"]) \
        if found is not None else None
    if record is not None and record.data.get("cancelled"):
        said = record.data["cancelled"]
        return said.get("proof") if isinstance(said, dict) else None
    if found is None and asked.get("cancelled"):
        return asked["cancelled"].get("proof")
    if found is not None and found["status"] == taskstate.COMPLETED:
        return None
    if record is not None and record.finishing and \
            up(found["leg"]) is not False:
        return None
    stopped, rest = read_legs(origin)
    asked = stopping.restamped(origin, asked)
    unread = []
    if rest and time.time() >= asked["at"] + stopping.ASKED_WAIT:
        ended_from_outside(rest)
        stopped, rest = read_legs(origin)
        for leg in sorted(rest):
            said = tree.registered(leg)
            ledger = tree.unread(leg, said) if said is not None else None
            if ledger is not None:
                unread.append(str(ledger))
                del rest[leg]
                stopped[leg] = tree.LEG_EXIT
    if rest or pending(run) is not None:
        return None
    proofs = [p for p in stopped.values() if p]
    proof = tree.LEG_EXIT if not proofs or tree.LEG_EXIT in proofs \
        else proofs[-1]
    said = {"by": asked["by"], "at": datetime.datetime.now(
        datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "proof": proof}
    if unread:
        said["unread"] = UNREAD_LEDGER % ", ".join(unread)
    try:
        with settling(origin) as mine:
            if not mine:
                return None
            folder = newest(run)
            if folder is None:
                stopping.closed(origin, said)
            else:
                closed_on(folder, said)
    except OSError as e:
        raise Unwritten(unwritten(Path(state.RUNS), e))
    return proof


@contextlib.contextmanager
def settling(origin):
    """hold the settle lock of the run `origin` for as long as it is closed;
    yields whether this process holds it."""
    lock = Path(state.RUNS) / LEGS / (origin + ".settling")
    lock.parent.mkdir(parents=True, exist_ok=True)
    if not took(lock):
        yield False
        return
    try:
        yield True
    finally:
        try:
            lock.unlink()
        except OSError:
            pass


def took(lock):
    """-> whether this process now holds a settle's lock. a lock whose
    writer has died, by its pid or its age, is removed and taken, by one
    process at a time: of two that both found it so, the later would remove
    the lock the other had just taken."""
    with manifest.alone(lock.with_name(lock.name + ".taking"), SETTLE_STALE):
        return _took(lock)


def _took(lock):
    for _ in range(2):
        try:
            put_new(lock, str(os.getpid()))
            return True
        except FileExistsError:
            pass
        try:
            said = lock.read_text(encoding="utf-8").strip()
            stale = not within(SETTLE_STALE, lock.stat().st_mtime)
        except OSError:
            return False
        if said.isdigit() and alive(int(said)) is False:
            stale = True
        if not stale:
            return False
        try:
            lock.unlink()
        except OSError:
            pass
    return False


# how old a settle's lock is when the process that took it is taken to
# have died while writing
SETTLE_STALE = 10


def closed_on(folder, said):
    """write `cancelled` on the record of the run's newest leg, and its line
    in the journal of a flow that is written there. a place still on the run's own branch goes back to the
    branch the run started from when it can (`commits.back`); what became of
    it is kept under `cancelled` as `place` and said on the head. the record
    is saved first, with what is not yet told (`untold`), so a close cut off
    after it is finished by the next call (`told`)."""
    from . import commits, summary

    record = manifest.load(folder)
    if record is None:
        return
    if record.data.get("cancelled"):
        told(record)
        return
    said = dict(said)
    place = summary.redact(commits.back(folder, record.data.get("workdir")))
    # the checkout can outlast the settle lock's stale age, and a second
    # closer that took the lock over then finds the place moved
    again = manifest.load(folder)
    if again is not None and again.data.get("cancelled"):
        return
    if place:
        said["place"] = place
    was, _ = taskstate.of_record(record)
    lost_end = record.data.get("state") == manifest.RUNNING
    why = "cancelled by " + said["by"]
    at = (record.data.get("stopped") or {}).get("step") or next(
        (s["step"] for s in record.data.get("steps") or []
         if s.get("state") not in manifest.DONE), None)
    if record.data.get("state") == manifest.RUNNING:
        record.data["state"] = manifest.STOPPED
        record.data["stopped"] = {"step": at, "cause": stops.INTERRUPT,
                                  "why": why}
    said["untold"] = {"head": True, "journal": in_the_journal(record),
                      "lost_end": lost_end, "at": at}
    record.data["cancelled"] = said
    record.data.pop("untold", None)
    if record.data.get("outcome") is None or was in (taskstate.INPUT,
                                                     taskstate.FAILED):
        record.data["outcome"] = stops.outcome(stops.INTERRUPT)
    record.save()
    told(record)


def in_the_journal(record):
    """-> whether the flow of `record`'s run has its lines in the journal, by
    its `journal:` key where the run read it; so for a flow that cannot be
    read there any more."""
    from agentweft.flow import reader

    try:
        said = reader.read(Path(record.data["flows"]).joinpath(
            record.data["flow"], "flow.yaml").read_text(encoding="utf-8"))
        return bool(said.get("journal", True))
    except Exception:
        return True


def untold(record):
    """-> what the end of `record`'s run has not told yet, None for one that
    told all of it: what the close of a cancelled run has left (`head`,
    `journal`), else `late`, the handoff text a leg could not write
    (`manifest.kept_late`), whichever way the run ended."""
    if record is None:
        return None
    said = record.data.get("cancelled")
    left = said.get("untold") if isinstance(said, dict) else None
    if isinstance(left, dict):
        return left
    if manifest.handoff_behind(record.folder) != manifest.HELD:
        return None
    left = record.data.get("untold")
    return dict(left if isinstance(left, dict) else {}, late=True)


def told(record):
    """write what the end of `record`'s run has not told yet (`untold`): the
    cancel on the head of its handoff and its line in the journal, or the
    handoff text kept for it. what cannot be written is said the first time,
    and kept for a later verb (`due`)."""
    from . import summary

    left = untold(record)
    if left is None:
        return
    late = left.get("late")
    said = record.data if late else record.data["cancelled"]
    said["untold"] = left
    path, tries = record.folder / summary.FILE, tries_of(left)
    if late and writable(path) and manifest.written_whole(
            path, manifest.newest_handoff(record.folder).read_bytes()):
        del left["late"]
    if left.get("head") and (not tries or writable(path)) and \
            head_told(record, said, left.get("at")):
        del left["head"]
    if left.get("journal"):
        try:
            journalled(record, said, left)
            del left["journal"]
        except OSError as e:
            if not tries:
                manifest.unwritten(Path(state.RUNS) / "journal.md", e)
    if not any(left.get(k) for k in ("late", "head", "journal")):
        del said["untold"]
    else:
        left["tries"], left["tried"] = tries + 1, time.time()
    record.save()


# how long a verb leaves what two tries could not write
RETOLD_S = 60


def tries_of(left):
    n = left.get("tries")
    return n if isinstance(n, int) else 0


def due(left):
    """whether what an end has not told (`left`) is tried again now: the
    next call tries it once more, and each after that only once RETOLD_S
    have gone since the last try."""
    last = left.get("tried")
    return tries_of(left) < 2 or not isinstance(last, (int, float)) or \
        not 0 <= time.time() - last < RETOLD_S


def retold(run, leg):
    """tell what the end of the run `run`, whose newest leg `leg` no longer
    works, has not told: the process that closed it was cut off in it, or
    its handoff could not be written. -> whether there was anything to tell
    that is `due`."""
    folder = Path(state.RUNS) / str(leg)
    left = untold(manifest.load(folder))
    if left is None or not due(left):
        return False
    with settling(run) as mine:
        if mine:
            told(manifest.load(folder))
    return True


def head_told(record, said, at):
    """-> whether the head of the handoff now says the cancel, one write of
    it all; False when a handoff that is there could not be read or
    written."""
    try:
        asked = question.of_record(record)
    except Exception:
        asked = None
    lines = [NO_NEXT_LEG]
    if said.get("place"):
        lines.append("the place: " + said["place"] + ".")
    if said.get("unread"):
        lines.append(said["unread"])
    ended = CANCELLED + (" at " + at if at else "") + " by " \
        + stops.flat(str(said.get("by")))
    path, was = head_lines(record.folder)
    if was is None:
        return not path.is_file()
    now = retitled(titled(uncarried(was, asked), record, ended), ended)
    for line in lines:
        now = on_head(now, line)
    if now == was and manifest.newest_handoff(record.folder) == path:
        return True
    return head_written(path, now)


def journalled(record, said, left):
    from agentweft.guardrails.budget import Budget

    from .ending import journal

    why = "cancelled by " + str(said.get("by"))
    path = Path(state.RUNS) / "journal.md"
    lines = [stops.read(l) for l in path.read_bytes().decode(
        "utf-8", "replace").splitlines()] if path.is_file() else []
    # a close cut off right after its line, or a second closer that took over
    # a slow one's lock, finds the line there
    if any(l is not None and l.run == record.run and l.why == stops.flat(why)
           for l in lines):
        return
    # a leg that saved its stop (a park, or its own stopped line) wrote its
    # seconds and spend already; a second copy would count the money twice
    # and the seconds of a park would run through the whole wait
    lost_end = left.get("lost_end")
    spent = Budget().restore(record.spend).summary() if record.spend and \
        lost_end else None
    journal(record.data.get("name") or record.data.get("flow"),
            stops.status(stops.INTERRUPT, left.get("at") or "?"),
            leg_began(record.folder) if lost_end
            else datetime.datetime.now(),
            run=record.run, cause=stops.INTERRUPT, spend=spent,
            why=why, origin=record.origin if record.origin != record.run else None)


def leg_began(folder):
    """-> when the leg of `folder` began, local time, read off its first
    event; now when it wrote none (a run started with events off)."""
    for event in events.read(folder)[:1]:
        try:
            return datetime.datetime.strptime(
                event.get("ts") or "", "%Y-%m-%dT%H:%M:%SZ").replace(
                    tzinfo=datetime.timezone.utc).astimezone().replace(
                        tzinfo=None)
        except (TypeError, ValueError, AttributeError):
            break
    return datetime.datetime.now()


NO_NEXT_LEG = ("cancelled: a cancelled run takes no next leg, so nothing"
               " carries it on; the operator's next step is a new run.")
NO_CARRY = "  recommendation: none: " + NO_NEXT_LEG


RUN_AGAIN = "to run again from there"
CANCELLED = "cancelled"
WAITED = ("the run was cancelled while it waited on the operator's answer;"
          " the question is under the one decision, unanswered.")
ASKED_RULING = ("asked for a ruling instead of doing the work:",
                "did the work, then asked for a ruling:")
RULING_LEADS = ("the run did the work, then ",)


def asked_line(line):
    """whether `line` is the needs section's opening of a ruling a step asked
    for (`park.ruling`), which a cancelled run no longer waits on."""
    return line.endswith(ASKED_RULING) or line.startswith(RULING_LEADS) \
        or " did the work, then the run stopped for a ruling: " in line


def protocol(asked, line):
    """whether `line`, a line of the head quoting the open question, is one
    `question.hidden` keeps from the operator."""
    if asked is None:
        return False
    for lead in ("  option: ", "  ", ""):
        rest = line[len(lead):]
        if line.startswith(lead) and (question.hidden(asked, rest)
                                      or question.hidden(asked, "- " + rest)):
            return True
    return False


ALSO_OPEN = "  also open:"
ASKS = re.compile(r"^- \S+ asks(?: \d+)?: ")
ALSO = re.compile(r"^  - (.+) \([^()]*; recommendation")


def once(lines):
    """-> `lines` with each `also open` entry under the one decision that
    repeats the question its first item already says taken out, and the
    `also open` line with them when none is left."""
    out, first, at = [], None, None
    for line in lines:
        if line.startswith("## "):
            at, first = line.strip(), None
        elif at == "## the one decision" and line.startswith("- ") \
                and first is None:
            first = line[2:]
        elif at == "## the one decision" and first and ALSO.match(line) \
                and ALSO.match(line).group(1).strip() in first:
            continue
        out.append(line)
    return [l for n, l in enumerate(out) if l != ALSO_OPEN or (
        n + 1 < len(out) and out[n + 1].startswith("  - "))]


def uncarried(lines, asked=None):
    """-> `lines`, a leg's handoff written before the run was cancelled,
    with every line that carries the run on out: each `to carry on` block and each
    command or recommendation that names `--resume`, the decision's pointer
    to the command under needs the operator, the not-done line's words that
    the stopped step runs again, and what the needs section says after the
    steps left to run: how carrying on goes, which a cancelled run has
    none of. the needs section no longer says the run waits for the
    operator: `waiting for` goes, and a step's ask for a ruling with the
    question quoted under it is one line saying the run was cancelled while
    it waited, the question being under the one decision. the lines of the
    open question `asked` that the operator is not shown (`question.hidden`)
    go wherever the head quotes it."""
    from . import front, summary

    out, block, needs, after_left = [], False, False, False
    quoted, decided = False, "\n".join(section_of(lines,
                                                  "## the one decision"))
    for line in lines:
        if protocol(asked, line):
            continue
        if quoted:
            if not line.strip() or line.startswith("  "):
                continue
            quoted = False
        if needs and line.startswith("waiting for "):
            continue
        if needs and ASKS.match(line) and \
                line[ASKS.match(line).end():] in decided:
            quoted = True
            continue
        if needs and asked_line(line):
            out.append(WAITED)
            out.append("")
            quoted = True
            continue
        if line.startswith("## "):
            needs = line.strip() in (summary.NEEDS, summary.WAS_NEEDS)
            after_left = False
        elif needs and line == "left":
            after_left = None
        elif needs and after_left is None and not line.startswith("  "):
            after_left = True
            out.append(line)
            continue
        if after_left:
            continue
        if line.strip() in (summary.CARRY_ON, RUN_AGAIN):
            block = True
            continue
        if block and line.startswith("  ") and line.strip():
            continue
        block = False
        if line.strip() == front.CARRY:
            continue
        if line.startswith("- not done: the run stopped at "):
            line = line.replace(summary.RUNS_AGAIN + ",", "").replace(
                summary.RUNS_AGAIN, "").replace(summary.CARRIED_UNDER, "")
        if " --resume " in line and line.lstrip().startswith(
                ("agentweft ", "recommendation: ")):
            if line.lstrip().startswith("recommendation: "):
                out.append(NO_CARRY)
            continue
        out.append(line)
    return once(out)


def head_lines(folder):
    """-> (the leg's handoff.md, the lines of its newest text or None when
    there is none to read; one that is there and will not read is said)."""
    from . import summary

    path = Path(folder) / summary.FILE
    try:
        text = manifest.newest_handoff(folder).read_bytes().decode(
            "utf-8", "surrogateescape")
        return path, text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    except FileNotFoundError:
        pass
    except OSError as e:
        manifest.unwritten(path, e)
    return path, None


def head_written(path, lines):
    """write `lines`, read by `head_lines`, back to `path`: a byte of it that
    is no utf-8 stays as it was. -> as `manifest.written_whole`."""
    return manifest.written_whole(path, "\n".join(lines).encode(
        "utf-8", "surrogateescape"))


def opened(lines):
    """-> `lines`, a handoff's, from its title on: a byte order mark an
    editor put before it, and blank lines, are no part of it. one whose
    first words are no title keeps its lines but the mark."""
    lines = [lines[0].removeprefix(chr(0xFEFF))] + lines[1:]
    at = next((n for n, line in enumerate(lines) if line.strip()), 0)
    return lines[at:] if lines[at].startswith("# ") else lines


def titled(lines, record, said):
    """-> `lines`, a handoff's, a title with the outcome `said` on one that
    was cut off before its own was whole."""
    lines = opened(lines)
    if lines[0].startswith("# ") and ": " in lines[0]:
        return lines
    title = "# " + str(record.data.get("name") or record.data.get("flow")) \
        + " " + str(record.origin) + ": "
    return [title + said] + lines[1 if title.startswith(lines[0]) else 0:]


def writable(path):
    """whether `path` takes its own bytes again now, asked without a wait
    and without a word. its time stays: a newer one says someone changed it
    (`manifest.handoff_behind`)."""
    try:
        data, at = path.read_bytes(), path.stat().st_mtime_ns
        tmp = manifest.writer_tmp(path)
        try:
            tmp.write_bytes(data)
            os.utime(str(tmp), ns=(at, at))
            manifest.replaced(tmp, path, 0)
        except PermissionError:
            manifest.in_place(path, data)
            os.utime(str(path), ns=(at, at))
        finally:
            tmp.unlink(missing_ok=True)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


def section_of(lines, head):
    """-> the lines of the first section `head` opens, [] for none."""
    if head not in lines:
        return []
    out = []
    for line in lines[lines.index(head) + 1:]:
        if line.startswith("## "):
            break
        out.append(line)
    return out


def retitled(lines, said):
    """-> `lines`, a handoff's, its title, `# <flow> <run>: <outcome>`, with
    the outcome `said` in place of the one the leg wrote: a cancelled run's
    title says cancelled, whatever outcome its record keeps."""
    if not lines[0].startswith("# ") or ": " not in lines[0]:
        return lines
    return [lines[0].partition(": ")[0] + ": " + said] + lines[1:]


def on_head(lines, line):
    """-> `lines`, a handoff's, with `line` under its title, unless it is
    there already."""
    return lines if line in lines else lines[:1] + ["", line] + lines[1:]


def cancel(run, by="operator:cli", wait=None):
    """-> the run's result object: cancelled once `settle` closed it, else,
    after `wait` seconds, still working with the ask it carries
    (`stopping`). the run is asked to stop (`runner/stopping.py`): every leg
    of it ends its calls and saves its stop, and no leg of it starts from
    now on. a leg still up at the ask's deadline ends its own tree, and so
    does this, from outside. raises Ended for a run already ended or one
    whose steps all passed and that is writing its end (`finishing`), the
    ask this call made taken back, StillRuns
    (with the pids) once what was ended from outside still runs or its legs
    cannot be shown stopped, ValueError for no such run."""
    found = looked(run)
    if found is None:
        raise ValueError("no run called " + str(run))
    if found["status"] in (taskstate.COMPLETED, taskstate.CANCELLED):
        if retold(found["run"], found["leg"]):
            found = looked(run)
        raise Ended(str(run) + " already ended: " + found["status"],
                    proved(found))
    if finishing(found):
        raise Ended(FINISHING % run)
    origin = found["run"]
    try:
        asked, made = stopping.ask_run(origin, by)
    except OSError as e:
        raise ValueError(unwritten(stopping.run_path(origin).parent, e))
    begun = time.monotonic()
    hard = None
    while True:
        try:
            settle(run)
        except Unwritten as e:
            raise ValueError(str(run) + " is asked to stop, and cannot be"
                             " closed for now: " + str(e) + ". agentweft"
                             " status " + str(run) + " closes it once it can")
        now = looked(run)
        if now is not None and finishing(now):
            if made:
                stopping.withdrawn(origin)
            raise Ended(FINISHING % run)
        if now is not None and now["status"] == taskstate.CANCELLED:
            return proved(now)
        if now is not None and now["status"] == taskstate.COMPLETED:
            raise Ended(str(run) + " ended before it stopped: completed", now)
        asked = stopping.held(origin) or asked
        if hard is None and time.time() >= asked["at"] + stopping.ASKED_WAIT:
            hard = time.monotonic()
        if hard is not None and time.monotonic() >= \
                hard + stopping.KILLED_WAIT:
            _, rest = read_legs(origin)
            pids = sorted(set(p for said in rest.values() for p in said))
            if pids:
                why = ": processes " + ", ".join(str(p) for p in pids)
            elif rest:
                why = ", or its legs cannot be shown stopped: " + \
                    ", ".join(sorted(rest))
            else:
                why = ": a leg carrying it on has not ended"
            raise StillRuns(str(run) + " was asked to stop and still runs"
                            + why, pids)
        if wait is not None and hard is None and \
                time.monotonic() >= begun + wait:
            return status(run)
        time.sleep(0.2)
