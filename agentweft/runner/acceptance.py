"""`acceptance: true` on a flow: one call the runner makes itself after the
last step of a run that got through, never a step of the route. its model is
handed the request and the spec as the run found them (the flow's own
`acceptance.md`) and what the operator answered in the run, with each spec line
changed where an answer lets it as it is now, nothing else a step wrote or
ran, and writes, for each item the request asks for, the item's own words and
one check under it:

    ITEM: "<the request's words, word for word>"
    ```python
    <one test file>
    ```

the runner counts the items, never a model: every ITEM whose quote it finds
in the request, plus every numbered or bulleted line of the request no ITEM
quotes, said as not claimed. it then runs each check with the flow's test
command (its red-test gate's) in two checkouts no step ever saw: the start
commit, where the check has to fail, and the place as it is now, where it has
to pass. exit 1 is a failure and exit 0 a pass; exit 2, a check that did not
collect, is red only on the start commit, where a check of a name the request
adds cannot import it; any other code is a check that could not run. an item
is met only by a check red there and green here, and the line says n of m,
arithmetic. where the run started over uncommitted work, each check also runs
on the place as the run found it (that work laid over the start commit): a
check green there is said as already held at the run's start, never met, so
the run is not credited with what was there before it.

a standing line of the task (where the spec is, what may be used) asks for
nothing and is not counted. an item is not met by a check green at the start
and red now; one that reads the same on both, or that could not run, shows
nothing of its item, which is said as not shown, never as not met.

it is observed, as the retro is apart: its own line in steps.jsonl and the
handoff's full record carry the count, the head does not, and the outcome
and the exit code are never changed for it. a
count that could not be made (no start commit, no test command, a project
whose `tests:` name another runner than pytest, the call cap reached, a failed
call, an empty answer, no item counted, an error) is said on that line alone
as not run, never as met, and never stops the run.
"""
import os
import re
import subprocess
import time
from pathlib import Path

from agentweft.guardrails.gates.base import Result, captured, fresh_python

from . import ruling

KEY = "acceptance"
ROLE = KEY
STEP = KEY + ".md"
# it is handed the request and the spec in its prompt and reads nothing else
GRANT = []
GATE = "acceptance"
NOT_RUN = "did not run: "
ITEM = re.compile(r"""^[\s*_`>-]*ITEM[\s*_`]*:[\s*_`]*"(.*)"[\s*_`]*$""")
FENCE = re.compile(r"^\s*```")
LISTED = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(\S.*?)\s*$")
NUMBERED = re.compile(r"^\s*\d+[.)]\s+\S")
STANDING = re.compile(
    r"the (?:spec|specification|task) is (?:in )?[\w./\\-]+\.\w+"
    r"(?: in the directory you are working in)?"
    r"|(?:the )?standard library only"
    r"|no (?:new|external|third[- ]party) (?:dependenc(?:y|ies)|packages?"
    r"|librar(?:y|ies))"
    r"|(?:pytest|unittest) for (?:the )?tests", re.I)
STANDS = "a standing line of the task, not a requested item"
NO_MODULE = re.compile(r"No module named '?([A-Za-z_][\w.]*)")
FILE = "test_acceptance_item_{}.py"
DONE_IN_PART = "would end the run done in part: "
COLLECT = "red, did not collect (exit 2)"
UNRUN = "could not run"
HELD = "already held at the run's start"
REQUEST_HEAD = "the request, as the run was given it:"
ANSWERS_HEAD = ("what the operator answered in this run, oldest first. each"
                " settles what it was asked: where the request or a spec line"
                " says otherwise or leaves it open, the answer holds, and the"
                " later of two on one thing. write each check so that it holds"
                " under them. an ITEM still quotes the request above, never an"
                " answer:")


def on(fm):
    """whether the flow asks for the acceptance checks."""
    return (fm or {}).get(KEY) is True


