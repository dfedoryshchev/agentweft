"""a mark waiting on its sibling proof is taken off by the first step whose
red-test gate passed and that names no SIBLING TEST line (`asking.
sibling_proved`), not by the step the route names as the test writer. a flow
whose lead is a step of its route lays marks in its plan that wait for the
next red-test step, and a second red-test step before the tester would read
the proof off the wrong step; no shipped flow has that shape, and this pins
it: a shipped flow that gains it needs the proof keyed to the step that names
SIBLING TEST first. a lead that is no step of the route lays no plan: its
marks come from a finding and are sent straight to the test writer
(`asking.test_writer`), whose red-test is the next to pass, so there a second
red-test step reads no proof; what it needs is a step held to a red test
before any red-test step that is not."""
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft.flow import spec
from agentweft.guardrails.gates.redtest_gate import truth

FLOWS = Path(__file__).resolve().parents[1] / "flows"


def shipped():
    return sorted(p for p in FLOWS.glob("*/flow.yaml")
                  if not p.parent.name.startswith("_"))


def red_tests(raw):
    """-> [(step id, whether its red-test gate is held to red)], in order."""
    out = []
    for s in raw.get("steps") or []:
        if not isinstance(s, dict):
            continue
        gates = [g for g in s.get("gates") or []
                 if isinstance(g, dict) and g.get("gate") == "red-test"]
        if gates:
            out.append((spec.step_id(s), any(
                truth(g.get("red", True)) for g in gates)))
    return out


def red_test_steps(raw):
    return [s for s, _ in red_tests(raw)]


@pytest.mark.parametrize("path", shipped(), ids=lambda p: p.parent.name)
def test_no_shipped_flow_with_a_lead_has_two_red_test_steps(path):
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if spec.lead_of(raw) is None:
        return
    assert len(red_test_steps(raw)) <= 1, red_test_steps(raw)


@pytest.mark.parametrize("path", shipped(), ids=lambda p: p.parent.name)
def test_an_off_route_lead_s_flow_holds_a_step_to_red_before_any_other(path):
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if spec.lead_of(raw) is not None or spec.off_lead(raw) is None:
        return
    held = red_tests(raw)
    if held:
        assert held[0][1], held


def test_the_shipped_fix_flow_is_read_by_the_off_route_pin():
    raw = yaml.safe_load((FLOWS / "fix-with-test" / "flow.yaml").read_text(
        encoding="utf-8"))
    assert spec.lead_of(raw) is None and spec.off_lead(raw)
    assert red_tests(raw) == [("worker.md", True), ("patcher.md", False)]


def test_the_shipped_flows_are_read():
    assert len(shipped()) >= 5
