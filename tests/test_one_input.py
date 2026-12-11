"""a run's question is one input: a picker when the run gave options, beside
a text field that is always there; with no options, the text field alone.
typed words alone answer a question that takes words (the run's free-words
answer), with no option picked and no `override:` typed first; an option
needs words only where it asks for them. the same shape in the dialog, at
the command line and through `run_answer`."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.mcp import server
from agentweft.runner import question, ruling, stops

NL = chr(10)


def park(text, leads=True, cause=stops.PARKED, runner=None):
    stopped = {"step": "worker.md", "cause": cause, "why": "x"}
    if runner:
        stopped["runner"] = runner
    return question.of_stop(stopped, "r-1", role="worker", leads=leads,
                            question=text)


def red():
    return park(ruling.red_asks("worker.md", "calc.py:2 already sums",
                                ["calc.py:2"], {}))


def conflict():
    return park(ruling.question_of_conflict(["SPEC.md:4"],
                                            ["the button is blue"],
                                            "make it red"),
                cause=stops.CONFLICT)


def schema_of(q):
    return server.asking(q)["params"]["requestedSchema"]


def test_a_question_with_options_carries_a_picker_and_a_text_field():
    for q in (red(), conflict()):
        props = schema_of(q)["properties"]
        assert set(props) == {"option", "text"}
        assert props["text"]["type"] == "string"


def test_typed_words_alone_answer_a_question_that_takes_words():
    q = red()
    assert "option" not in schema_of(q).get("required", [])
    assert question.from_form(q, {"text": "sum the floats too"}) == (
        "answer", "sum the floats too")
    assert question.resume_args(q, None, "sum the floats too") == [
        "--answer", "sum the floats too"]


def test_typed_override_words_alone_are_the_override():
    q = red()
    assert question.from_form(q, {"text": "override: it must change"}) == (
        "override", "it must change")
    assert question.resume_args(q, None, "override: it must change") == [
        "--answer", "override: it must change"]


def test_a_picked_option_that_asks_no_words_needs_none():
    q = red()
    assert question.from_form(q, {"option": "close"}) == ("close", "")
    with pytest.raises(ValueError):
        question.from_form(q, {"option": "override"})


def test_a_picked_option_whose_words_repeat_its_opener_is_composed_once():
    q = red()
    assert question.resume_args(q, "override", "override: it must") == [
        "--answer", "override: it must"]


def test_a_question_with_no_words_answer_still_needs_a_pick():
    q = conflict()
    assert schema_of(q)["required"] == ["option"]
    with pytest.raises(ValueError):
        question.from_form(q, {"text": "make it red anyway"})
    assert question.from_form(q, {"text": "request: keep it blue"}) == (
        "request", "keep it blue")


def test_nothing_given_is_no_answer():
    with pytest.raises(ValueError):
        question.from_form(red(), {})
    with pytest.raises(ValueError):
        question.from_form(red(), {"text": "   "})


def test_a_question_with_no_options_asks_for_the_text_alone():
    q = park("NEEDS: which colour?", leads=False)
    schema = schema_of(q)
    assert schema["required"] == ["text"] and set(schema["properties"]) == {
        "text"}


def test_the_text_field_says_when_words_alone_answer():
    for q in (red(), conflict()):
        text = schema_of(q)["properties"]["text"]
        assert NL not in text.get("description", "")
    assert "alone" in schema_of(red())["properties"]["text"]["description"]


def test_the_cli_takes_words_alone(monkeypatch, capsys):
    from agentweft.runner import door, doorcli

    got = {}

    def answer(run, option, text="", question_id=None, by=None):
        got.update(option=option, text=text, by=by)
        return {"run": run, "leg": "r-2", "exit": 0}

    monkeypatch.setattr(door, "answer", answer)
    monkeypatch.setattr(sys, "argv", ["agentweft", "answer", "r-1", "--text",
                                      "sum the floats too"])
    assert doorcli.cmd_answer() == 0
    assert got == {"option": None, "text": "sum the floats too",
                   "by": "operator:cli"}
    monkeypatch.setattr(sys, "argv", ["agentweft", "answer", "r-1"])
    assert doorcli.cmd_answer() == 1


def test_run_answer_relays_words_alone():
    tool = [t for t in server.tools() if t["name"] == "run_answer"][0]
    assert tool["inputSchema"]["required"] == ["run", "question"]
