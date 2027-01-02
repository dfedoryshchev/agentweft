"""a step that asks for a ruling, and the answer that carries the run on.

a step that cannot do its work without someone deciding something says so on
a line of its own: `NEEDS: <the question>`, with `CITES:` and `OPTIONS:` under
it if it has them, or a first line of `VERDICT: park`. the run parks before
that step's gates, because a step that stopped to ask has produced nothing to
gate, and it waits for a ruling; a step that changed the place first has its
gates run on that before the park. a question that says what it would pick
(`RECOMMEND:`) and whose `SIZE:` for that pick changes no code parks nothing:
it is the step's call, and goes on as a doubt with that answer taken
(`demoted`). a step held to a red test that shows none failing and asks a
HANDOFF `QUESTION:` citing a line in the place parks the same way (`no_red`).
`--resume <run id> --answer "<text>"` (or `--answer-file <path>`) runs that
same step again with the answer at the end of its prompt, and the question,
the answer and who gave it go into decisions.md in the place the run works
in. a flow with a `lead:` step asks
that step first, and parks only when it does not decide (`lead`). a judge
whose file lists `VERDICT: spec change request` and answers it asks the same
way, with the lines after its verdict as the reason.

`REFUSED: <file>:<line> "<the line>"` is a step declining the work because
the spec says otherwise. with a cite of a line that is there, the run ends on
it as a finished run: the refusal is the answer. without one it is read as a
question, because a refusal nobody can check is somebody's opinion.

`CONFLICT: <file>:<line> "<the line>"`, with `request: <the request's
words>` on the line after it, is a step finding that the request contradicts
the spec. the older one-line form, `| <the request's words>` after the quote,
still reads. the quote is checked against
that line as the run found it, from the start snapshot, so a step cannot make
its own cite true by editing the file first. an answer may hold a CONFLICT
line for each of several spec lines, and they stop the run once, on one
question citing them all. a quote that is there stops the
run on a conflict, with the question in handoff.md; one that is not fails the
step, and so does a plan line marked `spec: contradicts` with no CONFLICT
line, unless a ruling the run holds already lets every line it cites change
(`mark_ruled`). the answer to a conflict says which one holds: `override:
<the new rule>` lets the request win and authorises that spec line to
change, and every line of a spec file the request or the answer names to
change by its exact path (`named_to_change`), and nothing else; a later CONFLICT on a line
it covers does not stop the run again. `request: <what to do instead>` keeps
the spec, adds the words to the request, and starts again from the first
step that reads it.

the lines are read by `verbs`, so one inside a code fence or a `>` quote is
not a question: a test that asserts on the string "NEEDS:" asks nothing.
"""
import ast
import builtins
import getpass
import hashlib
import keyword
import os
import re
from pathlib import Path

from agentweft.guardrails import redact, specfiles
from agentweft.guardrails.shellwrite import share_of
from agentweft.orchestrate.decisions import FILE as RULINGS_FILE

from . import lead, manifest, verbs
from .config import SPEC_CHANGE, verdict
from .handoff import CITE as CITED_LINE
from .handoff import KEYS, KNOWN, NONE_WORDS, bounds, without
from .handoff import parse as parse_handoff

PARK = "park"
ASKED = "ruling"
DECLINED = "declined"
NO_CHANGE = "no change"
NONE_AGAIN = "none after the answer"
OVERRIDE = "override"
REQUEST = "request"
ANSWERS = (OVERRIDE, REQUEST)

CITE = re.compile(r"""^\s*[`'"]?([^\s:`'"]+):(\d+)\b""")
# the quote runs to the last `"` that only a `|` or the end of the line
# follows, so a quote may hold quotes of its own
CONFLICT = re.compile(r"""^[`'"]?([^\s:`'"]+):(\d+)(?:-(\d+))?[`'"]?\s+"(.*?)"\s*"""
                      r"""(?:\|\s*(.*?))?\s*$""")
CONTRADICTS = re.compile(r"^\s*(?:-\s*)?spec:\s*contradicts\b", re.I)
BREAKS = re.compile(r"^\s*(?:-\s*)?spec:\s*breaks\b", re.I)
CITED = re.compile(r"""^-\s*([^\s:`'"]+:\d+(?:-\d+)?)\b""")


# no file has this many lines, and no mark cites this many
MOST_LINES = 10 ** 9
MOST_CITED = 10 ** 5


def line_no(digits):
    """-> the line number `digits` writes, MOST_LINES at most: python reads
    no number of thousands of digits, and a model can write one."""
    try:
        return min(int(digits), MOST_LINES)
    except ValueError:
        return MOST_LINES


def question_of(v, number=None):
    """-> the question as it is shown and kept: the NEEDS line, then the
    cites and options under it. `number` is its place among the questions
    of one answer that asks more than one."""
    out = ["NEEDS: " + ("" if number is None else str(number) + ". ")
           + v.needs]
    if v.cites:
        out.append("CITES:")
        out.extend("- " + c for c in v.cites)
    if v.options:
        out.append("OPTIONS:")
        out.extend("- " + o for o in v.options)
    return "\n".join(out)


def under(workdir, rel):
    """-> the whole path of `rel`, read from `workdir`, or None when it is
    outside it. one on a share `workdir` is not on is outside as written,
    and is never resolved: `rel` is a step's word, and resolving it asks the
    host it names. either separator splits it, on every system. one that
    cannot be resolved, a name with a NUL in it or a link that leads to
    itself, is a path of no place."""
    root = Path(workdir).resolve()
    if share_of(rel) not in ("", share_of(str(root))):
        return None
    try:
        path = (root / rel.replace("\\", "/")).resolve()
        path.relative_to(root)
    except (ValueError, OSError, RuntimeError):
        return None
    return path


def cited(said, cites, workdir):
    """-> the first of `said` and `cites` that names a line in a file under
    `workdir` that is there, or None."""
    for text in [said] + list(cites or []):
        m = CITE.match(text or "")
        if not m:
            continue
        path = under(workdir, m.group(1))
        # `is_file` raises on a name too long, or in a folder it may not read
        try:
            if path is None or not path.is_file():
                continue
            count = len(path.read_text(encoding="utf-8",
                                       errors="replace").split("\n"))
        except OSError:
            continue
        if 1 <= line_no(m.group(2)) <= count:
            return text
    return None


def spec_change_of(output):
    """-> the question a `VERDICT: spec change request` answer stops on, with
    the judge's reason: the lines after its verdict line, up to the next
    one."""
    lines = without(output).split("\n")
    reason = []
    for i, line in enumerate(lines):
        if verdict(line) != SPEC_CHANGE:
            continue
        for rest in lines[i + 1:]:
            if verdict(rest, asked=True):
                break
            if rest.strip():
                reason.append(rest.strip())
        break
    said = flat(" ".join(reason)) or "the judge did not say why"
    return ("NEEDS: the judge answered " + SPEC_CHANGE + ": the request"
            " changes the spec rather than working under it. " + said
            + "\nOPTIONS:\n- the spec may change: say which lines, and how"
            "\n- the spec holds: say what to do instead")


def asked_of(output, workdir, word=None, allowed=None, start=None):
    """-> (ASKED, the question), (DECLINED, the cited refusal) or None for an
    answer that did neither. `word` is the step's verdict and `allowed` the
    verdicts its file lists; a spec change request asks only when it is one
    of them, and otherwise is left to fail as an answer the file never
    offered. a refusal quoting what its line does not say is left to fail at
    the gates (`misquoted`)."""
    v = verbs.parse(output)
    if misquoted(output, workdir, start):
        return None
    if v.refused and not v.needs:
        cite = cited(v.refused, v.cites, workdir)
        if cite is not None:
            return DECLINED, "REFUSED: " + spanned(v.refused, workdir, start)
        v.needs = v.refused + " (refused with no line of the spec cited)"
    every = verbs.every_needs(output)
    if len(every) > 1:
        return ASKED, "\n".join(question_of(each, n)
                                for n, each in enumerate(every, 1))
    if v.needs:
        return ASKED, question_of(v)
    if word == SPEC_CHANGE and SPEC_CHANGE in (allowed or ()):
        return ASKED, spec_change_of(output)
    if verdict(output) == PARK:
        said = [l.strip() for l in without(output).split("\n")[1:]
                if l.strip()]
        return ASKED, "NEEDS: " + (said[0] if said else
                                   "the step parked and did not say on what")
    return None


def unnamed(output, key, missing=True):
    """whether the first `key:` line of `output` says none: "none", "none
    written", "no test"; `missing` when there is no such line."""
    for _, line in verbs.visible(output):
        head = verbs.key_of(line)
        if head is None or head[0] != key or head[2] or not head[3]:
            continue
        return says_none(head[1])
    return missing


def says_none(text):
    """whether `text` says none: "none", "none written", "nothing fails",
    "no test"."""
    said = (text or "").lower().strip(" .`")
    return said in NONE_WORDS or said.startswith("no ") \
        or bool(re.match(r"(none|nothing)\b", said))


def place_cites(text, workdir):
    """-> each `<file>:<line>` in `text` that is a line of a file in the
    place, once; a line of the runner's own files (decisions.md, the facts
    store) is none."""
    from agentweft.guardrails.snapshot import is_runners

    cites = []
    for m in CITED_LINE.finditer(text):
        if is_runners(path_of(m.group(1))):
            continue
        if cited(m.group(0), (), workdir) and m.group(0) not in cites:
            cites.append(m.group(0))
    return cites


NO_RED = " could not make a test fail, and asks: "
CLOSE = "close: the request already holds"
# `question.shown` hides the two lines `red_asks` writes for the lead by
# these same parts, so a reworded line is shown, never lost
LEAD_TOLD = "anything else the flow's lead decides is told to "
LEAD_TOLD_END = ", which runs again with it"
RED_NOTE_A = "the run ends with no change only by `"
RED_NOTE_B = "`, word for word, the flow's lead's or the operator's, once "
RED_NOTE_C = " says none again; anything else that is no `override:` is told" \
    " to "
RED_NOTE_D = ", and if it says none again the run stops for the operator"


def lead_closed(d, step):
    """whether `d`, a decisions.md entry, is the flow's lead closing the
    question `step` parked on when it could not make a test fail (`no_red`):
    the runner's own wording of that question, answered with the CLOSE
    option as `close_pick` recorded it. any other decision says to go on."""
    return d.why.startswith("asked by " + step + " in ") and \
        ("\n\nNEEDS: " + step + NO_RED) in d.why and \
        (lead.LEAD_DECIDED + "DECIDED: " + CLOSE + "\n") in d.why


def close_pick(step, question):
    """-> how the lead's DECIDED is read on `question`, the one `step`
    parked on when it could not make a test fail: CLOSE when the line opens
    on the option's own words, a why after them allowed, any other decision
    as written, for the step to go on with; None for any other question."""
    if not (question or "").startswith("NEEDS: " + step + NO_RED):
        return None

    def pick(decided):
        said = " ".join((decided or "").lower().split()).lstrip("`'\"*- ")
        rest = said[len(CLOSE):].lstrip() if said.startswith(CLOSE) else None
        # "holds nothing, ..." runs on as the same clause and says the
        # opposite: a why is only one set off by punctuation
        if rest is not None and (not rest or rest[0] in "`'\".,;:-(!"):
            return CLOSE, ""
        return decided, ""
    return pick


def no_red_answer(d, step):
    """-> the operator's answer in `d`, a decisions.md entry written by
    --answer, to the question `step` parked on when it could not make a test
    fail; None for an entry written any other way or to another question."""
    found = asked_and_answered(d)
    if not found or not found[0].startswith("asked by " + step + " in ") \
            or ("\n\nNEEDS: " + step + NO_RED) not in found[0]:
        return None
    return found[1]


def no_red_asked(d):
    """-> the no-red question a --answer entry `d` answered, as the run
    asked it, so a stop after it keeps that one question open."""
    return asked_and_answered(d)[0].partition(":\n\n")[2]


def said_of(output, key):
    """-> what the first `key:` line of `output` says, "" for no such
    line."""
    for _, line in verbs.visible(output):
        head = verbs.key_of(line)
        if head is not None and head[0] == key and not head[2] and head[3]:
            return head[1]
    return ""


def none_again(step, answer, output):
    """-> why the run stops when `step` says none again after the operator
    answered its no-red question with `answer`, neither the close option nor
    an `override:`: the answer and the step's own words first."""
    words = [k + ": " + said_of(output, k) for k in ("FAILS", "TEST")
             if said_of(output, k)]
    return ("the operator answered \"" + flat(answer) + "\"; " + step
            + " said none again (" + "; ".join(words or ["no reason given"])
            + "); only `" + CLOSE + "` ends the run with no change, and an"
            " `override:` makes the red-test gate judge the step")


def no_red(step, output, workdir):
    """-> the question a step held to a red test parks on when it shows no
    test failing, with no `TEST:` and no `FAILS:` line or each saying none,
    and its HANDOFF asks a `QUESTION:` that cites a line of a file in the
    place; None for any other answer, which the red-test gate judges as
    before. a question that says none asks nothing, whatever it cites, and
    a line of the runner's own files (decisions.md, the facts store) is no
    line of the place: it points at a ruling, not at the code."""
    if not unnamed(output, "TEST") or not unnamed(output, "FAILS"):
        return None
    for asked in parse_handoff(output)["questions"]:
        if says_none(asked["question"]):
            continue
        cites = place_cites(asked["question"], workdir)
        if not cites:
            continue
        return red_asks(step, flat(asked["question"]), cites, asked)
    return None


def red_asks(step, said, cites, asked):
    """-> the question a step held to a red test parks on, in the runner's
    own wording (`lead_closed` reads it back): `said`, the `cites` under it,
    and the recommendation and size of `asked`, the HANDOFF question, when
    there is one."""
    asked = asked or {}
    out = ["NEEDS: " + step + NO_RED + said]
    if cites:
        out.append("CITES:")
        out.extend("- " + c for c in cites)
    out.append("OPTIONS:")
    out.append("- " + CLOSE)
    if asked.get("recommend"):
        out.append("- " + flat(asked["recommend"]))
    out.append("- " + LEAD_TOLD + step + LEAD_TOLD_END)
    out.append(RED_NOTE_A + CLOSE + RED_NOTE_B + step + RED_NOTE_C + step
               + RED_NOTE_D)
    for key in ("recommend", "size"):
        if asked.get(key):
            out.append(key.upper() + ": " + flat(asked[key]))
    return "\n".join(out)


