"""a step that finds a test it was given wrong, and where that goes.

a step that cannot make a test pass because the test contradicts the spec
says so on lines of its own:

    WRONG TEST: <the test, file::name>
    why: <what is wrong with it>
    spec: <file>:<line> "<the line>"

where it goes depends on who wrote the test, read from the run's start
snapshot. a test that was not in the place when the run started is the run's
own, so it goes back to the step that wrote it, with the claim at the end of
that step's prompt, as many times as the flow's `send_backs` allows (once when
it says nothing), and that step's gates have to show it red again. a test the
run started with is somebody else's decision, so it is a ruling: the run parks
the way it does on a NEEDS line, quoting the claim. an answer may hold
several claims, each opened by its own WRONG TEST line: the tests one step
wrote go back to it together, in one round, and the tests the run started
with park once, on one question naming them all. an `override:` to it lets
each test it named change, and a later claim on a start test quoting only
lines its claims quoted, when the claim ties the test the way a claim under
any override does (`Run.wrong_ruled`, `Run.tied`).

the spec line has to be a line that is there: a claim nobody can check is a
question, the way a REFUSED line without a cite is. its quote has to be what
that line says as the run found it, or start there and run on into the lines
of its paragraph, and then the claim cites them all: a claim on words the
spec does not hold goes nowhere, and fails the step the way a gate does. a
line the run left as it was may be cited at its number now, where lines the
run added moved it (`ruling.moved_to`).

under an override the run holds, a test the run started with that pins a line
the override lets change is wrong with that line: a claim on it, quoting the
line as the run found it or as the run's own ruled edit left it
(`ruling.ruled_quote`), is no question when the step changed the test, and
lets the change stand at the test-edits check (`ruled_claim`) when each
quoted line is one the run's edit removed or rewrote and the claim ties the
test (`Run.claim_tied`): the test as the run found it, green at the start, is
red against the product now; the test as the step left it is red against
the product as the run found it; and the test's code as the run found it
shares a word with the quoted lines as the run found them. what the step
wrote, into the spec or the test, is read by none of the three. a claim
that quotes a ruled line for a test pinning something else covers nothing,
and the test-edits check asks about the change.
"""
import os
from pathlib import Path, PurePosixPath

from agentweft.flow.spec import step_id
from agentweft.guardrails import retroedits, snapshot, testedits
from agentweft.guardrails.redorder import norm
from agentweft.guardrails.shellwrite import other_share
from agentweft.orchestrate import decisions, facts

from . import verbs
from .ruling import (CONFLICT, FIRST_QUOTE, QUOTE_WORDS, TOP_DOC_KINDS,
                     answer_part, as_found, asked_and_answered, cite_of,
                     cited, claim_lines, flat, misquote, moved_to, now_of,
                     picked, placed, quote_words, quoted_as_found,
                     ruled_quote, spanned, under, wrong_asked)

WRONG = "WRONG TEST"
WHY = "WHY"
SPEC = "SPEC"


def from_place(test, place):
    """-> `test`, a file or file::name as a step wrote it, with its path the
    one from `place`: a whole path, either separator, a `./`, a link inside
    the place and, where the file system ignores case, any case name the
    same file. "" for one outside the place, a share it is not on told by
    its words alone, since windows asks the host it names as soon as it is
    resolved."""
    path, cut, name = test.partition("::")
    path = path.replace("\\", "/")
    if other_share(path, place):
        return ""
    top = Path(place).resolve()
    for root in (os.path.abspath(str(place)), str(top)):
        whole = os.path.normpath(os.path.join(root, path))
        try:
            if os.path.normcase(os.path.commonpath([root, whole])) \
                    == os.path.normcase(root):
                rel = os.path.relpath(whole, root).replace("\\", "/")
                return as_there(top, rel) + cut + name
        except ValueError:
            continue
    try:
        return (top / path).resolve().relative_to(top).as_posix() + cut + name
    except (ValueError, OSError, RuntimeError):
        return ""


def as_there(top, rel):
    """-> `rel` as the path from `top` that the file system has it at: in
    its own case, through a link, a short name of windows' written out. as
    it was when that cannot be told or a link leads out of `top`."""
    try:
        return (top / rel).resolve().relative_to(top).as_posix()
    except (ValueError, OSError, RuntimeError):
        return rel


