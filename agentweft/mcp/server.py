"""the MCP server: a session (any MCP client) starts, waits on, answers and
cancels agentweft runs, and reads what the flows did.

revision 2026-07-28 over stdio: every request carries its protocol version
and the client's capabilities in `_meta`, and the server keeps nothing
between requests. a run lives in its folders (`runner/door.py`), so a
server process started fresh answers for a run another one started. an
`initialize` selects the older handshake for that process instead, and the
tools then answer with data.

a run is an MCP task when the request that starts it carries the tasks
extension (`io.modelcontextprotocol/tasks`); its id is the run's. a parked
run is `input_required`, its question asked as a form, and the answer comes
back through `tasks/update`. without the extension the call waits for the
leg to park or end; a park then comes back as an `input_required` result
the client answers by calling again, or, to a client that asks no person,
as the question objects for `run_answer` to relay.

hand rolled, as before: request and reply over line delimited json, and a
dependency for a few hundred lines of dict handling is one more install
every user pays for.
"""
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

from agentweft.guardrails import police
from agentweft.runner import (door, question, state, stopping, stops,
                              taskstate)

from . import hooked, transport, window

PROTOCOL = "2026-07-28"
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
NAME = "agentweft"
TASKS = "io.modelcontextprotocol/tasks"
META_VERSION = "io.modelcontextprotocol/protocolVersion"
META_CAPS = "io.modelcontextprotocol/clientCapabilities"
META_CLIENT = "io.modelcontextprotocol/clientInfo"
META_SERVER = "io.modelcontextprotocol/serverInfo"

INVALID = -32602
NO_METHOD = -32601
UNSUPPORTED = -32022
MISSING_CAPABILITY = -32021
TASK_METHODS = ("tasks/get", "tasks/update", "tasks/cancel")
# a run that failed is a task error of the application's own, outside the
# range JSON-RPC and MCP keep
RUN_FAILED = 1
# how long a cancel waits for the run to stop before it answers; a run not
# stopped by then is answered as still working, asked to stop
CANCEL_WAIT = 2

# the flows a client may start when the operator's file names none: the two
# coding flows and the three that read and report
FLOWS = ("fix-with-test", "build-feature", "weekly-digest", "ops-check",
         "summarise-and-check")
POLL_MS = 2000
# a blocking call returns before a client's idle limit can end it; the run
# goes on, and run_wait picks it up again
WAIT_S = 25 * 60
# what one result may carry: the head and the paths, never a handoff
MOST = 20000


class Refused(Exception):
    def __init__(self, code, message, data=None):
        Exception.__init__(self, message)
        self.code, self.data = code, data


def info():
    from importlib import metadata

    try:
        version = metadata.version("agentweft")
    except metadata.PackageNotFoundError:
        version = "0"
    return {"name": NAME, "version": version}


def operator_mcp():
    """-> the `mcp:` block of the operator's connectors file, {} when it
    has none. a project's file never sets it: which flows a client may
    start, and where, is the operator's to say."""
    from agentweft.providers import connectors

    return connectors.operator().get("mcp") or {}


def allowed():
    return list(operator_mcp().get("flows") or FLOWS)


def roots():
    """-> the folders a run may be started in, and under: the operator's
    `mcp: places:`, else the folder the server was started in."""
    named = operator_mcp().get("places")
    return [Path(p).expanduser().resolve() for p in named] if named \
        else [Path(os.getcwd()).resolve()]


def flows_root():
    """-> the folder the flows a client starts are read from: the
    operator's `mcp: flows_root:`, else the flows beside this install (a
    clone's `flows/`). never the folder the server was started in, which is
    the session's, so a repository's own `flows/` could supply the steps
    behind a name the operator allowed. raises ValueError for a root that
    is not a full path to a folder."""
    named = operator_mcp().get("flows_root")
    if named is None:
        return (state.HERE.parent / "flows").resolve()
    p = Path(named).expanduser()
    if not p.is_absolute() or not p.is_dir():
        raise ValueError("mcp: flows_root: should be the full path of a"
                         " folder of flows, not " + str(named))
    return p.resolve()


def rooted():
    """point every leg this process starts at `flows_root()`."""
    from agentweft.runner import prompts

    prompts.FLOW_ROOT[0] = str(flows_root())


