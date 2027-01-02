"""the one shape every park takes, on every face, and the answer it takes.

a run that waits for the operator waits on one question object:

    {"id", "kind", "from", "step", "text", "cites", "options", "recommended",
     "answer": {"option": {"enum": [...]}, "text": {"type": "string"}},
     "may_answer": ["operator"]}

`kind` is one of KINDS. the option ids of a conflict and of a test park are
the words today's `--answer` opens with, so an answer given on any face is
composed (`compose`) into the very string `--resume <run> --answer` takes,
and read by the one parser in `runner/ruling.py`: there is no second
grammar. the answer is one choice and one text, flat, so it is a valid form
as it stands for an MCP elicitation (`form`). only the operator answers:
"you decide" hands the question to the run's lead, it is never an agent's
answer.
"""
import re

from . import ruling, stops, verbs

NEEDS = "needs"
CONFLICT = "conflict"
PAUSE = "pause"
SIGNOFF = "signoff"
BUDGET = "budget"
TAKEOVER = "takeover"
KINDS = (NEEDS, CONFLICT, PAUSE, SIGNOFF, BUDGET, TAKEOVER)

OVERRIDE = "override"
REQUEST = "request"
YOU_DECIDE = "you-decide"
PUT_BACK = "put-back"
CLOSE = "close"
ANSWER = "answer"
GO = "go"
RAISE = "raise"
MOVE, WAIT, STOP = "move", "wait", "stop"

LABELS = {OVERRIDE: ("let the request win",
                     "the spec line is changed by a ruling"),
          REQUEST: ("keep the spec",
                    "the request is narrowed by the operator's words"),
          YOU_DECIDE: ("the lead decides",
                       "the run's lead picks by its recommendation, and the"
                       " head lists it as decided for the operator"),
          PUT_BACK: ("put the tests back",
                     "the step runs again and puts each test back as the run"
                     " found it"),
          CLOSE: (ruling.CLOSE, "the run ends with no change"),
          ANSWER: ("reply in words",
                   "the step runs again with the operator's words"),
          GO: ("carry on", "the run carries on from where it waits"),
          RAISE: ("raise the cap", "the run carries on under the new cap"),
          MOVE: ("move", "the step goes to the connector standing by"),
          WAIT: ("wait", "the run waits for its own connector"),
          STOP: ("stop", "the run stops here")}
# the edits park's override lets a changed test stand, not a spec line
STANDS = ("let the change stand", "each changed test stands, as the answer"
          " names it")
SPEC_STANDS = ("let the spec change", "the spec lines the question shows"
               " change as shown, and nothing else")
NO_RED_STANDS = ("insist on a change", "the run cannot end with no change:"
                 " the step runs again under the ruling")
# the words each option id is composed into, for the kinds `--answer` takes
OPENS = {OVERRIDE: "override: ", REQUEST: "request: ",
         YOU_DECIDE: ruling.YOU_DECIDE, PUT_BACK: "put them back",
         CLOSE: ruling.CLOSE}
NEEDS_TEXT = (OVERRIDE, REQUEST, ANSWER)
MAY_ANSWER = ["operator"]
CITE = re.compile(r"""^[`'"]?([^\s:`'"]+):(\d+)(?:-\d+)?[`'"]?\s+"(.*)"\s*$""")


def options_of(kind, ids, edits=False, stands=None):
    stands = stands or (STANDS if edits else None)
    out = []
    for i in ids:
        label, effect = stands if (stands and i == OVERRIDE) else LABELS[i]
        out.append({"id": i, "label": label, "effect": effect})
    return out


def cites_of(text):
    """-> each CITES line of `text` as {file, line, quote}, or {text} for
    one that is not in that form."""
    out = []
    for said in verbs.parse(text or "").cites:
        m = CITE.match(said.strip())
        out.append({"file": m.group(1), "line": int(m.group(2)),
                    "quote": m.group(3)} if m else {"text": said})
    return out


