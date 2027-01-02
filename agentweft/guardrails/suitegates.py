"""the gates on the declared suites (`suites.py`), judged by results files.

a gate whose command carries suites hands over to here at its top, and each
test file is run by the suite it is of (`of_file`), in its folder. each run
of the runner is told to write its results to a path of its own, so a file
an earlier run left is never read, and `suites.outcome` says what happened.
an exit code alone shows nothing of such a runner: red is a test that failed,
green is one that ran and passed.

a suite that is only a command (`Suite.by_exit`) has nothing but its exit, so
its red is three readings of the whole of it: exit 0 as the run started, not 0
once only test files moved, and 0 with the change and those files as they were.
of a failing test the operator gives (--continue <commit>) the first two are
one: not 0 as the run started.

a declared suite has no replay: nothing of it runs in a checkout of the start
commit, which holds no node_modules. while no product file has moved the
place is the start, and red is shown there. once one has, red against the
start cannot be shown any more, and that is said in those words.
"""
import hashlib
import hmac
import os
import re
import secrets
import subprocess
import tempfile
import time
from collections import namedtuple
from pathlib import Path
from xml.sax.saxutils import escape

from . import suites, testledger, testlog
from .gates.base import (Gate, Result, captured, fresh_python, not_found,
                         observing)
from .shellwrite import other_share
from .snapshot import WHOLE_FILE, _sha, changed, take

LINE = "TEST:"
ONE_FILE, EVERY_FILE = 120, 300
NO_REPLAY = "this suite has no replay"
REFUSED = "refused before any step, nothing is spent: "
GONE_AGAIN = ". a checkout made with --worktree holds no installed packages" \
    " and is gone again: start it without --worktree, in a clone that has them"
COMMITTED = ". the checkout --worktree made holds what is committed and is" \
    " gone again: commit a tree whose tests "
CARRY = ". a failing test that is there for this very task is given with" \
    " --continue HEAD while it is not committed, and with --continue <the" \
    " commit before it> once it is"
# what a test's record says of the start when no gate saw the test fail
NOT_SHOWN = "not shown red"
# how the red of a suite that is only a command is said when the operator gave
# the failing test
GIVEN = "red as given, by exit code: "
# starts each line of a result's `would` that stops no run and is for a
# person to read (`summary.would_stop`)
READ = "to read: "
QUOTES = {"'": "&apos;", '"': "&quot;"}
SNAPPED = re.compile(r"Snapshot `[^`]*` mismatched")
CODE_FILE = re.compile(r"\.[cm]?[jt]sx?$")
# what a run of the runner showed: `needs` is a program that did not start,
# `late` whether its time ran out, `took` how many seconds it was
Ran = namedtuple("Ran", "outcome needs late took", defaults=(None, False, 0))
# what the whole suite showed as the run started: the test files it left out,
# whether it was red and the run carries that, the files whose every test was
# skipped, how many tests were, and {name: green, or what was said of its red}
# of each suite that is only a command
Began = namedtuple("Began", "left_out red idle skipped exits",
                   defaults=(False, (), 0, {}))


def of(cmd):
    """-> the first Suite a gate's command carries, None for any other
    command."""
    return getattr(cmd, "suite", None)


def every_of(cmd):
    """-> each Suite a gate's command carries."""
    return list(cmd.suites) if of(cmd) else []


def of_file(cmd, file):
    """-> (the Suite the test file `file` is of, ""), or (None, why it is of
    none). with one suite every file is its own: what its globs miss is still
    handed to the runner, and the results say what ran."""
    found = every_of(cmd)
    if len(found) == 1:
        return found[0], ""
    mine = [s for s in found if runs(s, file)]
    if len(mine) == 1:
        return mine[0], ""
    if mine:
        return None, file + " is named by files: of both " + mine[0].name \
            + " and " + mine[1].name + ", and a test file is of one suite"
    return None, file + " is a test file of no suite: files: of " \
        + " and ".join(s.name + " (" + ", ".join(s.files) + ")"
                       for s in found) + " do not name it"


def key(name, suite, cmd=None):
    """-> how a stop names a key of `suite` in the project file."""
    return name + ": of " + (suite.name if len(every_of(cmd)) > 1
                             else "the suite") + " in the project file"


def shown(cmd, files=()):
    """-> `cmd` as the record keeps it: for each suite a file of `files` is
    of its command on those, for none of them that of every suite."""
    by = {}
    for f in files or ():
        suite, _ = of_file(cmd, f)
        by.setdefault(suite or of(cmd), []).append(f)
    results = any(suites.RESULTS in w for w in cmd)
    out = []
    for s in every_of(cmd):
        if by and s not in by:
            continue
        words = cmd if s is of(cmd) else s.command(suites.TEST in cmd, results)
        ran = " ".join(s.named(f) for f in by.get(s, ())) or suites.TEST
        out.append(" ".join(ran if w == suites.TEST else w for w in words)
                   + inside(s))
    return " and then ".join(out)


def inside(suite):
    return " (in " + suite.folder + ")" if suite.folder else ""


def bare(text, place):
    """-> `text` with the paths in it that lie under `place` given from its
    top, in whichever slashes, doubled as a quoted one has them, or escaped
    as xml. `place` alone is `the checkout`."""
    for path in dict.fromkeys((str(place), str(Path(place).resolve()))):
        parts = [re.escape(w) if w == escape(w, QUOTES) else "(?:" + re.escape(
            w) + "|" + re.escape(escape(w, QUOTES)) + ")"
            for w in re.split(r"[\\/]", path)]
        text = re.sub(r"[\\/]{1,2}".join(parts) + r"([\\/]{1,2}|(?![\w.-]))",
                      lambda m: "" if m.group(1) else "the checkout", text,
                      flags=re.I if os.name == "nt" else 0)
    return text


def started(suite, place, seconds, read, file=None, keep=None, own=False):
    """-> the Ran of one run of `suite` in `place`, on `file` or on every
    file: `read(exit, results, console)` gives its outcome. `keep(console,
    results)` keeps the run. with `own` the place is a checkout that is gone
    once this is said, so what is read names no path to it (`bare`). the
    suite's ledger, where it has one, gets a line."""
    if suite.ledger is None:
        return start_of(suite, place, seconds, read, file, keep, own)
    # before the start: code that moves while the suite runs is not what it ran
    before = suite.ledger.now(suite, place)
    ran = start_of(suite, place, seconds, read, file, keep, own)
    state, moved = suite.ledger.state(suite, place, before)
    o = ran.outcome
    suite.ledger.wrote(
        suite=suite.name, whole=file is None, file=file, level=suites.EXIT
        if suite.by_exit else "test", state=o.state, said=bare(
            testlog.hidden(o.said), place), seconds=ran.took, id=state,
        moved=moved, failed=list(o.failed) if file is None
        else [file] if o.state in (suites.RED, suites.LOAD, suites.STRAY,
                                   suites.REFUSED) else [])
    return ran


def start_of(suite, place, seconds, read, file=None, keep=None, own=False):
    argv, at = suite.command(file is not None, results=True), suite.at(place)
    began = time.monotonic()
    if file is not None:
        # the word is looked for anywhere in a path, and only a whole path
        # is in no other folder's
        file = (Path(place).resolve() / file).as_posix()
    # a runner that was ended may still hold its file on windows
    with tempfile.TemporaryDirectory(prefix="agentweft-results-",
                                     ignore_cleanup_errors=True) as tmp:
        path = Path(tmp) / "results.xml"
        argv = [file if w == suites.TEST
                else w.replace(suites.RESULTS, str(path)) for w in argv]
        try:
            with fresh_python(where=at) as env:
                # with it in the shell vitest rewrites every stored snapshot
                # to what the code gives, so each of those tests passes
                env.pop("UPDATE_SNAPSHOT", None)
                r = captured(argv, subprocess.run, cwd=str(at), env=env,
                             timeout=seconds)
        except subprocess.TimeoutExpired:
            return Ran(suites.Outcome(suites.BROKE, "timed out after "
                                      + str(seconds) + "s, so its results are"
                                      " not read"), late=True)
        except OSError as e:
            said = not_found(argv[0], e) if isinstance(e, FileNotFoundError) \
                and at.is_dir() else "cannot start " + argv[0] \
                + ": " + (e.strerror or str(e))
            return Ran(suites.Outcome(suites.BROKE, said), needs=argv[0])
        console = r.stdout + "\n" + r.stderr
        if keep is not None:
            keep(console, path)
        if own:
            console = bare(console, place)
            if path.is_file():
                path.write_bytes(bare(path.read_bytes().decode(
                    "utf-8", "surrogateescape"), place).encode(
                        "utf-8", "surrogateescape"))
        return Ran(read(r.returncode, path, console),
                   took=round(time.monotonic() - began))


