"""a stop's head says one thing once: a question a step asked in one pass was
raised once, a red the step's gate saw is said as seen where the stop came
before it could stand as the run's proof, and a sentence a step ended with a
full stop gets no second one. the page is one a recorded run's worker left,
replayed on the shipped flow."""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
import test_golden as golden
from agentweft.runner import front, stops, summary

NL = chr(10)
TASK = "total([]) raises IndexError; fix it."
CALC = NL.join(["def total(xs):", "    result = xs[0]", "    for x in xs[1:]:",
                "        result += x", "    return result", ""])
RED = NL.join(["from calc import total", "", "",
               "def test_total_of_empty_list_does_not_raise_index_error():",
               "    try:", "        total([])", "    except IndexError as e:",
               "        raise AssertionError(f\"total([]) raised IndexError:"
               " {e}\")", ""])
PAGE = """FAILS: IndexError: list index out of range (calc.py:2 `result = xs[0]`)
TEST: test_calc.py

""" + RED + """
HANDOFF
DID:
- Wrote a failing test for the bug, as asked. The code is not fixed. The cause is at calc.py:2: `total` reads `xs[0]` without checking whether the list is empty, so `total([])` raises IndexError.
BECAUSE:
- There is no spec to settle the return value, so it is left as a question.
  from: own read
  led to: QUESTION
VERIFIED:
- The new test fails on the unpatched code.
  cmd: python -m pytest -q test_calc.py
  saw: 1 failed
NOT VERIFIED:
- none
ASSUMED:
- A new test file, test_calc.py at the repo root, run with pytest.
  why: there was no test file or test configuration in the repo, and pytest 9.0.2 is installed.
  if wrong: the test has to move to wherever the project keeps its tests.
DOUBTS:
- none
QUESTION: What should `total([])` return? The fix at calc.py:2 depends on it, and the test that checks the value should be written once it is known.
OPTIONS:
- return 0
- raise ValueError
- return None
SETTLED BY: none
RECOMMEND: return 0. It matches Python's `sum([])` and is the usual meaning of an empty total.
SIZE: one line, one file (calc.py)
MUST NOT MISS:
- none
TRIED:
- none
READ:
- calc.py:1-5 - `result = xs[0]` at line 2 is the only place an empty list fails.
END HANDOFF
"""
RED_WAITS = ("red first: red on worker.md (red, exit 1, python -m pytest -q"
             " test_calc.py); a question came up there, and the run holds no"
             " red proof")
CASE = {"place": {"calc.py": CALC}, "git": True, "args": ["--task", TASK],
        "answers": {"worker.md": [golden.say(PAGE, {"test_calc.py": RED})]}}


@pytest.fixture
def stopped(tmp_path, monkeypatch, capsys):
    """-> stopped(legs, answers): the head of the last leg of the recorded
    page's run, replayed on the shipped fix-with-test."""
    def go(**more):
        got = golden.replay("fix-with-test", dict(CASE, **more), tmp_path,
                            monkeypatch, capsys)
        assert not [r for r in ([got["raised"]] if not isinstance(
            got["raised"], list) else got["raised"]) if r], got["raised"]
        return got["handoff"]
    return go


def test_the_red_a_question_stopped_is_said_as_seen_and_not_yet_the_proof(
        stopped):
    lines = stopped()
    assert "- worker.md: PASS red-test - red, exit 1 (python -m pytest -q" \
        " test_calc.py)" in lines
    [suite] = [l for l in lines if l.startswith("suite: ")]
    assert suite == "suite: 1 of 1 gates passed; " + RED_WAITS + "."
    assert "- " + RED_WAITS in lines
    assert "not held" not in NL.join(lines)


def test_one_ask_of_one_pass_was_raised_once(stopped):
    lines = stopped()
    at = lines.index("## the one decision")
    assert lines[at + 1].startswith("- What should `total([])` return?")
    assert lines[at + 2] == "  raised by worker"


def test_a_sentence_that_ends_in_a_full_stop_gets_no_second_one(stopped):
    lines = stopped()
    said = [l for l in lines if l.startswith("- worker: A new test file")]
    assert len(said) == 2 and len(set(said)) == 1
    assert said[0] == (
        "- worker: A new test file, test_calc.py at the repo root, run with"
        " pytest? why: there was no test file or test configuration in the"
        " repo, and pytest 9.0.2 is installed. if wrong: the test has to move"
        " to wherever the project keeps its tests.")
    assert not [l for l in lines if ".. " in l or l.endswith("..")
                and not l.endswith("...")]