def no_change_claim(step, output, workdir=None):
    """-> the question a step held to a red test parks on when its `TEST:`
    line says it wrote none and no `FAILS:` line names a failure: a claim
    that there is nothing to prove red, never a test for the gate to run.
    the caller holds the effect that makes it one (the step changed no file
    of the place); None for an answer with no `TEST:` line or one that names
    a test. the step's own HANDOFF question is the one put, with what it
    cites in the place; a step that asks none is asked whether the request
    already holds, with what its `FAILS:` line says."""
    if not unnamed(output, "TEST", missing=False) \
            or not unnamed(output, "FAILS"):
        return None
    for asked in parse_handoff(output)["questions"]:
        if says_none(asked["question"]):
            continue
        cites = place_cites(asked["question"], workdir) if workdir else []
        return red_asks(step, flat(asked["question"]), cites, asked)
    heads = [head for head in (verbs.key_of(line) for _, line
                               in verbs.visible(output))
             if head is not None and head[0] in ("FAILS", "TEST")
             and not head[2] and head[3] and head[1]]
    said = [h[1] for h in sorted(heads, key=lambda h: h[0] != "FAILS")]
    return red_asks(step, "it wrote no test and changed no file of the"
                    " place, and says: " + flat(said[0] if said else "none")
                    + " does the request already hold?", [], None)


NO_CODE =re.compile(r"^(zero|none|nothing|no code|no change|0\b)")
ONE_TEST = re.compile(r"^(only )?(one|a|1) (new |unit |optional |regression )*"
                      r"test( function| case)?( only)?$")
# "zero code lines" names no code; "one line in parse.py" or "4 lines for B"
# does, wherever it sits in the SIZE
CODE_LINES = re.compile(r"\b([1-9]\d*|one|two|three|four|five|a few|several)"
                        r" (code )?lines?\b")
ASKING = ("needs", "cites", "options", "recommend", "size")
# "none if left; one line in x.py if it is ruled": a price, then the answer
# it is the price of
BRANCH = re.compile(r"^(.*?)[,\s]+if\s+(.+)$")
PARTS = re.compile(r"\s*(?:,|\bplus\b|\band\b)\s*")
# a recommendation to leave things as they are is the tree the step already
# left, so it costs nothing whatever the SIZE says the other answer costs
KEEPS = re.compile(r"^(leave|keep)( (it|them|this|that|things))?"
                   r"( (as (it|they) (is|are)|as is|alone|unchanged))?$")
SAME = {"left": "leave", "kept": "keep", "ruled": "rule", "counted": "count"}
SMALL = ("the", "and", "but", "for", "its", "it's", "that", "this", "with",
         "should", "would", "will", "is", "are", "be", "as", "if")


def no_code(size):
    """-> whether a question's SIZE says no product code changes, whatever
    the answer: zero, none, no code, or one test and nothing else, each part
    of it read on its own ("one test; no code change")."""
    said = flat(size).lower().rstrip(" .")
    if not said or CODE_LINES.search(said):
        return False
    if NO_CODE.match(said) or ONE_TEST.match(said):
        return True
    parts = [p.strip(" .") for p in PARTS.split(re.sub(r";|\.\s+", ",",
                                                         said))]
    parts = [p for p in parts if p and not p.startswith("if ")]
    return bool(parts) and all(NO_CODE.match(p) or ONE_TEST.match(p)
                               for p in parts)


def words_of(text):
    out = set()
    for w in re.findall(r"[a-z0-9]+", (text or "").lower()):
        w = SAME.get(w, w)
        if len(w) > 2 and w not in SMALL:
            out.add(w)
    return out


NOT = re.compile(r"\b(not|no|never|without|nor|cannot|\w+n't)\b")


def negated(text):
    return bool(NOT.search((text or "").lower()))


def says(recommend, cond):
    """whether `recommend` says the answer `cond` names: every word of the
    condition is in it, and both or neither are negated."""
    words = words_of(cond)
    return bool(words) and words <= words_of(recommend) \
        and negated(cond) == negated(recommend)


def priced(size, recommend):
    """-> the parts of SIZE that price the recommended answer. a SIZE that
    prices each answer on its own ("none if left; one line in x.py if a lone
    CR counts") is read on the one answer the RECOMMEND says in its own
    words; when it says none of them, or more than one, every answer is
    priced, so it costs nothing only when no answer needs code. what holds
    whichever answer is taken is kept beside it."""
    said = flat(size).lower().rstrip(" .")
    plain, branches = [], []
    for clause in re.split(r";|\.\s+", said):
        clause = clause.strip(" ,.")
        if not clause:
            continue
        m = BRANCH.match(clause)
        if m and m.group(1).strip(" ,"):
            branches.append((m.group(1).strip(" ,"), m.group(2)))
        else:
            plain.append(clause)
    named = [price for price, cond in branches if says(recommend, cond)]
    if len(named) == 1:
        return "; ".join(plain + named)
    return "; ".join(plain + [price for price, _ in branches])


def costs_nothing(size, recommend):
    """-> whether the answer the step recommends changes no product code:
    it leaves things as they are, or its part of the SIZE says no code."""
    if KEEPS.match(flat(recommend).lower().rstrip(" .")):
        return True
    return no_code(priced(size, recommend))


DOC_LINES = re.compile(r"^(only )?([1-9]\d*|one|two|three|a|a few) (doc|docs"
                       r"|documentation|spec|readme)( file)? lines?"
                       r"( (in|of|to) (docs?/\S+))?$")
LINES_IN = re.compile(r"^(only )?([1-9]\d*|one|two|three|a|a few) (lines?"
                      r"|sentences?) (in|of|to) (\S+)$")
DOC_KINDS = (".md", ".rst", ".txt", ".adoc")
# a .txt at the top of a place is as often a build input (requirements.txt,
# CMakeLists.txt) as a doc
TOP_DOC_KINDS = (".md", ".rst", ".adoc")


def a_doc(path):
    """whether `path`, as a SIZE names it, is a doc file: a doc-kind file
    under docs/ (or doc/), or at the top of the place (README.md, TASK.md).
    a doc-kind file among the code (src/api.md), code or config under docs/
    (docs/conf.py), a path that climbs (`..`) and a .txt at the top
    (requirements.txt) are not taken for one."""
    path = path.strip("`'\"").replace("\\", "/")
    path = path[2:] if path.startswith("./") else path
    parts = path.split("/")
    if ".." in parts:
        return False
    if parts[0] in ("docs", "doc"):
        return len(parts) > 1 and path.endswith(DOC_KINDS)
    return len(parts) == 1 and path.endswith(TOP_DOC_KINDS)


def doc_part(part):
    """whether one part of a SIZE prices only doc or spec lines: "one doc
    line", or lines of a doc file it names ("one line in docs/api.md")."""
    m = DOC_LINES.match(part)
    if m:
        return not m.group(7) or a_doc(m.group(7))
    m = LINES_IN.match(part)
    return bool(m) and a_doc(m.group(5))


def doc_only(size):
    """-> whether a SIZE prices only lines of the docs or the spec, or no
    code ("one doc line", "no code, 2 doc lines in docs/api.md", "one line
    in docs/api.md"). a part naming a code file, or lines with no file,
    prices code."""
    said = flat(size).lower().rstrip(" .")
    parts = [p.strip(" .") for p in PARTS.split(re.sub(r";|\.\s+", ",",
                                                         said))]
    parts = [p for p in parts if p]
    return bool(parts) and any(doc_part(p) for p in parts) and all(
        doc_part(p) or NO_CODE.match(p) or ONE_TEST.match(p)
        for p in parts)


def asks_no_code(output):
    """whether `output` asks a NEEDS question with a RECOMMEND whose answer
    changes no product code, cited or not: once the step's work passed
    every gate, nothing the run has left to do waits on the answer. a doc
    or spec line the answer would add is the person's to write, after. an
    answer asking several holds each to that."""
    v = verbs.parse(output)
    if not v.needs or not v.recommend or v.refused or v.conflict:
        return False
    return all(each.recommend and (costs_nothing(each.size, each.recommend)
                                   or doc_only(priced(each.size,
                                                      each.recommend)))
               for each in verbs.every_needs(output) or [v])


def demoted(output):
    """-> (the answer with its question taken out and kept as a DOUBTS line,
    that line) for a NEEDS whose recommended answer changes no code and
    which says what it would pick and cites no spec line, else None. such a
    question is the step's call: it goes on with the RECOMMEND as its
    answer. one that cites a spec line is a gap in the spec, which a person
    rules on. of several questions the first is read on its own lines: a
    later one's RECOMMEND answers only that one."""
    where = {}
    whole = verbs.parse(output)
    v = verbs.parse(first_asked(output), where)
    if not v.needs or whole.refused or whole.conflict or whole.cites \
            or not v.recommend or not costs_nothing(v.size, v.recommend):
        return None
    doubt = (flat(v.needs) + " assumed: " + flat(v.recommend) + " (size: "
             + flat(v.size) + ")")
    lines = output.split("\n")
    asked = set(i for key in ASKING for i in where.get(key, []))
    first = min(asked)
    kept = [(i, line) for i, line in enumerate(lines) if i not in asked]
    return "\n".join(into_doubts(kept, first, doubt)), doubt


def first_asked(output):
    """-> `output` up to its second `NEEDS:` line, whole when it has none."""
    at = [i for i, line in verbs.visible(output)
          if (verbs.key_of(line) or ("",))[0] == "NEEDS"]
    return "\n".join(output.split("\n")[:at[1]]) if len(at) > 1 else output


def into_doubts(kept, first, doubt):
    """-> the lines of `kept`, (index, line) pairs, with `doubt` under the
    DOUBTS heading of the HANDOFF block; with no block, where the question
    was, at index `first`."""
    found, _ = handoff_bounds(kept)
    out = [line for _, line in kept]
    if found is None:
        at = len([i for i, _ in kept if i < first])
        return out[:at] + ["DOUBTS: " + doubt] + out[at:]
    start, end = found
    for n in range(start + 1, end):
        head = verbs.key_of(out[n])
        if head is None or head[0] != "DOUBTS" or (head[2] and
                                                   not head[3]):
            continue
        last = n + 1
        while last < end and not heading(out[last]):
            last += 1
        items = [l for l in out[n + 1:last]
                 if not (verbs.BULLET.match(l) and verbs.BULLET.match(l)
                         .group(1).lower() in NONE_WORDS)]
        if head[1].lower() not in NONE_WORDS:
            items.insert(0, "- " + head[1])
        return out[:n] + ["DOUBTS:"] + items + ["- " + doubt] + out[last:]
    return out[:end] + ["DOUBTS:", "- " + doubt] + out[end:]


def heading(line):
    """-> whether the block reads `line` as a heading of its own: a bullet
    is one only when it is a known name in capitals."""
    head = verbs.key_of(line)
    if head is None:
        return False
    return not head[2] or (KEYS.get(head[0]) in KNOWN and head[3])


def handoff_bounds(kept):
    """-> ((start, end) positions in `kept` of its HANDOFF block, None) or
    (None, why), read the way the block itself is."""
    shown = verbs.visible("\n".join(line for _, line in kept))
    found, why = bounds(shown)
    if found is None:
        return None, why
    return (shown[found[0]][0], shown[found[1]][0]), None


def flat(text):
    return " ".join((text or "").split())


def as_found(workdir, rel, start=None):
    """-> the text of `rel`, a path from `workdir`, as the run found it, or
    None when it was not there or cannot be told.

    with a start commit or a file that was already loose, the snapshot gives
    the bytes back. a place hashed outside git has only hashes, so the file
    as it is now counts when its hash is still the one it started with. no
    snapshot at all means the run never changes the place, and the file now
    is the file it found.
    """
    path = under(workdir, rel)
    if path is None:
        return None
    if start is None or not getattr(start, "hashed", False):
        try:
            return text_now(path)
        except OSError:
            return None
    try:
        key = path.relative_to(start.root).as_posix()
    except (TypeError, ValueError):
        return None
    if start.start or key in start.loose:
        data = start.before(key)
    else:
        try:
            data = manifest.read_again(path)
        except OSError:
            return None
        known = (start.tests.get(key) or start.specs.get(key)
                 or start.product.get(key))
        if known != hashlib.sha256(data).hexdigest():
            return None
    if data is None:
        return None
    # `now_of` reads in text mode, so a file kept in CRLF has LF there
    return data.decode("utf-8", "replace").replace("\r\n", "\n").replace(
        "\r", "\n")


def conflicts(output):
    """-> [(what a CONFLICT line says, the words on a `request:` line
    straight after it or "")] for every CONFLICT line of `output`."""
    seen = verbs.visible(output)
    out = []
    for i, (_, line) in enumerate(seen):
        head = verbs.key_of(line)
        if head is None or head[0] != "CONFLICT":
            continue
        nxt = verbs.key_of(seen[i + 1][1]) if i + 1 < len(seen) else None
        out.append((head[1], flat(verbs.unquoted(nxt[1]))
                    if nxt is not None and nxt[0] == "REQUEST" else ""))
    return out


def unruled(output, workdir, start=None, ruled=None):
    """-> (what the first CONFLICT line the run stops on says, its request
    words), or None when there is none (`every_unruled`)."""
    found = every_unruled(output, workdir, start, ruled)
    return found[0] if found else None


def every_unruled(output, workdir, start=None, ruled=None):
    """-> [(what a CONFLICT line says, its request words)] for each CONFLICT
    line the run stops on, in the order given. with `ruled(file, line)`,
    which -> the ruling that already lets that spec line change or None,
    those citing a line no ruling covers, and [] when a ruling covers every
    line each one cites; a line that cannot be read is never covered."""
    found = conflicts(output)
    if ruled is None:
        return found
    out = []
    for said, words in found:
        if not all(part_ruled(part, workdir, start, ruled)
                   for part in conflict_parts(said)):
            out.append((said, words))
    return out


