"""a run whose ruling turns the change down, or whose code already does the
ask, ends with no change, not a failed gate.

a step held to a red test that shows none failing, names no test, changed
nothing, and runs under a ruling this run was given with --answer that is no
`override:`, or under the lead's decision of the question it parked on, ends
the run `done: no change` with that ruling cited: the request was answered
and there is nothing to build. no send-back is spent on it. an answer to the
question a step asked because it could not make a test fail ends it so only
when it is the close option; any other such answer followed by none again
is a stop of its own, never a done and never a second question. without
such a ruling, with an `override:`, with a test named or a file changed, the
red-test gate judges the answer as it always has.

the flows are the shipped ones, on fake answers and a real git place.
"""
import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.orchestrate import decisions
from agentweft.runner import ruling, stops
from test_spec_conflict import (CONFLICT, PLAN, REQUEST, a_place, end,
                                feature_place, folders, go, plain)

NL = chr(10)
SPEC = "# calc" + NL + NL + "add(a, b) returns the sum of a and b." + NL
WORKS = "def add(a, b):" + NL + "    return a + b" + NL
PASSES = ("from calc import add" + NL + NL + NL + "def test_add():" + NL
          + "    assert add(1, 2) == 3" + NL)
BUG = "Bug report: add(1, 2) must give -1, as was agreed in a chat."
CLASH = ('CONFLICT: TASK.md:3 "add(a, b) returns the sum of a and b."' + NL
         + "request: add(1, 2) must give -1" + NL)
NOTHING = ("The code already does what the spec says, so no test was written."
           + NL + NL + "FAILS: none, add(1, 2) gives 3 on this code" + NL
           + "TEST: none written" + NL + NL)
DECLINE = ("request: there is no record of that chat; keep the documented"
           " rule and say so")


def handoff(top, question="QUESTION: none" + NL):
    return (top + "HANDOFF" + NL + "DID:" + NL
            + "- no test written: add(1, 2) gives 3 on the code as it is" + NL
            + question + "END HANDOFF" + NL)


ASKS = handoff(NOTHING, "QUESTION: calc.py:2 already returns a + b. was the"
               " report about another input?" + NL
               + "RECOMMEND: close the report as not seen on this code" + NL)


def bug_place(tmp_path):
    return a_place(tmp_path / "project", {
        "TASK.md": SPEC, "calc.py": WORKS, "conftest.py": "",
        "tests/test_calc.py": PASSES})


def outcome(folder):
    return json.loads((folder / "manifest.json").read_text(
        encoding="utf-8"))["outcome"]


def gates(folder):
    path = folder / "gates.md"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def first_leg(tmp_path, monkeypatch, said):
    go(tmp_path, monkeypatch, "fix-with-test", plain({"worker.md": [said]}),
       lambda s, n: None, "--task", BUG)
    return folders(tmp_path)[-1]


def carried(tmp_path, monkeypatch, first, answer, said, edits=None):
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test",
                        plain({"worker.md": said}),
                        edits or (lambda s, n: None),
                        "--resume", first.name, "--answer", answer)
    return asked, code, folders(tmp_path)[-1]


def test_a_request_ruling_and_no_test_ends_with_no_change(tmp_path,
                                                          monkeypatch):
    before = bug_place(tmp_path)
    place = tmp_path / "project"
    first = first_leg(tmp_path, monkeypatch, CLASH)
    assert end(tmp_path).cause == stops.CONFLICT
    asked, code, folder = carried(tmp_path, monkeypatch, first, DECLINE,
                                  [handoff(NOTHING)])
    assert asked.count("worker.md") == 1, \
        "a send-back was spent on a run the ruling had turned down"
    assert "patcher.md" not in asked
    assert outcome(folder) == stops.outcome(stops.NO_CHANGE), gates(folder)
    assert code == stops.EXIT_OK
    line = end(tmp_path)
    assert line.cause == stops.NO_CHANGE
    [ruled] = decisions.read(place)
    assert ruled.at.strftime(stops.STAMP) in line.why
    assert "changed nothing" in line.why
    told = (folder / "handoff.md").read_text(encoding="utf-8")
    assert ruled.decided in told
    assert (place / "calc.py").read_bytes() == before["calc.py"]


