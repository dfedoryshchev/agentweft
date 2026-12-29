"""the conformance check: every core adapter holds over its wire's fixture
set, a careless adapter fails it, an adapter from an installed package is
loaded only when the operator's file names it, and the invariants it holds
are the product's own (a non-json exit 0 or a 200 that is not json is never
an answer)."""
import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, "tests")

from agentweft import providers
from agentweft.conformance import __main__ as entry
from agentweft.conformance import checks, schema
from agentweft.providers import api_provider, base, connectors

CORE = ("claude-cli", "anthropic-messages")


def failing(report):
    return [c["id"] + ": " + c["detail"] for c in report["checks"]
            if c["result"] != checks.OK]


@pytest.mark.parametrize("name", CORE)
def test_each_core_wire_holds_under_the_check(name):
    report = checks.run(name)
    assert report["passed"], failing(report)
    assert schema.check(report, schema.REPORT) == []
    invariants = {c["invariant"] for c in report["checks"]}
    assert invariants >= {0, 1, 3, 4, 5, 7, 9, 10}


@pytest.mark.parametrize("status", [201, 302, 307, 399])
def test_only_a_2xx_messages_reply_with_a_json_body_is_an_answer(tmp_path,
                                                                 status):
    cls = api_provider.ApiProvider
    rec = checks.Recorder({"status": status, "body": {
        "content": [{"type": "text", "text": "from elsewhere"}]}})
    reply = checks.ask(cls, checks.built(cls, tmp_path), rec)
    if 200 <= status < 300:
        assert reply.text == "from elsewhere"
    else:
        assert not reply and reply.retryable is False
        assert str(status) in reply.detail


@pytest.mark.parametrize("content", [None, "text", [None], ["text"], {}],
                         ids=["null", "a string", "a null block",
                              "a string block", "an object"])
def test_a_messages_content_that_is_not_a_list_of_blocks_is_no_answer(
        tmp_path, content):
    cls = api_provider.ApiProvider
    rec = checks.Recorder({"status": 200, "body": {"content": content}})
    reply = checks.ask(cls, checks.built(cls, tmp_path), rec)
    assert not reply and reply.retryable is False
    assert "content" in reply.detail


def test_a_recorded_http_reply_carries_its_headers_to_the_adapter(tmp_path):
    played = {"status": 429, "headers": {"retry-after": "7"}, "body": {
        "error": {"message": "Rate limit reached", "type": "requests",
                  "code": "rate_limit_exceeded"}}}
    assert schema.check(played, schema.HTTP_REPLY) == []
    cls = checks.adapter_of("openai-chat")
    reply = checks.ask(cls, checks.built(cls, tmp_path),
                       checks.Recorder(played))
    assert not reply and reply.retryable
    assert reply.retry_after == 7


def test_the_levels_reached():
    assert checks.run("claude-cli")["level"] == "agentic"
    assert checks.run("anthropic-messages")["level"] == "text"
    stub = checks.run("stub")
    assert stub["passed"], failing(stub)
    assert stub["level"] == "none"
    assert {c["invariant"] for c in stub["checks"]} <= {7, 9, 10}


def test_a_recorded_http_reply_can_close_mid_body(tmp_path):
    import httpx

    body = {"type": "message", "role": "assistant", "model": "m",
            "content": [{"type": "text", "text": "cut short"}],
            "stop_reason": "end_turn"}
    played = {"status": 200, "body": body, "closed_after": 12}
    assert schema.check(played, schema.HTTP_REPLY) == []
    got = []
    with httpx.Client(transport=checks.Recorder(played).http()) as client:
        with client.stream("POST", checks.GATEWAY + "/messages") as r:
            with pytest.raises(httpx.RemoteProtocolError):
                for chunk in r.iter_raw():
                    got.append(chunk)
    assert b"".join(got) == json.dumps(body).encode("utf-8")[:12]
    cls = api_provider.ApiProvider
    reply = checks.ask(cls, checks.built(cls, tmp_path),
                       checks.Recorder(played))
    assert not reply and reply.retryable


def test_every_shipped_fixture_fits_its_schema_and_is_ascii():
    paths = sorted(checks.FIXTURES.glob("*/*.json"))
    assert len(paths) >= 20
    for path in paths:
        raw = path.read_bytes()
        assert all(b < 128 for b in raw), path
        if path.parent.name == "selection":
            continue
        fixture = json.loads(raw.decode("utf-8"))
        assert schema.check(fixture, schema.FIXTURE) == [], path
        assert fixture["wire"] == path.parent.name, path


def test_a_fixture_that_does_not_fit_its_schema_fails_the_check(tmp_path):
    (tmp_path / "bad.json").write_text(json.dumps({"v": 1, "id": "bad"}),
                                       encoding="utf-8")
    report = checks.run("anthropic-messages", str(tmp_path))
    assert not report["passed"]
    assert any("does not fit its schema" in c["detail"]
               for c in report["checks"])


