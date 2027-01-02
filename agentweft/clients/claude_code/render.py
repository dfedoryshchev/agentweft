"""a result as Claude Code shows it. Claude Code shows a result's
structured half as JSON in the tool's box and hands its model that JSON in
place of the text, and folds a text result to its first three lines, so the
server sends this adapter's results as text (`ClaudeCode.folds`): the one
line, two blank lines, then what the session acts on. the box shows the one
line; the session reads the rest.

an end's `show` is the operator's view of it: the outcome line, what waits
on him, what he must know, read from the head's own sections, and the
handoff's path; the head stays in the run folder. a policed run's words come
after the data line, in a fence they cannot close (`ask.fenced`), never a
tag the markdown view would escape."""
import re

from agentweft.clients.notices import safe
from agentweft.guardrails import police
from agentweft.runner import front, stops, taskstate

from . import did
from .ask import fenced

LED = (front.LED, front.LED_HANDED, front.LED_DEPARTS)
LED_SO = front.LED_SO.split("{")[0]
DECIDED = LED + (front.LEAD_FIXED, front.ANSWERED)
UNWAITED = (front.STALE_LINE.split("{")[0], front.BROKEN_LINE,
            front.SPREAD.split("{")[0])
NOTES_MOST = 5
WAITS = "waits on you:"
KNOW = "to know:"
IN_HANDOFF = "more in the handoff"
UNANSWERED = "- unanswered when cancelled: "


def data_line(run):
    """-> the line said above a policed run's fenced words."""
    return police.UNTRUSTED + " from run " + str(run)


def handoff_of(result):
    said = result.get("handoff")
    if isinstance(said, dict):
        said = said.get("md")
    return said if isinstance(said, str) and said else None


def sections(head):
    """-> {a `## ` heading of `head`: its lines}, and the lines before the
    first heading under ""."""
    out, at = {"": []}, ""
    for line in (head or "").split("\n"):
        if line.startswith("## "):
            at = line
            out.setdefault(at, [])
        else:
            out[at].append(line)
    return out


def entries(lines):
    """-> each "- " item of `lines` with the indented lines under it."""
    out, at = [], None
    for line in lines:
        if line.startswith("- "):
            at = [line]
            out.append(at)
        elif at is not None and line.startswith("  ") and line.strip():
            at.append(line)
        else:
            at = None
    return out


def grouped(lines, labels):
    """-> the "- " items of `lines` under a label line that opens with one
    of `labels`, up to the next label line."""
    out, on = [], False
    for line in lines:
        if line and not line.startswith(" ") and not line.startswith("- "):
            on = any(line.startswith(l) for l in labels)
        elif on and line.startswith("- "):
            out.append(line)
    return out


CARRY = "  to carry on: "
NO_CARRY = "  nothing carries it on."
IN_THE_HANDOFF = "the command is in the handoff"


def command_of(parts):
    """-> the command the head's needs section carries the run on with, ""
    when the head holds none (a head cut before that section)."""
    from agentweft.runner import summary

    lines = parts.get(summary.NEEDS) or []
    if summary.CARRY_ON not in lines:
        return ""
    at = len(lines) - 1 - lines[::-1].index(summary.CARRY_ON)
    said = [l.strip() for l in lines[at + 1:] if l.startswith("  ")
            and l.strip()]
    return said[0] if said else ""


def carried(entry, parts):
    """-> `entry` with the stop's pointer to a section the view does not
    show said in the view itself: the command that carries the run on, once
    (where the entry's own recommendation already holds it, nothing more),
    or that nothing carries it on."""
    out = []
    command = command_of(parts)
    for line in entry:
        if line.strip() == front.DECLINED:
            out.append(NO_CARRY)
        elif line.strip() == front.CARRY:
            if not command:
                out.append(CARRY + IN_THE_HANDOFF)
            elif not any(command in l for l in entry):
                out.append(CARRY + command)
        else:
            out.append(line)
    return out


def waiting_on(parts):
    """-> the entries of the head's one decision that wait on the operator,
    each its lines: not the lead's own decisions, the operator's own
    answers, nor a line the run did not wait on."""
    out = []
    for e in entries(parts.get(front.OPEN[0]) or []):
        first = e[0]
        if first == front.NOTHING_WAITS or first.startswith(DECIDED) or \
                first.startswith((front.NOTHING_HOLDS,) + UNWAITED):
            continue
        out.append(carried(e, parts))
    return out


CUT = "..."
ITEM = re.compile(r"^\s*(?:- )?")


