"""a test's outcome is read from the results file alone.

a test's own print never moves another test's state; `-x` or `--maxfail` in
the place's options never cuts the runner's own run; a place that turns its
junit plugin off could not run, with the cause named; a test the change
makes skip is named as skipped, observed only; a test the place marks to
fail that passes is a pass. the red-first batch places a case with one function, so a
parameter id holding `::` is settled by the batch.
"""
import os
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import starttests
from agentweft.runner import stops

from test_red_order import a_flow
from test_result_reader import BREAKS, a_folder, a_place, git
from test_start_tests import GIVEN, TESTER, TESTER_SAID, WORKER, ROSTER
from test_start_tests import folders, read, running

NL = chr(10)
FILE = "tests/test_report.py"
HEADER = "=" * 10 + " short test summary info " + "=" * 10


def printing(names):
    """-> a start test file whose passing `test_empty` prints a summary
    header and a line naming each of `names` as XPASS."""
    lines = ["from report import report", "", "",
             "def test_alphabetical():",
             "    assert report(['b', 'a']) == ['a', 'b']", "", "",
             "def test_empty():",
             "    print(" + repr(HEADER) + ")"]
    lines += ["    print(" + repr("XPASS " + n) + ")" for n in names]
    lines += ["    assert report([]) == []", ""]
    return NL.join(lines)


def test_a_print_naming_another_test_does_not_move_its_state(tmp_path):
    there = a_folder(tmp_path, {
        "report.py": "def report(names):" + NL + "    return sorted(names)"
        + NL, FILE: printing([FILE + "::test_alphabetical"])})
    found, why = starttests.run_tests(starttests.base_of(None), [FILE], there,
                                      120)
    assert why == ""
    assert found[FILE + "::test_alphabetical"][0] == "PASSED"
    assert found[FILE + "::test_empty"][0] == "PASSED"


def test_a_start_test_another_test_names_in_a_print_still_stops_the_run(
        tmp_path, monkeypatch):
    place = a_place(tmp_path / "repo", printing([FILE + "::test_alphabetical"]))
    a_flow(tmp_path, "build", TESTER + WORKER)
    code, called = running(tmp_path, monkeypatch, place, BREAKS, False)
    assert called == ["tester.md", "worker.md"]
    assert code == stops.exit_code(stops.CONFLICT), read(
        folders()[-1] / "gates.md")
    assert FILE + "::test_alphabetical was green when the run started and is" \
        " red now" in read(folders()[-1] / "why.md")


CUT = ("from report import report" + NL + NL + NL
       + "def test_inherited():" + NL + "    assert report(['a']) == []" + NL
       + NL + NL + "def test_alphabetical():" + NL
       + "    assert report(['b', 'a']) == ['a', 'b']" + NL + NL + NL
       + "def test_empty():" + NL + "    assert report([]) == []" + NL)


@pytest.mark.parametrize("how", ["ini", "env"])
def test_a_place_that_stops_at_the_first_failure_is_read_whole(
        tmp_path, monkeypatch, how):
    files = {"report.py": "def report(names):" + NL
             + "    return sorted(names)" + NL, FILE: CUT}
    if how == "ini":
        files["pytest.ini"] = "[pytest]" + NL + "addopts = -x" + NL
    else:
        monkeypatch.setenv("PYTEST_ADDOPTS", "--maxfail=1")
    there = a_folder(tmp_path, files)
    found, why = starttests.run_tests(starttests.base_of(None), [FILE], there,
                                      120)
    assert why == ""
    assert dict((t, s) for t, (s, _) in found.items()) == {
        FILE + "::test_inherited": "FAILED",
        FILE + "::test_alphabetical": "PASSED",
        FILE + "::test_empty": "PASSED"}