def one(suite, file, place, seconds=None, keep=None, own=False):
    """-> the Ran of the test file `file`, a path from `place`; of all of it
    for a suite that is only a command."""
    if suite.by_exit:
        return suite_run(suite, place, seconds, (), keep=keep, own=own)
    return started(
        suite, place, seconds or suite.timeout or ONE_FILE,
        lambda exit, path, console: suites.outcome(suite, file, exit, path,
                                                   console), file, keep, own)


def suite_run(suite, place, seconds, files, left=None, keep=None, loose=(),
              idle=None, own=False):
    """-> the Ran of every test file, `files` the ones there are, `left` the
    ones known to be left out, `loose` the ones that may hold no test and
    `idle` the ones known to be skipped whole (`suites.whole`)."""
    return started(
        suite, place, seconds or suite.suite_timeout or EVERY_FILE,
        lambda exit, path, console: suites.by_exit(exit, console)
        if suite.by_exit else suites.whole(suite, exit, path, console, files,
                                           left, loose, idle),
        keep=keep, own=own)


def failed(gate, ran, said, suite=None):
    """-> the fail of `gate` for a run that is not what it asks for. one that
    could not run is the gate's own, and the step is not sent back for it; a
    run out of time is sent back, since a test or code the step wrote can
    hang."""
    if ran.late:
        whole = suite is not None and suite.by_exit
        return gate.could_not(False, said + ". a test or code that hangs does"
                              " that; for a " + ("command" if whole else "file")
                              + " that only needs longer, raise " + key(
                                  "suite_timeout" if whole else "timeout",
                                  suite, gate.opts.get("command")),
                              "could not finish: " + ran.outcome.said)
    if ran.outcome.state != suites.BROKE:
        return gate.fail(said + stored(gate.start, ran.outcome, said))
    r = gate.broke(said)
    r.needs = ran.needs
    return r


def stored(start, outcome, said):
    """-> what to do about a test that `said` names and that fails on a
    snapshot a run of this very leg stored, "" for any other failure."""
    if outcome.state != suites.RED or start is None or not start.hashed \
            or not SNAPPED.search(outcome.said):
        return ""
    new = [start.from_place(rel) for rel, _ in start.test_changes()
           if rel.endswith(".snap") and rel not in start.tests]
    new = [s for s in new if s.replace("__snapshots__/", "")[
        :-len(".snap")] in said]
    return "" if not new else ". " + short(new) + (
        " is" if len(new) == 1 else " are") + " new since the run started, so" \
        " a run before the code stored the old output in " + (
            "it" if len(new) == 1 else "them") + ": take the snapshot test" \
        " out and that file with it"


def ready(fm, runs, place, resuming=False, carrying=False, own=False):
    """-> what a run of the whole suite showed as the run starts (Began),
    None when it was not run. raises ValueError, before a step is paid
    for, when the place does not bear out what the project file says
    (`unplaced`), and when a suite `fm` is on cannot show red in `place`: its
    control test, a file known to be green, is not. a broken install fails
    every test the way a missing module does, and only this tells the two
    apart. each whole suite has to be green then too, when a gate of the leg
    runs it, and one that is only a command always, for its red: a step would
    be sent back for each red that was there before it. a suite that is
    `when: end` is not run whole here. `runs(step,
    gate)` says whether the leg can start a gate; with none of them on a suite
    nothing is run. a resumed leg finds the place as a step left it, so there
    only a runner that cannot run refuses, a control that is not green is
    printed and the whole suite is not run. a run that is `carrying` tests
    of an earlier one starts on red ones, so there a red is printed. what is
    run is said before it is: it is the project's own code. `own` is whether
    the place is a checkout made for this run, which a refusal takes away."""
    gates = [g for s in fm.steps for g in s.get("gates") or []
             if of(g.get("command")) and runs(s, g)]
    if not gates:
        return None
    cmd, place = gates[0]["command"], Path(place)
    found = every_of(cmd)
    wrong = unplaced(found, place, resuming)
    if wrong:
        raise ValueError(REFUSED + "tests: " + wrong)
    timed = [] if resuming else [g for g in gates if g["gate"] == "command"]
    if all(map(suites.waits, found)) and not (resuming or carrying) and any(
            g["gate"] == "red-test" for g in gates):
        raise ValueError(
            REFUSED + "tests: " + " and ".join(s.name for s in found) + (
                " is" if len(found) == 1 else " are") + " only a command and"
            " when: end, so nothing reads it before the code and no test can"
            " be shown red. leave when: out, or name a suite beside it that"
            " runs after each step")
    whole = [s for s in found if s.when != suites.END
             and (timed or s.by_exit and not resuming)]
    commands = ["`" + typed(s, s.control) + "`" + inside(s)
                for s in found if s.control] \
        + ["`" + typed(s) + "`" + inside(s) for s in whole]
    if commands:
        print("before any step, in " + str(place) + ": "
              + " and then ".join(commands) + ". this runs the project's own "
              + ("test commands" if any(s.by_exit for s in found) else
                 "vitest config, setup files and tests") + ", and whatever"
              " they reach (a database, a service, what a .env names)",
              flush=True)
    for suite in found:
        control_green(fm, suite, runs, place, resuming, own, cmd)
    if not whole:
        return None
    began = [began_on((timed or gates)[0], s, place, carrying, own)
             for s in whole]
    exits = {k: v for b in began for k, v in b.exits.items()}
    if not timed:
        return Began(None, None, None, None, exits)
    return Began([f for b in began for f in b.left_out],
                 any(b.red for b in began),
                 tuple(f for b in began for f in b.idle),
                 sum(b.skipped for b in began), exits)


def began_on(gate, suite, place, carrying, own):
    """-> the Began of one whole suite, `gate` the first command gate of the
    flow, or the first on a suite when none is one (`ready`)."""
    cmd = gate["command"]
    called = "the whole suite" + (
        " " + suite.name if len(every_of(cmd)) > 1 else "")
    files = files_of(suite, take(place))
    ran = suite_run(suite, place, given_to(
        cmd, suite, gate.get("timeout"), gate["gate"] == "command"), files,
        own=own)
    o = ran.outcome
    red = carrying and o.state in (suites.RED, suites.LOAD)
    words = testlog.hidden(o.said)
    if o.state == suites.GREEN or red:
        print(("red as the run starts, and carried: " if red
               else called + " is green as the run starts: ") + words)
        if o.at:
            print("left out by the project, so no gate runs "
                  + ("it" if len(o.at) == 1 else "them") + ": "
                  + ", ".join(o.at))
        return Began(list(o.at), red, o.idle, o.skipped,
                     {suite.name: o.state if o.state == suites.GREEN
                      else words} if suite.by_exit else {})
    if o.state == suites.NONE and not files and not o.at:
        print(called + " holds no test yet: " + words)
        return Began([])
    raise ValueError(
        REFUSED + called + " is not green as it is: " + words
        + ". each step would be sent back for what was there before it" + (
            way_out(suite, ran, key("suite_timeout", suite, cmd))
            if own else ". make `" + typed(suite) + "` pass in "
            + str(suite.at(place)) + (
                ", or raise " + key("suite_timeout", suite, cmd) if ran.late
                else ", or take out what fails")
            + ", then start it again"
            + (CARRY if o.state in (suites.RED, suites.LOAD) else "")))


def way_out(suite, ran, ceiling):
    """-> what to do about `ran`, a run of `suite` that is not green in the
    checkout --worktree made, `ceiling` the key its time is set by. packages
    are what is missing where it did not start or did not load; an exit alone
    does not say which."""
    if ran.late:
        return COMMITTED + "end in that time, or raise " + ceiling \
            + ", then start it again"
    if ran.outcome.state in (suites.BROKE, suites.LOAD):
        return GONE_AGAIN
    return COMMITTED + "pass, or take out what fails, then start it again" + (
        ", or start it without --worktree where a package is what is missing:"
        " that checkout holds none" if suite.by_exit else "")


def unplaced(found, place, resuming=False):
    """-> what the project file says of its suites that `place` does not bear
    out, "" for nothing: an `in:` that is no folder of it, a test file two
    suites name, a `guards:` glob that matches no file. a resumed leg finds
    the place as a step left it, so there only the folders are asked after."""
    for s in found:
        if not s.folder:
            continue
        try:
            there = s.at(place).resolve().relative_to(
                Path(place).resolve()).as_posix()
        except (OSError, ValueError):
            there = ""
        if not there or not s.at(place).is_dir():
            return s.name + ": in: " + s.folder + " is no folder of the" \
                " place. write its path from the top of the place"
        # git and a runner give a file by its true name, and every match is
        # against that
        if there != s.folder:
            return s.name + ": in: " + s.folder + " is " + there + " in the" \
                " place. write it so"
    if resuming or len(found) == 1 and not found[0].guards:
        return ""
    start = take(place)
    files = [start.from_place(rel) for rel in start.files()]
    for s in found:
        for g in s.guards:
            if not any(map(suites._glob(g).match, files)):
                return s.name + ": guards: " + g + " matches no file of the" \
                    " place. write a glob from the top of the place that" \
                    " does, or take it out"
    for f in files if len(found) > 1 else ():
        mine = [s for s in found if runs(s, f)]
        if len(mine) > 1:
            return suites.both(mine[0], mine[1], f)
    return ""


