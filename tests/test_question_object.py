"""every park is one question object, and an answer given as an option and a
text is composed into the very string `--answer` takes, read by the one
parser."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import engine, manifest, question, ruling, stops
from test_budget_pause import THREE, a_flow, folders, run

NL = chr(10)


def parked_on(tmp_path, monkeypatch, said, tail=""):
    a_flow(tmp_path, monkeypatch, "asks", THREE, tail=tail)

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        return (said if step == "b.md" else "done by " + step + NL), False

    monkeypatch.setattr(engine, "call", fake_call)
    code = run(monkeypatch, "asks", "--force")
    record = manifest.load(folders(tmp_path)[-1])
    return code, record


def of(record, leads=False):
    return question.of_stop(record.data.get("stopped"), record.run,
                            role="b", leads=leads, question=record.question)


def test_a_step_that_asks_parks_on_one_question_object(tmp_path, monkeypatch):
    code, record = parked_on(
        tmp_path, monkeypatch,
        "NEEDS: which colour does the button take?" + NL
        + "CITES:" + NL + '- SPEC.md:4 "the button is blue"' + NL
        + "RECOMMEND: blue" + NL)
    assert code == stops.EXIT_STOP
    q = of(record)
    assert q["id"] == record.run
    assert (q["kind"], q["from"], q["step"]) == ("needs", "b", "b.md")
    assert "which colour does the button take?" in q["text"]
    assert q["cites"] == [{"file": "SPEC.md", "line": 4,
                           "quote": "the button is blue"}]
    assert question.ids_of(q) == ["answer"]
    assert q["may_answer"] == ["operator"]
    assert q["answer"]["text"] == {"type": "string"}


def test_a_flow_with_a_lead_offers_you_decide(tmp_path, monkeypatch):
    _, record = parked_on(tmp_path, monkeypatch,
                          "NEEDS: which colour?" + NL)
    assert question.ids_of(of(record, leads=True)) == ["answer", "you-decide"]


def test_a_run_at_its_cap_waits_on_a_budget_question(tmp_path, monkeypatch):
    code, record = parked_on(tmp_path, monkeypatch, "done" + NL,
                             tail="max_calls: 2" + NL)
    assert code == stops.EXIT_STOP
    q = of(record)
    assert q["kind"] == "budget"
    assert question.ids_of(q) == ["raise"]
    assert question.resume_args(q, "raise", "5", cap="max_calls") == \
        ["--max-calls", "5"]
    with pytest.raises(ValueError):
        question.resume_args(q, "raise", "five")


def test_a_stop_that_waits_on_no_one_has_no_question():
    for cause in (stops.GATE, stops.EXCEPTION, stops.OUTAGE, stops.DECLINED,
                  stops.NO_CHANGE, stops.INTERRUPT):
        assert question.of_stop({"step": "a.md", "cause": cause,
                                 "why": "x"}, "r") is None, cause
    assert question.of_stop(None, "r") is None


CONFLICT = {"step": "b.md", "cause": stops.CONFLICT,
            "why": "the request contradicts SPEC.md:4",
            "question": "NEEDS: the request contradicts SPEC.md:4. which one"
            " holds?" + NL
            + "CITES:" + NL + '- SPEC.md:4 "the button is blue"' + NL
            + "RECOMMEND: request: keep it blue"}
EDITS = {"step": "b.md", "cause": stops.PARKED, "why": "tests changed",
         "question": "b.md changed tests the run started with",
         "runner": {"id": ruling.TEST_EDITS, "tests": ["tests/test_a.py"],
                    "held": True}}


def kinds():
    conflict = question.of_stop(CONFLICT, "r", leads=True,
                                question=CONFLICT["question"])
    edits = question.of_stop(EDITS, "r", leads=True,
                             question=EDITS["question"])
    needs = question.of_stop({"step": "b.md", "cause": stops.PARKED,
                              "why": "x"}, "r", leads=True,
                             question="which colour?")
    return conflict, edits, needs


def test_the_options_of_a_conflict_and_of_a_test_park():
    conflict, edits, _ = kinds()
    assert conflict["kind"] == "conflict"
    assert question.ids_of(conflict) == ["override", "request", "you-decide"]
    assert conflict["recommended"] == "request"
    assert edits["kind"] == "needs"
    assert question.ids_of(edits) == ["override", "put-back", "you-decide"]
    assert edits["options"][0]["label"] == "let the change stand"


# the one-grammar rule: what a face composes is what a person types


@pytest.mark.parametrize("which, option, text, typed", [
    (0, "override", "the button may be red", "override: the button may be red"),
    (0, "request", "keep it blue", "request: keep it blue"),
    (0, "you-decide", "", "you decide"),
    (0, "you-decide", "pick the cheaper", "you decide: pick the cheaper"),
    (1, "override", "the change holds", "override: the change holds"),
    (1, "put-back", "", "put them back"),
    (1, "you-decide", "", "you decide"),
    (2, "answer", "blue, as SPEC.md:4 says", "blue, as SPEC.md:4 says"),
    (2, "you-decide", "", "you decide"),
])
def test_the_composed_answer_is_the_string_answer_takes(which, option, text,
                                                        typed):
    q = kinds()[which]
    composed = question.compose(q, option, text)
    assert composed.encode("utf-8") == typed.encode("utf-8")
    given, wrong = ruling.answer_of(["run.py", "--answer", typed])
    assert (given, wrong) == (composed, "")
    assert question.resume_args(q, option, text) == ["--answer", typed]
    assert ruling.kind_of(composed) == (option if option in (
        "override", "request") else None)
    assert ruling.handed_back(composed) == (option == "you-decide")
    if which == 1:
        assert ruling.decides_edits(composed) == (option != "you-decide")


def test_after_none_again_the_question_offers_only_the_close_and_an_override():
    asked = "NEEDS: b.md" + ruling.NO_RED + " calc.py:2 already adds"
    q = question.of_stop({"step": "b.md", "cause": stops.NONE_AGAIN,
                          "why": "b.md said none again"}, "r", leads=True,
                         question=asked)
    assert q["kind"] == "needs"
    assert question.ids_of(q) == ["close", "override"]
    # a plain answer the step makes its call on stops on none again again
    with pytest.raises(ValueError):
        question.compose(q, "answer", "x")
    with pytest.raises(ValueError):
        question.from_form(q, {"option": "answer", "text": "x"})
    assert question.compose(q, "close") == ruling.CLOSE
    assert question.resume_args(q, "close", "as SPEC.md:4 says") == [
        "--answer", ruling.CLOSE + "; as SPEC.md:4 says"]
    for text in ("", "as SPEC.md:4 says"):
        assert ruling.close_pick("b.md", "NEEDS: b.md" + ruling.NO_RED)(
            question.compose(q, "close", text))[0] == ruling.CLOSE
    assert question.compose(q, "override", "add may subtract") == \
        "override: add may subtract"
    with pytest.raises(ValueError):
        question.compose(q, "you-decide")


def test_an_option_the_question_does_not_offer_is_refused():
    conflict, _, needs = kinds()
    with pytest.raises(ValueError):
        question.compose(conflict, "answer", "blue")
    with pytest.raises(ValueError):
        question.compose(needs, "override", "x")
    with pytest.raises(ValueError):
        question.compose(conflict, "override", "  ")


def test_the_elicitation_form_is_flat_and_read_back_checked():
    conflict, _, _ = kinds()
    f = question.form(conflict)
    assert f["properties"]["option"]["enum"][0] == "request"
    assert set(f["properties"]) == {"option", "text"}
    assert all(p["type"] == "string" for p in f["properties"].values())
    assert question.from_form(conflict, {"option": "override",
                                         "text": "red"}) == ("override", "red")
    for bad in (None, {}, {"option": "answer"}, {"option": "override"},
                {"option": 3}, {"option": "request", "text": 5}):
        with pytest.raises(ValueError):
            question.from_form(conflict, bad)
