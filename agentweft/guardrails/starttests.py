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
test's outcome from the junit file pytest is told to write, through the
reader the red-first gate uses (`redfirst_gate.junit_cases`), keyed by the
id pytest gave the test: an id may hold a space, ` - `, brackets or letters
the console cannot print. a test the place marks to fail that fails is
XFAIL, read from the type junit gives its skip; one that passes is XPASS as
its summary line says (junit writes it as a pass), else a plain pass. what a
red test said is its line of pytest's summary, else the file's message.
pytest is told to print no colour, whatever the shell asks for. a run that
pytest ends with an exit other
than 0 or 1, that writes a results file it cannot read, or that writes none
and prints no summary, could not run. a pytest that writes no results file
and prints its summary (its junit plugin turned off in the place) is read
from its summary lines, as before, and the line says so.
"""
import os
import posixpath
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath

from agentweft.guardrails import hostfault, worktree
from agentweft.guardrails.gates.base import Result, fresh_python
from agentweft.guardrails.gates.redfirst_gate import E_LINE, junit_cases
from agentweft.guardrails.snapshot import TEST_MODULE, _read, changed

NAME = "start-tests"
SUMMARY = re.compile(r"^=+ short test summary info =+$")
LINE = re.compile(r"^(PASSED|FAILED|ERROR|XFAIL|XPASS) (\S+)(?: - (.*))?$")
RED = ("FAILED", "ERROR")
PYTEST = ["python", "-m", "pytest"]
TIMEOUT = 300
# the junit outcomes a test has; a skipped one did not run against the
# product and is left out, as the summary reading left it. junit writes a
# test the place marks to fail as skipped of its own type when it fails
# (`marked_cases`), and as a plain pass when it passes, so that one is told
# only by its summary line (`marked_in`), which a non-ascii id can defeat
STATES = {"passed": "PASSED", "failure": "FAILED", "error": "ERROR"}
MARKED = {"skipped": "XFAIL", "passed": "XPASS"}
READ_FROM = "results: junit, marked to fail by its type"
SUMMARY_READ = ("read from pytest's summary lines: the place's pytest takes no"
                " results file")


class Outcomes(dict):
    """{test id or file: (PASSED | FAILED | ERROR, what it said)}; `summary`
    is true when they were read from pytest's summary lines, not its results
    file."""

    summary = False

    def __init__(self, found=(), summary=False):
        dict.__init__(self, found)
        self.summary = summary


class Replay(object):
    """what the replay found. `result` is the line for the record, None when
    there was nothing to run. `red` is [(test id, what it said)] for each
    test green at the start and red now."""

    __slots__ = ("result", "red")

    def __init__(self, result=None, red=()):
        self.result = result
        self.red = list(red)


def modules(start):
    """-> the python test modules the run started with, as paths from the
    place."""
    return sorted(start.from_place(rel) for rel in start.tests
                  if TEST_MODULE.search(PurePosixPath(rel).name))


def base_of(cmd):
    """-> the flow's own way of starting pytest, up to `pytest`, from a test
    command, or `python -m pytest`."""
    cmd = list(cmd or [])
    for i, arg in enumerate(cmd):
        if arg == "pytest" or arg.endswith("pytest") or \
                arg.endswith("pytest.exe"):
            return cmd[:i + 1]
    return list(PYTEST)


def outcomes(text):
    """-> {test id or file: (PASSED | FAILED | ERROR | XFAIL | XPASS, what it
    said)} read from pytest's `-rA` short summary: the reading for a pytest
    that writes no results file. an id holding a space is not read, and one
    holding ` - ` is read short."""
    out = {}
    seen = False
    for line in (text or "").splitlines():
        if SUMMARY.match(line.strip()):
            seen = True
            continue
        if not seen:
            continue
        m = LINE.match(line.strip())
        if m:
            out[m.group(2)] = (m.group(1), (m.group(3) or "").strip())
    return out


def said_in(text, state, test):
    """-> what the `-rA` summary line of `test`, red as `state`, says after
    the id, "" when no line names it or it says nothing."""
    head = state + " " + test
    seen = False
    for line in (text or "").splitlines():
        line = line.strip()
        if SUMMARY.match(line):
            seen = True
        elif seen and line.startswith(head + " - "):
            return line[len(head) + 3:].strip()
    return ""


def marked_in(text, state, test):
    """whether the `-rA` summary in `text` names `test` as `state` (XFAIL or
    XPASS), a test the place marks to fail."""
    head = state + " " + test
    seen = False
    for line in (text or "").splitlines():
        line = line.strip()
        if SUMMARY.match(line):
            seen = True
        elif seen and (line == head or line.startswith(head + " - ")):
            return True
    return False


def dotted(rel):
    """-> the module a test file at `rel`, a path from the place, is named
    by in junit, as pytest names it."""
    rel = posixpath.normpath(rel.replace("\\", "/"))
    return re.sub(r"\.py$", "", rel.replace("/", "."))


def marked_cases(path):
    """-> {(classname, name)} of each case the junit file at `path` writes
    as a test the place marks to fail that failed (skipped, of type
    `pytest.xfail`); empty when it does not parse."""
    try:
        root = ET.parse(str(path)).getroot()
    except (OSError, ET.ParseError):
        return set()
    return set((case.get("classname") or "", case.get("name") or "")
               for case in root.iter("testcase")
               for child in case if child.tag == "skipped"
               and child.get("type") == "pytest.xfail")


def read_results(cases, files, printed="", xfailed=()):
    """-> {test id or file: (state, what it said)} from `cases`
    (`junit_cases`) of a run of `files`, ids or files from the place: a case
    is placed on the file whose module its classname names (the longest
    when one is inside another), its classes after it; a collection error
    on its file. a test the place marks to fail is XFAIL when its case is in
    `xfailed` (`marked_cases`) or its summary line in `printed` says so, and
    XPASS when its summary line says so; another skipped test is left out. a
    red test said its summary line in `printed`, else the first `E` line of
    the file's text. two cases of one id (a failure, then
    an error in teardown) read as the red one. a case on no file named is
    kept by its junit names, which no id reads as."""
    mods = {}
    for f in files:
        rel = posixpath.normpath(f.partition("::")[0].replace("\\", "/"))
        if rel.endswith(".py"):
            mods[dotted(rel)] = rel
    by_length = sorted(mods, key=len, reverse=True)
    out = {}
    for classname, name, outcome, text in cases:
        if outcome not in STATES and outcome not in MARKED:
            continue
        if not classname:
            test = mods.get(name, name)
        else:
            mod = next((m for m in by_length if classname == m
                        or classname.startswith(m + ".")), None)
            if mod is None:
                test = classname + "::" + name
            else:
                test = "::".join([mods[mod]] + [
                    c for c in classname[len(mod) + 1:].split(".") if c]
                    + [name])
        state = STATES.get(outcome)
        if outcome == "skipped" and (classname, name) in xfailed or \
                outcome in MARKED and marked_in(printed, MARKED[outcome],
                                                test):
            state = MARKED[outcome]
        if state is None or test in out and out[test][0] in RED:
            continue
        said = ""
        if state in RED:
            said = said_in(printed, state, test)
            if not said:
                first = E_LINE.findall(text or "")[:1]
                said = first[0].strip() if first else ""
        out[test] = (state, said)
    return out


def pytest_ran(base, extra, files, there, timeout):
    """-> (the finished pytest run of `files` in `there`, "") with the
    runner's options and `extra`, or (None, why it could not start)."""
    argv = list(base) + ["-q", "-rA", "--tb=short", "--color=no",
                         "-p", "no:cacheprovider",
                         "--continue-on-collection-errors", "--rootdir",
                         str(there)] + list(extra) + list(files)
    path = [str(there), str(Path(there) / "src")]
    if os.environ.get("PYTHONPATH"):
        path.append(os.environ["PYTHONPATH"])
    try:
        # pytest cuts a summary line to the terminal's width, and the
        # assertion at its end is what the stop has to show
        with fresh_python(dict(os.environ, PYTHONPATH=os.pathsep.join(path),
                               COLUMNS="1000")) as env:
            r = subprocess.run(argv, capture_output=True, text=True,
                               encoding="utf-8", errors="replace",
                               cwd=str(there), env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, "the tests timed out after " + str(timeout) + "s"
    except OSError as e:
        return None, ("could not start " + " ".join(base) + ": "
                      + hostfault.named(e))
    return r, ""


def exited(r, why=""):
    tail = (r.stdout + r.stderr).strip().splitlines()[-1:] or [""]
    return "pytest exited " + str(r.returncode) + why + ": " + tail[0][:200]


def run_tests(base, files, there, timeout):
    """-> (Outcomes of each test id, "") for one pytest run of `files` in
    `there`, read from the junit file it is told to write (`read_results`),
    or (None, why it could not run): it could not start, it ended with an
    exit other than 0 or 1, it wrote a results file that does not parse or
    holds no test, or it wrote none and printed no summary. a run that wrote
    no file and printed its summary is a pytest that takes no results file
    (its junit plugin turned off in the place): read from its summary lines
    (`outcomes`), said on its Outcomes."""
    with tempfile.TemporaryDirectory(prefix="agentweft-results-") as tmp:
        path = Path(tmp) / "results.xml"
        r, why = pytest_ran(base, ["--junitxml=" + str(path)], files, there,
                            timeout)
        if r is None:
            return None, why
        written = path.is_file()
        cases = junit_cases(path) if written else None
        xfailed = marked_cases(path) if written else set()
    # pytest exits 4 on a test id whose file does not load: that file's
    # error is an outcome, the run is not a usage error
    unloaded = any(not c[0] and c[2] == "error" for c in cases or ())
    if r.returncode not in (0, 1) and not unloaded:
        return None, exited(r)
    if cases:
        return Outcomes(read_results(cases, files, r.stdout, xfailed)), ""
    if written:
        return None, exited(r, " and its results file could not be read")
    found = outcomes(r.stdout)
    if not found:
        return None, exited(r, " and left no results file")
    return Outcomes(found, summary=True), ""


def lay_out_now(start, tree, as_left=()):
    """the place's start state in a checkout of the start commit, then every
    product file as it is now, and none of the product files gone since;
    then each start test file named in `as_left` (paths from the place) as
    it is now."""
    start.lay_out(tree, [])
    now = start.product_now()
    left = sorted(rel for rel in start.tests
                  if start.from_place(rel) in as_left)
    for rel in list(now) + left:
        data = _read(start.root / rel)
        if data is None:
            continue
        target = Path(tree) / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    for rel in start.product:
        if rel not in now and (Path(tree) / rel).is_file():
            (Path(tree) / rel).unlink()


def tests_in(start, files, base, timeout, now, as_left=()):
    """-> (outcomes, "") of `files` on the start state, with the product and
    the start test files in `as_left` as they are now when `now`, or (None,
    why)."""
    try:
        with worktree.temporary(start.root, start.start) as tree:
            if now:
                lay_out_now(start, tree, as_left)
            else:
                start.lay_out(tree, [])
            return run_tests(base, files, start.place_in(tree), timeout)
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
        elif state is None:
            whole = after.get(test.split("::")[0], (None, ""))
            if whole[0] == "ERROR":
                out.append((test, "its file no longer collects: "
                            + (whole[1] or "an error")))
            else:
                out.append((test, "it did not run against the product as it"
                            " is now"))
    return out


def replay(start, cmd=None, timeout=TIMEOUT, green=None, known=None,
           as_left=()):
    """-> a Replay of the run's start tests against the product as it is now.
    `green` is a dict the run keeps the start state's outcomes in, so they
    are run once. `known` gives them instead of a run here: a function that
    returns (outcomes, "") or (None, why), the run's suite baseline.
    `as_left` names the start test files every change of which a ruling
    covers; they are laid out as they are now (`lay_out_now`)."""
    if start is None or not start.hashed:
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
                          as_left=as_left)
    if after is None and hostfault.line(why):
        after, again = tests_in(start, files, base, timeout, now=True,
                                as_left=as_left)
        if after is None and hostfault.line(again):
            return Replay(hostfault.held(Result(NAME, False, again + ", twice"),
                                         "run the start tests",
                                         hostfault.line(again)))
        why = again or why
    if after is None:
        return Replay(Result(NAME, False, why,
                             issue="could not run the start tests: " + why))
    if not any(s in RED for s, _ in after.values()) and \
            all(t in after for t in (green or {}).get("passed", [])):
        return Replay(Result(NAME, True, ok_line(after)))
    if green is None:
        green = {}
    if "found" not in green:
        before, why = known() if known else \
            tests_in(start, files, base, timeout, now=False)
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
                              as_left=as_left)
        if again is None and not hostfault.line(why):
            return Replay(Result(NAME, False, why, issue="could not run the"
                                 " start tests: " + why))
        red = gone_red(again, green["found"]) if again is not None else red
        held = hostfault.same(said for _, said in red) if again is not None \
            else hostfault.line(why)
        if held:
            return Replay(hostfault.held(Result(
                NAME, False, "could not run the start tests: every one red"
                " now failed on " + held + ", twice"), "run the start tests",
                held))
        if not red:
            return Replay(Result(NAME, True, ok_line(again) + " (run again:"
                                 " the first run failed on " + fault + ")"))
    if not red:
        return Replay(Result(NAME, True, ok_line(after)))
    return Replay(Result(NAME, False, said_of(red, after)), red)


def ok_line(after):
    passed = sum(1 for s, _ in after.values() if s == "PASSED")
    red = sum(1 for s, _ in after.values() if s in RED)
    line = (str(passed) + " test" + ("" if passed == 1 else "s")
            + " the run started with pass against the product as it is now")
    if red:
        line = line + "; " + str(red) + " red, as they were at the start"
    if getattr(after, "summary", False):
        line = line + "; " + SUMMARY_READ
    return line


def said_of(red, after=None):
    line = "; ".join(t + " was green when the run started and is red now: "
                     + said for t, said in red)
    if getattr(after, "summary", False):
        line = line + "; " + SUMMARY_READ
    return line
