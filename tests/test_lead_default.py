"""every shipped flow names its lead, and a flow that names none has no
automation.

a flow whose route has a planner leads with it. no shipped flow turns the
consult rung on: `consults:` is left to its default, 0. a flow written with
`lead: none` still parks every question for the operator, and the park says
there is no automation in that flow.
"""
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.flow import reader, spec
from agentweft.runner import consult, stops
from test_no_lead_question import AT_WORKER, ASKS, RIDES, a_bug, held, writes
from test_spec_conflict import end, folders, go, plain

FLOWS = Path(__file__).resolve().parents[1] / "flows"
PLANNED = ("_template", "build-feature", "ops-check", "repo-audit",
           "weekly-digest")
OFF = (("fix-with-test", "architect"), ("code-review", "architect"),
       ("release-notes", "ba"), ("summarise-and-check", "ba"))


def shipped():
    return [f.name for f in sorted(FLOWS.iterdir())
            if (f / "flow.yaml").is_file()]


def raw_of(flow, root=FLOWS):
    return reader.read((root / flow / "flow.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("flow", PLANNED)
def test_a_flow_whose_route_has_a_planner_leads_with_it(flow):
    raw = raw_of(flow)
    assert raw.get("lead") == "planner"
    assert spec.lead_of(raw) == "planner.md"
    assert spec.check(raw) == []


def test_every_shipped_flow_names_a_lead_other_than_none():
    for flow in shipped():
        said = raw_of(flow).get("lead")
        assert isinstance(said, str) and said.strip(), flow
        assert said != spec.NO_LEAD, flow


@pytest.mark.parametrize("flow,role", OFF)
def test_a_flow_with_no_planner_leads_with_a_role_that_runs_no_step(flow,
                                                                    role):
    raw = raw_of(flow)
    assert raw.get("lead") == role
    assert spec.lead_of(raw) is None
    assert spec.off_lead(raw) == role + ".md"
    assert spec.check(raw) == []


@pytest.mark.parametrize("flow,role", OFF)
def test_the_tier_table_asks_a_default_for_the_off_route_lead(flow, role):
    import yaml
    from agentweft import tiers

    data = yaml.safe_load(tiers.SHIPPED.read_text(encoding="utf-8"))
    assert role in tiers.roles_of(FLOWS)[flow]
    assert data["defaults"][flow][role] == {"tier": "strong",
                                            "evidence": tiers.UNMEASURED}
    assert tiers.check_defaults(data, FLOWS) == []


def test_no_shipped_flow_turns_the_consult_rung_on():
    for found in sorted(FLOWS.iterdir()):
        if (found / "flow.yaml").is_file():
            raw = raw_of(found.name)
            assert raw.get("consults", 0) == 0, found.name
            assert consult.cap_of(raw) == 0, found.name


@pytest.mark.parametrize("cap", (None, 2))
def test_the_lead_is_taught_the_consult_only_where_the_flow_allows_one(
        tmp_path, monkeypatch, cap):
    import test_lead

    flows = tmp_path / "flows-cap"
    shutil.copytree(FLOWS, flows)
    if cap:
        yml = flows / "build-feature" / "flow.yaml"
        yml.write_text(yml.read_text(encoding="utf-8").replace(
            "lead: planner\n", "lead: planner\nconsults: " + str(cap) + "\n"),
            encoding="utf-8")
    monkeypatch.setitem(test_lead.run_it.__globals__, "FLOWS", flows)
    asked, sent, _, _, _ = test_lead.build(tmp_path, monkeypatch, [],
                                           (test_lead.WORKER,))
    planner = sent[asked.index("planner.md")]
    assert ("CONSULT: architect" in planner) is bool(cap)
    assert not any("CONSULT: architect" in p for s, p in zip(asked, sent)
                   if s != "planner.md")


@pytest.fixture
def leadless(tmp_path, monkeypatch):
    """a copy of the shipped flows whose fix-with-test says `lead: none`."""
    flows = tmp_path / "flows-none"
    shutil.copytree(FLOWS, flows)
    yml = flows / "fix-with-test" / "flow.yaml"
    text = yml.read_text(encoding="utf-8")
    lines = [l for l in text.split("\n") if not l.startswith("lead:")]
    lines.insert(1, "lead: none")
    yml.write_text("\n".join(lines), encoding="utf-8")
    monkeypatch.setitem(go.__globals__, "FLOWS", flows)
    return flows


@pytest.mark.parametrize("said", (ASKS, RIDES), ids=("question", "needs"))
def test_lead_none_parks_the_question_and_says_there_is_no_automation(
        tmp_path, monkeypatch, leadless, said):
    a_bug(tmp_path)
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test",
                        plain({"worker.md": [said]}), writes(tmp_path),
                        "--task", "add(1, 2) returns -1.")
    assert code == stops.EXIT_STOP
    assert "patcher.md" not in asked
    assert end(tmp_path).status == AT_WORKER
    by, what = held(folders(tmp_path)[-1])[-1]
    assert by == stops.BY_NO_LEAD
    assert "no automation in this flow" in what
