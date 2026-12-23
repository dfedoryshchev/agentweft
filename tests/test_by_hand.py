"""a run that fixed something says how to see the fix by hand.

the section is read from the run's red proof and the gates that ran the
tests, never from a step's words: the test ids and the exact command the
gate ran. a run with no red proof, or one that stopped, has none.
"""
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import stops, summary

from test_red_order import (FIXED, NL, RED_GATE, RED_TEST, TESTER,
                            TESTER_SAID, WORKER, a_flow, a_repo, folders,
                            read, running)

RED_FIRST = RED_GATE.replace("red-test", "red-first").replace(
    "        red: true" + NL, "")
SHIPPED_RED_FIRST = (
    "    gates:" + NL + "      - gate: red-first" + NL
    + "        command: [\"python\", \"-m\", \"pytest\", \"-q\", \"-p\","
    " \"no:cacheprovider\", \"--junitxml={results}\", \"{test}\"]" + NL
    + "        results: junit" + NL)
HEAD = "## see the fix by hand"


def section(text):
    if HEAD not in text:
        return ""
    return text.split(HEAD + "\n", 1)[1].split("\n## ", 1)[0]


def start_of(place):
    return subprocess.run(["git", "-C", str(place), "rev-parse", "HEAD"],
                          capture_output=True, text=True,
                          check=True).stdout.strip()


def test_a_fix_shown_by_the_red_first_replay_names_each_test_and_command(
        tmp_path, monkeypatch):
    place = a_repo(tmp_path / "repo")
    start = start_of(place)
    a_flow(tmp_path, "build", TESTER + WORKER + RED_FIRST)
    code, called = running(tmp_path, monkeypatch, place, "build", {
        "tester.md": ({"tests/test_calc.py": RED_TEST}, TESTER_SAID),
        "worker.md": ({"calc.py": FIXED}, "done")})
    assert code == stops.EXIT_OK
    said = section(read(folders()[-1] / "handoff.md"))
    assert ("- red without the fix and green with it, as the red-first gate"
            " on worker.md ran them:") in said
    assert "    python -m pytest -q tests/test_calc.py::test_add" in said
    assert ("- without the fix: the run started at " + start[:7]
            + "; the same command there, with tests/test_calc.py as it is"
            " now, fails") in said


def test_the_shipped_red_first_command_is_shown_as_it_runs_by_hand(
        tmp_path, monkeypatch):
    place = a_repo(tmp_path / "repo")
    a_flow(tmp_path, "build", TESTER + WORKER + SHIPPED_RED_FIRST)
    code, _ = running(tmp_path, monkeypatch, place, "build", {
        "tester.md": ({"tests/test_calc.py": RED_TEST}, TESTER_SAID),
        "worker.md": ({"calc.py": FIXED}, "done")})
    assert code == stops.EXIT_OK
    said = section(read(folders()[-1] / "handoff.md"))
    assert ("    python -m pytest -q -p no:cacheprovider"
            " tests/test_calc.py::test_add") in said
    assert "{results}" not in said
    assert "junitxml" not in said


def test_a_results_flag_and_its_own_value_are_both_dropped():
    cmd = "pytest -q --junitxml {results} {test}"
    assert summary.shown(cmd, "t.py::a", nt=False) == "pytest -q t.py::a"
    assert summary.shown(cmd, "t.py::a", nt=True) == "pytest -q t.py::a"


def test_a_test_id_is_quoted_the_way_the_shell_it_runs_in_reads():
    cmd = "pytest -q {test}"
    odd = "t.py::test_x[a b]"
    assert summary.shown(cmd, odd, nt=False) == "pytest -q 't.py::test_x[a b]'"
    assert summary.shown(cmd, odd, nt=True) == 'pytest -q "t.py::test_x[a b]"'
    assert summary.shown(cmd, "t.py::test_x[1]", nt=True) == \
        "pytest -q t.py::test_x[1]"


def test_a_fix_shown_by_the_red_test_alone_names_the_command_that_ran_red(
        tmp_path, monkeypatch):
    place = a_repo(tmp_path / "repo")
    a_flow(tmp_path, "build", TESTER + WORKER)
    code, _ = running(tmp_path, monkeypatch, place, "build", {
        "tester.md": ({"tests/test_calc.py": RED_TEST}, TESTER_SAID),
        "worker.md": ({"calc.py": FIXED}, "done")})
    assert code == stops.EXIT_OK
    said = section(read(folders()[-1] / "handoff.md"))
    assert ("- red before the fix, as the red-test gate on tester.md ran"
            " it:") in said
    assert "    python -m pytest -q tests/test_calc.py" in said