def away(output, place):
    """-> what is wrong with each claim on a test outside `place`, "" for
    none."""
    out = [test for test, _, _ in claims(output) if not from_place(test, place)]
    return "" if not out else ", ".join(out) + (
        " is" if len(out) == 1 else " are") + " outside the place this run" \
        " works in, so no claim on it is taken. name the test as WRONG TEST:" \
        " <file>::<name>, the file by its path from the place"


def claims(output, place=None):
    """-> every (the test, why, the spec line) a WRONG TEST line opens, in
    the order given, one per test. `why` and `spec` are the first of each
    after its WRONG TEST line and before the next, "" when absent. with
    `place`, each test is named by its path from there (`from_place`)."""
    out, seen = [], set()
    now = None
    for _, line in verbs.visible(output):
        head = verbs.key_of(line)
        if head is None:
            continue
        name, rest = head[0], head[1]
        if name == WRONG:
            now = None
            test = rest.strip("`")
            if place is not None:
                test = from_place(test, place) or test
            if test and test not in seen:
                seen.add(test)
                now = [test, "", ""]
                out.append(now)
        elif now is None:
            continue
        elif name == WHY and not now[1]:
            now[1] = rest
        elif name == SPEC and not now[2]:
            now[2] = rest
    return [tuple(c) for c in out]


def read(output):
    """-> the first claim of `claims`, or None."""
    said = claims(output)
    return said[0] if said else None


def born(start, test):
    """whether `test` (file or file::name, from the place) was written in this
    run: its file was not there when the run started, or the file was and the
    test in it was not. a start the run cannot read says no, so a test whose
    history is unknown is never rewritten without a person."""
    if start is None or not start.hashed or start.root is None:
        return False
    path, _, name = test.partition("::")
    if other_share(path, start.place):
        return False
    try:
        rel = (start.place / path).resolve().relative_to(
            Path(start.root).resolve()).as_posix()
    except (ValueError, OSError):
        return False
    if not (Path(start.root) / rel).is_file():
        return False
    if rel not in start.tests:
        return True
    if not name or not start.start:
        return False
    had = start.ids_before(rel)
    return had is not None and \
        start.from_place(rel) + "::" + name not in had


def author(authors, fm, step, test):
    """-> the step that wrote the file of `test`, or None. a run picked up
    later did not see it written, so then it is the nearest step before
    `step` that writes tests."""
    path = test.partition("::")[0].replace("\\", "/")
    if path in authors:
        return authors[path]
    order = [step_id(s) for s in fm.steps]
    if step not in order:
        return None
    for s in reversed(fm.steps[:order.index(step)]):
        if s.get("writes") == "tests":
            return step_id(s)
    return None


def claimed(test, why, spec):
    out = [WRONG + ": " + test]
    if why:
        out.append("why: " + why)
    if spec:
        out.append("spec: " + spec)
    return "\n".join(out)


def asked(step, test, why, spec, said):
    """-> a ruling's question: the NEEDS line, the spec line under CITES."""
    out = "NEEDS: " + step + " says " + test + " is wrong" \
        + (" (" + why + ")" if why else "") + ", and " + said
    if spec:
        out = out + "\nCITES:\n- " + spec
    return out


THEIRS = ("it was in the place when the run started, so the run will not"
          " rewrite it: which holds, the test or the spec line?")


def asked_all(step, said):
    """-> the one question claims on tests the run started with park on,
    naming each test with its why and citing each spec line once. `said` is
    the (test, why, spec) claims."""
    if len(said) == 1:
        return asked(step, said[0][0], said[0][1], said[0][2], THEIRS)
    named = ", ".join(test + (" (" + why + ")" if why else "")
                      for test, why, _ in said)
    out = ("NEEDS: " + step + " says " + named + " are wrong, and they were"
           " in the place when the run started, so the run will not rewrite"
           " them: which holds, the tests or the spec lines?")
    cites = []
    for _, _, spec in said:
        if spec and spec not in cites:
            cites.append(spec)
    if cites:
        out = out + "\nCITES:\n" + "\n".join("- " + c for c in cites)
    return out


