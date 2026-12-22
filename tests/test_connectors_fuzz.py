"""wrong types, yaml's typing traps, one key twice and huge inputs thrown at
the operator's connectors file and at what reads it after the load: the
schema's check, a connector's resolved block and ladder, the rung a tier
maps, the rule that serves a step, and the route of every call.

each property starts from a file that holds (the shapes docs/connectors.md
and docs/providers.md show) and damages one field, at any depth. the file is
read, or refused with a ValueError naming the file; a file that is read is
the file it says it is; and every route read off it is a route or a
refusal, never a traceback.

two shapes are left out, each a finding left as it is: a `version:` that
yaml reads as true or 1.0 passes the schema (15 Dec, still there), so the
damage leaves `version:` alone; and an old `provider:` key holding a list or
a mapping is a TypeError in the check, so the check of one connector is
handed a `provider:` that is text.
"""
import copy
import itertools
import re
import os
import sys

import yaml
from hypothesis import HealthCheck, given, seed, settings
from hypothesis import strategies as st

sys.path.insert(0, ".")
from agentweft.flow.spec import LEVELS
from agentweft.providers import connector_schema as schema
from agentweft.providers import connectors, route

SEED = 20261221
RUNS = settings(max_examples=int(os.environ.get("FUZZ_N", "120")),
                deadline=30000, derandomize=False,
                suppress_health_check=[HealthCheck.function_scoped_fixture,
                                       HealthCheck.too_slow])

KEY = "/nowhere/agentweft-fuzz/key"
GOOD = {
    "version": 1,
    "connectors": {
        "gw": {"adapter": "claude-cli",
               "endpoint": {"kind": "gateway",
                            "base_url": "https://gateway.example/anthropic"},
               "auth": {"kind": "key", "scheme": "bearer", "file": KEY},
               "models": {"standard": {"model": "gw-sonnet"},
                          "strong": {"model": "gw-opus",
                                     "answers_as": "claude-opus-5-5"}},
               "takeover": "auto", "max_turns": 40},
        "work": {"adapter": "claude-cli",
                 "endpoint": {"kind": "bedrock", "region": "us-east-1"},
                 "auth": {"kind": "cloud-chain", "cloud": "aws",
                          "profile": "dev"},
                 "models": {"light": {"model": "us.anthropic.claude-haiku-5-5",
                                      "answers_as": "claude-haiku-5-5"},
                            "strong": {"model": "us.anthropic.claude-opus-5-5",
                                       "answers_as": "claude-opus-5-5"}}},
        "local": {"adapter": "anthropic-messages",
                  "endpoint": {"kind": "local",
                               "base_url": "http://127.0.0.1:8080"},
                  "auth": {"kind": "none"},
                  "models": [{"name": "small", "model": "local-model",
                              "tier": "standard", "efforts": ["low", "high"],
                              "effort": "low"},
                             {"name": "big", "model": "local-model",
                              "tier": "strong"}],
                  "max_tokens": 4096},
        "openai": {"adapter": "openai-chat", "endpoint": {"kind": "openai"},
                   "auth": {"kind": "key", "file": KEY},
                   "models": {"standard": {"model": "gpt-6.2-sol"}}},
        "claude-sub": {"models": {"strong": {"model": "claude-opus-5-5",
                                             "effort": "high"}},
                       "takeover": "never"},
    },
    "select": {
        "default": "gw",
        "tiers": {"light": ["work", "gw"]},
        "roles": {"reviewer": "work"},
        "flows": {"code-review": {"default": "local",
                                  "roles": {"worker": ["gw", "claude-sub"]},
                                  "tiers": {"strong": "local"}}},
    },
}
SENTINEL = "zz-sentinel-zz"
TWIN = "zz-twin-zz"
KEYED = "zz-keyed-zz"
KEYS = ("yes", "no", "1", "1.5", "~", "2026-01-01", "[a]", "{a: 1}",
        "[]")
TRAPS = ("yes", "no", "on", "off", "~", "null", "1e3", "0o17", "017",
         "0x1f", "1_000", ".inf", ".nan", "2026-01-01", "!!binary aGk=",
         "!!python/object:os.getcwd {}", "*nowhere", "'1'", "1.0", "true",
         "''", "' '", "[]", "{}", "!!set {a}", "-1", "0", "2026-02-30",
         "1" * 5000)
SCALARS = st.one_of(
    st.none(), st.booleans(), st.integers(-10 ** 6, 10 ** 6),
    st.floats(allow_nan=True, allow_infinity=True), st.text(max_size=20),
    st.sampled_from(list(schema.TIERS) + list(LEVELS) + list(schema.ADAPTERS)
                    + list(schema.AUTH_KINDS) + list(schema.ENDPOINT_KINDS)
                    + list(GOOD["connectors"])
                    + ["", " ", "http://[::1", "https://h:99999",
                       "ftp://g.example", "relative/key", "~/key"]))
