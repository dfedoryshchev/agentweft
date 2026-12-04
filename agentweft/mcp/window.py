"""the lead's window: `agentweft chat` starts the operator's own Claude Code
as agentweft's lead, confined to agentweft's tools, in the folder the run
will work in.

the window's model is the lead's voice: it starts a run, waits on it and
cancels it, and holds no other tool (`--tools ""`, only agentweft's server
through `--strict-mcp-config`, the place's own settings left out with
`--setting-sources user`). every gate stays the run's.

the window's files are written under the runs folder, in
`runs/.windows/<id>/`, never in the operator's Claude Code folder: the
settings file the launch line passes (`--settings`), the MCP file, and what
the window's hooks write as it is used. the hooks carry words only, past the
model: what the operator typed, byte for byte (`heard`), and a run's words
from its record (`shown`). a hook never blocks anything; when one does not
run, the window says so and every guarantee still holds.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from agentweft.runner import state

ENV = "AGENTWEFT_WINDOW"
WINDOWS = ".windows"
AGENT = "agentweft:lead"
MODEL = "haiku"
# MCP tasks need 2.1.304, answering a task's dialog later 2.1.324, tasks
# where feature flags are not fetched 2.1.317
FLOOR = (2, 1, 324)
PLUGIN = Path(__file__).resolve().parents[1] / "integrations" / "claude-code"
WINDOW_ID = re.compile(r"w-[0-9]{8}-[0-9]{6}(-[0-9]+)?")
VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def folder(wid):
    return Path(state.RUNS) / WINDOWS / wid


def claude_cmd(environ=None, platform=None, which=shutil.which):
    """-> the Claude Code program to start, as a list. on Windows a `.bat`
    or `.cmd` is refused: cmd.exe parses the arguments again, and an empty
    `--tools ""` or a path with a space would arrive changed."""
    environ = os.environ if environ is None else environ
    platform = platform or sys.platform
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


def floor_refused(version):
    if version is None:
        return ("the installed Claude Code did not say its version"
                " (claude --version); the window needs "
                + ".".join(str(n) for n in FLOOR) + " or later")
    have = tuple(int(n) for n in VERSION.search(version).groups())
    if have < FLOOR:
        return ("Claude Code " + version + " is older than the window needs ("
                + ".".join(str(n) for n in FLOOR) + "): MCP tasks and their"
                " dialogs come later. update Claude Code, or use agentweft"
                " from a terminal")
    return ""


def user_settings(environ=None):
    environ = os.environ if environ is None else environ
    base = environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return Path(base) / "settings.json"


def dialog_hooked(path=None):
    """-> whether an Elicitation hook in the operator's user settings could
    answer a run's dialog with no person: the user source stays on in the
    window, so such a hook would run there. a file that cannot be read, or a
    matcher that is not a pattern, counts as one."""
    path = path or user_settings()
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    groups = ((data.get("hooks") or {}) if isinstance(data, dict) else {}) \
        .get("Elicitation") or []
    for group in groups if isinstance(groups, list) else [groups]:
        matcher = group.get("matcher") if isinstance(group, dict) else None
        if not matcher or matcher == "*":
            return True
        try:
            if re.search(matcher, "agentweft"):
                return True
        except (re.error, TypeError):
            return True
    return False


def python():
    return sys.executable.replace("\\", "/")


def hook(verb, wid, timeout):
    return {"hooks": [{"type": "command", "command": python(),
                       "args": ["-m", "agentweft", "window", verb, "--window",
                                wid], "timeout": timeout}]}


def settings_of(wid):
    py = python()
    status = (('"' + py + '"') if " " in py else py) + \
        " -m agentweft window status --window " + wid
    return {"disableAllHooks": False,
            "hooks": {"SessionStart": [hook("hello", wid, 10)],
                      "UserPromptSubmit": [hook("heard", wid, 10)],
                      "MessageDisplay": [hook("shown", wid, 5)]},
            "statusLine": {"type": "command", "command": status,
                           "refreshInterval": 5}}


def mcp_of(wid):
    return {"mcpServers": {"agentweft": {
        "type": "stdio", "command": python(),
        "args": ["-m", "agentweft", "mcp"], "env": {ENV: wid}}}}


def launch_line(cmd, wid, place, where, model):
    return list(cmd) + [
        "--agent", AGENT, "--plugin-dir", str(PLUGIN),
        "--strict-mcp-config", "--mcp-config", str(Path(where) / "mcp.json"),
        "--tools", "", "--setting-sources", "user",
        "--settings", str(Path(where) / "settings.json"),
        "--model", model, "--effort", "low",
        "-n", "agentweft " + Path(place).name]


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=1, ensure_ascii=False),
                          encoding="utf-8")


def read_json(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def new_window():
    base = "w-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    root = Path(state.RUNS) / WINDOWS
    root.mkdir(parents=True, exist_ok=True)
    wid, n = base, 1
    while True:
        try:
            folder(wid).mkdir()
            return wid
        except FileExistsError:
            n = n + 1
            wid = base + "-" + str(n)


def prepare(place, version, model, hooked=False):
    """-> the id of a new window on `place`, its files written."""
    wid = new_window()
    where = folder(wid)
    write_json(where / "settings.json", settings_of(wid))
    write_json(where / "mcp.json", mcp_of(wid))
    write_json(where / "window.json", {
        "window": wid, "place": str(Path(place).resolve()),
        "version": version, "model": model, "dialog_hooked": bool(hooked),
        "made": datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ")})
    return wid


def value(flag, argv):
    if flag not in argv:
        return None
    i = argv.index(flag)
    return argv[i + 1] if len(argv) > i + 1 else ""


def chat(argv):
    """`agentweft chat [--place <dir>] [--model <id>] [--dry-run]`: open
    the lead's window on the place (this folder by default)."""
    place = Path(value("--place", argv) or os.getcwd()).expanduser()
    if not place.is_dir():
        print("no folder at " + str(place))
        return 1
    place = place.resolve()
    model = value("--model", argv) or MODEL
    try:
        cmd = claude_cmd()
    except ValueError as e:
        print(str(e))
        return 1
    version = version_of(cmd)
    refused = floor_refused(version)
    if refused:
        print(refused)
        return 1
    hooked = dialog_hooked()
    if hooked:
        print("notice: an Elicitation hook in " + str(user_settings())
              + " could answer this window's dialogs with no person; an"
              " answer given through a dialog is recorded as"
              " operator:dialog-hooked")
    wid = prepare(place, version, model, hooked)
    line = launch_line(cmd, wid, place, folder(wid), model)
    write_json(folder(wid) / "launch.json", {"argv": line, "cwd": str(place)})
    print("agentweft window " + wid + " on " + str(place))
    print(subprocess.list2cmdline(line))
    if "--dry-run" in argv:
        return 0
    env = dict(os.environ, **{ENV: wid})
    try:
        return subprocess.call(line, cwd=str(place), env=env)
    except OSError as e:
        print("could not start " + line[0] + ": " + str(e))
        return 1


VERBS = {}


def verb(argv):
    """`agentweft window [<verb> --window <id>]`: a hook's verb, or with
    none the window itself."""
    if argv and argv[0] in VERBS:
        return VERBS[argv[0]](argv[1:])
    if argv and not argv[0].startswith("-"):
        print("usage: agentweft window [--place <dir>] [--model <id>]"
              " [--dry-run]")
        print("       agentweft window <verb> --window <id>   (the window's"
              " hooks: " + ", ".join(sorted(VERBS)) + ")")
        return 1
    return chat(argv)
