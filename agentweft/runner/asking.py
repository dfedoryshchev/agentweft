"""a step that asks instead of going on: an ASSUMED item of the run answers
it, the lead decides, or the run parks."""
import ast
import hashlib
import json
import re
from pathlib import Path

from agentweft.guardrails import rulings
from agentweft.guardrails.shellwrite import other_share
from agentweft.guardrails.snapshot import TEST_MODULE as snapshot_module

from . import consult, lead, ruling, stops, trace
from .fate import (BESIDE_IT, LEFT_TO, NOT_READ, NOWHERE, SEEN_RED, SENT,
                   UNPAID)
from .gating import (and_forged, check_step, cited_past_end, gate_why,
                     off_task, police_line)
from .handoff import EMPTY, PARTIAL, PRESENT
from .handoff import on_path
from .handoff import parse as parse_handoff


def to_lead(run, step, question, given, where, folder=None, pick=None,
            output=None, risk=None):
    """-> (the lead's Handoff or None, the end of `step`'s next prompt when
    the lead decided or "", the question as the operator gets it when it
    did not). a flow with no lead, and the lead's own question, go to the
    operator as they were asked; with `risk`, so does a question of a run
    whose request names the operator as the one who decides
    (`operator_decides`), with no lead call. `pick` reads the decision as one of fixed
    options, -> (the option, "") or (None, why it is none), before anything
    is recorded. the start-test reads below run when `risk`, by default
    only with no `pick`.

    the question and the lead's decision are read by the reader the lead's
    own question goes through (`risk_of`): a question that names a test the
    run started with, or carries a SPLIT line beside it (`output`, the
    asking step's answer) whose quote is in the request or on its spec line,
    or could not be read, goes to the operator with no lead call, and a
    decision that names a start test goes up as the test question before any
    step acts on it. a SPLIT that quotes nothing, or words that are not
    there, goes to the lead on the question (`split_beside`). what the run's record keeps of such a question is
    left on `run.lead_held` for the park.

    the lead's go is read by the off task check as soon as it answers, like
    any step's: what it found goes on the lead's own line (`meta["police"]`),
    and a hit that stops the run is `meta["off"]`, the decision not held, so
    the step that asked never runs again on it. `folder` is where police.md
    is written."""
    head = getattr(run, "lead", None)
    if head is None or head == step:
        # the lead's own question was read for its risk before it came here
        # (`lead_parks`), and what held it is kept
        if not getattr(run, "held_park", None):
            if head is None:
                held_for(run, stops.BY_NO_LEAD, NO_AUTOMATION)
            else:
                held_for(run, stops.BY_LEAD_OWN)
        return None, "", question
    if risk is None:
        risk = pick is None
    if risk:
        held, record = needs_risk(run, step, question, output)
        if held:
            run.lead_held = record
            print(step + "'s question holds a risk only the operator can"
                  " settle, so " + head + " is not asked")
            return None, "", held
        question = split_beside(run, question, output)
        if operator_decides(getattr(run, "task_text", None)):
            held_for(run, stops.BY_UNASKED, OPERATOR_TASK)
            print(step + "'s question goes to the operator: " + OPERATOR_TASK
                  + ", so " + head + " is not asked")
            return None, "", question
    asked = lead.key(question)
    if asked in run.led:
        held_for(run, stops.BY_UNASKED, head + " decided it once already")
        return None, "", lead.again(question, head, run.led[asked])
    if head in (getattr(run, "cut", None) or {}):
        held_for(run, stops.BY_UNASKED, head + " was cut for the budget")
        return None, "", lead.passed(question, head + " was cut for the"
                                     " budget, so it does not decide")
    waits = run.budget.ahead(1)
    if waits:
        held_for(run, stops.BY_UNASKED, "the run cannot pay for " + head)
        return None, "", lead.passed(question, "the run cannot pay for "
                                     + head + " to decide it, " + waits[1])
    run.led[asked] = ""
    out, held = lead_go(run, head, given, lead.brief(step, question), folder,
                        asker=step)
    if held:
        held_for(run, stops.BY_REFUSED, held)
        return out, "", lead.passed(question, held)
    if lead.numbers(question):
        return each_to_lead(run, step, question, given, where, folder, out)
    decided, why, wrong = lead.judged(out.output, head, run.workdir,
                                      run.start)
    escalated = bool(wrong) and lead.read(out.output)[2] is not None
    if not wrong and pick is not None:
        decided, wrong = pick(decided)
    if wrong:
        held_for(run, stops.BY_ESCALATED if escalated else stops.BY_REFUSED,
                 None if escalated else wrong)
        out.meta["passed"] = wrong
        return out, "", lead.passed(question, wrong)
    if risk:
        held, record = decided_risk(run, step, question, decided, why)
        if held:
            run.lead_held = record
            out.meta["passed"] = (head + " decided it on a test the run"
                                  " started with, which only the operator"
                                  " lets change")
            return out, "", held
    run.led[asked] = decided
    run.rule(*lead.recorded(head, step, where, question, decided, why),
             by=rulings.LEAD)
    return out, lead.told(head, question, decided, why), ""


OPERATOR_TASK = "the request names the operator as the one who decides"
ASKER = (r"(?:the\s+)?(?:operator|user|person|owner|maintainer|human)"
         r"|me|us")
PERSON = r"the\s+(?:operator|user|person|owner|maintainer|human)"
DECIDER = PERSON + r"|i"
ASKS_WHO = re.compile(
    r"\b(?:ask(?:ing)?|check(?:ing)?\s+with|confirm(?:ing)?\s+with)\s+(?:"
    + ASKER + r")\b|^\s*ask\s+(?:if|whether|first|before)\b", re.I)
NOT_ASKED = re.compile(r"\b(?:not|don'?t|never|without|no\s+need\s+to)\b",
                       re.I)
DECIDES = re.compile(
    r"\b(?:" + DECIDER + r")(?:\s+(?:must|should|will|shall|can|needs?\s+to|"
    r"has\s+to|wants?\s+to)\s+|\s*'(?:ll|d)\s+|\s+)(?:decides?|picks?|"
    r"chooses?|rules?|settles?)\b|\b(?:(?:" + PERSON + r")'s|my)\s+"
    r"(?:call|choice|decision)\b|\bup\s+to\s+(?:" + ASKER + r")\b", re.I)
UNDECIDED = re.compile(r"\b(?:not\s+(?:yet\s+)?decided|undecided|tbd|to\s+be"
                       r"\s+decided)\b", re.I)
HANDS_BACK = re.compile(r"\byou\s+decide\b", re.I)


def operator_decides(task):
    """whether the request names the operator as the one who decides what a
    step asks: it says to ask the operator (`ask the operator`, `ask me`,
    `check with the user`, a clause that opens `ask if` or `ask whether`),
    that the operator decides (`the operator picks`, `I decide`, `the
    user's call`, `up to me`), or that the thing is not decided. a clause
    that says not to ask (`do not ask`, `without asking`) counts for
    nothing, and a request that says `you decide` hands the decision on."""
    text = task or ""
    if HANDS_BACK.search(text):
        return False
    for clause in re.split(r"[.;:,!?\n]", text):
        m = ASKS_WHO.search(clause)
        if m and not NOT_ASKED.search(clause[:m.start()]):
            return True
        if DECIDES.search(clause) or UNDECIDED.search(clause):
            return True
    return False


def held_for(run, by, what=None):
    """leave on `run.held_park` what holds the question the run is about to
    park on (`stops.park_by`), for the park's line."""
    run.held_park = stops.park_by(by, what)


IF_WRONG = re.compile(r"\bif\s+wrong\s*:", re.I)
ASKED_LINE = re.compile(r"^NEEDS: (?:\d+\. )?")
WORD = re.compile(r"[a-z0-9_]+")
CARRIED = 3


def cites_in(text, workdir, start=None, now=False):
    """-> [(file, first line, last line)] of each `<file>:<line>` or
    `<file>:<a>-<b>` in `text` whose lines were all in that file when the
    run started; a line past the end, a file that was not there and a file
    of the runner's own cite nothing. with `now`, the lines may be in the
    file as it is now instead: a step that ran after the change cites the
    tree it saw."""
    from agentweft.guardrails.snapshot import is_runners

    out = []
    for m in ruling.MARKED.finditer(text or ""):
        rel = ruling.path_of(m.group(1))
        first = int(m.group(2))
        last = int(m.group(3) or first)
        if is_runners(rel) or (rel, first, last) in out:
            continue
        lines = None
        if now:
            lines, _ = ruling.lines_of(workdir, rel, first, last, None)
        if lines is None:
            lines, _ = ruling.lines_of(workdir, rel, first, last, start)
        if lines is not None:
            out.append((rel, first, last))
    return out


def in_specs(rel, start):
    """whether `rel`, a path from the place, is a spec file of the run, as
    the start snapshot typed its files; never without a snapshot."""
    specs = getattr(start, "specs", None) or {}
    if not specs or other_share(rel, start.place):
        return False
    try:
        key = (Path(start.place) / rel).resolve().relative_to(
            Path(start.root).resolve()).as_posix()
    except (TypeError, ValueError, OSError):
        return False
    return key in specs


def spec_cites(text, workdir, start, now=False):
    """-> the cites of `cites_in` that fall in a spec file of the run
    (`in_specs`); none without a snapshot."""
    if not (getattr(start, "specs", None) or {}):
        return []
    return [c for c in cites_in(text, workdir, start, now)
            if in_specs(c[0], start)]


def split_item(item):
    """-> (what an ASSUMED item rests on, its `if wrong:` words): what it
    cites is read off its choice and its why, never off what would follow
    if it were wrong."""
    m = IF_WRONG.search(item or "")
    if not m:
        return item or "", ""
    return item[:m.start()], item[m.end():]


def assumed_items(run, step):
    """-> [(the lead, its number, the item's lines, the single spec lines it
    rests on, its `if wrong:` words)] of each ASSUMED item the flow's lead
    handed over that rests on a single line of a spec file; [] in a flow
    with no lead and for the lead's own question. another step's item is a
    choice nobody with the lead's role took."""
    head = getattr(run, "lead", None)
    text = (getattr(run, "produced", None) or {}).get(head) \
        if head is not None and head != step else None
    if not text:
        return []
    block = parse_handoff(text)
    if block.get("state") not in (PRESENT, PARTIAL):
        return []
    out = []
    workdir = getattr(run, "workdir", ".")
    start = getattr(run, "start", None)
    for n, item in enumerate(block.get("assumed") or [], 1):
        rests, wrong = split_item(item)
        found = [c for c in spec_cites(rests, workdir, start) if c[1] == c[2]]
        if found:
            out.append((head, n, item, found, wrong))
    return out


def word_runs(text):
    """-> each run of CARRIED consecutive words of `text`, lower case."""
    said = WORD.findall((text or "").lower())
    return set(tuple(said[i:i + CARRIED])
               for i in range(len(said) - CARRIED + 1))


def disputes(question, wrong):
    """whether a question carries CARRIED consecutive words of an item's
    `if wrong:`: it asks about what follows if the item is wrong, so the
    item cannot be its answer. words only ever send a question on to the
    lead here, never answer one."""
    return bool(word_runs(question) & word_runs(wrong))


def assumed_answer(run, step, question, where):
    """-> None when no question of `question` is answered by an ASSUMED
    item, else (what `step` is told on its next go, the rest of the ask or
    "" when nothing is left for the lead). a question is answered by the
    first ASSUMED item of the lead's own (`assumed_items`) that cites every
    spec-file cite of the question, each a single line the file had when
    the run started: the match is the cite, never the words, and a range
    on either side matches nothing. that answer is put on record in the
    lead's form and nobody is called; it re-delivers the lead's own choice
    and never checks the choice answers the question. a question on a cite
    an item already answered for this step once in the run, and one that
    carries the item's `if wrong:` words, go to the lead."""
    told_once = getattr(run, "assumed_led", None)
    if told_once is None:
        told_once = run.assumed_led = set()
    items = assumed_items(run, step)
    workdir = getattr(run, "workdir", ".")
    start = getattr(run, "start", None)
    numbered = lead.parts(question) if lead.numbers(question) else None
    asks = sorted(numbered.items()) if numbered else [(None, question)]
    told, left = [], []
    for n, text in asks:
        cites = set(spec_cites(text, workdir, start))
        hits = [i for i in items if cites and cites <= set(i[3])]
        hit = hits[0] if hits else None
        if hit is not None and (
                any((step, i[0], i[1]) in told_once for i in hits)
                or disputes(text, hit[4])):
            hit = None
        if hit is None:
            left.append(text)
            continue
        owner, at, item = hit[0], hit[1], hit[2]
        key = " ".join(ASKED_LINE.sub("", text.split("\n")[0]).split())
        told_once.add((step, owner, at))
        keep_state(run)
        run.rule(*lead.recorded_assumed(owner, at, step, where, text, item),
                 by=rulings.ASSUMED, step=owner, item=at)
        told.append(lead.told_assumed(text, owner, at, item))
        print(step + "'s question is answered by " + owner + "'s ASSUMED "
              + str(at) + ", on the line it cites: " + key)
    if not told:
        return None
    if len(left) == 1:
        left = [ASKED_LINE.sub("NEEDS: ", left[0], count=1)]
    elif len(left) > 1:
        left = [ASKED_LINE.sub("NEEDS: " + str(k) + ". ", t, count=1)
                for k, t in enumerate(left, 1)]
    return "".join(told), "\n".join(left)


def track_of(run, head, folder, asker=None):
    """-> what the run has done since `head`'s own page (`lead.track`): the
    last answer of each step after it on the route, every step for a lead
    that is no step of it, the asker's last; and the run folder's gate
    table so far."""
    from agentweft.flow.spec import step_id

    order = [step_id(s) for s in getattr(getattr(run, "fm", None), "steps",
                                         None) or []]
    after = order[order.index(head) + 1:] if head in order else order
    after = [s for s in after if s != asker] + ([asker] if asker else [])
    produced = getattr(run, "produced", None) or {}
    answers = [(s, produced[s]) for s in after if produced.get(s)]
    gates = ""
    if folder is not None:
        try:
            gates = (Path(folder) / "gates.md").read_text(encoding="utf-8",
                                                          errors="replace")
        except OSError:
            gates = ""
    return lead.track(answers, gates)


def lead_go(run, head, given, last, folder, asker=None):
    """-> (the lead's answer, why it is not held or ""): one go of the lead
    with what the run has done since its page (`track_of`), then `last`, at
    the end of its prompt, read by the off task check and the rulings check
    as soon as it answers. a lead that is no step of the route goes once
    through `consult.lead_go`, held to writing nothing."""
    last = track_of(run, head, folder, asker) + last
    if getattr(run, "lead_off", False) and head == run.lead:
        return consult.lead_go(run, last)
    was = run.produced.get(head)
    try:
        out = run.step(head, previous=given.get(head, EMPTY), last=last)
    finally:
        # the lead's decision is not its work: a step that reads what the
        # lead produced still reads its own pass
        if was is None:
            run.produced.pop(head, None)
        else:
            run.produced[head] = was
    off = off_task(run, head, folder)
    out.meta["police"] = police_line(run, head)
    forged = getattr(run, "forged", {}).pop(head, "")
    if off:
        off = and_forged(head + " " + off, forged)
        out.meta["passed"] = out.meta["off"] = off
        return out, off
    if forged:
        out.meta["passed"] = forged
        return out, forged
    return out, ""


def each_to_lead(run, step, question, given, where, folder, out):
    """`to_lead` for an ask of several numbered questions, after the lead's
    first answer `out`: every number decided goes on record, one entry
    each, and `step` is told them all. a lead that leaves a number neither
    decided nor escalated is asked once more for those; any still not
    decided sends the whole ask to the operator, with nothing recorded."""
    head = run.lead
    wanted = lead.numbers(question)
    decided, escalated, whole = lead.each(out.output, wanted)
    left = [n for n in wanted if n not in decided and n not in escalated]
    if whole is None and left and not run.budget.ahead(1):
        out, held = lead_go(run, head, given, lead.brief(step, question)
                            + lead.missing(left), folder, asker=step)
        if held:
            held_for(run, stops.BY_REFUSED, held)
            return out, "", lead.passed(question, held)
        more, also, whole = lead.each(out.output, left)
        decided.update(more)
        escalated.update(also)
    if whole is not None:
        wrong = head + " escalated it: " + (whole or "it gave no reason")
    else:
        short = [n for n in wanted if n not in decided]
        wrong = lead.not_decided(head, short, escalated) if short else ""
    if wrong:
        if whole is not None or any(n in escalated for n in short):
            held_for(run, stops.BY_ESCALATED)
        else:
            held_for(run, stops.BY_REFUSED, wrong)
        out.meta["passed"] = wrong
        return out, "", lead.passed(question, wrong)
    asked = lead.parts(question)
    for n in wanted:
        dropped = []
        files, ids = start_tests(run, list(decided[n]), dropped)
        if not files:
            no_test_seen(run, head + "'s decision of " + step + "'s question "
                         + str(n), dropped)
        if files:
            run.lead_held = ruling.edits_asked(ids + files)
            held_for(run, stops.BY_START_TEST, ", ".join(ids or files))
            wrong = (head + " decided " + str(n) + " on " + ", ".join(
                ids or files) + ", a test the run started with, which only"
                " the operator lets change")
            out.meta["passed"] = wrong
            return out, "", lead.passed(question, wrong)
    for n in wanted:
        run.rule(*lead.recorded(head, step, where, asked[n], *decided[n]),
                 by=rulings.LEAD, question=n)
    run.led[lead.key(question)] = "; ".join(
        str(n) + ": " + decided[n][0] for n in wanted)
    return out, lead.told_each(head, question, decided), ""


FOUND_LINE = re.compile(r"^\s*(fixed|test)\s*:\s*(.*?)\s*$", re.I)
FIX_N = re.compile(r"^[\s*_`-]*FIX\s+(\d+)[\s*_`]*:\s*(.*?)\s*$", re.I)
STALE_N = re.compile(r'^[\s*_`-]*STALE\s+(\d+)[\s*_`]*:(?:[*_`]+\s)?\s*(\S+?)'
                     r':(\d+)\s+"(.*)"\s*->\s*"(.*)"[\s*_`]*$')


def split_found(item):
    """-> (what an ADJACENT item says, whether it says it is fixed, the test
    it names or ""), its `on the request's path:` line left out."""
    said, fixed, test = [], False, ""
    for line in (item or "").split("\n"):
        if on_path(line) is not None:
            continue
        m = FOUND_LINE.match(line)
        if m and m.group(1).lower() == "fixed":
            fixed = m.group(2).lower().strip(" .`*").startswith("yes")
        elif m:
            test = "" if ruling.says_none(m.group(2)) else m.group(2)
        else:
            said.append(line)
    return "\n".join(said), fixed, test


NOW, FOUND = "as the file is now", "as the run found it"


def cite_line(run, cite, now=True):
    """-> (the line `cite`, `<file>:<line>`, reads, NOW or FOUND for the
    tree it was read in), or (None, "") when neither tree has it. with
    `now` the file as it is now is read first and the start commit only
    when it has no such line; else the other way round."""
    rel, _, at = cite.rpartition(":")
    if not at.isdigit():
        return None, ""
    start = getattr(run, "start", None)
    trees = ((NOW, None), (FOUND, start))
    for said, tree in trees if now else trees[::-1]:
        lines, _ = ruling.lines_of(run.workdir, rel, int(at), int(at), tree)
        if lines is not None:
            return lines[int(at) - 1], said
    return None, ""


def found_key(run, pair, now=True):
    """-> what the run knows a finding's (spec line, code line) by: each
    file with the text of its line (`cite_line`), so the same lines are
    known again after a change moved them. anything else is its own key."""
    if len(pair) != 2 or pair[0] in ("dispute", "words"):
        return tuple(pair)
    out = []
    for cite in pair:
        text, _ = cite_line(run, cite, now)
        out += [cite.rpartition(":")[0],
                ruling.flat(text) if text is not None else cite]
    return tuple(out)


def held_pairs(run):
    """-> the lines (`found_key`) of every finding put to the lead and of
    every mark the run already holds or has taken off as not shown broken:
    a finding on one is no news."""
    start = getattr(run, "start", None)
    out = set(found_key(run, tuple(k))
              for k in getattr(run, "found", None) or ())
    for h in (getattr(run, "adjacent", None) or {}).values():
        out.add(found_key(run, (h["spec"], h["at"]), now=False))
    for m in getattr(run, "not_broken", None) or ():
        held, _ = placed_at(m, run.workdir, start)
        if held:
            out.add(found_key(run, held, now=False))
    return out


def holds_quote(line, quote):
    """whether `line` holds `quote` as `ruling.already_at` reads a quote:
    the line whole or QUOTE_WORDS words of it."""
    found = ruling.flat(line)
    return bool(quote) and quote in found and (
        quote == found or ruling.quote_words(quote) >= ruling.QUOTE_WORDS)