def placed(place):
    """-> the folder `place` names, checked to be one a run may start in.
    raises Refused for anything else."""
    if not isinstance(place, str) or not place.strip():
        raise Refused(INVALID, "place is the full path of the folder the run"
                      " works in")
    p = Path(place).expanduser()
    if not p.is_absolute():
        raise Refused(INVALID, "place should be a full path: " + place)
    p = p.resolve()
    if not p.is_dir():
        raise Refused(INVALID, "no folder at " + str(p))
    for root in roots():
        if p == root or root in p.parents:
            return p
    raise Refused(INVALID, str(p) + " is outside the folders a run may start"
                  " in: " + ", ".join(str(r) for r in roots())
                  + " (mcp: places: in the operator's connectors file)")


def client_of(params):
    """-> the client's name as the record keeps it: `relayed:<it>` and
    `agent:<it>`. self-reported and for the record only: it decides
    nothing."""
    said = ((params.get("_meta") or {}).get(META_CLIENT) or {})
    name = said.get("name") if isinstance(said, dict) else None
    return named(name) or "mcp-client"


def named(name):
    """-> a client's name as the record keeps it, "" for none: no `:` in
    it, so it can never read as another source."""
    return re.sub(r"[^A-Za-z0-9._-]+", "-", str(name or "")).strip("-")[:64]


def caps_of(params):
    return (params.get("_meta") or {}).get(META_CAPS) or {}


def tasks_on(params, legacy):
    return not legacy and TASKS in (caps_of(params).get("extensions") or {})


def elicits(params, legacy):
    said = caps_of(params).get("elicitation")
    if legacy or not isinstance(said, dict):
        return False
    return not said or "form" in said


def tools():
    flows = allowed()
    run = {"type": "string", "description": "the run's id, as run_start"
           " returned it"}
    w = window.current()
    if w is not None:
        return window_tools(w, flows, run)
    return [
        {"name": "run_start",
         "description": "start an agentweft run of one allowed flow on a task,"
         " in a folder. returns the run's id at once as a task where the"
         " client takes tasks; else it waits until the run asks a question"
         " or ends. give it nothing but these three.",
         "inputSchema": {
             "type": "object", "additionalProperties": False,
             "required": ["flow", "place"],
             "properties": {
                 "flow": {"type": "string", "enum": flows},
                 "task": {"type": "string", "description": "what the run is"
                          " for, as the operator said it"},
                 "task_file": {"type": "string", "description": "a file"
                               " holding the task, instead of task"},
                 "place": {"type": "string", "description": "the full path"
                           " of the folder the run works in"}}}},
        {"name": "run_wait",
         "description": "wait until the run asks a question or ends, then"
         " return its state, its open question and the handoff's path. call"
         " nothing else while waiting.",
         "inputSchema": {"type": "object", "additionalProperties": False,
                         "required": ["run"], "properties": {"run": run}}},
        {"name": "run_answer",
         "description": "relay the operator's answer to the run's open"
         " question, as they gave it: an option id and their words. it is"
         " recorded as relayed by this client. never answer for them.",
         "inputSchema": {
             "type": "object", "additionalProperties": False,
             "required": ["run", "question", "option"],
             "properties": {
                 "run": run,
                 "question": {"type": "string", "description": "the open"
                              " question's id"},
                 "option": {"type": "string", "description": "one of the"
                            " question's option ids"},
                 "text": {"type": "string", "description": "the operator's"
                          " words, where the option needs them"}}}},
        {"name": "run_cancel",
         "description": "cancel the run: its leg is stopped and the run"
         " closed",
         "inputSchema": {"type": "object", "additionalProperties": False,
                         "required": ["run"], "properties": {"run": run}}}]


def window_tools(w, flows, run):
    """-> the lead's window's tools: start, wait, cancel. no answer tool
    (a question is the operator's, by dialog, typed line or terminal), and
    no tool takes task text unless the window's hooks did not run."""
    start = {"flow": {"type": "string", "enum": flows}}
    if w.get("held"):
        start["utterances"] = {
            "type": "array", "minItems": 1,
            "items": {"type": "string", "pattern": "^u-[0-9]+$"},
            "description": "the ids agentweft gave the operator's typed"
            " messages that state the task, in order"}
        said = ("start an agentweft run of one allowed flow on the task the"
                " operator typed, named by the ids of those messages; it"
                " works in this window's folder")
    else:
        start["task"] = {"type": "string", "description": "the operator's"
                         " words exactly as typed; the run records them as"
                         " written by the window's model"}
        said = ("start an agentweft run of one allowed flow on the"
                " operator's words; this window's hooks did not run, so the"
                " run records the task as written by the window's model")
    return [
        {"name": "run_start", "description": said,
         "inputSchema": {"type": "object", "additionalProperties": False,
                         "required": sorted(start), "properties": start}},
        {"name": "run_wait",
         "description": "wait until one of this window's runs asks a"
         " question or ends, then return its state and its marker line",
         "inputSchema": {"type": "object", "additionalProperties": False,
                         "required": ["run"], "properties": {"run": run}}},
        {"name": "run_cancel",
         "description": "cancel one of this window's runs when the operator"
         " asks: its leg is stopped and the run closed",
         "inputSchema": {"type": "object", "additionalProperties": False,
                         "required": ["run"], "properties": {"run": run}}}]


