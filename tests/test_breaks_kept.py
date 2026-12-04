"""a plain `spec: breaks` whose recommendation leaves the cited spec line as
it is goes on record as the lead's decision when the plan types it so,
`spec: breaks TASK.md:<n>, kept`, and only where the flow's `spec_files:`
then holds that line unchanged to the end (`additions` or `read-only`); any
other `breaks` still goes to the operator. the two other taught lines of the
same move: `already at` with a `fix:` where the fix bends a second line's
template, and a parked "separate ruling" decided in the leg after `you
decide`.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import asking, ruling, stops

import test_lead as tl
from test_taught_forms import NL, Out, Q, Run, block, place, plan  # noqa: F401

PLANNER = Path("flows/build-feature/planner.md")
ON_4 = Q.replace("calc.py:4", "TASK.md:4")


def run_with(place, spec_files):
    where, start = place
    fm = {"spec_files": spec_files} if spec_files else {}
    return Run(lead="planner.md", start=start, workdir=str(where), fm=fm,
               task_text="add `--sep C`")


def parks(place, spec_files, mark, question=ON_4):
    asked, _ = asking.lead_parks(run_with(place, spec_files), "planner.md",
                                 Out(plan(mark) + block(question)))
    return asked


@pytest.mark.parametrize("spec_files", ["additions", "read-only"])
@pytest.mark.parametrize("mark", [
    "spec: breaks TASK.md:4, kept",
    "spec: breaks `TASK.md:4`, kept",
    "spec: breaks TASK.md:4 , kept.",
    "Spec: Breaks TASK.md:4, Kept",
    "spec: breaks `TASK.md:4, kept`",
], ids=["taught", "cite in backticks", "a stop after it", "capitals",
        "the whole mark in backticks"])
def test_a_kept_breaks_is_the_lead_s_decision_where_the_flow_holds_the_line(
        place, spec_files, mark):
    assert parks(place, spec_files, mark) == ""


@pytest.mark.parametrize("spec_files, mark", [
    (None, "spec: breaks TASK.md:4, kept"),
    ("additions", "spec: breaks TASK.md:4"),
    ("additions", "spec: breaks TASK.md:4, changed"),
    ("additions", "spec: breaks TASK.md:4, kept and narrowed to one line"),
    ("additions", "spec: breaks TASK.md:4-5, kept"),
    ("additions", "spec: breaks calc.py:4, kept"),
    ("additions", "spec: breaks TASK.md:40, kept"),
    ("additions", "spec: breaks TASK.md, kept"),
    ("additions", "spec: breaks TASK.md:4, kept, TASK.md:5"),
], ids=["no spec_files", "plain", "changed", "words after kept", "a range",
        "not a spec file", "past the file's end", "no line", "a second cite"])
def test_any_other_breaks_goes_to_the_operator(place, spec_files, mark):
    asked = parks(place, spec_files, mark)
    assert asked and mark in asked


@pytest.mark.parametrize("question", ["", "QUESTION: none" + NL],
                         ids=["no QUESTION", "QUESTION: none"])
def test_a_kept_mark_on_a_page_that_asks_nothing_parks_as_a_plain_breaks(
        place, question):
    asked, _ = asking.lead_parks(run_with(place, "additions"), "planner.md",
                                 Out(plan("spec: breaks TASK.md:4, kept")
                                     + block(question)))
    assert asked.startswith(asking.UNASKED), asked
    assert "spec: breaks TASK.md:4, kept" in asked


def test_a_kept_mark_on_a_page_asking_about_another_line_goes_to_the_operator(
        place):
    """the QUESTION cites calc.py:4, not the kept spec line: nothing on the
    page puts TASK.md:4 to a decision, so the mark parks as a plain breaks."""
    asked = parks(place, "additions", "spec: breaks TASK.md:4, kept", Q)
    assert asked and "spec: breaks TASK.md:4, kept" in asked


def test_a_kept_mark_beside_a_plain_one_still_stops_for_the_plain_one(place):
    page = (plan("spec: breaks TASK.md:4, kept") + plan("spec: breaks TASK.md:2")
            + block(ON_4))
    asked, _ = asking.lead_parks(run_with(place, "additions"), "planner.md",
                                 Out(page))
    assert "spec: breaks TASK.md:2" in asked
    assert "TASK.md:4, kept" not in asked


def test_a_kept_mark_of_another_step_is_nothing_new(place):
    run = run_with(place, "additions")
    assert asking.marked(run, "tester.md", Out(plan(
        "spec: breaks TASK.md:4, kept"))) == []


def test_a_kept_mark_on_a_windows_path_is_read(place):
    run = run_with(place, "additions")
    assert asking.kept_mark(run, "spec: breaks ." + chr(92) + "TASK.md:4, kept")


def test_a_kept_mark_on_a_non_ascii_file_is_no_spec_line(place):
    run = run_with(place, "additions")
    assert not asking.kept_mark(run, "spec: breaks caf" + chr(233)
                                + ".md:4, kept")


def shipped(tmp_path, monkeypatch, mark):
    page = (tl.PLAN + "- behaviour: mul('2', 3) is refused" + NL
            + "  file: calc.py" + NL + "  " + mark + NL + block(
                "QUESTION: does mul take a string, citing TASK.md:3?" + NL
                + "SETTLED BY: none" + NL + "RECOMMEND: refuse it and leave"
                " TASK.md:3 as it is" + NL + "SIZE: one line" + NL))
    answers = {"planner.md": [page], "tester.md": [tl.TESTER],
               "worker.md": [tl.WORKER], "reviewer.md": [tl.OK],
               "reviewer-runs.md": [tl.OK]}
    writes = {"tester.md": [("tests/test_mul.py", tl.TEST)],
              "worker.md": [("calc.py", tl.AFTER)]}
    asked, _, code, folder, _ = tl.run_it(tmp_path, monkeypatch,
                                          "build-feature", answers, writes)
    return asked, code, folder


def test_the_shipped_flow_builds_on_a_kept_breaks(tmp_path, monkeypatch):
    asked, code, folder = shipped(tmp_path, monkeypatch,
                                  "spec: breaks TASK.md:3, kept")
    assert code == stops.EXIT_OK, (folder / "question.md").read_text(
        encoding="utf-8")
    assert asked[0] == "planner.md" and "worker.md" in asked


def test_the_shipped_flow_stops_on_a_changed_breaks(tmp_path, monkeypatch):
    asked, code, folder = shipped(tmp_path, monkeypatch,
                                  "spec: breaks TASK.md:3, changed")
    assert asked == ["planner.md"]
    assert code == stops.EXIT_STOP
    assert "spec: breaks TASK.md:3, changed" in (
        folder / "question.md").read_text(encoding="utf-8")


def test_the_planner_is_taught_the_kept_form_and_who_decides_it():
    text = " ".join(PLANNER.read_text(encoding="utf-8").split())
    assert "`spec: breaks TASK.md:<line>, kept`" in text
    assert "`, changed`" in text
    assert "`breaks` other than `, kept`" in text


def test_the_planner_is_told_a_second_line_s_template_is_no_reason_to_ask():
    text = " ".join(PLANNER.read_text(encoding="utf-8").split())
    assert "second line's template" in text
    assert "an ASSUMED item with its `if wrong:`, never the reason to ask" \
        in text


def test_the_lead_decides_a_parked_separate_ruling_in_the_leg():
    said = " ".join(ruling.HANDS_BACK.split())
    assert "a separate ruling" in said and "to ask later" in said
    assert "is decided by you in this leg" in said
    assert "DEPARTS" in said
