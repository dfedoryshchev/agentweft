"""how long each call's prompt cache is asked to live: five minutes, unless the
operator says otherwise, sessions are kept warm, or the step waits longer than
that on a command of its own."""
import copy
import sys

import pytest

sys.path.insert(0, ".")
from agentweft import providers
from agentweft.flow import spec
from agentweft.guardrails.gates.base import Result
from agentweft.evals.recording import Recorder
from agentweft.providers import connectors
from agentweft.runner import cachelife, engine, gating, router
from agentweft.runner.config import config

FIVE, HOUR = "5m", "1h"


def a_run(tmp_path, flow="build-feature", **keys):
    """-> a run of a shipped flow on the claude command, its flow and steps
    changed by `keys` ({"whole": {...}, "<step file>": {...}})."""
    place = tmp_path / "place"
    place.mkdir(exist_ok=True)
    fm = copy.deepcopy(config(flow))
    for name, said in keys.items():
        if name == "whole":
            fm.raw.update(said)
        else:
            next(s for s in fm.steps
                 if spec.step_id(s) == name + ".md").update(said)
    return engine.Run(flow, fm, {}, workdir=str(place))


def chosen(run, step, carried=True):
    used = run.provider_for(step)
    used.carry = {"from": None} if carried else None
    return cachelife.chosen(run, step, used)


# the words a flow or a connector may say


@pytest.mark.parametrize("said", ["2h", "", None, 5, ["5m"], "5M", "300"])
def test_a_flow_or_a_step_may_say_only_the_two_lifetimes(said):
    raw = {"name": "x", "cache": "5m", "steps": [{"role": "worker",
                                                  "cache": "1h"}]}
    assert spec.check(raw) == []
    raw["cache"] = raw["steps"][0]["cache"] = said
    assert spec.check(raw) == ["cache should be one of 5m, 1h",
                               "step 0: cache should be one of 5m, 1h"]


@pytest.mark.parametrize("name, block", [
    ("claude-sub", {}),
    ("mine", {"adapter": "claude-cli", "endpoint": {"kind": "anthropic"},
              "auth": {"kind": "login"}}),
    ("wire", {"adapter": "anthropic-messages",
              "endpoint": {"kind": "local", "base_url": "http://127.0.0.1:1"},
              "auth": {"kind": "none"}})])
def test_a_connector_may_say_only_the_two_lifetimes(name, block):
    assert connectors.check_connector(name, dict(block, cache="1h")) == []
    for said in ("2h", "", None, 60):
        assert connectors.check_connector(name, dict(block, cache=said)) == [
            "cache: should be one of 5m, 1h"]


@pytest.mark.parametrize("block", [
    {"adapter": "openai-chat", "endpoint": {"kind": "openai"},
     "auth": {"kind": "key", "file": "~/k.txt"}},
    {"adapter": "codex-cli", "endpoint": {"kind": "openai"},
     "auth": {"kind": "login"}},
    {"adapter": "stub", "auth": {"kind": "none"}}])
def test_a_connector_with_no_such_cache_may_not_say_one(block):
    bad = connectors.check_connector("x", dict(block, cache="1h"))
    assert bad == ["cache: " + block["adapter"] + " asks for no cache"
                   " lifetime; it belongs to claude-cli, anthropic-messages"]


@pytest.mark.parametrize("name", ["cli", "api"])
def test_an_inline_block_may_say_only_the_two_lifetimes(name):
    assert providers.build({"provider": name, "cache": "1h"}).own_cache() \
        == (HOUR, "its connector says so")
    with pytest.raises(ValueError, match="cache should be one of 5m, 1h"):
        providers.build({"provider": name, "cache": "2h"})


@pytest.mark.parametrize("name", sorted(providers.registry))
@pytest.mark.parametrize("said", ["banana", "", None])
def test_no_kind_of_inline_block_takes_another_word(name, said):
    with pytest.raises(ValueError, match="cache should be one of 5m, 1h"):
        providers.build({"provider": name, "cache": said})


# what is chosen when nobody says


@pytest.mark.parametrize("flow", ["build-feature", "fix-with-test"])
def test_every_step_of_a_shipped_flow_takes_five_minutes(tmp_path, flow):
    run = a_run(tmp_path, flow)
    assert {chosen(run, spec.step_id(s)) for s in run.fm.steps} == {
        (FIVE, "what carries its session on comes within five minutes, or too"
               " seldom to pay for an hour")}