def placed_at(mark, workdir, start):
    """-> ((the spec line, the code line as the run found it), "") of a
    lead's `already at` mark, or (None, why it is not placed). a quote on
    the line it names as the run found it holds it there; a quote on that
    line only as the file is now (the step that found it may have moved or
    changed the line) is placed at the line the file's own line map gives
    for it as the run found the file (`changed_from`), so its sibling test
    is run on the start commit at the line the breach was on. only a line
    the map gives nothing for (the run added it) is placed by its quote,
    at the one line of the file as the run found it that holds it. a quote
    on no such line, or on more than one, a code line in a test, spec or
    runner's file, and a mark in no `already at` form are not placed."""
    from agentweft.guardrails.snapshot import is_runners, is_test

    m = ruling.ALREADY.match(mark or "")
    if not m:
        return None, ("it is a plain `spec: breaks`, with no `already at"
                      " <file>:<line> \"<the line>\"`")
    rel, n = ruling.path_of(m.group(3)), m.group(4)
    if is_test(rel) or rel == ruling.path_of(m.group(1)) \
            or in_specs(rel, start) or is_runners(rel):
        return None, rel + " is a test, spec or runner's file, not code"
    held = ruling.already_at(mark, workdir, start)
    if held:
        return held, ""
    if not ruling.already_at(mark, workdir, start, now=True):
        return None, ("its quote is not on " + rel + ":" + n + " as the run"
                      " found it or as it is now")
    was = (ruling.as_found(workdir, rel, start) or "").split("\n")
    if was[-1] == "":
        was.pop()
    quote = ruling.flat(m.group(5))
    at = changed_from(was, workdir, rel, int(n))
    if not at:
        at = [str(i) for i, line in enumerate(was, 1)
              if holds_quote(line, quote)]
    if not at:
        return None, ("its quote is on " + rel + ":" + n + " as it is now and"
                      " on no line of " + rel + " as the run found it, so it"
                      " is no breach the run started with")
    if len(at) > 1:
        return None, ("its quote is on " + rel + ":" + n + " as it is now and"
                      " on lines " + ", ".join(at) + " of " + rel + " as the"
                      " run found it, so the runner cannot tell which")
    return (ruling.path_of(m.group(1)) + ":" + m.group(2),
            rel + ":" + at[0]), ""


def changed_from(was, workdir, rel, n):
    """-> [the line of `was`, `rel` as the run found it, that line `n` of
    the file as it is now is, by the file's line map], [] when line `n` was
    added, or `rel` cannot be read now. a line in a block the change left
    as it was is the same line; the run may also rewrite the breach's own
    line and leave the breach on it: in a block of lines the change
    replaced, it is the one replaced line most like line `n`, half alike
    or more, when line `n` is also the line of the block most like it: a
    line added beside the one changed was never that line. a line's end
    (`\\r\\n` or `\\n`) is no change."""
    import difflib

    now, _ = ruling.lines_of(workdir, rel, n, n, None)
    if now is None:
        return []
    was = [line.rstrip("\r") for line in was]
    now = [line.rstrip("\r") for line in now]

    def best(line, among, pool):
        alike = sorted((difflib.SequenceMatcher(
            None, pool[i].strip(), line.strip()).ratio(), i) for i in among)
        if alike[-1][0] >= 0.5 and (len(alike) < 2
                                    or alike[-2][0] < alike[-1][0]):
            return alike[-1][1]
        return None

    for tag, a, b, c, d in difflib.SequenceMatcher(
            None, was, now, autojunk=False).get_opcodes():
        if not c <= n - 1 < d or tag not in ("equal", "replace"):
            continue
        if tag == "equal":
            return [str(a + n - c)]
        i = best(now[n - 1], range(a, b), was)
        if i is not None and best(was[i], range(c, d), now) == n - 1:
            return [str(i + 1)]
    return []


def as_placed(mark, h):
    """-> a held mark as its test writer is told it: with the line it was
    placed at (`placed_at`) when that is not the line it names."""
    m = ruling.ALREADY.match(mark or "")
    if m and ruling.path_of(m.group(3)) + ":" + m.group(4) != h["at"]:
        return mark + " (that line as the run found it: " + h["at"] + ")"
    return mark


NOT_AT_START = "not in the place as the run found it"
PAST_NOW = "past the file's end as it is now"
GONE = "the file is gone"
ADDED_HERE = "added by the run"
NOT_SURE = ("changed in a block of lines no line of which, as the run found"
            " the file, is surely it")
NOT_CODE = "a test, spec or runner's file, not code"


def unread_why(path, read="read_text"):
    """-> why a file that could not be read was not: GONE when nothing is at
    the path, else `could not be read: <the error's class>`."""
    if not path.exists():
        return GONE
    try:
        getattr(path, read)()
    except OSError as e:
        return "could not be read: " + type(e).__name__
    return "could not be read"


def place_cite(run, rel, n):
    """-> (the line `n` of `rel` as the file is now is on the start commit,
    `<file>:<line>`, ""), or (None, why it is not placed): through the
    file's own line map (`changed_from`), so an unchanged line maps
    exactly and a line changed in place maps to the line it was; a line
    the run added, a tie, a line past the end and a file the run did not
    start with are not placed."""
    from agentweft.guardrails.snapshot import is_runners, is_test

    start = getattr(run, "start", None)
    if is_test(rel) or in_specs(rel, start) or is_runners(rel):
        return None, NOT_CODE
    was = ruling.as_found(run.workdir, rel, start)
    if was is None:
        return None, NOT_AT_START
    now, _ = ruling.lines_of(run.workdir, rel, n, n, None)
    if now is None:
        if ruling.as_found(run.workdir, rel, None) is not None:
            return None, PAST_NOW
        return None, unread_why(Path(run.workdir) / rel)
    was = was.split("\n")
    if len(was) > 1 and was[-1] == "":
        was.pop()
    at = changed_from(was, run.workdir, rel, n)
    if not at:
        return None, (ADDED_HERE if added_line(was, now, n) else NOT_SURE)
    return rel + ":" + at[0], ""


def added_line(was, now, n):
    """whether line `n` of `now` sits where the file's line map has only
    lines the run added, no line of `was` beside it in the same block."""
    import difflib

    was = [line.rstrip("\r") for line in was]
    now = [line.rstrip("\r") for line in now]
    return any(tag == "insert" and c <= n - 1 < d
               for tag, a, b, c, d in difflib.SequenceMatcher(
                   None, was, now, autojunk=False).get_opcodes())


def finding_id(seq, k):
    """-> the id of the `k`th (from 1) ADJACENT item of the step line `seq`."""
    return str(seq) + "." + str(k)


# a cite of a file whose name has no dot and no folder, a Makefile say: words
# are told from it by the place, which holds that file or does not
BARE = re.compile(r"(?<![\w./:\\-])([A-Za-z_][\w-]*):(\d+)(?:-(\d+))?"
                  r"(?!\w|\.\w)")


def placed_findings(run, step, out, seq):
    """-> [{"id", "spec", "cites"}] for each ADJACENT item of `step`'s
    handoff, read at the one moment the tree the step saw is on disk: its
    id (`finding_id`), the spec lines it cites, and per code line it cites
    as written {"as", "start", "why"}, the line on the start commit
    (`place_cite`) or None with why not; a range is its first line, with
    `to` its last. the head joins findings and marks
    by these, never by a cite's text. [] for a handoff with no block."""
    block = getattr(out, "block", None)
    if seq is None or not isinstance(block, dict) \
            or block.get("state") not in (PRESENT, PARTIAL):
        return []
    start = getattr(run, "start", None)
    found = []
    for k, item in enumerate(block.get("adjacent") or [], 1):
        if not isinstance(item, str):
            continue
        said, _, _ = split_found(item)
        specs, cites = [], []
        for m in list(ruling.MARKED.finditer(said)) + [
                m for m in BARE.finditer(said)
                if (Path(run.workdir) / m.group(1)).is_file()]:
            rel = ruling.path_of(m.group(1))
            ranged = m.group(3) and m.group(3) != m.group(2)
            cite = rel + ":" + m.group(2)
            if in_specs(rel, start) or rel.lower().endswith(".md"):
                if cite not in specs and not ranged:
                    specs.append(cite)
                continue
            if any(c["as"] == cite for c in cites):
                continue
            try:
                at, why = place_cite(run, rel, int(m.group(2)))
            except (OSError, ValueError) as e:
                at, why = None, "could not be read: " + type(e).__name__
            c = {"as": cite, "start": at, "why": why}
            if at:
                c["seen"] = line_seen(run.workdir, rel, int(m.group(2)))
            if ranged:
                c["to"] = int(m.group(3))
            cites.append(c)
        found.append({"id": finding_id(seq, k), "spec": specs, "cites": cites})
    return note_placed(run, stamped(run, found))


def stamped(run, found):
    """-> `found`, each item with how the code it cites stands now (`at`)."""
    read = reader(run) if found else None
    for f in found:
        f["at"] = read(f["cites"])
        f["at"].pop("found")
    return found


READABLE = ("", ADDED_HERE, NOT_SURE, NOT_AT_START)
# a cited range is looked for whole, so a page that cites a whole generated
# file costs no more than this many of its lines
LONGEST = 400


def reader(run):
    """-> read(cites, at=None): how the code `cites` (placed ones) are on
    stands now, {"code": one hash of the product files the run changed, ""
    while it changed none, None where the start was not kept, "place": one of
    the bytes of every product file, a .txt or .md too, "" when none could be
    listed, "files": {each cited product file: its hash, None when it cannot
    be read}, "found": the same as the run found them, "lines":
    {each cite as written: the hash of what it reads, "" when it cannot be
    read}, "many": {a cite the run wrote whose words more than one line of its
    file reads: how many}}. a line is followed from the start commit, or, one
    the run wrote, looked for by what it read in `at`: fewer lines that read
    so than there were is a change of it. a line's end and the blanks at it
    are no change. each file is read once, and the place once."""
    from . import besides

    start = getattr(run, "start", None)
    held, code, lines_at = {}, [], {}

    def text(rel, tree):
        if (rel, tree is None) not in held:
            try:
                said = ruling.as_found(run.workdir, rel, tree)
            except (OSError, ValueError):
                said = None
            held[(rel, tree is None)] = None if said is None else [
                line.rstrip() for line in said.rstrip().split("\n")]
        return held[(rel, tree is None)]

    def whole(rel, tree):
        lines = text(rel, tree)
        return None if lines is None else seen_of("\n".join(lines))

    def product():
        if not code:
            known = getattr(start, "hashed", True)
            changed = besides.run_files(start)
            code.append({"code": None if not known else seen_of("\n".join(
                rel + " " + str(whole(rel, None)) for rel in changed))
                if changed else "", "place": product_seen(start)
                if known and hasattr(start, "product_now")
                and start.product_now() else ""})
        return code[0]

    def span(lines, n, many):
        return seen_of("\n".join(lines[n - 1:n + many])) \
            if 0 < n and n + many <= len(lines) else ""

    def followed(rel, s):
        """-> (the file as the run found it, the line `s` of it as it is
        now, None when no line is surely it)."""
        was, now = text(rel, start), text(rel, None)
        if (rel, s) not in lines_at:
            lines_at[(rel, s)] = changed_to(was, now, s) \
                if was and 0 < s <= len(was) else None
        at = lines_at[(rel, s)]
        return was or [], now[at - 1] if at else None

    def past(c, n):
        last = c.get("to")
        return min(max((last if isinstance(last, int) else n) - n, 0), LONGEST)

    def alike(c, rel, n, seen):
        """-> how many lines of the file read as `seen` now."""
        now, many = text(rel, None) or [], past(c, n)
        return sum(span(now, i, many) == seen
                   for i in range(1, len(now) + 1 - many)) if seen else 0

    def reads(c, rel, n, seen, had):
        now, many = text(rel, None), past(c, n)
        if now is None or seen == "" or c.get("why") not in READABLE:
            return ""
        s = int(c["start"].rpartition(":")[2]) if c.get("start") else 0
        if seen is None:
            line = followed(rel, s)[1] if s and not many else None
            return span(now, n, many) if line is None else seen_of(line)
        if many or not s:
            return seen if alike(c, rel, n, seen) >= had else ""
        was, line = followed(rel, s)
        if line is not None and seen_of(line) == seen \
                or moved_whole(was, now, seen):
            return seen
        return seen_of(line) if line is not None else ""

    def read(cites, at=None):
        out = dict(product(), files={}, found={}, lines={}, many={})
        lines, had = ((at or {}).get(k) or {} for k in ("lines", "many"))
        for c in cites:
            rel, _, n = c["as"].rpartition(":")
            if c.get("why") == NOT_CODE or not n.isdigit():
                continue
            out["files"][rel] = whole(rel, None)
            out["found"][rel] = whole(rel, start)
            line = out["lines"][c["as"]] = reads(
                c, rel, int(n), lines.get(c["as"], "") if at else None,
                had.get(c["as"], 1))
            if not c.get("start") and alike(c, rel, int(n), line) > 1:
                out["many"][c["as"]] = alike(c, rel, int(n), line)
        return out
    return read


def note_placed(run, found):
    """keep `found` on `run.placed` by their ids. -> `found`."""
    placed = getattr(run, "placed", None)
    if not isinstance(placed, dict):
        placed = {}
    placed.update((f["id"], f) for f in found)
    try:
        run.placed = placed
    except AttributeError:
        pass
    return found


def beside_mark(run, mark):
    """-> the spec line, `<file>:<line>`, of a plan's `spec: breaks <spec
    line>, already at <file>:<line> "<quote>"` mark: by its own words the
    code broke that line before the run, so it is a finding beside the
    request, whether or not its quote can be placed. None for any other
    mark, and for one whose spec line no spec file had when the run
    started."""
    m = ruling.ALREADY.match(mark or "")
    if not m:
        return None
    start = getattr(run, "start", None)
    held = planned_at(mark, run.workdir, start)
    if held:
        return held[0]
    rel, n = ruling.path_of(m.group(1)), int(m.group(2))
    if not in_specs(rel, start) or \
            ruling.lines_of(run.workdir, rel, n, n, start)[0] is None:
        return None
    return rel + ":" + str(n)


def planned_breaches(run, step, out, seq):
    """-> `placed_findings` entries, each with the words it is `said` in, for
    the `already at` marks of the lead's own plan (`beside_mark`), [] for
    any other step."""
    if step != getattr(run, "lead", None) or seq is None:
        return []
    start = getattr(run, "start", None)
    found = []
    for k, mark in enumerate(ruling.broken(out.output), 1):
        spec = beside_mark(run, mark)
        if spec is None:
            continue
        m = ruling.ALREADY.match(mark)
        found.append(breach(run, str(seq) + ".m" + str(k), spec,
                            ruling.path_of(m.group(3)) + ":" + m.group(4),
                            planned_at(mark, run.workdir, start), m.group(5)))
    return note_placed(run, stamped(run, found))


def breach(run, fid, spec, at, held, quote):
    c = {"as": at, "start": None, "why": "its quote is on no one line of"
         " that file as the run found it"}
    if held:
        c.update(start=held[1], why="", seen=line_seen(
            run.workdir, held[1].rpartition(":")[0],
            int(held[1].rpartition(":")[2])))
    return {"id": fid, "spec": [spec], "cites": [c],
            "said": "the code already breaks " + spec + " at "
            + (held[1] if held else at) + ' "' + ruling.flat(quote) + '"'}


def own_line(run, cite):
    """whether the code line `cite`, `<file>:<line>` as the file is now, is
    one this run wrote or changed: it is on no line of the start commit, or
    reads otherwise there. a line that cannot be read, or in a test, spec or
    runner's file, is not."""
    from agentweft.guardrails.snapshot import is_runners, is_test

    rel, _, n = cite.rpartition(":")
    start = getattr(run, "start", None)
    if not n.isdigit() or start is None or is_test(rel) \
            or in_specs(rel, start) or is_runners(rel):
        return False
    now, _ = ruling.lines_of(run.workdir, rel, int(n), int(n), None)
    if now is None:
        return False
    was = ruling.as_found(run.workdir, rel, start)
    if was is None:
        return True
    was = was.split("\n")
    at = changed_from(was, run.workdir, rel, int(n))
    return not at or was[int(at[0]) - 1].rstrip("\r") \
        != now[int(n) - 1].rstrip("\r")


def in_request(run, step, out, seq=None, goes=()):
    """-> what the steps found that the lead rules on at the end of `step`:
    each finding of `goes`, the run's steps so far and what they found, that
    no word holds on (`ownpath.to_ask`), and a dispute of the lead's decision.
    any other goes to nobody."""
    from . import ownpath

    # a leg that carries a run on placed none of what the leg before it found
    for _, _, found, _ in goes:
        note_placed(run, [f for f in found or () if isinstance(f, dict)
                          and isinstance(f.get("id"), str)])
    return ownpath.to_ask(run, step, goes) + against_lead(run, step, out, seq)


def own_fixes(run, sent=True, to=""):
    """-> the marks the lead's answer just gave for what breaks on the
    request's own path, taken off the marks held for a proof on the start
    commit, where that path is not. each finding they fix is ruled so on
    `run.found_ruled`: `sent` back `to` a step, with the lines it cites that
    the run had not written (`shared`) and the tests there were, or with
    `sent` False a fix no step was sent out for."""
    held = getattr(run, "adjacent", None) or {}
    marks, fixed = list(getattr(run, "own_marks", None) or ()), {}
    for i, mark in getattr(run, "own_ids", None) or ():
        fixed.setdefault(i, []).append(mark_cite(run, mark))
    run.own_marks, run.own_ids = [], []
    for mark, h in list(held.items()):
        if h.get("route") == FINDING and not h.get("test"):
            del held[mark]
            marks.append(as_placed(mark, h))
            for i in h.get("ids") or ():
                fixed.setdefault(i, []).append(mark_cite(run, mark, h["at"]))
    from .ownpath import now_at

    placed = getattr(run, "placed", None) or {}
    wrote = tests_now(run) if sent and fixed else {}
    for i, more in sorted(fixed.items()):
        cites = list((placed.get(i) or {}).get("cites") or ())
        at = [(c["as"], now_at(run, c)) for c in cites]
        rule_found(run, i, SENT if sent else NOWHERE, shared=[
            as_ for as_, a in at if a and not a[2]] if sent else (),
            cites=[c for c in more if c and all(
                c["as"] != had["as"] for had in cites)], to=to,
            tests=sorted(wrote))
    stamp_rulings(run)
    keep_state(run)
    return marks


def mark_cite(run, mark, start=None):
    """-> the code line a mark of the lead's names, placed as a cite of the
    step's is (`place_cite`), or at `start`, None for a mark in no such form:
    a fix of a finding may change the line the lead names and none its finder
    cited."""
    m = ruling.ALREADY.match(mark or "")
    named = (m.group(3), m.group(4)) if m else (
        OF_REQUEST.match(mark or "") or [None] * 3)
    rel, n = named if m else (named[1], named[2])
    if not rel:
        return None
    rel = ruling.path_of(rel)
    at, why = (start, "") if start else place_cite(run, rel, int(n))
    return {"as": rel + ":" + str(int(n)), "start": at, "why": why}


def tests_now(run):
    """-> {what a test the run added or changed is known by, its code
    included: its id}, a file whose tests are not read one by one as one."""
    from agentweft.guardrails import snapshot

    start = getattr(run, "start", None)
    if not hasattr(start, "new_test_ids"):
        return {}
    out, changes = {}, start.test_changes()
    files = dict((start.from_place(rel), data) for rel, data in changes)
    code = dict((path, snapshot.coded(data, path) or {}) for path, data in
                files.items() if path.endswith(".py"))
    for i in start.new_test_ids(changes):
        path = i.partition("::")[0]
        sha = code.get(path, {}).get(i) or hashlib.sha256(
            files.get(path, b"")).hexdigest()
        out[i + " " + sha[:12]] = i
    return out


def seen_red(run, step, goes):
    """-> [{"id", "how", "tests"}] for each finding the lead sent back to
    `step` while the product still is as it was then: the tests added since
    that fail on an assertion on that code, one run of them, by what
    `tests_now` knows each by. a missing name or a file that does not load is
    no such failure, and what could not be run says nothing."""
    from agentweft.guardrails import redorder, starttests

    from . import fate

    recs = fate.records(goes, getattr(run, "lead", None))
    sent = [(r, r["words"][-1]) for r in recs if r["words"]
            and r["words"][-1]["how"] == SENT and r["words"][-1]["to"] == step]
    read = reader(run) if sent else None
    sent = [(r, w) for r, w in sent if w["at"]
            and read([])["place"] == w["at"].get("place") != ""]
    wrote = tests_now(run) if sent else {}
    new = sorted(set(i for k, i in wrote.items() if ".py::" in i
                     and any(k not in w["tests"] for _, w in sent)))
    cmd = redorder.test_command(run.fm) if new else None
    ran = starttests.run_tests(starttests.base_of(cmd), new, run.workdir,
                               120)[0] if cmd else None
    red = set(t.partition("[")[0] for t, (state, why) in (ran or {}).items()
              if state == "FAILED" and why.startswith(("AssertionError",
                                                       "assert ")))
    return [{"id": r["id"], "how": SEEN_RED, "tests": sorted(
        k for k, i in wrote.items() if i in red and k not in w["tests"])}
        for r, w in sent]


