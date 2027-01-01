"""what a step's answer has to get past before the run goes on."""
import re
import time
from pathlib import Path

from agentweft.flow.spec import step_id
from agentweft.guardrails import (boundary, police, redact, rulings,
                                  suitegates, testledger)
from agentweft.guardrails import writes as bounds
from agentweft.guardrails.gates.base import OBSERVED, Result, observing
from agentweft.guardrails.gates.redfirst_gate import said_of
from agentweft.guardrails.gates.redtest_gate import as_ids
from agentweft.mcp import context, preflight

from . import (cachelife, commits, leftred, manifest, owntests, ruling, stops,
               undone, wrongtest)
from .handoff import without

NEWLINE = chr(10)
RED_MARKER = "FAILS:"


def shown(step, results, output):
    """-> the lines a later step is told about what this step's gates ran:
    a red test seen failing before the next step began, and each new test
    seen red without the fix and green with it. a gate that ran nothing, or
    failed, shows nothing."""
    out = []
    for r in results:
        if not r.ok:
            continue
        if r.gate == "red-test" and r.detail.startswith("red") \
                and "nothing was run" not in r.detail:
            named = ", ".join(getattr(r, "files", None) or ()) \
                or " ".join(r.ids)
            out.append("- " + step + "'s red-test gate ran "
                       + (named or "the test") + " before any later step"
                       " started, and it failed (" + r.detail + ")")
        if r.gate == "red-first" and r.tests:
            out.append("- " + step + "'s red-first gate ran each new test file"
                       " on the place as it is now; red is as the run saw it"
                       " before the code:" if getattr(r, "files", None) else
                       "- " + step + "'s red-first gate ran each new test on"
                       " the start commit with only the test files changed,"
                       " then on the place as it is now:")
            out.extend("  - " + said_of(t) for t in r.tests)
    return out


def printed(r, proof):
    """-> gate result `r` as the console prints it: a passing red-first
    replay, given the run's red proof `proof`, in the classes the handoff
    counts it by (`summary.red_counts`); any other result as it reads."""
    if r.gate != "red-first" or not r.ok or not r.tests:
        return repr(r)
    from .summary import red_counts

    counted = red_counts({"tests": r.tests}, proof)
    return "PASS red-first - " + counted + "; each test is in gates.md" \
        if counted else repr(r)


def forged_first(run, step, out):
    """-> what `step` did to decisions.md, "" for nothing, put on `out` as a
    failed rulings gate. read before a fence or an empty answer can stop the
    run, so the stop says it too; `check_step` reads it again after."""
    said = getattr(run, "forged", {}).get(step, "")
    if said:
        out.meta["gates"] = [Result(rulings.GATE, False, said)]
        out.meta["ungated"] = False
    return said


def commit_first(run, step, out):
    """-> why the run stops after `step` in a project that takes no commit
    (`Run.committed`), "" when it goes on, put on `out` as a failed commits
    gate. what the step did to decisions.md or a fenced file is said with it.
    the step is never sent back for it: undoing a commit rewrites the repo's
    history, which is the operator's to do."""
    moved = run.committed(step)
    if not moved:
        return ""
    out.meta["gates"] = list(out.meta.get("gates") or []) + [
        Result(commits.GATE, False, moved)]
    out.meta["ungated"] = False
    return "; ".join(s for s in (commits.GATE + ": " + moved,
                                 run.fenced(step),
                                 getattr(run, "forged", {}).get(step)) if s)


