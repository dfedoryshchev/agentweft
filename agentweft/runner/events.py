"""a run's events: one stream, the same on every face, `runs/<id>/events.jsonl`.

    {"v": 1, "seq": 41, "ts": "<UTC>", "run": "<id>", "leg": 2,
     "type": "step.finished", "step": "<step id>", "data": {...}}

it adds no fact. each event is written by the call that writes the record
it stands for, and names that record:

- `run.started`, `leg.started`, `question.asked`, `leg.ended`, `run.ended`:
  `Manifest.save` (`manifest.json`), as the leg starts, parks and ends (the
  two starts carry the manifest's `gate_python`, when a gate of the flow
  starts a bare python: the file it starts and how it was found); a
  run being cancelled ends only when `door.settle` writes `cancelled`, and
  its `run.ended` carries the `proof` it was closed on. its `handoff.json`
  is null unless that file is there as it ends: `agentweft report <run>
  --json` writes it later
- `step.finished`: the line of `steps.jsonl` it names, by its number and the
  sha256 of the line as written
- `gate.result`: the line of `gates.jsonl` it names
- `question.answered`: the leg that takes the answer, as it starts (its
  `--answer` is the one decisions.md keeps)

a leg is one run folder. the run is named by the id its first leg took (the
manifest's `origin`), and its events count on across its legs in one
numbering, each leg's in its own folder. times are UTC.

events are written when `AGENTWEFT_EVENTS` is `1`: a face that reads them
(`--output-format json` or `stream-json`, the verbs that start a leg) sets
it for the legs it starts, so a run on the text face writes the files it
always wrote and nothing beside them.
"""
import datetime
import hashlib
import json
import os
import re
import sys
import threading
from pathlib import Path

V = 1
FILE = "events.jsonl"
ON = "AGENTWEFT_EVENTS"
TASK_BY = "AGENTWEFT_TASK_BY"
ANSWER_BY = "AGENTWEFT_ANSWER_BY"
START = "AGENTWEFT_START"

RUN_STARTED = "run.started"
LEG_STARTED = "leg.started"
STEP_FINISHED = "step.finished"
GATE_RESULT = "gate.result"
QUESTION_ASKED = "question.asked"
QUESTION_ANSWERED = "question.answered"
LEG_ENDED = "leg.ended"
RUN_ENDED = "run.ended"
TYPES = (RUN_STARTED, LEG_STARTED, STEP_FINISHED, GATE_RESULT, QUESTION_ASKED,
         QUESTION_ANSWERED, LEG_ENDED, RUN_ENDED)

# who wrote the task text, and how the operator's answer travelled, as a new
# run may record them; a record read back is never held to these, since
# older runs carry values no writer offers now
TASK_BY_VALUES = ("operator:cli",)
TASK_BY_PREFIX = "agent:"
ANSWER_BY_VALUES = ("operator:dialog", "operator:dialog-hooked",
                    "operator:cli", "lead")
ANSWER_BY_PREFIX = "relayed:"

_writing = threading.Lock()
# per folder: the run, the leg, the newest seq and the types written there
_KNOWN = {}


def on(folder=None, resumes=None):
    """whether events are written: asked for in the environment, or the
    leg in `folder` already has them, so a verb run from another process
    (a cancel) keeps its stream whole, or the leg it `resumes` has them, so
    a run started by a verb and answered from a terminal keeps one stream
    across its legs."""
    if os.environ.get(ON) == "1":
        return True
    if folder is not None and (Path(folder) / FILE).is_file():
        return True
    return bool(folder is not None and resumes and
                (Path(folder).parent / str(resumes) / FILE).is_file())


def task_by_wrong(value):
    """-> why `value` is not who can have written a task, "" when it is."""
    if value in TASK_BY_VALUES or (value or "").startswith(TASK_BY_PREFIX) \
            and len(value) > len(TASK_BY_PREFIX):
        return ""
    return (TASK_BY + "=" + str(value) + " is not who can write a task: "
            + ", ".join(TASK_BY_VALUES) + " or " + TASK_BY_PREFIX + "<client>")


def answer_by_wrong(value, source=False):
    """-> why `value` is not how an answer can have come, "" when it is.
    `source` for a value handed in from outside the run (a verb, the
    environment): `lead` is the runner's own mark for a hand-back it read,
    never something a caller says."""
    if source and value == "lead":
        return (ANSWER_BY + "=lead is the runner's own mark for an answer"
                " the run's lead gave under you decide; no caller can hand"
                " it in")
    if value in ANSWER_BY_VALUES or (value or "").startswith(
            ANSWER_BY_PREFIX) and len(value) > len(ANSWER_BY_PREFIX):
        return ""
    return (ANSWER_BY + "=" + str(value) + " is not how an answer comes: "
            + ", ".join(ANSWER_BY_VALUES) + " or " + ANSWER_BY_PREFIX
            + "<client>")


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def read(folder):
    """-> every event in one leg's folder, in order; a last line cut short
    by the process dying under it is left out."""
    path = Path(folder) / FILE
    if not path.is_file():
        return []
    out = []
    for text in path.read_bytes().decode("utf-8", "replace").split("\n"):
        if not text.strip():
            continue
        try:
            said = json.loads(text)
        except (ValueError, RecursionError):
            continue
        if isinstance(said, dict):
            out.append(said)
    return out