def claims(page):
    """-> [(the quote, the check's text or None)] of each ITEM line of
    `page`, the check the fenced block right under it."""
    lines = (page or "").split("\n")
    out = []
    for i, line in enumerate(lines):
        m = ITEM.match(line)
        if not m:
            continue
        rest = lines[i + 1:]
        body = None
        while rest and not rest[0].strip():
            rest.pop(0)
        if rest and FENCE.match(rest[0]):
            end = next((k for k, l in enumerate(rest[1:], 1)
                        if FENCE.match(l)), None)
            if end is not None:
                body = "\n".join(rest[1:end]) + "\n"
        out.append((m.group(1).strip(), body if body and body.strip()
                    else None))
    return out


def listed(request):
    """-> the numbered or bulleted lines of the request that ask for
    something, as written: never a standing line of the task (`stands`) nor
    a bullet that only opens the numbered list under it (`opens`)."""
    rows = (request or "").split("\n")
    return [m.group(1) for i, m in enumerate(map(LISTED.match, rows))
            if m and not stands(m.group(1)) and not opens(rows, i)]


def opens(rows, i):
    """whether the bullet `rows[i]` only opens a numbered list: a numbered
    line is right under it, or is the next one written and the bullet ends
    in a colon. a bullet of its own above a list is an item."""
    under = next((l for l in rows[i + 1:] if l.strip()), "")
    return bool(NUMBERED.match(under)) and not NUMBERED.match(rows[i]) and (
        under is rows[i + 1] or rows[i].rstrip(" *_`").endswith(":"))


def stands(line):
    """whether `line` is a standing line of a task, true of the project
    before the run and after it (where the spec is, what may be used): every
    part of it between `;` is one of STANDING, whole."""
    parts = [p.strip(" .\t") for p in (line or "").split(";")]
    parts = [p for p in parts if p]
    return bool(parts) and all(STANDING.fullmatch(p) for p in parts)


def standing(request):
    return [m.group(1) for m in (LISTED.match(l) for l in
                                 (request or "").split("\n"))
            if m and stands(m.group(1))]


def in_standing(said, request):
    """whether the quote `said` (`ruling.flat`) is of a standing line of the
    request, and of no other line of it."""
    lines = (request or "").split("\n")
    held = [l for l in lines if said in ruling.flat(l)]
    return bool(held) and all(
        m and stands(m.group(1)) for m in map(LISTED.match, held))


def count(page, request):
    """-> (the items claimed: [(the quote, the check)], the request's listed
    lines no claimed item quotes, the ITEM lines refused with why)."""
    flat = ruling.flat(request)
    taken, refused = [], []
    for quote, body in claims(page):
        said = ruling.flat(quote)
        if ruling.quote_words(said) < ruling.QUOTE_WORDS:
            refused.append((quote, "fewer than " + str(ruling.QUOTE_WORDS)
                            + " words"))
        elif said not in flat:
            refused.append((quote, "not in the request"))
        elif in_standing(said, request):
            refused.append((quote, STANDS))
        elif body is None:
            refused.append((quote, "no check under it"))
        elif said in [ruling.flat(q) for q, _ in taken]:
            refused.append((quote, "claimed twice"))
        else:
            taken.append((quote, body))
    lines = [ruling.flat(l) for l in listed(request)]
    quotes = [ruling.flat(q) for q, _ in taken]
    claimed = set(i for i, l in enumerate(lines)
                  if any(l in q for q in quotes))
    # a quote that is part of a line claims the shortest line holding it that
    # no quote holds whole: a longer one that repeats those words and asks
    # for more is not met by the check of the shorter. the quote the fewest
    # lines hold goes first, so the order of the ITEM lines says nothing
    holding = [(q, [i for i, l in enumerate(lines) if q in l])
               for q in quotes if not any(l in q for l in lines)]
    for q, held in sorted(holding, key=lambda h: (len(h[1]), h[0])):
        claimed.update(sorted((i for i in held if i not in claimed),
                              key=lambda i: len(lines[i]))[:1])
    left = [l for i, l in enumerate(listed(request)) if i not in claimed]
    return taken, left, refused


def command(fm):
    """-> the flow's command for one test, its first red-test gate's, or
    None."""
    for step in getattr(fm, "steps", None) or ():
        for g in step.get("gates") or ():
            cmd = g.get("command")
            if g.get("gate") == "red-test" and isinstance(cmd, list) \
                    and "{test}" in cmd:
                return [str(a) for a in cmd]
    return None