def recommended_of(text, ids):
    """-> the option id the step's RECOMMEND line opens with, None when it
    names none of `ids`."""
    said = (verbs.parse(text or "").recommend or "").strip().lower()
    for i in ids:
        word = OPENS.get(i, i).strip().rstrip(":")
        if word and said.startswith(word):
            return i
    return None


def of_stop(stopped, run, role=None, leads=False, question=None):
    """-> the question object of a leg's stop (`manifest.json`'s `stopped`),
    None for a stop that waits on no one. `run` is the leg's id, the
    question's id; `role` the asking step's role; `leads` whether the flow
    names a lead a "you decide" can hand the question to, None when the
    flow could not be read to tell, kept on the object as `leads`;
    `question` is `Manifest.question`, None when the step was not parked for
    a ruling."""
    q = _of_stop(stopped, run, role, leads, question)
    if q is not None:
        q["leads"] = leads
    return q


def _of_stop(stopped, run, role, leads, question):
    stopped = stopped or {}
    cause = stopped.get("cause")
    step = stopped.get("step")
    asked = stopped.get("question")
    if isinstance(asked, dict) and asked.get("kind") == TAKEOVER:
        ids = [MOVE, WAIT, STOP]
        return shaped(run, TAKEOVER, role, step, stopped.get("why") or "",
                      ids, asked.get("recommended"))
    text = question if question is not None else (stopped.get("why") or "")
    if cause == stops.CONFLICT:
        ids = [OVERRIDE, REQUEST] + ([YOU_DECIDE] if leads else [])
        return shaped(run, CONFLICT, role, step, text, ids,
                      recommended_of(text, ids))
    if cause == stops.NONE_AGAIN:
        return shaped(run, NEEDS, role, step, text, [CLOSE, OVERRIDE], None,
                      stands=NO_RED_STANDS)
    if cause == stops.PARKED and ruling.held_edits(stopped):
        ids = [OVERRIDE] if ruling.textless_edits(stopped) else \
            [OVERRIDE, PUT_BACK] + ([YOU_DECIDE] if leads else [])
        return shaped(run, NEEDS, role, step, text, ids,
                      recommended_of(text, ids), edits=True)
    if cause == stops.PARKED and question is not None and \
            ruling.close_pick(step or "", question) is not None:
        ids = [ANSWER, CLOSE, OVERRIDE] + ([YOU_DECIDE] if leads else [])
        return shaped(run, NEEDS, role, step, text, ids, None,
                      stands=NO_RED_STANDS)
    stands = STANDS if ruling.asked_edits(stopped) else SPEC_STANDS \
        if ruling.asked_lines(stopped) else None
    if cause == stops.PARKED and question is not None and stands:
        ids = [ANSWER, OVERRIDE] + ([YOU_DECIDE] if leads else [])
        return shaped(run, NEEDS, role, step, text, ids, None, stands=stands)
    if cause == stops.PARKED and question is not None:
        ids = [ANSWER] + ([YOU_DECIDE] if leads else [])
        return shaped(run, NEEDS, role, step, text, ids, None)
    if cause in (stops.PARKED, stops.OFF_TASK):
        return shaped(run, PAUSE, role, step, text, [GO], GO)
    if cause == stops.BUDGET:
        return shaped(run, BUDGET, role, step, text, [RAISE], RAISE)
    return None


def leader(record):
    """-> (the role of the step a leg stopped at, whether its flow names a
    lead), read from the flow as it is now; (None, None) for a flow that
    will not load, which offers no "you decide" and cannot say why."""
    try:
        from agentweft.flow.spec import lead_of, off_lead, step_id

        from .config import config

        spec = config(record.data.get("flow"))
        roles = dict((step_id(s), s["role"]) for s in spec.steps)
        step = (record.data.get("stopped") or {}).get("step")
        return roles.get(step), bool(lead_of(spec) or off_lead(spec))
    except Exception:
        return None, None


def of_record(record):
    """-> the question object a leg's manifest waits on, None for none."""
    role, leads = leader(record)
    return of_stop(record.data.get("stopped"), record.run, role=role,
                   leads=leads, question=record.question)