def told(step, said, past=False):
    """-> the end of the writer's prompt: the claims last, so they are the
    final thing the step reads. `said` is the (test, why, spec) claims, and
    `past` whether no red can be shown again (`Order.past_red`)."""
    if past:
        one = len(said) == 1
        return ("\n\n" + step + " found " + ("a test" if one else str(
            len(said)) + " tests") + " this step wrote wrong, so this step"
                " runs again. the code is written by now, and this suite runs"
                " on it alone, so the corrected test may well pass: that is"
                " right. make " + ("the test" if one else "each test") + " say"
                " what the spec line says, whether it passes or not, and"
                " change nothing else. name it on the TEST: line. no FAILS:"
                " line is asked for, so make none up; the run reports the test"
                " as never seen failing. what " + step + " said:\n\n"
                + "\n\n".join(claimed(*c) for c in said) + "\n")
    if len(said) == 1:
        return ("\n\n" + step + " found a test this step wrote wrong, so this"
                " step runs again. change the test only where the spec line"
                " says it is wrong; it has to fail again on the code as it is,"
                " and it is run to show that. what " + step + " said:\n\n"
                + claimed(*said[0]) + "\n")
    return ("\n\n" + step + " found " + str(len(said)) + " tests this step"
            " wrote wrong, so this step runs again. change each test only"
            " where its spec line says it is wrong; each has to fail again on"
            " the code as it is, and they are run to show that. what " + step
            + " said:\n\n" + "\n\n".join(claimed(*c) for c in said) + "\n")


def back_to(writer, tests):
    """-> the end of the claimant's next prompt, once the writer has gone."""
    if len(tests) == 1:
        return ("\n\nyou said " + tests[0] + " was wrong. it went back to "
                + writer + ", which wrote it, and the test as it is now is"
                " what " + writer + " handed over above.\n")
    return ("\n\nyou said " + ", ".join(tests) + " were wrong. they went back"
            " to " + writer + ", which wrote them, and the tests as they are"
            " now are what " + writer + " handed over above.\n")


def misquoted(output, workdir, start=None, ruled=None, answers=None):
    """-> what is wrong with the quote on each claim's `spec:` line, or "".
    a claim citing a line that is not there is a question, not this, and
    with `ruled` a quote of lines a ruling covers (`ruled_quote`) is right
    as the ruled edit left them too. `answers(spec)` says whether it quotes
    the person's answer in this run (`answer`), which no start holds."""
    wrong = []
    for _, _, spec in claims(output):
        if not spec or cited(spec, [], workdir) is None:
            continue
        said = misquote(spec, workdir, start, "the WRONG TEST spec: line")
        if said and (ruled_quote(spec, workdir, start, ruled) is not None
                     or answers is not None and answers(spec)):
            continue
        if said and said not in wrong:
            wrong.append(said)
    return "; ".join(wrong)


def answer(run, spec):
    """whether a claim's `spec:` line quotes the person's own answer in this
    run, in decisions.md, never the question a step wrote beside it nor the
    lead's pick (`answers_in`)."""
    from .asking import answer_settles

    cite = answer_settles(run, spec) \
        if getattr(run, "kept", None) is not None else ""
    said = [int(n) for n in cite.rpartition(":")[2].split("-") if n]
    return bool(said) and set(said) <= answers_in(
        now_of(run.workdir, decisions.FILE))


def answers_in(text):
    """-> the numbers of the lines of `text`, a decisions.md, that the
    answers a person gave with --answer take, in whichever run: never what a
    step asked or recommended above one, what the lead decided, nor its pick
    under the person's `you decide`."""
    lines, out = (text or "").split("\n"), set()
    heads = [n for n, line in enumerate(lines, 1) if decisions.heading(line)]
    for begin, end in zip(heads, heads[1:] + [len(lines) + 1]):
        entry = lines[begin - 1:end - 1]
        d, part = decisions.parse("\n".join(entry))[0], answer_part(entry)
        if part and asked_and_answered(d) and not picked(d):
            out.update(range(begin + part[0] - 1, begin + part[1]))
    return out


def answer_quoted(spec, workdir, start=None):
    """whether a claim's `spec:` line on decisions.md quotes lines of a
    person's answer (`answers_in`) as the run found them."""
    m = CONFLICT.match(spec.strip()) or FIRST_QUOTE.match(spec.strip())
    rel, first, last, quote, _ = cite_of(m)
    was = as_found(workdir, rel, start) or ""
    lines = was.split("\n")
    span = placed(lines, first, last, quote) \
        if 1 <= first <= last <= len(lines) else None
    span = span or moved_to(workdir, rel, first, last, quote, start)
    return span is not None and set(range(span[0], span[1] + 1)) \
        <= answers_in(was)


