"""`agentweft mcp guard`: the plugin's guard hook. before any tool of a
session runs, it refuses one that may change files under a run working in a
place: a tool in that folder, a path the call names under it, a shell
command that names it from elsewhere. tools that only read, and agentweft's
own, go through. it also keeps the session's shell from answering a run's question
as the operator (`agentweft answer` with no `--relayed`) or from starting an
agentweft server of its own, whose dialog answers would read as the
operator's.

it guards the session, never the run: the run's own gates do not lean on
it, and a session with hooks off loses this and no guarantee. what it cannot
see: a shell command that reaches the place without naming it (a variable, a
script, a link). Claude Code hands the hook the tool call as JSON on stdin;
exit 2 refuses the call and shows stderr to the model. it fails closed for a
tool that may write: a guard that raises refuses it, one past its own
deadline (DEADLINE_S, under the hook's timeout) refuses, and the plugin's
second entry, on the built-in tools that write (WRITES), refuses with a
reason when `agentweft` cannot start at all (not on the path, a broken
install). a tool that only reads, and agentweft's own, are never refused for
the guard's own failure: a session with no `agentweft` to start keeps them.
left open: another tool while `agentweft` cannot start, and a process Claude
Code kills at its timeout before the guard's timer fires; Claude Code then
runs the tool.
"""
import json
import os
import shlex
import sys
import threading
from pathlib import Path

REFUSE = 2
DEADLINE_S = 20
READS = ("Read", "Glob", "Grep", "LS", "NotebookRead", "WebFetch",
         "WebSearch", "TodoWrite", "ToolSearch")
OWN = "mcp__agentweft__"
SHELLS = ("Bash", "PowerShell")
WRITES = SHELLS + ("Edit", "Write", "MultiEdit", "NotebookEdit")
PYTHONS = ("python", "python3", "pythonw", "py")
SHELL_PROGRAMS = ("bash", "sh", "zsh", "cmd", "powershell", "pwsh")
SEPARATORS = (";", "&", "&&", "|", "||", "(", ")", "$", "`")


def busy(path, working=None):
    """-> the run working in `path` or in a folder above it, None when
    none is."""
    from agentweft.runner import door

    try:
        here = Path(path).resolve()
    except (OSError, ValueError):
        return None
    working = door.working() if working is None else working
    for p in [here] + list(here.parents):
        held = door.holder(p)
        if held is not None:
            return held or "(a leg starting)"
        if p in working:
            return working[p]
    return None


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            for s in strings(v):
                yield s
    elif isinstance(value, list):
        for v in value:
            for s in strings(v):
                yield s


def targets(call):
    """-> the folders a tool call touches: the session's, and every value
    the call gives that reads as a path. an unreadable call is judged by
    the folder the hook runs in, which is the session's."""
    if not isinstance(call, dict):
        return [os.getcwd()]
    out = [call.get("cwd") or os.getcwd()]
    if call.get("tool_name") in SHELLS:
        return out
    for said in strings(call.get("tool_input")):
        said = said.strip()
        if not said or "\n" in said or len(said) > 1000:
            continue
        p = Path(said)
        if p.is_absolute() or "/" in said or "\\" in said:
            out.append(str(p if p.is_absolute() else Path(out[0]) / p))
    return out


def folded(text):
    return os.path.normcase(text.replace("\\", "/")).replace("\\", "/")


def held(working):
    """-> {place: run} for every place a run works in or a leg holds."""
    from agentweft.runner import door

    out = dict(working)
    legs = Path(door.state.RUNS) / door.LEGS
    for lock in legs.glob("place-*.lock") if legs.is_dir() else []:
        try:
            place = json.loads(lock.read_text(encoding="utf-8")).get("place")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(place, str) and place:
            by = door.holder(place)
            if by is not None:
                out[Path(place)] = by or "(a leg starting)"
    return out


def named(command, working):
    """-> the run working in a place `command` names, None for none."""
    said = folded(command)
    for place, run in held(working).items():
        if folded(str(place)) in said:
            return run
    return None


def simple_commands(command):
    """-> each simple command of a shell line as its words, split at the
    separators of bash, PowerShell and cmd (`;`, `&`, `&&`, `|`, `||`, a
    subshell's brackets, `$(`, a backtick, a line break). a backslash is a
    letter here, as in a Windows path. raises ValueError for a line that
    does not parse (an open quote)."""
    lex = shlex.shlex(command.replace("\r", "\n").replace("\n", " ; "),
                      posix=True, punctuation_chars=";&|()$`")
    lex.whitespace_split = True
    lex.escape = ""
    out, words = [], []
    for token in lex:
        if token in SEPARATORS or set(token) <= set(";&|()$`"):
            if words:
                out.append(words)
            words = []
        else:
            words.append(token)
    if words:
        out.append(words)
    return out


def program(word):
    name = word.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return name[:-4] if name.endswith(".exe") else name


