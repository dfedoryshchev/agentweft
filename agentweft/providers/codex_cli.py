"""OpenAI's Codex CLI, run non-interactively: `codex exec --json`, the
prompt on stdin, its JSONL events read for the final message and the usage.

every flag, event and config key here is the one Codex's own source names
(`codex-rs/exec/src/cli.rs`, `exec_events.rs`, `utils/cli`). a step's grant
reaches Codex as its sandbox and its web search, the only fences Codex has:
it always has a shell, so a step that may write and has no shell granted is
refused before any call. a call loads no `config.toml` of the operator's
(`--ignore-user-config`), keeps no session (`--ephemeral`), and approves
nothing (`approval_policy=never`; `codex exec` rejects every request for
approval anyway).
"""
import json
import os
import re
import subprocess
import threading

from .base import (Provider, Reply, Usage, count, effort_said, model_for,
                   model_said, no_work, register, unsent)

HOME = "https://api.openai.com/v1"
# the login is the operator's ChatGPT sign-in, whose calls go to chatgpt.com;
# a key's go to api.openai.com
LOGIN_HOST = "chatgpt.com"
KEY_HOST = "api.openai.com"
KEY_VAR = "CODEX_API_KEY"
HOME_VAR = "CODEX_HOME"
OSS_URL_VAR = "CODEX_OSS_BASE_URL"
# what Codex reads a credential or a route from beside its own login: none of
# these reaches a step on a connector unless its route hands it
CREDENTIALS = (KEY_VAR, "OPENAI_API_KEY", "CODEX_ACCESS_TOKEN",
               "OPENAI_BASE_URL", OSS_URL_VAR, "CODEX_OSS_PORT", HOME_VAR)
OWN = ("CODEX_", "OPENAI_")
LOCAL_PROVIDER = "ollama"
READ_ONLY = "read-only"
WRITES = "workspace-write"
ACTS = ("write", "edit")
REROUTED = re.compile(r"^model rerouted: (\S+) -> (\S+)")
RESETS = re.compile(r"try again at (.+?)\.?\s*$")
# Codex's own words for an account limit that `errors` does not know
LIMITS = ("out of credits", "spend cap", "usage limit", "quota exceeded")
# Codex's reason for a reply the server's content filter stopped: the same
# input is stopped again, so no go is retried
FILTERED = "reason: content_filter"
NO_LOCAL_MODEL = ("{} asks no model on its local endpoint, and codex would"
                  " fall back to its own local default, gpt-oss:20b, and pull"
                  " it: map a model under models: on the connector, or ask"
                  " for a tier or a model with --model-for <role>=<model>")
LOGIN_METHODS = (("Logged in using ChatGPT", "chatgpt"),
                 ("API key configured", "api_key"),
                 ("Logged in using access token", "access_token"),
                 ("Logged in using personal access token", "access_token"))
SHELL_HELD = ("not granted, and codex has one anyway: it runs commands inside"
              " its {} sandbox")
NO_SHELL = ("codex-cli always has a shell, and a step it may write in runs"
            " it with the workspace writable: a grant of {} without shell"
            " cannot be held. grant shell too, or run the step on claude-cli")


def is_codex(command):
    stem = os.path.splitext(os.path.basename(str(command).replace(
        "\\", "/")))[0]
    return stem.lower() == "codex"


def parsed(stdout):
    """-> the json events of `codex exec --json`, one per line; a line that
    is not a json object is left out."""
    out = []
    # on the newline alone: a json string may hold any other line break as it is
    for raw in (stdout or "").split("\n"):
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        if isinstance(data, dict) and isinstance(data.get("type"), str):
            out.append(data)
    return out


def short(text, most):
    """-> the first `most` characters of codex's words, a key taken out
    first: one cut in two by the limit is no longer found by its value."""
    from agentweft.guardrails import redact

    return redact.redact(text)[:most]


def ended(stdout):
    """whether the events so far hold the turn's end."""
    return any(e["type"] in ("turn.completed", "turn.failed")
               for e in parsed(stdout))


