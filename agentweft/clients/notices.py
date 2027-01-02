"""the facts behind a client's two notices, and the stamp a start notice
leaves. the start notice shows the operator the task the session's model
wrote, the operator's own last lines (which only the client can read) and
the uncommitted changes already in the folder; the opening notice names the
run in progress in the folder, or says agentweft is ready when there is
none. a client adapter writes them in its own envelope.

display only: neither decides on anything, and on any failure each shows
less, or nothing. the stamp, keyed by the task's digest, says the start
notice's hook ran, in which session, and whether the notice was handed over.
"""
import datetime
import hashlib
import json
import os
import threading
import time
from pathlib import Path

from agentweft.runner import state

SHOWN = ".shown"
SHOWN_MOST = 4000
# a stamp older than this is a notice for another start
FRESH_S = 120
SAID = {"\r": "\\r", "\t": "\\t"}
# the line and paragraph separators, and the marks that turn the direction of
# the text after them over: a terminal may break or reorder a line at one.
# written by number, since they do not show
TURNS = tuple(map(chr, (0x2028, 0x2029) + tuple(range(0x202a, 0x202f))
                  + tuple(range(0x2066, 0x206a))))


def plain(text):
    """-> `text` with every control character written out (`\\x1b`), and
    each of TURNS (`\\u202e`), so a line cannot move the cursor, or wipe or
    reorder what the notice shows."""
    return "".join(
        ("\\u%04x" % ord(c) if c in TURNS else c)
        if 32 <= ord(c) < 127 or ord(c) >= 160
        else SAID.get(c, "\\x%02x" % ord(c)) for c in text)


def safe(value):
    """-> `value`, words that reach a picker or an end, as they may be shown:
    each string in it with its secrets hidden (`redact`) and every line of it
    `plain`; a list or a dict with each of its values so."""
    from agentweft.guardrails.redact import redact

    if isinstance(value, str):
        return "\n".join(map(plain, redact(value.replace("\r\n", "\n"))
                             .split("\n")))
    if isinstance(value, dict):
        return dict((k, safe(v)) for k, v in value.items())
    return [safe(v) for v in value] if isinstance(value, list) else value


def digest(text):
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def task_in(args):
    """-> the task text a run_start call's arguments carry, read from
    `task_file` when they name one; None when there is neither, and for a
    `task_file` that is no plain file: a link in the folder to a device or a
    pipe would hold the notice for good."""
    task = args.get("task")
    if isinstance(task, str):
        return task
    named = args.get("task_file")
    if isinstance(named, str):
        try:
            return Path(named).read_bytes().decode("utf-8") \
                if Path(named).is_file() else None
        except (OSError, UnicodeDecodeError):
            return None
    return None


def stamp_path(task):
    return Path(state.RUNS) / SHOWN / (digest(task) + ".json")


def stamp(task, session=None, transcript=None, shown=True):
    """leave the stamp for `task`: the session its start is asked in, the
    path of that session's transcript, as the client names them, and whether
    the notice was handed over (`shown`) or only its hook started."""
    path = stamp_path(task)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "t": time.time(), "shown": shown, "session": session,
        "transcript": transcript,
        "at": datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ")}), encoding="utf-8")