def off_task(run, step, folder=None):
    """-> why the run stops off task after `step`, "" when it does not.

    every go the check read since the last step is read here, a lead's that
    answered in between included, so no hit waits for a step that may never
    come. what it found for `step` itself goes on that step's line. in
    shadow every hit is written down the same way, kept for the handoff, and
    the run is never stopped for it.
    """
    found = run.policed_now() if hasattr(run, "policed_now") else []
    # read off the transcript, which no answer's redaction passed: a command
    # quoted here can hold the key the step was handed
    for r in found:
        for h in list(r.hits) + list(getattr(r, "observed", ())):
            h.evidence = redact.redact(h.evidence)
    shadow = getattr(run, "policing", police.OFF) == police.SHADOW
    mine = [r for r in found if r.step == step]
    if mine:
        line = {"hits": sum(len(r.hits) for r in mine),
                "seen": all(r.seen for r in mine),
                "seconds": round(sum(r.seconds for r in mine), 3)}
        if shadow:
            line["mode"] = police.SHADOW
        for h in (h for r in mine for h in getattr(r, "observed", ())):
            line[h.tripwire] = line.get(h.tripwire, 0) + 1
            print("police (observed): " + step + " " + h.tripwire + ": "
                  + h.evidence)
        run.police_lines[step] = line
        if not line["seen"]:
            print("police: " + step + " left no transcript to read, so what"
                  " it did with its tools was not checked")
    if shadow:
        run.shadow_read += sum(1 for r in found if r.seen)
        run.shadow_unread += sum(1 for r in found if not r.seen)
    if hasattr(run, "told_read"):
        run.told_read.extend((r.step, redact.redacted(t)) for r in found
                             for t in getattr(r, "told", ()))
    hit = [r for r in found if r.hits]
    if not hit:
        return ""
    if folder is not None:
        folder.mkdir(parents=True, exist_ok=True)
        manifest.add(folder / police.FILE,
                     "## " + step + NEWLINE + police.as_note(hit))
    if shadow:
        said = police.hit_lines(hit)
        run.shadowed.extend(said)
        for line in said:
            print("police (shadow): " + line)
        return ""
    hits = [h for r in hit for h in r.hits]
    first = hit[0]
    return ("" if first.step == step else first.step + " ") \
        + police.why(hits)


def police_line(run, step):
    return getattr(run, "police_lines", {}).pop(step, None)


def and_forged(why, forged):
    return why + "; " + forged if forged else why


def forged_by(run, step):
    """whether `step` changed decisions.md, and so fails before anything it
    asked or claimed is read."""
    return bool(getattr(run, "forged", {}).get(step))


def held_after_stop(run, left, folder):
    """-> `left` with what the stop's own test run did to decisions.md, put
    on why.md too. those runs are code a step wrote, after its last check."""
    said = run.kept.check(leftred.RAN)
    if not said:
        return left
    manifest.add(folder / "why.md", said + NEWLINE)
    return dict(left, forged=said)


def handed_to(run, step):
    """-> what the steps before `step` in the flow produced in this run."""
    fm = getattr(run, "fm", None)
    produced = getattr(run, "produced", None) or {}
    order = [step_id(s) for s in fm.steps] if fm is not None else []
    if step not in order:
        return []
    return [produced[k] for k in order[:order.index(step)] if produced.get(k)]


def since(began):
    return round(time.monotonic() - began, 3)


def clocked(gate, text):
    """-> what `gate` said of text, with the seconds it took."""
    began = time.monotonic()
    r = gate(text)
    return timed(r, began)


MATCHED = re.compile(r"the fact says \d+: (.+?):(\d+):(.*)$", re.S)


def breach_at(c):
    """-> (file, line number, the line) a broken check matched, read from
    what it said, None when it matched no line (a line the fact expects is
    gone)."""
    m = MATCHED.search((c or {}).get("said") or "")
    return (m.group(1), int(m.group(2)), m.group(3)) if m else None


def breach_writes(c):
    """-> what a step writes to own a broken check's file: `tests` for a test
    file, else `product`; the fact's scope stands in when no line matched."""
    from agentweft.guardrails.snapshot import is_test

    at = breach_at(c)
    path = at[0] if at else ((c or {}).get("scope") or [""])[0]
    return "tests" if is_test(path) else "product"