def part_ruled(said, workdir, start, ruled):
    """whether a ruling covers every line one cite of a CONFLICT line
    quotes (`every_unruled`); a cite that cannot be read is not covered."""
    m = CONFLICT.match(said.strip())
    if not m:
        return False
    rel, first, last, quote, _ = cite_of(m)
    lines, _, span = stood_at(workdir, rel, first, last, quote, start)
    return span is not None and all(
        ruled(rel, lines[n - 1]) is not None
        for n in range(span[0], span[1] + 1) if lines[n - 1].strip())


def stood_at(workdir, rel, first, last, quote, start=None):
    """-> (every line of `rel` as the run found it or None, why it cannot be
    read there, the lines of them `quote` stands on or None): the lines cited
    (`placed`), or, for a line the run left as it was, the one it was before
    lines the run added moved it (`moved_to`), narrowed the same way. a quote
    that is the whole of the lines cited as they are now, and only a part of
    the ones that stood there, is looked for as moved first."""
    lines, why = lines_of(workdir, rel, first, last, start)
    span = placed(lines, first, last, quote) \
        if lines is not None and quote else None
    if span is not None and flat(" ".join(lines[first - 1:last])) != quote:
        now = now_of(workdir, rel)
        there = (now or "").split("\n")[first - 1:last]
        was = moved_to(workdir, rel, first, last, quote, start, now) \
            if flat(" ".join(there)) == quote else None
        if was is not None:
            lines, why = lines_of(workdir, rel, was[0], was[1], start)
            span = placed(lines, was[0], was[1], quote) \
                if lines is not None else None
    if span is None and quote:
        now = now_of(workdir, rel)
        new = (now or "").split("\n")
        read = placed(new, first, last, quote) \
            if 1 <= first <= last <= len(new) else None
        was = moved_to(workdir, rel, read[0], read[1], quote, start, now) \
            if read is not None else None
        if was is not None:
            lines, why = lines_of(workdir, rel, was[0], was[1], start)
            span = placed(lines, was[0], was[1], quote) \
                if lines is not None else None
    if span is None and quote and lines is not None and redact.HIDDEN in quote:
        # an answer an earlier leg kept has a secret of the line hidden
        span = placed([redact.redact(l) for l in lines], first, last, quote)
    return lines, why, span


def placed(lines, first, last, quote):
    """-> (first, last), the lines of a CONFLICT cite its quote stands on, or
    None when it is not there. a cite of several lines whose quote stands on
    fewer of them is narrowed to those; one whose quote stands in more than
    one place among them keeps every line it cites, and is asked about
    whole."""
    end = runs_to(lines, first, last, quote)
    if end is None:
        return None
    # the lines as one string, each quote in it mapped back to the lines it
    # stands on: reading each range of lines apart takes minutes on a cite
    # of a whole spec
    held, owner = [], []
    for n in range(first, end + 1):
        text = flat(lines[n - 1])
        if text:
            held.append(text)
            owner.extend([n] * (len(text) + 1))
    held, found = " ".join(held), []
    at = held.find(quote) if quote else -1
    while at >= 0:
        span = owner[at], owner[at + len(quote) - 1]
        if not found or span[0] != found[-1][0]:
            found.append(span)
        at = held.find(quote, at + 1)
    if not found:
        return first, end
    least = min(found, key=lambda s: s[1] - s[0])
    if any(not (a <= least[0] and b >= least[1]) for a, b in found):
        return first, end
    return least


ONE_CITE = r"""[`'"]?[^\s:`'"]+:\d+[`'"]?\s+"[^"\n]*\""""
# a spec sentence that wraps is cited line by line: `... (continues at
# <file>:<line> "...")` or `... / <file>:<line> "..."`
TWO_CITES = re.compile(r"^(" + ONE_CITE + r")\s*(?:\(\s*continues\s+at\s+("
                       + ONE_CITE + r")\s*\)|/\s*(" + ONE_CITE
                       + r"))\s*(?:\|\s*(.*?))?\s*$", re.I)


def conflict_parts(said):
    """-> the one-line cites a CONFLICT line's words hold: two for a cite
    over two lines written `<a> (continues at <b>)` or `<a> / <b>`, the
    request words after a `|` kept on the last; else the words whole."""
    m = TWO_CITES.match((said or "").strip())
    if not m:
        return [said]
    last = m.group(2) or m.group(3)
    return [m.group(1), last + (" | " + m.group(4) if m.group(4) else "")]


def checked_conflict(said, workdir, start=None):
    """-> (the cite, as the lines the quote stands on (`placed`), the quote,
    the request words on its own line, "") for one CONFLICT line whose quote
    is at the line it cites as the run found it, or (None, None, None, what
    is wrong)."""
    m = CONFLICT.match(said.strip())
    if not m:
        return None, None, None, (
            'the CONFLICT line is not <file>:<line> "<the line>", with'
            " request: <the request's words> on the next line: " + said)
    rel, first, last, quote, cite = cite_of(m)
    if not quote:
        return None, None, None, ("the CONFLICT line cites " + cite
                                  + " and quotes nothing")
    lines, why, span = stood_at(workdir, rel, first, last, quote, start)
    if lines is None:
        return None, None, None, ("the CONFLICT line cites " + cite + ", and "
                                  + why)
    if span is None:
        return None, None, None, (
            'the CONFLICT line quotes "' + quote + '", which is not at '
            + cite + " as the run found it. quote the line as it is, or"
            " answer without a CONFLICT line")
    if span != (first, last):
        cite = rel + ":" + str(span[0]) + (
            "-" + str(span[1]) if span[1] != span[0] else "")
    return cite, quote, flat(m.group(5)), ""


def conflict_of(output, workdir, start=None, handed=(), ruled=None,
                held=None):
    """-> None for an answer with no CONFLICT line, else (the question, "")
    when the quote is at the line it cites as the run found it, or ("", what
    is wrong with it) when it is not. a quote that runs on past the cite
    (`runs_to`) is asked about citing every line it covers. an answer that
    marks a behaviour `spec: contradicts` and has no CONFLICT line is wrong
    the same way,
    unless each line it marks is one an earlier step's answer, in `handed`,
    already holds: that is the step quoting what it was given. with
    `ruled`, a CONFLICT line whose lines a ruling already lets change is
    passed over (`every_unruled`), and None comes back when every one is.
    an answer with a CONFLICT line for each of several spec lines stops on
    one question citing them all, each quote checked the same way, with the
    request's words from the first of them that carries any, a line a
    ruling covers included (`request_words`). a cite over two lines in
    either written form (`conflict_parts`) is two cites, each quote checked.
    `held` is read for the marks only (`untyped`)."""
    if verbs.parse(output).conflict is None:
        return untyped(output, handed, workdir, start, ruled, held)
    found = every_unruled(output, workdir, start, ruled)
    if not found:
        return None
    cites, quotes, words = [], [], ""
    for said, after in found:
        for part in conflict_parts(said):
            cite, quote, own, why = checked_conflict(part, workdir, start)
            if why:
                return "", why
            words = words or own or after
            if cite not in cites:
                cites.append(cite)
                quotes.append(quote)
    return question_of_conflict(cites, quotes,
                                words or request_words(output)), ""


def request_words(output):
    """-> the request's words on the first CONFLICT line of `output` that
    carries any, ruled or not, or "": the step puts them under its first
    CONFLICT line, which may be one a ruling already covers."""
    for said, after in conflicts(output):
        m = CONFLICT.match(conflict_parts(said)[-1].strip())
        words = (flat(m.group(5)) if m else "") or after
        if words:
            return words
    return ""


def marks(output):
    """-> the lines of `output` that mark a behaviour `spec: contradicts`."""
    return [line.strip().lstrip("-").strip() for _, line in
            verbs.visible(output) if CONTRADICTS.match(line)]


def broken(output):
    """-> the lines of `output` that mark a behaviour `spec: breaks` or
    `spec: contradicts`, as written."""
    return [line.strip().lstrip("-").strip() for _, line in
            verbs.visible(output)
            if BREAKS.match(line) or CONTRADICTS.match(line)]


ALREADY = re.compile(r"""^\s*(?:-\s*)?spec:\s*breaks\s+[`'"]?([^\s:`'",]+)"""
                     r""":(\d+)[`'"]?\s*,\s*already\s+at\s+[`'"]?"""
                     r"""([^\s:`'"]+):(\d+)[`'"]?\s+"(.*)"\s*$""", re.I)
FIX = re.compile(r"""^\s*-\s*behaviour:\s*fix:\s*[`'"]?([^\s:`'",]+):(\d+)""",
                 re.I)
KEPT = re.compile(r"""^\s*(?:-\s*)?spec:\s*breaks\s+[`'"]?([^\s:`'",]+)"""
                  r""":(\d+)[`'"]?\s*,\s*kept[\s.`'"]*$""", re.I)


def already_at(mark, workdir, start=None, now=False):
    """-> (the spec line, the code line) of a `spec: breaks <file>:<line>,
    already at <file>:<line> "<quote>"` mark whose quote is on that code
    line as the run found it, QUOTE_WORDS words of it or the line whole;
    with `now`, as the file is now instead. None for any other mark, a
    quote that is not there, and a code line in the spec file itself or a
    file of the runner's own."""
    from agentweft.guardrails.snapshot import is_runners

    m = ALREADY.match(mark or "")
    if not m:
        return None
    spec = path_of(m.group(1)) + ":" + m.group(2)
    rel, n, quote = path_of(m.group(3)), line_no(m.group(4)), flat(m.group(5))
    if not quote or rel == path_of(m.group(1)) or is_runners(rel):
        return None
    lines, _ = lines_of(workdir, rel, n, n, None if now else start)
    if lines is None:
        return None
    found = flat(lines[n - 1])
    if quote not in found or (quote != found
                              and quote_words(quote) < QUOTE_WORDS):
        return None
    return spec, rel + ":" + str(n)


def fix_planned(output, spec):
    """whether the plan in `output` carries a behaviour `fix: <spec line>
    for <the path>` for the spec line `spec`, `<file>:<line>`."""
    for _, line in verbs.visible(output):
        m = FIX.match(line)
        if m and path_of(m.group(1)) + ":" + m.group(2) == spec:
            return True
    return False


def mark_lines(mark):
    """-> the (kind, file, line) of every line a `spec: breaks` or `spec:
    contradicts` mark cites, its kind `breaks` or `contradicts`; an empty set
    for a mark that cites none. a range of MOST_CITED lines or more, longer
    than any spec, is its first and last line."""
    kind = "breaks" if BREAKS.match(mark or "") else "contradicts"
    out = set()
    for m in MARKED.finditer(mark or ""):
        first = line_no(m.group(2))
        last = line_no(m.group(3) or first)
        lines = range(first, last + 1) if last - first < MOST_CITED \
            else (first, last)
        out |= set((kind, path_of(m.group(1)), n) for n in lines)
    return out


def settles(said, workdir, start=None):
    """-> the `<file>:<line>` that `said`, the words of a `SETTLED BY:` line,
    cites when it quotes that line of the place as the run found it:
    QUOTE_WORDS words of it or more (`quote_words`: a heading marker, a list
    dash or a table bar is no word), starting there and at most running on into
    its paragraph (`runs_to`), the cited lines one paragraph. "" for
    anything else: no words, `none`, no quote, a line that is not there, a
    quote that is not on it, a quote of fewer words (a heading or a one-word
    line, even whole), a range across a blank line, and a file of the
    runner's own. it checks the line is there and says the quote, never that
    the line answers the question."""
    return settled_by(said, workdir, start)[0]


def settled_by(said, workdir, start=None):
    """-> (the cite `settles` reads, the quote it read there), or ("", "").
    a quoted code line may hold `"` itself, so each `"` after the opening
    one is tried as the quote's end (`readings`)."""
    from agentweft.guardrails.snapshot import is_runners

    for rel, first, last, quote, cite in readings(said):
        rel = path_of(rel)
        cite = rel + cite[cite.rindex(":"):]
        if quote_words(quote) < QUOTE_WORDS or is_runners(rel) \
                or cited(cite, (), workdir) is None:
            continue
        lines, _ = lines_of(workdir, rel, first, last, start)
        if lines is None or runs_to(lines, first, last, quote) is None \
                or not all(line.strip() for line in lines[first - 1:last]):
            continue
        return cite, quote
    return "", ""


QUOTE_OPENS = re.compile(r"""^[`'"]?([^\s:`'"]+):(\d+)(?:-(\d+))?[`'"]?\s+""")


def readings(said):
    """-> (the file, first line, last line, the quote, the cite as written)
    for each way `said`, `<file>:<line> "<quote>"` and whatever follows on
    its line, reads: the quote ending at its first closing `"`, then at
    each later `"` of the line."""
    said = (said or "").strip()
    m = QUOTE_OPENS.match(said)
    if not m or said[m.end():m.end() + 1] != '"':
        return []
    rel, first = m.group(1), line_no(m.group(2))
    last = line_no(m.group(3) or first)
    cite = rel + ":" + str(first) + ("-" + str(last) if last != first else "")
    body = said[m.end() + 1:].split("\n")[0]
    return [(rel, first, last, flat(body[:i]), cite)
            for i, ch in enumerate(body) if ch == '"']


THE_REQUEST = "the request"
REQUEST_QUOTE = re.compile(r'''^the\s+request\s+"([^"\n]*)"''', re.I)


