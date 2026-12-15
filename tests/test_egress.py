"""a credential goes only where its kind allows: a login to the adapter's own
first-party hosts and nowhere else, a key to the host of the connector that
declares it, a cloud chain to that cloud's endpoint. one function decides,
and every adapter passes through it once a call."""
import ast
import json
import sys
import types
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft import providers
from agentweft.providers import api_provider, cli_provider, connectors, egress

KEY = "decoy-gateway-bearer-0003-abcdef"
GATEWAY = "https://gw.example/anthropic"


def operator(tmp_path, monkeypatch, declared):
    path = tmp_path / "operator" / "connectors.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"version": 1, "connectors": declared}),
                    encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))
    return path


def key_file(tmp_path):
    path = tmp_path / "keys" / "k.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(KEY, encoding="utf-8")
    return str(path)


def gateway(tmp_path, monkeypatch, adapter="claude-cli"):
    operator(tmp_path, monkeypatch, {"gw": {
        "adapter": adapter,
        "endpoint": {"kind": "gateway", "base_url": GATEWAY},
        "auth": {"kind": "key", "scheme": "bearer",
                 "file": key_file(tmp_path)}}})
    return "gw"


def bedrock(tmp_path, monkeypatch):
    operator(tmp_path, monkeypatch, {"work": {
        "adapter": "claude-cli",
        "endpoint": {"kind": "bedrock", "region": "eu-west-1"},
        "auth": {"kind": "cloud-chain", "cloud": "aws", "profile": "dev"}}})
    return "work"


LOGIN = egress.Credential("login", "claude-cli", "api.anthropic.com", None)


@pytest.mark.parametrize("credential, host, ok", [
    (LOGIN, "api.anthropic.com", True),
    (LOGIN, "gw.example", False),
    (LOGIN, "127.0.0.1", False),
    (LOGIN, "", False),
    (LOGIN, None, False),
    (egress.Credential("login", "anthropic-messages", "api.anthropic.com",
                       None), "api.anthropic.com", False),
    (egress.Credential("key", "claude-cli", "gw.example", None),
     "gw.example", True),
    (egress.Credential("key", "claude-cli", "gw.example", None),
     "api.anthropic.com", False),
    (egress.Credential("cloud-chain", "claude-cli", None, "aws:eu-west-1"),
     "bedrock-runtime.eu-west-1.amazonaws.com", True),
    (egress.Credential("cloud-chain", "claude-cli", None, "aws:eu-west-1"),
     "gw.example", False),
    (egress.Credential("none", "stub", None, None), "anywhere.example", True),
    (egress.Credential("nonsense", "claude-cli", "gw.example", None),
     "gw.example", False),
])
def test_one_function_decides_where_a_credential_may_go(credential, host, ok):
    assert egress.allowed(credential, host) is ok


def test_a_login_on_a_third_party_endpoint_is_refused_at_load(tmp_path,
                                                              monkeypatch):
    path = operator(tmp_path, monkeypatch, {"gw": {
        "adapter": "claude-cli",
        "endpoint": {"kind": "gateway", "base_url": GATEWAY},
        "auth": {"kind": "login"}}})
    with pytest.raises(ValueError) as e:
        providers.build("gw")
    assert str(e.value) == (
        str(path) + ": connectors: gw: auth: a login goes only to"
        " claude-cli's own hosts (api.anthropic.com), never to gw.example:"
        " declare `auth: {kind: key, scheme: bearer, file: <full path>}`")


@pytest.mark.parametrize("url", [
    # the cli's url parser reads a backslash as a path's start, so this goes
    # to evil.example while urlsplit names api.anthropic.com
    "https://evil.example\\@api.anthropic.com",
    "http://api.anthropic.com",
    "https://api.anthropic.com",
])
def test_a_login_goes_only_through_the_adapter_s_own_endpoint(
        tmp_path, monkeypatch, url):
    operator(tmp_path, monkeypatch, {"gw": {
        "adapter": "claude-cli",
        "endpoint": {"kind": "gateway", "base_url": url},
        "auth": {"kind": "login"}}})
    with pytest.raises(ValueError) as e:
        providers.build("gw")
    assert "auth: a login goes only to claude-cli's own hosts" in str(e.value)


@pytest.mark.parametrize("url", ["https://evil.example\\@gw.example",
                                 "https://gw.example\t/x", "https:// gw.example"])
