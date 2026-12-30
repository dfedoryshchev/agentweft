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
from agentweft.runner import asking, front, stops, summary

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


def test_a_later_steps_reason_that_names_the_item_is_a_pointer_and_the_item_stays_open(
        tmp_path, monkeypatch):
    _, _, code, folder, _ = build(tmp_path, monkeypatch)
    assert code == stops.EXIT_OK
    item = UNPROBED[2:]
    assert ("- planner: " + item + summary.POINTER + "tester.md, pass 2 of the"
            " run, led to " + NEG) in head(folder).split(NL)
    assert "answered by tester.md" not in handoff(folder)


def a_block(**parts):
    out = {"state": "present", "did": [], "because": [], "verified": [],
           "not_verified": [], "assumed": [], "doubts": [], "adjacent": [],
           "must_not_miss": [], "tried": [], "read": [], "questions": [],
           "other": {}}
    out.update(parts)
    return out


def built(passes):
    return summary.build("f-1", "f", "t", passes, {"git": False}, [], "1 call")


def step_pass(step, gates=(), **parts):
    return summary.a_pass(step, step.split(".")[0], 1.0, a_block(**parts),
                          list(gates), False, "ok", "")


def test_an_earlier_pass_s_line_its_step_does_not_say_again_is_said_earlier():
    first = step_pass("worker.md", not_verified=["the None branch - not probed"],
                      doubts=["the cache may be stale"])
    lines = built([first, step_pass("worker.md")])
    top = lines[lines.index(summary.SUPERSEDED) + 1:]
    assert top[:2] == ["- worker: the None branch - not probed",
                       "- worker: the cache may be stale"]
    assert "- worker: the None branch - not probed" not in \
        lines[:lines.index(summary.SUPERSEDED)]


@pytest.mark.parametrize("passes", [
    [step_pass("worker.md", not_verified=["the None branch - not probed"]),
     step_pass("tester.md")],
    [step_pass("worker.md", not_verified=["the None branch - not probed"]),
     step_pass("worker.md", not_verified=["the None branch - not probed"])],
    [step_pass("worker.md", not_verified=["the None branch - not probed"]),
     summary.a_pass("worker.md", "worker", 1.0, {"state": "absent"}, [],
                    False, "ok", "")]],
    ids=["another step's pass", "the last pass says it again",
         "the last pass handed over no block"])
def test_a_line_stays_open_unless_a_later_pass_of_its_step_drops_it(passes):
    lines = built(passes)
    assert summary.SUPERSEDED not in lines
    assert any(l.startswith("- worker: the None branch - not probed")
               for l in lines)


def red_first(after):
    return {"gate": "red-first", "ok": after == "green", "detail": "red",
            "command": "python -m pytest -q", "tests": [{"test": NEG, "before": "red", "after": after}]}


@pytest.mark.parametrize("after, answered", [("red", False),
                                              ("green", True)])
def test_no_line_reads_answered_by_a_test_red_at_the_end(after, answered):
    item = "`" + NEG + "` - not run here"
    claim = {"claim": NEG + " passes", "cmd": "python -m pytest -q " + NEG,
             "saw": "1 passed", "excerpts": ["1 passed"], "backed": "backed",
             "why": "", "by": None}
    passes = [step_pass("planner.md", not_verified=[item]),
              step_pass("tester.md", [red_first(after)], verified=[claim])]
    lines = built(passes)
    said = [l for l in lines if item in l]
    assert any("answered by tester.md" in l for l in said) is answered, said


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
    top = head(folder).split(NL)
    assert any(l.startswith("- planner: `mul(-2, 3)` - not probed")
               and summary.POINTER in l for l in top), top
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


def left_lines(folder):
    """-> the head's lines on what was left beside the request, without the
    words on its user flow and what follows them (`besides.lines`)."""
    import re

    lines = head(folder).split("found beside the request, not changed:"
                               + NL)[1].split(NL)
    return [re.sub(r"; (?:same user flow|elsewhere|whether it is on).*"
                   r"( \([\w, -]+\))$", r"\1", l) for l in lines]


def marked(tmp_path, monkeypatch, defect):
    return ab.run(tmp_path, monkeypatch, plan=ab.PLAN + adjacent(defect))