def rule_found(run, fid, how, why="", shared=(), cites=(), to="", tests=()):
    """keep how the lead ruled on the finding `fid`, or what came of asking
    it, for the line of the step that was read and for the head; `cites` is
    the lines the lead's marks name past the finding's own."""
    if fid is None:
        return
    held = getattr(run, "found_ruled", None)
    if held is None:
        held = run.found_ruled = []
    said = {"id": fid, "how": how}
    if why:
        said["why"] = ruling.flat(why)
    if shared:
        said["shared"] = list(shared)
    if to:
        said["to"] = to
    if tests:
        said["tests"] = list(tests)
    if cites:
        own = (getattr(run, "placed", None) or {}).get(fid) or {}
        said["cites"] = list(own.get("cites") or ()) + list(cites)
    held.append(said)


def stamp_rulings(run):
    """keep with each ruling `rule_found` just took how the code stood as it
    was given (`reader`): the finding's own lines, followed from where they
    stood as it was written, and each line the lead's marks name."""
    read = None
    for said in getattr(run, "found_ruled", None) or ():
        if "at" in said:
            continue
        read = read or reader(run)
        own = (getattr(run, "placed", None) or {}).get(said["id"]) or {}
        cites = said.get("cites") or own.get("cites") or ()
        lines = (own.get("at") or {}).get("lines") or {}
        at = read([c for c in cites if c["as"] not in lines])
        kept = read([c for c in cites if c["as"] in lines], own.get("at"))
        for part in ("files", "lines", "many"):
            at[part].update(kept[part])
        at.pop("found")
        said["at"] = at


LEAVE = ("\n\nNOT PART OF THIS RUN. the plan names what the code broke before"
         " the run started:\n\n{found}\n\nleave each as it is, a behaviour"
         " the plan opens with `fix:` for it included: write no test for it"
         " and change no code for it. the run says it on its last page, for"
         " the operator to take up. what the request asks for is still built"
         " so that those spec lines hold for it.\n")


def leave_beside(run, planned, steps):
    """tell each of `steps`, the ones the flow runs after the lead's plan,
    that the breaches the plan marks as there before the run (`planned`,
    from `planned_breaches`) are not this run's to fix."""
    if planned:
        for later in steps:
            run.tell(later, LEAVE.format(found="\n".join(
                "- " + f["said"] for f in planned)))


def line_seen(workdir, rel, n):
    """-> a short hash of line `n` of `rel` as it is now, its line end left
    out, "" when it cannot be read: what a finding's cite saw, held without
    the line's words."""
    try:
        lines, _ = ruling.lines_of(workdir, rel, n, n, None)
    except (OSError, ValueError):
        return ""
    if lines is None:
        return ""
    return seen_of(lines[n - 1])


def seen_of(line):
    import hashlib

    return hashlib.sha1(line.rstrip("\r").encode(
        "utf-8", "surrogatepass")).hexdigest()[:12]


def changed_to(was, now, s):
    """-> the line of `now` that line `s` of `was` is, by the same line map
    `changed_from` reads the other way (an unchanged line exactly, a line
    changed in place by the mutual best), None when the change took it out
    or no line of `now` is surely it."""
    import difflib

    was = [line.rstrip("\r") for line in was]
    now = [line.rstrip("\r") for line in now]

    def best(line, among, pool):
        alike = sorted((difflib.SequenceMatcher(
            None, pool[i].strip(), line.strip()).ratio(), i) for i in among)
        if alike[-1][0] >= 0.5 and (len(alike) < 2
                                    or alike[-2][0] < alike[-1][0]):
            return alike[-1][1]
        return None

    for tag, a, b, c, d in difflib.SequenceMatcher(
            None, was, now, autojunk=False).get_opcodes():
        if not a <= s - 1 < b:
            continue
        if tag == "equal":
            return c + s - a
        if tag == "replace":
            j = best(was[s - 1], range(c, d), now)
            if j is not None and best(now[j], range(a, b), was) == s - 1:
                return j + 1
        return None
    return None


def moved_whole(was, now, seen):
    """whether the line a finding saw (`seen`) is, unchanged, the one line of
    `now` that reads so, and at most one line of `was` did: a line map
    writes a block moved past another as taken out and added again, and
    that line was moved, never changed."""
    return sum(seen_of(line) == seen for line in now) == 1 \
        and sum(seen_of(line) == seen for line in was) <= 1


def touched_cites(run, earlier, flagged=()):
    """-> [{"id", "as"}] for each placed cite of an earlier step's finding
    (`earlier`, their `placed_findings` lists) whose line, followed from the
    start commit to the tree as it is now, no longer reads as the finding
    saw it (`seen`): the step that hands over now, or the runner after the
    step before it, changed the cited line after the finding was written.
    a cite already in `flagged` ({"id", "as"}), one with no `seen` (an older
    record) or one whose file cannot be read now is left out: the first
    step that changed a line is the one named."""
    start = getattr(run, "start", None)
    done = set((f.get("id"), f.get("as")) for f in flagged
               if isinstance(f, dict))
    out = []
    for entries in earlier:
        for e in entries or ():
            if not isinstance(e, dict) or not isinstance(e.get("cites"), list):
                continue
            for c in e["cites"]:
                if not isinstance(c, dict) or not c.get("seen") \
                        or not isinstance(c.get("start"), str) \
                        or (e.get("id"), c.get("as")) in done:
                    continue
                rel, _, s = c["start"].rpartition(":")
                try:
                    was = ruling.as_found(run.workdir, rel, start)
                    now = ruling.as_found(run.workdir, rel, None)
                except (OSError, ValueError):
                    continue
                if was is None or not s.isdigit():
                    continue
                if now is None:
                    if (Path(run.workdir) / rel).exists():
                        continue
                    hit = True
                else:
                    was_l, now_l = was.split("\n"), now.split("\n")
                    for side in (was_l, now_l):
                        if len(side) > 1 and side[-1] == "":
                            side.pop()
                    n = changed_to(was_l, now_l, int(s))
                    hit = (n is None or seen_of(now_l[n - 1]) != c["seen"]) \
                        and not moved_whole(was_l, now_l, c["seen"])
                if hit:
                    done.add((e.get("id"), c["as"]))
                    out.append({"id": e.get("id"), "as": c["as"]})
    return out


def findings(run, step, out, seq=None):
    """-> [(what a non-lead step found, the (spec line, code line) pairs it
    puts to the lead)]: each ADJACENT item of its handoff not shown fixed by
    a test that cites a single line of a spec file and a single line of a
    product file, each in the file as it is now, the tree the step saw, or
    else as the run found it (the start snapshot types the files, never a
    word), on lines (`found_key`) no earlier finding or mark of the run
    holds; and each DOUBTS line that names a question the lead decided in
    this run by its first words, which disputes that decision. [] for the
    lead's own answer and a flow with no lead."""
    from agentweft.guardrails.snapshot import is_test

    head = getattr(run, "lead", None)
    if head is None or head == step or \
            out.block.get("state") not in (PRESENT, PARTIAL):
        return []
    start = getattr(run, "start", None)
    known = held_pairs(run)
    found = []
    for k, item in enumerate(out.block.get("adjacent") or [], 1):
        said, fixed, test = split_found(item)
        if fixed and test:
            continue
        specs = [c for c in spec_cites(said, run.workdir, start, now=True)
                 if c[1] == c[2]]
        code = [c for c in cites_in(said, run.workdir, start, now=True)
                if c[1] == c[2] and c not in specs and not is_test(c[0])]
        pairs = [(s[0] + ":" + str(s[1]), c[0] + ":" + str(c[1]))
                 for s in specs for c in code]
        # a step that cites a line the change already fixed names it as
        # the run found it, so either reading of the cite is the same lines
        new = [p for p in pairs if found_key(run, p) not in known
               and found_key(run, p, now=False) not in known]
        if new:
            found.append((said, new) if seq is None
                         else (said, new, finding_id(seq, k)))
            known |= set(found_key(run, p) for p in new)
    return found + against_lead(run, step, out, seq)


def against_lead(run, step, out, seq=None):
    """-> [(the doubt, its pair)]: each DOUBTS line of a non-lead step that
    names a question the lead decided in this run by its first words, which
    disputes that decision. it is about the request, so the lead answers it;
    what a step found beside the request (ADJACENT) goes to nobody and is
    said on the head."""
    head = getattr(run, "lead", None)
    if head is None or head == step or \
            out.block.get("state") not in (PRESENT, PARTIAL):
        return []
    known, found = held_pairs(run), []
    for k, doubt in enumerate(out.block.get("doubts") or [], 1):
        flat = " ".join(doubt.lower().split())
        for key in getattr(run, "led", None) or {}:
            words = ASKED_LINE.sub("", key.replace("needs:", "NEEDS:", 1)
                                   ).split()[:CARRIED + 1]
            pair = ("dispute", key)
            if len(words) > CARRIED and " ".join(words) in flat \
                    and pair not in known:
                said = (doubt + "\n(disputes the lead's decision: "
                        + run.led[key] + ")")
                found.append((said, [pair]) if seq is None
                             else (said, [pair], str(seq) + ".d" + str(k)))
                known.add(pair)
    return found


SPEC_DOUBT = ("a doubt citing spec line {} would go to the lead as a finding"
              " (observed: nothing is asked and nothing stops on it)")


def spec_doubts(run, step, out):
    """-> [{"cites", "would"}] for each DOUBTS item of a non-lead step's
    handoff that cites a single line of a spec file of the run (the start
    snapshot types the file, never a word), in the file as it is now or as
    the run found it: the lines it cites and what would happen if such a
    doubt were placed as an ADJACENT finding is. observed only. [] for the
    lead's answer, the retro, a flow with no lead and a run with no
    snapshot."""
    from .retro import STEP as RETRO

    head = getattr(run, "lead", None)
    block = getattr(out, "block", None)
    if head is None or step in (head, RETRO) or not isinstance(block, dict) \
            or block.get("state") not in (PRESENT, PARTIAL):
        return []
    start = getattr(run, "start", None)
    said = []
    for doubt in block.get("doubts") or []:
        if not isinstance(doubt, str):
            continue
        try:
            specs = [c for c in spec_cites(doubt, run.workdir, start, now=True)
                     if c[1] == c[2]]
        except (OSError, ValueError):
            continue
        lines = []
        for c in specs:
            cite = c[0] + ":" + str(c[1])
            if cite not in lines:
                lines.append(cite)
        if lines:
            said.append({"cites": lines,
                         "would": SPEC_DOUBT.format(", ".join(lines))})
    return said


def finding_question(run, found):
    """-> the findings as one ask, each a NEEDS line under its number with
    the two lines it cites printed from the tree `findings` read them in
    (`cite_line`), each saying which."""
    parts = []
    for n, f in enumerate(found, 1):
        said, pairs = f[0], f[1]
        lines = ["NEEDS: " + str(n) + ". " + ruling.flat(said)]
        cites = []
        for pair in pairs:
            for cite in pair:
                if cite in cites:
                    continue
                cites.append(cite)
                text, tree = cite_line(run, cite)
                if text is not None:
                    lines.append("- " + cite + ' "' + ruling.flat(text)
                                 + '" (' + tree + ")")
        if len(lines) > 1:
            lines.insert(1, "CITES:")
        if len(f) > 3 and f[3]:
            lines.append("asked because " + f[3])
        parts.append("\n".join(lines))
    return "\n".join(parts)


def lead_fixes(output, wanted):
    """-> {number: (the `FIX <n>:` line's words, [each mark under it])} of
    a lead's answer to findings: every `spec: breaks` line after the FIX
    line, up to the next numbered answer line (`lead.ANSWER_N`) or the
    first line after a blank one that is no mark; a FIX with no mark under
    it holds none. every FIX block of one number is read, a lead writing
    one per mark: the marks of a later block are added under that number
    (a mark already there once), its FIX line the first block's."""
    from . import verbs

    seen = verbs.visible(output)
    out = {}
    for i, (_, line) in enumerate(seen):
        m = FIX_N.match(line)
        if not m or int(m.group(1)) not in wanted:
            continue
        marks, blank = [], False
        for _, after in seen[i + 1:]:
            said = after.strip()
            if not said:
                blank = True
            elif lead.ANSWER_N.match(said):
                break
            elif ruling.BREAKS.match(said):
                marks.append(said)
            elif blank:
                break
        n = int(m.group(1))
        if n in out:
            out[n][1].extend(x for x in marks if x not in out[n][1])
        else:
            out[n] = (verbs.words(line, m.start(2)), marks)
    return out


def lead_stales(output, wanted):
    """-> {number: (the spec file, its line number, the line as quoted, the
    line proposed)} of a lead's `STALE <n>:` lines."""
    from . import verbs

    out = {}
    for _, line in verbs.visible(output):
        m = STALE_N.match(line)
        if m and int(m.group(1)) in wanted and int(m.group(1)) not in out:
            out[int(m.group(1))] = (m.group(2), int(m.group(3)), m.group(4),
                                    m.group(5).strip())
    return out


def stale_held(run, said, pairs):
    """-> the head's item for a lead's `STALE` answer (`lead_stales`), None
    when it does not hold: the file is a spec file as the run found it, the
    line is the finding's spec line, it reads as quoted, and the proposed
    line is another line."""
    rel, n, quote, proposed = said
    start = getattr(run, "start", None)
    cite = ruling.path_of(rel) + ":" + str(n)
    if not spec_cites(cite, run.workdir, start) or \
            cite not in [p[0] for p in pairs] or not proposed:
        return None
    text, _ = ruling.lines_of(run.workdir, ruling.path_of(rel), n, n, start)
    if text is None or ruling.flat(text[n - 1]) != ruling.flat(quote) or \
            ruling.flat(proposed) == ruling.flat(quote):
        return None
    return {"at": cite, "line": text[n - 1].strip(), "proposed": proposed,
            "quoted": True}


def finding_pass(run, step, found, given, where, folder):
    """-> (the lead's Handoff or None, what follows, the question as the
    operator gets it): the findings of `step` (`findings`) go to the lead in
    one numbered ask. for each the
    lead answers `FIX <n>: <spec line> for <the path>` with its mark under
    it or them, `DECIDED <n>:` with a why, or `ESCALATE <n>:`. every mark
    under a FIX (`lead_fixes`) the runner can place (`placed_at`) is held on
    `run.adjacent`, at the line as the run found it, whichever line of the
    file it is, to be shown red by a sibling test and fixed ("fix"), with
    the finding's lines it was the lead's fix for (`answered`). a decision
    goes on record as the lead's (""). how it ruled on each is kept
    (`rule_found`). what a step found never parks the run: one the lead
    escalates is left to the operator on the head. a dispute of the lead's
    own decision is about the request, so its escalation parks ("park"), and
    so does a decision of it that names a test the run started with,
    as the test question (`decided_risk`), what the record keeps of it on
    `run.lead_held`; what else was asked with it is then asked again when the
    run is carried on. an answer the runner cannot take (a mark it cannot
    place, a FIX line naming another spec line, a FIX with no mark, a stale
    line that does not hold, no taught form) is observed only (`seen_only`):
    the run has built and its gates passed, so a reading of the lead's
    answer never stops it, and the finding stays printed beside the change.
    a lead the run cannot pay for, or that was cut, does not decide: each
    finding stays printed beside the change and the run goes on (None, "",
    "")."""
    head = run.lead
    question = finding_question(run, found)
    before = set(getattr(run, "found", None) or ())
    asks = [f[1][0][0] == "dispute" for f in found]
    fids = [f[2] if len(f) > 2 else None for f in found]
    run.found_ruled = []

    def keys(fs):
        return set(found_key(run, p) for f in fs for p in f[1])

    def parked():
        """keep only the disputes as asked: the rest was not ruled on."""
        run.found = before | keys(f for f, d in zip(found, asks) if d)
        run.found_ruled = []
        keep_state(run)

    run.found = before | keys(found)
    keep_state(run)
    waits = run.budget.ahead(1)
    if head in (getattr(run, "cut", None) or {}) or waits:
        print("the run could not pay for " + head + " to decide what " + step
              + " found beside the change; it stays in the handoff")
        for fid, dispute in zip(fids, asks):
            if not dispute:
                rule_found(run, fid, UNPAID)
        stamp_rulings(run)
        return None, "", ""
    out, held = lead_go(run, head, given, lead.finding_brief(step, question),
                        folder, asker=step)
    if held:
        parked()
        held_for(run, stops.BY_REFUSED, held)
        return out, "park", lead.passed(question, held)
    wanted = list(range(1, len(found) + 1))
    decided, escalated, whole = lead.each(out.output, wanted)
    fixes = lead_fixes(out.output, wanted)
    stales = lead_stales(out.output, wanted)
    start = getattr(run, "start", None)
    wrong, marks, stale, untaken = [], {}, [], []
    own, own_ids = [], []
    for n in wanted:
        fid = fids[n - 1]
        if whole is not None or n in escalated:
            why = (whole if whole is not None else escalated[n]) \
                or "no reason"
            if asks[n - 1]:
                wrong.append(str(n) + " escalated: " + why)
            else:
                rule_found(run, fid, LEFT_TO, why)
        elif n in stales and n not in fixes:
            held = stale_held(run, stales[n], found[n - 1][1])
            if held is None:
                untaken.append(str(n) + " is called stale, but " + stales[n][0]
                               + ":" + str(stales[n][1]) + " is not the"
                               " finding's spec line as quoted, or nothing"
                               " new is proposed for it")
            else:
                held["by"] = head + ", for what " + step + " found"
                stale.append(held)
                rule_found(run, fid, BESIDE_IT, held["at"] + " is out of date,"
                           " by the lead's word")
        elif n in fixes:
            named = (fixes[n][0].split() or [""])[0].strip("`'\",")
            if not fixes[n][1]:
                untaken.append(str(n) + " is answered FIX with no mark under"
                               " it")
            taken = {}
            for mark in fixes[n][1]:
                held, why = placed_at(mark, run.workdir, start)
                if held is None and (own_mark(run, mark, named)
                                     or request_mark(run, mark)):
                    own.append(mark)
                    own_ids.append((fid, mark))
                elif held is None:
                    untaken.append(str(n) + " is marked " + mark + ": " + why
                                   + (" " + IDS_SAID.format(fid) if fid
                                      else ""))
                elif ruling.path_of(named) != held[0]:
                    untaken.append(str(n) + " is marked on " + held[0]
                                   + ", and its FIX line names "
                                   + (named or "no spec line"))
                else:
                    taken[mark] = held
            for mark, held in taken.items():
                led, ids = marks.get(mark, held + ([], []))[2:]
                marks[mark] = held + (led + [
                    c for c in answered(found[n - 1][1]) if c not in led],
                    ids + ([fid] if fid and fid not in ids else []))
        elif n not in decided:
            untaken.append(str(n) + " was answered in no form the lead is"
                           " taught")
    for why in untaken:
        seen_only(run, UNTAKEN.format(lead=head, step=step, why=why))
    if wrong:
        why = head + " did not settle what " + step + " found: " + \
            "; ".join(wrong)
        parked()
        held_for(run, stops.BY_ESCALATED)
        out.meta["passed"] = why
        return out, "park", lead.passed(question, why)
    asked = lead.parts(question) if len(found) > 1 else {1: question}
    for n in sorted(decided):
        if n in fixes or n in stales:
            continue
        if not asks[n - 1]:
            rule_found(run, fids[n - 1], BESIDE_IT, decided[n][0])
            continue
        said, record = decided_risk(run, step, asked[n], *decided[n])
        if said:
            parked()
            run.lead_held = record
            out.meta["passed"] = (head + " decided " + str(n) + " on a test"
                                  " the run started with, which only the"
                                  " operator lets change")
            return out, "park", said
    held_stale = getattr(run, "stale", None)
    if held_stale is None:
        held_stale = run.stale = []
    for s in stale:
        if all(s["at"] != h["at"] for h in held_stale):
            held_stale.append(s)
        print(head + ", the flow's lead, finds " + s["at"] + " out of date;"
              " the head asks the operator to change it")
    for n in sorted(decided):
        if n in fixes or n in stales:
            continue
        run.rule(*lead.recorded(head, step, where, asked[n], *decided[n]),
                 by=rulings.LEAD, question=n if len(found) > 1 else None)
        print(head + ", the flow's lead, decided what " + step + " found: "
              + decided[n][0])
    adjacent = getattr(run, "adjacent", None)
    if adjacent is None:
        adjacent = run.adjacent = {}
    for mark, (spec, at, led, ids) in marks.items():
        h = adjacent.setdefault(mark, {"spec": spec, "at": at, "test": None,
                                       "route": FINDING})
        if h.get("route") == FINDING:
            was = [c for c in h.get("led") or () if isinstance(c, str)]
            h["led"] = was + [c for c in led if c not in was]
            had = [i for i in h.get("ids") or () if isinstance(i, str)]
            if had or ids:
                h["ids"] = had + [i for i in ids if i not in had]
            starts = [s for s in h.get("starts") or () if isinstance(s, str)]
            for i in ids:
                entry = (getattr(run, "placed", None) or {}).get(i) or {}
                starts += [c["start"] for c in entry.get("cites") or ()
                           if isinstance(c, dict) and isinstance(
                               c.get("start"), str) and c["start"] not in
                           starts]
            if starts:
                h["starts"] = starts
        print(head + ", the flow's lead, marks what " + step + " found as a"
              " spec line already broken: " + mark)
    if own:
        run.own_marks = own
        run.own_ids = [(i, mark) for i, mark in own_ids if i]
    ruled = set(r["id"] for r in run.found_ruled) | set(
        i for i, _ in own_ids) | set(
            i for _, _, _, ids in marks.values() for i in ids)
    for fid, dispute in zip(fids, asks):
        if fid is not None and not dispute and fid not in ruled:
            rule_found(run, fid, NOT_READ)
    stamp_rulings(run)
    keep_state(run)
    return out, "fix" if marks or own else "", ""


