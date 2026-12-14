"""fix-with-test ships with `lead: architect`, a lead that is no step of
its route, called only when a step asks. a copy of the flow that names
`lead: none` parks a question its steps cannot go on without for the
operator.

a question a step cannot go on without goes to it before the operator, the
way build-feature's planner takes one. it raises no question of its own, it
changes no file, and what only the operator can settle still goes up without
a call: a CONFLICT line, a question that names a test the run started with,
a typed SPLIT beside it.
"""
import json
import shutil
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.flow import spec
from agentweft.runner import engine, stops
from agentweft.runner.config import config

from test_lead import FLOWS, NL, run_it

LEAD = "architect.md"
BUG = "add(1, 2) returns -1"
NO_RED_ASKS = ("add(1, 2) is 3 on this code, so no test was written." + NL
               + NL + "HANDOFF" + NL + "DID:" + NL
               + "- wrote no test: add(1, 2) gives 3" + NL
               + "QUESTION: calc.py:2 already adds, so add(1, 2) is 3. was"
               " the report about another input?" + NL
               + "RECOMMEND: close the report as not seen on this code" + NL
               + "END HANDOFF" + NL)
NOTHING_TO_TEST = ("the code already does it, so no test was written." + NL
                   + NL + "FAILS: none" + NL + "TEST: none written" + NL + NL
                   + "HANDOFF" + NL + "DID:" + NL
                   + "- wrote no test: the code already does the ask" + NL
                   + "QUESTION: none" + NL + "END HANDOFF" + NL)
CLOSE = ("DECIDED: close: the request already holds" + NL
         + "why: calc.py:2 returns a + b, so add(1, 2) is 3 as the report"
         " wants" + NL)
ESCALATE = "ESCALATE: the report may name another input only its writer knows" + NL
OLD_TEST = ("from calc import add" + NL + NL + NL + "def test_add_zero():" + NL
            + "    assert add(0, 0) == 0" + NL)
ON_A_START_TEST = ("no test was written." + NL + NL + "HANDOFF" + NL + "DID:"
                   + NL + "- wrote no test" + NL
                   + "QUESTION: calc.py:2 already adds, and"
                   " tests/test_old.py::test_add_zero covers add; should it"
                   " change to take the report?" + NL
                   + "RECOMMEND: change tests/test_old.py::test_add_zero" + NL
                   + "END HANDOFF" + NL)
CONFLICT = ('CONFLICT: TASK.md:3 "mul(a, b) returns a times b"' + NL
            + "request: mul should add" + NL)


def copied(tmp_path, monkeypatch, lead):
    """-> a copy of the shipped flows whose fix-with-test names `lead`, the
    flows the runs below read."""
    flows = tmp_path / ("flows-" + lead)
    shutil.copytree(FLOWS, flows)
    yml = flows / "fix-with-test" / "flow.yaml"
    text = yml.read_text(encoding="utf-8")
    assert "lead: architect" in text
    yml.write_text(text.replace("lead: architect", "lead: " + lead),
                   encoding="utf-8")
    monkeypatch.setitem(run_it.__globals__, "FLOWS", flows)
    return flows


@pytest.fixture
def led(tmp_path, monkeypatch):
    return copied(tmp_path, monkeypatch, "architect")


@pytest.fixture
def leadless(tmp_path, monkeypatch):
    return copied(tmp_path, monkeypatch, "none")


def fix(tmp_path, monkeypatch, answers, writes=None, task=BUG, start=()):
    return run_it(tmp_path, monkeypatch, "fix-with-test", answers,
                  writes or {}, task=task, start=start)


def steps_of(folder):
    return [(json.loads(x)["step"], json.loads(x)["outcome"]) for x in (
        folder / "steps.jsonl").read_text(encoding="utf-8").splitlines()]


def test_the_shipped_fix_flow_leads_with_the_architect():
    assert config("fix-with-test").get("lead") == "architect"
    assert spec.lead_of(config("fix-with-test").raw) is None
    assert spec.off_lead(config("fix-with-test").raw) == LEAD


