"""the lifetime a run chose for a call's prompt cache, as the provider hands it
on, as the step's line keeps it, and as an estimate is priced by it."""
import json
import sys
from decimal import Decimal

import pytest
from conftest import answering
from test_cache_life import a_run, chosen, slow_gate
from test_continue import (FIRST, NOTES, REDO, USED, WHOLE_COST, Did, api,
                           claude, lines, replay, result)
from test_written_again import made_up, request, used

sys.path.insert(0, ".")
from agentweft import providers
from agentweft.evals import recording
from agentweft.guardrails import prices
from agentweft.guardrails.budget import Budget
from agentweft.providers import base, cli_provider, connectors
from agentweft.providers.base import Life, Reply
from agentweft.runner import cachelife, trace, warm

__all__ = ["replay", "api"]

MAIN = "CLAUDE_CODE_PROMPT_CACHE_TTL"
SUB = "CLAUDE_CODE_SUBAGENT_PROMPT_CACHE_TTL"
KEY = "decoy-file-key-for-tests"


@pytest.fixture(autouse=True)
def quiet_shell(monkeypatch):
    for name in (MAIN, SUB):
        monkeypatch.delenv(name, raising=False)


def on(tmp_path, auth):
    """-> the claude command on a login, a key, a bearer key or no
    connector."""
    if auth == "inherit":
        return claude()
    key = tmp_path / "k.txt"
    key.write_text(KEY + "\n", encoding="utf-8")
    how = {"login": {"kind": "login"},
           "key": {"kind": "key", "file": str(key)},
           "bearer": {"kind": "key", "file": str(key), "scheme": "bearer"}}
    p = providers.build(connectors.resolve("mine", {
        "adapter": "claude-cli", "endpoint": {"kind": "anthropic"},
        "auth": how[auth]}))
    p.child_home = tmp_path / "home"
    return p


# the cli


@pytest.mark.parametrize("span", ["5m", "1h"])
@pytest.mark.parametrize("auth", ["inherit", "login", "key", "bearer"])
def test_the_cli_is_started_with_the_lifetime_the_run_chose(tmp_path, auth,
                                                            span):
    p = on(tmp_path, auth)
    p.cache = Life(span, "")
    env = p.child_env()
    assert env[MAIN] == span
    assert env[SUB] == "5m"


def test_a_lifetime_the_operator_set_for_subagents_stays(tmp_path,
                                                         monkeypatch):
    monkeypatch.setenv(SUB, "1h")
    monkeypatch.setenv(MAIN, "1h")
    p = on(tmp_path, "login")
    p.cache = Life("5m", "")
    env = p.child_env()
    assert (env[MAIN], env[SUB]) == ("5m", "1h")


def test_a_call_nobody_chose_for_starts_as_it_did(tmp_path):
    assert MAIN not in on(tmp_path, "login").child_env()
    assert on(tmp_path, "key").child_env()[MAIN] == "1h"


def test_a_connectors_own_lifetime_holds_outside_a_run_too(tmp_path):
    p = on(tmp_path, "login")
    p.opts["cache"] = "1h"
    assert p.child_env()[MAIN] == "1h"


def test_another_command_is_told_of_no_cache():
    p = providers.build({"provider": "cli", "command": "sometool"})
    p.cache = Life("5m", "")
    env = p.child_env()
    assert MAIN not in env and SUB not in env


@pytest.mark.parametrize("lifetime, span", [(warm.LIFETIME, "1h"),
                                            (warm.SHORT, "5m")])
def test_a_warm_call_asks_for_the_lifetime_its_session_was_kept_at(
        monkeypatch, lifetime, span):
    from test_keep_warm import Waiting

    seen = []

    def call(argv, env=None, **kw):
        seen.append(env[MAIN])
        return cli_provider.Ran(0, result(USED, WHOLE_COST).decode(), "", 0)

    monkeypatch.setattr(cli_provider, "call", call)
    p = claude()
    p.cache = Life("5m" if span == "1h" else "1h", "the call before it")
    run = Waiting({"worker.md": {"id": "s-1", "usage": None, "cost": 0,
                                 "at": 0, "lifetime": lifetime}}, p)
    warm.Warmer(run).tick(now=lifetime - 1)
    assert seen == [span]