def breach_brief(run, step):
    """-> what `step` is handed of each fact the run's own check read broken
    last, in files the step writes (`writes: product` for code, `writes:
    tests` for a test file), "" for none: fix it in a few lines, or say why
    not; the head lists it until a check holds or a ticket carries it."""
    breaches = getattr(run, "breaches", None) or {}
    writes = getattr(run, "writes_for", None)
    if not breaches or writes is None:
        return ""
    mine = [c for _, c in sorted(breaches.items())
            if writes(step) and writes(step) == breach_writes(c)]
    if not mine:
        return ""
    kept = getattr(run, "handed_in", None)
    if kept is None:
        kept = run.handed_in = {}
    for c in mine:
        kept.setdefault(c["fact"], dict(c, to=step))
    lines = []
    for c in mine:
        at = breach_at(c)
        lines.append("- " + c["fact"] + " on " + ", ".join(c.get("scope")
                                                            or []) + ": "
                     + c.get("claim", "") + "; `" + c.get("check", "") + "`"
                     + (" matched " + at[0] + ":" + str(at[1]) + ":"
                        + at[2] if at else " - " + c.get("said", "")))
    return ("\n\nA CONVENTION THE RUN'S OWN CHECK READS BROKEN, in files this"
            " step writes:\n" + NEWLINE.join(lines) + "\n\nfix each so its"
            " check holds, in this go, when it takes a few lines of the file"
            " named; when it is not this run's to fix, leave it and say why on"
            " a DOUBTS line. until its check holds or a ticket on that file"
            " carries it, the handoff's head lists it for the operator.\n")


def handed_at(c):
    """-> `<file>:<line>` the check of a handed fact matched, "" for none."""
    at = breach_at(c)
    return at[0] + ":" + str(at[1]) if at else ""


def reviews(run, step):
    try:
        return run.role_for(step) == "reviewer"
    except (AttributeError, KeyError):
        return False


def handed_brief(run, step):
    """-> what `step` is handed of the fixes the runner handed in this run
    (`breach_brief` keeps them on `run.handed_in`), "" for none: a reviewer
    gets each as in the run's scope, and a step that writes a fact's files
    gets the strike of a reviewer's redo naming it (`struck_of`)."""
    kept = getattr(run, "handed_in", None) or {}
    if not kept:
        return ""
    if reviews(run, step):
        lines = ["- " + c["fact"] + " on " + ", ".join(c.get("scope") or [])
                 + ": " + c.get("claim", "") + (", matched at " + handed_at(c)
                                                if handed_at(c) else "")
                 + ", handed to " + c["to"] for _, c in sorted(kept.items())]
        return ("\n\nWHAT THE RUNNER HANDED IN TO FIX, in this run's scope:"
                " a convention the run's own check read broken, handed to the"
                " step that writes its file:\n" + NEWLINE.join(lines)
                + "\n\na change that makes one of these hold is this run's"
                " work, not a change the feature does not need. a redo that"
                " names one leaves the step the work goes back to told to"
                " keep that fix.\n")
    struck = getattr(run, "struck", None) or {}
    writes = getattr(run, "writes_for", None)
    mine = [(kept[f], by) for f, by in sorted(struck.items())
            if f in kept and writes is not None and writes(step)
            and writes(step) == breach_writes(kept[f])]
    if not mine:
        return ""
    return "".join("\n\nSTRUCK BY THE RUNNER: " + names_said(
        by, c["fact"], handed_at(c), "you") + ", and work on the rest of what "
        + by + " found.\n" for c, by in mine)


def names_said(by, fact, at, to):
    """-> what is known of a redo naming a fix the runner handed in: that it
    names it, never what it asked of it."""
    return (by + "'s redo names the handed fix " + fact
            + (" at " + at if at else "") + ", which the runner handed "
            + to + " to fix: keep that fix")


def struck_of(run, step, output):
    """-> [{fact, at, to}] for each fix the runner handed in (`handed_in`)
    that a reviewer's redo names, by its fact id (case folded) or by the line
    its check matched (either separator, a leading `./`): the step the work
    goes back to is told to keep it. a page that is not a reviewer's redo
    strikes nothing and clears the strike before it."""
    from .config import verdict

    kept = getattr(run, "handed_in", None) or {}
    redo = verdict(output or "", asked=True) == "redo"
    if not kept or not reviews(run, step):
        return []
    run.struck = {}
    if not redo:
        return []
    flat = (output or "").replace("\\", "/").replace("./", "/")
    out = []
    for fact, c in sorted(kept.items()):
        at = handed_at(c)
        if re.search(r"(?<![\w-])" + re.escape(fact) + r"(?![\w-])", flat,
                     re.I) or \
                (at and re.search(r"(?<![\w./-])/?" + re.escape(at)
                                  + r"(?!\d)", flat)):
            run.struck[fact] = step
            out.append({"fact": fact, "at": at, "to": c["to"]})
    return out


