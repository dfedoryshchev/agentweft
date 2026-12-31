import ast
import os
import re
import subprocess
import tempfile
from pathlib import Path, PurePosixPath

from agentweft.guardrails import (hostfault, suitegates, testlog, testread,
                                  worktree)
from agentweft.guardrails.shellwrite import other_share
from agentweft.guardrails.snapshot import _sha, is_test, is_tooling

from .base import Gate, captured, fresh_python, register
from .command_gate import tail
from .redtest_gate import TEST, named_test

SUMMARY = re.compile(r"^(?:FAILED|ERROR) \S+ - (.+)$", re.M)
E_LINE = re.compile(r"^E\s+(.+)$", re.M)
ERROR_NAME = re.compile(r"^([A-Za-z_][\w.]*(?:Error|Exception))\b")
# the errors of a test that never got as far as the code it tests, when the
# test raised them. any other exception, or one of these raised by a file
# that is not a test, is the unfixed code failing
MISSES = ("ImportError", "ModuleNotFoundError", "NameError")
COULD_NOT_RUN = MISSES + ("SyntaxError",)
# a traceback frame as pytest prints it (`path:line: ...`, its default and
# short styles) or as python does (`File "path", line N`)
FRAME = re.compile(r"^(?!E\s|>)\s*(?:((?:[A-Za-z]:)?[^:\n\"]*?\.py|<[^>\n]+>)"
                   r":(\d+):(?: |$)|File \"([^\"\n]+)\", line (\d+))", re.M)
FAILURE_HEADER = re.compile(r"^_{3,} .+ _{3,}$", re.M)
INSTALLED = ("site-packages", "dist-packages")
IMPORT_NAME = re.compile(r"cannot import name '([\w.]+)'(?: from '([\w.]+)')?")
NO_MODULE = re.compile(r"No module named '([\w.]+)'")
NOT_DEFINED = re.compile(r"name '(\w+)' is not defined")
NO_ATTRIBUTE = re.compile(r"(?:module '([\w.]+)'|'(\w+)' object|type object "
                          r"'(\w+)') has no attribute '(\w+)'")
MISSING_NAME = "missing name"
PIN_OK = re.compile(r"^PIN OK:(.*)$")
# the steps that decide what is built, not the ones that write it: a step
# cannot excuse the pins it wrote itself
PIN_ROLES = ("planner", "architect", "ba")
RESULTS = "{results}"
FORMATS = ("junit",)
SKIPPED = "skipped, not run"
NOT_NAMED = "not in the results file, not run"
FIXTURE_ADDED = "fixture not found"
FIXTURE_HOME = ("a fixture the run adds goes in a test file or a conftest.py"
                " under the tests")
COULD_NOT = " (would read: could not run)"


def kind_of(output):
    """-> "assertion", an exception's name, or "" when the output names
    neither. read from pytest's short summary, else its first `E` line."""
    for said in (SUMMARY.findall(output or "")[:1]
                 or E_LINE.findall(output or "")[:1]):
        m = ERROR_NAME.match(said.strip())
        if not m:
            return "assertion"
        name = m.group(1).rsplit(".", 1)[-1]
        return "assertion" if name == "AssertionError" else name
    return ""


def red_on(kind, added=False):
    """-> what a test red without the fix failed on: "assertion", "missing
    name" when the code it calls is not there yet (an import, a name, or an
    attribute the fix adds, `added` from `attribute_added`), or "error" for
    an exception the code raised."""
    if kind == "assertion":
        return "assertion"
    if kind in MISSES or kind == FIXTURE_ADDED or (kind == "AttributeError"
                                                    and added):
        return MISSING_NAME
    return "error" if kind else ""


def said_of(test):
    """one test's record as a line: what it did without the fix and with it."""
    before = test["before"]
    if before == "red" and test.get("red_on") == MISSING_NAME:
        before = ("red without the fix on a missing name ("
                  + test.get("kind") + ")")
    elif before == "red":
        before = "red without the fix (" + (test.get("kind") or "kind not"
                                           " read") + ")"
    elif before == "green":
        before = "green without the fix"
    elif before == "error":
        before = "errors without the fix (" + (test.get("kind") or "") + ")"
    else:
        before = before + " without the fix"
    line = test["test"] + ": " + before + ", " + test["after"] + " with it"
    if test.get("counts") == "coverage":
        line = line + "; added after green, coverage"
    elif test.get("counts") == "pin":
        line = line + ("; added after green, pins current behaviour, not"
                       " counted as coverage")
        if test.get("pin_ok"):
            line = line + " (allowed by " + test["pin_ok"] + ")"
    return testlog.hidden(line)


