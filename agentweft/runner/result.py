"""what a run is now, read off its folders: the status of a run in progress
and the result object of one that ended, one shape on every face.

    {"type": "result", "v": 1, "run", "leg", "flow", "status", "reason",
     "exit", "head", "handoff": {"md", "json"}, "questions": [...],
     "decided_for_you": [...], "relayed": [...], "cost": {"usd", "kind"},
     "tokens", "wall_s", "selection"}

`run` is the id the run's first leg took, `leg` its newest leg's. `status`
and `reason` are the task state (`taskstate`); `exit` the code the JSON
faces exit with. `questions` are the open question objects (`question`),
`decided_for_you` every answer the operator did not give: the lead's under
"you decide", and one through a dialog a hook could have answered;
`relayed` every answer that is the operator's, passed on by a client. the
lists are read from the run's events, and each is null when any leg of the
run wrote none (it ran on the text face): a list read off part of a run
would say nothing was decided in the legs it cannot see. `cost.kind` says what the
dollars are: `priced`, `partly priced`, `unpriced` (never $0 for a run whose
calls had no price) or `nothing spent`. `gates_python`, only for a run
whose gates start a bare python, is the file each such name starts in its
newest leg and how it was found (`gates/interpreter.py`). `handoff_late`,
only for a run whose newest text of its handoff.md could not be written, or
that keeps an update of it beside the file, is
the line that says so, with what the run cost. a cancelled run has `spent`,
what it cost in words, a call the cancel cut off said beside it, and
`unanswered`, whether it waited on a question when it was cancelled. nothing here is
written: every field is read from a record the run already keeps.
"""
import json
from pathlib import Path

from . import events, manifest, question, state, stops, taskstate, underway

V = 1
TEXT_OR_NULL = {"type": ["string", "null"]}
SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "urn:agentweft:result:1",
    "title": "agentweft run result",
    "type": "object",
    "additionalProperties": False,
    "required": ["type", "v", "run", "leg", "flow", "status", "reason",
                 "exit", "outcome", "head", "handoff", "questions",
                 "decided_for_you", "cost", "tokens", "wall_s", "selection"],
    "properties": {
        "type": {"const": "result"},
        "v": {"const": V},
        "run": TEXT_OR_NULL, "leg": TEXT_OR_NULL, "flow": TEXT_OR_NULL,
        "status": {"enum": list(taskstate.STATES)},
        "reason": {"enum": list(taskstate.REASONS) + [None]},
        "exit": {"type": ["integer", "null"]},
        "outcome": TEXT_OR_NULL, "head": TEXT_OR_NULL,
        "handoff": {"type": "object", "additionalProperties": False,
                    "required": ["md", "json"],
                    "properties": {"md": TEXT_OR_NULL,
                                   "json": TEXT_OR_NULL}},
        "questions": {"type": "array", "items": {"type": "object"}},
        "decided_for_you": {"type": ["array", "null"],
                            "items": {"type": "object"}},
        "relayed": {"type": ["array", "null"], "items": {"type": "object"}},
        "cost": {"type": "object", "additionalProperties": False,
                 "required": ["usd", "kind"],
                 "properties": {"usd": TEXT_OR_NULL,
                                "kind": {"enum": ["priced", "partly priced",
                                                  "unpriced",
                                                  "nothing spent"]}}},
        "tokens": {"type": "object"},
        "wall_s": {"type": ["integer", "null"]},
        "selection": TEXT_OR_NULL,
        "handoff_late": {"type": "string"},
        "spent": {"type": "string"}, "unanswered": {"type": "boolean"},
        "alive": {"type": ["boolean", "null"]},
        "apart": {"enum": ["breakaway", "group", "session", None]},
        "stopping": {"type": "object", "required": ["by", "at"]},
        "proof": {"enum": ["job", "session", "ledger", "leg-exit", None]},
        "gates_python": {"type": "array", "items": {
            "type": "object", "required": ["name", "path", "by", "notes"]}}}}


def cost_of(spend):
    calls = int(spend.get("calls") or 0)
    unpriced = int(spend.get("unpriced") or 0) if not isinstance(
        spend.get("unpriced"), dict) else len(spend["unpriced"])
    priced = int(spend.get("priced_calls") or 0)
    if not calls:
        kind = "nothing spent"
    elif unpriced and not priced:
        kind = "unpriced"
    elif unpriced:
        kind = "partly priced"
    else:
        kind = "priced"
    usd = spend.get("usd")
    return {"usd": None if kind == "unpriced" else usd, "kind": kind}


def seconds_of(legs):
    """-> the seconds the journal says each leg took, summed; None when no
    leg has a line there."""
    path = Path(state.RUNS) / "journal.md"
    if not path.is_file():
        return None
    names = set(Path(f).name for f in legs)
    found = None
    for text in path.read_bytes().decode("utf-8", "replace").split("\n"):
        said = stops.read(text) if text.strip() else None
        if said is None or said.run not in names or said.kind == "running":
            continue
        try:
            secs = int(str(said.secs).rstrip("s"))
        except ValueError:
            continue
        found = (found or 0) + secs
    return found


