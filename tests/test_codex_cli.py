"""the codex-cli adapter: OpenAI's Codex CLI run as `codex exec --json`, its
JSONL events read for the final message and the usage. every flag, event
name and config key is the one Codex's own source names; the event lines
played back are recorded-shape, derived from that source, and no codex is
started."""
import json
from pathlib import Path

import pytest
import yaml

from agentweft import providers
from agentweft.conformance import checks
from agentweft.providers import base, codex_cli, connectors

KEY = "decoy-codex-key-000000000000000000001"
APOS = chr(0x2019)


def line(**event):
    return json.dumps(event)


def events(text="ok", usage=None, extra=()):
    usage = usage or {"input_tokens": 30, "cached_input_tokens": 10,
                      "cache_write_input_tokens": 0, "output_tokens": 4,
                      "reasoning_output_tokens": 2}
    rows = [line(type="thread.started",
                 thread_id="00000000-0000-4000-8000-000000000001"),
            line(type="turn.started")]
    rows += list(extra)
    rows += [line(type="item.completed", item={
                 "id": "item_1", "type": "agent_message", "text": text}),
             line(type="turn.completed", usage=usage)]
    return "\n".join(rows) + "\n"


class Codex(object):
    def __init__(self, exit=0, stdout=None, stderr=""):
        self.exit, self.stderr = exit, stderr
        self.stdout = events() if stdout is None else stdout
        self.calls = []

    def __call__(self, argv, stdin, env):
        self.calls.append({"argv": list(argv), "stdin": stdin,
                           "env": dict(env or {})})
        return self.exit, self.stdout, self.stderr

    def argv(self):
        return self.calls[-1]["argv"]

    def env(self):
        return self.calls[-1]["env"]


OPENAI_KEY = {"adapter": "codex-cli", "endpoint": {"kind": "openai"},
              "auth": {"kind": "key"}}
OPENAI_LOGIN = {"adapter": "codex-cli", "endpoint": {"kind": "openai"},
                "auth": {"kind": "login"}}
LOCAL = {"adapter": "codex-cli",
         "endpoint": {"kind": "local", "base_url": "http://127.0.0.1:11434/v1"},
         "auth": {"kind": "none"}}


def build(tmp_path, monkeypatch, block, grant=None, tier="standard"):
    key = tmp_path / "keys" / "codex.txt"
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text(KEY, encoding="utf-8")
    block = json.loads(json.dumps(block))
    if block["auth"]["kind"] == "key":
        block["auth"]["file"] = str(key)
    program = tmp_path / "bin" / "codex"
    program.parent.mkdir(parents=True, exist_ok=True)
    program.write_text("", encoding="utf-8")
    block["binary"] = str(program)
    block.setdefault("models", {"standard": {"model": "gpt-test-1"}})
    path = tmp_path / "operator" / "connectors.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"version": 1, "connectors": {
        "cx": block}}), encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))
    place = tmp_path / "place"
    place.mkdir(exist_ok=True)
    return providers.build("cx", tier=tier, where=str(place), grant=grant)


def ask(tmp_path, monkeypatch, block=OPENAI_KEY, grant=None, codex=None,
        effort=None):
    p = build(tmp_path, monkeypatch, block, grant)
    codex = codex or Codex()
    p.transport = codex
    if effort:
        p.going = effort
    return p, codex, p.ask("go and look", timeout=60)


def pair(argv, flag):
    return [argv[i + 1] for i, a in enumerate(argv[:-1]) if a == flag]


def test_a_step_runs_codex_exec_with_its_prompt_on_stdin(tmp_path,
                                                         monkeypatch):
    p, codex, reply = ask(tmp_path, monkeypatch)
    argv = codex.argv()
    assert argv[1] == "exec" and argv[-1] == "-"
    for flag in ("--json", "--skip-git-repo-check", "--ephemeral",
                 "--ignore-user-config"):
        assert flag in argv
    assert pair(argv, "--model") == ["gpt-test-1"]
    assert "approval_policy=never" in pair(argv, "-c")
    assert codex.calls[-1]["stdin"] == "go and look"
    assert "go and look" not in " ".join(argv)
    assert reply.text == "ok"