def shaped(run, kind, role, step, text, ids, recommended, edits=False,
           stands=None):
    return {"id": run, "kind": kind, "from": role or step, "step": step,
            "text": text, "cites": cites_of(text),
            "options": options_of(kind, ids, edits, stands),
            "recommended": recommended,
            "answer": {"option": {"enum": list(ids)},
                       "text": {"type": "string"}},
            "may_answer": list(MAY_ANSWER)}


def ids_of(q):
    return list(q["answer"]["option"]["enum"])


LEAD_LINE = re.compile(re.escape("- " + ruling.LEAD_TOLD) + r"\S+"
                       + re.escape(ruling.LEAD_TOLD_END))
RED_LINE = re.compile(re.escape(ruling.RED_NOTE_A + ruling.CLOSE
                                + ruling.RED_NOTE_B) + r"(?P<step>\S+)"
                      + re.escape(ruling.RED_NOTE_C) + r"(?P=step)"
                      + re.escape(ruling.RED_NOTE_D))
PROTOCOL = (LEAD_LINE, RED_LINE)


def hidden(q, line):
    """whether `line` of `q`'s text is one the runner writes for the flow's
    lead and the operator is not shown: how the lead's decision is told to
    the step, and, where `close` is an option to pick, the note that the
    close is given word for word."""
    line = line.rstrip("\r")
    if LEAD_LINE.fullmatch(line):
        return True
    return bool(RED_LINE.fullmatch(line)) and CLOSE in ids_of(q)


def repeated(lines, at):
    """whether line `at` of `lines` is an option the text's RECOMMEND line
    repeats word for word: an item under OPTIONS whose words are a
    `RECOMMEND: ` line of the same text."""
    line = lines[at].rstrip("\r")
    if not line.startswith("- ") or line == "- " + ruling.CLOSE or \
            "RECOMMEND: " + line[2:] not in (l.rstrip("\r") for l in lines):
        return False
    up = at - 1
    while up >= 0 and lines[up].startswith("- "):
        up -= 1
    return up >= 0 and lines[up].rstrip("\r") == "OPTIONS:"


def shown(q):
    """-> `q`'s text as the operator is shown it: every line as written, in
    its order, but the lines `hidden` names and an option the RECOMMEND line
    repeats; the text whole when it holds no NEEDS line or cannot be read
    so."""
    text = (q or {}).get("text") or ""
    try:
        lines = text.split("\n")
        if not any(line.startswith("NEEDS: ") for line in lines):
            return text
        return "\n".join(line for at, line in enumerate(lines)
                         if not hidden(q, line)
                         and not repeated(lines, at)).rstrip("\n")
    except Exception:
        return text


ASKED_BY = ("needs", "conflict", "refused")
NO_RED_WHY = ruling.NO_RED.split(",")[0]
# what an answer's words are to each option: needed, allowed, or ignored
WORDS = {OVERRIDE: "must", REQUEST: "must", ANSWER: "must", RAISE: "must",
         YOU_DECIDE: "may", PUT_BACK: "may", CLOSE: "may"}
WAITS = "the run waits on the operator's answer"


def titled(q):
    """-> (the question alone, one line; the rest of `shown(q)`, as the run
    wrote it): the title is what the NEEDS, CONFLICT or REFUSED line asks,
    with no "asks:" before it, else the first line the run wrote."""
    text = shown(q).replace("\r\n", "\n")
    lines = text.split("\n")
    where = {}
    said = verbs.parse(text, where)
    for field in ASKED_BY:
        value = getattr(said, field)
        if not value:
            continue
        at = where[field][0]
        why, cut, asked = value.partition(ruling.NO_RED)
        rest = lines[:at] + ([why + NO_RED_WHY] if cut and asked.strip()
                             else []) + lines[at + 1:]
        return (asked if cut and asked.strip() else value).strip(), \
            "\n".join(rest).strip("\n")
    kept = [l for l in lines if l.strip()]
    if not kept:
        return WAITS, ""
    at = lines.index(kept[0])
    return kept[0].strip(), "\n".join(lines[at + 1:]).strip("\n")


