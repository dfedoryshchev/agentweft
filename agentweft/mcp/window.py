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


def dialog_hooked(data=None):
    """-> whether an Elicitation hook could answer a run's dialog with no
    person: one in the operator's user settings (the user source stays on
    in the window, so it would run there), or any plugin those settings
    enable, whose hooks the window does not read, so each counts as one
    (agentweft's own plugin excepted: it has none). a matcher that is not a
    pattern counts as one. a file that cannot be read holds no hook Claude
    Code would run either. hooks of managed settings are not seen."""
    if data is None:
        from agentweft.providers import cli_provider

        data = cli_provider.user_settings()
    plugins = data.get("enabledPlugins") if isinstance(data, dict) else None
    for name, on in (plugins.items() if isinstance(plugins, dict) else ()):
        if on is not False and not str(name).startswith("agentweft@"):
            return True
    hooks = data.get("hooks") if isinstance(data, dict) else None
    groups = (hooks if isinstance(hooks, dict) else {}).get(
        "Elicitation") or []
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
        print("notice: an Elicitation hook in the user settings of Claude"
              " Code, or a plugin they enable, could answer this window's"
              " dialogs with no person; an answer given through a dialog is"
              " recorded as operator:dialog-hooked")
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


def current(environ=None):
    """-> the window this process belongs to (`window.json` plus `held`,
    whether its SessionStart hook wrote the handshake), None outside one.
    an id with no window behind it comes back `broken`: a server in it
    starts nothing, and never falls back to a face with more tools."""
    environ = os.environ if environ is None else environ
    wid = (environ.get(ENV) or "").strip()
    if not wid:
        return None
    data = read_json(folder(wid) / "window.json") \
        if WINDOW_ID.fullmatch(wid) else None
    if data is None:
        return {"window": wid, "held": False, "broken": (
            "no window " + wid + " under " + str(Path(state.RUNS) / WINDOWS)
            + ": open the window with agentweft chat")}
    data["held"] = (folder(wid) / "handshake.json").is_file()
    return data


def attach(wid, run, how):
    if run in attached(wid):
        return
    with open(folder(wid) / "runs.jsonl", "a", encoding="utf-8",
              newline="\n") as f:
        f.write(json.dumps({"run": run, "how": how}) + "\n")


def attached(wid):
    """-> the runs this window started or found in progress in its place,
    oldest first."""
    out = []
    for entry in read_jsonl(folder(wid) / "runs.jsonl"):
        if isinstance(entry.get("run"), str) and entry["run"] not in out:
            out.append(entry["run"])
    return out


def read_jsonl(path):
    try:
        raw = Path(path).read_bytes().decode("utf-8", "replace")
    except OSError:
        return []
    out = []
    for line in raw.split("\n"):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            out.append(entry)
    return out


def digest(text):
    import hashlib

    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def store_lines(path):
    """-> every non-blank line of the store as written, a torn or broken
    one included: a line's place in the file is its id's number."""
    try:
        raw = Path(path).read_bytes().decode("utf-8", "replace")
    except OSError:
        return []
    return [line for line in raw.split("\n") if line.strip()]


def store(wid, prompt, session=None):
    """record one line the operator typed, as Claude Code handed it to the
    hook, with its sha256; -> its id, which is the line's number in the
    store."""
    path = folder(wid) / "utterances.jsonl"
    uid = "u-%04d" % (len(store_lines(path)) + 1)
    try:
        ends = Path(path).read_bytes()[-1:]
    except OSError:
        ends = b""
    entry = {"id": uid, "t": datetime.datetime.now(
        datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "session": session, "prompt": prompt,
        "bytes": len(prompt.encode("utf-8", "surrogatepass")),
        "sha256": digest(prompt)}
    # ensure_ascii: every character, a lone surrogate included, comes back
    # as the same string. a torn last line with no line end would swallow
    # this one, and the next line would be minted this id again
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(("\n" if ends not in (b"", b"\n") else "")
                + json.dumps(entry, ensure_ascii=True) + "\n")
    return uid


def kept_lines(wid):
    """-> {id: entry} of the store, each id read only from the line in its
    own place (u-0003 is the third line). a line whose id is not its place,
    or an id written on more than one line, is something other than the
    hook writing: those ids map to None and start nothing."""
    out = {}
    for n, line in enumerate(store_lines(folder(wid) / "utterances.jsonl"),
                             1):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        uid = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(uid, str):
            continue
        if uid in out or uid != "u-%04d" % n:
            out[uid] = None
        else:
            out[uid] = entry
    return out


def task_of(wid, ids):
    """-> the task the operator typed as the messages `ids` of this window,
    in that order, a blank line between two. raises ValueError for an id
    this window's store does not hold, one written twice or out of its
    place, or a line whose text no longer matches the sha256 the hook
    stored: such a start is refused and nothing runs. the sha256 is
    computed here, on read; it catches a line changed or torn, and proves
    nothing against a writer that rewrites both."""
    if not isinstance(ids, list) or not ids or not all(
            isinstance(i, str) for i in ids):
        raise ValueError("utterances is a list of message ids, such as"
                         " u-0001")
    if len(set(ids)) != len(ids):
        raise ValueError("an utterance is named twice: " + ", ".join(ids))
    kept = kept_lines(wid)
    missing = [i for i in ids if i not in kept]
    if missing:
        raise ValueError(", ".join(missing) + (" is" if len(missing) == 1
                                               else " are")
                         + " not a message typed in this window; nothing"
                         " was started")
    parts = []
    for i in ids:
        if kept[i] is None:
            raise ValueError(i + " is written more than once or out of its"
                             " place in this window's store, which only"
                             " its hook writes; nothing was started")
        said = kept[i].get("prompt")
        if not isinstance(said, str) or digest(said) != kept[i].get(
                "sha256"):
            raise ValueError(i + " no longer matches the digest recorded"
                             " when it was typed; nothing was started")
        parts.append(said)
    return "\n\n".join(parts)


def window_arg(argv):
    wid = value("--window", argv) or os.environ.get(ENV) or ""
    if not WINDOW_ID.fullmatch(wid) or not folder(wid).is_dir():
        return None
    return wid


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


def heard(argv, stdin=None, stdout=None):
    """UserPromptSubmit: record what the operator typed and hand the
    window's model its id, never a changed text. it blocks nothing: on any
    failure the prompt goes on with no id, so it can start no run."""
    try:
        wid = window_arg(argv)
        data = hook_input(stdin)
        prompt = data.get("prompt")
        if wid is None or not isinstance(prompt, str):
            return 0
        uid = store(wid, prompt, data.get("session_id"))
        said = ("agentweft recorded this message as utterance " + uid
                + ".")
        emit(stdout, {"hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit", "additionalContext": said}})
    except Exception:
        return 0
    return 0


def marker(run):
    """-> the marker line the window's model prints for the run's newest
    question or its end, None when there is neither."""
    from agentweft.runner import door, events

    seq = None
    for e in door.of_events(run):
        if e.get("type") in (events.QUESTION_ASKED, events.RUN_ENDED):
            seq = e.get("seq")
    return None if seq is None else "[[aw " + run + " " + str(seq) + "]]"


VERBS = {"heard": heard}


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