def test_a_defect_a_step_left_that_the_runner_shows_fixed_is_listed_fixed(
        tmp_path, monkeypatch):
    defect = "add(2, 1) gives 1, against TASK.md:3, at calc.py:2"
    _, _, code, folder, _ = marked(tmp_path, monkeypatch, defect)
    assert code == stops.EXIT_OK
    top = head(folder)
    assert "found beside the request, not changed:" not in top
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
    left = left_lines(folder)[0]
    unplaced = " (not placed: " + asking.PAST_NOW + ")"
    assert left == ("- " + defect + "; fixed at calc.py:2 (shown by "
                    + ab.SIBLING_ID + ") by the runner's check; not shown"
                    " fixed at calc.py:9" + unplaced + " (planner)")
    assert ("- planner: " + defect + " - fixed at calc.py:2 (shown by "
            + ab.SIBLING_ID + ") by the runner's check; not shown fixed at"
            " calc.py:9" + unplaced) in record_section(
                folder, "found beside the change")


@pytest.mark.parametrize("defect", [
    "mul rounds its product, against TASK.md:3, at calc.py:9",
    "add(2, 1) has no docstring at calc.py:1, against TASK.md:1",
    "add gives a minus b, nothing cited",
], ids=["another code line", "a line no later step changed", "no code line"])
def test_a_defect_the_runner_did_not_show_fixed_stays_as_it_was(
        tmp_path, monkeypatch, defect):
    _, _, code, folder, _ = marked(tmp_path, monkeypatch, defect)
    assert code == stops.EXIT_OK
    assert "- " + defect + " (planner)" in left_lines(folder)


def test_a_defect_whose_line_a_later_step_changed_says_so_and_not_fixed(
        tmp_path, monkeypatch):
    defect = "add(2, 1) gives 1 at calc.py:2, against TASK.md:1"
    _, _, code, folder, _ = marked(tmp_path, monkeypatch, defect)
    assert code == stops.EXIT_OK
    later = ("calc.py:2 changed by worker.md after this was written, not"
             " shown fixed")
    assert "- " + defect + "; " + later + " (planner)" in left_lines(folder)
    fixed = head(folder).split("also fixed beside the change:" + NL)[1]
    assert defect not in fixed.split(NL + NL)[0]
    assert ("- planner: " + defect + " - not fixed; " + later) in \
        record_section(folder, "found beside the change").split(NL)
    lines = ab.steps_of(folder)
    assert [l.get("touched") for l in lines if l["step"] == "worker.md"] == [
        [{"id": "1.1", "as": "calc.py:2"}]]
    assert not [l for l in lines if l["step"] != "worker.md"
                and l.get("touched")]


def place_of(tmp_path, monkeypatch, start, now, rel="calc.py"):
    import types

    from agentweft.runner import ruling

    (tmp_path / rel).write_text(now, encoding="utf-8")
    real = ruling.as_found

    def found(workdir, path, begun=None):
        return start.get(path) if begun else real(workdir, path, None)

    monkeypatch.setattr(ruling, "as_found", found)
    return types.SimpleNamespace(workdir=tmp_path, start="the start commit")


def entry_at(cite, start_line, seen, fid="1.1"):
    return [{"id": fid, "spec": [], "cites": [
        {"as": cite, "start": start_line, "why": "", "seen": seen}]}]


START = "def add(a, b):" + NL + "    return a - b" + NL


@pytest.mark.parametrize("now, hit", [
    (START, False),
    ("def add(a, b):" + NL + "    return a + b" + NL, True),
    ("# a note" + NL + START, False),
    ("# a note" + NL + "def add(a, b):" + NL + "    return a + b" + NL, True),
    ("def add(a, b):" + NL, True),
    ("def add(a, b):" + "\r\n" + "    return a - b" + "\r\n", False),
], ids=["unchanged", "changed in place", "moved down unchanged",
        "moved down and changed", "taken out", "only its line end"])
def test_a_cited_line_is_followed_from_the_start_commit(tmp_path, monkeypatch,
                                                        now, hit):
    run = place_of(tmp_path, monkeypatch, {"calc.py": START}, now)
    seen = asking.seen_of("    return a - b")
    got = asking.touched_cites(run, [entry_at("calc.py:2", "calc.py:2", seen)])
    assert got == ([{"id": "1.1", "as": "calc.py:2"}] if hit else [])


F = "def f():" + NL + "    return 1" + NL
G = "def g():" + NL + "    return 2" + NL


