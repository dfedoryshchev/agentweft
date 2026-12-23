"""answers named inside a question's own text count as answers to pick when
the run gave no OPTIONS block: a list after "options are" or "one of", an
"either X or Y", a list of quoted values or code spans. a prose sentence and
a single value never read as answers."""
import json

import pytest

from agentweft.clients.claude_code import ClaudeCode
from agentweft.runner import question, stops

# a patcher's question whose sentence lists its answers, as an operator reported
# it
TOTAL = ("What should total([]) return? Options are 0, None, or raising a"
         " different error such as ValueError")

# a list after a colon and a lettered one, as an operator reported them
TOTAL_COLON = ("What should total([]) return instead of raising: 0, None, or a"
           " specific exception such as ValueError?")
LETTERED = ("The options are: (a) plain a * b ...; (b) accept only int and"
              " float ...; (c) something else.")

SHAPES = [
    (TOTAL, ["0", "None", "raise ValueError"]),
    ("Which separator? The options are a comma, a tab or a semicolon.",
     ["a comma", "a tab", "a semicolon"]),
    ("Should it either return 0 or raise ValueError?",
     ["return 0", "raise ValueError"]),
    ("What should an empty list give: `0`, `None` or `[]`?",
     ["0", "None", "[]"]),
    ("Which name wins: \"first\" or \"last\"?", ["first", "last"]),
    ("Round to one of: floor, ceil, nearest.", ["floor", "ceil", "nearest"]),
    ("Options: 0.0 or 0?", ["0.0", "0"]),
    ("Should total(None) raise? Options are: yes, no.", ["yes", "no"]),
    ("Which order? The choices are: newest first, or oldest first",
     ["newest first", "oldest first"]),
    ("Is the default one of `utf-8`, `latin-1` or `ascii`?",
     ["utf-8", "latin-1", "ascii"]),
    ("What should an empty input do? Options are keep as is, or do nothing",
     ["keep as is", "do nothing"]),
    (TOTAL_COLON, ["0", "None", "raise ValueError"]),
    (LETTERED, ["(a) plain a * b", "(b) accept only int and float",
                  "(c) something else"]),
    ("Which mode: (a) strict, (b) lenient or (c) off?",
     ["(a) strict", "(b) lenient", "(c) off"]),
    ("How should it round, given the spec: half up or half even?",
     ["half up", "half even"]),
]

# the widest input it must never read as answers
NEVER = [
    "should total on non-empty lists of strings, lists or tuples behave the"
    " same?",
    "Should it return `0`?",
    "Options are open.",
    "should the parser, the printer or the docs change first, given that"
    " the spec says the printer owns the format and the docs follow it?",
    "What should happen when the separator is longer than one character, or"
    " when it is empty and the input has quotes in it?",
    "either way the test fails.",
    "calc.py:2 subtracts, or adds; should add reject a string?",
    "Note: the parser, the printer and the docs all read it; which first?",
    "The spec line reads: the printer owns the format, which the docs follow;"
    " should the parser change?",
    "see (a) above and (b) below for why it fails",
    "Does this change one of the public names, which the spec forbids, or"
    " only internals?",
    "Should parse reject input that is one of the reserved words, or accept"
    " it with a warning?",
    "The options are limited here, but which file should change, the parser"
    " or the docs?",
    "Either the parser or the printer must change; which one?",
    "Is this one of the known flakes, or a real failure?",
    "What should total([]) return?",
    "",
]


@pytest.mark.parametrize("text, want", SHAPES)
def test_answers_named_in_the_question_text_are_read(text, want):
    assert question.offered(text) == want


@pytest.mark.parametrize("text", NEVER)
def test_prose_and_a_single_value_are_never_answers(text):
    assert question.offered(text) == []


def asked(text, leads=False):
    q = question.of_stop({"cause": stops.PARKED, "step": "patcher.md"}, "p-2",
                         role="patcher", leads=leads, question=text)
    return q, question.asking(q, "p-1")


def test_a_question_that_lists_its_answers_is_a_picker_recommended_first_and_marked():
    q, asking = asked("NEEDS: " + TOTAL + "\nRECOMMEND: 0, since an empty sum"
                      " is zero")
    ask = ClaudeCode().ask(asking, False)
    assert [o["label"] for o in ask["picker"]["options"]] == [
        "0 (recommended)", "None", "raise ValueError"]
    assert ask["picker"]["other"] is True
    mine = ClaudeCode()
    assert mine.answer_of(asking, {"picked": "raise ValueError"}) == (
        question.ANSWER, "raise ValueError")
    assert mine.answer_of(asking, {"picked": "0 (recommended)"}) == (
        question.ANSWER, "0")
    assert mine.answer_of(asking, {"picked": "an empty list is an error"}) \
        == (question.ANSWER, "an empty list is an error")
    assert question.resume_args(q, question.ANSWER, "0") == ["--answer", "0"]