def request_settles(said, request):
    """-> THE_REQUEST when `said`, the words of a `SETTLED BY:` line, is
    `the request "<its words>"` and the words, QUOTE_WORDS of them or more,
    are in `request`, the request the run was handed as it holds it, spaces
    aside. "" for anything else, and for a run handed none. the request is
    no file of the place and its lines are not shown numbered, so it is
    cited by name; a runner file is still never cited (`settles`). a
    request a `request:` answer amended is read piece by piece, the request
    as given and each answer's words apart: the words the runner joins them
    with (AMENDED) are no one's, and a quote across a join quotes nothing
    the person said."""
    m = REQUEST_QUOTE.match((said or "").strip())
    if not m or not request:
        return ""
    quote = flat(m.group(1))
    if quote_words(quote) < QUOTE_WORDS or not any(
            quote in flat(piece) for piece in request.split(AMENDED)):
        return ""
    return THE_REQUEST


def settling_quote(said):
    """-> the quote of a `SETTLED BY:` line's words, a place line's or the
    request's, or "" when it has none."""
    said = (said or "").strip()
    m = FIRST_QUOTE.match(said)
    if m:
        return cite_of(m)[3]
    m = REQUEST_QUOTE.match(said)
    return flat(m.group(1)) if m else ""


class Words(object):
    """a pattern of a word-led cite, found where `re` would find it: at the
    start of a word or right where the last match ended. `re` tries every
    place inside a long word as well, none of which can match, and that took
    time that grew with the square of the word."""

    PARTS = re.compile(r"""[\s:`'"(),]""")

    def __init__(self, pattern):
        self.pattern = re.compile(pattern)

    def finditer(self, text):
        at = 0
        while at <= len(text):
            m = self.pattern.match(text, at)
            if m and m.end() > at:
                yield m
                at = m.end()
                continue
            part = self.PARTS.search(text, at)
            if part is None:
                return
            at = part.end()

    def search(self, text):
        return next(self.finditer(text), None)


# the first `.` or `/` is the one the path's own run stops at, so a word
# with none is passed over in one look
MARKED = Words(r"""([^\s:`'"(),./]*[./][^\s:`'"(),]*):(\d+)(?:-(\d+))?""")


def every_ruled(rel, lines, ruled):
    """-> the ruling that lets the first of `lines`, of the spec file `rel`,
    change, when one lets each that is not blank change; else None."""
    found = None
    for line in lines:
        if not line.strip():
            continue
        d = ruled(rel, line)
        if d is None:
            return None
        found = found or d
    return found


def mark_ruled(mark, workdir, start=None, ruled=None):
    """whether a `spec: contradicts` mark cites spec lines and a ruling the
    run holds already lets every one of them, as the run found it, change.
    a cite of decisions.md names where a ruling sits, not a spec line, and a
    cite of a test file (one the mark's words list) is no spec line either:
    each is passed over, and never counts as one."""
    from agentweft.guardrails.snapshot import is_test

    found = False
    for m in MARKED.finditer(mark or ""):
        rel, first = m.group(1), line_no(m.group(2))
        bare = rel.replace("\\", "/").removeprefix("./")
        if bare == RULINGS_FILE or is_test(bare):
            continue
        last = line_no(m.group(3) or first)
        lines, _ = lines_of(workdir, rel, first, last, start)
        if lines is None or every_ruled(rel, lines[first - 1:last],
                                        ruled) is None:
            return False
        found = True
    return found


def untyped(output, handed=(), workdir=".", start=None, ruled=None,
            held=None):
    """-> None, or ("", why) for an answer whose plan marks a behaviour
    `spec: contradicts` with no CONFLICT line to stop the run on it, the
    marks an earlier step's answer in `handed` already holds left out, and
    with `ruled` the marks on lines a ruling already lets change
    (`mark_ruled`), and with `held` the marks on lines a `request:` answer
    to the runner's own question already held: that question was asked and
    answered, and typing it again would ask it twice. the spec holds by
    such an answer, so a held mark passes only on a behaviour whose `file:`
    line says it builds nothing (`builds`); any other fails, told to leave
    it out or say `file: none`."""
    given = set(flat(m) for text in handed for m in marks(text))

    def either(rel, line):
        return (ruled(rel, line) if ruled is not None else None) or \
            (held(rel, line) if held is not None else None)

    built = builds(output)
    marked, against = [], []
    for m in marks(output):
        if flat(m) in given or (ruled is not None
                                and mark_ruled(m, workdir, start, ruled)):
            continue
        if held is not None and mark_ruled(m, workdir, start, either):
            files = built.get(flat(m))
            if files is None:
                against.append(m + " (its behaviour has no file: line)")
            elif files:
                against.append(m + " (built in " + ", ".join(files) + ")")
            continue
        marked.append(m)
    said = []
    if marked:
        said.append("the answer marks " + "; ".join(marked) + " and has no"
                    ' CONFLICT line. type it as CONFLICT: <file>:<line> "<the'
                    ' line>", with request: <the request\'s words> on the'
                    " next line, or mark the behaviour another way")
    if against:
        said.append("the answer marks " + "; ".join(against) + " on lines a"
                    " request: answer to the runner's question already held,"
                    " so the spec holds there and nothing is built against"
                    " it. leave the behaviour out of the plan, or give it"
                    " file: none when nothing is built for it")
    return ("", ". ".join(said)) if said else None


def builds(output):
    """-> {a `spec: contradicts` mark, flat: what its behaviour's `file:`
    lines say the plan writes}, for every mark: [] only when a `file:` line
    of that behaviour, before or after the mark, names `none` or only the
    runner's own files (decisions.md, the facts store); the files it names
    besides (a name with a dot or a slash, there yet or not); the line
    itself when it names no file and is not `none`; None with no `file:`
    line at all. only [] says the behaviour builds nothing."""
    from agentweft.guardrails.snapshot import is_runners

    def said(rest):
        names = [n.rstrip(".") for n in NAME.findall(rest)]
        built = [n for n in names if not is_runners(path_of(n))]
        if built or names:
            return built
        first = (rest.split() or [""])[0].strip(".,;:").lower()
        return [] if first and first in NONE_WORDS else [rest.strip()]

    blocks, block = [], {"files": None, "marks": []}
    for _, line in verbs.visible(output):
        text = line.strip()
        if BEHAVIOUR.match(text):
            blocks.append(block)
            block = {"files": None, "marks": []}
        m = FILE_LINE.match(text)
        if m and m.group(1).strip():
            block["files"] = (block["files"] or []) + said(m.group(1))
        if CONTRADICTS.match(line):
            block["marks"].append(flat(text.lstrip("-").strip()))
    blocks.append(block)
    out = {}
    for b in blocks:
        for mark in b["marks"]:
            if mark not in out or out[mark] == []:
                out[mark] = b["files"]
    return out


BEHAVIOUR = re.compile(r"^-\s*behaviour:", re.I)
FILE_LINE = re.compile(r"^-?\s*file:\s*(.*)$", re.I)
NAME = re.compile(r"""[^\s,;()`'"]*[./][^\s,;()`'"]*[^\s,;()`'".]""")


# the first quoted span after a cite, for a line that goes on past its quote:
# `REFUSED: notes.md:2 "the line" is money, not notes`
FIRST_QUOTE = re.compile(r"""^[`'"]?([^\s:`'"]+):(\d+)(?:-(\d+))?[`'"]?\s+"""
                         r'''"([^"\n]*)"''')


def cite_of(m):
    """-> (the file, first line, last line, the quote, the cite as written)
    from a CONFLICT or FIRST_QUOTE match."""
    rel, first = m.group(1), line_no(m.group(2))
    last = line_no(m.group(3) or first)
    cite = rel + ":" + str(first) + ("-" + str(last) if last != first else "")
    return rel, first, last, flat(m.group(4)), cite


def lines_of(workdir, rel, first, last, start=None):
    """-> (every line of `rel` as the run found it, "") or (None, why lines
    `first` to `last` of it cannot be read). the empty piece after a last
    newline is not a line."""
    text = as_found(workdir, rel, start)
    if text is None:
        return None, rel + " " + unfound_why(workdir, rel, start)
    lines = text.split("\n")
    if len(lines) > 1 and lines[-1] == "":
        lines.pop()
    if not 1 <= first <= last <= len(lines):
        return None, (rel + " had " + str(len(lines)) + " lines when the run"
                      " started")
    return lines, ""


def unfound_why(workdir, rel, start=None):
    """-> why `as_found` has no text of `rel`: it is outside the place, it is
    a folder or will not open where the file now is all the run has, it
    changed in a place outside git, which keeps only its hash, it may hold a
    secret and changed before the run was picked up, or it was not there when
    the run started."""
    path = under(workdir, rel)
    if path is None:
        return "is outside the place"
    if start is None or not getattr(start, "hashed", False):
        try:
            if path.is_dir():
                return "is a folder, not a file"
            # a file that is there and gave `as_found` no text was refused,
            # though it may have been let go by now
            return now_read(workdir, rel)[1] or (
                "could not be read" if path.exists()
                else "was not there when the run started")
        except OSError as e:
            return "could not be read: " + type(e).__name__
    try:
        key = path.relative_to(start.root).as_posix()
    except (TypeError, ValueError):
        key = None
    if key is not None and start.unkept(key):
        return now_read(workdir, rel)[1] or specfiles.NOT_KEPT
    if key is not None and not start.start and key not in start.loose \
            and any(key in held for held in (start.tests, start.specs,
                                             start.product)):
        return now_read(workdir, rel)[1] or (
            "changed since the run started, and outside git the run"
            " keeps no copy of it as it was")
    return "was not there when the run started"


def at_line(workdir, rel, first, last, start=None):
    """-> (lines `first` to `last` of `rel` as the run found them, as one
    flat string, "") or (None, why they cannot be read)."""
    lines, why = lines_of(workdir, rel, first, last, start)
    if lines is None:
        return None, why
    return flat(" ".join(lines[first - 1:last])), ""


def runs_to(lines, first, last, quote):
    """-> the last line of `lines` that `quote` reaches, or None when it is
    not there. a quote in lines `first` to `last` ends at `last`; one that
    starts in them and runs on, unbroken, into the lines of the same
    paragraph after them ends at the line it ends on."""
    found = flat(" ".join(lines[first - 1:last]))
    if quote in found:
        return last
    end = last
    while end < len(lines) and lines[end].strip():
        end += 1
        held = flat(" ".join(lines[first - 1:end]))
        if 0 <= held.find(quote) < len(found):
            return end
        if len(held) > len(found) + len(quote):
            return None
    return None


def misquote(said, workdir, start=None, who="the answer"):
    """-> "" when `said`, `<file>:<line> "<the line>"`, quotes nothing or
    quotes what is at that line as the run found it, a quote that runs on
    into its paragraph's next lines (`runs_to`) included, else what is
    wrong."""
    said = (said or "").strip()
    m = CONFLICT.match(said) or FIRST_QUOTE.match(said)
    if not m:
        return ""
    rel, first, last, quote, cite = cite_of(m)
    if not quote:
        return ""
    lines, why = lines_of(workdir, rel, first, last, start)
    if lines is not None and runs_to(lines, first, last, quote) is not None:
        return ""
    now, held = now_read(workdir, rel)
    if held:
        why, lines = rel + " " + held, None
    elif moved_to(workdir, rel, first, last, quote, start, now) is not None:
        return ""
    if lines is None:
        return who + ' quotes "' + quote + '" from ' + cite + ", and " + why
    return (who + ' quotes "' + quote + '", which is not at ' + cite
            + " as the run found it")


