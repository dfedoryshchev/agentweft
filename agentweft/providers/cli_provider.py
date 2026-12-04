import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from .base import (CUT, TERSE_SHARE, Provider, Reply, Usage, again, cap_for,
                   effort_said, less, model_for, model_said, no_work, number,
                   register, unsent)

PIPE = subprocess.PIPE
NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

# a cli that has answered may still be writing its session down, and the
# transcript is read back after the step, so it gets this long to exit itself.
GRACE = 5

# in print mode the cli waits after the model's last turn for background
# work and wakes the session with its result, so a still transcript ending on
# a final message is not over; this tells it to end that work itself, before
# the step's timeout (`bg_wait`)
BG_WAIT_VAR = "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"

# a grant word, as the built-in tools claude calls it by. the keys are
# `spec.GRANTS` in its order, which a test holds them to.
TOOLS = {"read": ("Read", "Glob"),
         "grep": ("Grep",),
         "write": ("Write",),
         "edit": ("Edit", "NotebookEdit"),
         "shell": ("Bash", "PowerShell"),
         "browser": ("WebFetch", "WebSearch")}

# a grant with none of these only looks, and runs `--restricted`.
ACTS = ("write", "edit", "shell")

# below 2.1.295 `--tools` and `--restricted` miss the built-in tools that
# register after launch, so the fence fails open.
FLOOR = (2, 1, 295)

NO_TRAILER = {"attribution": {"commit": "", "pr": "", "sessionUrl": False}}

# the cli's default answers a message its safeguards flag with another model
# in the same call, and nothing fails; off, the call ends on the refusal
NO_SWITCH = {"switchModelsOnFlag": False}


def setting(key, flow=None):
    from agentweft.runner import settings

    return settings.get(key, flow=flow)

# what a process needs to start, find its home folder and reach the network
# through the machine's proxy. names are held upper case: Windows has no other.
BASE = ("PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC",
        "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH",
        "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES",
        "PROGRAMFILES(X86)", "USER", "USERNAME", "LOGNAME", "SHELL", "LANG",
        "LC_ALL", "LC_CTYPE", "TERM", "TZ", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
        "XDG_CACHE_HOME", "XDG_RUNTIME_DIR", "HTTP_PROXY", "HTTPS_PROXY",
        "NO_PROXY", "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE")

# `claude` reads its login, config folder, endpoint and provider switch from
# names under these.
OWN = ("ANTHROPIC_", "CLAUDE_")

# the cli ranks this beside `--effort` without saying which wins, so a call
# that names a level does not take it along
EFFORT_VAR = "CLAUDE_CODE_EFFORT_LEVEL"
# the cli has no flag for its answer's token cap, only this
CAP_VAR = "CLAUDE_CODE_MAX_OUTPUT_TOKENS"

KEY_VAR = "ANTHROPIC_API_KEY"
# a cloud route the cli is switched to finds its login and region by names
# outside its own prefixes, as the cli's reference page for that route names
# them. they are handed only while the route's switch is on. none of them
# holds a secret: a key or token reaches a step only when the operator lists
# it in OPERATOR_ENV
AWS_WHERE = ("AWS_PROFILE", "AWS_REGION", "AWS_DEFAULT_REGION",
             "AWS_CONFIG_FILE", "AWS_SHARED_CREDENTIALS_FILE", "AWS_CA_BUNDLE")
GOOGLE_WHERE = ("GOOGLE_APPLICATION_CREDENTIALS", "CLOUDSDK_CONFIG")
# the cli adds a region name per model as models ship, and a region is no
# secret, so these go by their prefix
VERTEX_REGION = "VERTEX_REGION_CLAUDE_"
AZURE_WHERE = ("AZURE_TENANT_ID", "AZURE_CLIENT_ID", "AZURE_AUTHORITY_HOST",
               "AZURE_FEDERATED_TOKEN_FILE", "AZURE_CLIENT_CERTIFICATE_PATH",
               "AZURE_CONFIG_DIR")
ROUTES = {"CLAUDE_CODE_USE_BEDROCK": AWS_WHERE,
          "CLAUDE_CODE_USE_MANTLE": AWS_WHERE,
          "CLAUDE_CODE_USE_ANTHROPIC_AWS": AWS_WHERE,
          "CLAUDE_CODE_USE_VERTEX": GOOGLE_WHERE + ("CLOUD_ML_REGION",),
          "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD": GOOGLE_WHERE,
          "CLAUDE_CODE_USE_FOUNDRY": AZURE_WHERE}
ROUTE_PREFIXES = {"CLAUDE_CODE_USE_VERTEX": (VERTEX_REGION,)}
ROUTE_NAMES = tuple(sorted({n for names in ROUTES.values() for n in names}))
# what those routes log in with, never handed by a route: only a name the
# operator lists, and a connector takes them out with the route
ROUTE_SECRETS = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY",
                 "AWS_SESSION_TOKEN", "AWS_BEARER_TOKEN_BEDROCK",
                 "AZURE_CLIENT_SECRET", "AZURE_CLIENT_CERTIFICATE_PASSWORD")
# the values the cli reads a route switch as on by, trimmed and lower case
ON = ("1", "true", "yes", "on")
# names the operator lists for every step of every flow, comma separated
OPERATOR_ENV = "AGENTWEFT_PROVIDER_ENV"
# the switch of the cli's gateway mode, which logs in with a gateway token
GATEWAY = "CLAUDE_CODE_USE_GATEWAY"
SWITCHES = tuple(ROUTES) + (GATEWAY,)
# what the cli would log in with ahead of a subscription login: a key or a
# bearer token, a cloud provider or gateway switch and the gateway's token, a
# named profile or federation
KEYS = (KEY_VAR, "ANTHROPIC_AUTH_TOKEN")
AHEAD = SWITCHES + ("CLAUDE_CODE_GATEWAY_TOKEN",
                    "CLAUDE_CODE_GATEWAY_TOKEN_FILE_DESCRIPTOR",
                    "ANTHROPIC_PROFILE", "ANTHROPIC_FEDERATION_RULE_ID",
                    "ANTHROPIC_ORGANIZATION_ID")
LOGINS = ("CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_OAUTH_REFRESH_TOKEN")
SCRUB_VAR = "CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"
# an api key's cache lives 5 minutes unless asked for the hour, and a step
# waiting on a gate or a sibling is often longer than that
ON_KEY = {"CLAUDE_CODE_PROMPT_CACHE_TTL": "1h", SCRUB_VAR: "1"}
# every step loads only the person's settings, but a settings `env` block the
# cli did load would be applied over the process environment, so a credential
# a step is handed is also pinned to where the person sends it
BASE_URL_VAR = "ANTHROPIC_BASE_URL"
DEFAULT_BASE_URL = "https://api.anthropic.com"
TOKEN_KEY_VAR = "ANTHROPIC_AUTH_TOKEN"
BEDROCK = "CLAUDE_CODE_USE_BEDROCK"
# the cli keeps its sessions and its stored login under this folder
CONFIG_VAR = "CLAUDE_CONFIG_DIR"
STORED_LOGIN = ".credentials.json"


def based(name):
    """whether `name` is one of the cli's base urls (`ANTHROPIC_BASE_URL`,
    `ANTHROPIC_BEDROCK_BASE_URL` and the like), which a connector's route
    replaces whole."""
    upper = name.upper()
    return upper.startswith("ANTHROPIC_") and upper.endswith("BASE_URL")


def hook_args(denials, kept=(), places=(), whole=(), retro=False,
              journal=None):
    """-> the shell-write check's arguments after its own path. each of
    `kept` is a file no tool may write, or a folder, written ending in `/`,
    no tool may write inside. `places` are the spellings of the place an
    edit tool may not write outside of. each of `whole` is a path no tool
    may write, nor anything under it. `retro` holds the edit tools to what
    the retro's fence can put back, and `journal` is the folder the check
    keeps each file's bytes in before such a call writes it."""
    from agentweft.guardrails import shellwrite

    args = []
    if denials is not None:
        args.append(Path(denials).as_posix())
    for path in kept:
        folder = str(path).endswith(("/", "\\"))
        args = args + [shellwrite.KEEP, Path(path).as_posix()
                       + ("/" if folder else "")]
    for place in places:
        args = args + [shellwrite.PLACE, Path(place).as_posix()]
    for path in whole:
        args = args + [shellwrite.KEEP_ALL, Path(path).as_posix()]
    if journal is not None:
        args = args + [shellwrite.JOURNAL, Path(journal).as_posix()]
    return args + ([shellwrite.RETRO] if retro else [])


def kept_in(where):
    """-> the files no tool may write in a place: decisions.md and everything
    under its facts/; none with no place."""
    from agentweft.orchestrate import decisions, facts

    if where is None:
        return []
    place = Path(where).resolve()
    return [place / decisions.FILE, (place / facts.FOLDER).as_posix() + "/"]