def own_mark(run, mark, named):
    """whether a mark of the lead's that is on no line of the start commit is
    on one this run wrote: its quote is on the line it names as the file is
    now, that line is the run's (`own_line`), and its spec line is the one
    its FIX line names."""
    m = ruling.ALREADY.match(mark or "")
    if not m or ruling.path_of(named) != ruling.path_of(
            m.group(1)) + ":" + m.group(2):
        return False
    rel, n = ruling.path_of(m.group(3)), int(m.group(4))
    now, _ = ruling.lines_of(run.workdir, rel, n, n, None)
    return now is not None and holds_quote(now[n - 1], ruling.flat(
        m.group(5))) and own_line(run, rel + ":" + str(n))


# a FIX of what breaks no line of the spec, a crash say
OF_REQUEST = re.compile(r"""^\s*(?:-\s*)?spec:\s*breaks\s+the\s+request\s*,"""
                        r"""\s*already\s+at\s+[`'"]?([^\s:`'"]+):(\d+)[`'"]?"""
                        r"""\s+"(.*)"\s*$""", re.I)


def request_mark(run, mark):
    """whether a mark of the lead's says the request itself is broken at a
    line of the product, its quote on that line as the file is now."""
    from agentweft.guardrails.snapshot import is_runners, is_test

    m = OF_REQUEST.match(mark or "")
    if not m:
        return False
    rel, n = ruling.path_of(m.group(1)), int(m.group(2))
    if is_test(rel) or in_specs(rel, getattr(run, "start", None)) \
            or is_runners(rel):
        return False
    now, _ = ruling.lines_of(run.workdir, rel, n, n, None)
    return now is not None and holds_quote(now[n - 1], ruling.flat(
        m.group(3)))


FINDING = "finding"
UNTAKEN = "the runner could not take {lead}'s answer to what {step} found: {why}"
NOT_SHOWN = "{mark} is taken off as not shown broken: {why}"


LED = "the lead's fix for what was found at "
NO_CODE_LINE = "no code line"


def answered(pairs):
    """-> the finding's code lines, as the finder cited them: the lead's
    word that its mark is the fix, shown beside the finding, never as the
    finding fixed. the mark is held at its line as the run found the file
    and the finder cited the tree it saw, so the runner pairs no cite with
    the mark's line."""
    code = []
    for p in pairs:
        if p[0] != "dispute" and p[1] not in code:
            code.append(p[1])
    return code


def seen_only(run, line):
    """keep `line`, what would have stopped the run after a finding raised
    once it had built, as observed only: on `run.finding_seen` for the run
    and on `run.sibling_seen`, which the head lists under not done
    (`sibling_unfixed` starts that list from the first). the outcome is not
    changed for it."""
    for name in ("finding_seen", "sibling_seen"):
        held = getattr(run, name, None)
        if held is None:
            held = []
            setattr(run, name, held)
        if line not in held:
            held.append(line)
    print(WOULD + line)


def test_writer(run, route, step):
    """-> the step at or before `step` in the flow that is held to a red
    test, the last such one: it writes the sibling test of a mark."""
    order = list(route.order)
    if step not in order:
        return None
    for s in reversed(order[:order.index(step) + 1]):
        if run.wants_red(s):
            return s
    return None


def lead_pass(trail, run, out, asker, decided, cap=False):
    """write the lead's go at a question into the trail, as its own line:
    decided when its decision is on record, overruled when it answered
    DECIDED and the runner did not hold it, else escalated. its cites past
    a file's end are on the line too (`cited_past_end`). `cap` marks its go
    at a redo past the cap (`cap_pass` on the line): asked for a decision
    alone, so no handoff is owed, and an escalation or a let-through it
    gave is a ruling the operator now holds."""
    entry = trail.open(run.lead, run.taken(),
                       run.by_step.get(run.lead, run.provider), asker,
                       output=out.output)
    entry.handoff = out.block
    entry.found = placed_findings(run, run.lead, out, entry.seq) or None
    entry.police = out.meta.get("police")
    entry.decided = bool(decided)
    entry.past_end = cited_past_end(run, out, looked=False) or None
    if cap:
        entry.cap_pass = True
        if not decided:
            entry.consulted = "ruling"
    if decided:
        trail.close(entry, "decided", to=asker)
        return
    said = lead.read(out.output)[0] is not None
    trail.close(entry, "overruled" if said else "escalated",
                why=out.meta.get("passed") or None)


def rides(step, out):
    """-> the doubt `step`'s question became, "" when it asked nothing that
    changes no code. the question comes out of `out` and the doubt goes into
    its block, so every reader after this sees a step that went on."""
    found = ruling.demoted(out.output)
    if found is None:
        return ""
    out.output, doubt = found
    if out.block.get("state") in (PRESENT, PARTIAL):
        out.block["doubts"].append(doubt)
    print(step + " asked what changes no code, and went on: " + doubt)
    return doubt


PARK, OBSERVE = "park", "observe"
NO_AUTOMATION = ("no automation in this flow: it names no lead, so every"
                 " question goes to the operator")
NO_LEAD_WOULD = ("{step} asked in a flow with no lead, where every question"
                 " waits for the operator; the product had changed, so the"
                 " run went on past it")


def no_lead_hold(run):
    """-> PARK when a step's question the run would carry on past waits for
    the operator instead: the flow names no lead, so nothing decides for the
    operator, and no product file differs from the start, so no built tree
    is held; OBSERVE when the product changed or the run keeps no snapshot
    to tell, where the park is only said (`no_lead_seen`); None in a flow
    with a lead, and in one with no step that says `writes: product`, where
    "before the product changes" is every moment of the run."""
    if getattr(run, "lead", None) is not None or not writes_product(run):
        return None
    start = getattr(run, "start", None)
    if start is None or not getattr(start, "hashed", False) \
            or start.product_changed():
        return OBSERVE
    return PARK


def writes_product(run):
    """whether a step of the run's flow says `writes: product`."""
    steps = getattr(getattr(run, "fm", None), "steps", None) or ()
    return any(isinstance(s, dict) and s.get("writes") == "product"
               for s in steps)


def no_lead_seen(run, step):
    """keep, observed only, that `step`'s question would have stopped a flow
    with no lead had the product not changed (`seen_only`)."""
    seen_only(run, NO_LEAD_WOULD.format(step=step))


def no_lead_question(run, step, out, hold):
    """-> every QUESTION of `step`'s HANDOFF block the operator has not
    answered in this run (`answered_here`) as a NEEDS, its RECOMMEND and
    SIZE under it, in a flow with no lead (`hold`, from `no_lead_hold`, not
    None); more than one is numbered the way `ruling.asked_of` numbers
    NEEDS lines, so they are asked and answered as one. "" when none is
    left."""
    if hold is None:
        return ""
    return block_question(run, out)


def block_question(run, out):
    """-> every QUESTION of the HANDOFF block of `out` neither the operator
    (`answered_here`) nor the flow's lead (`run.led`) has answered in this
    run, as a NEEDS, its RECOMMEND and SIZE under it; more than one is
    numbered the way `ruling.asked_of` numbers NEEDS lines, so they are
    asked and answered as one. "" when none is left."""
    block = getattr(out, "block", None)
    if not isinstance(block, dict) \
            or block.get("state") not in (PRESENT, PARTIAL):
        return ""
    asked = set(k for k, v in (getattr(run, "led", None) or {}).items() if v)
    for lines, answer in answered_with(run):
        count = len(lead.numbers("\n".join(lines)))
        skipped = lead.unanswered(answer, count) \
            if count and answer is not None else []
        for line in lines:
            m = lead.NUMBERED.match(line)
            if ASKED_LINE.match(line) and not (
                    m and int(m.group(1)) in skipped):
                asked.add(lead.key(ASKED_LINE.sub("NEEDS: ", line, count=1)))
    left = []
    for q in block.get("questions") or []:
        text = ruling.flat(q.get("question") or "")
        if not text or ruling.says_none(text) \
                or lead.key("NEEDS: " + text) in asked \
                or text in [t for t, _ in left]:
            continue
        left.append((text, offered_lines(q) + [
            key.upper() + ": " + ruling.flat(q[key])
            for key in ("recommend", "size") if q.get(key)]))
    number = len(left) > 1
    said = "\n".join("\n".join(["NEEDS: " + (str(n) + ". " if number else "")
                                + text] + under)
                     for n, (text, under) in enumerate(left, 1))
    return "" if said and lead.key(said) in asked else said


LEAD_WOULD = ("{step} asked once the product had changed; the flow's lead did"
              " not decide it, so it waits for the operator, and the run went"
              " on past it")


def lead_hold(run, step):
    """-> PARK when the flow's lead takes `step`'s HANDOFF question and, not
    deciding it, the run waits for the operator: nothing of the product
    differs from the start, so no built tree is held; OBSERVE when the
    product changed, the run keeps no snapshot to tell, or no step of the
    flow says `writes: product`, where the lead still takes the question and
    a park is only said (`lead_seen`); None in a flow with no lead and for
    the lead's own question, which `lead_parks` reads."""
    head = getattr(run, "lead", None)
    if head is None or head == step:
        return None
    if not writes_product(run):
        return OBSERVE
    start = getattr(run, "start", None)
    if start is None or not getattr(start, "hashed", False) \
            or start.product_changed():
        return OBSERVE
    return PARK


def lead_asks(run, route, step, out, run_dir=None, lap=None):
    """-> (the question that goes to the flow's lead, or "", what
    `check_step` said of the answer, None when the gates were not run), for
    a step's HANDOFF question in a flow with a lead (`block_question`). only
    a step whose gates passed with nothing held for a ruling asks it; a step
    whose gates failed is judged by them as before and asks again on its
    next go. the gates' upkeep is booked to the leg's `lap` as checks."""
    asked = block_question(run, out)
    if not asked:
        return "", None
    if lap is not None:
        lap.to("checks")
    checked = check_step(run, route, step, out, run_dir=run_dir)
    if lap is not None:
        lap.to("asks")
    clean = not checked[0] and not checked[1] \
        and not any(k in out.meta for k in HELD)
    return (asked if clean else ""), checked


def lead_seen(run, step):
    """keep, observed only, that `step`'s question, left to the operator by
    the flow's lead, would have stopped the run had the product not changed
    (`seen_only`)."""
    seen_only(run, LEAD_WOULD.format(step=step))


def offered_lines(q):
    """-> the OPTIONS block of a HANDOFF question `q`, its lines as a NEEDS
    question carries them; [] for a question that offers none."""
    said = [ruling.flat(o) for o in q.get("options") or [] if o.strip()]
    return ["OPTIONS:"] + ["- " + o for o in said] if said else []


def own_options(out, asked):
    """-> the OPTIONS block of the question of `out`'s HANDOFF block that
    `asked`, a NEEDS line `lead_questions` made of it, came from."""
    for q in (getattr(out, "block", None) or {}).get("questions") or []:
        if "NEEDS: " + ruling.flat(q.get("question") or "") == asked:
            return offered_lines(q)
    return []


def no_lead_asks(run, route, step, out, hold, run_dir=None, lap=None):
    """-> (the question the run parks on, or "", what `check_step` said of
    the answer, None when the gates were not run), for a step's HANDOFF
    question in a flow with no lead (`no_lead_question`). it holds only a
    step whose gates passed with nothing held for a ruling, the run that
    would have gone on past it; a step whose gates failed is judged by them
    as before. under OBSERVE that hold is kept (`no_lead_seen`) and the
    run goes on. the gates' upkeep is booked to the leg's `lap` as checks,
    and the asks phase taken up again after them."""
    asked = no_lead_question(run, step, out, hold)
    if not asked:
        return "", None
    if lap is not None:
        lap.to("checks")
    checked = check_step(run, route, step, out, run_dir=run_dir)
    if lap is not None:
        lap.to("asks")
    clean = not checked[0] and not checked[1] \
        and not any(k in out.meta for k in HELD)
    if clean and hold == OBSERVE:
        no_lead_seen(run, step)
        return "", checked
    if clean:
        held_for(run, stops.BY_NO_LEAD, NO_AUTOMATION)
    return (asked if clean else ""), checked


def given_answers(run):
    """-> the digests of the decisions.md entries --answer wrote in this run
    or a leg it carries on from."""
    kept = getattr(run, "kept", None)
    if kept is None:
        return set()
    return set(w.get("sha256") for w in kept.written
               if w.get("by") == "answer")


def answered_here(run):
    """-> the questions this run, or a leg it carries on from, put to the
    person and had answered with --answer, each as its lines."""
    return [lines for lines, _ in answered_with(run)]


def answered_with(run):
    """-> [(a question's lines, the answer given)] of `answered_here`; the
    answer None for an entry the lead decided, which answers it whole."""
    kept = getattr(run, "kept", None)
    if kept is None:
        return []
    given = given_answers(run)
    out = []
    for d in kept.read():
        found = ruling.settled(d) if rulings.digest(d) in given else None
        if found:
            said = ruling.asked_and_answered(d)
            out.append((found[1].split("\n"), said[1] if said else None))
    return out


def answered_marks(answered):
    """-> the (kind, file, line) of every spec line a mark listed in a
    question of `answered` (`answered_here`) cites."""
    out = set()
    for lines in answered:
        for line in lines:
            mark = line.strip().lstrip("-").strip()
            if mark.startswith(UNREAD_SPEC):
                mark = mark[len(UNREAD_SPEC):]
            if ruling.BREAKS.match(mark) or ruling.CONTRADICTS.match(mark) \
                    or unread_spec(mark):
                out |= ruling.mark_lines(mark)
    return out


SPEC_KEY = re.compile(r"^[\s>*_`+\-]*spec(?=[\s*_`:])[\s*_`]*(:?)[\s*_`]*(.*?)"
                      r"\s*$", re.I)
SPEC_VERB = re.compile(r"^(?:allows|adds\s+to|nothing|contradicts?|breaks?|"
                       r"broken|violates?|conflicts?)\b", re.I)
# the forms planner.md teaches that mark nothing; the two that mark are read
# by ruling.BREAKS and ruling.CONTRADICTS
QUIET = re.compile(r"^(?:allows\s+\S|adds\s+to\s+\S|nothing\s+in\s+the\s+spec"
                   r"\b)", re.I)
# planner.md teaches "anything the spec leaves open, say so on its own line"
# with no form: `spec leaves open: ...` and `spec open: ...` are that line
LEFT_OPEN = re.compile(r"^(?:leaves\s+)?open\s*:", re.I)


def unread_spec(line, planned=True):
    """whether `line` opens as a behaviour's `spec` line and reads as none of
    the five forms the plan is taught: no colon, bold, a verb off the list
    or out of its form. such a line parks like a mark, never passes. a line
    saying what the spec leaves open (`spec leaves open: ...`, `spec open:
    ...`) is none of them and marks nothing, with a cite or without. a line
    with no colon and no spec verb that only cites a line is read so only
    where the plan writes its `spec` lines (`planned`): the same words in a
    HANDOFF item or other prose are a sentence that opens with the word."""
    m = SPEC_KEY.match(line or "")
    if not m or ruling.BREAKS.match(line) or ruling.CONTRADICTS.match(line):
        return False
    if not m.group(1):
        said = m.group(2)
        if LEFT_OPEN.match(said):
            return False
        return bool(SPEC_VERB.match(said)
                    or planned and ruling.MARKED.search(said))
    plain = re.match(r"^\s*(?:-\s*)?spec:\s*(.*)$", line.strip(), re.I)
    return not (plain and QUIET.match(plain.group(1)))


BEHAVIOUR = re.compile(r"^(\s*)-\s*behaviour\s*:", re.I)
PLAN_KEY = re.compile(r"^\s*(?:-\s*)?(?:file|spec)\b", re.I)


def plan_lines(shown):
    """-> the indexes of `shown` (`verbs.visible`) that sit in a behaviour
    entry of the plan, outside the HANDOFF block: the `- behaviour:` line and
    each line after it, up to a blank one, that is indented deeper than its
    dash or opens with `file` or `spec`."""
    from .handoff import bounds

    span, _ = bounds(shown)
    out, dash = set(), None
    for n, (_, line) in enumerate(shown):
        if span is not None and span[0] <= n <= span[1]:
            dash = None
            continue
        m = BEHAVIOUR.match(line)
        if m:
            dash = len(m.group(1))
        elif dash is None or not line.strip() or (
                len(line) - len(line.lstrip()) <= dash
                and not PLAN_KEY.match(line)):
            dash = None
            continue
        out.add(n)
    return out


def unread_specs(output):
    """-> the lines of `output` that `unread_spec` finds, as written, the
    plan's own lines read as `planned` (`plan_lines`)."""
    from . import verbs

    shown = verbs.visible(output)
    planned = plan_lines(shown)
    return [line.strip().lstrip("-").strip() for n, (_, line) in
            enumerate(shown) if unread_spec(line, n in planned)]


def marked(run, step, out, answered=()):
    """-> the `spec: breaks` and `spec: contradicts` marks of the lead's own
    answer, as written, but those on lines an answer of the run already
    ruled on: a ruling that lets them change (`ruling.mark_ruled`), a
    `request:` answer that holds them (`spec_line_held`), an `override:`
    whose rename each restates (`spec_line_restated`), or a mark of the
    same kind in a question of `answered` (`answered_here`) that already
    put every cited line to the person, however the mark is worded around
    its cite. a line the code broke before the run (`beside_mark`) is said
    on the head and never asked about; a plain `breaks` of that same line on
    the same page says the request breaks it, so it is asked like any other.
    a `breaks` typed kept (`kept_mark`) is the lead's own
    decision only on a page whose QUESTION cites that same line, whose
    decision the run records; on a page that asks none, or asks about
    another line, it is a plain `breaks`. [] for any
    other step. each sends the lead's questions to the person."""
    if step != getattr(run, "lead", None):
        return []
    said = [ruling.flat(q.get("question") or "")
            for q in out.block.get("questions") or []]
    asked = set()
    if out.block.get("state") in (PRESENT, PARTIAL):
        for t in said:
            if t and not ruling.says_none(t):
                asked |= set((f, n) for _, f, n in ruling.mark_lines(t))
    start = getattr(run, "start", None)
    ruled = [r for r in (getattr(run, "spec_line_covered", None),
                         getattr(run, "spec_line_held", None),
                         getattr(run, "spec_line_restated", None))
             if r is not None]
    put = answered_marks(answered)
    found = []
    for m in ruling.broken(out.output):
        cited = ruling.mark_lines(m)
        if cited and cited <= put:
            continue
        if beside_mark(run, m) or (
                kept_mark(run, m) and cited
                and set((f, n) for _, f, n in cited) <= asked):
            continue
        if any(ruling.mark_ruled(m, run.workdir, start, r) for r in ruled):
            continue
        found.append(m)
    for m in unread_specs(out.output):
        cited = ruling.mark_lines(m)
        if not (cited and cited <= put):
            found.append(UNREAD_SPEC + m)
    return found


UNREAD_SPEC = "read as a spec line not in a taught form: "


def kept_mark(run, mark):
    """whether `mark` is a plan's `spec: breaks <spec file>:<line>, kept`,
    its recommendation leaving that line's words as they are, read so only
    in a flow whose `spec_files:` is `additions` or `read-only`: there the
    spec files' check holds the line unchanged to the end, and a lead's
    entry never lets it change. in any other flow, for a file that is no
    spec file of the run, a line the file did not have when the run
    started, a range or any words after `kept`, it is a plain `breaks`."""
    from agentweft.guardrails import specfiles

    fm = getattr(run, "fm", None)
    mode = fm.get("spec_files") if fm is not None else None
    m = ruling.KEPT.match(mark or "")
    start = getattr(run, "start", None)
    if mode not in (specfiles.ADDITIONS, specfiles.READ_ONLY) or not m \
            or start is None:
        return False
    rel, n = ruling.path_of(m.group(1)), int(m.group(2))
    if not in_specs(rel, start):
        return False
    return ruling.lines_of(run.workdir, rel, n, n, start)[0] is not None


SIBLING = "SIBLING TEST"


