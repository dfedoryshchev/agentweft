"""the head holds an item open only while the run's own record leaves it open.

an earlier step's NOT VERIFIED line or doubt that a later step's reason names
and answers with a test the record holds, the suite green after it, moves to
the answered lines; a late test writer's `suite not run` is answered by the
suite run again once its case was in; a `red ... not shown` line by a red-test
gate that ran the test on the start commit. a defect a step left unfixed is
listed fixed when the runner's own check showed each code line it cites fixed,
and in part when only some. a question the runner's own check raised is
said to be the runner's, never a step's. the shipped flows, on canned answers
and a real pytest in a git repo.
"""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import front, stops, summary

import test_already_broken as ab
import test_lead as tl

NL = chr(10)


def block(**parts):
    """-> a HANDOFF block holding the named sections, each a list of item
    lines, every other section `none`."""
    keys = ["DID", "BECAUSE", "VERIFIED", "NOT VERIFIED", "ASSUMED", "DOUBTS",
            "ADJACENT"]
    out = ["HANDOFF"]
    for key in keys:
        out.append(key + ":")
        out.extend(parts.get(key.replace(" ", "_"), ["- none"]))
    return NL.join(out + ["END HANDOFF", ""])


def handoff(folder):
    return (folder / "handoff.md").read_text(encoding="utf-8")


def head(folder):
    return handoff(folder).split("## full record")[0]


def record_section(folder, title):
    return handoff(folder).split("## " + title + NL)[1].split(NL + "## ")[0]


NEG = "tests/test_mul.py::test_mul_negative"
TESTS = (tl.TEST + NL + NL + "def test_mul_negative():" + NL
         + "    from calc import mul" + NL + NL + "    assert mul(-2, 3) == -6"
         + NL)
UNPROBED = "- mul of a negative and a positive - not probed in this step"
NAMED_IT = ["- because the planner left a negative product unprobed",
            "  from: own read", "  led to: " + NEG]


def build(tmp_path, monkeypatch, planner_nv=(UNPROBED,), because=NAMED_IT):
    answers = {"planner.md": [tl.PLAN + block(NOT_VERIFIED=list(planner_nv))],
               "tester.md": [tl.TESTER + block(BECAUSE=list(because))],
               "worker.md": [tl.WORKER], "reviewer.md": [tl.OK],
               "reviewer-runs.md": [tl.OK]}
    writes = {"tester.md": [("tests/test_mul.py", TESTS)],
              "worker.md": [("calc.py", tl.AFTER)]}
    return tl.run_it(tmp_path, monkeypatch, "build-feature", answers, writes)


def test_an_item_a_later_steps_reason_answers_with_a_test_is_answered(
        tmp_path, monkeypatch):
    _, _, code, folder, _ = build(tmp_path, monkeypatch)
    assert code == stops.EXIT_OK
    item = UNPROBED[2:]
    assert item not in head(folder)
    said = [l for l in record_section(folder, "not verified").split(NL)
            if item in l]
    assert said == ["- planner: " + item + " - answered by tester.md, pass 2"
                    " of the run: its reason names planner's item and led to "
                    + NEG + ", and the command gate on worker.md, pass 3 of"
                    " the run: exit 0 (python -m pytest -q)"]


@pytest.mark.parametrize("planner_nv, because", [
    ((UNPROBED, "- the layout of calc.py - not read"), NAMED_IT),
    ((UNPROBED,), ["- because a negative product needs its own test",
                   "  from: own read", "  led to: " + NEG]),
    ((UNPROBED,), ["- because the planner left a negative product unprobed",
                   "  from: own read", "  led to: nothing"]),
    (("- the layout of calc.py - not read",),
     ["- because the planner's plan names a negative product",
      "  from: own read", "  led to: " + NEG]),
], ids=["the asking step has another item open and no shared name",
        "the reason names no step",
        "the reason led to no test",
        "the reason names the asking step on another matter"])
def test_an_item_no_reason_points_at_stays_open(tmp_path, monkeypatch,
                                                planner_nv, because):
    _, _, code, folder, _ = build(tmp_path, monkeypatch, planner_nv, because)
    assert code == stops.EXIT_OK
    assert "- planner: " + planner_nv[0][2:] in head(folder)