def whole_in(where):
    """-> the paths no tool may write in a place, nor anything under them:
    its `.git`, folder or file; none with no place."""
    if where is None:
        return []
    return [Path(where).resolve() / ".git"]


def places_in(where):
    """-> the place as it was handed and as it resolves, each once."""
    if where is None:
        return []
    return list(dict.fromkeys([Path(where).absolute(),
                               Path(where).resolve()]))


def retro_hook(where, denials, keep=(), whole=(), journal=None):
    """-> the shell-write check's arguments for the retro's call in `where`:
    a step's own, with `keep` (the paths the retro's fence could not hold)
    and `whole` (the repos of their own inside the place) added, the
    retro's checks on, and `journal`, when given, the folder each file's
    bytes are kept in before the call writes it."""
    return hook_args(denials, kept_in(where) + list(keep), places_in(where),
                     whole_in(where) + list(whole), retro=True,
                     journal=journal)


def shell_hook(denials, kept=(), tools=None, places=(), whole=(), args=None):
    """-> the `hooks` setting that hands every call to `tools` (Bash and
    PowerShell when not given) to the shell-write check before it runs
    (`guardrails/shellwrite.py`), with `hook_args` of the rest, or `args`
    when given.

    the exec form, `args`, spawns python with no shell between, so no quoting
    differs by platform. `-I` keeps the script's own folder off the import
    path. the denials file is an argument, never the environment."""
    from agentweft.guardrails import shellwrite

    if args is None:
        args = hook_args(denials, kept, places, whole)
    args = ["-I", Path(shellwrite.__file__).as_posix()] + list(args)
    return {"PreToolUse": [{"matcher": "|".join(tools or shellwrite.TOOLS),
                            "hooks": [{"type": "command",
                                       "command": Path(sys.executable)
                                       .as_posix(),
                                       "args": args}]}]}


def facts_hook(read, handed):
    """-> the `hooks` setting that hands the step a file's facts the first
    time a Read, Edit or Grep call opens it (`guardrails/factsread.py`):
    `read` is where the run's facts index and its log are, `handed` the ids
    the step's brief handed already."""
    from agentweft.guardrails import factsread

    args = ["-I", Path(factsread.__file__).as_posix(), str(read["place"]),
            str(read["index"]), str(read["log"])]
    if handed:
        args = args + [factsread.HANDED, ",".join(handed)]
    return {"PostToolUse": [{"matcher": "|".join(factsread.TOOLS),
                             "hooks": [{"type": "command",
                                        "command": Path(sys.executable)
                                        .as_posix(),
                                        "args": args}]}]}


def version_of(text):
    """-> (major, minor, patch) from what `claude --version` prints, or None."""
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(int(n) for n in m.groups()) if m else None


def dotted(version):
    return ".".join(str(n) for n in version)


def fence(grant):
    """-> the flags that hold a `claude` step to its grant.

    `--tools` is the fence: a tool it does not name is not there. under
    `dontAsk` anything that would prompt is denied, so the granted tools are
    also pre-approved with `--allowedTools`, which on its own fences nothing.
    `--tools` does not reach MCP tools, so those are denied by name. only the
    user's own settings load, which keeps the place's `.claude/` hooks, `env`
    and key helper out without switching off hooks the run passes in itself.
    """
    tools = [t for word, names in TOOLS.items() if word in grant
             for t in names]
    out = ["--tools", ",".join(tools)]
    if tools:
        out = out + ["--allowedTools", ",".join(tools)]
    out = out + ["--permission-mode", setting("permission_mode"),
                 "--strict-mcp-config",
                 "--disallowedTools", "mcp__*", "--disable-slash-commands"]
    if any(word in grant for word in ACTS):
        return out + ["--setting-sources", "user"]
    # restricted already loads no user, project or local settings file
    return out + ["--restricted"]


def looks_only(grant):
    """whether a step's grant runs it `--restricted` (see `fence`)."""
    return grant is not None and not any(word in grant for word in ACTS)


# the person's own settings file, the one `--setting-sources user` loads; None
# is the cli's own place for it
USER_SETTINGS = None


def user_model():
    """-> the model the person's own settings file names, "" for none.

    every other step runs on it, and a `--restricted` call reads no settings
    file, so a step that only looks would run on the cli's default model
    unsaid. a model in the environment wins over the file in the cli too, so
    there is nothing to pass then."""
    if os.environ.get("ANTHROPIC_MODEL"):
        return ""
    model = user_settings().get("model")
    return model.strip() if isinstance(model, str) else ""


def user_settings():
    """-> the person's own settings file, {} when it cannot be read."""
    path = USER_SETTINGS
    if path is None:
        home = os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home()
                                                          / ".claude")
        path = Path(home) / "settings.json"
    try:
        said = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return said if isinstance(said, dict) else {}


def switched_on(value):
    return isinstance(value, str) and value.strip().lower() in ON


def routes(environ):
    """-> {name: value}: the switch of every cloud route and, for each one
    switched on, the names that say where its login and region live
    (ROUTES, and every name under the route's ROUTE_PREFIXES), each from the
    person's own settings file's `env` block first, then `environ`: the cli
    writes that block over the shell's values. a step that only looks runs
    --restricted and reads no settings file, so this is how it gets the route
    a step that acts gets from the file. nothing else of the block is read."""
    block = user_settings().get("env")
    block = block if isinstance(block, dict) else {}

    def said(name):
        value = block.get(name)
        return value if isinstance(value, str) else environ.get(name)

    out = {}
    for switch, names in ROUTES.items():
        on = said(switch)
        if on is None:
            continue
        out[switch] = on
        if switched_on(on):
            prefixes = ROUTE_PREFIXES.get(switch, ())
            under = tuple(n for n in list(block) + list(environ)
                          if prefixes and n.upper().startswith(prefixes))
            out.update((name, said(name)) for name in names + under
                       if said(name) is not None)
    return out


def operator_listed():
    """-> the names OPERATOR_ENV lists, upper case."""
    said = os.environ.get(OPERATOR_ENV) or ""
    return {n.strip().upper() for n in said.split(",") if n.strip()}


def no_model_ran(data):
    """whether a `claude -p` result says the model never ran: it printed a
    turn count of 0 and counted no output token. a cli that prints no
    `num_turns`, or prints it as anything but a number, is not read as 0."""
    turns = data.get("num_turns")
    if not isinstance(turns, int) or isinstance(turns, bool) or turns != 0:
        return False
    usage = data.get("usage")
    return not (usage.get("output_tokens") if isinstance(usage, dict)
                else None)


def is_claude(command):
    """`claude`, `claude.cmd`, `/usr/bin/claude`: the one command whose flags
    and output this knows."""
    stem = os.path.splitext(os.path.basename(command.replace("\\", "/")))[0]
    return stem.lower() == "claude"


def answered(stdout):
    """-> the result object a `--output-format json` call prints, or None."""
    try:
        data = json.loads(stdout)
    except ValueError:
        return None
    if isinstance(data, dict) and ("result" in data or "is_error" in data):
        return data
    return None


PER_MODEL = (("input_tokens", "inputTokens"), ("output_tokens", "outputTokens"),
             ("cache_read_input_tokens", "cacheReadInputTokens"),
             ("cache_creation_input_tokens", "cacheCreationInputTokens"))


def per_model(models, usage):
    """-> {model: Usage} when more than one model answered, else None.

    `modelUsage` has no cache lifetime per model, so one is given only when
    the whole answer wrote to one lifetime; otherwise a model's cache writes
    stay unsplit and are not priced.
    """
    if not isinstance(models, dict) or len(models) < 2:
        return None
    usage = usage if isinstance(usage, dict) else {}
    said = usage.get("cache_creation")
    one = None
    if isinstance(said, dict):
        five = said.get("ephemeral_5m_input_tokens") or 0
        hour = said.get("ephemeral_1h_input_tokens") or 0
        if not (five and hour):
            one = "ephemeral_1h_input_tokens" if hour \
                else "ephemeral_5m_input_tokens"
    out = {}
    for name, block in models.items():
        block = block if isinstance(block, dict) else {}
        raw = {ours: block.get(theirs) for ours, theirs in PER_MODEL}
        for key in ("speed", "inference_geo"):
            if key in usage:
                raw[key] = usage[key]
        raw["server_tool_use"] = {"web_search_requests":
                                  block.get("webSearchRequests")}
        if one:
            raw["cache_creation"] = {
                "ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 0,
                one: block.get("cacheCreationInputTokens") or 0}
        out[name] = Usage(raw)
    return out


SUMMED = ("input_tokens", "output_tokens", "cache_read_input_tokens",
          "cache_creation_input_tokens")
WRITES = ("ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens")

# a file's time can be coarser than the clock it is held against
SLACK = 2