def test_the_usage_holds_the_cached_input_inside_the_input(tmp_path,
                                                           monkeypatch):
    _, _, reply = ask(tmp_path, monkeypatch)
    u = reply.usage
    assert (u.input_tokens, u.cache_read_input_tokens, u.output_tokens,
            u.reasoning_output_tokens) == (30, 10, 4, 2)
    assert reply.cost is None and reply.model is None


@pytest.mark.parametrize("grant, sandbox, web", [
    (None, "workspace-write", "live"),
    (["read", "grep"], "read-only", "disabled"),
    (["read", "shell"], "read-only", "disabled"),
    (["read", "edit", "shell"], "workspace-write", "disabled"),
    (["read", "write", "edit", "shell", "browser"], "workspace-write",
     "live"),
    (["read", "browser"], "read-only", "live"),
])
def test_a_grant_reaches_codex_as_its_sandbox_and_web_search(
        tmp_path, monkeypatch, grant, sandbox, web):
    p, codex, reply = ask(tmp_path, monkeypatch, grant=grant)
    assert pair(codex.argv(), "--sandbox") == [sandbox]
    assert "web_search=" + web in pair(codex.argv(), "-c")
    if grant is not None:
        held = p.granted()
        assert held["tools"] == grant
        assert held["sandbox"] == sandbox and held["web_search"] == web
        if "shell" in grant:
            assert held["enforced"] is True and "shell" not in held
        else:
            assert held["enforced"] == "in part"
            assert held["shell"] == codex_cli.SHELL_HELD.format(sandbox)


def test_codex_leaves_no_home_of_its_own_behind(tmp_path, monkeypatch):
    for block in (OPENAI_KEY, LOCAL):
        p, codex, reply = ask(tmp_path, monkeypatch, block)
        home = Path(codex.env()["CODEX_HOME"])
        assert reply.text == "ok"
        assert not home.exists(), home
        p.transport = Codex(stdout="codex-cli 0.9.1\n")
        assert p.version() == (0, 9, 1)
        assert not Path(p.transport.env()["CODEX_HOME"]).exists()


def test_a_key_that_cannot_be_read_leaves_no_home_behind(tmp_path,
                                                         monkeypatch):
    p = build(tmp_path, monkeypatch, OPENAI_KEY)
    p.transport = Codex()
    (tmp_path / "keys" / "codex.txt").unlink()
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(temp))
    with pytest.raises(connectors.NoKey):
        p.child_env()
    assert not p.ask("go and look", timeout=60)
    assert p.transport.calls == []
    assert list(temp.iterdir()) == []


def test_the_version_check_hands_codex_no_key(tmp_path, monkeypatch):
    p = build(tmp_path, monkeypatch, OPENAI_KEY)
    p.transport = Codex(stdout="codex-cli 0.9.1\n")
    assert p.version() == (0, 9, 1)
    env = p.transport.env()
    assert "CODEX_API_KEY" not in env and KEY not in env.values()
    (tmp_path / "keys" / "codex.txt").unlink()
    p = build(tmp_path, monkeypatch, OPENAI_KEY)
    p.transport = Codex(stdout="codex-cli 0.9.1\n")
    assert p.version() == (0, 9, 1)


LONG_FOLDER = "a-folder-with-a-long-name-for-cl" + chr(233) + "s"


def test_the_check_says_a_missing_key_file_whole(tmp_path, monkeypatch):
    build(tmp_path, monkeypatch, OPENAI_KEY)
    missing = tmp_path / LONG_FOLDER / "missing.txt"
    path = tmp_path / "operator" / "connectors.yml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["connectors"]["cx"]["auth"]["file"] = str(missing)
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    p = providers.build("cx", where=str(tmp_path / "place"))
    p.transport = Codex(stdout="codex-cli 0.9.1\n")
    ok, detail = p.check()
    assert not ok
    assert str(missing) in detail
    assert detail.endswith("write the key into it, or pick another connector")