def unready(run, fm):
    """-> why no check could be run in this run, so no call is made for
    them, or ""."""
    declared = getattr(run, "suites", None)
    if declared:
        return ("each check is written for pytest, and the project's tests"
                " run on " + " and ".join(dict.fromkeys(
                    s.runner or "a command read by its exit"
                    for s in declared)))
    start = getattr(run, "start", None)
    if start is None or not getattr(start, "start", None) \
            or getattr(start, "why", None):
        return "the run kept no start commit to run the checks on"
    if command(fm) is None:
        return "the flow has no red-test command to run a check with"
    return ""


def outcome(cmd, name, where, timeout):
    """-> red, green or `could not run (exit <n>)` for the check `name` run
    in `where`, in the environment every gate runs a model's tests in
    (`fresh_python`): no provider credential reaches it. it imports the
    product `where` holds, never the place's own through an install."""
    from agentweft.guardrails.starttests import python_path

    argv = [name if a == "{test}" else a for a in cmd]
    try:
        with fresh_python(dict(os.environ, PYTHONPATH=python_path(
                where, argv[0])), where=where) as env:
            r = captured(argv, subprocess.run, cwd=str(where), env=env,
                         timeout=timeout)
    except subprocess.TimeoutExpired:
        return "could not run (timed out)"
    except OSError as e:
        return "could not run (" + type(e).__name__ + ")"
    if r.returncode == 1:
        missed = unreached(where, (r.stdout or "") + "\n" + (r.stderr or ""))
        return "could not run (exit 1, it does not reach " + missed + ", which" \
            " the project has)" if missed else "red"
    if r.returncode == 2:
        # on the start commit a check that imports the name the request adds
        # cannot collect; it counts only beside a pass on the place now
        return COLLECT
    if r.returncode == 0:
        from agentweft.guardrails.gates.command_gate import no_test_ran

        why = no_test_ran(argv, (r.stdout or "") + "\n" + (r.stderr or ""))
        return "could not run (exit 0, " + why + ")" if why else "green"
    return "could not run (exit " + str(r.returncode) + ")"


def unreached(where, printed):
    """-> the first module a check's output says is missing though `where`
    has it, "" for none: a check that looks for the project from the wrong
    folder says nothing of the project. one `where` does not have is the
    product's to add, and the check that misses it is red."""
    for name in NO_MODULE.findall(printed):
        rel = Path(*name.strip(".").split("."))
        for root in (Path(where), Path(where) / "src"):
            if (root / rel).is_dir() or (root / rel).with_suffix(
                    ".py").is_file():
                return name.strip(".")
    return ""


def names(taken, where):
    """-> a free file name in `where` for each check, in order."""
    out, k = [], 0
    for _ in taken:
        k += 1
        while (Path(where) / FILE.format(k)).exists():
            k += 1
        out.append(FILE.format(k))
    return out


def lay_now(place, there):
    """write into the checkout's place `there` every file of `place` as it
    is now that git does not ignore, and remove what the run deleted."""
    from agentweft.guardrails import worktree

    listed_now = worktree._git(place, "ls-files", "-z", "-co",
                               "--exclude-standard")
    for rel in filter(None, listed_now.split("\0")):
        src = Path(place) / rel
        if src.is_file():
            target = Path(there) / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(src.read_bytes())
    # a file the run removed with git, or whose removal it committed, is not
    # in the place's index, so `ls-files -d` does not name it
    gone = worktree._git(place, "ls-files", "-z", "-d").split("\0")
    here = set(listed_now.split("\0")) - set(gone)
    had = worktree._git(there, "ls-files", "-z")
    for rel in filter(None, had.split("\0")):
        target = Path(there) / rel
        if rel not in here and target.is_file() \
                and not (Path(place) / rel).exists():
            target.unlink()