AS_FOUND = "red as found: "


def as_found(run, result):
    """-> `result`, or a pass in its place when it is a failed command gate
    whose own output named every red it counted (`failing`) and each of
    them was red when the run started (`Run.red_at_start`): the red is not
    the step's, and the pass lists each one. a fail the gate caused, one
    on the host, or one with any red the run did not find red stays a
    fail."""
    check = getattr(run, "red_at_start", None)
    named = getattr(result, "failing", None)
    if result.ok or result.gate != "command" or not named or result.broke \
            or result.host or result.issue or check is None \
            or not check(named):
        return result
    out = Result(result.gate, True, result.detail.partition(":")[0] + ", "
                 + AS_FOUND + ", ".join(named)
                 + " (each red when the run started)")
    out.seconds, out.began = result.seconds, result.began
    return out


def timed(result, began):
    """-> `result`, a check the runner made itself, with the seconds since
    `began`, so it has its line in gates.jsonl like any gate."""
    result.seconds = since(began)
    result.began = began
    return result


def cited_past_end(run, out, looked=True):
    """-> each `<file>:<lines>` the step's block names past the end of the
    file as the step left it (`summary.past_end`), [] for none. the loop
    reads it as soon as the step answers too, so a step that asks, parks or
    stops on a conflict before `check_step` is flagged as well, and so is
    the lead's go at a question. `looked` is whether the place was looked at
    right before this go (`Run.look`); the lead's go comes after the step
    that asked, so whether it changed a file is not known."""
    from .handoff import parse
    from .summary import past_end

    block = getattr(out, "block", None)
    return past_end(block if isinstance(block, dict) else parse(
        out.output or ""), getattr(run, "workdir", None),
        getattr(run, "changed_in_step", None) if looked else None)


