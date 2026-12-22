"""every shape of pytest's output, through every reader, in one table.

the readers of a test run (`testread.read` over the results file, which the
start tests, the suite baseline, the finish check and the red-first batch
use; `testread.read_exit` over the plain console of a run of one test, which
`sibling-red` and a supplied red use; `command_gate.red_named`; the red-test
gate) each get the table of what pytest writes: ids, outcomes, exits, the
results file, the place's options and the environment. the environment is
part of the input, so the whole table runs in a plain shell, in two shells
that ask for colour and through a cp1252 pipe.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import gates, snapshot, starttests, testread
from agentweft.guardrails.gates import base as gate_base
from agentweft.guardrails.gates.command_gate import red_named
from agentweft.runner import summary

NL = chr(10)
MAJOR = int(pytest.__version__.split(".")[0])
MARKED = "@pytest.mark." + "xfa" + "il"
LONG = "L" * 1100
FILE = "tests/test_shapes.py"
P, F, E, X, S = (testread.PASSED, testread.FAILED, testread.ERROR,
                 testread.XFAIL, testread.SKIPPED)
CALL, SETUP, TEARDOWN, COLLECTION = (testread.CALL, testread.SETUP,
                                     testread.TEARDOWN, testread.COLLECTION)

SHAPES = NL.join([
    "import logging",
    "import unittest",
    "",
    "import pytest",
    "",
    "",
    "@pytest.mark.parametrize('v', [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], ids=[",
    "    'a b', 'x - y', 'br[a]', 'caf' + chr(0xE9), 'one' + chr(10) + 'two',",
    "    " + repr(LONG) + ", 'fails - here', ']  - y]', 'a::b', 'x/y.py',",
    "    'p' + chr(0x416)])",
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
    "@pytest.fixture",
    "def raises():",
    "    raise KeyError('k')",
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
    "def test_no_fixture(nowhere_to_be_found):",
    "    assert True",
    "",
    "",
    "def test_fixture_raised(raises):",
    "    assert True",
    "",
    "",
    "def test_says_fixture():",
    "    assert False, \"fixture 'x' not found\"",
    "",
    "",
    "def test_says_setup():",
    "    assert False, 'failed on setup with \"x\"'",
    "",
    "",
    "def test_prints_states():",
    "    print('=' * 10 + ' short test summary info ' + '=' * 10)",
    "    print('XPASS " + FILE + "::TestBox::test_m')",
    "    print('FAILED " + FILE + "::test_caf' + chr(0xE9) + ' - x')",
    "    print('1 failed, 3 errors')",
    "",
    "",
    "def test_logs():",
    "    logging.getLogger('x').warning('a line it logs')",
    "",
    "",
    "def test_skipped():",
    "    pytest.skip('not here')",
    "",
    "",
    MARKED + "(strict=False)",
    "def test_passes_unexpectedly():",
    "    assert True",
    "",
    "",
    MARKED + "(strict=True)",
    "def test_passes_strictly():",
    "    assert True",
    "",
    "",
    MARKED,
    "def test_fails_as_marked():",
    "    assert False",
    "",
    "",
    MARKED,
    "@pytest.mark.parametrize('v', ['a - b', 'c d'])",
    "def test_marked_p(v):",
    "    assert False",
    "",
    "",
    "class TestCase(unittest.TestCase):",
    "    def test_u(self):",
    "        self.assertEqual(1, 2)",
    ""])
WANT = {
    FILE + "::test_p[a b]": (P, CALL),
    FILE + "::test_p[x - y]": (P, CALL),
    FILE + "::test_p[br[a]]": (P, CALL),
    FILE + "::test_p[caf\\xe9]": (P, CALL),
    FILE + "::test_p[one\\ntwo]": (P, CALL),
    FILE + "::test_p[" + LONG + "]": (P, CALL),
    FILE + "::test_p[fails - here]": (F, CALL),
    FILE + "::test_p[]  - y]]": (P, CALL),
    FILE + "::test_p[a::b]": (P, CALL),
    FILE + "::test_p[x/y.py]": (P, CALL),
    FILE + "::test_p[p\\u0416]": (P, CALL),
    FILE + "::TestBox::test_m": (P, CALL),
    FILE + "::TestBox::TestInner::test_n": (F, CALL),
    FILE + "::test_caf" + chr(0xE9): (P, CALL),
    FILE + "::test_fails_then_teardown": (F, CALL),
    FILE + "::test_passes_then_teardown": (E, TEARDOWN),
    FILE + "::test_no_fixture": (E, SETUP),
    FILE + "::test_fixture_raised": (E, SETUP),
    FILE + "::test_says_fixture": (F, CALL),
    FILE + "::test_says_setup": (F, CALL),
    FILE + "::test_prints_states": (P, CALL),
    FILE + "::test_logs": (P, CALL),
    FILE + "::test_skipped": (S, CALL),
    FILE + "::test_passes_unexpectedly": (P, CALL),
    FILE + "::test_passes_strictly": (F, CALL),
    FILE + "::test_fails_as_marked": (X, CALL),
    FILE + "::test_marked_p[a - b]": (X, CALL),
    FILE + "::test_marked_p[c d]": (X, CALL),
    FILE + "::TestCase::test_u": (F, CALL),
}
SAID = {
    FILE + "::test_p[fails - here]": "assert 7 != 7",
    FILE + "::test_fixture_raised": "KeyError: 'k'",
    FILE + "::test_passes_then_teardown": "RuntimeError: teardown broke",
    FILE + "::test_says_setup": "AssertionError: failed on setup with \"x\"",
    FILE + "::test_skipped": "not here",
}
ENVS = {
    "plain": {},
    "PY_COLORS": {"PY_COLORS": "1"},
    "FORCE_COLOR": {"FORCE_COLOR": "1"},
    # a windows console's code page; its file names stay utf-8, as on
    # windows, so a run started under locale C does not make them ascii
    "cp1252": {"PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0",
               "LC_ALL": None, "LC_CTYPE": "C.UTF-8"},
}


def a_folder(tmp_path, files):
    there = tmp_path / "place"
    for rel, text in files.items():
        (there / rel).parent.mkdir(parents=True, exist_ok=True)
        (there / rel).write_text(text, encoding="utf-8")
    return there


def junit(there, files, extra=()):
    """-> ({id: Case} or None, the finished run) for the runner's own pytest
    run of `files` in `there`, read by `testread.read`."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "r.xml"
        r, why = starttests.pytest_ran(starttests.base_of(None),
                                       ["--junitxml=" + str(path)]
                                       + list(extra), files, there, 120)
        assert r is not None, why
        return testread.read(path, files), r


