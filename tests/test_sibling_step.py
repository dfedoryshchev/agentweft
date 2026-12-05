"""a mark waiting on its sibling proof is taken off by the first step whose
red-test gate passed and that names no SIBLING TEST line (`asking.
sibling_proved`), not by the step the route names as the test writer. a flow
with a lead (where marks can wait) and a second red-test step before the
tester would read the proof off the wrong step; no shipped flow has that
shape, and this pins it: a shipped flow that gains it needs the proof keyed to
the step that names SIBLING TEST first."""
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft.flow import spec

FLOWS = Path(__file__).resolve().parents[1] / "flows"


def shipped():
    return sorted(p for p in FLOWS.glob("*/flow.yaml")
                  if not p.parent.name.startswith("_"))


def red_test_steps(raw):
    return [spec.step_id(s) for s in raw.get("steps") or []
            if isinstance(s, dict) and any(
                isinstance(g, dict) and g.get("gate") == "red-test"
                for g in s.get("gates") or [])]


@pytest.mark.parametrize("path", shipped(), ids=lambda p: p.parent.name)
def test_no_shipped_flow_with_a_lead_has_two_red_test_steps(path):
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if spec.lead_of(raw) is None and spec.off_lead(raw) is None:
        return
    assert len(red_test_steps(raw)) <= 1, red_test_steps(raw)


def test_the_shipped_flows_are_read():
    assert len(shipped()) >= 5