def decided_for_you(answers):
    """-> the answers of `question.answered` events the operator did not
    give in person, each with how to reverse it."""
    out = []
    for e in answers:
        by = e["data"].get("by") or ""
        if by == "lead":
            said = "decided by the run's lead under the operator's you decide"
        elif by == DIALOG_HOOKED:
            said = ("came through a dialog that a hook in the client's settings"
                    " could have answered with no person")
        else:
            continue
        out.append({"question": e["data"].get("question"), "by": by,
                    "answer": e["data"].get("answer"), "said": said,
                    "reverse": "resume the run with another answer"})
    return out


def relayed(answers):
    """-> the answers of `question.answered` events a client relayed: each
    the operator's own answer, said as relayed by that client."""
    out = []
    for e in answers:
        by = e["data"].get("by") or ""
        if by.startswith(events.ANSWER_BY_PREFIX):
            out.append({"question": e["data"].get("question"), "by": by,
                        "answer": e["data"].get("answer"),
                        "said": "the operator's answer, relayed by "
                        + by[len(events.ANSWER_BY_PREFIX):]})
    return out


DIALOG_HOOKED = "operator:dialog-hooked"


def dollars(spend):
    """-> what the run's calls cost, in words: what their provider reported
    where it reported every one of them, else what the price table gives,
    said as a part when a call has no price."""
    from agentweft.guardrails.budget import Budget

    budget = Budget().restore(spend)
    money = budget.money()
    if not budget.calls:
        return "$0.00"
    if money["reported_usd"] is not None:
        return "$%.2f" % budget.reported
    if not budget.priced_calls:
        return "an amount not known: no call of it has a price"
    said = ("~" if money["estimated"] else "") + "$%.2f" % budget.usd
    return said if money["usd"] is not None else \
        said + " and more: " + str(sum(budget.unpriced.values())) + " of " \
        + str(budget.calls) + " calls have no price"


CUT_CALL = "a call the cancel cut off, its cost not known"
NO_CALL = ", with no call of it on the record"


def cut_call(record):
    """whether a cancel cut a call of the leg off before its provider said
    what it cost: the leg's last word on the step it was interrupted at is a
    pass that ran and counted nothing, or there is none (the leg was killed
    before it wrote one) and the leg had made a call: its record names a
    step at work, or a pass of it is written."""
    from . import chain

    if (record.data.get("stopped") or {}).get("cause") != stops.INTERRUPT:
        return False
    lines = chain.raw(record.folder)
    for text in reversed(lines):
        try:
            line = json.loads(text)
        except ValueError:
            continue
        if isinstance(line, dict) and line.get("cause") == stops.INTERRUPT:
            return bool(line.get("seconds")) and line.get("cost") is None \
                and not (line.get("tokens") or {}).get("counted")
    return bool(record.data.get("at_work") or lines)


def cost_said(record):
    """-> what the leg's run cost, in words (`dollars`), with the call a
    cancel cut off beside it. an interrupted leg with no call on its record
    says that: the note of the step at work can have failed to be written."""
    if not cut_call(record):
        stopped = (record.data.get("stopped") or {}).get("cause")
        return dollars(record.spend) + (
            NO_CALL if stopped == stops.INTERRUPT
            and not record.spend.get("calls") else "")
    return (dollars(record.spend) + " and " if record.spend.get("calls")
            else "") + CUT_CALL


def handoff_late(record, waits=False):
    """-> the line that says a leg's handoff.md is not its newest text, with
    what the run cost, which that file may hold as it was before; "" for one
    that is and holds every update. `waits` for a run that stopped to
    ask."""
    behind = manifest.handoff_behind(record.folder)
    apart = manifest.earlier(record.folder)
    if behind != manifest.HELD:
        if behind:
            apart = apart + [manifest.LATE]
        if not apart:
            return ""
        many = len(apart) > 1
        said = "updates of it" if many else "its last update" if behind \
            else "an update of it"
        return ("handoff.md was changed after " + said + " could not be"
                " written, so " + ("those updates are" if many
                                   else "that update is")
                + " not written over it: " + ("they are" if many else "it is")
                + " in " + " and ".join(apart) + ". the run cost "
                + cost_said(record))
    end = "stop" if waits else "end"
    line = ("handoff.md could not be updated and is older than the run's "
            + end + " (another program may hold it open): the run cost "
            + cost_said(record) + ". its last update is kept in "
            + manifest.LATE + ", and `agentweft status "
            + str(record.origin) + "` writes it in once"
            " the file is free")
    if len(apart) == 1:
        line += ("; an earlier one, which handoff.md was changed after, is not"
                 " written in: it is in " + apart[0])
    elif apart:
        line += ("; earlier ones, which handoff.md was changed after, are not"
                 " written in: they are in " + " and ".join(apart))
    return line