def named(q):
    """-> the answers the run named for `q` that its words answer takes, as
    [{"text", "recommended"}]: the one the RECOMMEND line names first and
    marked (the longest OPTIONS item it opens with), then each other OPTIONS
    item. a RECOMMEND that opens with none of them recommends nothing and is
    never an answer. [] for a question words do not answer, or one whose
    RECOMMEND names another of its answers."""
    if ANSWER not in ids_of(q) or q.get("recommended"):
        return []
    said = verbs.parse(q.get("text") or "")
    return named_of(said.options, said.needs or said.conflict or said.refused,
                    said.recommend)


INLINE = re.compile(r"\((\d+)\)\s+")
NUMBER = re.compile(r"^\d+\.\s+")


def parts_of(q):
    """-> [{"title", "named", "recommends", "cited"}] of each part of `q`,
    `cited` its own text, "" where the parts share one, when it asks more
    than one thing: each `NEEDS: <n>. ` of a numbered ask, or
    each of `(1)` to `(n)` in one NEEDS line; `named` as `named` reads it,
    off the part's own OPTIONS, RECOMMEND and words. [] for a question of
    one part, or one words do not answer."""
    from . import lead

    if ANSWER not in ids_of(q) or q.get("recommended"):
        return []
    text = q.get("text") or ""
    if lead.numbers(text):
        said = [(p, verbs.parse(p))
                for _, p in sorted(lead.parts(text).items())]
        asks = [(NUMBER.sub("", v.needs or ""), v.options, v.recommend, p)
                for p, v in said]
    else:
        v = verbs.parse(text)
        titles, recs = inline(v.needs), inline(v.recommend)
        if len(recs) != len(titles):
            recs = [None] * len(titles)
        asks = [(t, [], r, "") for t, r in zip(titles, recs)]
    if len(asks) < 2 or not all(a[0] for a in asks):
        return []
    return [{"title": title, "named": named_of(options, title, rec),
             "recommends": (rec or "").strip(), "cited": own}
            for title, options, rec, own in asks]


def named_of(options, words, recommend):
    """-> [{"text", "recommended", "words"?}] of the answers OPTIONS items
    `options` name, else the answers `words` name (`offered_said`), the one
    `recommend` opens with first and marked."""
    items = [(i.strip(), i.strip()) for i in options if i.strip()] \
        or offered_said(words)
    first = recommended_in(items, recommend)
    out = []
    for label, said in sorted(items, key=lambda i: i[0] != first):
        n = {"text": label, "recommended": label == first}
        if said != label:
            n["words"] = said
        out.append(n)
    return out


def inline(text):
    """-> the parts `(1) ... (2) ...` of one line, numbered from 1 with no
    gap, the words before `(1)` left out; [] for a line with fewer than
    two."""
    marks = list(INLINE.finditer(text or ""))
    numbers = [int(m.group(1)) for m in marks]
    if len(marks) < 2 or numbers != list(range(1, len(marks) + 1)):
        return []
    ends = [m.start() for m in marks[1:]] + [len(text)]
    return [text[m.end():e].strip() for m, e in zip(marks, ends)]


# a RECOMMEND of none that says whose the question is
NONE_GIVEN = re.compile(
    r"^none\b.*?\b(?:ask\s+(?:the\s+)?(?:operator|user|person|owner|maintainer)"
    r"|operator(?:'s\s+(?:call|choice|decision)|\s+(?:(?:can|may|must|should|"
    r"has\s+to)\s+)?(?:answers?|decides?|picks?|chooses?))"
    r"|up\s+to\s+(?:the\s+)?operator)\b", re.I | re.S)


