"""a sibling mark is shown fixed by the red-first record of its test.

once a test writer has proved a mark's sibling test red on the start commit
(`sibling-red`), the red-first gate of the step that writes the code runs that
test red without the fix and green with it. the runner keeps that record on
the mark, with what decides how the test runs (every file of the test tree
as bytes, and the conftest and pytest.ini files over it) and the product
files, as the gate ran them. at the end of the run the mark is shown fixed by
that record when the test tree and the product are still as the gate ran
them: no test runs, and the runner's `already-broken` line says where it was
read off. any test-tree change after the record, a case added beside the
test too, voids it: the test is run again and the line says so; when that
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
    ab.old_route(monkeypatch)
    return tl.run_it(tmp_path, monkeypatch, "build-feature", answers, writes)


def test_the_end_reads_the_red_first_record_and_runs_no_test(tmp_path,
                                                             monkeypatch):
    no_run_at_the_end(monkeypatch)
    asked, _, code, folder, _ = ab.run(tmp_path, monkeypatch)
    assert code == stops.EXIT_OK, ab.question(folder) \
        if (folder / "question.md").exists() else ""
    assert asked == ab.ALL + [tl.ACCEPT, tl.RETRO]
    said = runner_gates(folder)
    assert "PASS already-broken - " + ab.SIBLING_ID + " red on the start" \
        " commit (assertion), green on the code as the run leaves it:" \
        " TASK.md:3 already broken at calc.py:2" in said
    assert "read off the red-first gate of worker.md" in said
    assert ab.beside_first(folder).startswith(
        "- runner: TASK.md:3 already broken at calc.py:2, red on the start"
        " commit (assertion), green on the code as the run leaves it")


def test_a_case_added_beside_the_sibling_test_runs_it_again_at_the_end(
        tmp_path, monkeypatch):
    asked, _, code, folder, _ = routed(
        tmp_path, monkeypatch, ab.with_sibling("add(2, 1) == 3"))
    assert code == stops.EXIT_OK
    assert asked == ["planner.md", "tester.md", "worker.md", "reviewer.md",
                     "tester.md", "reviewer-runs.md", tl.ACCEPT, tl.RETRO]
    said = runner_gates(folder)
    assert "read off the red-first gate" not in said
    assert "PASS already-broken - " + ab.SIBLING_ID + " red on the start" \
        " commit (assertion)" in said
    assert "run again at the end: the test as the run leaves it" in said
    assert "would stop the run" not in said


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


def judged_after(tmp_path, files, then):
    """-> (the fingerprint of the sibling test over `files`, the one after
    `then` is written over them)."""
    import subprocess
    from agentweft.guardrails import snapshot

    place = tmp_path / "place"
    for rel, text in files.items():
        (place / rel).parent.mkdir(parents=True, exist_ok=True)
        (place / rel).write_text(text, encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(place)], check=True)
    before = asking.judged(snapshot.take(place), ab.SIBLING_ID)
    for rel, text in then.items():
        (place / rel).write_text(text, encoding="utf-8")
    return before, asking.judged(snapshot.take(place), ab.SIBLING_ID)


SIBLING_WITH = ("import pytest" + NL + NL + NL + "@pytest.fixture" + NL
                + "def test_input():" + NL + "    return {}" + NL + NL + NL
                + "def test_add_sibling(test_input):" + NL
                + "    from helpers import shows" + NL
                + "    assert shows(test_input)" + NL)
OTHER_TEST = NL + NL + "def test_other():" + NL + "    assert 1" + NL


def test_a_fixture_named_like_a_test_is_part_of_what_decides_the_sibling(
        tmp_path):
    before, after = judged_after(
        tmp_path, {"tests/test_mul.py": SIBLING_WITH,
                   "tests/helpers.py": "def shows(v):" + NL + "    return 1"
                   + NL},
        {"tests/test_mul.py": SIBLING_WITH.replace("return {}",
                                                   "return {'a': 1}")})
    assert before and after and before != after


def test_a_helper_in_the_test_tree_is_part_of_what_decides_the_sibling(
        tmp_path):
    before, after = judged_after(
        tmp_path, {"tests/test_mul.py": SIBLING_WITH,
                   "tests/helpers.py": "def shows(v):" + NL + "    return v"
                   + NL},
        {"tests/helpers.py": "def shows(v):" + NL + "    return True" + NL})
    assert before and after and before != after


def test_another_test_added_beside_the_sibling_moves_its_fingerprint(
        tmp_path):
    before, after = judged_after(
        tmp_path, {"tests/test_mul.py": SIBLING_WITH,
                   "tests/helpers.py": "def shows(v):" + NL + "    return v"
                   + NL},
        {"tests/test_mul.py": SIBLING_WITH + OTHER_TEST})
    assert before and after and before != after


def helped(sibling_says):
    """-> a tester write that puts tests/helpers.py, whose `shows` returns
    `sibling_says`, beside the sibling test that asks it."""
    def write(project):
        (project / "tests" / "helpers.py").write_text(
            "def shows(v):" + NL + "    return " + sibling_says + NL,
            encoding="utf-8")
        return ab.with_sibling("__import__('helpers').shows(add(2, 1))")
    return write


def test_a_helper_changed_after_the_record_sends_the_mark_to_the_check_again(
        tmp_path, monkeypatch):
    answers = {"planner.md": [ab.PLAN],
               "tester.md": [tl.TESTER + "SIBLING TEST: " + ab.SIBLING_ID
                             + NL, CASE_SAID],
               "worker.md": [tl.WORKER], "reviewer.md": [ROUTED],
               "reviewer-runs.md": [tl.OK]}
    writes = {"tester.md": [("tests/test_mul.py", helped("v == 3")),
                            ("tests/test_mul.py", lambda project: helped(
                                "True")(project) + CASE)],
              "worker.md": [("calc.py", ab.FIXED)]}
    ab.old_route(monkeypatch)
    monkeypatch.setattr(tl, "BEFORE", ab.BROKEN)
    asked, _, code, folder, _ = tl.run_it(tmp_path, monkeypatch,
                                          "build-feature", answers, writes)
    assert code == stops.EXIT_OK
    said = runner_gates(folder)
    assert "read off the red-first gate" not in said, said
    assert "would stop the run, observed only: the runner could not show" \
        " TASK.md:3 already broken at calc.py:2 fixed" in said


def test_an_observed_line_is_printed_under_its_own_label():
    groups = [(None, []), (front.WOULD_STOP, ["red-first saw it"]),
              (front.LOST_SEEN, ["a lost test",
                                 front.Observed("the runner saw it",
                                                front.WOULD_STOP)])]
    assert front.observed(groups) == [
        (None, []), (front.WOULD_STOP, ["red-first saw it",
                                        "the runner saw it"]),
        (front.LOST_SEEN, ["a lost test"])]