def adjacent_fix(run, out, mark):
    """whether `mark` is a spec line the code already breaks for a sibling
    path, to be fixed test-first rather than asked about: its quote is on
    the code line it names, or on one line of that file (`planned_at`),
    the plan carries a `fix:`
    behaviour for that spec line, and no sibling test has shown it is not
    broken there. each such mark is kept on `run.adjacent` until a test
    writer proves it."""
    held = planned_at(mark, run.workdir, getattr(run, "start", None))
    if held is None or not ruling.fix_planned(out.output, held[0]):
        return False
    if mark in (getattr(run, "not_broken", None) or ()):
        return False
    adjacent = getattr(run, "adjacent", None)
    if adjacent is None:
        adjacent = run.adjacent = {}
    if mark not in adjacent:
        adjacent[mark] = {"spec": held[0], "at": held[1], "test": None}
        keep_state(run)
    return True


def planned_at(mark, workdir, start):
    """-> (the spec line, the code line as the run found it) of a plan's
    `already at` mark: the line it names when its quote is on it
    (`ruling.already_at`), else the one line of that file as the run found
    it that holds the quote, so a line counted over several files, past the
    file's end or off by some lines, is placed. None for a quote on no line
    or on more than one, a search in a test or spec file, every mark
    `ruling.already_at` refuses at the line found, and any other form."""
    from agentweft.guardrails.snapshot import is_test

    held = ruling.already_at(mark, workdir, start)
    m = ruling.ALREADY.match(mark or "")
    if held or not m:
        return held
    rel = ruling.path_of(m.group(3))
    if is_test(rel) or in_specs(rel, start):
        return None
    quote = ruling.flat(m.group(5))
    at = [i for i, line in enumerate(
        (ruling.as_found(workdir, rel, start) or "").split("\n"), 1)
        if holds_quote(line, quote)]
    if len(at) != 1:
        return None
    return ruling.already_at(mark[:m.start(4)] + str(at[0]) + mark[m.end(4):],
                             workdir, start)


STATE = ("adjacent", "not_broken", "assumed_led", "found", "consulted")


def keep_state(run):
    """write what the run holds of its sibling marks into the runner's own
    record of the run (`rulings.Kept.state`), so a resumed leg carries them
    on: the marks waiting on or shown by a sibling test (`run.adjacent`),
    the marks not shown broken (`run.not_broken`), the ASSUMED items that
    answered a step (`run.assumed_led`), the findings put to the lead
    (`run.found`), the questions a consult was asked on (`run.consulted`),
    the spec lines the lead found out of date (`run.stale`), the tests a
    step that writes tests added (`run.written_red`, `undone.written`), the
    test files the test-edits check passed that no later leg can compare
    and what a ruling let change in each (`Snapshot.passed`, `passed_on`,
    `Run.keep_passed`), the cases a reviewer sent for with each go of their
    writer (`run.cases`,
    `wouldpass.case`), the product code as it was when a step left a part
    undone (`run.left_at`, `undone.followed`), the files the operator
    changed since while the run waited (`run.waited`, `undone.waited`),
    the answers each step was given (`run.told`, `Run.tell`) and what the
    lines each constraint cites read as when it was kept (`run.seen_at`).
    nothing is written for a run that holds none."""
    from . import undone

    kept = getattr(run, "kept", None)
    if kept is None or not hasattr(kept, "state"):
        return
    state = {}
    adjacent = getattr(run, "adjacent", None)
    if adjacent:
        state["adjacent"] = dict((m, dict(h)) for m, h in adjacent.items())
    for name in STATE[1:]:
        held = getattr(run, name, None)
        if held:
            state[name] = sorted([list(k) if isinstance(k, tuple) else k
                                  for k in held], key=json.dumps)
    stale = getattr(run, "stale", None)
    if stale:
        state["stale"] = [dict(s) for s in stale]
    written = getattr(run, "written_red", None)
    if written:
        place = getattr(run, "workdir", None) or "."
        state["written_red"] = dict((i, undone.on_disk(place, w))
                                    for i, w in written.items())
    passed = getattr(getattr(run, "start", None), "passed", None)
    if passed:
        state["tests_passed"] = dict(passed)
        state["tests_let"] = dict((f, [list(i) for i in let]) for f, let
                                  in run.start.passed_on.items())
    cases = getattr(run, "cases", None)
    if cases:
        state["cases"] = [dict(c, goes=[dict(g) for g in c["goes"]])
                          for c in cases]
    left = getattr(run, "left_at", None)
    if left:
        state["left_at"] = dict((s, dict(at)) for s, at in left.items())
    waited = getattr(run, "waited", None)
    if waited:
        state["waited"] = dict((s, list(f)) for s, f in waited.items())
    told = getattr(run, "told", None)
    if told:
        state["told"] = dict((s, list(t)) for s, t in told.items())
    seen = getattr(run, "seen_at", None)
    if seen:
        state["seen_at"] = dict(seen)
    kept.state = state
    kept.save()


def carry_state(run):
    """take what the leg this run picks up held (`keep_state`) back onto
    `run`. a record whose state is there but cannot be read leaves
    `run.state_unread` saying so, and the run parks at its end rather than
    pass a mark it may have lost (`sibling_unfixed`); a `left_at` or a
    `waited` that cannot be read is only not known: the line on a part then
    does not say what changed after it. a `told` that cannot be read hands a
    step its newest answer alone. a `tests_passed` that cannot be read
    passes no file, and a `tests_let` that cannot leaves what let a passed
    one change said as not kept."""
    from . import stands, undone

    kept = getattr(run, "kept", None)
    state = getattr(kept, "state", None) if kept is not None else None
    if not state:
        return
    try:
        if not isinstance(state, dict):
            raise ValueError("not a table")
        adjacent = state.get("adjacent") or {}
        if not isinstance(adjacent, dict) or not all(
                isinstance(h, dict) and isinstance(h.get("spec"), str)
                and isinstance(h.get("at"), str) for h in adjacent.values()):
            raise ValueError("its marks are not in the form written")
        held = dict((name, state.get(name) or []) for name in STATE[1:])
        if not all(isinstance(v, list) for v in held.values()) or not all(
                isinstance(k, str) for k in held["not_broken"]
                + held["consulted"]) or not all(
                isinstance(k, list) and not any(
                    isinstance(x, (list, dict)) for x in k)
                for k in held["assumed_led"] + held["found"]):
            raise ValueError("its lists are not in the form written")
        stale = state.get("stale") or []
        if not isinstance(stale, list) or not all(
                isinstance(s, dict) and all(isinstance(s.get(k), str) for k in
                                            ("at", "line", "proposed"))
                for s in stale):
            raise ValueError("its stale lines are not in the form written")
        written = state.get("written_red") or {}
        if not isinstance(written, dict) or not all(
                undone.in_form(w) for w in written.values()):
            raise ValueError("its written tests are not in the form written")
        cases = state.get("cases") or []
        if not isinstance(cases, list) or not all(
                isinstance(c, dict) and isinstance(c.get("writer"), str)
                and isinstance(c.get("step"), str)
                and isinstance(c.get("goes"), list) and all(
                    isinstance(g, dict) and isinstance(g.get("ids"), list)
                    for g in c["goes"]) for c in cases):
            raise ValueError("its routed cases are not in the form written")
    except ValueError as e:
        run.state_unread = ("the marks the run picked up held could not be"
                            " read (" + str(e) + ")")
        print(run.state_unread)
        return
    run.adjacent = dict((m, dict(h)) for m, h in adjacent.items())
    run.not_broken = set(held["not_broken"])
    run.assumed_led = set(tuple(k) for k in held["assumed_led"])
    run.found = set(tuple(k) for k in held["found"])
    run.consulted = set(held["consulted"])
    if stale:
        run.stale = [dict(s) for s in stale]
    if written:
        place = getattr(run, "workdir", None) or "."
        run.written_red = dict((i, undone.from_disk(place, w))
                               for i, w in written.items())
        if getattr(run, "order", None) is not None:
            run.order.wrote = run.written_red
    if cases:
        run.cases = [dict(c, goes=[dict(g) for g in c["goes"]])
                     for c in cases]
    passed = state.get("tests_passed")
    if hasattr(getattr(run, "start", None), "passed") and isinstance(
            passed, dict) and all(isinstance(s, str) for s in passed.values()):
        run.start.passed = dict(passed)
        let = state.get("tests_let")
        run.start.passed_on = dict(
            (f, [tuple(i) for i in items]) for f, items in (
                let if isinstance(let, dict) else {}).items()
            if isinstance(items, list) and all(
                isinstance(i, list) and len(i) == 3
                and all(isinstance(s, str) for s in i) for i in items))
    left = state.get("left_at")
    if isinstance(left, dict) and all(
            isinstance(at, dict) and isinstance(at.get("code"), str)
            and isinstance(at.get("by"), str) for at in left.values()):
        run.left_at = dict((s, dict(at)) for s, at in left.items())
    waited = state.get("waited")
    if isinstance(waited, dict) and all(
            isinstance(f, list) and all(isinstance(n, str) for n in f)
            for f in waited.values()):
        run.waited = dict((s, list(f)) for s, f in waited.items())
    told = state.get("told")
    if isinstance(told, dict) and all(
            isinstance(t, list) and all(isinstance(a, str) for a in t)
            for t in told.values()):
        run.told = dict((s, list(t)) for s, t in told.items())
    seen = state.get("seen_at")
    if isinstance(seen, dict) and hasattr(run, "seen_at"):
        run.seen_at.update((line, at) for line, at in seen.items()
                           if stands.in_form(at))


def sibling_named(output):
    """-> the test id on each `SIBLING TEST:` line of the answer, in order,
    each once; [] when there is none."""
    from . import verbs

    out = []
    for _, line in verbs.visible(output):
        head = verbs.key_of(line)
        if head is not None and head[0] == SIBLING and head[1]:
            test = head[1].strip("`'\" ")
            if test and test not in out:
                out.append(test)
    return out


def not_shown(run, marks, why):
    """take each of `marks` off `run.adjacent` as a mark not shown broken
    there, so it is a plain `spec: breaks` from now on. -> the question the
    run parks on, `why` under its NEEDS line and the marks under CITES."""
    not_broken = getattr(run, "not_broken", None)
    if not_broken is None:
        not_broken = run.not_broken = set()
    for m in marks:
        not_broken.add(m)
        (getattr(run, "adjacent", None) or {}).pop(m, None)
    keep_state(run)
    return "\n".join(
        ["NEEDS: the plan marks a spec line already broken by the code, and "
         + why + ": the mark is a line the request breaks", "CITES:"]
        + ["- " + m for m in marks])


def sibling_proved(run, step, out):
    """-> None when nothing waits on a sibling test, else (the gate result
    `sibling-red`, "") or (None, the question the run parks on). it is read
    once a test writer's red-test gate passed and a mark waits on its proof.
    every test on the step's `SIBLING TEST:` lines is run once on the start
    commit (`red_reached`), and each mark is proved by the first of them
    that is red there for its outcome and reaches the mark's code line. a
    mark no named test proves is a plain `spec: breaks` that goes to the
    person, alone with why each test does not prove it; the marks proved
    beside it keep their test. no such line parks every mark. a mark held
    after a finding (`finding_pass`) is taken off the same way and observed
    only (`unshown`), never parks; None when nothing is left to say."""
    from agentweft.guardrails.gates.base import Result

    waiting = [(m, h) for m, h in (getattr(run, "adjacent", None)
                                   or {}).items() if not h["test"]]
    if not waiting or not any(
            getattr(g, "gate", None) == "red-test" and g.ok
            for g in out.meta.get("gates") or ()):
        return None
    named = sibling_named(out.output)
    if not named:
        asked = unshown(run, waiting, step + " names no " + SIBLING
                        + " line, so it is not shown broken there")
        return (None, asked) if asked else None
    ats = []
    for _, h in waiting:
        if h["at"] not in ats:
            ats.append(h["at"])
    reach = []
    for _, h in waiting:
        if h.get("route") == FINDING:
            reach += [s for s in h.get("starts") or ()
                      if isinstance(s, str) and s not in ats + reach]
    tried, proof = [], {}
    for test in named:
        if all(a in proof for a in ats):
            break
        how, why, left = red_reached(run, test, ats + reach)
        tried.append((test, how, why, left))
        for a in ats:
            if how and a not in left and a not in proof:
                proof[a] = (test, how)
    for _, h in waiting:
        if h["at"] in proof:
            h["test"], h["how"] = proof[h["at"]]
            starts = [s for s in h.get("starts") or () if isinstance(s, str)]
            if h.get("route") == FINDING and starts:
                left = next(t[3] for t in tried if t[0] == h["test"])
                h["reached"] = [s for s in starts if s not in left]
                h["missed"] = [s for s in starts if s in left]
    keep_state(run)
    unproved = [(m, h) for m, h in waiting if h["at"] not in proof]
    if unproved:
        missed = [h["at"] for _, h in unproved]
        whys = [why if not how else unreached(
            test, [a for a in missed if a in left], left)
            for test, how, why, left in tried]
        asked = unshown(run, unproved, "; ".join(whys) + ", so it is not"
                        " shown broken there")
        if asked:
            return None, asked
    proved = [h for _, h in waiting if h["at"] in proof]
    if not proved:
        return None
    return Result(SIBLING_RED, True, "; ".join(
        h["test"] + " red on the start commit (" + h["how"] + "): "
        + h["spec"] + " already broken at " + h["at"]
        for h in proved)), ""


def unshown(run, waiting, why):
    """take the marks of `waiting`, [(mark, its record)], off as not shown
    broken (`not_shown`), `why` the reason. -> the question the run parks
    on for those the plan held, "" when every one was held after a finding
    (`finding_pass`): the run had built and its gates passed, so those are
    observed only (`seen_only`)."""
    after = [m for m, h in waiting if h.get("route") == FINDING]
    planned = [m for m, h in waiting if h.get("route") != FINDING]
    if after:
        not_shown(run, after, why)
        held = dict(waiting)
        for m in after:
            ids = [i for i in held[m].get("ids") or () if isinstance(i, str)]
            seen_only(run, NOT_SHOWN.format(mark=m, why=why) + (
                " " + IDS_SAID.format(", ".join(ids)) if ids else ""))
    return not_shown(run, planned, why) if planned else ""


SIBLING_RED = "sibling-red"
ALREADY = "already-broken"
RUNNER = trace.RUNNER


def sibling_red(run, test, ats):
    """-> (how `test` failed, "") when it is a test this run added and it
    fails in a checkout of the start commit holding the run's test changes,
    on an assertion or on an exception raised in a product file the run
    started with, and that run executed each code line of `ats` (`<file>:
    <line>` of the place): it fails there on its outcome, on the code the
    marks name, not on reaching code that is not there yet. else (None, why
    not): a missing name, an error raised in the test file, a collection
    error, a pass, no start commit, a marked line it never reached or that
    no probe could see (a file that is not python, a python that skipped
    the probe)."""
    how, why, left = red_reached(run, test, ats)
    if not how:
        return None, why
    if left:
        return None, unreached(test, ats, left)
    return how, ""


def unreached(test, ats, left):
    """-> why `test` is not shown to reach those code lines of `ats` that
    are keys of `left` (`red_reached`): a line no probe could see first,
    then a run no probe loaded in, then the lines it never ran."""
    said = [(a, left[a]) for a in ats if a in left]
    blind = [(a, w[1]) for a, w in said if w[0] == "blind"]
    if blind:
        return (test + " cannot be shown to reach " + blind[0][0]
                + " on the start commit: " + blind[0][1])
    unseen = [a for a, w in said if w[0] == "unseen"]
    if unseen:
        return (test + " ran where no line probe loaded, so nothing shows it"
                " reaches " + ", ".join(unseen))
    return (test + " never reaches " + ", ".join(a for a, _ in said)
            + " on the start commit, so it is not a test of the code the mark"
            " names")


def red_reached(run, test, ats):
    """-> (how `test` failed on the start commit as `sibling_red` reads it,
    "", {code line of `ats` it is not shown to reach: (`blind` and why |
    `unseen` | `missed`, "")}) or (None, why it is not red there that way,
    {}): one run of the test, read for each line apart."""
    from agentweft.guardrails import reached, redorder, testread, worktree
    from agentweft.guardrails.gates import redfirst_gate as rf
    from agentweft.guardrails.snapshot import is_test, is_tooling

    start = getattr(run, "start", None)
    if start is None or not getattr(start, "start", None):
        return None, "the run has no start commit to run " + test + " on", {}
    if test.split("[")[0] not in (start.new_test_ids() or ()):
        return None, test + " is not a test this run added", {}
    if not ats:
        return None, "no code line is named for " + test + " to reach", {}
    fm = getattr(run, "fm", None)
    cmd = redorder.test_command(fm) if fm is not None else None
    if ".py::" not in test or not cmd:
        return None, test + " could not be run alone", {}
    try:
        with worktree.temporary(start.root, start.start) as tree:
            start.lay_out(tree, start.test_changes())
            where = start.place_in(tree)
            targets, blind = watched(where, ats)
            with reached.probe([t for _, t in targets]) as (first, seen):
                r, why = rf.RedFirstGate(command=cmd).ran(cmd, test, where,
                                                          first=first)
                hits = seen()
            output = r.stdout + "\n" + r.stderr if r is not None else ""
            at = rf.raised_at(output, where) if r is not None else None
    except ValueError:
        return None, test + " could not be run on the start commit", {}
    if r is None:
        return None, (test + " could not be run on the start commit: "
                      + why), {}
    if r.returncode == 0:
        return None, test + " passes on the code as the run found it", {}
    if not testread.failed_in_call(r.returncode, r.stdout, test, r.stderr):
        return None, (test + " does not run to an outcome on the start"
                      " commit (exit " + str(r.returncode) + ")"), {}
    kind = rf.kind_of(output)
    product = at is not None and at[0] in start.product \
        and not is_test(at[0]) and not is_tooling(at[0])
    if kind in rf.MISSES and not product:
        return None, (test + " is red on the start commit on a missing name"
                      " (" + kind + "), so it is a test of the new path"), {}
    if kind != "assertion" and (not kind or not product):
        return None, (test + " is red on the start commit by "
                      + (kind or "an error pytest does not name")
                      + (" raised in " + at[0] if at else "")
                      + ", not in the code as the run found it"), {}
    left = dict((a, ("blind", w)) for a, w in blind)
    for i, (a, _) in enumerate(targets):
        if hits is None:
            left[a] = ("unseen", "")
        elif i not in hits:
            left[a] = ("missed", "")
    if kind == "assertion":
        return "assertion", "", left
    return (kind + " raised at " + start.from_place(at[0]) + ":"
            + str(at[1])), "", left


def watched(where, ats):
    """-> ([(the `<file>:<line>`, (its path under `where`, the lines of the
    statement holding it))] a probe can watch, [(the `<file>:<line>`, why
    not)] for the rest): a file that is not python, not there or not
    parsing."""
    from agentweft.guardrails import reached

    targets, blind = [], []
    for a in ats:
        rel, _, n = a.rpartition(":")
        path = Path(where) / rel
        if not rel.endswith(".py") or not n.isdigit():
            blind.append((a, "not python"))
            continue
        try:
            text = path.read_text(encoding="utf-8")
            lines = reached.lines_of(text, int(n))
        except (OSError, SyntaxError, ValueError):
            blind.append((a, "the file does not read or parse there"))
            continue
        targets.append((a, (str(path), lines)))
    return targets, blind


FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)
DEFS = FUNCS + (ast.ClassDef,)


def function_named(text, names):
    """-> (first line with decorators, last line, indent) of the function
    `names` names in python `text`, None when it has none by that name.
    raises SyntaxError or ValueError when `text` does not parse."""
    def walk(node, left):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, DEFS):
                if child.name != left[0]:
                    continue
                if len(left) == 1:
                    if not isinstance(child, FUNCS):
                        continue
                    return (min([child.lineno] + [
                        d.lineno for d in child.decorator_list]),
                        child.end_lineno, child.col_offset)
                found = walk(child, left[1:])
            else:
                found = walk(child, left)
            if found:
                return found
        return None

    return walk(ast.parse(text), names)


def assert_lines(workdir, test):
    """-> the source of each `assert` statement of the test function `test`
    names, one flat line each, [] when it cannot be read."""
    rel, _, name = test.partition("::")
    try:
        text = (Path(workdir) / rel).read_text(encoding="utf-8")
        tree = ast.parse(text)
    except (OSError, SyntaxError, ValueError):
        return []
    found = function_named(text, tuple(name.split("[")[0].split("::")))
    if found is None:
        return []
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert) \
                and found[0] <= node.lineno <= found[1]:
            out.append(ruling.flat(ast.get_source_segment(text, node) or ""))
    return [a for a in out if a]


KEPT = Path("kept")
RECORD = "kept.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def keep(folder, rel, data, wrote):
    """copy `data`, the place's `rel` before a sibling check writes `wrote`
    over it, under the run folder `folder`, outside the tmp folder the steps
    may write, with the runner's record of the file and of both hashes."""
    copy = Path(folder) / KEPT / rel
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_bytes(data)
    (Path(folder) / RECORD).write_text(json.dumps(
        {"rel": rel, "kept": digest(data), "wrote": digest(wrote)}),
        encoding="utf-8")