def pin_ok(said_by):
    """-> "<role>: <reason>" from the last PIN OK: line a step of a
    PIN_ROLES role wrote, "" when none did."""
    found = ""
    for role, text in said_by:
        if role not in PIN_ROLES:
            continue
        for line in (text or "").splitlines():
            m = PIN_OK.match(line.strip())
            if m and m.group(1).strip():
                found = role + ": " + m.group(1).strip()
    return found


def labelled(record, first, said_by):
    """mark in `record` each test that is not one of `first`, the ids there
    were when the red was first shown: red without the fix it is coverage,
    green there a pin. the red-first and the red-test gate both read a test
    added after the red by it."""
    allowed = pin_ok(said_by)
    for t in record:
        if t["test"] in first:
            continue
        t["added"] = "after green"
        t["counts"] = "coverage" if t["before"] == "red" else "pin"
        if t["before"] == "green" and allowed:
            t["pin_ok"] = allowed
    return record


def added_after(record):
    """-> the gate's words on the tests added after green, "" for none."""
    late = [t for t in record if t.get("added")]
    if not late:
        return ""
    pins = [t for t in late if t.get("counts") == "pin"]
    out = ("; added after green: " + str(len(late) - len(pins))
           + " coverage, " + str(len(pins)) + " pin" + ("" if len(pins) == 1
                                                        else "s"))
    for t in pins:
        out = out + "; " + t["test"] + " pins current behaviour, not counted" \
            " as coverage"
        if t.get("pin_ok"):
            out = out + " (allowed by " + t["pin_ok"] + ")"
    return out


def missing_of(output):
    """-> (module, name) the first import or name error in `output` says is
    missing: name "" for a missing module, module "" when the error names
    none. None when no error names what it misses."""
    found = [(m.start(), rx, m) for rx in (IMPORT_NAME, NO_MODULE, NOT_DEFINED)
             for m in [rx.search(output or "")] if m]
    if not found:
        return None
    _, rx, m = min(found, key=lambda f: f[0])
    if rx is IMPORT_NAME:
        return m.group(2) or "", m.group(1)
    if rx is NO_MODULE:
        return m.group(1), ""
    return "", m.group(1)


def module_file(root, module):
    """-> the file (or namespace folder) `module` imports from under `root`
    or its src/, the way the replay's PYTHONPATH finds it; None when absent."""
    for base in (Path(root), Path(root) / "src"):
        p = base.joinpath(*module.split("."))
        for f in (p.parent / (p.name + ".py"), p / "__init__.py"):
            if f.is_file():
                return f
        if p.is_dir():
            return p
    return None


def bound(body):
    """-> the names a module's top-level statements bind, into its if and
    try blocks."""
    for st in body:
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef,
                           ast.ClassDef)):
            yield st.name
        elif isinstance(st, (ast.Assign, ast.AnnAssign)):
            for t in getattr(st, "targets", [getattr(st, "target", None)]):
                for n in ast.walk(t):
                    if isinstance(n, ast.Name):
                        yield n.id
        elif isinstance(st, (ast.Import, ast.ImportFrom)):
            for a in st.names:
                yield a.asname or a.name.split(".")[0]
        elif isinstance(st, (ast.If, ast.Try)):
            yield from bound(st.body + st.orelse + getattr(st, "finalbody", [])
                             + [x for h in getattr(st, "handlers", [])
                                for x in h.body])


def defines(path, name):
    """-> whether the python file at `path` binds `name` at module level,
    None when it does not parse."""
    if path is None or not Path(path).is_file():
        return False
    try:
        tree = ast.parse(Path(path).read_text(encoding="utf-8",
                                              errors="replace"))
    except (SyntaxError, ValueError):
        return None
    return name in bound(tree.body)


def py_files(root):
    """-> the .py files git sees under `root`, tracked or not ignored: what
    the replay's checkout lays out."""
    from agentweft.guardrails import owngit

    try:
        out = subprocess.run(owngit.argv("-C", str(root), "ls-files", "-co",
                                         "--exclude-standard", "-z", "--",
                                         "*.py"),
                             capture_output=True, text=True, encoding="utf-8",
                             check=True, env=owngit.env()).stdout
    except (OSError, subprocess.CalledProcessError):
        return []
    return [Path(root) / f for f in out.split("\0") if f]