SWAPPED = "tests/test_ready.py"
READY_TEST = ("def test_ready():" + NL + "    from calc import READY" + NL
              + "    assert READY" + NL)


def removing(tmp_path, monkeypatch, gates, writes, said=TESTER_SAID,
             now=None):
    """a run whose worker leaves tests/test_calc.py holding `now`, or takes
    it out for None. -> (the section, the start commit)."""
    place = a_repo(tmp_path / "repo")
    start = start_of(place)
    a_flow(tmp_path, "build", TESTER + WORKER + gates)

    class Then(dict):
        def items(self):
            path = place / "tests" / "test_calc.py"
            if now is None:
                path.unlink()
            else:
                path.write_text(now, encoding="utf-8")
            return super().items()

    code, _ = running(tmp_path, monkeypatch, place, "build", {
        "tester.md": ({"tests/test_calc.py": RED_TEST}, said),
        "worker.md": (Then(writes), "done")})
    assert code == stops.EXIT_OK
    return section(read(folders()[-1] / "handoff.md")), start[:7]


def test_a_proved_file_that_is_gone_is_never_said_to_be_as_it_is_now(
        tmp_path, monkeypatch):
    said, start = removing(tmp_path, monkeypatch, RED_FIRST, {
        "calc.py": FIXED + "READY = True" + NL, SWAPPED: READY_TEST})
    assert "    python -m pytest -q " + SWAPPED + "::test_ready" in said
    assert ("- without the fix: the run started at " + start + "; the same"
            " command there, with " + SWAPPED + " as it is now, fails;"
            " tests/test_calc.py, which the red proof was shown on, is gone"
            " from the place") in said
    assert "with tests/test_calc.py as it is now" not in said


def test_a_command_whose_only_test_file_is_gone_is_said_to_run_nothing(
        tmp_path, monkeypatch):
    said, start = removing(tmp_path, monkeypatch, "", {"calc.py": FIXED})
    assert ("- without the fix: the run started at " + start + ";"
            " tests/test_calc.py, which the command names, is gone from the"
            " place, so the command has no test to run there") in said
    assert "now, fails" not in said


def test_a_command_whose_test_is_gone_from_its_file_is_said_to_run_nothing(
        tmp_path, monkeypatch):
    said, start = removing(
        tmp_path, monkeypatch, "", {"calc.py": FIXED},
        said="FAILS: x" + NL + "TEST: tests/test_calc.py::test_add" + NL,
        now="def test_other():" + NL + "    assert True" + NL)
    assert ("; tests/test_calc.py::test_add, which the command names, is gone"
            " from the place, so the command has no test to run there") in said
    assert "now, fails" not in said


@pytest.mark.parametrize("said", [
    TESTER_SAID, "FAILS: x" + NL + "TEST: tests/test_calc.py::test_add" + NL],
    ids=["the whole file", "one test"])
@pytest.mark.parametrize("off", [
    "test_add = None", "test_add = lambda: None", "test_add.__test__ = False"])
def test_a_test_switched_off_in_its_file_is_never_said_to_fail(
        tmp_path, monkeypatch, off, said):
    lines, start = removing(tmp_path, monkeypatch, "", {"calc.py": FIXED},
                            said=said, now=RED_TEST + NL + NL + off + NL)
    assert ("- without the fix: the run started at " + start + ";"
            " tests/test_calc.py::test_add no longer runs, though its code is"
            " in its file, so the command there does not show it red") in lines
    assert "now, fails" not in lines
    assert "gone from the place" not in lines


def test_a_run_with_no_red_proof_has_no_section(tmp_path, monkeypatch):
    place = a_repo(tmp_path / "repo")
    a_flow(tmp_path, "build", WORKER)
    code, _ = running(tmp_path, monkeypatch, place, "build",
                      {"worker.md": ({"calc.py": FIXED}, "done")},
                      "--skip-tests", "hotfix")
    assert code == stops.EXIT_OK
    assert HEAD not in read(folders()[-1] / "handoff.md")


def test_a_run_that_stopped_has_no_section(tmp_path, monkeypatch):
    place = a_repo(tmp_path / "repo")
    a_flow(tmp_path, "build", TESTER + WORKER + RED_FIRST)
    code, _ = running(tmp_path, monkeypatch, place, "build", {
        "tester.md": ({"tests/test_calc.py": RED_TEST}, TESTER_SAID),
        "worker.md": ({}, "done")})
    assert code != stops.EXIT_OK
    assert HEAD not in read(folders()[-1] / "handoff.md")