def unkept(folder, rel):
    for path in (Path(folder) / RECORD, Path(folder) / KEPT / rel):
        try:
            path.unlink()
        except OSError:
            pass


def restore_kept(folder, workdir):
    """put back the product file a sibling check rewrote and was stopped in
    before it put it back itself, from the copy it kept under `folder`: only
    the file the runner's record names, inside the place, from a copy that
    is the one kept, over bytes that are the ones the check wrote. anything
    else is left as it is and said. -> the paths from the place it put
    back."""
    try:
        said = json.loads((Path(folder) / RECORD).read_text(encoding="utf-8"))
        rel = said["rel"]
        root = Path(workdir).resolve()
        target = (root / rel).resolve()
        target.relative_to(root)
    except (OSError, ValueError, KeyError, TypeError):
        return []
    copy = Path(folder) / KEPT / rel
    try:
        data = copy.read_bytes()
    except OSError:
        why = unread_why(copy, "read_bytes")
        return left(rel, copy, "the copy the check kept " + (
            "is not there" if why == GONE else why))
    try:
        now = target.read_bytes()
    except OSError:
        why = unread_why(target, "read_bytes")
        return left(rel, copy, rel + (" is not in the place" if why == GONE
                                      else " " + why))
    if digest(data) != said.get("kept"):
        return left(rel, copy, "the copy is not the one the check kept")
    if digest(now) == digest(data):
        unkept(folder, rel)
        return []
    if digest(now) != said.get("wrote"):
        return left(rel, copy, "it changed after the check rewrote it")
    target.write_bytes(data)
    unkept(folder, rel)
    return [rel]


def left(rel, copy, why):
    print(rel + " is left as it is: " + why + "; the bytes it had before a"
          " sibling check rewrote it are kept at " + str(copy))
    return []


def green_now(run, test, timeout=120):
    """-> "" when `test` runs on the code as the run leaves it and passes,
    by every value of a parametrized one, else why not: it could not run,
    no result of it is there, or one did not pass."""
    return greens_now(run, [test], timeout)[test]


def greens_now(run, tests, timeout=120):
    """-> {test: `green_now`'s answer} for every one of `tests`, from ONE
    run of the flow's test command over every id that can run alone, kept
    on the run for the tree it read (`snapshot.fingerprint` of the place):
    the same ids asked again on the same tree run nothing."""
    from agentweft.guardrails import redorder, snapshot, starttests

    from . import state

    fm = getattr(run, "fm", None)
    cmd = redorder.test_command(fm) if fm is not None else None
    out = {}
    alone = []
    for test in tests:
        if ".py::" not in test or not cmd:
            out[test] = test + " could not be run alone"
        elif test not in alone:
            alone.append(test)
    if not alone:
        return out
    try:
        tree = snapshot.fingerprint(run.workdir, own=state.RUNS)
    except (OSError, ValueError):
        tree = None
    kept = getattr(run, "greens", None)
    if tree is None or not isinstance(kept, dict) or kept.get("tree") != tree:
        kept = {"tree": tree, "said": {}}
        try:
            run.greens = kept
        except AttributeError:
            pass
    todo = [t for t in alone if t not in kept["said"]]
    if todo:
        found, why = starttests.run_tests(starttests.base_of(cmd), todo,
                                          run.workdir, timeout)
        for test in todo:
            kept["said"][test] = _green_of(found, why, test)
    out.update((t, kept["said"][t]) for t in alone)
    return out


def _green_of(found, why, test):
    if found is None:
        return (test + " could not be run on the code as the run leaves it: "
                + why)
    states = [s[0] for k, s in found.items()
              if k == test or k.startswith(test + "[")]
    if not states:
        return test + " is not there in the code as the run leaves it"
    if any(s != "PASSED" for s in states):
        return test + " does not pass on the code as the run leaves it"
    return ""


def judged(start, test):
    """-> one sha256 of what decides how `test`, an id from the place, runs:
    every file of the test tree as bytes (its own file and every other test
    module included), and each conftest.py and pytest.ini over it; None when
    its file is not there. any test-tree change after the record, a case
    added beside the test too, moves it: python reaches code in the tree that
    no reading of the file's syntax follows (an import of another test
    module, a plugin a conftest names)."""
    from agentweft.guardrails import redorder
    from agentweft.guardrails.snapshot import _read, _sha

    rel = test.partition("::")[0]
    own = _read(Path(start.place) / rel)
    if own is None:
        return None
    parts = [rel + "\0" + _sha(own)]
    for conf in redorder.over([rel]):
        for each in (conf, conf[:-len("conftest.py")] + "pytest.ini"):
            data = _read(Path(start.place) / each)
            parts.append(each + "\0" + ("" if data is None else _sha(data)))
    hashes = getattr(start, "hashes", None)
    for path, sha in sorted(hashes()[0].items() if callable(hashes) else ()):
        parts.append(path + "\0" + sha)
    return _sha("\n".join(parts).encode("utf-8"))


def product_seen(start):
    """-> one sha256 of the product files as they are now."""
    from agentweft.guardrails.snapshot import _sha

    return _sha(json.dumps(sorted(start.product_now().items()))
                .encode("utf-8"))


def red_first_held(run, results, step):
    """keep on each mark a sibling test proved (`run.adjacent`) what the
    passing red-first gate among `results`, the gates of `step`, held of
    that test (its id, or the id of its function for one value of a
    parametrized test): red without the fix and green with it, with what
    decided the test (`judged`) and the product (`product_seen`) as that
    gate ran them. a gate that holds the test otherwise, or not at all,
    takes the record off: the newest one decides. -> whether a mark
    changed."""
    gate = next((r for r in results or () if getattr(r, "gate", None)
                 == "red-first" and r.ok and not getattr(r, "skipped", False)),
                None)
    start = getattr(run, "start", None)
    if gate is None or start is None or not getattr(start, "hashed", False):
        return False
    moved = False
    for h in (getattr(run, "adjacent", None) or {}).values():
        if not h.get("test"):
            continue
        ran = next((t for t in getattr(gate, "tests", None) or ()
                    if t.get("test") in (h["test"], h["test"].split("[")[0])),
                   None)
        seen = judged(start, ran["test"]) if ran else None
        if ran and ran.get("before") == "red" and ran.get("after") == \
                "green" and seen:
            h["record"] = {"step": step, "test": ran["test"], "judged": seen,
                           "product": product_seen(start)}
        elif "record" in h:
            h.pop("record")
        else:
            continue
        moved = True
    return moved


def record_fixed(run, h):
    """-> the `already-broken` line for the mark held in `h` read off the
    newest red-first record of its test (`red_first_held`), "" when there is
    none, it names no test id or step, or the test (`judged`) or the
    product is not as that gate ran them. no test runs."""
    held = h.get("record")
    start = getattr(run, "start", None)
    if not isinstance(held, dict) or not held.get("judged") or start is None \
            or not all(isinstance(held.get(k), str) for k in ("test", "step")):
        return ""
    if judged(start, held["test"]) != held["judged"] \
            or product_seen(start) != held.get("product"):
        return ""
    return (held["test"] + " red on the start commit (" + h["how"] + "),"
            " green on the code as the run leaves it: " + h["spec"]
            + " already broken at " + h["at"] + noted(h)
            + "".join("\n    " + a for a in assert_lines(run.workdir,
                                                         held["test"]))
            + "\n  read off the red-first gate of " + held["step"] + ": red"
            " without the change and green with it, the test and the product"
            " as that gate ran them")


def sibling_fixed(run, h):
    """-> (the `already-broken` line for the mark held in `h`, "") when the
    run's change shows it fixed, else (None, why not). the test, as the run
    leaves it, must be red on the start commit for its outcome on the code
    the mark names (`sibling_red`, run again here, so a test changed after
    the test writer's proof is proved as it ends), and pass on the code as
    the run leaves it. where the change lives is the lead's decision and is
    not checked."""
    test = h["test"]
    how, why = sibling_red(run, test, [h["at"]])
    if not how:
        return None, why
    why = green_now(run, test)
    if why:
        return None, why
    return (test + " red on the start commit (" + how + "), green on the"
            " code as the run leaves it: " + h["spec"] + " already broken at "
            + h["at"] + noted(h) + "".join("\n    " + a for a in assert_lines(
                run.workdir, test)) + "\n  run again at the end: the test as"
            " the run leaves it, on the start commit and on the code"), ""


def noted(h):
    """-> the line under a held mark's `already-broken` line for a mark held
    after a finding: the finding's lines it was the lead's fix for
    (`answered`), or none, so the head reads the first line whole and never
    takes such a mark as a fix of the finding."""
    if h.get("route") != FINDING:
        return ""
    led = [c for c in h.get("led") or () if isinstance(c, str)]
    ids = [i for i in h.get("ids") or () if isinstance(i, str)]
    out = ("\n  " + LED + (", ".join(led) or NO_CODE_LINE)
           + (" " + IDS_SAID.format(", ".join(ids)) if ids else ""))
    if isinstance(h.get("reached"), list) and isinstance(h.get("missed"), list):
        out += "\n  " + REACHES.format(
            reached=", ".join(h["reached"]) or NO_CODE_LINE,
            missed=", ".join(h["missed"]) or NO_CODE_LINE)
    return out


IDS_SAID = "(finding {})"
REACHES = ("its test on the start commit reaches: {reached}; does not reach:"
           " {missed}")


UNSHOWN = "the runner could not show {mark} fixed: {why}"


def sibling_unfixed(run):
    """-> (the `already-broken` result of every mark a sibling test proved
    red, or None, the question the run parks on or ""). a mark is shown
    fixed by the newest red-first record of its test (`record_fixed`); one
    with no such record is checked again by running its test
    (`sibling_fixed`), and one that check cannot show fixed is observed
    only: kept on `run.sibling_seen` as what would have stopped the run, on
    the result's `would`, and nothing parks on it. a mark no test of the run
    showed broken parks as a plain `spec: breaks` for the operator, and so
    does a run whose carried marks could not be read (`carry_state`); one
    held after a finding is taken off and observed only (`unshown`).
    `run.sibling_seen` starts from what the finding route observed
    (`seen_only`) and the questions not held for a start test file that
    holds no test (`no_test_seen`)."""
    from agentweft.guardrails.gates.base import Result

    run.sibling_seen = list(getattr(run, "finding_seen", None) or ()) \
        + list(getattr(run, "held_seen", None) or ())
    unread = getattr(run, "state_unread", "")
    if unread:
        return None, ("NEEDS: " + unread + ", so the run cannot show a"
                      " spec line it held as already broken fixed")
    fixed, untested, seen = [], [], []
    for m, h in list((getattr(run, "adjacent", None) or {}).items()):
        if not h.get("test"):
            untested.append((m, h))
            continue
        said = record_fixed(run, h)
        if not said:
            said, why = sibling_fixed(run, h)
            if not said:
                seen.append(UNSHOWN.format(
                    mark=h["spec"] + " already broken at " + h["at"],
                    why=why))
        if said:
            fixed.append(said)
    run.sibling_seen += seen
    if untested:
        asked = unshown(run, untested,
                        "no test of the run showed it broken there")
        if asked:
            return None, asked
    if not fixed and not seen:
        return None, ""
    r = Result(ALREADY, True, "\n".join(fixed + [WOULD + s for s in seen]))
    r.would = list(seen)
    return r, ""


WOULD = "would stop the run, observed only: "


def answer_settles(run, said):
    """-> the `decisions.md:<line>` that `said`, the words of a `SETTLED BY:`
    line, cites when it quotes lines of the answer itself
    (`ruling.answer_part`) of one decisions.md entry that --answer wrote in
    this run or a leg it carries on from (`given_answers`): the person's
    answer is the context that settles a question asked again in other
    words. the lines whole, or QUOTE_WORDS words of them or more. "" for
    anything else: the entry's heading, the question it echoes and its
    closing line too. the entry may be named by its line numbers or by its
    stamp (`by_stamp`). it checks the lines are the answer, never that the
    answer answers the question."""
    return answer_settled(run, said)[0]


def answer_settled(run, said):
    """-> (the cite `answer_settles` reads, the quote it read there), or
    ("", "")."""
    from pathlib import Path

    from agentweft.orchestrate import decisions

    try:
        text = (Path(run.workdir) / decisions.FILE).read_text(
            encoding="utf-8")
    except OSError:
        return "", ""
    lines = text.split("\n")
    heads = [i for i, line in enumerate(lines, 1)
             if decisions.heading(line)]
    for first, last, quote in decisions_cites(said, lines, heads):
        if not quote or not 1 <= first <= last <= len(lines):
            continue
        begins = [h for h in heads if h <= first]
        if not begins:
            continue
        ends = [h - 1 for h in heads if h > begins[-1]] + [len(lines)]
        part = ruling.answer_part(lines[begins[-1] - 1:ends[0]])
        if part is None or not begins[-1] + part[0] - 1 <= first \
                or last > begins[-1] + part[1] - 1:
            continue
        found = ruling.flat(" ".join(lines[first - 1:last]))
        if quote not in found or (quote != found and ruling.quote_words(
                quote) < ruling.QUOTE_WORDS):
            continue
        entry = decisions.parse("\n".join(lines[begins[-1] - 1:ends[0]]))
        if len(entry) != 1 or rulings.digest(entry[0]) \
                not in given_answers(run):
            continue
        return decisions.FILE + ":" + str(first) + (
            "-" + str(last) if last != first else ""), quote
    return "", ""


STAMPED = re.compile(r"""^[`'"]?decisions\.md[`'"]?(?::\s*|\s+)"""
                     r"""(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})[`'"]?\s+(?=")""")


def decisions_cites(said, lines, heads):
    """-> (first line, last line, quote) for each way `said`, the words of
    a `SETTLED BY:` line, can name lines of decisions.md, `lines` the file
    and `heads` the line numbers of its entries' headings: by line numbers,
    or by an entry's stamp (`by_stamp`)."""
    from agentweft.orchestrate import decisions

    out = [(first, last, quote) for rel, first, last, quote, _
           in ruling.readings(said) if ruling.path_of(rel) == decisions.FILE]
    return out + by_stamp(said, lines, heads)


def by_stamp(said, lines, heads):
    """-> (first line, last line, quote) for a `decisions.md:<date> <time>
    "<quote>"` cite (the colon may be left out): the lines of the one entry
    under that stamp the quote is on, its answer's lines first. [] for a
    stamp no entry has, a stamp two entries share with the quote on both,
    and a quote on no line of the entry."""
    from agentweft.orchestrate import decisions

    said = (said or "").strip()
    m = STAMPED.match(said)
    if not m:
        return []
    stamp = m.group(1) + " " + m.group(2)
    body = said[m.end() + 1:].split("\n")[0]
    quotes = [ruling.flat(body[:i]) for i, ch in enumerate(body) if ch == '"']
    found = []
    for begin, end in zip(heads, [h - 1 for h in heads[1:]] + [len(lines)]):
        if decisions.ENTRY.match(lines[begin - 1]).group(1) != stamp:
            continue
        part = ruling.answer_part(lines[begin - 1:end])
        spans = ([(begin + part[0] - 1, begin + part[1] - 1)] if part
                 else []) + [(begin, end)]
        for quote in quotes:
            at = next((s for s in (span_of(lines, a, b, quote)
                                   for a, b in spans) if s), None)
            if at:
                found.append(at + (quote,))
                break
    return found if len(found) == 1 else []


def span_of(lines, first, last, quote):
    """-> the fewest lines from `first` to `last`, (a, b), that hold `quote`
    whole, or None."""
    for size in range(1, last - first + 2):
        for a in range(first, last - size + 2):
            if quote in ruling.flat(" ".join(lines[a - 1:a - 1 + size])):
                return a, a + size - 1
    return None


def handed_back(run):
    """-> (`decisions.md:<line>`, its words) of the first line of the first
    answer --answer wrote in this run, or a leg it carries on from, that
    hands the call back (`ruling.handed_back`); None when there is none."""
    from pathlib import Path

    from agentweft.orchestrate import decisions

    given = given_answers(run)
    if not given:
        return None
    try:
        text = (Path(run.workdir) / decisions.FILE).read_text(
            encoding="utf-8")
    except OSError:
        return None
    lines = text.split("\n")
    heads = [i for i, line in enumerate(lines, 1)
             if decisions.heading(line)]
    for begin, end in zip(heads, [h - 1 for h in heads[1:]] + [len(lines)]):
        entry = decisions.parse("\n".join(lines[begin - 1:end]))
        if len(entry) != 1 or rulings.digest(entry[0]) not in given \
                or not ruling.handed_back(ruling.answered(entry[0])):
            continue
        part = ruling.answer_part(lines[begin - 1:end])
        if part is None:
            continue
        n = begin + part[0] - 1
        return decisions.FILE + ":" + str(n), ruling.flat(lines[n - 1])
    return None


def settled_reason(run, settled):
    """-> (the line a QUESTION's `SETTLED BY:` words `settled` cite, the
    words it is settled by), or ("", ""): a line of the place as the run
    found it (`ruling.settled_by`), the person's answer in this run
    (`answer_settles`), the request the run was handed
    (`ruling.request_settles`), or else the person's answer that handed the
    call back in this run (`handed_back`). it is the reason recorded beside
    the lead's decision and decides nothing: a reason that cannot be read
    leaves the decision standing, said so on its record."""
    start = getattr(run, "start", None)
    line, quote = ruling.settled_by(settled, run.workdir, start)
    if line:
        return line, quote
    line, quote = answer_settled(run, settled)
    if line:
        return line, quote
    line = ruling.request_settles(settled, getattr(run, "task_text", None))
    if line:
        return line, ruling.settling_quote(settled)
    return handed_back(run) or ("", "")


def lead_questions(run, step, out, answered=()):
    """-> [(the question as a NEEDS line, the RECOMMEND or "", the place
    lines it cites, its SIZE or "", its SETTLED BY words or "", its SPLIT
    line or "")] for each QUESTION the lead's own handoff asks, but one a
    question in `answered` (`answered_here`) already put to the person; []
    for any other step."""
    if step != getattr(run, "lead", None) or \
            out.block.get("state") not in (PRESENT, PARTIAL):
        return []
    asked = set(lead.key(lines[0]) for lines in answered)
    found = []
    for q in out.block.get("questions") or []:
        text = ruling.flat(q.get("question") or "")
        if not text or ruling.says_none(text) \
                or lead.key("NEEDS: " + text) in asked:
            continue
        found.append(("NEEDS: " + text, ruling.flat(q.get("recommend") or ""),
                      ruling.place_cites(text, run.workdir),
                      ruling.flat(q.get("size") or ""),
                      ruling.flat(q.get("settled") or ""),
                      ruling.flat(q.get("split") or "")))
    return found


UNASKED = "NEEDS: the plan marks a line of the spec broken and asks nothing" \
    " about it"
UNREAD = "NEEDS: the plan holds a line the runner cannot read in any form it" \
    " was taught"
UNREAD_SAID = " (not read: not in the form taught for it)"


def unread_said(line):
    """-> an unread line as the page holds it, without the runner's note."""
    return line[:-len(UNREAD_SAID)] if line.endswith(UNREAD_SAID) else line

BESIDE = "NEEDS: the plan splits a line of the request or the spec outside" \
    " its HANDOFF block"
ASK_KEY = re.compile(r"^\s*(?:[-*+]\s*)?[*_`]*\s*(QUESTION|SETTLED\s+BY|SPLIT|"
                     r"RECOMMEND|SIZE|CONSULT)\b[*_`]*\s*(?:[:=]|-\s|$)", re.I)
ASK_BARE = re.compile(r"^\s*(?:[-*+]\s*)?[*_`]*\s*(QUESTION|SETTLED BY|SPLIT|"
                      r"RECOMMEND|SIZE|CONSULT)[*_`]*\s+\S")


def unread_asking(output):
    """-> each line of the answer's HANDOFF block that opens with a key a
    QUESTION carries (QUESTION, SETTLED BY, SPLIT, RECOMMEND, SIZE,
    CONSULT), written
    with a capital, that the block's reader does not take as that key: a
    bulleted one, one with `-` or `=` or nothing for its colon. the reader
    drops such a line, so a risk it would have typed is lost; it parks
    instead. a DOUBTS item that opens with the word QUESTION and no colon
    or sign after it (`- QUESTION 2 being settled by ... is a stretch`) is
    a doubt that names a question, as the handoff teaches, not a key; any
    other key word there still parks."""
    from . import verbs
    from .handoff import ASKING, KEYS, bounds

    shown = verbs.visible(output)
    span, _ = bounds(shown)
    if span is None:
        return []
    out, section = [], None
    for _, line in shown[span[0] + 1:span[1]]:
        head = verbs.key_of(line)
        if head is not None and head[0] in KEYS and not head[2]:
            section = head[0]
        elif head is not None and head[0] in ASKING and not head[2]:
            section = None
        m = ASK_KEY.match(line) or ASK_BARE.match(line)
        if not m or not m.group(1)[0].isupper():
            continue
        if section == "DOUBTS" and m.group(1) == "QUESTION" \
                and not ASK_KEY.match(line) and line.lstrip()[:1] in "-*+":
            continue
        head = verbs.key_of(line)
        if head is not None and head[0] in ASKING and not head[2]:
            continue
        out.append(line.strip())
    return out