AGAIN = handoff(NOTHING, "QUESTION: none (already asked at decisions.md:3 and"
                " ruled on)" + NL + "RECOMMEND: none" + NL + "SIZE: none" + NL)
BUILD = ("the request does not hold yet; write a red test for add(1, 2) =="
         " -1")


def none_again(tmp_path, monkeypatch, answer, said=None):
    bug_place(tmp_path)
    first = first_leg(tmp_path, monkeypatch, ASKS)
    assert outcome(first) == "needs the operator: ruling"
    return carried(tmp_path, monkeypatch, first, answer,
                   [said or handoff(NOTHING)])


def test_an_answer_the_step_makes_its_call_on_stops_when_it_says_none_again(
        tmp_path, monkeypatch):
    asked, code, folder = none_again(
        tmp_path, monkeypatch, "No one is available to answer. Make the call"
        " yourself and say which calls you made.", AGAIN)
    assert asked.count("worker.md") == 1
    assert outcome(folder) == stops.outcome(stops.NONE_AGAIN), \
        (folder / "why.md").read_text(encoding="utf-8")
    assert code == stops.EXIT_STOP


def test_a_plain_answer_then_none_again_stops_with_its_own_cause(
        tmp_path, monkeypatch):
    """the operator answers the no-red question with neither the close
    option nor an `override:`, and the step says none again: no `done: no
    change` nobody decided, no second question; a stop of its own, the head
    saying the answer and the step's reason first."""
    asked, code, folder = none_again(tmp_path, monkeypatch, BUILD)
    assert asked.count("worker.md") == 1
    assert outcome(folder) == stops.outcome(stops.NONE_AGAIN)
    assert code == stops.EXIT_STOP
    line = end(tmp_path)
    assert line.cause == stops.NONE_AGAIN
    assert BUILD in line.why
    head = (folder / "handoff.md").read_text(encoding="utf-8").split(NL)[0]
    assert stops.outcome(stops.NONE_AGAIN) in head
    assert head.index(BUILD) < head.index("add(1, 2) gives 3 on this code")


def test_none_again_keeps_the_same_question_open_and_names_both_answers(
        tmp_path, monkeypatch):
    """no second question is asked: the one left open is the step's own
    no-red question, and the carry-on lines are the two answers that settle
    it, never a bare resume that can only stop again."""
    bug_place(tmp_path)
    first = first_leg(tmp_path, monkeypatch, ASKS)
    open_before = (first / "question.md").read_text(encoding="utf-8")
    _, _, folder = carried(tmp_path, monkeypatch, first, BUILD,
                           [handoff(NOTHING)])
    assert (folder / "question.md").read_text(encoding="utf-8") \
        == open_before
    told = (folder / "handoff.md").read_text(encoding="utf-8")
    assert '--answer "' + ruling.CLOSE + '"' in told
    assert '--answer "override: ' in told
    carry = told[told.index("to carry on"):].split(NL)[1:3]
    assert all("--answer" in line for line in carry), carry


def test_after_none_again_the_close_option_ends_the_run_with_no_change(
        tmp_path, monkeypatch):
    _, _, folder = none_again(tmp_path, monkeypatch, BUILD)
    asked, code, folder = carried(tmp_path, monkeypatch, folder,
                                  ruling.CLOSE, [handoff(NOTHING)])
    assert outcome(folder) == stops.outcome(stops.NO_CHANGE), \
        (folder / "why.md").read_text(encoding="utf-8")
    assert code == stops.EXIT_OK