@pytest.mark.parametrize("now, hit", [
    (G + NL + F, False),
    (G.replace("2", "3") + NL + F, True),
], ids=["moved past another block unchanged", "moved and changed"])
def test_a_cited_line_moved_unchanged_is_found_by_what_it_read(
        tmp_path, monkeypatch, now, hit):
    run = place_of(tmp_path, monkeypatch, {"calc.py": F + NL + G}, now)
    got = []
    for n, text in ((2, "    return 1"), (5, "    return 2")):
        got += asking.touched_cites(run, [entry_at(
            "calc.py:%d" % n, "calc.py:%d" % n, asking.seen_of(text),
            "1.%d" % n)])
    assert got == ([{"id": "1.5", "as": "calc.py:5"}] if hit else [])


def test_a_cited_line_a_step_changed_and_the_runner_put_back_is_not_said(
        tmp_path, monkeypatch):
    def changes_it(project):
        (project / "calc.py").write_text(
            "def add(a, b):  # sum" + NL + "    return a - b" + NL,
            encoding="utf-8")
        return ab.with_sibling("add(2, 1) == 3")

    def puts_it_back(project):
        (project / "calc.py").write_text(ab.BROKEN, encoding="utf-8")
        return ab.with_sibling("add(2, 1) == 3")

    defect = "add(2, 1) has no docstring at calc.py:1, against TASK.md:1"
    ab.old_route(monkeypatch)
    monkeypatch.setattr(tl, "BEFORE", ab.BROKEN)
    answers = {"planner.md": [ab.PLAN + adjacent(defect)],
               "tester.md": [tl.TESTER + "SIBLING TEST: " + ab.SIBLING_ID
                             + NL],
               "worker.md": [tl.WORKER], "reviewer.md": [tl.OK],
               "reviewer-runs.md": [tl.OK]}
    writes = {"tester.md": [("tests/test_mul.py", changes_it),
                            ("tests/test_mul.py", puts_it_back)],
              "worker.md": [("calc.py", ab.FIXED)]}
    asked, _, code, folder, _ = tl.run_it(tmp_path, monkeypatch,
                                          "build-feature", answers, writes)
    assert asked.count("tester.md") == 2
    assert [l.get("touched") for l in ab.steps_of(folder)
            if l["step"] == "tester.md"][0] == [{"id": "1.1",
                                                 "as": "calc.py:1"}]
    assert code == stops.EXIT_OK
    assert "changed by" not in head(folder)
    assert "- " + defect + " (planner)" in left_lines(folder)


def test_a_line_changed_and_written_back_by_the_end_is_not_said():
    defect = {"defect": "add is wrong at calc.py:2", "fixed": False,
              "test": "", "ids": ["1.1"], "placed": [("calc.py:2",
                                                      "calc.py:2")]}
    passes = [step_pass("worker.md")]
    passes[0]["facts"] = {"touched": [{"id": "1.1", "as": "calc.py:2"}]}
    assert "later" not in summary.changed_after(
        [(defect, ["planner"])], passes, set())[0][0]
    assert summary.changed_after([(defect, ["planner"])], passes, {(
        "1.1", "calc.py:2")})[0][0]["later"] == [("calc.py:2", "worker.md")]


def test_a_cite_already_named_or_with_nothing_seen_is_left_out(tmp_path,
                                                               monkeypatch):
    now = "def add(a, b):" + NL + "    return a + b" + NL
    run = place_of(tmp_path, monkeypatch, {"calc.py": START}, now)
    seen = asking.seen_of("    return a - b")
    one = entry_at("calc.py:2", "calc.py:2", seen)
    assert asking.touched_cites(run, [one], [{"id": "1.1",
                                              "as": "calc.py:2"}]) == []
    assert asking.touched_cites(run, [entry_at("calc.py:2", "calc.py:2",
                                               "")]) == []
    assert asking.touched_cites(run, [entry_at("calc.py:2", None, seen)]) == []
    assert asking.touched_cites(run, [None, [], ["not a dict"],
                                      [{"id": "1.1", "cites": "x"}]]) == []


def test_a_cited_file_the_run_removed_is_a_change(tmp_path, monkeypatch):
    run = place_of(tmp_path, monkeypatch, {"calc.py": START}, START)
    (tmp_path / "calc.py").unlink()
    seen = asking.seen_of("    return a - b")
    assert asking.touched_cites(run, [entry_at("calc.py:2", "calc.py:2",
                                               seen)]) == [
        {"id": "1.1", "as": "calc.py:2"}]