def usage_of(raw):
    """-> Usage of a `turn.completed` usage block, None for none. Codex's
    `input_tokens` holds the cached input, so the cached share is a cache
    read inside the input total, never added to it; the block as sent is
    kept under `wire`."""
    if not isinstance(raw, dict):
        return None
    total = count(raw.get("input_tokens"))
    read = min(count(raw.get("cached_input_tokens")), total)
    written = min(count(raw.get("cache_write_input_tokens")), total - read)
    block = {"input_tokens": total - read - written,
             "cache_read_input_tokens": read,
             "cache_creation_input_tokens": written,
             "output_tokens": count(raw.get("output_tokens")),
             "wire": dict(raw)}
    reasoning = raw.get("reasoning_output_tokens")
    if isinstance(reasoning, int) and not isinstance(reasoning, bool):
        block["output_tokens_details"] = {"thinking_tokens": reasoning}
    return Usage(block)


def limit_of(message):
    """-> when an account limit Codex reported resets ("unknown" when it
    did not say), None when `message` is no such limit."""
    from agentweft.runner import errors

    low = (message or "").lower()
    if not any(w in low for w in LIMITS) and \
            errors.classify(message) is not errors.Outage:
        return None
    said = RESETS.search(message or "")
    return said.group(1).strip() if said else "unknown"


def method_of(text):
    for words, method in LOGIN_METHODS:
        if words in (text or ""):
            return method
    return None