def view(found):
    """-> what a tool's result says of a run: its state, the open
    questions, the head and the paths; never the handoff's text. in the
    lead's window also the marker line its model prints and who wrote the
    task."""
    keep = ("run", "leg", "flow", "status", "reason", "exit", "outcome",
            "head", "handoff", "questions", "decided_for_you", "cost")
    out = dict((k, found.get(k)) for k in keep)
    for k in ("stopping", "proof", "place"):
        if found.get(k):
            out[k] = found[k]
    if out.get("head") and len(out["head"]) > MOST:
        out["head"] = out["head"][:MOST] + "\n[cut: the head is in the" \
            " handoff file]"
    if window.current() is not None and found.get("run"):
        out["marker"] = window.marker(found["run"])
        out["task_by"] = window.task_by(found["run"])
        if out["task_by"] == "window-model":
            out["said"] = ("the task text was written by the window's model,"
                           " not typed by the operator: this window's hooks"
                           " did not run")
    if policed(found):
        out = data_marked(out, "run " + str(found.get("run")))
    return out


def policed(found):
    run = found.get("run")
    return bool(run) and police.was_on(Path(state.RUNS) / run)


# the fields of a view that hold words a model wrote or read
WORDS = ("head", "text", "quote", "answer")


def data_marked(value, source):
    """-> `value` with every field of WORDS wrapped as data: a client may
    hand the structured half of a result to its model as it is."""
    if isinstance(value, dict):
        return dict((k, police.untrusted(v, source)
                     if k in WORDS and isinstance(v, str) and v
                     else data_marked(v, source)) for k, v in value.items())
    if isinstance(value, list):
        return [data_marked(v, source) for v in value]
    return value


def shown(found):
    """-> the text a client shows for a run, marked as data where a model's
    words are in it."""
    text = json.dumps(view(found), ensure_ascii=False, indent=1)
    if policed(found):
        return police.untrusted(text, "run " + str(found.get("run")))
    return text


def called(found, error=False):
    return {"content": [{"type": "text", "text": shown(found)}],
            "structuredContent": view(found), "isError": bool(error)}


def said(text, error=True):
    return {"content": [{"type": "text", "text": text}], "isError": error}


def stamp(path):
    try:
        t = Path(path).stat().st_mtime
    except (OSError, TypeError):
        t = time.time()
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def now_of(run):
    """-> the run's result object as a task sees it: a leg an answer just
    started counts as working before it has written anything."""
    found = door.status(run)
    if found is None:
        return None
    if found["status"] == taskstate.INPUT and door.pending(run, found["leg"]):
        again = door.status(run)
        if again is not None and again["leg"] != found["leg"]:
            return again
        found = dict(found, status=taskstate.WORKING, reason=None,
                     exit=None, questions=[])
    return found


NO_YOU_DECIDE = {
    question.NO_LEAD: "this flow names no lead",
    question.UNREAD: "the run's flow could not be read to tell whether it"
    " names a lead",
    question.UNSAID: "the flow named no lead, or could not be read, when"
    " the question was asked"}
NAMED = re.compile(r"[\w./\\-]+\.\w+:\d+")


