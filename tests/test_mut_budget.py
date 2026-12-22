"""how the budget adds up its calls, tokens and money over more than one go,
held exactly: each case here kills a mutant the budget's own tests let
through."""
import types
from decimal import Decimal

from agentweft.guardrails import budget as budget_mod
from agentweft.guardrails.budget import Budget
from agentweft.providers.base import Usage


def usage(reasoning):
    return Usage({"input_tokens": 10, "output_tokens": 5,
                  "output_tokens_details": {"thinking_tokens": reasoning}},
                 requests=1)


def counted(reasoning, cost=None):
    return types.SimpleNamespace(usage=usage(reasoning), model="m-x",
                                 cost=cost, text="ok")


def test_reasoning_tokens_add_up_over_calls():
    b = Budget()
    b.charge("p", counted(3))
    b.charge("p", counted(4))
    assert b.counted["reasoning"] == 7
    assert b.counted_calls == 2


def test_goes_that_were_never_sent_are_counted_by_their_kind():
    b = Budget()
    unsent = types.SimpleNamespace(metered=budget_mod.UNSENT)
    b.charge("p", unsent, error="spawn")
    b.charge("p", unsent, error="spawn")
    b.charge("p", unsent, error="auth")
    assert b.unsent == {"spawn": 2, "auth": 1}


def test_failed_goes_with_no_count_are_estimated_and_add_up():
    b = Budget()
    failed = types.SimpleNamespace(model=None)
    b.charge("x" * 40, failed, error="timeout", model="m-x")
    b.charge("x" * 80, failed, error="timeout", model="m-x")
    b.charge("x" * 8, failed, error="crash", model="m-x")
    assert b.unreported == {"timeout": 2, "crash": 1}
    assert b.estimated == 10 + 20 + 2
    assert b.estimated_calls == 3


def test_prices_add_up_over_calls():
    b = Budget()
    priced = types.SimpleNamespace(missing=(), usd=Decimal("0.5"))
    b.price(priced, estimated=True)
    b.price(priced, estimated=True)
    assert b.usd_estimated == Decimal("1.0")
    assert b.priced_calls == 2


def test_a_reported_cost_is_whole_when_every_answered_call_reported_one():
    b = Budget()
    b.charge("p", counted(0, cost=0.25))
    b.charge("p", types.SimpleNamespace(text="t", model=None, cost=0.5))
    assert b.money()["reported_usd"] is not None


def a_model(b):
    return sorted(b.prices.models)[0]


def test_a_failed_go_is_priced_as_an_estimate_on_the_model_asked_for():
    b = Budget()
    m = a_model(b)
    b.charge("x" * 400, types.SimpleNamespace(model=None), error="timeout",
             model=m)
    assert b.unpriced == {}
    assert b.usd_estimated == b.prices.estimate(m, 100, 0).usd > 0
    assert b.money()["estimated"] is True


def test_a_counted_reply_with_no_model_is_priced_on_the_one_asked_for():
    b = Budget()
    m = a_model(b)
    reply = counted(0)
    reply.model = None
    b.charge("p", reply, model=m)
    assert b.unpriced == {}
    assert b.usd > 0


def test_the_model_that_answered_wins_over_the_one_asked_for():
    b = Budget()
    m = a_model(b)
    b.charge("x" * 40, types.SimpleNamespace(model=m), error="timeout",
             model="no-such-model")
    b.charge("x" * 40, types.SimpleNamespace(text="t" * 40, model=m),
             model="no-such-model")
    assert b.unpriced == {}
    assert b.priced_calls == 2
