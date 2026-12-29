"""the openai-chat adapter: the Chat Completions wire, to OpenAI itself, a
gateway (OpenRouter, Azure's v1 API) or a local server (Ollama, vLLM). the
replies played back are shaped from OpenAI's published reference (the
openai-python types generated from it, and the error-codes guide); no network
is reached."""
import copy
import json

import httpx
import pytest
import yaml

from agentweft import providers
from agentweft.conformance import checks
from agentweft.providers import base, connectors, served

KEY = "decoy-openai-key-00000000000000000001"


def operator(tmp_path, monkeypatch, declared):
    key = tmp_path / "keys" / "openai.txt"
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text(KEY, encoding="utf-8")
    declared = copy.deepcopy(declared)
    for block in declared.values():
        auth = block.get("auth") or {}
        if auth.get("kind") == "key" and "file" not in auth:
            auth["file"] = str(key)
    path = tmp_path / "operator" / "connectors.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"version": 1, "connectors": declared}),
                    encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))


def answer(**over):
    body = {"id": "chatcmpl-1", "object": "chat.completion", "created": 1,
            "model": "gpt-test-1-2026-01-02",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": "ok",
                                     "refusal": None}}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 5,
                      "total_tokens": 25,
                      "prompt_tokens_details": {"cached_tokens": 8},
                      "completion_tokens_details": {"reasoning_tokens": 3}}}
    body.update(over)
    return body


class Wire(object):
    def __init__(self, status=200, body=None):
        self.status, self.body = status, answer() if body is None else body
        self.seen = []

    def __call__(self, request):
        self.seen.append(request)
        if isinstance(self.body, dict):
            return httpx.Response(self.status, json=self.body)
        return httpx.Response(self.status, text=self.body)

    def sent(self):
        return json.loads(self.seen[-1].content.decode("utf-8"))


def ask(tmp_path, monkeypatch, block, wire, tier="standard", effort=None,
        prompt="go"):
    block = dict(block)
    block.setdefault("models", {"standard": {"model": "gpt-test-1"}})
    operator(tmp_path, monkeypatch, {"oa": block})
    place = tmp_path / "place"
    place.mkdir(exist_ok=True)
    p = providers.build("oa", tier=tier, where=str(place))
    p.transport = httpx.MockTransport(wire)
    if effort:
        p.going = effort
    return p, p.ask(prompt, timeout=30)


OPENAI = {"adapter": "openai-chat", "endpoint": {"kind": "openai"},
          "auth": {"kind": "key"}}


def test_a_step_on_openai_reaches_its_own_door_with_a_bearer_key(
        tmp_path, monkeypatch):
    wire = Wire()
    p, reply = ask(tmp_path, monkeypatch, OPENAI, wire)
    request = wire.seen[0]
    assert str(request.url) == "https://api.openai.com/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer " + KEY
    assert "api-key" not in request.headers
    assert wire.sent()["model"] == "gpt-test-1"
    assert wire.sent()["messages"] == [{"role": "user", "content": "go"}]
    assert reply.text == "ok"
    assert reply.model == "gpt-test-1-2026-01-02"


def test_usage_counts_the_cached_prompt_tokens_inside_the_input(tmp_path,
                                                                monkeypatch):
    _, reply = ask(tmp_path, monkeypatch, OPENAI, Wire())
    u = reply.usage
    assert (u.input_tokens, u.cache_read_input_tokens, u.output_tokens) == \
        (20, 8, 5)
    assert u.cache_creation_input_tokens == 0
    assert u.reasoning_output_tokens == 3
    assert u.requests == 1
    assert reply.cost is None


def test_usage_counts_the_cache_writes_apart_from_the_plain_input():
    from agentweft.providers.openai_chat import usage_of

    u = usage_of({"prompt_tokens": 5000, "completion_tokens": 1,
                  "prompt_tokens_details": {"cached_tokens": 1000,
                                            "cache_write_tokens": 3000}})
    assert (u.input_tokens, u.cache_read_input_tokens,
            u.cache_creation_input_tokens) == (5000, 1000, 3000)
    assert u.raw["cache_creation"] == {"ephemeral_30m_input_tokens": 3000}


