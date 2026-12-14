"""a question with several parts shows every part: several NEEDS lines (the
run numbers them `NEEDS: 1. `, `NEEDS: 2. `) or one NEEDS that numbers its
own parts (1) to (n). each part with answers to pick is one picker, all of
them in one AskUserQuestion call (it takes 1 to 4 questions, 2 to 4 options
each); a part that is free words, or more parts than one call holds, makes
the whole question a numbered list asked in words. the answers of every
part go back in one run_answer as one answer, numbered as the question
was, which is what the step that runs again reads."""
import json

import pytest

from agentweft.clients import schema
from agentweft.clients.claude_code import ClaudeCode
from agentweft.mcp import server
from agentweft.runner import question, ruling, stops

# his aw-try7 patcher question had two NEEDS lines (strings and lists
# promised? total(None) / generators?); his report gives their gist, so the
# words here are written to it, each with the run's own RECOMMEND
FIRST = ("should total on non-empty lists of strings or of lists behave as"
         " sum does? Options are concatenate, raise TypeError")
SECOND = ("what should total(None) and a generator do? Options are raise"
          " TypeError, return 0")
TWO_NEEDS = ("NEEDS: " + FIRST + "\nRECOMMEND: raise TypeError, nothing"
             " promises strings\n\nNEEDS: " + SECOND + "\nRECOMMEND: raise"
             " TypeError\n")
# his build-feature planner question packed four parts into one line
FOUR = ("NEEDS: four points the request leaves open: (1) should the cache"
        " expire? (2) where does it live: memory or disk? (3) is a miss"
        " logged? (4) who clears it?\nRECOMMEND: none. The request says the"
        " behaviour \"is not yet decided - ask the operator\", so only the"
        " operator holds the answer")


def asked(text, leads=False):
    numbered = ruling.asked_of(text, ".")[1] if text.count("NEEDS:") > 1 \
        else text
    q = question.of_stop({"cause": stops.PARKED, "step": "patcher.md"}, "p-2",
                         role="patcher", leads=leads, question=numbered)
    return q, question.asking(q, "p-1")


def test_two_needs_lines_are_two_parts_none_dropped():
    q, asking = asked(TWO_NEEDS)
    assert schema.check("asking", asking) == []
    assert [p["title"] for p in asking["parts"]] == [FIRST, SECOND]
    ask = ClaudeCode().ask(asking, False)
    assert schema.check("ask", ask) == []
    pickers = ask["pickers"]
    assert [p["question"] for p in pickers] == ["1. " + FIRST,
                                                "2. " + SECOND]
    assert [o["label"] for o in pickers[0]["options"]] == [
        "concatenate", "raise TypeError"]
    assert [o["label"] for o in pickers[1]["options"]] == [
        "raise TypeError", "return 0"]
    for p in pickers:
        assert p["other"] is True and len(p["header"]) <= 12
        assert "(recommended)" not in json.dumps(p)


def test_each_part_s_own_recommend_marks_its_answer():
    text = "\n".join(["NEEDS: 1. " + FIRST, "RECOMMEND: raise TypeError,"
                      " nothing promises strings", "NEEDS: 2. " + SECOND,
                      "RECOMMEND: return 0"])
    q = question.of_stop({"cause": stops.PARKED, "step": "patcher.md"}, "p-2",
                         role="patcher", leads=False, question=text)
    pickers = ClaudeCode().ask(question.asking(q, "p-1"), False)["pickers"]
    assert [[o["label"] for o in p["options"]] for p in pickers] == [
        ["raise TypeError (recommended)", "concatenate"],
        ["return 0 (recommended)", "raise TypeError"]]


def test_the_answers_of_every_part_go_back_as_one_numbered_answer():
    q, asking = asked(TWO_NEEDS)
    got = ClaudeCode().answer_of(asking, {"parts": [
        {"picked": "concatenate"}, {"picked": "raise TypeError"}]})
    assert got == (question.ANSWER, "1. concatenate\n2. raise TypeError")
    argv = question.resume_args(q, *got)
    assert argv[0] == "--answer"
    answer, wrong = ruling.answer_of(argv)
    assert wrong == "" and answer == "1. concatenate\n2. raise TypeError"
    told = ruling.told(q["text"], answer)
    assert "NEEDS: 1. " + FIRST in told and "NEEDS: 2. " + SECOND in told
    assert told.rstrip().endswith("1. concatenate\n2. raise TypeError")
    typed = ClaudeCode().answer_of(asking, {"parts": [
        {"picked": "only for lists of numbers"}, {"picked": "return 0"}]})
    assert typed == (question.ANSWER,
                     "1. only for lists of numbers\n2. return 0")


def test_a_part_left_unanswered_is_refused_and_none_answered_keeps_waiting():
    _, asking = asked(TWO_NEEDS)
    with pytest.raises(ValueError) as e:
        ClaudeCode().answer_of(asking, {"parts": [{"picked": "concatenate"},
                                                  {"picked": ""}]})
    assert "2" in str(e.value)
    with pytest.raises(ValueError):
        ClaudeCode().answer_of(asking, {"parts": [{"picked": "concatenate"}]})
    assert ClaudeCode().answer_of(asking, {"parts": [
        {"picked": ""}, {"picked": "[No preference]"}]}) is None


