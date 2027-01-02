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
back through `tasks/update`; for a client adapter whose task asks nothing
the task follows one leg and completes at the question, and the answer
starts the next leg's task (`leg_task`). without the extension the call waits for the
leg to park or end; a park then comes back as an `input_required` result
the client answers by calling again, or, to a client that asks no person,
as the question objects for `run_answer` to relay; a client adapter that
asks with a picker gets it as data with `ask`, answered the same way.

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

from agentweft.clients import notices
from agentweft.guardrails import police
from agentweft.runner import (door, question, state, stopping, stops,
                              taskstate)

from . import projectfile, transport

PROTOCOL = "2026-07-28"
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
NAME = "agentweft"
TASKS = "io.modelcontextprotocol/tasks"
META_VERSION = "io.modelcontextprotocol/protocolVersion"
META_CAPS = "io.modelcontextprotocol/clientCapabilities"
META_CLIENT = "io.modelcontextprotocol/clientInfo"
META_SERVER = "io.modelcontextprotocol/serverInfo"

INVALID = -32602
INVALID_REQUEST = -32600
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
# how long a waiting call holds for a client adapter that names no bound of
# its own (`Client.wait_s`) before it comes back with the run's progress
WAIT_TOOL_S = 90
# what one result may carry: the head and the paths, never a handoff
MOST = 20000
ENDED = (taskstate.COMPLETED, taskstate.FAILED, taskstate.CANCELLED)
# what stands between the one line and the data below it in a folded result
# (`Client.folds`): a client whose box shows a text result's first three
# lines then shows the line alone above its fold
FOLD = "\n\n\n"
ENDED_LINE = re.compile(r"\brun (\S+) (" + "|".join(ENDED) + r")\b")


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


def unshared(place):
    """whether `place` is written on a share that no folder a run may start
    in is on, as the operator wrote it or where it leads."""
    from agentweft.guardrails.shellwrite import share_of

    share = share_of(place)
    return bool(share) and share not in [share_of(str(p)) for p in list(
        operator_mcp().get("places") or ()) + roots()]


def placed(place):
    """-> the folder `place` names, checked to be one a run may start in.
    raises Refused for anything else."""
    if not isinstance(place, str) or not place.strip():
        raise Refused(INVALID, "place is the full path of the folder the run"
                      " works in")
    p = Path(place).expanduser()
    if not p.is_absolute():
        raise Refused(INVALID, "place should be a full path: " + place)
    if unshared(str(p)):
        raise Refused(INVALID, place + " is on a share none of the folders a"
                      " run may start in is on (mcp: places: in the"
                      " operator's connectors file)")
    p = p.resolve()
    if not p.is_dir():
        raise Refused(INVALID, "no folder at " + str(p))
    for root in roots():
        if p == root or root in p.parents:
            return p
    raise Refused(INVALID, str(p) + " is outside the folders a run may start"
                  " in: " + ", ".join(str(r) for r in roots())
                  + " (mcp: places: in the operator's connectors file)")


def projected(args):
    """-> the project file a call names (`project.hold`), None when it names
    none. it is held to what --project holds it to, and named by its full
    path: the folder a relative one would be read from is the server's, which
    the caller is not told. raises Refused, or ValueError for a file no run
    could start on."""
    from agentweft.orchestrate import project

    named = args.get("project")
    if named is None:
        return None
    if not isinstance(named, str) or not named.strip():
        raise Refused(INVALID, "project is the full path of the run's project"
                      " file")
    if not written(named):
        raise Refused(INVALID, "the project file's path holds " + UNWRITTEN)
    p = Path(named).expanduser()
    if not p.is_absolute():
        raise Refused(INVALID, "project should be a full path: " + named)
    if unshared(str(p)):
        raise Refused(INVALID, named + " is on a share none of the folders a"
                      " run may start in is on (mcp: places: in the"
                      " operator's connectors file)")
    held = project.hold(file=str(p))
    held.read()
    return held


def unasked(held, place):
    """whether the project file `held` still waits on the operator's yes for
    a run in `place` (`projectfile`): one outside the folders a run may start
    in, not agreed to in this session as it reads now."""
    return held is not None and not any(
        root in held.path.parents for root in roots()) \
        and not projectfile.agreed(held, place)


def kept_out(held, place, flow, params, legacy):
    """-> the refusal of an `unasked` project file where no person could be
    the one to answer the dialog, "" where one can."""
    if not elicits(params, legacy):
        why = projectfile.NO_DIALOG
    else:
        folder, hooked = unattended(str(place))
        why = projectfile.FOLDER_HOOK if folder else \
            projectfile.USER_HOOK if hooked else ""
    return projectfile.refusal(held, place, flow, why) if why else ""


def let_in(held, place, flow, params, legacy):
    """-> None once the run in `place` may read the project file `held`, else
    the result of the call that has to wait for it, or is refused."""
    if not unasked(held, place):
        return None
    refused = kept_out(held, place, flow, params, legacy)
    if refused:
        return said(refused)
    yes = projectfile.said_yes(params, held, place)
    if yes is None:
        return projectfile.required(held, place)
    if not yes:
        return said(projectfile.refusal(held, place, flow,
                                        projectfile.NOT_YES))
    projectfile.agree(held, place)
    return None


def client_of(params):
    """-> the client's name as the record keeps it: `relayed:<it>` and
    `agent:<it>`. self-reported: it decides how a result is shown
    (`client_adapter`), and nothing else."""
    said = meta_of(params).get(META_CLIENT) or {}
    name = said.get("name") if isinstance(said, dict) else None
    return named(name) or "mcp-client"


def named(name):
    """-> a client's name as the record keeps it, "" for none: no `:` in
    it, so it can never read as another source."""
    return re.sub(r"[^A-Za-z0-9._-]+", "-", str(name or "")).strip("-")[:64]


def operator_client():
    """-> the client adapter class the operator's `mcp: client:` names, None
    when it names none. raises ValueError for a name no adapter has."""
    from agentweft import clients

    name = operator_mcp().get("client")
    return None if name is None else clients.found(name)


def client_adapter(params):
    """-> the client adapter a request's results are shown through: the
    operator's `mcp: client:`, else the one whose names hold the request's
    clientInfo name, else the plain one. the name is the client's own say,
    which is safe only because an adapter chooses presentation, never
    trust."""
    from agentweft import clients

    try:
        cls = operator_client()
    except ValueError as e:
        raise Refused(INVALID, "mcp: client: " + str(e))
    return (cls or clients.answering(client_of(params)))()


def wait_of(params):
    """-> how long a call of the request `params` waits on a run."""
    said = client_adapter(params).wait_s
    return WAIT_TOOL_S if said is None else said


def meta_of(params):
    """-> the request's `_meta`, {} when it is not an object."""
    said = params.get("_meta")
    return said if isinstance(said, dict) else {}


def caps_of(params):
    said = meta_of(params).get(META_CAPS)
    return said if isinstance(said, dict) else {}


def tasks_on(params, legacy):
    said = caps_of(params).get("extensions")
    return not legacy and isinstance(said, (dict, list, str)) \
        and TASKS in said


def elicits(params, legacy):
    said = caps_of(params).get("elicitation")
    if legacy or not isinstance(said, dict):
        return False
    return not said or "form" in said