def test_a_change_after_an_inherited_red_in_a_place_with_x_stops_the_run(
        tmp_path, monkeypatch):
    place = a_place(tmp_path / "repo", CUT)
    (place / "pytest.ini").write_text("[pytest]" + NL + "addopts = -x" + NL,
                                      encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-qm", "x")
    a_flow(tmp_path, "build", TESTER + WORKER)
    code, called = running(tmp_path, monkeypatch, place, BREAKS, False)
    assert called == ["tester.md", "worker.md"]
    assert code == stops.exit_code(stops.CONFLICT), read(
        folders()[-1] / "gates.md")
    why = read(folders()[-1] / "why.md")
    assert FILE + "::test_alphabetical was green when the run started" in why
    assert "test_inherited was green" not in why


def test_the_runner_writes_its_own_results_file_whatever_the_place_says(
        tmp_path, monkeypatch):
    monkeypatch.setenv("PYTEST_ADDOPTS", "--junitxml=" + str(
        tmp_path / "elsewhere.xml"))
    there = a_folder(tmp_path, {
        "report.py": "def report(names):" + NL + "    return sorted(names)"
        + NL, FILE: CUT})
    found, why = starttests.run_tests(starttests.base_of(None), [FILE], there,
                                      120)
    assert why == ""
    assert len(found) == 3


SPACED = ("import pytest" + NL + NL + "from report import report" + NL + NL
          + NL + "@pytest.mark.parametrize('names', [['b', 'a']], ids=["
          + repr("two names") + "])" + NL + "def test_alphabetical(names):"
          + NL + "    assert report(names) == sorted(names)" + NL)


def test_a_place_that_turns_junit_off_could_not_run_and_says_why(
        tmp_path, monkeypatch):
    place = a_place(tmp_path / "repo", SPACED)
    (place / "pytest.ini").write_text(
        "[pytest]" + NL + "addopts = -p no:junitxml" + NL, encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-qm", "off")
    a_flow(tmp_path, "build", TESTER + WORKER)
    code, called = running(tmp_path, monkeypatch, place, BREAKS, False)
    assert called[:2] == ["tester.md", "worker.md"]
    gates = read(folders()[-1] / "gates.md")
    assert code != 0, gates
    assert "FAIL start-tests - pytest exited 1 and left no results file" \
        in gates
    assert "; the place turns its junit plugin off (-p no:junitxml): take" \
        " that out of its pytest options to run here" in gates


def test_a_run_with_no_results_file_and_junit_on_names_no_cause(tmp_path):
    there = a_folder(tmp_path, {
        "tests/test_gone.py": ("import os" + NL + NL + NL + "def test_out():"
                               + NL + "    os._exit(0)" + NL)})
    found, why = starttests.run_tests(starttests.base_of(None),
                                      ["tests/test_gone.py"], there, 120)
    assert found is None
    assert why.startswith("pytest exited 0 and left no results file")
    assert "junit" not in why


FLAGGED = ("import pytest" + NL + NL + "import report" + NL + NL + NL
           + "def test_flag():" + NL
           + "    if not getattr(report, 'FLAG', False):" + NL
           + "        pytest.skip('the flag is off')" + NL
           + "    assert report.report(['a']) == ['a']" + NL)


def test_a_start_test_the_change_makes_skip_is_named_and_observed_only(
        tmp_path, monkeypatch):
    place = a_place(tmp_path / "repo", FLAGGED)
    (place / "report.py").write_text(
        "FLAG = True" + NL + NL + NL + "def report(names):" + NL
        + "    return sorted(names)" + NL, encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-qm", "flag")
    a_flow(tmp_path, "build", TESTER + WORKER)
    does = {"tester.md": ({"tests/test_roster.py": ROSTER}, TESTER_SAID),
            "worker.md": ({"report.py": GIVEN}, "- report.py: the order given"
                          + NL)}
    code, _ = running(tmp_path, monkeypatch, place, does, False)
    gates = read(folders()[-1] / "gates.md")
    assert code == 0, gates
    said = FILE + "::test_flag was green when the run started and is red" \
        " now: it is skipped against the product as it is now: the flag is" \
        " off"
    assert "PASS start-tests - observed only, the outcome is not changed for" \
        " it: " + said in gates
    assert "start-tests: " + said in read(folders()[-1] / "handoff.md")


MARKED = "@pytest.mark." + "xfa" + "il"


def test_a_marked_test_that_passes_is_a_pass_and_a_strict_one_a_failure(
        tmp_path):
    there = a_folder(tmp_path, {FILE: NL.join([
        "import pytest", "", "",
        MARKED + "(strict=False)", "def test_loose():", "    assert True", "",
        "",
        MARKED + "(strict=True)", "def test_strict():", "    assert True", "",
        "",
        MARKED, "def test_fails():", "    assert False", ""])})
    found, why = starttests.run_tests(starttests.base_of(None), [FILE], there,
                                      120)
    assert why == ""
    assert dict((t, s) for t, (s, _) in found.items()) == {
        FILE + "::test_loose": "PASSED", FILE + "::test_strict": "FAILED",
        FILE + "::test_fails": "XFAIL"}


def test_a_parameter_id_holding_colons_is_placed_whole(tmp_path):
    from agentweft.guardrails import testread

    there = a_folder(tmp_path, {FILE: NL.join([
        "import pytest", "", "",
        "@pytest.mark.parametrize('v', [1, 2], ids=['a::b', 'c'])",
        "def test_m(v):", "    assert v == 2", ""])})
    found, why = starttests.run_tests(starttests.base_of(None), [FILE], there,
                                      120)
    assert why == ""
    assert found == {FILE + "::test_m[a::b]": ("FAILED", "assert 1 == 2"),
                     FILE + "::test_m[c]": ("PASSED", "")}
    ran, broken = testread.of(dict(
        (t, testread.Case(s, "call", w, "")) for t, (s, w) in found.items()),
        FILE + "::test_m[a::b]")
    assert [c.state for c in ran] == ["FAILED"] and broken is None
    ran, _ = testread.of(dict(
        (t, testread.Case(s, "call", w, "")) for t, (s, w) in found.items()),
        FILE.replace("/", os.sep) + "::test_m")
    assert sorted(c.state for c in ran) == ["FAILED", "PASSED"]