def head_of(folder):
    from . import summary

    path = manifest.newest_handoff(folder)
    if not path.is_file():
        return None
    from .resume import text_of

    try:
        lines = text_of(path).split("\n")
    except OSError as e:
        return path.name + " could not be read: " + type(e).__name__
    return "\n".join(summary.top(lines))


NOT_SHOWN = ("the task was not shown to the operator before the start: no"
             " start notice of the client's plugin ran for it")
CUT_SHORT = ("the task was not shown to the operator before the start, as far"
             " as the record says: the start notice of the client's plugin"
             " began and did not say it was handed over")
NO_GUARD = ("the guard that refuses edits beside a run was not seen in the"
            " session that started it")


def start_lines(said):
    """-> the head's lines on what the run's start did not show: read off
    its `run.started`, nothing for a record that kept no word of it."""
    data = next(((e.get("data") or {}) for e in said
                 if e.get("type") == events.RUN_STARTED), {})
    out = []
    if data.get("task_shown") is False:
        out.append(CUT_SHORT if data.get("guard") == "loaded" else NOT_SHOWN)
    if data.get("guard") == "not seen":
        out.append(NO_GUARD)
    return out


def headed(head, said):
    lines = start_lines(said)
    if head is None or not lines:
        return head
    return head + "\n\n" + "\n".join(lines)


def cut_off(found):
    """`found`, a result object read while its leg said it was working, for
    a leg whose process is gone: it takes the head the leg's last finished
    step left, which nobody is handed while the run works. -> the step that
    head names, "" when the leg left none."""
    now = of_run(found["leg"], gone=True)
    found.update(head=now["head"], handoff=now["handoff"])
    lines = (now["head"] or "").split("\n")
    return underway.cut_after(lines) if underway.is_one(lines) else ""


def of_run(run, runs=None, gone=False):
    """-> the result object of the run named `run` (its first leg's id or
    any leg's), None for no such run. a working run's head under way
    (`underway`) is left out unless its process is `gone`."""
    folders = events.legs_of(run, runs)
    if not folders:
        return None
    newest = folders[-1]
    record = manifest.load(newest)
    status, reason = taskstate.of_record(record)
    asked = []
    if status == taskstate.INPUT:
        q = question.of_record(record)
        asked = [q] if q is not None else []
    said = [e for f in folders for e in events.read(f)]
    answers = [e for e in said if e.get("type") == events.QUESTION_ANSWERED]
    seen = all((f / events.FILE).is_file() for f in folders)
    spend = record.data.get("spend") or {}
    selection = newest / "selection.json"
    head = head_of(newest)
    held = status == taskstate.WORKING and not gone and underway.is_one(
        (head or "").split("\n"))
    out = {"type": "result", "v": V, "run": record.origin,
            "leg": record.run, "flow": record.data.get("flow"),
            "status": status, "reason": reason,
            "exit": None if status == taskstate.WORKING
            else taskstate.exit_of(status, reason),
            "outcome": record.data.get("outcome"),
            "head": headed(None if held else head, said),
            "handoff": {"md": str(newest / "handoff.md")
                        if (newest / "handoff.md").is_file() and not held
                        else None,
                        "json": str(newest / "handoff.json")
                        if (newest / "handoff.json").is_file() else None},
            "questions": asked,
            "decided_for_you": decided_for_you(answers) if seen else None,
            "relayed": relayed(answers) if seen else None,
            "cost": cost_of(spend),
            "tokens": {"counted": spend.get("counted"),
                       "estimated": spend.get("estimated")},
            "wall_s": seconds_of(folders),
            "selection": str(selection) if selection.is_file() else None}
    if record.data.get("gate_python"):
        out["gates_python"] = record.data["gate_python"]
    if status == taskstate.CANCELLED and record.data.get("cancelled"):
        out["spent"] = cost_said(record)
        out["unanswered"] = question.of_record(record) is not None
    late = "" if status == taskstate.WORKING else handoff_late(
        record, status == taskstate.INPUT)
    if late:
        out["handoff_late"] = late
    return out


def refused(flow, why, code=stops.EXIT_START):
    """-> the result object of a leg refused before it started a run."""
    return {"type": "result", "v": V, "run": None, "leg": None, "flow": flow,
            "status": taskstate.FAILED, "reason": taskstate.COULD_NOT_START,
            "exit": code, "outcome": None, "head": why,
            "handoff": {"md": None, "json": None}, "questions": [],
            "decided_for_you": [], "relayed": [], "cost": cost_of({}),
            "tokens": {"counted": None, "estimated": None}, "wall_s": None,
            "selection": None}