def alone(there, test, env=None):
    """-> the plain console of a run of `test` alone, as a flow's one-test
    command runs it (no results file)."""
    r = gate_base.captured(["python", "-m", "pytest", "-q", "-p",
                            "no:cacheprovider", test], subprocess.run,
                           cwd=str(there), env=dict(os.environ, **(env or {})),
                           timeout=120)
    return r


def case_env(base, name):
    """-> `base` with the case `name` laid over it."""
    out = dict(base)
    for key, value in ENVS[name].items():
        if value is None:
            out.pop(key, None)
        else:
            out[key] = value
    return out


@pytest.fixture(params=sorted(ENVS))
def shell(request, monkeypatch):
    for key, value in ENVS[request.param].items():
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)
    return request.param


def test_every_id_and_outcome_is_read_by_the_results_file(tmp_path, shell):
    there = a_folder(tmp_path, {FILE: SHAPES})
    found, r = junit(there, [FILE])
    assert r.returncode == 1
    assert dict((t, (c.state, c.phase)) for t, c in found.items()) == WANT
    for test, said in SAID.items():
        assert found[test].said == said, test
    assert found[FILE + "::TestBox::TestInner::test_n"].said.startswith(
        "AssertionError: inner said no")
    assert found[FILE + "::test_fails_then_teardown"].said.startswith(
        "AssertionError: call broke")


