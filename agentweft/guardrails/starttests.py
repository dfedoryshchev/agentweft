"""the tests the run started with, run again after a step writes product code.

a step told it may write product code can still make a test it was given
fail, and a test step before it can rewrite that test's assertion so the
suite in the place stays green. neither shows in the place's own test run.
so after a `writes: product` step the start commit's python test modules,
and the ones already loose when the run started, run against the product
files as they are now: a temporary checkout of the start commit
(`worktree.py`) gets the place's start state, then every product file as it
is now (the start snapshot says which files are product), and the tests
there are the ones the run found, whatever the place holds now. one pytest
run, no model.

a start test file whose every change a ruling covers (the test-edits check
held it: an `override:` answer, or a WRONG TEST line under one) is laid out
as the run left it, so a test that runs it, a python test over a folder of
js tests, is judged on the ruled file. a file with one change no ruling
covers stays as the run found it. a WRONG TEST claim on such a js file is
tied to the ruled edit by this replay: a python test the product now leaves
red turns green with the claimed files as left and stays red without that
file, and is red on the start state with that file alone as left
(`laid_on_start`), so the file as left needs the run's product
(`Run.turns`); the file's code as found also shares a word with the quoted
line (`Run.js_words`).

the start test modules the run changed also run as the run left them on the
start state, product as found (`tests_as_left_on_start`): a WRONG TEST claim
covers a changed test only when that run shows it red, so a rewrite that
asserts nothing the found product fails is not listed under a ruling. it
reads that the rewrite fails the found product, not that it pins anything:
a read of a name the run added fails it too.

a test green when the run started and red now is the run's doing. a test that
was red when the run started is not counted, so an inherited red is never
blamed on the run; which ones were green is read from the run's suite
baseline (`baseline.py`, cached by start commit), and only when something
came back red, unless the flow asked for it as the run starts. with
`baseline: off` the same tests run here on the start state, once per run.

the commits a step makes change nothing here: the start commit is the one
the snapshot kept, and the product is read from the files. product files
whose hashes are what they were at the start mean there is nothing to run.

every run of tests here (`run_tests`, which the suite baseline, the finish
check on a sibling test and the run of a reviewer's case use too) reads each
test's outcome from the junit file pytest is told to write, and from that
file alone (`testread.read`), keyed by the id pytest gave the test: an id may
hold a space, ` - `, brackets, `::` or letters the console cannot print.
pytest is told to print no colour, whatever the shell asks for, and to run
every test whatever `-x` or `--maxfail` the place's options say. a run that
pytest ends with an exit other than 0 or 1, that writes a results file it
cannot read, or that writes none, could not run; a place that turns its
junit plugin off is named as the cause.
"""
import json
import os
import posixpath
import re
import subprocess
import tempfile
import time
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath

from agentweft.guardrails import hostfault, testlog, testread, worktree
from agentweft.guardrails.gates.base import OBSERVED, Result, captured, \
    fresh_python
from agentweft.guardrails.gates.interpreter import taken
from agentweft.guardrails.snapshot import COPIED, TEST_MODULE, _git, _read, \
    TOOLING_NAMES, changed, is_litter

NAME = "start-tests"
LEANS = "leans-on: "
RED = testread.RED
PYTEST = ["python", "-m", "pytest"]
TIMEOUT = 300
CONFIGS = ("pytest.ini", ".pytest.ini", "pyproject.toml", "tox.ini",
           "setup.cfg")
JUNIT_OFF = "no:junitxml"
NO_PYTEST = "the project's tests are on a declared suite, so no pytest is" \
    " started"


class Replay(object):
    """what the replay found. `result` is the line for the record, None when
    there was nothing to run. `red` is [(test id, what it said)] for each
    test green at the start and red now. `after` is the outcomes of the
    start tests on the product as it is now, None when they were not run."""

    __slots__ = ("result", "red", "after")

    def __init__(self, result=None, red=(), after=None):
        self.result = result
        self.red = list(red)
        self.after = after


def modules(start):
    """-> the python test modules the run started with, as paths from the
    place."""
    return sorted(start.from_place(rel) for rel in start.tests
                  if TEST_MODULE.search(PurePosixPath(rel).name))


# options of a launcher whose value names a package, never what it starts
PACKAGE = ("--with", "--with-editable", "--extra", "--group", "--only-group",
           "--package")