def first_prompt(rows):
    """-> the text of the first user message among a transcript's rows."""
    from agentweft.runner.handoff import _text

    for data in rows:
        message = data.get("message")
        if data.get("type") == "user" and isinstance(message, dict):
            return _text(message.get("content"))
    return None


def rows_of(path):
    out = []
    for raw in path.read_text(encoding="utf-8", errors="replace").split("\n"):
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        if isinstance(data, dict):
            out.append(data)
    return out


def summed(blocks):
    """-> one usage block adding up the requests' own."""
    out = dict.fromkeys(SUMMED, 0)
    writes = dict.fromkeys(WRITES, 0)
    split = True
    searches = 0
    for block in blocks:
        for key in SUMMED:
            out[key] += count(block.get(key))
        said = block.get("cache_creation")
        if isinstance(said, dict):
            for key in WRITES:
                writes[key] += count(said.get(key))
        elif count(block.get("cache_creation_input_tokens")):
            split = False
        tools = block.get("server_tool_use")
        if isinstance(tools, dict):
            searches += count(tools.get("web_search_requests"))
    if split:
        out["cache_creation"] = writes
    if searches:
        out["server_tool_use"] = {"web_search_requests": searches}
    return out


def count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def spent_in(rows):
    """-> (Usage, {model: Usage} or None, model) for the requests a
    transcript records, or None when it records none.

    the cli writes one row per piece of an answer and every row of one
    message repeats its usage, so a message is counted once, by its last row.
    """
    last = {}
    for n, data in enumerate(rows):
        message = data.get("message")
        if data.get("type") != "assistant" or not isinstance(message, dict):
            continue
        if not isinstance(message.get("usage"), dict):
            continue
        key = message.get("id") or data.get("requestId") or n
        last[key] = message
    if not last:
        return None
    by_model = {}
    for message in last.values():
        name = message.get("model") or ""
        by_model.setdefault(name, []).append(message["usage"])
    blocks = [b for group in by_model.values() for b in group]
    usage = Usage(summed(blocks), requests=len(blocks))
    named = sorted(n for n in by_model if n)
    models = None
    if len(by_model) > 1:
        models = {n: Usage(summed(g), requests=len(g))
                  for n, g in by_model.items() if n}
    return usage, models, ", ".join(named) or None


def started_for(prompt, since):
    """-> (path, rows) of the transcript started since `since` whose first
    message is `prompt`, or None. the folder is never guessed: every
    project's sessions are looked at."""
    from agentweft.runner import handoff

    found = []
    for path in handoff.found("*/*.jsonl"):
        try:
            when = path.stat().st_mtime
        except OSError:
            continue
        if when >= since - SLACK:
            found.append((when, path))
    for _, path in sorted(found, reverse=True):
        try:
            rows = rows_of(path)
        except OSError:
            continue
        if (first_prompt(rows) or "").strip() == prompt.strip():
            return path, rows
    return None


def no_transcript(prompt, since, session=None):
    """whether a go surely wrote no transcript, usage in it or not: no file
    of its session id when it had one, else none started since `since` with
    the prompt as its first message. a folder it cannot read is not sure."""
    from agentweft.runner import handoff

    try:
        if session:
            return not handoff.found("*/" + session + ".jsonl")
        return started_for(prompt, since) is None
    except OSError:
        return False


def read_back(prompt, since):
    """-> (Usage, models, model, session) from the transcript the cli wrote
    for this prompt since `since`, or None when there is none to read.

    a go that never answered printed no session id, so its file is the one
    started in this window whose first message is the prompt.
    """
    started = started_for(prompt, since)
    if started is None:
        return None
    path, rows = started
    spent = spent_in(rows)
    if spent is None:
        return None
    session = next((d.get("sessionId") for d in rows
                    if d.get("sessionId")), None) or path.stem
    return spent + (session,)


def final_of(rows, earlier=()):
    """-> the text of a transcript's last message when it is the model's
    final one, else None: an assistant message the cli marked `end_turn`,
    calling no tool, with text in it and no user message after it. the cli
    writes one message in several rows (its thinking, then its text), so
    every row of that message is read. rows whose message id is in
    `earlier` were copied from the session this one carries on."""
    said = [(d.get("type"), d["message"]) for d in rows
            if isinstance(d, dict) and d.get("type") in ("user", "assistant")
            and isinstance(d.get("message"), dict)
            and d["message"].get("id") not in earlier]
    if not said or said[-1][0] != "assistant":
        return None
    last = said[-1][1].get("id")
    pieces = []
    for kind, message in reversed(said):
        if kind != "assistant" or message.get("id") != last:
            break
        content = message.get("content")
        pieces[:0] = [c for c in (content if isinstance(content, list) else [])
                      if isinstance(c, dict)]
    if said[-1][1].get("stop_reason") != "end_turn" or \
            any(c.get("type") == "tool_use" for c in pieces):
        return None
    text = "\n".join(c.get("text") for c in pieces if c.get("type") == "text"
                     and isinstance(c.get("text"), str)).strip()
    return text or None


