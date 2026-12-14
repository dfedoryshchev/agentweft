"""the preset: build-feature's work in a wider team, kept beside the shipped
flows and listed by none of them.

the planner is step 1 and the lead; a business analyst and an architect run
as steps of the route after it, each ending on a typed line a gate reads;
then the tester, the worker, the two reviewers and the retro, as in
build-feature. the consult rung stays off (`consults: 0`): a consult answers
under the role's own file, the name such a step holds, so the spec refuses
`consults:` above 0 beside a `ba` or `architect` step.

a run of it goes through the real step path on canned answers, no model
called.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.flow import reader, spec
from agentweft.runner import cli, consult, prompts
from test_lead import AFTER, OK, PLAN, TEST, TESTER, WORKER, run_it

FLOWS = Path(__file__).resolve().parents[1] / "flows"
PRESET = "_preset"
BA = "ba.md"
ARCH = "architect.md"
BA_SAYS = ("- checked: mul(2, 3) is 6 - TASK.md:3" + "\n"
           + "REQUEST: one reading" + "\n")
ARCH_SAYS = ("- calc.py holds add, and mul goes beside it" + "\n"
             + "DESIGN: calc.py owns mul" + "\n")
ORDER = ["planner.md", BA, ARCH, "tester.md", "worker.md", "reviewer.md",
         "reviewer-runs.md"]


def raw_of(flow):
    return reader.read((FLOWS / flow / "flow.yaml").read_text(encoding="utf-8"))


def team(*roles, **more):
    raw = {"name": "x", "steps": [{"role": r, "prompt": r + ".md"}
                                  for r in roles]}
    raw.update(more)
    return raw


@pytest.mark.parametrize("role", spec.OFF_ROUTE)
def test_consults_beside_a_step_that_plays_the_consulted_role_are_refused(
        role):
    [said] = spec.check(team("planner", role, "worker", lead="planner",
                             consults=2))
    assert said.startswith("consults")
    assert role + ".md" in said


@pytest.mark.parametrize("raw", (
    team("planner", "ba", "architect", "worker", lead="planner", consults=0),
    team("planner", "ba", "worker", lead="planner"),
    team("planner", "worker", lead="planner", consults=2),
    team("worker", "patcher", lead="architect", consults=0),
), ids=("zero", "unset", "no-such-step", "off-route-lead"))
def test_consults_are_left_alone_where_no_step_holds_the_name(raw):
    assert spec.check(raw) == []


def test_the_preset_is_the_planned_team_with_the_rung_off():
    raw = raw_of(PRESET)
    assert spec.check(raw) == []
    roles = [s["role"] for s in raw["steps"]]
    assert roles == ["planner", "ba", "architect", "tester", "worker",
                     "reviewer", "reviewer"]
    assert raw["lead"] == "planner"
    assert spec.lead_of(raw) == "planner.md"
    assert raw["consults"] == 0 and consult.cap_of(raw) == 0
    assert raw["retro"] is True
    for step in raw["steps"][1:3]:
        assert step["writes"] == "none"
        assert [g["gate"] for g in step["gates"]] == ["regex"]
        assert step["gates"][0]["present"] is True


def test_the_preset_is_listed_by_nothing_that_lists_the_shipped_flows(
        monkeypatch):
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(FLOWS)])
    assert PRESET not in cli.flows()
    assert "build-feature" in cli.flows()


def test_the_preset_shares_build_feature_s_words_for_every_role_they_share():
    own = FLOWS / PRESET
    for name in sorted(p.name for p in (FLOWS / "build-feature").glob("*.md")):
        assert (own / name).read_text(encoding="utf-8") == (
            FLOWS / "build-feature" / name).read_text(encoding="utf-8"), name


def preset(tmp_path, monkeypatch, ba=(BA_SAYS,), arch=(ARCH_SAYS,)):
    answers = {"planner.md": [PLAN], BA: list(ba), ARCH: list(arch),
               "tester.md": [TESTER], "worker.md": [WORKER],
               "reviewer.md": [OK], "reviewer-runs.md": [OK]}
    writes = {"tester.md": [("tests/test_mul.py", TEST)],
              "worker.md": [("calc.py", AFTER)]}
    return run_it(tmp_path, monkeypatch, PRESET, answers, writes)


def test_a_run_of_the_preset_goes_through_every_seat_in_order(tmp_path,
                                                              monkeypatch):
    asked, sent, code, folder, project = preset(tmp_path, monkeypatch)
    assert code == 0
    assert [s for s in asked if s in ORDER] == ORDER
    for seat in (BA, ARCH):
        told = sent[asked.index(seat)]
        assert "- behaviour: mul(2, 3) is 6" in told
    assert "def mul" in (project / "calc.py").read_text(encoding="utf-8")


@pytest.mark.parametrize("seat", (BA, ARCH))
def test_a_seat_that_ends_on_no_typed_line_is_held_by_its_gate(
        tmp_path, monkeypatch, seat):
    bare = "- read the plan, nothing to add" + "\n"
    said = {BA: (BA_SAYS,), ARCH: (ARCH_SAYS,)}
    said[seat] = (bare,)
    asked, _, code, folder, _ = preset(tmp_path, monkeypatch, ba=said[BA],
                                       arch=said[ARCH])
    assert code != 0
    assert asked.count(seat) >= 2
    assert "tester.md" not in asked
    assert "no match for" in (folder / "gates.md").read_text(encoding="utf-8")