def pytest_at(cmd):
    """-> where in `cmd` the word that starts pytest is, None for a command
    that names none: `pytest` or `py.test`, bare, by its path, after `-m` or
    behind a launcher (`uv run`, `poetry run`, `env`), or a script whose
    name ends in `pytest`."""
    words = [str(w) for w in cmd or ()]
    for i, word in enumerate(words):
        name = PureWindowsPath(word).name.removesuffix(".exe")
        if (name.endswith("pytest") or name == "py.test") \
                and not word.startswith("-") \
                and not (i and words[i - 1] in PACKAGE):
            return i
    return None


def base_of(cmd):
    """-> the flow's own way of starting pytest, up to `pytest`, from a test
    command, or `python -m pytest`; [] for the command of a declared suite
    (`suites.Command`): that project never said it has a pytest, so none is
    started for the python tests beside it."""
    if getattr(cmd, "suite", None) is not None:
        return []
    at = pytest_at(cmd)
    return list(PYTEST) if at is None else list(cmd)[:at + 1]


def split_path(there):
    """-> why the tests of the folder `there` cannot be run with it on their
    PYTHONPATH, "" when they can: its path holds the path separator, which
    splits it into two folders, neither of them the place."""
    if os.pathsep not in str(there):
        return ""
    return ("the place's path holds "
            + repr(os.pathsep) + ", which splits it on the tests' PYTHONPATH: "
            + str(there) + "; move the place to a path without it")


# what a python imports from with nothing of the runner's said: its own path,
# and the packages an editable install finds by a hook of its own
FINDS = """import json, os, sys
found = [p for p in sys.path if p]
for name, mod in list(sys.modules.items()):
    if name.startswith("__editable__"):
        found += [os.path.dirname(p) for p in getattr(mod, "MAPPING", {}).values()]
print(json.dumps(found))"""
FOUND = {}


def imported_from(python, root):
    """-> the folders inside the repo `root` that `python`, a gate's own
    first word, imports from by itself, as paths from `root`: a package
    installed from its folder there (an editable install), or a PYTHONPATH
    of the shell. [] for a first word that is no python, or one that does
    not say. asked once a leg."""
    if taken(python) is None and not taken(PureWindowsPath(
            str(python)).name.removesuffix(".exe")):
        return []
    key = (str(python), str(root), os.environ.get("PYTHONPATH"))
    if key not in FOUND:
        try:
            with fresh_python() as env:
                r = captured([python, "-c", FINDS], cwd=str(root), env=env,
                             timeout=60)
            said = json.loads(r.stdout.strip().splitlines()[-1])
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            said = []
        FOUND[key] = [rel for rel in (inside(p, root) for p in said) if rel]
    return FOUND[key]


def inside(path, root):
    """-> `path` as one from the folder `root`, "" when it is not in it or
    is an environment's own folder of installed packages there."""
    try:
        rel = os.path.relpath(os.path.realpath(path), os.path.realpath(root))
    except ValueError:
        return ""
    parts = PurePath(rel).parts
    return "" if parts[:1] == ("..",) or rel == "." or any(
        p in ("site-packages", "dist-packages") for p in parts) else rel


def python_path(there, python, first=None):
    """-> the PYTHONPATH of a test run in `there`: `first` when given, the
    place, its src/, and in a checkout of the start commit the folders there
    of what `python` imports from the repo itself (`imported_from`), which
    would hand the checkout the product as the run has changed it."""
    path = ([str(first)] if first else []) + [str(there),
                                              str(Path(there) / "src")]
    tree, root = COPIED.get(str(there), ("", ""))
    if tree:
        path += [os.path.join(tree, rel) for rel in imported_from(python,
                                                                  root)]
    if os.environ.get("PYTHONPATH"):
        path.append(os.environ["PYTHONPATH"])
    return os.pathsep.join(path)


