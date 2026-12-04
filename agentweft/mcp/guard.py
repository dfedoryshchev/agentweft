"""`agentweft mcp guard`: the plugin's one hook. before a session's own
write, edit or shell tool runs, it refuses that tool when the session works
in a place a run is working in (or would write into one), so the session
cannot change the files under a run started from it.

it guards the window, never the run: the run's own gates do not lean on
it, and a session with hooks off loses this and no guarantee. Claude Code
hands the hook the tool call as JSON on stdin; exit 2 refuses the call and
shows stderr to the model.
"""
import json
import os
import sys
from pathlib import Path

from agentweft.runner import door

REFUSE = 2
PATH_KEYS = ("file_path", "notebook_path", "path")


def busy(path, working=None):
    """-> the run working in `path` or in a folder above it, None when
    none is."""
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


def targets(call):
    """-> the folders a tool call touches: the session's, and any file the
    call names. an unreadable call is judged by the folder the hook runs
    in, which is the session's."""
    if not isinstance(call, dict):
        return [os.getcwd()]
    out = [call.get("cwd") or os.getcwd()]
    given = call.get("tool_input")
    if isinstance(given, dict):
        for key in PATH_KEYS:
            if isinstance(given.get(key), str) and given[key].strip():
                p = Path(given[key])
                out.append(str(p if p.is_absolute() else Path(out[0]) / p))
    return out


def main(stdin=None, stderr=None):
    stdin = stdin or sys.stdin
    stderr = stderr or sys.stderr
    try:
        call = json.loads(stdin.read() or "null")
    except ValueError:
        call = None
    working = door.working()
    for where in targets(call):
        by = busy(where, working)
        if by:
            tool = call.get("tool_name") if isinstance(call, dict) else None
            stderr.write("agentweft: run " + by + " is working in "
                         + str(where) + "; " + str(tool or "this tool")
                         + " would change files under it. wait for the run"
                         " (run_wait) or cancel it (run_cancel) first.\n")
            return REFUSE
    return 0