def test_a_windows_cite_and_a_non_ascii_file_are_followed(tmp_path,
                                                          monkeypatch):
    rel = "caf" + chr(233) + ".py"
    (tmp_path / "pkg").mkdir()
    run = place_of(tmp_path, monkeypatch, {"pkg/" + rel: START},
                   "def add(a, b):" + NL + "    return a + b" + NL,
                   "pkg/" + rel)
    seen = asking.seen_of("    return a - b")
    assert asking.touched_cites(run, [entry_at(
        "pkg\\" + rel + ":2", "pkg/" + rel + ":2", seen)]) == [
        {"id": "1.1", "as": "pkg\\" + rel + ":2"}]


def test_a_line_changed_after_a_finding_is_said_once_by_its_first_step():
    defect = {"defect": "add is wrong at calc.py:2", "fixed": False,
              "test": "", "ids": ["1.1"], "placed": [("calc.py:2",
                                                      "calc.py:2")]}
    fixed = dict(defect, fixed=True, ids=["1.2"])
    passes = [step_pass("worker.md"), step_pass("reviewer.md")]
    passes[0]["facts"] = {"touched": [{"id": "1.1", "as": "calc.py:2"},
                                      {"id": "1.2", "as": "calc.py:2"}]}
    passes[1]["facts"] = {"touched": [{"id": "1.1", "as": "calc.py:2"},
                                      "not a dict"]}
    got = summary.changed_after([(defect, ["planner"]), (fixed, ["tester"])],
                                passes)
    assert got[0][0]["later"] == [("calc.py:2", "worker.md")]
    assert "not shown fixed" not in summary.beside_said(got[1][0])
    assert summary.beside_said(got[0][0]) == (
        "not fixed; calc.py:2 changed by worker.md after this was written,"
        " not shown fixed")
    assert summary.changed_after([(defect, ["planner"])], []) == [
        (defect, ["planner"])]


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
    from agentweft.runner import loop

    monkeypatch.setattr(loop, "sibling_proved", lambda run, step, out: None)
    asked, _, code, folder, _ = ab.run(tmp_path, monkeypatch)
    assert code == stops.EXIT_STOP
    assert asked == ab.ALL
    decision = head(folder).split("## the one decision" + NL)[1].split(
        NL + "## ")[0]
    assert ("  raised by the runner's check at the end of the run, after"
            " reviewer-runs.md; cites TASK.md:3") in decision.split(NL)
    assert "raised by reviewer" not in decision


def decision_of(folder):
    return head(folder).split("## the one decision" + NL)[1].split(
        NL + "## ")[0].split(NL)


ASKS_ON_CODE = ("NEEDS: should mul keep a float product as it is? This turns"
                " on calc.py:2" + NL + "OPTIONS:" + NL
                + "- keep: return the product as it is" + NL
                + "- round: round it to an int" + NL)
QUESTION_TOO = ("HANDOFF" + NL + "QUESTION: Does a float product stay a float"
                " when mul returns it?" + NL + "RECOMMEND: keep it" + NL
                + "END HANDOFF" + NL)
SENT_BACK_ASKS = ("HANDOFF" + NL + "QUESTION: Should mul round 2.5 times 2 to"
                  " an int?" + NL + "RECOMMEND: no" + NL + "END HANDOFF" + NL)


BROKEN = tl.BEFORE + NL + NL + "def mul(a, b):" + NL + "    return a + b" + NL


LEAD_PASSES = "ESCALATE: whether mul rounds is the operator's call" + NL


def lead_decides(tmp_path, monkeypatch, worker_says,
                 worker_writes=(("", ""), ("calc.py", tl.AFTER)),
                 lead_says=(tl.DECIDED,)):
    answers = {"planner.md": [tl.PLAN] + list(lead_says),
               "tester.md": [tl.TESTER], "worker.md": list(worker_says),
               "reviewer.md": [tl.OK], "reviewer-runs.md": [tl.OK]}
    writes = {"tester.md": [("tests/test_mul.py", tl.TEST)],
              "worker.md": list(worker_writes)}
    return tl.run_it(tmp_path, monkeypatch, "build-feature", answers, writes)


def test_a_question_the_runs_lead_decided_is_printed_decided_with_its_rung(
        tmp_path, monkeypatch):
    asked, _, code, folder, _ = lead_decides(
        tmp_path, monkeypatch, [ASKS_ON_CODE + QUESTION_TOO, tl.WORKER])
    assert code == stops.EXIT_OK
    assert asked.count("planner.md") == 2
    decision = decision_of(folder)
    assert ("- decided by the lead: should mul keep a float product as it is?"
            " This turns on calc.py:2") in decision
    assert ("  rung: worker.md asked, then the lead, planner.md, decided it"
            in decision)
    assert any("Does a float product stay a float" in l for l in decision)
    said = handoff(folder)
    assert "Does a float product stay a float when mul returns it? - answered" \
        not in said


