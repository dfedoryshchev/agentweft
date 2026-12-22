"""wrong types, yaml's typing traps, one key twice and huge inputs thrown at
the price table and at the lookups that read it: the price of a call, its
estimate, the rates and the source a model is listed under.

each property starts from the shipped table and damages one field: a value
of another type, a yaml word that reads as another type, a key said twice,
a key dropped or written as no text, a long, wide or deep value. the table
is read, or refused with a ValueError in one line naming the file or the
field; a rate that is not a number is never read as one, nor as zero; and
every lookup on a table that was read answers with a price or a reason,
never a traceback.

`ids:` that is not a list of names is a finding of this round left as it is
(an int or a bool is a TypeError, text is read letter by letter), so the
damage leaves `ids:` alone and the last property holds it to lists of names.
"""
import copy
import itertools
import math
import os
import re
import sys
from decimal import Decimal, InvalidOperation

import yaml
from hypothesis import HealthCheck, given, seed, settings
from hypothesis import strategies as st

sys.path.insert(0, ".")
from agentweft.guardrails import prices
from agentweft.providers.base import Usage

SEED = 20261221
RUNS = settings(max_examples=int(os.environ.get("FUZZ_N", "150")),
                deadline=30000, derandomize=False,
                suppress_health_check=[HealthCheck.function_scoped_fixture,
                                       HealthCheck.too_slow])

GOOD = yaml.safe_load(prices.SHIPPED.read_text(encoding="utf-8"))
SENTINEL = "zz-sentinel-zz"
TWIN = "zz-twin-zz"
KEYED = "zz-keyed-zz"
KEYS = ("yes", "no", "1", "1.5", "~", "2026-01-01", "[a]", "{a: 1}", "[]")
TRAPS = ("yes", "no", "on", "off", "~", "null", "1e3", "0o17", "017",
         "0x1f", "1_000", ".inf", "-.inf", ".nan", "2026-01-01",
         "2026-02-30", "2026-01-01 10:00:00", "!!binary aGk=", "!!str 4",
         "!!float 4", "!!python/object:os.getcwd {}", "*nowhere", "&a 4",
         "'4'", "' 4 '", "''", "' '", "'NaN'", "'-1'", "-0", "[]", "{}",
         "!!set {a}", "1" * 5000)
# a yaml word a rate may never be read as a price from
NO_PRICE = ("yes", "no", "on", "off", "~", "null", ".nan", ".inf", "-.inf",
            "''", "' '", "'NaN'", "'-1'", "[]", "{}", "!!set {a}",
            "!!binary aGk=", "2026-01-01", "2026-01-01 10:00:00")
SCALARS = st.one_of(
    st.none(), st.booleans(), st.integers(-10 ** 30, 10 ** 30),
    st.floats(allow_nan=True, allow_infinity=True),
    st.text(max_size=20), st.sampled_from(["", " ", "\t", "4", "free",
                                           "1e3", "NaN", "-0"]))
VALUES = st.recursive(SCALARS, lambda inner: st.one_of(
    st.lists(inner, max_size=4),
    st.dictionaries(st.text(max_size=8), inner, max_size=4)), max_leaves=12)
NAMES = st.text(st.characters(codec="ascii", categories=["L", "N", "Pd"]),
                min_size=1, max_size=30)
counter = itertools.count()


def places(node, at=()):
    """-> every path into `node`, the node itself first."""
    yield at
    if isinstance(node, dict):
        for key, value in node.items():
            yield from places(value, at + (key,))
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from places(value, at + (i,))


def at_path(node, path):
    for step in path:
        node = node[step]
    return node


def put(node, path, value):
    if not path:
        return value
    at_path(node, path[:-1])[path[-1]] = value
    return node


def dumped(data):
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True,
                          width=10 ** 6)


def left_alone(path):
    return "ids" in path


@st.composite
def damaged(draw, good):
    """-> (the file's text, the path damaged, what was put there, how)."""
    data = copy.deepcopy(good)
    how = draw(st.sampled_from(["type", "trap", "twice", "drop", "key",
                                "huge"]))
    path = draw(st.sampled_from([p for p in places(data)
                                 if not left_alone(p)]))
    if how == "type":
        value = draw(VALUES)
        return dumped(put(data, path, value)), path, value, how
    if how == "trap":
        token = draw(st.sampled_from(TRAPS))
        text = dumped(put(data, path, SENTINEL))
        return text.replace(SENTINEL, token, 1), path, token, how
    holder = at_path(data, path[:-1]) if path else None
    if how in ("twice", "drop", "key") and isinstance(holder, dict):
        key = path[-1]
        if how == "drop":
            del holder[key]
            return dumped(data), path, None, how
        if how == "key":
            said = dict((KEYED if k == key else k, v)
                        for k, v in holder.items())
            holder.clear()
            holder.update(said)
            token = draw(st.sampled_from(KEYS))
            text = dumped(data)
            if token.startswith(("[", "{")):
                found = re.search("( *)(- )?" + KEYED, text)
                lead = " " * (len(found.group(1)) + len(found.group(2) or ""))
                text = text.replace(KEYED + ":", "? " + token + "\n" + lead
                                    + ":", 1)
                return text, path, token, how
            return text.replace(KEYED + ":", token + ":", 1), path, token, how
        if isinstance(key, str) and dumped({key: 1}) == key + ": 1\n":
            other = draw(VALUES)
            holder[TWIN] = other
            text = dumped(data).replace(TWIN + ":", key + ":", 1)
            return text, path, other, how
    size = draw(st.integers(1, 3000))
    shape = draw(st.sampled_from(["long", "many", "deep"]))
    if shape == "long":
        value = "x" * size * 100
    elif shape == "many":
        value = {"m-" + str(i): dict(input=1, cache_write_5m=1,
                                     cache_write_1h=1, cache_read=1,
                                     output=1) for i in range(size)}
    else:
        deep = "{over: 1, above: " * size + "1" + "}" * size
        text = dumped(put(data, path, SENTINEL))
        return text.replace(SENTINEL, deep, 1), path, "deep", "huge"
    return dumped(put(data, path, value)), path, value, "huge"