def keep_start(start, began):
    """put what `ready` gave on the start snapshot `start`, which a resumed
    leg reads it from."""
    if began is not None and start is not None:
        start.left_out, start.suite_red = began.left_out, began.red
        start.idle, start.skipped = None if began.idle is None \
            else list(began.idle), began.skipped
        start.exits = began.exits or None


def typed(suite, file=None):
    """-> the command a person types for one file, or for every one."""
    return subprocess.list2cmdline([
        suite.named(file) if w == suites.TEST else w
        for w in suite.command(bool(file))])


def control_green(fm, suite, runs, place, resuming, own, cmd=None):
    """raises ValueError when the control test of `suite` is not green in
    `place` (`ready`)."""
    from agentweft.flow.spec import own_steps

    if own_steps(fm.raw) and any(
            g.get("gate") == "red-first" and runs(s, g)
            for s in fm.steps for g in s.get("gates") or []):
        raise ValueError(REFUSED + "red_proof: own-step shows its red by a"
                         " replay, and " + NO_REPLAY)
    if suite.by_exit:
        return
    if suite.control is None:
        print("tests: " + suite.name + " names no control:, so nothing shows"
              " before the first step that its runner works here, and a test"
              " file that does not load is never a red test")
        return
    file = _file(suite.control, place)
    if file:
        ran = one(suite, file, place, own=own)
        o = ran.outcome
        if o.state == suites.GREEN:
            print("the control test " + file + " is green")
            return
        said = "the control test " + testlog.hidden(named_in(file, o))
        todo = ". make `" + typed(suite, file) + "` pass in " \
            + str(suite.at(place)) \
            + (", or raise " + key("timeout", suite, cmd) if ran.late
               else "") \
            + ", then start it again"
        todo = way_out(suite, ran, key("timeout", suite, cmd)) if own else todo
    else:
        said = "the control test " + suite.control + " is no file in " \
            + ("the commit --worktree checked out" if own else str(place))
        todo = ". name a small test file that passes there as control:"
    if resuming and (not file or o.state != suites.BROKE):
        print(said + ", as the run left the place")
        return
    raise ValueError(REFUSED + said + todo)


def place_of(gate):
    return Path(gate.where) if gate.where else Path.cwd()


def seconds_of(gate, suite, whole=False):
    said = given_to(gate.opts.get("command"), suite, gate.opts.get("timeout"),
                    whole)
    return int(said) if said else None


def given_to(cmd, suite, timeout, whole):
    """-> the seconds a run of `suite` has, None for none said: `timeout` is
    the gate's, which is the first suite's own where that has one, and any
    other suite has its own or the one the flow gave the gate. the time for one
    file says nothing of a suite that is only a command."""
    if suite.by_exit and not whole:
        return suite.suite_timeout
    if suite is of(cmd):
        return timeout
    return (suite.suite_timeout if whole else suite.timeout) or cmd.given


def keeper(gate, side):
    return gate.kept.to(gate.name, side) if gate.kept is not None else None


# --- which files


def on_line(text):
    """-> what the first `TEST:` line of `text` says, "" for none."""
    for line in (text or "").splitlines():
        if line.strip().startswith(LINE):
            return line.strip()[len(LINE):].replace("`", "").strip()
    return ""


def named(text, place):
    """-> (the test files the `TEST:` line of `text` names, as paths from
    `place`, the words of it that are none). the file is what this runner
    takes, so a title after `::` is left out, up to the next file."""
    said = on_line(text)
    if not said:
        return [], []
    files, other, title = [], [], False
    for word in said.replace(",", " ").split():
        head, cut, _ = word.partition("::")
        found = _file(head, place)
        if found:
            files.append(found)
            title = bool(cut)
            continue
        # `file - title` and `file (a remark)` name the file too
        title = title or bool(files) and (word == "-" or word[0] == "(")
        if not title:
            other.append(word)
    whole = _file(said.split("::")[0], place) if other else ""
    # a path may hold a space
    return ([whole], []) if whole else (list(dict.fromkeys(files)), other)


def _file(said, place):
    """-> `said` as a path from `place` when it is a file in it, else "".
    either separator splits it, on every system. one that starts with a dash
    would reach the runner as an option."""
    said = said.strip().rstrip(".").strip()
    if not said or said.startswith("-") or other_share(said, place):
        return ""
    try:
        path = (Path(place) / said.replace("\\", "/")).resolve()
        rel = path.relative_to(Path(place).resolve()).as_posix()
        return rel if path.is_file() and not rel.startswith("-") else ""
    except (OSError, ValueError):
        return ""


def runs(suite, rel):
    """whether `rel`, a test file by its path from the place, is one of the
    suite: by its globs, and by its name too when one of them is not read
    here."""
    globs = [suites._glob(p) for p in suite.files]
    return any(g is not None and g.match(rel) for g in globs) \
        or None in globs and bool(WHOLE_FILE.search(rel.rpartition("/")[2]))


def found(start):
    """-> the files the run started with, from the place."""
    return {start.from_place(rel) for held in (
        start.tests, start.specs, start.product) for rel in held}


def holds_none(suite, rel, outcome, start):
    """-> a line for a file `written` gives that is a helper and no test, ""
    for any other: it does not have a test's name, the results hold nothing
    of it, and no test of it ran as the run started."""
    there = rel in found(start)
    if outcome.state != suites.NONE or outcome.cases != {} \
            or suites.named_as_test(suite, rel) \
            or there and rel not in (start.left_out or ()):
        return ""
    return rel + " was " + ("changed" if there else "added") + ", files:" \
        " names it, and it is not named as a test is and holds none, so" \
        " nothing here runs it by itself"


def files_of(suite, start):
    """-> the test files the place holds now that the suite's globs name, as
    paths from it."""
    globs = [g for g in map(suites._glob, suite.files) if g is not None]
    return [rel for rel in map(start.from_place, start.files())
            if any(g.match(rel) for g in globs)
            and (start.place / rel).is_file()]


def written(cmd, start):
    """-> the test files to run that the run added or changed, from the
    place."""
    return [rel for rel in (start.from_place(r) for r, _ in
                            start.test_changes())
            if any(runs(s, rel) for s in every_of(cmd))]


def elsewhere(cmd, start):
    """-> a line for each file the run added or changed that is named as a
    test is and that no suite takes in: another runner's, or one the globs
    miss."""
    found = every_of(cmd)
    return [rel + " was added and " + (
        "this suite does not run" if len(found) == 1
        else "no suite of the project runs") + " it, so nothing shows it"
        " passes" for rel in (start.from_place(r) for r, _ in
                              start.test_changes())
        if WHOLE_FILE.search(rel.rpartition("/")[2])
        and not any(runs(s, rel) for s in found)]


def moved(start):
    """-> the product files, from the place, not as the run started."""
    return sorted(start.from_place(rel) for rel in changed(
        start.product, start.product_now()))


def as_started(cmd, start, files):
    """whether each of `files` ({file: `seen_red` of it}, tests the run
    started with, red in the place) was red as the run started too: a test in
    it failed, and since the start nothing moved but other test files. a
    failing run stores a first snapshot beside one of them, which is no move
    of the project's."""
    own = {snap_of(f) for f in files}
    return all(seen[0] == suites.RED for seen in files.values()) \
        and not moved(start) and all(
            any(runs(s, start.from_place(r)) for s in every_of(cmd))
            or r not in start.tests and start.from_place(r) in own
            for r, _ in start.test_changes())


def snap_of(file):
    """-> where vitest stores the snapshots of the test file `file`."""
    folder, sep, name = file.rpartition("/")
    return folder + sep + "__snapshots__/" + name + ".snap"


def held(order):
    """-> {file: sha256} of the tests the run's red proof is on, {} for no
    proof."""
    proof = getattr(order, "proof", None) or {}
    out = dict(proof.get("tests") or {})
    out.update((proof.get("again") or {}).get("tests") or {})
    return out


# as `Order.lines_moved` says them
ADDED, PUT_IN, CHANGED, UNREAD = "added", "put in", "changed", "unread"
MORE_LINES = " took more lines after the code was there and lost none: "