WHO = r"(?:the\s+)?(?:person|operator|user|owner|maintainer|you|they)"
PERSON_HOLDS = re.compile(
    r"^\W*" + WHO + r"\s+(?:(?:must|should|will|can|could|needs?\s+to|has\s+to"
    r"|have\s+to|to)\s+)?(?:names?|decides?|chooses?|picks?|gives?|says?|"
    r"sets?|confirms?|answers?|rules?|tells?)\b", re.I)
HANDED_ON = re.compile(r"\bask\s+" + WHO + r"\b|\b" + WHO + r"'s\s+(?:call|"
                       r"choice|decision)\b|\bup\s+to\s+" + WHO + r"\b", re.I)
NO_CHOICE = re.compile(r"^(?:none|n/a|na|tbd|tbc|unknown|unsure|unclear|"
                       r"undecided|no\s+recommendation|not\s+sure|nothing\s+to"
                       r"\s+recommend|-+|\?+)(?:$|[^a-z0-9/-])")


def no_recommendation(rec):
    """whether a RECOMMEND holds no choice the program can record as the
    lead's decision. its words, markdown, brackets and quotes taken off,
    record no choice when they are empty, are `nothing`, open with a
    placeholder for one (`none`, `tbd`, `unknown`, `-`, ...), are a
    question, or hand the answer to someone else in any sentence ("the
    person names a date", "ask the user", "the owner's call"). these only
    ever send a question on to the person, never decide one."""
    said = re.sub(r"[*_`~\"()\[\]<>{}]|(?<!\w)'|'(?!\w)", " ", rec or "")
    said = " ".join(said.split()).strip(" .,;:!").lower()
    if not said or said == "nothing" or NO_CHOICE.match(said) \
            or said.endswith("?") or HANDED_ON.search(said):
        return True
    return any(PERSON_HOLDS.match(s) for s in re.split(r"[.;:!?\n]", said))


CITED = re.compile(r":\d+(?:-\d+)?$")


def start_tests(run, texts, dropped=None):
    """-> the test files the run started with that `texts` name as a test,
    each as a path from the place, and the ids of the tests they name: a
    question is a start-test question only where it names a test, by its id
    (`<file>::<name>`, a test or a test class of that file as the run found
    it, `named_id`), by a cite
    with a line inside a test (`test_at`), or by a test module named whole.
    a cite whose lines hold no test (a fixture, a helper, a constant) and a
    file of the test tree that holds none (`conftest.py`, a helper module,
    `__init__.py`) name no test, nor does an id of a test the file did not
    hold: each such mention goes on `dropped`. a cite
    past the end of a start test file, a file that cannot be read back or
    does not parse, and any other file of the test tree (a data file) are
    held by their file. the start snapshot types a file as a test
    (`snapshot.is_test`), never a word, and a name matches a start test
    however it is spelt: a bare file name, `./`, either separator, an
    absolute path, any case. with no hashed snapshot to read, a name the
    snapshot's path rule takes for a test, in any case, is held unless it
    is a python file not named as a test module."""
    from agentweft.guardrails.snapshot import is_runners

    start = getattr(run, "start", None)
    known = start_paths(start) if getattr(start, "hashed", False) else None
    files, ids = [], []
    for text in texts:
        names = [(m.group(1), (int(m.group(2)), int(m.group(3) or m.group(2))),
                  m.group(0)) for m in ruling.MARKED.finditer(text or "")]
        names += [(n, None, n) for n in ruling.NAME.findall(text or "")
                  if not CITED.search(ruling.path_of(n))]
        for name, lines, said in names:
            rel = CITED.sub("", ruling.path_of(name.split("::")[0]))
            if not rel or is_runners(rel):
                continue
            for path in test_named(rel, known):
                held, at = test_read(run, path, name, lines, known is None)
                if held:
                    if path not in files:
                        files.append(path)
                    ids.extend(a for a in at if a not in ids)
                elif dropped is not None:
                    mention = path + said[len(name):] if lines else (
                        path + "::" + named_id(name)
                        if "::" in name else path)
                    if mention not in dropped:
                        dropped.append(mention)
    return files, ids


def test_read(run, path, name, lines, by_name):
    """-> (whether the start test file `path`, named as `name` with the
    `lines` (first, last) it cites or None, is named as a test, [the ids it
    names]). see `start_tests`."""
    from agentweft.guardrails import snapshot

    base = path.replace("\\", "/").rsplit("/", 1)[-1]
    python = base.casefold().endswith(".py")
    module = bool(TEST_MODULE.search(base))
    if python and not module and (snapshot.is_tooling(base)
                                  or base == "__init__.py" or by_name):
        return False, []
    if not python:
        return True, []
    source = ruling.as_found(run.workdir, path, getattr(run, "start", None))
    first = test_at(source, path, lines[0]) if source and lines else None
    if by_name:
        return True, [first] if first else []
    tests = snapshot.test_ids(source, path) if source is not None else None
    if tests is None:
        return True, []
    if not tests:
        return module, []
    if "::" in name:
        asked = named_id(name)
        if not asked:
            return True, []
        asked = asked.split("::")
        return any(t.split("::")[1:][:len(asked)] == asked
                   or t.split("::")[-len(asked):] == asked
                   for t in tests), []
    if lines is None:
        return True, []
    count = len(source.split("\n")) - (1 if source.endswith("\n") else 0)
    if not 1 <= lines[0] <= lines[1] <= count:
        return True, []
    held = first or any(test_at(source, path, n)
                        for n in range(lines[0] + 1, lines[1] + 1))
    return bool(held), [first] if first else []


TEST_MODULE = re.compile(snapshot_module.pattern, re.I)
TEST_NAME = re.compile(r"[A-Za-z_]\w*(?:::[A-Za-z_]\w*)*")


def named_id(name):
    """-> what `name`, `<file>::<id>` as a question spells it, names after
    its file: a test, or the class of several (`Class`, `Class::name`),
    with what follows it (`[case]`, a `?` or `:` of the sentence) left off;
    "" when nothing there reads as one."""
    found = TEST_NAME.match(name.split("::", 1)[1]) if "::" in name else None
    return found.group(0) if found else ""


def start_paths(start):
    """-> the start snapshot's test files as paths from the place."""
    out = []
    try:
        place = Path(start.place).resolve()
        root = Path(start.root).resolve()
    except (TypeError, OSError):
        return out
    for key in start.tests:
        try:
            out.append((root / key).relative_to(place).as_posix())
        except ValueError:
            out.append(key)
    return out


def test_named(rel, known):
    """-> the start tests of `known` the name `rel` spells, by its last
    parts and in any case; with `known` None, [rel] when the path rule takes
    it for a test file in any case, else []."""
    from agentweft.guardrails.snapshot import is_test

    said = re.sub(r"^[A-Za-z]:", "", rel.replace("\\", "/"))
    parts = [p for p in said.casefold().split("/") if p not in ("", ".")]
    if not parts:
        return []
    if known is None:
        whole = "/".join(parts)
        return [rel] if is_test(said) or is_test(whole) else []
    out = []
    for path in known:
        have = [p for p in path.casefold().split("/") if p]
        n = min(len(have), len(parts))
        if n and have[-n:] == parts[-n:]:
            out.append(path)
    return out


def test_at(source, rel, n):
    """-> the id of the pytest test whose code, its decorators included
    (a `parametrize` line holds its cases), holds line `n` of `source`, or
    None."""
    import ast as parsed

    try:
        tree = parsed.parse(source)
    except (SyntaxError, ValueError):
        return None

    def walk(body, prefix):
        for node in body:
            if isinstance(node, FUNCS) and node.name.startswith("test") \
                    and min([node.lineno] + [d.lineno for d in
                                             node.decorator_list]) <= n \
                    <= (node.end_lineno or node.lineno):
                return prefix + "::" + node.name
            if isinstance(node, parsed.ClassDef):
                found = walk(node.body, prefix + "::" + node.name)
                if found:
                    return found
        return None

    return walk(tree.body, rel)


SPLIT_READS = re.compile(r"^\s*reads\s+as\s*:?\s+(.+?)[,.;]?\s+or\s+as\s*:?"
                         r"\s+(\S.*)$", re.I)


CURLY = {0x201c: '"', 0x201d: '"', 0x2018: "'", 0x2019: "'"}
CUT_OUT = re.compile(r"\[?(?:\.{3,}|" + chr(0x2026) + r")\]?")
MARKS_OUT = re.compile(r"""\*\*|[`'"\\]""")
REQUEST_OPENS = re.compile(r"^the\s+request\b\s*:?\s*", re.I)


def quotes_split(split):
    """-> [each way the quote of a SPLIT line reads]: from its first `"` to
    each later one that `reads as <one>, or as <another>` follows, since the
    words quoted may hold `"` themselves."""
    said = split.translate(CURLY)
    at = [i for i, ch in enumerate(said) if ch == '"']
    return [said[at[0] + 1:i] for i in at[1:]
            if SPLIT_READS.match(said[i + 1:])]


def split_quotes(split):
    """-> ([each way the quote a SPLIT line holds reads], whether it was
    read): [] and True for a line that quotes nothing. with none the two
    readings follow (`quotes_split`), each pair of `"` is one. not read is a
    quote with no end or no words, and one opened with another mark."""
    said, quotes = split.translate(CURLY), quotes_split(split)
    at = [i for i, ch in enumerate(said) if ch == '"']
    if not at:
        m = REQUEST_OPENS.match(said) or ruling.QUOTE_OPENS.match(said)
        return [], not (m and said[m.end() - 1].isspace()
                        and said[m.end():m.end() + 1] in ("'", "`"))
    whole = bool(quotes) or len(at) % 2 == 0
    quotes = quotes or [said[a + 1:b] for a, b in zip(at[::2], at[1::2])]
    return quotes, whole and any(q.strip() for q in quotes)


def bare(text):
    return ruling.flat(MARKS_OUT.sub("", text.translate(CURLY))).casefold()


def quoted_in(quote, text):
    """whether `text` holds the words of `quote`, case, spaces, markup and
    the marks around a word aside, each part of a quote cut with `...` after
    the one before it. a quote under QUOTE_WORDS words is found only as whole
    words."""
    parts = [bare(p).strip(" .,;:") or bare(p) for p in CUT_OUT.split(quote)]
    parts = [p for p in parts if p]
    if not parts:
        return False
    short = ruling.quote_words(quote) < ruling.QUOTE_WORDS
    text, at = bare(text), 0
    for p in parts:
        m = re.compile((r"(?<!\w)" if short and re.match(r"\w", p) else "")
                       + re.escape(p) + (r"(?!\w)" if short and re.search(
                           r"\w$", p) else "")).search(text, at)
        if not m:
            return False
        at = m.end()
    return True


def request_holds(run, quote):
    """whether the request the run was handed holds `quote` (`quoted_in`), in
    one of the pieces a `request:` answer makes of it."""
    return any(quoted_in(quote, piece) for piece in (
        getattr(run, "task_text", None) or "").split(ruling.AMENDED))


def split_held(run, split):
    """whether a SPLIT line beside another step's question is the operator's:
    its quote is in the request, whatever characters it holds and whatever
    follows it, or on the spec line it cites, or could not be read. one that
    quotes nothing, or words neither holds, is the lead's to judge."""
    if split_checked(run, split):
        return True
    quotes, read = split_quotes(split)
    if not read or any(request_holds(run, q) for q in quotes):
        return True
    if REQUEST_OPENS.match(split):
        return bool(quotes) and not getattr(run, "task_text", None)
    m = ruling.QUOTE_OPENS.match(split)
    if not m or not quotes:
        return False
    start = getattr(run, "start", None)
    rel, first = ruling.path_of(m.group(1)), ruling.line_no(m.group(2))
    last = ruling.line_no(m.group(3) or first)
    if getattr(start, "specs", None) and not in_specs(rel, start):
        return False
    lines, _ = ruling.lines_of(run.workdir, rel, first, last, start)
    return lines is not None and any(
        quoted_in(q, "\n".join(lines[first - 1:last])) for q in quotes)


def split_checked(run, split):
    """-> where a SPLIT line's quote was found, `the request` or a spec
    line's cite, or "" when the line cannot be checked: its words must be in
    the request as handed (`quoted_in`), or QUOTE_WORDS or more of one spec
    line as the run found it, followed by `reads as <one>, or as <another>`,
    a colon after either `as` read the same."""
    if REQUEST_OPENS.match(split):
        return ruling.THE_REQUEST if any(
            request_holds(run, q) for q in quotes_split(split)) else ""
    start = getattr(run, "start", None)
    m = ruling.QUOTE_OPENS.match(split)
    if not m or split[m.end():m.end() + 1] != '"':
        return ""
    cite = split[:m.end()].strip()
    body = split[m.end() + 1:]
    for i, ch in enumerate(body):
        if ch != '"' or not SPLIT_READS.match(body[i + 1:]):
            continue
        line, _ = ruling.settled_by(cite + ' "' + body[:i] + '"',
                                    run.workdir, start)
        if not line or "-" in line.rpartition(":")[2]:
            continue
        if getattr(start, "specs", None) and not spec_cites(
                line, run.workdir, start):
            continue
        return line
    return ""


def lead_parks(run, step, out, consulting=()):
    """-> (the NEEDS question the lead's own answer parks the run on, what
    the run's record keeps of it or None), or ("", None) when every
    QUESTION of it is the lead's to decide (`lead_decides`). it parks only
    on a risk the program finds on the page:
    - a `spec: breaks` or `spec: contradicts` mark no answer of the run
      already ruled on (`marked`): every such mark, in one stop, under the
      first question or alone;
    - a question whose words, cites or SETTLED BY name a test the run
      started with (`start_tests`): the test question, an `override:`
      naming the test letting it change;
    - a typed `SPLIT:` line: two readings of the request's words or of one
      spec line, the quote checked where it can be (`split_checked`), any
      SPLIT line parking, in the HANDOFF block or outside it (every one
      outside it under the first question, or alone);
    - no recommendation (`no_recommendation`);
    - a DEPARTS line after a hand-back whose new answer or why names a test
      the run started with (`departing`): the test question, the new
      answer its recommendation.
    a question or mark already put to the person in this run and answered
    is not asked again. the lead's own question has no one above it.
    `consulting` holds the questions, by `lead.key`, a consult is about to
    be asked on: every risk above is read on them first, so a consult is
    never called on one, and only the missing recommendation waits for it
    (`consult.before`)."""
    answered = answered_here(run)
    marks = marked(run, step, out, answered)
    questions = lead_questions(run, step, out, answered)
    mine = step == getattr(run, "lead", None)
    unread = [line + UNREAD_SAID for line in unread_asking(out.output)] \
        if mine else []
    # planner.md teaches the SPLIT "on a line of its own under the question"
    # and never names the block, so a typed one outside it is the lead's
    # risk too
    beside, off = splits_beside(out.output) if mine else ([], [])
    unread += [line + UNREAD_SAID for line in off]
    # a hand-back to the park lets the marked lines change, so only marks
    # read in their taught form, with nothing unread beside them, are kept
    kept = ruling.marks_asked(marks, run.workdir, getattr(run, "start", None)) \
        if marks and not unread and all(
            ruling.BREAKS.match(m) or ruling.CONTRADICTS.match(m)
            for m in marks) else None
    if (marks or unread) and questions:
        asked, rec, cites, size, _, _ = questions[0]
        held_for(run, stops.BY_UNREAD if unread else stops.BY_MARK,
                 unread_said(unread[0]) if unread else marks[0])
        return asked_as(asked, marks + unread + cites, rec, size,
                        own_options(out, asked)), kept
    alone = [m for m in marks if not ruling.CONTRADICTS.match(m)] + unread
    if alone:
        held_for(run, stops.BY_UNREAD if unread else stops.BY_MARK,
                 unread_said(unread[0]) if unread else alone[0])
        head = UNASKED if all(ruling.BREAKS.match(m) for m in alone) \
            else UNREAD
        return "\n".join([head, "CITES:"] + ["- " + m for m in alone]), \
            kept if len(alone) == len(marks) else None
    own = step + "'s own question"
    if beside:
        for asked, rec, cites, size, settled, _ in questions:
            said = risk_of(run, step, asked, cites, rec, size,
                           [asked, settled, rec] + cites, "", own)
            if said[0]:
                return said
        asked, rec, cites, size = questions[0][:4] if questions else (
            BESIDE, "", [], "")
        said = asked_as(asked, cites, rec, size,
                        own_options(out, asked)).split("\n")
        said[1:1] = [split_line(run, s) for s in beside]
        held_for(run, stops.BY_SPLIT, beside[0])
        return "\n".join(said), None
    for asked, rec, cites, size, settled, split in questions:
        said = risk_of(run, step, asked, cites, rec, size,
                       [asked, settled, rec] + cites, split, own)
        if said[0]:
            return said
        if no_recommendation(rec) and lead.key(asked) not in consulting:
            held_for(run, stops.BY_NO_RECOMMENDATION)
            return asked_as(asked, cites, rec, size,
                            own_options(out, asked)), None
    for _, asked, _, now, why in departing(run, out):
        said = risk_of(run, step, asked, [], now, "", [now, why], "",
                       step + "'s new answer after the hand-back")
        if said[0]:
            return said
    return "", None


def risk_of(run, step, asked, cites, rec, size, texts, split, who="",
            claimed=False):
    """-> (the question as the operator gets it, what the run's record keeps
    of it or None) when the program finds a typed risk the team cannot
    settle, else ("", None). the one reader every entry of a question goes
    through: the lead's own question (`lead_parks`), another step's NEEDS
    before the lead is called and the lead's decision of it after
    (`to_lead`).
    - TEST: `texts` name a test the run started with (`start_tests`): the
      test question, an `override:` naming the test letting it change;
    - SPLIT: a typed `SPLIT:` line that is not none, its quote checked where
      it can be (`split_checked`).
    a start test file `texts` name only where it holds no test is observed
    only, said as `who`'s (`no_test_seen`). `claimed` is another step's
    NEEDS or the lead's decision of one: once the operator answered the
    run's test question (`Run.claims_tests`) its TEST is not asked again,
    the lead has it, and a test it changes joins the one park after the
    last gate (`Run.closing_claim`)."""
    dropped = []
    files, ids = start_tests(run, texts, dropped)
    if not files and who:
        no_test_seen(run, who, dropped)
    claims = getattr(run, "claims_tests", None)
    if files and claimed and callable(claims) and claims():
        print(step + " names " + ", ".join(ids or files) + ", tests the"
              " run started with; the operator answered the run's test"
              " question, so a change to them is asked once after the last"
              " gate")
        files = []
    if files:
        named = ids or files
        effect_seen(run, step, ids, files)
        held_for(run, stops.BY_START_TEST, ", ".join(named))
        return "\n".join(
            [asked, "CITES:"]
            + ["- " + t + " - a test the run started with" for t in named]
            + ["- " + c for c in cites if c.split(":")[0] not in files]
            + (["RECOMMEND: " + rec] if rec else [])
            + (["SIZE: " + size] if size else [])
            + ["OPTIONS:",
               "- override: <why the change holds>. name each test above,"
               " and the change to it stands",
               "- anything else is told to " + step + ", which plans"
               " again with the tests as they are"]), \
            ruling.edits_asked(ids + files)
    if split and not ruling.says_none(split):
        said = asked_as(asked, cites, rec, size).split("\n")
        said.insert(1, split_line(run, split))
        held_for(run, stops.BY_SPLIT, split)
        return "\n".join(said), None
    return "", None


def by_effect(run, ids, files):
    """-> [(a named start test or file, why it holds by its effect)]: it is
    changed on the tree as the asking step left it (`testedits.changes`, a
    change of its file's shared code included), red there (`greens_now`, one
    run of the run's own test command over every named id, kept for the
    tree), a file named whole (not run alone), or the tree
    could not be read. [] means every named test is green and unchanged,
    which by its effect is the lead's."""
    from agentweft.guardrails import testedits

    if getattr(run, "start", None) is None:
        return [(n, "no start snapshot to read it against")
                for n in (ids or files)]
    try:
        found = testedits.changes(run.start) or []
    except (OSError, ValueError) as e:
        return [(n, "the tests could not be read: " + type(e).__name__)
                for n in (ids or files)]
    changed = {}
    for edit in found:
        for test, how in edit.items:
            changed[test.replace("\\", "/")] = how
    out = []
    run_alone = []
    for name in ids or files:
        flat = name.replace("\\", "/")
        how = changed.get(flat) or changed.get(flat.split("::")[0])
        if how:
            out.append((name, "changed (" + how + ")"))
        elif "::" not in flat:
            out.append((name, "a file named whole, not run alone"))
        else:
            run_alone.append(name)
    said = greens_now(run, run_alone) if run_alone else {}
    out.extend((name, said[name]) for name in run_alone if said.get(name))
    named = list(ids or files)
    return sorted(out, key=lambda o: named.index(o[0]))