@pytest.mark.parametrize("text, rec, want", [
    (TOTAL_COLON, "0", ["0 (recommended)", "None", "raise ValueError"]),
    (LETTERED, "(b), the spec asks for numbers",
     ["(b) accept only int and float (recommended)", "(a) plain a * b",
      "(c) something else"]),
])
def test_a_list_after_a_colon_and_a_lettered_one_open_the_picker(text, rec, want):
    _, asking = asked("NEEDS: " + text + "\nRECOMMEND: " + rec)
    ask = ClaudeCode().ask(asking, False)
    assert [o["label"] for o in ask["picker"]["options"]] == want, ask
    assert ask["picker"]["other"] is True


@pytest.mark.parametrize("rec, first", [
    ("Raise ValueError, as sum() would", "raise ValueError"),
    ("`0`, as sum() returns", "0"),
    ("\"None\" is what the docs say", "None"),
    ("raising a different error such as ValueError", "raise ValueError"),
])
def test_the_recommend_marks_its_answer_past_a_capital_or_a_quote(rec, first):
    _, asking = asked("NEEDS: " + TOTAL + "\nRECOMMEND: " + rec)
    ask = ClaudeCode().ask(asking, False)
    assert ask["picker"]["options"][0]["label"] == first + " (recommended)"
    assert ask["picker"]["question"] == TOTAL


@pytest.mark.parametrize("rec, first", [
    ("None, ask the operator", None),
    ("None. Ask the operator.", None),
    ("None - the operator decides", None),
    ("None, it is the operator's call", None),
    ("None. The request says only the operator can answer this", None),
    ("`None`, ask the operator", None),
    ("none, ask the operator", None),
    ("None, as the docs say", "None"),
    ("None", "None"),
    ("0, but ask the operator", "0"),
])
def test_none_that_hands_the_question_on_marks_no_answer(rec, first):
    got = question.named_of(["None", "0"], "", rec)
    assert [n["text"] for n in got if n["recommended"]] == (
        [first] if first else [])


@pytest.mark.parametrize("text, rec", [
    ("NEEDS: which colour?\nOPTIONS:\n- blue\n- red", "I would go with red"),
])
def test_a_recommend_that_marks_no_answer_is_said_as_the_run_s(text, rec):
    for leads in (True, False):
        _, asking = asked(text + "\nRECOMMEND: " + rec, leads)
        ask = ClaudeCode().ask(asking, False)
        assert "(recommended)" not in json.dumps(ask)
        assert ask["picker"]["question"].endswith(
            " (the run recommends: " + rec + ")")
        assert not ask["picker"]["question"].lower().startswith(
            ("i recommend", "recommended"))


# a RECOMMEND that names no answer, as an operator reported it
NO_ANSWER = "none. The request says only the operator can answer this ..."


@pytest.mark.parametrize("text, rec", [
    ("NEEDS: what should total([]) return (or raise) instead of"
     " IndexError?", NO_ANSWER),
    ("NEEDS: what should total([]) return?", "tbd"),
    ("NEEDS: what should total([]) return?", "ask the operator"),
    ("NEEDS: what should total([]) return?", "`none`, the spec is silent"),
])
def test_a_words_question_says_no_recommend_that_names_no_answer(text, rec):
    for leads in (True, False):
        _, asking = asked(text + "\nRECOMMEND: " + rec, leads)
        ask = ClaudeCode().ask(asking, False)
        say = ask["words"]["say"]
        assert "the run recommends" not in say, say
        assert say.split("\n")[-1] == "the next message is the answer"


@pytest.mark.parametrize("text, rec", [
    ("NEEDS: " + TOTAL, "none. ask the operator"),
    ("NEEDS: which colour?\nOPTIONS:\n- None\n- red", "none of them"),
    ("NEEDS: " + TOTAL, NO_ANSWER),
])
def test_a_picker_says_no_recommend_that_names_no_answer(text, rec):
    for leads in (True, False):
        _, asking = asked(text + "\nRECOMMEND: " + rec, leads)
        ask = ClaudeCode().ask(asking, False)
        assert "the run recommends" not in json.dumps(ask), ask
        assert "(recommended)" not in json.dumps(ask), ask