def test_a_failure_then_a_teardown_error_alone_is_read_from_the_results_file(
        tmp_path):
    only = NL.join(["import pytest", "", "", "@pytest.fixture",
                    "def broken_after():", "    yield",
                    "    raise RuntimeError('teardown broke')", "", "",
                    "def test_fails_then_teardown(broken_after):",
                    "    assert False, 'call broke'", "", "",
                    "def test_ok():", "    assert True", ""])
    there = a_folder(tmp_path, {FILE: only})
    found, r = junit(there, [FILE])
    assert r.returncode == 1
    assert dict((t, (c.state, c.phase)) for t, c in (found or {}).items()) \
        == {FILE + "::test_fails_then_teardown": (F, CALL),
            FILE + "::test_ok": (P, CALL)}


def test_the_start_tests_read_the_same_table(tmp_path, shell):
    there = a_folder(tmp_path, {FILE: SHAPES})
    found, why = starttests.run_tests(starttests.base_of(None),
                                      [FILE.replace("/", os.sep)], there, 120)
    assert why == ""
    assert dict((t, s) for t, (s, _) in found.items()) == dict(
        (t, s) for t, (s, _) in WANT.items())


ALONE = {
    FILE + "::test_p[fails - here]": (F, CALL, "assert 7 != 7"),
    FILE + "::test_p[x - y]": (P, CALL, ""),
    FILE + "::test_p": (F, CALL, "assert 7 != 7"),
    FILE + "::TestBox::TestInner::test_n": (F, CALL, None),
    FILE + "::test_no_fixture": (E, SETUP, None),
    FILE + "::test_fixture_raised": (E, SETUP, None),
    FILE + "::test_passes_then_teardown": (E, TEARDOWN, None),
    FILE + "::test_fails_then_teardown": (F, CALL, None),
    FILE + "::test_says_fixture": (F, CALL, None),
    FILE + "::test_says_setup": (F, CALL, None),
    FILE + "::test_prints_states": (P, CALL, ""),
}


def test_every_one_test_run_is_read_by_its_own_id(tmp_path, shell):
    there = a_folder(tmp_path, {FILE: SHAPES})
    for test, (state, phase, said) in sorted(ALONE.items()):
        r = alone(there, test)
        case = testread.read_exit(r.returncode, r.stdout + NL + r.stderr,
                                  test)
        assert (case.state, case.phase) == (state, phase), (test, r.stdout)
        if said is not None:
            assert case.said == said, test
        assert testread.failed_in_call(
            r.returncode, r.stdout + NL + r.stderr, test) == (
                (state, phase) == (F, CALL)), test


def test_a_print_that_names_states_moves_no_one_test_reading(tmp_path, shell):
    there = a_folder(tmp_path, {FILE: SHAPES})
    test = FILE + "::TestBox::test_m"
    r = alone(there, FILE + "::test_prints_states")
    assert testread.read_exit(r.returncode, r.stdout, test) == testread.Case(
        P, CALL, "", r.stdout)
    r = alone(there, FILE + "::test_p[a b]")
    assert testread.read_exit(r.returncode, r.stdout, FILE + "::test_p[a b]"
                              ).state == P


def test_a_collection_error_is_read_on_its_file_and_the_rest_still_read(
        tmp_path, shell):
    there = a_folder(tmp_path, {
        "tests/test_broken.py": "import nowhere_to_be_found" + NL,
        "tests/test_green.py": "def test_ok():" + NL + "    assert True" + NL})
    found, _ = junit(there, ["tests/test_broken.py", "tests/test_green.py"])
    assert found["tests/test_green.py::test_ok"].state == P
    broken = found["tests/test_broken.py"]
    assert (broken.state, broken.phase) == (E, COLLECTION)
    assert "nowhere_to_be_found" in broken.said
    r = alone(there, "tests/test_broken.py::test_x")
    case = testread.read_exit(r.returncode, r.stdout,
                              "tests/test_broken.py::test_x")
    assert (case.state, case.phase) == (E, COLLECTION)
    assert testread.of(found, "tests/test_broken.py::test_x") == (
        [], broken)