OTHER_Q = ("HANDOFF" + NL + "QUESTION: Should the error for a bad flag go to"
           " stderr as one line? It turns on calc.py:1" + NL
           + "RECOMMEND: yes" + NL + "END HANDOFF" + NL)


def test_an_unrelated_question_of_the_asking_pass_stays_open(tmp_path,
                                                            monkeypatch):
    asked, _, code, folder, _ = lead_decides(
        tmp_path, monkeypatch, [ASKS_ON_CODE + OTHER_Q, tl.WORKER])
    assert code == stops.EXIT_OK
    decision = decision_of(folder)
    assert any("bad flag go to stderr" in l for l in decision), decision
    assert "bad flag go to stderr as one line? It turns on calc.py:1 -" \
        " answered" not in handoff(folder)


@pytest.mark.parametrize("earlier, words", [
    (SENT_BACK_ASKS, "Should mul round 2.5 times 2 to an int?"),
    (OTHER_Q, "Should the error for a bad flag go to stderr as one line? It"
     " turns on calc.py:1")], ids=["a re-ask", "another question"])
def test_a_sent_back_pass_s_question_is_said_earlier_never_answered(
        tmp_path, monkeypatch, earlier, words):
    asked, _, code, folder, _ = lead_decides(
        tmp_path, monkeypatch, [tl.WORKER + earlier, ASKS_ON_CODE, tl.WORKER],
        [("calc.py", BROKEN), ("", ""), ("calc.py", tl.AFTER)])
    assert code == stops.EXIT_OK
    assert asked.count("worker.md") == 3
    said = handoff(folder).split(NL)
    assert words + " - answered" not in NL.join(said)
    at = said.index(summary.SUPERSEDED)
    assert "- worker: " + words in said[at + 1:]
    assert not any(words in l for l in decision_of(folder))


def test_a_question_of_a_pass_the_lead_did_not_decide_stays_open(
        tmp_path, monkeypatch):
    asked, _, code, folder, _ = lead_decides(
        tmp_path, monkeypatch,
        [ASKS_ON_CODE, tl.WORKER + SENT_BACK_ASKS],
        [("", ""), ("calc.py", tl.AFTER)], (tl.DECIDED, LEAD_PASSES))
    assert code == stops.EXIT_OK
    assert "- Should mul round 2.5 times 2 to an int?" in decision_of(folder)


def past_pass(*found):
    p = a_pass("planner.md")
    p["facts"] = {"past_end": list(found)}
    return p


CLI_PAST = {"cite": "gradebook/cli.py:143", "lines": 112, "changed": False}


@pytest.mark.parametrize("text, marked", [
    ("in `_stderr` (gradebook/cli.py:163) so", "in `_stderr` (gradebook/cli.py"
     ":163 (past the file's end: it has 112 lines)) so"),
    ("already at gradebook/cli.py:143?", "already at gradebook/cli.py:143"
     " (past the file's end: it has 112 lines)?"),
    ("lines gradebook/cli.py:100-120 here", "lines gradebook/cli.py:100-120"
     " (past the file's end: it has 112 lines) here"),
    ("at gradebook\\cli.py:150", "at gradebook\\cli.py:150 (past the file's"
     " end: it has 112 lines)"),
    ("at ./gradebook/cli.py:150", "at ./gradebook/cli.py:150 (past the"
     " file's end: it has 112 lines)"),
    ("at gradebook/cli.py:112 and gradebook/cli.py:1-112", None),
    ("at gradebook/inputs.py:500", None),
    ("at other/gradebook/cli.py:150", None),
    ("at gradebook/cli.py:150x", None),
    ("", None),
], ids=["in brackets", "before a question mark", "a range", "a Windows"
        " separator", "a leading ./", "within the file", "a file the check"
        " never read", "a longer path ending in it", "more of a name",
        "nothing"])
def test_a_cite_the_runs_past_end_check_read_past_the_file_is_marked(
        text, marked):
    counts = summary.past_counts([past_pass(CLI_PAST)])
    assert summary.past_marked(text, counts) == (text if marked is None
                                                 else marked)


