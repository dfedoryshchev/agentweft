"""a flow with no lead has no automation: a step's question waits for the
operator.

a step of such a flow that asks (a HANDOFF `QUESTION:`, or a `NEEDS:` the
run would otherwise take as the step's call or carry on past) parks the run
there for the operator, while nothing of the product has changed since the
run started, so no built tree is held; the next step never runs. the
operator's task asking to be asked is no signal: the same answer parks with
any task. once the product has changed, the park is observed only: the run
goes on as before and the head says it would have stopped.

the flow is a copy of the shipped fix-with-test that says `lead: none`, on
fake answers and a real git place.
"""
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.runner import asking, stops
from test_spec_conflict import a_place, end, folders, go, plain

SHIPPED = Path(__file__).resolve().parents[1] / "flows"


@pytest.fixture(autouse=True)
def leadless(tmp_path, monkeypatch):
    flows = tmp_path / "flows-none"
    shutil.copytree(SHIPPED, flows)
    yml = flows / "fix-with-test" / "flow.yaml"
    text = yml.read_text(encoding="utf-8")
    assert "lead: architect" in text
    yml.write_text(text.replace("lead: architect", "lead: none"),
                   encoding="utf-8")
    monkeypatch.setitem(go.__globals__, "FLOWS", flows)
    return flows

NL = chr(10)
BUGGY = "def add(a, b):" + NL + "    return a - b" + NL
FIXED = "def add(a, b):" + NL + "    return a + b" + NL
RED = ("from calc import add" + NL + NL + NL + "def test_add():" + NL
       + "    assert add(1, 2) == 3" + NL)
TASKS = ("add(1, 2) returns -1. ask if it is needed.",
         "add(1, 2) returns -1.")
QUESTION = ("QUESTION: calc.py:2 subtracts; should add also reject a"
            " string argument?" + NL
            + "SETTLED BY: none" + NL
            + "RECOMMEND: 0. leave strings as they are" + NL
            + "SIZE: one line in calc.py" + NL)
AT_WORKER = stops.PARKED + " at worker.md"


def block(asks="QUESTION: none" + NL, did="wrote a failing test for add"):
    return (NL + "HANDOFF" + NL + "DID:" + NL + "- " + did + NL
            + "DOUBTS:" + NL + "- none" + NL + asks + "END HANDOFF" + NL)


WORKER = ("FAILS: assert -1 == 3" + NL + "TEST: tests/test_calc.py" + NL
          + NL + RED)
ASKS = WORKER + block(QUESTION)
RIDES = (WORKER + NL + "NEEDS: should add(-1, 1) get a case of its own?" + NL
         + "RECOMMEND: leave it to the one case" + NL
         + "SIZE: zero code lines" + NL + block())
PATCHER = ("TEST: tests/test_calc.py" + NL + NL + "-    return a - b" + NL
           + "+    return a + b" + NL)


def a_bug(tmp_path):
    return a_place(tmp_path / "project", {"calc.py": BUGGY,
                                          "conftest.py": ""})


def writes(tmp_path):
    place = tmp_path / "project"

    def edits(step, n):
        if step == "worker.md":
            (place / "tests").mkdir(exist_ok=True)
            (place / "tests" / "test_calc.py").write_text(RED,
                                                          encoding="utf-8")
        if step == "patcher.md":
            (place / "calc.py").write_text(FIXED, encoding="utf-8")
    return edits


def held(folder):
    lines = [json.loads(l) for l in (folder / "steps.jsonl").read_text(
        encoding="utf-8").splitlines() if l.strip()]
    return [stops.park_of(l) for l in lines if stops.park_of(l)]


@pytest.mark.parametrize("task", TASKS)
def test_a_worker_s_question_parks_a_flow_with_no_lead(tmp_path, monkeypatch,
                                                       task):
    a_bug(tmp_path)
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test",
                        plain({"worker.md": [ASKS]}), writes(tmp_path),
                        "--task", task)
    assert code == stops.EXIT_STOP
    assert "patcher.md" not in asked
    assert end(tmp_path).status == AT_WORKER
    found = folders(tmp_path)[-1]
    assert "should add also reject a string argument" in (
        found / "question.md").read_text(encoding="utf-8")
    assert held(found)[-1][0] == stops.BY_NO_LEAD


