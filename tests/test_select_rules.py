"""the operator's connectors file: `select:` rules by flow, role, tier and
default, a connector's `takeover:`, and `models:` as a ladder of rungs."""
import sys

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft.providers import connectors, schema

API = {"adapter": "claude-cli", "endpoint": {"kind": "anthropic"},
       "auth": {"kind": "key", "file": "~/k.txt"}}
LADDER = [
    {"name": "small", "model": "m-small", "effort": "low", "tier": "light"},
    {"name": "mid", "model": "m-mid", "effort": "medium", "tier": "standard"},
    {"name": "mid-deep", "model": "m-mid", "effort": "high"},
    {"name": "big", "model": "m-big", "effort": "high", "tier": "strong"},
    {"name": "top", "model": "m-top", "effort": "medium", "tier": "frontier"}]


def file_with(**extra):
    return dict({"version": 1, "connectors": {"api2": dict(API)}}, **extra)


def test_select_takes_rules_by_flow_role_tier_and_default():
    data = file_with(select={
        "default": ["claude-sub", "api2"],
        "tiers": {"light": "api2"},
        "roles": {"reviewer": ["api2", "claude-sub"]},
        "flows": {"code-review": {"default": "api2",
                                  "roles": {"reviewer": "claude-sub"},
                                  "tiers": {"strong": ["api2"]}}}})
    assert connectors.check_file(data) == []


@pytest.mark.parametrize("select, said", [
    ({"tiers": {"light": "nope"}}, "select: tiers: light: nope names no"
                                   " connector"),
    ({"roles": {"reviewer": ["api2", "nope"]}},
     "select: roles: reviewer: nope names no connector"),
    ({"flows": {"x": {"default": "nope"}}},
     "select: flows: x: default: nope names no connector"),
    ({"flows": {"x": {"roles": {"w": "nope"}}}},
     "select: flows: x: roles: w: nope names no connector"),
    ({"default": ["api2", "api2"]}, "select: default: names api2 twice"),
])
def test_a_rule_naming_no_connector_or_one_twice_is_refused(select, said):
    assert said in connectors.check_file(file_with(select=select))


@pytest.mark.parametrize("select, said", [
    ({"tiers": {"high": "api2"}}, "select: tiers: high: is not a tier; the"
                                  " tiers are light, standard, strong,"
                                  " frontier"),
    ({"tiers": {"light": []}}, "select: tiers: light: should not be empty"),
    ({"roles": {"r": ""}}, "select: roles: r: should not be empty"),
    ({"flows": {"x": {"steps": "api2"}}},
     "select: flows: x: steps: is not a key of a flow's rules"),
    ({"providers": "api2"}, "select: providers: is not a key of select"),
    ({"roles": "api2"}, "select: roles: should be a mapping"),
])
def test_a_malformed_rule_is_refused_with_where_it_is(select, said):
    assert said in connectors.check_file(file_with(select=select))


def test_the_ladder_form_loads():
    data = file_with()
    data["connectors"]["api2"]["models"] = LADDER
    assert connectors.check_file(data) == []
    marked = [connectors.mapped("api2", LADDER, t)["model"]
              for t in schema.TIERS]
    assert marked == ["m-small", "m-mid", "m-big", "m-top"]


def test_the_four_key_mapping_is_the_ladder_s_short_form():
    short = {"strong": {"model": "m-big"}, "light": {"model": "m-small",
                                                     "effort": "low"}}
    assert connectors.ladder(short) == [
        {"name": "light", "tier": "light", "model": "m-small",
         "effort": "low"},
        {"name": "strong", "tier": "strong", "model": "m-big"}]


def test_an_unmarked_rung_is_never_what_a_tier_reaches():
    rungs = [LADDER[0], LADDER[2]]
    with pytest.raises(ValueError) as e:
        connectors.mapped("api2", rungs, "standard")
    assert str(e.value).startswith("api2 maps no standard model")


@pytest.mark.parametrize("ladder, said", [
    ([LADDER[3], LADDER[0]],
     "models: the tier marks are out of order (strong, light); the ladder"
     " goes cheapest first: light, standard, strong, frontier"),
    ([LADDER[0], dict(LADDER[1], name="small")],
     "models: rung small is named twice"),
    ([LADDER[0], dict(LADDER[1], tier="light")],
     "models: light marks two rungs"),
    ([dict(LADDER[0], efforts=["medium", "high"])],
     "models: small: effort low is not one m-small takes (medium, high)"),
])
def test_a_ladder_that_does_not_hold_is_refused_with_the_line(ladder, said):
    data = file_with()
    data["connectors"]["api2"]["models"] = ladder
    assert connectors.check_file(data) == ["connectors: api2: " + said]