# pytest puts a test's id in an environment variable, which windows refuses
# past 32767 characters, so the deep one needs an id of its own
@pytest.mark.parametrize("raw", [b"[1]", b'{"v": 1, "id": 5}',
                                 pytest.param(b"[" * 200000, id="deep"),
                                 b"\xff\xfe{}", None])
def test_a_fixture_that_cannot_be_read_fails_the_check_by_its_file(tmp_path,
                                                                    raw):
    path = tmp_path / "odd.json"
    if raw is None:
        path.mkdir()
    else:
        path.write_bytes(raw)
    report = checks.run("anthropic-messages", str(tmp_path))
    assert not report["passed"]
    assert [c for c in report["checks"]
            if c["result"] != checks.OK and c["fixture"] == "odd"]


def test_no_fixture_for_a_wire_is_no_pass(tmp_path):
    report = checks.run("anthropic-messages", str(tmp_path))
    assert not report["passed"]
    assert any(c["id"] == "fixtures" for c in report["checks"])


def test_the_command_says_its_outcome_by_exit_code(capsys):
    assert entry.main(["anthropic-messages"]) == 0
    assert "passed" in capsys.readouterr().out
    assert entry.main(["anthropic-messages", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["passed"] is True
    assert entry.main([]) == 2
    assert entry.main(["no-such-adapter"]) == 2
    assert entry.main(["anthropic-messages", "--fixtures"]) == 2


class Careless(api_provider.ApiProvider):
    """a messages adapter that takes any 200 body as the answer."""

    name = "careless"
    adapter = "careless-messages"
    endpoints = ("gateway",)

    def post(self, messages, timeout, effort=None, cap=None):
        import httpx

        with httpx.Client(transport=self.transport) as client:
            r = client.post(self.url(), json={"model": self._model()},
                            headers={"x-api-key": "k"})
        return base.Reply(r.text)


def test_a_careless_adapter_fails_the_check_by_module_and_class(capsys):
    try:
        assert entry.main(["test_conformance:Careless", "--fixtures",
                           str(checks.FIXTURES / "anthropic-messages")]) == 1
    finally:
        base.adapters.pop("careless-messages", None)
        base.registry.pop("careless", None)
    out = capsys.readouterr().out
    assert "FAIL messages-not-json:1" in out
    assert "failed, level none" in out


# --- the invariants the check holds are the product's own


def test_a_cli_exit_0_with_no_result_object_is_never_an_answer(fake_cli,
                                                               tmp_path):
    for out in (b"ok", b"", b'{"type": "result", "result": "o'):
        fake_cli((0, out, b""))
        reply = providers.build("claude-sub", where=str(tmp_path)).ask("go")
        assert not reply, out
        assert "no result object" in reply.detail, out


def test_a_non_claude_command_s_plain_answer_is_still_its_answer(fake_cli,
                                                                 tmp_path):
    fake_cli((0, b"ok", b""))
    p = providers.build({"provider": "cli", "command": "echo"},
                        where=str(tmp_path))
    assert p.ask("go").text == "ok"


def response(status, text):
    import httpx

    return httpx.MockTransport(lambda request: httpx.Response(status,
                                                              text=text))


@pytest.mark.parametrize("text", ["", "<html>sign in</html>", "{\"type\""],
                         ids=["empty", "a page", "cut off"])
def test_a_messages_200_that_is_not_json_is_never_an_answer(text, tmp_path,
                                                           monkeypatch):
    monkeypatch.setenv("API_KEY", "decoy-api-key-0000000000000001")
    p = providers.build({"provider": "api", "url": "https://checks.example/v1",
                         "model": "m-1"}, where=str(tmp_path))
    p.transport = response(200, text)
    reply = p.ask("go")
    assert not reply
    assert "not json" in reply.detail


def test_a_redirect_elsewhere_is_never_followed(tmp_path, monkeypatch):
    import httpx

    seen = []

    def handle(request):
        seen.append(request.url.host)
        return httpx.Response(307, headers={
            "location": "https://elsewhere.example/v1/messages"})

    monkeypatch.setenv("API_KEY", "decoy-api-key-0000000000000001")
    p = providers.build({"provider": "api", "url": "https://checks.example/v1",
                         "model": "m-1"}, where=str(tmp_path))
    p.transport = httpx.MockTransport(handle)
    assert not p.ask("go")
    assert seen == ["checks.example"]


@pytest.mark.parametrize("url", checks.HOSTILE)
def test_a_hostile_base_url_is_refused_at_load_whatever_the_auth(url,
                                                                tmp_path):
    for auth in ({"kind": "login"},
                 {"kind": "key", "file": str(tmp_path / "k.txt")}):
        block = {"adapter": "anthropic-messages", "auth": auth,
                 "endpoint": {"kind": "gateway", "base_url": url}}
        assert connectors.check_connector("x", block), (url, auth)


# --- plugs from installed packages: loaded only when the operator names them


class Plugged(api_provider.ApiProvider):
    name = "plugged"
    adapter = "plugged-messages"
    endpoints = ("gateway",)


class Point(object):
    def __init__(self, name, group, target):
        self.name, self.group, self.target = name, group, target
        self.loaded = 0

    def load(self):
        self.loaded += 1
        return self.target


class Vault(object):
    """an auth plug: the key comes from wherever the plug knows, handed at
    the call."""

    kind = "vault"

    def credential(self, auth):
        return "decoy-vault-key-" + auth.get("path", "") + "-000000000001"


@pytest.fixture
def installed(monkeypatch):
    points = [Point("plugged-messages", "agentweft.adapters", Plugged),
              Point("vault", "agentweft.auth", Vault)]

    def entry_points(group=None):
        return [p for p in points if p.group == group]

    monkeypatch.setattr(connectors, "entry_points", entry_points)
    yield points
    base.adapters.pop("plugged-messages", None)
    base.registry.pop("plugged", None)
    connectors.AUTH_PLUGS.pop("vault", None)


def operator(tmp_path, monkeypatch, declared):
    path = tmp_path / "operator" / "connectors.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"version": 1, "connectors": declared}),
                    encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))


