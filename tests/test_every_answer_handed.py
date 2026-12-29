"""a step asked again is handed every answer it was given in the run.

a step can ask, be answered and ask something else, of the operator over two
legs or of the flow's lead inside one. its next go held the newest answer only,
so it asked again for what it had been told, or built on a guess.
"""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import asking, engine, errors, stops

from test_lead import (AFTER, DECIDED, INTS, NEEDS, OK, PLAN, TEST, TESTER,
                       TESTER_ASKS, WORKER, run_it)
from test_ruling import a_flow, folders, run

NL = chr(10)
HOW = "keep amounts as strings, or make them numbers?"
ZERO = "is a zero amount written at all?"
FIRST = "numbers, as JSON numbers." + NL + "round none of them: 1.005 stays"
SECOND = "yes, as 0"
EARLIER = "answers this step was already given in this run"


def asks(question):
    return ("NEEDS: " + question + NL + "CITES:" + NL
            + "- TASK.md:2 - amounts are strings" + NL)


def prompts_of(tmp_path, monkeypatch, asker, answers, says=None, task=()):
    """-> each prompt `asker` is sent over the legs `answers` carry on, `says`
    its answers in order. `task` is what the first leg is given as one."""
    d = a_flow(tmp_path, monkeypatch, gated=False)
    if task:
        (d / "a.md").write_text("you are the a. the task: {TASK}" + NL,
                                encoding="utf-8")
    says = says or [asks(HOW), asks(ZERO), "done" + NL]
    sent = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        if step != asker:
            return "done by another" + NL, False
        sent.append(prompt)
        return says[min(len(sent), len(says)) - 1], False

    monkeypatch.setattr(engine, "call", fake_call)
    codes = [run(monkeypatch, "ask", "--force", *task)]
    for answer in answers:
        codes.append(run(monkeypatch, "ask", "--force", "--resume",
                         folders(tmp_path)[-1].name, "--answer", answer))
    assert codes == [stops.EXIT_STOP] * len(answers) + [stops.EXIT_OK]
    return sent


@pytest.mark.parametrize("step", ["a.md", "b.md"])
def test_a_second_answer_is_handed_with_the_first_and_its_question(
        tmp_path, monkeypatch, step):
    _, second, third = prompts_of(tmp_path, monkeypatch, step,
                                  [FIRST, SECOND])
    assert second.count(FIRST) == 1 and EARLIER not in second
    assert third.count(FIRST) == 1
    assert third.index(EARLIER) < third.index(asks(HOW).strip()) \
        < third.index(FIRST) < third.index(asks(ZERO).strip())
    assert third.rstrip().endswith(SECOND)


def test_a_third_answer_is_handed_with_both_before_it(tmp_path, monkeypatch):
    last = prompts_of(tmp_path, monkeypatch, "b.md", [FIRST, SECOND, "no"], [
        asks(HOW), asks(ZERO), asks("and a negative one?"), "done" + NL])[-1]
    assert last.count(EARLIER) == 1
    # above it, the rulings on record name each answer by its first line
    last = last[last.index(EARLIER):]
    assert last.index(FIRST) < last.index(SECOND) < last.index(
        "and a negative one?")
    assert last.count(FIRST) == last.count(SECOND) == 1


def test_a_later_answer_to_the_same_question_is_the_last_one_read(
        tmp_path, monkeypatch):
    last = prompts_of(tmp_path, monkeypatch, "a.md", [FIRST, SECOND], [
        asks(HOW), asks(HOW), "done" + NL])[-1]
    assert "the later one holds" in last
    assert last.index(FIRST) < last.rindex(SECOND)
    assert last.rstrip().endswith(SECOND)


