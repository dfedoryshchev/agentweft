"""the Claude Code plugin's two notices, wired in its hooks.json: `agentweft
mcp starting`, the hook before a run_start call, shows the operator the task
the session's model wrote beside their own last lines and the uncommitted
changes already in the folder, and `agentweft mcp hello`, the hook as a
session opens, names the run in progress in the folder, or says agentweft is
ready when there is none.

display only: neither decides on anything, and on any failure each shows
less, or nothing, and exits 0. the start notice leaves a stamp, keyed by
the task's digest, that says it was shown and to which session.
"""
import datetime
import hashlib
import json
import sys
import time
from pathlib import Path

from agentweft.runner import state

SHOWN = ".shown"
SHOWN_MOST = 4000
# a stamp older than this is a notice for another start
FRESH_S = 120
LAST = 3
NOTIFICATION = "<task-notification>"
SAID = {"\r": "\\r", "\t": "\\t"}


def plain(text):
    """-> `text` with every control character written out (`\\x1b`), so a
    line cannot move the cursor or wipe what the notice shows."""
    return "".join(
        c if 32 <= ord(c) < 127 or ord(c) >= 160
        else SAID.get(c, "\\x%02x" % ord(c)) for c in text)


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


def digest(text):
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def typed(entry):
    """-> the text the operator typed that a transcript line holds, CRLF read
    as one line break; None for any other line: a tool's result, the
    model's turn, an entry Claude Code marks `isMeta` (a loaded skill's
    body, put in the operator's turn), or a notice Claude Code put there
    (`<task-notification>`)."""
    if not isinstance(entry, dict) or entry.get("type") != "user" or \
            entry.get("isMeta") is True:
        return None
    message = entry.get("message") or {}
    if not isinstance(message, dict) or message.get("role") != "user":
        return None
    content = message.get("content")
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") != "text"
               for b in content):
            return None
        content = "\n".join(b.get("text") or "" for b in content
                            if isinstance(b, dict))
    if not isinstance(content, str) or not content.strip():
        return None
    if content.lstrip().startswith(NOTIFICATION):
        return None
    return content.replace("\r\n", "\n")


def last_typed(path, most=LAST):
    """-> the operator's last `most` typed lines in the transcript at
    `path`, oldest first; [] when it cannot be read."""
    try:
        raw = Path(path).read_bytes().decode("utf-8", "replace")
    except (OSError, TypeError):
        return []
    out = []
    for line in raw.split("\n"):
        try:
            said = typed(json.loads(line))
        except ValueError:
            continue
        if said is not None:
            out.append(said)
    return out[-most:]


def task_in(tool_input):
    """-> the task text a run_start call carries, read from `task_file`
    when it names one; None when there is neither."""
    task = tool_input.get("task")
    if isinstance(task, str):
        return task
    named = tool_input.get("task_file")
    if isinstance(named, str):
        try:
            return Path(named).read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return None
    return None


def stamp_path(task):
    return Path(state.RUNS) / SHOWN / (digest(task) + ".json")


def stamp(task, data):
    path = stamp_path(task)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "t": time.time(), "session": data.get("session_id"),
        "transcript": data.get("transcript_path"),
        "at": datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ")}), encoding="utf-8")


