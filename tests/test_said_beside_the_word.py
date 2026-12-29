"""what stands beside a `none`, a `yes` or a test's name is read for what it
says: a reason that denies the word is no reason, and a case of one test names
no other."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import consult, ruling, wouldpass

NL = chr(10)


@pytest.mark.parametrize("said", [
    "None, the tests never check the value",
    "None: the tests don't check what it gives",
    "None: the tests don\u2019t cover what it gives",
    "None (the tests ignore the value)",
    "nothing, the suite never reads an empty list",
    "None, the tests miss it", "None, since no test looks",
    "None, the tests cover nothing past the first line",
    "None for the empty case, which the tests have without a value",
    "None, every test accepts it", "None: the tests can't catch it"])
def test_a_none_whose_reason_denies_the_tests_names_a_wrong_implementation(
        said):
    assert wouldpass.read("WOULD PASS: " + said + NL) == (said, "")


@pytest.mark.parametrize("said", [
    "none: the tests cover the empty case", "none, the suite catches each",
    "none (every branch has a test)", "none, all cases are held by a test"])
def test_a_none_whose_reason_says_the_tests_hold_it_is_none(said):
    assert wouldpass.read("WOULD PASS: " + said + NL) is None


@pytest.mark.parametrize("said", [
    "yes, make it 5", "yes: B", "yes, round it up", "yes, in parser.py too",
    "yes, remove the ceiling", "yes, by raising ValueError", "yes?",
    "yes, I doubt it", "yes, keep it", "yes, as an int"])
def test_a_yes_with_an_answer_of_its_own_is_kept_as_said(said):
    assert consult.agrees(said) == said


@pytest.mark.parametrize("said", [
    "yes", "Yes.", "yes, because the spec says so", "yes, since line 3 rules",
    "yes: TASK.md:3", "yes, as TASK.md:3 says", "yes, as the spec has it",
    "yes because line 3 settles it", "yes, `docs/api.md:12` says it"])
def test_a_yes_alone_or_with_a_reason_that_opens_as_one_agrees(said):
    assert consult.agrees(said) == ""


def test_an_answer_on_a_case_of_one_test_names_no_other():
    case = "tests/test_div.py::test_div[1/2]"
    for said in ("override: tests/test_sum.py::test_sum[2] may go",
                 "override: test_sum[2] may go",
                 "override: rows [2] of the table may go"):
        assert not ruling.names_test(said, case), said
    for said in ("override: test_div.py::test_div may go",
                 "override: " + case,
                 "override: test_div.py::test_div[1/2] may go"):
        assert ruling.names_test(said, case), said


def test_an_id_that_opens_on_a_bracket_is_not_named_by_every_answer():
    assert not ruling.names_test("override: the ceiling goes",
                                 "app/[id]/page.test.ts > rows[1]")