def check_step(run, route, step, out, run_dir=None):
    """what a step has to get past once it has produced something.

    -> (the gate that failed, why the router will not go on), either of them
    "" when it did not happen. the results are written down when there is a
    run to write them into; a scored run has nowhere to write and still has to
    be stopped by them.

    a step that declares no gates gets a `no gates` line of its own, so the
    record tells a step that had none from one that passed them.

    the gates read the answer without its HANDOFF block: the block is the
    step's account of the work, and a length cap or a pattern is about the
    work.

    the check of each fact whose scope the step changed runs here too, its
    lines put on `out.meta["conformance"]`; with `conformance: fail` a
    broken one is a failed gate.

    each `<file>:<lines>` the step's block names past the end of the file
    as the step left it goes on `out.meta["past_end"]` (`cited_past_end`),
    read before any gate runs code in the place.
    """
    found = cited_past_end(run, out)
    if found:
        out.meta["past_end"] = found
    # read as `wrongtest.judge` read it, before a gate runs code that may
    # write into the place
    loose = wrongtest.unchecked(out.output, run)
    held = getattr(run, "held", lambda g, s: g.run)
    if getattr(run, "suites", None):
        run.ledger.at(testledger.STEP, step)
    results = [observing(g, as_found(run, cachelife.noted(run, g, clocked(
        held(g, step), without(out.output))))) for g in run.gates_for(step)]
    order = getattr(run, "order", None)
    if order is not None:
        began = time.monotonic()
        unruled = getattr(run, "spec_unruled", None)
        moved = order.after(step, run.writes_for(step),
                            ruled=(lambda: not unruled()) if unruled else None,
                            opened=getattr(run, "spec_opened", None))
        if moved:
            results.insert(0, timed(Result(bounds.NAME, False, moved), began))
    workdir, start = getattr(run, "workdir", "."), getattr(run, "start", None)
    covered = getattr(run, "spec_line_covered", None)
    began = time.monotonic()
    wrong = [w for w in (ruling.misquoted(out.output, workdir, start),
                         wrongtest.misquoted(
                             out.output, workdir, start, covered,
                             lambda spec: wrongtest.answer(run, spec)),
                         wrongtest.away(out.output, workdir), loose) if w]
    if wrong:
        results.insert(0, timed(Result("quote", False, "; ".join(wrong)),
                                began))
    began = time.monotonic()
    said = ruling.conflict_of(out.output, workdir, start,
                              handed=handed_to(run, step), ruled=covered,
                              held=getattr(run, "spec_line_held", None))
    if said and said[1]:
        results.insert(0, timed(Result("conflict", False, said[1]), began))
    forged = getattr(run, "forged", {}).pop(step, "")
    if forged:
        results.insert(0, Result(rulings.GATE, False, forged))
    guarded = getattr(run, "spec_held", None)
    if guarded is not None:
        began = time.monotonic()
        line, spec_asks = guarded(step, all(r.ok for r in results))
        if line is not None:
            results.append(timed(line, began))
        if spec_asks:
            out.meta["spec_ruling"] = spec_asks
    kept = getattr(run, "tests_held", None)
    if kept is not None:
        ok = all(r.ok for r in results)
        tries = getattr(route, "gate_tries", None)
        last = ok and tries is not None and \
            tries.get(step, 0) >= route.gate_cap(step)
        began = time.monotonic()
        line, test_asks = kept(step, last, out.output, ok=ok)
        if line is not None:
            results.append(timed(line, began))
        if test_asks and "spec_ruling" not in out.meta:
            out.meta["test_ruling"] = test_asks
    replayed = getattr(run, "replayed", None)
    if replayed is not None and all(r.ok for r in results):
        began = time.monotonic()
        line, held = replayed(step, out.output)
        if line is not None:
            results.append(timed(line, began))
        if held:
            out.meta["conflict"] = held
    if getattr(run, "suites", None) and run.writes_for(step) == "product" \
            and all(r.ok for r in results) and not any(
                k in out.meta for k in ("spec_ruling", "test_ruling",
                                        "conflict")):
        began = time.monotonic()
        line = suitegates.at_end(run, step)
        if line is not None:
            results.append(timed(line, began))
    if getattr(run, "suites", None):
        owntests.keep(run)
    conformed = getattr(run, "conformed", None)
    if callable(conformed):
        began = time.monotonic()
        lines, gate = conformed(step)
        if lines:
            out.meta["conformance"] = lines
        if gate is not None:
            results.append(timed(gate, began))
    kept = getattr(run, "kept", None)
    began = time.monotonic()
    # a gate runs code the step wrote, so a write it makes is the step's,
    # not the next one's
    ran = kept.check(step, ", in the code its gates ran") \
        if kept is not None else ""
    if ran:
        results.insert(0, timed(Result(rulings.GATE, False, ran), began))
    out.meta["gates"] = results
    out.meta["ungated"] = not results
    ids = [r.named for r in results if r.ok and r.named]
    if ids:
        named = suitegates.on_files(out.output, ids[0]) \
            if getattr(run, "suites", None) else as_ids(out.output, ids[0])
        if run_dir is not None and named != out.output and \
                (Path(run_dir) / step).is_file():
            # a later leg reads the step back from this file and holds it to
            # the digest of what was handed on, which is this text
            manifest.put(Path(run_dir) / step, named)
        out.output = named
        if isinstance(getattr(run, "produced", None), dict) \
                and step in run.produced:
            run.produced[step] = out.output
    proof = getattr(getattr(run, "order", None), "proof", None)
    for r in results:
        print("  " + printed(r, proof))
    if isinstance(getattr(run, "proven", None), dict):
        run.proven[step] = shown(step, results, out.output)
    if run_dir is not None:
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest.add(run_dir / "gates.md", NEWLINE.join(
            ["## " + step] + ([repr(r) for r in results] or ["no gates"])
            + [""]))
    failed = [r for r in results if not r.ok]
    if failed:
        return failed[0].gate, ""
    if order is not None and \
            getattr(route, "must", {}).get(step) == RED_MARKER and (
                order.skip or suitegates.rewrites(order, out.output, workdir)):
        return "", route.unread(step, out) or ""
    return "", route.gate(step, out) or ""