def test_the_check_says_a_codex_inside_the_place_whole(tmp_path, monkeypatch):
    build(tmp_path, monkeypatch, OPENAI_KEY)
    inside = tmp_path / "place" / LONG_FOLDER / "codex"
    inside.parent.mkdir(parents=True)
    inside.write_text("", encoding="utf-8")
    path = tmp_path / "operator" / "connectors.yml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["connectors"]["cx"]["binary"] = str(inside)
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    p = providers.build("cx", where=str(tmp_path / "place"))
    p.transport = Codex(stdout="codex-cli 0.9.1\n")
    ok, detail = p.check()
    assert not ok
    assert detail.endswith("a credential goes only to a codex outside the"
                           " place")


@pytest.mark.parametrize("grant", [["read", "edit"], ["write"],
                                   ["read", "write", "edit"]])
def test_a_grant_that_writes_without_the_shell_is_refused_before_any_call(
        tmp_path, monkeypatch, grant):
    _, codex, reply = ask(tmp_path, monkeypatch, grant=grant)
    assert not reply and "shell" in reply.detail
    assert codex.calls == []


def test_a_key_reaches_codex_under_its_own_name_and_no_stored_login(
        tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "decoy-shell-key-0000000000000001")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "operators-codex"))
    _, codex, _ = ask(tmp_path, monkeypatch)
    env = codex.env()
    assert env["CODEX_API_KEY"] == KEY
    assert "OPENAI_API_KEY" not in env
    assert env["CODEX_HOME"] != str(tmp_path / "operators-codex")


def test_a_login_hands_no_key_and_keeps_the_codex_home(tmp_path,
                                                       monkeypatch):
    monkeypatch.setenv("CODEX_API_KEY", "decoy-shell-key-0000000000000002")
    monkeypatch.setenv("OPENAI_API_KEY", "decoy-shell-key-0000000000000003")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "operators-codex"))
    _, codex, reply = ask(tmp_path, monkeypatch, OPENAI_LOGIN)
    env = codex.env()
    assert "CODEX_API_KEY" not in env and "OPENAI_API_KEY" not in env
    assert env["CODEX_HOME"] == str(tmp_path / "operators-codex")
    assert reply.text == "ok"


def test_a_local_server_is_reached_through_codex_s_oss_route(tmp_path,
                                                             monkeypatch):
    monkeypatch.setenv("CODEX_API_KEY", "decoy-shell-key-0000000000000004")
    _, codex, _ = ask(tmp_path, monkeypatch, LOCAL)
    argv, env = codex.argv(), codex.env()
    assert "--oss" in argv and pair(argv, "--local-provider") == ["ollama"]
    assert env["CODEX_OSS_BASE_URL"] == "http://127.0.0.1:11434/v1"
    assert "CODEX_API_KEY" not in env


def test_an_effort_reaches_codex_as_its_reasoning_effort(tmp_path,
                                                         monkeypatch):
    _, codex, _ = ask(tmp_path, monkeypatch, effort="high")
    assert "model_reasoning_effort=high" in pair(codex.argv(), "-c")


def test_a_model_codex_rerouted_to_is_said(tmp_path, monkeypatch):
    rerouted = line(type="item.completed", item={
        "id": "item_0", "type": "error",
        "message": "model rerouted: gpt-test-1 -> gpt-other-2"
                   " (HighRiskCyberActivity)"})
    p, _, reply = ask(tmp_path, monkeypatch,
                      codex=Codex(stdout=events(extra=[rerouted])))
    assert reply.text == "ok" and reply.model == "gpt-other-2"
    assert [s["kind"] for s in p.served(reply)] == ["provider-fallback"]


def test_with_no_reroute_no_answering_model_is_claimed(tmp_path,
                                                       monkeypatch):
    p, _, reply = ask(tmp_path, monkeypatch)
    assert p.served(reply) is None


