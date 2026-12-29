"""the test suite a project declares, `tests:` in its project file.

    tests:
      - name: unit
        runner: vitest
        files: ["src/**/*.test.ts", "src/**/*.test.tsx"]
        start: [node, node_modules/vitest/vitest.mjs]

the project says how its runner starts, and the runner's adapter (ADAPTERS)
adds the words that run one file, the whole suite or a results file. `apply`
gives each gate of a flow written for pytest that command in place of its own,
once, as the run starts. the command is a list like any other that carries its
suite, so whatever reads it from the flow has both. with no `tests:` the flow
is handed back as it is.

what a gate makes of the run is not read here: it reads the exit code as it
does for any command it has no reader for.
"""
import copy
import re
import subprocess
from pathlib import PureWindowsPath

from . import starttests

TEST, RESULTS = "{test}", "{results}"
MARKS = (TEST, RESULTS, "{file}")
KNOWN = ("name", "runner", "files", "start", "args", "suite_args", "control",
         "timeout", "suite_timeout", "replay")
OFF = "off"
EXAMPLE = "[node, node_modules/vitest/vitest.mjs]"
# each of these is a .cmd file on Windows: its bare name does not start there,
# and with the extension cmd reads the arguments a second time
SHIMS = ("npx", "npm", "pnpm", "pnpx", "yarn", "bunx")


class Adapter(object):
    """the words one runner takes. `one` runs the file at TEST, `suite` every
    file, `results` writes junit to RESULTS, `always` goes on every run.
    `own` names the options only the adapter may give, plain (`plain`)."""

    def __init__(self, one, suite, results, always, own):
        self.one = one
        self.suite = suite
        self.results = results
        self.always = always
        self.own = own


ADAPTERS = {
    # vitest lets a stray `it.only` hide every other test outside CI
    "vitest": Adapter(
        one=["run", TEST], suite=["run"],
        results=["--reporter=junit", "--outputFile=" + RESULTS],
        always=["--allowOnly=false"],
        own=("reporter", "outputfile", "allowonly", "noallowonly", "watch",
             "w", "ui")),
}


class Suite(object):
    """one entry of `tests:`, checked."""

    def __init__(self, said):
        self.name = said["name"]
        self.runner = said["runner"]
        self.files = list(said["files"])
        self.start = list(said["start"])
        self.args = list(said.get("args") or [])
        self.suite_args = list(said.get("suite_args") or [])
        self.control = said.get("control")
        self.timeout = said.get("timeout")
        self.suite_timeout = said.get("suite_timeout")

    def command(self, one, results=False):
        """-> the Command for one file, or with `one` False for every file;
        with `results` it writes the runner's junit too."""
        a = ADAPTERS[self.runner]
        return Command(
            self.start + (a.one if one else a.suite)
            + (a.results if results else []) + a.always + self.args
            + ([] if one else self.suite_args), self)


class Command(list):
    """a gate's command that carries the Suite it runs."""

    def __init__(self, words=(), suite=None):
        super().__init__(words)
        self.suite = suite


def declared(held):
    """-> [Suite] the project file `held` (`project.Held`) names, [] for no
    file or none in it."""
    if held is None or held.text is None:
        return []
    return [Suite(said) for said in held.read().tests()]


def apply(fm, held):
    """-> `fm` with each command that starts pytest on a gate that runs one
    test or a suite made the declared suite's, `fm` itself when none is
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
                seconds = suite.timeout if one else suite.suite_timeout
                if seconds:
                    gate["timeout"] = seconds
            cold = gate.get("cold")
            if isinstance(cold, dict) and _pytests(cold.get("command")):
                cold["command"] = suite.command(TEST in cold["command"])
    return type(fm)(raw, off=fm.off)


def _pytests(cmd):
    return isinstance(cmd, (list, tuple)) and not isinstance(cmd, Command) \
        and starttests.pytest_at(cmd) is not None


def said(found):
    """-> the head's words on the declared suites, "" for none."""
    return "; ".join("tests: " + s.name + " on " + s.runner
                     for s in found) + "." if found else ""


