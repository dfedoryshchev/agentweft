"""inputs no gate may read as a check that held: absent, empty, truncated,
unparseable or hostile. a result that held is ok, not skipped, and ran; a
fail, a skip or a pass that ran nothing are all fine here."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import starttests, testread
from agentweft.guardrails import gates
from agentweft.guardrails.gates import base

NL = chr(10)
FAILING = "def test_ok():\n    assert True\n\n\ndef test_bad():\n    assert 1 == 2\n"
PYTEST = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]


def held(r):
    return bool(r.ok) and not r.skipped and r.ran


def a_project(where, yml=""):
    (where / "orchestrate").mkdir(exist_ok=True)
    (where / "orchestrate" / "project.yml").write_text(
        "project:" + NL + "  name: p" + NL + yml, encoding="utf-8")
    return where


def a_failing_suite(where):
    (where / "tests").mkdir(exist_ok=True)
    (where / "tests" / "test_s.py").write_text(FAILING, encoding="utf-8")
    return where


def classes(lines):
    return ("<coverage><packages><package><classes>"
            "<class filename=\"a.py\"><lines>" + lines
            + "</lines></class></classes></package></packages></coverage>")


# coverage: the report is the input


@pytest.mark.parametrize("report", [
    classes("<line hits=\"1\"/><line hits=\"0\"/><line hits=\"0\"/>"
            "<line hits=\"0\"/><line hits=\"0\"/>"),
    classes("<line number=\"1\" hits=\"x\"/><line number=\"2\" hits=\"1\"/>"),
    classes("<line number=\"1\" hits=\"\"/><line number=\"2\" hits=\"1\"/>"),
])
def test_the_coverage_gate_does_not_hold_on_a_report_it_cannot_count(
        tmp_path, report):
    a_project(tmp_path, "coverage:" + NL + "  overall: 80" + NL)
    (tmp_path / "coverage.xml").write_text(report, encoding="utf-8")
    r = gates.build({"gate": "coverage"}, where=str(tmp_path)).run("x")
    assert not held(r), r.detail


# junit results: the file pytest writes is the input


SETUP_PLAN = ("<?xml version=\"1.0\" encoding=\"utf-8\"?><testsuites "
              "name=\"pytest tests\"><testsuite name=\"pytest\" errors=\"0\" "
              "failures=\"0\" skipped=\"0\" tests=\"0\" time=\"0.01\">"
              "<testcase classname=\"tests.test_s\" name=\"test_ok\" "
              "time=\"0.000\" /><testcase classname=\"tests.test_s\" "
              "name=\"test_bad\" time=\"0.000\" /></testsuite></testsuites>")


def test_a_results_file_that_counts_fewer_tests_than_it_lists_is_unread(
        tmp_path):
    path = tmp_path / "results.xml"
    path.write_text(SETUP_PLAN, encoding="utf-8")
    assert testread.read(path, ["tests/test_s.py"]) is None


@pytest.mark.parametrize("ini", ["--setup-plan", "--setup-only"])
def test_a_project_config_that_only_plans_the_run_reads_no_pass(tmp_path,
                                                                ini):
    a_failing_suite(tmp_path)
    (tmp_path / "pytest.ini").write_text("[pytest]" + NL + "addopts = " + ini
                                         + NL, encoding="utf-8")
    found, why = starttests.run_tests(PYTEST, ["tests/test_s.py"],
                                      str(tmp_path), 120)
    assert not found or found.get("tests/test_s.py::test_bad", ("",))[0] \
        != "PASSED", (found, why)


# the environment the gates start tests in


RUNS_NOTHING = ["--co", "--collect-only -q", "--setup-plan", "--setup-only",
                "--fixtures", "--markers", "--version", "--help",
                "-x --co"]


@pytest.mark.parametrize("addopts", RUNS_NOTHING)
def test_the_gates_child_never_gets_a_pytest_option_that_runs_nothing(
        addopts):
    with base.fresh_python({"PYTEST_ADDOPTS": addopts}) as env:
        kept = env.get("PYTEST_ADDOPTS", "").split()
    for word in ("--co", "--collect-only", "--setup-plan", "--setup-only",
                 "--fixtures", "--markers", "--version", "--help"):
        assert word not in kept, kept


def test_the_gates_child_keeps_the_other_pytest_options():
    with base.fresh_python({"PYTEST_ADDOPTS": "-x --co -p no:junitxml"}) \
            as env:
        assert env["PYTEST_ADDOPTS"].split() == ["-x", "-p", "no:junitxml"]


@pytest.mark.parametrize("addopts", ["--co", "--setup-plan"])
def test_a_command_gate_on_a_failing_suite_does_not_hold_when_pytest_is_told_to_run_nothing(
        tmp_path, monkeypatch, addopts):
    a_failing_suite(tmp_path)
    monkeypatch.setenv("PYTEST_ADDOPTS", addopts)
    g = gates.build({"gate": "command", "command": PYTEST + ["tests"],
                     "expect": 0}, where=str(tmp_path))
    r = g.run("x")
    assert not held(r), r.detail


@pytest.mark.parametrize("addopts", ["--co", "--setup-plan"])
def test_a_green_red_test_gate_does_not_hold_when_pytest_is_told_to_run_nothing(
        tmp_path, monkeypatch, addopts):
    a_failing_suite(tmp_path)
    monkeypatch.setenv("PYTEST_ADDOPTS", addopts)
    g = gates.build({"gate": "red-test", "red": False,
                     "command": PYTEST + ["{test}"]}, where=str(tmp_path))
    r = g.run("patched" + NL + "TEST: tests/test_s.py::test_bad")
    assert not held(r), r.detail


@pytest.mark.parametrize("named", ["--co", "--setup-plan",
                                   "tests/test_s.py --co"])
def test_a_green_red_test_gate_does_not_hold_on_a_test_line_that_reads_as_an_option(
        tmp_path, named):
    a_failing_suite(tmp_path)
    (tmp_path / "--co").write_text("", encoding="utf-8")
    (tmp_path / "--setup-plan").write_text("", encoding="utf-8")
    g = gates.build({"gate": "red-test", "red": False,
                     "command": PYTEST + ["{test}"]}, where=str(tmp_path))
    r = g.run("patched" + NL + "TEST: " + named)
    assert not held(r), r.detail
