"""what an end says was done, read from the run's handoff, each line as the
word of the one who said it. it never says a defect is fixed: nothing here is
the runner's word for that."""
import re

from agentweft.runner import front

DONE = "what was done:"
CHANGED = re.compile(r"^- (.+?:\d+) changed by the operator's answer of"
                     r" [\d: -]+: (was .*)$")
# a line of the spec that still says what a ruling left or a step was refused
KEPT = re.compile(r"^- \S+:\d+(?:: \S+ changed it and it was put back\.|: a"
                  r" question of | was not changed, though )")
WROTE = re.compile(r"^tests: added (\d+) .*? / added (\d+) in new files"
                   r" / changed (\d+) the run started with")
TESTED = re.compile(r"^- .+?: (?:PASS|FAIL) (start-tests\b|(?:command|project)"
                    r" - .*test)")
NAMED = re.compile(r"^- ([^\s:]+::.+?): \w[\w ]* without the fix\b")
GONE = re.compile(r"gone from the place|no longer runs?,")
NAMES_MOST = 5


def said(parts):
    """-> the building step's first DID line, marked as its word; none when
    the head left it out or cut it."""
    m = re.search(r"^(?!- )(.+) did:\n- (.+)$", "\n".join(
        parts.get("## why") or []), re.M)
    return ["- " + m.group(1) + " says: " + m.group(2)] if m and not m.group(
        2).endswith(("...", front.REST)) else []


def spec(parts):
    out = ["  " + m.group(1) + " " + m.group(2) for m in map(
        CHANGED.match, parts.get("## product gaps") or []) if m]
    return ["- the spec changed where the operator's answer lets it:"] \
        + out if out else []


def kept(parts):
    """-> each spec line the head says was left as it was, with how it is
    opened: the operator must know of those."""
    return [l for l in parts.get("## product gaps") or [] if KEPT.match(l)]


def tests(parts, lines):
    """-> the last line each gate that ran tests printed, whole and never
    added up (one counts cases, another functions), then how many tests the
    run added and changed, a few by name where the record names them all."""
    last = {}
    for l in filter(TESTED.match, lines):
        gate = TESTED.match(l).group(1).partition(" - ")[0]
        # two suites may each have a command gate, so its command counts too
        gate += "" if gate == "start-tests" else l.rpartition(" (")[2]
        last.pop(gate, None)
        last[gate] = "- the runner says: " + l[2:]
    wrote = next(filter(None, map(WROTE.match, parts[""])), None)
    if not wrote:
        return list(last.values())
    old, new, changed = map(int, wrote.groups())
    names = set(m.group(1) for m in map(NAMED.match, lines) if m)
    return list(last.values()) + ["- tests this run added: %d, changed: %d" % (
        old + new, changed) + (" (" + ", ".join(sorted(names)) + ")" if
                               0 < len(names) == old + new + changed
                               <= NAMES_MOST else "")]


def own(parts):
    """-> the line on what agentweft itself wrote in the project, in the
    head's own words: the changed section lists an earlier run's too."""
    from agentweft.runner import summary

    found = next(filter(None, map(summary.OWN_SAID.search, parts[""])), None)
    return ["- also changed in the project: " + found.group()[
        len(summary.OWN_FILES):]] if found else []


def shows(record):
    """-> the first command the record gives to see it by hand, none where
    it says that its test is gone or no longer runs."""
    below = record.partition("\n## see the fix by hand\n")[2].partition(
        "\n## ")[0]
    return [] if GONE.search(below) else [
        "- to see it: " + l.strip() for l in below.split("\n")
        if l.startswith("    ")][:1]


def block(parts, record, completed):
    """-> the lines under DONE, [] for none; the tests and the command are
    for a run that got through alone: a stop may stand on a test gone red."""
    lines = record.split("\n")
    ran, how = (tests(parts, lines), shows(record)) if completed else ([], [])
    out = said(parts) + spec(parts) + ran + own(parts) + how
    return [DONE] + out if out else []


TICKET = re.compile(r"; ticket (F-\d+)(?= \()")
INNER = re.compile(r"; (?:a step says it in other words too, kept in the"
                   r" ticket|same user flow, as a program reads it: [^;]*?"
                   r"(?=;| \([^()]*\)$))")


BESIDE = "- beside the request, ticket "


def beside(line):
    """-> a defect left beside the request, led by its ticket."""
    m = TICKET.search(line)
    return BESIDE + m.group(1) + ": " + INNER.sub(
        "", TICKET.sub("", line))[2:] if m else line


def same(decision, lines):
    """whether the finding a lead's `decision` line rules on is one of
    `lines`, word for word, as left `beside` the request: what was decided is
    said there too. any other line on it says nothing of the decision."""
    asked = re.sub(r" \(found by [^()]*\)$", "", decision.partition(": ")[2])
    return bool(asked) and any(
        l.startswith(BESIDE) and l.partition(": ")[2].startswith(
            (asked + "; ", asked + " (")) for l in lines)