def written(tmp_path, text):
    path = tmp_path / ("p" + str(next(counter))) / "prices.yaml"
    path.parent.mkdir()
    path.write_text(text, encoding="utf-8")
    return path


def loaded(tmp_path, text):
    """-> the Table, or None once it was refused naming the file or the
    field."""
    path = written(tmp_path, text)
    prices.CACHE.clear()
    try:
        return prices.load(path)
    except ValueError as e:
        assert str(e).startswith((path.name, str(path))), str(e)
        assert "\n" not in str(e).strip(), str(e)
        return None


def a_price(value):
    """-> the rate a yaml value is, None for one that is no price. a number
    written in quotes reads as the number it spells."""
    if isinstance(value, str):
        try:
            value = Decimal(value)
        except InvalidOperation:
            return None
        return value if value.is_finite() and value >= 0 else None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return Decimal(str(value)) if value >= 0 else None


def lookups(table):
    """every reader of a table that was read answers, for every name."""
    use = Usage({"input_tokens": 900, "output_tokens": 100,
                 "cache_read_input_tokens": 100}, requests=1)
    for name in list(table.models)[:50] + ["m-none", ""]:
        for kind in (None, "openai", "anthropic"):
            got = table.price(name, use, one_request=True, kind=kind)
            assert got.usd is None or (got.usd.is_finite() and got.usd >= 0)
            assert got.usd is not None or got.missing
            table.source_of(name, kind)
        est = table.estimate(name, 1000, 100)
        assert est.usd is None or est.usd >= 0
    assert isinstance(table.named, str)


def rates_kept(table, path, how):
    """a model the damage did not reach keeps its rates as written."""
    for name, block in GOOD["models"].items():
        if path[:2] == ("models", name) or how == "huge":
            continue
        rates = table.models.get(name)
        if rates is None:
            continue
        for k in prices.RATES:
            assert getattr(rates, k) == Decimal(str(block[k])), (name, k)


@seed(SEED)
@RUNS
@given(case=damaged(GOOD))
def test_a_damaged_price_table_is_read_as_written_or_refused(tmp_path,
                                                             case):
    text, path, value, how = case
    table = loaded(tmp_path, text)
    if table is None:
        return
    assert how != "twice", path
    lookups(table)
    rates_kept(table, path, how)
    if len(path) == 3 and path[0] == "models" and path[2] in prices.RATES:
        model, rate = path[1], path[2]
        if how == "type":
            assert a_price(value) is not None, (model, rate, value)
            assert getattr(table.models[model], rate) == a_price(value)


@seed(SEED)
@RUNS
@given(token=st.sampled_from(TRAPS), rate=st.sampled_from(prices.RATES),
       model=st.sampled_from(sorted(GOOD["models"])))
def test_a_rate_written_as_a_yaml_trap_is_no_price_or_its_number(
        tmp_path, token, rate, model):
    data = copy.deepcopy(GOOD)
    data["models"][model][rate] = SENTINEL
    table = loaded(tmp_path, dumped(data).replace(SENTINEL, token, 1))
    if table is None:
        return
    assert token not in NO_PRICE, token
    got = getattr(table.models[model], rate)
    assert got.is_finite() and got >= 0
    lookups(table)


@seed(SEED)
@RUNS
@given(ids=st.lists(NAMES, max_size=5),
       model=st.sampled_from(sorted(GOOD["models"])))
def test_the_other_names_of_a_model_price_it_or_are_refused_as_twice(
        tmp_path, ids, model):
    data = copy.deepcopy(GOOD)
    data["models"][model]["ids"] = ids
    table = loaded(tmp_path, dumped(data))
    if table is None:
        taken = set(prices.load(prices.SHIPPED).models) - {model}
        assert len(set(ids)) < len(ids) or set(ids) & taken or model in ids
        return
    for name in ids:
        assert table.models[name] is table.models[model]
    lookups(table)