@pytest.mark.parametrize("message, resets", [
    ("You" + APOS + "ve hit your usage limit. Visit https://chatgpt.com/settings/"
     "usage to purchase more credits or try again at 3:05 PM.", "3:05 PM"),
    ("You" + APOS + "ve hit your usage limit. Upgrade to Plus to continue using"
     " Codex (https://chatgpt.com/explore/plus), or try again later.",
     "unknown"),
    ("Your workspace is out of credits. Add credits to continue.", None),
    ("You hit your spend cap set in your workspace. Increase your spend cap"
     " to continue.", None)])
def test_an_account_limit_is_an_outage(tmp_path, monkeypatch, message,
                                       resets):
    failed = "\n".join([line(type="thread.started", thread_id="t"),
                        line(type="turn.started"),
                        line(type="error", message=message),
                        line(type="turn.failed", error={"message": message})])
    _, _, reply = ask(tmp_path, monkeypatch,
                      codex=Codex(exit=1, stdout=failed + "\n"))
    assert not reply and reply.outage and reply.retryable is False
    if resets:
        assert reply.outage == resets


def test_a_failed_turn_is_an_error_with_codex_s_words(tmp_path, monkeypatch):
    failed = "\n".join([line(type="thread.started", thread_id="t"),
                        line(type="turn.failed",
                             error={"message": "stream disconnected"})])
    _, _, reply = ask(tmp_path, monkeypatch,
                      codex=Codex(exit=1, stdout=failed + "\n"))
    assert not reply and "stream disconnected" in reply.detail
    assert not reply.outage


@pytest.mark.parametrize("stdout", ["", "ok\n", '{"type": "thread.st'],
                         ids=["nothing", "plain text", "cut off"])
def test_output_with_no_completed_turn_is_never_an_answer(tmp_path,
                                                          monkeypatch,
                                                          stdout):
    _, _, reply = ask(tmp_path, monkeypatch, codex=Codex(stdout=stdout))
    assert not reply


def test_a_completed_turn_with_no_message_is_no_answer(tmp_path,
                                                       monkeypatch):
    rows = "\n".join([line(type="thread.started", thread_id="t"),
                      line(type="turn.completed", usage={
                          "input_tokens": 9, "cached_input_tokens": 0,
                          "output_tokens": 1,
                          "reasoning_output_tokens": 0})])
    _, _, reply = ask(tmp_path, monkeypatch, codex=Codex(stdout=rows))
    assert not reply and reply.usage is not None


def test_a_codex_that_cannot_start_says_so(tmp_path, monkeypatch):
    _, _, reply = ask(tmp_path, monkeypatch, codex=Codex(
        exit=2, stdout="", stderr="error: unexpected argument"
                                  " '--ignore-user-config' found"))
    assert not reply and "--ignore-user-config" in reply.detail


@pytest.mark.parametrize("block, words", [
    (dict(LOCAL, auth={"kind": "login"}), "login"),
    (dict(LOCAL, auth={"kind": "key", "file": "/k"}), "key"),
    (dict(OPENAI_KEY, auth={"kind": "none"}), "none"),
    (dict(OPENAI_KEY, auth={"kind": "cloud-chain", "cloud": "aws"}),
     "cloud-chain"),
    (dict(OPENAI_LOGIN, max_turns=3), "max_turns"),
    (dict(OPENAI_LOGIN, max_tokens=3), "max_tokens"),
    (dict(OPENAI_LOGIN, endpoint={"kind": "gateway",
                                  "base_url": "https://gw.example"}),
     "gateway"),
], ids=["login on local", "key on local", "none on openai", "cloud",
        "max_turns", "max_tokens", "gateway"])
def test_what_codex_cannot_be_routed_by_is_refused_at_load(block, words):
    bad = connectors.check_connector("cx", block)
    assert bad and any(words in b for b in bad), bad


def test_a_binary_may_be_named_for_codex():
    block = dict(OPENAI_LOGIN, binary="~/bin/codex")
    assert connectors.check_connector("cx", block) == []


