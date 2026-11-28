"""a test's outcome is read from pytest's results file, by the id pytest gave it.

every runner-side run of tests (the start-tests replay, the suite baseline, the
finish check on a sibling test, the run of a reviewer's case) reads each
test's outcome from the junit file pytest writes, the file the red-first gate
reads, keyed by the test's id as pytest names it. an id may hold a space,
` - `, brackets, classes, non-ascii letters, an escaped newline, or run past a
thousand characters: each is read whole. what a red test said comes from its
line of pytest's summary, else from the results file. a run that leaves no
results file it can read, or that pytest ends with any exit but 0 or 1, could
not run: never a pass and never a test that is not there. a pytest that takes
no results file is read from its summary lines, as before, and the line says
so.
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import starttests
from agentweft.runner import stops

from test_red_order import a_flow
from test_start_tests import (GIVEN, ROSTER, SPEC, TESTER, TESTER_SAID,
                              WORKER, folders, read, running)

NL = chr(10)
SORTED = "def report(names):" + NL + "    return sorted(names)" + NL


def git(where, *args):
    return subprocess.run(["git", "-C", str(where)] + list(args),
                          capture_output=True, text=True, check=True).stdout


def a_place(where, start_test):
    where.mkdir(parents=True)
    git(where, "init", "-q")
    git(where, "config", "user.email", "t@t")
    git(where, "config", "user.name", "t")
    git(where, "config", "commit.gpgsign", "false")
    for rel, text in (("TASK.md", SPEC), ("report.py", SORTED),
                      ("conftest.py", ""), ("tests/test_report.py", start_test)):
        (where / rel).parent.mkdir(parents=True, exist_ok=True)
        (where / rel).write_text(text, encoding="utf-8")
    git(where, "add", ".")
    git(where, "commit", "-qm", "start")
    return where


def parametrized(case_id):
    return ("import pytest" + NL + NL + "from report import report" + NL + NL
            + NL + "@pytest.mark.parametrize('names', [['b', 'a']], ids=["
            + repr(case_id) + "])" + NL + "def test_alphabetical(names):" + NL
            + "    assert report(names) == sorted(names)" + NL + NL + NL
            + "def test_empty():" + NL + "    assert report([]) == []" + NL)


BREAKS = {"tester.md": ({"tests/test_roster.py": ROSTER}, TESTER_SAID),
          "worker.md": ({"report.py": GIVEN}, "- report.py: the order given"
                        + NL)}


def test_a_start_test_with_a_spaced_id_the_change_breaks_stops_the_run(
        tmp_path, monkeypatch):
    place = a_place(tmp_path / "repo", parametrized("two names"))
    a_flow(tmp_path, "build", TESTER + WORKER)
    code, called = running(tmp_path, monkeypatch, place, BREAKS, False)
    assert called == ["tester.md", "worker.md"]
    folder = folders()[-1]
    gates = read(folder / "gates.md")
    assert code == stops.exit_code(stops.CONFLICT), gates
    why = read(folder / "why.md")
    assert "tests/test_report.py::test_alphabetical[two names] was green" \
        " when the run started and is red now" in why
    assert "test_empty" not in why


def test_a_start_test_whose_id_holds_a_dash_is_named_whole(tmp_path,
                                                           monkeypatch):
    place = a_place(tmp_path / "repo", parametrized("b - a"))
    a_flow(tmp_path, "build", TESTER + WORKER)
    code, _ = running(tmp_path, monkeypatch, place, BREAKS, False)
    assert code == stops.exit_code(stops.CONFLICT)
    why = read(folders()[-1] / "why.md")
    assert "tests/test_report.py::test_alphabetical[b - a] was green when" \
        " the run started and is red now: AssertionError: assert ['b', 'a']" \
        " == ['a', 'b']" in why


def test_a_start_test_marked_to_fail_that_fails_now_does_not_stop_the_run(
        tmp_path, monkeypatch):
    place = a_place(tmp_path / "repo", (
        "import pytest" + NL + NL + "from report import report" + NL + NL + NL
        + MARKED + NL + "def test_sorted_maybe():" + NL
        + "    assert report(['b', 'a']) == ['a', 'b']" + NL + NL + NL
        + "def test_known():" + NL + "    assert report(['a']) == []" + NL))
    a_flow(tmp_path, "build", TESTER + WORKER)
    code, called = running(tmp_path, monkeypatch, place, BREAKS, False)
    assert called == ["tester.md", "worker.md"]
    gates = read(folders()[-1] / "gates.md")
    assert code == 0, gates
    assert "1 red, as they were at the start" in gates


LONG = "L" * 1100
# a marker to fail on a test of the synthetic place, built here so the
# suite's own sentinel against such markers does not read it as one of ours
MARKED = "@pytest.mark." + "xfa" + "il(strict=False)"
SHAPES = NL.join([
    "import pytest",
    "",
    "",
    "@pytest.mark.parametrize('v', [1, 2, 3, 4, 5, 6, 7], ids=[",
    "    'a b', 'x - y', 'br[a]', 'caf' + chr(0xE9), 'one' + chr(10) + 'two',",
    "    " + repr(LONG) + ", 'fails - here'])",
    "def test_p(v):",
    "    assert v != 7",
    "",
    "",
    "class TestBox:",
    "    def test_m(self):",
    "        assert True",
    "",
    "    class TestInner:",
    "        def test_n(self):",
    "            assert False, 'inner said no'",
    "",
    "",
    "def test_caf" + chr(0xE9) + "():",
    "    assert True",
    "",
    "",
    "@pytest.fixture",
    "def broken_after():",
    "    yield",
    "    raise RuntimeError('teardown broke')",
    "",
    "",
    "def test_fails_then_teardown(broken_after):",
    "    assert False, 'call broke'",
    "",
    "",
    "def test_passes_then_teardown(broken_after):",
    "    assert True",
    "",
    "",
    "def test_skipped():",
    "    pytest.skip('not here')",
    "",
    "",
    MARKED,
    "def test_passes_unexpectedly():",
    "    assert True",
    "",
    "",
    MARKED,
    "def test_fails_as_marked():",
    "    assert False",
    "",
    "",
    MARKED,
    "def test_marked_caf" + chr(0xE9) + "():",
    "    assert False",
    "",
    "",
    MARKED,
    "@pytest.mark.parametrize('v', ['a - b', 'c d'])",
    "def test_marked_p(v):",
    "    assert False",
    ""])
FILE = "tests/test_shapes.py"
WANT = {
    FILE + "::test_p[a b]": "PASSED",
    FILE + "::test_p[x - y]": "PASSED",
    FILE + "::test_p[br[a]]": "PASSED",
    FILE + "::test_p[caf\\xe9]": "PASSED",
    FILE + "::test_p[one\\ntwo]": "PASSED",
    FILE + "::test_p[" + LONG + "]": "PASSED",
    FILE + "::test_p[fails - here]": "FAILED",
    FILE + "::TestBox::test_m": "PASSED",
    FILE + "::TestBox::TestInner::test_n": "FAILED",
    FILE + "::test_caf" + chr(0xE9): "PASSED",
    FILE + "::test_fails_then_teardown": "FAILED",
    FILE + "::test_passes_then_teardown": "ERROR",
    FILE + "::test_passes_unexpectedly": "XPASS",
    FILE + "::test_fails_as_marked": "XFAIL",
    FILE + "::test_marked_caf" + chr(0xE9): "XFAIL",
    FILE + "::test_marked_p[a - b]": "XFAIL",
    FILE + "::test_marked_p[c d]": "XFAIL",
}


def a_folder(tmp_path, files):
    there = tmp_path / "place"
    for rel, text in files.items():
        (there / rel).parent.mkdir(parents=True, exist_ok=True)
        (there / rel).write_text(text, encoding="utf-8")
    return there


def test_every_shape_of_id_and_exit_is_read_to_the_id_pytest_gave(tmp_path):
    """the shape list of the result reader, held by one test."""
    base = starttests.base_of(None)
    there = a_folder(tmp_path, {
        FILE: SHAPES,
        "tests/test_green.py": "def test_ok():" + NL + "    assert True" + NL,
        "tests/test_stops.py": ("import pytest" + NL + NL + NL
                                + "def test_halt():" + NL
                                + "    pytest.exit('halted')" + NL),
        "tests/test_none.py": "x = 1" + NL})
    # exit 1, every shape, the file named with this system's separator
    found, why = starttests.run_tests(base, [FILE.replace("/", os.sep)],
                                      there, 120)
    assert why == ""
    assert dict((t, s) for t, (s, _) in found.items()) == WANT
    assert found[FILE + "::test_p[fails - here]"][1] == "assert 7 != 7"
    assert found[FILE + "::TestBox::TestInner::test_n"][1].startswith(
        "AssertionError: inner said no")
    # exit 0
    found, why = starttests.run_tests(base, ["tests/test_green.py"], there,
                                      120)
    assert (found, why) == ({"tests/test_green.py::test_ok": ("PASSED", "")},
                            "")
    # one id of a parametrized test, run alone
    one = FILE + "::test_p[x - y]"
    found, why = starttests.run_tests(base, [one], there, 120)
    assert (found, why) == ({one: ("PASSED", "")}, "")
    # exits 2, 4 and 5 could not run, whatever was read before the stop
    for files, code in ((["tests/test_green.py", "tests/test_stops.py"], 2),
                        (["tests/test_absent.py"], 4),
                        (["tests/test_none.py"], 5)):
        found, why = starttests.run_tests(base, files, there, 120)
        assert found is None, (code, found)
        assert why.startswith("pytest exited " + str(code)), why


def test_every_shape_is_read_the_same_in_a_shell_that_asks_for_colour(
        tmp_path, monkeypatch):
    monkeypatch.setenv("PY_COLORS", "1")
    monkeypatch.setenv("FORCE_COLOR", "1")
    there = a_folder(tmp_path, {FILE: SHAPES})
    found, why = starttests.run_tests(starttests.base_of(None), [FILE], there,
                                      120)
    assert why == ""
    assert dict((t, s) for t, (s, _) in found.items()) == WANT
    assert found[FILE + "::test_p[fails - here]"][1] == "assert 7 != 7"


def test_a_run_that_leaves_no_results_file_could_not_run(tmp_path):
    there = a_folder(tmp_path, {
        "tests/test_gone.py": ("import os" + NL + NL + NL + "def test_out():"
                               + NL + "    os._exit(0)" + NL)})
    found, why = starttests.run_tests(starttests.base_of(None),
                                      ["tests/test_gone.py"], there, 120)
    assert found is None
    assert why.startswith("pytest exited 0 and left no results file")


def test_a_results_file_that_does_not_parse_could_not_run(tmp_path,
                                                          monkeypatch):
    there = a_folder(tmp_path, {
        "tests/test_green.py": "def test_ok():" + NL + "    assert True" + NL})
    monkeypatch.setattr(starttests, "junit_cases", lambda path: None)
    found, why = starttests.run_tests(starttests.base_of(None),
                                      ["tests/test_green.py"], there, 120)
    assert found is None
    assert why.startswith("pytest exited 0 and its results file could not be"
                          " read")


def test_a_pytest_that_takes_no_results_file_is_read_from_its_summary(
        tmp_path):
    there = a_folder(tmp_path, {
        "pytest.ini": "[pytest]" + NL + "addopts = -p no:junitxml" + NL,
        "tests/test_green.py": ("def test_ok():" + NL + "    assert True" + NL
                                + NL + NL + "def test_no():" + NL
                                + "    assert 1 == 2" + NL)})
    found, why = starttests.run_tests(starttests.base_of(None),
                                      ["tests/test_green.py"], there, 120)
    assert why == ""
    assert found == {"tests/test_green.py::test_ok": ("PASSED", ""),
                     "tests/test_green.py::test_no": ("FAILED",
                                                      "assert 1 == 2")}
    assert found.summary
    assert starttests.ok_line(found).endswith(starttests.SUMMARY_READ)


def test_a_collection_error_is_read_on_its_file(tmp_path):
    there = a_folder(tmp_path, {
        "tests/test_broken.py": "import nowhere_to_be_found" + NL,
        "tests/test_green.py": "def test_ok():" + NL + "    assert True" + NL})
    found, why = starttests.run_tests(
        starttests.base_of(None), ["tests/test_broken.py",
                                   "tests/test_green.py"], there, 120)
    assert why == ""
    assert found["tests/test_green.py::test_ok"] == ("PASSED", "")
    assert found["tests/test_broken.py"][0] == "ERROR"


def test_the_baseline_cache_key_moves_with_the_reader(tmp_path):
    from agentweft.guardrails import baseline
    import types

    start = types.SimpleNamespace(start="abc", loose={}, product={})
    key = baseline.key_of(start, ["python", "-m", "pytest"])
    found = json.dumps(["abc", "", ["python", "-m", "pytest"],
                        "%d.%d" % sys.version_info[:2], {}], sort_keys=True)
    from agentweft.guardrails.snapshot import _sha
    assert key != _sha(found.encode("utf-8"))[:24]
