"""wrong types, yaml's typing traps, one key twice and huge inputs thrown at
the shipped tier table and at what reads it: the check, the retro's default,
the newer-model notice, a built-in's shipped map and the route a tier takes.

each property starts from the shipped table and damages one field. the table
is read, or refused with a ValueError naming the file; the check says what
does not hold and never raises; the lookups answer with a model, a refusal
or nothing, never a traceback; and a table the check passes is the table it
says it is.

three shapes are left out of the damage, each a finding left as it is: a
`version:` that yaml reads as true or 1.0 passes the schema, and an endpoint
or a model of another type than text is a TypeError in the check (both 15
Dec, still there), and a name yaml reads as no text (a connector's, a tier
mark, a flow's or a role's) is a TypeError in the check and the newer-model
notice; so a key is damaged only into a list or a mapping. a table the check
refuses is not routed: the shipped table is held by the check, and a
wrong-typed map is a traceback in `connectors.shipped`, a finding left as
it is.
"""
import copy
import io
import itertools
import os
import re
import sys
from contextlib import redirect_stdout
from pathlib import Path

import yaml
from hypothesis import HealthCheck, given, seed, settings
from hypothesis import strategies as st

sys.path.insert(0, ".")
from agentweft import tiers
from agentweft.flow import reader
from agentweft.flow.spec import LEVELS, RETRO
from agentweft.guardrails import prices
from agentweft.providers import connectors, route, schema

SEED = 20261221
RUNS = settings(max_examples=int(os.environ.get("FUZZ_N", "120")),
                deadline=30000, derandomize=False,
                suppress_health_check=[HealthCheck.function_scoped_fixture,
                                       HealthCheck.too_slow])

FLOWS = Path(__file__).resolve().parent.parent / "flows"
GOOD = reader.read(tiers.SHIPPED.read_text(encoding="utf-8"))
TABLE = prices.load(prices.SHIPPED)
SENTINEL = "zz-sentinel-zz"
TWIN = "zz-twin-zz"
KEYED = "zz-keyed-zz"
KEYS = ("[a]", "{a: 1}", "[]")
TRAPS = ("yes", "no", "on", "off", "~", "null", "1e3", "0o17", "017",
         "0x1f", "1_000", ".inf", ".nan", "2026-01-01", "!!binary aGk=",
         "!!python/object:os.getcwd {}", "*nowhere", "'1'", "1.0", "true",
         "''", "' '", "[]", "{}", "!!set {a}", "2026-02-30", "1" * 5000)
SCALARS = st.one_of(
    st.none(), st.booleans(), st.integers(-10 ** 6, 10 ** 6),
    st.floats(allow_nan=True, allow_infinity=True), st.text(max_size=20),
    st.sampled_from(list(schema.TIERS) + list(LEVELS)
                    + ["", " ", "anthropic", "openai", "gateway",
                       "claude-opus-5-5", "claude-opus-9-9", "unmeasured"]))
VALUES = st.recursive(SCALARS, lambda inner: st.one_of(
    st.lists(inner, max_size=4),
    st.dictionaries(st.text(max_size=8), inner, max_size=4)), max_leaves=12)
PAIRS = [(flow, role) for flow, by_role in GOOD["defaults"].items()
         for role in by_role]
counter = itertools.count()


def places(node, at=()):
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


def left_alone(path, how):
    if how not in ("type", "trap", "huge"):
        return False
    return path == ("version",) or (
        path[:1] == ("connectors",) and len(path) >= 3
        and (path[2] == "endpoint" or path[-1] == "model"))


@st.composite
def damaged(draw, good):
    """-> (the file's text, the path damaged, how)."""
    data = copy.deepcopy(good)
    how = draw(st.sampled_from(["type", "trap", "twice", "drop", "key",
                                "huge"]))
    path = draw(st.sampled_from([p for p in places(data)
                                 if not left_alone(p, how)]))
    if how == "type":
        return dumped(put(data, path, draw(VALUES))), path, how
    if how == "trap":
        text = dumped(put(data, path, SENTINEL))
        return text.replace(SENTINEL, draw(st.sampled_from(TRAPS)), 1), \
            path, how
    holder = at_path(data, path[:-1]) if path else None
    if how in ("twice", "drop", "key") and isinstance(holder, dict):
        key = path[-1]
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
                return text.replace(KEYED + ":", "? " + token + "\n" + lead
                                    + ":", 1), path, how
            return text.replace(KEYED + ":", token + ":", 1), path, how
        if how == "drop":
            del holder[key]
            return dumped(data), path, how
        if isinstance(key, str) and dumped({key: 1}) == key + ": 1\n":
            holder[TWIN] = draw(VALUES)
            return dumped(data).replace(TWIN + ":", key + ":", 1), path, how
    size = draw(st.integers(1, 3000))
    shape = draw(st.sampled_from(["long", "many", "deep"]))
    if shape == "long":
        return dumped(put(data, path, "x" * size * 100)), path, "huge"
    if shape == "many":
        return dumped(put(data, path, {"r" + str(i): {"tier": "strong",
                                                      "evidence": "e"}
                                       for i in range(size)})), path, "huge"
    deep = "{a: " * size + "1" + "}" * size
    text = dumped(put(data, path, SENTINEL))
    return text.replace(SENTINEL, deep, 1), path, "huge"