def test_a_step_nothing_carries_on_takes_five_minutes_and_says_so(tmp_path):
    run = a_run(tmp_path)
    for step in ("tester.md", "retro", "acceptance"):
        assert chosen(run, step, carried=False) == (
            FIVE, "nothing carries its session on")


def test_keep_warm_keeps_every_session_it_may_warm_an_hour(tmp_path):
    run = a_run(tmp_path)
    run.keeps_warm = True
    assert chosen(run, "worker.md") == (
        HOUR, "--keep-warm holds its session for a late go")
    assert chosen(run, "worker.md", carried=False).span == FIVE


# a command the step waits on inside its own go


def suite(run, step, seconds, result=None):
    gate = next(g for g in run.gates_for(step) if g.name == "command")
    r = Result("command", True) if result is None else result
    r.seconds = seconds
    cachelife.noted(run, gate, r)


def test_a_suite_measured_past_five_minutes_is_a_wait_inside_the_go(tmp_path):
    run = a_run(tmp_path)
    assert chosen(run, "worker.md").span == FIVE
    suite(run, "worker.md", 412.3)
    assert chosen(run, "worker.md") == (
        HOUR, "its command gate took 412 s in this run, and it runs that"
              " command itself: a wait past five minutes inside its own go")
    assert chosen(run, "worker.md", carried=False).span == HOUR
    assert chosen(run, "reviewer.md").span == FIVE


@pytest.mark.parametrize("seconds", [None, 0, 24.7, 300])
def test_a_suite_an_hour_would_not_help_changes_nothing(tmp_path, seconds):
    run = a_run(tmp_path)
    before = chosen(run, "worker.md")
    suite(run, "worker.md", seconds)
    assert chosen(run, "worker.md") == before


@pytest.mark.parametrize("seconds", [3600, 9000])
def test_a_suite_measured_past_the_hour_too_says_why_it_gets_no_hour(
        tmp_path, seconds):
    run = a_run(tmp_path, worker=slow_gate(7200))
    run.timeout = 14400
    suite(run, "worker.md", seconds)
    said = (FIVE, "its command gate took " + str(seconds) + " s in this run,"
                  " and it runs that command itself: a wait an hour's cache"
                  " does not outlive either")
    assert chosen(run, "worker.md") == said
    assert chosen(run, "worker.md", carried=False) == said
    run.keeps_warm = True
    assert chosen(run, "worker.md").span == HOUR


def test_a_wait_past_the_hour_does_not_hide_one_an_hour_covers(tmp_path):
    slow = [{"gate": "command", "command": ["check", c], "timeout": 7200}
            for c in "ab"]
    run = a_run(tmp_path, worker={"gates": slow})
    for g, seconds in zip(run.gates_for("worker.md"), (9000, 400)):
        r = Result("command", True)
        r.seconds = seconds
        cachelife.noted(run, g, r)
    got = chosen(run, "worker.md")
    assert got.span == HOUR and "took 400 s" in got.why


def test_a_gate_that_did_not_run_its_command_is_no_measure(tmp_path):
    run = a_run(tmp_path)
    suite(run, "worker.md", 412, Result("command", True, skipped=True))
    suite(run, "worker.md", 412, Result("command", False, broke=True))
    assert chosen(run, "worker.md").span == FIVE


def slow_gate(timeout):
    return {"gates": [{"gate": "command", "command": ["check", "all"],
                       "timeout": timeout}]}


def test_the_flows_own_timeout_speaks_until_the_run_has_measured(tmp_path):
    run = a_run(tmp_path, worker=slow_gate(1200))
    assert chosen(run, "worker.md") == (
        HOUR, "its command gate is given 1200 s, and it runs that command"
              " itself: a wait past five minutes inside its own go")
    suite(run, "worker.md", 40)
    assert chosen(run, "worker.md").span == FIVE


@pytest.mark.parametrize("timeout, span", [
    (300, FIVE), (301, HOUR), (3600, HOUR), (7200, HOUR), (True, FIVE),
    ("1200", FIVE), (None, FIVE)])
