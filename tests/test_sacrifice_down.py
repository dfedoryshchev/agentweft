"""the sacrifice list takes a second kind of entry, a role moved down its
connector's ladder, and a flow may name presets as cut points on that list.
both have a shape the loader knows, and both are refused at load until a
measured line backs them: until then the list holds cuts only."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.flow import spec

STEPS = [
    {"role": "worker", "prompt": "worker.md", "writes": "none"},
    {"role": "reviewer", "prompt": "reviewer.md", "writes": "none"},
    {"role": "reviewer", "prompt": "reviewer-wide.md", "writes": "none"},
    {"role": "verify", "prompt": "verify.md", "writes": "none"},
]
WAITS = "no measured line backs a move down yet"
PRESETS_WAIT = "no preset is offered until"


def said(sacrifice=None, **more):
    raw = dict({"name": "f", "steps": STEPS}, **more)
    if sacrifice is not None:
        raw["sacrifice"] = sacrifice
    return "; ".join(spec.check(raw))


@pytest.mark.parametrize("entry", [
    {"down": "reviewer"},
    {"down": "reviewer", "rungs": 1},
    {"down": "reviewer-wide", "rungs": 2, "floor": "standard"},
    {"down": "worker", "floor": "light"},
])
def test_a_well_formed_down_entry_is_known_and_refused_until_measured(entry):
    got = said(["verify", entry])
    assert WAITS in got
    assert "the list holds cuts only" in got
    assert "is not a step or a role" not in got


@pytest.mark.parametrize("entry, why", [
    ({"down": "reviewr"}, "no step or role called reviewr"),
    ({"down": ""}, "names no role"),
    ({"down": None}, "names no role"),
    ({"down": "reviewer", "rungs": 0}, "rungs should be a whole number, 1 or"
                                       " more"),
    ({"down": "reviewer", "rungs": "1"}, "rungs should be a whole number"),
    ({"down": "reviewer", "rungs": True}, "rungs should be a whole number"),
    ({"down": "reviewer", "floor": "high"}, "floor should be one of light,"
                                            " standard, strong, frontier"),
    ({"down": "reviewer", "floor": ""}, "floor should be one of"),
    ({"down": "reviewer", "by": 1}, "by is not a key of a down entry"),
])
def test_a_malformed_down_entry_says_what_is_wrong(entry, why):
    got = said([entry])
    assert why in got
    assert WAITS not in got


def test_any_other_mapping_is_still_not_an_entry():
    assert "a step or a role" in said([{"effort": "reviewer"}])
    assert "a step or a role" in said([{}])


def test_the_list_of_cuts_alone_still_loads():
    assert said(["verify", "reviewer-wide"]) == ""


@pytest.mark.parametrize("presets", [
    {"lean": 1},
    {"lean": 1, "frugal": 2},
])
def test_presets_are_known_and_refused_until_measured(presets):
    got = said(["verify", "reviewer-wide"], presets=presets)
    assert PRESETS_WAIT in got
    assert "presets is not" not in got and "unknown" not in got


@pytest.mark.parametrize("presets, why", [
    ([1, 2], "presets should be a mapping of name to how many entries"),
    ({"lean": 0}, "lean should cut 1 or more"),
    ({"lean": 3}, "lean cuts 3 entries and the sacrifice list has 2"),
    ({"lean": "2"}, "lean should cut a whole number"),
    ({"": 1}, "a preset needs a name"),
])
def test_malformed_presets_say_what_is_wrong(presets, why):
    got = said(["verify", "reviewer-wide"], presets=presets)
    assert why in got
    assert PRESETS_WAIT not in got


def test_presets_with_no_sacrifice_list_have_nothing_to_cut():
    assert "presets name cut points on the sacrifice list, and this flow" \
           " has none" in said(presets={"lean": 1})


def test_no_shipped_flow_has_a_down_entry_or_presets():
    from agentweft.runner.cli import flows
    from agentweft.runner.config import config

    for name in flows():
        fm = config(name)
        assert not fm.get("presets")
        assert not any(isinstance(e, dict) for e in fm.get("sacrifice") or [])