def exists(root, module, name):
    """-> whether `module`, or `name` in it (anywhere when module is ""), is
    under `root`. None when a file that could say does not parse."""
    if not name:
        return module_file(root, module) is not None
    if module:
        if module_file(root, module + "." + name) is not None:
            return True
        return defines(module_file(root, module), name)
    said = [defines(f, name) for f in py_files(root)]
    return True if True in said else (None if None in said else False)


def fix_adds(output, start, now):
    """-> whether the import or name error in `output` misses a name that
    is not in the start tree `start` and is in the place `now`: a test of
    what the fix adds, red without it. False when the name cannot be read,
    and a file that does not parse at the start counts as having it."""
    missing = missing_of(output)
    return missing is not None and brought(start, now, *missing)


def brought(start, now, module, name):
    """-> whether `module`, or `name` in it, is not in the start tree `start`
    and is in the place `now`: under the top or its src/ or, for a module
    found in neither, in the folder of the place that holds one so called
    (`backend/`, a package of a monorepo)."""
    if exists(start, module, name) is not False:
        return False
    if exists(now, module, name):
        return True
    if not module or module_file(now, module) is not None:
        return False
    return any(exists(Path(start) / at, module, name) is False
               and exists(Path(now) / at, module, name) is True
               for at in homes(now, module))


def homes(root, module):
    """-> the folders under `root` that `module` could be imported from."""
    tail = module.split(".")
    out = set()
    for f in py_files(root):
        parts = f.relative_to(root).with_suffix("").parts
        parts = parts[:-1] if parts[-1] == "__init__" else parts
        if list(parts[-len(tail):]) == tail:
            out.add(PurePosixPath(*parts[:-len(tail)]))
    return sorted(out)


def named_anywhere(root, name):
    """-> whether any python file under `root` defines `name`: a function,
    a class or a method, or binds it, a plain name or an attribute. None
    when a file that could say does not parse."""
    files = py_files(root) or sorted(Path(root).rglob("*.py"))
    said = False
    for f in files:
        try:
            tree = ast.parse(Path(f).read_text(encoding="utf-8",
                                               errors="replace"))
        except (SyntaxError, ValueError, OSError):
            said = None
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                 ast.ClassDef)) and node.name == name:
                return True
            if isinstance(node, ast.Name) and node.id == name \
                    and isinstance(node.ctx, ast.Store):
                return True
            if isinstance(node, ast.Attribute) and node.attr == name \
                    and isinstance(node.ctx, ast.Store):
                return True
    return said


def attribute_added(output, start, now):
    """whether the AttributeError in `output` misses an attribute that is
    not in the start tree `start` and is in the place `now`. never one on
    None: that is the code returning nothing, whatever the fix adds."""
    m = NO_ATTRIBUTE.search(output or "")
    if not m or m.group(2) == "NoneType":
        return False
    module, name = m.group(1), m.group(4)
    if module:
        return brought(start, now, module, name)
    return named_anywhere(start, name) is False \
        and named_anywhere(now, name) is True


def fixtures_in(path):
    """-> the names the python file at `path` defines fixtures by: each
    function under a `fixture` decorator, or the `name=` that decorator
    gives it. empty when it does not parse."""
    try:
        tree = ast.parse(Path(path).read_text(encoding="utf-8",
                                              errors="replace"))
    except (SyntaxError, ValueError, OSError):
        return set()
    out = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for d in node.decorator_list:
            call = d if isinstance(d, ast.Call) else None
            f = call.func if call else d
            if (getattr(f, "attr", None) or getattr(f, "id", None)) \
                    != "fixture":
                continue
            given = [k.value.value for k in (call.keywords if call else [])
                     if k.arg == "name" and isinstance(k.value, ast.Constant)]
            out.add(given[0] if given else node.name)
    return out


def fixture_added(name, there, start):
    """whether a fixture `name` is defined in a product file of the run now
    and in no python file of the start tree `there`: a test of a fixture
    the change adds, which cannot be found without it."""
    if not any(name in fixtures_in(start.root / rel)
               for rel in start.product_now() if rel.endswith(".py")):
        return False
    return not any(name in fixtures_in(f) for f in py_files(there))