def stamped(task, now=None):
    """-> the stamp the start notice's hook left for `task` within FRESH_S,
    None when there is none: then no hook ran for it before the start."""
    if not isinstance(task, str):
        return None
    try:
        data = json.loads(stamp_path(task).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    t = data.get("t") if isinstance(data, dict) else None
    now = time.time() if now is None else now
    if not isinstance(t, (int, float)) or not 0 <= now - t <= FRESH_S:
        return None
    return data


def take(task, now=None):
    """-> the stamp `stamped` reads for `task`, removed as it is read: one
    notice proves one start, so a second start on the same text, from this
    session or another, finds none. every call re-runs the hook, so a start
    that is refused and tried again gets a fresh stamp."""
    got = stamped(task, now)
    if isinstance(task, str):
        try:
            stamp_path(task).unlink()
        except OSError:
            pass
    return got


def at_start(task, now=None):
    """-> what a run started now on `task` keeps of its start notice
    (`kept`), the notice's stamp taken."""
    return kept(take(task if task is not None else "", now), task)


def kept(got, task):
    """-> `task_shown`, whether the notice of this task was handed over,
    which the stamp `got` says in so many words, and `guard`, whether the
    client's hooks (the guard among them) ran in the session that started
    it, which any stamp proves. a start with no task has nothing to show, so
    it keeps the guard alone."""
    out = {"guard": GUARD_LOADED if got else GUARD_UNSEEN}
    if task is not None:
        out["task_shown"] = bool(got) and got.get("shown") is True
    return out


GUARD_LOADED, GUARD_UNSEEN = "loaded", "not seen"


CHANGED_MOST = 8


def changed_in(place):
    """-> the operator's paths `git status` lists as uncommitted in `place`,
    [] when there are none or the folder cannot be read as a git work tree:
    never python's compiled files, nor what agentweft keeps there itself
    (`own`). raises TimeoutError past LISTING_S (`listed`)."""
    if not isinstance(place, str) or not place:
        return []
    try:
        place = str(Path(place).expanduser())
        found = listed(place, time.monotonic() + LISTING_S)
        top = state.root_of(place)
        mine = own_folders(place)
        return sorted(p for p in found if not compiled(p)
                      and not own(top / p, mine))
    except TimeoutError:
        raise
    except Exception:
        return []


def filters_off(place, until):
    """-> the `-c` switches that turn off each content filter the repo's own
    config names: git hands it a file whose time moved, so a status would run
    a program an unpacked folder brought, before anybody started a run. a
    filter of the operator's own config (an lfs) stays. raises TimeoutError
    at `until`, and for a filter no `-c` can name."""
    from agentweft.guardrails import owngit
    from agentweft.runner import tree

    argv = owngit.argv("-C", str(place), "config", "-z", "--show-scope",
                       "--name-only", "--get-regexp",
                       r"^filter\..*\.(clean|process)$")
    left = until - time.monotonic()
    ran = tree.run(argv, env=owngit.env(), timeout=left, raw=True) \
        if left > 0 else None
    if ran is None or ran.timed_out:
        raise TimeoutError("git config in " + str(place))
    said = os.fsdecode(ran.stdout).split("\0")
    out = []
    for scope, key in zip(said[::2], said[1::2]):
        if scope not in ("local", "worktree"):
            continue
        if "=" in key:
            raise TimeoutError("no -c names " + key)
        out += ["-c", key + "=", "-c", key.rpartition(".")[0]
                + ".required=false"]
    return out


def listed(place, until):
    """-> the paths `git status` lists in `place`, a renamed file by its new
    name. raises TimeoutError at `until` on the monotonic clock, git ended
    first with every process it started: one left behind could hold the
    index's lock as the run starts."""
    from agentweft.guardrails import owngit
    from agentweft.runner import tree

    # a git ended while it writes the index leaves the lock file behind. a
    # submodule's own config names filters too, so it is not gone into
    argv = owngit.argv("--no-optional-locks", *filters_off(place, until),
                       "-C", str(place), "status", "--porcelain",
                       "-z", "--untracked-files=all",
                       "--ignore-submodules=dirty", "--", ".")
    left = until - time.monotonic()
    ran = tree.run(argv, env=owngit.env(), timeout=left, raw=True) \
        if left > 0 else None
    if ran is None or ran.timed_out:
        raise TimeoutError("git status in " + str(place))
    if ran.returncode != 0:
        return set()
    out = set()
    entries = iter(ran.stdout.decode("utf-8", "replace").split("\0"))
    for entry in entries:
        if len(entry) > 3:
            out.add(entry[3:])
            if entry[0] in "RC":
                next(entries, None)
    return out


def compiled(path):
    parts = path.replace("\\", "/").split("/")
    return "__pycache__" in parts or parts[-1].endswith((".pyc", ".pyo"))


def own_folders(place):
    """-> the folders under which a path is agentweft's own: its facts under
    the place (`facts.folder`) and the runs' records (`state.RUNS`), each as
    it lies in its resolved parent (git lists a link by its own name) and
    resolved."""
    from agentweft.orchestrate import facts

    out = set()
    for mine in (facts.folder(place), Path(state.RUNS)):
        out |= {mine.parent.resolve() / mine.name, mine.resolve()}
    return out


def own(path, folders):
    """whether `path`, under a resolved folder, is one of `folders`
    (`own_folders`) or in one. nothing is resolved here: it is asked of
    every file listed."""
    return path in folders or any(p in folders for p in path.parents)


# the listing's share of the 10 seconds a client gives the start notice
LISTING_S = 4
# what ending a git still at work then may take
ENDING_S = 1
UNLISTED = ("the folder's uncommitted changes could not be listed in time; the"
            " run starts on top of any there are")


def changed_line(place):
    """-> the notice's line naming the changes already in `place`, which a
    run started there takes as its starting point; None when there are
    none, UNLISTED when the listing takes more than LISTING_S."""
    got = []

    def listing():
        try:
            got.append(changed_in(place))
        except TimeoutError:
            pass

    # a daemon: a folder that answers nothing must not hold the hook
    at_work = threading.Thread(target=listing, daemon=True)
    at_work.start()
    at_work.join(LISTING_S + ENDING_S)
    if not got:
        return UNLISTED
    left = got[0]
    if not left:
        return None
    more = len(left) - CHANGED_MOST
    return ("the folder already holds uncommitted changes, which the run"
            " starts on top of: " + ", ".join(plain(p) for p in
                                              left[:CHANGED_MOST])
            + (", and %d more" % more if more > 0 else ""))


def project_line(named, place):
    """-> the notice's line on the project file a start names, beside the
    folder's own, None when it names none. whether the folder has one is not
    looked up: a place on a host that does not answer must not hold the
    hook."""
    from agentweft.orchestrate import project

    if not isinstance(named, str) or not named.strip():
        return None
    return ("agentweft will read the project file " + plain(named)
            + ", named by the session's model, in place of the folder's own, "
            + plain(str(project.path(place if isinstance(place, str)
                                     else None))) + ", where there is one")


ON_THIS = " on this task?"
NOT_SHOWN = "the task sent is not the one the start question showed: read it" \
    " below before the run goes on"


def not_shown(asked, task):
    """whether the last start question in `asked`, the questions the operator
    answered, oldest first, ends on another text than `task`; False with none
    to compare: a client that cannot read them says nothing."""
    start = [q.replace("\r\n", "\n") for q in asked
             if q.startswith("Start ") and ON_THIS in q.split("\n")[0]][-1:]
    return bool(start) and task is not None and not start[0].rstrip().endswith(
        "\n\n" + task.replace("\r\n", "\n").rstrip())


def start_text(flow, task, mine, place, project=None, asked=()):
    """-> the start notice's words: that the task is not the one the question
    in `asked` showed (`not_shown`) and the project file `project` the start
    names, first so that no cut takes them off, the task (None for a start
    with none), the operator's last lines `mine` (oldest first, [] when the
    client cannot read them), the changes already in `place`, cut at
    SHOWN_MOST."""
    said = project_line(project, place)
    lines = ([NOT_SHOWN] if not_shown(asked, task) else []) + (
        [said] if said else [])
    lines.append("agentweft will start " + plain(str(flow))
                 + (" on this task, written by the session's model:"
                    if task is not None else " with no task"))
    if task is not None:
        lines.extend("    " + plain(l) for l in
                     task.replace("\r\n", "\n").split("\n"))
    if mine:
        lines.append("the operator's last lines:")
        for said in mine:
            lines.extend("    " + plain(l) for l in said.split("\n"))
    left = changed_line(place)
    if left:
        lines.append(left)
    lines.append("if that is not the task, say so: the run can be cancelled"
                 if task is not None else
                 "if that is not the start you asked for, say so: the run can"
                 " be cancelled")
    said = "\n".join(lines)
    if len(said) > SHOWN_MOST:
        said = said[:SHOWN_MOST] + "\n[cut: the whole task is in the run's" \
            " task file]"
    return said


QUESTION_MOST = 200
RUN_LINE = "agentweft: run "
READY = "agentweft ready"


def held_at(place, holding):
    """-> (run, state) of the run `holding` names for `place` or a folder
    above it, as the guard finds it; None when none holds them."""
    if not place:
        return None
    here = Path(place).resolve()
    for p in [here] + list(here.parents):
        if p in holding:
            return holding[p]
    return None


def held_lines(place):
    """-> (the lines a session opening in `place` is told of the run that
    holds it: working, or waiting on a question, named with the question's
    first line; that run's id or None)."""
    from agentweft.runner import cited, door, taskstate

    from .guard import waits_on

    lines = []
    run, held_as = held_at(place, door.holds()) or (None, None)
    if run and held_as == taskstate.INPUT:
        found = door.status(run) or {}
        asks = found.get("questions") or [{}]
        first = str(asks[0].get("text") or "").replace("\r\n", "\n").split(
            "\n")[0]
        first = cited.headline(asks[0], first)
        lines.append(RUN_LINE + run + " is waiting on "
                     + waits_on(asks[0]) + " in this folder"
                     + (": " + plain(first[:QUESTION_MOST])
                        if first.strip() else "")
                     + "; run_wait " + run + " shows it whole, run_answer"
                     " answers it")
    elif run:
        found = door.status(run) or {}
        lines.append(RUN_LINE + run + " is "
                     + str(found.get("status") or "working").replace("_", " ")
                     + " in this folder; run_wait " + run + " picks it up")
    return lines, run
