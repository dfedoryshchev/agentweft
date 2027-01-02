"""the test suites a project declares, `tests:` in its project file.

    tests:
      - name: unit
        in: web
        runner: vitest
        files: ["web/src/**/*.test.ts", "web/src/**/*.test.tsx"]
        start: [node, node_modules/vitest/vitest.mjs]

the project says how its runner starts, and the runner's adapter (ADAPTERS)
adds the words that run one file, the whole suite or a results file. `apply`
gives each gate of a flow written for pytest that command in place of its own,
once, as the run starts. the command is a list like any other that carries the
suites, so whatever reads it from the flow has both. with no `tests:` the flow
is handed back as it is.

a suite lives in one folder, `in:`, where its runner starts, and every path
in the file is from the top of the place. a test file is of the one suite
whose `files:` name it. `guarding` says which suites guard a file.

a suite with `run:` in place of a runner is only a command, all of it at once,
and is known by its exit alone (`by_exit`).

`outcome` reads what one test file did from the results file the runner wrote,
for the gates (`suitegates.py`).
"""
import copy
import functools
import os
import posixpath
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import namedtuple
from pathlib import Path, PureWindowsPath

from . import starttests, testlog, testread

TEST, RESULTS = "{test}", "{results}"
MARKS = (TEST, RESULTS, "{file}")
KNOWN = ("name", "runner", "files", "start", "args", "suite_args", "control",
         "timeout", "suite_timeout", "replay", "in", "guards", "when", "label",
         "run")
# what only a runner that writes results takes
RUNNERS = ("runner", "start", "args", "suite_args", "control", "timeout")
STEP, END = "step", "end"
READ_AS = "*, **, ?, [ab] and {a,b}"
OFF = "off"
EXAMPLE = "[node, node_modules/vitest/vitest.mjs]"
# each of these is a .cmd file on Windows: its bare name does not start there,
# and with the extension cmd reads the arguments a second time
SHIMS = ("npx", "npm", "pnpm", "pnpx", "yarn", "bunx")


class Adapter(object):
    """the words one runner takes. `one` runs the file at TEST, `suite` every
    file, `results` writes junit to RESULTS, `always` goes on every run.
    `own` names the options only the adapter may give and `less` those with
    which a green run says less than that every test passed, both plain
    (`plain`)."""

    def __init__(self, one, suite, results, always, own, less=()):
        self.one = one
        self.suite = suite
        self.results = results
        self.always = always
        self.own = own
        self.less = less


ADAPTERS = {
    # vitest lets a stray `it.only` hide every other test outside CI. coverage
    # writes a folder that reads as the step's own files where git does not
    # ignore it, and its thresholds fail a run of one file
    "vitest": Adapter(
        one=["run", TEST], suite=["run"],
        results=["--reporter=junit", "--outputFile=" + RESULTS],
        always=["--allowOnly=false", "--coverage.enabled=false"],
        own=("reporter", "outputfile", "allowonly", "noallowonly", "watch",
             "w", "ui", "coverage", "nocoverage"),
        less=("update", "u", "testnamepattern", "t", "shard", "changed",
              "passwithnotests", "exclude", "mergereports", "standalone")),
}


# what one test file did in a run (`outcome`)
RED, GREEN, LOAD, NONE, STRAY, BROKE, REFUSED = (
    "red", "green", "load", "none", "stray", "broke", "refused")
# how a red known by the exit alone is kept, and is said
EXIT, BY_EXIT = "exit", " (by exit code)"
# `why` is what the failure itself said, "" for a state that has none, and
# `cases` is {name: [passed, failed, neither]}, how many cases of the file by
# that name did each, {} when the results hold none of it. `at` is the files the
# failure of one that did not load names, as it names them, or the test files a
# run of the whole suite left out. `idle` is the files whose every test was
# skipped in such a run, and `skipped` how many tests were in all. `failed` is
# the files of such a run that a test failed in or that did not load
Outcome = namedtuple("Outcome", "state said why cases at idle skipped failed",
                     defaults=("", None, (), (), 0, ()))
# the suite vitest's newer junit reporter writes for an unhandled error
STRAYS = "vitest unhandled errors"
WITHIN = " > "
LONGEST = 200
PROLOG = re.compile(r"\s*(?:<\?.*?\?>\s*|<!--.*?-->\s*)*", re.S)
# `dotnet test` names a failed test on the line before `Error Message:`
SPOKE = re.compile(r"[Ff]ailed \S.* [\[(](?:< )?\d[\dhms ]{0,20}[hms][\])]$"
                   r"|\s*[\w.]*(?:Error|Exception)\b(?! Message:)"
                   r"|.*\berror [A-Z]+\d+:")
NO_FILE = "no results file"
REFUSES = " is refused by vitest: "
ELSEWHERE = "JUNIT report written to "
TAKEN = ("the likely cause: a junit reporter with an outputFile of its own in"
         " the project's vitest config, which takes the results there. take"
         " that outputFile out of the config, or give it to agentweft in a"
         " config of its own (args: [--config, <file>])")
# what vitest writes as a failing test when it does not take a file as it is
# written, and what to do. it gives no place in the code, where an error of a
# test's own always does
REFUSALS = (
    (re.compile(r"\[Vitest\] Unexpected \.only modifier"),
     "a test in it is marked .only, so none of its tests counts. take .only"
     " out"),
    (re.compile(r"No test found in suite (.*)"),
     "the describe `{}` holds no test. write one in it or take it out"),
    (re.compile(r"No test suite found in file "),
     "it holds no test. write one in it or take the file out"),
)
AT = "\u276f"
GLOB = re.compile(r"\*\*/|[?@+*!]\(|\*+|\[[^\]/]+\]|\.\.|.", re.S)
# a js or ts file a failure names: a place in one, or one it was imported from
NAMED = re.compile(r"""([^\s"'()]+\.[cm]?[jt]sx?)(?=:\d|" ?\.)""")
# the files vitest and vite read their settings from, at the top of a project
CONFIG = re.compile(r"(^|/)(vitest|vite)\.(config|workspace|projects)"
                    r"(\.[\w-]+)?\.([cm]?[jt]s|json)$")
