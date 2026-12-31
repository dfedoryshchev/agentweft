"""doctor's lines for Claude Code: the program a session drives runs from
(its version against what MCP tasks and their dialogs need), whether an
Elicitation hook could answer a run's dialog with no person, and the MCP
servers it remembers as older ones. each line is (level, what, detail)."""
import json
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


VERDICTS = ("state", "mcp-discover-verdicts.json")


def config_home():
    from agentweft.providers import cli_provider

    return cli_provider.config_home()


def older_file():
    """-> the file Claude Code keeps which MCP servers speak the newer
    protocol in, quoted to be typed. agentweft reads it and never writes
    it."""
    from agentweft.runner.typed import quoted

    file = config_home().joinpath(*VERDICTS)
    return file, quoted(str(file))


def older(version):
    """-> what the operator is told when Claude Code `version` opened
    agentweft's server with the older handshake, "" for one too old for the
    newer (`front_door` says to update it)."""
    m = VERSION.search(version or "")
    if m and tuple(int(n) for n in m.groups()) < FLOOR:
        return ""
    file, typed = older_file()
    return ("Claude Code opened agentweft's server the older way, as it goes"
            " on doing once a start of the server failed or was slow. runs"
            " and their questions work, but this session waits while a run"
            " works. to end that, close the session"
            + (", delete " + typed if file.is_file() else "")
            + " and open it again")


def remembered():
    """-> the line for the MCP servers Claude Code remembers as older ones,
    none when it remembers none: an entry that names no newer protocol. an
    entry's key is a hash, so whose it is cannot be read."""
    file, typed = older_file()
    try:
        held = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return []
    many = sum(1 for v in held.values() if isinstance(v, dict)
               and not v.get("modernProtocolVersion")) \
        if isinstance(held, dict) else 0
    if not many:
        return []
    return [(WARN, "older servers", str(many) + " MCP server"
             + ("" if many == 1 else "s") + " remembered by Claude Code as"
             " speaking the older protocol, as it does after one start that"
             " failed; which is not said there. if a session says it opened"
             " agentweft's server the older way, close it, delete " + typed
             + " and open it again")]


def lines():
    return [front_door(), dialogs()] + remembered()