def bg_wait(timeout, given=None):
    """-> the milliseconds the cli may wait for background work after the
    last turn: a fifth of the step's `timeout` (at least 30 s, never past
    half of it) before the timeout, or the operator's own `given` value when
    it is a number below that."""
    margin = min(max(30, timeout // 5), timeout / 2)
    most = int((timeout - margin) * 1000)
    try:
        own = int(given)
    except (TypeError, ValueError):
        return most
    return own if 0 < own < most else most


class Settles(object):
    """reads a go's transcript once the go has run out of time: `final` is
    the model's final message there (`final_of`), the session `session`'s,
    else the one started since `since` for `prompt`."""

    def __init__(self, session, prompt, since, earlier=None):
        self.session = session
        self.prompt = prompt
        self.since = since
        self.earlier = earlier
        self.path = None
        self.mark = None
        self.text = None
        self.old = None

    def find(self):
        from agentweft.runner import handoff

        if self.path is not None:
            return self.path
        if self.session:
            found = handoff.found("*/" + self.session + ".jsonl")
            self.path = found[0] if found else None
        else:
            started = started_for(self.prompt, self.since)
            self.path = started[0] if started else None
        return self.path

    def copied(self):
        from agentweft.runner import handoff

        if self.old is None:
            self.old = set()
            if self.earlier:
                for path in handoff.found("*/" + self.earlier + ".jsonl"):
                    self.old.update((d.get("message") or {}).get("id")
                                    for d in rows_of(path)
                                    if isinstance(d.get("message"), dict))
                self.old.discard(None)
        return self.old

    def final(self):
        """-> the final message's text as the transcript holds it now."""
        try:
            path = self.find()
            if path is None:
                return None
            stat = path.stat()
            mark = (stat.st_size, stat.st_mtime)
            if mark != self.mark:
                self.mark = mark
                self.text = final_of(rows_of(path), self.copied())
        except OSError:
            return None
        return self.text


# a call that only keeps a session's cache from lapsing: the session is
# read whole, so the answer is all that needs to be short
WARM = "reply with the one word ok."

# the PreToolUse hook of a warm call: it keeps the step's tools, so the
# cached prefix is the same, and may use none of them
NO_TOOLS = ("import sys; sys.stderr.write('a call that keeps a cache warm"
            " uses no tools'); sys.exit(2)")


def no_tools():
    return {"PreToolUse": [{"matcher": "*", "hooks": [{
        "type": "command", "command": Path(sys.executable).as_posix(),
        "args": ["-I", "-c", NO_TOOLS]}]}]}


def session_flags(carry, chosen):
    """-> the flags that carry `carry`'s session on into a copy named
    `chosen`, the saved one left as it was; with no `chosen`, a copy that is
    never written down."""
    out = []
    if carry.get("from"):
        out = ["--resume", carry["from"], "--fork-session"]
    if chosen:
        return out + ["--session-id", chosen]
    return out + ["--no-session-persistence"]


def carried_on(data, carry):
    """-> `data` with what `carry`'s session had cost before this call taken
    out. a carried-on call reports `usage` for itself, and `modelUsage` and
    `total_cost_usd` for the whole session, earlier calls included (seen on
    `claude` 2.1.301). a figure below the session's earlier one was never the
    whole session's and is kept as it came; a cost with no earlier figure to
    take out is not known. `num_turns` is left out: whether it counts the
    call or the whole session has not been seen, so it is not known."""
    out = dict(data)
    out.pop("num_turns", None)
    models = less(data.get("modelUsage"), carry.get("models"))
    if models is not None and carry.get("models") is not None:
        out["modelUsage"] = models
    cost, was = data.get("total_cost_usd"), carry.get("cost")
    if number(cost) and not number(was):
        out["total_cost_usd"] = None
    elif number(cost) and cost >= was:
        out["total_cost_usd"] = cost - was
    return out


def read_session(session, earlier=None):
    """-> (Usage, models, model, session) from the transcript of `session`
    itself, or None when there is none. a carried-on session's file starts
    with a copy of `earlier`'s rows, whose messages are not its own."""
    from agentweft.runner import handoff

    try:
        found = handoff.found("*/" + session + ".jsonl")
        if not found:
            return None
        rows = rows_of(found[0])
        old = set()
        if earlier:
            for path in handoff.found("*/" + earlier + ".jsonl"):
                old.update((d.get("message") or {}).get("id")
                           for d in rows_of(path)
                           if isinstance(d.get("message"), dict))
    except OSError:
        return None
    rows = [d for d in rows if not (isinstance(d.get("message"), dict)
                                    and d["message"].get("id") in old - {None})]
    spent = spent_in(rows)
    return None if spent is None else spent + (session,)


USAGE_LIMIT = "usage_limit_reached"


def limit(data, why):
    """-> when the account's limit resets, "unknown" when it did not say, or
    None when this error is not that limit.

    claude names the kind in `api_error` and the reset, as an epoch, in
    `api_error_params.rate_limit_info.resetsAt`. a 429 alone is not enough:
    a short throttle is a 429 too, and that one is worth going again for.
    an error result without the field is read by its words.
    """
    from agentweft.runner import errors

    if data.get("api_error") == USAGE_LIMIT:
        params = data.get("api_error_params")
        info = params.get("rate_limit_info") if isinstance(params, dict) \
            else None
        at = errors.when(info.get("resetsAt")) if isinstance(info, dict) \
            else None
        return at or errors.resets(why)
    if errors.classify(why) is errors.Outage:
        return errors.resets(why)
    return None


class Ran(object):
    """what a call left: its exit code, both outputs as text, how many of the
    processes it started were still running and were ended (None when that
    could not be told), and whether it ran out of time."""

    __slots__ = ("returncode", "stdout", "stderr", "killed", "timed_out")

    def __init__(self, returncode, stdout, stderr, killed, timed_out=False):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.killed = killed
        self.timed_out = timed_out


def gone(path):
    """takes away a file written for one call, if there is one."""
    if path:
        try:
            os.remove(path)
        except OSError:
            pass


def text(raw):
    """utf-8 whatever the platform default, line ends as text mode gives them."""
    return raw.decode("utf-8", "replace").replace("\r\n", "\n") \
        .replace("\r", "\n")


def call(argv, stdin=None, cwd=None, timeout=None, done=None, env=None,
         stop=None):
    """-> Ran. argv runs in a process group of its own, both pipes are read as
    they come so neither fills up and stalls it, and the call is over when
    `done` says the output so far is the whole answer, when the process exits,
    at the timeout, or once `stop` is set, whichever is first; the last two
    count as timed out. whatever it started that is still running then is
    ended.

    waiting for the pipes to close is not enough: a shell the process left in
    the background holds them open, and the call would last as long as it.
    """
    if os.name == "nt":
        group = {"creationflags": NEW_GROUP}
    else:
        group = {"start_new_session": True}
    proc = subprocess.Popen(argv, stdin=PIPE if stdin is not None else None,
                            stdout=PIPE, stderr=PIPE, cwd=cwd, env=env,
                            **group)
    job = job_for(proc.pid) if os.name == "nt" else None
    out, err = [], []
    answer, eof, woke = threading.Event(), threading.Event(), threading.Event()

    def take(pipe, into, watch):
        try:
            while True:
                chunk = pipe.read1(65536)
                if not chunk:
                    break
                into.append(chunk)
                if watch and done and done(text(b"".join(into))):
                    answer.set()
                    woke.set()
        except (OSError, ValueError):
            pass
        if watch:
            eof.set()
            woke.set()

    def give(data):
        try:
            proc.stdin.write(data)
            proc.stdin.close()
        except OSError:
            pass

    hands = [threading.Thread(target=take, args=(proc.stdout, out, True)),
             threading.Thread(target=take, args=(proc.stderr, err, False))]
    if stdin is not None:
        hands.append(threading.Thread(target=give,
                                      args=(stdin.encode("utf-8"),)))
    for t in hands:
        t.daemon = True
        t.start()

    end = None if timeout is None else time.monotonic() + timeout

    def left(most=None):
        if end is None:
            return most
        rest = max(0.0, end - time.monotonic())
        return rest if most is None else min(most, rest)

    timed_out = False
    ended_it = False
    try:
        while not woke.is_set() and proc.poll() is None:
            if (end is not None and left() <= 0) or \
                    (stop is not None and stop.is_set()):
                timed_out = True
                break
            woke.wait(left(0.05))
        if not timed_out and proc.poll() is None:
            try:
                proc.wait(left(GRACE) if answer.is_set() else left())
            except subprocess.TimeoutExpired:
                ended_it = answer.is_set()
                timed_out = not ended_it
    except BaseException:
        # in a group of its own it no longer hears the ctrl-c the runner got
        end_tree(proc, job)
        raise
    killed = end_tree(proc, job)
    for t in hands:
        t.join(5)
    try:
        code = proc.wait(5)
    except subprocess.TimeoutExpired:
        code = None
    if ended_it:
        code = 0
    return Ran(code, text(b"".join(out)), text(b"".join(err)), killed,
               timed_out)


def end_tree(proc, job):
    """-> how many processes besides proc were still running, None when that
    could not be told. all of them, proc too, are ended."""
    if os.name == "nt":
        return end_job(proc, job)
    return end_group(proc.pid)


KERNEL32 = []


def kernel32():
    if not KERNEL32:
        import ctypes
        from ctypes import wintypes

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = wintypes.HANDLE
        k.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL,
                                  wintypes.DWORD)
        k.AssignProcessToJobObject.argtypes = (wintypes.HANDLE,
                                               wintypes.HANDLE)
        k.QueryInformationJobObject.argtypes = (
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
            ctypes.c_void_p)
        k.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
        k.CloseHandle.argtypes = (wintypes.HANDLE,)
        KERNEL32.append(k)
    return KERNEL32[0]


def job_for(pid):
    """-> a job object holding pid, and every process it starts from here on,
    or None when one could not be made.

    on Windows a process group is no handle on the tree: `taskkill /T` walks
    parent ids, and a shell whose parent has already exited is not found by
    it. a job keeps every descendant, orphaned or not.
    """
    try:
        k = kernel32()
    except (OSError, AttributeError):
        return None
    job = k.CreateJobObjectW(None, None)
    if not job:
        return None
    # PROCESS_SET_QUOTA | PROCESS_TERMINATE
    handle = k.OpenProcess(0x0100 | 0x0001, False, pid)
    ok = bool(handle) and bool(k.AssignProcessToJobObject(job, handle))
    if handle:
        k.CloseHandle(handle)
    if not ok:
        k.CloseHandle(job)
        return None
    return job


def end_job(proc, job):
    if job is None:
        if proc.poll() is None:
            import subprocess as stdlib

            try:
                stdlib.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                           capture_output=True, timeout=30)
            except (OSError, stdlib.SubprocessError):
                pass
        return None
    import ctypes

    class Listed(ctypes.Structure):
        _fields_ = [("assigned", ctypes.c_ulong), ("listed", ctypes.c_ulong),
                    ("ids", ctypes.c_size_t * 1024)]

    k = kernel32()
    seen = Listed()
    # 3: JobObjectBasicProcessIdList
    if k.QueryInformationJobObject(job, 3, ctypes.byref(seen),
                                   ctypes.sizeof(seen), None):
        killed = len([i for i in seen.ids[:seen.listed] if i != proc.pid])
    else:
        killed = None
    k.TerminateJobObject(job, 1)
    k.CloseHandle(job)
    return killed


def end_group(pgid):
    import subprocess as stdlib

    try:
        ps = stdlib.run(["ps", "-A", "-o", "pid=,pgid="], capture_output=True,
                        encoding="utf-8", errors="replace", timeout=10).stdout
        killed = 0
        for row in ps.split("\n"):
            ids = row.split()
            if len(ids) == 2 and ids[1] == str(pgid) and ids[0] != str(pgid):
                killed = killed + 1
    except (OSError, stdlib.SubprocessError):
        killed = None
    try:
        os.killpg(pgid, signal.SIGKILL)
    except OSError:
        pass
    return killed