SETUPS = re.compile(r"\b(?:setupFiles|globalSetup)\s*:\s*(\[[^\]]*\]|[^,\n]*)")
SETUP = re.compile(r"(^|/)((vitest|jest|tests?)[._-]?)?setup"
                   r"([._-]?(tests?|env|files?|globals?))?\.[cm]?[jt]sx?$",
                   re.I)


class Suite(object):
    """one entry of `tests:`, checked."""

    def __init__(self, said):
        self.name = said["name"]
        self.runner = said.get("runner") or ""
        self.words = list(said.get("run") or [])
        self.by_exit = bool(self.words)
        # the folder its runner starts in, from the place, "" for the top
        self.folder = _folder(said.get("in") or "")
        self.files = [_slashed(g) for g in said["files"]]
        self.guards = [_slashed(g) for g in said.get("guards") or []]
        self.when = said.get("when") or STEP
        self.label = said.get("label") or ""
        self.start = list(said.get("start") or [])
        self.args = list(said.get("args") or [])
        self.suite_args = list(said.get("suite_args") or [])
        self.control = _slashed(said["control"]) if said.get("control") \
            else None
        self.timeout = said.get("timeout")
        self.suite_timeout = said.get("suite_timeout")
        # where each start of it is written down (`testledger.Ledger`)
        self.ledger = None

    def at(self, place):
        """-> the folder of `place` its runner starts in."""
        return Path(place) / self.folder

    def named(self, file):
        """-> `file`, a path from the place, as its runner's folder has it."""
        return posixpath.relpath(file, self.folder) if self.folder else file

    def starts(self):
        """-> [(what is run, the Command)] for each way it is started, TEST
        where a file goes."""
        return ([] if self.by_exit else [("one file", self.command(True))]) \
            + [("every file", self.command(False))]

    def command(self, one, results=False):
        """-> the Command for one file, or with `one` False for every file;
        with `results` it writes the runner's junit too. a suite that is only
        a command has no words for one file, and gives all of it for one."""
        if self.by_exit:
            return Command(self.words, self, one)
        a = ADAPTERS[self.runner]
        return Command(
            self.start + (a.one if one else a.suite)
            + (a.results if results else []) + a.always + self.args
            + ([] if one else self.suite_args), self, one)


class Command(list):
    """a gate's command that carries the suites it runs: its words are those
    of the first, `suite`, and `suites` is every one. `ceiling` is whether the
    gate's timeout is the project's and not the flow's, and `given` the one
    the flow gives it. `one` is whether it is asked for one test file, which
    the words of a suite that is only a command do not show."""

    def __init__(self, words=(), suite=None, one=False):
        super().__init__(words)
        self.one = one
        self.suite = suite
        self.suites = [suite]
        self.ceiling = False
        self.given = None


def declared(held):
    """-> [Suite] the project file `held` (`project.Held`) names, [] for no
    file or none in it."""
    if held is None or held.text is None:
        return []
    return [Suite(said) for said in held.read().tests()]


def apply(fm, held):
    """-> `fm` with each command that starts pytest on a gate that runs one
    test or a suite made the declared suites', `fm` itself when none is
    declared. what the flow narrowed or added on its own pytest command goes
    with it: those are pytest's words. any other command stays the flow's."""
    found = declared(held)
    if not found:
        return fm
    suite = found[0]
    raw = copy.deepcopy(fm.raw)
    for step in raw.get("steps") or []:
        for gate in step.get("gates") or []:
            if gate.get("gate") not in ("red-test", "red-first", "command"):
                continue
            was = gate.get("command")
            if _pytests(was):
                one = TEST in was
                gate["command"] = suite.command(
                    one, any(RESULTS in str(w) for w in was))
                gate["command"].suites = found
                gate["command"].given = gate.get("timeout")
                seconds = suite.timeout if one else suite.suite_timeout
                if seconds:
                    gate["timeout"] = seconds
                    gate["command"].ceiling = True
            cold = gate.get("cold")
            if isinstance(cold, dict) and _pytests(cold.get("command")):
                cold["command"] = suite.command(TEST in cold["command"])
                cold["command"].suites = found
                cold["command"].given = getattr(gate["command"], "given", None)
    return type(fm)(raw, off=fm.off)


def _pytests(cmd):
    return isinstance(cmd, (list, tuple)) and not isinstance(cmd, Command) \
        and starttests.pytest_at(cmd) is not None


def declares(suite, rel):
    """-> the line of the project file that says `suite` guards the file
    `rel`: it lies in the suite's folder, `guards:` names it, or `files:` do.
    a suite with no `in:` lives at the top, so it guards every file."""
    rel = _rel(rel)
    if not suite.folder or _key(rel).startswith(_key(suite.folder) + "/"):
        via = "in: " + (suite.folder or "the top")
    else:
        via = next((key + ": " + g for key, globs in (
            ("guards", suite.guards), ("files", suite.files))
            for g in globs if _matches([g], rel)), "")
    return [{"by": "declared", "via": via}] if via else []


# who may say that a suite guards a file, each asked as `declares` is. the
# first with a word on it answers, so what the project declares stands
SOURCES = (declares,)


def guarding(found, rel, sources=SOURCES):
    """-> [(Suite, [{"by": who says so, "via": what it goes by}])] for each
    suite of `found` that guards a change of `rel`, a path from the place."""
    out = []
    for s in found:
        why = next((w for w in (ask(s, rel) for ask in sources) if w), [])
        out += [(s, why)] if why else []
    return out


def of_another(found, suite, rel):
    """whether the file `rel` is a test by its name that `files:` of another
    suite of `found` name, and no line of `suite` says it is its own. any other
    file may be one that `suite` reads, whoever guards it: a start too many
    costs time, and one too few is a green that is not true."""
    rel = _rel(rel)
    own = declares(suite, rel) if suite.folder \
        else _matches(suite.files + suite.guards, rel)
    return not own and any(_matches(s.files, rel) and named_as_test(s, rel)
                           for s in found if s.name != suite.name)


