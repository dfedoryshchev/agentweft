"""why the step now going was sent back, kept with how often work was.

a run stopped by a provider's limit, a kill or a fault goes on with the
send-backs it had left (`begin.undecided`), so the go it picks up can be the
last one there is: that go has to be told why it is made, as it was the first
time. the counts and the words are put on the run's record together, as each
go starts (`keep`), so a record never holds a send-back spent and not its
reason. a reviewer's redo is not among the words: it is the reviewer's own
page, in the run's folder, and is read from there (`page`).
"""
import copy

from . import manifest, resume, wouldpass
from .config import verdict
from .handoff import Handoff

TOLD = "told"
CASE = "case"
COUNTS = "went_back"


def keep(record, run, route, case_for=None):
    """put on `record` how often work was sent back, what each step sent back
    is told at the end of its next prompt, and the case a reviewer sent for
    that is not held yet (`wouldpass.case`)."""
    record.data[COUNTS] = copy.deepcopy(route.counts)
    record.data[TOLD] = dict(run.gate_said)
    record.data[CASE] = dict((k, v) for k, v in case_for.items()
                             if k != "record") if case_for else None


def carry(run, route, found, start):
    """take what the leg `found` kept back onto `run` and `route`. -> (the
    page of the reviewer whose redo `start` goes again for, its step), None
    when it goes again for no redo."""
    route.carry(found.data.get(COUNTS))
    said = found.data.get(TOLD)
    run.gate_said.update(
        (step, words) for step, words in
        (said.items() if isinstance(said, dict) else ())
        if step in route.order and isinstance(words, str))
    run.case_for = case_of(run, route, found.data.get(CASE))
    return page(run, route, found, start)


def case_of(run, route, kept):
    """-> the case the leg before was on, None for none or one not in the
    form written."""
    if not isinstance(kept, dict) or any(
            kept.get(k) not in route.order
            for k in ("writer", "named", "coder")):
        return None
    missed, before = kept.get("missed"), kept.get("before")
    if not isinstance(missed, list) or len(missed) != 2 or not all(
            isinstance(m, str) for m in missed) or not (
            before is None or isinstance(before, dict)):
        return None
    out = dict(kept, again=bool(kept.get("again")))
    out["record"] = next(
        (c for c in getattr(run, "cases", None) or ()
         if c.get("seq") == out.get("seq") and c["step"] == out["named"]
         and c["writer"] == out["writer"]), None) or wouldpass.case(out, run)
    return out


def page(run, route, found, start):
    """-> (what the reviewer that sent the work back to `start` said, its
    step), read from the folder its step wrote it in, or None."""
    for by in route.order:
        entry = found.step(by) or {}
        if by == start or entry.get("state") != manifest.REDO \
                or route.sends_to(by) != start:
            continue
        said = resume.step_output(entry.get("in") or found.run, by)
        if verdict(said, asked=True) == "redo":
            return Handoff(run.role_for(by), said, "redo",
                           meta={"rulings": run.rulings()},
                           carried=list(run.constraints),
                           asked=list(run.questions),
                           answered=list(run.answered_asks)), by
    return None