def test_a_part_s_recommend_that_names_no_answer_is_never_said():
    text = ("NEEDS: 1. which colour?\nRECOMMEND: " + NO_ANSWER + "\nNEEDS: 2."
            " which size?\nRECOMMEND: small, it fits")
    _, asking = asked(text)
    say = ClaudeCode().ask(asking, False)["words"]["say"].split("\n")
    assert say[1] == "1. which colour?", say
    assert say[2] == "2. which size?; the run recommends: small, it fits"


def test_each_part_s_recommend_that_marks_no_answer_is_said_on_its_picker():
    text = ("NEEDS: 1. which colour? Options are blue, red\nRECOMMEND: I would"
            " go with red\nNEEDS: 2. which size? Options are big, small\n"
            "RECOMMEND: Small")
    _, asking = asked(text)
    pickers = ClaudeCode().ask(asking, False)["pickers"]
    assert pickers[0]["question"] == ("1. which colour? Options are blue, red"
                                      " (the run recommends: I would go with"
                                      " red)")
    assert pickers[1]["question"] == "2. which size? Options are big, small"
    assert pickers[1]["options"][0]["label"] == "small (recommended)"


def test_the_run_s_own_words_for_a_shortened_answer_are_its_description():
    _, asking = asked("NEEDS: " + TOTAL)
    ask = ClaudeCode().ask(asking, False)
    said = dict((o["label"], o["description"])
                for o in ask["picker"]["options"])
    assert "raising a different error such as ValueError" in said[
        "raise ValueError"]
    assert "(recommended)" not in json.dumps(ask)


def test_an_options_block_wins_over_answers_in_the_text():
    _, asking = asked("NEEDS: " + TOTAL + "\nOPTIONS:\n- 0\n- raise TypeError"
                      "\nRECOMMEND: raise TypeError")
    assert [n["text"] for n in asking["named"]] == ["raise TypeError", "0"]


def test_a_question_whose_only_answer_is_words_is_asked_in_words():
    _, asking = asked("NEEDS: what should total(None) do?\nRECOMMEND: raise"
                      " TypeError, as sum does")
    ask = ClaudeCode().ask(asking, False)
    assert "picker" not in ask
    words = ask["words"]
    said = words["say"].split("\n")
    assert said[0] == "what should total(None) do?"
    assert "the run recommends: raise TypeError, as sum does" in said
    assert said[-1] == "the next message is the answer"
    for line in said:
        assert not line.lower().startswith(("i recommend", "i would",
                                            "recommended:"))
    for meta in ("enter words", "reply in words"):
        assert meta not in json.dumps(ask)


def test_a_words_question_in_a_flow_with_a_lead_prints_no_option_label():
    lead = question.LABELS[question.YOU_DECIDE][0]
    _, asking = asked("NEEDS: what should total(None) do?\nRECOMMEND: raise"
                      " TypeError, as sum does", leads=True)
    ask = ClaudeCode().ask(asking, False)
    said = ask["words"]["say"].split("\n")
    assert said == ["what should total(None) do?",
                    "the run recommends: raise TypeError, as sum does",
                    "the next message is the answer"], said
    assert ClaudeCode().answer_of(asking, {"picked": lead}) == (
        question.YOU_DECIDE, "")


def test_a_policed_words_question_says_it_is_data_with_no_tag(monkeypatch,
                                                              tmp_path):
    from agentweft.guardrails import police
    from agentweft.mcp import server

    monkeypatch.setattr(server, "operator_mcp", lambda: {})
    monkeypatch.setattr("agentweft.runner.state.RUNS", tmp_path / "runs")
    monkeypatch.setattr(server, "policed", lambda found: True)
    q, _ = asked("NEEDS: a.md -> b.md, or not?\nRECOMMEND: not")
    found = {"run": "p-1", "leg": "p-2", "status": "input_required",
             "questions": [q], "flow": "f"}
    got = server.unfolded(server.called(found, client=ClaudeCode()))
    say = got["ask"]["words"]["say"]
    assert say.startswith(police.UNTRUSTED)
    assert "<untrusted-data-" not in say and "a.md -> b.md, or not?" in say
    assert say.endswith("\nthe next message is the answer")


def test_reply_in_words_and_enter_words_are_never_a_picker_option():
    for text in ("NEEDS: " + TOTAL, "NEEDS: which colour?",
                 "NEEDS: which?\nOPTIONS:\n- a\n- b"):
        for leads in (True, False):
            _, asking = asked(text, leads)
            ask = ClaudeCode().ask(asking, False)
            for o in (ask.get("picker") or {}).get("options") or []:
                assert o["label"] not in ("reply in words", "enter words"), o