def named_as_test(suite, rel):
    """whether `rel` has a test file's name: vitest's own (`.test.`,
    `.spec.`), or that of a glob of the suite that asks for more of a name
    than how it ends (`any_name`)."""
    from .snapshot import WHOLE_FILE

    return bool(WHOLE_FILE.search(rel.rpartition("/")[2])) or any(
        _matches([p], rel) and not any_name(p) for p in suite.files)


# one thing to start: the Suite, the test files to run one by one, () for the
# whole of it, and the reasons, [{"by", "via"}] with the first file each is of
Due = namedtuple("Due", "suite files why")
NOT_KNOWN = {"by": "not known", "via": "no changed file is known"}


def due(found, moment, changed, scope, ledger, states, links=()):
    """-> [Due], in order, what of the suites `found` to start at `moment`:
    STEP, after a step, or END, once the code step has passed.

    `changed` is the files changed since the run started, None when that is
    not known. `scope` is the run's own tests, [{"suite", "file", "by"}].
    `ledger` is the lines of `testledger` this leg wrote, None for none, and
    `states` the hash of what each suite may read now, {name: hash}. `links` is
    [{"suite", "file", "by", "via"}], what guards a file beside what the
    project declares.

    after a step the run's own tests come first, file by file, then the whole
    of each STEP suite that guards a changed file; at the end the whole of each
    END suite that does. one whose newest whole run is green on these very
    files is left out, but for a project's only suite after a step. with no
    changed file a STEP suite is due all the same: nothing says it has
    nothing to do with the step."""
    alone = len(found) == 1 and found[0].when == STEP
    linked = SOURCES + (lambda s, rel: [
        {"by": l["by"], "via": l["via"]} for l in links
        if l["suite"] == s.name and _rel(l["file"]) == _rel(rel)],)
    out = []
    if moment == STEP and not alone:
        for s in found:
            own = [t for t in scope if t["suite"] == s.name]
            if own and not s.by_exit:
                out.append(Due(s, tuple(t["file"] for t in own), [
                    {"by": t["by"], "via": t["file"], "file": t["file"]}
                    for t in own]))
    for s in found:
        if s.when != moment:
            continue
        why = {}
        for f in changed or ():
            for _, reasons in guarding([s], f, linked):
                for r in reasons:
                    why.setdefault((r["by"], r["via"]), dict(r, file=f))
        why = list(why.values())
        if changed is None or moment == STEP and (
                not changed or alone and not why):
            why = [NOT_KNOWN]
        if why and (alone or not green_on(ledger, s.name, states.get(s.name))):
            out.append(Due(s, (), why))
    return out


def green_on(ledger, name, state):
    """whether the newest whole run of the suite `name` in `ledger` is green
    on the files the hash `state` is of."""
    whole = [l for l in ledger or () if l["suite"] == name and l["whole"]]
    return bool(whole and state) and whole[-1]["state"] == GREEN \
        and whole[-1]["id"] == state


def line(suite, why=""):
    """-> how a suite is called where they are listed, with `why` on it."""
    return suite.name + (" (" + suite.label + ")" if suite.label else "") \
        + _read_by(suite) + (" in " + suite.folder if suite.folder
                             else "") + (", " + why if why else "")


def _read_by(suite):
    return " by exit code" if suite.by_exit else " on " + suite.runner


def said(found, start=None):
    """-> the head's words on the declared suites, "" for none, and on the
    python test files `start` found beside them, which nothing runs."""
    if not found:
        return ""
    beside = [f for f in starttests.modules(start)
              if not any(_matches(s.files, f) for s in found if s.by_exit)] \
        if start is not None and start.hashed else []
    return "tests: " + "; ".join(line(s) for s in found) \
        + "." + (" the " + str(len(beside)) + " python test file"
                 + ("" if len(beside) == 1 else "s") + " beside it ("
                 + _first(beside) + (") is" if len(beside) == 1 else ") are")
                 + " not run again after a change." if beside else "")


def told(found):
    """-> what every step is told of the declared suites, "" for none."""
    if not found:
        return ""
    s = found[0]
    if len(found) == 1:
        return ("\n\nTHIS PROJECT'S TESTS: " + (
            "a command read by its exit" if s.by_exit else s.runner)
                + ". " + _one_runs(s)
                + ON_LINE + (IN_PLACE if s.folder else "") + ". " + AS_PYTEST
                + "this runner. " + _unloaded(s) + "\n" + SNAPSHOTS)
    return ("\n\nTHIS PROJECT'S TESTS: " + str(len(found)) + " suites, and a"
            " test file is of the one whose files it matches.\n"
            + "".join("- " + s.name + (" (" + s.label + ")" if s.label else "")
                      + "," + _read_by(s) + ": " + _one_runs(s) + _unloaded(s)
                      + "\n" for s in found)
            + ON_LINE + IN_PLACE + ". " + AS_PYTEST
            + "the runner of that suite.\n" + SNAPSHOTS)


ON_LINE = "on the TEST line name the file alone"
IN_PLACE = ", by its path from the top of the project"
AS_PYTEST = "where the words above say pytest, a parametrize case or" \
    " `file::name`, do the same thing in "
SNAPSHOTS = "do not test new behaviour by a snapshot: the first run stores" \
    " what the code gives as it is.\n"


def _one_runs(s):
    if s.by_exit:
        return ("a test file matches " + ", ".join(s.files) + ". all of them"
                " run, " + ("in the folder " + s.folder + ", " if s.folder
                            else "")
                + "with `" + subprocess.list2cmdline(s.words) + "`, and one"
                " alone does not. ")
    return ("a test file matches " + ", ".join(s.files) + ". one file runs "
            + ("in the folder " + s.folder + " " if s.folder else "")
            + "with `" + subprocess.list2cmdline(s.start) + " "
            + " ".join("<file>" if w == TEST else w
                       for w in ADAPTERS[s.runner].one)
            + (" " + subprocess.list2cmdline(s.args) if s.args else "")
            + "`. ")