def test_the_leg_after_it_that_was_interrupted_says_the_same_of_the_red(
        stopped):
    lines = stopped(
        legs=[[], ["--resume", golden.LAST, "--answer", "return 0"]],
        answers={"worker.md": CASE["answers"]["worker.md"]
                 + [golden.INTERRUPTED]})
    title = [n for n, l in enumerate(lines) if l.startswith("# ")][-1]
    assert ": stopped: interrupted at worker.md" in lines[title]
    assert "- " + RED_WAITS in lines[title:]


def a_pass(outcome, by=None, n=1):
    line = {stops.PARK: stops.park_by(by)} if by else {}
    return {"step": "worker.md", "role": "worker", "n": n, "go": n,
            "outcome": outcome, "facts": summary.facts_of(line), "gates": [{
                "gate": "red-test", "ok": True, "detail": "red, exit 1",
                "command": "t", "skipped": False, "tests": []}]}


NOT_HELD = "not held: the red-test gate on worker.md went red"
ASKED = "red on worker.md (red, exit 1, t); a question came up there"


@pytest.mark.parametrize("outcome", ["ok", "gate failed", "refused", "parked",
                                     ""])
def test_a_red_whose_step_no_question_stopped_is_not_held(outcome):
    assert summary.red_first([a_pass(outcome)], held=False).startswith(NOT_HELD)


@pytest.mark.parametrize("by, said", [
    (stops.BY_MARK, ASKED), (stops.BY_UNREAD, ASKED), (stops.BY_SPLIT, ASKED),
    (stops.BY_START_TEST, ASKED), (stops.BY_NO_RECOMMENDATION, ASKED),
    (stops.BY_ESCALATED, ASKED), (stops.BY_REFUSED, ASKED),
    (stops.BY_UNASKED, ASKED), (stops.BY_NO_LEAD, ASKED),
    (stops.BY_LEAD_OWN, ASKED), (stops.BY_CONSULT, ASKED),
    (stops.BY_CONSULT_UNPAID, ASKED), (stops.BY_WRONG_TEST, ASKED),
    (stops.BY_SPEC_EDIT, ASKED), (stops.BY_TEST_EDIT, ASKED),
    (stops.BY_FENCE, NOT_HELD), (stops.BY_OFF_TASK, NOT_HELD),
    (stops.BY_NOT_SHOWN, NOT_HELD), (stops.BY_UNFIXED, NOT_HELD),
    (stops.BY_UNPROVEN, NOT_HELD), (stops.BY_REDO_CAP, NOT_HELD),
    (stops.BY_FALLBACK, NOT_HELD), (stops.BY_PAUSE, NOT_HELD),
    (stops.BY_PREFLIGHT, NOT_HELD)])
def test_what_held_a_park_says_whether_a_question_stopped_the_red(by, said):
    assert summary.red_first([a_pass("parked", by)], held=False).startswith(
        said)


def test_a_red_a_question_stopped_gives_way_to_a_later_pass_s():
    for first in (a_pass("asked"), a_pass("parked", stops.BY_NO_LEAD)):
        both = [first, a_pass("ok", n=2)]
        assert summary.red_first(both[:1], held=False).startswith(ASKED)
        assert summary.red_first(both, held=False).startswith("not held: ")
        assert summary.red_first(both, held=True).startswith("gate-proven on ")


def test_a_step_that_passed_and_paused_is_not_said_to_have_asked(
        tmp_path, monkeypatch):
    import test_red_order as ro

    place = ro.a_plain_place(tmp_path / "plain")
    (place / "tests").mkdir()
    (place / ro.SUPPLIED).write_text(ro.RED_TEST, encoding="utf-8")
    ro.a_flow(tmp_path, "build", ro.TESTER.replace(
        "    gates:", "    pause: user" + NL + "    gates:") + ro.WORKER)
    _, called = ro.running(tmp_path, monkeypatch, place, "build", {
        "tester.md": ({}, ro.NAMES_SUPPLIED),
        "worker.md": ({"calc.py": ro.FIXED}, "done")})
    assert called == ["tester.md"]
    head = ro.read(ro.folders()[-1] / "handoff.md")
    assert "not held: the red-test gate on tester.md went red" in head
    assert "a question came up there" not in head