def clipped(line):
    """-> `line`, cut short by the head (`...` at its end), cut back to the
    last space outside a code span and a link, so no word, code span or
    link is cut through; a line with no such space keeps its cut, a code
    span it leaves open closed. a `[` the line never closes opens no link."""
    if not line.endswith(CUT):
        return line
    body = line[:-len(CUT)]
    spaces, inside, code, link, i = [], [], 0, 0, ITEM.match(body).end()
    while i < len(body):
        c = body[i]
        if c == "`":
            j = i
            while j < len(body) and body[j] == "`":
                j += 1
            code = 0 if code == j - i else code or j - i
            i = j
            continue
        if not code:
            if c == "[" and not link:
                link, inside = 1, []
            elif c == "]" and link == 1:
                link = 2 if body[i + 1:i + 2] == "(" else 0
            elif c == ")" and link == 2:
                link = 0
            elif c.isspace() and link < 2:
                (inside if link else spaces).append(i)
        i += 1
    if link == 1:
        spaces += inside
    if spaces:
        return body[:spaces[-1]].rstrip() + CUT
    return body + ("`" * code) + CUT


COUNTED = re.compile(r"^- \(\+(\d+) " + re.escape(front.MORE) + r"\)$")
REST = front.COUNTED
# the line forms a step writes for the runner: a line naming one is about
# the protocol, not the work, and stays in the handoff. SHARED words are also
# the work's own (HTTP OPTIONS, a merge CONFLICT), so one of them is the
# protocol's only as a form: `SIZE:` opening the line, or "the SIZE line"
SHARED = r"(?:OPTIONS|SIZE|CONFLICT|REFUSED)"
PROTOCOL = re.compile(r"\b(?:QUESTION|NEEDS|HANDOFF|RECOMMEND|DOUBTS|ASSUMED"
                      r"|CITES|DECIDED|ESCALATE|SETTLED BY|VERDICT|FAILS)\b"
                      r"|^- \W*" + SHARED + r":|\b" + SHARED
                      + r"\b(?: (?:and|or) " + SHARED + r"\b)* lines?\b")


def decided(parts, notes):
    """-> the lines of each decision the lead took in the run, in the head's
    own words: the question and what was decided, never what settled it. one
    on a defect that `notes`, the lines shown after it, hold is said there
    (`did.same`)."""
    out = []
    for e in entries(parts.get(front.OPEN[0]) or []):
        if e[0].startswith(LED) and not did.same(e[0], notes):
            out += [e[0]] + [l for l in e[1:] if l.startswith(LED_SO)]
    return out


PARTS_MOST = 3
PART_WIDTH = 120
MORE_PARTS = "- and %d more of the parts a step left, in the handoff"
PART = re.compile(r'(- ".*)(" - .* left it undone.*)')


def left_parts(parts):
    """-> a line for each part a step left that is observed only
    (`front.AS_LEFT`), as the head says it, a long part cut: PARTS_MOST of
    them, then one line counting the rest, the head's own count of what it
    left out added in."""
    out = []
    found = grouped(parts.get(front.OPEN[1]) or [], front.AS_LEFT)
    lines = [l for l in found if not COUNTED.match(l)]
    for line in lines[:PARTS_MOST]:
        m = PART.fullmatch(line)
        if m and len(m.group(1)) > PART_WIDTH:
            line = clipped(m.group(1)[:PART_WIDTH] + CUT) + m.group(2)
        out.append(line)
    more = len(lines) - len(out) + sum(
        int(COUNTED.match(l).group(1)) for l in found if COUNTED.match(l))
    return out + ([MORE_PARTS % more] if more else [])


def known(parts, first=()):
    """-> the head's lines the operator must know of, `first` before them:
    a defect left on the request's own path, a finding not settled, a spec
    line left as it was with how it is opened, the work left undone, a
    doubt, a test left red, a spec line or a check the run did not wait on,
    and last a defect found beside the request, by its ticket; at most
    NOTES_MOST, then one line after the last counting the rest, the head's
    own counts of what it left out added in, and the command that takes a
    ticket up last. only a doubt or a defect is ever
    taken for a line about the protocol: the work left undone holds the
    request's words, and a test left red the project's."""
    from agentweft.runner import leftred, summary

    noted = grouped(parts.get(front.OPEN[1]) or [], (front.DOUBTS_LEFT,
                                                      front.ONLY_FOUND))
    apart = grouped(parts.get(front.OPEN[1]) or [], (front.BESIDE_LEFT,
                                                      front.BESIDE_EARLIER))
    own = grouped(parts.get(front.OPEN[1]) or [], (front.OWN_LEFT,
                                                    front.UNSETTLED,
                                                    front.STAY))
    take_up = [l for l in own + noted + apart
               if l.startswith("- " + front.TAKE_UP)]
    own, noted, apart = ([l for l in lines if l not in take_up]
                         for lines in (own, noted, apart))
    said = [l for l in noted + apart
            if PROTOCOL.search(l) and not COUNTED.match(l)]
    out = list(first) + own + did.kept(parts)
    out += [l for l in (parts.get(front.LEFT) or []) if l.startswith("- ")]
    out += [l for l in noted if l not in said]
    out += grouped(parts.get(summary.NEEDS) or [], (leftred.LEFT_RED,
                                                    leftred.NAMED_RED))
    for e in entries(parts.get(front.OPEN[0]) or []):
        if e[0].startswith(UNWAITED):
            out.append(e[0])
    out += [did.beside(l) for l in apart if l not in said]
    more = len(said) + sum(int(COUNTED.match(l).group(1)) for l in out
                           if COUNTED.match(l)) + sum(
        int(REST.match(l).group(1)) for lines in parts.values()
        for l in lines if REST.match(l))
    out = [l.replace(front.MORE, IN_HANDOFF) for l in out
           if not COUNTED.match(l)]
    if len(out) > NOTES_MOST:
        more += len(out) - NOTES_MOST
        out = out[:NOTES_MOST]
    return out + (["- and %d %s" % (more, IN_HANDOFF)] if more else []) \
        + take_up