def more_said(seen, outcome):
    """-> what follows a proved file's name when lines were only put into it
    since: how many of its tests failed before the code, and by title the
    ones of `outcome` that did not."""
    red = {testlog.hidden(t): n for t, n in (
        seen[2] if len(seen) > 2 else {}).items()}
    if not red:
        return MORE_LINES + "which of its tests were red then is not known"
    rest = [t for t in by_title(outcome.cases) if t not in red]
    many = sum(red.values())
    return MORE_LINES + (
        "the test that failed then passes now" if many == 1 else
        "the " + str(many) + " tests that failed then pass now") + (
        "; not seen red: " + ", ".join(
            "`" + suites._cut(t) + "`" for t in rest[:3])
        + (" and " + str(len(rest) - 3) + " more" if len(rest) > 3 else "")
        if rest else "; no other test is in it")


OTHER_LINES = {
    CHANGED: "lines of it were changed or taken out since it was red",
    PUT_IN: "it took lines since it was red that are no whole new test, so"
            " what the test that failed asks now is not known",
    UNREAD: "it is not as it was when it was red, and that text was not kept"}


# --- the red-test gate


def rewrites(order, text, place):
    """whether an answer owes no word on how its test fails: a test it names
    was called wrong once product code was written (`Order.rewritten`), so no
    red of it can be shown. one with no `TEST:` line is told of that line."""
    ruled = getattr(order, "rewritten", None)
    if not ruled or not order.past_red():
        return False
    return not on_line(text) or any(f in ruled for f in named(text, place)[0])


def red_test(gate, cmd, text, want_red):
    """-> what the red-test gate says of the suites' test files."""
    from .gates.redtest_gate import says_no_test

    place = place_of(gate)
    if want_red and says_no_test(text):
        return gate.fail("the " + LINE + " line says no test was written, so"
                         " there is no test to run red")
    files, other = named(text, place)
    if not files and not other and not want_red:
        files = sorted(f for f in {
            **held(gate.order), **(getattr(gate.order, "rewritten", None)
                                   or {})} if _file(f, place))
        for answer in reversed(gate.earlier):
            if files:
                break
            files, other = named(answer, place)
    if other:
        return gate.fail(", ".join(other) + " on the " + LINE + " line is no"
                         " file in " + str(place) + ". write the line as the"
                         " test file, or several, apart by spaces or commas")
    if not files:
        return gate.could_not(False, "no " + LINE + " line, so there is no"
                              " test to run", "could not run a test: no "
                              + LINE + " line names one")
    lost = homeless(gate, cmd, files)
    if lost is not None:
        return lost
    return (red if want_red else green)(gate, cmd, files, place)


def homeless(gate, cmd, files):
    """-> the fail for a file of `files` that is of no one suite, None for
    none: the step put it there, so it is sent back."""
    why = next((w for w in (of_file(cmd, f)[1] for f in files) if w), "")
    return gate.fail(why + ". put the test where one of them " + (
        "alone names it" if "of both" in why else "does")) if why else None


def looking(gate, cmd, place, side):
    """-> a function from a test file to (its Suite, the Ran of it). a suite
    that is only a command is started once for all of its files, and with the
    change not at all when it ended green on these very files."""
    whole = {}

    def look(f):
        suite, _ = of_file(cmd, f)
        if suite.name in whole:
            return suite, whole[suite.name]
        held = suite.ledger.green(suite, place) if suite.by_exit \
            and suite.ledger is not None and side == "with" else None
        ran = Ran(suites.Outcome(suites.GREEN, held["said"])) if held else one(
            suite, f, place, seconds_of(gate, suite), keeper(gate, side))
        if suite.by_exit:
            whole[suite.name] = ran
        return suite, ran
    return look


def left_to_end(gate, cmd, files):
    """-> the ones of `files` that nothing runs before the end
    (`suites.waits`), but for one the red proof is on: only its own run closes
    that."""
    proof = held(gate.order)
    return [f for f in files if f not in proof
            and any(suites.waits(s) for s in [of_file(cmd, f)[0]] if s)]


def at_the_end(cmd, files):
    names = list(dict.fromkeys(of_file(cmd, f)[0].name for f in files))
    return ", ".join(files) + (" is" if len(files) == 1 else " are") + " of " \
        + " and ".join(names) + ", which only runs whole and only at the end"


def green(gate, cmd, files, place):
    said, look = [], looking(gate, cmd, place, "place")
    later = left_to_end(gate, cmd, files)
    if later and len(later) == len(files):
        out = gate.ok("nothing was run: " + at_the_end(cmd, later))
        out.skipped = True
        return naming(out, files)
    for f in files:
        if f in later:
            said.append(at_the_end(cmd, [f]))
            continue
        suite, ran = look(f)
        if ran.outcome.state != suites.GREEN:
            return failed(gate, ran, "not green: " + named_in(f, ran.outcome),
                          suite)
        said.append(named_in(f, ran.outcome))
    return naming(gate.ok("green: " + "; ".join(said)), files)


def red(gate, cmd, files, place):
    """red shown in the place. it is the start while no product file moved;
    after that a test sent back for passes once the run holds a red proof, or
    the ruling that called it wrong (`Order.rewritten`), and what the pass
    says never calls it red."""
    start = gate.start
    proof = held(gate.order)
    code = moved(start) if start is not None and start.hashed else []
    ruled = getattr(gate.order, "rewritten", None) or {}
    if code and not proof and not ruled:
        return gate.broke("could not show red: product code is written ("
                          + short(code) + ") and " + NO_REPLAY)
    asked, extra = list(files), []
    if start is not None and start.hashed and not code:
        asked += [f for f in moved_since(gate.order, cmd, place)
                  if f not in files]
        extra = [f for f in written(cmd, start) if f not in asked
                 and f not in proof]
    lost = homeless(gate, cmd, asked + extra)
    if lost is not None:
        return lost
    shown, titles, pins, after, beside, would = {}, {}, [], [], [], []
    look, exits, still = looking(gate, cmd, place, "place"), {}, []
    later = left_to_end(gate, cmd, asked + extra)
    if later:
        still.append("not shown red: " + at_the_end(cmd, later))
        would.append(still[0])
    aside = [no_test_of(of_file(cmd, f)[0], f) for f in files]
    aside = [w for w in aside if w]
    still += aside
    would += aside
    for f in [f for f in asked + extra if f not in later
              and not no_test_of(of_file(cmd, f)[0], f)]:
        suite, ran = look(f)
        if suite.by_exit and ran.outcome.state == suites.RED and not code:
            began = (start.exits or {}).get(suite.name) \
                if start is not None and start.hashed else None
            if began == suites.GREEN and f not in proof and any(
                    of_file(cmd, p)[0] is suite and sha_now(place, p)
                    for p in proof):
                still.append(f + " is not shown red: the command of "
                             + suite.name + " was red before it was there, so"
                             " its exit says nothing of it")
                would.append(still[-1])
                continue
            # a suite of the end is not read as the run starts
            if proof and began != suites.GREEN and (
                    began or suite.when == suites.END):
                if f in proof:
                    still.append(f + " is still red as given: "
                                 + ran.outcome.said)
                else:
                    would.append(f + " is not shown red: " + suite.name
                                 + " was red as the run started, so its exit"
                                 " says nothing of a test written since")
                continue
            if began != suites.GREEN:
                return gate.broke("could not show red: " + suite.name + " was"
                                  " not seen green as the run started, and an"
                                  " exit says nothing of which test failed")
            shown[f] = (suites.EXIT, testlog.hidden(ran.outcome.why), {})
            exits.setdefault(suite.name, (ran, []))[1].append(f)
            continue
        state, said = ran.outcome.state, named_in(f, ran.outcome)
        no_proof, control = no_load_proof(
            suite, f, ran.outcome, place, seconds_of(gate, suite)) \
            if state == suites.LOAD and not code else ("", None)
        if no_proof:
            said = said + ". " + no_proof
            if control is not None:
                return failed(gate, control, "not red: " + said, suite)
        if state == suites.GREEN:
            if f in asked and f in proof and not code:
                return gate.fail(f + " passes before the patch, and the run"
                                 " showed it red: " + said)
            pins.append(f)
            if f not in proof:
                would.append(f + " is a pin: every test in it passes as the"
                             " code stands, so nothing showed it red")
            elif gate.order.lines_moved(f) == ADDED:
                would.append(f + more_said((seen_in(
                    gate.order.proof).get("seen") or {}).get(f) or [],
                    ran.outcome))
        elif state == suites.RED and code:
            after.append(said)
        elif state in (suites.RED, suites.LOAD) and not code \
                and not no_proof:
            shown[f] = seen_red(ran.outcome)
            titles[f] = apart(ran.outcome)
            beside.append(red_said(f, ran.outcome, start))
            if found_there(f, start):
                would.append(f + " was there before the run: read that the"
                             " test that failed in it is one the step wrote")
        elif f in asked or state == suites.REFUSED:
            return failed(gate, ran, "not red: " + said + (
                ", on the code as it is now" if state == suites.LOAD and code
                else ""), suite)
        elif state == suites.NONE and ran.outcome.skipped \
                and f not in found(start):
            return failed(gate, ran, f + " was added and every test in it is a"
                          " todo or skipped, so it shows nothing and the whole"
                          " suite fails on it. write a test in it that runs,"
                          " or take the file out: " + ran.outcome.said, suite)
        else:
            would.append(holds_none(suite, f, ran.outcome, start)
                         or f + " was added, the " + LINE + " line does not"
                         " name it, and it shows nothing: " + said)
    if not proof and not shown and not code and later:
        return gate.fail(still[0] + ". put the test that is red before the"
                         " code in a suite that runs after each step: "
                         + ", ".join(s.name for s in every_of(cmd)
                                     if not suites.waits(s)))
    if not proof and not shown and not code and aside:
        return gate.fail("; ".join(aside) + ". name the test file on the "
                         + LINE + " line")
    if not proof and not shown and not code:
        deaf = list(dict.fromkeys(s.name for s in (
            of_file(cmd, f)[0] for f in files) if s.by_exit))
        return gate.fail("the test passed before the patch: "
                         + ", ".join(files) + "".join(
                             ". " + n + " still ends in exit 0 with it there,"
                             " so its command may not take that file in"
                             for n in deaf))
    beside += [", ".join(of_it) + ": " + ran.outcome.said + ", and exit 0 as"
               " the run started, with no product file moved since. the whole"
               " command took " + str(ran.took) + " s"
               for ran, of_it in exits.values()]
    out = gate.ok()
    out.detail = "; ".join(
        (["red, " + ", ".join(beside)] if beside else []) + still
        + ["fails on the code as it is now, not shown red on the start (product"
           " code is written and " + NO_REPLAY + "): " + s for s in after]
        + (["not shown red, listed as a pin: " + ", ".join(pins)]
           if pins else []))
    out.would = [READ + w for w in would]
    if shown and start is not None and start.hashed:
        beside_of = kept_of(cmd, start)
        shown = {f: s + ({t: sha for t, sha in beside_of(f).items() if t != f}
                         if s[0] == suites.EXIT
                         else may_read(place, f, beside_of(f)),) + (
            (titles[f],) if titles.get(f) else ()) for f, s in shown.items()}
    out.files = shown or None
    return naming(out, files)


