"""the Claude Code plugin's two notices, wired in its hooks.json: `agentweft
client claude-code starting` (also `agentweft mcp starting`), the hook
before a run_start call, and `agentweft client claude-code hello` (also
`agentweft mcp hello`), the hook as a session opens. the facts are core's
(`agentweft.clients.notices`); the hook's JSON in and out, the transcript
reader and the words on the dialog hook are Claude Code's.

on any failure each shows less, or nothing, and exits 0.
"""
import json
import re
import sys
from pathlib import Path

from agentweft.clients import notices
from agentweft.clients.notices import (CHANGED_MOST, FRESH_S, GUARD_LOADED,
                                       GUARD_UNSEEN, QUESTION_MOST, READY,
                                       RUN_LINE, SHOWN, SHOWN_MOST,
                                       at_start, changed_in, changed_line,
                                       digest, kept, plain, stamp_path,
                                       stamped, take, task_in)

__all__ = ["CHANGED_MOST", "FRESH_S", "GUARD_LOADED", "GUARD_UNSEEN",
           "QUESTION_MOST", "READY", "RUN_LINE", "SHOWN", "SHOWN_MOST",
           "at_start", "changed_in", "changed_line", "digest", "kept",
           "plain", "stamp_path", "stamped", "take", "task_in", "LAST",
           "NOTIFICATION", "hook_input", "emit", "typed", "last_typed",
           "stamp", "shown_task", "starting", "hello_lines", "hello"]

LAST = 3
NOTIFICATION = "<task-notification>"
# what a transcript holds of a typed command: Claude Code's own have the name
# first and `<command-args></command-args>` when there are none, a skill's the
# message first and no arguments part
MESSAGE = r"(?:<command-message>[^<]*</command-message>\s*)?"
COMMAND = re.compile(MESSAGE + r"<command-name>(?P<name>[^<]*)</command-name>"
                     r"\s*" + MESSAGE + r"(?:<command-args>(?P<args>.*)"
                     r"</command-args>)?", re.S)
SHELL = re.compile(r"<bash-input>(.*)</bash-input>", re.S)
PRINTED = ("local-command-stdout", "local-command-stderr",
           "local-command-caveat", "bash-stdout", "bash-stderr")


def hook_input(stdin):
    raw = (stdin or sys.stdin.buffer).read()
    if isinstance(raw, str):
        raw = raw.encode("utf-8", "surrogatepass")
    data = json.loads(raw.decode("utf-8", "surrogatepass"))
    return data if isinstance(data, dict) else {}


def emit(stdout, data):
    """write a hook's answer as ASCII JSON: no console code page can break
    it."""
    stream = stdout or sys.stdout.buffer
    stream.write((json.dumps(data, ensure_ascii=True) + "\n").encode("ascii"))
    stream.flush()


def printed(said):
    """whether `said` is only what a command printed: one block of PRINTED
    or more, each to its first close, and nothing but space between them."""
    at = 0
    while at < len(said):
        tag = next((t for t in PRINTED if said.startswith("<" + t + ">", at)),
                   None)
        end = said.find("</" + tag + ">", at) if tag else -1
        if end < 0:
            return False
        at = end + len(tag) + 3
        while at < len(said) and said[at].isspace():
            at = at + 1
    return True


def unmarked(text):
    """-> what the operator typed in a line Claude Code wrote whole as its
    own markup: a command with its arguments, `/<name> <arguments>`, or a
    shell line, `! <line>`; "" for a command with none, and for what a
    command printed. a line that holds a word outside the markup is the
    operator's, as it is."""
    said = text.strip()
    m = COMMAND.fullmatch(said)
    if m:
        args = (m.group("args") or "").strip()
        return m.group("name").strip() + " " + args if args else ""
    m = SHELL.fullmatch(said)
    if m:
        return "! " + m.group(1).strip()
    return "" if printed(said) else text


def typed(entry):
    """-> the text the operator typed that a transcript line holds, CRLF read
    as one line break and the markup Claude Code keeps a command in taken off
    (`unmarked`), an image or a file sent beside it left out; None for any
    other line: a tool's result, the model's turn, an entry Claude Code
    marks `isMeta` (a loaded skill's body, put in the operator's turn), a
    notice Claude Code put there (`<task-notification>`), or a line that is
    only its markup."""
    if not isinstance(entry, dict) or entry.get("type") != "user" or \
            entry.get("isMeta") is True:
        return None
    message = entry.get("message") or {}
    if not isinstance(message, dict) or message.get("role") != "user":
        return None
    content = message.get("content")
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result"
               for b in content):
            return None
        content = "\n".join(b.get("text") or "" for b in content
                            if isinstance(b, dict) and b.get("type") == "text")
    if not isinstance(content, str) or not content.strip():
        return None
    if content.lstrip().startswith(NOTIFICATION):
        return None
    return unmarked(content.replace("\r\n", "\n")) or None