def a_supplied_red(tmp_path, monkeypatch, found):
    """-> (the steps asked, the exit code, the head) of a run whose tester
    names a test the run was given, red as the run finds it, and `found`
    says a defect the lead leaves to the operator."""
    import test_already_broken as ab
    import test_finding_rung as fr
    import test_lead as tl

    monkeypatch.setattr(tl, "BEFORE", ab.BROKEN)
    supplied = ("import calc" + NL + NL + NL + "def test_sup():" + NL
                + '    assert hasattr(calc, "mul")' + NL)
    asked, _, code, folder, _ = tl.run_it(
        tmp_path, monkeypatch, "build-feature", {
            "planner.md": [tl.PLAN, "ESCALATE 1: the operator's call" + NL],
            "tester.md": ["FAILS: AssertionError" + NL
                          + "TEST: tests/test_sup.py::test_sup" + NL
                          + (fr.handoff_with(fr.FOUND_ITEM) if found else "")],
            "worker.md": [tl.WORKER], "reviewer.md": [tl.OK],
            "reviewer-runs.md": [tl.OK]},
        {"worker.md": [("calc.py", ab.BROKEN + ab.MUL)]},
        start=[("tests/test_sup.py", supplied)])
    return asked, code, (folder / "handoff.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("found", [True, False], ids=["a finding", "none"])
def test_a_finding_of_a_step_that_passed_takes_no_proof_from_the_run(
        tmp_path, monkeypatch, found):
    asked, code, head = a_supplied_red(tmp_path, monkeypatch, found)
    assert asked.count("planner.md") == (2 if found else 1)
    assert "worker.md" in asked and code == stops.EXIT_OK
    assert "red first: gate-proven on tester.md" in head \
        or "red first: shown on worker.md" in head
    assert "a question came up there" not in head


@pytest.mark.parametrize("found", [True, False], ids=["a finding", "none"])
def test_with_no_start_commit_a_given_test_is_no_proof_with_or_without_one(
        tmp_path, monkeypatch, found):
    """what refuses the worker is that nothing can show the given test red as
    the run started, and the head never lays it on the finding."""
    import test_lead as tl

    monkeypatch.setattr(tl, "git", lambda *a: "")
    asked, code, head = a_supplied_red(tmp_path, monkeypatch, found)
    assert "worker.md" not in asked and code == stops.EXIT_STOP
    assert "worker.md writes product code, and the run holds no red" in head
    assert "not held: the red-test gate on tester.md went red" in head
    assert "a question came up there" not in head


def test_a_question_asked_again_by_a_later_pass_is_counted_again():
    def raised(*at):
        points = [dict(front.point("worker", "which colour?"), at=n)
                  for n in at]
        return front.raised_by(front.clusters(points)[0])

    assert raised(0, 0) == "worker"
    assert raised(0, 1) == "worker, 2 times"
    assert raised(0, 0, 2, 2, 3) == "worker, 3 times"
    unplaced = [front.point("worker", "which colour?")] * 2
    assert front.raised_by(front.clusters(unplaced)[0]) == "worker, 2 times"


@pytest.mark.parametrize("ends, said", [
    ("it is installed", "it is installed."),
    ("it is installed.", "it is installed."),
    ("is it installed?", "is it installed?"),
    ("the rest is cut...", "the rest is cut..."),
    ("see `calc.py.`", "see `calc.py.`"), ("(see the spec.)",
                                           "(see the spec.)"),
    ("see calc.py:2", "see calc.py:2."), ("version 9.0.2", "version 9.0.2."),
])
def test_an_assumed_line_s_parts_each_end_once(ends, said):
    item = NL.join(["ints only", "why: " + ends, "if wrong: " + ends])
    assert summary.assumed(item) == "ints only? why: " + said \
        + " if wrong: " + said
    assert summary.assumed("ints only | why: " + ends) == \
        "ints only? why: " + said


def test_no_line_of_the_runner_s_says_the_step_s_own_words_as_the_task_s(
        stopped):
    lines = stopped()
    [ran] = [l for l in lines if l.startswith("fix-with-test ran ")]
    assert ran.endswith(" on: " + TASK)
    [task] = [l for l in lines if l.startswith("- task: ")]
    assert task.startswith("- task: " + TASK)
    assert "do not fix it" not in NL.join(lines)
