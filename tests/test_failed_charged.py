"""a failed go the provider gave no usage for is charged an estimate from its
prompt against the token cap when it may have reached a model; a go that was
never sent, or whose own record says no model worked on it, costs nothing; a
model outside the price table still counts against both caps."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import budget as budget_mod
from agentweft.guardrails import prices
from agentweft.guardrails.budget import Budget
from agentweft.providers.base import Reply, Usage

PROMPT = "x" * 400


def failed(metered=None, usage=None, model=None):
    r = Reply("", detail="exit 1", usage=usage, model=model)
    r.metered = metered
    return r


def test_a_failed_go_with_no_usage_is_charged_an_estimate_of_its_prompt():
    b = Budget(max_tokens=50, prices=prices.load())
    b.charge(PROMPT, failed(), error="transient")
    assert b.calls == 1
    assert b.estimated == len(PROMPT) // budget_mod.CHARS_PER_TOKEN
    assert b.estimated_calls == 1
    assert b.unreported == {"transient": 1}
    assert b.over() and "token cap" in b.over()
    assert "1 failed call estimated from the prompt (transient x1)" in \
        b.summary()


@pytest.mark.parametrize("error", ["transient", "fatal", "blocked"])
def test_every_kind_of_failure_with_no_usage_is_estimated(error):
    b = Budget(prices=prices.load())
    b.charge(PROMPT, failed(), error=error)
    assert b.capped == 100


def test_a_go_that_was_never_sent_costs_nothing():
    b = Budget(max_tokens=1, prices=prices.load())
    b.charge(PROMPT, failed(metered=budget_mod.UNSENT), error="fatal")
    assert b.estimated == 0 and b.capped == 0
    assert b.unsent == {"fatal": 1} and b.unreported == {}
    assert b.calls == 1
    assert b.over() is None
    assert "1 call never sent, charged 0 (fatal x1)" in b.summary()


def test_what_a_failed_go_was_charged_survives_a_resume():
    b = Budget(prices=prices.load())
    b.charge(PROMPT, failed(), error="transient")
    b.charge(PROMPT, failed(metered=budget_mod.UNSENT), error="fatal")
    again = Budget(prices=prices.load()).restore(b.saved())
    assert (again.unreported, again.unsent, again.capped) == (
        {"transient": 1}, {"fatal": 1}, 100)


def test_a_timed_out_go_is_still_estimated_once():
    b = Budget(prices=prices.load())
    b.charge(PROMPT, failed(metered="estimate"), error="transient")
    assert b.estimated == 100 and b.estimated_calls == 1
    assert b.unreported == {}


def test_a_refused_go_counted_at_zero_is_still_not_a_call():
    b = Budget(prices=prices.load())
    b.charge(PROMPT, failed(usage=Usage({"input_tokens": 0, "output_tokens": 0})), error="outage")
    assert b.calls == 0 and b.refused_calls == 1 and b.capped == 0


def test_a_model_outside_the_price_table_counts_against_both_caps():
    """the caps are calls and tokens, and both read an unpriced model's go:
    only the money total says it could not be priced."""
    b = Budget(max_calls=1, max_tokens=100, prices=prices.load())
    r = Reply("ok", usage=Usage({"input_tokens": 150, "output_tokens": 20}),
              model="a-model-no-table-has")
    b.charge(PROMPT, r)
    b.charge(PROMPT, r)
    assert b.capped == 340
    assert b.unpriced == {prices.label("a-model-no-table-has"): 2}
    assert b.money()["usd"] is None
    assert "call cap" in b.over()


@pytest.mark.parametrize("raised", [FileNotFoundError, PermissionError])
def test_the_cli_marks_a_go_it_never_started_unsent(tmp_path, monkeypatch,
                                                    raised):
    from agentweft import providers
    from agentweft.providers import cli_provider

    def cannot(*a, **k):
        raise raised("cannot start")

    monkeypatch.setattr(cli_provider, "call", cannot)
    p = providers.build({"provider": "cli", "command": "echo"})
    p.where = str(tmp_path)
    r = p.ask("hello", timeout=5)
    assert not r
    assert r.metered == budget_mod.UNSENT


def an_api(tmp_path, monkeypatch, handle):
    import httpx

    from agentweft import providers

    monkeypatch.setenv("API_KEY", "decoy-api-key-0000000000000001")
    p = providers.build({"provider": "api", "url": "https://checks.example/v1",
                         "model": "m-1"}, where=str(tmp_path))
    p.transport = httpx.MockTransport(handle)
    return p


def status(code, text):
    import httpx

    return lambda request: httpx.Response(code, text=text)


def test_three_rate_limited_goes_charge_nothing_and_trip_no_cap(
        tmp_path, monkeypatch):
    p = an_api(tmp_path, monkeypatch, status(
        429, '{"type":"error","error":{"type":"rate_limit_error"}}'))
    b = Budget(max_tokens=30000, prices=prices.load())
    prompt = "x" * 60000
    for _ in range(3):
        r = p.ask(prompt, timeout=5)
        assert not r and r.retryable
        b.charge(prompt, r, provider="api", error="transient")
    assert b.tokens == 0 and b.over() is None
    assert b.calls == 3 and b.unreported == {}
    assert b.unworked == {"transient": 3}
    assert "3 calls no model worked on, charged 0 (transient x3)" in \
        b.summary()


@pytest.mark.parametrize("code,text", [
    (400, '{"type":"error","error":{"type":"invalid_request_error",'
          '"message":"prompt is too long: 250000 tokens > 200000 maximum"}}'),
    (401, '{"type":"error","error":{"type":"authentication_error"}}'),
    (403, '{"type":"error","error":{"type":"permission_error"}}'),
    (404, '{"type":"error","error":{"type":"not_found_error"}}'),
    (429, "rate limited"),
])
def test_a_4xx_status_is_a_go_no_model_worked_on(
        tmp_path, monkeypatch, code, text):
    r = an_api(tmp_path, monkeypatch, status(code, text)).ask("go", timeout=5)
    assert not r
    assert r.metered == budget_mod.NO_WORK


@pytest.mark.parametrize("code,text", [
    (408, "request timeout"),
    (500, "internal"),
    (502, "bad gateway"),
    (503, "unavailable"),
    (504, "gateway timeout"),
    (529, '{"type":"error","error":{"type":"overloaded_error"}}'),
])
def test_a_timeout_or_5xx_status_may_have_reached_a_model_and_is_estimated(
        tmp_path, monkeypatch, code, text):
    r = an_api(tmp_path, monkeypatch, status(code, text)).ask(PROMPT,
                                                               timeout=5)
    assert not r and r.metered != budget_mod.NO_WORK
    b = Budget(prices=prices.load())
    b.charge(PROMPT, r, error="transient")
    assert b.estimated == len(PROMPT) // budget_mod.CHARS_PER_TOKEN


@pytest.mark.parametrize("kind", ["gateway", "local"])
@pytest.mark.parametrize("code", [400, 401, 429, 502, 504])
def test_any_status_through_a_gateway_or_local_server_is_estimated(
        tmp_path, monkeypatch, code, kind):
    p = an_api(tmp_path, monkeypatch, status(code, "upstream said no"))
    p.endpoint = {"kind": kind, "base_url": "https://checks.example"}
    r = p.ask(PROMPT, timeout=5)
    assert not r and r.metered != budget_mod.NO_WORK


@pytest.mark.parametrize("raised", ["ConnectError", "ConnectTimeout",
                                    "PoolTimeout"])
def test_a_go_that_never_connected_is_one_no_model_worked_on(
        tmp_path, monkeypatch, raised):
    import httpx

    def handle(request):
        raise getattr(httpx, raised)("no route", request=request)

    r = an_api(tmp_path, monkeypatch, handle).ask("go", timeout=5)
    assert not r and r.metered == budget_mod.NO_WORK


@pytest.mark.parametrize("raised", ["ReadTimeout", "ReadError",
                                    "RemoteProtocolError"])
def test_a_go_that_may_have_reached_a_model_is_still_estimated(
        tmp_path, monkeypatch, raised):
    import httpx

    def handle(request):
        raise getattr(httpx, raised)("cut off", request=request)

    r = an_api(tmp_path, monkeypatch, handle).ask("x" * 400, timeout=5)
    assert not r and r.metered is None
    b = Budget(prices=prices.load())
    b.charge("x" * 400, r, error="transient")
    assert b.estimated == 100 and b.unreported == {"transient": 1}


def test_a_go_no_model_worked_on_survives_a_resume():
    b = Budget(prices=prices.load())
    b.charge(PROMPT, failed(metered=budget_mod.NO_WORK), error="transient")
    again = Budget(prices=prices.load()).restore(b.saved())
    assert (again.unworked, again.calls, again.capped) == (
        {"transient": 1}, 1, 0)


def a_cli(tmp_path, monkeypatch, code, out, err, wrote=None, session=False):
    """a claude cli that exits `code`. `wrote` is what its transcript holds:
    None (no file), "prompt" (the user row only) or "usage" (an assistant
    row with usage too). `session` gives the go a session id of its own, so
    the transcript is read by that id, else by the prompt it starts with."""
    import json

    from agentweft import providers
    from agentweft.runner import handoff

    projects = tmp_path / "projects"
    (projects / "p").mkdir(parents=True)
    monkeypatch.setattr(handoff, "PROJECTS", str(projects))
    monkeypatch.setattr(handoff, "HOMES", [])

    def transport(argv, stdin, env):
        sid = argv[argv.index("--session-id") + 1] \
            if "--session-id" in argv else "s-made"
        rows = []
        if wrote:
            rows.append({"type": "user", "sessionId": sid,
                         "message": {"role": "user", "content": stdin or ""}})
        if wrote == "usage":
            rows.append({"type": "assistant", "sessionId": sid,
                         "message": {"id": "m1", "role": "assistant",
                                     "model": "m-1", "content": [],
                                     "usage": {"input_tokens": 9,
                                               "output_tokens": 0}}})
        if rows:
            (projects / "p" / (sid + ".jsonl")).write_text(
                "".join(json.dumps(r) + "\n" for r in rows),
                encoding="utf-8")
        return code, out, err

    p = providers.build({"provider": "cli", "command": "claude"})
    p.where = str(tmp_path)
    p.transport = transport
    if session:
        p.carry = {}
    return p


@pytest.mark.parametrize("session", [False, True])
def test_a_cli_exit_with_no_transcript_and_no_output_is_no_work(
        tmp_path, monkeypatch, session):
    r = a_cli(tmp_path, monkeypatch, 1, "", "overloaded",
              session=session).ask("go", timeout=5)
    assert not r and r.metered == budget_mod.NO_WORK


@pytest.mark.parametrize("session", [False, True])
def test_a_cli_exit_whose_transcript_folder_cannot_be_read_is_estimated(
        tmp_path, monkeypatch, session):
    import os

    p = a_cli(tmp_path, monkeypatch, 1, "", "overloaded", session=session)
    projects = str(tmp_path / "projects")
    listing = os.scandir

    def refused(path="."):
        if os.fspath(path).startswith(projects):
            raise PermissionError("access is denied")
        return listing(path)

    monkeypatch.setattr(os, "scandir", refused)
    r = p.ask(PROMPT, timeout=5)
    assert not r and r.metered != budget_mod.NO_WORK
    b = Budget(prices=prices.load())
    b.charge(PROMPT, r, error="transient")
    assert b.estimated == len(PROMPT) // budget_mod.CHARS_PER_TOKEN


@pytest.mark.parametrize("session", [False, True])
def test_a_cli_exit_whose_transcript_file_cannot_be_read_is_estimated(
        tmp_path, monkeypatch, session):
    from agentweft.providers import cli_provider

    p = a_cli(tmp_path, monkeypatch, 1, "", "overloaded", wrote="prompt",
              session=session)

    def unreadable(path):
        raise PermissionError("access is denied")

    monkeypatch.setattr(cli_provider, "rows_of", unreadable)
    r = p.ask(PROMPT, timeout=5)
    assert not r and r.metered != budget_mod.NO_WORK


@pytest.mark.parametrize("session", [False, True])
def test_a_cli_exit_whose_transcript_holds_the_prompt_alone_is_estimated(
        tmp_path, monkeypatch, session):
    r = a_cli(tmp_path, monkeypatch, 1, "", "Error: socket hang up",
              wrote="prompt", session=session).ask(PROMPT, timeout=5)
    assert not r and r.metered != budget_mod.NO_WORK
    b = Budget(prices=prices.load())
    b.charge(PROMPT, r, error="transient")
    assert b.estimated == len(PROMPT) // budget_mod.CHARS_PER_TOKEN


def test_a_cli_exit_that_printed_something_is_still_estimated(
        tmp_path, monkeypatch):
    r = a_cli(tmp_path, monkeypatch, 1, "partial text", "").ask("go",
                                                                 timeout=5)
    assert not r and r.metered is None


@pytest.mark.parametrize("session", [False, True])
def test_a_cli_exit_with_a_transcript_reads_it(tmp_path, monkeypatch,
                                               session):
    r = a_cli(tmp_path, monkeypatch, 1, "", "overloaded", wrote="usage",
              session=session).ask("go", timeout=5)
    assert r.metered == "transcript"
    assert r.usage.input_tokens == 9


def test_the_api_marks_a_go_with_no_key_unsent(monkeypatch):
    from agentweft import providers

    monkeypatch.delenv("API_KEY", raising=False)
    p = providers.build({"provider": "api", "url": "https://checks.example/v1",
                         "model": "m"})
    r = p.ask("hello", timeout=5)
    assert not r
    assert r.metered == budget_mod.UNSENT
