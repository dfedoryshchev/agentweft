"""the step loop of a run a person started, and every way it stops."""
import sys
import time
import traceback
from pathlib import Path

from agentweft.flow.spec import REVIEWER, parks_on_fallback
from agentweft.guardrails import (baseline, briefing, police, redorder,
                                  signoff, skips, snapshot, suites)
from agentweft.guardrails.budget import CAP, REACHING
from agentweft.guardrails import blocks, sacrifice
from agentweft.guardrails import testledger
from agentweft.guardrails.gates.base import machines
from agentweft.orchestrate import decisions, park

from .handoff import EMPTY, Handoff
from . import investigate
from . import (besides, chain, commits, consult, fate, lead, leftred, manifest,
               prompts, resume, retro, ruledspec, ruling, sentback, tickets,
               upkeep, warm)
from . import ending
from . import owntests
from .config import config
from .errors import disk_full
from . import state
from . import stopping
from . import stops
from . import summary
from . import task
from . import trace
from . import worktrees
from . import (acceptance, front, mutation, selection, underway, undone,
               wouldpass, wrongtest)
from .asking import (CAP_AGAIN, CAP_THROUGH, OBSERVE, PARK, RUNNER,
                     asked_file, assumed_answer, cap_given,
                     cap_once, cap_pass, finding_pass,
                     goes_on, in_request, keep_state, lead_asks, lead_decides,
                     lead_hold, lead_parks, lead_pass, lead_seen,
                     leave_beside, no_lead_asks,
                     no_lead_hold, no_lead_seen, own_fixes,
                     placed_findings, planned_breaches, reader, red_first_held,
                     rides, seen_red, sibling_proved, sibling_unfixed,
                     spec_doubts,
                     test_writer, tests_now, to_lead, touched_cites,
                     worked_then_asked, writes_product)
from .ending import (FLAG_OF, cap_of, finish, passes, remember,
                     resume_command, show, write_index)
from .fanout import run_fanout
from .laps import Laps
from .gating import (NEWLINE, and_forged, boundary_note, check_step,
                     cited_past_end, commit_first, forged_by, forged_first,
                     gate_told, gate_why, held_after_stop, names_said,
                     nothing_why, off_task, outage_why, police_line, preflight_after, preflight_before,
                     proof_at_end, proof_seen, risk_map, reviewers_on, sent_back_times, since, SIZED, struck_of,
                     times, unwired_lines)


SIBLING_CHECK = "the runner's check of the sibling test, after "
SIBLING_END = "the runner's check at the end of the run, after "
LEFT_RED = "the tests the stop left red"
NOT_RUN = "not run: the run was asked to stop"
CHANGED_AFTER = "the cited lines changed after a finding"
BLOCKED_WHY = ("the provider's own settings blocked the prompt before the"
               " model ran, so the step was not sent back: ")


def roles_of(run, todo):
    out = {}
    for step in todo:
        try:
            out[step] = run.role_for(step)
        except KeyError:
            out[step] = step
    return out


def goes_of(earlier, trail=None):
    """-> [(step, its handoff block, its placed findings, what the lead ruled
    at its end)] of every go of the run so far, the ones a leg before this one
    made first."""
    return [(p["step"], p.get("block"), f.get("found"), f.get("found_ruled"))
            for p, f in ((p, p.get("facts") or {}) for p in earlier)] + [
                (e.step, e.handoff, e.found, e.ruled)
                for e in (trail.opened() if trail else ())]


def fates_read(run, every, end, stopped):
    """-> {the id of each item the steps of `every` found: {"state", "why",
    the shared lines that go with it}}, as `fate` reads it on the
    tree the run leaves; one that cannot be read is said not settled."""
    recs = fate.records(goes_of(every), getattr(run, "lead", None))
    if not recs:
        return {}
    read, wrote = reader(run), []

    def added(had):
        """-> the tests of the run not among `had` that are green at the end,
        {what each is known by: its id}."""
        if not wrote:
            wrote.append(tests_now(run))
        return dict((key, test) for key, test in wrote[0].items()
                    if key not in had and end.held_green(test))

    def changed_by(n):
        return next((p["step"] for p in every[n + 1:]
                     if p.get("writes") == "product"
                     and (p.get("facts") or {}).get("changed")), "")

    def one(rec):
        got = fate.fate(rec, recs, read, added, builds)
        yield {"state": got["state"], "why": fate.said(
            rec, got, changed_by, bool(stopped)),
            "test": got["what"] if got["state"] == fate.FIXED else "",
            "shared": (got["word"] or {}).get("shared") or []}

    out = {}
    builds = writes_product(run) or bool(besides.run_files(run.start))
    for rec in recs:
        said, why = observed_or_why(lambda: one(rec))
        out[rec["id"]] = said[0] if said else {
            "state": fate.UNSETTLED, "why": "how it stands could not be read: "
            + why}
    return out


def takes_up(run):
    """-> the flow that takes a ticket up, "" for none: `fix-with-test` when
    the run's flows folder has it, else the run's own, else the first of the
    folder, of those that take a task and write the product."""
    root = Path(prompts.FLOW_ROOT[0])
    names = sorted(p.name for p in root.iterdir()
                   if (p / "flow.yaml").is_file())
    for name in ["fix-with-test", getattr(run, "flow", "")] + names:
        if name not in names:
            continue
        spec, why = observed_or_why(lambda: [config(name)])
        if not why and task.places(prompts.flow_path(name), spec[0]) \
                and any(isinstance(s, dict) and s.get("writes") == "product"
                        for s in spec[0].steps):
            return name
    return ""


def take_up(run, fid):
    """-> the command that starts a run on ticket `fid` from any folder: the
    run's own place, flows folder and project file, whatever its command line
    named (`tickets.command`)."""
    flow = takes_up(run)
    if not flow:
        return tickets.NO_FLOW + fid
    held = getattr(run, "project", None)
    return tickets.command(fid, flow, [
        ("--flows", Path(prompts.FLOW_ROOT[0]).resolve()),
        ("--workdir", Path(run.workdir).resolve()),
        ("--project", Path(held.path).resolve()
         if getattr(held, "named", False) else "")])


def beside_lines(run, found, run_id, stopped):
    """-> (`found` in the head's order with each one's words
    (`besides.lines`), as they came, with why nothing more is said, when that
    cannot be read; the command that takes a ticket up, "" with none). each
    ends on its ticket (`tickets.write`), written now for a run that got
    through, and carries its number (`ticket`) when the ticket holds every
    word of it."""
    said, why = observed_or_why(lambda: besides.lines(
        found, run.task_text, besides.run_files(run.start), run.workdir))
    if why:
        said = [(f, roles, "whether it is on the same user flow could not be"
                 " read: " + why) for f, roles in found]
    if stopped:
        ends = [("", tickets.WHEN_DONE, False)] * len(said)
    elif run.facts.off:
        ends = [("", tickets.OFF, False)] * len(said)
    else:
        ends, why = observed_or_why(lambda: tickets.write(
            run.facts, [(f, roles) for f, roles, _ in said], run.workdir,
            run_id, state.RUNS))
        if why:
            ends = [("", "its ticket could not be written: " + why,
                     False)] * len(said)
    first = next((fid for fid, _, _ in ends if fid), "")
    how, why = observed_or_why(lambda: [take_up(run, first)]) if first \
        else ([""], "")
    return [(dict(f, ticket=fid if whole else ""), roles, words + "; " + end)
            for (f, roles, words), (fid, end, whole) in zip(said, ends)], (
                how[0] if how else "the command could not be read: " + why)


def observed_or_why(reader):
    """-> (the lines an observed reader gives, "") or ([], what it raised):
    an observed reader never decides how a run ends, so its error never
    costs a run its handoff or its journal line. the error is one line: a
    tool's stderr in it would otherwise break into head lines of its own."""
    try:
        return list(reader()), ""
    except stopping.Asked:
        return [], "not read: the run was asked to stop"
    except Exception as e:
        return [], type(e).__name__ + ": " + " ".join(str(e).split())


def completion(record, order):
    passed = [s for s in record.data["steps"] if s["state"] == manifest.PASSED]
    return str(len(passed)) + "/" + str(len(order)) + " steps"