def pytest_ran(base, extra, files, there, timeout):
    """-> (the finished pytest run of `files` in `there`, "") with the
    runner's options and `extra`, or (None, why it could not start). the
    runner's options come after the place's, so they win. a `there` whose
    path holds the path separator is refused (`split_path`)."""
    split = split_path(there)
    if split:
        return None, split
    try:
        # a place's --ff, --lf or --nf needs the cache plugin, so it is kept
        # and handed an empty folder; stepwise would stop at the first red
        with tempfile.TemporaryDirectory(prefix="agentweft-cache-",
                                         ignore_cleanup_errors=True) as cache, \
                fresh_python(dict(os.environ,
                                  PYTHONPATH=python_path(there, base[0]),
                                  COLUMNS="1000"), where=there) as env:
            argv = list(base) + [
                "-q", "--tb=short", "--color=no", "--maxfail=0", "-p",
                "no:stepwise", "-o", "cache_dir=" + cache,
                "--continue-on-collection-errors", "--rootdir",
                str(there)] + list(extra) + list(files)
            # pytest cuts a summary line to the terminal's width, and the
            # assertion at its end is what the stop has to show
            r = captured(argv, subprocess.run, cwd=str(there), env=env,
                         timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "the tests timed out after " + str(timeout) + "s"
    except OSError as e:
        return None, ("could not start " + " ".join(base) + ": "
                      + hostfault.named(e))
    return r, ""


# pytest's own word on why it did not start (`ERROR: <why>`, or its option
# parser's `<program>: error: <why>`), but for the parser's usage line
ERROR_SAID = re.compile(r"^(?:ERROR: (?!usage:)|.{1,200}?: error: )")


def exited(r, why=""):
    lines = (r.stdout + "\n" + r.stderr).strip().splitlines()
    # what a place's plugins print goes before the error or after it, and the
    # option parser ends on the folder it ran in
    tail = [line for line in lines if r.returncode == 4
            and ERROR_SAID.match(line)][-1:] or lines[-1:] or [""]
    return "pytest exited " + str(r.returncode) + why + ": " \
        + testlog.hidden(tail[0])[:200]


def junit_off(there):
    """-> the words naming a place's own options as what turned its junit
    plugin off, "" when none of them does."""
    said = [os.environ.get("PYTEST_ADDOPTS") or ""]
    for name in CONFIGS:
        try:
            said.append((Path(there) / name).read_text(encoding="utf-8",
                                                       errors="replace"))
        except OSError:
            pass
    if not any(JUNIT_OFF in s for s in said):
        return ""
    return ("; the place turns its junit plugin off (-p " + JUNIT_OFF
            + "): take that out of its pytest options to run here")


def left_unrun(files, found):
    """-> the ids and files of `files` pytest never got to: with an id of a
    file that does not load, it ends having run nothing. those of the files
    `found` says did not load are left out, so [] when none is."""
    broken = set(t for t, c in found.items() if (c.state, c.phase) == (
        testread.ERROR, testread.COLLECTION))
    rest = [f for f in files if posixpath.normpath(
        f.partition("::")[0].replace("\\", "/")) not in broken]
    return rest if len(rest) < len(files) else []


def run_tests(base, files, there, timeout, keep=None):
    """-> ({test id or file: (state, what it said)}, "") for one pytest run
    of `files` in `there`, read from the junit file it is told to write
    (`testread.read`), or (None, why it could not run): it could not start,
    it ended with an exit other than 0 or 1, or it wrote a results file that
    does not parse, one that holds no test, or none. a file that does not
    load keeps its error, and the ids of the others run without it.
    `keep(console, results file)` keeps the run with the run's record, when
    given."""
    if not base:
        return None, NO_PYTEST
    with tempfile.TemporaryDirectory(prefix="agentweft-results-") as tmp:
        path = Path(tmp) / "results.xml"
        r, why = pytest_ran(base, ["--junitxml=" + str(path)], files, there,
                            timeout)
        if r is None:
            return None, why
        if keep is not None:
            keep(r.stdout + "\n" + r.stderr, path)
        written = path.is_file()
        found = testread.read(path, files) if written else None
    # pytest exits 4 on a test id whose file does not load: that file's
    # error is an outcome, the run is not a usage error
    unloaded = any(c.state == testread.ERROR and c.phase == testread.COLLECTION
                   for c in (found or {}).values())
    if r.returncode not in (0, 1) and not unloaded:
        return None, exited(r)
    if found:
        out = dict((t, (c.state, c.said)) for t, c in found.items())
        rest = left_unrun(files, found) if r.returncode == 4 else []
        if rest:
            out.update(run_tests(base, rest, there, timeout, keep)[0] or {})
        return out, ""
    if written:
        return None, exited(r, " and its results file could not be read")
    return None, exited(r, " and left no results file") + junit_off(there)


def lay_out_now(start, tree, as_left=(), beside=()):
    """the place's start state in a checkout of the start commit, then every
    product file as it is now, and none of the product files gone since;
    then each start test file named in `as_left` (paths from the place) as
    it is now, and each file of `beside` (`moved_beside`), there or gone."""
    now = start.product_now()
    left = sorted(rel for rel in start.tests
                  if start.from_place(rel) in as_left) + list(beside)
    start.lay_out(tree, [], over=list(now) + list(start.product) + left)
    for rel in list(now) + left:
        data = _read(start.root / rel)
        target = Path(tree) / rel
        if data is None:
            if rel in beside:
                target.unlink(missing_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    for rel in start.product:
        if rel not in now and (Path(tree) / rel).is_file():
            (Path(tree) / rel).unlink()


def tests_in(start, files, base, timeout, now, as_left=(), keep=None,
             beside=()):
    """-> (outcomes, "") of `files` on the start state, with the product and
    the files in `as_left` and `beside` as they are now (`lay_out_now`) when
    `now`, or (None, why). `keep` is the run's `testlog.Kept`, None to keep
    nothing."""
    if not base:
        return None, NO_PYTEST
    try:
        with worktree.temporary(start.root, start.start) as tree:
            if now:
                lay_out_now(start, tree, as_left, beside)
            else:
                start.lay_out(tree, [])
            return run_tests(base, files, start.place_in(tree), timeout,
                             keep.to(NAME, "now" if now else "start")
                             if keep is not None else None)
    except ValueError as e:
        return None, "could not check out the start commit: " + str(e)


def tests_as_left_on_start(start, cmd=None, timeout=TIMEOUT):
    """-> ({id: (state, said)}, "") for one pytest run of the python test
    modules the run started with and changed, as the run left them, on the
    place's start state: a checkout of the start commit with the start
    state and every test file the run changed or added as it is now, and no
    product file of the run's. ({}, "") when no such module changed; (None,
    why) when it cannot run."""
    if start is None or not start.hashed or not start.start:
        return None, "the run has no start commit to run them on"
    changes = start.test_changes()
    files = sorted(start.from_place(rel) for rel, _ in changes
                   if rel in start.tests
                   and TEST_MODULE.search(PurePosixPath(rel).name))
    if not files:
        return {}, ""
    try:
        with worktree.temporary(start.root, start.start) as tree:
            start.lay_out(tree, changes)
            return run_tests(base_of(cmd), files, start.place_in(tree),
                             timeout)
    except ValueError as e:
        return None, "could not check out the start commit: " + str(e)


def laid_on_start(start, as_left, tests, cmd=None, timeout=TIMEOUT):
    """-> ({id: (state, said)}, "") for one pytest run of the python modules
    of `tests`, ids of start tests, on the place's start state with the start
    test files in `as_left` (paths from the place) as the run left them, and
    no product file of the run's; (None, why) when it cannot run."""
    if start is None or not start.hashed or not start.start:
        return None, "the run has no start commit to run them on"
    files = sorted({t.partition("::")[0] for t in tests})
    if not files:
        return {}, ""
    changes = [(rel, data) for rel, data in start.test_changes()
               if start.from_place(rel) in as_left]
    try:
        with worktree.temporary(start.root, start.start) as tree:
            start.lay_out(tree, changes)
            return run_tests(base_of(cmd), files, start.place_in(tree),
                             timeout)
    except ValueError as e:
        return None, "could not check out the start commit: " + str(e)


def gone_red(after, before):
    """-> [(id, what it said now)] for each test that passed in `before` and
    did not in `after`."""
    out = []
    for test in sorted(t for t, (s, _) in before.items()
                       if s == "PASSED" and "::" in t):
        state, said = after.get(test, (None, ""))
        if state in RED:
            out.append((test, said or state.lower()))
        elif state == testread.SKIPPED:
            out.append((test, skipped(said)))
        elif state is None:
            whole = after.get(test.split("::")[0], (None, ""))
            if whole[0] == "ERROR":
                out.append((test, "its file no longer collects: "
                            + (whole[1] or "an error")))
            elif whole[0] == testread.SKIPPED:
                out.append((test, skipped(whole[1])))
            else:
                out.append((test, "it did not run against the product as it"
                            " is now"))
    return out


def skipped(reason):
    return ("it is skipped against the product as it is now"
            + (": " + reason if reason else ""))


def replay(start, cmd=None, timeout=TIMEOUT, green=None, known=None,
           as_left=(), keep=None):
    """-> a Replay of the run's start tests against the product as it is now.
    `keep` is the run's `testlog.Kept`: each pytest run here is kept.
    `green` is a dict the run keeps the start state's outcomes in, so they
    are run once. `known` gives them instead of a run here: a function that
    returns (outcomes, "") or (None, why), the run's suite baseline.
    `as_left` names the start test files every change of which a ruling
    covers; they are laid out as they are now (`lay_out_now`)."""
    if start is None or not start.hashed or not base_of(cmd):
        return Replay()
    files = modules(start)
    if not files or not changed(start.product, start.product_now()):
        return Replay()
    if not start.start:
        why = start.why or "the run has no start commit"
        return Replay(Result(NAME, True, "not replayed - " + why,
                             issue="could not replay: " + why))
    base = base_of(cmd)
    after, why = tests_in(start, files, base, timeout, now=True,
                          as_left=as_left, keep=keep)
    if after is None and hostfault.line(why):
        after, again = tests_in(start, files, base, timeout, now=True,
                                as_left=as_left, keep=keep)
        if after is None and hostfault.line(again):
            return Replay(hostfault.held(Result(NAME, False, again + ", twice"),
                                         "run the start tests",
                                         hostfault.line(again)))
        why = again or why
    if after is None:
        return Replay(Result(NAME, False, why,
                             issue="could not run the start tests: " + why))
    primed = "passed" in (green or {})
    if not any(s in RED or s == testread.SKIPPED
               for s, _ in after.values()) and \
            all(after.get(t, (testread.SKIPPED,))[0] != testread.SKIPPED
                for t in (green or {}).get("passed", [])):
        return Replay(Result(NAME, True, ok_line(after)))
    if green is None:
        green = {}
    if "found" not in green and known is None and not any(
            s in RED for s, _ in after.values()):
        # with no baseline, telling a skip now from one at the start costs a
        # run of every start test, and a skip alone never stops the run
        return Replay(Result(NAME, True, ok_line(after) + "; skipped now, not"
                             " read against the start (the run reads no"
                             " baseline): " + ", ".join(sorted(
                                 t for t, (s, _) in after.items()
                                 if s == testread.SKIPPED))))
    if "found" not in green:
        before, why = known() if known else \
            tests_in(start, files, base, timeout, now=False, keep=keep)
        if before is None:
            return Replay(Result(NAME, False, "could not run the start tests"
                                 " on the start state: " + why, broke=True))
        green["found"] = before
        green["passed"] = [t for t, (s, _) in before.items()
                           if s == "PASSED"]
    red = gone_red(after, green["found"])
    fault = hostfault.same(said for _, said in red)
    if fault:
        again, why = tests_in(start, files, base, timeout, now=True,
                              as_left=as_left, keep=keep)
        if again is None and not hostfault.line(why):
            return Replay(Result(NAME, False, why, issue="could not run the"
                                 " start tests: " + why))
        red = gone_red(again, green["found"]) if again is not None else red
        after = again if again is not None else after
        held = hostfault.same(said for _, said in red) if again is not None \
            else hostfault.line(why)
        if held:
            return Replay(hostfault.held(Result(
                NAME, False, "could not run the start tests: every one red"
                " now failed on " + held + ", twice"), "run the start tests",
                held))
        if not red:
            return Replay(Result(NAME, True, ok_line(again) + " (run again:"
                                 " the first run failed on " + fault + ")"),
                          after=again)
    if not red:
        return Replay(Result(NAME, True, ok_line(after)), after=after)
    if not primed and not any(s in RED for s, _ in after.values()):
        said = said_of(red)
        out = Result(NAME, True, OBSERVED + said, skipped=True)
        out.would = [NAME + ": " + said]
        return Replay(out)
    return Replay(Result(NAME, False, said_of(red, after)),
                  [(t, testlog.hidden(said)) for t, said in red], after)


def moved_beside(start, as_left=()):
    """-> the test files, and the test runner's own files that are no product
    (a conftest.py, a pytest.ini), as paths from the top of the repo, that
    are not as the run started: what `lay_out_now` sets out as it was then."""
    since = (_git(start.place, "diff", "--no-relative", "--name-only", "-z",
                  start.start, "--", ".") or "").split("\0")
    own = {rel for rel in since + start._dirty() + list(start.loose)
           if rel.rpartition("/")[2] in TOOLING_NAMES
           and not start.as_loose(rel)}
    return sorted(rel for rel in own.union(changed(start.tests,
                                                   start.hashes()[0]))
                  if not is_litter(rel)
                  and start.from_place(rel) not in as_left)


def leaning(start, tests, cmd=None, timeout=TIMEOUT, as_left=(), keep=None,
            but=()):
    """-> ([a line for each that passes now for what changed on the test side
    alone], [a line for each not known]) for `tests`, ids or files of start
    tests red as the run started. they run on the product as it is now, each
    time in a checkout of its own: with the test side as it was, then, for one
    red there, with it as it is now, then, for one that passes there, every
    case of it, as it was once more, since a test that fails now and then
    gives a red and a green by itself. where a start does not come to an
    outcome, a checkout cannot tell. `timeout` is for all the starts
    together. a test in `but`, or whose file is, is left out."""
    moved = moved_beside(start, as_left)
    if not moved:
        return [], []
    until = time.monotonic() + timeout

    def ran(beside=()):
        left = until - time.monotonic()
        if left <= 0:
            return None, "its starts took the " + str(timeout) + "s they" \
                " have together"
        return tests_in(start, tests, base_of(cmd), max(1, round(left)), True,
                        as_left, keep, beside)

    names = sorted(set(map(testread._norm, tests)))
    was, why = ran()
    if was is None:
        return [], [not_known(t, why) for t in names]
    red = {}
    for test in sorted({i for t in names for i in (
            "::" not in t and {i.split("[")[0] for i, _ in testread.cases(
                was, t)} or [t])}):
        said = reds(was, test)
        if said and test not in but and test.partition("::")[0] not in but:
            red[test] = testlog.hidden(said[0])
    if not red:
        return [], []
    now, why = ran(moved)
    green = {t for t in red if now and {s for _, (s, _) in testread.cases(
        now, t)} == {"PASSED"}}
    again, late = ran() if green else ({}, "")
    files = [start.from_place(rel) for rel in moved]
    by = files[0] if len(files) == 1 else "what changed on the test side (" \
        + ", ".join(files[:5] + ["..."] * bool(files[5:])) + ")"
    _, specs, product = start.hashes()
    outside = changed(start.product, product) + changed(start.specs, specs)
    found, unknown = [], []
    for test, said in red.items():
        if test not in green:
            unknown.append(not_known(test, why or "a checkout does not show it"
                                     " red with the test files as they were"
                                     " and green with them as they are now"))
        elif not reds(again or {}, test):
            unknown.append(not_known(test, late or "it fails now and then with"
                                     " the test files as they were"))
        elif outside:
            found.append(test + " passes only because of " + by + ". with the"
                         " test files as they were when it failed, the final"
                         " code still fails it: " + said)
        else:
            found.append(test + " passes because of " + by + " alone: no"
                         " other file outside the test folders changed")
    return found, unknown


def reds(ran, test):
    """-> what each red case of `test`, an id or a file, said in the outcomes
    `ran`, its file's own error first."""
    return [said or s.lower() for s, said in [
        ran.get(test.partition("::")[0], ("", ""))] + [
            c for _, c in testread.cases(ran, test)] if s in RED]


def not_known(test, why):
    return "not known whether the code alone turns " + test + " green: " + why


def ok_line(after):
    passed = sum(1 for s, _ in after.values() if s == "PASSED")
    red = sum(1 for s, _ in after.values() if s in RED)
    line = (str(passed) + " test" + ("" if passed == 1 else "s")
            + " the run started with pass against the product as it is now")
    if red:
        line = line + "; " + str(red) + " red, as they were at the start"
    return line


def said_of(red, after=None):
    return "; ".join(t + " was green when the run started and is red now: "
                     + said for t, said in red)
