"""what the head prints, and that it never cuts a line it must keep whole.

the head lines (the title, the run line, the suite, what changed, the tests
line), the line on what a stop left and each defect found beside the change
print whole whatever the budget: only the previews of the lists below are cut.
an answer the operator gave in the run leads the one decision. a question of
the flow's lead's own page that is still open says the run did not record it
as decided. a decision of the lead names each test or spec file the run
started with that changed under it, never "it rules no spec line or test"
beside one.
"""
import datetime
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.orchestrate import decisions
from agentweft.runner import (besides, front, handoff, lead, ruling, stops,
                              summary)

NL = chr(10)
NO_GIT = {"git": False}
LONG = ("the error text holds a line break and "
        + "it must stay one line " * 12).strip()


def a_pass(role, said, outcome="ok", leads=False):
    return summary.a_pass(role + ".md", role, 1.0, handoff.parse(said), [],
                          False, outcome, said, leads=leads)


def block(**sections):
    out = ["HANDOFF"]
    for name, items in sections.items():
        out.append(name.upper().replace("_", " ") + ":")
        out.extend("- " + i for i in items)
    return NL.join(out + ["END HANDOFF", ""])


def top_of(lines):
    return lines[:lines.index("## full record")]


def crowded(stopped=None):
    """-> a build whose lists overflow the budget: two decisions that are
    printed whole, a long title and task line, a defect found beside it and
    thirty reasons."""
    many = ["reason " + str(n) + " " + LONG for n in range(30)]
    asked = block(did=[LONG], doubts=many, not_verified=many,
                  adjacent=["calc.py:9 " + LONG + NL + "  fixed: no" + NL
                            + "  test: none"])
    asked = asked.replace("END HANDOFF", "QUESTION: " + LONG + "?" + NL
                          + "RECOMMEND: " + LONG + NL + "QUESTION: and " + LONG
                          + "?" + NL + "RECOMMEND: " + LONG + NL
                          + "END HANDOFF")
    return summary.build("f-1", "f", LONG, [a_pass("worker", asked)],
                         NO_GIT, [], "1 call", stopped=stopped)


def test_no_head_line_and_no_defect_found_beside_the_change_is_cut():
    top = top_of(crowded())
    head = top[:top.index("## the one decision")]
    assert [l for l in head if l.endswith("...")] == []
    assert top[0] == "# f f-1: done, with 1 finding not settled"
    beside = top[top.index(front.UNSETTLED) + 1]
    assert beside == "- calc.py:9 " + LONG + "; " + besides.NO_RECORD \
        + " (worker)"
    assert any(front.MORE in l for l in top)


def test_the_line_on_what_a_stop_left_is_never_cut():
    top = top_of(crowded({"cause": stops.GATE, "why": "a gate said no",
                          "at": "worker.md"}))
    done = top[top.index("## not done") + 1]
    assert done.startswith("- not done: ") and not done.endswith("...")


def test_a_short_run_prints_as_before():
    lines = summary.build("f-1", "f", "round the amounts", [a_pass(
        "worker", block(did=["money.py: rounds half up"]))], NO_GIT, [],
        "1 call")
    assert top_of(lines)[:4] == [
        "# f f-1: done", "",
        "f ran worker.md in 1.0s on: round the amounts.",
        "suite: no gates ran; red first: not proven by a gate."]


ASKED = ("NEEDS: should mul round a float product to an int?" + NL
         + "CITES:" + NL + "- TASK.md:3 - mul(a, b) returns a times b" + NL)


def answered(step, run, question, answer):
    return decisions.Decision(ruling.decided(step, answer),
                              ruling.why(step, run, question, answer, "me"),
                              datetime.datetime(2026, 1, 1, 9, 30))


def leg(decided):
    earlier = [a_pass("worker", ASKED, "asked")]
    for p in earlier:
        p["run"] = "f-0"
    return summary.build("f-1", "f", "mul", [a_pass("worker", "done" + NL)],
                         NO_GIT, decided, "1 call", before=earlier)


def decision_of(lines):
    at = lines.index("## the one decision")
    return lines[at + 1:lines.index("", at)]


def test_an_answer_the_operator_gave_in_the_run_leads_the_one_decision():
    lines = leg([answered("worker.md", "f-0", ASKED, "keep: as it is")])
    assert decision_of(lines)[:2] == [
        "- the operator answered: NEEDS: should mul round a float product to"
        " an int?",
        "  the answer: keep: as it is (on record in decisions.md,"
        " 2026-01-01 09:30)"]


def test_the_answer_shown_is_the_operators_words_without_the_runners_scope():
    answer = ("override: calc may multiply now" + NL + NL
              + "this authorises changing TASK.md:3, and nothing else.")
    lines = leg([answered("worker.md", "f-0", ASKED, answer)])
    assert decision_of(lines)[1] == (
        "  the answer: override: calc may multiply now (on record in"
        " decisions.md, 2026-01-01 09:30)")