def test_the_shipped_fix_flow_asks_its_lead_before_any_park(tmp_path,
                                                            monkeypatch):
    asked, _, code, folder, _ = fix(tmp_path, monkeypatch, {
        "worker.md": [NO_RED_ASKS], LEAD: [ESCALATE]})
    assert asked[:2] == ["worker.md", LEAD]
    assert code == stops.EXIT_STOP
    assert (LEAD, "escalated") in steps_of(folder)


def test_a_leadless_fix_flow_parks_a_question_with_no_lead_call(
        tmp_path, monkeypatch, leadless):
    asked, _, code, folder, _ = fix(tmp_path, monkeypatch, {
        "worker.md": [NO_RED_ASKS], LEAD: [CLOSE]})
    assert asked == ["worker.md"]
    assert code == stops.EXIT_STOP
    assert LEAD not in [s for s, _ in steps_of(folder)]


def test_you_decide_to_a_park_of_a_leadless_fix_flow_keeps_the_park(
        tmp_path, monkeypatch, capsys, leadless):
    """the operator hands the call back, and the flow names no lead to take
    it: the run keeps waiting, no leg starts, and it says why."""
    asked, _, code, folder, _ = fix(tmp_path, monkeypatch, {
        "worker.md": [NO_RED_ASKS], LEAD: [CLOSE]})
    assert code == stops.EXIT_STOP
    capsys.readouterr()
    monkeypatch.setattr(sys, "argv", [
        "run.py", "fix-with-test", "--force", "--flows", str(leadless),
        "--resume", folder.name, "--answer", "you decide"])
    from agentweft.runner import taskstate
    monkeypatch.setattr(taskstate, "exit_of",
                        lambda state, reason=None, textual=False: 77
                        if state == taskstate.INPUT else 0)
    assert engine.main() == 77
    assert asked == ["worker.md"]
    assert "this flow names no lead to decide it, so the answer you decide" \
        " decides nothing and the run stays parked" in capsys.readouterr().out
    assert [p for p in (tmp_path / "runs").iterdir() if p.is_dir()] == [
        folder]


def test_a_copy_naming_the_architect_has_it_as_its_lead(led):
    from agentweft.flow import reader
    raw = spec.load(reader.read((led / "fix-with-test" / "flow.yaml")
                                .read_text(encoding="utf-8"))).raw
    assert spec.lead_of(raw) is None
    assert spec.off_lead(raw) == LEAD


def test_the_lead_decides_a_no_red_question_and_the_run_ends_in_one_leg(
        tmp_path, monkeypatch, led):
    asked, sent, code, folder, _ = fix(tmp_path, monkeypatch, {
        "worker.md": [NO_RED_ASKS, NOTHING_TO_TEST], LEAD: [CLOSE]})
    assert asked[:3] == ["worker.md", LEAD, "worker.md"]
    assert code == 0
    head = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "done: no change at worker.md" in head.split(NL)[0]
    assert not (folder / "question.md").exists()
    assert (LEAD, "decided") in steps_of(folder)
    told = sent[2]
    assert "DECIDED: close: the request already holds" in told


def test_the_lead_is_handed_the_request_and_where_the_spec_is(tmp_path,
                                                             monkeypatch,
                                                             led):
    asked, sent, _, _, _ = fix(tmp_path, monkeypatch, {
        "worker.md": [NO_RED_ASKS, NOTHING_TO_TEST], LEAD: [CLOSE]})
    prompt = sent[asked.index(LEAD)]
    assert BUG in prompt
    assert "TASK.md" in prompt
    assert "QUESTION FOR THE LEAD. worker.md" in prompt
    assert prompt.rstrip().endswith("not seen on this code")
    assert "you decide nothing" not in prompt


def test_a_question_the_lead_escalates_waits_for_the_operator(tmp_path,
                                                              monkeypatch,
                                                              led):
    asked, _, code, folder, _ = fix(tmp_path, monkeypatch, {
        "worker.md": [NO_RED_ASKS], LEAD: [ESCALATE]})
    assert asked[:2] == ["worker.md", LEAD]
    assert "worker.md" not in asked[2:]
    assert code == stops.EXIT_STOP
    question = (folder / "question.md").read_text(encoding="utf-8")
    assert question.startswith("NEEDS: worker.md could not make a test fail")
    assert "escalated it: the report may name another input" in question
    assert (LEAD, "escalated") in steps_of(folder)