TAUGHT = ('. write it as spec: <file>:<line> "<the line>", three words or more'
          " of that line in double quotes, from the spec, the request's file or"
          " a doc. with no such line, answer NEEDS: <the question>")


def unchecked(output, run):
    """-> why a claim of `output` rules nothing yet, "" when each one does.
    asked only of a test this run wrote, and only once its red cannot be
    shown again (`Order.past_red`): the claim then stands in for the red, so
    its spec: line has to quote one line that says what the code must do. a
    quote that is not at its line is `misquoted`'s to say."""
    past = getattr(getattr(run, "order", None), "past_red", None)
    if past is None or not past():
        return ""
    out = []
    for test, _, spec in claims(output, run.workdir):
        said = "" if not born(run.start, test) or answer(run, spec) \
            else loose(spec, run.workdir, run.start)
        if said:
            out.append("the WRONG TEST claim on " + test + " rules nothing"
                       " yet: its spec: line " + said)
    return "; ".join(out) + TAUGHT if out else ""


def loose(spec, workdir, start=None):
    """-> what keeps a claim's `spec:` line from being checked, "" for
    nothing."""
    if not spec or cited(spec, [], workdir) is None:
        return "cites no line of a file that is there"
    m = CONFLICT.match(spec.strip()) or FIRST_QUOTE.match(spec.strip())
    quote = cite_of(m)[3] if m else ""
    if not quote_words(quote):
        return "quotes no line in double quotes"
    rel = under(workdir, cite_of(m)[0]).relative_to(
        Path(workdir).resolve()).as_posix()
    said = no_source(rel)
    if said:
        return "cites " + rel + ", which " + said
    if norm(rel) == norm(decisions.FILE) and not answer_quoted(
            spec, workdir, start):
        return "cites " + rel + " outside each answer the operator gave:" \
            " only the lines of one, under `answered:`, count there"
    lines =quoted_as_found(spec, workdir, start) or []
    if quote_words(quote) < QUOTE_WORDS and quote not in [
            flat(line) for line in lines]:
        return "quotes too little of its line: three words or more of it, or" \
            " the whole line, a dash or a mark in it too"
    return ""


def no_source(rel):
    """-> why no line of the file `rel`, a path from the place, says what the
    code must do, "" when one may: a spec file, or a doc by its name. in a
    folder of tests (`spec/`, `tests/`) a text file may be a test's fixture,
    so a doc there is a README or one of TOP_DOC_KINDS."""
    if snapshot.is_spec(rel):
        return ""
    if facts.is_store(rel):
        return "is where a run keeps its facts, in the words of its steps"
    if not retroedits.is_doc(rel):
        return "is a test" if snapshot.is_test(rel) else \
            "is no spec and no doc"
    name = PurePosixPath(rel.lower())
    if snapshot.is_test(rel) and name.stem != "readme" \
            and name.suffix not in TOP_DOC_KINDS:
        return "may be a fixture: in a folder of tests only a .md, .rst," \
            " .adoc or README file is read as a doc"
    return ""


def same_test(said, test):
    """whether a claim's test, as a step wrote it, is `test`, a test id or a
    file the test-edits check reads whole: the claim names a test in it."""
    path, _, name = said.partition("::")
    held, cut, had = test.partition("::")
    return norm(path) == norm(held) and (
        not cut or name.split("[")[0] == had)


def ruled_claim(outputs, test, workdir, start=None, ruled=None, tied=None):
    """-> (the ruling, the claim's cite) that lets `test`, one the run
    started with, change because an answer of this run names it on a WRONG
    TEST line whose spec: line quotes spec lines that ruling covers
    (`ruled_quote`), and `tied(test, lines, outputs)` holds for those lines
    as the run found them (`ruling.quoted_as_found`; `Run.tied` reads what
    the run found and what the tests do, and `outputs` for the other files
    read by line the answers claim). no `tied`, or a quote of lines the run
    added, ties nothing. else None: a ruled line quoted for a test that pins
    something else covers nothing."""
    if tied is None:
        return None
    outputs = list(outputs)
    for output in outputs:
        for said, _, spec in claims(output or "", workdir):
            if not spec or not same_test(said, test):
                continue
            d = ruled_quote(spec, workdir, start, ruled)
            if d is None:
                continue
            lines = [l for l in quoted_as_found(spec, workdir, start) or ()
                     if l.strip()]
            if lines and tied(test, lines, outputs):
                return d, cite_in(spec)
    return None