def asking(q, source=None):
    """-> the elicitation that asks `q` of a person: its own words, the
    cited lines (or that it cites none), and one choice (titled options, the
    recommended one first) and one text, or the text alone when the one
    answer is words. it says that a decline leaves the run parked and how to
    answer later, and, in a flow with no lead, why there is no "you
    decide". `source` names a policed run: the words are then marked as
    data."""
    form = question.form(q)
    choice = form["properties"]["option"]
    titled = [{"const": i, "title": t}
              for i, t in zip(choice["enum"], choice["enumNames"])]
    lines = [q.get("text") or ""]
    for c in q.get("cites") or []:
        lines.append(("%s:%s \"%s\"" % (c["file"], c["line"], c["quote"]))
                     if "file" in c else c.get("text", ""))
    words = "\n".join(l for l in lines if l)
    if source:
        words = police.untrusted(words, source)
    if words and not words.endswith("\n"):
        words = words + "\n"
    if not q.get("cites"):
        words = words + ("no CITES line: the lines its words name were not"
                         " checked\n" if NAMED.search(q.get("text") or "")
                         else "cites nothing: no spec or test line was named"
                         " for it\n")
    words = words + "asked by " + str(q.get("from")) + " at " \
        + str(q.get("step"))
    why = question.leadless(q)
    if why:
        words = words + "\n" + NO_YOU_DECIDE[why] + ", so there is no \"you" \
            " decide\": only the operator's answer carries the run on"
    ids = choice["enum"]
    words = words + "\nDecline or Esc leaves the run parked; answer it later" \
        " from /tasks, or with agentweft answer " + str(q.get("id")) \
        + " --option " + (ids[0] if len(ids) == 1 else "<one of: "
                          + ", ".join(ids) + ">") + " --text \"...\""
    text = {"type": "string", "title": "words"}
    if question.words_only(q):
        schema = {"type": "object", "required": ["text"],
                  "properties": {"text": text}}
    else:
        schema = {"type": "object", "required": ["option"],
                  "properties": {"option": {"type": "string",
                                            "title": "answer",
                                            "oneOf": titled},
                                 "text": text}}
    return {"method": "elicitation/create", "params": {
        "mode": "form", "message": words, "requestedSchema": schema}}


ASKED_TO_STOP = "asked to stop: not every process of the run is shown" \
    " stopped yet"


def stop_said(found):
    """-> the statusMessage of a run asked to stop: once its legs were ended
    from outside and given their time to be gone, the pids still seen."""
    at = (found.get("stopping") or {}).get("at")
    if not isinstance(at, (int, float)) or time.time() < \
            at + stopping.ASKED_WAIT + stopping.KILLED_WAIT:
        return ASKED_TO_STOP
    _, rest = door.read_legs(found["run"])
    pids = sorted(set(p for said in rest.values() for p in said))
    if not pids:
        return ASKED_TO_STOP
    return ("asked to stop: its legs were ended from outside and processes "
            + ", ".join(str(p) for p in pids) + " still run")


def task_of(found):
    """-> the task object of a run (`tasks/get`'s result)."""
    run = found["run"]
    folder = Path(state.RUNS) / run
    out = {"taskId": run, "status": found["status"],
           "statusMessage": stop_said(found) if found.get("stopping") else (
               found.get("outcome") or found["status"]),
           "createdAt": stamp(folder), "lastUpdatedAt": stamp(
               Path(state.RUNS) / (found.get("leg") or run) / "manifest.json"),
           "ttlMs": None, "pollIntervalMs": POLL_MS}
    if found["status"] == taskstate.INPUT:
        out["inputRequests"] = dict((q["id"], asked(q, found))
                                    for q in found["questions"])
    elif found["status"] == taskstate.COMPLETED:
        out["result"] = called(found)
    elif found["status"] == taskstate.FAILED:
        out["error"] = {"code": RUN_FAILED,
                        "message": "the run failed: " + str(found["reason"]),
                        "data": view(found)}
    return out


ASKED = threading.local()


def waited(run, until=None):
    """-> the run's result object once it is not working, once `until` (a
    monotonic time) passes, or once the client cancels the request that
    waits."""
    until = time.monotonic() + WAIT_S if until is None else until
    stop = getattr(ASKED, "stop", None) or threading.Event()
    while True:
        found = now_of(run)
        if found is None or found["status"] != taskstate.WORKING:
            return found
        if time.monotonic() >= until or stop.is_set():
            return found
        stop.wait(POLL_MS / 4000.0)


def run_start(args, params, legacy):
    flow = args.get("flow")
    if flow not in allowed():
        return said("not a flow this server starts: " + str(flow)
                    + ". it starts: " + ", ".join(allowed()))
    task, task_file = args.get("task"), args.get("task_file")
    if task is not None and task_file is not None:
        return said("give task or task_file, not both")
    if task_file is not None:
        try:
            task = Path(str(task_file)).read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError) as e:
            return said("task_file could not be read: " + type(e).__name__)
    if task is not None and not isinstance(task, str):
        return said("task is text")
    try:
        place = placed(args.get("place"))
        got = door.start(flow, task=task, place=str(place),
                         task_by="agent:" + client_of(params), detached=True)
    except Refused as e:
        return said(str(e))
    except ValueError as e:
        return said(str(e))
    run = got["run"]
    if tasks_on(params, legacy):
        return dict(task_of({"run": run, "status": taskstate.WORKING,
                             "outcome": "leg 1 running", "leg": run}),
                    resultType="task")
    return parked(waited(run), params, legacy)