def waits(suite):
    """whether nothing of `suite` can run before the end: it runs then, and
    is a command that takes no file alone."""
    return suite.by_exit and suite.when == END


def _unloaded(s):
    if waits(s):
        return "it runs once, at the end, so no red is shown by it: the test" \
            " that is red before the code goes in a suite that runs after" \
            " each step."
    if s.by_exit:
        return "red is that command not ending in exit 0 once the tests are" \
            " written and before any product code, so read in what it prints" \
            " that the test written is what fails, for the behaviour that is" \
            " missing. a file of tests changed after that is no longer shown" \
            " red: later cases go in a file of their own."
    return "a file that imports a module not written yet does not load, and" \
        " here that is " + (
            "red when the change adds the module and leaves the test file as"
            " it is: later cases go in a file of their own."
            if s.control else "no proof of anything: import the module inside"
            " the test (`await import(...)`), so that the file loads and the"
            " test fails.")


def unmatched(found, paths):
    """-> the globs of the declared suites when none of a suite's own names
    any of `paths`, test files from the place. a suite with a glob that is
    not read here (`_glob`) is never named."""
    out = []
    for s in found:
        read = [_glob(g) for g in s.files]
        if None not in read and not any(r.match(p) for r in read
                                        for p in paths):
            out.extend(s.files)
    return out


def unnamed(found, start):
    """-> what the start of a run and `agentweft doctor` say of the suites
    whose `files:` name no test file `start` holds, "" for none."""
    none = unmatched(found, [start.from_place(rel) for rel in start.tests])
    return "" if not none else (
        "no test file of the place is named by files: " + ", ".join(none)
        + (". a glob is from the top of the place, not from in:"
           if any(s.folder for s in found) else ""))


def by_exit(exit, console=""):
    """-> the Outcome of a run of a suite that is only a command: GREEN for
    the exit 0 and RED for any other, whatever caused it. it holds no case,
    so nothing says which test failed, or that one ran."""
    if exit is None:
        return Outcome(BROKE, "the run did not end by itself, so it has no"
                              " exit to read")
    said = "exit " + str(exit) + BY_EXIT
    return Outcome(GREEN, said) if exit == 0 \
        else Outcome(RED, said + _spoken(console), said + _spoken(console))


def outcome(suite, file, exit, results, console=""):
    """-> the Outcome of `file`, a path from the top of the place, in a run of
    `suite` that ended with `exit` (None: it was ended) and was told to write
    its junit to `results`: one state, and the words a person reads.

    RED     a test of the file ran and failed
    GREEN   a test of it ran, none failed, and the exit is 0
    LOAD    the file did not load, so no test in it ran
    NONE    no test of it ran: none is there, or each was skipped
    STRAY   its tests passed and the run still failed
    BROKE   nothing readable says what ran
    REFUSED vitest does not take the file as it is written (`REFUSALS`), and
            writes that as a test that failed

    RED needs a test that failed, never an exit code alone. a beforeAll or
    afterAll that threw is no test that failed: vitest writes the describe
    itself as one more failing case, by its bare name, or the file when the
    hook is at its top. a beforeEach that threw reads as RED, since vitest
    writes it on the test as it writes a body that threw. a test that has
    the title of a describe beside it reads the same as that describe's
    hook, so the words name both.

    `results` has to be a path of this run's own: a file an earlier run left
    there reads like any other."""
    ended = "exit " + str(exit)
    root, broke = _read(exit, results, console, suite.folder)
    if broke is not None:
        return broke
    file = _rel(file)
    held, unloaded, setups, tests, skipped, refused, dead = _sorted(
        file, _by_file(root).get(file, []))
    if refused:
        return Outcome(REFUSED, file + REFUSES + refused)
    red = [c for c in tests if _failed(c)]
    if red:
        why = _why(red[0])
        return Outcome(RED, str(len(red)) + " of " + _tests(len(tests))
                       + " failed. " + _cut(red[0].get("name") or "")
                       + (": " + why if why else ""), why, _counted(held))
    if unloaded is not None:
        why = _why(unloaded)
        return Outcome(LOAD, file + " did not load, so no test in it ran"
                       + (": " + why if why else ""), why,
                       at=tuple(dict.fromkeys(NAMED.findall(
                           unloaded.find("failure").text or ""))))
    if not held:
        there = sorted({_rel(c.get("classname") or "")
                        for c in root.iter("testcase")})
        return Outcome(NONE, ended + ", but no test of " + file + " is in the"
                       " results" + (", which hold " + _cut(", ".join(there))
                                     if there else ""), cases={})
    if dead:
        return Outcome(NONE, ended + ", but " + _died(file, dead))
    threw = _threw(file, setups[0]) if setups else ""
    if not tests:
        return Outcome(NONE, ended + ", but no test ran: " + (
            threw or file + " has " + str(skipped) + ", all skipped"),
            skipped=0 if threw else skipped)
    if exit == 0:
        return Outcome(GREEN, _tests(len(tests)) + " ran, none failed" + (
            ", " + str(skipped) + " skipped" if skipped else ""),
            cases=_counted(held))
    return Outcome(STRAY, ended + ", but the " + _tests(len(tests)) + " that"
                   " ran passed: " + (threw or _outside(root, file)))