def test_the_red_first_batch_reads_a_collection_error_alike_in_every_shell(
        tmp_path, shell):
    sys.path.insert(0, "tests")
    from test_red_first_batch import (LOOKUP_FIXED, MANY, TOP_IMPORT,
                                      WITH_ADD_ALL, two_ways)

    gate_patch = pytest.MonkeyPatch()
    try:
        one, _, batch, _ = two_ways(
            tmp_path, gate_patch, {"tests/test_sum.py": TOP_IMPORT,
                                   "tests/test_calc.py": MANY},
            WITH_ADD_ALL + NL + NL + LOOKUP_FIXED)
    finally:
        gate_patch.undo()
    sums = [(t["before"], t["kind"]) for t in batch.tests
            if t["test"].startswith("tests/test_sum")]
    assert sums == [("red", "ImportError"), ("red", "ImportError")]
    assert batch.tests == one.tests


def test_ids_that_share_a_start_are_placed_on_their_own_files(tmp_path):
    ok = "def test_ok():" + NL + "    assert True" + NL
    no = "def test_no():" + NL + "    assert False" + NL
    files = {"tests/test_a.py": ok, "tests/test_a_b.py": no,
             "tests/a.py": ok, "tests/a/test_b.py": no,
             "tests/v1.2/test_v.py": ok}
    there = a_folder(tmp_path, files)
    found, _ = junit(there, sorted(files))
    assert dict((t, c.state) for t, c in found.items()) == {
        "tests/test_a.py::test_ok": P, "tests/test_a_b.py::test_no": F,
        "tests/a.py::test_ok": P, "tests/a/test_b.py::test_no": F,
        "tests/v1.2/test_v.py::test_ok": P}
    assert [c.state for c in testread.of(found, "tests/test_a.py")[0]] == [P]


def test_a_failed_subtest_fails_its_test(tmp_path):
    if MAJOR < 9:
        pytest.skip("subtests are built into pytest from 9 on")
    there = a_folder(tmp_path, {FILE: NL.join([
        "def test_some(subtests):",
        "    for i in range(3):",
        "        with subtests.test(i=i):",
        "            assert i != 1",
        "",
        "",
        "def test_all(subtests):",
        "    for i in range(2):",
        "        with subtests.test(i=i):",
        "            assert True", ""])})
    found, _ = junit(there, [FILE])
    assert found[FILE + "::test_some"].state == F
    assert found[FILE + "::test_all"].state == P


@pytest.mark.parametrize("ini", ["", "addopts = -rN"])
def test_a_tally_with_subtests_is_read(tmp_path, ini):
    if MAJOR < 9:
        pytest.skip("subtests are built into pytest from 9 on")
    there = a_module(tmp_path, {FILE: NL.join([
        "import pytest",
        "",
        "",
        "@pytest.fixture",
        "def broken_after():",
        "    yield",
        "    raise RuntimeError('teardown broke')",
        "",
        "",
        "def test_red(subtests, broken_after):",
        "    with subtests.test(i=1):",
        "        assert True",
        "    assert False, 'after its subtest'",
        "",
        "",
        "def test_left(subtests):",
        "    with subtests.test(i=1):",
        "        assert True",
        "    pytest.skip('after its subtest')", ""])}, ini)
    r = alone(there, FILE + "::test_red")
    assert "1 failed, 1 error, 1 subtests passed in " in testread.COLOUR.sub(
        "", r.stdout)
    case = testread.read_exit(r.returncode, r.stdout, FILE + "::test_red")
    assert case.state == F
    if not ini:
        assert red_named(r.stdout) == [FILE + "::test_red"]
    r = alone(there, FILE + "::test_left")
    assert testread.read_exit(r.returncode, r.stdout, FILE + "::test_left"
                              ).state == S