def recommended_in(items, recommend):
    """-> the label of the longest of `items`, (label, the run's words),
    the RECOMMEND words open with, by either; None for none. a quote or
    backtick before the answer, and a capital that only starts the
    sentence, still name it; "none" never names `None`, nor does a "None"
    that hands the question on ("None, ask the operator"). a lettered answer
    (`lettered`) is named by its mark alone too."""
    rec = (recommend or "").strip().lstrip("`\"'")
    if NONE_GIVEN.match(rec):
        return None
    recs = [rec] + ([rec[0].lower() + rec[1:]] if rec[:1].isupper() else [])
    opens = [(len(said), label) for label, words in items
             for said in (label, words) + tuple(MARKED.findall(label))
             for r in recs
             if re.match(re.escape(said) + r"(\W|$)", r)]
    return max(opens)[1] if opens else None


# a phrase that opens a list of answers inside a question's text
# "one of many flakes", "either side": a noun phrase, never a list's start
LISTS = re.compile(r"\b(?:the\s+)?(?:options|choices)\s*(?:are\b\s*:?|:)\s*"
                   r"|\bone of\b(?:\s*:\s*|\s+(?!(?:the|these|those|this"
                   r"|that|its|their|our|his|her|them|us|you|many|several"
                   r"|few|some|both|all|two|three|four|five|my|your)\b))"
                   r"|\beither\s+(?!(?:way|side|one|case|end|half|of)\b)",
                   re.I)
# an item a clause runs on into, not an answer
PROSE = re.compile(r"^(?:which|that|but|because|so|although|though|unless)\b"
                   r"|\b(?:must|should|would|could|will|can|may|might|shall)"
                   r"\b", re.I)
ENDS = re.compile(r"[?!;]|\.(?=\s|$)")
SPLIT = re.compile(r"\s*,\s*(?:or\s+)?|\s+or\s+", re.I)
OR = re.compile(r"\s+or\s+", re.I)
# a double quote right after a word is an inch mark or a stray, never an
# open: paired with the next quote it would hide a sentence end
QUOTED = r"(?:`[^`]+`|(?<![\w\"])\"[^\"]+\"(?![\w\"]))"
# quoted values or code spans in a list closed by "or", with no phrase before
BARE = re.compile(QUOTED + r"(?:\s*,\s*" + QUOTED + r")*\s*,?\s+or\s+"
                  + QUOTED, re.I)
EXAMPLE = re.compile(r"^(\w+)\b.*?\bsuch as\s+(\S+)$", re.I)
# a list's own mark, (a) to (h), where an item starts
LETTER = re.compile(r"(?:^|(?<=[\s:]))\(([a-h])\)\s+")
MARKED = re.compile(r"^\([a-h]\)")
# a colon a list of answers follows: "...: 0, None, or ..."
COLON = re.compile(r"(?<=\w):\s+")
# "a <noun> such as X" answers by the noun's verb
ARTICLES = ("a", "an", "any", "some", "the")
NOUN_VERB = (("exception", "raise"), ("error", "raise"), ("warning", "warn"))
# the base form a step's "<doing> a ... such as X" answer is said with
BASE = {"raising": "raise", "returning": "return", "throwing": "throw",
        "using": "use", "keeping": "keep", "leaving": "leave",
        "ignoring": "ignore", "rejecting": "reject", "accepting": "accept",
        "skipping": "skip", "treating": "treat", "logging": "log"}
# the most words an answer named in the text may take (a picker's label)
MOST_WORDS = 5


def offered(text):
    """-> the answers a question's own words name (`offered_said`), as the
    picker labels them."""
    return [label for label, _ in offered_said(text)]


def offered_said(text):
    """-> [(label, the run's words)] of the answers a question's words name:
    a list after "options are", "options:", "one of:" or a "one of" that is
    no "one of the ...", "either X or Y" to the end of its sentence, or a
    list of quoted values or code spans closed by "or". an answer that ends
    "such as X" is labelled by its verb and X. [] for a single value, an
    answer past MOST_WORDS words, a list with no such phrase, or one with an
    item a clause runs on into (`PROSE`): prose is never read as answers."""
    text = " ".join((text or "").split())
    got = lettered(text)
    if got:
        return got
    for m in LISTS.finditer(text):
        either = m.group().strip().lower().startswith("either")
        got = listed(sentence(text[m.end():]), either)
        if got:
            return got
    for m in COLON.finditer(text):
        got = listed(sentence(text[m.end():]), False)
        if got:
            return got
    for m in BARE.finditer(text):
        got = listed(m.group(), False)
        if got:
            return got
    return []