def test_an_answer_given_to_another_run_is_not_shown():
    lines = leg([answered("worker.md", "g-9", ASKED, "keep: as it is")])
    assert not [l for l in lines if l.startswith(front.ANSWERED)]


def test_a_hand_back_is_shown_as_the_answer_it_was():
    lines = leg([answered("worker.md", "f-0", ASKED, "you decide")])
    assert "  the answer: you decide (on record in decisions.md, 2026-01-01" \
        " 09:30)" in decision_of(lines)


OWN = ("QUESTION: is a date that does not exist an invalid time?" + NL
       + "SETTLED BY: none" + NL + "RECOMMEND: yes; this is decided as lead"
       + NL)
SPLIT = ("QUESTION: what does --reverse print?" + NL + "SETTLED BY: none" + NL
         + "RECOMMEND: the N smallest" + NL)


def test_an_open_question_of_the_leads_own_page_says_the_run_did_not_record_it():
    said = block(did=["planned"]).replace("END HANDOFF", SPLIT + OWN
                                          + "END HANDOFF")
    lines = summary.build("f-1", "f", "mul", [a_pass("planner", said,
                                                     leads=True)],
                          NO_GIT, [], "1 call")
    also = [l for l in decision_of(lines) if "is a date that does not" in l]
    assert also == ["  - is a date that does not exist an invalid time?"
                    " (planner; recommendation (planner, the flow's lead, on"
                    " its own question; the run did not record it as decided):"
                    " yes; this is decided as lead (size not given))"]


def test_an_open_question_of_another_step_reads_as_before():
    said = block(did=["planned"]).replace("END HANDOFF", SPLIT + OWN
                                          + "END HANDOFF")
    lines = summary.build("f-1", "f", "mul", [a_pass("tester", said)],
                          NO_GIT, [], "1 call")
    also = [l for l in decision_of(lines) if "is a date that does not" in l]
    assert also == ["  - is a date that does not exist an invalid time?"
                    " (tester; recommendation: yes; this is decided as lead"
                    " (size not given))"]


def test_a_lead_decision_names_the_test_that_changed_under_it():
    view = front._decision([], 6, 300, led=[
        ("may the old test go?", "replace it", "", False, "",
         ["tests/test_import.py::test_two_files"])])
    assert view[2] == ("  its decision: replace it (on record in decisions.md;"
                       " the test or spec file the run started with changed"
                       " under it: tests/test_import.py::test_two_files, each"
                       " under rulings below; it is the operator's to"
                       " overrule)")
    plain = front._decision([], 6, 300, led=[("q?", "keep", "", False, "")])
    assert plain[2] == front.LED_SO.format(rec="keep")


def held_run(by_handback):
    """-> (the decided entries, the test-edits check's verdicts) of a run
    whose check let a start test change under the operator's hand-back or
    under the lead's own decision."""
    from agentweft.guardrails import testedits

    handed = answered("planner.md", "f-1", "may the old test go?", "you decide")
    own = decisions.Decision(*lead.recorded(
        "planner.md", "planner.md", "f-1", "NEEDS: may test_two_files go?",
        "replace it", "the request asks for it"),
        at=datetime.datetime(2026, 1, 1, 9, 31))
    by = handed if by_handback else own
    row = testedits.Row("tests/test_import.py",
                        "tests/test_import.py::test_two_files",
                        testedits.CHANGED, testedits.RULED, by, "", 0)
    return [handed, own], [row]


REPLAY = {"gate": "red-first", "ok": True, "detail": "1 written first and red",
          "command": "python -m pytest", "tests": [
              {"test": "tests/test_stats.py::test_mean", "before": "red",
               "after": "green"}]}


def test_a_red_line_naming_only_a_product_file_is_answered_by_no_replay():
    item = "red without the change not shown: the None branch in stats.py"
    p = summary.a_pass("worker.md", "worker", 1.0, handoff.empty(), [REPLAY],
                       False, "ok", "")
    assert summary.gate_answered(item, 0, [p]) == ""
    plain = "red without the change not shown: the None branch"
    assert summary.gate_answered(plain, 0, [p]).startswith(
        "the red-first gate on worker.md")


def test_the_decisions_entry_and_its_check_tie_the_test_to_it():
    decided, rows = held_run(False)
    found = [d for d in summary.lead_own_decisions(decided, [], "f-1",
                                                   edits=rows)]
    assert [d[-1] for d in found] == [["tests/test_import.py::test_two_files"]]
    assert summary.lead_own_decisions(decided, [], "f-1", ())[0][-1] == []
