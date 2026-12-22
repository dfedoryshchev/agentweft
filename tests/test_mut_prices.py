"""how the price table reads a price, a model's rates and a cache write's
split, held exactly: each case here kills a mutant the table's own tests let
through."""
import types
from decimal import Decimal

import pytest

from agentweft.guardrails import prices

PLAIN = {"input": 3, "cache_read": "0.3", "output": 15}
FULL = dict(PLAIN, cache_write_5m="3.75", cache_write_1h=6)


@pytest.mark.parametrize("value, price", [
    (0, Decimal(0)), ("0.30", Decimal("0.30")), (2, Decimal(2))],
    ids=["free", "a decimal string", "a whole number"])
def test_a_price_is_a_finite_amount_of_zero_or_more(value, price):
    assert prices.amount(value, "x") == price


@pytest.mark.parametrize("value", [True, "-1", "nan", "inf", "cheap"],
                         ids=["a yes", "below zero", "not a number",
                              "infinite", "a word"])
def test_what_is_no_price_is_refused(value):
    with pytest.raises(ValueError):
        prices.amount(value, "x")


def test_a_models_rates_name_every_cache_write_unless_told_not_to():
    with pytest.raises(ValueError):
        prices.Rates(PLAIN, "m")
    assert prices.Rates(PLAIN, "m", writes=False).cache_write_5m is None
    assert prices.Rates(FULL, "m").cache_write_1h == Decimal(6)


def test_rates_told_to_go_without_cache_writes_still_need_the_rest():
    with pytest.raises(ValueError):
        prices.Rates({"cache_read": 1, "output": 2}, "m", writes=False)


def test_the_band_above_a_prompt_length_is_held_to_the_same_writes():
    with pytest.raises(ValueError):
        prices.Rates(dict(FULL, over=200000, above=PLAIN), "m")
    rates = prices.Rates(dict(FULL, over=200000, above=FULL), "m")
    assert rates.over == 200000
    assert rates.above.output == Decimal(15)


def usage(total, split):
    return types.SimpleNamespace(cache_creation_input_tokens=total,
                                 raw={"cache_creation": split})


@pytest.mark.parametrize("split, read", [
    ({"ephemeral_5m_input_tokens": 4, "ephemeral_1h_input_tokens": 6},
     {"5m": 4, "1h": 6}),
    ({"ephemeral_5m_input_tokens": True, "ephemeral_1h_input_tokens": 9},
     None),
    ({"ephemeral_5m_input_tokens": -1, "ephemeral_1h_input_tokens": 11},
     None)],
    ids=["a split that adds up", "a yes for a count", "a count below zero"])
def test_a_cache_writes_split_is_read_only_when_every_count_is_one(
        split, read):
    assert prices.split_writes(usage(10, split)) == read