def a_module(tmp_path, files, ini=""):
    files = dict(files)
    if ini:
        files["pytest.ini"] = "[pytest]" + NL + ini + NL
    return a_folder(tmp_path, files)


TWO = {FILE: "def test_no():" + NL + "    assert False" + NL + NL + NL
       + "def test_ok():" + NL + "    assert True" + NL}


@pytest.mark.parametrize("ini", [
    "addopts = -x", "addopts = --maxfail=1", "addopts = --tb=no",
    "addopts = -p no:terminal", "junit_family = xunit1",
    "junit_logging = all"])
def test_the_place_options_leave_every_outcome_read(tmp_path, ini):
    there = a_module(tmp_path, TWO, ini)
    found, why = starttests.run_tests(starttests.base_of(None), [FILE], there,
                                      120)
    assert why == ""
    assert found == {FILE + "::test_no": (F, "assert False"),
                     FILE + "::test_ok": (P, "")}


def test_a_deselected_test_is_absent_on_both_sides(tmp_path):
    there = a_module(tmp_path, TWO, "addopts = -k test_ok")
    found, why = starttests.run_tests(starttests.base_of(None), [FILE], there,
                                      120)
    assert why == "" and found == {FILE + "::test_ok": (P, "")}
    assert starttests.gone_red(found, {FILE + "::test_ok": (P, "")}) == []


@pytest.mark.parametrize("ini", ["addopts = --co", "addopts = -x --co",
                                 "addopts = --collectonly"])
def test_collect_only_in_the_place_is_overridden_and_every_outcome_read(
        tmp_path, ini):
    there = a_module(tmp_path, TWO, ini)
    found, why = starttests.run_tests(starttests.base_of(None), [FILE], there,
                                      120)
    assert why == ""
    assert found == {FILE + "::test_no": (F, "assert False"),
                     FILE + "::test_ok": (P, "")}


def test_a_place_whose_path_holds_the_path_separator_is_refused_with_why(
        tmp_path):
    there = tmp_path / ("a" + os.pathsep + "b")
    (there / "src").mkdir(parents=True)
    (there / "src" / "mod.py").write_text("X = 1" + NL, encoding="utf-8")
    (there / "tests").mkdir()
    (there / FILE).write_text("import mod" + NL + NL + NL + "def test_x():"
                              + NL + "    assert mod.X == 1" + NL,
                              encoding="utf-8")
    found, why = starttests.run_tests(starttests.base_of(None), [FILE], there,
                                      120)
    assert found is None
    assert "PYTHONPATH" in why and repr(os.pathsep) in why
    assert str(there) in why


def test_several_workers_read_the_same(tmp_path):
    pytest.importorskip("xdist", reason="pytest-xdist is not installed here")
    there = a_module(tmp_path, TWO, "addopts = -n 2")
    # the python that has xdist, not the one a bare `python` finds on PATH
    found, why = starttests.run_tests([sys.executable, "-m", "pytest"], [FILE],
                                      there, 120)
    assert why == ""
    assert found == {FILE + "::test_no": (F, "assert False"),
                     FILE + "::test_ok": (P, "")}


REPORTS = ["addopts = -rs", "addopts = -rsx", "addopts = -rN",
           "addopts = -r s", "addopts = -qq", "addopts = --tb=no"]
REPORTED = {FILE: "import pytest" + NL + NL + NL + "def test_no():" + NL
            + "    assert False" + NL + NL + NL + "def test_nofix(nope):" + NL
            + "    assert True" + NL}


@pytest.mark.parametrize("ini", REPORTS)
def test_the_place_report_options_leave_a_one_test_run_read(tmp_path, ini):
    there = a_module(tmp_path, REPORTED, ini)
    r = alone(there, FILE + "::test_no")
    console = r.stdout + NL + r.stderr
    assert testread.failed_in_call(r.returncode, console, FILE + "::test_no")
    r = alone(there, FILE + "::test_nofix")
    console = r.stdout + NL + r.stderr
    assert testread.read_exit(r.returncode, console,
                              FILE + "::test_nofix").state == E
    assert not testread.failed_in_call(r.returncode, console,
                                       FILE + "::test_nofix")