def parked(found, params, legacy):
    """-> the result of a call that waited: an input_required result for a
    client that asks a person, else the run's state as data."""
    if found is None:
        return said("no such run")
    if found["status"] == taskstate.INPUT and found["questions"] and \
            elicits(params, legacy):
        q = found["questions"][0]
        return {"resultType": "input_required",
                "inputRequests": {q["id"]: asked(q, found)},
                "requestState": json.dumps({"run": found["run"],
                                            "question": q["id"]})}
    return called(found, error=found["status"] == taskstate.FAILED)


def answered(found, responses, by):
    """answer the run's open question from `responses` (an elicitation's
    results keyed by question id); -> what was done, None when nothing in
    them answers it (declined, cancelled, or another key)."""
    if found is None or found["status"] != taskstate.INPUT or \
            not found["questions"]:
        return None
    q = found["questions"][0]
    got = (responses or {}).get(q["id"])
    if not isinstance(got, dict) or got.get("action") != "accept":
        return None
    option, text = question.from_form(q, got.get("content"))
    return door.answer(found["run"], option, text, question_id=q["id"],
                       by=by, detached=True)


def retried(args, params, legacy):
    """a plain call carrying the answer to the park it returned (MRTR)."""
    try:
        held = json.loads(params.get("requestState") or "")
        run, qid = held["run"], held["question"]
    except (ValueError, TypeError, KeyError):
        raise Refused(INVALID, "requestState is not one this server wrote")
    found = now_of(run)
    if found is None or not found["questions"] or \
            found["questions"][0]["id"] != qid:
        raise Refused(INVALID, "that question is no longer open")
    try:
        done = answered(found, params.get("inputResponses"),
                        dialog_by(found.get("place")))
    except ValueError as e:
        return said(str(e))
    if done is None:
        return called(found)
    return parked(waited(run), params, legacy)


def no_run(run):
    """-> the error for `run`, the id of no run: a client may hand back a
    task id of its own, so it says the run id is the taskId run_start gave,
    and names the runs in progress in the folders this server starts runs
    in."""
    try:
        mine = roots()
    except (OSError, ValueError):
        mine = []
    busy = sorted(r for p, r in door.working().items()
                  if any(p == root or root in p.parents for root in mine))
    return said(str(run) + " is no run here. a client's own task id is not"
                " the run id: the run id is the taskId run_start returned. "
                + ("in progress: " + ", ".join(busy) if busy else
                   "no run is in progress in the folders this server starts"
                   " runs in"))


def run_wait(args, params, legacy):
    run = str(args.get("run") or "")
    found = waited(run)
    if found is None:
        return no_run(run)
    return called(found, error=found["status"] == taskstate.FAILED)


def held_here(found):
    """-> the refusal for an answer from a session to the run `found`, ""
    when its folder's own settings carry no hook."""
    if not (found and found.get("place") and hooked.in_folder(found["place"])):
        return ""
    q = (found.get("questions") or [{}])[0]
    return hooked.refused(found.get("run"),
                          [o.get("id") for o in q.get("options") or []])


def run_answer(args, params, legacy):
    found = door.status(str(args.get("run") or ""))
    if held_here(found):
        return said(held_here(found))
    try:
        got = door.answer(str(args.get("run") or ""), args.get("option"),
                          args.get("text") or "",
                          question_id=args.get("question"),
                          by="relayed:" + client_of(params), detached=True)
    except ValueError as e:
        return said(str(e))
    return said("answered; " + got["leg"] + " carries " + got["run"]
                + " on. run_wait for what comes next", error=False)


def cancelled(run, by):
    """-> a tool's result for a cancel of `run`: the run's state once it is
    closed, or still working and asked to stop when it has not stopped
    within CANCEL_WAIT (run_wait or a later cancel reads it closed); an
    error carrying the pids when it still runs after its legs were ended
    from outside; the run as it ended when it already had."""
    if door.status(run) is None:
        return no_run(run)
    try:
        found = door.cancel(run, by=by, wait=CANCEL_WAIT)
    except door.Ended as e:
        return called(e.found) if e.found else said(str(e), error=False)
    except door.StillRuns as e:
        out = said(str(e))
        out["structuredContent"] = {"run": run, "pids": e.pids}
        return out
    except ValueError as e:
        return said(str(e))
    return called(found)


def run_cancel(args, params, legacy):
    return cancelled(str(args.get("run") or ""),
                     "relayed:" + client_of(params))