def no_test_of(suite, f):
    """-> why the exit of a suite that is only a command shows no red of the
    file `f`, "" for one it does and for any other suite."""
    return "" if not suite.by_exit or runs(suite, f) else (
        f + " is no test file of " + suite.name + " (files: "
        + ", ".join(suite.files) + "), so no exit shows a red of it")


def moved_since(order, cmd, place):
    """-> the proved files that are not as they were shown red, or that may
    read a file that is not: before any code, their red is shown again."""
    proof = getattr(order, "proof", None) or {}
    beside_of = kept_of(cmd, order.start) if proof else None
    out = []
    for f, sha in sorted(held(order).items()):
        seen = (seen_in(proof).get("seen") or {}).get(f) or []
        is_now = sha_now(place, f)
        suite = of_file(cmd, f)[0]
        if is_now is not None and (
                is_now != sha or len(seen) > 3 and suite and (
                    not_by_exit(suite, f, seen, beside_of(f), False)
                    if suite.by_exit
                    else may_read(place, f, beside_of(f)) != seen[3])):
            out.append(f)
    return out


def red_said(file, outcome, start):
    if outcome.state == suites.LOAD:
        said = file + " did not load" + (": " + outcome.why if outcome.why
                                         else "") \
            + "; red only if the change adds it"
    else:
        said = named_in(file, outcome)
    if found_there(file, start):
        said += " (the run found this file: read that the failing test is one" \
            " the step wrote)"
    return said


def found_there(file, start):
    """whether `file` was there as the run started, the run changed it, and
    nothing showed its tests green before that."""
    return start is not None and (
        start.left_out is None or start.suite_red) and any(
        rel in start.tests and start.from_place(rel) == file
        for rel, _ in start.test_changes())


def named_in(file, outcome):
    """-> an outcome's words, which name the file or have it put before
    them."""
    return outcome.said if outcome.said.startswith(file) \
        else file + ": " + outcome.said


def naming(r, files):
    r.named = list(files)
    return r


def short(names, most=3):
    return ", ".join(names[:most]) + (
        " and " + str(len(names) - most) + " more" if len(names) > most
        else "")


def on_files(text, files):
    """-> `text` with its first `TEST:` line naming the files alone, for the
    readers after the gate, as it was when it does already."""
    now = LINE + " " + " ".join(files)
    lines = (text or "").split("\n")
    for i, line in enumerate(lines):
        if line.strip().startswith(LINE):
            if on_line(line) != " ".join(files):
                lines[i] = now
            break
    return "\n".join(lines)


def proof_of(r):
    """-> what the red proof keeps of a red a suite showed, {} for any
    other: {file: [how it was red, what it said, {name of each test that
    failed: how many of that name there were}, {what else it may have read:
    sha256}, what tells its hidden titles apart (`apart`), if any]}."""
    files = getattr(r, "files", None)
    return {"seen": dict((f, list(s)) for f, s in files.items())} \
        if files else {}


def seen_red(outcome):
    """-> what is kept of a red: (how, what it said, the tests that failed).
    a file is red by the tests in it, so each of these has to run and pass
    before the file is green. what else it may have read goes after these
    (`may_read`), and after that what tells its hidden titles apart
    (`apart`), when it has any."""
    return outcome.state, testlog.hidden(outcome.why), dict(
        (name, sum(n)) for name, n in by_title(
            {t: n for t, n in (outcome.cases or {}).items() if n[1]}).items())


# what a title that hides a word is told by, beside the title as a record
# keeps it: the hash is keyed with this, which is in memory alone, so nobody
# who reads a record can try short words against it. another leg has another
KEY, LEG = secrets.token_bytes(32), secrets.token_hex(8)


def told_by(title):
    return hmac.new(KEY, title.encode("utf-8", "surrogatepass"),
                    hashlib.sha256).hexdigest()


def apart(outcome):
    """-> {a hidden title of a test that failed: {"leg": the leg that saw it,
    "failed": {`told_by` each title that reads so: how many of it there
    were}, "alike": [passed, failed, neither] of every test that reads so}},
    {} when no title of them hides a word."""
    alike, out = by_title(outcome.cases), {}
    for title, n in (outcome.cases or {}).items():
        name = testlog.hidden(title)
        if n[1] and name != title:
            held = out.setdefault(name, {"leg": LEG, "failed": {},
                                         "alike": alike[name]})
            held["failed"][told_by(title)] = sum(n)
    return out


def asked_after(name, was, held, cases, edited=False):
    """-> (how many tests that read as `name` have to pass now, how many do,
    how many are off that were not) for one that failed `was` times, `held`
    what `apart` kept of it, None for nothing. in the leg that kept it each
    title is asked after alone. one that is not there was taken out when the
    file was `edited`; when it was not, the file gives another title on each
    load, which is told apart no more than in another leg: there as many have
    to pass as ran, and no more be off than were."""
    ran, _, idle = by_title(cases).get(name) or (0, 0, 0)
    if not held:
        return was, ran, idle
    now = dict((told_by(title), n) for title, n in (cases or {}).items())
    gone = 0
    for title, n in sorted(held["failed"].items()):
        passed, _, off = now.get(title) or (0, 0, 0)
        if title not in now:
            gone = n
        elif passed < n or off:
            return n, passed, off
    if not gone:
        return was, was, 0
    if edited and held.get("leg") == LEG:
        return gone, 0, 0
    then = held["alike"]
    return then[0] + then[1], ran, max(0, idle - then[2])


def by_title(cases):
    """-> `cases` ({name: [passed, failed, neither]}) by each name as a record
    keeps it (`testlog.hidden`), the ones that read the same then as one."""
    out = {}
    for name, n in (cases or {}).items():
        was = out.setdefault(testlog.hidden(name), [0, 0, 0])
        was[:] = [a + b for a, b in zip(was, n)]
    return out


def kept_of(cmd, start):
    """-> a function from a test file to the `others` of its suite, or its
    `test_side` for one that is only a command, each read once."""
    read = {}

    def of_its_suite(f):
        suite, _ = of_file(cmd, f)
        if suite.name not in read:
            read[suite.name] = test_side(cmd, suite, start) \
                if suite.by_exit else others(suite, start, every_of(cmd))
        return read[suite.name]
    return of_its_suite


def test_side(cmd, suite, start):
    """-> {path: sha256} of every test file, helper, fixture and file of the
    test runner's own that a result of `suite` stands for
    (`testledger.guarded`), as the place is now. its command says nothing of
    what it read, so each of them has to be as it was between its red and its
    green, and what else moved is the change."""
    tests, _, _, rest = start.parts()
    return testledger.guarded(every_of(cmd), suite,
                              start.every((tests, rest)))