@pytest.mark.parametrize("said, method", [
    ("Logged in using ChatGPT\n", "chatgpt"),
    ("API key configured - sk-p***abcd\n", "api_key"),
    ("Not logged in\n", None)])
def test_the_login_method_is_read_from_codex_login_status(
        tmp_path, monkeypatch, said, method):
    p = build(tmp_path, monkeypatch, OPENAI_LOGIN)
    p.transport = Codex(exit=0 if method else 1, stdout="", stderr=said)
    assert p.read_auth() == method
    assert p.transport.argv()[1:3] == ["login", "status"]
    p.auth_method = method
    assert bool(connectors.method_refused(p)) == (method != "chatgpt")


def test_the_init_contract_is_declared():
    cls = base.adapters["codex-cli"]
    assert cls.kind == "runner" and cls.plain == "Codex"
    assert cls.wire == "codex-cli"
    assert cls.endpoints == ("openai", "local")
    assert cls.auth_kinds == ("login", "key", "none")
    assert cls.first_party == ("chatgpt.com", "api.openai.com")
    assert [r[0] for r in cls.model_routes] == ["openai", "local"]
    assert all(len(r) in (2, 3) for r in cls.model_routes)
    assert cls.model_routes[1][2] == "http://localhost:11434/v1"


def test_the_conformance_check_passes_at_level_text():
    report = checks.run("codex-cli")
    assert report["passed"], [c["id"] + ": " + c["detail"]
                              for c in report["checks"]
                              if c["result"] != checks.OK]
    assert report["level"] == "text"


def test_a_turn_that_completes_after_codex_retried_is_the_answer(
        tmp_path, monkeypatch):
    retried = line(type="error", message="Reconnecting... 1/5 (exceeded"
                   " retry limit, last status: 429 Too Many Requests)")
    _, _, reply = ask(tmp_path, monkeypatch, codex=Codex(
        stdout=events("The answer is 42.", extra=[retried])))
    assert reply and reply.text == "The answer is 42."
    assert reply.usage is not None


def test_an_exceeded_quota_is_an_account_limit(tmp_path, monkeypatch):
    message = "Quota exceeded. Check your plan and billing details."
    failed = "\n".join([line(type="thread.started", thread_id="t"),
                        line(type="turn.started"),
                        line(type="error", message=message),
                        line(type="turn.failed", error={"message": message})])
    _, _, reply = ask(tmp_path, monkeypatch,
                      codex=Codex(exit=1, stdout=failed + "\n"))
    assert not reply and reply.outage == "unknown"
    assert reply.retryable is False


def test_codex_s_error_is_said_over_its_warning_when_no_turn_ran(
        tmp_path, monkeypatch):
    stderr = ("WARNING: proceeding, even though we could not create PATH"
              " aliases: Cannot create Codex helper binaries because"
              " CODEX_HOME resolves to \"/tmp/agentweft-codex-x\" under the"
              " system temporary directory \"/tmp\".\n\nPulling model"
              " qwen-test...Error: OSS setup failed: OSS setup failed: failed"
              " to start pull: HTTP 404 Not Found\n")
    _, _, reply = ask(tmp_path, monkeypatch, block=LOCAL,
                      codex=Codex(exit=1, stdout="", stderr=stderr))
    assert not reply and "OSS setup failed" in reply.detail


@pytest.mark.parametrize("block", [OPENAI_KEY, LOCAL],
                         ids=["key", "local"])
def test_codex_s_analytics_are_off_so_no_call_leaves_the_route(
        tmp_path, monkeypatch, block):
    _, codex, _ = ask(tmp_path, monkeypatch, block=block)
    assert "analytics.enabled=false" in pair(codex.argv(), "-c")