PICKED_MOST = 80


def answered(entry):
    """-> [(the question whole, the operator's answer)] of the picker a
    transcript line holds; [] for any other line, and for a picker that
    resolved itself while the operator was away (`afkTimeoutMs`), which
    carries no answer of theirs."""
    if not isinstance(entry, dict) or entry.get("type") != "user":
        return []
    result = entry.get("toolUseResult")
    if not isinstance(result, dict) or "afkTimeoutMs" in result or \
            not isinstance(result.get("answers"), dict):
        return []
    return [(str(asked), answer.strip())
            for asked, answer in result["answers"].items()
            if isinstance(answer, str) and answer.strip()]


def picked(entry):
    """-> `picked "<answer>" for: <the question's first line>` for each of
    `answered`."""
    return ["picked \"" + answer + "\" for: " + asked.replace(
        "\r\n", "\n").split("\n")[0][:PICKED_MOST]
        for asked, answer in answered(entry)]


def entries(path):
    """-> each entry of the transcript at `path`, oldest first; none when it
    cannot be read."""
    try:
        raw = Path(path).read_bytes().decode("utf-8", "replace")
    except (OSError, TypeError):
        return
    for line in raw.split("\n"):
        try:
            yield json.loads(line)
        except ValueError:
            continue


def last_typed(path, most=LAST):
    """-> the operator's last `most` typed lines and picker answers in the
    transcript at `path`, oldest first; [] when it cannot be read."""
    out = []
    for entry in entries(path):
        said = typed(entry)
        out.extend(picked(entry) if said is None else [said])
    return out[-most:]


def stamp(task, data, shown=True):
    """leave core's stamp for `task`, naming the session and transcript the
    hook payload `data` gives, and whether the notice was handed over. one
    that cannot be written is passed over: the notice owes it nothing."""
    try:
        notices.stamp(task, data.get("session_id"),
                      data.get("transcript_path"), shown)
    except OSError:
        pass


def shown_task(data):
    """-> (the notice's words for a run_start hook input `data`, the task),
    (None, None) when the call carries neither a task nor a project file to
    show."""
    tool_input = data.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        return None, None
    task, named = task_in(tool_input), tool_input.get("project")
    if task is None and notices.project_line(named, None) is None:
        return None, None
    path = data.get("transcript_path")
    return notices.start_text(tool_input.get("flow"), task, last_typed(path),
                              tool_input.get("place"), named, [
                                  asked for entry in entries(path)
                                  for asked, _ in answered(entry)]), task


def starting(argv=(), stdin=None, stdout=None):
    """the hook before a run_start call: show the task and the operator's
    last lines, and leave the stamp; a call with no task is stamped under
    the empty text, which says the plugin's hooks ran. the stamp is left
    first, saying only that, so a hook the client ends at its timeout has
    left it; written again as shown once the notice is out, and taken back
    when the notice cannot be written. never blocks the call."""
    task = None
    try:
        data = hook_input(stdin)
        tool_input = data.get("tool_input") or {}
        task = (task_in(tool_input) if isinstance(tool_input, dict)
                else None) or ""
        stamp(task, data, shown=False)
        said, _ = shown_task(data)
        if said is not None:
            emit(stdout, {"systemMessage": said})
            stamp(task or "", data)
    except Exception:
        take(task)
    return 0


def hello_lines(place):
    """-> the lines a session opening in `place` is told: the run that holds
    it (`notices.held_lines`), and whether a hook could answer a run's
    dialog."""
    from . import unattended as hooked

    lines, run = notices.held_lines(place)
    if place and hooked.in_folder(place):
        lines.append("agentweft: " + hooked.refused(run))
    elif hooked.dialog_hooked():
        lines.append("agentweft: an Elicitation hook in Claude Code's user"
                     " settings, or in an installed plugin they enable,"
                     " could answer a run's dialog; such an answer is recorded as"
                     " operator:dialog-hooked (managed settings are not read)")
    return lines


def hello(argv=(), stdin=None, stdout=None):
    """SessionStart: name the run in progress in the session's folder, or,
    with none, show the operator that the plugin loaded (`READY`, never put
    in the model's context, and not again after a compaction). quiet when
    agentweft cannot read the folder."""
    try:
        data = hook_input(stdin)
        lines = hello_lines(data.get("cwd"))
        held = bool(lines) and lines[0].startswith(RUN_LINE)
        shown = lines if held or data.get("source") == "compact" \
            else [READY] + lines
        if not shown:
            return 0
        out = {"systemMessage": " | ".join(shown)}
        if lines:
            out["hookSpecificOutput"] = {"hookEventName": "SessionStart",
                                         "additionalContext": "\n".join(lines)}
        emit(stdout, out)
    except Exception:
        return 0
    return 0