# the messages api


@pytest.mark.parametrize("span", ["5m", "1h"])
def test_the_messages_api_marks_its_block_with_it(api, span):
    p, sent = api
    p.carry = {"from": None}
    p.cache = Life(span, "")
    first = p.ask("the whole prompt")
    last = sent.bodies[0]["messages"][-1]["content"][-1]
    assert last["cache_control"] == {"type": "ephemeral", "ttl": span}
    p.warm({"from": first.session, "effort": "", "cache": "1h"})
    last = sent.bodies[1]["messages"][-1]["content"][-1]
    assert last["cache_control"] == {"type": "ephemeral", "ttl": "1h"}


# the record


def test_the_runs_manifest_says_each_calls_lifetime_and_why(replay,
                                                            monkeypatch):
    import test_continue

    seen = []

    def seeing(run):
        real = answering(run)

        def call(argv, env=None, **kw):
            seen.append(env[MAIN])
            return real(argv, env=env, **kw)
        return call

    monkeypatch.setattr(test_continue, "answering", seeing)
    replay({"worker.md": [FIRST, NOTES],
            "reviewer.md": [REDO, "VERDICT: ok\n\n" + NOTES]},
           worker_keys="    cache: 1h\n")
    assert seen == ["1h", "5m", "1h", "5m"]
    said = test_continue.last_manifest()["cache"]
    assert said["worker.md"] == [{"for": "1h",
                                  "why": "the step says so"}] * 2
    assert [c["for"] for c in said["reviewer.md"]] == ["5m", "5m"]
    assert "carries its session on" in said["reviewer.md"][0]["why"]
    # the retro reads the step lines, and what it is handed does not move
    assert not any("cache" in l for l in lines())


def lived(replay, monkeypatch, usages, says=(FIRST, NOTES), folder=None):
    """-> how long the worker's session is noted to live once its two goes
    said `usages`."""
    import test_continue

    goes = []
    real = test_continue.Cli.run

    def run(self, argv, **kw):
        if self.step == "worker.md" and "-p" in argv:
            goes.append(1)
        monkeypatch.setattr(test_continue, "PER_CALL",
                            usages[min(len(goes), 2) - 1])
        return real(self, argv, **kw)

    monkeypatch.setattr(test_continue.Cli, "run", run)
    replay({"worker.md": list(says),
            "reviewer.md": [REDO, "VERDICT: ok\n\n" + NOTES]}, folder=folder)
    return test_continue.last_manifest()["sessions"]["worker.md"]["lifetime"]


@pytest.mark.parametrize("first, second, read, kept", [
    ("1h", "5m", 40000, warm.SHORT), ("5m", "1h", 40000, warm.SHORT),
    ("1h", "1h", 40000, warm.LIFETIME), ("5m", "5m", 40000, warm.SHORT),
    ("5m", "1h", 0, warm.LIFETIME), ("1h", "5m", 0, warm.SHORT),
    ("5m", "1h", None, warm.SHORT)])
def test_a_session_lives_as_long_as_the_shortest_part_its_last_go_used(
        replay, monkeypatch, first, second, read, kept):
    again = used(read, 1000, life=second)
    if read is None:
        del again["cache_read_input_tokens"]
    assert lived(replay, monkeypatch,
                 [used(0, 40000, life=first), again]) == kept


@pytest.mark.parametrize("read, kept", [
    (6000, warm.LIFETIME), (5000, warm.LIFETIME), (0, warm.LIFETIME),
    (6001, warm.SHORT), (40500, warm.SHORT)])
def test_a_go_that_found_only_what_others_cached_read_nothing_of_its_session(
        replay, tmp_path, monkeypatch, read, kept):
    # the go's later requests read what its first one wrote, so its summed
    # usage always says it read something
    says = [Did(FIRST, [request(1, used(6000, 34000)),
                        request(2, used(40000, 500))]),
            Did(NOTES, [request(3, used(read, 41000 - read, life="1h")),
                        request(4, used(41000, 300, life="1h"))])]
    assert lived(replay, monkeypatch,
                 [used(46000, 34500), used(47000, 35300, life="1h")], says,
                 tmp_path / "projects" / "a-place") == kept


