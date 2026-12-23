"""OpenAI's list prices in the shipped table: an openai-chat call is priced
from the usage block the chat completions wire sends, and a model the table
does not list stays unpriced."""
import sys
from decimal import Decimal

sys.path.insert(0, ".")
from agentweft import tiers
from agentweft.guardrails import prices
from agentweft.providers.base import Reply
from agentweft.providers.openai_chat import OpenAIChat, usage_of

SOURCE = "https://developers.openai.com/api/docs/pricing"


def shipped():
    return prices.load(prices.SHIPPED)


def answered(model, **wire):
    return Reply("done", usage=usage_of(wire), model=model)


def test_an_openai_chat_call_on_sol_prices_from_its_usage():
    r = answered("gpt-6.2-sol", prompt_tokens=200000, completion_tokens=10000,
                 prompt_tokens_details={"cached_tokens": 50000})
    p = prices.of_reply(shipped(), r)
    assert p.missing == []
    assert p.usd == Decimal("0.405")


def test_an_openai_model_the_table_does_not_list_stays_unpriced():
    r = answered("gpt-6.9-nova", prompt_tokens=1000, completion_tokens=10)
    p = prices.of_reply(shipped(), r)
    assert p.usd is None
    assert p.missing == ["gpt-6.9-nova"]


def test_a_prompt_past_the_long_context_line_pays_the_long_rates():
    r = answered("gpt-6.2-sol", prompt_tokens=300000, completion_tokens=1000)
    assert prices.of_reply(shipped(), r).usd == Decimal("1.215")


def test_a_cache_write_the_wire_reports_pays_the_30m_write_rate():
    r = answered("gpt-6.2-sol", prompt_tokens=5000, completion_tokens=10,
                 prompt_tokens_details={"cached_tokens": 0,
                                        "cache_write_tokens": 4096})
    # 904 x 2 + 4096 x 2.50 + 10 x 10, per million
    assert prices.of_reply(shipped(), r).usd == Decimal("0.012148")


def test_a_12h_write_the_wire_splits_out_pays_the_12h_rate():
    r = answered("gpt-6.2-sol", prompt_tokens=5000, completion_tokens=0,
                 prompt_tokens_details={
                     "cached_tokens": 1000, "cache_write_tokens": 3000,
                     "cache_write_tokens_details": {"ttl_30m_tokens": 1000,
                                                    "ttl_12h_tokens": 2000}})
    # 1000 x 2 + 1000 x 0.10 + 1000 x 2.50 + 2000 x 5, per million
    assert prices.of_reply(shipped(), r).usd == Decimal("0.0146")


def test_a_write_split_that_does_not_add_up_is_not_trusted():
    r = answered("gpt-6.2-sol", prompt_tokens=5000, completion_tokens=0,
                 prompt_tokens_details={
                     "cached_tokens": 0, "cache_write_tokens": 3000,
                     "cache_write_tokens_details": {"ttl_30m_tokens": 1000,
                                                    "ttl_12h_tokens": 1000}})
    p = prices.of_reply(shipped(), r)
    assert p.usd is None
    assert p.missing == ["gpt-6.2-sol (cache writes with no 30m / 12h split)"]


def test_a_write_on_a_model_with_no_write_rate_stays_unpriced(tmp_path):
    path = tmp_path / "prices.yaml"
    path.write_text(
        "models: {}\nendpoints:\n  openai:\n    source: s\n    checked: c\n"
        "    models:\n      m-nowrite:\n        input: 1\n"
        "        cache_read: 1\n        output: 1\n", encoding="utf-8")
    r = answered("m-nowrite", prompt_tokens=5000, completion_tokens=0,
                 prompt_tokens_details={"cache_write_tokens": 3000})
    p = prices.of_reply(prices.load(path), r)
    assert p.usd is None
    assert p.missing == [prices.label("m-nowrite", prices.NO_WRITE_PRICE)]


def test_a_dated_snapshot_of_a_listed_id_pays_the_listed_rate():
    r = answered("gpt-6.2-sol-2026-11-04", prompt_tokens=200000,
                 completion_tokens=10000,
                 prompt_tokens_details={"cached_tokens": 50000})
    assert prices.of_reply(shipped(), r).usd == Decimal("0.405")
    assert shipped().source_of("gpt-6.2-sol-2026-11-04") == (
        SOURCE + ", checked 2026-12-12")