# the names the cli reads a model from beside `--model`, each checked against
# the cli's env-vars reference: the session's model and the default a session
# starts on, the model each alias family resolves to (the haiku family's also
# runs the cli's background work, as does the deprecated small-fast name),
# subagents', and auto mode's classifier
MODEL_VAR = "ANTHROPIC_MODEL"
DEFAULT_MODEL_VAR = "ANTHROPIC_DEFAULT_MODEL"
HAIKU_VAR = "ANTHROPIC_DEFAULT_HAIKU_MODEL"
SONNET_VAR = "ANTHROPIC_DEFAULT_SONNET_MODEL"
OPUS_VAR = "ANTHROPIC_DEFAULT_OPUS_MODEL"
FABLE_VAR = "ANTHROPIC_DEFAULT_FABLE_MODEL"
SMALL_FAST_VAR = "ANTHROPIC_SMALL_FAST_MODEL"
SUBAGENT_VAR = "CLAUDE_CODE_SUBAGENT_MODEL"
AUTO_VAR = "CLAUDE_CODE_AUTO_MODE_MODEL"
# the tier each family name is pinned to; an unmapped tier takes the step's
FAMILY_TIERS = ((HAIKU_VAR, "light"), (SMALL_FAST_VAR, "light"),
                (SONNET_VAR, "standard"), (OPUS_VAR, "strong"),
                (FABLE_VAR, "frontier"), (AUTO_VAR, "light"))
STEP_MODEL_VARS = (MODEL_VAR, DEFAULT_MODEL_VAR, SUBAGENT_VAR)
# the cli's aliases: the families each resolves to and the names that pin
# it. `default` is the account's default, which names no family
ALIASES = {
    "opus": {"families": ("claude-opus-",), "pins": (OPUS_VAR,)},
    "best": {"families": ("claude-opus-",), "pins": (OPUS_VAR,)},
    "sonnet": {"families": ("claude-sonnet-",), "pins": (SONNET_VAR,)},
    "haiku": {"families": ("claude-haiku-",), "pins": (HAIKU_VAR,)},
    "fable": {"families": ("claude-fable-",), "pins": (FABLE_VAR,)},
    "opusplan": {"families": ("claude-opus-", "claude-sonnet-"),
                 "pins": (OPUS_VAR, SONNET_VAR)}}
# the transcript's record of the cli switching models on its own
SWITCH_RECORD = "model_refusal_fallback"

LOGIN_METHOD = "claude.ai"
TOKEN_METHOD = "oauth_token"
TOKEN_VAR = "CLAUDE_CODE_OAUTH_TOKEN"
KEY_METHOD = "api_key"
CLOUD_METHOD = "third_party"

# the names in the person's settings file's `env` block that move where a
# call goes or what it carries; a declared connector's overlay states some
MOVERS = ("ANTHROPIC_BASE_URL", "ANTHROPIC_BEDROCK_BASE_URL",
          "ANTHROPIC_BEDROCK_MANTLE_BASE_URL", "ANTHROPIC_VERTEX_BASE_URL",
          "ANTHROPIC_FOUNDRY_BASE_URL", "AWS_ENDPOINT_URL",
          "AWS_ENDPOINT_URL_BEDROCK_RUNTIME", "AWS_PROFILE", "AWS_CONFIG_FILE",
          "AWS_SHARED_CREDENTIALS_FILE", KEY_VAR, TOKEN_KEY_VAR,
          "ANTHROPIC_CUSTOM_HEADERS", "CLAUDE_CODE_USE_BEDROCK",
          "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
          "CLAUDE_CODE_USE_MANTLE", GATEWAY, MODEL_VAR)
# the top-level settings keys that hand the cli a credential of their own
HELPERS = ("apiKeyHelper", "awsCredentialExport", "awsAuthRefresh")


def method_of(status):
    """-> the login method an `auth_status` answer reports, None when it
    reports none or was not asked."""
    code, method, why = status
    return method if code == 0 and not why else None


