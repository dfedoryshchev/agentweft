"""a go that never answered, of a call that asked no model by name, is
estimated at the rates of the model another go of the same call says
answered, never left unpriced as "no model named": the acceptance call of a
run on the cli's own model failed once and answered on the retry, and its
first go went unpriced."""
import sys
from decimal import Decimal
from types import SimpleNamespace

sys.path.insert(0, ".")
from agentweft.guardrails import prices
from agentweft.guardrails.budget import Budget
from agentweft.providers.base import Reply, Usage
from agentweft.runner import trace
from agentweft.runner.engine import Answer
from agentweft.runner.run import Run

OPUS = "claude-opus-5-5"
PROMPT = "x" * 400


def gone(model=None):
    return Reply("", detail="timed out", metered="estimate", guess=100,
                 model=model)


def answered(model=OPUS):
    return Reply("ok", usage=Usage({"input_tokens": 10, "output_tokens": 2}),
                 cost=0.01, model=model)


def attempt(*replies):
    a = trace.Attempt()
    a.replies = list(replies)
    return a


def estimate(model, tokens=100):
    return prices.load().estimate(model, tokens, 0).usd


def test_the_step_line_prices_a_lost_go_by_the_model_that_answered():
    got = trace.facts([attempt(gone(), answered())], model=None)
    assert got["cost_from"] == {"estimate": 1, "provider": 1}
    assert got["cost"] == round(0.01 + float(estimate(OPUS)), 6)
    assert got["cost_parts"] == {"estimate": round(float(estimate(OPUS)), 6),
                                 "provider": 0.01}


def test_a_lost_go_s_own_model_wins_over_the_one_that_answered():
    sonnet = "claude-sonnet-5-5"
    got = trace.cost([attempt(gone(sonnet), answered())], model=None)
    assert got == round(0.01 + float(estimate(sonnet)), 6)


def test_a_call_no_go_of_which_named_a_model_stays_unpriced():
    assert trace.cost([attempt(gone(), gone())], model=None) is None


def charged(*replies, model=None):
    held = SimpleNamespace(budget=Budget(prices=prices.load()))
    Run.charge(held, PROMPT, Answer("ok", False, replies), "claude-sub:login",
               model)
    return held.budget


def test_the_run_s_money_prices_a_lost_go_by_the_model_that_answered():
    b = charged(gone(), answered())
    money = b.money()
    assert money["unpriced"] == {}
    assert money["usd"] is not None
    assert Decimal(money["estimated_usd"]) > 0


def test_the_run_s_money_still_says_no_model_named_when_none_answered():
    b = charged(gone())
    assert b.money()["unpriced"] == {prices.label(None): 1}


def test_a_fanned_step_s_tasks_are_calls_of_their_own():
    lost, won = attempt(gone(), gone()), attempt(gone(), answered())
    step = trace.facts([lost, won], model=None)
    tasks = [trace.facts([lost], model=None), trace.facts([won], model=None)]
    assert tasks[0]["cost"] is None and tasks[1]["cost"] is not None
    assert (step["cost"], step["cost_parts"]) == (None, None)
    held = SimpleNamespace(budget=Budget(prices=prices.load()))
    for a in (lost, won):
        Run.charge(held, PROMPT, Answer("ok", False, a.replies),
                   "claude-sub:login", None)
    assert held.budget.money()["unpriced"] == {prices.label(None): 2}