def test_a_snapshot_priced_is_one_the_reply_check_calls_the_same_model():
    from agentweft.providers import served

    t = shipped()
    for model in ("gpt-6.1-terra-2026-11-04", "gpt-6.1-terra-20261104"):
        assert served.same("gpt-6.1-terra", model)
        assert t.rates(model) is t.rates("gpt-6.1-terra"), model
    for model in ("gpt-6.1-terra-2026-11", "gpt-6.1-terra-latest",
                  "azure.gpt-6.1-terra-2026-11-04"):
        assert t.rates(model) is None, model


def test_a_dated_snapshot_of_an_unlisted_id_stays_unpriced():
    r = answered("gpt-6.9-nova-2026-11-04", prompt_tokens=10,
                 completion_tokens=1)
    assert prices.of_reply(shipped(), r).missing == ["gpt-6.9-nova-2026-11-04"]


def test_a_claude_id_with_a_dashed_date_is_not_taken_for_a_snapshot():
    assert shipped().rates("claude-opus-5-5-2026-11-04") is None


def test_every_model_openai_s_default_ladder_names_is_priced():
    t = shipped()
    for rung in OpenAIChat.default_models.values():
        assert t.rates(rung["model"]) is not None, rung["model"]


def test_the_openai_prices_say_their_own_page_and_day():
    t = shipped()
    assert t.source_of("gpt-6.2-sol") == SOURCE + ", checked 2026-12-12"
    assert t.source_of("claude-opus-5-5") == (
        "https://platform.claude.com/docs/en/about-claude/pricing,"
        " checked 2026-12-22")
    assert SOURCE + ", checked 2026-12-12" in t.named


def test_the_endpoint_check_knows_the_openai_kind_is_priced():
    assert "openai" in tiers.PRICED


def on(endpoint, model, **wire):
    r = answered(model, **wire)
    r.endpoint = endpoint
    return r


def test_a_reply_is_priced_only_from_its_own_endpoint_s_section():
    t = shipped()
    for model in ("gpt-6.2-sol", "gpt-6.2-sol-2026-11-04"):
        assert prices.of_reply(t, on("openai", model, prompt_tokens=10,
                                     completion_tokens=1)).usd is not None
        for kind in ("gateway", "local", "bedrock", "anthropic"):
            p = prices.of_reply(t, on(kind, model, prompt_tokens=10,
                                      completion_tokens=1))
            assert p.usd is None, (kind, model)
            assert p.missing == [prices.label(
                model, prices.NOT_ITS_TABLE.format(kind=kind))], p.missing
    assert prices.of_reply(t, on("anthropic", "claude-opus-5-5",
                                 prompt_tokens=10, completion_tokens=1)
                           ).usd is not None
    assert t.rates("gpt-6.2-sol", "gateway") is None
    assert t.rates("gpt-6.2-sol", "openai") is t.rates("gpt-6.2-sol")
    assert t.source_of("gpt-6.2-sol", "gateway") is None


def test_a_gateway_is_priced_by_a_section_of_its_own_kind(tmp_path):
    path = tmp_path / "prices.yaml"
    path.write_text(
        "models: {}\nendpoints:\n  gateway:\n    source: my gateway's bill\n"
        "    checked: 2026-12-13\n    models:\n      gpt-6.2-sol:\n"
        "        input: 2.2\n        cache_read: 0.11\n        output: 11\n",
        encoding="utf-8")
    t = prices.load(path)
    assert prices.of_reply(t, on("gateway", "gpt-6.2-sol", prompt_tokens=1000000,
                                 completion_tokens=0)).usd == Decimal("2.2")
    assert prices.of_reply(t, on("openai", "gpt-6.2-sol", prompt_tokens=10,
                                 completion_tokens=1)).usd is None


SECTION = ("  {kind}:\n    source: {kind}'s page\n    checked: 2026-12-13\n"
           "    models:\n      gpt-6.2-sol:\n        input: {rate}\n"
           "        cache_read: 0\n        output: 1\n")


def both(tmp_path, gateway="3"):
    path = tmp_path / "prices.yaml"
    path.write_text("models: {}\nendpoints:\n"
                    + SECTION.format(kind="openai", rate="2")
                    + SECTION.format(kind="gateway", rate=gateway),
                    encoding="utf-8")
    return path