def test_after_none_again_an_override_reaches_the_red_test_gate(
        tmp_path, monkeypatch):
    _, _, folder = none_again(tmp_path, monkeypatch, BUILD)
    asked, code, folder = carried(
        tmp_path, monkeypatch, folder, "override: the report holds; make the"
        " test fail on it", [handoff(NOTHING)])
    assert outcome(folder) == stops.outcome(stops.GATE)
    assert "FAIL red-test" in gates(folder)


def test_after_none_again_a_bare_resume_spends_no_call(tmp_path, monkeypatch,
                                                      capsys):
    _, _, folder = none_again(tmp_path, monkeypatch, BUILD)
    capsys.readouterr()
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test",
                        plain({"worker.md": [handoff(NOTHING)]}),
                        lambda s, n: None, "--resume", folder.name, "--force")
    assert "worker.md" not in asked
    assert code == stops.EXIT_STOP
    said = capsys.readouterr().out
    assert "waiting for a ruling" in said
    told = said[said.index("answer it with"):].split(NL)[1:]
    told = [line for line in told if line.strip()]
    assert len(told) == 2, told
    assert told[0].endswith('--answer "' + ruling.CLOSE + '"'), told
    assert told[1].endswith('--answer "override: <the new rule>"'), told
    assert "<the ruling>" not in said
    assert "you decide" not in said


def test_after_none_again_a_lead_flow_offers_no_hand_back():
    """build-feature names a lead, and a hand-back to it would send the same
    no-red question to it again: the close and override lines only."""
    from agentweft.flow.spec import lead_of
    from agentweft.runner import begin

    lead = lead_of(begin.config("build-feature"))
    assert lead
    told = begin.answers_to({"cause": stops.NONE_AGAIN, "step": "tester.md"},
                            "agentweft build-feature --resume r", lead)
    assert told == [
        '  agentweft build-feature --resume r --answer "' + ruling.CLOSE + '"',
        '  agentweft build-feature --resume r --answer "override: <the new'
        ' rule>"']


@pytest.mark.parametrize("handed", ["you decide", "You decide: build it"])
def test_after_none_again_a_typed_hand_back_in_a_lead_flow_is_refused(
        tmp_path, monkeypatch, capsys, handed):
    """the lines no longer offer a hand-back after none again, and one typed
    anyway would hand the lead the same no-red question: refused, the run
    stays parked on it, the close and override answers named."""
    from agentweft.runner import begin

    _, _, folder = none_again(tmp_path, monkeypatch, BUILD)
    monkeypatch.setattr(begin, "off_lead", lambda fm: "architect.md")
    capsys.readouterr()
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test",
                        plain({"worker.md": [handoff(NOTHING)]}),
                        lambda s, n: None, "--resume", folder.name,
                        "--answer", handed)
    assert asked == [], asked
    assert code == stops.EXIT_STOP
    said = capsys.readouterr().out
    assert "close" in said.split(NL)[0] and "override" in said.split(NL)[0], \
        said
    told = said[said.index("answer it with"):].split(NL)[1:]
    told = [line for line in told if line.strip()]
    assert told[0].endswith('--answer "' + ruling.CLOSE + '"'), told
    assert told[1].endswith('--answer "override: <the new rule>"'), told
    assert len(told) == 2, told
    assert folders(tmp_path)[-1] == folder


@pytest.mark.parametrize("answer", [
    ruling.CLOSE, ruling.CLOSE + ", calc.py:2 already adds"])
def test_the_operator_s_close_option_ends_the_run_with_no_change(
        tmp_path, monkeypatch, answer):
    asked, code, folder = none_again(tmp_path, monkeypatch, answer)
    assert outcome(folder) == stops.outcome(stops.NO_CHANGE)
    assert code == stops.EXIT_OK
    [ruled] = decisions.read(tmp_path / "project")
    assert ruled.at.strftime(stops.STAMP) in end(tmp_path).why