def test_a_question_the_operator_answered_is_not_held_on_again(tmp_path,
                                                               monkeypatch):
    a_bug(tmp_path)
    go(tmp_path, monkeypatch, "fix-with-test", plain({"worker.md": [ASKS]}),
       writes(tmp_path), "--task", TASKS[1])
    first = folders(tmp_path)[-1]
    said = {"worker.md": [ASKS],
            "patcher.md": [PATCHER + block(did="add returns a + b")]}
    asked, _, _ = go(tmp_path, monkeypatch, "fix-with-test", plain(said),
                     writes(tmp_path), "--resume", first.name, "--answer",
                     "leave strings as they are")
    assert asked[:2] == ["worker.md", "patcher.md"]
    assert end(tmp_path).status != AT_WORKER


def test_a_no_code_needs_is_not_the_step_s_call_with_no_lead(tmp_path,
                                                             monkeypatch):
    a_bug(tmp_path)
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test",
                        plain({"worker.md": [RIDES]}), writes(tmp_path),
                        "--task", TASKS[1])
    assert code == stops.EXIT_STOP
    assert "patcher.md" not in asked
    assert end(tmp_path).status == AT_WORKER
    found = folders(tmp_path)[-1]
    assert "get a case of its own" in (found / "question.md").read_text(
        encoding="utf-8")
    assert held(found)[-1][0] == stops.BY_NO_LEAD


def test_a_question_after_the_product_changed_is_observed_only(tmp_path,
                                                                monkeypatch):
    a_bug(tmp_path)
    said = {"worker.md": [WORKER + block()],
            "patcher.md": [PATCHER + block(QUESTION, "add returns a + b")]}
    go(tmp_path, monkeypatch, "fix-with-test", plain(said), writes(tmp_path),
       "--task", TASKS[1])
    assert not end(tmp_path).status.startswith(stops.PARKED)
    head = (folders(tmp_path)[-1] / "handoff.md").read_text(encoding="utf-8")
    assert asking.NO_LEAD_WOULD.format(step="patcher.md") in head


def test_a_question_in_a_flow_that_writes_no_product_does_not_stop_it(
        tmp_path, monkeypatch):
    a_bug(tmp_path)
    said = {"worker.md": ["- calc.py:2 subtracts" + NL
                          + block(did="read the diff")],
            "reviewer.md": ["VERDICT: ok" + NL
                            + block(QUESTION, "reviewed the diff")]}
    asked, _, code = go(tmp_path, monkeypatch, "code-review", plain(said),
                        lambda step, n: None, "--task", "review calc.py")
    assert code != stops.EXIT_STOP
    assert "reviewer.md" in asked
    head = (folders(tmp_path)[-1] / "handoff.md").read_text(encoding="utf-8")
    assert not head.split(NL)[0].split(": ", 1)[1].startswith(
        "needs the operator"), head.split(NL)[0]


SECOND = ("QUESTION: should add also take a list of numbers?" + NL
          + "SETTLED BY: none" + NL
          + "RECOMMEND: no, two numbers only" + NL
          + "SIZE: three lines in calc.py" + NL)
TWO = WORKER + block(QUESTION + SECOND)


def test_a_step_s_questions_reach_the_operator_at_once_and_one_answer_answers_them(
        tmp_path, monkeypatch):
    a_bug(tmp_path)
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test",
                        plain({"worker.md": [TWO]}), writes(tmp_path),
                        "--task", TASKS[1])
    assert code == stops.EXIT_STOP
    first = folders(tmp_path)[-1]
    shown = (first / "question.md").read_text(encoding="utf-8")
    assert ("NEEDS: 1. calc.py:2 subtracts; should add also reject a string"
            " argument?" + NL + "RECOMMEND: 0. leave strings as they are"
            ) in shown
    assert ("NEEDS: 2. should add also take a list of numbers?" + NL
            + "RECOMMEND: no, two numbers only") in shown
    said = {"worker.md": [TWO],
            "patcher.md": [PATCHER + block(did="add returns a + b")]}
    answer = "1. leave strings as they are" + NL + "2. no lists"
    asked, sent, _ = go(tmp_path, monkeypatch, "fix-with-test", plain(said),
                        writes(tmp_path), "--resume", first.name, "--answer",
                        answer)
    assert asked[:2] == ["worker.md", "patcher.md"]
    assert not end(tmp_path).status.startswith(stops.PARKED)
    told = sent[0]
    assert "should add also reject a string argument?" in told
    assert "should add also take a list of numbers?" in told
    assert answer in told