def test_a_test_in_the_file_named_after_the_items_module_answers_nothing(
        tmp_path, monkeypatch):
    # tests/test_calc.py tests calc.py: its path shares `calc` with an item
    # about calc.py whatever the reason speaks of
    layout = "- the layout of calc.py - not read"
    neg = "tests/test_calc.py::test_mul_negative"
    answers = {"planner.md": [tl.PLAN + block(NOT_VERIFIED=[layout])],
               "tester.md": [tl.TESTER.replace("test_mul.py", "test_calc.py")
                             + block(BECAUSE=[
                                 "- because the planner's plan names a"
                                 " negative product", "  from: own read",
                                 "  led to: " + neg])],
               "worker.md": [tl.WORKER], "reviewer.md": [tl.OK],
               "reviewer-runs.md": [tl.OK]}
    writes = {"tester.md": [("tests/test_calc.py", TESTS)],
              "worker.md": [("calc.py", tl.AFTER)]}
    _, _, code, folder, _ = tl.run_it(tmp_path, monkeypatch, "build-feature",
                                      answers, writes)
    assert code == stops.EXIT_OK
    assert "- planner: " + layout[2:] in head(folder)


def test_a_shared_backquoted_name_picks_the_item_among_several(tmp_path,
                                                               monkeypatch):
    nv = ("- `mul(-2, 3)` - not probed in this step",
          "- the layout of calc.py - not read")
    because = ["- because the planner left `mul(-2, 3)` unprobed",
               "  from: own read", "  led to: " + NEG]
    _, _, code, folder, _ = build(tmp_path, monkeypatch, nv, because)
    assert code == stops.EXIT_OK
    top = head(folder)
    assert "`mul(-2, 3)` - not probed" not in top
    assert "- planner: the layout of calc.py - not read" in top


LATE = block(NOT_VERIFIED=["- suite not run: only the new case was run"])


def routed(tmp_path, monkeypatch):
    import test_would_pass as wp

    answers = {"planner.md": [wp.PLAN], "tester.md": [wp.TESTER,
                                                      wp.TESTER + LATE],
               "worker.md": [wp.WORKER], "reviewer.md": [wp.NAMED],
               "reviewer-runs.md": [wp.OK]}
    writes = {"tester.md": [("tests/test_mul.py", wp.RIGHT),
                            ("tests/test_mul.py", wp.MORE)],
              "worker.md": [("calc.py", wp.AFTER)]}
    return wp.run_it(tmp_path, monkeypatch, answers, writes)


def test_a_late_test_writers_suite_line_is_answered_by_the_suite_run_after(
        tmp_path, monkeypatch):
    folder = routed(tmp_path, monkeypatch)[3]
    lines = ab.steps_of(folder)
    case = [l["case"] for l in lines if l.get("case")][0]
    assert case["suite"] == {"ok": True, "said": "PASS command - exit 0"}
    assert "suite not run: only the new case was run" not in head(folder)
    assert ("- tester: suite not run: only the new case was run - answered by"
            " the suite run again once the case was in, on tester.md, pass 5"
            " of the run: PASS command - exit 0") in record_section(
                folder, "not verified").split(NL)


def a_pass(step, gates=(), case=None, nv=()):
    p = summary.a_pass(step, step.split(".")[0], 1.0, {
        "state": "present", "did": [], "because": [], "verified": [],
        "not_verified": list(nv), "assumed": [], "doubts": [],
        "adjacent": [], "must_not_miss": [], "tried": [], "read": [],
        "questions": [], "other": {}}, list(gates), False, "ok", "")
    p["case"] = case
    return p


COMMAND = {"gate": "command", "ok": True, "detail": "exit 0",
           "command": "python -m pytest -q"}


def test_a_suite_run_after_the_case_answers_only_when_it_passed():
    item = "suite not run: only the new case"
    failed = {"seq": 1, "step": "reviewer.md", "red": False,
              "suite": {"ok": False, "said": "FAIL command - exit 1"}}
    passes = [a_pass("worker.md", [COMMAND]),
              a_pass("tester.md", case=failed, nv=[item])]
    assert summary.gate_answered(item, 1, passes) == ""


def test_an_older_record_with_no_suite_on_its_case_reads_the_command_gate():
    item = "suite not run: only the new case"
    passes = [a_pass("tester.md", case={"seq": 1, "step": "reviewer.md",
                                        "red": False}, nv=[item]),
              a_pass("worker.md", [COMMAND])]
    assert summary.gate_answered(item, 0, passes) == (
        "the command gate on worker.md, pass 2 of the run: exit 0 (python -m"
        " pytest -q)")


RED_ON_START = {"gate": "red-test", "ok": True,
                "detail": "red, exit 1 (on the start commit, without the"
                          " product code written since)",
                "command": "python -m pytest -q tests/test_a.py::test_x"}


@pytest.mark.parametrize("item, gate, answered", [
    ("red without the change not shown: tests/test_a.py::test_x - the hook"
     " refused my copy", RED_ON_START, True),
    ("red without the change not shown: tests/test_a.py::test_y - not run",
     RED_ON_START, False),
    ("red without the change not shown: tests/test_a.py::test_x - not run",
     dict(RED_ON_START, detail="red, exit 1"), False),
    ("red without the change not shown: none of the tests - not run",
     RED_ON_START, False),
], ids=["the test the gate ran on the start commit",
        "another test", "a red-test gate on the tree as it is",
        "an item naming no test"])