@pytest.mark.parametrize("ladder, said", [
    ([], "connectors: api2: models: should not be empty"),
    ([{"name": "x"}], "connectors: api2: models[0]: model: is required"),
    ([{"model": "m"}], "connectors: api2: models[0]: name: is required"),
    ([dict(LADDER[0], tier="high")],
     "connectors: api2: models[0]: tier: should be one of light, standard,"
     " strong, frontier"),
    ([dict(LADDER[0], efforts=[])],
     "connectors: api2: models[0]: efforts: should not be empty"),
    ([dict(LADDER[0], efforts=["loud"])],
     "connectors: api2: models[0]: efforts[0]: should be one of low, medium,"
     " high, xhigh, max"),
    ("light", "connectors: api2: models: should be a mapping or a list"),
])
def test_a_malformed_ladder_is_refused(ladder, said):
    data = file_with()
    data["connectors"]["api2"]["models"] = ladder
    assert said in connectors.check_file(data)


def test_the_short_form_takes_the_efforts_a_model_has():
    data = file_with()
    data["connectors"]["api2"]["models"] = {"strong": {
        "model": "m-big", "effort": "max", "efforts": ["low", "high"]}}
    assert connectors.check_file(data) == [
        "connectors: api2: models: strong: effort max is not one m-big takes"
        " (low, high)"]


def test_an_effort_the_rung_lacks_is_said_for_the_resolve():
    rung = dict(LADDER[3], efforts=["low", "medium", "high"])
    assert connectors.effort_refused("api2", rung, "high") == ""
    assert connectors.effort_refused("api2", rung, None) == ""
    assert connectors.effort_refused("api2", rung, "xhigh") == (
        "api2 big (m-big) takes effort low, medium, high, not xhigh: ask one"
        " of those, or map a rung that takes it")
    assert connectors.effort_refused("api2", LADDER[3], "max") == ""


@pytest.mark.parametrize("value", ["auto", "ask", "never"])
def test_a_connector_says_whether_a_run_may_move_onto_it(value):
    data = file_with()
    data["connectors"]["api2"]["takeover"] = value
    assert connectors.check_file(data) == []
    assert connectors.takeover_of(data["connectors"]["api2"]) == value


def test_takeover_is_ask_when_the_connector_says_nothing():
    assert connectors.takeover_of(API) == "ask"
    assert connectors.takeover_of(connectors.BUILT_IN["claude-sub"]) == "ask"


@pytest.mark.parametrize("value", ["always", "", True, None])
def test_a_takeover_that_is_not_one_of_the_three_is_refused(value):
    data = file_with()
    data["connectors"]["api2"]["takeover"] = value
    assert "connectors: api2: takeover: should be one of auto, ask, never" \
        in connectors.check_file(data)


def test_a_built_in_takes_a_takeover_and_a_ladder():
    data = {"version": 1, "connectors": {"claude-api": {
        "takeover": "auto", "models": LADDER}}}
    assert connectors.check_file(data) == []


SELECT = {"default": ["claude-sub", "api2"],
          "tiers": {"light": "t-light"},
          "roles": {"reviewer": "r-rev"},
          "flows": {"f": {"default": "f-def",
                          "roles": {"reviewer": ["fr-rev", "claude-sub"]},
                          "tiers": {"light": "ft-light"}}}}


@pytest.mark.parametrize("flow, role, tier, want", [
    ("f", "reviewer", "light", (["fr-rev", "claude-sub"], "flow + role")),
    ("f", "worker", "light", (["ft-light"], "flow + tier")),
    ("f", "worker", "strong", (["f-def"], "the flow's default")),
    ("g", "reviewer", "light", (["r-rev"], "role")),
    ("g", "worker", "light", (["t-light"], "tier")),
    ("g", "worker", "strong", (["claude-sub", "api2"], "default")),
    ("g", "worker", None, (["claude-sub", "api2"], "default")),
])
def test_the_most_specific_rule_names_the_connectors(flow, role, tier, want):
    assert connectors.serving(SELECT, flow, role, tier) == want


def test_no_rule_names_none():
    assert connectors.serving({}, "f", "worker", "light") == (None, None)
    assert connectors.serving(None, "f", "worker", None) == (None, None)


def test_the_schema_prints_the_new_keys():
    text = schema.text()
    for word in ('"takeover"', '"tiers"', '"roles"', '"flows"', '"efforts"'):
        assert word in text
    yaml.safe_load(text)