def not_by_exit(suite, file, seen, now, edited):
    """-> why the green `file` of a suite that is only a command does not show
    that the change mended it, "" when it does: anything of its tests moved
    since the red, but for a test file that was added."""
    if seen[:1] != [suites.EXIT]:
        return "its red was not read by an exit, so nothing compares the two"
    if edited:
        return "it has changed since the red was read, and an exit says" \
            " nothing of which test failed then"
    was = seen[3] if len(seen) > 3 else {}
    return in_there({f for f, sha in was.items() if now.get(f) != sha}
                    | {f for f in now if f not in was and f != file
                       and not runs(suite, f)})


def others(suite, start, found=()):
    """-> ({support file: sha256}, {test file: sha256}) of the place as it is
    now, by path from it: what a test file may read beside the product code. a
    support file is one of the tests that is no test itself, a config of the
    runner, or a setup one names. one that only another suite of `found`
    guards goes with the tests, so it counts where a file names it. a `.snap`
    is left out, since a run stores into it as it goes, and so is python,
    which this runner does not read."""
    tests, _, product = start.hashes()
    setups = suites.setups_named(suite.at(start.place))
    support, named_tests = {}, {}

    def its_own(f):
        by = [s for s, _ in suites.guarding(found, f)]
        return not by or suite in by

    for rel, sha in tests.items():
        f = start.from_place(rel)
        if not f.endswith((".snap", ".py")):
            (named_tests if suites.named_as_test(suite, f) or not its_own(f)
             else support)[f] = sha
    for rel, sha in product.items():
        f = start.from_place(rel)
        if (suites.CONFIG.search(f) or any(
                f == s or f.endswith("/" + s) for s in setups)) \
                and its_own(f):
            support[f] = sha
    return support, named_tests


def may_read(place, file, now):
    """-> {path: sha256} of what the test file `file` may read of `now`
    (`others`): every support file, since a setup, a mock or a file in
    between may bring one in, and each other test file that it or one of
    those names."""
    support, tests = now
    texts = [_text(place, f) for f in [file] + [
        s for s in support if CODE_FILE.search(s)]]
    return {**support, **{t: sha for t, sha in tests.items() if t != file
                          and any(names(text, t) for text in texts)}}


def _text(place, f):
    try:
        return (Path(place) / f).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def names(text, path):
    """whether the code `text` holds a string that ends in the name of the
    file `path`, with its extension or without, or in the name of its folder
    for an index file: an import has to."""
    name = path.rpartition("/")[2]
    said = {name, CODE_FILE.sub("", name)}
    if CODE_FILE.sub("", name) == "index":
        said.add(path.rpartition("/")[0].rpartition("/")[2])
    return any(s and s in text and re.search(
        r"""["'`/]""" + re.escape(s) + r"""/?["'`]""", text) for s in said)


def moved_beside(place, file, was, now, edited, loaded=True):
    """-> why the green `file`, whose red was shown, is no sign that the
    change mended it: something else it may read is not as it was then, `was`
    ({path: sha256}, None for a proof that kept none). a file added since
    counts when this one names it, but not when this one was `edited` since,
    which may name it for a test of its own. for a red that did not load, not
    `loaded`, any helper added since counts: it may be what was missing, under
    an alias that spells nothing of its name. "" for no such file."""
    if was is None:
        return "what else the suite read as it failed was not kept"
    held = {**now[0], **now[1]}
    gone = {f for f, sha in was.items() if held.get(f) != sha}
    if not edited:
        text = _text(place, file)
        gone |= {f for f in held if f not in was and f != file
                 and (suites.CONFIG.search(f) or names(text, f)
                      or not loaded and f in now[0])}
    return in_there(gone)


def in_there(gone):
    return "" if not gone else short(sorted(gone)) + ", which it may use, " + (
        "has" if len(gone) == 1 else "have") + " moved since it was red, so" \
        " what failed then may have been in there"


def seen_in(proof):
    """-> {"seen": what the red `proof` keeps of each file of a declared
    suite} for a run that carries it, {} for a proof that keeps none."""
    seen = dict(proof.get("seen") or {})
    seen.update((proof.get("again") or {}).get("seen") or {})
    return {"seen": seen} if seen else {}


def not_mended(seen, outcome, edited):
    """-> why the green `outcome` of a file does not show that what was
    `seen` red in it passes now, "" when it does. `edited` is whether the
    file holds other bytes than when it was red."""
    how, _, names = (list(seen) + ["", "", {}])[:3]
    if how == suites.RED and names:
        held = seen[4] if len(seen) > 4 else {}
        for name, was in sorted(names.items()):
            name = testlog.hidden(name)
            was, passed, off = asked_after(name, was, held.get(name),
                                           outcome.cases, edited)
            if passed >= was and not off:
                continue
            return "`" + suites._cut(name) + "`, which failed before the" \
                " code, " + ("is skipped now" if off else "is not in the"
                             " results now" + (
                                 ": renamed or taken out" if edited else ". a"
                                 " title made as the file loads (a date, a"
                                 " random value) does that: give the test a"
                                 " fixed one")
                             if not passed else "ran " + str(was) + " times"
                             " then and " + str(passed) + " now")
    if how == suites.LOAD and edited:
        return "it did not load before the code and the file has changed" \
            " since, so what kept it from loading may have been its own" \
            " mistake"
    if how == suites.EXIT:
        return "its red was read by an exit, which names no test"
    return "" if how else "which test in it failed before the code was not" \
        " kept"


def no_load_proof(suite, file, outcome, place, seconds=None):
    """-> (why the test file `file`, which did not load, shows no red, the
    Ran of the control test when that is why), ("", None) when it does. a
    broken setup or install fails every file the way the missing code does:
    the control test, green at this same moment, tells the two apart."""
    shared = [p for p in outcome.at if suites._rel(p).rpartition("/")[2]
              != file.rpartition("/")[2]
              and suites.is_setup(p, suite.at(place))]
    if shared:
        return "what failed is " + shared[0] + ", a setup the test files" \
            " share, and not the missing code", None
    if suite.control is None:
        return "with no control: in the project file, a file that does not" \
            " load is no proof. import what is missing inside the test, so" \
            " that the file loads and the test fails, or have a control:" \
            " named", None
    control = _file(suite.control, place)
    if not control:
        return "the control test " + suite.control + " is gone from the" \
            " place, so nothing tells a missing module from a broken" \
            " install", None
    ran = one(suite, control, place, seconds)
    if ran.outcome.state == suites.GREEN:
        return "", None
    return "the control test " + control + " is not green at this moment" \
        " either (" + ran.outcome.said.removeprefix(control + " ").replace(
            "did not load", "it did not load", 1) \
        + "), so what is broken is not the missing code", ran


# --- the command gate


def due_now(cmd, moment, start, order, known=True):
    """-> (what of the suites of `cmd` to start at `moment` (`suites.due`),
    the files changed since `start`, None when it is not the run's own and so
    not `known`)."""
    found = every_of(cmd)
    ledger, now = found[0].ledger, start.every()
    # what the end only observes may not stop the next go in its place
    own = [t for t in own_tests(cmd, start, order) if not (
        END_OBSERVES and t["by"] == FAILED_LATE)] if known else []
    # a test file that is gone is a change too
    files = changed(start.at_start(), now) if known else None
    return suites.due(
        found, moment, files, own,
        None if ledger is None else ledger.this_leg(),
        {s.name: testledger.state_of(testledger.guarded(found, s, now), {})[0]
         for s in found}), files


def in_turn(found, start, whole, ask, still):
    """-> each Due of `whole`, then, round by round, each suite of `found` that
    a start of another made due: a command may write a file that one before it
    was run on. `ask()` gives what is due then. a chain of them ends within as
    many rounds as there are suites, so there are no more. `still` gets
    {suite: the files that moved so} for the ones that are due yet after
    that."""
    def now():
        files = start.every()
        return {s.name: testledger.guarded(found, s, files) for s in found}

    if len(found) == 1 or not whole:
        yield from whole
        return
    then = now()
    last = dict(then)
    for _ in found:
        for due in whole:
            yield due
            then = now()
            last[due.suite.name] = then[due.suite.name]
        moved = {name: changed(files, then[name])
                 for name, files in last.items()}
        whole = [d for d in ask() if not d.files and moved[d.suite.name]] \
            if any(moved.values()) else []
        if not whole:
            return
    still.update((d.suite.name, moved[d.suite.name]) for d in whole)