def answers(command, depth=0):
    """-> whether a shell line runs `agentweft answer`, or a flow's carry-on
    `--answer`, without its own `--relayed <client>`, any `agentweft mcp`,
    or Python code naming
    agentweft (`python -c`), read program by program; a line that does not
    parse and names agentweft counts as one."""
    try:
        parts = simple_commands(command)
    except ValueError:
        return "agentweft" in command.lower()
    for words in parts:
        while words and ("=" in words[0] and not words[0].startswith("-")
                         or program(words[0]) in ("call", "start", "exec",
                                                  "env", "time")):
            words = words[1:]
        if not words:
            continue
        name, args = program(words[0]), words[1:]
        if name in SHELL_PROGRAMS and depth < 3:
            inner = [a for a in args if not a.startswith(("-", "/"))]
            if answers(" ".join(inner), depth + 1):
                return True
            continue
        if name in PYTHONS or name.startswith("python3."):
            if "-c" in args and "agentweft" in " ".join(
                    args[args.index("-c") + 1:]).lower():
                return True
            if "-m" in args and args.index("-m") + 1 < len(args):
                at = args.index("-m") + 1
                if not args[at].split(".")[0] == "agentweft":
                    continue
                name, args = "agentweft", args[at + 1:]
            else:
                scripts = [a for a in args if not a.startswith("-")]
                if not scripts or program(scripts[0]) != "run.py":
                    continue
                name, args = "agentweft", args[args.index(scripts[0]) + 1:]
        if name == "run.py":
            name = "agentweft"
        if name != "agentweft" or not args:
            continue
        verb = args[0].lower()
        if verb == "mcp":
            return True
        if (verb == "answer" or carries_an_answer(args)) and \
                not relayed_by(args):
            return True
    return False


def carries_an_answer(args):
    """whether `agentweft <flow> ...` answers a run waiting on a question
    through the flow's own carry-on form (`--resume <run> --answer ...`):
    read by the runner's own reader, so any word the runner takes as an
    answer counts here too."""
    from agentweft.runner.ruling import answer_at

    return answer_at(args) is not None


def relayed_by(args):
    """whether the words name the client that relays the answer: a last
    `--relayed` followed by a value."""
    relayed = [i for i, a in enumerate(args) if a == "--relayed"]
    return bool(relayed) and relayed[-1] + 1 < len(args) and \
        not args[relayed[-1] + 1].startswith("-")


def judged(call):
    """-> why the call is refused, "" when it may run."""
    tool = call.get("tool_name") if isinstance(call, dict) else None
    if isinstance(tool, str) and (tool in READS or tool.startswith(OWN)):
        return ""
    from agentweft.runner import door

    given = call.get("tool_input") if isinstance(call, dict) else None
    command = given.get("command") if isinstance(given, dict) else None
    if tool in SHELLS and isinstance(command, str) and answers(command):
        return ("a run's question is the operator's to answer at their own"
                " terminal, and an agentweft server started here would"
                " answer as their dialog. show them the question instead"
                " (agentweft questions <run>).")
    working = door.working()
    for where in targets(call):
        by = busy(where, working)
        if by:
            return ("run " + by + " is working in " + str(where) + "; "
                    + str(tool or "this tool") + " may change files under"
                    " it. wait for the run (run_wait) or cancel it"
                    " (run_cancel) first.")
    if tool in SHELLS and isinstance(command, str):
        by = named(command, working)
        if by:
            return ("run " + by + " is working in a folder this command"
                    " names. wait for the run (run_wait) or cancel it"
                    " (run_cancel) first.")
    return ""


LATE = ("the guard did not finish in time, so it lets no tool through;"
        " agentweft status shows the runs")


def overdue(stderr, secs):
    """refuse from a timer once `secs` have gone by: Claude Code runs the
    tool when it kills a hook at its timeout, so the guard answers first."""
    def late():
        try:
            stderr.write("agentweft: " + LATE + "\n")
            stderr.flush()
        finally:
            os._exit(REFUSE)

    timer = threading.Timer(secs, late)
    timer.daemon = True
    timer.start()
    return timer


def ready():
    """-> 0 once everything the guard reads with imports here."""
    from agentweft.runner import door

    return 0 if door.working else 1


def main(stdin=None, stderr=None, secs=DEADLINE_S):
    stdin = stdin or sys.stdin
    stderr = stderr or sys.stderr
    timer = overdue(stderr, secs) if secs else None
    try:
        try:
            call = json.loads(stdin.read() or "null")
        except ValueError:
            call = None
        try:
            why = judged(call)
        except Exception as e:
            why = ("the guard could not read where runs work ("
                   + type(e).__name__ + "), so it lets no tool through;"
                   " agentweft status shows the runs")
    finally:
        if timer is not None:
            timer.cancel()
    if why:
        stderr.write("agentweft: " + why + "\n")
        return REFUSE
    return 0