def test_a_reply_codex_s_content_filter_stopped_is_never_retried(
        tmp_path, monkeypatch):
    fixture = json.loads((Path(checks.FIXTURES) / "codex-cli"
                          / "local-filter.json").read_text(encoding="utf-8"))
    said = fixture["reply"]
    _, _, reply = ask(tmp_path, monkeypatch, block=LOCAL, codex=Codex(
        exit=said["exit"], stdout=said["stdout"], stderr=said["stderr"]))
    assert not reply and "reason: content_filter" in reply.detail
    assert reply.retryable is False and not reply.outage


def test_a_plain_failed_turn_is_left_to_the_runner_to_retry(tmp_path,
                                                            monkeypatch):
    message = ("stream disconnected before completion: error sending"
               " request for url (http://127.0.0.1:11434/v1/responses)")
    failed = "\n".join([line(type="thread.started", thread_id="t"),
                        line(type="turn.started"),
                        line(type="error", message=message),
                        line(type="turn.failed", error={"message": message})])
    _, _, reply = ask(tmp_path, monkeypatch,
                      codex=Codex(exit=1, stdout=failed + "\n"))
    assert not reply and "error sending request" in reply.detail
    assert reply.retryable is None and not reply.outage


def test_a_local_step_that_asks_no_model_is_refused_before_any_call(
        tmp_path, monkeypatch):
    block = dict(LOCAL, models={})
    p = build(tmp_path, monkeypatch, block, tier=None)
    codex = p.transport = Codex()
    reply = p.ask("go and look", timeout=60)
    assert not codex.calls
    assert not reply and reply.retryable is False
    assert "models:" in reply.detail and "--model-for" in reply.detail
    assert "gpt-oss:20b" in reply.detail
    _, codex, reply = ask(tmp_path, monkeypatch, block=LOCAL)
    assert pair(codex.argv(), "--model") == ["gpt-test-1"]
    assert reply.text == "ok"


@pytest.mark.parametrize("error, said", [
    ("the stream was cut off", "the stream was cut off"),
    (["the stream was cut off"], "turn failed"),
    (None, "turn failed"),
])
def test_a_failed_turn_of_any_shape_is_a_failed_go(tmp_path, monkeypatch,
                                                   error, said):
    out = line(type="turn.failed", error=error) + "\n"
    _, _, reply = ask(tmp_path, monkeypatch, codex=Codex(exit=1, stdout=out))
    assert not reply and said in reply.detail


def test_a_line_nested_too_deep_to_read_is_left_out(tmp_path, monkeypatch):
    out = "[" * 200000 + "\n" + events(text="read past it")
    _, _, reply = ask(tmp_path, monkeypatch, codex=Codex(stdout=out))
    assert reply.text == "read past it"
    assert codex_cli.ended(out)


@pytest.mark.parametrize("mark", ["\u2028", "\u2029", "\x85"])
def test_an_answer_holding_a_unicode_line_break_is_read_whole(
        tmp_path, monkeypatch, mark):
    # codex writes the character as it is, not as an escape
    out = events(text="one" + mark + "two").replace(
        json.dumps(mark)[1:-1], mark).replace("\n", "\r\n")
    assert mark in out
    _, _, reply = ask(tmp_path, monkeypatch, codex=Codex(stdout=out))
    assert reply.text == "one" + mark + "two", reply.detail
    assert codex_cli.ended(out)


def test_a_key_codex_quotes_at_the_cut_is_in_no_detail(tmp_path,
                                                       monkeypatch):
    from agentweft.guardrails import redact

    monkeypatch.setattr(redact, "HANDED", set())
    p = build(tmp_path, monkeypatch, OPENAI_KEY)
    key = connectors.key_of(p)
    assert len(key) >= redact.SHORTEST
    failed = line(type="turn.failed", error={
        "message": "y" * 190 + key}) + "\n"
    for codex in (Codex(exit=1, stdout=failed),
                  Codex(exit=1, stdout="", stderr="z" * 150 + key + "\n")):
        _, _, reply = ask(tmp_path, monkeypatch, codex=codex)
        assert not reply and reply.detail
        assert key[:8] not in redact.redact(reply.detail)