def go(leg):
    """run the steps from where the setup left off. -> the exit code."""
    flow, fm, run, route, record = leg.flow, leg.fm, leg.run, leg.route, \
        leg.record
    folder, run_id, started, clock = leg.folder, leg.run_id, leg.started, \
        leg.clock
    made, origin, earlier, asked = leg.made, leg.origin, leg.earlier, leg.asked
    pick_up, order, todo, start = leg.pick_up, leg.order, leg.todo, leg.start
    found, seen, out, came_from = leg.found, leg.seen, leg.out, leg.came_from
    uncut, ticks = leg.uncut, leg.ticks
    lap = Laps(clock)
    timings = []
    touched_unread = []
    risk_text = ""
    plan = blocks.Plan(run.budget, todo, roles_of(run, todo),
                       blocks.history(state.RUNS, flow, run.workdir,
                                      skip=run_id))
    run.cut = {}

    def cut_for(chosen):
        """leave the chosen steps out of the run, each as a named skip."""
        for name, cut, why in chosen:
            reason = sacrifice.BUDGET + why
            run.skipped[name] = reason
            for one in cut:
                run.cut[one] = name
                plan.drop(one, reason)
                print("cut " + one + ": " + reason)
            decisions.record(folder, name + " cut for the budget", reason
                             + NEWLINE + "sacrifice: in flow.yaml lists it, and"
                             " the steps ahead did not fit what the cap"
                             " leaves: " + ", ".join(cut) + " did not run.")
        if chosen:
            skips.save(folder, run.skipped)
            plan.write(folder)

    cut_for(sacrifice.choose(fm, plan.steps, plan.short, run.skipped)[0])
    for name in [n for n in uncut if n not in run.skipped]:
        decisions.record(folder, name + " runs: no longer cut for the budget",
                         pick_up + " cut it; planned again against the cap"
                         " this run has, the steps ahead fit without the cut.")
    plan.write(folder)
    if plan.warning():
        print(plan.warning())
    trail = trace.Trail(folder,
                        after=trace.last_seq(state.RUNS / pick_up)
                        if pick_up else 0, plan=plan)
    trail.parks = parks_on_fallback(fm)
    trail.routes = selection.keyed(folder)
    if fm.get("journal", True):
        ending.journal(fm["name"], stops.RUNNING, started, run=run_id,
                       origin=origin, ticks=ticks)
    step = None if getattr(leg, "closing", False) else todo[0]

    def keep_proof():
        run.order.save(folder)
        chain.wrote(folder, (redorder.FILE,))

    if pick_up and observed_or_why(lambda: [run.order.carried_on(
            state.RUNS / pick_up)])[0] == [True]:
        keep_proof()
    used = run.provider
    wrote = set()
    # the place as it was before the step running now, by content, to tell a
    # stop that left the step's work in the tree from one that left none
    before = {}
    # what each step was handed, for a step a wrong test sends the work back to
    given = {}

    def handed_to(writer):
        """-> what `writer` was handed. a run picked up after it did not see
        that, so then it is what the step before it wrote in an earlier
        leg."""
        if writer in given or not leg.found:
            return given.get(writer, EMPTY)
        for by in reversed(order[:order.index(writer)]):
            said = resume.step_output(
                (leg.found.step(by) or {}).get("in") or pick_up, by)
            if said:
                return Handoff(run.role_for(by), said,
                               meta={"rulings": run.rulings()},
                               carried=list(run.constraints),
                               asked=list(run.questions),
                               answered=list(run.answered_asks))
        return EMPTY

    # a run parked before a step is carried on by the person who read why, so
    # that step is not checked again on what it was handed the first time round
    cleared = None
    if found and (found.data.get("stopped") or {}).get("step") == start \
            and found.data["stopped"].get("cause") == stops.PARKED \
            and (found.step(start) or {}).get("state") == manifest.NOT_RUN:
        cleared = start

    sized_said = []
    sizing = {}
    picked = getattr(run, "picked", None)
    if picked is not None:
        lead_pass(trail, run, *picked)
        run.picked = None

    def leave(stopped=None, needs=None, signed=()):
        """write the run's handoff.md from what the runner knows, and hand
        back (its path, its lines). a run that got through is read for the
        requested work it left undone (`undone.items`), kept on
        `run.left_undone` for its exit code, a part a leg before left
        included; that one is not in the `left-undone` gate's ok. any run but an
        interrupted one is read for the tests it wrote and lost (`undone.observed`) and the
        routed cases its writer removed (`wouldpass.removed`), observed
        only; a reader that raises is a line that it could not be read. a
        stopped run's read of the tests it leaves red, and of the ones held
        after the stop, is guarded the same way, and so is the read of the
        cited lines changed after a finding (not read when it raises, at
        the end or at a step's handover)."""
        lap.to("handoff")
        # a warm call still in flight is ended, and charged, before anything
        # is written down
        warm.stop_all()
        trail.flush(every=True)
        ran = passes(trail, run, fm)
        warm.leftover(run, trail)
        part, seen_lost, unread, here = [], [], [], []
        if not stopped or stopped.get("cause") != stops.INTERRUPT:
            began = time.monotonic()
            for what, reader in (
                    ("the tests the run wrote and lost",
                     lambda: undone.observed(run, fm, bool(stopped))),
                    ("the routed cases removed",
                     lambda: wouldpass.removed(run))):
                found, why = observed_or_why(reader)
                seen_lost += found
                if why:
                    unread.append(front.Observed(
                        "could not compute " + what + ": " + why,
                        front.NOT_READ))
            if stopped:
                seen_lost = [front.Observed(s, front.STOPPED_SEEN)
                             for s in seen_lost]
            else:
                every = list(earlier) + ran
                part = undone.items(run, fm, every)
                run.left_undone = part
                here = undone.taken_on(run, every, here=True)
            if getattr(run, "lost_ran", False) and trail.closed:
                trail.timed("left-undone", trail.closed[-1][0].step,
                            since(began), not (seen_lost or here or unread),
                            began=began)
            if not stopped:
                seen_lost = seen_lost + undone.taken_on(run, every)
        unproved, why = observed_or_why(lambda: proof_at_end(
            run, trail, stopped["at"] if stopped else came_from or todo[-1]))
        if why:
            unread.append(front.Observed(
                "could not compute whether the red proof stands: " + why,
                front.NOT_READ))
        seen_lost = undone.once(seen_lost, unproved)
        judged = acceptance.after(run, trail, fm) \
            if not stopped and acceptance.on(fm) else None
        record.data[chain.FIELD] = trail.head()
        record.save(run.budget)
        began = time.monotonic()
        left = None
        if stopped:
            found, why = observed_or_why(lambda: [leftred.check(
                run.start, fm, leftred.chosen(fm, sys.argv),
                named=leftred.named_in(run.start, stopped.get("question")),
                run=not stopping.STOP.is_set())])
            left = found[0] if found else None
            if why:
                unread.append(front.Observed(
                    "could not compute " + LEFT_RED + ": " + why,
                    front.NOT_READ))
        if left and (left["red"] or left["named"]):
            run.suite_baseline()
        if left is not None:
            trail.timed("left-red", stopped["at"], since(began),
                        not left["red"] and not left["named"]
                        and not left.get("unrun"), began=began,
                        issue=NOT_RUN if left.get("unrun") else "")
        known = run.baseline if run.baseline and "tests" in run.baseline \
            else None
        left = baseline.label(left, known)
        if left is not None:
            found, why = observed_or_why(
                lambda: [held_after_stop(run, left, folder)])
            left = found[0] if found else None
            if why:
                unread.append(front.Observed(
                    "could not compute " + LEFT_RED + ": " + why,
                    front.NOT_READ))
        police.keep(folder, run.shadowed, run.told_read, run.shadow_read,
                    run.shadow_unread)
        hits, read, seen, unseen = police.kept_before(
            manifest.legs(state.RUNS / pick_up)[0] if pick_up else [])
        hits, seen = hits + run.shadowed, seen + run.shadow_read
        unseen += run.shadow_unread
        told = police.read_lines(read + run.told_read, str(run.workdir))
        whole = lap.end()
        phases = lap.seconds(trail.busy())
        record.data["runner"] = {
            "wall": round(whole, 1),
            "steps": round(sum(p["seconds"] or 0 for p in ran), 1),
            "gates": round(trail.gate_seconds, 1), "phases": phases}
        record.save(run.budget)
        timed = {"wall": record.data["runner"]["wall"],
                 "gates": trail.gate_seconds, "runner": phases,
                 "before": summary.wall_before(manifest.legs(
                     state.RUNS / pick_up)) if pick_up else 0}
        touched, why = observed_or_why(lambda: touched_cites(
            run, [e.found for e in trail.opened()]
            + [(p.get("facts") or {}).get("found") for p in earlier]))
        unread.extend(touched_unread)
        if why:
            unread.append(front.Observed(
                "could not compute " + CHANGED_AFTER + ": " + why,
                front.NOT_READ))
        changes = run.tree.changes()
        past_plan, why_past = observed_or_why(lambda: besides.beyond(
            tickets.request_of(run), besides.plan_of(run), changes,
            list(earlier) + list(ran), run.start))
        if why_past:
            unread.append(front.Observed(
                "could not compute the files changed beyond the plan: "
                + why_past, front.NOT_READ))
        every = list(earlier) + ran
        spec_ruled, why_spec = observed_or_why(
            lambda: ruledspec.on_head(run, every, stopped))
        if why_spec:
            unread.append(front.Observed(
                "could not compute what became of the spec lines an answer"
                " lets change: " + why_spec, front.NOT_READ))
        end = summary.End(every, left, None if why else set(
            (t["id"], t["as"]) for t in touched), run.decided(),
            stopped=stopped)
        fates, why_fate = observed_or_why(lambda: [fates_read(
            run, every, end, stopped)])
        if why_fate:
            unread.append(front.Observed(
                "could not compute what became of each finding: " + why_fate,
                front.NOT_READ))
        ends = summary.ends_of(every, end, fates[0] if fates else {})
        run.own_defect = not stopped and any(
            f["state"] == fate.OWN for f, _ in ends[1])
        named = [(), ()]
        if not stopped:
            # before the head's own tickets: one found again is a new ticket
            named, why_named = observed_or_why(lambda: tickets.close(
                run, every, run_id, time.strftime("%Y-%m-%d"), part,
                tickets.lines_of(f for f, _ in ends[1] if f["state"] in (
                    fate.OWN, fate.UNSETTLED))))
            if why_named:
                named = [(), ["whether this run did a ticket the request"
                              " names could not be read: " + why_named]]
            for line in named[0]:
                print("facts: closed " + line)
        outcome = summary.outcome(stopped, summary.unproven(every),
                                  part or run.own_defect)
        home = not stopped and observed_or_why(lambda: [
            worktrees.to_take_home(run.start, made)])[0] == [True]
        lines = summary.build(run_id, fm["name"], asked, ran,
                              changes, run.decided(),
                              run.budget.summary(), stopped=stopped,
                              needs=needs, command=resume_command(flow, run_id, run.caps),
                              before=earlier, started=started,
                              found=run.produced.get(investigate.STEP, ""),
                              order=run.order.said(), left=left,
                              suite=baseline.lines(known),
                              chained=record.data[chain.FIELD],
                              skipped=skips.said(run.skipped),
                              kept=run.committer.said(),
                              worktree=worktrees.lines(
                                  made, run.committer.branch, home),
                              home=home,
                              headline=worktrees.headline(made),
                              project_file=" ".join(filter(None, (
                                  run.project.said(),
                                  suites.said(run.suites, run.start)))),
                              suites_said=testledger.head(
                                  run.suites, run.ledger, run.start)
                              + owntests.said(run, origin or run_id),
                              signed=signed,
                              spec_files=fm.get("spec_files"),
                              off=getattr(fm, "off", ()),
                              changed_at_end=None if why else set(
                                  (t["id"], t["as"]) for t in touched),
                              edits=run.edit_verdicts(), origin=origin,
                              clock=timed,
                              held=not redorder.ordered(fm)
                              or bool(run.order.skip or run.order.proof),
                              proof=run.order.proof,
                              unseen=run.order.unseen(),
                              place_moved=getattr(run, "place_moved", False),
                              unproved=unproved,
                              proof_gone=observed_or_why(run.order.gone)[0],
                              proof_idle=observed_or_why(run.order.idle)[0],
                              shadowed=hits,
                              told=told,
                              police=police.handoff_lines(
                                  run.policing, hits, seen, told, unseen),
                              sized=sized_said,
                              unwired=unwired_lines(run) + (observed_or_why(
                                  lambda: briefing.let_pass(
                                      run.briefed, briefing.digest(
                                          run.workdir)))[0] or []),
                              goal=getattr(run, "goal", None),
                              stale=getattr(run, "stale", None) or (),
                              part=part, lost=list(seen_lost) + [
                                  front.Observed(s, front.WOULD_STOP)
                                  for s in getattr(run, "sibling_seen", ())]
                              + list(getattr(run, "end_moved", ()))
                              + unread,
                              beyond=past_plan,
                              beside_lines=lambda found: beside_lines(
                                  run, found, run_id, stopped),
                              empty=acceptance.counted_nothing(judged),
                              changed_red=observed_or_why(
                                  run.order.not_counted)[0],
                              found_ends=lambda every, end: ends,
                              own_defect=run.own_defect, named=named,
                              spec_ruled=spec_ruled, stands=run.stands)
        summary.under(lines, "tests and checks", acceptance.on_record(judged))
        path = summary.write(state.RUNS / run_id, lines)
        if retro.on(fm):
            went = len(trail.closed)
            retro.after(run, trail, run_id, fm["name"],
                        outcome, folder, stopped,
                        state.RUNS / pick_up if pick_up else None)
            record.data[chain.FIELD] = trail.head()
            record.data["runner"]["wall_with_retro"] = round(
                time.monotonic() - lap.began, 1)
            record.save(run.budget)
            if len(trail.closed) > went:
                looked = run.retro_seen
                summary.after_retro(path, list(earlier)
                                    + passes(trail, run, fm),
                                    run.budget.summary(),
                                    police.handoff_lines(
                                        run.policing, hits, seen, told,
                                        unseen, retro=looked,
                                        retro_read=police.read_lines(
                                            [(retro.STEP, t)
                                             for t in looked.told],
                                            str(run.workdir)))
                                    if looked is not None else None,
                                    added=len(trail.closed) - went,
                                    ticketed=getattr(run, "ticketed", ()),
                                    clock=dict(timed, wall=record.data[
                                        "runner"]["wall_with_retro"]),
                                    changes=(observed_or_why(lambda: [
                                        run.tree.changes()])[0]
                                        or [None])[0])
                lines = observed_or_why(lambda: manifest.newest_handoff(
                    path.parent).read_text(encoding="utf-8").split(
                        NEWLINE))[0] or lines
        upkeep.tally(run, trail)
        # the outcome saved is what ends the leg (`events.saved`), so it is
        # written after everything the leg still writes
        record.ended(outcome)
        record.save(run.budget)
        return path, lines

    def stop(cause, why, outcome, entry=None, index=None, waiting=None,
             told=None, at=None, handed=None, question=None, replayed=False,
             checked=(), worked=None, stopped_for=None, asked=None,
             rerun=False, kind=None, by="", takeover=None, hold=None):
        """every way a run ends short goes out through here: the step's line
        and why.md say why, handoff.md says all of it with a "needs the
        operator" section when someone is waited for, and the journal line carries the
        cause, what the run spent and where the handoff is. `at` is the step
        the run stopped at, when that is not the one that ran. `handed` is
        the step whose output `at` was handed, for a park before `at` ran:
        the step stays not run, so carrying on starts at it. `question` is
        what the step asked instead of doing the work: the run waits for a
        ruling, and carrying on runs the step again with the answer.
        `checked` is (check, passed, what it found) for each check the
        runner made on the answer outside its gates. `worked` is what the
        gates of a step that changed the place before it asked said of it
        ("" passed), None when it changed nothing. `stopped_for` is what a
        step that did the work did that its gates stop the run on, for a
        question the runner asks rather than the step. `asked` is what the
        record keeps of a question the runner asks, so an answer to it is
        known by the record and not by the question's words. `rerun` is a
        stop at a step whose work is not done (it asked, and the lead's
        answer was not held): carrying on runs it again. `kind` is what
        parked it (`trace.ASKED` or `trace.HELD`), for the step's `won`.
        `by` names the runner's own check that raised the question, "" for
        a question a step raised. `takeover` is what a move to a connector
        standing by would do (`selection.at_step`), kept on the line.
        `hold` is what held a park, the one predicate the runner found
        (`stops.park_by`): on the step's line, in why.md and on the head.

        -> the exit code.
        """
        lap.to("stop")
        at = at or step or came_from or todo[-1]
        # the next leg reads HEAD afresh, so a commit made since the step's
        # answer (its gates run its code, or it raised) is said here or never
        moved = run.committed(came_from if handed and came_from else at)
        if moved and moved not in why:
            why = and_forged(why, moved)
        if entry is None and step:
            entry = trail.open(step, run.taken(), used, came_from,
                               fanned=step == run.fan)
        if entry is not None and entry.step in before:
            entry.changed = before[entry.step] != snapshot.fingerprint(
                run.workdir, own=state.RUNS)
        if entry is not None:
            entry.kind = kind
            entry.takeover = takeover
            entry.park = hold
            trail.close(entry, outcome, why=why, cause=cause)
        folder.mkdir(parents=True, exist_ok=True)
        held_by = stops.park_said({stops.PARK: hold})
        manifest.written_whole(folder / "why.md", (
            "stopped at " + at + NEWLINE + "cause      " + cause + NEWLINE
            + ("kind       " + ruling.ASKED + NEWLINE if question else "")
            + ("held by    " + held_by + NEWLINE if held_by else "")
            + NEWLINE + why + NEWLINE).encode("utf-8"))
        if question:
            manifest.written_whole(folder / "question.md",
                                   (question + NEWLINE).encode("utf-8"))
        parked = cause in (stops.PARKED, stops.OFF_TASK)
        if handed or rerun:
            kept = manifest.NOT_RUN
        elif question:
            kept = manifest.RULING
        elif cause in (stops.DECLINED, stops.NO_CHANGE):
            kept = manifest.PASSED
        else:
            kept = manifest.PARKED if parked else manifest.FAILED
        record.mark(at, kept,
                    run_id if at in wrote else None,
                    resume.step_output(run_id, at) if at in wrote else None)
        record.stop(at, cause, why, run.workdir, state.RUNS,
                    question=question, asked=asked, held=True)
        record.save(run.budget)
        remember(flow, run, run_id, stops.status(cause, at))
        done = [(name, secs) for name, secs, _ in timings]
        if cause == stops.NONE_AGAIN:
            needs = park.none_again(at, done,
                                    resume.remaining(order, at),
                                    resume_command(flow, run_id, run.caps),
                                    why)
        elif question:
            conflict = cause == stops.CONFLICT
            did = run.start.product_changed() \
                if run.start is not None and worked is None \
                and not conflict and not stopped_for else []
            needs = park.lines(at, waiting, done,
                               resume.remaining(order, at),
                               resume_command(flow, run_id, run.caps),
                               question=question, conflict=conflict,
                               replayed=replayed, worked=worked,
                               stopped_for=stopped_for, run_did=did,
                               led=bool(run.lead),
                               edits=ruling.held_edits({"runner": asked}),
                               textless=ruling.textless_edits(
                                   {"runner": asked}))
            print("stopped at " + at + " on a spec conflict" if conflict
                  else "parked at " + at + ", waiting for a ruling")
        elif cause == stops.DECLINED:
            needs = park.refused(at, why, done)
        elif cause == stops.NO_CHANGE:
            needs = park.no_change(at, why, done)
        elif waiting:
            again = cause == stops.OUTAGE or rerun
            left = (resume.remaining if again or handed else resume.after)(
                order, at)
            needs = park.lines(at, waiting, done, left,
                               resume_command(flow, run_id, run.caps),
                               why=why + "," if told is None else told,
                               again=again, handed=handed)
            print("parked at " + at + ", waiting for " + park.named(waiting))
        else:
            told = why
            carry = resume_command(flow, run_id, run.caps)
            if cause == stops.BUDGET:
                key = cap_of(why)
                carry = resume_command(flow, run_id, run.caps, raise_cap=key)
                told = (why + NEWLINE + "raise the cap to carry on: put the new"
                        " cap where the command below says <n>"
                        + ("; " + FLAG_OF[key] + " was given on the command"
                           " line, so it holds until a higher one is"
                           if key in run.caps else ", or raise " + key
                           + " in " + flow + "/flow.yaml and leave the flag"
                           " off") + ". a resume starts at what this run"
                        " spent.")
            needs = park.lines(at, None, done, resume.remaining(order, at),
                               carry, why=told, cause=cause, handed=handed)
        stopped = {"cause": cause, "why": why, "at": at,
                   "question": question, "checked": list(checked),
                   "by": by or ("the start-tests check, after " + at
                                if replayed else "")}
        if hold:
            stopped[stops.PARK] = hold
        if asked is not None:
            stopped["runner"] = asked
        try:
            note = leave(stopped, needs)
        finally:
            record.stopped_now()
            record.save(run.budget)
        if index:
            write_index(index)
        if fm.get("journal", True):
            ending.journal(fm["name"], stops.status(cause, at), started,
                           run=run_id, cause=cause,
                           spend=run.budget.summary(), why=why, origin=origin,
                           handoff=run_id + "/" + summary.FILE, ticks=ticks,
                           record=record)
        show(note)
        return stops.exit_code(cause)

    def switch_on(at, entry, outcome, said, why):
        """`auto` turns the cause step on after `at`, once, and says why."""
        print("the cause step was switched on after " + at)
        trail.close(entry, outcome, why=said, to=investigate.STEP)
        record.mark(at, manifest.REDO, run_id, out.output)
        record.save(run.budget)
        decisions.record(folder, "the cause step was switched on after " + at,
                         why)
        return investigate.STEP

    def near(step, waits):
        """-> whether the run goes on past the token cap's warning: the
        flow's sacrifice list makes the steps ahead fit what is left. a
        plan that only shares the cap out has no estimate to cut on."""
        if not sacrifice.listed(fm) or waits[0] != REACHING \
                or plan.source == blocks.SHARES_SOURCE:
            return False
        ahead = [s for s in order[order.index(step):] if s in plan.steps]
        chosen, short = sacrifice.choose(
            fm, ahead, plan.short, run.skipped)
        if short:
            return False
        cut_for([(name, cut, waits[1] + "; " + why)
                 for name, cut, why in chosen])
        return True

    told_at = []

    def so_far():
        """put the run's state on disk as the last finished step left it, its
        handoff's head (`underway`) and what it printed, for a run cut off
        from outside, which writes no end. a write that fails is said and the
        run goes on."""
        ran = underway.finished(trail)
        now = [len(ran), step]
        if ran and told_at != now:
            told_at[:] = now
            _, why = observed_or_why(lambda: [underway.write(
                folder, underway.lines(
                    fm["name"], origin or run_id, ran, record.data["steps"],
                    step, run.budget.summary(),
                    resume_command(flow, run_id, run.caps)))])
            if why:
                print("the head of the run so far was not written: " + why)
        # a console that is a file is written a block at a time, so a killed
        # run would leave it empty
        observed_or_why(lambda: [sys.stdout.flush()])

    switched = False
    case_for = getattr(run, "case_for", None)
    apart_for = None
    past_cap = []
    cap_extra = 0
    seen_head = (run.signoff or {}).get("head")
    stands = getattr(leg, "stands", None)
    if stands:
        conflict = stands.get("cause") == stops.CONFLICT
        at = stands.get("step") or step
        return stop(stands.get("cause"), stands.get("why") or "",
                    "conflict" if conflict else "parked", at=at,
                    index=("CONFLICT  " if conflict else "PARKED  ") + flow
                    + "  at " + at, waiting=None if conflict else "user",
                    question=stands.get("question"),
                    asked=stands.get("runner"),
                    replayed=conflict and bool(ruling.start_tests_asked(
                        stands.get("question"))),
                    kind=None if conflict else trace.HELD,
                    hold=None if conflict else stops.park_by(
                        stops.BY_REFUSED, "the lead's hand-back pick"))
    try:
        while step:
            so_far()
            lap.to("sizing")
            sentback.keep(record, run, route, case_for)
            before.clear()
            if step in run.cut:
                step = route.next(step, EMPTY)
                continue
            said = reviewers_on(run, fm, step, sizing)
            if said and said[0] == SIZED:
                del sized_said[:]
                sized_said.append("size: " + said[1])
                print("sized the change: " + said[1])
            elif said:
                sized_said.append(said[1])
                print(said[1])
                step = route.next(step, EMPTY)
                continue
            lap.to("before")
            used = run.by_step.get(step, run.provider)
            refused = run.refused(step)
            if refused:
                print("refused at " + step + ": " + refused)
                return stop(stops.REFUSED, refused, "refused",
                            entry=trail.open(step, [], used, came_from),
                            index="REFUSED  " + flow + "  " + step)
            _, why = observed_or_why(lambda: briefing.since(
                folder, run.workdir, run.briefed, run.handed))
            if why:
                print("the place's brief was not read again: " + why)
            writes = run.writes_for(step)
            refused = run.order.before(step, writes)
            if refused:
                print("refused at " + step + ": " + refused)
                return stop(stops.REFUSED, refused, "refused",
                            entry=trail.open(step, [], used, came_from),
                            index="REFUSED  " + flow + "  " + step)
            waits = run.budget.ahead(run.calls_for(step, out))
            if waits and near(step, waits):
                if step in run.cut:
                    continue
                waits = None
            if waits:
                why = (waits[0] + ", completion " + completion(record, order)
                       + ", " + waits[1])
                print("paused before " + step + ": " + why)
                return stop(stops.BUDGET, why, "parked",
                            index="PARKED  " + flow + "  at " + step,
                            handed=came_from or "the task")
            signed, seen_head = signoff.ahead(run.workdir, run.signoff,
                                              seen_head, step)
            if signed is not None and signed.state in (signoff.CONFLICT,
                                                       signoff.UNCHECKED):
                cause = stops.MOVED if signed.state == signoff.CONFLICT \
                    else stops.UNCHECKED
                print("not signed off before " + step + ": " + signed.why)
                return stop(cause, signed.why, "stopped",
                            index=("MOVED  " if cause == stops.MOVED
                                   else "UNCHECKED  ") + flow + "  "
                            + signed.target,
                            handed=came_from or "the task")
            if signed is not None and signed.state == signoff.MERGES:
                print("sign-off before " + step + ": " + signed.target
                      + " moved to " + signed.head + ", and the change still"
                      " merges onto it")
            held, unchecked, allowed = preflight_before(
                run, fm, step, out.output, risk_text, cleared)
            if held and held[0] == stops.REFUSED:
                return stop(held[0], held[1], "refused",
                            index="REFUSED  " + flow + "  " + held[2])
            if held:
                return stop(held[0], held[1], "parked",
                            index="PARKED  " + flow + "  at " + step,
                            waiting="user", handed=came_from or "the task",
                            kind=trace.HELD,
                            hold=stops.park_by(stops.BY_PREFLIGHT))
            cleared = None
            run.order.watch(step, writes)
            print("started " + step)
            record.again(step)
            if run.gate_said:
                # the save as the call goes out is left out for a step that
                # was the last one asked too
                record.save(run.budget)
            handed = out
            given[step] = handed
            lap.to("snapshot")
            run.look()
            before[step] = snapshot.fingerprint(run.workdir, own=state.RUNS)
            lap.to("step")
            spent = run.budget.calls
            if step == run.fan:
                out = run_fanout(run, out)
            else:
                extra, ranked = risk_map(run, fm, step)
                if ranked is not None:
                    risk_text = ranked
                if seen and step == "planner.md":
                    extra = "\n\nthe last run was " + str(seen) + \
                        ". only tell me what is different since then."
                out = run.step(step, previous=out, extra=extra)
            if step == apart_for:
                run.budget.apart(run.budget.calls - spent)
            apart_for = None
            if past_cap and step == past_cap[0]:
                run.budget.apart(run.budget.calls - spent, CAP)
                past_cap.pop(0)
            lap.to("trail")
            run.gate_said.pop(step, None)
            step_dir = state.RUNS / run_id
            step_dir.mkdir(parents=True, exist_ok=True)
            manifest.put(step_dir / step, out.output)
            wrote.add(step)
            run.wrote_tests(step)
            run.wrote_code(step)
            noted, why = observed_or_why(lambda: [undone.followed(
                run, step, out.output)])
            if why:
                run.left_at = {}
            # a record that could not be read parks the next leg too, as it is
            if (why or noted == [True]) and not getattr(run, "state_unread",
                                                        None):
                keep_state(run)
            if observed_or_why(lambda: [run.order.saw(step)])[0] == [True]:
                keep_proof()
            timings.append((step, out.meta.get("seconds", 0),
                            out.meta.get("cached")))
            entry = trail.open(step, run.taken(), used, came_from,
                               output=out.output, fanned=step == run.fan)
            entry.handoff = out.block
            entry.past_end = cited_past_end(run, out) or None
            entry.spec_doubts = spec_doubts(run, step, out) or None
            before_it = [e for e in trail.opened() if e is not entry]
            touched, why = observed_or_why(lambda: touched_cites(
                run, [e.found for e in before_it],
                [t for e in before_it for t in e.touched or ()]))
            entry.touched = touched or None
            if why:
                touched_unread.append(front.Observed(
                    "could not compute " + CHANGED_AFTER + " at " + step
                    + ": " + why, front.NOT_READ))
            entry.found = placed_findings(run, step, out, entry.seq) or None
            entry.struck = struck_of(run, step, out.output) or None
            for s in entry.struck or ():
                print(names_said(step, s["fact"], s["at"], s["to"]))

            forged = forged_first(run, step, out)
            if forged:
                entry.gates = out.meta["gates"]
                entry.ungated = False
            moved = commit_first(run, step, out)
            if moved:
                entry.gates = out.meta["gates"]
                entry.ungated = False
                print("stopped at " + step + ": " + moved)
                return stop(stops.GATE, moved, "gate failed", entry,
                            index="GATE  " + flow + "  " + commits.GATE
                            + " at " + step)
            fenced = run.fenced(step)
            if fenced:
                fenced = and_forged(fenced, forged)
                print("fenced at " + step + ": " + fenced)
                return stop(stops.PARKED, fenced, "parked", entry,
                            index="PARKED  " + flow + "  at " + step,
                            waiting="user", kind=trace.HELD,
                            hold=stops.park_by(stops.BY_FENCE))
            lap.to("police")
            off = off_task(run, step, state.RUNS / run_id)
            entry.police = police_line(run, step)
            lap.to("asks")
            if off:
                off = and_forged(off, forged)
                print("off task at " + step + ": " + off)
                return stop(stops.OFF_TASK, off, "parked", entry,
                            index="PARKED  " + flow + "  at " + step,
                            waiting="user",
                            hold=stops.park_by(stops.BY_OFF_TASK))
            overlap = out.meta.get("overlap")
            if overlap:
                print("tasks overlap at " + step + ": " + overlap)
                return stop(stops.OVERLAP, overlap, "failed", entry,
                            index="FAILED  " + flow + "  at " + step)

            if not out:
                # an empty answer is checked before any gate: a gate handed
                # nothing reports on nothing, and that report reads as the
                # reason the run stopped
                why = out.meta.get("why")
                blamed = None
                if (out.meta.get("tasks") == 0 and came_from
                        and handed.verdict != "redo"):
                    # the fanned step ran over nothing; what it was handed is
                    # where the run went wrong, and where a resume starts
                    blamed = came_from
                    why = "no tasks: " + why
                print("run stopped at " + (blamed or step)
                      + (": " + why if why else ""))
                return stop(stops.NO_ANSWER,
                            and_forged(why or nothing_why(step, entry),
                                       forged), "failed", entry,
                            index="FAILED  " + flow + "  at "
                            + (blamed or step), at=blamed)

            honest = not forged_by(run, step)
            covered = getattr(run, "spec_line_covered", None)
            said = ruling.conflict_of(out.output, run.workdir, run.start,
                                      ruled=covered) if honest else None
            if honest and said is None and ruling.conflicts(out.output):
                print(step + " cites spec lines a ruling already lets change")
            if said and not said[1]:
                print(step + " found the request contradicts the spec")
                return stop(stops.CONFLICT, "spec conflict: "
                            + said[0].split(NEWLINE)[0][len("NEEDS: "):],
                            "conflict", entry,
                            index="CONFLICT  " + flow + "  at " + step,
                            question=said[0], checked=[(
                                "quote check", True, "the quote at "
                                + ", ".join(ruling.authorised(said[0]))
                                + " is there as the run found it")],
                            asked=ruling.conflict_asked(
                                out.output, run.workdir, run.start,
                                ruled=covered))
            wrong = wrongtest.judge(out.output, step, run, route) \
                if honest else None
            if wrong and wrong[0] == "back":
                _, writer, tests, told = wrong
                said = ", ".join(tests) + (" is" if len(tests) == 1
                                           else " are")
                print(step + " says " + said + " wrong, sent back to "
                      + writer)
                trail.close(entry, "redo", why=said + " wrong, back to "
                            + writer, to=writer)
                record.mark(step, manifest.REDO, run_id, out.output)
                record.save(run.budget)
                run.wrong_back(step, writer, tests, told)
                # with none left the kept one stays: it holds while its test
                # is as it was, for a leg cut off before the writer went
                if run.order.proof or run.order.rewritten:
                    keep_proof()
                out = handed_to(writer)
                came_from = step
                step = writer
                continue
            if wrong:
                print(step + " says a test the run will not rewrite is wrong")
                return stop(stops.PARKED, "needs a ruling: "
                            + wrong[1].split(NEWLINE)[0][len("NEEDS: "):],
                            "parked", entry,
                            index="PARKED  " + flow + "  at " + step,
                            waiting="user", question=wrong[1],
                            asked=wrong[2] if len(wrong) > 2 else None,
                            kind=trace.HELD,
                            hold=stops.park_by(stops.BY_WRONG_TEST))

            raw = out.output
            unled = no_lead_hold(run) if honest else None
            if honest and unled != PARK and rides(step, out):
                if unled == OBSERVE:
                    no_lead_seen(run, step)
                entry.handoff = out.block
                manifest.put(step_dir / step, out.output)
                manifest.put(step_dir / asked_file(step), raw)
                if entry.file:
                    manifest.put(trail.folder / entry.file, out.output)
            said = run.asked(step, out) if honest else None
            run.held_park = None
            met = None
            if honest and not said and step == getattr(run, "lead", None):
                again, met = consult.rung(run, step, out, given, trail)
                if again is not out:
                    manifest.put(step_dir / (step[:-len(".md")]
                                             + ".before-consult.md"),
                                 out.output)
                    out = again
                    manifest.put(step_dir / step, out.output)
                    entry.handoff = out.block
                    said = run.asked(step, out)
            own, own_asked = met if met is not None else (
                lead_parks(run, step, out) if honest and not said
                else ("", None))
            if met is not None and not own:
                own, own_asked = lead_parks(run, step, out)
                if not own and not run.held_park:
                    run.held_park = stops.park_by(stops.BY_LEAD_OWN)
                own = own or (step + "'s consult came back with no question"
                              " to put, so it is the operator's")
            if own:
                said = (ruling.ASKED, own)
            checked = None
            if honest and not said:
                unled_asks, checked = no_lead_asks(run, route, step, out,
                                                   unled, run_dir=step_dir,
                                                   lap=lap)
                said = (ruling.ASKED, unled_asks) if unled_asks else None
            led = lead_hold(run, step) if honest and not said else None
            if led is not None:
                led_asks, checked = lead_asks(run, route, step, out,
                                              run_dir=step_dir, lap=lap)
                said = (ruling.ASKED, led_asks) if led_asks else None
                led = led if led_asks else None
            if checked is not None:
                entry.gates = out.meta.get("gates", [])
                entry.ungated = out.meta.get("ungated")
            if said and said[0] == ruling.DECLINED:
                print("refused at " + step + ": " + said[1])
                return stop(stops.DECLINED, said[1], "refused", entry)
            if said and said[0] == ruling.NO_CHANGE:
                print("no change at " + step + ": " + said[1])
                return stop(stops.NO_CHANGE, said[1], "no change", entry)
            if said and said[0] == ruling.NONE_AGAIN:
                print("stopped at " + step + ": " + said[1])
                return stop(stops.NONE_AGAIN, said[1], "stopped", entry,
                            question=said[2])
            went_on = False
            answered = assumed_answer(run, step, said[1], run_id) \
                if said and not own else None
            if said and step in before:
                entry.changed = before[step] != snapshot.fingerprint(
                    run.workdir, own=state.RUNS)
            if answered and not answered[1]:
                print(step + " runs again with the ASSUMED items that answer"
                      " it")
                trail.close(entry, "asked", why=said[1].split(NEWLINE)[0],
                            to=step)
                record.mark(step, manifest.REDO, run_id, out.output)
                record.save(run.budget)
                run.tell(step, answered[0])
                out = handed
                continue
            if answered:
                said = (said[0], answered[1])
            if said:
                run.lead_held = None
                head, decided, question = to_lead(
                    run, step, said[1], given, run_id, folder=step_dir,
                    output=out.output,
                    pick=ruling.close_pick(step, said[1]), risk=True)
                own_asked = own_asked or run.lead_held
                if decided and answered:
                    decided = answered[0] + decided
                if head is not None:
                    lead_pass(trail, run, head, step, decided)
                off = head.meta.get("off") if head is not None else ""
                if off:
                    print("off task at " + step + ": " + off)
                    return stop(stops.OFF_TASK, off, "parked", entry,
                                index="PARKED  " + flow + "  at " + step,
                                waiting="user", rerun=True,
                                hold=stops.park_by(stops.BY_OFF_TASK,
                                                     run.lead))
                if decided:
                    print(run.lead + " decided what " + step + " asked, and "
                          + step + " runs again with it")
                    trail.close(entry, "asked",
                                why=said[1].split(NEWLINE)[0], to=run.lead)
                    record.mark(step, manifest.REDO, run_id, out.output)
                    record.save(run.budget)
                    run.tell(step, decided)
                    out = handed
                    continue
                if led == OBSERVE:
                    lead_seen(run, step)
                    went_on = True
                elif unled != PARK and led is None:
                    checked, went_on = goes_on(run, route, step, out,
                                               run_dir=step_dir)
                if went_on and unled == OBSERVE:
                    no_lead_seen(run, step)
                if went_on and led is None:
                    entry.went_on = said[1].split(NEWLINE)[0]
                    print(step + " did the work with every gate green and"
                          " asked what changes no code: the run goes on, and"
                          " the question waits for the operator in the"
                          " handoff")
            if said and not went_on:
                worked = worked_then_asked(run, route, step, out,
                                           run_dir=step_dir, checked=checked)
                if worked is not None:
                    entry.gates = out.meta.get("gates", [])
                    entry.ungated = out.meta.get("ungated")
                if worked == "" and run.order.kept(step, entry.gates):
                    keep_proof()
                if observed_or_why(lambda: [run.order.shown_after(
                        step, entry.gates)])[0] == [True]:
                    keep_proof()
                print(step + (" asks for a ruling" if worked is None
                              else " did the work, then asked for a ruling"))
                return stop(stops.PARKED, "needs a ruling: "
                            + said[1].split(NEWLINE)[0][len("NEEDS: "):],
                            "parked", entry,
                            index="PARKED  " + flow + "  at " + step,
                            waiting="user", question=question, worked=worked,
                            asked=own_asked, kind=trace.ASKED,
                            hold=run.held_park or stops.park_by(
                                stops.BY_NO_LEAD))

            lap.to("checks")
            failed, blocked = checked if checked is not None else check_step(
                run, route, step, out, run_dir=step_dir)
            lap.to("after")
            entry.gates = out.meta.get("gates", [])
            entry.ungated = out.meta.get("ungated")
            if observed_or_why(lambda: [run.order.shown_after(
                    step, entry.gates)])[0] == [True]:
                keep_proof()
            tests_kept = undone.written(run, step)
            if case_for and step == case_for["writer"]:
                wouldpass.wrote(case_for["record"], case_for["before"],
                                run.start, entry.seq, entry.gates)
                tests_kept = True
            if red_first_held(run, entry.gates, step) or tests_kept:
                keep_state(run)
            entry.conformance = out.meta.pop("conformance", None)
            entry.past_end = out.meta.pop("past_end", None)
            spec_asks = out.meta.pop("spec_ruling", None)
            if spec_asks:
                print(step + " removed or rewrote a line of the spec")
                return stop(stops.PARKED, spec_asks[0], "parked", entry,
                            index="PARKED  " + flow + "  at " + step,
                            waiting="user", question=spec_asks[1],
                            stopped_for="removed or rewrote spec lines the"
                            " run started with", asked=spec_asks[2],
                            kind=trace.HELD,
                            hold=stops.park_by(stops.BY_SPEC_EDIT))
            test_asks = out.meta.pop("test_ruling", None)
            if test_asks:
                print(step + " changed a test the run started with")
                return stop(stops.PARKED, test_asks[0], "parked", entry,
                            index="PARKED  " + flow + "  at " + step,
                            waiting="user", question=test_asks[1],
                            stopped_for="changed tests the run started with",
                            asked=test_asks[2], kind=trace.HELD,
                            hold=stops.park_by(stops.BY_TEST_EDIT))
            held = out.meta.pop("conflict", None)
            if held:
                print(step + " turned a test the run started with red")
                return stop(stops.CONFLICT, held[0], "conflict", entry,
                            index="CONFLICT  " + flow + "  at " + step,
                            question=held[1], replayed=True, checked=[(
                                "start tests", False, "run again against "
                                + step + ", not all green as they were")])
            if failed and all(getattr(r, "host", "") for r in
                              out.meta["gates"] if not r.ok):
                print("gate " + failed + " could not run at " + step
                      + ", stopping: the machine could not start a process,"
                      " twice")
                return stop(stops.GATE, gate_why(out.meta["gates"])
                            + "; " + step + " was not sent back: the fault"
                            " is the machine's, not the step's",
                            "gate failed", entry,
                            index="GATE  " + flow + "  " + failed + " at "
                            + step)
            if failed and all(machines(r, run.workdir) for r in
                              out.meta["gates"] if not r.ok):
                print("gate " + failed + " could not run at " + step
                      + ", stopping: a pass of the step cannot change that")
                return stop(stops.GATE, gate_why(out.meta["gates"])
                            + "; " + step + " was not sent back: the gate"
                            " could not run, which a pass of the step cannot"
                            " change", "gate failed", entry,
                            index="GATE  " + flow + "  " + failed + " at "
                            + step)
            if failed:
                # nothing goes past a failed gate: the step goes again with
                # what the gate said, and once the cap is spent the run stops
                again = route.gate_back(step)
                why = "" if again or switched else investigate.wanted(
                    fm, step, failed=failed)
                if why:
                    step = switch_on(step, entry, "gate failed",
                                     gate_why(out.meta["gates"]), why)
                    switched = True
                    out = handed
                    continue
                if again:
                    print("gate " + failed + " failed at " + step
                          + ", sent back to " + again)
                    trail.close(entry, "gate failed",
                                why=gate_why(out.meta["gates"]), to=again)
                    record.mark(step, manifest.REDO, run_id, out.output)
                    record.save(run.budget)
                    run.gate_said[again] = gate_told(out.meta["gates"]) + (
                        wouldpass.still(case_for["named"],
                                        *case_for["missed"])
                        if case_for and again == case_for["writer"] else "")
                    out = handed
                    step = again
                    continue
                print("gate failed at " + step + ", stopping")
                return stop(stops.GATE, gate_why(out.meta["gates"])
                            + sent_back_times(route, step),
                            "gate failed", entry,
                            index="GATE  " + flow + "  " + failed + " at "
                            + step)
            run.order.passed(step)
            if run.order.proven(step, entry.gates, out.output):
                entry.proved = True
                keep_proof()
            elif run.order.kept(step, entry.gates):
                keep_proof()
            if observed_or_why(lambda: [run.order.shown_again(
                    step, writes, entry.gates, out.output)])[0] == [True]:
                keep_proof()
            stood = proof_seen(run, step, step_dir)
            if stood is not None:
                entry.gates = list(entry.gates) + [stood]

            hot = preflight_after(run, step, out.output, risk_text, unchecked,
                                  allowed)
            if hot and hot[0] == stops.REFUSED:
                return stop(hot[0], hot[1], "refused", entry,
                            index="REFUSED  " + flow + "  " + hot[2])
            if hot:
                return stop(hot[0], hot[1], "parked", entry,
                            index="PARKED  " + flow + "  at " + step,
                            waiting="user", kind=trace.HELD,
                            hold=stops.park_by(stops.BY_PREFLIGHT))
            boundary_note(run, step, out.output, state.RUNS / run_id)

            if blocked:
                print(blocked + " - not going on")
                return stop(stops.GATE, blocked, "gate failed", entry,
                            index="FAILED  " + flow + "  at " + step)

            broke, survived = (None, None) if not honest or getattr(
                run, "mutated", False) else mutation.check(
                    run, selection.step_of(fm, step))
            if broke is not None:
                run.mutated = True
                entry.gates = list(entry.gates) + [broke]
                print("  " + repr(broke))
                manifest.add(step_dir / "gates.md",
                             "## " + step + NEWLINE + repr(broke) + NEWLINE)
            if survived:
                writer = mutation.target(route, step)
                print("small breaks of " + step + "'s code survive its tests,"
                      " sent to " + writer + " for the cases")
                trail.close(entry, trace.ROUTED, why="breaks the tests let"
                            " through, back to " + writer + " for the cases",
                            to=writer)
                record.mark(step, manifest.REDO, run_id, out.output)
                record.save(run.budget)
                run.gate_said[writer] = mutation.told(step, survived)
                out = handed_to(writer)
                came_from = step
                step = writer
                continue

            if honest and lead_decides(run, step, out, run_id):
                entry.decided = True
            proof = sibling_proved(run, step, out) if honest else None
            if proof and proof[0] is not None:
                entry.gates = list(entry.gates) + [proof[0]]
                print("  " + repr(proof[0]))
                manifest.add(step_dir / "gates.md", "## " + step + NEWLINE
                             + repr(proof[0]) + NEWLINE)
            elif proof:
                print(step + " did not show the line already broken")
                return stop(stops.PARKED, "needs a ruling: "
                            + proof[1].split(NEWLINE)[0][len("NEEDS: "):],
                            "parked", entry,
                            index="PARKED  " + flow + "  at " + step,
                            waiting="user", question=proof[1],
                            kind=trace.ASKED, by=SIBLING_CHECK + step,
                            hold=stops.park_by(stops.BY_NOT_SHOWN))

            planned = planned_breaches(run, step, out, entry.seq) \
                if honest else []
            entry.found = (entry.found or []) + planned or None
            leave_beside(run, planned, route.order[
                route.order.index(step) + 1:] if step in route.order else ())
            found = in_request(run, step, out, entry.seq, goes_of(
                earlier, trail)) if honest else []
            red = observed_or_why(lambda: seen_red(run, step, goes_of(
                earlier, trail)))[0]
            entry.ruled = red or None
            if found:
                run.lead_held = None
                run.held_park = None
                built, spent = bool(run.code_by), run.budget.calls
                head, how, question = finding_pass(run, step, found, given,
                                                   run_id, step_dir)
                if built:
                    run.budget.apart(run.budget.calls - spent)
                if head is not None:
                    lead_pass(trail, run, head, step, how != "park")
                if how == "park":
                    print(run.lead + " did not settle what " + step
                          + " found")
                    return stop(stops.PARKED, "needs a ruling: "
                                + question.split(NEWLINE)[0][
                                    len("NEEDS: "):],
                                "parked", entry,
                                index="PARKED  " + flow + "  at " + step,
                                waiting="user", question=question,
                                asked=run.lead_held, kind=trace.ASKED,
                                hold=run.held_park or stops.park_by(
                                    stops.BY_ESCALATED))
                writer = test_writer(run, route, step) if how == "fix" \
                    else None
                fixes = own_fixes(run, bool(writer), writer or "") \
                    if how == "fix" else []
                entry.ruled = red + (getattr(run, "found_ruled", None)
                                     or []) or None
                if how == "fix" and not writer:
                    print(run.lead + " marks what " + step + " found on the"
                          " request's own path, and no step of this run is"
                          " held to a red test: it is left as it is")
                if writer:
                    print(run.lead + " marks what " + step + " found on the"
                          " request's own path, sent to " + writer + " for"
                          " its test")
                    run.gate_said[writer] = lead.sibling_wanted(run.lead,
                                                                fixes)
                    if step in before:
                        entry.changed = before[step] != snapshot.fingerprint(
                            run.workdir, own=state.RUNS)
                    trail.close(entry, trace.ROUTED, why=run.lead + " marks"
                                " what " + step + " found, back to " + writer
                                + " for its test", to=writer)
                    record.mark(step, manifest.REDO, run_id, out.output)
                    record.save(run.budget)
                    out = handed_to(writer)
                    came_from = step
                    step = writer
                    apart_for = writer if built else None
                    continue

            unproven = investigate.unrooted(step, out.output)
            if unproven:
                print(unproven)
                return stop(stops.PARKED, unproven, "parked", entry,
                            index="PARKED  " + flow + "  at " + step,
                            waiting="user", kind=trace.HELD,
                            hold=stops.park_by(stops.BY_UNPROVEN))

            why = "" if switched else investigate.wanted(fm, step,
                                                         block=out.block)
            if why:
                step = switch_on(step, entry, "redo", why, why)
                switched = True
                out = handed
                continue

            missed = wouldpass.read(out.output) \
                if honest and out.verdict != "redo" else None
            writer = route.missed_to(step) if missed else None
            if writer:
                print(step + " names a wrong implementation the tests would"
                      " pass, sent to " + writer + " for the case")
                if step in before:
                    entry.changed = before[step] != snapshot.fingerprint(
                        run.workdir, own=state.RUNS)
                trail.close(entry, trace.ROUTED, why="the tests would pass "
                            + missed[0] + ", back to " + writer
                            + " for the case", to=writer,
                            waits=bool(route.on_redo.get(step)))
                record.mark(step, manifest.REDO, run_id, out.output)
                record.save(run.budget)
                run.gate_said[writer] = wouldpass.told(step, *missed)
                coder = route.on_redo.get(step)
                if coder:
                    run.gate_said[coder] = wouldpass.then(writer, step,
                                                          missed[0])
                    case_for = {"writer": writer, "named": step,
                                "seq": entry.seq,
                                "coder": coder, "missed": missed,
                                "before": wouldpass.ids(run.start),
                                "again": False}
                    case_for["record"] = wouldpass.case(case_for, run)
                out = handed_to(writer)
                came_from = step
                step = writer
                continue
            stuck = route.out_of_redos(out)
            capped = ""
            if stuck and honest and cap_once(run, step):
                spent = run.budget.calls
                led, how, capped = cap_pass(run, step, route.cap, out.output,
                                            run_id)
                run.budget.apart(run.budget.calls - spent, CAP)
                if led is not None:
                    lead_pass(trail, run, led, step, how == CAP_AGAIN,
                              cap=True)
                if how == CAP_AGAIN:
                    route.cap += 1
                    cap_extra += 1
                    stuck = False
                    target = route.sends_to(step)
                    past_cap[:] = [target, step] if target else []
                elif how == CAP_THROUGH:
                    entry.would_let = {"by": run.lead,
                                       "why": led.meta.get("would_let") or ""}
            nxt = route.next(step, out)
            fell = trace.fallback(entry.attempts) \
                if parks_on_fallback(fm) else None
            fell = fell if trace.fell_back(fell) else None
            waiting = run.pause_for(step) or ("user" if stuck or fell
                                              else None)
            if out.verdict == "redo" and nxt and not stuck:
                print("sent back to " + nxt)
            elif stuck or (waiting and nxt):
                # parking is a person letting the work through, so there has to be
                # work to let through: never on the last step, which has nothing
                # behind it to hold up. a redo takes the branch above instead - the
                # work is going round again, so there is nothing to let through
                # yet. a redo with none left is the exception: the reviewer did
                # not let it through, and the last step is where it most often
                # says so.
                why = ""
                if stuck:
                    why = (step + " still asks for a redo, and the work has gone"
                           " back " + times(route.cap) + " already (send_backs: "
                           + str(route.cap - cap_extra)
                           + cap_given(cap_extra, run.lead) + ")"
                           + ("; " + capped if capped else "") + ",")
                elif fell:
                    why = (trace.switched_said(step, fell)
                           + "; the flow parks on it (on_fallback: park),")
                return stop(stops.PARKED,
                            why.rstrip(",") or "waiting for "
                            + park.named(waiting),
                            "parked", entry,
                            index="PARKED  " + flow + "  at " + step,
                            waiting=waiting, told=why, kind=trace.HELD,
                            hold=stops.park_by(
                                stops.BY_REDO_CAP if stuck
                                else stops.BY_FALLBACK if fell
                                else stops.BY_PAUSE))
            sent_back = out.verdict == "redo" and nxt
            already = kept = None
            if case_for and step == case_for["writer"]:
                named, coder = case_for["named"], case_for["coder"]
                new = wouldpass.added(case_for["before"], run.start)
                if new == [] and not sent_back and not case_for["again"]:
                    case_for["again"] = True
                    print(step + " added no case, sent back for it once more")
                    if step in before:
                        entry.changed = before[step] != snapshot.fingerprint(
                            run.workdir, own=state.RUNS)
                    trail.close(entry, "redo", why=step + " added no case for"
                                " what " + named + " named, back to " + step
                                + " once more", to=step)
                    record.mark(step, manifest.REDO, run_id, out.output)
                    record.save(run.budget)
                    run.gate_said[step] = wouldpass.none_added(
                        named, *case_for["missed"])
                    out = handed
                    came_from = step
                    continue
                wrong = case_for["missed"][0]
                ran = run.suite_of(coder) \
                    if nxt == coder and not sent_back and new else []
                for r in ran:
                    trail.timed(r.gate, step, getattr(r, "seconds", None),
                                r.ok, entry.seq, trace.issue_of(r),
                                getattr(r, "began", None))
                entry.case = wouldpass.held(
                    case_for, ran, wouldpass.alone(run, new)
                    if ran and not wouldpass.green(ran) else None)
                case_for = None
                if not new and not sent_back:
                    kept = wouldpass.no_case(step, named, coder, new)
                    run.gate_said[coder] = wouldpass.unheld(named, wrong)
                elif wouldpass.green(ran):
                    already = kept = wouldpass.passes_already(coder, ran)
                    run.gate_said.pop(coder, None)
                    nxt = route.next(named, EMPTY)
                if kept:
                    print(kept)
                    manifest.add(step_dir / "gates.md", kept + NEWLINE)
            if step in before:
                entry.changed = before[step] != snapshot.fingerprint(
                    run.workdir, own=state.RUNS)
            trail.close(entry, "redo" if sent_back else "ok", why=kept,
                        to=nxt)
            record.mark(step, manifest.REDO if sent_back else manifest.PASSED,
                        run_id, out.output, place=run.workdir, own=state.RUNS)
            record.save(run.budget)
            run.committer.step(step, flow)
            if nxt and not sent_back and run.lens_for(nxt) \
                    and run.role_for(step) == REVIEWER:
                # handed the reviewer before it, the next one would read a
                # verdict on the work instead of the work, and with the
                # same verdict twice it would be sent the same prompt
                out = handed
            if already:
                out = handed_to(named)
            came_from = step
            step = nxt
        so_far()
        lap.to("finish")
        broken, unfixed = sibling_unfixed(run)
        if broken is not None:
            entry = trail.open(RUNNER, [], run.provider, came_from, calls=0)
            entry.gates = [broken]
            print("  " + repr(broken))
            manifest.add(folder / "gates.md",
                         "## " + RUNNER + NEWLINE + repr(broken) + NEWLINE)
            trail.close(entry, "ok", planned=False)
        if unfixed:
            print("no test of the run shows a sibling mark broken")
            return stop(stops.PARKED, "needs a ruling: "
                        + unfixed.split(NEWLINE)[0][len("NEEDS: "):],
                        "parked",
                        entry=trail.open(came_from, [], used, came_from),
                        index="PARKED  " + flow + "  at " + came_from,
                        waiting="user", question=unfixed, kind=trace.ASKED,
                        by=SIBLING_END + came_from,
                        hold=stops.park_by(stops.BY_UNFIXED))
        moved = run.committed(came_from)
        if moved:
            print("stopped at the end: " + moved)
            return stop(stops.GATE, commits.GATE + ": " + moved, "gate failed",
                        entry=trail.open(came_from, [], used, came_from),
                        index="GATE  " + flow + "  " + commits.GATE + " at "
                        + came_from)
        closing = run.closing_claim()
        if closing:
            print("start tests changed after the operator's answer are asked"
                  " once, now the build is done")
            return stop(stops.PARKED, "needs a ruling: " + closing[0],
                        "parked",
                        entry=trail.open(came_from, [], used, came_from),
                        index="PARKED  " + flow + "  at " + came_from,
                        waiting="user", question=closing[1],
                        stopped_for="changed tests the run started with",
                        asked=closing[2], kind=trace.HELD,
                        hold=stops.park_by(stops.BY_TEST_EDIT))
        signed = signoff.check(run.workdir, run.signoff)
        if signed.state in (signoff.CONFLICT, signoff.UNCHECKED):
            cause = stops.MOVED if signed.state == signoff.CONFLICT \
                else stops.UNCHECKED
            print("not signed off: " + signed.why)
            return stop(cause, signed.why, "stopped",
                        entry=trail.open(came_from, [], used, came_from),
                        index=("MOVED  " if cause == stops.MOVED
                               else "UNCHECKED  ") + flow + "  "
                        + signed.target)
        return finish(flow, fm, run, out, started, run_id, pick_up, leave,
                      record, origin, signed=signed.lines(), ticks=ticks)
    except BaseException as e:
        cause = stops.of(e)
        full = disk_full(e)
        if cause == stops.EXCEPTION and not full:
            traceback.print_exc()
        at = step or came_from or todo[-1]
        forged = run.forged.pop(at, "")
        if cause == stops.OUTAGE:
            why = and_forged(outage_why(e), forged)
            print("provider outage at " + at + ": " + why)
            try:
                moved = selection.at_step(folder, at, "outage")
                if moved:
                    print(selection.said(at, moved))
            except (OSError, ValueError, KeyError, TypeError,
                    AttributeError) as bad:
                moved = None
                print("takeover not read: " + type(bad).__name__ + ": "
                      + str(bad))
            return stop(cause, why, "parked", trail.still_open(),
                        index="PARKED  " + flow + "  at " + at,
                        waiting="the limit to reset", takeover=moved)
        if cause == stops.INTERRUPT:
            why = "interrupted while " + at + " was running"
        elif cause == stops.BLOCKED:
            why = BLOCKED_WHY + str(e)
        else:
            why = full or type(e).__name__ + ": " + str(e)
        why = and_forged(why, forged)
        print("stopped at " + at + ": " + why)
        return stop(cause, why, "blocked" if cause == stops.BLOCKED
                    else "crashed", trail.still_open(),
                    index={stops.INTERRUPT: "INTERRUPTED  ",
                           stops.BLOCKED: "BLOCKED  "}.get(cause, "CRASHED  ")
                    + flow + "  at " + at)