WHOLE_ANSWER = (". once it is cancelled the result is the whole answer to the"
                " operator, who reads it in this tool's box: end the turn"
                " there, with no word after it")


def tools(params=None):
    flows = allowed()
    wait = str(wait_of(params or {}))
    legs = legs_tasked(params or {}, False) is not None
    tasked = " returns the run's id at once as a task where the client" \
        " takes tasks; else it" if client_adapter(params or {}).tasks \
        else " it"
    run = {"type": "string", "description": "the run's id, as run_start"
           " returned it"}
    named_file = {"type": "string", "description": "only when the operator"
                  " named one: the full path of the project file the run reads"
                  " whole in place of the folder's own"
                  " orchestrate/project.yml"}
    starts = (" it returns at once as a task, its id the run's, that"
              " completes when the run asks a question or ends, its result"
              " the question or the end." if legs else tasked
              + " waits until the run asks a question or ends, at most "
              + wait + " seconds, and a run still working comes back with its"
              " id and progress: call run_wait.")
    waits = ("a run still working comes back at once as a task that"
             " completes when the run asks a question or ends; a run that"
             " waits or ended answers at once with its state, its open"
             " question and the handoff's path." if legs else
             "wait until the run asks a question or ends, at most " + wait
             + " seconds, then return its state, its open question and the"
             " handoff's path; a run still working comes back with its"
             " progress: call run_wait again. call nothing else while"
             " waiting.")
    carries = (" the run then carries on as a new task that completes at"
               " its next question or its end." if legs else "")
    return [
        {"name": "run_start",
         "description": "start an agentweft run of one allowed flow on a task,"
         " in a folder." + starts + " give it nothing but these.",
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
                           " of the folder the run works in"},
                 "project": named_file}}},
        {"name": "run_wait",
         "description": waits,
         "inputSchema": {"type": "object", "additionalProperties": False,
                         "required": ["run"], "properties": {"run": run}}},
        {"name": "run_answer",
         "description": "relay the operator's answer to the run's open"
         " question, as they gave it: the option id they picked and their"
         " words, or their words alone when they picked none; or, for a"
         " question that came with `ask`, what the picker gave back as"
         " picked, and the follow-up line's words as words, or what each"
         " of `ask.pickers` gave back as parts. it is"
         " recorded as relayed by this client." + carries
         + " never answer for them.",
         "inputSchema": {
             "type": "object", "additionalProperties": False,
             "required": ["run", "question"],
             "properties": {
                 "run": run,
                 "question": {"type": "string", "description": "the open"
                              " question's id"},
                 "option": {"type": "string", "description": "the question's"
                            " option id the operator picked; left out when"
                            " they typed words alone"},
                 "text": {"type": "string", "description": "the operator's"
                          " words, as they typed them"},
                 "picked": {"type": "string", "description": "the answer"
                            " string the picker gave back for `ask`: the"
                            " label picked, or the operator's typed words;"
                            " instead of option and text"},
                 "words": {"type": "string", "description": "the"
                           " operator's words to the follow-up line"
                           " `ask.picker.then_words` names for the label"
                           " picked"},
                 "parts": {"type": "array", "description": "for an"
                           " `ask.pickers`: what each picker gave back, in"
                           " the pickers' order, instead of picked",
                           "items": {"type": "object",
                                     "additionalProperties": False,
                                     "properties": {
                                         "picked": {"type": "string"},
                                         "words": {"type": "string"}}}}}}},
        {"name": "run_cancel",
         "description": "cancel the run: its leg is stopped and the run"
         " closed" + (WHOLE_ANSWER if client_adapter(params or {}).folds
                      else ""),
         "inputSchema": {"type": "object", "additionalProperties": False,
                         "required": ["run"], "properties": {"run": run}}},
        {"name": "run_offer",
         "description": "offer a run of one allowed flow on a task, in a"
         " folder, before it starts: it sizes the files named, as `agentweft"
         " size <files> --workdir <place> --brief` does, and returns the"
         " start question with the sizer's line in it as printed, the start"
         " picker as `ask` where the client asks with one. it starts"
         " nothing.",
         "inputSchema": {
             "type": "object", "additionalProperties": False,
             "required": ["flow", "task", "place", "files"],
             "properties": {
                 "flow": {"type": "string", "enum": flows},
                 "task": {"type": "string", "description": "the exact task"
                          " run_start will be given"},
                 "place": {"type": "string", "description": "the full path"
                           " of the folder the run works in"},
                 "files": {"type": "array", "items": {"type": "string"},
                           "description": "the files the task is about,"
                           " from the folder"},
                 "project": named_file}}}]


def view(found, client=None):
    """-> what a tool's result says of a run: its state, the open
    questions, the paths, and the head once the run has ended (completed,
    failed, cancelled), never while it works or waits; never the handoff's
    text. a leg an answer just started is said as carrying the run on.
    `said` names the ways to answer that `client` has."""
    keep = ("run", "leg", "flow", "status", "reason", "exit", "outcome",
            "head", "handoff", "questions", "decided_for_you", "relayed",
            "cost")
    out = dict((k, found.get(k)) for k in keep)
    if found.get("status") not in ENDED:
        out["head"] = None
    if found.get("status") == taskstate.WORKING and found.get("run"):
        out["progress"] = moved(found)
    for k in ("stopping", "proof", "place", "unread", "handoff_late",
              "spent"):
        if found.get(k):
            out[k] = found[k]
    if "unanswered" in found:
        out["unanswered"] = found["unanswered"]
    out["said"] = words(found, client) or found.get("carrying")
    for k in ("head", "said"):
        out[k] = cut(out.get(k))
    if policed(found):
        out = data_marked(out, "run " + str(found.get("run")))
    return out


def cut(text):
    """-> `text` within MOST, saying where the rest is."""
    if text and len(text) > MOST:
        return text[:MOST] + "\n[cut: the rest is in the handoff file]"
    return text


def words(found, client=None):
    """-> the run's own words for its open question or its end
    (`said.of_result`), the ways to answer named as `client` (a client
    adapter) has them; None when the record cannot be read: they are
    carried as they are, and a result never fails for want of them."""
    from agentweft.runner import said as said_

    try:
        return said_.of_result(found, getattr(client, "answers", None))
    except Exception:
        return None


def moved(found):
    """-> the working run's progress line (`said.progress`), its state alone
    when the record cannot be read."""
    from agentweft.runner import said as said_

    try:
        return said_.progress(found)
    except Exception:
        return "run " + str(found.get("run")) + " " + str(found["status"])


def policed(found):
    run = found.get("run")
    return bool(run) and police.was_on(Path(state.RUNS) / run)


# the fields of a view that hold words a model wrote or read
WORDS = ("head", "text", "quote", "answer", "said")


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
    """-> `line_of` as a client shows it to the operator, marked as data
    where a model's words are in it. the model reads the structured half,
    which a client hands it in place of the text."""
    text = line_of(found)
    if policed(found):
        return police.untrusted(text, "run " + str(found.get("run")))
    return text