def test_one_table_prices_a_model_on_two_endpoint_kinds(tmp_path):
    t = prices.load(both(tmp_path))
    for kind, rate in (("openai", "2"), ("gateway", "3")):
        for model in ("gpt-6.2-sol", "gpt-6.2-sol-2026-11-04"):
            r = on(kind, model, prompt_tokens=1000000, completion_tokens=0)
            assert prices.of_reply(t, r).usd == Decimal(rate), (kind, model)
            assert t.source_of(model, kind) == (
                kind + "'s page, checked 2026-12-13")
            assert t.estimate(model, 1000000, 0, kind).usd == Decimal(rate)
        assert kind + "'s page" in t.named
    assert t.rates("gpt-6.2-sol", "local") is None


def test_a_call_over_an_unknown_kind_is_not_priced_by_either_of_two(
        tmp_path):
    t = prices.load(both(tmp_path))
    want = [prices.label("gpt-6.2-sol", prices.KIND_UNKNOWN)]
    r = on(None, "gpt-6.2-sol", prompt_tokens=10, completion_tokens=1)
    assert prices.of_reply(t, r).missing == want
    assert t.estimate("gpt-6.2-sol", 10, 1).missing == want
    (tmp_path / "same").mkdir()
    t = prices.load(both(tmp_path / "same", gateway="2.0"))
    assert prices.of_reply(t, r).usd is not None


def test_a_snapshot_one_kind_lists_apart_is_the_other_s_plain_id(tmp_path):
    path = both(tmp_path)
    path.write_text(path.read_text(encoding="utf-8")
                    + "      sol-old:\n        input: 9\n        cache_read: 0\n"
                    "        output: 1\n        ids: [gpt-6.2-sol-2026-11-04]\n",
                    encoding="utf-8")
    t = prices.load(path)
    dated = "gpt-6.2-sol-2026-11-04"
    assert t.rates(dated, "gateway").input == Decimal(9)
    assert t.rates(dated, "openai").input == Decimal(2)


def test_a_go_that_never_answered_is_estimated_at_its_own_kind(tmp_path,
                                                               monkeypatch):
    from agentweft.guardrails.budget import Budget
    from agentweft.providers.base import Reply
    from agentweft.runner import trace

    monkeypatch.setenv("PRICES", str(both(tmp_path)))
    r = Reply("", detail="timed out", model="gpt-6.2-sol", metered="estimate")
    r.endpoint, r.guess = "gateway", 1000000
    assert trace.one_go(prices.load(), r, None).usd == Decimal(3)
    b = Budget()
    b.charge("x" * 4000000, r, provider="openai-chat", error="timeout")
    assert b.usd_estimated == Decimal(3)


def test_a_route_and_a_codex_reply_say_their_own_kind(tmp_path, monkeypatch):
    from agentweft.providers import codex_cli, route

    monkeypatch.setenv("PRICES", str(both(tmp_path)))
    w = route.world({}, {})
    assert w.price("gpt-6.2-sol", "gateway")["input"] == "3"
    assert w.price("gpt-6.2-sol", "openai")["input"] == "2"
    p = codex_cli.CodexCli()
    p.endpoint = {"kind": "openai"}
    monkeypatch.setattr(p, "refuses", lambda: "")
    monkeypatch.setattr(p, "child_env", lambda: {})
    monkeypatch.setattr(p, "asked", lambda *a: Reply("ok"))
    assert p.ask("x").endpoint == "openai"


def test_a_model_named_in_two_sections_is_refused(tmp_path):
    path = tmp_path / "prices.yaml"
    path.write_text(
        "models:\n  m-twice:\n    input: 1\n    cache_write_5m: 1\n"
        "    cache_write_1h: 1\n    cache_read: 1\n    output: 1\n"
        "endpoints:\n  openai:\n    source: s\n    checked: c\n    models:\n"
        "      m-twice:\n        input: 1\n        cache_read: 1\n"
        "        output: 1\n", encoding="utf-8")
    try:
        prices.load(path)
    except ValueError as e:
        assert "m-twice" in str(e)
    else:
        raise AssertionError("a model priced twice was read")
