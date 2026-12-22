"""which ids and console lines the reader takes as a test's own, held
exactly: each case here kills a mutant the reader's own tests let
through."""
import pytest

from agentweft.guardrails import testread


def test_a_class_s_tests_are_not_the_class_s_own_case():
    found = {"t.py::TestA::test_x": "red", "t.py::TestA": "green"}
    assert testread.cases(found, "t.py::TestA") == [("t.py::TestA", "green")]


@pytest.mark.parametrize("line, test", [
    ("other.py::test_x", "t.py"), ("t.py::test_a::inner", "t.py::test_a")],
    ids=["another file's test", "a longer id under the test's own"])
def test_a_line_naming_another_test_says_nothing_of_this_one(line, test):
    assert testread.named(line, test) is None


def test_a_test_s_parameters_are_its_cases():
    found = {"t.py::test_a[1]": "red", "t.py::test_a[2]": "green",
             "t.py::test_ab[1]": "red"}
    assert testread.cases(found, "t.py::test_a") == [
        ("t.py::test_a[1]", "red"), ("t.py::test_a[2]", "green")]


def test_a_file_has_no_parameters_of_its_own():
    assert testread.cases({"t.py[1]": "red"}, "t.py") == []
