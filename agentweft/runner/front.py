"""the top of handoff.md: what a person reads by default, before the record.

the record below it is long and in the runner's order; this is in the
reader's. it opens with the outcome and one sentence and the suite, then the
one decision the run leaves (on a stop, the question it waits on or the stop
itself; first, any question of its own the lead decided, for the person to
overrule), then why (what the last working step did and what the steps
assumed), what was not done (on a stop, a plain line on what is left; then
what nobody verified and the doubts left as they are), and the spec lines an open question turns on. it is held to
MOST_LINES lines and BUDGET tokens, about four characters to a token: no
line of it is cut short, what the steps said goes in whole or not at all, and
one line at the end counts what is only in the full record below, by kind. what
the runner read, what waits on the person and the first doubt are never left
out for it, and a section with an item left out never reads `- none`.

a question asked seven times is one decision. questions are gathered from a
step's NEEDS and CONFLICT lines, from the QUESTION lines of its block (which
never stop the run), from doubts that are questions, from what
the investigator leaves to a person and from a spec or test change nobody
ruled on; two are the same when they cite the same spec line (`TASK.md:12`,
or a range holding it) or say the same thing once case, punctuation and the
cited line are taken out. each is printed once, with every role that raised
it and the recommendation and size the first of them gave. doubts are made
one the same way. a question a ruling on record answered is not open, nor
one a later step answered by a typed link (`summary.answered_by`).
"""
import re
from pathlib import Path

from agentweft.guardrails.redact import redact

from . import besides, handoff, stops, verbs

BUDGET = 900
CHARS_PER_TOKEN = 4
SUITE = "suite: "

SPEC_REF = re.compile(r"[\w./-]+\.md:\d+(?:-\d+)?")
WORD = re.compile(r"[a-z0-9]+")
MORE = "more in the full record below"
# the view's last line, with how many of each kind. no item, so no reader takes
# it for one of the group above it
COUNT = "(+{} " + MORE + ": {})"
# the same line, or one written before it named the kinds
COUNTED = re.compile(r"^\(\+(\d+) " + re.escape(MORE) + r"(?:: [^()]*)?\)$")
# the head's last line, for a run whose change is in no tree of the person's
TAKE_HOME = "take it home: agentweft patch {run}"
CARRY = ("what it needs from the operator and the command to carry on are"
         " under needs the operator, below.")
DECLINED = ("nothing carries it on; the step's reason is under needs the"
            " operator, below.")
# the causes whose stop says what to do whatever its reason; on any other a
# gate, a crash or a refusal is fixed by reading why, and the stop and its
# carry-on line are the decision
ADVISED = {stops.BUDGET: "raise the cap and carry on: {command}",
           stops.OUTAGE: "carry on as it is once the limit resets; nothing in"
                         " the run needs changing: {command}",
           stops.INTERRUPT: "carry on as it is; {at} runs again: {command}",
           stops.BLOCKED: "change the setting that blocked the prompt (a"
                          " prompt hook or a policy in the operator's own cli"
                          " settings), then carry on: {command}"}


def advice(stopped, command):
    """-> the recommendation a stop's cause gives, with the command that
    carries it on, "" for a cause that gives none or a run nothing carries
    on."""
    said = ADVISED.get((stopped or {}).get("cause"))
    if not said or not command:
        return ""
    return said.format(at=stopped["at"], command=command)


# the kinds a stopped run waits on: they lead the decisions, before any
# question that did not stop it
WAITS = ("needs", "conflict")

# the lines the view takes, its title and the line that counts the rest in,
# unless what is never left out takes more
MOST_LINES = 25
# the lines a change to the spec the retro proposes takes, once it is written
AFTER_RETRO = 2
ASSUMED = "assumed - tell me if wrong:"
NOT_TAKEN = "answers the runner did not take:"