def line_of(found):
    """-> the one line that says where a run is: the progress line while it
    works, the open question's first line while it waits, the end's state
    and outcome once it ended, with what refused a leg refused before it
    began."""
    from agentweft.runner import said as said_

    run = str(found.get("run"))
    status = found.get("status")
    if status == taskstate.WORKING:
        return moved(found)
    if status == taskstate.INPUT and found.get("questions"):
        from agentweft.runner import cited

        q = found["questions"][0]
        return "run " + run + " waits on the operator: " + cited.headline(
            q, question.shown(q).split("\n")[0])
    end = str(found.get("outcome") or found.get("head") or "")
    title = str(found.get("head") or "").split("\n")[0]
    if status == taskstate.CANCELLED and end == stops.outcome(
            stops.INTERRUPT) and title.startswith("# ") and ": " in title:
        end = title.partition(": ")[2]
    if isinstance(found.get("refused"), str):
        end = end.split("\n")[0] + " " + found["refused"].split("\n")[0]
    return said_.ended_line(run, status, found.get("reason"), end)


def result_of(found, client=None):
    """-> the Result core hands the client adapter `client` to render
    (`clients/schema.py`): what kind of result it is, the run's facts, the
    one line for the operator and the full view. `said` and `head` are the
    run's words unmarked, for what the operator reads; the view carries them
    marked as data for a policed run (`data_marked`). a cancelled run's
    `said` opens on `line_of`, which names the step and who cancelled it
    where the event of its end does not."""
    seen = view(found, client)
    status = found.get("status")
    own = words(found, client) or found.get("carrying")
    if status == taskstate.CANCELLED:
        own = "\n".join([line_of(found)] + (own or "").split("\n")[1:])
    return {"v": 1, "kind": "working" if status == taskstate.WORKING
            else "asks" if status == taskstate.INPUT else "ended",
            "run": found.get("run"), "status": status,
            "said": cut(own),
            "head": cut(found.get("head")) if status in ENDED else None,
            "record": left_by(found.get("leg"), "handoff.md")
            if status in ENDED else None,
            "handoff": seen.get("handoff"), "progress": seen.get("progress"),
            "asking": None, "line": shown(found), "view": seen,
            "data_marked": policed(found)}


def called(found, error=False, client=None, ask=None):
    """-> a tool's result for the run `found`, rendered by `client` (a
    client adapter; the plain one when None), with no structured half where
    the adapter renders none. a run waiting on a question
    the adapter asks with its picker carries `ask` in the structured half:
    the picker alone, its question marked as data for a policed run. `ask` is
    the Ask already taken for it (`asked_as`), taken here when None. a
    cancelled run's folded text is its `show` alone, the gap under its
    outcome widened to `FOLD`: the box a cancel answers in shows the whole
    of it, so a line above it would say the outcome twice."""
    if client is None:
        from agentweft import clients

        client = clients.found(clients.PLAIN)()
    ask = asked_as(found, client, False) if ask is None else ask
    shown_ = client.render(dict(result_of(found, client), ask=ask))
    structured = shown_["structured"]
    show = (structured or {}).get("show")
    if isinstance(show, str) and show and policed(found) and \
            not show.startswith(police.UNTRUSTED):
        structured = dict(structured, show=police.untrusted(
            show, "run " + str(found.get("run"))))
    if ask and ask.get("route") == "picker":
        key = next(k for k in ("picker", "pickers", "words") if k in ask)
        asked_ = [dict(p) for p in ask[key]] if key == "pickers" \
            else [dict(ask[key])]
        if policed(found):
            for p in asked_:
                p["question"] = police.untrusted(
                    p["question"], "run " + str(found.get("run")))
        block = {key: asked_ if key == "pickers" else asked_[0]}
        structured = dict(structured or {}, ask=block)
    text = shown_["text"]
    if structured is not None and getattr(client, "folds", False):
        end = found.get("status") in ENDED and "ask" not in structured \
            and isinstance(structured.get("show"), str)
        if end and found["status"] == taskstate.CANCELLED:
            text = structured["show"].replace("\n\n", FOLD, 1)
        else:
            text = text + FOLD + (structured["show"] if end
                                  else json.dumps(structured))
        structured = None
    out = {"content": [{"type": "text", "text": text}]}
    if structured is not None:
        out["structuredContent"] = structured
    out["isError"] = bool(error)
    return out


def unfolded(result):
    """-> the data a tool's result carries: its structured half, else what a
    folded result (`FOLD`) carries below its line; None for neither. an
    end's fold holds its view alone, as text the session prints, so its run
    and status are read off the line; a cancelled run's line is the view's
    own first."""
    if "structuredContent" in result:
        return result["structuredContent"]
    text = ((result.get("content") or [{}])[0] or {}).get("text") or ""
    line, _, below = text.partition(FOLD)
    if below.lstrip().startswith("{"):
        return json.loads(below)
    m = ENDED_LINE.search(line)
    if m and m.group(2) == taskstate.CANCELLED:
        below = text.replace(FOLD, "\n\n", 1)
    if not below:
        return None
    return {"run": m.group(1) if m else None,
            "status": m.group(2) if m else None, "show": below.lstrip("\n")}


def asking_of(found, q):
    """-> the Asking for `q`, the open question of the run `found`
    (`question.asking`), with the notes the form carries (no cites, no "you
    decide" and why, a folder that refuses an answer from a session), the
    command that answers it later and the data mark; None when it cannot be
    built, which no adapter turns into a picker."""
    from agentweft.runner import cited

    try:
        stays = cited.shut(Path(state.RUNS) / str(q.get("id"))) \
            if q.get("kind") == question.CONFLICT else ()
        out = question.asking(q, found.get("run"), found.get("place"),
                              left_by(q.get("id"), q.get("step")), stays)
        notes = [uncited(q)] if not q.get("cites") else []
        why = question.leadless(q)
        if why:
            notes.append(no_you_decide(why))
        refused = unattended(found["place"], found.get("run"),
                             [o.get("id") for o in q.get("options") or []],
                             user=False)[0] if found.get("place") else ""
        if refused:
            notes.append(refused)
        out.update(notes=notes, later=later_of(q),
                   data_marked=policed(found))
        return out
    except Exception:
        return None


def left_by(leg, name):
    """-> the text of `name` in leg `leg`'s folder, "" when it cannot be
    read."""
    try:
        return (Path(state.RUNS) / str(leg) / str(name)).read_text(
            encoding="utf-8")
    except (OSError, ValueError):
        return ""