TOOLS = {"run_start": run_start, "run_wait": run_wait,
         "run_answer": run_answer, "run_cancel": run_cancel}


def dialog_by(place=None):
    """-> how an answer through a dialog came: where an Elicitation hook in
    the operator's user settings could answer it with no person (read again
    at each answer: a hook added mid-session runs too), it is marked so.
    raises ValueError when the run's folder carries such a hook in its own
    settings: then no answer from a session is taken there."""
    w = window.current()
    if w:
        return "operator:dialog-hooked" if w.get("dialog_hooked") or \
            window.dialog_hooked() else "operator:dialog"
    if place and hooked.in_folder(place):
        raise ValueError(hooked.FOLDER_HOOK)
    return "operator:dialog-hooked" if hooked.dialog_hooked() \
        else "operator:dialog"


def asked(q, found):
    """-> the elicitation for `q` of the run `found`, saying so when the
    run's folder refuses an answer from a session."""
    source = ("run " + str(found["run"])) if policed(found) else None
    out = asking(q, source)
    if found.get("place") and hooked.in_folder(found["place"]):
        out["params"]["message"] += "\n" + hooked.FOLDER_HOOK
    return out


def window_place(w):
    """-> the window's folder, checked as any place is when the operator's
    file names the places a run may start in."""
    place = Path(w.get("place") or "")
    if not place.is_absolute() or not place.is_dir():
        raise Refused(INVALID, "this window's folder is gone: "
                      + str(w.get("place")))
    if operator_mcp().get("places"):
        return placed(str(place))
    return place.resolve()


def window_start(args, params, legacy, w):
    if w.get("broken"):
        return said(w["broken"])
    flow = args.get("flow")
    if flow not in allowed():
        return said("not a flow this server starts: " + str(flow)
                    + ". it starts: " + ", ".join(allowed()))
    takes = ("flow", "utterances") if w.get("held") else ("flow", "task")
    extra = sorted(set(args) - set(takes))
    if extra:
        return said("run_start in this window takes " + " and ".join(takes)
                    + " only, not " + ", ".join(extra))
    taken = []
    try:
        if w.get("held"):
            task = window.task_of(w["window"], args.get("utterances"))
            task_by = "operator:typed"
        else:
            task = args.get("task")
            if not isinstance(task, str) or not task.strip():
                return said("task is the operator's words, as typed")
            task_by = "window-model"
        place = window_place(w)
        if w.get("held"):
            taken = window.take(w["window"], args["utterances"],
                                "start " + str(flow))
        got = door.start(flow, task=task, place=str(place), task_by=task_by,
                         detached=True)
    except (Refused, ValueError) as e:
        window.release(w["window"], taken)
        return said(str(e))
    except BaseException:
        window.release(w["window"], taken)
        raise
    run = got["run"]
    window.attach(w["window"], run, "started", taken)
    if tasks_on(params, legacy):
        return dict(task_of({"run": run, "status": taskstate.WORKING,
                             "outcome": "leg 1 running", "leg": run}),
                    resultType="task")
    return parked(waited(run), params, legacy)


def owned(args, w):
    """-> the run `args` names when it is one of this window's, else
    raises Refused."""
    run = str(args.get("run") or "")
    if w.get("broken") or run not in window.attached(w["window"]):
        raise Refused(INVALID, run + " is not a run of this window")
    return run


def window_wait(args, params, legacy, w):
    try:
        run = owned(args, w)
    except Refused as e:
        return said(str(e))
    return run_wait({"run": run}, params, legacy)


def window_cancel(args, params, legacy, w):
    try:
        run = owned(args, w)
    except Refused as e:
        return said(str(e))
    return cancelled(run, "window-model")


WINDOW_TOOLS = {"run_start": window_start, "run_wait": window_wait,
                "run_cancel": window_cancel}


def tool_call(params, legacy):
    name = params.get("name")
    args = params.get("arguments") or {}
    w = window.current()
    if name not in (TOOLS if w is None else WINDOW_TOOLS):
        raise Refused(INVALID, "unknown tool: " + str(name))
    if not isinstance(args, dict):
        raise Refused(INVALID, "arguments is an object")
    if name == "run_start" and params.get("requestState") is not None:
        return retried(args, params, legacy)
    if w is not None:
        return WINDOW_TOOLS[name](args, params, legacy, w)
    return TOOLS[name](args, params, legacy)


def task_get(params):
    found = now_of(str(params.get("taskId") or ""))
    if found is None:
        raise Refused(INVALID, "unknown task id")
    return task_of(found)


