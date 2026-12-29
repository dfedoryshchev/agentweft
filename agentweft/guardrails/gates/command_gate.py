import re
import subprocess
import tempfile
from pathlib import Path

from agentweft.guardrails import hostfault, suitegates, testlog
from agentweft.guardrails.testread import (COLOUR, COUNTED, closing,
                                           closing_tally)
from agentweft.mcp import preflight

from .base import (RUNS_NOTHING, Gate, captured, fresh_python, not_found,
                   register)

QUOTE = 160
# pytest draws its section rules to the terminal's width, one column less on
# windows. redrawn as it draws them with no terminal, not shorter: a short rule
# lets the line above it into the cut, a path in the machine's own separator
WIDTH = 80
TITLED_RULE = re.compile(r"(?m)^([=_-])\1{2,} (\S.*?) \1{2,}(?=\r?$)")
BARE_RULE = re.compile(r"(?m)^([=_-])\1{9,}(?=\r?$)")


def drawn(m):
    sep = m.group(1)
    if m.re is BARE_RULE:
        return sep * WIDTH
    title = m.group(2)
    n = max((WIDTH - len(title) - 2) // 2, 1)
    line = sep * n + " " + title + " " + sep * n
    return line + sep if len(line) < WIDTH else line


def tail(output, limit=QUOTE):
    """-> the end of `output` in at most `limit` characters, from the start of
    the oldest line that fits whole, or from a word in the first half of the
    cut when the last line alone is longer, else the cut as it falls. a
    section rule is redrawn `WIDTH` wide first, and what a record hides is
    hidden first: a cut through a url leaves the end of its password with
    nothing to know it by."""
    text = BARE_RULE.sub(drawn, TITLED_RULE.sub(
        drawn, testlog.hidden(output))).strip()
    if len(text) <= limit:
        return text
    cut = text[-limit:]
    if text[-limit - 1] == "\n":
        return cut.lstrip("\r\n")
    at = cut.find("\n")
    if at != -1 and cut[at + 1:].strip():
        return cut[at + 1:].lstrip("\r\n")
    at = cut.find(" ")
    if at != -1 and at < limit // 2:
        return cut[at + 1:]
    return cut


@register
class CommandGate(Gate):
    """run something and look at the exit code.

    this is the one that matters. anything with a cli is now a check without
    me writing an adapter for it: a linter, a spell checker, a test runner,
    whatever i have not thought of.

    with a `cold:` block it can also pick which command. `command` is the long
    one and runs unless the run's risk map says otherwise: when the step names
    at least one file and none of them is at the threshold, `cold`'s own
    command runs instead. no ranking, or a step that names nothing, is no
    evidence the change is small, so it gets the long one.
    """

    name = "command"
    options = ("command", "expect", "timeout", "cold")

    def pick(self, text):
        """-> (argv, why), argv None when `cold` cannot be run."""
        cold = self.opts.get("cold")
        if not cold:
            return self.opts.get("command"), ""
        if not isinstance(cold, dict) or not cold.get("command"):
            return None, "cold needs a command of its own"
        threshold = float(cold.get("threshold", preflight.DEFAULT_THRESHOLD))
        if not preflight.parse_ranking(self.ranking):
            return self.opts.get("command"), "no risk map, so the long command"
        if not preflight.files_mentioned(text):
            return self.opts.get("command"), "names no file, so the long command"
        hot = preflight.check(text, self.ranking, threshold=threshold)
        if hot:
            return self.opts.get("command"), (
                ", ".join(p + " at " + str(s) for p, s in hot)
                + ", so the long command")
        return cold["command"], ("nothing it touches is at " + str(threshold)
                                 + ", so the short command")

    def odd_option(self):
        """-> what is wrong with the options that are numbers, "" for
        nothing: said on the gate, not raised once the step is paid for."""
        cold = self.opts.get("cold")
        cold = cold if isinstance(cold, dict) else {}
        for name, value, kind in (
                ("expect", self.opts.get("expect", 0), int),
                ("timeout", self.opts.get("timeout", 60), int),
                ("cold: threshold", cold.get("threshold", 0), float)):
            try:
                kind(value)
            except (TypeError, ValueError, OverflowError):
                return name + ": " + repr(value) + " is not a number"
        return ""

    def run(self, text):
        if not self.opts.get("command"):
            return self.broke("no command")
        odd = self.odd_option()
        if odd:
            return self.broke(odd)
        cmd, why = self.pick(text)
        if cmd is None:
            return self.broke(why)
        want = int(self.opts.get("expect", 0))
        if suitegates.of(cmd) and want == 0:
            return suitegates.every(self, cmd.suite,
                                    " (" + why + ")" if why else "")
        if isinstance(cmd, list):
            # yaml reads a bare 4 as a number. a 3.10 it reads as 3.1, so one
            # with a point is refused and not guessed at
            cmd = [str(a) if type(a) is int else a for a in cmd]
        if isinstance(cmd, list) and not all(isinstance(a, str) for a in cmd):
            return self.broke("command: " + repr(cmd)
                              + " should be a list of words")

        from agentweft.runner import tree

        # a child still holding the file on windows must not turn the
        # verdict into an error
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True,
                                         dir=tree.scratch()) as at:
            tmp = Path(at) / "output.md"
            tmp.write_text(text, encoding="utf-8")
            argv = [str(tmp) if a == "{file}" else a for a in cmd]

            said = (" (" + why + ")") if why else ""
            r = self.once(argv, want, said)
            fault = r.host
            if not fault:
                return r
            again = self.once(argv, want, said)
            if again.ok:
                again.detail = again.detail + " (run again: the first run" \
                    " failed on " + fault + ")"
                return again
            if again.host:
                return hostfault.held(again, "run " + argv[0], again.host)
            return again

    def once(self, argv, want, said):
        """-> what one run of `argv` shows. a fail whose every red is the
        host's own fault carries it as `host`, to be run again."""
        try:
            with fresh_python(where=self.where or ".") as env:
                r = captured(argv, subprocess.run, floor=True,
                             cwd=str(self.where) if self.where else None,
                             env=env,
                             timeout=int(self.opts.get("timeout", 60)))
        except FileNotFoundError as e:
            out = self.broke(not_found(argv[0], e))
            out.needs = argv[0]
            return out
        except OSError as e:
            out = self.broke("cannot start " + argv[0] + ": "
                             + (e.strerror or str(e)))
            out.host = hostfault.line(hostfault.named(e))
            out.needs = argv[0]
            return out
        except subprocess.TimeoutExpired:
            return self.could_not(False, "timed out",
                                  "could not finish: timed out after "
                                  + str(int(self.opts.get("timeout", 60)))
                                  + "s")

        if r.returncode == want:
            # the tally is on stdout, and only the end is read for it
            why = no_test_ran(argv, r.stderr + "\n" + r.stdout) \
                if want == 0 else ""
            if why:
                return self.observed("exit 0, but " + why + said)
            return self.ok("exit " + str(r.returncode) + said)
        # a test runner's verdict is at the end of what it prints
        out = self.fail("exit " + str(r.returncode) + ": "
                        + tail(r.stderr or r.stdout) + said)
        out.host = hostfault.of_run(r.stdout + "\n" + r.stderr)
        out.failing = red_named(r.stdout)
        return out