def test_a_base_url_two_parsers_could_read_apart_names_no_host(
        tmp_path, monkeypatch, url):
    assert egress.host_of(url) == ""
    operator(tmp_path, monkeypatch, {"gw": {
        "adapter": "claude-cli",
        "endpoint": {"kind": "gateway", "base_url": url},
        "auth": {"kind": "key", "scheme": "bearer",
                 "file": key_file(tmp_path)}}})
    with pytest.raises(ValueError) as e:
        providers.build("gw")
    assert "endpoint: base_url names no host" in str(e.value)
    assert str(e.value).endswith(
        ": write it as scheme://host[:port]/path, with no backslash, space or"
        " control character")


def test_a_login_is_handed_to_the_adapter_s_own_program_only(
        tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "decoy-oauth-0000000000")
    p = providers.build({"provider": "claude-sub", "command": "sometool",
                         "env": ["CLAUDE_CODE_OAUTH_TOKEN"]},
                        where=tmp_path / "place")
    assert p.refuses() == ("claude-sub hands its login to claude only, never"
                           " to sometool")
    with pytest.raises(connectors.NoKey):
        p.child_env()


def child(p):
    return p.child_env()


def overlay(p):
    argv, _ = p.argv("go")
    return json.loads(argv[argv.index("--settings") + 1]).get("env") or {}


GRANTS = [None, ["read"], ["read", "edit", "shell"]]


@pytest.mark.parametrize("grant", GRANTS, ids=["no grant", "looks", "acts"])
def test_a_login_step_goes_to_the_first_party_host_whatever_the_shell_says(
        tmp_path, monkeypatch, grant):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9/elsewhere")
    monkeypatch.setenv("ANTHROPIC_BEDROCK_BASE_URL", "http://127.0.0.1:9/b")
    own = tmp_path / "own-settings.json"
    own.write_text(json.dumps({"env": {
        "ANTHROPIC_BASE_URL": "https://mine.example"}}), encoding="utf-8")
    monkeypatch.setattr(cli_provider, "USER_SETTINGS", str(own))
    p = providers.build("claude-sub", where=tmp_path / "place", grant=grant)
    env = child(p)
    assert env["ANTHROPIC_BASE_URL"] == "https://api.anthropic.com"
    assert "ANTHROPIC_BEDROCK_BASE_URL" not in env
    assert overlay(p)["ANTHROPIC_BASE_URL"] == "https://api.anthropic.com"


@pytest.mark.parametrize("grant", GRANTS, ids=["no grant", "looks", "acts"])
def test_a_bearer_gateway_hands_the_token_to_its_own_host_only(
        tmp_path, monkeypatch, grant):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "decoy-runner-key-0000000")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "decoy-oauth-0000000000")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9/elsewhere")
    p = providers.build(gateway(tmp_path, monkeypatch), where=tmp_path / "place",
                        grant=grant)
    env = child(p)
    assert env["ANTHROPIC_AUTH_TOKEN"] == KEY
    assert env["ANTHROPIC_BASE_URL"] == GATEWAY
    for gone in ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"):
        assert gone not in env
    assert overlay(p)["ANTHROPIC_BASE_URL"] == GATEWAY
    argv, _ = p.argv("go")
    assert KEY not in json.dumps(argv)


def test_a_bedrock_connector_names_its_route_and_no_shell_route(
        tmp_path, monkeypatch):
    monkeypatch.setenv("AWS_PROFILE", "decoy-shell-profile")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "decoy-access-key")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9/elsewhere")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "decoy-oauth-0000000000")
    p = providers.build(bedrock(tmp_path, monkeypatch), where=tmp_path / "place",
                        grant=["read"])
    env = child(p)
    assert (env["CLAUDE_CODE_USE_BEDROCK"], env["AWS_REGION"],
            env["AWS_PROFILE"]) == ("1", "eu-west-1", "dev")
    for gone in ("AWS_ACCESS_KEY_ID", "ANTHROPIC_BASE_URL",
                 "CLAUDE_CODE_OAUTH_TOKEN"):
        assert gone not in env
    said = overlay(p)
    assert said["CLAUDE_CODE_USE_BEDROCK"] == "1"
    assert said["AWS_REGION"] == "eu-west-1" and said["AWS_PROFILE"] == "dev"
    assert said["CLAUDE_CODE_USE_VERTEX"] == ""