def frames(output):
    """-> the file of each traceback frame of the first failure in `output`
    that shows any, outermost first."""
    return [f for f, _ in frames_at(output)]


def frames_at(output):
    """-> (the file, its line) of each traceback frame of the first failure
    in `output` that shows any, outermost first."""
    for section in FAILURE_HEADER.split(output or ""):
        found = [(m.group(1) or m.group(3), int(m.group(2) or m.group(4)))
                 for m in FRAME.finditer(section)]
        if found:
            return found
    return []


def top_of(where):
    """-> the top of the git work tree `where` is in, `where` when none."""
    where = Path(where).resolve()
    for p in [where] + list(where.parents):
        if (p / ".git").exists():
            return p
    return where


def raised_in(output, where):
    """-> the file, as a path from the top of the repo `where` is in, of the
    innermost frame of `output`'s traceback that is in that repo and not in
    an installed package; None when no frame is. a relative path is read
    from `where`, the folder the test command ran in."""
    found = raised_at(output, where)
    return found[0] if found else None


def raised_at(output, where):
    """-> (the file, as `raised_in` gives it, the line) of that frame, or
    None when no frame is in the repo. a frame is resolved as the top is, so
    a place reached through a link keeps its own frames."""
    top = top_of(where)
    for f, n in reversed(frames_at(output)):
        if f.startswith("<") or other_share(f, where):
            continue
        try:
            rel = os.path.relpath(os.path.realpath(
                os.path.join(str(where), f)), str(top))
        except ValueError:
            continue
        parts = rel.replace("\\", "/").split("/")
        if parts[0] == ".." or any(p in INSTALLED for p in parts):
            continue
        return "/".join(parts), n
    return None


def product_raised(output, where):
    """-> whether the innermost frame of `output` in the repo is in a file
    that is neither a test nor the test runner's own: the code under test
    raised the error, so it failed."""
    rel = raised_in(output, where)
    return rel is not None and not (is_test(rel) or is_tooling(rel))


def output_of(case):
    """-> the text a failure or error in the results file gives the readers
    of a console: its message as the first `E` line, then its traceback."""
    return "E   " + case.said + "\n" + case.text


