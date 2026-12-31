"""the operator's own yes to a project file from outside the folders a run may
start in. the file names programs the run's gates start, and a session's model
is the one that names the file, so the model's word, a picker's answer it
carries included, never lets it in: only an answer the client brings back from
its form dialog does."""
import json
import subprocess

from agentweft.runner.typed import quoted

ASK = "project-file"
YES, NO = "yes", "no"
# a file agreed to for a place, for as long as this server lives: one session
AGREED = set()
SHOWN, WIDE = 12, 200
OUTSIDE = "outside the folders a run may start in"
COMES = ("that file is " + OUTSIDE + ", so a dialog asks for the operator's"
         " yes to it before the run starts.")


def digest(held):
    return held.sha256()


def key(held, place):
    return {"place": str(place), "file": str(held.path),
            "sha256": digest(held)}


def agreed(held, place):
    return tuple(sorted(key(held, place).items())) in AGREED


def agree(held, place):
    AGREED.add(tuple(sorted(key(held, place).items())))


def flags(held, place):
    """-> what names `held` to the leg, which opens the file again: for one
    agreed to, the bytes it was agreed to as go with it."""
    from agentweft.orchestrate import project

    return [project.FLAG, str(held.path)] + (
        [project.AGREED, digest(held)] if agreed(held, place) else [])


def plain(text):
    """-> `text` with each character that does not print written as its
    escape, so nothing in the file breaks a line or turns one around."""
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in text)


def spelled(argv):
    """-> `argv` on one line, cut at WIDE with the count of what was left
    out."""
    said = plain(subprocess.list2cmdline(argv))
    more = len(said) - WIDE
    return said if more <= 0 else (
        said[:WIDE] + "... (" + str(more) + " more character"
        + ("" if more == 1 else "s") + ")")


def commands(held):
    """-> [(what starts it, its argv)] for every program the project file
    `held` can make a run start: the suite's, then the gates'."""
    from agentweft.guardrails import suites

    said = held.read()
    out = []
    for s in suites.declared(held):
        out += [("tests " + s.name + " (" + how + ")",
                 ["<file>" if w == suites.TEST else w
                  for w in s.command(one)])
                for how, one in (("one file", True), ("every file", False))]
    return out + [("gate " + name, said.gate(name)) for name in said.gates()]


def listed(held):
    """-> the lines naming what the file can make a run start, and what else
    of its own those programs are given."""
    found = commands(held)
    out = ["it names no command."] if not found else [
        "it names " + str(len(found)) + " command"
        + ("" if len(found) == 1 else "s") + " the run can start as you:"]
    out += ["- " + plain(what) + ": " + spelled(argv)
            for what, argv in found[:SHOWN]]
    more = len(found) - SHOWN
    if more > 0:
        out.append("- and " + str(more) + " more not shown: read the file")
    names = held.read().env()
    if names:
        out.append("what the gates start is also given, from the folder's"
                   " .env: " + spelled(names))
    return out


def question(held, place):
    """-> the elicitation that asks the operator to let `held` in. a client
    may show its first line alone, so that line is the question."""
    from agentweft.orchestrate import project

    own = project.path(place)
    lines = ["Let the run in " + plain(str(place)) + " use the project file "
             + plain(str(held.path)) + ", " + OUTSIDE + "?"]
    if own.is_file():
        lines.append("it is read in place of " + plain(str(own)) + ".")
    lines += listed(held) + ["No, Decline or Esc starts nothing."]
    return {"method": "elicitation/create", "params": {
        "mode": "form", "message": "\n".join(lines), "requestedSchema": {
            "type": "object", "required": ["answer"], "properties": {
                "answer": {"type": "string", "title": "answer", "oneOf": [
                    {"const": YES, "title": "use this file and start"},
                    {"const": NO, "title": "start nothing"}]}}}}}


def refusal(held, place, flow, why):
    """-> the one line for a start whose project file is not let in."""
    return ("not started: the project file " + plain(str(held.path)) + " is "
            + OUTSIDE + ", and only the operator's own yes in this client's"
            " dialog lets it in, but " + why + ". the operator can start the"
            " run at their own terminal: agentweft " + str(flow)
            + " --workdir " + quoted(plain(str(place))) + " --project "
            + quoted(plain(str(held.path))) + " --task-file <file>")


NO_DIALOG = "this client has none"
FOLDER_HOOK = ("a hook in the folder's own client settings could answer it for"
               " them")
USER_HOOK = "a hook in their client settings could answer it for them"
NOT_YES = "it was not answered yes"


def said_yes(params, held, place):
    """-> whether the request answers `question` for this file as it reads
    now: True for a yes, False for any other answer, None when it carries
    none, or one to a question asked of another file or other bytes."""
    try:
        state = json.loads(params.get("requestState") or "")
    except (ValueError, TypeError):
        return None
    if not isinstance(state, dict) or state.get(ASK) != key(held, place):
        return None
    answers = params.get("inputResponses")
    got = answers.get(ASK) if isinstance(answers, dict) else None
    content = got.get("content") if isinstance(got, dict) else None
    return isinstance(content, dict) and got.get("action") == "accept" \
        and content.get("answer") == YES


def asking(params):
    """-> whether the retry `params` carries the answer to `question`, not
    to a run's own."""
    try:
        state = json.loads(params.get("requestState") or "")
    except (ValueError, TypeError):
        return False
    return isinstance(state, dict) and ASK in state


def required(held, place):
    """-> the input_required result that asks `question`."""
    return {"resultType": "input_required",
            "inputRequests": {ASK: question(held, place)},
            "requestState": json.dumps({ASK: key(held, place)})}