def test_a_part_left_unanswered_is_asked_again_alone(tmp_path, monkeypatch):
    a_bug(tmp_path)
    go(tmp_path, monkeypatch, "fix-with-test", plain({"worker.md": [TWO]}),
       writes(tmp_path), "--task", TASKS[1])
    first = folders(tmp_path)[-1]
    said = {"worker.md": [TWO],
            "patcher.md": [PATCHER + block(did="add returns a + b")]}
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test", plain(said),
                        writes(tmp_path), "--resume", first.name, "--answer",
                        "1. leave strings as they are")
    assert code == stops.EXIT_STOP
    assert "patcher.md" not in asked
    assert end(tmp_path).status == AT_WORKER
    again = folders(tmp_path)[-1]
    shown = (again / "question.md").read_text(encoding="utf-8")
    assert ("NEEDS: should add also take a list of numbers?" + NL
            + "RECOMMEND: no, two numbers only") in shown
    assert "reject a string argument" not in shown
    asked, _, _ = go(tmp_path, monkeypatch, "fix-with-test", plain(said),
                     writes(tmp_path), "--resume", again.name, "--answer",
                     "no lists")
    assert asked[:2] == ["worker.md", "patcher.md"]
    assert not end(tmp_path).status.startswith(stops.PARKED)


@pytest.mark.parametrize("answer, left", [
    ("1. a\n2. b", []),
    ("1) a\n 2. b", []),
    ("1. a", [2]),
    ("2. b", [1]),
    ("a and b", [1, 2]),
    ("1. a, see 2. below", [2]),
    ("", [1, 2]),
    (None, [1, 2]),
])
def test_the_parts_an_answer_leaves_unanswered(answer, left):
    from agentweft.runner import lead

    assert lead.unanswered(answer, 2) == left


def test_a_no_lead_step_s_questions_are_one_picker_each_in_one_form():
    from types import SimpleNamespace

    from agentweft.clients.claude_code import ClaudeCode
    from agentweft.runner import question

    first = ("should total on non-empty lists of strings behave as sum does?"
             " Options are concatenate, raise TypeError")
    second = ("what should total(None) do? Options are raise TypeError,"
              " return 0")
    out = SimpleNamespace(block={"state": asking.PRESENT, "questions": [
        {"question": first, "recommend": "raise TypeError"},
        {"question": second, "recommend": "return 0"}]})
    text = asking.no_lead_question(None, "patcher.md", out, asking.PARK)
    q = question.of_stop({"cause": stops.PARKED, "step": "patcher.md"}, "p-2",
                         role="patcher", leads=False, question=text)
    pickers = ClaudeCode().ask(question.asking(q, "p-1"), False)["pickers"]
    assert [p["question"] for p in pickers] == ["1. " + first, "2. " + second]
    assert [[o["label"] for o in p["options"]] for p in pickers] == [
        ["raise TypeError (recommended)", "concatenate"],
        ["return 0 (recommended)", "raise TypeError"]]


def test_the_gates_a_no_lead_question_runs_are_booked_to_the_checks_lap(
        monkeypatch):
    from types import SimpleNamespace

    from agentweft.runner.laps import Laps

    lap = Laps(0.0, "asks")
    seen = []

    def gates(run, route, step, out, run_dir=None):
        seen.append(lap.now)
        return [], []
    monkeypatch.setattr(asking, "no_lead_question",
                        lambda run, step, out, hold: "NEEDS: which one?")
    monkeypatch.setattr(asking, "check_step", gates)
    got = asking.no_lead_asks(SimpleNamespace(), None, "worker.md",
                              SimpleNamespace(meta={}), asking.PARK, lap=lap)
    assert got == ("NEEDS: which one?", ([], []))
    assert seen == ["checks"]
    assert lap.now == "asks"


class Writes(object):
    steps = [{"role": "worker", "writes": "tests"},
             {"role": "patcher", "writes": "product"}]


def test_a_flow_with_a_lead_is_not_held_by_the_rule():
    class Run(object):
        lead = "planner.md"
        fm = Writes()
        start = None
    assert asking.no_lead_hold(Run()) is None


def test_a_run_with_no_snapshot_only_observes():
    class Run(object):
        lead = None
        fm = Writes()
        start = None
    assert asking.no_lead_hold(Run()) == asking.OBSERVE


def test_a_flow_with_no_product_step_is_not_held_by_the_rule():
    class Run(object):
        lead = None
        fm = type("Fm", (object,), {"steps": [{"role": "worker"},
                                              {"role": "reviewer",
                                               "writes": "none"}]})()
        start = None
    assert asking.no_lead_hold(Run()) is None
