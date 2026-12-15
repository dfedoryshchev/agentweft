"""inputs no gate may read as a check that held: absent, empty, truncated,
unparseable or hostile. a result that held is ok, not skipped, and ran; a
fail, a skip or a pass that ran nothing are all fine here."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import starttests, testread

NL = chr(10)
FAILING = "def test_ok():\n    assert True\n\n\ndef test_bad():\n    assert 1 == 2\n"
PYTEST = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]


def a_failing_suite(where):
    (where / "tests").mkdir(exist_ok=True)
    (where / "tests" / "test_s.py").write_text(FAILING, encoding="utf-8")
    return where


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