def tokens(lines):
    return (len("\n".join(lines)) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN


def refs(*texts):
    """-> the spec lines the texts cite, `path.md:n`, first seen first."""
    out = []
    for text in texts:
        for ref in SPEC_REF.findall(text or ""):
            ref = ref[2:] if ref.startswith("./") else ref
            if ref not in out:
                out.append(ref)
    return out


def norm(text):
    """-> the words of `text` with the cited spec lines taken out, in lower
    case: what two lines that say the same thing have in common. a secret is
    read as hidden, as the record an earlier leg left has it."""
    return " ".join(WORD.findall(SPEC_REF.sub(
        " ", redact(text or "")).lower()))


def parts(item):
    """-> (text, recommendation, size) of a line that may carry
    `| recommend: <answer> | size: <cost>` after it."""
    bits = [b.strip() for b in (item or "").split("|")]
    text, rec, size = bits[0], "", ""
    for bit in bits[1:]:
        low = bit.lower()
        if low.startswith("recommendation:"):
            rec = bit[len("recommendation:"):].strip()
        elif low.startswith("recommend:"):
            rec = bit[len("recommend:"):].strip()
        elif low.startswith("size:"):
            size = bit[len("size:"):].strip()
        else:
            text = text + " | " + bit
    return text, rec, size


def point(role, text, cited=(), rec="", size="", options=(), kind="",
          by="", beside=None):
    """`by` names who the recommendation is from when it is not the role
    that raised the point; `beside` is (role, rec, size) of the asker's own
    recommendation, shown under it."""
    return {"role": role, "text": text, "refs": refs(text, *cited),
            "rec": rec or "", "size": size or "", "options": list(options),
            "kind": kind, "by": by, "beside": beside}


def is_question(text, rec=""):
    return bool(rec) or SPEC_REF.sub("", text).rstrip(" .()").endswith("?")


def clusters(points, by_line=True):
    """-> the points made one: a point joins the first cluster it shares a
    cited line with or says the same as, else starts its own. the same words
    about two different spec lines are two. the clusters holding what the run
    stopped on (a NEEDS or CONFLICT nobody answered) come first; the rest
    keep the order they were raised in. each keeps every wording it was
    given under `said`, so a question joined to another by its line is
    still on record. `count` is how many times the words were raised: a pass
    (a point's `at`) that says them on two of its lines raised them once.
    `by_line` False joins only on the words."""
    out = []
    for p in points:
        key = norm(p["text"])
        home = None
        for c in out:
            if by_line and shares(p["refs"], c["refs"]) \
                    or key in c["keys"] and same_lines(p, c):
                home = c
                break
        if home is None:
            home = {"text": p["text"], "roles": [], "count": 0, "refs": [],
                    "keys": [], "rec": "", "size": "", "options": [],
                    "kind": p["kind"], "said": [], "by": "", "beside": None,
                    "passes": []}
            out.append(home)
        if key == norm(home["text"]):
            asked = (p["role"], p.get("at"))
            if p.get("at") is None or asked not in home["passes"]:
                home["count"] += 1
            home["passes"].append(asked)
        if p["role"] not in home["roles"]:
            home["roles"].append(p["role"])
        home["refs"].extend(r for r in p["refs"] if r not in home["refs"])
        if key not in home["keys"]:
            home["keys"].append(key)
        if p["rec"] and not home["rec"]:
            home["rec"], home["size"] = p["rec"], p["size"]
            home["by"], home["beside"] = p.get("by", ""), p.get("beside")
        elif p["size"] and not home["size"] and not home["rec"]:
            home["size"] = p["size"]
        home["options"].extend(o for o in p["options"]
                               if o not in home["options"])
        home["kind"] = home["kind"] or p["kind"]
        wording(home["said"], p)
    return sorted(out, key=lambda c: c["kind"] not in WAITS)


def same_lines(p, c):
    """whether a point that says what cluster `c` says is about its line: it
    cites none, `c` cites none, or they share one."""
    return not p["refs"] or not c["refs"] or shares(p["refs"], c["refs"])


def shares(a, b):
    """whether two lists of cited spec lines share a line: `TASK.md:3` and
    `TASK.md:3-4` do."""
    return any(x == y or overlaps(x, y) for x in a for y in b)


def same(p, q):
    """whether points `p` and `q` are one question, as `clusters` joins
    them."""
    return shares(p["refs"], q["refs"]) or \
        norm(p["text"]) == norm(q["text"]) and same_lines(p, q)


def asked_point(question):
    """-> the question a stop wrote to question.md, as a point."""
    v = verbs.parse(question)
    return point("", parts(v.needs or v.conflict or question.strip())[0],
                 v.cites)


def wording(said, p):
    """add point `p` to `said`, the wordings of one cluster, as a role more
    on the wording it repeats or as a wording of its own."""
    for w in said:
        if norm(w["text"]) == norm(p["text"]) and same_lines(p, w):
            if p["role"] not in w["roles"]:
                w["roles"].append(p["role"])
            if p["rec"] and not w["rec"]:
                w["rec"], w["size"] = p["rec"], p["size"]
            w["options"].extend(o for o in p["options"]
                                if o not in w["options"])
            return
    said.append({"text": p["text"], "roles": [p["role"]], "refs": p["refs"],
                 "rec": p["rec"], "size": p["size"],
                 "options": list(p["options"])})


ESCALATED = re.compile(r"the flow's lead did not decide it: (\S+) escalated"
                       r" it: ")
SPAN = re.compile(r"^(.+):(\d+)(?:-(\d+))?$")


def overlaps(a, b):
    """whether two cited spec lines, `path.md:n` or `path.md:n-m`, share a
    line."""
    ma, mb = SPAN.match(a), SPAN.match(b)
    if not ma or not mb or ma.group(1) != mb.group(1):
        return False
    a1, b1 = int(ma.group(2)), int(mb.group(2))
    a2, b2 = int(ma.group(3) or a1), int(mb.group(3) or b1)
    return a1 <= b2 and b1 <= a2


def block_rec(p, cited):
    """-> (rec, size) of the first question in pass `p`'s block that cites
    a line `cited` cites too and recommends something, else ("", "")."""
    b = p["block"]
    if b.get("state") not in (handoff.PRESENT, handoff.PARTIAL):
        return "", ""
    for q in b.get("questions") or []:
        if q.get("recommend") and any(overlaps(r, c) for r in refs(
                q.get("question")) for c in cited):
            return q["recommend"], q.get("size") or ""
    return "", ""


REFUSED = re.compile(r"the flow's lead did not decide it: (\S+) did not settle"
                     r" what \S+ found: (.*?)\. so it is the operator's\.?\s*$",
                     re.S)


def lead_rec(said, passes):
    """-> (the lead's role, rec, size) when the lead escalated the question
    `said` and recommended an answer, else None: its own RECOMMEND, or the
    one its block gives the question it escalated. a lead's answer to what
    a step found that the runner did not hold is its recommendation too,
    as it wrote it, with the runner's reason: (role, rec, "", why)."""
    m = REFUSED.search(said or "")
    if m:
        mine = [p for p in passes if p["step"] == m.group(1)
                and p.get("answers")]
        if not mine:
            return None
        answers = mine[-1]["answers"]
        return (mine[-1]["role"], "; ".join(
            answers[n] for n in sorted(answers)), "",
            " ".join(m.group(2).split()))
    m = ESCALATED.search(said or "")
    if not m:
        return None
    mine = [p for p in passes if p["step"] == m.group(1)]
    if not mine:
        return None
    p = mine[-1]
    rec, size = p["verbs"].recommend, p["verbs"].size
    if not rec:
        b = p["block"]
        if b.get("state") in (handoff.PRESENT, handoff.PARTIAL):
            for q in b.get("questions") or []:
                if q.get("recommend"):
                    rec, size = q["recommend"], q.get("size")
                    break
    return (p["role"], rec, size or "") if rec else None


def stopped_on(stopped, asking=(), passes=()):
    """-> the question a stop waits on, as a point, None when the stop asked
    none. it is read from the question the stop wrote to question.md, so a
    park on a verdict, a refusal with no cite and a spec change request are
    asked as much as a NEEDS line is. `asking` is the passes of the step it
    stopped at and `passes` every pass of the run.

    the recommendation shown is the deciding role's: the lead's when the
    lead escalated the question with one, the asker's then shown beside it.
    a conflict's step that recommends in its block, on a question citing a
    line the conflict cites, has that recommendation shown."""
    said = (stopped or {}).get("question")
    if not said:
        return None
    v = verbs.parse(said)
    text, rec, size = parts(v.needs or said.strip())
    rec, size = rec or v.recommend or "", size or v.size or ""
    role = stopped["at"]
    kind = "conflict" if stopped["cause"] == stops.CONFLICT else "needs"
    if stopped.get("by"):
        # the runner asked it, after the step: the step's own block says
        # nothing on it
        return point(stopped["by"], text, v.cites, rec, size, v.options, kind)
    cited = refs(text, *v.cites)
    for p in asking:
        role = p["role"]
        rec, size = rec or p["verbs"].recommend, size or p["verbs"].size
        if kind == "conflict" and not rec:
            rec, size = block_rec(p, cited)
    led = lead_rec(said, passes)
    if led:
        beside = (role, rec, size) if rec else None
        by = led[0] + ", the flow's lead" + (
            "; the runner did not hold it: " + led[3] if len(led) > 3 else "")
        return point(role, text, v.cites, led[1], led[2], v.options, kind,
                     by=by, beside=beside)
    return point(role, text, v.cites, rec, size, v.options, kind)


def stopped_also(stopped, waits, asking=()):
    """-> the questions after the first of a stop that waits on several
    numbered ones (`lead.numbers`), as points beside `waits`, the first,
    each with the recommendation its step gave it. `asking` is the passes
    of the step it stopped at."""
    from . import lead

    said = (stopped or {}).get("question") or ""
    if not waits or not lead.numbers(said):
        return []
    every = (list(asking)[-1].get("asks") or []) if asking else []
    out = []
    for n, text in sorted(lead.parts(said).items())[1:]:
        v = verbs.parse(text)
        own = every[n - 1] if n <= len(every) else verbs.Verbs()
        out.append(point(waits["role"], parts(v.needs or text)[0], v.cites,
                         own.recommend, own.size, v.options, "needs"))
    return out


UNRECORDED = (", the flow's lead, on its own question; the run did not record"
              " it as decided")


def questions(passes, extra=(), asking=None, settled=()):
    """-> (the open questions as points, the ids of the doubts taken in
    as questions) from every pass, then `extra` points the runner adds.
    `asking` is the passes whose NEEDS / CONFLICT nobody has answered yet;
    None takes them from every pass. `settled` is the questions a ruling on
    record answered, as points: one of them asked again is not open, and a
    doubt that asks it is not a doubt either; one with an `until` is
    answered for the passes up to that place alone. each point a pass raised
    keeps the pass's place in `passes` under `at`; an `extra` point has none.
    a question of the flow's lead's own block, open here, has its
    recommendation said as the lead's on a question the run did not record
    as decided (UNRECORDED), whatever the recommendation says of itself."""
    out, taken = [], set()
    here = [None]

    def add(p):
        if not any(same(p, q) and here[0] <= q.get("until", here[0])
                   for q in settled):
            p["at"] = here[0]
            out.append(p)

    for n, p in enumerate(passes):
        here[0] = n
        v = p["verbs"]
        every = p.get("asks") or []
        asked = [(e, e.needs, "needs") for e in every] if len(every) > 1 \
            else [(v, v.needs, "needs")]
        for w, said, kind in asked + [(v, v.conflict, "conflict")]:
            if not said or (asking is not None
                            and not any(p is a for a in asking)):
                continue
            text, rec, size = parts(said)
            add(point(p["role"], text, w.cites, rec or w.recommend,
                      size or w.size, w.options, kind))
        b = p["block"]
        if b.get("state") not in (handoff.PRESENT, handoff.PARTIAL):
            continue
        for q in b.get("questions") or []:
            if q.get("question"):
                add(point(p["role"], q["question"], (), q.get("recommend"),
                          q.get("size"), by=p["role"] + UNRECORDED
                          if p.get("lead") and q.get("recommend") else ""))
        for n, item in enumerate(b["doubts"]):
            text, rec, size = parts(item)
            if is_question(text, rec):
                add(point(p["role"], text, (), rec, size))
                taken.add((id(b), n))
    out.extend(extra)
    return out, taken


def shown(found, lines):
    """-> the indices of the clusters in `found` whose words the one decision
    in `lines`, the default view, prints in full: not cut to its width and
    not past the line that points at the full record."""
    if "## the one decision" not in lines:
        return set()
    block = lines[lines.index("## the one decision") + 1:]
    block = block[:next((n for n, l in enumerate(block)
                         if l.startswith("## ")), len(block))]
    return set(n for n, c in enumerate(found)
               if "- " + c["text"] in block
               or any(l.startswith("  - " + c["text"] + " (") for l in block))


def unprinted(found, printed=()):
    """-> the lines of the full record's open questions: every wording the
    default view does not print in full, each once with the roles that
    asked it, so a question joined to another by its spec line, cut to fit
    or past the cut is still on record. `printed` is `shown`."""
    out = []
    for n, c in enumerate(found):
        for w in c["said"][1 if n in printed else 0:]:
            out.append("- " + ", ".join(w["roles"]) + ": " + w["text"] + " ("
                       + recommended(w) + ")")
    return out


NAMED_BY = 5
NAMED_LEAST = 3


def named(doubt, question):
    """-> what a DOUBTS line answers to `question` when it names it the way
    the handoff template teaches, opening with its first words copied
    (NAMED_BY of them, or all of a shorter question, never under
    NAMED_LEAST), else None. a question quoted whole has its quote taken
    off what is answered."""
    words = norm(question).split()[:NAMED_BY]
    said = (doubt or "").strip()
    if len(words) < NAMED_LEAST or norm(said).split()[:len(words)] != words:
        return None
    if said[:1] in "\"'`" and said[0] in said[1:]:
        said = said[1:].split(said[0], 1)[1]
    return said.strip().lstrip(":-").strip() or None


def argued(found, passes):
    """each open item in `found` that a later step argued with a DOUBTS
    line naming it (`named`) takes the newest such step's answer as its
    recommendation, said as that step's, with the first raiser's beside it
    when the two differ. an item a stop waits on, or whose recommendation
    is already the lead's, keeps its own; a doubt that is itself a question
    is a wording of the item, never an answer to it."""
    for c in found:
        if c["kind"] in WAITS or c.get("by"):
            continue
        latest = None
        for p in passes:
            b = p["block"]
            if b.get("state") not in (handoff.PRESENT, handoff.PARTIAL):
                continue
            for item in b["doubts"]:
                if is_question(*parts(item)[:2]):
                    continue
                answer = next((a for a in (named(parts(item)[0], w["text"])
                                           for w in c["said"]) if a), None)
                if answer:
                    latest = (p["role"], answer)
        if latest is None or norm(latest[1]) == norm(c["rec"]):
            continue
        if c["rec"]:
            c["beside"] = (c["roles"][0], c["rec"], c["size"])
        c["rec"], c["size"] = latest[1], ""
        c["by"] = latest[0] + ", the latest step that argued it"
    return found


def doubts(passes, taken=(), by_line=True):
    """-> the doubts that are not questions, made one: [(text, who)], `who`
    the roles that raised it and how many times when a role raised it more
    than once: a doubt still there after a send-back was not fixed.
    `by_line` False keeps two that cite the same line apart, as the full
    record does."""
    found = []
    for p in passes:
        b = p["block"]
        if b.get("state") not in (handoff.PRESENT, handoff.PARTIAL):
            continue
        for n, item in enumerate(b["doubts"]):
            if (id(b), n) not in taken:
                found.append(point(p["role"], parts(item)[0]))
    return [(c["text"], raised_by(c)) for c in clusters(found, by_line)]


def raised_by(c):
    out = ", ".join(c["roles"])
    if c["count"] > len(c["roles"]):
        out = out + ", " + str(c["count"]) + " times"
    return out


HEAD_MOST = 600
REST = " (the rest in the full record below)"


# the request's first line in the title, with room for the run's figures after
TASK_MOST = 400


def _held(line, most=HEAD_MOST):
    """-> a head line whole, unless it runs past `most` characters (a whole
    tool output as a stop's reason, a task written on one line): then up to
    the last space before that, saying where the rest is."""
    if len(line) <= most:
        return line
    cut = line.rfind(" ", 0, most)
    return line[:cut if cut > 0 else most].rstrip() + REST


PROVED, DENIED, UNREAD = "proved", "denied", "unread"
# a step's word that it fixed a defect, with nothing of the runner's to show it
UNTIED = "untied"
CLAIMS = {
    ("decision", PROVED): "- decided by the lead: ",
    ("decision, handed back", PROVED): "- decided under the operator's"
                                       " hand-back: ",
    ("decision, departs", PROVED): "- departs from the recommendation it"
                                   " stopped on: ",
    ("decision, a fix", PROVED): "- the lead's fix for what was found: ",
    ("the operator's answer", PROVED): "- the operator answered: ",
    ("answer", PROVED): " - answered by ",
    ("answer, section", PROVED): "## answered in the run",
    ("fix, the runner's", PROVED): "  held and fixed: ",
    ("fix, the runner's", DENIED): ("held, shown by {test}, which is red at"
                                    " the end of the run"),
    ("fix, the runner's", UNREAD): ("held, shown by {test}, not held green"
                                    " at the end of the run"),
    ("fix, beside", PROVED): "also fixed beside the change:",
    ("fix, on the path", PROVED): "found late on the request's own path, sent"
                                  " back and put right:",
    ("fix, beside, its test", PROVED): ", shown by ",
    ("fix, said by a step", PROVED): "fixed, shown by ",
    ("fix, said by a step", UNREAD): ("said fixed, shown by {test}, not held"
                                      " green at the end of the run"),
    ("fix, said by a step", DENIED): ("said fixed, shown by {test}, which is"
                                      " red at the end of the run"),
    ("fix, said by a step", UNTIED): ("said fixed, shown by {test}, which"
                                      " nothing the runner saw ties to it"),
    ("fix, said with no test", PROVED): "fixed, no test names it",
    ("fix, said with no test", UNTIED): "said fixed, and no test is named",
    ("fix, in part", PROVED): "fixed at ",
    ("fix, a mark", PROVED): " fixed at ",
    ("fix, its test", PROVED): " (shown by ",
}


def claim(kind, state=PROVED):
    """-> the words `CLAIMS` prints for a claim of `kind` in `state`; a
    state the table has no words for prints the kind's under-claim, never
    its proved words; "" for a kind whose under-claim is to print nothing
    (a decision not on record is not printed as decided)."""
    if (kind, state) in CLAIMS:
        return CLAIMS[(kind, state)]
    return CLAIMS.get((kind, UNREAD)) or CLAIMS.get((kind, DENIED)) or ""


LED = claim("decision")
LED_SO = ("  its decision: {rec} (on record in decisions.md; it rules no spec"
          " line or test, and is the operator's to overrule)")
LED_RULES = ("  its decision: {rec} (on record in decisions.md; the {what} changed"
             " under it: {names}, each under rulings below; it is the"
             " operator's to overrule)")
LED_BY = "  settled by "
LED_HANDED = claim("decision, handed back")
LED_DEPARTS = claim("decision, departs")
RUNG = "  rung: "
HANDED_RUNG = "the operator's you decide"
QUOTED = re.compile(r'^\S+:\d+ "(.*)"$')


def handed(by):
    """whether the line a lead's decision is settled by is the operator's
    answer that handed the call back, read off the quote's first words."""
    from .ruling import handed_back

    m = QUOTED.match(by or "")
    return bool(m) and handed_back(m.group(1))


NOTHING_WAITS = "- none: nothing waits on you."
NOTHING_HOLDS = "- none: nothing holds the run; "


def nothing(yours=0):
    """-> the line of a run that waits on no answer; with findings under not
    done that are the operator's to read (`yours`), one that says so."""
    return NOTHING_HOLDS + str(yours) + (
        " line below waits on the operator." if yours == 1
        else " lines below wait on the operator.") \
        if yours else NOTHING_WAITS
STALE_LINE = '- a change to the spec is proposed at {at} "{line}"'
STALE_SO = ("  proposed: {proposed} (raised by {by}; the run did not wait on it,"
            " and the spec is the operator's to change)")


def stale_lines(stale):
    """-> the head's lines for each spec or doc line a step or the retro
    proposes a change at: the line as the run found it, then the text
    proposed, quoted when it is the whole line as it would read. the line may
    be right and take others under it, so it is not called out of date."""
    out = []
    for s in stale or ():
        out.append(STALE_LINE.format(at=s["at"], line=s["line"]))
        proposed = s["proposed"]
        out.append(STALE_SO.format(
            proposed='"' + proposed + '"' if s.get("quoted") else proposed,
            by=s.get("by") or "a step"))
    return out


BROKEN_LINE = "- a convention the run's own check reads broken: "
BROKEN_AT = re.compile(r"^  at (\S+?):\d+ \(")


def broken_lines(broken):
    """-> the head's lines for each fact whose last check in the run read
    broken: the fact, then where its check matched and the step that writes
    that file, with what to do; it stays until fixed or ticketed."""
    out = []
    for b in broken or ():
        owners = b.get("owners") or []
        out.append(BROKEN_LINE + b["fact"] + " on " + b["scope"] + ": "
                   + b["claim"])
        out.append("  at " + b["at"] + " (" + b["check"] + "); "
                   + ("handed to " + ", ".join(owners) + ", which "
                      + ("writes" if len(owners) == 1 else "write") + " it"
                      if owners else "no step of this run writes it")
                   + "; recommendation: fix the line so the check holds, or"
                   " keep a ticket on " + (b.get("file") or b["scope"]))
    return out


SPREAD = ("- a spec line restating the ruled rename changed: {cites} changed"
          " by the"
          " replacement `{a}` to `{b}` the ruled lines made, under the ruling"
          " of {stamp}; each is listed under that ruling in the record")


LEAD_FIXED = claim("decision, a fix")
HELD_FIXED = claim("fix, the runner's")
HELD_UNSHOWN = "  held and not shown broken: "
UNPLACED = "  not placed: "
ANSWERED = claim("the operator's answer")
THE_ANSWER = "  the answer: {answer} (on record in decisions.md, {stamp})"


def _decision(found, stop=None, led=(), spread=(), stale=(), broken=(),
              answers=(), fates=(), yours=0):
    """the questions, the lead's own decisions and every recommendation are
    printed whole: a cut one is a choice the person cannot make from the
    head. a stop's own reason may be a tool's whole output, held as a head
    line is (`_held`), and is in full in the record below. a spec line the run changed
    beyond the ones a ruling named, by the replacement those made
    (`spread`), comes first: whoever reads that line reads a changed
    contract. a spec line found out of date (`stale`) and a fact whose last
    check read broken (`broken`) are questions the run did not wait on,
    listed after the lead's decisions. an answer the operator gave in the
    run (`answers`) comes first of all: every decision after it was taken
    with it in hand. each finding the lead answered with a fix (`fates`,
    [(the finding, [each mark's fate])]) follows the lead's decisions."""
    out = ["## the one decision"]
    for question, answer, when in answers:
        out.append(ANSWERED + question)
        out.append(THE_ANSWER.format(answer=answer, stamp=when))
    for stamp, a, b, cites in spread:
        out.append(SPREAD.format(cites=", ".join(cites), a=a, b=b,
                                 stamp=stamp))
    for question, rec, by, *rest in sorted(
            led, key=lambda d: not (len(d) > 3 and d[3])):
        out.append(LED_DEPARTS + question if rest and rest[0] else
                   LED_HANDED + question if handed(by) else LED + question)
        ruled = rest[2] if len(rest) > 2 else ()
        out.append(LED_RULES.format(
            rec=rec, what="test or spec file the run started with"
            if len(ruled) == 1 else "tests and spec files the run started"
            " with", names=", ".join(ruled)) if ruled
            else LED_SO.format(rec=rec))
        if by:
            out.append(LED_BY + by)
        rung = rest[1] if len(rest) > 1 else ""
        if rung and handed(by) and not rung.startswith(HANDED_RUNG):
            rung = HANDED_RUNG + ", then " + rung
        if rung:
            out.append(RUNG + rung)
    for finding, lines in fates:
        out.append(LEAD_FIXED + finding)
        out.extend(lines)
    out.extend(stale_lines(stale))
    out.extend(broken_lines(broken))
    if (led or stale or broken or fates) and not stop and not found:
        return out
    if stop:
        out.append(_held("- " + stop[0]))
        out.append("  " + stop[1])
        if len(stop) > 2 and stop[2]:
            out.append("  recommendation: " + stop[2])
        return out + _also(found)
    if not found:
        out.append(nothing(yours))
        return out
    first = found[0]
    out.append("- " + first["text"])
    raised = "  raised by " + raised_by(first)
    if first["refs"]:
        raised = raised + "; cites " + ", ".join(first["refs"])
    out.append(raised)
    out.append("  " + recommended(first))
    if first.get("beside"):
        who, rec, size = first["beside"]
        out.append("  " + who + "'s recommendation: " + rec
                   + (" (size: " + size + ")" if size else ""))
    return out + _also(found[1:])


def _also(found):
    if not found:
        return []
    return ["  also open:"] + [
        "  - " + c["text"] + " (" + ", ".join(c["roles"]) + "; "
        + recommended(c) + ")" for c in found]


def recommended(c):
    if c["rec"]:
        return ("recommendation" + (" (" + c["by"] + ")" if c.get("by")
                                    else "") + ": " + c["rec"]
                + (" (size: " + c["size"] + ")" if c["size"] else
                   " (size not given)")
                + ("; options: " + " / ".join(c["options"])
                   if c.get("kind") == "conflict" and c["options"] else ""))
    if c["options"]:
        return "recommendation: none given; options: " + " / ".join(
            c["options"])
    if c["roles"] and all(is_check(r) for r in c["roles"]):
        return "recommendation: none, a check of the runner raised it, no step"
    return "recommendation: none given by a step that raised it"


def is_check(role):
    """whether `role` names one of the runner's own checks (`the start-tests
    check, after ...`) rather than a step's role."""
    return (role or "").startswith("the ")


def _section(title, groups, held=()):
    """`held` is [(label, how many)] of the items the view has no room for: a
    section with no item but those counts them, and is never `- none`."""
    out = ["## " + title]
    for label, items in groups:
        if items and label:
            out.append(label)
        out.extend("- " + i for i in items)
    if len(out) == 1:
        out.append(kinds(held) + ": in the full record below." if held
                   else "- none")
    return out


REASONS = "'s reasons, and what each led to:"
NO_REASON = "none given"
# in the label of what a stopped run's last step says it did
HANDED_OVER = " handed over this before the stop"


def kinds(held):
    """-> `2 not verified, 1 doubt`: `held`, [(label, how many)], by the kind
    each label's items are."""
    count = {}
    for label, n in held:
        kind = "doubt" if label == DOUBTS_LEFT else "reason" \
            if label.endswith(REASONS) else "of what a step did" \
            if label.endswith(" did:") or HANDED_OVER in label \
            else re.split(r"[:,]| - ", label)[0]
        count[kind] = count.get(kind, 0) + n
    return ", ".join(str(n) + " " + (
        kind.replace("answers", "answer", 1) if n == 1 else kind) + (
        "s" if n > 1 and kind in ("doubt", "reason") else "")
        for kind, n in count.items())


def gaps(found, spec_changed=(), lead=True):
    """-> the product gaps: each spec line an open question turns on, and
    each spec file the run changed. `lead` False is a decision that is the
    stop, not the first question."""
    out = []
    for n, c in enumerate(found):
        for ref in c["refs"]:
            line = ref + (" - the one decision turns on it" if n == 0 and lead
                          else
                          " - an open question turns on it")
            if c["kind"] == "conflict":
                line = line + "; the request contradicts it"
            if line not in out:
                out.append(line)
    out.extend(path + " +" + str(a) + " -" + str(d) + " - the spec text"
               " changed in this run" for path, a, d in spec_changed)
    return out


LEFT = "## left undone"


CLOSED = "tickets the request names, closed:"
STAY = "tickets the request names, still live:"
OWN_LEFT = "on the request's own path, and not fixed:"
UNSETTLED = "not settled, may lie on the request's own path:"


def yours_in(lines):
    """-> how many findings of a head's `lines` are the operator's to read:
    the ones left on the request's own path and the ones not settled."""
    count, on = 0, False
    for line in lines:
        if line == "## full record":
            break
        if not line.startswith(("- ", " ")):
            on = line in (OWN_LEFT, UNSETTLED)
        elif on and line.startswith("- ") and not line.startswith(
                "- " + TAKE_UP):
            count += 1
    return count


PUT_RIGHT = claim("fix, on the path")
# what a flow that writes no product found: that is what such a run is for
ONLY_FOUND = "found, and this flow changes no product:"
# the last line under what was left: no item, the command for one
TAKE_UP = "to take one up, by its own number: "
BESIDE_LEFT = "found beside the request, not changed:"
# no run writes this one now; the end view reads a head written before by it
BESIDE_EARLIER = "found beside the change, not fixed:"
DOUBTS_LEFT = "doubts, left as they are:"
ALSO_FIXED = claim("fix, beside")
LOST_SEEN = ("would end the run done in part, observed only (the outcome is"
             " not changed for it):")
WOULD_STOP = ("would stop the run, observed only (the outcome is not changed"
              " for it):")
TO_READ = "of the tests, to read by hand (it stops nothing):"
STOPPED_SEEN = ("would end the run done in part had it got through, observed"
                " only (it stopped first):")
NOT_READ = ("could not be read, observed only (the outcome is not changed for"
            " it):")
WOULD_HOLD = ("would hold a question from the lead, observed only (the outcome"
              " is not changed for it):")
WOULD_LET = ("would go on past the cap on the lead's word, observed only (the"
             " run parks as before):")
BY_EFFECT = ("would go to the lead, read by its effect, observed only (the"
             " outcome is not changed for it):")
TAKEN_ON = ("left undone by a step, a later step ran after it, observed only"
            " (the outcome is not changed for it):")
# no run writes this one now; a head written before still holds it, and the
# end view reads that head by its labels
LEFT_EARLIER = ("left undone by a step before the run was carried on, observed"
                " only (the outcome is not changed for it):")
AS_LEFT = (TAKEN_ON, LEFT_EARLIER)
# the section of the full record that holds every one of them
PARTS_LEFT = "## parts a step left"
UNDECIDED = "checks nobody could decide:"
CHECK_LEFT = "a fact's check broken at the end of the run:"
CUT_STEPS = "cut for the budget, not run:"
SHADOWED = "police, shadow - seen, the run not stopped for it:"
ADDRESSED = "read, addressed to an agent, not acted on:"
# the labels of the not-done groups whose items print whole: the line on
# what a stop left has no label
WHOLE = (None, STAY, OWN_LEFT, UNSETTLED, BESIDE_LEFT, ONLY_FOUND, LOST_SEEN,
         WOULD_STOP, UNDECIDED, CHECK_LEFT, CUT_STEPS, SHADOWED, ADDRESSED,
         STOPPED_SEEN, NOT_READ, TO_READ, WOULD_HOLD, WOULD_LET,
         BY_EFFECT) + AS_LEFT
STRUCK = "struck by the runner, as fixes it handed in:"
# those of the why groups, which the runner read and no step claims
READ_WHY = (ALSO_FIXED, CLOSED, PUT_RIGHT,besides.BEYOND, STRUCK)


# the tokens the parts a step left may take on the head whatever else is on it
PARTS_LEAST = 200


def few(groups, room):
    """-> the [(label, [items])] of `groups` with the first items that go
    into `room` tokens whole, one always, and a line counting each group's
    rest."""
    out, held, full = [], 0, False
    for label, items in groups:
        kept = []
        for i in items:
            cost = tokens(["- " + i])
            if full or held and held + cost > room:
                full = True
                break
            kept.append(i)
            held += cost
        more = len(items) - len(kept)
        out.append((label, kept + (["(+" + str(more) + " " + MORE + ")"]
                                   if more else [])))
    return out


class Observed(str):
    """a not-done line observed only, printed under `label`, one of the
    observed groups of WHOLE, whichever group it was handed in with; a line
    already observed keeps its own."""

    def __new__(cls, text, label):
        out = str.__new__(cls, text)
        out.label = getattr(text, "label", label)
        return out


def observed(not_done):
    """-> the [(label, [items])] of `not_done` with each Observed item moved
    to the end of its own label's group."""
    moved = [i for _, items in not_done for i in items
             if isinstance(i, Observed)]
    out = [(label, [i for i in items if not isinstance(i, Observed)]
            + [i for i in moved if i.label == label])
           for label, items in not_done]
    held = set(label for label, _ in not_done)
    for label in dict.fromkeys(i.label for i in moved):
        if label not in held:
            out.append((label, [i for i in moved if i.label == label]))
    return out


INNER = re.compile(r"<[^<>]+>")
SOME_WORD = re.compile(r"[A-Za-z0-9]")
TAUGHT_AT = (Path(__file__).resolve().parent.parent / "fragments",
             Path(__file__).resolve().parent.parent / "roles" / "library")
TEMPLATED = ("the step's question repeats its prompt's template, not filled"
             " in; what it answered is in the full record below")


def taught(folders=()):
    """-> every placeholder of two words or more, `<the line, word for
    word>`, the prompts in `folders` and the shipped fragments and roles
    teach, as `norm` reads it."""
    out = set()
    for folder in TAUGHT_AT + tuple(Path(f) for f in folders if f):
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.md")):
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            out.update(norm(s) for s in INNER.findall(text)
                       if len(s.split()) >= 2)
    return out


def templated(text, spans):
    """whether `text` is a line of a prompt's own answer template rather
    than an answer: it holds a taught placeholder of `spans` word for word,
    or every letter in it sits inside `<...>`."""
    found = INNER.findall(text or "")
    if not found:
        return False
    if any(norm(s) in spans for s in found if len(s.split()) >= 2):
        return True
    left = text
    while INNER.search(left):
        left = INNER.sub("", left)
    return not SOME_WORD.search(left)


def untemplated(found, why, not_done, product_gaps, spans):
    """-> the four lists with every templated item dropped. the question a
    stopped run waits on is kept, said as a template, so a park never reads
    as nothing waiting."""
    kept = []
    for n, c in enumerate(found):
        if not templated(c["text"], spans):
            kept.append(c)
        elif n == 0 and c["kind"] in WAITS:
            kept.append(dict(c, text=TEMPLATED, refs=[]))

    def clean(groups):
        return [(label, [i for i in items if not templated(i, spans)
                         or getattr(i, "label", None) in AS_LEFT])
                for label, items in groups]
    return (kept, clean(why), clean(not_done),
            [g for g in product_gaps if not templated(g, spans)])


def view(head, found, why, not_done, product_gaps, stop=None, led=(),
         spread=(), stale=(), broken=(), part=(), answers=(), spans=None,
         fates=(), yours=0, home=""):
    """-> the default view: `head` as it is, then the one decision, why,
    not done and product gaps, in MOST_LINES lines and BUDGET tokens. no
    line is cut short: what the steps said goes in whole or not at all
    (`fitted`), and one line at the end counts what did not. `why` and
    `not_done` are [(label or None, [items])]. `stop` is (how the run
    stopped, what to do about it) for a stop no step asked a question on,
    and is then the decision itself: a gate or a cap is what the person
    decides on, not a question a step left open. `led` is [(question,
    decision, the line that settled it or "")] the lead decided of its own
    handoff: each is listed first under the one decision, with the line that
    settled it, before what waits on the person. `stale` is the spec lines
    found out of date (`stale_lines`), `broken` the facts whose last check
    read broken (`broken_lines`). `part` is the requested work a run that
    got through left undone, listed whole before anything else. `answers`
    is [(the question, the operator's answer, its stamp)] given in this run
    or a leg before it, listed first under the one decision. the head, the
    work left undone, the decisions, the line on what a stop left and each
    defect found beside the change are never cut to fit (a cut one says the
    opposite of what its end would), so a view that cannot fit them runs
    over; only a head line past HEAD_MOST characters is held to it
    (`_held`). no item that is a line of a prompt's answer template
    (`templated`, against `spans`, else `taught()`) is printed, but a part
    under AS_LEFT. those are no reason to cut another list: the rest is
    fitted as if none were there, then the first of them go in whole, in
    what is left of BUDGET and never under PARTS_LEAST (`few`). `home` is the
    command that takes the change home (TAKE_HOME), the last line whatever
    else is on it, "" for none."""
    found, why, not_done, product_gaps = untemplated(
        found, why, not_done, product_gaps,
        taught() if spans is None else spans)
    why, not_done = list(why), observed(not_done)

    def laid(why, not_done, held=((), ())):
        out = [l if l.startswith(SUITE) else _held(l) for l in head]
        out.append("")
        if part:
            out.append(LEFT)
            out.extend("- " + item for item in part)
            out.append("")
        out.extend(_decision(found, stop, led, spread, stale, broken, answers,
                             fates, yours))
        for title, groups, more in [("why", why, held[0]),
                                    ("not done", not_done, held[1])] + (
                [("product gaps", [(None, product_gaps)], ())]
                if product_gaps else []):
            out.append("")
            out.extend(_section(title, groups, more))
        return out + ([home] if home else [])

    rest = [(label, items) for label, items in not_done
            if label not in AS_LEFT]
    left = [(label, items) for label, items in not_done
            if label in AS_LEFT and items]
    why, rest, held = fitted(why, rest, laid)
    out = laid(why, rest, held)
    if left:
        beside = [label for label, _ in left] + ["- (+00 " + MORE + ")"]
        room = max(BUDGET - tokens(out + beside), PARTS_LEAST)
        out = laid(why, rest + few(left, room), held)
    more = held[1] + held[0]
    last = ([COUNT.format(sum(n for _, n in more), kinds(more))]
            if more else []) + ([home] if home else [])
    return (out[:-1] if home else out) + ([""] + last if last else [])


def fitted(why, not_done, laid):
    """-> (`why`, `not_done`, ([(label, how many)] left out of `why`, the same
    of `not_done`)): the groups
    the runner answers for (WHOLE, READ_WHY) as they are, and of the others,
    a step's word only, the first items of each that go in whole, by the lines
    and the tokens `laid` takes with them. what the building step says it did
    comes first, then what nobody checked and doubts, then what was assumed, and
    each group gives one item before any gives a second. the first line of
    what was done and the first doubt go in whatever they take."""
    said = [[why, n, 0 if label and label.endswith(" did:") else
             2 if label == ASSUMED else 3]
            for n, (label, _) in enumerate(why)
            if label is not None and label not in READ_WHY]
    said += [[not_done, n, 4 if label == NOT_TAKEN else 1]
             for n, (label, _) in enumerate(not_done) if label not in WHOLE]
    said = [(side, n) for side, n, _ in sorted(said, key=lambda s: s[2])]
    whole = [(side, n, list(side[n][1])) for side, n in said]
    for side, n in said:
        side[n] = (side[n][0], [])
    going = [w for w in whole if w[2]]
    for one in list(going):
        side, n, items = one
        if side[n][0] == DOUBTS_LEFT or side[n][0].endswith(" did:"):
            side[n] = (side[n][0], items[:1])
            going.remove(one)
            going += [one] if items[1:] else []
    while going:
        for one in list(going):
            side, n, items = one
            label, held = side[n]
            side[n] = (label, held + [items[len(held)]])
            out = laid(why, not_done)
            if len(out) + 2 + AFTER_RETRO > MOST_LINES or tokens(out) > BUDGET:
                side[n] = (label, held)
                going.remove(one)
            elif len(held) + 1 == len(items):
                going.remove(one)
    return why, not_done, tuple(
        [(side[n][0], len(items) - len(side[n][1])) for side, n, items in whole
         if side is of and len(items) > len(side[n][1])
         and items != [NO_REASON]]
        for of in (why, not_done))


SETTLED = tuple(words for (_, state), words in CLAIMS.items()
                if state == PROVED and words.startswith("- ")) + (
    NOTHING_WAITS, NOTHING_HOLDS, SPREAD.split("{")[0])
OPEN = ("## the one decision", "## not done")


def open_items(lines):
    """-> the head's open items, the one reading every count of "an item a
    later step answered, shown open" takes: the top-level items of the
    default view's `## the one decision` that are not a decision, an answer
    or nothing waiting (`SETTLED`), and the top-level items under `## not
    done` that are not the `- none` line; never a line under `## why`, a
    pointer to the rest or the full record."""
    out, at = [], None
    for line in lines:
        if line == "## full record":
            break
        if line.startswith("## "):
            at = line
        elif at in OPEN and line.startswith("- ") \
                and not line.startswith(SETTLED + (
                    "- (+", "- " + TAKE_UP)) \
                and line.rstrip() != "- none":
            out.append(line)
    return out


def pointer(run_id):
    return ["## full record",
            "every line the run left, section by section; each step's own"
            " answer is in runs/" + run_id + "/steps/ and its record in"
            " runs/" + run_id + "/steps.jsonl."]