def test_the_newest_count_of_a_file_is_the_one_read():
    newer = dict(CLI_PAST, cite="gradebook/cli.py:1-200", lines=150)
    counts = summary.past_counts([past_pass(CLI_PAST), past_pass(newer),
                                  past_pass("not a finding")])
    assert counts == {"gradebook/cli.py": 150}
    assert summary.past_counts([a_pass("planner.md")]) == {}


def test_a_decided_item_s_past_end_cite_is_marked_on_the_head(tmp_path,
                                                              monkeypatch):
    from agentweft.orchestrate.decisions import Decision
    import datetime

    when = datetime.datetime(2026, 11, 30, 12, 13)
    body = ("asked by planner.md in f-1:" + NL + NL + "NEEDS: may mul stay as"
            " it is at calc.py:40?" + NL + "\n\ndecided:\n\nDECIDED: keep it"
            " at calc.py:40" + NL + "why: the spec says so" + NL
            + "\n\ndecided by planner.md, the flow's lead, before the operator"
            " was asked")
    d = Decision("planner.md decided for planner.md: keep it at calc.py:40",
                 body, when)
    past = past_pass({"cite": "calc.py:40", "lines": 9, "changed": False})
    lines = summary.build("f-1", "build-feature", "", [past],
                          LEFT_AS_FOUND, [d], "")
    decision = "\n".join(lines).split("## the one decision\n")[1].split(
        "\n## ")[0]
    assert ("keep it at calc.py:40 (past the file's end: it has 9 lines)"
            in decision)
    assert ("- on record: 2026-11-30 12:13 planner.md decided for planner.md:"
            " keep it at calc.py:40 (past the file's end: it has 9 lines)"
            in lines)


LEFT_AS_FOUND = {"git": True, "files": [["other.py", 1, 0, ""]], "commits": []}


def a_decision(body_run, when_day=30):
    from agentweft.orchestrate.decisions import Decision
    import datetime

    body = ("asked by planner.md in " + body_run + ":" + NL + NL + "NEEDS: may"
            " mul stay as it is at calc.py:40?" + NL + "\n\ndecided:\n\n"
            "DECIDED: keep it at calc.py:40" + NL + "why: the spec says so" + NL
            + "\n\ndecided by planner.md, the flow's lead, before the operator"
            " was asked")
    return Decision("planner.md decided for planner.md: keep it at calc.py:40",
                    body, datetime.datetime(2026, 11, when_day, 12, 13))


def test_a_count_the_run_s_own_change_made_stale_marks_nothing():
    past = past_pass({"cite": "calc.py:40", "lines": 9, "changed": False})
    grown = {"git": True, "files": [["calc.py", 40, 0, ""]], "commits": []}
    assert summary.past_counts([past], grown) == {}
    assert summary.past_counts([past], {"git": False}) == {}
    lines = summary.build("f-1", "build-feature", "", [past], grown,
                          [a_decision("f-1")], "")
    assert not any("past the file's end" in l for l in lines)


def test_a_ruling_of_another_run_is_never_marked_by_this_run_s_count():
    past = past_pass({"cite": "calc.py:40", "lines": 9, "changed": False})
    lines = summary.build("f-1", "build-feature", "", [past], LEFT_AS_FOUND,
                          [a_decision("f-0", 29)], "")
    [kept] = [l for l in lines if l.startswith("- on record: ")]
    assert "past the file's end" not in kept


def test_the_also_fixed_lines_are_never_cut_to_fit_the_head():
    long = ("TASK.md:11 already broken at gradebook/cli.py:73, red on the"
            " start commit (assertion), green on the code as the run leaves"
            " it, shown by tests/test_delimiter.py::test_curve_error_is_one"
            "_line (runner)")
    fixed = [long + " " + str(n) for n in range(8)]
    why = [("worker did:", ["word " * 80] * 12), (front.ALSO_FIXED, fixed)]
    view = front.view(["# f f-1: done", ""], [], why, [], [], spans=set())
    at = view.index(front.ALSO_FIXED)
    assert view[at + 1:at + 9] == ["- " + f for f in fixed]
    assert view[-1] == "(+11 " + front.MORE + ": 11 of what a step did)"


def test_a_step_raised_question_with_no_recommendation_says_so_as_before():
    c = {"rec": "", "options": [], "roles": ["worker"], "size": ""}
    assert front.recommended(c) == ("recommendation: none given by a step that"
                                    " raised it")
