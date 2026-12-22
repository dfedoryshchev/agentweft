"""what a test run says of each test, read from what pytest wrote.

two readings and no third. `read` takes every outcome of a run that wrote a
junit file from that file alone: its state from the element junit gives the
case (a `failure`, an `error`, a `skipped` of type `pytest.xfail` or any
other skip, else a pass), its phase from the same element (a failure is the
call's; an error says setup or teardown in the message pytest writes for
it; a case with no class is its module's collection), what it said from
junit's message. each case is placed on the id pytest gave the test by one
function (`place`), so a parameter id holding `::`, a space, ` - ` or a
bracket is read whole. `read_exit` is the reading of a run of one test that
wrote no results file: its state from the exit code, matched on the lines of
the plain console that name that id and no other.

the console never decides an outcome of a run that wrote a results file. a
test the place marks to fail that passes is a pass (junit writes it as one,
and no decision turns on it); a strict one that passes is a failure, as
pytest's exit says. a skipped test is kept as SKIPPED with its reason.

a test whose fixture pytest cannot find (`fixture_missing`) never ran, and
every gate reads that one way: an error in setup with pytest's own line
naming the fixture. a fixture that raised ran, and reads as a failure.
"""
import posixpath
import re
import xml.etree.ElementTree as ET
from collections import namedtuple

PASSED, FAILED, ERROR, XFAIL, SKIPPED = ("PASSED", "FAILED", "ERROR",
                                         "XFAIL", "SKIPPED")
RED = (FAILED, ERROR)
CALL, SETUP, TEARDOWN, COLLECTION = "call", "setup", "teardown", "collection"
READ_FROM = "results: junit alone, state and phase by its elements"
# the words pytest's junit writer puts before an error's reason, the one
# place a phase rides inside a field of the file
PHASES = ((SETUP, 'failed on setup with "'), (TEARDOWN,
                                              'failed on teardown with "'))
TEARDOWN_HEADER = re.compile(r"^_+ ERROR at teardown of .+ _+$", re.M)
ONE_ITEM = re.compile(r"^collected 1 item\b", re.M)
TORN = re.compile(r"^_+ ERROR at teardown of (.+?) _+$", re.M)
E_LINE = re.compile(r"^E\s+(.+)$", re.M)
NAMED = re.compile(r"^[A-Za-z_][\w.]*(?:Error|Exception)\b")
# pytest's junit writer keeps the colour codes of a traceback it formatted
# for a terminal, the escape byte written out as the text `#x1B`
COLOUR = re.compile(r"(?:\x1b|#x1B)\[[0-?]*[ -/]*[@-~]")
# each is matched against whatever a command printed, so no text may match two
# ways: a line of forty numbers held a repeat of repeats for hours
KIND = r"\d{1,9} (?:subtests )?[a-z]+"
TALLY = re.compile(r"^=*\s*(" + KIND + "(?:, " + KIND + r")*) in [\d.]+s\b")
TALLY_FROM = 1000000
COUNTED = re.compile(r"(\d+) (failed|errors?)\b")
NOT_FOUND = re.compile(r"^E?[^\S\n]*fixture '([^']+)' not found[^\S\n]*$",
                       re.M)
# what a gate does with a test that never ran for a fixture pytest could not
# find: until a run reads its would lines true, the verdict is not changed
OBSERVE, ENFORCE = "observe", "enforce"
SETUP_ERRORS = OBSERVE

Case = namedtuple("Case", "state phase said text")


def fixture_missing(case):
    """-> the fixture pytest could not find for a test that never ran, ""
    for any other outcome: an error in setup and pytest's own `fixture
    '<name>' not found` line, never the line alone (an assertion may say
    it)."""
    if case is None or (case.state, case.phase) != (ERROR, SETUP):
        return ""
    m = NOT_FOUND.search(case.said or "") or NOT_FOUND.search(case.text or "")
    return m.group(1) if m else ""


def never_ran(test, fixture):
    return test + " never ran: fixture '" + fixture + "' not found"


def enforced():
    return SETUP_ERRORS == ENFORCE


def dotted(rel):
    """-> the module a test file at `rel`, a path from the place, is named
    by in junit, as pytest names it."""
    rel = posixpath.normpath(rel.replace("\\", "/"))
    return re.sub(r"\.py$", "", rel.replace("/", "."))


def modules(files):
    """-> {junit module name: file} for the python files `files` (ids or
    files from the place) name."""
    mods = {}
    for f in files:
        rel = posixpath.normpath(f.partition("::")[0].replace("\\", "/"))
        if rel.endswith(".py"):
            mods[dotted(rel)] = rel
    return mods


def place(classname, name, files):
    """-> the id pytest gave the case junit names by `classname` and
    `name`, for a run of `files`: on the file whose module the classname
    names (the longest when one is inside another), its classes after it,
    then the name whole; a case with no class (a collection error or skip)
    on its module's file. a case on no file named keeps its junit names,
    which no id reads as."""
    mods = modules(files)
    if not classname:
        return mods.get(name, name)
    mod = next((m for m in sorted(mods, key=len, reverse=True)
                if classname == m or classname.startswith(m + ".")), None)
    if mod is None:
        return classname + "::" + name
    return "::".join([mods[mod]] + [c for c in classname[len(mod) + 1:]
                                     .split(".") if c] + [name])