def effect_seen(run, step, ids, files):
    """keep, once, the observed line for a start-test hold that its effect
    would give the lead (`by_effect` empty), on `run.held_seen` and
    `run.sibling_seen` under `front.BY_EFFECT`; the hold is not changed."""
    from . import front

    if by_effect(run, ids, files):
        return
    line = front.Observed(step + "'s question names " + ", ".join(
        ids or files) + ", each green and unchanged on the tree as " + step
        + " left it", front.BY_EFFECT)
    for name in ("held_seen", "sibling_seen"):
        kept = getattr(run, name, None)
        if kept is None:
            kept = []
            setattr(run, name, kept)
        if line in kept:
            return
        kept.append(line)
    print(front.BY_EFFECT + " " + line)


def split_line(run, split):
    """-> the SPLIT line as the operator gets it, with where its quote was
    found or that it was not checked (`split_checked`)."""
    where = split_checked(run, split)
    return "SPLIT: " + split + (
        " (the quote is in the request)" if where == ruling.THE_REQUEST
        else " (the quote is on " + where + ")" if where
        else " (not checked: no quote of the request or of one spec line,"
        " then reads as <one>, or as <another>)")


def parts_of(question):
    """-> (its first line, the items under its CITES) of a NEEDS question as
    `ruling.question_of` writes it."""
    lines = (question or "").split("\n")
    cites, under = [], False
    for line in lines[1:]:
        if line.strip() in ("CITES:", "OPTIONS:"):
            under = line.strip() == "CITES:"
            continue
        if under and line.startswith("- "):
            cites.append(line[2:].strip())
    return lines[0], cites


def splits_beside(output):
    """-> (the typed `SPLIT:` lines of `output` outside its HANDOFF block,
    the lines there that open with the key in no form it is taught): a
    split beside a NEEDS is that question's; one in the block is an open
    question of the step's handoff, which never stops the work."""
    from . import verbs
    from .handoff import bounds

    shown = verbs.visible(output or "")
    span, _ = bounds(shown)
    typed, unread = [], []
    for n, (_, line) in enumerate(shown):
        if span is not None and span[0] <= n <= span[1]:
            continue
        m = ASK_KEY.match(line) or ASK_BARE.match(line)
        if not m or m.group(1).upper() != "SPLIT" \
                or not m.group(1)[0].isupper():
            continue
        head = verbs.key_of(line)
        if head is not None and head[0] == "SPLIT" and not head[2] \
                and head[3]:
            if not ruling.says_none(head[1]):
                typed.append(head[1])
        else:
            unread.append(line.strip())
    return typed, unread


def needs_risk(run, step, question, output):
    """-> (the question as the operator gets it, the record or None) when a
    non-lead step's NEEDS holds a typed risk the lead could not settle, so
    no lead is called (`risk_of`, and a SPLIT line beside it in no taught
    form, which parks unread); ("", None) when it goes to the lead. a SPLIT
    that quotes nothing, or words that are not there (`split_held`), is no
    such risk: nothing shows the request or the spec reads two ways, so the
    lead judges it."""
    asked, cites = parts_of(question)
    typed, unread = splits_beside(output)
    if unread:
        held_for(run, stops.BY_UNREAD, unread[0])
        return "\n".join([question.rstrip("\n")] + [
            "UNREAD: " + u + UNREAD_SAID for u in unread]), None
    split = next((s for s in typed if split_held(run, s)), "")
    return risk_of(run, step, asked, cites, "", "", [question], split,
                   step + "'s question to "
                   + (getattr(run, "lead", None) or "the lead"),
                   claimed=True)


def split_beside(run, question, output):
    """-> `question` with each typed SPLIT line beside it (`splits_beside`)
    under its first line, said as not checked, for the lead and, when it
    escalates, the operator."""
    lines = question.split("\n")
    lines[1:1] = [split_line(run, s) for s in splits_beside(output)[0]]
    return "\n".join(lines)


def decided_risk(run, step, question, decided, why):
    """-> (the question as the operator gets it, the record or None) when
    the lead's decision of another step's question names a test the run
    started with: it goes up as the test question, the lead's decision its
    recommendation, before any step acts on it; ("", None) else."""
    asked, cites = parts_of(question)
    dropped = []
    files, _ = start_tests(run, [decided, why], dropped)
    if not files:
        no_test_seen(run, (getattr(run, "lead", None) or "the lead")
                     + "'s decision of " + step + "'s question", dropped)
        return "", None
    return risk_of(run, step, asked, cites, decided, "", [decided, why], "",
                   claimed=True)


def no_test_seen(run, who, dropped):
    """keep each mention of `dropped`, a start test file named only where
    it holds no test or by an id it did not hold, as observed only: the
    question is not held for it.
    on `run.held_seen` and `run.sibling_seen`, which the head lists under
    not done (`sibling_unfixed` starts that list from both), said once."""
    from . import front

    for mention in dropped:
        line = front.Observed(who + " names " + mention + (
            ", a test the run did not start with" if "::" in mention
            else ", which the run started with and which holds no test"
            " there"), front.WOULD_HOLD)
        held = getattr(run, "held_seen", None)
        if held is None:
            held = run.held_seen = []
        if line in held:
            continue
        held.append(line)
        seen = getattr(run, "sibling_seen", None)
        if seen is None:
            seen = run.sibling_seen = []
        seen.append(line)
        print(front.WOULD_HOLD + " " + line)


def asked_as(asked, cites, rec, size, options=()):
    said = [asked]
    if cites:
        said += ["CITES:"] + ["- " + c for c in cites]
    said += list(options)
    if rec:
        said.append("RECOMMEND: " + rec)
    if size:
        said.append("SIZE: " + size)
    return "\n".join(said)


def lead_escalates(run, step, out):
    """-> what of the lead's own answer goes to the person, as a NEEDS
    question, or "" (`lead_parks`)."""
    return lead_parks(run, step, out)[0]


def lead_decides(run, step, out, where):
    """each QUESTION of the lead's own handoff that parks nothing
    (`lead_parks`) is the lead's to decide, and its RECOMMEND is the
    decision: put on record as the lead's, so every later step gets it and
    the handoff lists it first, for the person to overrule. its SETTLED BY
    is the reason recorded beside it (`settled_reason`). -> how many it put
    on record."""
    if lead_parks(run, step, out)[0]:
        return 0
    departures(run, step, out, where)
    answered = answered_here(run)
    count = 0
    for asked, rec, _, _, settled, _ in lead_questions(run, step, out,
                                                       answered):
        if lead.key(asked) in run.led:
            continue
        line, quote = settled_reason(run, settled)
        cite, cited, beside = consult.reason(run, step, asked, line)
        if cite:
            line, quote = cite, cited
        count += 1
        run.led[lead.key(asked)] = rec
        run.rule(*lead.recorded(
            step, step, where, asked, rec,
            "the recommendation of " + step + "'s own handoff" + beside
            + ", which " + line + ' "' + quote + '"' + lead.SETTLES + step
            + lead.SETTLES_END if line else
            "the recommendation of " + step + "'s own handoff" + beside
            + "; no spec mark, start test or split on it goes to the"
            " operator, so " + step + lead.SETTLES_END), by=rulings.LEAD)
        # the handoff was made before the ruling was on record, and the
        # next step reads the rulings off it
        out.meta["rulings"] = run.rulings()
        print(step + ", the flow's lead, decided its own question: " + rec)
    return count


def stopped_decided(run, step, page, where):
    """the operator answered the lead's page `page` (its text), the one the
    run stopped on, with a hand-back: each QUESTION of it with a RECOMMEND
    that holds a choice is put on record as the lead's decision before the
    lead goes again, under the hand-back, and kept on `run.stood` for its
    DEPARTS lines. a question with no recommendation, or one handing the
    answer on, has no default. -> the end of the lead's next prompt naming
    each, "" when none was put on record."""
    from .handoff import Handoff

    settled = handed_back(run)
    if not settled or not page.strip():
        return ""
    run.stood = dict(getattr(run, "stood", None) or {})
    told = []
    for asked, rec, _, _, _, _ in lead_questions(run, step, Handoff(
            step[:-len(".md")], page)):
        key = lead.key(asked)
        if no_recommendation(rec) or consult.hands_on(rec) or key in run.led:
            continue
        run.led[key] = rec
        run.stood[key] = (asked, rec)
        run.rule(*lead.recorded(
            step, step, where, asked, rec,
            "the recommendation of " + step + "'s handoff the run stopped on"
            + lead.HANDED + ", which " + settled[0] + ' "' + settled[1] + '"'
            + lead.SETTLES + step + lead.SETTLES_END), by=rulings.LEAD)
        print(step + "'s recommendation from the page the run stopped on is"
              " its decision under the operator's hand-back: " + rec)
        told.append("- " + asked[len("NEEDS: "):] + "\n  decided: " + rec)
    if not told:
        return ""
    return ("\n\nDECIDED UNDER THE HAND-BACK. the recommendations of your"
            " plan the run stopped on, now on record as your decisions:\n"
            + "\n".join(told) + "\n")


EDITS_PICK, CONFLICT_PICK = "edits", "conflict"
OVERRIDE, PUT_BACK = "override", "put them back"
REQUEST_HOLDS, SPEC_HOLDS = "the request holds", "the spec holds"
PICKS = {EDITS_PICK: ((OVERRIDE, "override: "), (PUT_BACK, "put them back: ")),
         CONFLICT_PICK: ((REQUEST_HOLDS, "override: "),
                         (SPEC_HOLDS, "request: "))}


def pick_brief(kind, step, question):
    """-> the end of the lead's prompt when the operator hands back a park
    that holds no recommendation: the park's question, then its two
    answers, word for word, last."""
    (first, _), (second, _) = PICKS[kind]
    if kind == EDITS_PICK:
        what = (first + ": the change " + step + " made to the tests named"
                " above stands, and nothing wider", second + ": " + step
                + " runs again and puts each test back as the run found it")
    else:
        what = (first + ": the request wins, and only the spec lines the"
                " question cites may change", second + ": the spec stays as"
                " it is; your why is added to the request and the run starts"
                " again from its first step that reads it")
    return ("\n\nHANDED BACK TO THE LEAD. " + step + " stopped the run on the"
            " question below, and the operator answered `" + ruling.YOU_DECIDE
            + "` in this run: this flow's lead picks one of its two answers,"
            " in the"
            " question's own context, from the spec and the request; do not"
            " do " + step + "'s work.\n\nwhat stopped the run:\n\n" + question
            + "\n\nthe two answers:\n- " + what[0] + "\n- " + what[1]
            + "\n\nanswer with a line `DECIDED: <the exact words of one"
            " answer, `" + first + "` or `" + second + "`>` and under it a"
            " line `why: <why, with the spec line it rests on>`. a decision"
            " that opens any other way decides nothing, and the run stays"
            " parked for the operator.\n")


def hand_back_pick(run, kind, step, question):
    """-> (the answer the lead's pick stands for, "") or (None, why the park
    stands): the operator handed back a park with no recommendation of its
    own, a test-edits park or a conflict, and one go of the lead picks one
    of its two answers, read word for word (`lead.fixed_pick`), with a
    `why:`. the pick stands for an `override:` or `put them back:` on the
    tests named, or an `override:` or `request:` on the lines cited, with
    the why as its words. a conflict the start tests raised, picked `the
    request holds`, names each red start test of the runner's question in
    the `override:`, so the replay lets exactly those change. the lead's go
    is kept on `run.picked` for its line on the trail."""
    head = getattr(run, "lead", None)
    if head is None:
        return None, "this flow names no lead to decide it"
    waits = run.budget.ahead(1)
    if waits:
        return None, "the run cannot pay for " + head + " to pick, " + waits[1]
    (first, says_first), (second, says_second) = PICKS[kind]
    out, held = lead_go(run, head, {}, pick_brief(kind, step, question), None)
    run.picked = (out, step, False)
    if held:
        out.meta["passed"] = held
        return None, held
    decided, why, wrong = lead.judged(out.output, head, run.workdir,
                                      getattr(run, "start", None))
    option = None
    if not wrong:
        option, wrong = lead.fixed_pick(head, first, second)(decided)
    if wrong:
        out.meta["passed"] = wrong
        return None, wrong
    run.picked = (out, step, True)
    print(head + ", the flow's lead, picked under the operator's hand-back: "
          + option)
    said = (says_first if option == first else says_second) + " ".join(
        why.split())
    named = ruling.start_tests_asked(question) \
        if kind == CONFLICT_PICK and option == first else []
    if named:
        said = said.rstrip(". ") + ". the start tests it lets change: " \
            + ", ".join(named)
    return said, ""


CAP_THROUGH, CAP_AGAIN = "let it through", "one more go"


def cap_brief(step, sent, output, must):
    """-> the end of the lead's prompt when `step` still asks for a redo
    after the work went back `sent` times: what it said, then the answers,
    word for word, last. `must` drops the escalation: the operator handed
    this run's calls to the lead."""
    up = ("" if must else "\n- `ESCALATE: <why>`: the operator decides, and"
          " the run parks for them")
    return ("\n\nA REDO PAST THE CAP. " + step + " still asks for a redo, and"
            " the work has gone back " + str(sent) + " times already, which"
            " is all this flow allows. this flow's lead decides what"
            " happens before the operator is asked; do not do " + step
            + "'s work.\n\nwhat " + step + " said:\n\n"
            + (output or "").strip() + "\n\nthe answers:\n- `DECIDED: "
            + CAP_THROUGH + "`: your pick is recorded and the run parks for"
            " the operator, with what " + step + " found still open\n-"
            " `DECIDED: "
            + CAP_AGAIN + "`: the work goes back once more, past the cap"
            + up + "\n\nanswer with one of those lines and under a DECIDED a"
            " line `why: <why, with the spec line or the finding it rests"
            " on>`. a decision that opens any other way decides nothing, and"
            " the run parks for the operator.\n")


def cap_once(run, step):
    """whether the lead has not yet had its go at `step`'s redo past the
    cap in this leg: one go per step, so a second redo at the cap parks."""
    led = getattr(run, "cap_led", None)
    if led is None:
        led = run.cap_led = set()
    if step in led:
        return False
    led.add(step)
    return True


def cap_pass(run, step, sent, output, where):
    """-> (the lead's Handoff or None, CAP_THROUGH, CAP_AGAIN or None, why
    the run parks or ""): `step` still asks for a redo at the flow's cap,
    and the flow's lead gets one go at it before the operator: let the work
    through with the finding open, send it back once more, or send it up.
    a flow with no lead, the lead's own redo and a lead the run cannot pay
    for park as before (None, None, ""). the pick is read word for word
    (`lead.fixed_pick`) with a `why:`; under the operator's standing hand-
    back (`handed_back`) the lead is not offered the escalation, and one it
    makes anyway parks. `one more go` goes into decisions.md as the lead's;
    `let it through` loosens the reviewer's redo, so it is observed only:
    the why returned is its would-line (`would_let`), the lead's own why is
    on `meta["would_let"]`, nothing goes into decisions.md and the run parks
    as before."""
    head = getattr(run, "lead", None)
    if head is None or head == step or \
            head in (getattr(run, "cut", None) or {}):
        return None, None, ""
    waits = run.budget.ahead(1)
    if waits:
        return None, None, ("the run cannot pay for " + head + " to decide"
                            " it, " + waits[1])
    out, held = lead_go(run, head, {}, cap_brief(step, sent, output,
                                                 handed_back(run)), None)
    if held:
        out.meta["passed"] = held
        return out, None, held
    decided, why, wrong = lead.judged(out.output, head, run.workdir,
                                      getattr(run, "start", None))
    option = None
    if not wrong:
        option, wrong = lead.fixed_pick(head, CAP_THROUGH, CAP_AGAIN)(decided)
    if wrong:
        out.meta["passed"] = wrong
        return out, None, wrong
    if option == CAP_THROUGH:
        said = would_let(head, step, why)
        out.meta["passed"] = said
        out.meta["would_let"] = why
        cap_seen(run, said)
        print(said)
        return out, option, said
    question = ("NEEDS: " + step + " still asks for a redo past the cap"
                " (send_backs: " + str(sent) + ")")
    run.rule(*lead.recorded(head, step, where, question, option, why),
             by=rulings.LEAD)
    print(head + ", the flow's lead, decided " + step + "'s redo past the"
          " cap: " + option)
    return out, option, ""


def cap_given(given, head):
    """-> what the park's send_backs adds for the goes past the cap the
    lead gave (`given`), "" for none."""
    if not given:
        return ""
    return (", and " + ("one more go" if given == 1 else str(given)
                        + " more goes") + " " + str(head) + " gave")


def would_let(head, step, why):
    """-> the line a lead's `let it through` at the cap is observed as."""
    return (head + " would let " + step + "'s redo through, observed only"
            " (the run parks as before): " + (why or "no why given"))


def cap_seen(run, said):
    """keep `said` for the head's not done, under the lead's let-through
    label (`front.WOULD_LET`), once, as `no_test_seen` keeps its lines."""
    from . import front

    line = front.Observed(said, front.WOULD_LET)
    for name in ("held_seen", "sibling_seen"):
        kept = getattr(run, name, None)
        if kept is None:
            kept = []
            setattr(run, name, kept)
        if line not in kept:
            kept.append(line)


def departs_key(stood, words):
    """-> the one key of `stood` a DEPARTS line's first words open, or
    None for none or more than one."""
    named = departs_named(stood, words)
    return named[0] if len(named) == 1 else None


def departs_named(stood, words):
    """-> every key of `stood` a DEPARTS line's first words open."""
    start = "needs: " + " ".join(words.lower().split())
    return [k for k in stood if k.startswith(start)]


def departs_refused(stood, words):
    """-> why a DEPARTS line is recorded as nothing for the question it
    names, the one cause that held; "" when it names exactly one."""
    named = departs_named(stood, words)
    if len(named) == 1:
        return ""
    return ("a DEPARTS line names " + ("no question" if not named else
                                       "more than one question")
            + " of the page the run stopped on, recorded as nothing")


def departing(run, out):
    """-> [(key, the question, the recommendation it had, the new answer,
    the why)] for each DEPARTS line of `out` that `departures` would put on
    record, so `lead_parks` reads the new answer for risks first."""
    stood = getattr(run, "stood", None) or {}
    found = lead.departs_of(out.output) if stood else []
    if not found or not handed_back(run):
        return []
    said = []
    for d in found:
        key = departs_key(stood, d[0]) if d[0] is not None else None
        if key is not None:
            said.append((key, stood[key][0], stood[key][1], d[1], d[2]))
    return said


def departures(run, step, out, where):
    """each DEPARTS line of the lead's page on the leg after a hand-back
    that names, by its first words, exactly one question `stopped_decided`
    put on record goes on record as the lead's new decision of it, with the
    recommendation it had and the why beside it. a line in no taught form,
    or one that names no such question or more than one, is said and
    recorded as nothing: the page's own questions are read as before."""
    stood = getattr(run, "stood", None) or {}
    found = lead.departs_of(out.output) if stood else []
    settled = handed_back(run) if found else None
    for said in found:
        if said[0] is None or not settled:
            print("a DEPARTS line not in the form taught for it, recorded as"
                  " nothing: " + said[-1])
            continue
        words, now, why = said
        key = departs_key(stood, words)
        if key is None:
            print(departs_refused(stood, words) + ": DEPARTS: " + words)
            continue
        asked, was = stood.pop(key)
        run.led[key] = now
        run.rule(*lead.departed(step, where, asked, was, now, why,
                                settled[0] + ' "' + settled[1] + '"'),
                 by=rulings.LEAD)
        out.meta["rulings"] = run.rulings()
        print(step + " departs from the recommendation it stopped on: " + now)


def asked_file(step):
    """-> the name, in the run folder, of the answer a step gave before its
    question was taken out as a doubt: `<step>.asked.md`."""
    stem = step[:-len(".md")] if step.endswith(".md") else step
    return stem + ".asked.md"


def worked_then_asked(run, route, step, out, run_dir=None, checked=None):
    """-> None for a step that asked without changing the place, else what
    its gates said of what it changed: "" when they passed. the run parks
    either way; this is what the park can say the step left behind.
    `checked` is what `check_step` already said of this answer."""
    if not run.changed_tree():
        return None
    failed, _ = checked or check_step(run, route, step, out, run_dir=run_dir)
    out.meta.pop("spec_ruling", None)
    out.meta.pop("conflict", None)
    return gate_why(out.meta["gates"]) if failed else ""


HELD = ("spec_ruling", "test_ruling", "conflict")


def goes_on(run, route, step, out, run_dir=None):
    """-> (what `check_step` said, whether the run goes on past `step`'s
    question): it goes on only when the step changed the place, the answer
    it recommends changes no product code (`ruling.asks_no_code`) and every
    gate passed on that change with nothing held for a ruling; the question
    stays in its answer for the person. (None, False) when the gates were
    not run."""
    if not ruling.asks_no_code(out.output) or not run.changed_tree():
        return None, False
    checked = check_step(run, route, step, out, run_dir=run_dir)
    clean = not checked[0] and not checked[1] \
        and not any(k in out.meta for k in HELD)
    return checked, clean