def not_settled(still, ran, found, start):
    """-> {suite: what is said of it} for `in_turn`'s `still`: in place of its
    green for one of `ran`, and the head's own words for one that was not
    started. `start` is None when it is not the run's own."""
    out = {name: name + ": green, before " + testledger.files_said(files)
           + " moved, which a start of another suite wrote"
           for name, files in still.items() if name in ran}
    for s in found:
        if s.name in still and s.name not in ran:
            out[s.name] = s.name + ": " + (
                "not run: no step started it" if s.ledger is None else
                testledger.stands(found, s, s.ledger, *(
                    (None, {}) if start is None
                    else (start.at_start(), start.every()))).words)
    return out


def own_tests(cmd, start, order):
    """-> [{"suite", "file", "by"}] the run's own tests: each file its red
    proof is on, each it wrote or changed, and each that failed in it at any
    start so far but the retro's, that is still there."""
    found = every_of(cmd)
    by = dict.fromkeys(sorted(held(order)), "the red proof is on it")
    for f in written(cmd, start):
        if any(suites.named_as_test(s, f) for s in found if runs(s, f)):
            by.setdefault(f, "this run wrote it")
    ledger = found[0].ledger
    for line in ledger.lines if ledger is not None else ():
        if line["moment"] == testledger.RETRO:
            continue
        for f in line.get("failed") or ():
            by.setdefault(f, FAILED_LATE if line["moment"] == suites.END
                          else "it failed in this run")
    return [{"suite": of_file(cmd, f)[0].name, "file": f, "by": why}
            for f, why in by.items()
            if not other_share(f, start.place)
            and (start.place / f).is_file() and of_file(cmd, f)[0]]


def every(gate, cmd, why):
    """-> what the command gate says of what is due after a step (`suites.due`),
    the first that is not green ending it: the run's own tests, then the whole
    of each suite that guards a changed file. `why` is the gate's words on
    which command it picked. each test file of the place has to be in its
    suite's results with a test that ran, but the ones no test of ran as the
    run started, which are not asked after by themselves either. one suite of
    several that holds no test file, and held none then, is not started, unless
    a start of it showed that it does (`Ledger.no_test`)."""
    place, start = place_of(gate), gate.start
    known = start is not None and start.hashed
    if not known:
        start = take(place)
    there, all_of = found(start), every_of(cmd)

    def ask():
        return due_now(cmd, suites.STEP, start, gate.order, known)

    todo, moved_now = ask()
    said, ran_one, off, own = [], False, {}, []
    off_then = {*(start.left_out or ()), *(start.idle or ())}
    for due in [d for d in todo if d.files]:
        for f in due.files:
            because(due)
            ran = one(due.suite, f, place, seconds_of(gate, due.suite),
                      keeper(gate, "place"))
            if ran.outcome.state == suites.NONE and f in off_then:
                continue
            if ran.outcome.state != suites.GREEN:
                return failed(gate, ran, "one of this run's own tests: "
                              + named_in(f, ran.outcome) + why, due.suite)
            own.append(f)
    if own:
        ran_one = True
        said.append("this run's own tests are green: " + short(own))
    whole, of_each, still = [], {}, {}
    for due in in_turn(all_of, start, [d for d in todo if not d.files],
                       lambda: ask()[0], still):
        suite = due.suite
        whole.append(due)
        because(due)
        files = files_of(suite, start)
        called = suite.name + ": " if len(all_of) > 1 else ""
        if called and not suite.by_exit and not files \
                and not any(runs(suite, f) for f in there) \
                and (suite.ledger is None or suite.ledger.no_test(suite)):
            of_each[suite.name] = called + "no test file of it is there, so" \
                " it was not started"
            if suite.ledger is not None:
                suite.ledger.left(suite, "no test file of it is there")
            continue
        ran = suite_run(suite, place, seconds_of(gate, suite, True), files,
                        start.left_out or (), keeper(gate, "place"),
                        [f for f in files if f not in there
                         and not suites.named_as_test(suite, f)], start.idle)
        if ran.late:
            return gate.broke(
                "the whole suite " + (suite.name + " " if called else "")
                + ran.outcome.said + why + ". the step is not sent back for"
                " it: run `" + typed(suite) + "` in " + str(suite.at(place))
                + " to see whether something in it hangs, or raise "
                + key("suite_timeout", suite, cmd))
        if ran.outcome.state != suites.GREEN:
            return failed(gate, ran, called + ran.outcome.said + why, suite)
        of_each[suite.name] = called + ran.outcome.said
        ran_one, off[suite.name] = True, ran.outcome.skipped
    unsettled = not_settled(
        {name: files for name, files in still.items()
         if name in off or name not in of_each}, off, all_of,
        start if known else None)
    of_each.update(unsettled)
    said += [*of_each.values(), *not_started(
        [s for s in all_of if s.name not in unsettled], whole, moved_now)]
    if not ran_one:
        out = gate.ok("nothing was run: " + "; ".join(said) + why)
        out.skipped = True
        return out
    out = gate.ok("; ".join(said) + why)
    many = sum(off.values())
    would = [READ + w for w in unsettled.values()]
    if start.skipped is not None and many > start.skipped:
        would.append(READ + "tests skipped by the whole suite: " + str(many)
                     + " now, " + str(start.skipped) + " as the run started, so"
                     " read which are off")
    out.would = would or out.would
    return out


def because(due):
    if due.suite.ledger is not None:
        due.suite.ledger.why = [dict(r) for r in due.why]


def not_started(found, whole, files):
    """-> the words on the suites a step left alone, [] for none: the ones that
    guard nothing of `files`, the ones green on these very files, and the ones
    that wait for the end."""
    left = [s for s in found if s.when != suites.END
            and all(d.suite is not s for d in whole)]
    guards = [s.name for s in left if any(
        suites.guarding([s], f) for f in files or ())]
    idle = [s.name for s in left if s.name not in guards]
    end = [s.name for s in found if s.when == suites.END and any(
        suites.guarding([s], f) for f in files or ())]
    return ([", ".join(guards) + ": green on these files already"]
            if guards else []) + (
        [", ".join(idle) + ": not started, nothing it guards changed"]
        if idle else []) + (
        [", ".join(end) + ": runs whole at the end"] if end else [])


# --- the end

# the gate name of what runs once a step that writes product code has passed.
# it observes: what would have sent the step back is written down and stops
# nothing, until a measured run has read what it says as true
AT_END, END_OBSERVES = "end-suites", True
FAILED_LATE = "it failed at the end of this run"


def at_end(run, step):
    """-> the Result of the whole of each `when: end` suite that guards the
    change, None when none does. one that is green on these very files already
    is not started again. every one is run, so what failed is known whole."""
    cmd = next((g["command"] for s in run.fm.steps for g in s.get("gates")
                or [] if of(g.get("command"))), None)
    start = run.start
    if cmd is None or start is None or not start.hashed \
            or all(s.when != suites.END for s in every_of(cmd)) \
            or (getattr(run, "skipped", None) or {}).get("command"):
        return None
    todo, files = due_now(cmd, suites.END, start, run.order)
    ends = [s for s in every_of(cmd) if s.when == suites.END and any(
        suites.guarding([s], f) for f in files)]
    if not ends:
        return None
    for s in ends:
        if s.ledger is not None:
            s.ledger.at(suites.END, step)
    kept, there = run.tests_kept(), found(start)
    good, bad, broke, needs, still = {}, {}, {}, None, {}
    for due in in_turn(every_of(cmd), start, todo, lambda: due_now(
            cmd, suites.END, start, run.order)[0], still):
        suite = due.suite
        for held_ in (good, bad, broke):
            held_.pop(suite.name, None)
        because(due)
        files = files_of(suite, start)
        # it was not run as the run started, so what it leaves out is not known
        ran = suite_run(suite, start.place, suite.suite_timeout or cmd.given,
                        files, None, kept.to(AT_END, "place") if kept else None,
                        [f for f in files if f not in there
                         and not suites.named_as_test(suite, f)])
        words = suite.name + ": " + ran.outcome.said
        if ran.outcome.state == suites.GREEN:
            good[suite.name] = words
            continue
        words += ". run `" + typed(suite) + "` in " + str(suite.at(start.place))
        (broke if ran.outcome.state == suites.BROKE else bad)[
            suite.name] = words
        needs = needs or ran.needs
    if not bad and not broke:
        good.update(not_settled(still, set(good), every_of(cmd), start))
        already = [s.name + ": green on these files already" for s in ends
                   if s.name not in good]
        return Result(AT_END, True, "; ".join([*already, *good.values()]))
    out = Result(AT_END, False, "; ".join([*bad.values(),
                                           *broke.values()]) + (
        ". " + ("it was" if len(bad) == 1 else "they were") + " not run before"
        " the code, so whether this change made that red is not known"
        if bad else ""), broke=not bad)
    out.needs = needs
    gate = Gate()
    gate.observe = END_OBSERVES
    return observing(gate, out)


# --- the red-first gate


