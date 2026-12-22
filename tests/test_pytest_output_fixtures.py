"""recorded pytest output, read by every reader the way the junit reader
reads the same run. each fixture is a real run of the sample project in
tests/fixtures/pytest-output/record.py under one pytest version: a junit file
and the console with its exit code on the last line."""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import testread

HERE = Path(__file__).parent / "fixtures" / "pytest-output"
FILES = ["tests/test_shapes.py"]


def runs(pattern):
    return pytest.mark.parametrize(
        "txt", sorted(HERE.glob("*/" + pattern + ".txt")),
        ids=lambda p: p.parent.name + "/" + p.stem)


def recorded(txt):
    """-> (exit code, console, the one test's id, its junit Case)."""
    console = txt.read_text(encoding="utf-8")
    code = int(re.search(r"EXIT (\d+)\s*$", console).group(1))
    [(test, case)] = testread.read(txt.with_suffix(".xml"), FILES).items()
    return code, console, test, case


def test_every_version_is_recorded():
    assert {p.name for p in HERE.iterdir() if p.is_dir()} >= {
        "8.0.0", "8.4.2", "9.2.0"}


@runs("colour-*")
def test_a_coloured_console_reads_the_state_and_phase_the_junit_file_records(
        txt):
    code, console, test, case = recorded(txt)
    got = testread.read_exit(code, console, test)
    assert (got.state, got.phase) == (case.state, case.phase)


@runs("colour-*")
def test_a_coloured_failed_call_reads_as_one_from_the_console_alone(txt):
    code, console, test, case = recorded(txt)
    assert testread.failed_in_call(code, console, test) == (
        (case.state, case.phase) == (testread.FAILED, testread.CALL))


@runs("suite-*")
def test_a_command_gate_names_every_red_test_its_junit_file_records(txt):
    from agentweft.guardrails.gates.command_gate import red_named
    console = txt.read_text(encoding="utf-8")
    found = testread.read(txt.with_suffix(".xml"), FILES)
    red = sorted(t for t, c in found.items() if c.state in testread.RED)
    assert red and sorted(red_named(console) or []) == red


@pytest.mark.parametrize("xml", sorted(HERE.glob("*/plan-*.xml")),
                         ids=lambda p: p.parent.name + "/" + p.stem)
def test_a_report_of_a_run_that_only_planned_its_tests_scores_no_case(xml):
    from agentweft.bench import scorer
    assert testread.read(xml, FILES) is None
    assert scorer.cases(xml) == {}


def test_a_report_that_does_not_parse_scores_no_case(tmp_path):
    from agentweft.bench import scorer
    broken = tmp_path / "results.xml"
    broken.write_text("<testsuites><testsuite tests=", encoding="utf-8")
    assert scorer.cases(broken) == {}


@runs("[sx][kf]*-test_*")
def test_an_exit_0_of_a_skipped_or_xfailed_test_reads_as_its_junit_file(txt):
    code, console, test, case = recorded(txt)
    assert code == 0 and case.state in (testread.SKIPPED, testread.XFAIL)
    assert testread.read_exit(code, console, test).state == case.state


@runs("rN-*")
def test_a_red_run_with_no_short_summary_reads_as_its_junit_file(txt):
    code, console, test, case = recorded(txt)
    got = testread.read_exit(code, console, test)
    assert (got.state, got.phase) == (case.state, case.phase)


@runs("tbno-*")
def test_a_teardown_error_with_no_traceback_reads_as_its_junit_file(txt):
    code, console, test, case = recorded(txt)
    got = testread.read_exit(code, console, test)
    assert (got.state, got.phase) == (case.state, case.phase)
