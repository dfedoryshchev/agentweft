"""an answer given as an option and a text is read by the runner as that
option, never as another: a free answer whose words the one parser would
read as "you decide" is refused, and a form answer is checked as far as the
resume it composes."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import question, ruling


def needs(ids):
    return question.shaped("f-1", question.NEEDS, "worker", "worker.md",
                           "which colour?", ids, None)


def conflict():
    return question.shaped("f-1", question.CONFLICT, "patcher", "patcher.md",
                           "the spec says red", [question.OVERRIDE,
                                                 question.REQUEST,
                                                 question.YOU_DECIDE], None)


@pytest.mark.parametrize("text", ["You decide later, blue now",
                                  "you decide", "yours: blue"])
def test_a_free_answer_read_as_a_hand_back_is_refused(text):
    q = needs([question.ANSWER, question.YOU_DECIDE])
    assert ruling.handed_back(text)
    with pytest.raises(ValueError, match="you-decide"):
        question.compose(q, question.ANSWER, text)
    with pytest.raises(ValueError):
        question.from_form(q, {"option": question.ANSWER, "text": text})


@pytest.mark.parametrize("option, text, kind", [
    (question.OVERRIDE, "you decide is fine, red wins", "override"),
    (question.REQUEST, "you decide nothing here, keep red", "request")])
def test_each_conflict_option_reads_as_itself(option, text, kind):
    said = question.compose(conflict(), option, text)
    assert ruling.kind_of(said) == kind


@pytest.mark.parametrize("ids", [
    [question.ANSWER], [question.ANSWER, question.YOU_DECIDE]])
@pytest.mark.parametrize("text", [
    "override: let the changed start test stand", "request: drop the test",
    "  Override : keep it", "REQUEST:x"])
def test_a_free_answer_read_as_another_option_is_refused(ids, text):
    q = needs(ids)
    assert ruling.kind_of(text)
    with pytest.raises(ValueError, match="reads as"):
        question.compose(q, question.ANSWER, text)
    with pytest.raises(ValueError):
        question.from_form(q, {"option": question.ANSWER, "text": text})


def test_the_hand_back_is_its_own_option():
    said = question.compose(needs([question.ANSWER, question.YOU_DECIDE]),
                            question.YOU_DECIDE)
    assert ruling.handed_back(said)


def test_a_plain_answer_is_read_as_given():
    q = needs([question.ANSWER, question.YOU_DECIDE])
    said = question.compose(q, question.ANSWER, "blue, and you decide the"
                            " shade")
    assert said == "blue, and you decide the shade"
    assert not ruling.handed_back(said)


def test_a_form_answer_is_checked_as_far_as_its_resume():
    q = question.shaped("f-1", question.BUDGET, "worker", "worker.md",
                        "the cap", [question.RAISE], question.RAISE)
    with pytest.raises(ValueError, match="whole number"):
        question.from_form(q, {"option": question.RAISE, "text": "more"})
    assert question.from_form(q, {"option": question.RAISE,
                                  "text": "40"}) == (question.RAISE, "40")


@pytest.mark.parametrize("argv, wrong", [
    (["--answer", "blue", "--answer-file", "a.txt"],
     "--answer or --answer-file, not both"),
    (["--resume", "f-1", "--answer-file"], "--answer-file needs a file"),
    (["--answer"], "an empty answer rules nothing"),
    (["--answer", " \n\t"], "an empty answer rules nothing")])
def test_an_answer_given_wrong_is_no_answer_and_says_why(argv, wrong):
    assert ruling.answer_of(argv) == (None, wrong)


def test_an_answer_file_of_only_blank_lines_rules_nothing(tmp_path):
    f = tmp_path / "ruling.txt"
    f.write_text("\n  \n", encoding="utf-8")
    assert ruling.answer_of(["--answer-file", str(f)]) == (
        None, "an empty answer rules nothing")


def test_no_answer_flag_is_no_answer_and_nothing_wrong():
    assert ruling.answer_of(["--resume", "f-1"]) == (None, "")