LEFT_THERE = "- left in the place, changed or new: "
SPENT = "- spent: "
CHANGED = re.compile(r"^changed: (\d+ files? \(.+?\))(?: \(and \d+ changed"
                     r" before the run\))?, \d+ commits? \(from git, below\)")
CUT_OFF = "- " + stops.outcome(stops.INTERRUPT)


def cancelled(parts, waits, unanswered, spent):
    """-> what the end of a cancelled run says before the head's own items:
    what it waited on, said unanswered where the run had asked it (a stop
    that was no question is said as the stop it was, and the cancel's own
    not at all), the files it left in the place as the head counts them, and
    what it cost."""
    out = [UNANSWERED + e[0][2:] if unanswered else e[0] for e in waits
           if unanswered or not e[0].startswith(CUT_OFF)]
    for line in parts[""]:
        if CHANGED.match(line):
            out.append(LEFT_THERE + CHANGED.match(line).group(1))
    return out + ([SPENT + spent] if spent else [])


def view(head, status=None, unanswered=True, spent="", record=""):
    """-> the blocks under an end's outcome line: what was done (`did.block`,
    read off `record`, the whole handoff, too), then what waits on the
    operator, then what he must know, the lead's decisions first and the
    parts a step left (`left_parts`) next, each its
    label and its lines, none when the head holds neither. a cancelled run
    waits on nothing: what it waited on and what it left are said after the
    lead's decisions (`cancelled`). the head's own last line, the command
    that takes the change home (`front.TAKE_HOME`), is a block of its own."""
    parts = sections(head)
    out = []
    waits = waiting_on(parts)
    if status == taskstate.CANCELLED:
        notes = known(parts, cancelled(parts, waits, unanswered, spent))
    else:
        done = did.block(parts, record or "", status == taskstate.COMPLETED)
        out += [done] if done else []
        if waits:
            out.append([WAITS] + [l for e in waits for l in e])
        notes = known(parts)
    notes = decided(parts, notes) + left_parts(parts) + notes
    if notes:
        out.append([KNOW] + notes)
    home = front.TAKE_HOME.split("{")[0]
    out += [[l] for lines in parts.values() for l in lines
            if l.startswith(home)][-1:]
    from agentweft.roles.names import named

    return [[clipped(named(l)) for l in block] for block in out]


def ended(result):
    """-> `show` for an end: the outcome line, `view` of the head, the line
    that the handoff's file is behind when it is (`result.handoff_late`), the
    handoff's path, each block apart by a blank line, so a markdown view
    never reads a label as part of the item above it; for a policed run the
    data line, then the outcome line and the view in one fence, then the
    path."""
    line = (result.get("said") or "").split("\n")[0] or result.get(
        "line") or ""
    seen = result["view"]
    blocks = [[line]] + view(result.get("head"), result.get("status"),
                             seen.get("unanswered", True), seen.get("spent"),
                             result.get("record"))
    body = safe("\n\n".join("\n".join(b) for b in blocks))
    if result.get("data_marked"):
        out = [data_line(result.get("run")) + "\n" + fenced(body)]
    else:
        out = [body]
    late = seen.get("handoff_late")
    if late:
        out.append(safe(late))
    path = handoff_of(result)
    if path:
        out.append("handoff: " + path)
    return "\n\n".join(out)


def waiting(result):
    """-> `show` for a question asked without the picker: `said`, the
    question as the run wrote it with its answers, fenced; the data line
    above it for a policed run."""
    said = result.get("said") or ""
    out = [data_line(result.get("run"))] if result.get("data_marked") else []
    return "\n".join(out + ([fenced(safe(said))] if said else []))


def render(result):
    """-> the Rendered for a Result. the structured half holds only what the
    session acts on: none for a working run (its one line says it all), the
    question's id beside the picker for a question asked with one, the
    question objects and `show` for one that is not, and `show` for an end,
    never the head."""
    seen = result["view"]
    kind = result.get("kind")
    out = {"run": seen.get("run"), "status": seen.get("status")}
    show = ""
    if kind == "working":
        if not seen.get("stopping"):
            return {"text": result["line"], "structured": None, "show": ""}
        out.update(progress=seen.get("progress"), stopping=seen["stopping"])
    elif kind == "asks":
        asks = seen.get("questions") or [{}]
        if (result.get("ask") or {}).get("route") == "picker":
            out["question"] = asks[0].get("id")
        else:
            show = waiting(result)
            out.update(questions=seen.get("questions"), show=show)
    else:
        show = ended(result)
        out["show"] = show
    return {"text": result["line"], "structured": out, "show": show}