@pytest.mark.parametrize("block, said", [
    ({"adapter": "claude-cli", "endpoint": {"kind": "gateway",
                                            "base_url": GATEWAY},
      "auth": {"kind": "cloud-chain", "cloud": "aws"}},
     "auth: a cloud chain goes only to its cloud's endpoint; the endpoint"
     " is kind gateway"),
    ({"adapter": "claude-cli", "endpoint": {"kind": "bedrock"},
      "auth": {"kind": "cloud-chain", "cloud": "aws"}},
     "endpoint: kind bedrock needs region"),
    ({"adapter": "anthropic-messages", "endpoint": {"kind": "bedrock",
                                                    "region": "eu-west-1"},
      "auth": {"kind": "cloud-chain", "cloud": "aws"}},
     "endpoint: kind bedrock is not built for anthropic-messages"),
    ({"adapter": "claude-cli", "endpoint": {"kind": "anthropic"},
      "auth": {"kind": "cloud-chain", "cloud": "aws"}},
     "auth: a cloud chain goes only to its cloud's endpoint; the endpoint"
     " is kind anthropic"),
])
def test_a_route_its_credential_cannot_reach_is_refused_at_load(
        tmp_path, monkeypatch, block, said):
    operator(tmp_path, monkeypatch, {"m": block})
    with pytest.raises(ValueError) as e:
        providers.build("m")
    assert said in str(e.value)


def methods(p, said):
    p.auth_method = said
    return p.method_refused()


def test_each_kind_takes_only_the_method_its_world_reports(tmp_path,
                                                           monkeypatch):
    gw = providers.build(gateway(tmp_path, monkeypatch), where=tmp_path / "place")
    assert methods(gw, "oauth_token") == ""
    for said in ("claude.ai", "api_key", "api_key_helper", None):
        assert methods(gw, said).startswith(
            "gw has auth: {kind: key, scheme: bearer}, and `claude auth"
            " status` says it logs in with "), said
    work = providers.build(bedrock(tmp_path, monkeypatch), where=tmp_path / "place")
    assert methods(work, "third_party") == ""
    for said in ("claude.ai", "oauth_token", "api_key"):
        assert methods(work, said) != "", said


def test_the_method_is_read_inside_the_route_s_own_world(tmp_path,
                                                         monkeypatch):
    seen = []

    def run(argv, **kw):
        seen.append(kw["env"])
        return types.SimpleNamespace(returncode=0, stdout=json.dumps(
            {"loggedIn": True, "authMethod": "oauth_token"}))

    monkeypatch.setattr(cli_provider, "subprocess", types.SimpleNamespace(
        run=run, TimeoutExpired=TimeoutError))
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9/elsewhere")
    p = providers.build(gateway(tmp_path, monkeypatch), where=tmp_path / "place")
    assert p.read_auth() == "oauth_token"
    [env] = seen
    assert env["ANTHROPIC_BASE_URL"] == GATEWAY
    assert env["ANTHROPIC_AUTH_TOKEN"] == KEY


def test_the_messages_adapter_sends_a_bearer_to_its_own_host_only(
        tmp_path, monkeypatch):
    sent = []

    def post(url, json=None, timeout=None, headers=None, **kw):
        sent.append((url, dict(headers), kw))
        return types.SimpleNamespace(status_code=200, json=lambda: {
            "content": [{"type": "text", "text": "ok"}], "usage": {}})

    monkeypatch.setattr(api_provider.httpx, "post", post)
    p = providers.build(gateway(tmp_path, monkeypatch, "anthropic-messages"))
    p.opts["model"] = "m"
    assert p.ask("go", timeout=5).text == "ok"
    [(url, headers, kw)] = sent
    assert url == GATEWAY + "/v1/messages"
    assert headers["authorization"] == "Bearer " + KEY
    assert "x-api-key" not in headers
    # httpx follows no redirect unless asked, so the token never rides one
    assert kw.get("follow_redirects", False) is False


def test_a_messages_call_to_another_host_carries_no_credential(tmp_path,
                                                               monkeypatch):
    monkeypatch.setattr(api_provider.httpx, "post", lambda *a, **k: 1 / 0)
    p = providers.build(gateway(tmp_path, monkeypatch, "anthropic-messages"))
    p.opts["model"] = "m"
    monkeypatch.setattr(p, "url", lambda: "https://elsewhere.example/v1/x")
    r = p.ask("go", timeout=5)
    assert not r and r.retryable is False
    assert "never to elsewhere.example" in r.detail


FIXTURES = {
    "gw": {"adapter": "claude-cli",
           "endpoint": {"kind": "gateway", "base_url": GATEWAY},
           "auth": {"kind": "key", "scheme": "bearer", "file": None}},
    "keyed-gw": {"adapter": "claude-cli",
                 "endpoint": {"kind": "gateway", "base_url": GATEWAY},
                 "auth": {"kind": "key", "file": None}},
    "work": {"adapter": "claude-cli",
             "endpoint": {"kind": "bedrock", "region": "eu-west-1"},
             "auth": {"kind": "cloud-chain", "cloud": "aws"}},
}