def task_update(params):
    found = now_of(str(params.get("taskId") or ""))
    if found is None:
        raise Refused(INVALID, "unknown task id")
    try:
        answered(found, params.get("inputResponses"),
                 dialog_by(found.get("place")))
    except ValueError as e:
        raise Refused(INVALID, str(e))
    return {}


def task_cancel(params):
    """-> the empty acknowledgement the revision asks of every accepted
    cancel: the run is asked to stop and given CANCEL_WAIT, and what is true
    of it then (cancelled, still asked to stop, ended before, or still
    running with its pids) is said by tasks/get alone."""
    run = str(params.get("taskId") or "")
    if door.status(run) is None:
        raise Refused(INVALID, "unknown task id")
    try:
        door.cancel(run, by="operator:dialog", wait=CANCEL_WAIT)
    except (door.Ended, door.StillRuns):
        pass
    except ValueError as e:
        raise Refused(INVALID, str(e))
    return {}


def discovered():
    return {"supportedVersions": [PROTOCOL],
            "capabilities": {"tools": {}, "resources": {},
                             "extensions": {TASKS: {}}},
            "instructions": WINDOW_SAYS if window.current() is not None
            else INSTRUCTIONS}


WINDOW_SAYS = ("agentweft's lead window: run_start starts a run on the task"
               " the operator typed, named by the ids of those messages;"
               " run_wait waits for its question or its end; run_cancel stops"
               " it. a question is the operator's, by dialog; print the"
               " marker line a result names, alone on its line.")
INSTRUCTIONS = ("agentweft runs a flow on a task in a folder. run_start"
                " starts one; run_wait waits for its question or its end;"
                " a question is the operator's to answer, relayed with"
                " run_answer as they gave it; run_cancel stops it. never"
                " edit the folder while a run works in it.")


class Server(object):
    """one per process. the only thing it holds is whether the client
    opened with the older handshake, which then holds for the process."""

    def __init__(self):
        self.legacy = False

    def handle(self, msg):
        method = msg.get("method")
        params = msg.get("params") or {}
        if not isinstance(params, dict):
            raise Refused(INVALID, "params is an object")
        if method == "initialize":
            self.legacy = True
            asked = params.get("protocolVersion")
            return {"protocolVersion": asked if asked in LEGACY
                    else LEGACY[0],
                    "serverInfo": info(),
                    "capabilities": {"resources": {"subscribe": False},
                                     "tools": {}},
                    "instructions": INSTRUCTIONS}
        if method is not None and method.startswith("notifications/"):
            return None
        if not self.legacy:
            self.modern(params)
        out = self.answer(method, params)
        if out is None or self.legacy:
            return out
        out = dict(out)
        out.setdefault("resultType", "complete")
        meta = dict(out.get("_meta") or {})
        meta[META_SERVER] = info()
        out["_meta"] = meta
        return out

    def modern(self, params):
        meta = params.get("_meta")
        if not isinstance(meta, dict) or not isinstance(
                meta.get(META_VERSION), str) or not isinstance(
                meta.get(META_CAPS), dict):
            raise Refused(INVALID, "every request carries "
                          + META_VERSION + " and " + META_CAPS + " in _meta"
                          " (protocol " + PROTOCOL + "), or the client opens"
                          " with initialize")
        if meta[META_VERSION] != PROTOCOL:
            raise Refused(UNSUPPORTED, "Unsupported protocol version",
                          {"supported": [PROTOCOL] + list(LEGACY),
                           "requested": meta[META_VERSION]})

    def answer(self, method, params):
        if method == "server/discover":
            return discovered()
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": tools()}
        if method == "tools/call":
            return tool_call(params, self.legacy)
        if method == "resources/list":
            return {"resources": resources()}
        if method == "resources/read":
            uri = params.get("uri", "")
            try:
                text = read_resource(uri)
            except ValueError as e:
                raise Refused(INVALID, str(e))
            return {"contents": [{"uri": uri, "mimeType": "text/markdown",
                                  "text": text}]}
        if not self.legacy and method in TASK_METHODS and \
                not tasks_on(params, self.legacy):
            raise Refused(MISSING_CAPABILITY,
                          "Missing required client capability",
                          {"requiredCapabilities": {"extensions": {
                              TASKS: {}}}})
        if not self.legacy and method == "tasks/get":
            return task_get(params)
        if not self.legacy and method == "tasks/update":
            return task_update(params)
        if not self.legacy and method == "tasks/cancel":
            return task_cancel(params)
        raise Refused(NO_METHOD, "method not found: " + str(method))