def test_usage_keeps_the_write_lifetimes_the_wire_splits_out():
    from agentweft.providers.openai_chat import usage_of

    u = usage_of({"prompt_tokens": 5000, "completion_tokens": 1,
                  "prompt_tokens_details": {
                      "cached_tokens": 0, "cache_write_tokens": 3000,
                      "cache_write_tokens_details": {"ttl_30m_tokens": 1000,
                                                     "ttl_12h_tokens": 2000}}})
    assert u.raw["cache_creation"] == {"ephemeral_30m_input_tokens": 1000,
                                       "ephemeral_12h_input_tokens": 2000}


def test_a_reply_with_no_usage_block_counts_none(tmp_path, monkeypatch):
    body = answer()
    del body["usage"]
    _, reply = ask(tmp_path, monkeypatch, OPENAI, Wire(body=body))
    assert reply.text == "ok" and reply.usage is None


def test_the_answering_dated_snapshot_is_the_model_asked():
    assert served.same("gpt-test-1", "gpt-test-1-2026-01-02")
    assert not served.same("gpt-test-1-2026-01-02", "gpt-test-1-2026-01-03")
    assert not served.same("gpt-test", "gpt-test-1-2026-01-02")


def test_served_judges_the_asked_id_against_the_answering_one(tmp_path,
                                                             monkeypatch):
    p, reply = ask(tmp_path, monkeypatch, OPENAI, Wire(
        body=answer(model="another-model-1")))
    assert [s["kind"] for s in p.served(reply)] == ["route"]


def test_an_effort_reaches_the_wire_as_reasoning_effort(tmp_path,
                                                         monkeypatch):
    wire = Wire()
    ask(tmp_path, monkeypatch, OPENAI, wire, effort="xhigh")
    assert wire.sent()["reasoning_effort"] == "xhigh"


def test_no_token_cap_is_sent_unless_one_is_asked(tmp_path, monkeypatch):
    wire = Wire()
    ask(tmp_path, monkeypatch, OPENAI, wire)
    assert "max_completion_tokens" not in wire.sent()
    assert "max_tokens" not in wire.sent()
    assert "reasoning_effort" not in wire.sent()
    wire = Wire()
    ask(tmp_path, monkeypatch, dict(OPENAI, max_tokens=900), wire)
    assert wire.sent()["max_completion_tokens"] == 900


def test_azure_s_api_key_header_carries_the_key_and_no_bearer(tmp_path,
                                                              monkeypatch):
    wire = Wire()
    block = {"adapter": "openai-chat",
             "endpoint": {"kind": "gateway",
                          "base_url": "https://res.openai.azure.com/openai/v1/"},
             "auth": {"kind": "key", "scheme": "api-key"}}
    ask(tmp_path, monkeypatch, block, wire)
    request = wire.seen[0]
    assert str(request.url) == \
        "https://res.openai.azure.com/openai/v1/chat/completions"
    assert request.headers["api-key"] == KEY
    assert "authorization" not in request.headers


@pytest.mark.parametrize("kind, base", [
    ("openai", None), ("gateway", "https://res.openai.azure.com/openai/v1/"),
    ("local", "http://127.0.0.1:11434/v1")])
def test_a_reply_names_the_endpoint_kind_it_came_from(tmp_path, monkeypatch,
                                                      kind, base):
    from agentweft.guardrails import prices

    endpoint = {"kind": kind}
    if base:
        endpoint["base_url"] = base
    block = {"adapter": "openai-chat", "endpoint": endpoint,
             "auth": {"kind": "none" if kind == "local" else "key"}}
    if kind == "gateway":
        block["auth"]["scheme"] = "api-key"
    _, reply = ask(tmp_path, monkeypatch, block,
                   Wire(body=answer(model="gpt-6.2-sol-2026-11-04")))
    assert reply.endpoint == kind
    priced = prices.of_reply(prices.load(prices.SHIPPED), reply)
    assert (priced.usd is not None) == (kind == "openai"), priced.missing


def test_a_local_server_gets_no_credential(tmp_path, monkeypatch):
    wire = Wire()
    block = {"adapter": "openai-chat",
             "endpoint": {"kind": "local",
                          "base_url": "http://127.0.0.1:11434/v1"},
             "auth": {"kind": "none"}}
    _, reply = ask(tmp_path, monkeypatch, block, wire)
    request = wire.seen[0]
    assert str(request.url) == "http://127.0.0.1:11434/v1/chat/completions"
    assert "authorization" not in request.headers
    assert "api-key" not in request.headers
    assert reply.text == "ok"