def first_line(text):
    lines = (text or "").strip().splitlines()
    return lines[0].strip() if lines else ""


def case_of(element):
    """-> the Case one junit `testcase` element reads as. the first child
    that decides is read: a failed subtest writes two failures on one
    case. colour codes in its text and message are taken out."""
    for child in element:
        tag = child.tag
        message = COLOUR.sub("", child.get("message") or "")
        text = COLOUR.sub("", child.text or "")
        if tag == "failure":
            return Case(FAILED, CALL, first_line(message), text)
        if tag == "error":
            if not element.get("classname"):
                lines = [e.strip() for e in E_LINE.findall(text)]
                said = [e for e in lines if NAMED.match(e)][:1] or lines[:1] \
                    or [line for line in text.splitlines() if line.strip()][-1:]
                return Case(ERROR, COLLECTION, said[0].strip() if said
                            else "", text)
            phase, said = SETUP, message
            for which, head in PHASES:
                if message.startswith(head):
                    phase = which
                    said = message[len(head):]
                    if said.endswith('"'):
                        said = said[:-1]
            return Case(ERROR, phase, first_line(said), text)
        if tag == "skipped":
            if child.get("type") == "pytest.xfail":
                return Case(XFAIL, CALL, first_line(message), "")
            phase = CALL if element.get("classname") else COLLECTION
            return Case(SKIPPED, phase, first_line(message)
                        or first_line(text), text)
    return Case(PASSED, CALL, "", "")


def read(path, files):
    """-> {id: Case} from the junit file at `path` of a run of `files`, or
    None when it is not there, does not parse, or lists more tests than it
    counts. two cases of one id (a failure, then an error in teardown) read
    as the first red one."""
    try:
        root = ET.parse(str(path)).getroot()
    except (OSError, ET.ParseError):
        return None
    for suite in root.iter("testsuite"):
        # --setup-plan and --setup-only write each case with no outcome and
        # count none of them: those cases did not run. pytest counts a test
        # that failed and then broke in teardown once but writes it twice
        try:
            counted = int(suite.get("tests"))
        except (TypeError, ValueError):
            continue
        listed = {(c.get("classname"), c.get("name"))
                  for c in suite.findall("testcase")}
        if counted < len(listed):
            return None
    out = {}
    for element in root.iter("testcase"):
        test = place(element.get("classname") or "",
                     element.get("name") or "", files)
        case = case_of(element)
        if test in out and out[test].state in RED:
            continue
        out[test] = case
    return out


def of(found, test):
    """-> ([the Case of each id of `found` that ran `test`: the id, a
    parameter of it, or every test of a file], the collection error of its
    file or None)."""
    ran = cases(found, test)
    broken = found.get(_norm(test).partition("::")[0])
    if broken is not None and (broken.state, broken.phase) != (ERROR,
                                                               COLLECTION):
        broken = None
    return [c for _, c in ran], broken


def _norm(test):
    return posixpath.normpath(test.partition("::")[0].replace("\\", "/")) \
        + test[len(test.partition("::")[0]):]


def cases(found, test):
    """-> [(id, Case)] of each id of `found` that ran `test`, as `of` reads
    them."""
    test = _norm(test)
    rel = test.partition("::")[0]
    bare = "::" in test and "[" not in test.rpartition("::")[2]
    return [(t, c) for t, c in found.items() if t != rel and (
        t == test or bare and t.startswith(test + "[")
        or "::" not in test and t.startswith(test + "::"))]


def named(line, test):
    """-> what a console line after its state word says of `test` when it
    names it ("" for nothing): the id whole, then nothing or its ` - `
    message, a parameter of it, or a test of the file it names; None when
    it names another test. where the message starts inside such a line is
    read at the first ` - ` after a closed bracket or, with none, after the
    test's own name: an id that holds ` - ` itself may give a short one."""
    head = test
    if "::" not in test and line.startswith(test + "::") or (
            line.startswith(test + "[")
            and "[" not in test.rpartition("::")[2]):
        rest = line[len(test):]
        at = rest.find("] - ")
        if "[" in rest and at != -1:
            return rest[at + 4:].strip()
        at = rest.find(" - ")
        return rest[at + 3:].strip() if at != -1 and "[" not in rest else ""
    if line == head:
        return ""
    if line.startswith(head + " - "):
        return line[len(head) + 3:].strip()
    return None