@register
class CliProvider(Provider):
    """the original. shells out to the cli, which is how this started."""

    name = "cli"
    env_model = True
    adapter = "claude-cli"
    binary = "claude"
    transport_kind = "process"
    # what `auth status` says for a key handed as x-api-key
    key_method = KEY_METHOD
    # the hosts a login may be sent to, and no other
    first_party = ("api.anthropic.com",)
    home = DEFAULT_BASE_URL
    reads_place = True
    seen_version = None
    version_said = ""
    # the step about to ask (`at`), and for the retro's call the paths its
    # fence could not hold, the repos of their own inside the place and the
    # journal folder, handed by the runner before the call; `journaled` is
    # the journal once a call's hook was handed it
    step_at = None
    retro_keep = ()
    retro_whole = ()
    retro_journal = None
    journaled = None

    @classmethod
    def capabilities(cls):
        return {"edits_files": True, "grants": "enforced",
                "sessions": "fork", "effort": True, "usage": "reported",
                "cost": "reported", "served_model": "reported"}

    def hands_to(self, command):
        return isinstance(command, str) and is_claude(command)

    def served(self, reply, records=None):
        """the transcript's `requestedModel` beside `message.model` per
        message, its switch record saying the cli itself switched; with no
        transcript, the models the result's `modelUsage` names."""
        from . import served as judge

        asked = self.asks_for()
        if records is None:
            answered = [m.strip() for m in (reply.model or "").split(",")
                        if m.strip()]
            pairs, fell = judge.from_reply(asked, answered), False
        else:
            pairs = judge.pairs_of(records)
            fell = judge.fell_back(records, SWITCH_RECORD)
        return judge.judged(pairs, asked, self.models, ALIASES, self.pins(),
                            fell)

    def pins(self):
        """a step on a connector that maps models hands the cli every model
        name it reads: the step's own model for the session, the default and
        subagents, each alias family's tier (the step's model when the tier
        is not mapped), so no call the cli makes on its own leaves with an id
        the route never mapped."""
        if self.connector is None or not self.models or \
                not is_claude(self.command):
            return {}
        step = self.asks_for() or ""

        def of(tier):
            entry = self.models.get(tier)
            model = entry.get("model") if isinstance(entry, dict) else None
            return model or step

        out = {name: step for name in STEP_MODEL_VARS}
        out.update((name, of(tier)) for name, tier in FAMILY_TIERS)
        return {k: v for k, v in out.items() if v}

    def method_refused(self):
        """-> why the step may not start because `claude auth status` says
        it logs in another way than the connector's auth, "" when it may. the
        cli ranks a key helper, an `env` block in the person's settings and a
        named profile above its login, and none of those is an environment
        name to strip. `oauth_token` is also a profile's, so it is the login
        only while the step's environment holds the login's own token."""
        if not is_claude(self.command):
            return ""
        from . import connectors

        said = self.auth_method
        kind = "{kind: " + self.auth + "}"
        if self.auth == connectors.KEY and self.scheme == connectors.BEARER:
            # the cli prints a bearer token as `oauth_token`, the same word as
            # a login token; the step's world holds no login token, so here
            # the word can only be the bearer
            if said == TOKEN_METHOD:
                return ""
            kind = "{kind: key, scheme: bearer}"
            fix = ("the token from its key file did not reach the cli, or"
                   " something ranks above it")
        elif self.auth == connectors.KEY:
            if said == KEY_METHOD:
                return ""
            fix = "the key from its key file did not reach the cli"
        elif self.auth == connectors.CLOUD:
            if said == CLOUD_METHOD:
                return ""
            fix = "the cloud switch did not reach the cli"
        else:
            token = any(k.upper() == TOKEN_VAR and v.strip()
                        for k, v in os.environ.items())
            if said == LOGIN_METHOD or (said == TOKEN_METHOD and token):
                return ""
            fix = ("a key helper, an env block in the settings, a saved key or"
                   " a profile ranks above the login: take it out, or pick a"
                   " connector with auth: {kind: key}")
        if getattr(self, "connector_from", None) == connectors.FROM_DEFAULT:
            fix = fix + ". " + connectors.FROM_DEFAULT_FIX.format(
                self.connector)
        return ((self.connector or self.name) + " has auth: " + kind
                + ", and `claude auth status` says it logs in with "
                + (said or "nothing it could read") + ": " + fix)

    def __init__(self, **opts):
        Provider.__init__(self, **opts)
        turns = setting("max_turns", flow=self.opts)
        if isinstance(turns, bool) or not isinstance(turns, int) or turns < 0:
            raise ValueError("max_turns should be a whole number, 0 for no"
                             " limit, not " + repr(turns))
        self.turns = turns
        # shared by every copy of this provider (`world` copies it), so they
        # all start the cli in one folder (`login_free`)
        self.made = {}

    @property
    def command(self):
        return self.opts.get("command", "claude")

    launch_plan = None

    def plan(self):
        """-> how the program is started (`launcher.Plan`), None when there
        is no such file; found once per provider. raises Unlaunchable for a
        file nothing may start."""
        from . import launcher

        if self.launch_plan is None:
            self.launch_plan = launcher.plan(
                self.command, self.where, self.opts.get("binary")) or False
        return self.launch_plan or None

    def located(self):
        """-> the file every start of the program starts, None when there is
        none: the one the credential rules judge (`connectors.started`)."""
        from . import launcher

        try:
            found = self.plan()
        except launcher.Unlaunchable:
            return launcher.located(self.command, self.where,
                                    self.opts.get("binary"))
        return found.path if found else None

    def launched(self, argv):
        """-> (the argv that starts the program with `argv[1:]`, the file the
        call's `--settings` was written to or None). on a shim the settings
        go in a file of their own, so no argument carries their quotes.
        raises Unlaunchable when the call cannot be made as built."""
        import tempfile

        from . import launcher

        found = self.plan()
        if found is None:
            raise launcher.Unlaunchable(self.command + " is not on PATH")
        args = list(argv[1:])
        written = None
        if found.how == launcher.CMD and "--settings" in args:
            at = args.index("--settings") + 1
            handle, written = tempfile.mkstemp(prefix="agentweft-settings-",
                                               suffix=".json")
            with os.fdopen(handle, "w", encoding="utf-8") as f:
                f.write(args[at])
            args[at] = written
        try:
            return launcher.argv_of(found, args), written
        except launcher.Unlaunchable:
            gone(written)
            raise

    def child_env(self):
        """-> the environment the command starts with: what any process needs,
        for `claude` its own login and settings and the cloud route it is
        switched to (`routes`), and the names the provider's `env` and the
        operator's OPERATOR_ENV list. nothing else the run holds, its keys and
        tokens included, reaches the model's process."""
        keep = set(BASE)
        listed = self.opts.get("env") or ()
        if isinstance(listed, str):
            listed = [listed]
        keep.update(str(name).upper() for name in listed)
        keep.update(operator_listed())
        own = OWN if is_claude(self.command) else ()
        drop = EFFORT_VAR if self.chooses_effort() and self.asks_effort() \
            else None
        out = {k: v for k, v in os.environ.items()
               if (k.upper() in keep or k.upper().startswith(own))
               and k.upper() != drop}
        route = routes(os.environ) if own else {}
        out.update(route)
        limit = self.output_limit()
        if limit:
            out[CAP_VAR] = str(limit)
        if own and (self.connector or operator_listed()
                    or any(switched_on(route.get(s)) for s in ROUTES)):
            out.setdefault(SCRUB_VAR, "1")
        return self.credential(out)

    def credential(self, env):
        """-> env holding the connector's own route and credential and no
        other: every key, token, switch and base url the cli would take from
        the run is stripped, the connector's route (`route`) is put in, and
        `egress.allowed` is asked once whether the credential may go there.
        `login` then falls to the cli's own login; `key` and `cloud-chain`
        strip the login tokens too, and `key` hands the key file's key as
        ANTHROPIC_API_KEY, or with `scheme: bearer` as ANTHROPIC_AUTH_TOKEN.
        raises NoKey when the key cannot be read, the command may not be
        handed a credential (`connectors.command_refused`) or the route is
        not where the credential may go."""
        from . import connectors, egress

        if self.auth == connectors.INHERIT:
            return env
        refused = connectors.command_refused(self)
        if refused:
            raise connectors.NoKey(refused)
        gone = KEYS + AHEAD + ROUTE_NAMES + ROUTE_SECRETS
        if self.auth in (connectors.KEY, connectors.CLOUD):
            gone = gone + LOGINS
        under = tuple(p for ps in ROUTE_PREFIXES.values() for p in ps)
        out = {k: v for k, v in env.items() if k.upper() not in gone
               and not k.upper().startswith(under) and not based(k)}
        names, host = self.route()
        if not egress.allowed(self.cleared_as, host):
            raise connectors.NoKey(egress.refusal(
                self.cleared_as, host, self.connector or self.name))
        out.update(names)
        out.update(self.pins())
        if self.auth != connectors.LOGIN and is_claude(self.command):
            out[CONFIG_VAR] = str(self.login_free())
        if self.auth == connectors.KEY and self.scheme == connectors.BEARER:
            out[TOKEN_KEY_VAR] = connectors.key_of(self)
            out.update(ON_KEY)
        elif self.auth == connectors.KEY:
            out[KEY_VAR] = connectors.key_of(self)
            out.update(ON_KEY)
        return out

    def login_free(self):
        """-> the config folder the cli starts in on a route that takes no
        login: the run's (`child_home`, set when the run starts), else one
        made for this provider. the cli keeps its stored login in its config
        folder, so one of its own holds none of the person's. raises NoKey
        when a login is stored there anyway."""
        import tempfile

        from agentweft.runner import handoff

        from . import connectors

        home = getattr(self, "child_home", None)
        if home is None:
            if "home" not in self.made:
                self.made["home"] = Path(tempfile.mkdtemp(
                    prefix="agentweft-cli-"))
            home = self.made["home"]
            if str(home) not in handoff.HOMES:
                handoff.HOMES.append(str(home))
        home = Path(home)
        home.mkdir(parents=True, exist_ok=True)
        if (home / STORED_LOGIN).exists():
            raise connectors.NoKey(
                (self.connector or self.name) + " starts the cli in "
                + str(home) + ", which holds a stored login (" + STORED_LOGIN
                + "); a step on a route that takes no login starts with none:"
                " remove the file")
        return home

    def route(self):
        """-> ({name: value} the connector's endpoint is reached by, the host
        its calls go to). the same names go into the step's process and into
        its `--settings`, whatever the step's grant."""
        from . import egress

        point = self.endpoint or {}
        kind = point.get("kind")
        if kind == "gateway":
            url = point["base_url"]
            return {BASE_URL_VAR: url}, egress.host_of(url)
        if kind == "bedrock":
            names = {BEDROCK: "1", "AWS_REGION": point["region"]}
            if self.profile:
                names["AWS_PROFILE"] = self.profile
            return names, egress.cloud_host("aws:" + point["region"])
        return {BASE_URL_VAR: DEFAULT_BASE_URL}, egress.host_of(
            DEFAULT_BASE_URL)

    floor = FLOOR

    def aside(self, argv, cwd):
        """-> what a question to the program that is no model call (its
        version, its login) returned: `returncode`, `stdout`, `stderr`."""
        import types

        if self.transport is not None:
            code, out, err = self.transport(argv, None, self.child_env())
            return types.SimpleNamespace(returncode=code, stdout=out,
                                         stderr=err)
        return subprocess.run(argv, capture_output=True, encoding="utf-8",
                              errors="replace", timeout=30, cwd=cwd,
                              env=self.child_env())

    def world(self, grant):
        """-> ({name: value} of the route a step granted `grant` hands the
        process, {name: value} its `--settings` overlay states), for the
        route preflight to hold the two step kinds to one route."""
        import copy

        s = copy.copy(self)
        s.grant = grant
        names = {k: v for k, v in s.child_env().items()
                 if (k.upper().startswith(OWN) or k.upper() in ROUTE_NAMES
                     or k.upper() in ROUTE_SECRETS) and k.upper() != CONFIG_VAR}
        argv = s.argv("")[0]
        lay = {}
        if "--settings" in argv:
            lay = json.loads(argv[argv.index("--settings") + 1]).get(
                "env") or {}
        return names, lay

    def settings_route(self):
        """-> (the route names the person's settings file's `env` block
        sets, the top-level keys there that hand the cli a credential of
        their own), sorted; names only."""
        said = user_settings()
        block = said.get("env")
        block = block if isinstance(block, dict) else {}
        return (sorted(n for n in block if n.upper() in MOVERS),
                sorted(h for h in HELPERS if said.get(h)))

    def version(self):
        """-> the cli's version, None when it could not be read. asked once
        per provider, and only of `claude`, started in the place like every
        other call of it, never in the runner's own folder."""
        from .connectors import NoKey
        from .launcher import Unlaunchable

        if self.seen_version is not None or self.version_said:
            return self.seen_version
        try:
            argv, _ = self.launched([self.command, "--version"])
            r = self.aside(argv, cwd=str(self.where) if self.where else None)
            said = (r.stdout or "").strip()
            self.seen_version = version_of(said) if r.returncode == 0 else None
            self.version_said = said or ("exit " + str(r.returncode))
        except (OSError, subprocess.TimeoutExpired, NoKey, Unlaunchable) as e:
            self.version_said = str(e) or type(e).__name__
        return self.seen_version

    def refuses(self):
        """-> why this step may not start, "" when it may. a granted step
        needs a readable version at the floor or later; a step with no grant
        that carries the run's hook (one in a place) is held to the same
        floor when its version reads, and when it does not, its line says
        the hook's count was not checked (`hook_unchecked`). a connector
        whose key cannot be read is refused before any of that."""
        keyless = Provider.refuses(self)
        if keyless:
            return keyless
        if not is_claude(self.command):
            return ""
        if self.grant is None:
            if not self.hooked():
                return ""
            v = self.version()
            if v is None or v >= FLOOR:
                return ""
            return (self.command + " is " + dotted(v) + ", and a step in a"
                    " place, held by the run's hook, needs " + dotted(FLOOR)
                    + " or later")
        v = self.version()
        if v is None:
            return ("could not read the version of " + self.command + " ("
                    + self.version_said[:80] + "), and a step with tools needs "
                    + dotted(FLOOR) + " or later")
        if v < FLOOR:
            return (self.command + " is " + dotted(v) + ", and a step with "
                    "tools needs " + dotted(FLOOR) + " or later: below it "
                    "--tools and --restricted miss the tools that register "
                    "after launch")
        return ""

    def granted(self):
        if self.grant is None or not is_claude(self.command):
            return Provider.granted(self)
        return {"tools": list(self.grant), "enforced": True,
                "argv": self.argv("")[0][1:],
                "cli_version": dotted(self.seen_version)
                if self.seen_version else None,
                "shell_writes": "refused" if self.refuses_shell_writes()
                else None}

    def hook_unchecked(self):
        """-> why the run cannot say the hook held this step, "" when it
        can: a step with no grant in a place whose cli version did not read."""
        if self.grant is None and is_claude(self.command) and self.hooked() \
                and self.version() is None:
            return "cli version unread"
        return ""

    def refuses_shell_writes(self):
        """a step granted `shell`, or granted nothing in a place (it has
        every tool, the shell among them), writes files with the write
        tools."""
        if not is_claude(self.command):
            return False
        if self.grant is None:
            return self.where is not None
        return "shell" in self.grant

    def kept_files(self):
        """-> the files no tool of this step may write: decisions.md in the
        place and everything under its facts/, when there is a place."""
        return kept_in(self.where)

    def kept_whole(self):
        """-> the paths no tool of this step may write, nor anything under
        them: the place's `.git`, folder or file, when there is a place."""
        return whole_in(self.where)

    def places(self):
        """-> the place as the step was handed it and as it resolves, each
        once: a write in either spelling is inside."""
        return places_in(self.where)

    def at(self, step, task):
        self.step_at = step

    def fences_retro(self, hooked):
        """whether this call is the retro's with the edit tools on it."""
        from .fake_provider import RETRO

        return self.step_at == RETRO and "Write" in hooked

    def hooked(self):
        """-> the tools the PreToolUse hook stands on for this step: the
        shell for a step granted one, the edit tools for a step in a place
        that has them, granted `write` or `edit` or granted nothing."""
        from agentweft.guardrails import shellwrite

        out = list(shellwrite.TOOLS) if self.refuses_shell_writes() else []
        if is_claude(self.command) and self.kept_files() and (
                self.grant is None
                or any(word in self.grant for word in ("write", "edit"))):
            out = out + list(shellwrite.EDITORS)
        return out

    def edit_calls(self, sessions):
        """-> [(tool, the path it names)] for each Write, Edit, MultiEdit
        or NotebookEdit call in the sessions' transcripts, in order; None
        with no session, or one with no transcript to read."""
        from agentweft.guardrails import police, shellwrite
        from agentweft.runner import handoff

        if not sessions:
            return None
        out = []
        for session in sorted(sessions):
            found = handoff.pieces(session)
            if found is None:
                return None
            for c in police.calls(found):
                path = c.given.get("file_path") or c.given.get(
                    "notebook_path")
                if c.name in shellwrite.EDITORS and isinstance(path, str) \
                        and path:
                    out.append((c.name, path))
        return out

    def asks_for(self):
        return (model_for(self.opts) or None) if is_claude(self.command) \
            else None

    def chooses_model(self):
        return is_claude(self.command)

    def chooses_effort(self):
        return is_claude(self.command)

    def output_limit(self):
        if not self.terse or not is_claude(self.command):
            return None
        limit = cap_for(self.asks_effort()) // TERSE_SHARE
        had = os.environ.get(CAP_VAR, "").strip()
        return min(limit, int(had)) if had.isdigit() and int(had) else limit

    def continues(self):
        return is_claude(self.command)

    def holds(self, session):
        """the cli keeps its sessions itself, under its projects folder. one
        that folder does not have would fail every go at carrying it on; a
        folder that is not there at all says nothing either way. a step on a
        route that takes no login keeps them in its own config folder
        (`login_free`), so a session from the person's folder is not carried
        into it, nor one from there out."""
        from . import connectors
        from agentweft.runner.handoff import projects

        if not is_claude(self.command) or not session:
            return False
        try:
            folder = projects()
            if self.auth not in (connectors.LOGIN, connectors.INHERIT):
                home = getattr(self, "child_home", None) or \
                    getattr(self, "made", {}).get("home")
                folder = Path(home) / "projects" if home else None
                return bool(folder) and folder.is_dir() and any(
                    folder.glob("*/" + session + ".jsonl"))
            if not folder.is_dir():
                return True
            return any(folder.glob("*/" + session + ".jsonl"))
        except OSError:
            return True

    def argv(self, prompt, session=(), effort=None, tools_used=True):
        """-> (argv, stdin). claude gets the prompt on stdin and is asked for
        json. it carries a session on only by `session`, the flags of
        `session_flags`, and never `--continue`: a carried-on session reports
        the whole session's usage, not this call's, which `carried_on` takes
        apart again. any other command is called the way it always was, grant
        or none: which flags it takes is not ours to guess."""
        from . import connectors

        cmd = self.command
        if not is_claude(cmd):
            return [cmd, "-p", prompt], None
        argv = [cmd, "-p", "--output-format", "json"]
        settings = dict(NO_SWITCH)
        if not setting("co_author", flow=self.opts):
            settings.update(NO_TRAILER)
        hooked = self.hooked()
        if not tools_used:
            settings["hooks"] = no_tools()
        elif hooked and self.fences_retro(hooked):
            settings["hooks"] = shell_hook(
                None, tools=hooked, args=retro_hook(
                    self.where, self.denials, self.retro_keep,
                    self.retro_whole, self.retro_journal))
            self.journaled = self.retro_journal
        elif hooked:
            edits = "Write" in hooked
            settings["hooks"] = shell_hook(
                self.denials, self.kept_files() if edits else [], hooked,
                self.places() if edits else [],
                self.kept_whole() if edits else [])
        if tools_used and self.facts_read and self.facts_handed is not None:
            settings["hooks"] = dict(settings.get("hooks") or {},
                                     **facts_hook(self.facts_read,
                                                  self.facts_handed))
        if settings.get("hooks"):
            # the command line sits above the place's own settings files, so
            # a `disableAllHooks: true` there cannot switch the run's hook off
            settings["disableAllHooks"] = False
        if self.auth != connectors.INHERIT:
            # a step that loads the person's settings file gets its env block
            # written over the environment this hands it, so the route is
            # stated above it and every other switch is off: "" reads as off
            names, _ = self.route()
            env = {k: v for k, v in names.items() if k == BASE_URL_VAR}
            env.update(dict.fromkeys(SWITCHES, ""))
            env.update((k, v) for k, v in names.items() if k != BASE_URL_VAR)
            env.update(self.pins())
            settings["env"] = env
        if settings:
            argv = argv + ["--settings",
                           json.dumps(settings, separators=(",", ":"))]
        if self.grant is not None:
            argv = argv + fence(self.grant)
        else:
            # in `-p` the cli runs a place's hooks, `env`, key helper and
            # every `.mcp.json` server without asking, trusted or not
            argv = argv + ["--setting-sources", "user"]
        if self.brief_file:
            argv = argv + ["--append-system-prompt-file",
                           str(self.brief_file)]
        if tools_used and self.turns:
            argv = argv + ["--max-turns", str(self.turns)]
        model = self.asks_for()
        if not model and looks_only(self.grant):
            model = user_model()
        if model:
            argv = argv + ["--model", model]
        if effort is None:
            effort = self.asks_effort()
        if effort:
            argv = argv + ["--effort", effort]
        argv = argv + list(session)
        # Windows caps a whole command line at about 32k characters, and a
        # prompt with a diff in it is past that long before the model minds.
        return argv, prompt

    def ask(self, prompt, timeout=None):
        carry = self.carry
        chosen = str(uuid.uuid4()) if carry is not None else None
        return self.go(prompt, timeout, carry, chosen)

    def warm(self, carry, timeout=None, stop=None):
        if not is_claude(self.command):
            return None
        return self.go(WARM, timeout, carry, None, carry.get("effort"), stop)

    def go(self, prompt, timeout, carry=None, chosen=None, effort=None,
           stop=None):
        """one call. with `carry`, it writes the session `chosen` (a new id
        every go, so a go that failed is never in the way of the next) or,
        with none chosen, keeps a cache warm: a session that is not kept,
        and no tool used."""
        from .connectors import NoKey
        from .launcher import Unlaunchable

        refused = self.refuses()
        if refused:
            return unsent(refused)
        try:
            env = self.child_env()
        except NoKey as e:
            return unsent(str(e))
        flags = session_flags(carry, chosen) if carry is not None else ()
        warming = carry is not None and not chosen
        if is_claude(self.command) and timeout and env is not None:
            env[BG_WAIT_VAR] = str(bg_wait(timeout, env.get(BG_WAIT_VAR)))
        argv, stdin = self.argv(prompt, flags, effort,
                                tools_used=not warming)
        try:
            argv, written = self.launched(argv)
        except Unlaunchable as e:
            return unsent(str(e))
        since = time.time()
        earlier = (carry or {}).get("from")
        watch = Settles(chosen, prompt, since, earlier) \
            if stdin is not None and not warming else None
        try:
            if self.transport is not None:
                code, out, err = self.transport(argv, stdin, env)
                r = Ran(code, out, err, None)
            else:
                r = call(argv, stdin=stdin,
                         cwd=str(self.where) if self.where else None,
                         timeout=timeout,
                         done=answered if stdin is not None else None,
                         env=env,
                         **({"stop": stop} if stop is not None else {}))
        except FileNotFoundError:
            return unsent(argv[0] + " is not on PATH")
        except OSError as e:
            return unsent((argv[0] + ": " + str(e))[:200])
        finally:
            gone(written)
        data = answered(r.stdout) if stdin is not None else None
        final = watch.final() if watch is not None and data is None and \
            r.timed_out else None
        if final:
            return self.ended(final, r, prompt, since, chosen, earlier)
        if r.timed_out:
            reply = Reply("", detail="timed out after " + str(timeout) + "s",
                          retryable=True, killed=r.killed)
            if stdin is not None:
                self.unanswered(reply, prompt, since, ran=True,
                                session=chosen, earlier=earlier)
            return reply
        if data is not None:
            return self.read(data, r, carry, chosen)
        if r.returncode != 0:
            # some failures say nothing on stderr and everything on stdout, and
            # i was throwing that away and reporting an empty error
            detail = (r.stderr.strip() or r.stdout.strip())[:200]
            reply = Reply("", detail=detail or ("exit " + str(r.returncode)),
                          killed=r.killed)
            if stdin is not None:
                self.unanswered(reply, prompt, since, ran=False,
                                session=chosen, earlier=(carry or {}).get("from"))
                # the cli writes the prompt to the transcript before its
                # request, so no transcript and nothing printed is no request;
                # a transcript with no usage in it may be a request cut short
                if reply.metered is None and not (r.stdout or "").strip() \
                        and no_transcript(prompt, since, chosen):
                    no_work(reply)
            return reply
        if stdin is not None:
            first = next((l.strip() for l in (r.stdout or "").splitlines()
                          if l.strip()), "")
            reply = Reply("", detail="the cli exited 0 and printed no result"
                          " object" + (": " + first[:160] if first else ""),
                          retryable=False, killed=r.killed)
            return self.unanswered(reply, prompt, since, ran=bool(first),
                                   session=chosen,
                                   earlier=(carry or {}).get("from"))
        return Reply(r.stdout, killed=r.killed)

    def ended(self, text, r, prompt, since, chosen, earlier):
        """-> the reply of a go that was ended after its transcript held the
        model's final message, the cli still open: that message is its
        answer, and what it used is read back from the transcript."""
        reply = Reply(text, killed=r.killed, session=chosen)
        self.unanswered(reply, prompt, since, ran=True, session=chosen,
                        earlier=earlier)
        n = r.killed
        reply.ended = "the session was ended after its reply" + (
            "" if n is None else ", " + str(n) + " process"
            + ("" if n == 1 else "es") + " still running")
        return reply

    def unanswered(self, reply, prompt, since, ran, session=None,
                   earlier=None):
        """fills in what a go the cli never answered for used: read back from
        its transcript, by the id it was given when it had one, else, when it
        is known to have run, estimated from the prompt."""
        found = read_session(session, earlier) if session \
            else read_back(prompt, since)
        if found is not None:
            reply.usage, reply.models, reply.model, reply.session = found
            reply.metered = "transcript"
        elif ran:
            from agentweft.guardrails.budget import CHARS_PER_TOKEN

            reply.metered = "estimate"
            reply.guess = len(prompt) // CHARS_PER_TOKEN
        return reply

    def read(self, data, r, carry=None, chosen=None):
        kept = None
        # before carried_on drops num_turns: a 0 is no turn whether it counts
        # the call or the session, and usage is the call's own
        alone = no_model_ran(data)
        if carry is not None:
            if chosen:
                kept = {"usage": data.get("usage"),
                        "models": data.get("modelUsage"),
                        "cost": data.get("total_cost_usd")}
            if carry.get("from"):
                data = carried_on(data, carry)
        models = data.get("modelUsage")
        cost = data.get("total_cost_usd")
        turns = data.get("num_turns")
        said = dict(usage=Usage.of(data.get("usage")),
                    turns=turns if isinstance(turns, int)
                    and not isinstance(turns, bool) else None,
                    cost=cost if isinstance(cost, (int, float)) else None,
                    session=data.get("session_id") or chosen,
                    kept=kept,
                    model=", ".join(sorted(models)) if isinstance(models, dict)
                    and models else None,
                    models=per_model(models, data.get("usage")),
                    killed=r.killed)
        text = data.get("result")
        if data.get("subtype") == "error_max_turns":
            return Reply("", detail="error_max_turns: still calling tools at"
                         " --max-turns " + str(self.turns) + ", the runaway"
                         " guard (max_turns)",
                         retryable=False, **said)
        if data.get("is_error") or r.returncode != 0:
            why = text if isinstance(text, str) and text.strip() else \
                (data.get("subtype") or "error")
            if r.returncode != 0:
                why = why + " (exit " + str(r.returncode) + ")"
            outage = limit(data, why)
            return Reply("", detail=why[:200], outage=outage,
                         retryable=False if outage
                         else again(data.get("api_error_status")), **said)
        cut = CUT.get(data.get("stop_reason"))
        if cut:
            return Reply("", detail=cut, retryable=False, **said)
        if not isinstance(text, str) or not text:
            return Reply("", detail="an empty answer", **said)
        if alone:
            first = next((l.strip() for l in text.splitlines() if l.strip()),
                         "")
            return Reply("", detail="the cli answered without the model (0"
                         " turns, 0 output tokens): " + first[:160],
                         retryable=False, blocked=True, **said)
        return Reply(text, **said)

    def check(self):
        """-> (ok, detail). for `claude`: its version against the floor, whether
        it is logged in, and the model a step would ask for. nothing here
        makes a model call."""
        from .launcher import Unlaunchable

        cmd = self.command
        try:
            found = self.plan()
        except Unlaunchable as e:
            return False, str(e)
        if found is None:
            return False, cmd + " is not on PATH"
        if not is_claude(cmd):
            return True, cmd
        v = self.version()
        if v is None:
            return False, "could not read " + cmd + " --version: " \
                + self.version_said[:80]
        ok, said = True, [cmd + " " + dotted(v)]
        if v < FLOOR:
            ok = False
            said.append("below " + dotted(FLOOR) + ", so a step with tools is "
                        "refused")
        status = self.auth_status()
        logged, how = self.login(status)
        ok = ok and logged
        said.append(how)
        said.append(model_said(self.asks_for()))
        said.append(effort_said(self, "the cli's default"))
        from . import preflight

        for line in preflight.extra(self, method_of(status)):
            ok = ok and line.level != preflight.FAIL
            said.append(line.text if line.level == preflight.OK
                        else line.level + ": " + line.text)
        return ok, ", ".join(said)

    def login(self, status=None):
        """-> (logged in, what to say), from `status` (`auth_status`), asked
        when not handed. the account itself is never repeated."""
        code, method, why = status or self.auth_status()
        if why:
            return False, why
        if code != 0:
            return False, "not logged in"
        return True, "logged in" + (" (" + method + ")" if method else "")

    def auth_status(self):
        """-> (exit code, authMethod or None, why it could not be asked or
        ""), from `claude auth status --json` started in an empty folder of
        its own, outside the place, with the environment a step gets: the
        subcommand takes no `--setting-sources`, so in the place it would
        read the place's settings (an `apiKeyHelper` there), which the step
        it vouches for never loads. of what it prints, only `authMethod` is
        kept: the rest names the account."""
        import tempfile

        from .connectors import NoKey
        from .launcher import Unlaunchable

        try:
            argv, _ = self.launched([self.command, "auth", "status",
                                     "--json"])
            with tempfile.TemporaryDirectory(prefix="agentweft-auth-") as away:
                r = self.aside(argv, cwd=away)
        except (NoKey, Unlaunchable) as e:
            return None, None, str(e)
        except (OSError, subprocess.TimeoutExpired) as e:
            return None, None, "could not ask whether it is logged in: " \
                + str(e)
        try:
            data = json.loads(r.stdout)
        except ValueError:
            data = None
        method = data.get("authMethod") if isinstance(data, dict) else None
        return r.returncode, method.strip()[:40] if isinstance(method, str) \
            and method.strip() else None, ""

    def read_auth(self):
        if not is_claude(self.command):
            return None
        return method_of(self.auth_status())