@pytest.mark.parametrize("block, words", [
    (dict(OPENAI, auth={"kind": "key", "file": "/k", "scheme": "x-api-key"}),
     "x-api-key"),
    (dict(OPENAI, auth={"kind": "login"}), "login"),
    (dict(OPENAI, endpoint={"kind": "openai", "base_url": "https://x.example"}),
     "base_url"),
    (dict(OPENAI, endpoint={"kind": "anthropic"}), "anthropic"),
    (dict(OPENAI, max_turns=3), "max_turns"),
    ({"adapter": "anthropic-messages", "endpoint": {"kind": "anthropic"},
      "auth": {"kind": "key", "file": "/k", "scheme": "api-key"}}, "api-key"),
    ({"adapter": "claude-cli", "endpoint": {"kind": "openai"},
      "auth": {"kind": "login"}}, "openai"),
], ids=["x-api-key", "login", "a base_url on openai", "anthropic",
        "max_turns", "api-key on messages", "openai on claude-cli"])
def test_what_the_wire_does_not_take_is_refused_at_load(block, words):
    bad = connectors.check_connector("oa", block)
    assert bad and any(words in b for b in bad), bad


def test_a_key_goes_to_its_own_host_only(tmp_path, monkeypatch):
    wire = Wire()
    p, _ = ask(tmp_path, monkeypatch, dict(OPENAI), wire)
    p.endpoint = {"kind": "gateway", "base_url": "https://elsewhere.example/v1"}
    reply = p.ask("go", timeout=30)
    assert not reply and "elsewhere.example" in reply.detail
    assert len(wire.seen) == 1


def test_a_refusal_is_refused_never_an_answer(tmp_path, monkeypatch):
    body = answer(choices=[{"index": 0, "finish_reason": "stop", "message": {
        "role": "assistant", "content": None,
        "refusal": "I can't help with that."}}])
    _, reply = ask(tmp_path, monkeypatch, OPENAI, Wire(body=body))
    assert not reply and reply.retryable is False
    assert checks.kind_of(reply) == "refused"
    assert reply.usage is not None


def test_a_content_filter_stop_is_refused(tmp_path, monkeypatch):
    body = answer(choices=[{"index": 0, "finish_reason": "content_filter",
                            "message": {"role": "assistant", "content": "par"}}])
    _, reply = ask(tmp_path, monkeypatch, OPENAI, Wire(body=body))
    assert not reply and checks.kind_of(reply) == "refused"


def test_a_length_stop_is_cut_never_a_whole_answer(tmp_path, monkeypatch):
    body = answer(choices=[{"index": 0, "finish_reason": "length",
                            "message": {"role": "assistant",
                                        "content": "the first half"}}])
    _, reply = ask(tmp_path, monkeypatch, OPENAI, Wire(body=body))
    assert not reply and checks.kind_of(reply) == "cut"


def test_a_tool_call_stop_is_no_answer_and_says_tools_are_not_taken(
        tmp_path, monkeypatch):
    body = answer(choices=[{"index": 0, "finish_reason": "tool_calls",
                            "message": {"role": "assistant", "content": None,
                                        "tool_calls": [{"id": "c1"}]}}])
    _, reply = ask(tmp_path, monkeypatch, OPENAI, Wire(body=body))
    assert not reply and reply.retryable is False
    assert "tool" in reply.detail


@pytest.mark.parametrize("code", ["credit_balance_exhausted",
                                  "organization_spend_limit_exceeded",
                                  "project_spend_limit_exceeded",
                                  "api_key_spend_limit_exceeded",
                                  "organization_usage_limit_exceeded"])
def test_a_billing_429_is_an_outage_never_a_throttle(tmp_path, monkeypatch,
                                                     code):
    body = {"error": {"message": "no", "type": "insufficient_quota",
                      "param": None, "code": code}}
    _, reply = ask(tmp_path, monkeypatch, OPENAI, Wire(429, body))
    assert not reply and reply.outage and reply.retryable is False