def cite_in(spec):
    """-> the `<file>:<line>` a claim's spec: line cites, or ""."""
    m = CONFLICT.match(spec.strip()) or FIRST_QUOTE.match(spec.strip())
    return cite_of(m)[4] if m else ""


def judge(output, step, run, route):
    """-> None when `output` claims no wrong test, ("back", writer, the
    tests, the end of the writer's prompt) to send them to the step that
    wrote them, or ("ask", the question) for a ruling; claims on tests the
    run started with ask once, naming every such test, as ("ask", the
    question, what the run's record keeps of it: `ruling.wrong_asked`).

    None too for a claim on a test outside the place, and for one that
    quotes wrong or rules nothing yet (`away`, `misquoted`, `unchecked`):
    the step's gates fail it in those words and send it back. one that cites
    no line at all asks once no go is left.

    every claim of one answer is judged together: one claim that has to be
    a ruling parks the answer, so nothing goes back that a person is about
    to rule on. the claims whose writer is the first claim's go back in one
    round; a claim on another writer's test is made again on the next go.
    a claim on a test the run started with, which the step changed, whose
    spec: line quotes lines a ruling of this run covers (`ruled_quote`), or
    that an `override:` to the runner's own WRONG TEST question covers
    (`Run.wrong_ruled`), is no question: it is already ruled, and the
    test-edits check holds it."""
    said = claims(output, run.workdir)
    if not said or away(output, run.workdir):
        return None
    start = getattr(run, "start", None)
    unruled = unchecked(output, run)
    again = unruled and route.gate_tries.get(step, 0) < route.gate_cap(step)
    for test, why, spec in said:
        if (not spec or cited(spec, [], run.workdir) is None) \
                and not (again and born(start, test)):
            return "ask", asked(step, test, why, spec,
                                "no line of the spec that is there was cited")
    ruled = getattr(run, "spec_line_covered", None)
    if unruled or misquoted(output, run.workdir, start, ruled,
                            lambda spec: answer(run, spec)):
        return None
    changed = [t for e in testedits.changes(start) for t, how in e.items
               if testedits.claimable(t, how)] if ruled is not None else []
    held = getattr(run, "wrong_ruled", None)
    said = [(test, why, spec) for test, why, spec in said
            if born(start, test)
            or not any(same_test(test, t) for t in changed)
            or (ruled_quote(spec, run.workdir, start, ruled) is None
                and (held is None or held(test, spec) is None))]
    if not said:
        return None
    said = [(test, why, spanned(spec, run.workdir, start))
            for test, why, spec in said]
    theirs = [c for c in said if not born(start, c[0])]
    if theirs:
        lines = []
        for _, _, spec in theirs:
            lines.extend(l for l in claim_lines(spec, run.workdir, start)
                         if l not in lines)
        return ("ask", asked_all(step, theirs),
                wrong_asked([c[0] for c in theirs], lines))
    writers = []
    for test, why, spec in said:
        writer = author(getattr(run, "authors", {}), run.fm, step, test)
        if writer is None:
            return "ask", asked(step, test, why, spec,
                                "no step of this run is known to have"
                                " written it")
        writers.append(writer)
    batch = [c for c, w in zip(said, writers) if w == writers[0]]
    past = getattr(getattr(run, "order", None), "past_red", None)
    past = past is not None and past()
    # a declared suite is read by the file: once no red can be shown again a
    # title there names nothing that is checked, and another title is no
    # other test
    counted = [[c[0], c[0].partition("::")[0]] if past else [c[0]]
               for c in batch]
    for (test, why, spec), keys in zip(batch, counted):
        n = max(route.wrong_tries.get(key, 0) for key in keys)
        if n >= route.gate_limit:
            return "ask", asked(step, test, why, spec,
                                "it went back to " + writers[0] + " " + str(n)
                                + " time" + ("" if n == 1 else "s")
                                + " already (send_backs: "
                                + str(route.gate_limit) + ")")
    for key in dict.fromkeys(key for keys in counted for key in keys):
        route.wrong_back(key)
    return "back", writers[0], [c[0] for c in batch], told(step, batch, past)