class OneTestFm(object):
    steps = [{"gates": [{"gate": "red-test", "command": [
        sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
        "{test}"]}]}]


class OneTestRun(object):
    fm = OneTestFm()


@pytest.mark.parametrize("ini", ["", "addopts = -rs"])
def test_the_sibling_proof_reads_a_red_test_whatever_the_place_reports(
        tmp_path, ini):
    from agentweft.runner import asking

    start = (("pytest.ini", "[pytest]" + NL + ini + NL),) if ini else ()
    where, snap = a_place(tmp_path, start)
    run = OneTestRun()
    run.start, run.workdir = snap, str(where)
    (where / "tests" / "test_new.py").write_text(
        "from a import total" + NL + NL + NL + "def test_x():" + NL
        + "    assert total([1, 2]) == 4" + NL, encoding="utf-8")
    assert asking.sibling_red(run, "tests/test_new.py::test_x",
                              ["a.py:2"]) == ("assertion", "")


EXITS = {
    "tests/test_green.py": "def test_ok():" + NL + "    assert True" + NL,
    "tests/test_stops.py": ("import pytest" + NL + NL + NL + "def test_halt():"
                            + NL + "    pytest.exit('halted')" + NL),
    "tests/test_none.py": "x = 1" + NL,
    "tests/test_gone.py": ("import os" + NL + NL + NL + "def test_out():" + NL
                           + "    os._exit(0)" + NL),
    "tests/test_gone_red.py": ("import os" + NL + NL + NL + "def test_out():"
                               + NL + "    os._exit(1)" + NL),
    "tests/test_bad.py": "def test_bad(:" + NL,
}


@pytest.mark.parametrize("files, starts", [
    (["tests/test_green.py", "tests/test_stops.py"], "pytest exited 2"),
    (["tests/test_absent.py"], "pytest exited 4"),
    (["tests/test_none.py"], "pytest exited 5"),
    (["tests/test_gone.py"], "pytest exited 0 and left no results file"),
    (["tests/test_gone_red.py"], "pytest exited 1 and left no results file"),
])
def test_a_run_that_did_not_end_as_a_test_run_could_not_run(tmp_path, files,
                                                            starts):
    there = a_folder(tmp_path, EXITS)
    found, why = starttests.run_tests(starttests.base_of(None), files, there,
                                      120)
    assert found is None
    assert why.startswith(starts), why


def test_an_internal_error_could_not_run(tmp_path):
    there = a_folder(tmp_path, dict(TWO, **{"conftest.py": (
        "def pytest_collection_modifyitems(items):" + NL
        + "    raise RuntimeError('broke inside')" + NL)}))
    found, why = starttests.run_tests(starttests.base_of(None), [FILE], there,
                                      120)
    assert found is None and why.startswith("pytest exited 3")


def test_an_id_whose_file_does_not_load_is_that_file_error(tmp_path):
    there = a_folder(tmp_path, EXITS)
    found, why = starttests.run_tests(
        starttests.base_of(None), ["tests/test_bad.py::test_bad",
                                   "tests/test_green.py"], there, 120)
    assert why == ""
    assert found["tests/test_bad.py"][0] == E
    assert "SyntaxError" in found["tests/test_bad.py"][1]


@pytest.mark.parametrize("how", ["garbage", "empty", "removed"])
def test_a_results_file_the_place_spoils_could_not_run(tmp_path, how):
    write = {"garbage": "open(p, 'w').write('not xml')",
             "empty": "open(p, 'w').write('<testsuites/>')",
             "removed": "os.remove(p)"}[how]
    there = a_folder(tmp_path, dict(TWO, **{"conftest.py": (
        "import os" + NL + NL + NL + "def pytest_unconfigure(config):" + NL
        + "    p = config.option.xmlpath" + NL + "    if p and os.path.exists(p):"
        + NL + "        " + write + NL)}))
    found, why = starttests.run_tests(starttests.base_of(None), [FILE], there,
                                      120)
    assert found is None
    assert why.startswith("pytest exited 1 and "), why