def test_a_lead_answer_in_no_taught_form_waits_for_the_operator(tmp_path,
                                                                monkeypatch,
                                                                led):
    asked, _, code, folder, _ = fix(tmp_path, monkeypatch, {
        "worker.md": [NO_RED_ASKS], LEAD: ["close it, i think" + NL]})
    assert code == stops.EXIT_STOP
    assert "worker.md" not in asked[2:]
    assert "answered with neither DECIDED: nor ESCALATE:" in (
        folder / "question.md").read_text(encoding="utf-8")


def test_an_empty_lead_answer_waits_for_the_operator(tmp_path, monkeypatch,
                                                     led):
    asked, _, code, folder, _ = fix(tmp_path, monkeypatch, {
        "worker.md": [NO_RED_ASKS], LEAD: [""]})
    assert code == stops.EXIT_STOP
    assert "worker.md" not in asked[2:]
    assert (folder / "question.md").exists()


def test_a_lead_that_changes_a_file_is_not_held(tmp_path, monkeypatch, led):
    asked, _, code, folder, project = fix(
        tmp_path, monkeypatch, {"worker.md": [NO_RED_ASKS], LEAD: [CLOSE]},
        writes={LEAD: [("calc.py", "def add(a, b):" + NL + "    return 3" + NL)]})
    assert code == stops.EXIT_STOP
    assert "worker.md" not in asked[2:]
    assert "changed a file" in (folder / "question.md").read_text(
        encoding="utf-8")


def test_a_question_naming_a_start_test_never_costs_a_lead_call(tmp_path,
                                                                monkeypatch,
                                                                led):
    asked, _, code, folder, _ = fix(
        tmp_path, monkeypatch, {"worker.md": [ON_A_START_TEST]},
        start=[("tests/test_old.py", OLD_TEST)])
    assert LEAD not in asked
    assert code == stops.EXIT_STOP
    assert "tests/test_old.py::test_add_zero" in (
        folder / "question.md").read_text(encoding="utf-8")


def test_a_conflict_never_reaches_the_lead(tmp_path, monkeypatch, led):
    asked, _, code, folder, _ = fix(tmp_path, monkeypatch, {
        "worker.md": [CONFLICT]}, task="mul should add")
    assert LEAD not in asked
    assert asked[0] == "worker.md"
    assert "spec conflict at worker.md" in (folder / "handoff.md").read_text(
        encoding="utf-8").split(NL)[0]


def test_the_led_copy_is_the_flow_the_runs_read(tmp_path, monkeypatch, led):
    from agentweft.runner import prompts

    fix(tmp_path, monkeypatch, {"worker.md": [NO_RED_ASKS], LEAD: [CLOSE]})
    assert prompts.FLOW_ROOT == [str(led)]


def flow(**more):
    raw = {"name": "x", "steps": [{"role": "worker", "prompt": "worker.md"},
                                  {"role": "patcher", "prompt": "patcher.md"}]}
    raw.update(more)
    return raw


def test_a_lead_may_be_a_library_role_that_is_no_step():
    assert spec.check(flow(lead="architect")) == []
    assert spec.check(flow(lead="ba")) == []
    assert spec.off_lead(flow(lead="architect")) == "architect.md"
    assert spec.off_lead(flow(lead="worker")) is None
    assert spec.off_lead(flow(lead="none")) is None
    assert spec.off_lead(flow()) is None
    assert spec.lead_of(flow(lead="architect")) is None


def test_a_lead_that_is_neither_a_step_nor_a_library_role_is_refused():
    [said] = spec.check(flow(lead="judge"))
    assert said.startswith("lead names no step of the flow: judge")
    assert "architect" in said
    assert spec.off_lead(flow(lead="judge")) is None
    [said] = spec.check(flow(lead="architect.md"))
    assert said.startswith("lead names no step of the flow: architect.md")


def test_a_step_named_like_the_role_is_the_lead_as_a_step():
    raw = {"name": "x", "lead": "architect",
           "steps": [{"role": "architect", "prompt": "architect.md"},
                     {"role": "worker", "prompt": "worker.md"}]}
    assert spec.check(raw) == []
    assert spec.lead_of(raw) == "architect.md"
    assert spec.off_lead(raw) is None