def test_a_failed_request_the_cli_wrote_down_says_nothing_of_the_session(
        replay, tmp_path, monkeypatch):
    says = [Did(FIRST, [request(1, used(6000, 34000))]),
            Did(NOTES, [made_up(2), request(3, used(40000, 500, life="1h"))])]
    assert lived(replay, monkeypatch,
                 [used(6000, 34000), used(40000, 500, life="1h")], says,
                 tmp_path / "projects" / "a-place") == warm.SHORT


def test_a_transcript_with_no_earlier_go_in_it_tells_nothing_of_one():
    one = ("m", used(0, 9))
    assert base.came_back([one], 0) is None
    assert base.came_back([], 0) is None
    assert base.came_back([one, ("m", {})], 1) is None
    assert base.came_back([one, ("m", None)], 1) is None
    assert base.came_back([one, ("m", used(-9, 9))], 1) is None
    assert base.came_back([one, ("m", used(0, 9))], 1) is False
    assert base.came_back([one, ("m", used(9, 1))], 1) is True


# the operator's own lifetime


WHY = MAIN + " in the operator's environment says so"


def test_the_operators_lifetime_goes_before_what_the_run_would_choose(
        tmp_path, monkeypatch):
    run = a_run(tmp_path, worker=slow_gate(1200))
    monkeypatch.setenv(MAIN, "5m")
    run.keeps_warm = True
    assert chosen(run, "worker.md") == chosen(run, "tester.md") == ("5m", WHY)
    assert chosen(run, "retro", carried=False) == ("5m", WHY)
    monkeypatch.setenv(MAIN, " 1h ")
    run.keeps_warm = False
    assert chosen(run, "tester.md") == ("1h", WHY)


def test_a_cache_word_goes_before_the_operators_lifetime(tmp_path,
                                                         monkeypatch):
    monkeypatch.setenv(MAIN, "1h")
    run = a_run(tmp_path, worker={"cache": "5m"})
    assert chosen(run, "worker.md") == ("5m", "the step says so")
    run.provider_for("tester.md").opts["cache"] = "5m"
    assert chosen(run, "tester.md") == ("5m", "its connector says so")
    run = a_run(tmp_path, whole={"cache": "5m"})
    assert chosen(run, "tester.md") == ("5m", "the flow says so")


@pytest.mark.parametrize("word", ["", "2h", "3600"])
def test_a_word_the_cli_has_no_lifetime_for_is_not_the_operators_choice(
        tmp_path, monkeypatch, word):
    monkeypatch.setenv(MAIN, word)
    run = a_run(tmp_path)
    got = chosen(run, "tester.md")
    assert got.span == "5m" and MAIN not in got.why
    assert cachelife.operators(run) == ""


def test_the_operators_lifetime_is_the_clis_alone(tmp_path, monkeypatch):
    monkeypatch.setenv(MAIN, "1h")
    run = a_run(tmp_path, worker={"provider": {"provider": "api",
                                               "model": "m"}})
    assert chosen(run, "worker.md").span == "5m"
    other = providers.build({"provider": "cli", "command": "sometool"})
    assert other.cache_life() is None
    assert on(tmp_path, "key").child_env()[MAIN] == "1h"
    monkeypatch.setenv(MAIN, "5m")
    assert on(tmp_path, "key").child_env()[MAIN] == "5m"


@pytest.mark.parametrize("flow_says", ["", "cache: 5m\n"])
def test_a_run_says_the_operators_lifetime_holds_and_keeps_it_as_the_why(
        replay, monkeypatch, capsys, flow_says):
    import test_continue

    monkeypatch.setenv(MAIN, "1h")
    if flow_says:
        real = test_continue.a_flow

        def a_flow(root, *a):
            real(root, *a)
            path = root / "resumer" / "flow.yaml"
            path.write_text(path.read_text(encoding="utf-8") + flow_says,
                            encoding="utf-8")
        monkeypatch.setattr(test_continue, "a_flow", a_flow)
    replay({"worker.md": [NOTES], "reviewer.md": ["VERDICT: ok\n\n" + NOTES]})
    line = ("prompt cache: 1h wherever no `cache:` says otherwise, since "
            + MAIN + " in the operator's environment says so")
    out = capsys.readouterr().out.split("\n")
    assert out.count(line) == (0 if flow_says else 1)
    assert test_continue.last_manifest()["cache"]["worker.md"] == [
        {"for": "5m", "why": "the flow says so"} if flow_says
        else {"for": "1h", "why": WHY}]