def known(folder, record=None):
    from . import manifest

    key = str(Path(folder).resolve())
    if key in _KNOWN:
        return _KNOWN[key]
    record = record or manifest.load(folder)
    legs, _ = manifest.legs(folder) if record is not None else ([folder], None)
    seq = 0
    for leg in legs:
        seq = max([seq] + [e.get("seq") or 0 for e in read(leg)])
    mine = read(folder)
    _KNOWN[key] = {"run": record.origin if record is not None
                   else Path(folder).name,
                   "leg": len(legs), "seq": seq,
                   "types": set(e.get("type") for e in mine)}
    return _KNOWN[key]


def emit(folder, kind, step=None, data=None, record=None):
    """append one event to the leg in `folder`; -> the event."""
    from agentweft.guardrails import redact

    from .manifest import after_cut

    with _writing:
        at = known(folder, record)
        at["seq"] = at["seq"] + 1
        event = {"v": V, "seq": at["seq"], "ts": now(), "run": at["run"],
                 "leg": at["leg"], "type": kind, "step": step,
                 "data": data or {}}
        Path(folder).mkdir(parents=True, exist_ok=True)
        path = Path(folder) / FILE
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(after_cut(path) + redact.kept_text(json.dumps(
                redact.redacted(event), ensure_ascii=False), FILE) + "\n")
        at["types"].add(kind)
        return event


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _task_by():
    said = os.environ.get(TASK_BY)
    return said if said and not task_by_wrong(said) else "operator:cli"


GUARD_VALUES = ("loaded", "not seen")


def start_said(environ=None):
    """-> what the face that started this run saw of its start, read from
    START: `task_shown` (the operator was shown the task first) and `guard`
    (the plugin's hooks ran in the session that started it). anything off
    those shapes is dropped whole: {} says nothing was seen either way. a
    `supervisor` pointer off its shape is dropped alone, the two labels
    kept."""
    environ = os.environ if environ is None else environ
    try:
        said = json.loads(environ.get(START) or "null")
    except ValueError:
        return {}
    if not isinstance(said, dict):
        return {}
    out = {}
    if said.get("task_shown") in (True, False):
        out["task_shown"] = said["task_shown"]
    if said.get("guard") in GUARD_VALUES:
        out["guard"] = said["guard"]
    if pointer_said(said.get("supervisor")):
        from agentweft.guardrails.redact import redacted

        out["supervisor"] = redacted(said["supervisor"])
    if set(said) - set(out) - {"supervisor"}:
        return {}
    return out


SHA256 = re.compile(r"^[0-9a-f]{64}$")


def pointer_said(said):
    """whether `said` is a pointer to the session that started a run, as
    the MCP server writes one: a client's name, a session id, the
    transcript's path with its sha256 and length (both null when it could
    not be read), and why one is missing. nothing else: never any text of
    the transcript."""
    if not isinstance(said, dict) or not isinstance(said.get("client"), str) \
            or not said["client"]:
        return False
    if set(said) - {"client", "session", "transcript", "why"}:
        return False
    if "session" in said and not isinstance(said["session"], str):
        return False
    if "why" in said and not isinstance(said["why"], str):
        return False
    t = said.get("transcript")
    if t is None:
        return "transcript" not in said
    if not isinstance(t, dict) or set(t) != {"path", "sha256", "bytes"} or \
            not isinstance(t["path"], str):
        return False
    if t["sha256"] is None and t["bytes"] is None:
        return True
    return isinstance(t["sha256"], str) and bool(SHA256.match(t["sha256"])) \
        and isinstance(t["bytes"], int) and not isinstance(t["bytes"], bool)


def _answer_by(answer):
    from . import ruling

    if ruling.handed_back(answer):
        return "lead"
    said = _relayed() or os.environ.get(ANSWER_BY)
    return said if said and not answer_by_wrong(said, source=True) \
        else "operator:cli"


def _relayed():
    """-> "relayed:<client>" for a leg given `--relayed <client>` (read off
    its own command line, so nothing it starts inherits it), "" else."""
    from agentweft.mcp.server import named

    from .begin import valued

    client = named(valued("--relayed"))
    return ANSWER_BY_PREFIX + client if client else ""