def read_exit(returncode, stdout, test, expect=1, stderr=""):
    """-> the Case of `test` from a run of it that wrote no results file, or
    None when the run did not end as a test run does (an exit other than 0
    and `expect`, with no line naming the test or its file). the console is
    both streams, read with its colour codes taken out; the closing tally is
    looked for at the end of each apart, `stdout` first, so a long `stderr`
    never hides it. the state is the exit's; on
    `expect`, a summary line `ERROR <id>` makes it an error
    (setup, or teardown when pytest's header says so or, with no header,
    the run collected one item and its tally counts one pass and one error:
    a test whose setup broke never passed) unless a `FAILED <id>`
    line says the call failed too, and an `ERROR <its file>` line is its
    collection. a place whose `-r` option leaves those lines out prints no
    line naming any test: then pytest's closing tally is read, failed and no
    error being the call's and any error an error with no phase, but for
    one test whose call failed and whose teardown then broke, which is the
    call's (`torn_after_failing`). a red run
    whose console names it nowhere is FAILED with no phase: nothing says
    how. an exit 0 is a pass unless pytest's closing tally counts nothing
    passed and a skip or xfail: a skipped test exits 0 too, and with no
    tally (`-qq`) nothing says it was."""
    console = "\n".join(s for s in (stdout, stderr) if s)
    tallied = stdout if closing_tally(stdout) else stderr
    if returncode == 0:
        return Case(unran_green(tallied), CALL, "", console)
    console = COLOUR.sub("", console)
    failed = errored = collected = None
    listed = False
    tally = {kind.rstrip("s"): int(n)
             for n, kind in COUNTED.findall(closing_tally(tallied))}
    rel = test.partition("::")[0]
    for line in console.splitlines():
        line = line.strip()
        if line.startswith("FAILED ") and failed is None:
            listed = True
            failed = named(line[7:], test)
        elif line.startswith("ERROR "):
            listed = True
            if errored is None and "::" in test:
                errored = named(line[6:], test)
            if collected is None:
                collected = named(line[6:], rel)
    if returncode == expect and not listed:
        if tally.get("error"):
            if torn_after_failing(console, test, tallied):
                return Case(FAILED, CALL, "", console)
            return Case(ERROR, "", "", console)
        if tally.get("failed"):
            return Case(FAILED, CALL, "", console)
    if failed is not None:
        return Case(FAILED, CALL, failed, console)
    if errored is not None:
        phase = TEARDOWN if TEARDOWN_HEADER.search(console) \
            or ONE_ITEM.search(console) \
            and tally_of(tallied) == {"passed": 1, "error": 1} else SETUP
        return Case(ERROR, phase, errored, console)
    if collected is not None:
        return Case(ERROR, COLLECTION, collected, console)
    if returncode == expect:
        return Case(FAILED, "", "", console)
    return None


def closing(console):
    """-> the lines at the end of a console a closing line of pytest's is
    looked for in, colour codes and outer spaces off: those that start in
    its last `TALLY_FROM` characters."""
    text = console or ""
    if len(text) > TALLY_FROM:
        text = text[-TALLY_FROM:].partition("\n")[2]
    return [line.strip() for line in COLOUR.sub("", text).splitlines()]


def closing_tally(console):
    """-> the counts of the last tally line in the end of a console, as
    pytest wrote them (`1 failed, 2 passed`), "" for none."""
    return next((m.group(1) for m in map(TALLY.match, reversed(
        closing(console))) if m), "")


def tally_of(console):
    """-> {kind: count} of pytest's closing tally, its warnings and the
    subtests that passed left out, {} for none."""
    counts = {kind: int(n) for n, kind in
              re.findall(r"(\d+) (\w+)", closing_tally(console))}
    for kind in ("warning", "warnings", "subtests"):
        counts.pop(kind, None)
    return counts


def torn_after_failing(console, test, tallied=None):
    """-> True when a console with no short summary shows `test` alone, its
    call failed and its teardown then broke: the closing tally (of `tallied`,
    the stream that holds it, or else of the console) counts one failed and
    one error and nothing else, and the error is the teardown of `test` by
    its section header. the call's failure is the one a junit file records."""
    if tally_of(console if tallied is None else tallied) != {
            "failed": 1, "error": 1}:
        return False
    name = test.rpartition("::")[2]
    return any(m.group(1) == name or m.group(1).endswith("." + name)
               for m in TORN.finditer(console))


def unran_green(console):
    """-> the state an exit 0 reads as: SKIPPED or XFAIL when the closing
    tally counts that and no pass, else PASSED."""
    tally = {kind: int(n) for n, kind in
             re.findall(r"(\d+) (\w+)", closing_tally(console))}
    if tally.get("passed") or tally.get("xpassed"):
        return PASSED
    if tally.get("xfailed"):
        return XFAIL
    return SKIPPED if tally.get("skipped") else PASSED


def failed_in_call(returncode, stdout, test, stderr=""):
    """whether a run of `test` with no results file reads as that test
    failing in its call (exit 1, a `FAILED <id>` line): a missing fixture, a
    broken import, or a run whose console names the test nowhere, is not."""
    case = read_exit(returncode, stdout, test, stderr=stderr)
    return returncode == 1 and case is not None and case.state == FAILED \
        and case.phase == CALL