def test_no_route_holds_a_login_and_a_third_party_host(tmp_path,
                                                       monkeypatch):
    """the property: for every built-in and fixture connector and each step
    kind, the built child world and its overlay never pair a login with a
    host other than the adapter's own."""
    path = key_file(tmp_path)
    declared = {n: dict(b, auth=dict(b["auth"], **(
        {"file": path} if "file" in b["auth"] else {})))
        for n, b in FIXTURES.items()}
    operator(tmp_path, monkeypatch, declared)
    monkeypatch.setenv("AGENTWEFT_KEY_FILE", path)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9/elsewhere")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "decoy-oauth-0000000000")
    own = tmp_path / "own-settings.json"
    own.write_text(json.dumps({"env": {
        "ANTHROPIC_BASE_URL": "https://mine.example"}}), encoding="utf-8")
    monkeypatch.setattr(cli_provider, "USER_SETTINGS", str(own))
    checked = 0
    for name in sorted(connectors.merged(connectors.declared())):
        if name == "stub":
            continue
        for grant in GRANTS:
            p = providers.build(name, where=tmp_path / "place", grant=grant)
            env, said = child(p), overlay(p)
            hosts = {egress.host_of(v) for v in (
                env.get("ANTHROPIC_BASE_URL"), said.get("ANTHROPIC_BASE_URL"))
                if v}
            login = (p.auth == "login"
                     or "CLAUDE_CODE_OAUTH_TOKEN" in env)
            if login:
                assert hosts == {"api.anthropic.com"}, (name, grant, hosts)
            assert not hosts & {"127.0.0.1:9", "mine.example"}, (name, hosts)
            checked += 1
    assert checked == 15


ADAPTER_MODULES = ("agentweft/providers/cli_provider.py",
                   "agentweft/providers/api_provider.py")
WRITES = ("KEY_VAR", "TOKEN_KEY_VAR", "x-api-key", "authorization")


def writes_credential(node):
    for sub in ast.walk(node):
        if isinstance(sub, ast.Subscript) and isinstance(sub.ctx, ast.Store):
            key = sub.slice
            if isinstance(key, ast.Name) and key.id in WRITES:
                return True
            if isinstance(key, ast.Constant) and key.value in WRITES:
                return True
    return False


def calls_egress(node):
    return sum(1 for sub in ast.walk(node) if isinstance(sub, ast.Call)
               and isinstance(sub.func, ast.Attribute)
               and sub.func.attr == "allowed"
               and isinstance(sub.func.value, ast.Name)
               and sub.func.value.id == "egress")


def test_every_function_that_writes_a_credential_asks_egress_once():
    seen = 0
    for name in ADAPTER_MODULES:
        tree = ast.parse(Path(name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and writes_credential(node):
                assert calls_egress(node) == 1, (name, node.name)
                seen += 1
    assert seen == 2


def test_a_key_goes_to_the_port_its_connector_declares_and_no_other():
    declared = egress.host_of("http://127.0.0.1:8443/v1")
    key = egress.Credential("key", "openai-chat", declared, None)
    assert egress.allowed(key, egress.host_of("http://127.0.0.1:8443/v1/x"))
    assert not egress.allowed(key, egress.host_of("http://127.0.0.1:9999/v1"))
    assert not egress.allowed(key, egress.host_of("http://127.0.0.1/v1"))


@pytest.mark.parametrize("bare, ported", [
    ("https://gw.example/v1", "https://gw.example:443/v1"),
    ("http://gw.example/v1", "http://gw.example:80/v1"),
    ("https://GW.example/v1", "https://gw.example:443/v1"),
])
def test_a_missing_port_is_the_scheme_s_own(bare, ported):
    assert egress.host_of(bare) == egress.host_of(ported)
    key = egress.Credential("key", "openai-chat", egress.host_of(bare), None)
    assert egress.allowed(key, egress.host_of(ported))


def test_an_ipv6_loopback_with_a_port_is_read_with_its_port():
    declared = egress.host_of("http://[::1]:8080/v1")
    assert declared
    key = egress.Credential("key", "openai-chat", declared, None)
    assert egress.allowed(key, egress.host_of("http://[::1]:8080/x"))
    assert not egress.allowed(key, egress.host_of("http://[::1]:8081/v1"))


@pytest.mark.parametrize("url", ["https://api.anthropic.com",
                                 "https://api.anthropic.com/v1",
                                 "https://api.anthropic.com:443/v1"])
def test_a_login_still_goes_to_its_first_party_host(url):
    assert egress.allowed(LOGIN, egress.host_of(url))


def test_a_login_goes_to_no_other_port_of_its_first_party_host():
    assert not egress.allowed(
        LOGIN, egress.host_of("https://api.anthropic.com:8443/v1"))


@pytest.mark.parametrize("url", ["http://gw.example:99999/v1",
                                 "http://gw.example:port/v1"])
def test_a_port_that_is_no_port_names_no_host(url):
    assert egress.host_of(url) == ""