def saved(record):
    """the manifest of one leg was just written: write what it says that
    the leg's events do not yet."""
    if not on(record.folder, record.resumes):
        return
    from . import manifest, question, ruling, taskstate

    folder = record.folder
    seen = known(folder, record)["types"]
    data = record.data
    if LEG_STARTED not in seen:
        if not record.resumes and RUN_STARTED not in seen:
            task = record.task
            started = {
                "flow": data.get("flow"), "place": data.get("workdir"),
                "task_digest": manifest.of_text(task),
                "task_by": _task_by(),
                "selection": "selection.json"
                if (Path(folder) / "selection.json").is_file() else None,
                "record": manifest.FILE}
            if data.get("gate_python"):
                started["gate_python"] = data["gate_python"]
            started.update(data.get("start") or {})
            emit(folder, RUN_STARTED, data=started, record=record)
        answer, _ = ruling.answer_of(sys.argv)
        if answer is not None and record.resumes and ruling.carries_on(
                manifest.load(Path(folder).parent / record.resumes), answer):
            answer = None
        leg = {"resumes": record.resumes,
               "how": "answer" if answer is not None
               else ("resume" if record.resumes else "start"),
               "record": manifest.FILE}
        if data.get("gate_python"):
            leg["gate_python"] = data["gate_python"]
        emit(folder, LEG_STARTED, data=leg, record=record)
        if answer is not None and record.resumes:
            emit(folder, QUESTION_ANSWERED, data={
                "question": record.resumes, "answer": answer,
                "by": _answer_by(answer), "record": "decisions.md"},
                record=record)
    state, reason = taskstate.of_record_asked(record)
    stopped = data.get("stopped") or {}
    if state == taskstate.INPUT and QUESTION_ASKED not in seen:
        q = question.of_record(record)
        if q is not None:
            emit(folder, QUESTION_ASKED, step=stopped.get("step"),
                 data={"question": q, "record": manifest.FILE},
                 record=record)
    ended = data.get("outcome") is not None or data.get("cancelled")
    if state != taskstate.WORKING and ended and LEG_ENDED not in seen:
        emit(folder, LEG_ENDED, step=stopped.get("step"), data={
            "state": state, "reason": reason, "outcome": data.get("outcome"),
            "record": manifest.FILE}, record=record)
    if state in (taskstate.COMPLETED, taskstate.FAILED, taskstate.CANCELLED) \
            and ended and RUN_ENDED not in seen:
        said = {"state": state, "reason": reason,
                "outcome": data.get("outcome"), "cause": stopped.get("cause"),
                "handoff": {"md": "handoff.md", "json": "handoff.json"
                            if (Path(folder) / "handoff.json").is_file()
                            else None},
                "spend": data.get("spend") or {}, "record": manifest.FILE}
        if isinstance(data.get("cancelled"), dict):
            said["proof"] = data["cancelled"].get("proof")
        emit(folder, RUN_ENDED, step=stopped.get("step"), data=said,
             record=record)


def line_written(folder, number, text, written):
    """line `number` (from 1) of a leg's steps.jsonl was just written."""
    if not on(folder):
        return
    emit(folder, STEP_FINISHED, step=written.get("step"), data={
        "line": number, "digest": digest(text), "seq": written.get("seq"),
        "outcome": written.get("outcome"), "cause": written.get("cause"),
        "record": "steps.jsonl"})


def gate_written(folder, line):
    """`line` was just written as the last line of a leg's gates.jsonl."""
    if not on(folder):
        return
    text = (Path(folder) / "gates.jsonl").read_bytes().decode("utf-8",
                                                               "replace")
    number = len([t for t in text.split("\n") if t.strip()])
    emit(folder, GATE_RESULT, step=line.get("step"), data={
        "line": number, "gate": line.get("gate"), "ok": line.get("ok"),
        "issue": line.get("issue"), "record": "gates.jsonl"})


def legs_of(run, runs=None):
    """-> the folders of every leg of the run named `run` (its first leg's
    id, or any leg's), first leg first; [] for no such run."""
    from . import manifest, state

    runs = Path(runs or state.RUNS)
    first = manifest.load(runs / run)
    origin = first.origin if first is not None else run
    out, loaded = [], {}
    if runs.is_dir():
        for folder in runs.iterdir():
            m = manifest.load(folder) if folder.is_dir() else None
            if m is not None and m.origin == origin:
                out.append(folder)
                loaded[folder] = m
    if not out:
        return []
    by_name = dict((f.name, f) for f in out)
    ends = [f for f in out if not any(
        (loaded[g].resumes == f.name) for g in out)]
    newest = sorted(ends, key=lambda f: f.name)[-1]
    chain, _ = manifest.legs(newest)
    return [by_name.get(Path(f).name, Path(f)) for f in chain]


def of_run(run, since=0, runs=None):
    """-> every event of the run named `run` with a seq above `since`, in
    order, across its legs."""
    out = []
    for folder in legs_of(run, runs):
        out.extend(e for e in read(folder) if (e.get("seq") or 0) > since)
    return sorted(out, key=lambda e: e.get("seq") or 0)


def out_of_order(run, runs=None):
    """-> the events of the run named `run` written after their leg's
    `leg.ended` (its `run.ended` aside) or after the run's `run.ended`; []
    when every end is the last word of what it ends."""
    out = []
    for folder in legs_of(run, runs):
        ended = False
        for e in read(folder):
            if ended and e.get("type") != RUN_ENDED:
                out.append(e)
            ended = ended or e.get("type") == LEG_ENDED
    said = of_run(run, runs=runs)
    last = [e.get("seq") or 0 for e in said if e.get("type") == RUN_ENDED]
    if last:
        out.extend(e for e in said if (e.get("seq") or 0) > last[0]
                   and e not in out)
    return sorted(out, key=lambda e: e.get("seq") or 0)