def test_a_timeout_and_a_runner_not_on_path_could_not_run(tmp_path):
    there = a_folder(tmp_path, {FILE: "import time" + NL + NL + NL
                                + "def test_slow():" + NL
                                + "    time.sleep(30)" + NL})
    found, why = starttests.run_tests(starttests.base_of(None), [FILE], there,
                                      2)
    assert found is None and why == "the tests timed out after 2s"
    found, why = starttests.run_tests(["no-such-runner-here"], [FILE], there,
                                      20)
    assert found is None and why.startswith("could not start")


def test_the_command_gate_names_a_red_id_or_says_it_cannot(tmp_path, shell):
    there = a_folder(tmp_path, {FILE: SHAPES, "tests/test_spaced.py": NL.join([
        "import pytest", "", "",
        "@pytest.mark.parametrize('v', [1], ids=['a b'])",
        "def test_s(v):", "    assert v == 2", ""])})
    r = alone(there, FILE + "::TestBox")
    assert red_named(r.stdout) == [FILE + "::TestBox::TestInner::test_n"]
    r = alone(there, "tests/test_spaced.py")
    assert red_named(r.stdout) is None


# the red-test gate on a file the start commit cannot load (moved here from
# the gate's own test file, unchanged)
FOUND = "def total(xs):" + NL + "    return sum(xs)" + NL
ADDS = FOUND + NL + NL + "def parse(text):" + NL + "    return int(text)" + NL
START = ("from a import total" + NL + NL + NL + "def test_total():" + NL
         + "    assert total([1, 2]) == 3" + NL)
PARSES = (NL + NL + "from a import parse  # noqa: E402" + NL + NL + NL
          + "def test_parse():" + NL + "    assert parse('2') == 2" + NL)
CMD = ["python", "-m", "pytest", "-q", "{test}"]


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


