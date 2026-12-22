"""what the labelled-line reader makes of fences, wrapped keys, quotes, the
words that say none and the order of a question's lines, held exactly: each
case here kills a mutant the reader's own tests let through."""
import pytest

from agentweft.runner import verbs

NL = "\n"


def test_no_text_is_one_empty_line():
    assert verbs.visible(None) == [(0, "")]


def test_a_fence_closes_only_on_its_own_mark_and_reading_goes_on_after():
    text = NL.join(["a", "```", "~~~", "NEEDS: inside", "```", "> quoted",
                    "b", "~~~", "c", "~~~", "d"])
    assert verbs.visible(text) == [(0, "a"), (6, "b"), (10, "d")]


@pytest.mark.parametrize("line, name", [
    ("intent_scope: a", "INTENT SCOPE"),
    ("changed-under: a", "CHANGED UNDER")],
    ids=["underscores", "dashes"])
def test_a_key_reads_underscores_and_dashes_as_spaces(line, name):
    assert verbs.key_of(line)[0] == name


def test_a_bold_key_closed_before_its_colon_keeps_its_words_whole():
    assert verbs.key_of("**NEEDS**: which") == ("NEEDS", "which", False, True)


def test_a_key_given_only_marks_says_nothing():
    assert verbs.parse("NEEDS: **").needs == ""


@pytest.mark.parametrize("line, quote", [
    ("INTENT QUOTE: 'abc'", "abc"),
    ('INTENT QUOTE: "Xylophone X"', "Xylophone X"),
    ("INTENT QUOTE: 'Xenon X'", "Xenon X")],
    ids=["single quotes", "a double-quoted X at both ends",
         "a single-quoted X at both ends"])
def test_an_intent_quote_loses_its_quotes_and_nothing_else(line, quote):
    assert verbs.parse(line).intent_quote == quote


def test_only_an_intent_quote_is_unquoted():
    assert verbs.parse("NEEDS: 'x'").needs == "'x'"


def test_a_conflict_is_read():
    assert verbs.parse("CONFLICT: x").conflict == "x"


@pytest.mark.parametrize("item, none", [
    ("none.", True), ("n/a", True), ("N/A", True), ("NoneX", False)],
    ids=["a closing dot", "n/a", "N/A in capitals", "a word after none"])
def test_the_words_that_offer_none(item, none):
    assert verbs.said_none("options", item) is none


def test_options_that_say_none_on_their_key_line_keep_the_rest():
    assert verbs.parse("OPTIONS: none" + NL + "- a").options == ["a"]


def test_an_answer_before_any_question_is_not_read_and_the_rest_is():
    v = verbs.parse("RECOMMEND: x" + NL + "ASSUMED: y")
    assert v.recommend is None
    assert v.assumed == ["y"]


def test_options_before_any_handoff_question_are_read():
    assert verbs.parse("OPTIONS: a").options == ["a"]


def test_lines_after_a_handoff_question_s_options_are_read():
    v = verbs.parse(NL.join(["QUESTION: q", "OPTIONS: a", "ASSUMED: x"]))
    assert v.options == []
    assert v.assumed == ["x"]


def test_the_lines_before_the_first_question_go_with_it():
    first, second = verbs.every_needs(NL.join(
        ["ASSUMED: z", "NEEDS: q", "NEEDS: r"]))
    assert (first.needs, first.assumed) == ("q", ["z"])
    assert (second.needs, second.assumed) == ("r", [])