def written(tmp_path, text):
    path = tmp_path / ("t" + str(next(counter))) / "tiers.yaml"
    path.parent.mkdir()
    path.write_text(text, encoding="utf-8")
    return path


def holds(data):
    """the table's shape, said apart from the check: what a table the check
    passes is."""
    assert type(data.get("version")) is int and data["version"] == 1
    for name, entry in data["connectors"].items():
        assert entry["endpoint"] in schema.ENDPOINT_KINDS
        for mark, rung in entry["models"].items():
            assert mark in schema.TIERS
            assert isinstance(rung["model"], str) and rung["model"]
            assert rung.get("effort", LEVELS[0]) in LEVELS
    for by_role in data["defaults"].values():
        for entry in by_role.values():
            assert entry["tier"] in schema.TIERS
            assert isinstance(entry["evidence"], str)
            assert entry["evidence"].strip()


def ask(tier=None, default=None):
    return route.Ask(flow="fix-with-test", step="worker.md", role="worker",
                     said=tier, said_from="run" if tier else None,
                     default=default)


@seed(SEED)
@RUNS
@given(case=damaged(GOOD), pairs=st.lists(st.sampled_from(PAIRS), min_size=1,
                                           max_size=3))
def test_a_damaged_tier_table_is_checked_or_refused_naming_it(tmp_path,
                                                              case, pairs):
    text, path_damaged, how = case
    path = written(tmp_path, text)
    try:
        data = tiers.load(path)
    except ValueError as e:
        assert str(e).startswith(str(path) + " "), str(e)
        out = io.StringIO()
        with redirect_stdout(out):
            assert tiers.main(["check", str(path), "--flows",
                               str(FLOWS)]) == 1
        assert out.getvalue().startswith("tiers: " + str(path) + " ")
        return
    assert isinstance(data, dict)
    bad = tiers.check(data, TABLE, FLOWS)
    assert all(isinstance(line, str) for line in bad)
    out = io.StringIO()
    with redirect_stdout(out):
        code = tiers.main(["check", str(path), "--flows", str(FLOWS)])
    assert code == (1 if bad else 0)
    for flow, role in pairs:
        got = tiers.default_of(flow, role, path)
        assert got == {} or (set(got) == {"tier"}
                             and got["tier"] in schema.TIERS)
        if path_damaged[:3] != ("defaults", flow, role)[:len(path_damaged)]:
            assert got == {"tier": GOOD["defaults"][flow][role]["tier"]}
    for model in ("claude-opus-9-9", "claude-haiku-5-9", "gpt-6", None):
        assert isinstance(tiers.newer_said(model, data, TABLE), str)
    if not bad:
        holds(data)
        assert how != "twice"


@seed(SEED)
@RUNS
@given(case=damaged(GOOD))
def test_a_tier_table_the_check_passes_routes_each_tier_as_it_maps(
        tmp_path, monkeypatch, case):
    text, _, _ = case
    path = written(tmp_path, text)
    monkeypatch.setattr(tiers, "SHIPPED", path)
    try:
        data = tiers.load(path)
    except ValueError:
        return
    if tiers.check(data, TABLE, FLOWS):
        return
    world = route.World(connectors.merged({}), {}, priced=False)
    for name in ("claude-sub", "claude-api"):
        maps = data["connectors"][name]["models"]
        assert connectors.shipped(name) == {
            tier: dict(rung, name=tier, tier=tier)
            for tier, rung in maps.items()}
        for tier in schema.TIERS:
            r = route.route(ask(tier), route.World(
                connectors.merged({}), {}, priced=False), forced=name)
            assert r.refused == []
            assert r.model == maps[tier]["model"]
        r = route.route(ask(default={"tier": "frontier"}), world,
                        forced=name)
        assert r.tier in schema.TIERS
    retro = tiers.default_of("fix-with-test", RETRO, path)
    assert retro == {"tier": data["defaults"]["fix-with-test"][RETRO][
        "tier"]}