def resources():
    out = [{"uri": "flows://journal", "name": "run journal",
            "mimeType": "text/markdown"},
           {"uri": "flows://rollup", "name": "last 7 days",
            "mimeType": "text/plain"},
           {"uri": "flows://gates", "name": "gate results, most recent runs",
            "mimeType": "text/markdown"}]
    runs = state.RUNS
    if runs.exists():
        for d in sorted((p for p in runs.iterdir()
                         if p.is_dir() and not p.name.startswith(".")),
                        reverse=True)[:20]:
            out.append({"uri": "flows://run/" + d.name, "name": d.name,
                        "mimeType": "text/markdown"})
    return out


def child(argv, timeout):
    """a python process of this repo's, both ends of its pipe in utf-8: left
    to the platform, each end picks the locale's, which cannot hold every
    character a model or a flow name has. on a console no window shows: a
    server Claude Code starts may have none, and a console program started
    from a process with none opens a window of its own."""
    from agentweft.runner import tree

    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return tree.run(argv, timeout=timeout, env=env, hidden=True)


def marked(text, uri, folders):
    """-> text, wrapped as data when any of the runs it came from was made
    with the off task check on (`guardrails/police.py`)."""
    if any(police.was_on(d) for d in folders):
        return police.untrusted(text, uri)
    return text


def journaled(text):
    """-> the run folders the journal's lines name."""
    out = []
    for line in text.split("\n"):
        said_ = stops.read(line) if line.strip() else None
        if said_ is not None and said_.run:
            out.append(state.RUNS / said_.run)
    return out


def read_resource(uri):
    if uri == "flows://journal":
        p = state.RUNS / "journal.md"
        text = p.read_text(encoding="utf-8") if p.exists() else ""
        return marked(text, uri, journaled(text))
    if uri == "flows://gates":
        runs = state.RUNS
        if not runs.exists():
            return "nothing yet"
        parts = []
        read = []
        for d in sorted((p for p in runs.iterdir() if p.is_dir()),
                        reverse=True)[:10]:
            g = d / "gates.md"
            if g.exists():
                parts.append("# " + d.name + "\n\n"
                             + g.read_text(encoding="utf-8"))
                read.append(d)
        return marked("\n\n".join(parts), uri, read) if parts \
            else "no gates have run yet"
    if uri == "flows://rollup":
        r = child([sys.executable, "rollup.py"], timeout=60)
        return r.stdout or "nothing yet"
    if uri.startswith("flows://run/"):
        name = uri[len("flows://run/"):]
        d = state.RUNS / name
        if not name or name.startswith(".") or Path(name).name != name or \
                not d.is_dir():
            raise ValueError("no such run: " + uri)
        parts = []
        for f in sorted(p for p in d.rglob("*") if p.is_file()):
            parts.append("## " + f.relative_to(d).as_posix() + "\n\n"
                         + f.read_text(encoding="utf-8"))
        return marked("\n\n".join(parts), uri, [d])
    raise ValueError("no such resource: " + uri)


# the requests answered on a thread of their own: a call may wait for a leg,
# and a cancel waits for one to stop
APART = ("tools/call", "tasks/cancel")


def serve(stdin=None, stdout=None):
    from agentweft.runner import prompts

    was = prompts.FLOW_ROOT[0]
    if was == "flows":
        try:
            rooted()
        except ValueError as e:
            sys.stderr.write(str(e) + "\n")
            return 1
    try:
        return served(stdin, stdout)
    finally:
        prompts.FLOW_ROOT[0] = was


def served(stdin, stdout):
    server = Server()
    asked = {}
    guard = threading.Lock()

    def handle(msg):
        if msg.get("method") == "notifications/cancelled":
            said = (msg.get("params") or {}).get("requestId")
            with guard:
                stop = asked.get(json.dumps(said))
            if stop is not None:
                stop.set()
            return None
        key = json.dumps(msg.get("id"))
        stop = threading.Event()
        with guard:
            asked[key] = stop
        ASKED.stop = stop
        try:
            out = {"result": server.handle(msg)}
        except Refused as e:
            err = {"code": e.code, "message": str(e)}
            if e.data is not None:
                err["data"] = e.data
            out = {"error": err}
        finally:
            ASKED.stop = None
            with guard:
                asked.pop(key, None)
        return transport.SILENT if stop.is_set() else out

    return transport.loop(handle, stdin, stdout,
                          apart=lambda msg: msg.get("method") in APART)