# an estimate


@pytest.fixture
def table(tmp_path):
    path = tmp_path / "prices.yaml"
    path.write_text(json.dumps({"source": "here", "checked": "today",
                                "models": {"m": {
                                    "input": 4, "cache_write_5m": 5,
                                    "cache_write_1h": 8, "cache_read": 1,
                                    "output": 20}}}), encoding="utf-8")
    return prices.load(path)


@pytest.mark.parametrize("life, usd", [(None, "4"), ("5m", "5"), ("1h", "8"),
                                       ("12h", "4")])
def test_an_estimate_prices_the_prompt_as_a_write_of_its_lifetime(table, life,
                                                                  usd):
    assert table.estimate("m", 1000000, 0, life=life).usd == Decimal(usd)


@pytest.mark.parametrize("life", [None, "5m", "1h"])
def test_an_estimate_too_large_to_count_is_unpriced_at_any_lifetime(life):
    huge = prices.Table({"models": {"m": dict.fromkeys(
        ("input", "output", "cache_read", "cache_write_5m",
         "cache_write_1h"), "1e40")}}, "t")
    paid = huge.estimate("m", 1000, 0, life=life)
    assert (paid.usd, paid.missing) == (
        None, [prices.label("m", prices.TOO_LARGE)])


def test_a_go_that_said_no_usage_is_charged_by_its_lifetime(table):
    for metered, error in (("estimate", "transient"), (None, "transient"),
                           (None, None)):
        reply = Reply("" if error else "x" * 4, metered=metered)
        reply.lifetime = Life("1h", "")
        spent = Budget(prices=table)
        spent.charge("x" * 4000, reply, error=error, model="m")
        assert spent.usd == Decimal("0.008") + (
            Decimal(0) if error else Decimal("0.00002"))
        plain = Budget(prices=table)
        reply.lifetime = None
        plain.charge("x" * 4000, reply, error=error, model="m")
        assert plain.usd < spent.usd


@pytest.mark.parametrize("life", [Life("1h", "x"), Life("5m", "y"), None])
@pytest.mark.parametrize("error", ["transient", None])
def test_a_replayed_go_nobody_counted_is_priced_as_the_recorded_one(
        table, life, error):
    reply = Reply("" if error else "x" * 4, model="m", metered="estimate",
                  guess=1000)
    reply.lifetime = life
    back = recording.reply_of(json.loads(json.dumps(recording.kept(reply))))
    assert back.lifetime == life
    spent = []
    for one in (reply, back):
        b = Budget(prices=table)
        b.charge("x" * 4000, one, error=error, model="m")
        spent.append((b.usd, trace.one_go(table, one, "m").usd))
    assert spent[0] == spent[1]


def test_a_recorded_call_that_asked_for_no_lifetime_keeps_no_word_of_it():
    assert "lifetime" not in recording.kept(Reply("ok"))


def test_a_steps_cost_and_the_budget_estimate_the_same(table):
    reply = Reply("", metered="estimate", guess=1000)
    reply.lifetime = Life("5m", "")
    assert trace.one_go(table, reply, "m").usd == Decimal("0.005")


def test_a_call_that_timed_out_says_the_lifetime_it_was_asked_for(
        fake_cli, monkeypatch):
    def cut(argv, **kw):
        return cli_provider.Ran(None, "", "", 0, timed_out=True)

    monkeypatch.setattr(cli_provider, "call", cut)
    p = claude()
    p.cache = Life("5m", "because")
    assert p.ask("x", timeout=1).lifetime == ("5m", "because")
