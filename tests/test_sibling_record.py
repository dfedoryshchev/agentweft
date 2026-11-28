"""a sibling mark is shown fixed by the red-first record of its test.

once a test writer has proved a mark's sibling test red on the start commit
(`sibling-red`), the red-first gate of the step that writes the code runs that
test red without the fix and green with it. the runner keeps that record on
the mark, with what decides how the test runs (its file as code with every
other test left out, and the conftest files over it) and the product files,
as the gate ran them. at the end of the run the mark is shown fixed by that
record when the test and the product are still as the gate ran them: no test
runs, and the runner's `already-broken` line says where it was read off. a
case added beside the test keeps the record. with no such record (the test
changed after it, or no red-first gate ran) the test is run again; when that
check cannot show the mark fixed, it is observed only: the head lists it
under not done as what would stop the run, and the outcome, the journal word
and the exit stay as they are.
"""
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import asking, front, stops

import test_already_broken as ab
import test_lead as tl

NL = chr(10)
ROUTED = ("VERDICT: ok" + NL + NL + tl.WORKER + "WOULD PASS: mul that drops"
          " the sign" + NL + "CATCH: mul(-2, 3) is -6" + NL)
CASE = (NL + NL + "def test_mul_keeps_the_sign():" + NL
        + "    from calc import mul" + NL + NL
        + "    assert mul(-2, 3) == -6" + NL)
CASE_SAID = ("FAILS: ImportError: cannot import name 'mul' from 'calc'" + NL
             + "TEST: tests/test_mul.py::test_mul_keeps_the_sign" + NL)


def no_run_at_the_end(monkeypatch):
    def refused(*args, **kwargs):
        raise AssertionError("the end ran the sibling test again")
    monkeypatch.setattr(asking, "sibling_red", refused)
    monkeypatch.setattr(asking, "green_now", refused)


def runner_gates(folder):
    gates = (folder / "gates.md").read_text(encoding="utf-8")
    return gates.split("## runner")[1] if "## runner" in gates else ""


def routed(tmp_path, monkeypatch, second):
    """-> ab.run's result, the reviewer sending a case back to the tester,
    whose second go writes the sibling test as `second` and the case."""
    answers = {"planner.md": [ab.PLAN],
               "tester.md": [tl.TESTER + "SIBLING TEST: " + ab.SIBLING_ID
                             + NL, CASE_SAID],
               "worker.md": [tl.WORKER], "reviewer.md": [ROUTED],
               "reviewer-runs.md": [tl.OK]}
    writes = {"tester.md": [("tests/test_mul.py", ab.with_sibling(
        "add(2, 1) == 3")), ("tests/test_mul.py", second + CASE)],
              "worker.md": [("calc.py", ab.FIXED)]}
    monkeypatch.setattr(tl, "BEFORE", ab.BROKEN)
    return tl.run_it(tmp_path, monkeypatch, "build-feature", answers, writes)


def test_the_end_reads_the_red_first_record_and_runs_no_test(tmp_path,
                                                             monkeypatch):
    no_run_at_the_end(monkeypatch)
    asked, _, code, folder, _ = ab.run(tmp_path, monkeypatch)
    assert code == stops.EXIT_OK, ab.question(folder) \
        if (folder / "question.md").exists() else ""
    assert asked == ab.ALL + [tl.RETRO]
    said = runner_gates(folder)
    assert "PASS already-broken - " + ab.SIBLING_ID + " red on the start" \
        " commit (assertion), green on the code as the run leaves it:" \
        " TASK.md:3 already broken at calc.py:2" in said
    assert "read off the red-first gate of worker.md" in said
    assert ab.beside_first(folder).startswith(
        "- runner: TASK.md:3 already broken at calc.py:2, red on the start"
        " commit (assertion), green on the code as the run leaves it")


def test_a_case_added_beside_the_sibling_test_keeps_its_record(tmp_path,
                                                               monkeypatch):
    no_run_at_the_end(monkeypatch)
    asked, _, code, folder, _ = routed(
        tmp_path, monkeypatch, ab.with_sibling("add(2, 1) == 3"))
    assert code == stops.EXIT_OK
    assert asked == ["planner.md", "tester.md", "worker.md", "reviewer.md",
                     "tester.md", "reviewer-runs.md", tl.RETRO]
    assert "read off the red-first gate of worker.md" in runner_gates(folder)


def test_a_sibling_test_changed_after_its_record_that_no_longer_shows_the_mark_is_observed(
        tmp_path, monkeypatch):
    asked, _, code, folder, _ = routed(
        tmp_path, monkeypatch, ab.with_sibling("add(0, 0) == 0"))
    assert code == stops.EXIT_OK
    assert not (folder / "question.md").exists()
    handoff = (folder / "handoff.md").read_text(encoding="utf-8").split(NL)
    assert handoff[0].partition(": ")[2].startswith("done"), handoff[0]
    seen = handoff.index(front.WOULD_STOP)
    assert handoff.index("## not done") < seen
    assert handoff[seen + 1] == (
        "- the runner could not show TASK.md:3 already broken at calc.py:2"
        " fixed: " + ab.SIBLING_ID + " passes on the code as the run found it")
    said = runner_gates(folder)
    assert "would stop the run, observed only: the runner could not show" \
        " TASK.md:3 already broken at calc.py:2 fixed" in said
    journal = (tmp_path / "runs" / "journal.md").read_text(encoding="utf-8")
    assert "  build-feature  ok" in journal


def test_an_observed_line_is_printed_under_its_own_label():
    groups = [(None, []), (front.WOULD_STOP, ["red-first saw it"]),
              (front.LOST_SEEN, ["a lost test",
                                 front.Observed("the runner saw it",
                                                front.WOULD_STOP)])]
    assert front.observed(groups) == [
        (None, []), (front.WOULD_STOP, ["red-first saw it",
                                        "the runner saw it"]),
        (front.LOST_SEEN, ["a lost test"])]