def proof_seen(run, step, folder=None):
    """-> the observed `red-proof` Result for a passed step that writes
    product and leaves the run's red proof on a test that is not as it was
    proved (`undone.unproved`), None for none. printed, and kept in
    `folder`/gates.md. a read that raises is printed and stops nothing: the
    end of the run reads it again."""
    if run.writes_for(step) != "product":
        return None
    began = time.monotonic()
    try:
        would = undone.unproved(run, step)
    except Exception as e:
        print("the red proof was not read after " + step + ": "
              + type(e).__name__ + ": " + " ".join(str(e).split()))
        return None
    if not would:
        return None
    r = timed(Result(undone.GATE, True, OBSERVED + "; ".join(
        w[len(undone.GATE) + 2:] for w in would), skipped=True), began)
    r.would = would
    print("  " + repr(r))
    if folder is not None:
        manifest.add(Path(folder) / "gates.md",
                     "## " + step + NEWLINE + repr(r) + NEWLINE)
    return r


def proof_at_end(run, trail, at):
    """-> what `undone.unproved` says of the run's red proof as the run
    ends, written as a `red-proof` line with no seq on `trail`'s gates.jsonl
    when it says anything."""
    would = undone.unproved(run, at)
    if would and trail is not None:
        trail.timed(undone.GATE, at, None, True, would=would)
    return would


def outage_why(e):
    return ("limit reached, resets " + e.resets + "; the provider said: "
            + e.detail)


def gate_why(results):
    """-> the first failed gate, and what it said."""
    for r in results:
        if not r.ok:
            return r.gate + (": " + r.detail if r.detail else " failed")
    return "a gate failed"


def gate_told(results):
    """-> the end of a step's next prompt, once a gate has sent it back."""
    return ("\n\nyour last answer failed a gate, so this step runs again. the"
            " gate said:\n\n" + gate_why(results) + NEWLINE)


def sent_back_times(route, step):
    """-> how often a failed gate already sent the step back, for the why."""
    n = route.gate_tries.get(step, 0)
    cap = " (send_backs: " + str(route.gate_cap(step)) + ")"
    if not n:
        return "; " + step + " was not sent back" + cap
    return "; " + step + " was sent back " + times(n) + " already" + cap


def times(n):
    return str(n) + " time" + ("" if n == 1 else "s")


def nothing_why(step, entry):
    """-> what the provider said about the goes that came back empty."""
    said = [r.detail for a in entry.attempts for r in a.replies
            if not r and r.detail]
    goes = sum(len(a.replies) for a in entry.attempts)
    out = "nothing came out of " + step
    if said:
        out = out + " in " + str(goes) + (" go" if goes == 1 else " goes") \
            + "; the provider said: " + said[-1]
    return out


def risk_map(run, fm, step):
    """-> (what the step's prompt gains, the risk map text): the planner of
    a flow with `context` fetches the map and is handed it; every other step
    gains nothing and leaves the map as it was (None)."""
    if step != "planner.md" or not fm.get("context"):
        return "", None
    text, why = context.risk_map(fm.get("context"), where=run.workdir)
    if why:
        print("no risk map: " + why)
    run.ranking = text
    return context.as_prompt(text), text


def sized_change(run):
    """-> `preflight.size` of what the run changed since it started, read
    from git: each file's added lines and how many it took out, a new file
    whole, the run's own records and the files dirty before it left out. the
    risk map the planner was handed is the blast radius."""
    files = added_since_start(run)
    if files is None:
        got = preflight.size(None)
        got["why"] = ["the place is not a git work tree with a commit to"
                      " read the change from"]
        return got
    return preflight.size([(p, [t for _, t in a], d)
                           for p, (a, d) in sorted(files.items())],
                          getattr(run, "ranking", None))


SIZED = "size"
LEFT_OUT = "left out"