def stamped(task, now=None):
    """-> the stamp the start notice left for `task` within FRESH_S, None
    when there is none: then the task was not shown before the start."""
    if not isinstance(task, str):
        return None
    try:
        data = json.loads(stamp_path(task).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    t = data.get("t") if isinstance(data, dict) else None
    now = time.time() if now is None else now
    if not isinstance(t, (int, float)) or not 0 <= now - t <= FRESH_S:
        return None
    return data


def take(task, now=None):
    """-> the stamp `stamped` reads for `task`, removed as it is read: one
    notice proves one start, so a second start on the same text, from this
    session or another, finds none. every call re-runs the hook, so a start
    that is refused and tried again gets a fresh stamp."""
    got = stamped(task, now)
    if isinstance(task, str):
        try:
            stamp_path(task).unlink()
        except OSError:
            pass
    return got


def at_start(task, now=None):
    """-> what a run started now on `task` keeps of its start notice
    (`kept`), the notice's stamp taken."""
    return kept(take(task if task is not None else "", now), task)


def kept(got, task):
    """-> `task_shown`, whether the notice showed the operator this task, and
    `guard`, whether the plugin's hooks (the guard among them) ran in the
    session that started it, which the stamp `got` proves. a start with no
    task has nothing to show, so it keeps the guard alone."""
    out = {"guard": GUARD_LOADED if got else GUARD_UNSEEN}
    if task is not None:
        out["task_shown"] = got is not None
    return out


GUARD_LOADED, GUARD_UNSEEN = "loaded", "not seen"


CHANGED_MOST = 8


def changed_in(place):
    """-> the paths `git status` lists as uncommitted in `place`, [] when
    there are none or the folder cannot be read as a git work tree."""
    from agentweft.runner import summary

    if not isinstance(place, str) or not place:
        return []
    try:
        return sorted(set(p for _, p in summary._porcelain(place)))
    except Exception:
        return []


def changed_line(place):
    """-> the notice's line naming the changes already in `place`, which a
    run started there takes as its starting point; None when there are
    none."""
    left = changed_in(place)
    if not left:
        return None
    more = len(left) - CHANGED_MOST
    return ("the folder already holds uncommitted changes, which the run"
            " starts on top of: " + ", ".join(plain(p) for p in
                                              left[:CHANGED_MOST])
            + (", and %d more" % more if more > 0 else ""))


def shown_task(data):
    """-> the notice's words for a run_start hook input `data`, None when
    the call carries no task to show."""
    tool_input = data.get("tool_input") or {}
    task = task_in(tool_input) if isinstance(tool_input, dict) else None
    if task is None:
        return None, None
    lines = ["agentweft will start " + str(tool_input.get("flow"))
             + " on this task, written by the session's model:"]
    lines.extend("    " + plain(l) for l in task.replace("\r\n", "\n").split(
        "\n"))
    mine = last_typed(data.get("transcript_path"))
    if mine:
        lines.append("the operator's last lines:")
        for said in mine:
            lines.extend("    " + plain(l) for l in said.split("\n"))
    left = changed_line(tool_input.get("place"))
    if left:
        lines.append(left)
    lines.append("if that is not the task, say so: the run can be cancelled")
    said = "\n".join(lines)
    if len(said) > SHOWN_MOST:
        said = said[:SHOWN_MOST] + "\n[cut: the whole task is in the run's" \
            " task file]"
    return said, task


def starting(argv=(), stdin=None, stdout=None):
    """the hook before a run_start call: show the task and the operator's last lines,
    and leave the stamp; a call with no task is stamped under the empty
    text, which says the plugin's hooks ran. never blocks the call."""
    try:
        data = hook_input(stdin)
        said, task = shown_task(data)
        if said is not None:
            emit(stdout, {"systemMessage": said})
        stamp(task if task is not None else "", data)
    except Exception:
        return 0
    return 0


QUESTION_MOST = 200
RUN_LINE = "agentweft: run "


def hello_lines(place):
    """-> the lines a session opening in `place` is told: the run that holds
    it (`door.holds`: working, or waiting on a question, named with the
    question's first line), and whether a hook could answer a run's
    dialog."""
    from agentweft.runner import door, taskstate

    from . import hooked

    lines = []
    run, held_as = (door.holds().get(Path(place).resolve()) if place
                    else None) or (None, None)
    if run and held_as == taskstate.INPUT:
        from .guard import waits_on

        found = door.status(run) or {}
        asks = found.get("questions") or [{}]
        first = str(asks[0].get("text") or "").replace("\r\n", "\n").split(
            "\n")[0]
        lines.append(RUN_LINE + run + " is waiting on "
                     + waits_on(asks[0]) + " in this folder"
                     + (": " + plain(first[:QUESTION_MOST])
                        if first.strip() else "")
                     + "; run_wait " + run + " shows it whole, run_answer"
                     " answers it")
    elif run:
        found = door.status(run) or {}
        lines.append(RUN_LINE + run + " is "
                     + str(found.get("status") or "working").replace("_", " ")
                     + " in this folder; run_wait " + run + " picks it up")
    if place and hooked.in_folder(place):
        lines.append("agentweft: " + hooked.refused(run))
    elif hooked.dialog_hooked():
        lines.append("agentweft: an Elicitation hook in Claude Code's user"
                     " settings, or in an installed plugin they enable,"
                     " could answer a run's dialog; such an answer is recorded as"
                     " operator:dialog-hooked (managed settings are not read)")
    return lines


READY = "agentweft ready"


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