def test_a_words_answer_that_skips_a_part_is_refused_like_the_pickers():
    _, asking = asked(FOUR)
    c = ClaudeCode()
    assert c.ask(asking, False)["words"]
    for said in ("1. yes\n2. memory\n3. no", "yes, memory, no, the caller",
                 "1. yes 2. memory 3. no 4. the caller"):
        with pytest.raises(ValueError) as e:
            c.answer_of(asking, {"picked": said})
        assert "has no answer" in str(e.value), said
    whole = "1. yes\n2. memory\n3. no\n4. the caller"
    assert c.answer_of(asking, {"picked": whole}) == (question.ANSWER, whole)
    assert c.answer_of(asking, {"picked": ""}) is None
    _, two = asked(TWO_NEEDS)
    with pytest.raises(ValueError):
        c.answer_of(two, {"picked": "concatenate"})


def test_the_lead_decides_is_a_whole_question_answer():
    q, asking = asked(TWO_NEEDS, leads=True)
    ask = ClaudeCode().ask(asking, False)
    lead = question.LABELS[question.YOU_DECIDE][0]
    for p in ask["pickers"]:
        assert lead in [o["label"] for o in p["options"]]
    assert ClaudeCode().answer_of(asking, {"parts": [
        {"picked": lead}, {"picked": lead}]}) == (question.YOU_DECIDE, "")
    with pytest.raises(ValueError):
        ClaudeCode().answer_of(asking, {"parts": [
            {"picked": lead}, {"picked": "return 0"}]})


def test_one_needs_with_parts_1_to_4_shows_every_part_in_words():
    _, asking = asked(FOUR)
    assert len(asking["parts"]) == 4
    ask = ClaudeCode().ask(asking, False)
    assert "picker" not in ask and "pickers" not in ask
    said = ask["words"]["say"].split("\n")
    for n, words in enumerate(("should the cache expire?",
                               "where does it live: memory or disk?",
                               "is a miss logged?", "who clears it?"), 1):
        assert any(line.startswith(str(n) + ". " + words) for line in said), \
            said
    assert said[-1] == "your next message is the answer"
    assert "(recommended)" not in json.dumps(ask)
    assert not any(line.startswith("the run recommends: none") for line in
                   said if line[:1].isdigit())


@pytest.mark.parametrize("answer, heading", [
    ("1. yes\n2. no", "1. yes; 2. no"),
    ("1. yes\n  more on one\n2. no", "1. yes more on one; 2. no"),
    ("blue", "blue"),
    ("blue\nbecause it matches", "blue"),
    ("1) a\n2) b\n3) c", "1) a; 2) b; 3) c"),
])
def test_the_decisions_heading_names_every_part_of_an_answer(answer,
                                                             heading):
    assert ruling.decided("b.md", answer) == "ruling for b.md: " + heading


def test_a_long_answer_s_heading_is_cut_and_says_so():
    answer = "\n".join("%d. %s" % (n, "word " * 30) for n in range(1, 5))
    got = ruling.decided("b.md", answer)
    assert len(got) <= ruling.HEADING_MOST
    assert got.endswith(ruling.CUT_SAID)
    assert got.startswith("ruling for b.md: 1. word")


def test_a_numbered_list_in_a_flow_with_a_lead_offers_the_lead_decides():
    lead = question.LABELS[question.YOU_DECIDE][0]
    _, asking = asked(FOUR, leads=True)
    said = ClaudeCode().ask(asking, False)["words"]["say"].split("\n")
    assert "or answer `" + lead + "` to hand the whole question to the lead" \
        in said, said
    assert said[-1] == "your next message is the answer"
    assert ClaudeCode().answer_of(asking, {"picked": lead}) == (
        question.YOU_DECIDE, "")
    _, alone = asked(FOUR)
    assert lead not in ClaudeCode().ask(alone, False)["words"]["say"]


def test_more_parts_than_one_call_holds_are_asked_in_words():
    text = "\n\n".join("NEEDS: point %d? Options are yes, no" % n
                       for n in range(1, 6))
    _, asking = asked(text)
    assert len(asking["parts"]) == 5
    ask = ClaudeCode().ask(asking, False)
    assert "pickers" not in ask and "words" in ask
    assert sum(line[:1].isdigit() for line in
               ask["words"]["say"].split("\n")) == 5


def test_a_single_question_has_no_parts():
    _, asking = asked("NEEDS: which colour? Options are blue, red")
    assert not asking.get("parts")
    assert "picker" in ClaudeCode().ask(asking, False)


def test_run_answer_takes_the_parts_and_records_one_answer(monkeypatch,
                                                           tmp_path):
    q, _ = asked(TWO_NEEDS)
    calls = []
    found = {"run": "p-1", "leg": "p-2", "status": "input_required",
             "questions": [q], "flow": "f"}
    monkeypatch.setattr(server, "operator_mcp", lambda: {})
    monkeypatch.setattr("agentweft.runner.state.RUNS", tmp_path / "runs")
    monkeypatch.setattr(server.door, "status", lambda run: found)
    monkeypatch.setattr(server, "held_here", lambda f: "")
    monkeypatch.setattr(server.door, "answer", lambda *a, **k: calls.append(
        (a, k)) or {"run": "p-1", "leg": "p-3"})
    monkeypatch.setattr(server, "landed", lambda leg: True)
    p = {"_meta": {server.META_CLIENT: {"name": "claude-code", "version": "1"},
                   server.META_CAPS: {}}}
    got = server.run_answer({"run": "p-1", "question": "p-2", "parts": [
        {"picked": "concatenate"}, {"picked": "return 0"}]}, p, False)
    assert not got["isError"], got
    [(args, kw)] = calls
    assert args[1:3] == (question.ANSWER, "1. concatenate\n2. return 0")
    assert kw["by"] == "relayed:claude-code"
    [tool] = [t for t in server.tools() if t["name"] == "run_answer"]
    assert "parts" in tool["inputSchema"]["properties"]