def test_a_ceiling_of_an_hour_or_more_may_still_come_back_within_it(
        tmp_path, timeout, span):
    run = a_run(tmp_path, worker=slow_gate(timeout))
    run.timeout = 7200
    got = chosen(run, "worker.md")
    assert got.span == span
    assert ("is given " + str(timeout) + " s" in got.why) == (span == HOUR)


def test_a_provider_that_runs_no_command_waits_on_none(tmp_path):
    run = a_run(tmp_path, worker=dict(slow_gate(1200), provider={
        "provider": "api", "model": "m"}))
    got = chosen(run, "worker.md")
    assert got.span == FIVE and "gate" not in got.why
    suite(run, "worker.md", 412)
    assert chosen(run, "worker.md") == got


def test_a_recorded_step_is_chosen_for_as_the_step_it_records(tmp_path):
    for tools, span in ((None, HOUR), (["read", "edit"], FIVE)):
        keys = dict(slow_gate(1200), **({"tools": tools} if tools else {}))
        run = a_run(tmp_path, worker=keys)
        used = Recorder(run.provider_for("worker.md"))
        used.carry = {"from": None}
        assert cachelife.chosen(run, "worker.md", used).span == span


def test_a_step_cut_at_five_minutes_cannot_wait_longer_inside_its_go(
        tmp_path):
    run = a_run(tmp_path, worker=slow_gate(1200))
    run.timeout = 300
    assert chosen(run, "worker.md").span == FIVE


def test_a_step_with_no_shell_runs_no_command_itself(tmp_path):
    keys = dict(slow_gate(1200), tools=["read", "edit"])
    run = a_run(tmp_path, worker=keys)
    assert chosen(run, "worker.md").span == FIVE


def test_the_seconds_a_gate_took_are_kept_as_the_step_is_checked(
        tmp_path, monkeypatch):
    run = a_run(tmp_path, worker=slow_gate(1200))
    monkeypatch.setattr(run, "held", lambda g, s: lambda text: Result(
        g.name, True))
    from agentweft.runner.handoff import Handoff

    gating.check_step(run, router.Router(run.fm), "worker.md",
                      Handoff("worker", "done", "", meta={}))
    assert chosen(run, "worker.md").span == FIVE


# what a flow or a connector says goes before what the run would choose


def test_a_step_says_over_its_flow_and_a_flow_over_its_connector(tmp_path):
    run = a_run(tmp_path, whole={"cache": "5m"}, worker={"cache": "1h"})
    assert chosen(run, "worker.md") == (HOUR, "the step says so")
    assert chosen(run, "tester.md") == (FIVE, "the flow says so")
    assert chosen(run, "retro", carried=False) == (FIVE, "the flow says so")
    run = a_run(tmp_path)
    run.provider_for("worker.md").opts["cache"] = "1h"
    assert chosen(run, "worker.md") == (HOUR, "its connector says so")


@pytest.mark.parametrize("block", [
    {"provider": "fake"}, {"provider": "cli", "command": "sometool"}])
def test_a_provider_with_no_such_cache_is_asked_for_none(tmp_path, block):
    run = a_run(tmp_path, whole={"cache": "1h"})
    used = providers.build(block)
    assert cachelife.chosen(run, "worker.md", used) is None


def test_a_messages_call_that_carries_nothing_marks_no_block(tmp_path):
    run = a_run(tmp_path)
    used = providers.build({"provider": "api", "model": "m"})
    assert cachelife.chosen(run, "worker.md", used) is None
    used.carry = {"from": None}
    assert cachelife.chosen(run, "worker.md", used).span == FIVE


def test_every_call_of_a_run_is_told_its_lifetime_before_it_is_made(
        tmp_path, monkeypatch):
    run = a_run(tmp_path, tester={"cache": "1h"})
    seen = []

    def call(prompt, timeout=None, cap=3, step="?", provider=None):
        seen.append((step, provider.cache.span))
        return engine.Answer("ok", False)

    monkeypatch.setattr(engine, "call", call)
    for step, carry in (("tester.md", {"from": None}), ("retro", None)):
        used = run.provider_for(step)
        used.carry = carry
        run.ask("prompt for " + step, step, used)
    assert seen == [("tester.md", HOUR), ("retro", FIVE)]