def side(start, cmd, taken, now, timeout, found=False):
    """-> [the outcome of each check] in a checkout of the start commit; with
    `found`, the place as the run found it (its uncommitted work laid over
    the commit); with `now`, the place as it is now laid over it."""
    from agentweft.guardrails import worktree

    with worktree.temporary(start.root, start.start) as tree:
        if found:
            start.lay_out(tree, [])
        there = start.place_in(tree)
        if now:
            lay_now(start.place, there)
        files = names(taken, there)
        for f, (_, body) in zip(files, taken):
            (there / f).write_text(body, encoding="utf-8")
        said = [outcome(cmd, f, there, timeout) for f in files]
    return ["could not run (exit 2)" if now and s == COLLECT else s
            for s in said]


def check(run, fm, page, timeout=120):
    """-> the acceptance Result of the answer `page`: n of m met, or not
    run with why."""
    request = getattr(run, "task_text", None) or ""
    taken, left, refused = count(page, request)
    total = len(taken) + len(left)
    if not total:
        return not_run("no requested item counted: no ITEM quoted the request"
                       " with a check, and it has no numbered or bulleted"
                       " line that asks for one")
    why = unready(run, fm)
    if why:
        return not_run(why)
    cmd, start = command(fm), run.start
    try:
        before = side(start, cmd, taken, False, timeout) if taken else []
        after_ = side(start, cmd, taken, True, timeout) if taken else []
        flipped = [b in ("red", COLLECT) and a == "green"
                   for b, a in zip(before, after_)]
        found = side(start, cmd, taken, False, timeout, found=True) \
            if any(flipped) and getattr(start, "loose", None) \
            else [None] * len(taken)
    except Exception as e:
        return not_run(type(e).__name__ + ": " + str(e).split("\n")[0])
    return counted(taken, left, refused, before, after_, found, request)


def counted(taken, left, refused, before, after_, found, request=""):
    """-> the Result of the items `taken`, each check's outcome on the start
    commit, now, and on the place as the run found it given in order. an item
    is met by a check red at the start and green now and not met by one green
    at the start and red now; any other check shows nothing of its item,
    which is said as not shown and is no reason to end the run otherwise."""
    total = len(taken) + len(left)
    met, held, missed, unshown = [], [], [], []
    for (quote, _), b, a, f in zip(taken, before, after_, found):
        said = '"' + quote + '" (start ' + b + ", now " + a + ")"
        if b in ("red", COLLECT) and a == "green":
            (held if f == "green" else met).append(quote)
        elif b == "green" and a == "red":
            missed.append(said)
        elif a.startswith(UNRUN) or b.startswith(UNRUN):
            unshown.append(said + " the check could not run")
        else:
            unshown.append(said + " the check did not separate the start from"
                           " the end")
    said = (str(len(met)) + " of " + str(total) + " requested items met by a"
            " check red on the start commit and green now")
    parts = [said]
    if met:
        parts.append("met: " + "; ".join('"' + q + '"' for q in met))
    if held:
        parts.append(HELD + ": " + "; ".join('"' + q + '"' for q in held)
                     + " (green on the place as the run found it)")
    if missed:
        parts.append("not met: " + "; ".join(missed))
    if unshown:
        parts.append("not shown: " + "; ".join(unshown))
    if left:
        parts.append("not claimed: " + "; ".join(left))
    if standing(request):
        parts.append("standing lines, not counted: "
                     + "; ".join(standing(request)))
    if refused:
        parts.append("ITEM lines not taken: " + "; ".join(
            '"' + q + '" (' + why + ")" for q, why in refused))
    out = Result(GATE, True, ". ".join(parts), issue=(
        "could not show " + str(len(unshown)) + " of " + str(total)
        + " requested items" if unshown else ""))
    if missed or left:
        out.would = [GATE + ": " + DONE_IN_PART + str(len(met)) + " of "
                     + str(total) + " requested items met"]
    return out


def not_run(why):
    return Result(GATE, True, NOT_RUN + why, skipped=True,
                  issue="checks not counted: " + why)


def answers(run):
    """-> [(the question, the answer, its stamp)] (`summary.answers_given`) of
    what the operator answered in this run. left out: a hand-back and the
    lead's pick under it, and a `request:` answer, whose words are in the
    request already."""
    from . import manifest, summary

    folder = getattr(getattr(run, "record", None), "folder", None)
    if folder is None:
        return []
    request = getattr(run, "task_text", None) or ""
    given = [d for d in run.decided() if not ruling.picked(d)
             and not ruling.handed_back(ruling.answered(d))
             and not (ruling.kind_of(ruling.answered(d)) == ruling.REQUEST
                      and ruling.AMENDED in request)]
    return summary.answers_given(given, [
        {"run": leg.name} for leg in manifest.legs(folder)[0]], folder.name)