def test_a_rate_limit_429_is_worth_going_again(tmp_path, monkeypatch):
    body = {"error": {"message": "Rate limit reached for requests",
                      "type": "requests", "param": None,
                      "code": "rate_limit_exceeded"}}
    _, reply = ask(tmp_path, monkeypatch, OPENAI, Wire(429, body))
    assert not reply and reply.retryable is True and not reply.outage


def test_a_step_on_no_connector_is_refused(tmp_path):
    p = providers.build({"provider": "openai", "model": "m-1"},
                        where=str(tmp_path))
    reply = p.ask("go")
    assert not reply and "connector" in reply.detail


def test_a_carried_session_sends_the_earlier_turns(tmp_path, monkeypatch):
    wire = Wire()
    p, _ = ask(tmp_path, monkeypatch, OPENAI, wire)
    p.carry = {"from": None}
    first = p.ask("one", timeout=30)
    p.carry = {"from": first.session}
    p.ask("two", timeout=30)
    assert wire.sent()["messages"] == [
        {"role": "user", "content": "one"},
        {"role": "assistant", "content": "ok"},
        {"role": "user", "content": "two"}]


def test_the_init_contract_is_declared():
    cls = base.adapters["openai-chat"]
    assert cls.kind == "api" and cls.wire == "openai-chat"
    assert cls.plain == "OpenAI-compatible chat API"
    assert cls.endpoints == ("openai", "gateway", "local")
    assert cls.auth_kinds == ("key", "none")
    assert cls.first_party == ()
    ids = [p[0] for p in cls.providers]
    assert ids == ["openai", "openrouter", "azure", "ollama", "vllm"]
    assert all(len(p) == 4 for p in cls.providers)
    assert set(cls.provider_endpoints) == set(ids)
    for pid, _, url, _ in cls.providers:
        kind = cls.provider_endpoints[pid]
        assert kind in cls.endpoints
        if kind == "openai":
            assert url == "https://api.openai.com/v1"
    defaults = {p[0]: p[3] for p in cls.providers}
    assert defaults == {"openai": True, "openrouter": False, "azure": False,
                        "ollama": False, "vllm": False}


def test_openai_s_default_ladder_holds_the_connector_schema():
    cls = base.adapters["openai-chat"]
    ladder = cls.default_models
    assert list(ladder) == ["light", "standard", "strong"]
    block = dict(OPENAI, auth={"kind": "key", "file": "~/k"}, models=ladder)
    assert connectors.check_connector("oa", block) == []


def test_the_conformance_check_passes_at_level_text():
    report = checks.run("openai-chat")
    assert report["passed"], [c["id"] + ": " + c["detail"]
                              for c in report["checks"]
                              if c["result"] != checks.OK]
    assert report["level"] == "text"


def test_a_key_the_server_s_error_quotes_is_in_no_detail(tmp_path,
                                                         monkeypatch):
    from agentweft.guardrails import redact

    wire = Wire(401, "x" * 145 + KEY + " is not a key this server knows")
    _, reply = ask(tmp_path, monkeypatch, OPENAI, wire)
    assert not reply and reply.detail.startswith("401")
    assert KEY[:12] not in redact.redact(reply.detail)


@pytest.mark.parametrize("details", [[1], "3", 5])
def test_a_details_block_that_is_no_mapping_keeps_the_answer(
        tmp_path, monkeypatch, details):
    body = answer()
    body["usage"]["completion_tokens_details"] = details
    _, reply = ask(tmp_path, monkeypatch, OPENAI, Wire(body=body))
    assert reply.text == "ok"
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (20, 5)


@pytest.mark.parametrize("model", [{"id": "gpt-test-1"}, ["gpt-test-1"], 7])
def test_a_model_name_that_is_no_word_is_no_answering_model(
        tmp_path, monkeypatch, model):
    from agentweft.guardrails import budget, prices

    p, reply = ask(tmp_path, monkeypatch, OPENAI,
                   Wire(body=answer(model=model)))
    b = budget.Budget(prices=prices.load())
    b.charge("go", reply, provider="oa", model=p.asks_for())
    assert b.tokens == 25
    assert reply.text == "ok" and reply.model is None


@pytest.mark.parametrize("code", [200, 429])
def test_a_body_nested_too_deep_to_read_is_a_failed_go(tmp_path, monkeypatch,
                                                       code):
    _, reply = ask(tmp_path, monkeypatch, OPENAI, Wire(code, "[" * 200000))
    assert not reply and reply.detail.startswith(str(code))
    assert reply.retryable is (code == 429)


