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
import contextlib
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
    """-> the window's settings. every hook names this install's
    interpreter, so none needs `agentweft` on the PATH Claude Code hands it
    (a window opened by `python run.py chat` has none)."""
    from agentweft.providers import cli_provider

    py = python()
    status = (('"' + py + '"') if " " in py else py) + \
        " -m agentweft window status --window " + wid
    hooks = {"SessionStart": [hook("hello", wid, 10)],
             "UserPromptSubmit": [hook("heard", wid, 10)],
             "MessageDisplay": [hook("shown", wid, 5)]}
    hooks.update(cli_provider.before_tool("mcp__agentweft__run_start",
                                          hook("starting", wid, 10)))
    return {"disableAllHooks": False, "hooks": hooks,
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


def attach(wid, run, how, utterances=None):
    if run in attached(wid):
        return
    entry = {"run": run, "how": how}
    if utterances:
        entry["utterances"] = list(utterances)
    with open(folder(wid) / "runs.jsonl", "a", encoding="utf-8",
              newline="\n") as f:
        f.write(json.dumps(entry) + "\n")


def taken_ids(wid, run):
    """-> the utterance ids the start of `run` took, [] for a run this
    window found or started from the model's words."""
    for entry in read_jsonl(folder(wid) / "runs.jsonl"):
        if entry.get("run") == run:
            ids = entry.get("utterances")
            return [i for i in ids if isinstance(i, str)] \
                if isinstance(ids, list) else []
    return []


def take(wid, ids, by):
    """spend the utterances `ids`: a line starts one run or answers one
    question, once. raises ValueError, spending none, when one was taken
    already. the exclusive create holds between two starts at once."""
    where = folder(wid) / "taken"
    where.mkdir(exist_ok=True)
    made = []
    for uid in ids:
        try:
            with open(where / uid, "x", encoding="utf-8") as f:
                f.write(str(by))
        except FileExistsError:
            release(wid, made)
            raise ValueError(uid + " was taken already by a start or an"
                             " answer; type the line again to start from"
                             " it; nothing was started")
        made.append(uid)
    return made


def release(wid, ids):
    for uid in ids:
        try:
            (folder(wid) / "taken" / uid).unlink()
        except OSError:
            pass


def is_taken(wid, uid):
    return (folder(wid) / "taken" / uid).is_file()


def lines_of(wid, ids):
    """-> [(id, text or None)] read from the store, for showing."""
    kept = kept_lines(wid)
    return [(i, (kept.get(i) or {}).get("prompt")) for i in ids]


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
    window's model its id, never a changed text. a line in the answer
    grammar while one of this window's runs waits on a question answers it,
    recorded as typed by the operator. it blocks nothing: on any failure
    the prompt goes on with no id, so it can start no run."""
    try:
        wid = window_arg(argv)
        data = hook_input(stdin)
        prompt = data.get("prompt")
        if wid is None or not isinstance(prompt, str):
            return 0
        uid = store(wid, prompt, data.get("session_id"))
        said = ("agentweft recorded this message as utterance " + uid
                + ".")
        got = typed_answer(wid, prompt)
        if got is not None:
            run, option, wrong = got
            if not wrong:
                take(wid, [uid], "answer " + run)
            said = said + (
                (" it answered the open question of run " + run + " ("
                 + option + "), recorded as typed by the operator; the"
                 " run's next leg runs. say that in one line and start"
                 " nothing.") if not wrong else
                (" it reads as an answer to run " + run + "'s question and"
                 " was refused: " + wrong + ". say that in one line."))
        emit(stdout, {"hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit", "additionalContext": said}})
    except Exception:
        return 0
    return 0


def typed(q, line):
    """-> (option, text) when `line` is an answer to `q` in the grammar the
    run reads (`override: ...`, `request: ...`, the you-decide words, `put
    them back`, `answer: ...`, the close option's own words with a why set
    off by punctuation), None when it is not one."""
    from agentweft.runner import question, ruling

    ids = question.ids_of(q)
    said = line.strip()
    if question.CLOSE in ids and said.lower().startswith(ruling.CLOSE):
        rest = said[len(ruling.CLOSE):].strip()
        # as close_pick reads it: "holds nothing" says the opposite
        if not rest or rest[0] in "`'\".,;:-(!":
            return question.CLOSE, rest.lstrip("`'\".,;:-(! ").strip()
        return None
    kind = ruling.kind_of(said)
    if kind is not None:
        return (kind, said.split(":", 1)[1].strip()) if kind in ids else None
    if ruling.handed_back(said):
        if question.YOU_DECIDE not in ids:
            return None
        rest = ruling.HANDS_BACK_WORDS.sub("", said, count=1)
        return question.YOU_DECIDE, rest.lstrip(" :,-").strip()
    if re.match(r"(?i)put them back\W*$", said) and question.PUT_BACK in ids:
        return question.PUT_BACK, ""
    m = re.match(r"(?i)answer\s*:", said)
    if m and question.ANSWER in ids:
        return question.ANSWER, said[m.end():].strip()
    return None


def typed_answer(wid, line):
    """-> (run, option, why refused or "") for a line that answers the open
    question of one of this window's runs, None for a line that is not an
    answer to any."""
    from agentweft.runner import door, taskstate

    for run in reversed(attached(wid)):
        found = door.status(run)
        if found is None or found["status"] != taskstate.INPUT or \
                not found["questions"] or door.pending(run, found["leg"]):
            continue
        q = found["questions"][0]
        got = typed(q, line)
        if got is None:
            return None
        try:
            with flows_of_the_server():
                door.answer(run, got[0], got[1], question_id=q["id"],
                            by="operator:typed", detached=True)
        except ValueError as e:
            return run, got[0], str(e)
        return run, got[0], ""
    return None


@contextlib.contextmanager
def flows_of_the_server():
    """the legs a hook starts read the flows the server's would (the
    operator's `mcp: flows_root:` or the install's), never the `flows/` of
    the hook's own folder, which is the place. raises ValueError for a
    flows root the server would refuse."""
    from agentweft.runner import prompts

    from . import server

    was = prompts.FLOW_ROOT[0]
    if was == "flows":
        server.rooted()
    try:
        yield
    finally:
        prompts.FLOW_ROOT[0] = was


PREFIX = "window: "
MARKER = re.compile(r"^\s*`*\[\[aw ([A-Za-z0-9._-]+) (\d+)\]\]`*\s*$")


def said_of(run, seq):
    """-> the words event `seq` of `run` stands for, read from the run's
    record; None when the run has no such event."""
    from agentweft.runner import door, events

    hit = [e for e in door.of_events(run) if e.get("seq") == seq]
    if not hit:
        return None
    e, lines = hit[0], []
    data = e.get("data") or {}
    if e.get("type") == events.QUESTION_ASKED:
        q = data.get("question") or {}
        lines.append(str(q.get("from")) + " asks, at " + str(q.get("step"))
                     + " (run " + run + "):")
        lines.append(q.get("text") or "")
        for c in q.get("cites") or []:
            lines.append("  " + (("%s:%s \"%s\"" % (c["file"], c["line"],
                                                    c["quote"]))
                                 if "file" in c else c.get("text", "")))
        lines.append("answers: " + ", ".join(
            o["id"] + " (" + o["label"] + ")" for o in q.get("options") or [])
            + ". pick one in the dialog, or type it here as the option's"
            " word and a colon, then your words")
    elif e.get("type") == events.RUN_ENDED:
        found = door.status(run) or {}
        lines.append("run " + run + " " + str(data.get("state"))
                     + (" (" + str(data.get("reason")) + ")"
                        if data.get("reason") else "") + ": "
                     + str(data.get("outcome") or ""))
        lines.append(found.get("head") or "")
        if (found.get("handoff") or {}).get("md"):
            lines.append("handoff: " + found["handoff"]["md"])
        if task_by(run) == "window-model":
            lines.append("the task text was written by the window's model,"
                         " not typed by the operator")
    else:
        lines.append("run " + run + ": " + str(e.get("type")) + " at "
                     + str(e.get("step")))
    return "\n".join(l for l in lines if l)


def task_by(run):
    from agentweft.runner import door, events

    for e in door.of_events(run):
        if e.get("type") == events.RUN_STARTED:
            return (e.get("data") or {}).get("task_by")
    return None


def shown(argv, stdin=None, stdout=None):
    """MessageDisplay: a line that is only a marker of one of this window's
    runs shows the record's words in its place; every other line the
    window's model wrote shows with a `window:` prefix. display only: the
    transcript and the model keep the original. on any failure Claude Code
    shows the original, so a marker stays a pointer, never a paraphrase."""
    try:
        wid = window_arg(argv)
        data = hook_input(stdin)
        delta = data.get("delta")
        if wid is None or not isinstance(delta, str) or not delta:
            return 0
        mine = attached(wid)
        out = []
        for line in delta.splitlines(True):
            body = line.rstrip("\r\n")
            end = line[len(body):]
            m = MARKER.match(body)
            if m:
                text = said_of(m.group(1), int(m.group(2))) \
                    if m.group(1) in mine else None
                out.append(line if text is None else text + end)
            elif body.strip():
                out.append(PREFIX + line)
            else:
                out.append(line)
        emit(stdout, {"hookSpecificOutput": {
            "hookEventName": "MessageDisplay", "displayContent": "".join(out)}})
    except Exception:
        return 0
    return 0


def reattach(wid, place):
    """-> [(run, state)] for every run working or waiting on a question in
    `place`, each attached to this window: a window opened again in a
    folder carries on with the runs left there."""
    from agentweft.runner import door, manifest, taskstate

    root = Path(state.RUNS)
    seen, out = set(), []
    if not place or not root.is_dir():
        return out
    try:
        here = Path(place).resolve()
    except OSError:
        return out
    for leg in sorted(root.iterdir()):
        if leg.name.startswith(".") or not leg.is_dir():
            continue
        record = manifest.load(leg)
        if record is None or record.origin in seen:
            continue
        workdir = record.data.get("workdir")
        if not isinstance(workdir, str) or not workdir.strip():
            continue
        try:
            there = Path(workdir).resolve()
        except OSError:
            continue
        if there != here:
            continue
        seen.add(record.origin)
        found = door.status(record.origin)
        if found and found["status"] in (taskstate.WORKING, taskstate.INPUT):
            attach(wid, record.origin, "found")
            out.append((record.origin, found["status"]))
    return out


def hello(argv, stdin=None, stdout=None):
    """SessionStart: write the handshake that tells the server this
    window's hooks run, then name the place, the flows allowed and the runs
    left in progress there, which the window takes up again."""
    try:
        wid = window_arg(argv)
        data = hook_input(stdin)
        if wid is None:
            return 0
        w = read_json(folder(wid) / "window.json") or {}
        write_json(folder(wid) / "handshake.json", {
            "window": wid, "session": data.get("session_id"),
            "source": data.get("source"), "agent": data.get("agent_type"),
            "model": data.get("model"), "cwd": data.get("cwd"),
            "t": datetime.datetime.now(datetime.timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ")})
        from . import server

        try:
            flows = ", ".join(server.allowed())
        except ValueError as e:
            flows = "none (" + str(e) + ")"
        lines = ["agentweft window " + wid + " on " + str(w.get("place"))
                 + "; flows allowed: " + flows]
        found = reattach(wid, w.get("place"))
        for run, now in found:
            lines.append("run " + run + " is " + now.replace("_", " ")
                         + " here; this window carries it on")
        if not found:
            lines.append("no run in progress in this folder")
        emit(stdout, {"systemMessage": "agentweft: " + " | ".join(lines),
                      "hookSpecificOutput": {
                          "hookEventName": "SessionStart",
                          "additionalContext": "\n".join(lines)}})
    except Exception:
        return 0
    return 0


SHOWN_MOST = 4000
SAID = {"\r": "\\r", "\t": "\\t"}


def plain(text):
    """-> `text` with every control character written out (`\\x1b`), so a
    line cannot move the cursor or wipe what the notice shows."""
    return "".join(
        c if 32 <= ord(c) < 127 or ord(c) >= 160
        else SAID.get(c, "\\x%02x" % ord(c)) for c in text)


def starting(argv, stdin=None, stdout=None):
    """the window's hook before a run_start call: show the operator, before
    the start runs, the lines the window's model named as the task, read
    from the store, control characters written out. display only: it never
    decides on the call, and on any failure or outside a window it shows
    nothing and the start goes on as it would."""
    try:
        wid = window_arg(argv)
        data = hook_input(stdin)
        ids = (data.get("tool_input") or {}).get("utterances")
        if wid is None or not isinstance(ids, list) or not ids or \
                not all(isinstance(i, str) for i in ids):
            return 0
        lines = ["agentweft: this start takes as its task what you typed as "
                 + ", ".join(ids) + ":"]
        for uid, text in lines_of(wid, ids):
            if text is None:
                lines.append("  " + uid + ": not a line of this window (the"
                             " start will be refused)")
                continue
            lines.append("  " + uid + (" (taken already: the start will be"
                                       " refused)" if is_taken(wid, uid)
                                       else "") + ":")
            lines.extend("    " + plain(l) for l in text.split("\n"))
        lines.append("if that is not the task, cancel the run (say so) and"
                     " type it again")
        said = "\n".join(lines)
        if len(said) > SHOWN_MOST:
            said = said[:SHOWN_MOST] + "\n[cut: the whole task is in the" \
                " run's task file]"
        emit(stdout, {"systemMessage": said})
    except Exception:
        return 0
    return 0


def status(argv, stdin=None, stdout=None):
    """the status line: this window's newest run, read from its folder,
    with the utterances its start took."""
    from agentweft.runner import door

    line = "agentweft | no run"
    try:
        wid = window_arg(argv)
        runs = attached(wid) if wid else []
        found = door.status(runs[-1]) if runs else None
        if found is not None:
            line = "agentweft | " + found["run"] + " " + found["status"] \
                + (" " + found["reason"] if found.get("reason") else "")
            if found.get("outcome"):
                line = line + " | " + found["outcome"].split("\n")[0][:80]
            usd = (found.get("cost") or {}).get("usd")
            if usd is not None:
                line = line + " | $" + ("%.2f" % usd)
            took = lines_of(wid, taken_ids(wid, runs[-1]))
            if took:
                first = (took[0][1] or "").strip().split("\n")[0]
                line = line + " | task " + ",".join(i for i, _ in took) \
                    + ": " + first[:60]
    except Exception:
        line = "agentweft | status unreadable"
    stream = stdout or sys.stdout.buffer
    stream.write(line.encode("ascii", "replace"))
    stream.flush()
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


VERBS = {"hello": hello, "heard": heard, "starting": starting,
         "shown": shown, "status": status}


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