def prompt(run):
    """-> what the call is sent: the flow's own words with the spec as the
    run found it, then the request. in a run the operator answered, the
    answers after it, and in the spec each line changed where an answer lets
    it as it is now, the old words under it (`ruledspec.as_ruled`): the only
    words of a step it holds. no brief."""
    from . import prompts, ruledspec

    ruled = answers(run)
    text = prompts.flow_path(run.flow, STEP).read_text(encoding="utf-8")
    text = prompts.fill(text, prompts.spec_of(
        text, run.start, ruledspec.as_ruled(run) if ruled else None))
    return (text.rstrip("\n") + "\n\n" + REQUEST_HEAD + "\n\n"
            + (getattr(run, "task_text", None) or "").rstrip("\n") + "\n"
            + ("\n" + ANSWERS_HEAD + "\n\n" + "".join(
                "- asked: " + q + "\n  answered: " + a + "\n"
                for q, a, _ in ruled) if ruled else ""))


def ask(run, text, used):
    return run.ask(text, STEP, used)


def after(run, trail, fm):
    """make the call and count, after the last step of a run that got
    through; -> the Result, written on its own line of `trail` when there is
    one. nothing it does or raises reaches the run's outcome."""
    try:
        return asked(run, trail, fm)
    except (Exception, KeyboardInterrupt) as e:
        print("acceptance checks failed, the run's outcome stands: "
              + type(e).__name__ + ": " + str(e))
        return None


def asked(run, trail, fm):
    from agentweft.guardrails.budget import REACHED
    from agentweft.providers import connectors

    from . import trace
    from .engine import Answer
    from .errors import Fatal, Outage

    used = run.by_step.get(STEP, run.provider)
    tried = trace.Attempt()
    said, why, failed, called = "", unready(run, fm), False, False
    if not why:
        waits = run.budget.ahead()
        if waits and waits[0] == REACHED:
            why = "the call cap leaves no call for it: " + waits[1]
    if not why:
        text = prompt(run)
        used.at(STEP, None)
        if hasattr(run, "read_auth"):
            run.read_auth(used)
        tried.effort = run.effort_for(STEP, used)
        used.going = tried.effort["base"] and tried.effort["asked"]
        print("started " + STEP)
        called = True
        try:
            answer = tried.answered(ask(run, text, used))
            said = answer[0]
            if not answer[1]:
                run.charge(text, answer, connectors.label(used),
                           used.asks_for())
        except (Outage, Fatal) as e:
            run.charge(text, tried.answered(Answer("", False, e.replies,
                                                   e.retries)),
                       connectors.label(used), used.asks_for())
            why, failed = type(e).__name__ + ": " + str(e), True
        except Exception as e:
            why, failed = type(e).__name__ + ": " + str(e), True
        if not said and not why:
            why, failed = "nothing came out of " + STEP, True
    began = time.monotonic()
    found = not_run(why) if why else check(run, fm, said)
    found.seconds, found.began = time.monotonic() - began, began
    print("  " + repr(found))
    if trail is not None:
        entry = trail.open(STEP, [tried] if called else [], used, None,
                           output=said or None, calls=None if called else 0)
        entry.gates = [found]
        trail.close(entry, "failed" if failed else "ok", why=why or None,
                    planned=False)
    return found


def counted_nothing(found):
    """-> the head's words for a count the flow asks for and that was not
    made, with why, "" for one that was or a flow that asks for none."""
    if found is None or not found.skipped:
        return ""
    return GATE + ": " + " ".join(found.detail.removeprefix(NOT_RUN).split())


def on_record(found):
    """-> the lines of the full record for the Result `found`, the count
    observed only; [] for one not made, which the head's count of gates says
    (`counted_nothing`). the head says nothing of a count that was made."""
    if found is None or found.skipped:
        return []
    return ["- " + STEP + ": observed only - " + found.detail]