@pytest.mark.parametrize("status,body", [
    (302, "x" * 110 + KEY), (200, "x" * 110 + KEY),
    (200, answer(choices=[{"index": 0, "finish_reason": "stop", "message": {
        "role": "assistant", "content": None,
        "refusal": "x" * 110 + KEY}}]))],
    ids=["a redirect", "a body that is not json", "a refusal"])
def test_a_key_a_reply_quotes_at_the_cut_is_in_no_detail(
        tmp_path, monkeypatch, status, body):
    from agentweft.guardrails import redact

    monkeypatch.setattr(redact, "HANDED", set())
    _, reply = ask(tmp_path, monkeypatch, OPENAI, Wire(status, body))
    assert not reply and "x" * 100 in reply.detail
    assert KEY[:8] not in redact.redact(reply.detail)


@pytest.mark.parametrize("held", [
    KEY + "\n# the second line of its file", KEY + "\u2019s", KEY + "\0",
    KEY + "\fsecond"], ids=["two lines", "a curly quote", "a nul",
                            "a page break"])
def test_a_key_no_header_can_carry_is_refused_and_not_quoted(
        tmp_path, monkeypatch, held):
    import socket

    from agentweft.guardrails import budget

    with socket.socket() as door:
        # a server that takes the call: the header is read once connected
        door.bind(("127.0.0.1", 0))
        door.listen(1)
        operator(tmp_path, monkeypatch, {"oa": {
            "adapter": "openai-chat", "auth": {"kind": "key"},
            "endpoint": {"kind": "local", "base_url": "http://127.0.0.1:"
                         + str(door.getsockname()[1]) + "/v1"},
            "models": {"standard": {"model": "gpt-test-1"}}}})
        (tmp_path / "keys" / "openai.txt").write_text(held, encoding="utf-8")
        p = providers.build("oa", tier="standard", where=str(tmp_path))
        p.where = None
        reply = p.ask("go", timeout=5)
    assert KEY[:8] not in reply.detail
    assert not reply and reply.retryable is False
    assert "key" in reply.detail and reply.metered == budget.UNSENT


@pytest.mark.parametrize("error,said", [
    ({"message": "upstream model is overloaded", "code": 502},
     "upstream model is overloaded"),
    ("no such deployment", "no such deployment"),
    ({"message": "no key " + KEY}, "no key ")])
def test_an_error_sent_with_a_200_says_what_the_server_said(
        tmp_path, monkeypatch, error, said):
    from agentweft.guardrails import redact

    monkeypatch.setattr(redact, "HANDED", set())
    for body in ({"error": error}, answer(choices=[], error=error)):
        _, reply = ask(tmp_path, monkeypatch, OPENAI, Wire(200, body))
        assert not reply and reply.retryable is False
        assert said in reply.detail
        assert KEY[:8] not in reply.detail


@pytest.mark.parametrize("error", [None, [], 5, {}, {"message": None}])
def test_a_body_with_no_choice_and_no_words_says_that(tmp_path, monkeypatch,
                                                      error):
    _, reply = ask(tmp_path, monkeypatch, OPENAI, Wire(200, {"error": error}))
    assert reply.detail == "200 with no choice holding a message"


def test_an_answer_sent_in_parts_is_read_as_their_text(tmp_path, monkeypatch):
    def parts(content):
        return Wire(body=answer(choices=[{
            "index": 0, "finish_reason": "stop",
            "message": {"role": "assistant", "content": content}}]))

    _, reply = ask(tmp_path, monkeypatch, OPENAI, parts([
        {"type": "thinking", "thinking": [{"type": "text", "text": "hm"}]},
        {"type": "text", "text": "VERDICT: "}, {"type": "text",
                                                "text": "ok"}]))
    assert reply and reply.text == "VERDICT: ok"
    assert reply.usage.output_tokens == 5
    for content in ([], [{"type": "image_url", "image_url": {}}], [1], None,
                    [{"type": "text", "text": 5}], {"text": "ok"}):
        _, reply = ask(tmp_path, monkeypatch, OPENAI, parts(content))
        assert not reply and reply.retryable is False, content
        assert "content that is not text" in reply.detail