def text_now(path):
    """-> the text of the file at `path`, one another process holds for a
    moment waited for (`manifest.read_again`)."""
    text = manifest.read_again(path).decode("utf-8", "replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def now_read(workdir, rel):
    """-> (the text of `rel`, a path from `workdir`, as it is now, "") or
    (None, why it could not be read), the why "" for one that is not there."""
    path = under(workdir, rel)
    if path is None:
        return None, ""
    try:
        return text_now(path), ""
    except ValueError:
        return None, ""
    except OSError as e:
        # in a folder shut to this user nothing says whether the file is there
        there = isinstance(e, PermissionError) or os.path.lexists(path)
        return None, "could not be read: " + type(e).__name__ \
            if there and not os.path.isdir(path) else ""


def now_of(workdir, rel):
    """-> the text of `rel`, a path from `workdir`, as it is now, or None."""
    return now_read(workdir, rel)[0]


def moved_to(workdir, rel, first, last, quote, start=None, now=None):
    """-> (first, last), the lines as the run found them that `quote` reads
    at lines `first` to `last` of `rel` as it is now (`now`, read here when
    None), when each line it reads at is one the run left as it was and
    lines the run added moved (`specfiles.stayed`); else None. a line the run
    rewrote or added is never one."""
    was = as_found(workdir, rel, start)
    now = now_of(workdir, rel) if now is None else now
    if was is None or now is None:
        return None
    new = now.split("\n")
    if not 1 <= first <= last <= len(new):
        return None
    end = runs_to(new, first, last, quote)
    if end is None:
        return None
    kept = specfiles.stayed(was, now)
    found = [kept.get(n) for n in range(first, end + 1) if new[n - 1].strip()]
    if not found or None in found:
        return None
    return min(found), max(found)


def ruled_quote(said, workdir, start=None, ruled=None):
    """-> the ruling that covers the spec lines `said`, `<file>:<line> "<the
    line>"`, quotes, or None. a cite of several lines is read at those its
    quote stands on (`placed`). the quote is held to those lines as the run
    found them, each one a ruling lets change, or to them as the run's own
    edit left them, each a line it changed (`specfiles.became`) standing in
    for a line a ruling lets change or added where one lets a line be, or a
    line it left as it was, moved by lines added above it
    (`specfiles.stayed`), that a ruling lets change."""
    text = (said or "").strip()
    m = CONFLICT.match(text) or FIRST_QUOTE.match(text)
    if ruled is None or not m:
        return None
    rel, first, last, quote, _ = cite_of(m)
    if not quote:
        return None
    lines, _ = lines_of(workdir, rel, first, last, start)
    span = placed(lines, first, last, quote) if lines is not None else None
    if span is not None:
        return every_ruled(rel, lines[span[0] - 1:span[1]], ruled)
    was, now = as_found(workdir, rel, start), now_of(workdir, rel)
    if now is None:
        return None
    new = now.split("\n")
    if was is None or not 1 <= first <= last <= len(new):
        return None
    span = placed(new, first, last, quote)
    if span is None:
        return None
    stood = specfiles.became(was, now)
    kept = specfiles.stayed(was, now)
    found = None
    for n in range(span[0], span[1] + 1):
        if not new[n - 1].strip():
            continue
        if n not in stood and n not in kept:
            return None
        d = ruled(rel, stood[n] if stood.get(n) is not None else new[n - 1])
        if d is None:
            return None
        found = found or d
    return found


WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
IDLE = set(keyword.kwlist + [k.lower() for k in keyword.kwlist]) | {
    "all", "and", "any", "are", "but", "can", "each", "for", "from", "has",
    "have", "its", "not", "one", "than", "that", "the", "then", "this",
    "was", "were", "when", "which", "will", "with"}


def words(text):
    """-> the words of `text` a test and a spec line can share, lower case:
    names of three letters or more that are not a keyword or a filler."""
    return {w.lower() for w in WORD.findall(text or "")
            if len(w) > 2 and w.lower() not in IDLE}


BUILTINS = {w.lower() for w in dir(builtins)}


def code_words(source):
    """-> the `words` of the names and string constants python `source`'s
    code reads: no comment, no docstring or other bare string, no assert
    message, which say things in English and read nothing, and no builtin
    name (`list(`, `next(`), which any test may call. a builtin's name in a
    string constant is data the test pins (`["type"]`) and counts. empty for
    source that does not parse."""
    try:
        tree = ast.parse(source or "")
    except SyntaxError:
        return set()
    prose = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            prose.add(id(node.value))
        if isinstance(node, ast.Assert) and node.msg is not None:
            prose.update(id(n) for n in ast.walk(node.msg))
    said = []
    for node in ast.walk(tree):
        if id(node) in prose:
            continue
        if isinstance(node, ast.Name):
            named = node.id
        elif isinstance(node, ast.Attribute):
            named = node.attr
        elif isinstance(node, ast.arg):
            named = node.arg
        elif isinstance(node, ast.keyword) and node.arg:
            named = node.arg
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            said.append(node.value)
            continue
        else:
            continue
        if named.lower() not in BUILTINS:
            said.append(named)
    return words(" ".join(said))


JS_TOKEN = re.compile(r"//[^\n]*|/\*.*?(?:\*/|\Z)"
                      r"|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'"
                      r"|`(?:\\.|[^`\\])*`|[A-Za-z_$][\w$]*", re.S)
JS_TITLE = re.compile(r"\b(describe|it|test)(\.\w+)*\s*\(\s*$")
JS_IDLE = {
    "async", "await", "break", "case", "catch", "class", "const", "continue",
    "debugger", "default", "delete", "else", "export", "extends", "false",
    "finally", "function", "import", "instanceof", "let", "new", "null",
    "return", "super", "switch", "this", "throw", "true", "try", "typeof",
    "undefined", "var", "void", "while", "yield", "require", "module",
    "exports", "console", "describe", "test", "expect", "jest", "beforeeach",
    "aftereach", "beforeall", "afterall", "tobe", "toequal", "tostrictequal",
    "tocontain", "tohavelength", "tohaveproperty", "tomatch", "tothrow",
    "tobenull", "tobeundefined", "tobedefined", "tobetruthy", "tobefalsy",
    "resolves", "rejects", "mock", "spyon", "assert", "equal", "deepequal",
    "strictequal", "deepstrictequal"}


def js_words(source):
    """-> the `words` of the names and string literals js `source`'s code
    reads, the way `code_words` reads python: no comment, no test title (the
    first string of `describe(`, `it(`, `test(`), which say things in
    English, and no keyword or test runner name, which any test may use."""
    said = []
    for m in JS_TOKEN.finditer(source or ""):
        tok = m.group(0)
        if tok.startswith(("//", "/*")):
            continue
        if tok[0] in "\"'`":
            if not JS_TITLE.search(source[max(0, m.start() - 80):m.start()]):
                said.append(tok[1:-1])
            continue
        if tok.lower() not in JS_IDLE:
            said.append(tok)
    return words(" ".join(said))


def quoted_as_found(said, workdir, start=None):
    """-> the spec lines `said`, `<file>:<line> "<the line>"`, quotes, as the
    run found them, or None: read at their number then or, cited where they
    are now, from the lines they stand in for (`specfiles.became`) or, for a
    line the run left as it was and lines it added moved, from that line
    (`specfiles.stayed`). an added line stands in for none. a cite of
    several lines is read at those its quote stands on (`placed`). nothing
    here reads the spec as the run left it beyond placing the quote."""
    text = (said or "").strip()
    m = CONFLICT.match(text) or FIRST_QUOTE.match(text)
    if not m:
        return None
    rel, first, last, quote, _ = cite_of(m)
    was, now = as_found(workdir, rel, start), now_of(workdir, rel)
    if not quote or was is None:
        return None
    now = now or ""
    lines = was.split("\n")
    span = placed(lines, first, last, quote) \
        if 1 <= first <= last <= len(lines) else None
    if span is not None:
        return lines[span[0] - 1:span[1]]
    new = now.split("\n")
    span = placed(new, first, last, quote) \
        if 1 <= first <= last <= len(new) else None
    if span is None:
        return None
    stood = specfiles.became(was, now)
    kept = specfiles.stayed(was, now)
    found = []
    for n in range(span[0], span[1] + 1):
        if stood.get(n) is not None:
            found.append(stood[n])
        elif n in kept:
            found.append(lines[kept[n] - 1])
    return found


def spanned(said, workdir, start=None):
    """-> `said`, `<file>:<line> "<the line>"`, with its cite the lines its
    quote covers as the run found them, when the quote runs on past the
    lines it cites; else `said` as it was."""
    text = (said or "").strip()
    m = CONFLICT.match(text) or FIRST_QUOTE.match(text)
    if not m:
        return said
    rel, first, last, quote, _ = cite_of(m)
    lines, _ = lines_of(workdir, rel, first, last, start)
    end = runs_to(lines, first, last, quote) \
        if lines is not None and quote else None
    if end is None or end == last:
        return said
    return (text[:m.start(1)] + rel + ":" + str(first) + "-" + str(end)
            + text[m.end(3 if m.group(3) else 2):])


def misquoted(output, workdir, start=None):
    """-> what is wrong with the quote of a REFUSED line, or "". a cite of a
    line that is not there is no cite, and is read as a question instead."""
    v = verbs.parse(output)
    if not v.refused or v.needs or cited(v.refused, [], workdir) is None:
        return ""
    return misquote(v.refused, workdir, start, "the REFUSED line")


def request_of(output):
    """-> the words on a `request:` line straight after the CONFLICT line,
    or "". a `request:` anywhere else in the answer is not them."""
    seen = verbs.visible(output)
    for i, (_, line) in enumerate(seen):
        head = verbs.key_of(line)
        if head is None or head[0] != "CONFLICT":
            continue
        nxt = verbs.key_of(seen[i + 1][1]) if i + 1 < len(seen) else None
        if nxt is not None and nxt[0] == "REQUEST":
            return flat(verbs.unquoted(nxt[1]))
        return ""
    return ""


def in_order(names):
    """-> `names` as a sentence names them, in the order given."""
    return names[0] if len(names) == 1 else \
        ", ".join(names[:-1]) + " and " + names[-1]


def question_of_conflict(cites, quotes, words):
    """-> the question a conflict stops on: `cites` are the spec lines the
    request contradicts, each with its quote in `quotes`, in the order the
    step gave them."""
    named = in_order(cites)
    out = ["NEEDS: the request contradicts " + named
           + ". which one holds?", "CITES:"]
    out.extend("- " + c + ' - "' + q + '"' for c, q in zip(cites, quotes))
    if words:
        out.append('- the request - "' + words + '"')
    out.extend(["OPTIONS:",
                "- override: <the new rule>. the request wins, and " + named
                + " may change to match it, nothing else",
                "- request: <what to do instead>. the spec holds; the words"
                " are added to the request and the run starts again from its"
                " first step that reads the request"])
    return "\n".join(out)


def question_of_start_tests(step, red):
    """-> the question a start test gone red stops the run on. `red` is
    [(test id, what it said)]."""
    out = ["NEEDS: " + step + " wrote product code, and "
           + ("a test" if len(red) == 1 else str(len(red)) + " tests")
           + " the run started with, green then, "
           + ("fails" if len(red) == 1 else "fail")
           + " against it now. which one holds?", "CITES:"]
    out.extend("- " + test + ' - "' + flat(said) + '"' for test, said in red)
    out.extend(["OPTIONS:",
                "- override: <why the change holds>. name each test above, or"
                " quote the spec line that decides it, and the change stands",
                "- request: <what to do instead>. the tests hold; the words"
                " are added to the request and the run starts again from its"
                " first step that reads the request"])
    return "\n".join(out)


START_TESTS_ASKED = re.compile(r"^NEEDS: \S+ wrote product code, and (?:a test"
                               r"|\d+ tests) the run started with, green then,")
# a parametrized case, or a folder, may hold a space, and a case ` - "` too
START_TEST_CITED = re.compile(r'^- ((?:(?!::| - ").)+::[^\[]+?(?:\[.*?\])?)'
                              r' - "')


def start_tests_asked(question):
    """-> the test ids the question a start test gone red stops the run on
    names (`question_of_start_tests`), read from the runner's own form; []
    for any other question."""
    lines = (question or "").split("\n")
    if not START_TESTS_ASKED.match(lines[0]):
        return []
    out = []
    for line in lines[1:]:
        if line.strip() == "OPTIONS:":
            break
        m = START_TEST_CITED.match(line)
        if m:
            out.append(m.group(1))
    return out


def kind_of(answer):
    """-> OVERRIDE, REQUEST or None, from the word the answer starts with."""
    m = re.match(r"\s*(\w+)\s*:", answer or "")
    if m and m.group(1).lower() in ANSWERS:
        return m.group(1).lower()
    return None


YOU_DECIDE = "you decide"
HANDS_BACK_WORDS = re.compile(r"\s*you\s+decide(?!\w)", re.I)
# the word a hand-back opened with before, still read so answers already
# given replay
YOURS = "yours"


def handed_back(answer):
    """whether the answer opens with the words YOU_DECIDE (any case, with or
    without a colon and more words), or the older YOURS and a colon: the
    operator hands the call back, and the flow's lead decides each later
    question of its own by its recommendation. never one of ANSWERS: a
    conflict's answer says which side holds."""
    if HANDS_BACK_WORDS.match(answer or ""):
        return True
    m = re.match(r"\s*(\w+)\s*:", answer or "")
    return bool(m) and m.group(1).lower() == YOURS


def carries_on(found, answer):
    """whether `answer`, given on the parked leg `found` (its manifest), is
    taken as carrying it on and answers nothing: a hand-back on a park that
    asked no question."""
    from . import stops

    return (answer is not None and found is not None
            and found.question is None and handed_back(answer)
            and (found.data.get("stopped") or {}).get("cause")
            == stops.PARKED)


def authorised(question):
    """-> the spec lines a conflict's question cites, the ones an override
    may change."""
    out = []
    for line in (question or "").split("\n"):
        m = CITED.match(line.strip())
        if m:
            out.append(m.group(1))
    return out


AMENDED = "\n\nadded after a spec conflict, and it decides where the two" \
    " disagree:\n\n"


def amended(task, answer):
    """-> the request with a `request:` answer added after it. the request
    as it was given stays word for word, first."""
    words = answer.strip()[len(REQUEST) + 1:].strip()
    return (task or "").rstrip("\n") + AMENDED + words + "\n"


def given(task):
    """-> the request as it was given, without the words `request:` answers
    added after it."""
    return (task or "").split(AMENDED, 1)[0]


SENTENCES = re.compile(r"(?<=[.!?;])\s+|\n")
TOKENS = re.compile(r"[^\s,;]+|[,;]")
CHANGE = re.compile(r"(?:update|change|rewrite|edit|amend|revise)s?")
CHANGED = re.compile(r"(?:updated|changed|rewritten|edited|amended|revised)")
MODAL = ("may", "must", "should", "will", "can")
# after one of these, "change" is a noun: "make the change rules/x.md asks for"
DETERMINER = {"a", "an", "the", "this", "that", "these", "those", "each",
              "every", "any", "some", "another", "my", "your", "our", "its",
              "his", "her", "their"}
# a name the list reaches after a comma or `and` stays in it only when one of
# these follows: any other word may be the verb of a clause the name is the
# subject of ("update docs/api.md and rules/x.md went stale"), and a verb
# cannot be told from a noun by its spelling, so such a name is left out
GOES_ON = {"to", "so", "too", "accordingly", "also", "both", "for", "with",
           "in", "now", "first", "then", "again", "alike", "together", "by",
           "from", "on", "at", "where", "wherever", "if", "when", "once"}
AS_WHAT = {"well", "needed", "required", "necessary"}
RELATIVE = {"which", "that", "who", "whose", "whom"}
OPENS = {"and", "both", "then", "so", "now", "also"}
CLOSES = re.compile(r"""[.:!?)\]][`'"\])]*$""")


def path_of(name):
    """-> a name as it is written in a sentence, as a path from the place:
    quotes and the sentence's own stops taken off, `\\` read as `/`."""
    name = name.strip("`'\"()[]").rstrip(".:!?").strip("`'\"()[]")
    name = name.replace("\\", "/")
    return name[2:] if name.startswith("./") else name


def word(tok):
    return tok.strip("`'\"()[].:!?").lower()


def goes_on(toks, i):
    """whether the words from `toks[i]` go on with the name before them
    rather than open a clause it is the subject of (`GOES_ON`, `as well`,
    `as needed`)."""
    said = word(toks[i])
    if said == "as":
        return i + 1 < len(toks) and word(toks[i + 1]) in AS_WHAT
    return said in GOES_ON


def objects(toks, i, specs):
    """-> the spec files of the list of names that starts at `toks[i]`,
    after a verb asking to change them. the list holds spec paths only, and
    ends at the first name that is not one. the first name is the verb's
    object whatever follows it ("update docs/api.md examples"); a name the
    list reaches after a comma or `and` may be the subject of a clause of
    its own, so it stays only before the sentence's end, another joint or a
    word that goes on with it (`goes_on`), and never before a relative after
    a comma ("..., which stays the reference")."""
    out = []
    while i < len(toks):
        name = path_of(toks[i])
        if name not in specs:
            break
        later = bool(out)
        if CLOSES.search(toks[i]) or i + 1 == len(toks) or toks[i + 1] == ";":
            out.append(name)
            break
        j = i + 1
        comma = toks[j] == ","
        if comma:
            j += 1
        if j < len(toks) and word(toks[j]) == "and":
            j += 1
        if j > i + 1:
            if later and comma and j < len(toks) \
                    and word(toks[j]) in RELATIVE:
                break
            out.append(name)
            i = j
            continue
        if not later or goes_on(toks, i + 1):
            out.append(name)
        break
    return out


def opens(toks, i):
    """whether the name at `toks[i]` opens its clause."""
    if i == 0:
        return True
    before = toks[i - 1]
    return before in (",", ";") or bool(CLOSES.search(before)) \
        or word(before) in OPENS


def subjects(toks, k, specs):
    """-> the spec files of the list of names that ends at `toks[k]`, as the
    subject of a verb saying they change. a name the list reaches back to
    that does not open its clause ("keep rules/x.md, docs/api.md must
    change") is the object of another verb, and is left out."""
    chain = []
    i = k
    while i >= 0 and path_of(toks[i]) in specs \
            and not (chain and CLOSES.search(toks[i])):
        chain.insert(0, i)
        j = i - 1
        if j >= 0 and word(toks[j]) == "and":
            j -= 1
        if j >= 0 and toks[j] == ",":
            j -= 1
        if j == i - 1:
            break
        i = j
    while chain and not opens(toks, chain[0]):
        chain.pop(0)
    return [path_of(toks[n]) for n in chain]


# the sentence an operator is told to open a whole spec file with, one
# `named_to_change` opens it by wherever it stands in an answer
OPENS_FILE = "update {file}."


def named_to_change(text, specs):
    """-> the spec files, of the paths from the place in `specs`, that a
    sentence of `text` asks to change by naming each by its exact path:
    `update docs/api.md and rules/api-shape.md`, or `docs/api.md must
    change`. a list of names stops at its clause (`objects`, `subjects`). a
    folder or a glob is no spec file, and a sentence with a no or a not in
    it names nothing."""
    specs = set(specs or ())
    out = set()
    for sentence in SENTENCES.split(text or ""):
        if negated(sentence):
            continue
        toks = TOKENS.findall(sentence)
        for k, tok in enumerate(toks):
            said = word(tok)
            if CHANGE.fullmatch(said) and not CLOSES.search(tok) and not (
                    k and word(toks[k - 1]) in DETERMINER):
                i = k + 1
                if i < len(toks) and word(toks[i]) == "the":
                    i += 1
                out.update(objects(toks, i, specs))
            if said == "change" or (said == "be" and k + 1 < len(toks)
                                    and CHANGED.fullmatch(word(toks[k + 1]))):
                e = k - 1
                if e >= 0 and word(toks[e]) in MODAL:
                    e -= 1
                if e >= 0:
                    out.update(subjects(toks, e, specs))
    return out


def files_to_change(answer, request, specs):
    """-> {spec file: who named it, "the request" or "the answer"} for an
    `override:` answer and the request it lets win."""
    out = dict((rel, "the request") for rel in
               named_to_change(given(request), specs))
    for rel in named_to_change(answer, specs):
        out[rel] = "the answer" if rel not in out \
            else "the request and the answer"
    return out


SAID_BACK = "said-back.txt"


def specs_named(answer, question):
    """-> the spec files the conflict's `question` cites, in its order, that
    a `request:` answer names by path, bare or with a line: a request keeps
    the spec, so such an answer may be asking for an edit it cannot make. a
    cited code or test file is no spec (`snapshot.is_spec`, the run's spec
    globs), so a request naming it is taken as given. case is folded on
    Windows; a folder, a glob or another file names none."""
    from agentweft.guardrails.snapshot import is_spec

    def same(a, b):
        return os.path.normcase(a) == os.path.normcase(b)

    cited = []
    for m in MARKED.finditer(question or ""):
        rel = path_of(m.group(1))
        if rel not in cited and is_spec(rel):
            cited.append(rel)
    words = [path_of(t) for t in TOKENS.findall(answer or "")]
    words += [path_of(m.group(1)) for m in MARKED.finditer(answer or "")]
    return [rel for rel in cited if any(same(rel, w) for w in words)]


def said_back(folder, answer):
    """whether `answer` was said back once already on the run in `folder`
    (the same words, spacing aside): the second entry is taken as given.
    the first is kept there; an unreadable or unwritable file reads as not
    said, so the answer is said back again rather than taken unread."""
    words = redact.redact(" ".join((answer or "").split()))
    path = Path(folder) / SAID_BACK
    try:
        if path.read_text(encoding="utf-8").strip() == words:
            return True
    except OSError:
        pass
    try:
        path.write_text(words + "\n", encoding="utf-8")
    except OSError:
        pass
    return False


def files_named(d, asked, request, specs):
    """-> `files_to_change` for `d` when it is an `override:` answer, given
    with --answer, to a question the runner asked about spec lines (`asked`,
    as `answers_lines` reads it), else {}."""
    found = asked_and_answered(d)
    m = ASKED_IN.match(d.why)
    if not found or kind_of(found[1]) != OVERRIDE or not m \
            or not (asked or {}).get(m.group(1)) or picked(d):
        return {}
    return files_to_change(found[1], request, specs)


QUOTED = re.compile(r'"([^"\n]+)"')
# a quote of two words or fewer is in almost any spec, and would cover
# every test the ruling was asked about by accident
QUOTE_WORDS = 3


def quote_words(quote):
    """-> how many words `quote` has: the pieces between spaces with a letter
    or a digit in them, so a heading marker, a list dash or a table bar is
    none."""
    return sum(1 for piece in (quote or "").split() if re.search(r"\w", piece))


ANSWERED = "\n\nanswered:\n\n"
ANSWERED_BY = "\n\nanswered by "
ANSWERED_END = ", with --answer"


def asked_and_answered(d):
    """-> (the body up to the answer, the answer) of a decisions.md entry
    written by --answer, None for an entry written any other way."""
    why = d.why
    if not why.startswith("asked by ") or not why.endswith(ANSWERED_END):
        return None
    # the question before the answer is a step's words and may hold the
    # markers itself; the runner's own are the last ones in the body
    asked, sep, rest = why.rpartition(ANSWERED)
    if not sep:
        return None
    return asked, rest.rpartition(ANSWERED_BY)[0].strip()


def answer_part(lines):
    """-> (first, last), the 1-based numbers among `lines`, the lines of one
    decisions.md entry written by --answer from its heading on, of the lines
    the person's answer takes; None when it has none. never the heading, the
    question asked, the runner's sentence of what the answer lets change, nor
    the closing `answered by` line."""
    marks = [i for i in range(2, len(lines)) if lines[i - 1] == "answered:"
             and not lines[i - 2] and not lines[i]]
    ends = [i for i in range(1, len(lines) + 1)
            if lines[i - 1].startswith(ANSWERED_BY.strip() + " ")
            and lines[i - 1].endswith(ANSWERED_END)]
    if not marks or not ends:
        return None
    first, last = marks[-1] + 2, ends[-1] - 2
    if last - first >= 2 and not lines[last - 2] and (
            lines[last - 1] == scope("", REQUEST)
            or lines[last - 1].startswith(LETS)):
        last -= 2
    return (first, last) if first <= last else None


def answered(d):
    """-> the answer in a decisions.md entry written by --answer, "" for an
    entry written any other way."""
    found = asked_and_answered(d)
    return found[1] if found else ""


PICKED = ", the flow's lead, picking under the operator's " + YOU_DECIDE \
    + " ("


def picked_by(lead, who):
    """-> who answered, as the runner writes it for the lead's pick of a
    conflict's or a test park's answer under the operator's YOU_DECIDE."""
    return lead + PICKED + who + ")"


def picked(d):
    """whether `d` is the lead's pick under the operator's YOU_DECIDE, read
    off the `answered by` line the runner writes after the answer
    (`picked_by`), never off the answer's words. such a pick lets change
    only what the question it answers cites, as the leg's record keeps it:
    its why may quote a spec line, name a spec file or a test, and none of
    that lets anything change. the lead's step id may hold any character,
    so any `answered by` line holding the pick's marker is a pick, whole
    form or not: one read as neither form keeps the pick's narrower reach."""
    if not asked_and_answered(d):
        return False
    return PICKED in d.why.rpartition(ANSWERED_BY)[2][:-len(ANSWERED_END)]


ASKER = re.compile(r"^asked by \S+ in (\S+):\n\n")


def settled(d):
    """-> (the run the question was asked in, the question) of a
    decisions.md entry that answers one: written by --answer or by the
    lead's decision. None for an entry written any other way."""
    found = asked_and_answered(d)
    if found:
        body = found[0]
    elif lead.decided_of(d.why) is not None:
        body = d.why.rpartition(lead.LEAD_DECIDED)[0]
    else:
        return None
    m = ASKER.match(body)
    return (m.group(1), body[m.end():]) if m else None


CAPPED = re.compile(r"^carried \S+ on with the ")


def capped(run_id, moved, why):
    """-> (the decisions.md heading, its body) for caps raised to carry
    `run_id` on: `moved` names them, `why` is why that run stopped."""
    return ("carried " + run_id + " on with the " + ", the ".join(moved),
            why or "the caps were changed before carrying on.")


def own_words(d):
    """-> what a decisions.md entry itself says, keyed on how the runner
    wrote it: for --answer its heading and the answer, for the lead its
    heading and its DECIDED and why lines, never the question either was
    asked; for raised caps the heading alone, never the stop it carried on
    from. an entry written any other way (by hand) is all its own words."""
    said = answered(d)
    if said:
        return d.decided + "\n" + said
    decided = lead.decided_of(d.why)
    if decided is not None:
        return d.decided + "\n" + decided
    if CAPPED.match(d.decided):
        return d.decided
    return d.decided + "\n" + d.why


def names_test(text, test):
    """whether `text` names `test` by its id, with or without the folders
    before the file and the parameters after the name."""
    # a case may hold a slash of its own: `test_a.py::test_url[a/b]`, and what
    # follows it, `b]`, may end the id of another test
    path, sep, name = test.partition("::")
    if not sep and test.endswith("]"):
        path, sep, name = test.partition("[")
    short = path.rsplit("/", 1)[-1] + sep + name
    for t in (short, short.split("[")[0]):
        if t and re.search(r"(?<![\w.-])" + re.escape(t) + r"(?!\w)", text or "",
                     re.I):
            return True
    return False


def spec_quoted(text, workdir, start):
    """whether `text` quotes, between double quotes, a line of a spec file
    as the run found it."""
    quotes = [flat(q) for q in QUOTED.findall(text or "")
              if len(q.split()) >= QUOTE_WORDS]
    if not quotes or start is None or not getattr(start, "hashed", False):
        return False
    for rel in sorted(start.specs):
        try:
            found = as_found(workdir, start.from_place(rel), start)
        except ValueError:
            continue
        lines = [flat(l) for l in (found or "").split("\n")]
        if any(q in l for q in quotes for l in lines):
            return True
    return False


def covering(decided, test, workdir, start=None):
    """-> the decisions.md entry that lets `test`, green when the run started,
    be red now, or None. it names the test in its own words, or it is an
    --answer that quotes the spec line that decides it as the run found it
    and answers a question naming the test. a lead decides inside the tests
    it was given, so its quote never covers one by the question alone. an
    answer of `request:` keeps what the run started with, so it never covers
    one. the lead's pick (`picked`) covers only a start test the runner's
    question it answers names (`start_tests_asked`)."""
    for d in decided:
        said = answered(d)
        if kind_of(said or d.decided) == REQUEST:
            continue
        if picked(d):
            found = settled(d)
            if found and test in start_tests_asked(found[1]):
                return d
            continue
        own = own_words(d)
        if names_test(own, test):
            return d
        if said and names_test(d.why, test) and \
                spec_quoted(own, workdir, start):
            return d
    return None


ASKED_IN = re.compile(r"^asked by \S+ in (\S+):\n")
EDITS_ASKED = " the run started with. may "
TEST_EDITS = "test-edits"


def edits_asked(tests, held=False, textless=False):
    """-> what the runner writes in a leg's record of its stop when it parks
    the leg on its own test-edit question: its id and the tests it named.
    `held` is a park of the test-edits check on tests a step changed, whose
    answer has to decide it (`decides_edits`), `textless` that the start
    text of none of them was kept (`textless_edits`)."""
    out = {"id": TEST_EDITS, "tests": list(tests)}
    if held:
        out["held"] = True
    if textless:
        out["textless"] = True
    return out


def held_edits(stopped):
    """whether a leg's record of its stop is the test-edits check's park on
    tests a step changed, read from what the runner wrote, never from the
    question's words."""
    said = (stopped or {}).get("runner") or {}
    return said.get("held") is True and bool(asked_edits(stopped))


def textless_edits(stopped):
    """whether that park is on files alone whose text at the start was not
    kept: no step can put one back, and there is no diff to hand the flow's
    lead, so an `override:` is the one answer that decides it."""
    said = (stopped or {}).get("runner") or {}
    return held_edits(stopped) and said.get("textless") is True


PUT_BACK = re.compile(r"\b(?:put\b[^.;\n]{0,40}?\bback|restore|revert|undo)\b"
                      r"|\bas (?:they|it) (?:were|was)\b", re.I)


def decides_edits(answer, stopped=None):
    """whether an answer to the test-edits check's park decides it: an
    `override:` lets the change stand, and one that says to put the tests
    back sends the step again to do so, unless the park is one no step can
    put back (`textless_edits` of `stopped`). any other answer decides
    nothing: the step would run again with the tests still changed and the
    check would park on them once more."""
    return kind_of(answer) == OVERRIDE or not textless_edits(stopped) \
        and bool(PUT_BACK.search(answer or ""))


def asked_edits(stopped):
    """-> the tests the runner's own test-edit question named, read from a
    leg's record of its stop (`manifest.json` `stopped`); () for a stop on
    anything else, a step's question in the same words included."""
    said = (stopped or {}).get("runner") or {}
    if said.get("id") != TEST_EDITS or not isinstance(said.get("tests"),
                                                      list):
        return ()
    return tuple(t for t in said["tests"] if isinstance(t, str))


def answers_edits(d, test, asked, handed=None):
    """whether `d` is an `override:` answer, given with --answer, to the
    question a test edit parked a leg on, and that question named `test`.
    `asked` is {run id: the tests its record says the runner asked about},
    so a step's own question in the runner's words is never taken for it.
    a hand-back answer to the lead's own test question covers the tests
    `handed` ({run id: `handed_asked`}) keeps for it."""
    if test in hands_back_to(d, handed)[0]:
        return True
    found = asked_and_answered(d)
    m = ASKED_IN.match(d.why)
    if not found or kind_of(found[1]) != OVERRIDE or not m:
        return False
    return test in (asked or {}).get(m.group(1), ())


WRONG_TESTS = "wrong-test"


def claim_lines(spec, workdir, start=None):
    """-> the spec lines a WRONG TEST claim's `spec:` line quotes, as the
    run found them, each as `<file>: <the line>`; [] when they cannot be
    read."""
    text = (spec or "").strip()
    m = CONFLICT.match(text) or FIRST_QUOTE.match(text)
    read = quoted_as_found(spec, workdir, start) if m else None
    if not read:
        return []
    rel = path_of(cite_of(m)[0])
    return [rel + ": " + flat(l) for l in read if l.strip()]


def wrong_asked(tests, lines):
    """-> what the runner writes in a leg's record of its stop when it parks
    the leg on WRONG TEST claims on tests the run started with: its id, the
    tests and the spec lines the claims quote (`claim_lines`)."""
    return {"id": WRONG_TESTS, "tests": list(tests), "lines": list(lines)}


def asked_wrong(stopped):
    """-> (the tests, the spec lines) the runner's own WRONG TEST question
    named, read from a leg's record of its stop; ((), ()) for a stop on
    anything else."""
    said = (stopped or {}).get("runner") or {}
    if said.get("id") != WRONG_TESTS:
        return (), ()
    tests, lines = said.get("tests"), said.get("lines")
    if not isinstance(tests, list) or not isinstance(lines, list):
        return (), ()
    return (tuple(t for t in tests if isinstance(t, str)),
            tuple(l for l in lines if isinstance(l, str)))


def answers_wrong(d, asked):
    """-> (the tests, the spec lines) of the runner's own WRONG TEST
    question that `d`, an `override:` answer given with --answer, answered;
    None for any other entry. `asked` is {run id: what `asked_wrong` read in
    that leg's record}, so a step's question in the runner's words is never
    taken for it."""
    found = asked_and_answered(d)
    m = ASKED_IN.match(d.why)
    if not found or kind_of(found[1]) != OVERRIDE or not m:
        return None
    said = (asked or {}).get(m.group(1))
    if not said or not said[0]:
        return None
    return said


def edit_ruled(decided, test, workdir, start=None, asked=None, handed=None):
    """-> the decisions.md entry that lets `test`, a test the run started
    with, be changed or removed, or None. `test` is a test id, or a file when
    the change is the file's. an `override:` answer to the question a test
    edit parked this run or a leg before it on covers the tests the leg's
    record says that question named (`asked`, as `answers_edits` reads it).
    a test id is also covered by what covers a start test gone red, and by
    an entry naming the test by its name alone. naming the file covers
    nothing: a ruling on where a new case goes names it too. an answer of
    `request:` never covers one. a hand-back to the lead's own test
    question covers what `handed` keeps for it (`answers_edits`)."""
    for d in decided:
        if answers_edits(d, test, asked, handed):
            return d
    path, sep, name = test.partition("::")
    if not sep:
        return None
    found = covering(decided, test, workdir, start)
    if found is not None:
        return found
    for d in decided:
        if kind_of(answered(d) or d.decided) == REQUEST or picked(d):
            continue
        if names_test(own_words(d), name.rsplit("::", 1)[-1]):
            return d
    return None


def question_of_test_edits(step, left, found=None, groups=(), textless=()):
    """-> the question a step that changes tests the run started with parks
    the run on (`Run.tests_held`). `left` is [(test id or file, how it
    changed)]; `found` the tags the run read for each, in that order, and
    `groups` [(how many, what they share)], shown after the question for
    more than one: evidence for the person, deciding nothing. `textless` as
    `put_back_option` takes it."""
    one = len(left) == 1
    needs = ("NEEDS: " + step + " changed "
             + ("a test" if one else str(len(left)) + " tests")
             + EDITS_ASKED + ("it" if one else "they") + " change?")
    if groups and not one:
        needs += (" what the run found, which decides nothing: "
                  + ", ".join(str(n) + " " + said for n, said in groups)
                  + ".")
    out = [needs, "CITES:"]
    tags = list(found or ()) + [()] * len(left)
    out.extend("- " + test + " - " + how
               + "".join("; " + t for t in tagged)
               for (test, how), tagged in zip(left, tags))
    out.extend(["OPTIONS:",
                "- override: <why the change holds>. name each test above, or"
                " quote the spec line that decides it, and the change stands"]
               + put_back_option(step, [test for test, _ in left], textless)
               + ["- any other answer decides nothing, and the run stays"
                  " parked on this question"])
    return "\n".join(out)


def put_back_option(step, tests, textless=()):
    """-> [the question's line that offers to put `tests` back], [] when the
    start text of none of them was kept (`textless` names each such file):
    no step could."""
    if tests and len(textless) == len(tests):
        return []
    return ["- put them back: " + step + " runs again and puts each test back"
            " as the run found it" + (
                "" if not textless else ", but for " + ", ".join(textless)
                + ", whose text then was not kept")]


LEAD_LET_HEAD = "start tests the lead let stand for "
LET_STAND = "\n\nlet stand, each with its diff:\n"
LET_DECIDED = lead.LEAD_DECIDED + "DECIDED: override\nwhy: "


def lead_let(head, step, where, question, diffs, why, settled):
    """-> (the decisions.md heading, its body) of the lead `head`'s
    `override` picked under the operator's YOU_DECIDE on the test-edits
    check's question: `diffs` is [(test id or file, its diff as the run
    found it against now)], `settled` the hand-back it picks under. it is
    written in the lead's form, so no reading of the operator's rulings
    takes it for one."""
    body = ["asked by " + step + " in " + where + ":\n\n" + question
            + LET_STAND.rstrip("\n")]
    for test, diff in diffs:
        body.append("- " + test)
        body.extend("    " + line for line in diff.split("\n")
                    if line.strip())
    return (LEAD_LET_HEAD + step + ": " + ", ".join(t for t, _ in diffs),
            "\n".join(body) + LET_DECIDED + " ".join(why.split())
            + "; picked under the operator's " + YOU_DECIDE + ", " + settled
            + lead.LEAD_BY + head + lead.LEAD_BY_END)


def let_tests(d):
    """-> {test id or file: its diff} an entry `lead_let` wrote lets stand,
    read off its own form; {} for any other entry. who wrote it is the
    caller's to check (the run's record), never these words."""
    if not d.decided.startswith(LEAD_LET_HEAD) or LET_STAND not in d.why \
            or LET_DECIDED not in d.why:
        return {}
    block = d.why.split(LET_STAND, 1)[1].split(LET_DECIDED, 1)[0]
    out, test, lines = {}, None, []
    for line in block.split("\n"):
        if line.startswith("- "):
            if test is not None:
                out[test] = "\n".join(lines)
            test, lines = line[2:], []
        elif test is not None and line.startswith("    ") and line.strip():
            lines.append(line[4:])
        else:
            return {}
    if test is not None:
        out[test] = "\n".join(lines)
    return out


def quotes_line(text, line):
    """whether `text` quotes `line`, between double quotes: all of it, or
    QUOTE_WORDS words of it or more, a secret in it hidden or not."""
    for said in (flat(line), redact.redact(flat(line))):
        for q in QUOTED.findall(text or ""):
            q = flat(q)
            if q == said or (len(q.split()) >= QUOTE_WORDS and q in said):
                return True
    return False


SPEC_LINES = "spec-lines"


def lines_asked(lines):
    """-> what the runner writes in a leg's record of its stop when it parks
    the leg on spec lines itself, a removed or rewritten line or a conflict
    it checked the quote of: its id and each line as the run found it."""
    return {"id": SPEC_LINES, "lines": [flat(l) for l in lines]}


def asked_lines(stopped):
    """-> the spec lines the runner's own question named, read from a leg's
    record of its stop (`manifest.json` `stopped`); () for a stop on
    anything else, a step's question quoting a spec line included."""
    said = (stopped or {}).get("runner") or {}
    if said.get("id") != SPEC_LINES or not isinstance(said.get("lines"),
                                                      list):
        return ()
    return tuple(l for l in said["lines"] if isinstance(l, str))


SPEC_MARKS = "spec-marks"


def marks_asked(marks, workdir, start=None):
    """-> what the runner keeps of the lead's own question stopped on its
    `spec: breaks` / `spec: contradicts` marks: each line they cite, as the
    run found it, and its cite; None when a mark cites no line, or a cited
    line cannot be read. it is what a hand-back to that question lets
    change (`handed_asked`), and an `override:` reads none of it."""
    lines, cites = [], []
    for m in marks:
        cited = sorted(mark_lines(m), key=lambda c: (c[1], c[2]))
        if not cited:
            return None
        for _, rel, n in cited:
            found, _ = lines_of(workdir, rel, n, n, start)
            if found is None:
                return None
            cite = rel + ":" + str(n)
            if cite not in cites:
                lines.append(flat(found[n - 1]))
                cites.append(cite)
    if not cites:
        return None
    return {"id": SPEC_MARKS, "lines": lines, "cites": cites}


NAMED_TEST = Words(r"""([^\s:`'"(),]+)::([A-Za-z_]\w*(?:::[A-Za-z_]\w*)*"""
                   r"""(?:\[[^\]\s]*\])?)""")


def question_ids(question, files):
    """-> the test ids, `<file>::<name>`, the NEEDS line and the CITES of a
    runner's test question name in one of `files`, each with the file as
    `files` spells it."""
    lines = (question or "").split("\n")
    said = lines[:1]
    under = False
    for line in lines[1:]:
        if line.strip() in ("CITES:", "OPTIONS:"):
            under = line.strip() == "CITES:"
            continue
        if under and line.startswith("- "):
            said.append(line)
    out = []
    for m in NAMED_TEST.finditer("\n".join(said)):
        named = path_of(m.group(1)).casefold()
        for rel in files:
            have = rel.casefold()
            if have == named or have.endswith("/" + named.lstrip("./")):
                found = rel + "::" + m.group(2)
                if found not in out:
                    out.append(found)
    return out


def handed_asked(stopped, lead):
    """-> (the start tests, the spec lines as the run found them, the cites
    of both) a hand-back answer to a leg's park lets change, read from what
    the runner kept of the question, never its words: the lead's own
    question that stopped the run on a test it started with and names (the
    tests the question names by id in a file the runner kept, and each kept
    file it names no test of, which covers only a change of the whole
    file), or on
    lines of the spec it marks broken (`marks_asked`). ((), (), ()) for any
    other stop, a flow with no `lead`, and a record in no form the runner
    writes."""
    none = ((), (), ())
    said = stopped if isinstance(stopped, dict) else {}
    kept = said.get("runner")
    if not lead or said.get("step") != lead or not isinstance(kept, dict):
        return none
    from . import stops
    if said.get("cause") != stops.PARKED:
        return none
    if kept.get("id") == SPEC_MARKS:
        lines, cites = kept.get("lines"), kept.get("cites")
        if not isinstance(lines, list) or not isinstance(cites, list) or \
                not all(isinstance(x, str) for x in lines + cites):
            return none
        return (), tuple(lines), tuple(cites)
    if kept.get("held") is True:
        return none
    files = asked_edits(stopped)
    if not files:
        return none
    ids = question_ids(said.get("question"), files)
    tests = tuple(ids) + tuple(f for f in files if f not in [
        i.split("::")[0] for i in ids])
    return tests, (), tests


LETS = ("this authorises changing ", "the flow's lead decided it, and no spec"
        " line is open for it: a change to ")


def lets(cites, shut, named=""):
    """-> what an answer lets change, or, `shut`, that it opens no line of a
    read-only spec (`opened`)."""
    return LETS[shut] + ", ".join(cites) + (
        " is refused." if shut else named + ", and nothing else.")


def handed_scope(stopped, lead, shut=False):
    """-> the sentence saying what a hand-back to the leg's park lets
    change (`handed_asked`), or ""."""
    tests, _, cites = handed_asked(stopped, lead)
    return lets(cites, shut and not tests) if cites else ""


def hands_back_to(d, asked):
    """-> what a hand-back answer, given with --answer, lets change of the
    question it answers: (the tests, the spec lines) `asked` keeps for its
    leg, {run id: `handed_asked`}; ((), ()) for any other entry."""
    found = asked_and_answered(d)
    m = ASKED_IN.match(d.why)
    if not found or not handed_back(found[1]) or not m:
        return (), ()
    said = (asked or {}).get(m.group(1)) or ((), (), ())
    return said[0], said[1]


def handed_line(d, rel, line, asked):
    """whether a hand-back answer, or an `override:`, given to the lead's
    own question stopped on marks lets `line` of the spec file `rel`, as
    the run found it, change: a line `asked` keeps for its leg
    (`hands_back_to`) with the same words in the same file, by its cite,
    never the same words in another file. the record decides, never the
    answer's words beyond its kind."""
    found = asked_and_answered(d)
    m = ASKED_IN.match(d.why)
    if rel is None or not found or not m or not (
            handed_back(found[1]) or kind_of(found[1]) == OVERRIDE):
        return False
    said = (asked or {}).get(m.group(1)) or ((), (), ())
    if len(said[1]) != len(said[2]):
        return False
    have = path_of(rel).casefold()
    return any(among(line, (flat(kept),))
               and path_of(cite.rpartition(":")[0]).casefold() == have
               for kept, cite in zip(said[1], said[2]))


def conflict_asked(output, workdir, start=None, ruled=None):
    """-> `lines_asked` of the lines every CONFLICT line in `output` the run
    stops on (`every_unruled`) cites, as the run found them, or None when
    one cannot be read."""
    found = every_unruled(output, workdir, start, ruled)
    if not found:
        return None
    asked = []
    for said, _ in found:
        m = CONFLICT.match((said or "").strip())
        if not m:
            return None
        rel, first, last, quote, _ = cite_of(m)
        lines, _, span = stood_at(workdir, rel, first, last, quote, start)
        if lines is None:
            return None
        a, b = span or (first, last)
        asked.extend(lines[a - 1:b])
    return lines_asked(asked)


def among(line, kept):
    """whether the spec line `line` is one of `kept`, lines a leg's record
    holds, where a secret the line says reads hidden."""
    line = flat(line)
    return line in kept or redact.redact(line) in kept


def answers_lines(d, line, asked):
    """whether `d` is an `override:` answer, given with --answer, to a
    question the runner parked a leg on that named `line`. `asked` is {run
    id: the lines its record says the runner asked about}."""
    found = asked_and_answered(d)
    m = ASKED_IN.match(d.why)
    if not found or kind_of(found[1]) != OVERRIDE or not m:
        return False
    return among(line, (asked or {}).get(m.group(1), ()))


def holds_line(d, line, asked):
    """whether `d` is a `request:` answer, given with --answer, to a
    question the runner stopped a leg on that named `line`: the spec line
    holds, by that answer. `asked` is as `answers_lines` reads it."""
    found = asked_and_answered(d)
    m = ASKED_IN.match(d.why)
    if not found or kind_of(found[1]) != REQUEST or not m:
        return False
    return among(line, (asked or {}).get(m.group(1), ()))


def spec_line_ruled(decided, line, asked=None, rel=None, request="",
                    specs=(), handed=None):
    """-> the decisions.md entry that lets a spec line the run started with
    be removed or rewritten, or None. it quotes the line in its own words,
    or it is an `override:` answer to a question the runner asked that named
    the line (`asked`, as `answers_lines` reads it): a step's own question
    quoting the line, answered the same way, rules nothing. such an answer
    also lets every line of `rel`, the file the line is in, change when it
    or the request names that file to change (`files_named`). an answer of
    `request:` keeps the spec, so it never rules one. a hand-back or an
    `override:` to the lead's own question stopped on marks rules the lines
    `handed` keeps for
    it ({run id: `handed_asked`}), each in the file its cite names
    (`handed_line`). the lead's pick (`picked`) rules only
    the lines of the question it answers (`answers_lines`)."""
    for d in decided:
        if handed_line(d, rel, line, handed):
            return d
        said = answered(d)
        kind = kind_of(said or d.decided)
        if kind == REQUEST:
            continue
        if picked(d):
            if answers_lines(d, line, asked):
                return d
            continue
        if quotes_line(own_words(d), line):
            return d
        if answers_lines(d, line, asked):
            return d
        if rel is not None and rel in files_named(d, asked, request, specs):
            return d
    return None


def opened(d, asked, handed, request, specs):
    """-> (the cites, {spec file: who named it to change}) `d` lets change in
    a read-only spec: what an `override:` of the operator's own, given with
    --answer to a question a leg of this run stopped on, rules. `asked` and
    `handed` are as `spec_line_ruled` reads them. ((), {}) for any other
    entry, the lead's pick (`picked`) and a hand-back too."""
    found = settled(d)
    if not found or picked(d) or kind_of(answered(d)) != OVERRIDE:
        return (), {}
    cites = authorised(found[1]) if (asked or {}).get(found[0]) else list(
        ((handed or {}).get(found[0]) or ((), (), ()))[2])
    return tuple(cites), files_named(d, asked, request, specs)


def cited_at(cites, rel, n):
    """whether one of `cites`, `<file>:<line>` or `<file>:<a>-<b>`, names
    line `n` of `rel`."""
    for m in filter(None, map(MARKED.pattern.fullmatch, cites)):
        if path_of(m.group(1)).casefold() == path_of(rel).casefold() and \
                line_no(m.group(2)) <= n <= line_no(m.group(3) or m.group(2)):
            return True
    return False


PIECES = re.compile(r"\w+|\W+")
RENAME = re.compile(r"`(\w+)`\s+to\s+`(\w+)`")


def replacement(was, now):
    """-> (a, b) when `now` is `was` with one word, `a`, replaced by
    another, `b`, wherever it changed, and nothing else changed; else
    None."""
    old, new = PIECES.findall(was or ""), PIECES.findall(now or "")
    if len(old) != len(new):
        return None
    pairs = {(o, n) for o, n in zip(old, new) if o != n}
    if len(pairs) != 1:
        return None
    a, b = next(iter(pairs))
    return (a, b) if re.fullmatch(r"\w+", a) and re.fullmatch(r"\w+", b) \
        else None


def replaced(line, a, b):
    """-> `line` with every `a` that stands as a word of its own turned into
    `b`."""
    return re.sub(r"(?<!\w)" + re.escape(a) + r"(?!\w)", b, line or "")


def holds_word(line, a):
    return replaced(line, a, "") != (line or "")


def renames(request):
    """-> [(a, b)] for each `a` to `b` the request as given names, a word in
    code spans each, in its order."""
    return [m.groups() for m in RENAME.finditer(given(request))]


def override_lines(d, asked):
    """-> the spec lines, as the run found them, of the runner's question
    `d` answers with `override:` (`answers_lines`), () for any other
    entry. the lead's pick (`picked`) has none: a rename it would carry to
    other lines is no line its question cited."""
    found = asked_and_answered(d)
    m = ASKED_IN.match(d.why)
    if not found or kind_of(found[1]) != OVERRIDE or not m or picked(d):
        return ()
    return tuple((asked or {}).get(m.group(1), ()))


def question_of_spec_lines(step, left):
    """-> the question a removed or rewritten spec line parks the run on.
    `left` is [(path, line number, the line as the run found it, what is
    there now or None)]."""
    one = len(left) == 1
    out = ["NEEDS: " + step + " removed or rewrote "
           + ("a line" if one else str(len(left)) + " lines")
           + " of the spec the run started with. may "
           + ("it" if one else "they") + " change?", "CITES:"]
    for rel, n, was, now in left:
        out.append("- " + rel + ":" + str(n) + ' - was "' + flat(was) + '", '
                   + ('now "' + flat(now) + '"' if now is not None
                      else "now removed"))
    out.extend(["OPTIONS:",
                "- override: <why the change holds>. the lines above may"
                " change as shown, and nothing else",
                "- anything else is told to " + step + ", which runs again:"
                " to keep the spec as it was, say put it back"])
    return "\n".join(out)


ANSWER_FLAGS = ("--answer", "--answer-file")


def answer_at(argv):
    """-> the index of the word that gives the answer, `--answer` or
    `--answer-file`, whatever word comes before it; None when there is none.
    the session guard reads the same index, so what it holds back is what
    this runner would take as an answer."""
    for n, word in enumerate(argv):
        if word in ANSWER_FLAGS:
            return n
    return None


def answer_of(argv):
    """-> (the answer or None, what is wrong with how it was given or "")."""
    if all(flag in argv for flag in ANSWER_FLAGS):
        return None, "--answer or --answer-file, not both"
    i = answer_at(argv)
    if i is None:
        return None, ""
    if argv[i] == "--answer":
        text = argv[i + 1] if len(argv) > i + 1 else ""
    else:
        if len(argv) <= i + 1:
            return None, "--answer-file needs a file"
        try:
            # windows editors save UTF-8 with a byte order mark, and an
            # `override:` behind one would be read as a free answer
            text = Path(argv[i + 1]).read_text(encoding="utf-8-sig")
        except OSError as e:
            return None, "--answer-file " + argv[i + 1] + ": " + str(e)
        except UnicodeDecodeError as e:
            return None, ("--answer-file " + argv[i + 1] + ": not UTF-8 text"
                          " (" + str(e) + ")")
    if not text.strip():
        return None, "an empty answer rules nothing"
    return text.strip(), ""


def who():
    """-> who gave the answer, as far as the machine knows."""
    try:
        return getpass.getuser()
    except Exception:
        return "the operator"


HEADING_MOST = 200
CUT_SAID = " (cut; the whole answer is below)"


def decided(step, answer):
    """-> the decisions.md heading: one line, the answer's first line; for
    an answer to a question of several parts (`1. ` and `2. ` lines), every
    part, cut past HEADING_MOST characters."""
    head = "ruling for " + step + ": "
    if lead.unanswered(answer, 2):
        return head + " ".join(answer.split("\n")[0].split())
    parts = []
    for line in answer.split("\n"):
        if lead.ANSWERED_PART.match(line + " ") or not parts:
            parts.append(line)
        else:
            parts[-1] += " " + line
    said = head + "; ".join(" ".join(p.split()) for p in parts if p.strip())
    if len(said) > HEADING_MOST:
        said = said[:HEADING_MOST - len(CUT_SAID)].rstrip() + CUT_SAID
    return said


def listed(names):
    names = sorted(names)
    return names[0] if len(names) == 1 else \
        ", ".join(names[:-1]) + " and " + names[-1]


def scope(question, kind, files=(), shut=False):
    """-> the sentence saying what a conflict's answer lets change, or ""
    for any other answer. `files` are the spec files the request or the
    answer names to change (`files_to_change`), which an override lets
    change line by line too, and `shut` is as `lets` takes it."""
    if kind == OVERRIDE and authorised(question):
        named = (", and every line of " + listed(files) + ", which the request"
                 " or the answer names to change") if files else ""
        return lets(authorised(question), shut, named)
    if kind == REQUEST:
        return ("the spec holds. the request is amended with these words, and"
                " the run starts again from its first step that reads it.")
    return ""


def why(step, run_id, question, answer, by, kind=None, files=(), also="",
        shut=False):
    """-> the decisions.md body of an answer given with --answer. `also`
    is what a hand-back lets change (`handed_scope`), said where an
    override's scope is."""
    said = scope(question, kind, files, shut) or also
    return ("asked by " + step + " in " + run_id + ":\n\n" + question
            + ANSWERED + answer + ("\n\n" + said if said else "")
            + ANSWERED_BY + by + ANSWERED_END)


MAKE_IT = ("this answer hands the call back: make it yourself, and say which"
           " call you made.")
HANDS_BACK = (MAKE_IT + " every later QUESTION of the flow's lead in this"
              " run that has a RECOMMEND is decided by it, settled by this"
              " answer and on record for the operator to overrule, so ask it"
              " as before, with its RECOMMEND. a mark on a spec line the"
              " operator was not asked about still goes to the operator."
              " each QUESTION your plan asked with a RECOMMEND when the run"
              " stopped is already decided by that RECOMMEND, on record;"
              " where you now answer one of them otherwise, say so"
              " on a line of its own: `DEPARTS: <the question's first words>"
              " - <the new answer> - <why>`. anything such a RECOMMEND left"
              " for a separate ruling, or to ask later, is decided by you in"
              " this leg, never a new question: decide each on a DEPARTS line"
              " for the question it sat under.")


def took(question):
    """-> the sentence naming the `spec: breaks` and `spec: contradicts`
    marks a question lists, which its answer answers, or "" for none."""
    found = [line.strip()[1:].strip() for line in (question or "").split("\n")
             if line.strip().startswith("-") and (
                 BREAKS.match(line) or CONTRADICTS.match(line))]
    if not found:
        return ""
    return ("the marks it lists are answered by it: " + "; ".join(found)
            + ". a plan that marks those lines again still settles its other"
            " questions; a mark on any other line still goes to the operator.")


def handing_back(answer, lead, step):
    """-> what a step that runs again is told of an answer that hands the
    call back: nothing in a flow with no `lead`, all of HANDS_BACK for the
    lead `step` is, and only MAKE_IT for any other step."""
    if not lead or not handed_back(answer):
        return ""
    return HANDS_BACK if step == lead else MAKE_IT


EARLIER = "answers this step was already given in this run"


def earlier(told):
    """-> what a step is handed before its newest answer: each answer it was
    given before in the run, `told`, oldest first, as it was handed then, ""
    for none."""
    if not told:
        return ""
    return ("\n\n" + EARLIER + ", oldest first. each still decides what it"
            " answered, and where two speak of one thing the later one holds:"
            + "".join(t.replace(lead.LAST_ASKED, "earlier in this run it"
                                " asked:").rstrip("\n") for t in told) + "\n")


ONE_LINE = re.compile(r"this authorises changing \S+:\d+, and nothing else\.")
CHANGE_IT = (" change that line so that it says what was ruled, and no"
             " other.")
CHANGE_THEM = (" change those lines so that they say what was ruled, and no"
               " other.")


def told(question, answer, kind=None, files=(), lead=None, step=None,
         also="", change=False, shut=False):
    """-> the end of the step's prompt on the run that carries on: last, so
    the answer is the final thing the step reads. `step` is the step that
    runs again and `lead` the step the flow names as its lead, if any.
    `also` is what a hand-back lets change (`handed_scope`). `change` is
    whether the step may make the change to a read-only spec itself."""
    from .lead import LAST_ASKED

    may = scope(question, kind, files, shut)
    if may and change:
        may += CHANGE_IT if ONE_LINE.fullmatch(may) else CHANGE_THEM
    said = [s for s in (may or also, took(question),
                        handing_back(answer, lead, step)) if s]
    return ("\n\nRULING. " + LAST_ASKED + "\n\n" + question
            + "\n\nthe answer, which decides it:\n\n" + answer
            + "".join("\n\n" + s for s in said) + "\n")