@register
class RedFirstGate(Gate):
    """each new test fails without the fix and passes with it, shown by
    running it rather than by a step saying so.

    the run took a snapshot of the place as it started. after the step that
    made the fix, the tests that are new or changed since then are found by
    content (no commit is needed, and commits made by the steps change
    nothing). a temporary checkout of the start commit gets the place's start
    state and only the test files' changes, and each new test runs there
    alone: without the fix it has to fail. an assertion is red, and so is
    any exception the unfixed code raises (a KeyError is the bug a crash fix
    removes). an ImportError, ModuleNotFoundError or NameError is red when
    the innermost frame of its traceback in the repo is in a file that is
    not a test (a typo or a broken import in the product), or when the
    module or name it misses is not in the start tree and is in the place
    now (a feature's test fails on the name the feature adds). any other of
    those, a SyntaxError, or a collection error (exit 2) is a test that
    could not run, not one that caught the bug, whatever a step says. the
    record says what each red test failed on: its assertion, a missing name
    (an import, a name or an attribute the fix adds), or an error the code
    raised. then each runs in the place, with the fix, and has to pass. at least one
    has to be red without the fix, and a test a step named on a TEST: line as
    `file::name` has to be one of the red ones; a new test green both ways
    is recorded as passing without the fix, and the record says so test by
    test.

    "alone" is one process per test unless the flow names a results file
    (`results: junit`, `{results}` in the command): then each side runs every
    new test in one process and reads each one's outcome from the file, and
    a test the file does not settle still runs alone.

    a test added after the red was first shown (the run's red proof keeps
    the ids there were then) is new test work too. red without the fix, it
    is coverage; green there, it pins current behaviour, which the record
    and the handoff list and never count as coverage. a PIN OK: <reason>
    line from a planner, architect or ba step allows the pins, and the reason
    goes in the record; the step that wrote the case cannot give one.

    it shows the tests tell the fixed code from the unfixed. it does not
    show they are good tests, and one run each way says nothing about a
    flaky one. a place outside git, or a repo with no commit, has no start to
    replay from: the gate passes saying it was not replayed. a run that wrote
    no test but carried its red in (`--continue`), or whose red is a test
    supplied at the start, runs each of those tests with the fix, and each
    has to pass, byte for byte the file the red was shown on. the same holds
    when every test it did add passes without the fix: those are pins beside
    the given red, labelled as pins.
    """

    name = "red-first"
    options = ("command", "timeout", "expect", "results")
    # what each test that did not pass printed on the side run last, the
    # host's fault that held on every red with the fix, run twice, and the
    # one that held on every test that could not be started without it
    printed = None
    held = ""
    held_before = ""
    fixture_added = None
    # each "<test> skipped, not run" seen on this run of the gate (`batch`)
    would = None
    # {id: its case ids the results file named red without the fix}
    red_cases = None
    # the files the start was set out with as they are now
    # (`Snapshot.stood_in_said`)
    stood_in = ""

    def run(self, text):
        """the gate's result, with `would` set to each test red without the
        fix that the results file names as skipped with it, and to each case
        that ran red without the fix and is skipped with it: observed only,
        the result is what it would be without it."""
        self.would = []
        self.red_cases = {}
        self.stood_in = ""
        r = self.proves(text)
        if self.stood_in:
            r.detail = r.detail + self.stood_in
        if self.would:
            r.would = list(dict.fromkeys(self.would))
        return r

    def proves(self, text):
        self.printed, self.held, self.held_before = {}, "", ""
        self.fixture_added = None
        if not (text or "").strip():
            return self.fail("the step answered nothing")
        cmd = self.opts.get("command")
        if suitegates.of(cmd):
            return suitegates.red_first(self, cmd.suite)
        if not isinstance(cmd, (list, tuple)) or "{test}" not in cmd:
            return self.broke("command has to be a list with {test} in it")
        results = self.opts.get("results")
        if results is not None and results not in FORMATS:
            return self.broke("results has to be one of: "
                              + ", ".join(FORMATS) + ", not " + str(results))
        if results and not any(RESULTS in str(a) for a in cmd):
            return self.broke("results: " + str(results) + " needs " + RESULTS
                              + " in the command, where the runner writes it")
        start = self.start
        if start is None:
            return self.could_not(True, "not replayed - the run took no start"
                                  " snapshot", "could not replay: the run"
                                  " took no start snapshot")
        if start.why:
            return self.could_not(True, "not replayed - " + start.why,
                                  "could not replay: " + start.why)
        changes = start.test_changes()
        ids = start.new_test_ids(changes)
        carried, came = self.order.given() if self.order is not None \
            else ({}, "")
        if not ids and carried:
            return self.carried_green(cmd, carried, came, start)
        if not ids:
            return self.fail("no test was added or changed since the run"
                             " started, so nothing shows the fix is needed")
        try:
            with worktree.temporary(start.root, start.start) as tree:
                start.lay_out(tree, changes)
                self.stood_in = start.stood_in_said()
                there = start.place_in(tree)
                def adds(out):
                    return fix_adds(out, there, start.place)

                self.fixture_added = lambda name: fixture_added(name, there,
                                                                start)
                before = self.side(cmd, ids, there, adds)
                if unstarted_fault(before):
                    before.update(self.side(cmd, [
                        i for i in ids if before[i][0].startswith(
                            "could not start")], there, adds))
                    self.held_before = unstarted_fault(before)
                added = set(i for i in ids if before[i] == (
                    "red", "AttributeError") and attribute_added(
                        self.printed.get(i, ""), there, start.place))
        except ValueError as e:
            return self.broke("could not replay without the fix: " + str(e))
        self.printed = {}
        red = set(i for i in ids if before[i][0] == "red")
        after = self.side(cmd, ids, start.place, skips=red)
        self.held = ""
        bad = [i for i in ids if after[i][0] != "green"]
        fault = hostfault.same(self.printed.get(i, after[i][0]) for i in bad)
        if fault:
            self.printed = {}
            after.update(self.side(cmd, bad, start.place, skips=red))
            bad = [i for i in bad if after[i][0] != "green"]
            self.held = hostfault.same(self.printed.get(i, after[i][0])
                                       for i in bad)
        record = [{"test": i, "before": before[i][0], "kind": before[i][1],
                   "after": after[i][0]} for i in ids]
        for t in record:
            if t["before"] == "red":
                t["red_on"] = red_on(t["kind"], t["test"] in added)
        self.label(record)
        return self.judge(record, text, (cmd, carried, came, start))

    def label(self, record):
        """mark each test added after the red was first shown: red without
        the fix is coverage, green there pins current behaviour. a PIN OK:
        line from a step of a PIN_ROLES role allows the pins, and says why."""
        first = self.order.first_ids() if self.order is not None else None
        if first is not None:
            labelled(record, first, self.said_by)

    def carried_green(self, cmd, carried, came, start, same=True):
        """the tests the red was shown on that the run did not write, carried
        in or supplied at the start: each has to be green with the fix and,
        when `same`, still the file the red was shown on."""
        for f in sorted(carried):
            try:
                now = _sha((start.place / f).read_bytes())
            except OSError:
                now = None
            if same and now != carried[f]:
                return self.fail(f + ", " + came + ", is not the file its red"
                                 " was shown on: a test the fix changed shows"
                                 " nothing about the fix")
            after = self.side(cmd, [f], start.place, skips={f})[f][0]
            if after != "green":
                r = self.fail(f + ", " + came + ", does not pass with the"
                              " fix: " + after)
                r.broke = unstarted(after)
                return r
        return self.ok(came + ", green with the fix: "
                       + ", ".join(sorted(carried)))

    def side(self, cmd, ids, where, adds=None, skips=()):
        """-> {id: what `one` would say of it} for every id in `where`. with
        a `results` file the ids run together, and an id the file does not
        settle runs on its own. `skips` is passed to `batch`."""
        said = {}
        for _ in range(2 if self.opts.get("results") else 0):
            read, stopped = self.batch(cmd, [i for i in ids if i not in said],
                                       where, adds, skips)
            said.update(read)
            # a collection error stops pytest before any other file runs,
            # so the rest get one more batch rather than a process each
            if not stopped:
                break
        for i in ids:
            if i not in said:
                said[i] = self.one(cmd, i, where, adds, skips)
        return said

    def batch(self, cmd, ids, where, adds=None, skips=()):
        """-> ({id: (red | green | error, kind)} for the ids the results
        file settles, whether a module of them failed to collect). an error
        in setup or teardown is read as a failure is, a fixture not found as
        `unran` reads it. an id the file does not name, or names as skipped,
        is left out; one of `skips` (the ids red without the fix) every case
        of which it names as skipped is also added to `would`, and so is
        each of its cases that ran red without the fix (`adds` is given only
        on that side, where the red cases are kept) and is skipped here or
        not named here at all (`not_named`)."""
        if not ids:
            return {}, False
        timeout = int(self.opts.get("timeout", 120)) * len(ids)
        with tempfile.TemporaryDirectory(prefix="agentweft-results-") as tmp:
            path = Path(tmp) / "results.xml"
            r, _ = self.ran(cmd, ids, where, path, timeout)
            found = testread.read(path, ids) if r is not None else None
        if not found:
            return {}, False
        said, stopped = {}, False
        skipped = (testread.XFAIL, testread.SKIPPED)
        for i in ids:
            ran, broken = testread.of(found, i)
            named = testread.cases(found, i)
            if adds is not None and self.red_cases is not None:
                self.red_cases[i] = set(t for t, c in named
                                        if c.state in testread.RED)
            if broken is not None and not ran:
                said[i] = self.could_not_run(broken.text, adds, True, where) \
                    or ("error", "a collection error")
                stopped = True
            elif ran and all(c.state in (testread.PASSED,) + testread.RED
                             for c in ran):
                failed = [c for c in ran if c.state in testread.RED]
                if not failed:
                    said[i] = ("green", "")
                    self.not_named(i, named, skips)
                else:
                    text = output_of(failed[0])
                    said[i] = self.unran(i, testread.fixture_missing(
                        failed[0]), text, adds) or self.could_not_run(
                            text, adds, False, where) or ("red",
                                                          kind_of(text))
                    self.keep(i, text)
            elif ran and i in skips and self.would is not None \
                    and all(c.state in skipped for c in ran):
                # run alone, its exit 0 reads as the fix passing it, and a
                # step can put the skip in the runner's own config (a
                # top-level conftest, which no writes kind holds)
                self.would.append(i + " " + SKIPPED)
            elif ran and i in skips and self.would is not None \
                    and not any(c.state in testread.RED for c in ran):
                was_red = (self.red_cases or {}).get(i, set())
                self.would.extend(t + " " + SKIPPED for t, c in named
                                  if c.state in skipped and t in was_red)
                self.not_named(i, named, skips)
        return said, stopped

    def not_named(self, test, named, skips):
        """add to `would` each case of `test` (one of `skips`) that ran red
        without the fix and that the results file with it does not name at
        all: the runner's config took it out of the run."""
        if test not in skips or self.would is None:
            return
        here = set(t for t, _ in named)
        self.would.extend(t + " " + NOT_NAMED for t in sorted(
            (self.red_cases or {}).get(test, set()) - here))

    def unran(self, test, fixture, output, adds):
        """-> (red | error, kind) for a test without the fix whose fixture
        pytest could not find, None for every other test (and on the side
        with the fix, where `adds` is None). a fixture a product file adds
        is a missing name; else, enforced, the test never ran; observed,
        the reading is as it was and `would` says it never ran."""
        if not fixture or adds is None:
            return None
        if self.fixture_added is not None and self.fixture_added(fixture):
            return "red", FIXTURE_ADDED
        if testread.enforced():
            return "error", "fixture '" + fixture + "' not found"
        if self.would is not None:
            self.would.append(testread.never_ran(test, fixture) + COULD_NOT)
        return None

    def keep(self, test, output):
        if self.printed is not None:
            self.printed[test] = output

    def could_not_run(self, output, adds, collection=True, where=None):
        """-> (red | error, kind) for a test that never reached the code it
        tests, None for one that did. a collection error never does. an
        import or name error the product raised in `where` did reach it."""
        kind = kind_of(output)
        if not (kind in COULD_NOT_RUN or collection):
            return None
        if kind in MISSES and where is not None and product_raised(output,
                                                                   where):
            return "red", kind
        if kind in MISSES and adds and adds(output):
            return "red", kind
        return "error", kind or "a collection error"

    def one(self, cmd, test, where, adds=None, skips=()):
        """-> (red | green | error | exit N | timed out | not on PATH |
        could not start: why, kind). `adds(output)` says whether an import
        or name error misses what the fix adds, which makes it red. one of
        `skips` whose exit 0 the console reads as a skip or xfail is green
        and added to `would`, as `batch` observes it."""
        if suitegates.of(cmd):
            return suitegates.one_said(cmd.suite, test, where)
        r, why = self.ran(cmd, test, where)
        if r is None:
            self.keep(test, why)
            return why, ""
        if r.returncode == 0:
            if test in skips and self.would is not None and testread.read_exit(
                    0, r.stdout, test, stderr=r.stderr).state in (
                        testread.SKIPPED, testread.XFAIL):
                self.would.append(test + " " + SKIPPED)
            return "green", ""
        output = r.stdout + "\n" + r.stderr
        self.keep(test, output)
        expect = int(self.opts.get("expect", 1))
        said = self.unran(test, testread.fixture_missing(testread.read_exit(
            r.returncode, r.stdout, test, expect, r.stderr)), output, adds) \
            or self.could_not_run(output, adds, r.returncode == 2, where)
        if said:
            return said
        kind = kind_of(output)
        if r.returncode == expect:
            return "red", kind
        return "exit " + str(r.returncode), kind

    def ran(self, cmd, test, where, results=None, timeout=None, first=None):
        """-> (the finished process, "") for `cmd` run on one test, or on
        every test of a list, in `where`, or (None, timed out | not on PATH
        | could not start: why). `results` is the path {results} becomes; a
        command that names one gets a throwaway path when none is given.
        `first` is a folder put before every other on its PYTHONPATH."""
        if results is None and any(RESULTS in str(a) for a in cmd):
            with tempfile.TemporaryDirectory(prefix="agentweft-results-") as t:
                return self.ran(cmd, test, where, Path(t) / "results.xml",
                                timeout, first)
        tests = list(test) if isinstance(test, (list, tuple)) else [test]
        argv = []
        for a in cmd:
            if a == "{test}":
                argv.extend(tests)
            elif results is not None and RESULTS in str(a):
                argv.append(str(a).replace(RESULTS, str(results)))
            else:
                argv.append(a)
        from agentweft.guardrails.starttests import python_path, split_path

        split = split_path(where)
        if split:
            return None, "could not start: " + split
        # an editable install puts the person's own tree on sys.path, and the
        # checkout without the fix would import the fixed code from there
        path = python_path(where, argv[0], first)
        try:
            with fresh_python(dict(os.environ, PYTHONPATH=path),
                              where=where) as env:
                r = captured(argv, subprocess.run, cwd=str(where), env=env,
                             timeout=timeout or int(
                                 self.opts.get("timeout", 120)))
        except subprocess.TimeoutExpired:
            return None, "timed out"
        except OSError as e:
            if isinstance(e, FileNotFoundError) and Path(where).is_dir():
                return None, "not on PATH"
            return None, "could not start: " + hostfault.named(e)
        if self.kept is not None:
            fixed = self.start is not None and Path(where).resolve() == Path(
                self.start.place).resolve()
            self.kept.keep(self.name, "with" if fixed else "without",
                           r.stdout + "\n" + r.stderr, results)
        return r, ""

    def judge(self, record, text, given=None):
        """`given` is (cmd, carried, came, start) when the red proof is
        on tests the run did not write: then new tests that all pass without
        the fix are pins beside it, and what has to hold is the given tests
        green with the fix."""
        named = [n for n in (named_test(t) for t in [text]
                             + list(reversed(self.earlier)) if TEST in t)
                 if n]
        for t in record:
            if t["before"] == "error" and t["kind"].startswith("fixture '"):
                return self.done(False, t["test"] + " never ran without the"
                                 " fix: " + t["kind"] + ", so it showed"
                                 " nothing of the code. " + FIXTURE_HOME,
                                 record)
            if t["before"] == "error":
                return self.done(False, t["test"] + " errors without the fix ("
                                 + t["kind"] + "): it could not run, so it"
                                 " failed on neither an assertion nor the"
                                 " code. an import or name error the test"
                                 " raises is red only when what it misses is"
                                 " not in the start tree and is in the place"
                                 " now", record)
            if t["before"] not in ("red", "green"):
                r = self.done(False, t["test"] + " did not run without the"
                              " fix: " + t["before"], record,
                              unstarted(t["before"]))
                r.issue = ("could not run " + t["test"] + " without the fix: "
                           + t["before"])
                if self.held_before and t["before"].startswith(
                        "could not start"):
                    return hostfault.held(r, "run " + t["test"]
                                          + " without the fix",
                                          self.held_before)
                return r
            if t["after"] != "green":
                printed = (self.printed or {}).get(t["test"], "")
                r = self.done(False, t["test"] + " does not pass with the"
                              " fix: " + t["after"]
                              + ("\n" + tail(printed) if printed
                                 and printed != t["after"] else ""),
                              record, unstarted(t["after"]))
                if self.held:
                    return hostfault.held(r, "run " + t["test"]
                                          + " with the fix", self.held)
                if t["after"] == "timed out" or r.broke:
                    r.issue = ("could not run " + t["test"] + " with the fix: "
                               + t["after"])
                return r
        red = [t["test"] for t in record if t["before"] == "red"]
        green = [t["test"] for t in record if t["before"] == "green"]
        for n in named:
            if n in green:
                return self.done(False, n + " passes without the fix", record)
        if not red and given and given[1]:
            r = self.carried_green(*given)
            if not r.ok:
                return self.done(False, r.detail, record)
            return self.done(True, r.detail + "; every new test passes"
                             " without the fix too: " + ", ".join(green)
                             + added_after(record), record)
        if not red:
            return self.done(False, "every new test passes without the fix: "
                             + ", ".join(green), record)
        detail = (str(len(red)) + " of " + str(len(record)) + " new test"
                  + ("" if len(record) == 1 else "s") + " red without the fix"
                  " and green with it: " + ", ".join(red))
        if green:
            detail = detail + "; green without it too: " + ", ".join(green)
        if given and given[1]:
            # a new test red now does not show the given one was about this
            # bug, so it still has to pass with the fix
            r = self.carried_green(*given, same=False)
            if not r.ok:
                return self.done(False, r.detail, record)
            detail = detail + "; " + r.detail
        return self.done(True, detail + added_after(record), record)

    def done(self, ok, detail, record, broke=False):
        r = self.ok(detail) if ok else self.fail(detail)
        r.tests = record
        r.broke = broke
        return r


def unstarted(said):
    """whether `one` said the test runner never started."""
    return said == "not on PATH" or said.startswith("could not start")


def unstarted_fault(said):
    """-> the host's fault every test in `said` ({id: what `one` said}) that
    could not be started names, "" when none of them failed to start or
    one did for another reason. no test body ran, so it says nothing of the
    change."""
    return hostfault.same(s for s, _ in said.values()
                          if s.startswith("could not start"))