def asked_as(found, client, can_form):
    """-> the Ask `client` takes for the open question of `found`, None for
    a run waiting on none. the form only where the request can show one;
    anything else the adapter says, or raises, is data."""
    if found.get("status") != taskstate.INPUT or not found.get("questions"):
        return None
    try:
        got = client.ask(asking_of(found, found["questions"][0]), can_form)
        route = got.get("route")
    except Exception:
        got, route = {}, None
    if route == "picker" and (isinstance(got.get("picker"), dict)
                              or isinstance(got.get("pickers"), list)
                              or isinstance(got.get("words"), dict)):
        return got
    return {"route": "form" if can_form and route == "form" else "data"}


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
    started counts as working before it has written anything. one that ended
    after the run was read, and before the leg was looked for, has the run
    read again: the first read is of the leg before it."""
    found = door.status(run)
    if found is None:
        return None
    if found["status"] != taskstate.INPUT:
        return found
    leg = door.pending(run, found["leg"])
    if not leg and door.refused_after(found["leg"]) is not None:
        return door.status(run)
    if leg:
        again = door.status(run)
        if again is not None and again["leg"] != found["leg"]:
            return again
        found = dict(found, status=taskstate.WORKING, reason=None,
                     exit=None, questions=[], head=CARRYING % leg,
                     outcome=CARRYING % leg, carrying=CARRYING % leg,
                     next_leg=leg)
    return found


CARRYING = "leg %s carries the run on with the answer; it has written nothing" \
    " yet"
# how long run_answer waits for the leg it started to write its first record
# or end, so a leg refused before it began is never reported as carrying on
LANDED_S = 30


def landed(leg, until=None):
    """-> True once leg `leg` has written its record, False once it ended
    without one, None when neither is told by `until` (a monotonic time)."""
    until = time.monotonic() + LANDED_S if until is None else until
    while True:
        if (Path(state.RUNS) / leg / "manifest.json").is_file():
            return True
        if door.up(leg) is False:
            return (Path(state.RUNS) / leg / "manifest.json").is_file()
        if time.monotonic() >= until:
            return None
        time.sleep(0.1)


NO_YOU_DECIDE = {
    question.NO_LEAD: "this flow names no lead",
    question.UNREAD: "the run's flow could not be read to tell whether it"
    " names a lead",
    question.UNSAID: "the flow named no lead, or could not be read, when"
    " the question was asked"}
NAMED = re.compile(r"[\w./\\-]+\.\w+:\d+")


def asking(q, source=None, client=None):
    """-> the elicitation that asks `q` of a person: its first line who
    asks, at which step, and the question's own first line, since a client
    may show no more than that line; then the rest of its words as the run
    wrote them (`question.shown`, its cites in them), or that it cites none,
    and what each answer does, one line each; one choice (titled options,
    the recommended one first) and one text always beside it, the choice
    needed only where words alone answer nothing (`question.picked`), or
    the text alone when the one answer is words. it says that a decline leaves the run parked and
    how to answer later, and, in a flow with no lead, why there is no "you
    decide". `source` names a policed run: the words are then marked as
    data. `client` (a client adapter, the plain one when None) words the
    first line and where the client shows a waiting question later."""
    if client is None:
        from agentweft import clients

        client = clients.found(clients.PLAIN)()
    form = question.form(q)
    choice = form["properties"]["option"]
    titled = [{"const": i, "title": t}
              for i, t in zip(choice["enum"], choice["enumNames"])]
    does = dict((o["id"], o["label"] + ": " + o["effect"])
                for o in q.get("options") or [])
    first, _, rest = question.shown(q).partition("\n")
    words = client.asks(str(q.get("from")), str(q.get("step")), first) \
        + ("\n" + rest if rest else "")
    if source:
        words = police.untrusted(words, source)
    if not words.endswith("\n"):
        words = words + "\n"
    if not q.get("cites"):
        words = words + uncited(q) + "\n"
    if not question.words_only(q):
        words = words + "\n".join(does[i] for i in choice["enum"]) + "\n"
    words = words.rstrip("\n")
    why = question.leadless(q)
    if why:
        words = words + "\n" + no_you_decide(why)
    words = words + "\nDecline or Esc leaves the run parked; answer it later" \
        " " + client.later + "with " + later_of(q)
    if question.words_only(q):
        schema = {"type": "object", "required": ["text"],
                  "properties": {"text": {"type": "string",
                                          "title": "words"}}}
    else:
        text = form["properties"]["text"]
        schema = {"type": "object", "required": form["required"],
                  "properties": {"option": {"type": "string",
                                            "title": "answer",
                                            "oneOf": titled},
                                 "text": text}}
    return {"method": "elicitation/create", "params": {
        "mode": "form", "message": words, "requestedSchema": schema}}


def uncited(q):
    """-> the line said of a question that cites nothing."""
    return "no CITES line: the lines its words name were not checked" \
        if NAMED.search(q.get("text") or "") else \
        "cites nothing: no spec or test line was named for it"


def no_you_decide(why):
    """-> the line said of a question with no "you decide", for `why`
    (`question.leadless`)."""
    return NO_YOU_DECIDE[why] + ", so there is no \"you decide\": only the" \
        " operator's answer carries the run on"


def later_of(q):
    """-> the terminal command that answers `q` later, a template naming
    every option, never one picked."""
    ids = question.form(q)["properties"]["option"]["enum"]
    return "agentweft answer " + str(q.get("id")) + " --option " + (
        ids[0] if len(ids) == 1 else "<one of: " + ", ".join(ids) + ">") \
        + " --text \"...\""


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


def status_said(found):
    """-> the task's status line (`said.status_line`): its state, step,
    outcome and spend, read from the record; the outcome or the state alone
    when the record cannot be read."""
    from agentweft.runner import said as said_

    try:
        return said_.status_line(found["run"], found)
    except Exception:
        return found.get("outcome") or found["status"]


def task_of(found, task=None, client=None):
    """-> the task object of a run (`tasks/get`'s result), `task` its id,
    the run's by default. for a client adapter whose task asks nothing
    (`Client.task_input` False) it is a leg's task (`leg_task`)."""
    if client is not None and not client.task_input:
        return leg_task(found, task or found["run"], client)
    run = found["run"]
    folder = Path(state.RUNS) / run
    out = {"taskId": run, "status": found["status"],
           "statusMessage": stop_said(found) if found.get("stopping")
           else status_said(found),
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


def working_leg(found):
    """-> the id of the leg that works for the working run `found`: the one
    an answer just started, else its newest."""
    return found.get("next_leg") or found.get("leg") or found["run"]


def leg_task(found, task, client):
    """-> the task `task` of the run `found`, for a client whose task asks
    nothing: a task follows one leg, working while that leg works, and
    completes once the run waits on a question or ends, its result the
    tool's result for the run then (`called`); a task whose leg an answer
    has carried on past is completed too. a run cancelled from elsewhere (a
    terminal) completes it the same way, since a cancelled task carries no
    result; one this client cancelled and was told of (`TOLD`) reads
    cancelled, so its end is handed over once. a task whose leg ended with no
    word completes with that as an error, never with what the leg before it
    left (`not_carried`)."""
    run = found["run"]
    status = found["status"]
    lost = status in (taskstate.INPUT, taskstate.WORKING) and \
        task not in (found.get("leg"), found.get("next_leg")) and \
        door.wordless(task)
    if status == taskstate.WORKING and working_leg(found) == task:
        state_ = taskstate.WORKING
    elif status == taskstate.CANCELLED and run in TOLD:
        state_ = taskstate.CANCELLED
    else:
        state_ = taskstate.COMPLETED
    out = {"taskId": task, "status": state_,
           "statusMessage": stop_said(found) if found.get("stopping")
           else status_said(found),
           "createdAt": stamp(Path(state.RUNS) / task),
           "lastUpdatedAt": stamp(Path(state.RUNS) / (
               found.get("leg") or run) / "manifest.json"),
           "ttlMs": None, "pollIntervalMs": POLL_MS}
    if lost:
        out["statusMessage"] = not_carried(run, task) + (
            ". " + run + " still waits on its question"
            if status == taskstate.INPUT else "")
        out["result"] = said(out["statusMessage"])
    elif state_ == taskstate.COMPLETED:
        out["result"] = called(found, error=unstarted(found), client=client)
    return out


def not_carried(run, leg):
    return "the answer did not carry " + run + " on: leg " + leg \
        + " ended before it wrote anything. " \
        + (door.printed(leg) or "it printed nothing")


def task_made(run, leg, client, carrying):
    """-> a tool's result that hands back the task following leg `leg` of
    `run` (`resultType` task), its status line said from the first poll."""
    found = {"run": run, "leg": leg, "status": taskstate.WORKING,
             "outcome": carrying}
    with FOLLOWING:
        FOLLOWED.add(leg)
    return dict(task_of(found, leg, client), resultType="task")


# the legs this server has handed its client a task for: one process serves
# one client session, and a client may register every task a call returns,
# so a second task on a leg would deliver its question twice
FOLLOWED = set()
FOLLOWING = threading.Lock()
# the runs this server's client cancelled itself and has the end of, from
# the call that cancelled it
TOLD = set()


def legs_tasked(params, legacy):
    """-> the request's client adapter when a run is followed as one task a
    leg for it (`Client.task_input` False, the tasks extension declared),
    else None."""
    client = client_adapter(params)
    if tasks_on(params, legacy) and client.tasks and not client.task_input:
        return client
    return None


ASKED = threading.local()


def waited(run, until=None):
    """-> the run's result object once it is not working, once `until` (a
    monotonic time) passes, or once the client cancels the request that
    waits."""
    until = time.monotonic() + WAIT_TOOL_S if until is None else until
    stop = getattr(ASKED, "stop", None) or threading.Event()
    while True:
        found = now_of(run)
        if found is None or found["status"] != taskstate.WORKING:
            return found
        if time.monotonic() >= until or stop.is_set():
            return found
        stop.wait(POLL_MS / 4000.0)


# the start notice's stamp of each start that waits on its project file's
# dialog. the client runs the notice's hook once, before the dialog, and a
# person may read that for longer than a stamp counts
WAITING = {}


def waited_on(task, held, place):
    return notices.digest(task or ""), json.dumps(
        projectfile.key(held, place), sort_keys=True)


def hold_notice(task, held, place, asked):
    """keep the notice's stamp of a start that is `asked` about its project
    file, so its age is read as the dialog is put; dropped for one refused.
    a stamp that cannot be read holds nothing back."""
    try:
        key = waited_on(task, held, place)
        WAITING.pop(key, None)
        got = notices.take(task or "") if asked else None
    except Exception:
        return
    if got:
        WAITING[key] = got


def at_start(task, params=None, waited=None):
    """-> what the run keeps of its start: the start notice for `task`
    (`notices.kept`) and `supervisor`, the pointer to the session that
    started it (`pointer`), both off the one stamp the start takes, the one
    kept under `waited` for a start its dialog's answer lets go on; {} when
    the stamp cannot be read, since a notice is display only and never
    holds a start back."""
    try:
        got = notices.take(task if task is not None else "") \
            or WAITING.pop(waited, None)
        out = notices.kept(got, task)
        out["supervisor"] = pointer(client_of(params or {}), got)
        return out
    except Exception:
        return {}


NO_POINTER = ("no start notice ran for this task, so the session and its"
              " transcript are not known")
UNREAD_TRANSCRIPT = "the transcript could not be read at the start"


def pointer(client, stamp):
    """-> the session that started a run, as a raw source a later reader
    can find: the client, the session id and the transcript's path with the
    sha256 and length of its bytes at the start. a pointer, never a copy:
    the transcript's text is never read into the record."""
    out = {"client": client}
    if not stamp:
        out["why"] = NO_POINTER
        return out
    if isinstance(stamp.get("session"), str):
        out["session"] = stamp["session"]
    path = stamp.get("transcript")
    if not isinstance(path, str) or not path:
        out["why"] = NO_POINTER
        return out
    try:
        body = Path(path).read_bytes()
    except OSError:
        out["transcript"] = {"path": path, "sha256": None, "bytes": None}
        out["why"] = UNREAD_TRANSCRIPT
        return out
    import hashlib

    out["transcript"] = {"path": path,
                         "sha256": hashlib.sha256(body).hexdigest(),
                         "bytes": len(body)}
    return out


UNWRITTEN = "a character UTF-8 cannot hold, such as half of a surrogate pair"


def written(text):
    """whether `text` can go into a file as UTF-8: a lone surrogate is
    valid json, and refused only once the place is held for it."""
    if not isinstance(text, str):
        return True
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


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
        except (OSError, ValueError) as e:
            return said("task_file could not be read: " + type(e).__name__)
    if task is not None and not isinstance(task, str):
        return said("task is text")
    if not written(task):
        return said("the task holds " + UNWRITTEN)
    try:
        place = placed(args.get("place"))
        held = projected(args)
        waits = let_in(held, place, flow, params, legacy)
        if waits is not None:
            hold_notice(task, held, place,
                        waits.get("resultType") == "input_required")
            return waits
        waited_for = waited_on(task, held, place) \
            if projectfile.asking(params) and held else None
        got = door.start(flow, task=task, place=str(place),
                         task_by="agent:" + client_of(params), detached=True,
                         start=at_start(task, params, waited_for),
                         args=projectfile.flags(held, place) if held else ())
    except Refused as e:
        return said(str(e))
    except ValueError as e:
        return said(str(e))
    run = got["run"]
    client = legs_tasked(params, legacy)
    if client is not None:
        return task_made(run, run, client, "leg 1 running")
    if tasks_on(params, legacy) and client_adapter(params).tasks:
        return dict(task_of({"run": run, "status": taskstate.WORKING,
                             "outcome": "leg 1 running", "leg": run}),
                    resultType="task")
    return parked(held_for(run, params), params, legacy)


def held_for(run, params):
    """-> `waited` on `run` for as long as the request's client adapter
    says (`Client.wait_s`), the server's own bound when it says none."""
    limit = client_adapter(params).wait_s
    return waited(run) if limit is None else \
        waited(run, time.monotonic() + limit)


def parked(found, params, legacy):
    """-> the result of a call that waited: an input_required result for a
    client that asks a person, else the run's state as data."""
    if found is None:
        return said("no such run")
    client = client_adapter(params)
    ask = asked_as(found, client, elicits(params, legacy))
    if ask and ask["route"] == "form":
        q = found["questions"][0]
        return {"resultType": "input_required",
                "inputRequests": {q["id"]: asked(q, found, client)},
                "requestState": json.dumps({"run": found["run"],
                                            "question": q["id"]})}
    return called(found, error=unstarted(found), client=client, ask=ask)


def unstarted(found):
    """whether `found` is a leg refused before it began (a start or an
    answer the call could not make), the one failed run a tool call says
    as an error: a run that ran and failed is its ordinary result."""
    return bool(found.get("refused")) or \
        found.get("reason") == taskstate.COULD_NOT_START


def answered(found, responses, by):
    """answer the run's open question from `responses` (an elicitation's
    results keyed by question id); -> what was done, None when nothing in
    them answers it (declined, cancelled, or another key)."""
    if found is None or found["status"] != taskstate.INPUT or \
            not found["questions"]:
        return None
    if responses and not isinstance(responses, dict):
        raise Refused(INVALID, "inputResponses is an object, each result"
                      " under its question's id")
    q = found["questions"][0]
    got = (responses or {}).get(q["id"])
    if not isinstance(got, dict) or got.get("action") != "accept":
        return None
    option, text = question.from_form(q, got.get("content"))
    if not written(text):
        raise ValueError("the answer holds " + UNWRITTEN)
    return door.answer(found["run"], option, text, question_id=q["id"],
                       by=by, detached=True)


def retried(args, params, legacy):
    """a plain call carrying the answer to the park it returned (MRTR)."""
    try:
        held = json.loads(params.get("requestState") or "")
        run, qid = held["run"], held["question"]
    except (ValueError, TypeError, KeyError):
        run = None
    if not plain_id(run):
        raise Refused(INVALID, "requestState is not one this server wrote")
    found = now_of(run)
    if found is None or not found["questions"] or \
            found["questions"][0]["id"] != qid:
        raise Refused(INVALID, "that question is no longer open")
    try:
        done = answered(found, params.get("inputResponses"),
                        dialog_by(found=found))
    except ValueError as e:
        return said(str(e))
    if done is None:
        return called(found, client=client_adapter(params))
    return parked(held_for(run, params), params, legacy)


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
    client = legs_tasked(params, legacy)
    if client is not None:
        found = now_of(run)
        if found is None:
            return no_run(run)
        if found["status"] == taskstate.WORKING:
            leg = working_leg(found)
            with FOLLOWING:
                if leg in FOLLOWED:
                    return called(found, client=client)
                FOLLOWED.add(leg)
            return dict(task_of(found, leg, client), resultType="task")
        return called(found, error=unstarted(found), client=client)
    found = waited(run, time.monotonic() + wait_of(params))
    if found is None:
        return no_run(run)
    return called(found, error=unstarted(found),
                  client=client_adapter(params))


def unattended(place=None, run=None, options=(), user=True):
    """-> (the refusal for an answer from a session to `run` in `place`, ""
    for none; whether a hook in the operator's own settings could answer,
    read only when `user`), over every client adapter core has: a folder's
    own hook runs in whichever client the operator opens there, not only
    the one asking."""
    from agentweft import clients

    seen = False
    for cls in clients.core():
        got = cls().unattended(place, run, options, user)
        if got["folder"]:
            return got["refused"], False
        seen = seen or got["user"]
    return "", seen


def held_here(found):
    """-> the refusal for an answer from a session to the run `found`, ""
    when its folder's own settings carry no hook."""
    if not (found and found.get("place")):
        return ""
    q = (found.get("questions") or [{}])[0]
    return unattended(found["place"], found.get("run"),
                      [o.get("id") for o in q.get("options") or []],
                      user=False)[0]


def picked_answer(found, args, client):
    """-> (option, text) for a picker's answer in `args` (`picked`, the
    answer string the picker gave; `words`, the follow-up line's), mapped by
    the client adapter (`answer_of`); else the tool's result saying why
    nothing is answered: a client whose adapter has no picker, picked
    beside option or text, no open question, or nothing picked."""
    if client.capabilities().get("ask") != "picker":
        return said("picked is a picker's answer and this client asks with"
                    " none: give option and text")
    if args.get("option") is not None or args.get("text") is not None:
        return said("give picked and words, or option and text, not both")
    if args.get("parts") is not None and (args.get("picked") is not None
                                          or args.get("words") is not None):
        return said("give parts, or picked and words, not both")
    run = str(args.get("run") or "")
    if not found or found.get("status") != taskstate.INPUT or \
            not found.get("questions"):
        return said(run + " waits on no question")
    q = found["questions"][0]
    if args.get("question") is not None and args["question"] != q["id"]:
        return said(str(args["question"]) + " is not the open question: "
                    + q["id"])
    try:
        got = client.answer_of(asking_of(found, q),
                               {"picked": args.get("picked"),
                                "words": args.get("words"),
                                "parts": args.get("parts")})
    except ValueError as e:
        return said(str(e))
    if got is None:
        return said("nothing was picked: " + run + " keeps waiting on "
                    + q["id"], error=False)
    return got


def run_answer(args, params, legacy):
    found = door.status(str(args.get("run") or ""))
    if held_here(found):
        return said(held_here(found))
    option, text = args.get("option"), args.get("text") or ""
    if any(args.get(k) is not None for k in ("picked", "words", "parts")):
        got = picked_answer(found, args, client_adapter(params))
        if isinstance(got, dict):
            return got
        option, text = got
    elif not isinstance(text, str):
        return said("text is the operator's answer, as text")
    if not written(text):
        return said("the answer holds " + UNWRITTEN)
    try:
        got = door.answer(str(args.get("run") or ""), option, text,
                          question_id=args.get("question"),
                          by="relayed:" + client_of(params), detached=True)
    except ValueError as e:
        return said(str(e))
    client = legs_tasked(params, legacy)
    if client is not None:
        # a leg refused before it began ends its task with what refused it
        return task_made(got["run"], got["leg"], client,
                         "carries on with the operator's answer")
    if landed(got["leg"]) is False:
        found = door.status(got["run"])
        if found is not None and found.get("refused"):
            return called(found, error=True, client=client_adapter(params))
        return said(not_carried(got["run"], got["leg"]))
    return said("answered; " + got["leg"] + " carries " + got["run"]
                + " on. run_wait for what comes next", error=False)


def cancelled(run, by, client=None):
    """-> a tool's result for a cancel of `run`: the run's state once it is
    closed, or still working and asked to stop when it has not stopped
    within CANCEL_WAIT (run_wait or a later cancel reads it closed); an
    error carrying the pids when it still runs after its legs were ended
    from outside; the run as it ended when it already had. rendered by
    `client`, the plain adapter when None. an end it hands back is TOLD
    before the cancel is asked for, since a poll of the run's task may read
    the run cancelled before this call returns."""
    was = door.status(run)
    if was is None:
        return no_run(run)
    TOLD.add(was["run"])
    ended = None
    try:
        found = door.cancel(run, by=by, wait=CANCEL_WAIT)
        ended = found if found["status"] in ENDED else None
    except door.Ended as e:
        ended = e.found
        return called(e.found, client=client) if e.found \
            else said(str(e), error=False)
    except door.StillRuns as e:
        out = said(str(e))
        out["structuredContent"] = {"run": run, "pids": e.pids}
        return out
    except ValueError as e:
        return said(str(e))
    finally:
        if ended is None:
            TOLD.discard(was["run"])
    return called(found, client=client)


def run_cancel(args, params, legacy):
    return cancelled(str(args.get("run") or ""),
                     "relayed:" + client_of(params), client_adapter(params))


START_OPTIONS = (("start it", "start the run with exactly this task"),
                 ("do not start", "nothing starts"))


SIZE_S = 120


def offered(flow, place, task, line, held=None):
    """-> the start question: who starts what where, the sizer's line as it
    printed it, the project file the call named (`held`) beside the folder's
    own, then the task whole."""
    from agentweft.orchestrate import project

    if held is not None:
        own = project.path(place)
        line = line + "\nproject file: " + str(held.path) + (
            ", in place of " + str(own) if own.is_file()
            else ", and " + str(own) + " is not there")
        if unasked(held, place):
            line = line + "\n" + "\n".join(
                projectfile.listed(held) + [projectfile.COMES])
    line = notices.safe(line + gives(flow))
    return ("Start " + flow + " in " + place + " on this task?\n" + line
            + "\n\n" + task)


def gives(flow):
    """-> a line of what `flow` gives, in the words of its own promises, so
    the question says why this flow; "" for one that cannot be read."""
    from agentweft.runner.config import config

    try:
        said = " ".join((config(flow).promises.outputs or "").split())
    except Exception:
        return ""
    return "\n" + flow + " gives " + said if said else ""


QUESTION_BELOW = "question, every line below, then a blank line and the task," \
    " word for word as sent:"


def laid_out(picker, task):
    """-> the start picker as words, for a client that shows a result's text
    in the session, where JSON would stand above the picker it holds. `task`
    is the session's own words, so it is not said back: the operator reads
    the question once, in the picker."""
    return "\n".join(
        ["ask.picker", "header: " + picker["header"], "options:"]
        + ["- " + o["label"] + ": " + o["description"]
           for o in picker["options"]]
        + [QUESTION_BELOW, picker["question"].removesuffix("\n\n" + task)])


def size_line(files, place):
    """-> the line `agentweft size <files> --workdir <place> --brief` prints,
    run as that command the way a leg is (`door.launched`): the place, or
    the folder this package sits in, may hold modules named as python's."""
    own = state.HERE.parent
    argv = door.launched(own) + ["size"] + list(files) + [
        "--workdir", place, "--brief"]
    from agentweft.runner import stopping

    try:
        r = child(argv, SIZE_S, cwd=str(own))
    except OSError as e:
        return "not sized: the sizer did not start: " + type(e).__name__
    except stopping.Asked:
        return "not sized: asked to stop before the sizer finished"
    if r.timed_out:
        return "not sized: the sizer took over %ds" % SIZE_S
    line = r.stdout
    line = line[:-1] if line.endswith("\n") else line
    if not line or "\n" in line:
        return "not sized: the sizer printed %d lines (exit %s)" % (
            len(line.split("\n")) if line else 0, r.returncode)
    return line


DRIVE_FOLDER = re.compile(r"^[A-Za-z]:(?![\\/])")


def beyond(path, place):
    """whether the file `path` names is outside `place`, where its links
    lead or, for a relative one, as written (`shellwrite.outside`, the
    hook's own reading), or cannot be read as a path. a full path is judged
    where it leads alone: it may spell the place through a link. one on a
    share the place is not on, or read from a drive's own folder (`Q:a.py`),
    is outside as written, and nothing resolves it. the sizer reads the
    change of the place alone, so it would call such a file unchanged,
    whatever it holds."""
    from agentweft.guardrails import shellwrite

    if shellwrite.share_of(path) not in ("", shellwrite.share_of(place)) or \
            DRIVE_FOLDER.match(path):
        return True
    try:
        real = os.path.realpath(os.path.join(place, path))
    except (OSError, ValueError):
        return True
    return "\0" in path or shellwrite.outside(real, place) or (
        not os.path.isabs(path) and shellwrite.outside(path, place))


def run_offer(args, params, legacy):
    flow, task, files = args.get("flow"), args.get("task"), args.get("files")
    if flow not in allowed():
        return said("not a flow this server starts: " + str(flow)
                    + ". it starts: " + ", ".join(allowed()))
    if not isinstance(task, str) or not task.strip():
        return said("task is the exact text the run will be given")
    if not isinstance(files, list) or not all(
            isinstance(f, str) and f.strip() and not f.startswith("-")
            for f in files):
        return said("files is a list of the paths the task is about, none"
                    " opening with -")
    try:
        place = str(placed(args.get("place")))
        held = projected(args)
        refused = kept_out(held, place, flow, params, legacy) \
            if unasked(held, place) else ""
    except (Refused, ValueError) as e:
        return said(str(e))
    if refused:
        return said(refused)
    for f in files:
        if beyond(f, place):
            return said(f + " is outside " + place + ": files are paths in"
                        " the place")
    line = size_line(files, place)
    question_ = offered(flow, place, task, line, held)
    out = {"flow": flow, "place": place, "task": task, "size": line}
    if held is not None:
        out["project"] = str(held.path)
    client = client_adapter(params)
    if client.capabilities().get("ask") == "picker":
        out["ask"] = {"picker": {
            "question": question_, "header": NAME,
            "options": [{"label": l, "description": d}
                        for l, d in START_OPTIONS], "other": True}}
        text = "size: " + line
    else:
        out["question"] = question_
        out["options"] = [{"label": l, "description": d}
                          for l, d in START_OPTIONS]
        text = question_ + "\n" + "\n".join(l + ": " + d
                                            for l, d in START_OPTIONS)
    if getattr(client, "folds", False):
        if "ask" in out:
            text = "a start of " + flow + " to ask about; nothing has" \
                " started" + FOLD + laid_out(out["ask"]["picker"], task)
        return said(text, error=False)
    return {"content": [{"type": "text", "text": text}],
            "structuredContent": out, "isError": False}


TOOLS = {"run_start": run_start, "run_wait": run_wait,
         "run_answer": run_answer, "run_cancel": run_cancel,
         "run_offer": run_offer}
# the tools that take a run's id
BY_RUN = ("run_wait", "run_answer", "run_cancel")


def dialog_by(place=None, found=None):
    """-> how an answer through a dialog came: where a hook in the
    operator's user settings could answer it with no person (read again
    at each answer: a hook added mid-session runs too), it is marked so.
    raises ValueError when the run's folder carries such a hook in its own
    settings: then no answer from a session is taken there."""
    if found is not None and held_here(found):
        raise ValueError(held_here(found))
    refused, hooked = unattended(place or None)
    if refused:
        raise ValueError(refused)
    return "operator:dialog-hooked" if hooked else "operator:dialog"


def asked(q, found, client=None):
    """-> the elicitation for `q` of the run `found`, worded by `client`,
    saying so when the run's folder refuses an answer from a session."""
    source = ("run " + str(found["run"])) if policed(found) else None
    out = asking(q, source, client)
    refused = unattended(found["place"], found.get("run"),
                         [o.get("id") for o in q.get("options") or []],
                         user=False)[0] if found.get("place") else ""
    if refused:
        out["params"]["message"] += "\n" + refused
    return out


def tool_call(params, legacy):
    name = params.get("name")
    args = params.get("arguments") or {}
    if not isinstance(name, str) or name not in TOOLS:
        raise Refused(INVALID, "unknown tool: " + str(name))
    if not isinstance(args, dict):
        raise Refused(INVALID, "arguments is an object")
    if name == "run_start" and params.get("requestState") is not None \
            and not projectfile.asking(params):
        return retried(args, params, legacy)
    if name in BY_RUN and not plain_id(args.get("run")):
        return no_run(args.get("run") or "")
    return TOOLS[name](args, params, legacy)


def plain_id(given):
    """whether what a client gave as a run's or a task's id is one folder's
    name (`begin.no_name`), and none of the runs folder's own (`.legs`): an
    id is joined to the runs folder and the record there opened, so a path
    given for one, a share's included, would be opened wherever it points."""
    from agentweft.runner import begin

    try:
        return isinstance(given, str) and not begin.no_name(given) and \
            not given.startswith(".")
    except UnicodeEncodeError:
        return False


def task_id(params):
    """-> the request's `taskId`. raises Refused for one no task can have."""
    task = params.get("taskId")
    if not plain_id(task):
        raise Refused(INVALID, "unknown task id")
    return task


def task_get(params):
    """-> the task object for `taskId`: a run's id, or, for a client whose
    task follows one leg (`legs_tasked`), the id of any leg of a run."""
    task = task_id(params)
    found = now_of(door.run_of(task))
    if found is None:
        raise Refused(INVALID, "unknown task id")
    return task_of(found, task, client_adapter(params))


def task_update(params):
    found = now_of(task_id(params))
    if found is None:
        raise Refused(INVALID, "unknown task id")
    try:
        answered(found, params.get("inputResponses"),
                 dialog_by(found=found))
    except ValueError as e:
        raise Refused(INVALID, str(e))
    return {}


def task_cancel(params):
    """-> the empty acknowledgement the revision asks of every accepted
    cancel: the run is asked to stop and given CANCEL_WAIT, and what is true
    of it then (cancelled, still asked to stop, ended before, or still
    running with its pids) is said by tasks/get alone."""
    run = door.run_of(task_id(params))
    if door.status(run) is None:
        raise Refused(INVALID, "unknown task id")
    TOLD.add(run)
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
            "instructions": instructions()}


def instructions():
    """-> what the session is told as it connects: a shell of its own may
    not find `agentweft` by name (a login shell may build PATH again), so
    the full path goes with it."""
    from agentweft.runner import typed

    own = typed.program()
    return INSTRUCTIONS + (
        " in a shell, type " + own + " where a line says `agentweft`, the"
        " quotes with it: " + own + " doctor --brief. in powershell, & " + own
        + " doctor --brief. the name alone may not be found there."
        if own else "")


INSTRUCTIONS = ("agentweft runs a flow on a task in a folder. run_start"
                " starts one; run_wait waits for its question or its end;"
                " a question is the operator's to answer, relayed with"
                " run_answer as they gave it; run_cancel stops it. never"
                " edit the folder while a run works in it.")


class Server(object):
    """one per process. the only thing it holds is whether the client
    opened with the older handshake, which then holds for the process, and
    the client's name, which that handshake says once and no request
    after it."""

    def __init__(self):
        self.legacy, self.client = False, None

    def opened(self, params):
        """-> the older handshake's answer."""
        self.legacy, asked = True, params.get("protocolVersion")
        said = params.get("clientInfo")
        self.client = said if isinstance(said, dict) else {}
        older = client_adapter(self.named({})).older(
            str(self.client.get("version") or ""))
        return {"protocolVersion": asked if asked in LEGACY else LEGACY[0],
                "serverInfo": info(),
                "capabilities": {"resources": {"subscribe": False},
                                 "tools": {}},
                "instructions": instructions() + (
                    " tell the operator this once, as it is: " + older + "."
                    if older else "")}

    def named(self, params):
        """`params` of a request after the older handshake, with the name
        the client gave there where a newer request carries it."""
        return dict(params, _meta=dict({META_CLIENT: self.client},
                                       **meta_of(params)))

    def handle(self, msg):
        door.reap()
        method = msg.get("method")
        params = msg.get("params") or {}
        if not isinstance(params, dict):
            raise Refused(INVALID, "params is an object")
        if method is not None and not isinstance(method, str):
            raise Refused(INVALID_REQUEST, "method is a string")
        if method == "initialize":
            return self.opened(params)
        if method is not None and method.startswith("notifications/"):
            return None
        if self.legacy:
            params = self.named(params)
        else:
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
            return {"tools": tools(params)}
        if method == "tools/call":
            return tool_call(params, self.legacy)
        if method == "resources/list":
            return {"resources": resources()}
        if method == "resources/read":
            uri = params.get("uri", "")
            if not isinstance(uri, str):
                raise Refused(INVALID, "uri is a string")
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


def child(argv, timeout, cwd=None):
    """a python process of this repo's, both ends of its pipe in utf-8: left
    to the platform, each end picks the locale's, which cannot hold every
    character a model or a flow name has. no provider credential is handed
    on: none of these calls a model. on a console no window shows: a
    server a client starts may have none, and a console program started
    from a process with none opens a window of its own."""
    from agentweft.guardrails.gates import base
    from agentweft.runner import tree

    env = dict(base.stripped(), PYTHONIOENCODING="utf-8")
    return tree.run(argv, cwd=cwd, timeout=timeout, env=env, hidden=True)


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


ROLLUP_S = 60


def read_resource(uri):
    if uri == "flows://journal":
        p = state.RUNS / "journal.md"
        text = p.read_text(encoding="utf-8", errors="replace") \
            if p.exists() else ""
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
                             + g.read_text(encoding="utf-8",
                                           errors="replace"))
                read.append(d)
        return marked("\n\n".join(parts), uri, read) if parts \
            else "no gates have run yet"
    if uri == "flows://rollup":
        own = state.HERE.parent
        r = child(door.launched(own, own / "rollup.py"), ROLLUP_S,
                  cwd=str(own))
        if r.timed_out or r.returncode:
            return "the rollup did not run (" + (
                "it took over %ds" % ROLLUP_S if r.timed_out
                else "exit " + str(r.returncode)) + ")"
        return r.stdout or "nothing yet"
    if uri.startswith("flows://run/"):
        name = uri[len("flows://run/"):]
        d = state.RUNS / name if plain_id(name) else None
        if d is None or not d.is_dir():
            raise ValueError("no such run: " + uri)
        parts = []
        for f in sorted(p for p in d.rglob("*") if p.is_file()):
            parts.append("## " + f.relative_to(d).as_posix() + "\n\n"
                         + f.read_text(encoding="utf-8", errors="replace"))
        return marked("\n\n".join(parts), uri, [d])
    raise ValueError("no such resource: " + uri)