def whole(suite, exit, results, console="", files=(), left=None, loose=(),
          idle=None):
    """-> the Outcome of a run of every file of `suite`, read as `outcome`
    reads one, `at` the ones of `files`, the suite's test files in the place,
    that no case in the results is of. with `left`, the files that were left
    out as the run started, any other one left out is no GREEN, but for the
    ones of `loose`, which may hold no test. with `idle`, the files each test
    of was skipped then, any other one that is so now is no GREEN either; a
    file of one list may be on the other now. RED for a test that failed in any
    file, LOAD for a file that did not load, REFUSED for one vitest does
    not take, NONE for a run in which no test ran, or none of a file it names,
    STRAY for an exit no test accounts for. GREEN needs a test that ran and
    the exit 0."""
    ended = "exit " + str(exit)
    root, broke = _read(exit, results, console, suite.folder)
    if broke is not None:
        return broke
    red, unread, threw, ran, skipped, n = [], [], [], 0, 0, 0
    barred, lacking, off_whole = [], [], []
    found = _by_file(root)
    there = {_key(f) for f, parts in found.items() if parts}
    absent = tuple(f for f in files if _key(f) not in there)
    for file, parts in found.items():
        if file == STRAYS:
            continue
        held, unloaded, setups, tests, off, refused, dead = _sorted(file,
                                                                    parts)
        barred += [file + REFUSES + refused] if refused else []
        lacking += [_died(file, dead)] if dead else [
            "no test of " + file + " is in the results"] \
            if not held and unloaded is None and not refused else []
        ran, skipped, n = ran + len(tests), skipped + off, n + bool(tests)
        off_whole += [file] if off and not tests and not setups else []
        red += [(file, c) for c in tests if _failed(c)]
        unread += [(file, unloaded)] if unloaded is not None else []
        threw += [file + ": " + _threw(file, c) for c in setups]
    lost = [f + " did not load: " + _why(c) for f, c in unread]
    kept = {"at": absent, "idle": tuple(off_whole), "skipped": skipped,
            "failed": tuple(dict.fromkeys(f for f, _ in red + unread))}
    if red:
        said = [f + ": " + _cut(c.get("name") or "") + ": " + _why(c)
                for f, c in red]
        return Outcome(RED, ended + ": " + str(len(red)) + " of "
                       + _tests(ran) + " failed. " + _first(said + lost
                                                            + barred),
                       _why(red[0][1]), **kept)
    if unread:
        return Outcome(LOAD, ended + ": " + _first(lost + barred),
                       _why(unread[0][1]), **kept)
    if barred:
        return Outcome(REFUSED, ended + ": " + _first(barred))
    if lacking:
        return Outcome(NONE, ended + ", but not every file ran: "
                       + _first(lacking))
    if not ran:
        return Outcome(NONE, ended + ", but no test ran: " + (
            _first(threw) if threw else str(skipped) + ", all skipped"
            if skipped else "the results file holds none"))
    if exit == 0:
        known = {_key(f) for f in tuple(left or ()) + tuple(idle or ())}
        gone = [f for f in off_whole if idle is not None
                and _key(f) not in known]
        beside = [f for f in absent if f in loose and _key(f) not in known]
        new = [f for f in absent if left is not None and _key(f) not in known
               and f not in beside]
        old = [f for f in absent if f not in beside]
        said = _tests(ran) + " ran in " + str(n) + " file" + (
            "" if n == 1 else "s") + ", none failed" + (
            ", " + str(skipped) + " skipped" if skipped else "") + (
            " (every test of " + _first(off_whole) + ")"
            if off_whole and not gone else "")
        if gone and not new:
            return Outcome(NONE, ended + ", but not every file ran: every test"
                           " of " + _first(gone) + " is skipped, which is new"
                           " since the run started. the rest: " + said, **kept)
        if new:
            return Outcome(NONE, ended + ", but not every file ran: "
                           + _first(new) + (" is a test file"
                                            if len(new) == 1 else
                                            " are test files")
                           + " of this suite (files:) and no test of "
                           + ("it" if len(new) == 1 else "them") + " is in the"
                           " results. a vitest or vite config that leaves "
                           + ("it" if len(new) == 1 else "them") + " out does"
                           " that. the rest: " + said, **kept)
        return Outcome(GREEN, ended + ": " + said + (
            ". not run, as when the run started: " + _first(old)
            if old and left is not None else
            ". not run, with no test of " + ("it" if len(old) == 1 else "them")
            + " in the results: " + _first(old)
            if old and suite.when == END else "") + (
            ". added, named by files: and not as a test is, with no test in the"
            " results: " + _first(beside) if beside else ""), **kept)
    return Outcome(STRAY, ended + ", but the " + _tests(ran) + " that ran"
                   " passed: " + (_first(threw) or _outside(root, "")))


def _read(exit, results, console, folder=""):
    """-> (the root of the results file, None), or (None, BROKE and why)
    when nothing readable says what ran. a runner started in `folder` names
    its files from there, and they are given from the top of the place."""
    ended = "exit " + str(exit)
    if exit is None:
        return None, Outcome(BROKE, "the run did not end by itself, so its"
                                    " results are not read")
    root, why = _junit(results)
    if root is None:
        taken = why == NO_FILE and (exit == 0 or ELSEWHERE in (console or ""))
        return None, Outcome(BROKE, ended + " and " + why + ", so what ran is"
                             " not known" + (". " + TAKEN if taken else "")
                             + _spoken(console))
    if exit == 0 and root.find(".//failure") is not None:
        return None, Outcome(BROKE, ended + ", but the results file holds a"
                             " failure: the two are not of one run, or"
                             " something changed the exit")
    if folder:
        _from_top(root, folder)
    return root, None


def _from_top(root, folder):
    def up(file):
        return _rel(posixpath.join(folder, _rel(file)))

    for part in root.iter("testsuite"):
        if part.get("name") and part.get("name") != STRAYS:
            part.set("name", up(part.get("name")))
        for c in part.findall("testcase"):
            file = c.get("classname")
            if not file or file == STRAYS:
                continue
            # a file that did not load is a case by the file's own name
            if _rel(c.get("name") or "") == _rel(file):
                c.set("name", up(file))
            c.set("classname", up(file))


def _by_file(root):
    """-> {test file: [(its cases in one testsuite, whether its process was
    killed) for each that has any]}, [] for a file whose testsuite is
    empty."""
    out = {}
    for part in root.iter("testsuite"):
        own = {}
        for c in part.findall("testcase"):
            own.setdefault(_rel(c.get("classname") or ""), []).append(c)
        if not own and part.get("name"):
            out.setdefault(_rel(part.get("name")), [])
        for file, cases in own.items():
            out.setdefault(file, []).append((cases, _never_ended(part,
                                                                    cases)))
    return out