def test_a_red_line_is_answered_by_a_red_test_gate_on_the_start_commit(
        item, gate, answered):
    passes = [a_pass("tester.md", [gate], nv=[item])]
    said = summary.gate_answered(item, 0, passes)
    assert bool(said) is answered
    if answered:
        assert said == ("the red-test gate on tester.md, pass 1 of the run: "
                        + gate["detail"] + " (" + gate["command"] + ")")


def adjacent(defect):
    return block(ADJACENT=["- " + defect, "  fixed: no", "  test: none"])


def marked(tmp_path, monkeypatch, defect):
    return ab.run(tmp_path, monkeypatch, plan=ab.PLAN + adjacent(defect))


def test_a_defect_a_step_left_that_the_runner_shows_fixed_is_listed_fixed(
        tmp_path, monkeypatch):
    defect = "add(2, 1) gives 1, against TASK.md:3, at calc.py:2"
    _, _, code, folder, _ = marked(tmp_path, monkeypatch, defect)
    assert code == stops.EXIT_OK
    top = head(folder)
    assert "found beside the change, not fixed:" not in top
    fixed = top.split("also fixed beside the change:" + NL)[1].split(NL)[0]
    assert fixed.startswith("- TASK.md:3 already broken at calc.py:2, red on"
                            " the start commit (assertion)")
    assert fixed.endswith(", shown by " + ab.SIBLING_ID + " (runner, planner)")
    assert defect not in handoff(folder)


def test_a_defect_shown_fixed_at_some_of_its_lines_says_which(tmp_path,
                                                              monkeypatch):
    defect = "add gives a minus b, against TASK.md:3, at calc.py:2 and calc.py:9"
    _, _, code, folder, _ = marked(tmp_path, monkeypatch, defect)
    assert code == stops.EXIT_OK
    top = head(folder)
    left = top.split("found beside the change, not fixed:" + NL)[1].split(
        NL)[0]
    assert left == ("- " + defect + "; fixed at calc.py:2 (shown by "
                    + ab.SIBLING_ID + ") by the runner's check; not shown"
                    " fixed at calc.py:9 (planner)")
    assert ("- planner: " + defect + " - fixed at calc.py:2 (shown by "
            + ab.SIBLING_ID + ") by the runner's check; not shown fixed at"
            " calc.py:9") in record_section(folder, "found beside the change")


@pytest.mark.parametrize("defect", [
    "mul rounds its product, against TASK.md:3, at calc.py:9",
    "add(2, 1) gives 1 at calc.py:2, against TASK.md:1",
    "add gives a minus b, nothing cited",
], ids=["another code line", "another spec line", "no code line"])
def test_a_defect_the_runner_did_not_show_fixed_stays_as_it_was(
        tmp_path, monkeypatch, defect):
    _, _, code, folder, _ = marked(tmp_path, monkeypatch, defect)
    assert code == stops.EXIT_OK
    assert "- " + defect + " (planner)" in head(folder).split(
        "found beside the change, not fixed:" + NL)[1].split(NL)


def test_a_question_the_runners_sibling_check_raised_is_the_runners(
        tmp_path, monkeypatch):
    asked, _, code, folder, _ = ab.run(tmp_path, monkeypatch, tester=tl.TESTER)
    assert code == stops.EXIT_STOP
    assert asked == ["planner.md", "tester.md"]
    decision = head(folder).split("## the one decision" + NL)[1].split(
        NL + "## ")[0]
    assert ("  raised by the runner's check of the sibling test, after"
            " tester.md; cites TASK.md:3") in decision.split(NL)
    assert ("  recommendation: none, a check of the runner raised it, no step"
            in decision.split(NL))
    assert "raised by tester" not in decision


def test_a_question_the_runners_end_check_raised_is_the_runners(
        tmp_path, monkeypatch):
    from agentweft.runner import asking

    monkeypatch.setattr(asking, "green_now", lambda run, test, timeout=120:
                        test + " does not pass on the code as the run leaves"
                        " it")
    asked, _, code, folder, _ = ab.run(tmp_path, monkeypatch)
    assert code == stops.EXIT_STOP
    assert asked == ab.ALL
    decision = head(folder).split("## the one decision" + NL)[1].split(
        NL + "## ")[0]
    assert ("  raised by the runner's check at the end of the run, after"
            " reviewer-runs.md; cites TASK.md:3") in decision.split(NL)
    assert "raised by reviewer" not in decision


def test_a_step_raised_question_with_no_recommendation_says_so_as_before():
    c = {"rec": "", "options": [], "roles": ["worker"], "size": ""}
    assert front.recommended(c) == ("recommendation: none given by a step that"
                                    " raised it")