COLLECTED = re.compile(r"^=*\s*\d+ tests? collected in [\d.]+s\b")
NONE_RAN = re.compile(r"^=*\s*no tests ran in [\d.]+s\b")
NOT_RUN = {"skipped", "deselected", "warning", "warnings"}


def no_test_ran(argv, output, skips=True):
    """-> why an exit 0 of a pytest run shows no test ran, else "". an ini
    or plugin can add --co, --setup-plan or --setup-only, and pytest exits 0
    having only collected or planned the tests; a conftest can skip every
    test, and the closing tally then counts skips alone. `skips` False
    leaves that second case out. a command that itself asks to run nothing
    (RUNS_NOTHING) did what it was written for: ""."""
    from agentweft.guardrails.starttests import pytest_at

    at = pytest_at(argv)
    if at is None or any(str(a) in RUNS_NOTHING for a in argv[at + 1:]):
        return ""
    tally = closing_tally(output)
    if not tally:
        if any(NONE_RAN.match(line) or COLLECTED.match(line)
               for line in closing(output)):
            return "no test ran: pytest only collected or planned the tests"
        return ""
    kinds = set(re.findall(r"\d+ (\w+)", tally))
    if skips and kinds and kinds <= NOT_RUN:
        return "no test ran: pytest skipped every test it ran"
    return ""


SUMMARY = re.compile(r"^=+ short test summary info =+$")
RED_LINE = re.compile(r"^(FAILED|ERROR) (\S+)(?: - .*)?$")


def red_named(output):
    """-> the test ids a pytest run's short summary names FAILED or ERROR,
    in its order, when its lines are every red its closing count line
    counts (a test that failed and then broke in teardown is counted, and
    named, twice); None for no summary, no count line, a count it does not
    match, or no red at all. colour codes are taken out first."""
    lines = COLOUR.sub("", output or "").splitlines()
    named, seen, said = [], False, 0
    for line in lines:
        if SUMMARY.match(line.strip()):
            seen = True
            continue
        m = RED_LINE.match(line.strip()) if seen else None
        if m:
            said += 1
            if m.group(2) not in named:
                named.append(m.group(2))
        elif seen and line.strip().startswith(("FAILED ", "ERROR ")):
            # a red whose id is not read here (one with a space): a line a
            # test printed must not make up the count in its place
            return None
    counts = closing_tally(output)
    if not named or not counts:
        return None
    reds = sum(int(n) for n, _ in COUNTED.findall(counts))
    return named if reds == said else None