# the requests answered on a thread of their own: a call may wait for a leg,
# and a cancel waits for one to stop
APART = ("tools/call", "tasks/cancel")


def serve(stdin=None, stdout=None):
    from agentweft.runner import prompts

    try:
        named = operator_mcp().get("client")
    except ValueError:
        named = None
    if named is not None:
        from agentweft import clients

        try:
            clients.found(named)
        except ValueError as e:
            sys.stderr.write("mcp: client: " + str(e) + "\n")
            return 1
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
    # {request id: the stop of each request in flight under it}, and the stop
    # of a request read and not yet begun, by the message it came in
    asked, unbegun = {}, {}
    guard = threading.Lock()

    def noted(msg):
        stop = threading.Event()
        with guard:
            asked.setdefault(json.dumps(msg.get("id")), []).append(stop)
        return stop

    def apart(msg):
        # noted as it is read, not on the thread that answers it: a cancel on
        # the next line may be read before that thread begins
        if msg.get("method") not in APART:
            return False
        unbegun[id(msg)] = noted(msg)
        return True

    def handle(msg):
        if msg.get("method") == "notifications/cancelled":
            params = msg.get("params") or {}
            if not isinstance(params, dict):
                return {"error": {"code": INVALID,
                                  "message": "params is an object"}}
            said = params.get("requestId")
            with guard:
                ends = list(asked.get(json.dumps(said)) or [])
            for stop in ends:
                stop.set()
            return None
        key = json.dumps(msg.get("id"))
        stop = unbegun.pop(id(msg), None) or noted(msg)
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
                asked[key].remove(stop)
                if not asked[key]:
                    del asked[key]
        return transport.SILENT if stop.is_set() else out

    return transport.loop(handle, stdin, stdout, apart=apart)
