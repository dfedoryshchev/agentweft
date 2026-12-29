"""doctor's lines for Claude Code: the program a session drives runs from
(its version against what MCP tasks and their dialogs need), and whether an
Elicitation hook could answer a run's dialog with no person. each line is
(level, what, detail)."""
import os
import re
import sys
from pathlib import Path

from . import unattended

OK, WARN = "ok", "warn"
# MCP tasks need 2.1.304, answering a task's dialog later 2.1.324, tasks
# where feature flags are not fetched 2.1.317
FLOOR = (2, 1, 324)
VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def claude_cmd(environ=None, platform=None, which=None):
    """-> the Claude Code program to start, as a list: the one
    AGENTWEFT_CLAUDE names, else the first in PATH's full folders
    (`launcher.on_path`), never one a relative entry finds in the folder
    this is started in. on Windows a `.bat` or `.cmd` is refused: cmd.exe
    parses the arguments again, and an empty `--tools ""` or a path with a
    space would arrive changed."""
    from agentweft.providers.launcher import on_path

    environ = os.environ if environ is None else environ
    platform = platform or sys.platform
    which = which or (lambda name: on_path(name, environ.get("PATH", "")))
    named = (environ.get("AGENTWEFT_CLAUDE") or "").strip()
    if platform == "win32":
        found = named or which("claude.exe")
        if not found:
            home = environ.get("USERPROFILE") or ""
            local = Path(home) / ".local" / "bin" / "claude.exe"
            found = str(local) if home and local.is_file() else None
        if not found:
            raise ValueError("claude.exe was not found on PATH; set"
                             " AGENTWEFT_CLAUDE to its full path")
        if Path(found).suffix.lower() in (".bat", ".cmd"):
            raise ValueError(found + " is a .bat or .cmd wrapper, which"
                             " parses the arguments again; set"
                             " AGENTWEFT_CLAUDE to claude.exe itself")
        return [found]
    found = named or which("claude")
    if not found:
        raise ValueError("claude was not found on PATH; set AGENTWEFT_CLAUDE"
                         " to its full path")
    return [found]


def version_of(cmd):
    """-> the version Claude Code reports, as text, None when it cannot be
    read."""
    from agentweft.runner import tree

    try:
        r = tree.run(list(cmd) + ["--version"], timeout=60)
    except OSError:
        return None
    m = VERSION.search(r.stdout or "")
    return m.group(0) if m and r.returncode == 0 and not r.timed_out \
        else None


def front_door():
    """-> the line for the Claude Code a session drives runs from."""
    floor = ".".join(str(n) for n in FLOOR)
    try:
        cmd = claude_cmd()
    except ValueError as e:
        return (WARN, "claude code", str(e) + "; a session drives runs"
                " over MCP from Claude Code " + floor + " or later")
    version = version_of(cmd)
    if version is None:
        return (WARN, "claude code", cmd[0] + " did not say its version;"
                " MCP tasks and their dialogs need " + floor
                + " or later")
    have = tuple(int(n) for n in VERSION.search(version).groups())
    if have < FLOOR:
        return (WARN, "claude code", version + " is older than " + floor
                + ", which MCP tasks and their dialogs need: update it,"
                " or drive runs from a terminal")
    return (OK, "claude code", version + " (MCP tasks need " + floor
            + ")")


def dialogs():
    """-> the line for whether a hook could answer a run's dialog."""
    held = unattended.in_folder(".")
    if held:
        return (WARN, "dialogs", ", ".join(held) + ": "
                + unattended.refused())
    if unattended.dialog_hooked():
        return (WARN, "dialogs", "an Elicitation hook in Claude Code's"
                " user settings, or in an installed plugin they enable,"
                " could answer a run's dialog with no person; such an"
                " answer is recorded"
                " as operator:dialog-hooked. managed settings are not"
                " read")
    return (OK, "dialogs", "no Elicitation hook in Claude Code's user"
            " settings could answer a run's dialog (managed settings are"
            " not read)")


def lines():
    return [front_door(), dialogs()]