def lettered(text):
    """-> [(label, the run's words)] of the first list marked (a), (b), ...
    that a colon or a list phrase opens: each item to the next mark, the
    last to the end of its sentence; the label the mark and the item's
    first MOST_WORDS words. [] for marks no colon or phrase opens."""
    runs = []
    for m in LETTER.finditer(text):
        if runs and m.group(1) == chr(ord("a") + len(runs[-1])):
            runs[-1].append(m)
        elif m.group(1) == "a":
            runs.append([m])
    run = next((r for r in runs
                if len(r) >= 2 and opens(text[:r[0].start()])), None)
    if run is None:
        return []
    out = []
    for i, m in enumerate(run):
        if i + 1 < len(run):
            words = text[m.end():run[i + 1].start()]
        else:
            words = sentence(text[m.end():])
        words = re.sub(r"(?:\s*(?:\.\.\.|[,;.])\s*)+$|\s+(?:or|and)$", "",
                       words.strip()).strip()
        words = re.sub(r"(?:\.\.\.|[,;.])+$", "", words).strip()
        if not words:
            return []
        out.append(("(" + m.group(1) + ") "
                    + " ".join(words.split()[:MOST_WORDS]), words))
    return out


def opens(before):
    """whether the words `before` a lettered list end in a colon or a list
    phrase (`LISTS`)."""
    before = before.rstrip()
    return before.endswith(":") or any(
        m.end() >= len(before) for m in LISTS.finditer(before + " "))


def said_by(first, words):
    """-> the verb an "<first> ... such as X" answer is labelled with, and a
    space; "" for an article whose noun names no verb."""
    if first.lower() in ARTICLES:
        low = words.lower()
        verb = next((v for noun, v in NOUN_VERB
                     if re.search(r"\b" + noun + r"s?\b", low)), "")
        return verb + " " if verb else ""
    return BASE.get(first.lower(), first) + " "


def unquoted(text):
    """-> `text` with each quoted value or code span blanked, its length
    kept, so a pattern matched on it never matches inside one."""
    return re.sub(QUOTED, lambda m: "_" * len(m.group()), text)


def sentence(text):
    """-> `text` to the end of its sentence (`ENDS`), never ended inside a
    quoted value or code span."""
    end = ENDS.search(unquoted(text))
    return text[:end.start()] if end else text


def cut(pattern, text):
    """-> the parts of `text` between the matches of `pattern`, as
    `re.split` gives them, with no cut inside a quoted value or code span."""
    out, at = [], 0
    for m in pattern.finditer(unquoted(text)):
        out.append(text[at:m.start()])
        at = m.end()
    return out + [text[at:]]


def listed(part, either):
    said = cut(OR if either else SPLIT, part)
    out = []
    for words in said:
        words = words.strip().rstrip(".:;").strip()
        if len(words) > 1 and words[0] == words[-1] and words[0] in "`\"'" \
                and words[0] not in words[1:-1]:
            words = words[1:-1].strip()
        elif PROSE.search(words):
            return []
        if not words:
            return []
        m = EXAMPLE.match(words)
        label = (said_by(m.group(1), words) + m.group(2).strip("`\"'.,")) \
            if m else words
        if len(label.split()) > MOST_WORDS:
            return []
        out.append((label, words))
    labels = [l for l, _ in out]
    if len(out) < 2 or len(set(labels)) != len(labels):
        return []
    return out


