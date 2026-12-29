"""a question the operator handed back with `you decide` is settled for the
passes before the hand-back: one that asks it again after it, or the lead
sending it up again, leaves it waiting on the operator.

whole rounds on the shipped build-feature, on fake answers and a real git
place, held by the head's one decision."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.orchestrate.decisions import Decision
from agentweft.runner import front, ruling, stops, summary
from test_end_after_a_park import (TESTER, UP, WORKER, carried, feature, head,
                                   needs)
from test_spec_conflict import NL
from test_step_question_route import block

ROUND = "Should mul round a float product? TASK.md:3 does not say"
LED = "DECIDED: no rounding" + NL + "why: TASK.md:3 says a times b" + NL


def asks(question):
    return block("QUESTION: " + question + NL + "RECOMMEND: no" + NL
                 + "SIZE: one line" + NL)


def carried_on(tmp_path, monkeypatch, words, again, lead=UP):
    """the worker asks ROUND and parks, the operator answers `words`, and the
    worker's next answer leaves `again` in its handoff. -> (the steps asked,
    the exit code, the head's one decision)."""
    _, _, code = feature(tmp_path, monkeypatch, {"worker.md": [
        WORKER + needs(ROUND)]})
    assert code == stops.EXIT_STOP
    asked, _, code = carried(tmp_path, monkeypatch, {
        "worker.md": [WORKER + again, WORKER + block()],
        "planner.md": [lead]}, words)
    lines = head(tmp_path)
    said = lines[lines.index("## the one decision") + 1:]
    return asked, code, said[:said.index("")]


@pytest.mark.parametrize("again, led", [(ROUND, False), (ROUND + ".", True)],
                         ids=["in the same words", "escalated"])
def test_a_question_handed_back_and_left_open_waits_on_the_operator(
        tmp_path, monkeypatch, again, led):
    asked, code, said = carried_on(tmp_path, monkeypatch, "you decide",
                                   asks(again))
    assert ("planner.md" in asked) == led
    assert code == stops.EXIT_OK
    assert front.NOTHING_WAITS not in said
    assert "- " + again in said, said


def test_a_question_handed_back_and_decided_by_the_lead_waits_on_nobody(
        tmp_path, monkeypatch):
    _, _, said = carried_on(tmp_path, monkeypatch, "you decide",
                            asks(ROUND + "."), LED)
    assert front.LED + ROUND + "." in said, said
    assert "- " + ROUND + "." not in said


def test_a_question_the_operator_answered_still_waits_on_nobody(
        tmp_path, monkeypatch):
    _, _, said = carried_on(tmp_path, monkeypatch, "no rounding",
                            asks(ROUND))
    assert said[-1] == front.NOTHING_WAITS, said


# a doubt is a question when it ends on a question mark
DOUBTED = "Should mul round a float product?"
MADE = WORKER + "the call i made: no rounding" + NL


def doubts(question):
    return block().replace("DOUBTS:" + NL + "- none",
                           "DOUBTS:" + NL + "- " + question)


@pytest.mark.parametrize("parks", [1, 2])
@pytest.mark.parametrize("again", [False, True])
def test_a_hand_back_settles_the_doubts_of_the_steps_before_it_alone(
        tmp_path, monkeypatch, parks, again):
    feature(tmp_path, monkeypatch, {
        "tester.md": [TESTER + doubts(DOUBTED)],
        "worker.md": [WORKER + needs(DOUBTED)]})
    if parks == 2:
        _, _, code = carried(tmp_path, monkeypatch, {
            "worker.md": [WORKER + needs(DOUBTED)]}, "you decide")
        assert code == stops.EXIT_STOP
    _, _, code = carried(tmp_path, monkeypatch, {
        "worker.md": [MADE + (doubts(DOUBTED) if again else block())]},
        "you decide")
    lines = head(tmp_path)
    said = lines[lines.index("## the one decision") + 1:]
    said = said[:said.index("")]
    assert code == stops.EXIT_OK
    assert (front.NOTHING_WAITS in said) == (not again), said
    assert any(l.startswith("- " + DOUBTED) for l in said) == again
    assert not any("tester" in l for l in said), said


@pytest.mark.parametrize("words, count", [
    (["you decide"], 0), (["You decide: keep it small"], 0), (["yours: go"], 0),
    (["no rounding"], 1), (["you decide", "no rounding"], 1)])
def test_a_hand_back_settles_no_question_and_an_answer_does(words, count):
    decided = [Decision("ruling for worker.md: " + w, "asked by worker.md in"
                        " f-1:" + NL + NL + "NEEDS: " + ROUND
                        + ruling.ANSWERED + w + ruling.ANSWERED_BY + "someone"
                        + ruling.ANSWERED_END, None) for w in words]
    assert len(summary.settled(decided, [], "f-1")) == count