def test_an_answer_whose_go_was_cut_off_is_handed_again_with_no_new_one(
        tmp_path, monkeypatch):
    a_flow(tmp_path, monkeypatch, gated=False)
    sent = []
    says = [asks(HOW), errors.Outage("hit your limit", "7pm"), "done" + NL]

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        if step != "a.md":
            assert FIRST not in prompt
            return "done by another" + NL, False
        sent.append(prompt)
        if isinstance(says[len(sent) - 1], Exception):
            raise says[len(sent) - 1]
        return says[len(sent) - 1], False

    monkeypatch.setattr(engine, "call", fake_call)
    run(monkeypatch, "ask", "--force")
    for more in (["--answer", FIRST], []):
        code = run(monkeypatch, "ask", "--force", "--resume",
                   folders(tmp_path)[-1].name, *more)
    assert code == stops.EXIT_OK and len(sent) == 3
    assert sent[1].count(FIRST) == sent[2].count(FIRST) == 1
    assert sent[2].index(EARLIER) < sent[2].index(asks(HOW).strip()) \
        < sent[2].index(FIRST)


CONFLICT = ('CONFLICT: TASK.md:2 "amounts are strings with 2 decimals"' + NL
            + "request: write them as numbers" + NL)


@pytest.mark.parametrize("asker", ["a.md", "b.md"])
def test_an_answer_that_amends_the_request_is_handed_after_the_one_it_takes_back(
        tmp_path, monkeypatch, asker):
    last = prompts_of(tmp_path, monkeypatch, asker, [
        FIRST, "request: strings, never numbers", SECOND], [
            asks(HOW), CONFLICT, asks(ZERO), "done" + NL],
        ("--task", "write the amounts"))[-1]
    last = last[last.index(EARLIER):]
    assert "the later one holds" in last
    assert last.index(FIRST) < last.index("strings, never numbers") \
        < last.index(asks(ZERO).strip())
    assert last.count("strings, never numbers") == 1
    assert last.rstrip().endswith(SECOND)


ANSWERS = {"planner.md": [PLAN, DECIDED, INTS], "tester.md": [TESTER],
           "worker.md": [NEEDS, TESTER_ASKS, WORKER], "reviewer.md": [OK],
           "reviewer-runs.md": [OK]}
WRITES = {"tester.md": [("tests/test_mul.py", TEST)],
          "worker.md": [("", ""), ("", ""), ("calc.py", AFTER)]}
KEPT = "why: TASK.md:3 says a times b and nothing about rounding"


def of(asked, sent, step):
    return [p for s, p in zip(asked, sent) if s == step]


def test_a_step_whose_lead_decided_twice_is_handed_both(tmp_path, monkeypatch):
    asked, sent, code, _, _ = run_it(tmp_path, monkeypatch, "build-feature",
                                     ANSWERS, WRITES)
    assert code == stops.EXIT_OK
    third = of(asked, sent, "worker.md")[2]
    assert NEEDS.strip() in third and KEPT in third
    assert third.index(KEPT) < third.index(TESTER_ASKS.strip())
    assert third.rstrip().endswith(INTS.strip())


def test_a_question_the_lead_passed_up_is_handed_with_the_one_it_decided(
        tmp_path, monkeypatch):
    answers = dict(ANSWERS, **{"planner.md": [
        PLAN, DECIDED, "ESCALATE: the operator's call" + NL]})
    asked, sent, code, folder, _ = run_it(tmp_path, monkeypatch,
                                          "build-feature", answers, WRITES)
    assert code == stops.EXIT_STOP
    monkeypatch.setattr(sys, "argv", sys.argv[:5] + [
        "--workdir", "project", "--resume",
        folder.name, "--answer", "whole numbers only"])
    engine.main()
    third = of(asked, sent, "worker.md")[2]
    assert NEEDS.strip() in third and KEPT in third
    assert third.index(KEPT) < third.index("cover a float product")
    assert third.rstrip().endswith("whole numbers only")


@pytest.mark.parametrize("told", [
    None, "x", ["x"], {"a.md": "x"}, {"a.md": [1]}])
def test_a_record_with_no_readable_answers_hands_the_newest_one(told):
    class Kept(object):
        state = {"told": told}

    class Leg(object):
        kept = Kept()

    leg = Leg()
    asking.carry_state(leg)
    assert not getattr(leg, "state_unread", None)
    assert getattr(leg, "told", {}) == {}