def asking(q, run, place=None, page="", stays=()):
    """-> the Asking a client adapter asks `q` of the run `run` with
    (`agentweft/clients/schema.py`): the question alone as its title, the
    rest as its body, under `cited` the words of each line it cites, read in
    `place` where the step quoted none (`cited.lines`; `page` is that step's
    answer), each answer with its effect and whether it takes words, the
    recommended one as a field, the answers the run named (`named`), and
    `stays`, the spec files it may change only the cited lines of
    (`cited.shut`). the server adds the notes, the later command and the data
    mark."""
    from . import cited

    title, body = titled(q)
    said = cited.lines(q, title, place=place, page=page, kept=stays)
    title = cited.retitled(title, said)
    ids = ids_of(q)
    names = dict((o["id"], o) for o in q["options"])
    return {"v": 1, "run": str(run), "question": str(q["id"]),
            "kind": str(q.get("kind") or ""), "from": str(q.get("from")),
            "step": str(q.get("step")), "title": title, "body": body,
            "options": [{"id": i, "label": names[i]["label"],
                         "effect": names[i]["effect"],
                         "words": WORDS.get(i, "none")} for i in ids],
            "free_text": ANSWER in ids or YOU_DECIDE in ids
            or OVERRIDE in ids or REQUEST in ids,
            "recommended": q.get("recommended")
            if q.get("recommended") in ids else None,
            "cites": list(q.get("cites") or []), "notes": [], "later": "",
            "data_marked": False, "named": named(q), "cited": said,
            "stays": list(stays),
            "recommends": (verbs.parse(q.get("text") or "").recommend
                           or "").strip(),
            "parts": [dict(p, cited=cited.lines(q, p["title"], p["cited"],
                                                place))
                      for p in parts_of(q)]}


def decidable(q):
    """whether `q` is a question `of_stop` offers "you decide" on when the
    flow names a lead, offered without it."""
    ids = ids_of(q)
    return YOU_DECIDE not in ids and (
        ANSWER in ids or PUT_BACK in ids or (OVERRIDE in ids
                                             and REQUEST in ids))


def leadless(q):
    """-> why `q` offers no "you decide", from its `leads` (`of_stop`): its
    flow, loaded, names no lead (NO_LEAD), the flow could not be read
    (UNREAD), or `q` was made before it said which (UNSAID); "" for a
    question that offers it or is not of that shape."""
    if not decidable(q):
        return ""
    if "leads" not in q:
        return UNSAID
    return NO_LEAD if q["leads"] is False else UNREAD if q["leads"] is None \
        else ""


NO_LEAD = "no_lead"
UNREAD = "unread"
UNSAID = "unsaid"


def words_only(q):
    """whether `q`'s one answer is the operator's words: nothing to pick."""
    return ids_of(q) == [ANSWER]


def compose(q, option, text=""):
    """-> the string `--answer` takes for `option` (and `text`) on `q`,
    byte for byte what a person types there. raises ValueError for an
    option `q` does not offer, a text it needs and lacks, and an option
    answered by resuming (`resume_args`), not by `--answer`."""
    text = (text or "").strip()
    if option not in ids_of(q):
        raise ValueError(str(option) + " is not an answer to " + q["id"]
                         + ": it takes " + ", ".join(ids_of(q)))
    if option in NEEDS_TEXT and not text:
        raise ValueError(option + " needs the text of the answer")
    if option == ANSWER:
        if ruling.handed_back(text):
            raise ValueError("an answer that opens with \"" + text[:20]
                             + "\" reads as handing the question to the"
                             " lead: to do that, pick " + YOU_DECIDE
                             + "; else say the answer another way")
        kind = ruling.kind_of(text)
        if kind is not None:
            raise ValueError("an answer that opens with \"" + kind + ":\""
                             " reads as the " + kind + " option, which "
                             + q["id"] + (" does not offer" if kind not in
                                          ids_of(q) else " offers on its own")
                             + "; say the answer another way")
        return text
    if option in (OVERRIDE, REQUEST):
        return OPENS[option] + text
    if option in (YOU_DECIDE, PUT_BACK):
        return OPENS[option] + (": " + text if text else "")
    if option == CLOSE:
        return OPENS[option] + ("; " + text if text else "")
    raise ValueError(option + " is answered by carrying the run on, not by"
                     " --answer")