def test_an_installed_adapter_is_not_loaded_until_the_file_names_it(
        installed, tmp_path, monkeypatch):
    operator(tmp_path, monkeypatch, {"own": {
        "adapter": "anthropic-messages",
        "endpoint": {"kind": "gateway", "base_url": "https://gw.example"},
        "auth": {"kind": "none"}}})
    assert connectors.operator()
    assert [p.loaded for p in installed] == [0, 0]
    assert "plugged-messages" not in base.adapters


def test_an_installed_adapter_the_file_names_loads_and_serves(
        installed, tmp_path, monkeypatch):
    operator(tmp_path, monkeypatch, {"mine": {
        "adapter": "plugged-messages",
        "endpoint": {"kind": "gateway", "base_url": "https://gw.example"},
        "auth": {"kind": "none"},
        "models": {"standard": {"model": "m-plugged-1"}}}})
    assert connectors.operator()
    assert installed[0].loaded == 1
    p = providers.build("mine", tier="standard", where=str(tmp_path))
    assert isinstance(p, Plugged) and p.asks_for() == "m-plugged-1"


def test_an_adapter_no_package_declares_is_refused_naming_the_group(
        installed, tmp_path, monkeypatch):
    operator(tmp_path, monkeypatch, {"mine": {
        "adapter": "nobody-made-this",
        "endpoint": {"kind": "gateway", "base_url": "https://gw.example"},
        "auth": {"kind": "none"}}})
    with pytest.raises(ValueError) as said:
        connectors.operator()
    assert "agentweft.adapters" in str(said.value)


def test_an_installed_auth_plug_hands_its_key_to_its_own_host_only(
        installed, tmp_path, monkeypatch):
    operator(tmp_path, monkeypatch, {"vaulted": {
        "adapter": "anthropic-messages",
        "endpoint": {"kind": "gateway", "base_url": "https://gw.example/v1"},
        "auth": {"kind": "vault", "path": "team", "scheme": "bearer"},
        "models": {"standard": {"model": "m-1"}}}})
    assert connectors.operator()
    assert installed[1].loaded == 1
    import httpx

    seen = []

    def handle(request):
        seen.append((request.url.host, request.headers.get("authorization")))
        return httpx.Response(200, json={
            "model": "m-1", "content": [{"type": "text", "text": "ok"}],
            "stop_reason": "end_turn"})

    p = providers.build("vaulted", tier="standard", where=str(tmp_path))
    p.transport = httpx.MockTransport(handle)
    assert p.ask("go").text == "ok"
    assert seen == [("gw.example",
                     "Bearer decoy-vault-key-team-000000000001")]


def test_an_auth_plug_the_file_does_not_name_is_never_loaded(
        installed, tmp_path, monkeypatch):
    operator(tmp_path, monkeypatch, {"own": {
        "adapter": "anthropic-messages",
        "endpoint": {"kind": "gateway", "base_url": "https://gw.example"},
        "auth": {"kind": "none"}}})
    connectors.operator()
    assert installed[1].loaded == 0


def test_every_example_on_the_connectors_page_loads():
    import re

    text = Path("docs/connectors.md").read_text(encoding="utf-8")
    examples = re.findall(r"```yaml\n(.*?)```", text, re.S)
    assert len(examples) == 4
    for said in examples:
        assert connectors.check_file(yaml.safe_load(said)) == [], said


def test_the_package_declares_each_core_adapter_under_its_group():
    tomllib = pytest.importorskip("tomllib")
    data = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    points = data["project"]["entry-points"]["agentweft.adapters"]
    assert set(points) == set(base.adapters)
    for name, target in points.items():
        module, _, attr = target.partition(":")
        __import__(module)
        assert getattr(sys.modules[module], attr) is base.adapters[name]
    package = data["tool"]["setuptools"]["package-data"]["agentweft"]
    assert "conformance/fixtures/*/*.json" in package