def _never_ended(part, cases):
    """whether the process of a testsuite was killed before its tests ended.
    vitest writes each of them then as it writes one that passed, and the
    time of the testsuite is all that tells: 0, where one that ran to its end
    took more. a test that ended before the kill has a time of its own."""
    ran = [c for c in cases if c.find("skipped") is None]
    return bool(ran) and not any(_failed(c) for c in ran) \
        and _nought(part.get("time"))


def _nought(time):
    try:
        return float(time) == 0
    except (TypeError, ValueError):
        return False


def _died(file, tests):
    return ("the process of " + file + " ended before its tests did ("
            + _tests(tests) + (" is" if tests == 1 else " are") + " written,"
            " and the time of the file is 0)")


def _sorted(file, parts):
    """-> (the cases of `file`, the one that says it did not load or None,
    the failing ones that are a hook of a describe or of the file, the ones
    that are a test that ran, how many were skipped, why vitest refuses the
    file or "", how many are written of a testsuite that was killed)."""
    held, killed, unloaded = [], [], None
    for own, cut in parts:
        if len(own) == 1 and _failed(own[0]) \
                and _rel(own[0].get("name") or "") == file:
            unloaded = own[0]
        elif cut:
            killed += [c for c in own if c.find("skipped") is None]
            held += [c for c in own if c.find("skipped") is not None]
        else:
            held += own
    blocks = _describes(held)
    setups, tests, skipped, refused = [], [], 0, ""
    for c in held + ([unloaded] if unloaded is not None else []):
        name = c.get("name") or ""
        if c.find("skipped") is not None:
            skipped += 1
        elif _refusal(c):
            refused = refused or _refusal(c)
        elif c is unloaded:
            continue
        elif _failed(c) and (name in blocks or _rel(name) == file):
            setups.append(c)
        else:
            tests.append(c)
    return held + killed, None if refused else unloaded, setups, tests, \
        skipped, refused, len(killed)


def configs(found, place):
    """-> whether a path is a config or a setup file of the declared suites'
    runner, None for no suite."""
    return (lambda path: bool(CONFIG.search(_rel(path)))
            or any(is_setup(path, s.at(place)) for s in found)) \
        if found else None


def is_setup(path, place):
    """whether `path` is a file run before every test file: one named as a
    setup is, or one a config at the top of `place` names as one."""
    path = _rel(path)
    return bool(SETUP.search(path)) or any(
        path == s or path.endswith("/" + s) for s in setups_named(place))


def setups_named(place):
    """-> the paths the vitest and vite configs at the top of `place` give as
    setupFiles or globalSetup in so many words, from `place`."""
    out = []
    try:
        found = sorted(p for p in Path(place).iterdir()
                       if CONFIG.search(p.name))
        for p in found:
            for block in SETUPS.findall(p.read_text(encoding="utf-8",
                                                    errors="replace")):
                out += [_rel(s) for s in re.findall(r"""["'`]([^"'`]+)["'`]""",
                                                    block)]
    except OSError:
        pass
    return out


def _counted(cases):
    out = {}
    for c in cases:
        n = out.setdefault(c.get("name") or "", [0, 0, 0])
        n[2 if c.find("skipped") is not None else 1 if _failed(c) else 0] += 1
    return out


def _refusal(case):
    """-> what to do about a failure that is vitest refusing the file, ""
    for any other."""
    if not _failed(case) or AT in (case.find("failure").text or ""):
        return ""
    said = _why(case)
    said = said[len("Error: "):] if said.startswith("Error: ") else said
    for pattern, todo in REFUSALS:
        m = pattern.match(said)
        if m:
            return todo.format(*m.groups())
    return ""


def _threw(file, case):
    name = case.get("name") or ""
    return ("a beforeAll or afterAll of the file threw: "
            if _rel(name) == file else "a beforeAll or afterAll of "
            + _cut(name) + " threw, or a test of that name failed: ") \
        + _why(case)


def _first(said, most=3):
    return "; ".join(said[:most]) + (
        "; and " + str(len(said) - most) + " more" if len(said) > most else "")