def picked(q, option, text=""):
    """-> (option, text) for an answer given as one input: typed words with
    no option picked are the option their opening names (`override:`,
    `request:`, "you decide") where `q` offers it, else the run's
    free-words answer; a picked option's words that open with its own
    opener lose it, so it is composed once. raises ValueError for words
    alone on a question that takes no words, and for nothing given."""
    text = (text or "").strip()
    ids = ids_of(q)
    if option is None:
        if not text:
            raise ValueError("nothing was given: pick an answer or type one")
        kind = ruling.kind_of(text)
        if kind in ids:
            option = kind
        elif YOU_DECIDE in ids and ruling.handed_back(text):
            return YOU_DECIDE, ruling.HANDS_BACK_WORDS.sub(
                "", text, 1).lstrip(" :,.-")
        elif ANSWER in ids:
            return ANSWER, text
        else:
            raise ValueError("words alone do not answer " + q["id"]
                             + ": pick one of " + ", ".join(ids))
    if option in (OVERRIDE, REQUEST) and ruling.kind_of(text) == option:
        text = text.split(":", 1)[1].strip()
    return option, text


def resume_args(q, option, text="", cap=None):
    """-> what goes after `--resume <run>` to answer `q` with `option`, or
    with the words alone when `option` is None (`picked`): `--answer` and
    its string, nothing for a pause, the raised cap's flag for a budget
    (`cap` is `max_calls` or `max_tokens`)."""
    from .ending import FLAG_OF

    option, text = picked(q, option, text)
    if option not in ids_of(q):
        compose(q, option, text)
    if option == GO:
        return []
    if option == RAISE:
        if not (text or "").strip().isdigit():
            raise ValueError("raise needs the new cap, a whole number")
        return [FLAG_OF[cap or "max_calls"], text.strip()]
    if q["kind"] == TAKEOVER:
        raise ValueError("a takeover is not answered on resume yet")
    return ["--answer", compose(q, option, text)]


def worded(q):
    """-> the one line the text field of `q`'s form is described by: when
    words alone answer, and which picks need words."""
    names = dict((o["id"], o["label"]) for o in q["options"])
    need = [names[i] for i in ids_of(q) if i in (OVERRIDE, REQUEST, RAISE)]
    alone = "words alone answer it" if ANSWER in ids_of(q) else \
        "words alone answer it only when they open with " + ", ".join(
            OPENS[i].strip() for i in ids_of(q) if i in (OVERRIDE, REQUEST)) \
        if any(i in (OVERRIDE, REQUEST) for i in ids_of(q)) else \
        "pick an answer"
    return alone + ("; needed for: " + ", ".join(need) if need else "")


def form(q):
    """-> the flat form an MCP elicitation asks `q` with: one choice, the
    recommended one first, and one text always beside it; the choice is
    needed only where words alone answer nothing (`picked`)."""
    ids = ids_of(q)
    if q.get("recommended") in ids:
        ids = [q["recommended"]] + [i for i in ids if i != q["recommended"]]
    names = dict((o["id"], o["label"]) for o in q["options"])
    return {"type": "object",
            "properties": {
                "option": {"type": "string", "title": "answer", "enum": ids,
                           "enumNames": [names[i] for i in ids]},
                "text": {"type": "string", "title": "words",
                         "description": worded(q)}},
            "required": [] if ANSWER in ids else ["option"]}


def from_form(q, content):
    """-> (option, text) read off an elicitation's answer to `form(q)`: a
    picked option and its words, or the words alone (`picked`), checked:
    raises ValueError for anything `compose` or `resume_args` would
    refuse."""
    if not isinstance(content, dict):
        raise ValueError("the answer is not a form")
    option = content.get("option")
    text = content.get("text") or ""
    if not (option is None or isinstance(option, str)) or \
            not isinstance(text, str):
        raise ValueError("the answer's option and text are words")
    if option is not None and option not in ids_of(q):
        raise ValueError(str(option) + " is not an answer to " + q["id"])
    option, text = picked(q, option, text)
    resume_args(q, option, text)
    return option, text