def test_the_no_red_question_says_what_an_answer_does(tmp_path, monkeypatch):
    bug_place(tmp_path)
    first = first_leg(tmp_path, monkeypatch, ASKS)
    asked = (first / "question.md").read_text(encoding="utf-8")
    assert "the run ends with no change only by `" + ruling.CLOSE + "`, word" \
        " for word, the flow's lead's or the operator's" in asked
    assert "anything else that is no `override:` is told to worker.md, and" \
        " if it says none again the run stops for the operator" in asked
    assert "ends it so too" not in asked


def test_an_override_never_ends_a_run_with_no_change(tmp_path, monkeypatch):
    bug_place(tmp_path)
    first = first_leg(tmp_path, monkeypatch, ASKS)
    asked, code, folder = carried(
        tmp_path, monkeypatch, first, "override: the report holds; make the"
        " test fail on it", [handoff(NOTHING)])
    assert asked.count("worker.md") == 2
    assert outcome(folder) == stops.outcome(stops.GATE)
    assert "FAIL red-test" in gates(folder)


def test_a_named_test_under_a_request_ruling_is_still_judged(tmp_path,
                                                             monkeypatch):
    bug_place(tmp_path)
    place = tmp_path / "project"
    first = first_leg(tmp_path, monkeypatch, CLASH)
    named = ("FAILS: assert 3 == 3" + NL + "TEST: tests/test_more.py" + NL
             + NL)

    def edits(step, n):
        if step == "worker.md":
            (place / "tests" / "test_more.py").write_text(
                PASSES.replace("test_add", "test_add_again"),
                encoding="utf-8")
    asked, code, folder = carried(tmp_path, monkeypatch, first, DECLINE,
                                  [handoff(named)], edits)
    assert outcome(folder) == stops.outcome(stops.GATE)
    assert "the test passed before the patch" in gates(folder)


def test_a_step_that_changed_a_file_is_still_judged(tmp_path, monkeypatch):
    bug_place(tmp_path)
    place = tmp_path / "project"
    first = first_leg(tmp_path, monkeypatch, CLASH)

    def edits(step, n):
        if step == "worker.md":
            (place / "calc.py").write_text(WORKS + NL + "# seen" + NL,
                                           encoding="utf-8")
    asked, code, folder = carried(tmp_path, monkeypatch, first, DECLINE,
                                  [handoff(NOTHING)], edits)
    assert asked.count("worker.md") == 2
    assert outcome(folder) != stops.outcome(stops.NO_CHANGE)


def test_an_answer_with_no_test_line_is_still_judged(tmp_path, monkeypatch):
    bug_place(tmp_path)
    first = first_leg(tmp_path, monkeypatch, CLASH)
    asked, code, folder = carried(
        tmp_path, monkeypatch, first, DECLINE,
        [handoff("add(1, 2) gives 3 on this code." + NL + NL)])
    assert asked.count("worker.md") == 2
    assert outcome(folder) == stops.outcome(stops.GATE)


def test_a_ruling_found_at_the_start_is_not_this_runs(tmp_path, monkeypatch):
    bug_place(tmp_path)
    place = tmp_path / "project"
    first = first_leg(tmp_path, monkeypatch, CLASH)
    carried(tmp_path, monkeypatch, first, DECLINE, [handoff(NOTHING)])
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test",
                        plain({"worker.md": [handoff(NOTHING)]}),
                        lambda s, n: None, "--task", BUG)
    assert asked.count("worker.md") == 1
    assert outcome(folders(tmp_path)[-1]) == "needs the operator: ruling"
    assert end(tmp_path).cause != stops.NO_CHANGE
    assert len(decisions.read(place)) == 1