def _junit(path):
    """-> (the root of the junit file at `path`, ""), or (None, why)."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except (OSError, TypeError):
        return None, NO_FILE
    unread = "a results file that does not read as one"
    try:
        # decoded here: a declaration of another encoding would hide the
        # doctype from the check under it
        text = raw.decode("utf-8-sig")
        # an entity is declared nowhere else, and expanding them has no bound
        if text.startswith("<!", PROLOG.match(text).end()):
            return None, unread
        root = ET.fromstring(text)
    except (ValueError, ET.ParseError):
        return None, unread
    if root.tag not in ("testsuites", "testsuite"):
        return None, unread
    return root, ""


def _slashed(path):
    return path.replace("\\", "/")


def _folder(said):
    return _slashed(said).removesuffix("/")


def _rel(path):
    return posixpath.normpath(_slashed(path))


def _key(path):
    """a path as the file system reads it: any case names the file on
    Windows."""
    return _rel(path).casefold() if os.name == "nt" else _rel(path)


def _failed(case):
    return case.find("failure") is not None


def _describes(cases):
    """-> the names the describes around `cases` may go by: each alone, and
    the whole path of the one that holds a test."""
    out = set()
    for c in cases:
        parts = (c.get("name") or "").split(WITHIN)[:-1]
        out.update(parts)
        out.add(WITHIN.join(parts))
    return out - {""}


def _outside(root, file):
    """-> what failed a run in which the tests of `file` passed."""
    for part in root.iter("testsuite"):
        if part.get("name") == STRAYS:
            for c in part.iter("testcase"):
                return "an error outside the tests: " + _cut(
                    c.get("name") or "")
    for c in root.iter("testcase"):
        if _failed(c) and _rel(c.get("classname") or "") != file:
            return "the run took in " + _cut(_rel(c.get("classname") or "")) \
                + " too, which failed"
    return ("an error outside the tests, as a promise nobody waited for"
            " gives, or a setting of the project")


def _why(case):
    """-> the first line of a failure. junit's `message` has its line ends
    read as spaces, so the text goes first."""
    failure = case.find("failure")
    return _cut(testread.first_line(testread.COLOUR.sub(
        "", failure.text or "")) or testread.COLOUR.sub(
            "", failure.get("message") or "").strip())


def _spoken(console):
    """-> the line of the runner's own output that says why, ready to follow
    the words before it, "" for none: the first that starts as an error does,
    else the last."""
    lines = [line.strip() for line in testread.COLOUR.sub(
        "", console or "").splitlines() if line.strip()]
    if not lines:
        return ""
    return ". the runner said: " + _cut(
        next((line for line in lines if SPOKE.match(line)), lines[-1]))


def _tests(n):
    return str(n) + (" test" if n == 1 else " tests")


def _cut(text):
    text = " ".join(text.splitlines())
    return text if len(text) <= LONGEST else \
        testlog.hidden(text)[:LONGEST] + "..."


@functools.lru_cache(maxsize=None)
def _glob(pattern):
    """-> `pattern` as a regex: `**/` any folders or none, `*` and `?` not a
    `/`, `{a,b}` either word, `[ab]` either letter, and `?(a|b)`, `@(a|b)`,
    `+(a|b)` and `*(a|b)` the words so many times; None for one that is not
    read here (`!(a)`, a bare group, a range in braces, one never closed)."""
    out, open_ = "", []
    for m in GLOB.finditer(pattern):
        part = m.group()
        if part == "**/":
            out += "(?:.*/)?"
        elif part in ("?(", "@(", "+(", "*("):
            out += "(?:"
            open_.append(")" + part[0].replace("@", ""))
        elif part == "{":
            out += "(?:"
            open_.append("}")
        elif part == "," and open_ and open_[-1] == "}" \
                or part == "|" and open_ and open_[-1] != "}":
            out += "|"
        elif part in ")}" and open_ and open_[-1][0] == part:
            out += ")" + open_.pop()[1:]
        elif part in ("!(", "(", ")", "}", "[", "..") and (
                part != ".." or open_):
            return None
        elif part.startswith("["):
            inner = part[1:-1].replace("\\", "\\\\").replace("[", r"\[")
            out += "(?!/)[" + ("^" + inner[1:] if inner[0] in "!^"
                               else inner) + "]"
        elif part.startswith("*"):
            out += ".*" if len(part) > 1 else "[^/]*"
        elif part == "?":
            out += "[^/]"
        else:
            out += re.escape(part)
    try:
        return None if open_ else re.compile(out + r"\Z")
    except re.error:
        return None


def _matches(globs, rel):
    """whether one of `globs` names `rel`; one not read here names none."""
    return any(r is not None and r.match(rel) for r in map(_glob, globs))


def any_name(pattern):
    """whether the last part of the glob `pattern` takes a file of any name,
    as `*.ts` does and `*.check.ts` does not, so that a match says nothing of
    what the file is."""
    name = pattern.rpartition("/")[2]
    last = _glob(name)
    return last is not None and any(last.match("q0q" + e) for e in (
        "", ".ts", ".tsx", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs",
        *(posixpath.splitext(p)[1] for p in _filled(name))))


def _no_tests(pattern):
    """-> a path for each way to fill the glob `pattern` in that a run takes
    for product code and not for a test (`snapshot.is_test`)."""
    from .snapshot import is_test

    return [p for p in _filled(pattern) if not is_test(p)]


def _filled(pattern):
    """-> a path for each way to fill the glob `pattern` in."""
    found = [pattern]
    while any("{" in p and re.search(r"\{[^{}]*\}", p) for p in found):
        found = [p[:m.start()] + w + p[m.end():] if m else p
                 for p in found for m in [re.search(r"\{([^{}]*)\}", p)]
                 for w in (m.group(1).split(",") if m else [""])]
    out = []
    for p in found:
        p = re.sub(r"\?\([^()]*\)", "", p)
        p = re.sub(r"[@+*]\(([^()|]*)[^()]*\)", r"\1", p)
        p = re.sub(r"\[[!^]?([^\]])[^\]]*\]", r"\1", p)
        # any extension: a runner of js tests takes no other
        p = re.sub(r"\.\*+$", ".ts", p)
        out.append(re.sub(r"\*+|\?", "a", p.replace("**/", "a/")))
    return out


def check(block):
    """-> the complaints on a `tests:` block, in its own order."""
    if not isinstance(block, list) or not block:
        return ["should be a list with a suite or more in it"]
    bad, many = [], len(block) > 1
    for n, said in enumerate(block, 1):
        if not isinstance(said, dict):
            bad.append("suite " + str(n) + " should be a mapping")
            continue
        of = said["name"] + ": " if _line(said.get("name")) else \
            "suite " + str(n) + ": " if many else ""
        bad.extend(of + b for b in _entry(said, many))
    if bad:
        return bad
    names = [s["name"] for s in block]
    bad = [str(names.count(name)) + " suites are named " + name
           + ". give each a name: of its own" for name in dict.fromkeys(names)
           if names.count(name) > 1]
    if bad:
        return bad
    found = [Suite(s) for s in block]
    for i, one in enumerate(found):
        for other in found[i + 1:]:
            file = next((f for g in one.files + other.files
                         for f in _filled(g) if _matches(one.files, f)
                         and _matches(other.files, f)), "")
            if file:
                bad.append(both(one, other, file))
    return bad


def both(one, other, file):
    """-> the complaint on a test file two suites name."""
    return one.name + " and " + other.name + " both name " + file \
        + " under files:, and a test file is of one suite. narrow the files:" \
        " of one of them"


def _entry(said, many):
    """-> the complaints on one suite, `many` whether another is beside it."""
    bad = []
    _name(bad, said)
    if said.get("run") is None:
        _runner(bad, said)
    else:
        if _words(bad, "run", said["run"], "is empty"):
            _start(bad, said["run"], "run")
        bad.extend(k + ": goes with a runner that writes results, and run: is"
                   " a command read by its exit. " + (
                       "write suite_timeout:, the seconds of the whole command"
                       if k == "timeout" else "say one of them")
                   for k in RUNNERS if said.get(k) is not None)
    if said.get("in") is not None and (
            not isinstance(said["in"], str)
            or _out_of_place(_folder(said["in"]))):
        bad.append("in: " + str(said["in"]) + " should be a folder by its path"
                   " from the top of the place, or left out for the top"
                   " itself")
    if said.get("files") is None:
        bad.append("needs files, the globs its test files match")
    elif _words(bad, "files", said["files"], "names no file"):
        globs = [_slashed(g) for g in said["files"]]
        bad.extend("files: " + g + " should be a glob from the top of the"
                   " place" for g in globs if _out_of_place(g))
        bad.extend("files: " + g + " also names files that are product code"
                   " here, as " + p + " would be, so a tests step would fail"
                   " for writing one. a test file's name ends in .test.ts or"
                   " .spec.ts (or .js, .tsx and so on), or a folder over it"
                   " is test, tests or __tests__, or ends in .Tests or"
                   " .UnitTests"
                   for g in globs if not _out_of_place(g)
                   for p in _no_tests(g)[:1])
        bad.extend("files: " + g + " is not read here, so which suite a test"
                   " file is of could not be told. write it with " + READ_AS
                   for g in globs if many and _glob(g) is None)
    if said.get("guards") is not None and _words(
            bad, "guards", said["guards"], "names no file"):
        for g in map(_slashed, said["guards"]):
            if _out_of_place(g):
                bad.append("guards: " + g + " should be a glob from the top of"
                           " the place")
            elif _glob(g) is None:
                bad.append("guards: " + g + " is not read here. write it with "
                           + READ_AS)
    if said.get("when") is not None and said["when"] not in (STEP, END):
        bad.append("when: should be step (after each step that changes code,"
                   " as when it is left out) or end (once, before the run"
                   " ends), not " + str(said["when"]))
    if said.get("label") is not None and not _line(said["label"]):
        bad.append("label should be one line of text")
    if said.get("run") is not None:
        said = {k: v for k, v in said.items() if k not in RUNNERS}
    elif said.get("start") is None:
        # with no runner: either, `run:` may be what is missing
        bad.extend(["needs start, the words that start the runner, as in "
                    + EXAMPLE] if said.get("runner") is not None else [])
    elif _words(bad, "start", said["start"], "is empty"):
        _start(bad, said["start"])
    for key in ("args", "suite_args"):
        if said.get(key) is not None and _words(bad, key, said[key], ""):
            _options(bad, key, said[key], said.get("runner"))
    if said.get("control") is not None and (
            not isinstance(said["control"], str)
            or _out_of_place(_slashed(said["control"]))):
        bad.append("control: " + str(said["control"]) + " should be a file by"
                   " its path from the top of the place")
    for key in ("timeout", "suite_timeout"):
        n = said.get(key)
        if n is not None and (isinstance(n, bool) or not isinstance(n, int)
                              or n < 1):
            bad.append(key + " should be a whole number of seconds")
    # yaml reads a bare `off` as false
    if said.get("replay") is not None and said["replay"] is not False \
            and said["replay"] != OFF:
        bad.append("replay: only off is there")
    bad.extend("unknown key " + str(k) for k in said if k not in KNOWN)
    return bad


def _line(value):
    return isinstance(value, str) and bool(value.strip()) \
        and len(value.splitlines()) == 1 \
        and not re.search(r"[\x00-\x1f\x7f]", value)


def _name(bad, said):
    if said.get("name") is None:
        bad.append("needs a name")
    elif not _line(said["name"]):
        bad.append("name should be one line of text")


def _runner(bad, said):
    named = said.get("runner")
    there = ", ".join(ADAPTERS)
    if named is None:
        bad.append("needs a runner, one of: " + there + ", or run:, a command"
                   " that ends in exit 0 when its tests pass")
    elif named == "pytest":
        bad.append("pytest is what a flow's gates start already. leave"
                   " `tests:` out")
    elif not isinstance(named, str) or named not in ADAPTERS:
        bad.append("no runner " + str(named) + ". there is: " + there)


def _words(bad, key, value, empty):
    """whether `value` is a list of strings to go on with; `empty` is what is
    said of an empty one, "" for one that may be."""
    if not isinstance(value, list):
        bad.append(key + " should be a list")
        return False
    if not value and empty:
        bad.append(key + " " + empty)
    wrong = [w for w in value if not isinstance(w, str)]
    bad.extend(key + ": " + str(w) + " should be str" for w in wrong)
    marked = [w for w in value if isinstance(w, str)
              and any(m in w for m in MARKS)]
    bad.extend(key + ": " + w + " is the runner's to fill in, so leave it out"
               for w in marked)
    blank = any(isinstance(w, str) and not w.strip() for w in value)
    if blank:
        bad.append(key + " holds an empty word")
    return not wrong and not marked and not blank


def _start(bad, words, key="start"):
    if not words:
        return
    name = PureWindowsPath(words[0]).name.lower()
    if name in SHIMS or name.endswith((".cmd", ".bat")):
        bad.append(key + ": " + words[0] + " is a .cmd file on Windows, which"
                   " reads the arguments a second time. start the runner"
                   " itself, as in " + EXAMPLE)


def plain(word):
    """-> the option a word gives, without its dashes, value and case:
    vitest takes `--output-file`, `--outputFile=x` and `--outputFile.junit`
    as one."""
    if not word.startswith("-"):
        return ""
    return re.split(r"[=.]", word.lstrip("-"))[0].replace("-", "").lower()


def _options(bad, key, words, runner):
    a = ADAPTERS.get(runner) if isinstance(runner, str) else None
    if a is None:
        return
    for w in words:
        # `-ut x` is `-u -t x`
        said = set(w[1:]) if re.match(r"-[a-z]{2,}$", w) else {plain(w)}
        if said & set(a.own):
            bad.append(key + ": " + w + " is agentweft's to say, so leave it"
                       " out")
        elif said & set(a.less):
            bad.append(key + ": " + w + " makes a green run mean less than"
                       " that every test passed, so leave it out")


def _out_of_place(path):
    from agentweft.orchestrate import project

    return project.out_of_shape(path)
