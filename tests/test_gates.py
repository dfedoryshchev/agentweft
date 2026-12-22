import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import gates


def test_regex_present():
    g = gates.build({"gate": "regex", "pattern": r"^## needs me"})
    assert g.run("## needs me\n- a")
    assert not g.run("## what changed\n- a")


def test_regex_absent():
    g = gates.build({"gate": "regex", "pattern": "TODO", "present": False})
    assert g.run("clean output")
    bad = g.run("TODO: finish this")
    assert not bad
    assert "should not" in bad.detail


@pytest.mark.parametrize("said, want", [
    ("false", False), ("False", False), ("no", False), ("off", False),
    ("0", False), (0, False), ("true", True), ("yes", True), ("on", True),
    ("1", True), (1, True), (True, True)])
def test_regex_present_written_as_text_or_a_number_is_read_as_said(said,
                                                                    want):
    g = gates.build({"gate": "regex", "pattern": "TODO", "present": said})
    assert bool(g.run("left a TODO here")) is want
    assert bool(g.run("clean output")) is not want


@pytest.mark.parametrize("said", ["maybe", "", 2, None, [False]])
def test_regex_present_that_is_neither_true_nor_false_breaks(said):
    r = gates.build({"gate": "regex", "pattern": "TODO",
                     "present": said}).run("left a TODO here")
    assert not r and r.broke and "present" in r.detail


def test_length_cap():
    g = gates.build({"gate": "length", "max_lines": 2})
    assert g.run("a\nb")
    assert not g.run("a\nb\nc")


def test_length_floor():
    g = gates.build({"gate": "length", "min_lines": 2})
    assert not g.run("a")


def test_an_unknown_gate_is_an_error_not_a_skip():
    with pytest.raises(ValueError):
        gates.build({"gate": "nonsense"})


@pytest.mark.parametrize("config, text", [
    ({"gate": "regex", "pattern": "TODO", "presnt": False}, "left a TODO"),
    ({"gate": "length", "max_lines": 2, "max_line": 1}, "a\nb"),
    ({"gate": "verdict", "passes": 1, "pass": 2}, "PASS: fine")],
    ids=["regex", "length", "verdict"])
def test_a_gate_built_with_an_option_it_does_not_take_breaks(config, text):
    r = gates.build(config).run(text)
    assert not r and r.broke and "unknown option" in r.detail, r.detail