@register
class CodexCli(Provider):
    """the codex program, one `codex exec` a call."""

    name = "codex"
    adapter = "codex-cli"
    wire = "codex-cli"
    kind = "runner"
    plain = "Codex"
    binary = "codex"
    transport_kind = "process"
    reads_place = True
    needs_model = False
    home = HOME
    endpoints = ("openai", "local")
    auth_kinds = ("login", "key", "none")
    first_party = (LOGIN_HOST, KEY_HOST)
    schemes = ("bearer",)
    model_routes = (("openai", "OpenAI"),
                    ("local", "a local Ollama server, through Codex's own"
                              " local route", "http://localhost:11434/v1"))
    # no floor is held: a codex that lacks a flag a step carries refuses the
    # call itself, before any model is asked
    floor = None
    seen_version = None
    version_said = ""
    launch_plan = None

    @classmethod
    def capabilities(cls):
        return {"edits_files": True, "grants": "enforced", "sessions": "none",
                "effort": True, "usage": "reported", "cost": "unknown",
                "served_model": "none"}

    def __init__(self, **opts):
        Provider.__init__(self, **opts)
        self.made = set()
        self.lock = threading.Lock()

    @property
    def command(self):
        return self.opts.get("command", "codex")

    def hands_to(self, command):
        return isinstance(command, str) and is_codex(command)

    def asks_for(self):
        return model_for(self.opts) or None

    def chooses_model(self):
        return True

    def chooses_effort(self):
        return True

    def plan(self):
        from . import launcher

        if self.launch_plan is None:
            self.launch_plan = launcher.plan(
                self.command, self.where, self.opts.get("binary")) or False
        return self.launch_plan or None

    def located(self):
        from . import launcher

        try:
            found = self.plan()
        except launcher.Unlaunchable:
            return launcher.located(self.command, self.where,
                                    self.opts.get("binary"))
        return found.path if found else None

    def launched(self, argv):
        from . import launcher

        found = self.plan()
        if found is None:
            raise launcher.Unlaunchable(self.command + " is not on PATH")
        return launcher.argv_of(found, list(argv[1:]))

    def sandbox(self):
        """-> (the sandbox mode, the web search mode) a step's grant runs
        in: a step that writes runs with the workspace writable, every other
        one read-only, and the web is searched only when granted."""
        grant = self.grant
        if grant is None:
            return WRITES, "live"
        mode = WRITES if any(w in grant for w in ACTS) else READ_ONLY
        return mode, "live" if "browser" in grant else "disabled"

    def grant_refused(self):
        grant = self.grant
        if grant is None or "shell" in grant:
            return ""
        acting = [w for w in ACTS if w in grant]
        if not acting:
            return ""
        return NO_SHELL.format(" and ".join(acting))

    def refuses(self):
        return Provider.refuses(self) or self.grant_refused() or \
            self.model_refused()

    def model_refused(self):
        if self.local() and not self.asks_for():
            return NO_LOCAL_MODEL.format(self.connector or self.name)
        return ""

    def granted(self):
        """-> what codex holds a step's grant to: its sandbox and its web
        search. a grant with no shell is held only in part, as codex always
        has one, inside that sandbox."""
        if self.grant is None:
            return None
        mode, web = self.sandbox()
        out = {"tools": list(self.grant), "enforced": True,
               "sandbox": mode, "web_search": web,
               "argv": self.argv("")[0][1:],
               "cli_version": ".".join(map(str, self.seen_version))
               if self.seen_version else None,
               "shell_writes": "refused" if mode == READ_ONLY else None}
        if "shell" not in self.grant:
            out["enforced"] = "in part"
            out["shell"] = SHELL_HELD.format(mode)
        return out

    def hooked(self):
        return []

    def local(self):
        return (self.endpoint or {}).get("kind") == "local"

    def argv(self, prompt):
        """-> (argv, stdin): the prompt goes on stdin (`-`), so no command
        line holds it."""
        mode, web = self.sandbox()
        argv = [self.command, "exec", "--json", "--skip-git-repo-check",
                "--ephemeral", "--ignore-user-config", "--sandbox", mode,
                "-c", "approval_policy=never", "-c", "web_search=" + web,
                "-c", "analytics.enabled=false"]
        model = self.asks_for()
        if model:
            argv = argv + ["--model", model]
        effort = self.asks_effort()
        if effort:
            argv = argv + ["-c", "model_reasoning_effort=" + effort]
        if self.local():
            argv = argv + ["--oss", "--local-provider", LOCAL_PROVIDER]
        return argv + ["-"], prompt

    def route(self):
        """-> ({name: value} the route hands the process, the host its calls
        go to)."""
        from . import connectors, egress

        if self.local():
            url = self.endpoint["base_url"]
            return {OSS_URL_VAR: url}, egress.host_of(url)
        if self.auth == connectors.LOGIN:
            return {}, LOGIN_HOST
        return {}, KEY_HOST

    def login_free(self):
        """-> the Codex home a call on a route that takes no login starts
        in: a new one made for that call (`dropped` removes it), so no stored
        login of the operator's is read."""
        import tempfile

        home = tempfile.mkdtemp(prefix="agentweft-codex-")
        with self.lock:
            self.made.add(home)
        return home

    def dropped(self, env):
        """removes the Codex home `login_free` made for the call `env` was
        built for; the operator's own home is never one."""
        import shutil

        home = (env or {}).get(HOME_VAR)
        with self.lock:
            ours = home in self.made
            self.made.discard(home)
        if ours:
            shutil.rmtree(home, ignore_errors=True)

    def child_env(self, keyed=True):
        """-> the environment codex starts with: what any process needs,
        the names the provider's `env` and the operator's list name, and the
        connector's own route and credential (the key only when `keyed`); no
        other key, token or base url the run holds."""
        from . import connectors, egress
        from .cli_provider import BASE, operator_listed

        keep = set(BASE)
        listed = self.opts.get("env") or ()
        keep.update(str(n).upper() for n in (
            [listed] if isinstance(listed, str) else listed))
        keep.update(operator_listed())
        inherit = self.auth == connectors.INHERIT
        out = {k: v for k, v in os.environ.items()
               if k.upper() in keep or (inherit and k.upper().startswith(OWN))}
        if inherit:
            return out
        refused = connectors.command_refused(self)
        if refused:
            raise connectors.NoKey(refused)
        out = {k: v for k, v in out.items() if k.upper() not in CREDENTIALS}
        names, host = self.route()
        if not egress.allowed(self.cleared_as, host):
            raise connectors.NoKey(egress.refusal(
                self.cleared_as, host, self.connector or self.name))
        out.update(names)
        # before the home is made: a refused key hands the caller no
        # environment to drop it by
        if self.auth == connectors.KEY and keyed:
            out[KEY_VAR] = connectors.key_of(self)
        if self.auth == connectors.LOGIN:
            if os.environ.get(HOME_VAR):
                out[HOME_VAR] = os.environ[HOME_VAR]
        else:
            out[HOME_VAR] = self.login_free()
        return out

    def world(self, grant):
        import copy

        s = copy.copy(self)
        s.grant = grant
        env = s.child_env()
        self.dropped(env)
        return ({k: v for k, v in env.items()
                 if k.upper().startswith(OWN)}, {})

    def aside(self, argv):
        """-> (exit, stdout, stderr) of a question to codex that is no model
        call (its version, its login), started outside the place, with no
        key."""
        import tempfile

        from agentweft.runner import tree

        env = self.child_env(keyed=False)
        try:
            if self.transport is not None:
                return self.transport(argv, None, env)
            with tempfile.TemporaryDirectory(prefix="agentweft-codex-") as \
                    away:
                r = tree.ran(argv, subprocess.run, capture_output=True,
                             encoding="utf-8", errors="replace", timeout=30,
                             cwd=away, env=env)
            return r.returncode, r.stdout or "", r.stderr or ""
        finally:
            self.dropped(env)

    def version(self):
        from .cli_provider import version_of
        from .connectors import NoKey
        from .launcher import Unlaunchable

        if self.seen_version is not None or self.version_said:
            return self.seen_version
        try:
            code, out, _ = self.aside(self.launched([self.command,
                                                     "--version"]))
            said = (out or "").strip()
            self.seen_version = version_of(said) if code == 0 else None
            self.version_said = said or ("exit " + str(code))
        except (OSError, subprocess.TimeoutExpired, NoKey, Unlaunchable) as e:
            self.version_said = str(e) or type(e).__name__
        return self.seen_version

    def read_auth(self):
        """-> how `codex login status` says codex logs in, None when it says
        it does not or cannot be asked. it prints to stderr, and only the
        method is kept: the rest names the account or a key's ends."""
        from .connectors import NoKey
        from .launcher import Unlaunchable

        try:
            code, out, err = self.aside(self.launched(
                [self.command, "login", "status"]))
        except (OSError, subprocess.TimeoutExpired, NoKey, Unlaunchable):
            return None
        if code != 0:
            return None
        return method_of((err or "") + "\n" + (out or ""))

    def method_refused(self):
        """-> why a login step may not start: `codex login status` says the
        stored login is not a ChatGPT sign-in. a key step hands its key as
        CODEX_API_KEY, which `codex exec` ranks above any stored login."""
        from . import connectors

        if self.auth != connectors.LOGIN or not is_codex(self.command):
            return ""
        if self.auth_method == "chatgpt":
            return ""
        return ((self.connector or self.name) + " has auth: {kind: login},"
                " and `codex login status` says "
                + (self.auth_method or "it is not logged in")
                + ": sign in with `codex login`, or pick a connector with"
                " auth: {kind: key}")

    def settings_route(self):
        return [], []

    def ask(self, prompt, timeout=None):
        from . import launcher
        from .connectors import NoKey

        refused = self.refuses()
        if refused:
            return unsent(refused)
        try:
            env = self.child_env()
        except NoKey as e:
            return unsent(str(e))
        try:
            reply = self.asked(env, prompt, timeout)
            reply.endpoint = (self.endpoint or {}).get("kind")
            return reply
        finally:
            self.dropped(env)

    def asked(self, env, prompt, timeout):
        from . import launcher

        argv, stdin = self.argv(prompt)
        try:
            argv = self.launched(argv)
        except launcher.Unlaunchable as e:
            return unsent(str(e))
        try:
            if self.transport is not None:
                from agentweft.runner.tree import Ran

                code, out, err = self.transport(argv, stdin, env)
                r = Ran(code, out, err, None)
            else:
                from .cli_provider import call

                r = call(argv, stdin=stdin,
                         cwd=str(self.where) if self.where else None,
                         timeout=timeout, done=ended, env=env)
        except FileNotFoundError:
            return unsent(argv[0] + " is not on PATH")
        except OSError as e:
            return unsent((argv[0] + ": " + str(e))[:200])
        if r.timed_out:
            return Reply("", detail="timed out after " + str(timeout) + "s",
                         retryable=True, killed=r.killed)
        return self.read(parsed(r.stdout), r)

    def read(self, found, r):
        usage = model = None
        text = None
        failed = warned = None
        for event in found:
            kind = event["type"]
            item = event.get("item") if isinstance(event.get("item"),
                                                   dict) else {}
            if kind == "item.completed" and item.get("type") == \
                    "agent_message" and isinstance(item.get("text"), str):
                text = item["text"]
            elif kind == "item.completed" and item.get("type") == "error":
                moved = REROUTED.match(str(item.get("message") or ""))
                if moved:
                    model = moved.group(2)
            elif kind == "turn.completed":
                usage = usage_of(event.get("usage"))
            elif kind == "turn.failed":
                said = event.get("error")
                said = said.get("message") if isinstance(said, dict) \
                    else said if isinstance(said, str) else None
                failed = str(said or "turn failed")
            elif kind == "error" and warned is None:
                warned = str(event.get("message") or "error")
        done = any(e["type"] == "turn.completed" for e in found)
        if failed is None and not done:
            failed = warned
        got = dict(usage=usage, model=model, killed=r.killed)
        if failed is not None:
            outage = limit_of(failed)
            final = outage or FILTERED in failed
            return Reply("", detail=short(failed, 200), outage=outage,
                         retryable=False if final else None, **got)
        if not done:
            lines = [l.strip() for l in (r.stderr or "").splitlines()
                     if l.strip()]
            said = next((l for l in lines if not l.startswith("WARNING:")),
                        " ".join(lines)) or next(
                (l.strip() for l in (r.stdout or "").splitlines()
                 if l.strip()), "")
            reply = Reply("", detail=("codex exited " + str(r.returncode)
                                      + " with no completed turn"
                                      + (": " + short(said, 160)
                                         if said else "")),
                          retryable=False, **got)
            return no_work(reply) if not found else reply
        if not text:
            return Reply("", detail="an empty answer: the turn completed with"
                         " no agent message", **got)
        return Reply(text, **got)

    def served(self, reply, records=None):
        """the model codex said it rerouted the call to; codex's events name
        no answering model otherwise."""
        from . import served as judge

        if not reply.model:
            return None
        asked = self.asks_for()
        return judge.judged([(asked, reply.model)], asked, self.models,
                            fell=True)

    def check(self):
        from . import connectors, preflight
        from .launcher import Unlaunchable

        try:
            found = self.plan()
        except Unlaunchable as e:
            return False, str(e)
        if found is None:
            return False, self.command + " is not on PATH"
        keyless = connectors.key_refused(self)
        if keyless:
            return False, keyless
        v = self.version()
        if v is None:
            return False, ("could not read " + self.command + " --version: "
                           + self.version_said[:80])
        ok, said = True, [self.command + " " + ".".join(map(str, v))]
        if self.auth == connectors.LOGIN:
            self.auth_method = self.read_auth()
            why = self.method_refused()
            ok = ok and not why
            said.append(why or "logged in (chatgpt)")
        said.append(model_said(self.asks_for(), "model codex's default"))
        said.append(effort_said(self, "codex's default"))
        for line in preflight.extra(self, self.auth_method):
            ok = ok and line.level != preflight.FAIL
            said.append(line.text if line.level == preflight.OK
                        else line.level + ": " + line.text)
        return ok, ", ".join(said)