def red_first(gate, cmd):
    """-> what the red-first gate says of the suites' test files: each one the
    run added or changed, and each its red proof is on, has to pass now. red
    is what the run saw before the code; a file outside the proof is said to
    be not shown red, and is no coverage."""
    from .gates.redfirst_gate import red_on

    start, order = gate.start, gate.order
    if start is None or not start.hashed:
        return gate.broke("could not tell which tests are new: "
                          + ((start.why if start is not None else "")
                             or "the run took no start snapshot"))
    proof = getattr(order, "proof", None) or {}
    proved = held(order)
    ruled = getattr(order, "rewritten", None) or {}
    if not proved and not ruled:
        return gate.broke("could not show red: no red-test gate saw a test"
                          " fail before the code, and " + NO_REPLAY)
    place = place_of(gate)
    there = [f for f in sorted({**proved, **ruled}) if _file(f, place)]
    gone = [f for f in sorted({**proved, **ruled}) if f not in there]
    if not there:
        return gate.fail(", ".join(gone) + ", shown red before the code, is"
                         " gone from the place, so nothing shows the change"
                         " is tested")
    record, files, would, bad, uncounted = [], {}, [], None, []
    todo = there + [n for n in written(cmd, start) if n not in there]
    lost = homeless(gate, cmd, todo)
    if lost is not None:
        return lost
    later = left_to_end(gate, cmd, todo)
    if later:
        would.append("not shown red: " + at_the_end(cmd, later))
    beside_of, look = kept_of(cmd, start), looking(gate, cmd, place, "with")
    # read before the start below, which may store a snapshot
    for f in [f for f in todo if of_file(cmd, f)[0].by_exit]:
        beside_of(f)
    for f in [f for f in todo if f not in later]:
        suite, ran = look(f)
        state, said = ran.outcome.state, named_in(f, ran.outcome)
        helper = "" if f in proved else holds_none(suite, f, ran.outcome,
                                                   start)
        if helper:
            would.append(helper)
            continue
        files[f] = (state, ran.outcome.said)
        test = {"test": f, "before": NOT_SHOWN, "kind": "",
                "after": "green" if state == suites.GREEN else said}
        if suite.folder or suite.by_exit or len(every_of(cmd)) > 1:
            test["run"] = typed(suite, f) + inside(suite)
        if suite.by_exit:
            test["by_exit"] = suite.name
        seen = (seen_in(proof).get("seen") or {}).get(f) or []
        edited = f in proved and sha_now(place, f) != proved[f]
        mended = f in proved and state == suites.GREEN
        lost, beside = "", ""
        if mended and suite.by_exit:
            beside = not_by_exit(suite, f, seen, beside_of(f), edited) or (
                "" if moved(start) else "no product file has moved since the"
                " run started, so nothing here shows what turned the command")
        elif mended:
            lost = not_mended(seen, ran.outcome, edited)
            beside = "" if lost else moved_beside(
                place, f, seen[3] if len(seen) > 3 else None, beside_of(f),
                edited, seen[:1] != [suites.LOAD])
        how_moved = order.lines_moved(f) if edited else ""
        other = OTHER_LINES.get(how_moved) \
            if edited and proof.get("how") == "gate" \
            and proof.get("source") == "written" else None
        if other and mended and not lost and not beside:
            uncounted.append(f + " (" + other + ")")
        elif beside:
            uncounted.append(f + " (" + beside + ")")
            would.append(f + " is not counted as red then green: " + beside)
        elif lost:
            uncounted.append(f + " (" + lost + ")")
            if edited or seen[:1] == [suites.EXIT]:
                would.append(f + " is not counted as red then green: " + lost)
            elif bad is None:
                bad = suite, ran, f + " holds what it held when it was shown" \
                    " red, and " + lost + ". nothing shows the change mends it" \
                    " until that test runs and passes"
        elif f in proved:
            how, why = seen[:2] if seen else (
                "", (proof.get("kinds") or {}).get(f, ""))
            if how == suites.LOAD:
                why = "did not load" + (": " + why if why else "")
            test.update(before="red", kind=why, red_on=red_on(
                "ImportError" if how == suites.LOAD else "assertion"
                if why.startswith("AssertionError") else why))
            if how_moved:
                would.append(f + (
                    more_said(seen, ran.outcome)
                    if how_moved == ADDED else " is not as it was"
                    " when it was shown red: the test that failed is still in"
                    " it by its name, so read that it still asks the same"))
        record.append(test)
        if state != suites.GREEN and bad is None:
            bad = suite, ran, f + " does not pass with the change: " + said
    red = [t["test"] for t in record if t["before"] == "red"]
    given = [t["test"] for t in record if t["kind"].startswith(GIVEN)]
    late = [t["test"] for t in record if t["test"] not in proved]
    if not red and not bad:
        would.append("no test of this run is shown red before the code and"
                     " green now, so nothing here shows that the change is what"
                     " makes one pass")
    named = [t["test"] for t in record if t["before"] == "red"
             and "by_exit" not in t]
    out = failed(gate, *bad[1:], bad[0]) if bad else gate.ok(
        "; ".join(([str(len(named)) + " test file"
                    + ("" if len(named) == 1 else "s")
                    + " red before the code and green now: " + ", ".join(named)]
                   if named else [])
                  + [w + " before the code, and ends in exit 0 now"
                     for w in red_with(record)]
                  or ["no test file is shown red before the code and green"
                      " now"])
        + ("; " + GIVEN + ", ".join(given) if given else "")
        + ("; not counted as red then green: " + "; ".join(uncounted)
           if uncounted else "")
        + ("; not shown red, so not counted as coverage (" + NO_REPLAY + "): "
           + ", ".join(late) if late else ""))
    out.tests, out.files = record, files
    out.would = [READ + w for w in would + elsewhere(cmd, start) + [
        f + ", shown red before the code, is gone from the place"
        for f in gone]]
    return out


def red_with(record):
    """-> the words on each command whose exit was the red of tests of
    `record`, a red-first gate's: which one of them failed is not known, so
    none is counted as a red test."""
    by = {}
    for t in record:
        if t["before"] == "red" and t.get("by_exit"):
            by.setdefault(t["by_exit"], []).append(t["test"])
    return ["the command of " + name + " was red with " + ", ".join(files)
            + " there" for name, files in by.items()]


def stands(order, f):
    """whether a resumed run keeps its red proof though the proved file `f`
    holds other bytes: the red was seen before the product code that is
    written now, a step may add tests to the file, and the red-first gate
    names it."""
    return bool(of(order.cmd)) and (order.start.place / f).is_file() \
        and bool(moved(order.start))


def one_said(cmd, file, place):
    """-> the (state, kind) `RedFirstGate.one` gives, read from the results
    file. a file that did not load is an `error`, and a run that shows
    neither red nor green is none of its words, so nothing reads it as
    one."""
    suite, why = of_file(cmd, file)
    return ("could not run: " + why, "") if why \
        else as_kind(one(suite, file, place).outcome)


def carried(cmd, file, start, seen):
    """-> `one_said` of a test file a run carries from a commit, with what
    was seen of its red put in `seen`."""
    place = start.place
    suite, why = of_file(cmd, file)
    if why:
        return why, ""
    if suite.by_exit:
        if not runs(suite, file):
            return "files: of " + suite.name + " do not name it, so the exit" \
                " of " + suite.name + " shows no red of it", ""
        said = (start.exits or {}).get(suite.name)
        if said is None:
            o = one(suite, file, place).outcome
            said = o.said if o.state == suites.RED else o.state
            if o.state == suites.BROKE:
                return as_kind(o)
        if said == suites.GREEN:
            return said, suite.name + " ends in exit 0 with it there"
        why = GIVEN + testlog.hidden(said).replace(suites.BY_EXIT, "", 1)
        seen[file] = [suites.EXIT, why, {}, test_side(cmd, suite, start)]
        return suites.RED, why
    o = one(suite, file, place).outcome
    why = no_load_proof(suite, file, o, place)[0] \
        if o.state == suites.LOAD else ""
    if why:
        return testlog.hidden(named_in(file, o) + ". " + why), ""
    if o.state in (suites.RED, suites.LOAD):
        seen[file] = list(seen_red(o)) + [
            may_read(place, file, kept_of(cmd, start)(file))] + (
                [apart(o)] if apart(o) else [])
    return as_kind(o)


def as_kind(o):
    """-> (state, kind) of an outcome, as a record keeps both."""
    why = testlog.hidden(o.why)
    if o.state in (suites.RED, suites.GREEN):
        return o.state, why
    if o.state == suites.LOAD:
        return "error", "did not load" + (": " + why if why else "")
    return testlog.hidden(("could not run: " if o.state == suites.BROKE
                           else "") + o.said), ""


def sha_now(place, f):
    try:
        return _sha((Path(place) / f).read_bytes())
    except OSError:
        return None