def told(found):
    """-> what every step is told of the declared suite, "" for none."""
    if not found:
        return ""
    s = found[0]
    return ("\n\nTHIS PROJECT'S TESTS: " + s.runner + ". a test file matches "
            + ", ".join(s.files) + ". one file runs with `"
            + subprocess.list2cmdline(s.start) + " "
            + " ".join("<file>" if w == TEST else w
                       for w in ADAPTERS[s.runner].one)
            + (" " + subprocess.list2cmdline(s.args) if s.args else "")
            + "`. on the TEST line name the file alone. where the words above"
            " say pytest, a parametrize case or `file::name`, do the same"
            " thing in this runner. a file that imports a module not written"
            " yet does not load, and here that is red when the change adds"
            " the module.\n")


def unmatched(found, paths):
    """-> the globs of the declared suites when none of a suite's own names
    any of `paths`, test files from the place. a glob with a class or a group
    in it is the runner's own to read, so its suite is never named here."""
    out = []
    for s in found:
        read = [_glob(g) for g in s.files]
        if None not in read and not any(r.match(p) for r in read
                                        for p in paths):
            out.extend(s.files)
    return out


def _glob(pattern):
    """-> `pattern` as a regex: `**/` any folders or none, `*` and `?` not a
    `/`, `{a,b}` either word; None for one with a class or a group in it."""
    if re.search(r"[\[(]", pattern):
        return None
    out = ""
    for part in re.split(r"(\*\*/|\*+|\?|\{[^{}]*\})", pattern):
        if part == "**/":
            out += "(?:.*/)?"
        elif part.startswith("*"):
            out += ".*" if len(part) > 1 else "[^/]*"
        elif part == "?":
            out += "[^/]"
        elif part.startswith("{") and part.endswith("}"):
            out += "(?:" + "|".join(re.escape(w) for w
                                    in part[1:-1].split(",")) + ")"
        else:
            out += re.escape(part)
    return re.compile(out + r"\Z")


def check(block):
    """-> the complaints on a `tests:` block, in its own order."""
    if not isinstance(block, list) or not block:
        return ["should be a list with one suite in it"]
    if len(block) > 1:
        return [str(len(block)) + " suites are named, and a run reads one: "
                + ", ".join(str(s.get("name") if isinstance(s, dict) else s)
                            for s in block)]
    if not isinstance(block[0], dict):
        return ["suite 1 should be a mapping"]
    bad = []
    said = block[0]
    _name(bad, said)
    _runner(bad, said)
    if said.get("files") is None:
        bad.append("needs files, the globs its test files match")
    elif _words(bad, "files", said["files"], "names no file"):
        bad.extend("files: " + g + " should be a glob from the top of the"
                   " place" for g in said["files"] if _out_of_place(g))
    if said.get("start") is None:
        bad.append("needs start, the words that start the runner, as in "
                   + EXAMPLE)
    elif _words(bad, "start", said["start"], "is empty"):
        _start(bad, said["start"])
    for key in ("args", "suite_args"):
        if said.get(key) is not None and _words(bad, key, said[key], ""):
            _options(bad, key, said[key], said.get("runner"))
    if said.get("control") is not None and (
            not isinstance(said["control"], str)
            or _out_of_place(said["control"])):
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
    name = said.get("name")
    of = name + ": " if _line(name) else ""
    return [of + b for b in bad]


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
        bad.append("needs a runner, one of: " + there)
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


def _start(bad, words):
    if not words:
        return
    name = PureWindowsPath(words[0]).name.lower()
    if name in SHIMS or name.endswith((".cmd", ".bat")):
        bad.append("start: " + words[0] + " is a .cmd file on Windows, which"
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
    own = ADAPTERS[runner].own if isinstance(runner, str) \
        and runner in ADAPTERS else ()
    bad.extend(key + ": " + w + " is agentweft's to say, so leave it out"
               for w in words if plain(w) in own)


def _out_of_place(path):
    from agentweft.orchestrate import project

    return project.out_of_shape(path)