def reviewers_on(run, fm, step, sizing):
    """-> (SIZED, the size line) before a flow's first reviewer when it has
    `small_reviewers`, the change sized then; (LEFT_OUT, why) for a reviewer
    past the ones it runs on a change sized small, which is left out; else
    None. `sizing` keeps the size from the first reviewer to the rest."""
    from agentweft.flow.spec import REVIEWER

    small = fm.get("small_reviewers")
    reviewing = [s.get("prompt") for s in fm.get("steps") or []
                 if isinstance(s, dict) and s.get("role") == REVIEWER]
    if small is None or step not in reviewing:
        return None
    if reviewing.index(step) == 0:
        sizing["now"] = sized_change(run)
        return SIZED, preflight.size_line(sizing["now"])
    if reviewing.index(step) >= small and (
            sizing.get("now") or {}).get("size") == preflight.SMALL:
        return LEFT_OUT, ("left out " + step + ": the change sized small, and"
                          " the flow runs " + str(small) + " reviewer"
                          + ("" if small == 1 else "s") + " on a small one")
    return None


def added_since_start(run):
    """-> {path from the top of the repo: ([(line number, line)] added, how
    many taken out)} for what the run changed since it started, read from
    git, a new file whole; the run's own records and the files dirty before
    it left out. None outside a git work tree with a commit to start from."""
    from .summary import _porcelain

    tree = run.tree
    if not tree.git or not tree.start:
        return None
    files = changed_lines(run.workdir, tree.start)
    for code, rel in _porcelain(run.workdir):
        if code == "??":
            try:
                text = (tree.root / rel).read_text(encoding="utf-8",
                                                   errors="replace")
            except OSError:
                continue
            files[rel] = [list(enumerate(text.splitlines(), 1)), 0]
    own = _own_records(run)
    return dict((p, (a, d)) for p, (a, d) in files.items()
                if p not in tree.dirty
                and not any(p == o or p.startswith(o + "/") for o in own))


def changed_lines(place, since):
    """-> `diffed` of what git says changed in `place` since the commit
    `since`. a file git is told not to diff has no line in it, but for a
    manifest: a lock file is often marked so, and its change reaches
    everything."""
    from .summary import _diff

    files = diffed(_diff(place, "--unified=0", "--no-renames", since, "--",
                         "."))
    names = _diff(place, "--name-only", "-z", "--no-renames", since, "--",
                  ".") or ""
    hidden = [n for n in names.split("\0")
              if n and n not in files and preflight.manifest(n)]
    if hidden:
        files.update(diffed(_diff(
            place, "--unified=0", "--no-renames", "--text", since, "--",
            *[":(top,literal)" + n for n in hidden])))
    return files


def diffed(text):
    """-> {path: [[(line number, line)] added, how many taken out]} read
    off a `git diff --unified=0`."""
    from .summary import diff_lines, hunk_of

    files, number = {}, 0
    for path, line in diff_lines(text):
        files.setdefault(path, [[], 0])
        if line[:1] == "@":
            number = hunk_of(line)[1]
        elif line[:1] == "+":
            files[path][0].append((number, line[1:]))
            number += 1
        elif line:
            files[path][1] += 1
    return files


def unwired_lines(run):
    """-> the handoff's lines on each def or class the run added to product
    python that nothing in the product calls (`unwired.py`), each with the
    steps that wrote its file; [] outside git."""
    from agentweft.guardrails.snapshot import is_test

    from . import unwired
    from .summary import _git

    files = added_since_start(run)
    added = dict((p, a) for p, (a, _) in (files or {}).items()
                 if p.endswith(".py") and not is_test(p))
    if not added:
        return []
    own = _own_records(run)
    product, tests = {}, {}
    for rel in (_git(run.workdir, "-c", "core.quotepath=false", "ls-files",
                     "--cached", "--others", "--exclude-standard",
                     "--full-name", "--", ".") or "").split("\n"):
        rel = rel.strip()
        if not rel.endswith(".py") or any(rel == o or rel.startswith(o + "/")
                                          for o in own):
            continue
        try:
            text = (run.tree.root / rel).read_text(encoding="utf-8",
                                                   errors="replace")
        except OSError:
            continue
        (tests if is_test(rel) else product)[rel] = text
    return unwired.lines(unwired.found(added, product, tests),
                         getattr(run, "code_by", {}))


def _own_records(run):
    """-> the run's own record folders as paths from the top of the repo."""
    from pathlib import Path

    from . import state

    out = []
    for where in (state.RUNS,):
        try:
            out.append(Path(where).resolve().relative_to(
                run.tree.root.resolve()).as_posix())
        except (ValueError, OSError):
            continue
    return out