def a_place(tmp_path, start=()):
    where = tmp_path / "place"
    (where / "tests").mkdir(parents=True)
    for rel, text in (("TASK.md", "# a" + NL), ("a.py", FOUND),
                      ("conftest.py", ""), ("tests/test_a.py", START)) \
            + tuple(start):
        (where / rel).write_text(text, encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")
    return where, snapshot.take(where)


def red_test(where, start, test, files):
    """the gate's result on `test` once the product adds `parse` and the run
    wrote `files`, {path: text}."""
    (where / "a.py").write_text(ADDS, encoding="utf-8")
    for rel, text in files.items():
        (where / rel).parent.mkdir(parents=True, exist_ok=True)
        (where / rel).write_text(text, encoding="utf-8")
    gate = gates.build({"gate": "red-test", "red": True, "command": CMD},
                       where=str(where), start=start)
    return gate.run("FAILS: ImportError" + NL + "TEST: " + test + NL)


def test_a_new_test_in_a_file_importing_a_name_the_change_adds_is_red(
        tmp_path):
    where, start = a_place(tmp_path)
    r = red_test(where, start, "tests/test_a.py::test_parse",
                 {"tests/test_a.py": START + PARSES})
    assert r.ok, r.detail
    assert r.detail.startswith("red by a missing name the change adds"
                               " (ImportError), exit ")
    assert r.detail.endswith("(on the start commit, without the product code"
                             " written since)")


ZERO = "def total(xs):" + NL + "    return 0" + NL
SUMS = (NL + NL + "def test_sums():" + NL + "    assert total([1, 2]) == 3"
        + NL)


def test_red_after_the_product_went_back_is_shown_on_the_place_as_it_started(
        tmp_path):
    where, _ = a_place(tmp_path)
    (where / "a.py").write_text(ZERO, encoding="utf-8")
    start = snapshot.take(where)
    (where / "tests" / "test_a.py").write_text(START + SUMS, encoding="utf-8")
    (where / "a.py").write_text(FOUND, encoding="utf-8")
    gate = gates.build({"gate": "red-test", "red": True, "command": CMD},
                       where=str(where), start=start)
    r = gate.run("FAILS: assert 0 == 3" + NL + "TEST: tests/test_a.py::"
                 "test_sums" + NL)
    assert r.ok, r.detail
    assert r.detail.endswith(
        "(on the start commit with the 1 file the place held uncommitted"
        " when the run started laid over it: a.py; without the product code"
        " written since)"), r.detail


def test_the_whole_file_named_is_read_the_same_way(tmp_path):
    where, start = a_place(tmp_path)
    r = red_test(where, start, "tests/test_a.py",
                 {"tests/test_a.py": START + PARSES})
    assert r.ok, r.detail
    assert r.named == ["tests/test_a.py::test_parse"]
    assert r.detail.startswith("red by a missing name the change adds")


def test_the_head_prints_the_label_the_gate_gave():
    detail = ("red by a missing name the change adds (ImportError), exit 4"
              " (on the start commit, without the product code written"
              " since)")
    passes = [{"step": "tester.md", "role": "tester", "seq": 1,
               "gates": [{"gate": "red-test", "ok": True, "detail": detail,
                          "command": "python -m pytest -q {test}"}]}]
    assert summary.red_first(passes) == (
        "gate-proven on tester.md (" + detail
        + ", python -m pytest -q {test})")


def test_a_file_that_does_not_parse_still_fails_saying_so(tmp_path):
    where, start = a_place(tmp_path)
    r = red_test(where, start, "tests/test_b.py::test_b",
                 {"tests/test_b.py": "def test_b(:" + NL + "    pass" + NL})
    assert not r.ok
    assert "tests/test_b.py did not load on the start commit, so no test in" \
        " it ran: " in r.detail
    assert "SyntaxError" in r.detail


def test_a_name_the_change_does_not_add_still_fails_saying_so(tmp_path):
    where, start = a_place(tmp_path)
    r = red_test(where, start, "tests/test_a.py::test_parse",
                 {"tests/test_a.py": START + PARSES.replace(
                     "import parse ", "import parsed ").replace(
                     "parse('2')", "parsed('2')")})
    assert not r.ok
    assert "did not load on the start commit" in r.detail
    assert r.detail.endswith("a missing name is red only when the start tree"
                             " lacks it and the code now has it, the name the"
                             " change adds (on the start commit, without the"
                             " product code written since)")


def test_a_file_the_run_did_not_touch_still_fails_saying_so(tmp_path):
    where, start = a_place(tmp_path, [(
        "tests/test_given.py", "from a import parse" + NL + NL + NL
        + "def test_given():" + NL + "    assert parse('1') == 1" + NL)])
    r = red_test(where, start, "tests/test_given.py::test_given",
                 {"tests/test_a.py": START + NL + NL + "def test_more():" + NL
                  + "    assert True" + NL})
    assert not r.ok
    assert "tests/test_given.py is not a test file this run added or" \
        " changed, so it shows nothing the run wrote" in r.detail


def test_exit_5_and_a_path_outside_the_place_still_fail(tmp_path):
    where, start = a_place(tmp_path)
    r = red_test(where, start, "tests/test_none.py",
                 {"tests/test_none.py": "x = 1" + NL})
    assert not r.ok
    assert r.detail.startswith("exit 5, wanted 1: ")
    r = red_test(where, start, "../outside.py::test_x", {})
    assert not r.ok
    assert "is outside" in r.detail


def test_a_missing_fixture_is_exit_1_and_red_as_before(tmp_path):
    """`expect` is untouched: pytest exits 1 on a test whose fixture is not
    there, and the gate reads exit 1 as red, as it did before."""
    where, start = a_place(tmp_path)
    r = red_test(where, start, "tests/test_a.py::test_fixture",
                 {"tests/test_a.py": START + NL + NL
                  + "def test_fixture(nowhere):" + NL + "    assert True" + NL})
    assert r.ok
    assert r.detail.startswith("red, exit 1")