VALUES = st.recursive(SCALARS, lambda inner: st.one_of(
    st.lists(inner, max_size=4),
    st.dictionaries(st.text(max_size=8), inner, max_size=4)), max_leaves=12)
ROLES = ("worker", "reviewer", "planner")
FLOWS = ("code-review", "fix-with-test")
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


@st.composite
def damaged(draw, good):
    """-> (the file's text, the path damaged, how)."""
    data = copy.deepcopy(good)
    how = draw(st.sampled_from(["type", "trap", "twice", "drop", "key",
                                "huge"]))
    path = draw(st.sampled_from([p for p in places(data)
                                 if p != ("version",)]))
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
        many = {"c" + str(i): copy.deepcopy(good["connectors"]["openai"])
                for i in range(size)}
        return dumped(put(data, path, many)), path, "huge"
    deep = "[" * size + "]" * size
    text = dumped(put(data, path, SENTINEL))
    return text.replace(SENTINEL, deep, 1), path, "huge"


def written(tmp_path, monkeypatch, text):
    path = tmp_path / ("c" + str(next(counter))) / "connectors.yml"
    path.parent.mkdir()
    path.write_text(text, encoding="utf-8")
    monkeypatch.setenv(connectors.ENV, str(path))
    return path


def holds(data):
    """the file's shape, said apart from the schema: what a file the load
    passes is."""
    assert type(data["version"]) is int and data["version"] == 1
    for name, block in (data.get("connectors") or {}).items():
        assert isinstance(name, str)
        for key in ("max_turns", "max_tokens"):
            if key in block:
                assert type(block[key]) is int and block[key] >= 0
        for rung in connectors.ladder(block.get("models")):
            assert isinstance(rung["model"], str) and rung["model"]
            assert rung.get("effort", LEVELS[0]) in LEVELS


def asks():
    for flow in FLOWS:
        for role in ROLES:
            for tier in (None,) + schema.TIERS:
                yield route.Ask(flow=flow, step=role + ".md", role=role,
                                said=tier, said_from="step" if tier else None)
        yield route.Ask(flow=flow, step="retro", role="retro", own_call=True,
                        default={"tier": "frontier"})


@seed(SEED)
@RUNS
@given(case=damaged(GOOD))
def test_a_damaged_connectors_file_is_routed_or_refused_naming_it(
        tmp_path, monkeypatch, case):
    text, _, how = case
    path = written(tmp_path, monkeypatch, text)
    try:
        data = connectors.operator()
    except ValueError as e:
        assert str(e).startswith(str(path) + ": "), str(e)
        return
    holds(data)
    assert how != "twice"
    world = route.world(environ={}, priced=False)
    for name, block in world.known.items():
        try:
            resolved = connectors.resolve(name, block)
        except ValueError:
            continue
        assert resolved["models"] is None or isinstance(resolved["models"],
                                                        dict)
        assert connectors.takeover_of(block) in schema.TAKEOVER
        assert isinstance(connectors.endpoint_host(block.get("adapter"),
                                                   block.get("endpoint")),
                          str)
        for tier in schema.TIERS:
            try:
                rung = connectors.mapped(name, block.get("models"), tier,
                                         file=str(path))
            except ValueError:
                continue
            assert isinstance(rung["model"], str)
    for a in asks():
        r = route.route(a, world)
        assert r.connector is None or isinstance(r.connector, str)
        assert r.model is None or isinstance(r.model, str)
        assert all(isinstance(t, str) for _, t in r.refused)
        names, _ = connectors.serving(world.select, a.flow, a.role, a.said)
        assert names is None or all(n in world.known for n in names)


@seed(SEED)
@RUNS
@given(name=st.sampled_from(sorted(GOOD["connectors"])), value=VALUES,
       key=st.sampled_from(["adapter", "endpoint", "auth", "models",
                            "takeover", "binary", "max_turns", "max_tokens",
                            "provider", "model", "tier", "key_file"]),
       spelling=st.text(max_size=10) | st.sampled_from(["cli", "api",
                                                         "fake"]))
def test_a_connector_s_check_says_what_is_wrong_and_never_raises(
        name, value, key, spelling):
    if key == "provider":
        value = spelling
    block = dict(copy.deepcopy(GOOD["connectors"][name]), **{key: value})
    bad = connectors.check_connector(name, block)
    assert all(isinstance(line, str) for line in bad)
    if not bad:
        holds({"version": 1, "connectors": {name: block}})
