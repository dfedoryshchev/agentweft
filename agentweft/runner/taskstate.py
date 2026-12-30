"""the state a run is in, the same five words on every face, read off its
record by one table.

the words are the task states of MCP: `working`, `input_required`,
`completed`, `failed`, `cancelled`. a run that failed or was cancelled says
why in a `reason` from REASONS, and so does a run that completed with
something to say: `part` (work the request named left undone, or a defect
left on the request's own path), `declined` (a step refused with a cited
spec line) or `no_change`.

the exit code of a run is read from its state, never from its cause: the
journal, the result object, every face and the process's exit code read
the one table, so two readers of a stop cannot disagree. a cause added to
`stops.CAUSES` without a row here fails where it is read.

a failed route exits 4 and a run waiting for the operator 5 on the JSON
faces (`--output-format json` and `stream-json`), and both 2 on the text
one, `textual`: the text face's codes are read by programs written against
them, and move with those programs.
"""
from . import manifest, stops

WORKING = "working"
INPUT = "input_required"
COMPLETED = "completed"
FAILED = "failed"
CANCELLED = "cancelled"
STATES = (WORKING, INPUT, COMPLETED, FAILED, CANCELLED)

COULD_NOT_START = "could_not_start"
GATE = "gate"
BUDGET = "budget"
ROUTE = "route"
RECORD = "record"
INTERRUPTED = "interrupted"
FAULT = "fault"
PART = "part"
DECLINED = "declined"
NO_CHANGE = "no_change"
REASONS = (COULD_NOT_START, GATE, BUDGET, ROUTE, RECORD, INTERRUPTED, FAULT,
           PART, DECLINED, NO_CHANGE)

# exit 3 was done in part before a wait had a code of its own
EXIT_WAITING = 5

BY_CAUSE = {stops.GATE: (FAILED, GATE),
            stops.REFUSED: (FAILED, GATE),
            stops.PARKED: (INPUT, None),
            stops.OUTAGE: (FAILED, ROUTE),
            stops.BUDGET: (INPUT, None),
            stops.EXCEPTION: (FAILED, FAULT),
            stops.INTERRUPT: (CANCELLED, INTERRUPTED),
            stops.NO_ANSWER: (FAILED, FAULT),
            stops.DECLINED: (COMPLETED, DECLINED),
            stops.CONFLICT: (INPUT, None),
            stops.OVERLAP: (FAILED, GATE),
            stops.MOVED: (FAILED, GATE),
            stops.UNCHECKED: (FAILED, GATE),
            stops.OFF_TASK: (INPUT, None),
            stops.NO_CHANGE: (COMPLETED, NO_CHANGE),
            stops.NONE_AGAIN: (INPUT, None),
            stops.BLOCKED: (FAILED, ROUTE)}


def of_cause(cause):
    """-> (state, reason or None) of a run that stopped for `cause`."""
    return BY_CAUSE[stops.checked(cause)]


def of_record(record):
    """-> (state, reason or None) of a run from its manifest, None for a run
    that wrote none: it never started."""
    if record is None:
        return FAILED, COULD_NOT_START
    data = record.data
    if data.get("cancelled"):
        return CANCELLED, INTERRUPTED
    if data.get("state") == manifest.FINISHED:
        part = str(data.get("outcome") or "").startswith(stops.PART)
        return COMPLETED, PART if part else None
    if data.get("state") == manifest.STOPPED:
        stopped = data.get("stopped")
        cause = stopped.get("cause") if isinstance(stopped, dict) else None
        # a record edited by hand or written by a newer agentweft: every
        # start reads every run's record, so it may not raise here
        if not isinstance(cause, str) or cause not in stops.CAUSES:
            return FAILED, RECORD
        return of_cause(cause)
    return WORKING, None


def of_leg(state, reason, alive):
    """-> (state, reason) of a run whose newest leg's process is `alive`
    (None when no pid is kept to tell): a leg that died without saving its
    stop (killed, the power, out of memory) left a run no one works on,
    which is a fault, not work in progress."""
    if state == WORKING and alive is False:
        return FAILED, FAULT
    return state, reason


def of_ask(state, reason, record, asked):
    """-> (state, reason) of a run while a stop is `asked` of it: a leg
    that saved its stop as interrupted has not made the run cancelled, which
    is said only once nothing of the run runs and `cancelled` is written on
    its record (`door.settle`). until then it is still working."""
    if asked and state == CANCELLED and not (
            record is not None and record.data.get("cancelled")):
        return WORKING, None
    return state, reason


def of_record_asked(record):
    """-> (state, reason) of a run from its manifest, read through the stop
    standing for it (`of_ask`): what every reader outside door says."""
    from . import stopping

    state, reason = of_record(record)
    if record is None:
        return state, reason
    return of_ask(state, reason, record, stopping.held(record.origin))


def exit_of(state, reason=None, textual=False):
    """-> the exit code of a leg that ended in `state`; `textual` for the
    text face's codes."""
    if state == COMPLETED:
        return stops.EXIT_PART if reason == PART else stops.EXIT_OK
    if state == INPUT:
        return stops.EXIT_STOP if textual else EXIT_WAITING
    if state == CANCELLED:
        return stops.EXIT_INTERRUPT
    if state == FAILED:
        if reason == COULD_NOT_START:
            return stops.EXIT_START
        if reason == ROUTE and not textual:
            return stops.EXIT_ROUTE
        return stops.EXIT_STOP
    raise ValueError("not a state a leg ends in: " + repr(state))