def test_a_build_feature_tester_with_nothing_to_build_ends_with_no_change(
        tmp_path, monkeypatch):
    feature_place(tmp_path)
    go(tmp_path, monkeypatch, "build-feature",
       plain({"planner.md": [CONFLICT]}), lambda s, n: None, "--task",
       REQUEST)
    [first] = folders(tmp_path)
    none = ("FAILS: nothing - every planned behaviour already holds" + NL
            + "TEST: none written" + NL + NL + "HANDOFF" + NL + "DID:" + NL
            + "- no test written" + NL + "QUESTION: none" + NL
            + "END HANDOFF" + NL)
    asked, _, code = go(tmp_path, monkeypatch, "build-feature",
                        plain({"planner.md": [PLAN], "tester.md": [none]}),
                        lambda s, n: None, "--resume", first.name,
                        "--answer", "request: keep the alphabetical order")
    assert asked.count("tester.md") == 1
    assert "worker.md" not in asked
    assert outcome(folders(tmp_path)[-1]) == stops.outcome(stops.NO_CHANGE)
    assert code == stops.EXIT_OK


ALREADY = "the report lists students alphabetically, as it already does"
NONE_SAID = ("FAILS: none - the report already sorts" + NL
             + "TEST: none written" + NL + NL)
ASKED_LEAD = handoff(NONE_SAID, "QUESTION: report.py:2 already sorts the"
                     " names. should the run close as already done?" + NL
                     + "RECOMMEND: close the run as already done" + NL)
CLOSE = ("DECIDED: close: the request already holds" + NL
         + "why: report.py:2 already sorts, so there is nothing to build" + NL)


def lead_closes(tmp_path, monkeypatch, edits=None):
    feature_place(tmp_path)
    asked, _, code = go(tmp_path, monkeypatch, "build-feature",
                        plain({"planner.md": [PLAN, CLOSE],
                               "tester.md": [ASKED_LEAD, handoff(NONE_SAID)]}),
                        edits or (lambda s, n: None), "--task", ALREADY)
    return asked, code, folders(tmp_path)[-1]


def test_a_lead_decision_that_nothing_is_to_change_ends_with_no_change(
        tmp_path, monkeypatch):
    asked, code, folder = lead_closes(tmp_path, monkeypatch)
    assert asked.count("tester.md") == 2
    assert "worker.md" not in asked
    assert len(folders(tmp_path)) == 1
    assert outcome(folder) == "done: no change", gates(folder)
    assert code == stops.EXIT_OK
    line = end(tmp_path)
    assert line.cause == stops.NO_CHANGE
    [ruled] = decisions.read(tmp_path / "project")
    assert "close: the request already holds" in ruled.decided
    assert ruled.at.strftime(stops.STAMP) in line.why
    told = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "done: no change" in told


def test_a_lead_decision_never_ends_a_run_that_changed_a_file(tmp_path,
                                                             monkeypatch):
    place = tmp_path / "project"

    def edits(step, n):
        if step == "tester.md" and n == 1:
            (place / "report.py").write_text(
                (place / "report.py").read_text(encoding="utf-8")
                + NL + "# seen" + NL, encoding="utf-8")
    asked, code, folder = lead_closes(tmp_path, monkeypatch, edits)
    assert outcome(folder) != "done: no change"
    assert end(tmp_path).cause != stops.NO_CHANGE


def test_a_question_that_says_none_parks_nothing(tmp_path):
    (tmp_path / "calc.py").write_text(WORKS, encoding="utf-8")
    (tmp_path / decisions.FILE).write_text("# decisions" + NL + NL + "x" + NL,
                                           encoding="utf-8")
    said = handoff(NOTHING, "QUESTION: none (already asked at decisions.md:3"
                   " and ruled on)" + NL)
    assert ruling.no_red("worker.md", said, tmp_path) is None
    only = handoff(NOTHING, "QUESTION: is the entry at decisions.md:3 still"
                   " right?" + NL)
    assert ruling.no_red("worker.md", only, tmp_path) is None
    assert ruling.no_red("worker.md", ASKS, tmp_path) is not None