def preflight_before(run, fm, step, handed, risk_text, cleared=None):
    """the preflight on what `step` is handed, before it runs.

    -> (stop, unchecked, allowed). `stop` is None for a step that runs, else
    (cause, why, path): parked for a person, or refused on `path`, the
    hottest file. `unchecked` is whether there was no ranking to check
    against; `allowed` the hot files a person already let through, for a
    step the run was carried on at (`cleared`)."""
    pre = run.preflight_for(step)
    # the planner is the step that fetches the map, so before it runs there
    # is no ranking yet to read its handed text against
    if not pre or (step == "planner.md" and fm.get("context")):
        return None, False, set()
    threshold = float(pre.get("threshold", preflight.DEFAULT_THRESHOLD))
    ahead = preflight.check(handed, risk_text, threshold=threshold)
    mode = pre.get("mode", "flag")
    if ahead is None:
        if step != cleared:
            print("preflight: " + preflight.NO_RANKING + ", " + step
                  + " not checked")
            if mode in ("park", "refuse"):
                return (stops.PARKED, step + " was not checked: "
                        + preflight.NO_RANKING, None), True, set()
        return None, True, set()
    if ahead and step == cleared:
        return None, False, set(p for p, _ in ahead)
    if ahead:
        print("preflight: " + step + " was handed " + str(len(ahead))
              + " hot file(s)")
        for path, score in ahead:
            print("  " + path + "  " + str(score))
        if mode == "refuse":
            return (stops.REFUSED, "hot blast radius: "
                    + ", ".join(p for p, _ in ahead), ahead[0][0]), False, \
                set()
        if mode == "park":
            return (stops.PARKED, step + " was handed "
                    + ", ".join(p + " (" + str(s) + ")" for p, s in ahead)
                    + ", at or above the " + str(threshold)
                    + " the risk map counts as hot, and was parked before"
                    " it ran", None), False, set()
    return None, False, set()


def preflight_after(run, step, output, risk_text, unchecked, allowed):
    """the preflight on what `step` answered. -> None for a run that goes
    on, else (cause, why, path) as `preflight_before` says."""
    pre = run.preflight_for(step)
    if not pre:
        return None
    hot = preflight.check(output, risk_text, threshold=float(pre.get(
        "threshold", preflight.DEFAULT_THRESHOLD)))
    mode = pre.get("mode", "flag")
    if hot is None and not unchecked:
        print("preflight: " + preflight.NO_RANKING + ", " + step
              + " not checked")
        if mode in ("park", "refuse"):
            return (stops.PARKED, step + " was not checked: "
                    + preflight.NO_RANKING, None)
    elif hot:
        print("preflight: " + str(len(hot)) + " hot file(s) in that step")
        for path, score in hot:
            print("  " + path + "  " + str(score))
        fresh = [h for h in hot if h[0] not in allowed]
        if fresh and mode == "refuse":
            return (stops.REFUSED, "hot blast radius: "
                    + ", ".join(p for p, _ in fresh), fresh[0][0])
        if fresh and mode == "park":
            return (stops.PARKED, step + " touches " + ", ".join(
                p + " (" + str(s) + ")" for p, s in fresh)
                + ", at or above the " + str(pre.get(
                    "threshold", preflight.DEFAULT_THRESHOLD))
                + " the risk map counts as hot", None)
    return None


def boundary_note(run, step, output, folder):
    """what came back that the step was not granted, printed and kept in
    `folder`/boundary.md beside the gate results. it never stops the run:
    nothing here was in the path of what it reports."""
    crossed = boundary.check(output, run.grant_for(step))
    if not crossed:
        return
    print("boundary: " + step + " came back with " + str(len(crossed))
          + " thing(s) it was not granted")
    for mark, line in crossed:
        print("  " + mark.what + "  " + line[:60])
    if folder is None:
        return
    folder.mkdir(parents=True, exist_ok=True)
    manifest.add(folder / "boundary.md",
                 "## " + step + "\n" + boundary.as_note(crossed))
