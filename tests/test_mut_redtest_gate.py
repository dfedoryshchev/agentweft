"""how the red-test gate reads a yes or no from a flow, a step's TEST: line
and its claim that it wrote no test, held exactly: each case here kills a
mutant the gate's own tests let through."""
import pytest

from agentweft.guardrails.gates import redtest_gate as rt


@pytest.mark.parametrize("value, said", [
    (True, True), (False, False), (1, True), (0, False), (2, None),
    (" Yes ", True), ("on", True), ("1", True), ("true", True),
    ("NO", False), ("off", False), ("0", False), ("false", False),
    ("maybe", None), ("", None), (None, None), (1.0, None)],
    ids=["true", "false", "one", "zero", "two", "yes with spaces", "on",
         "the string one", "the string true", "no in capitals", "off",
         "the string zero", "the string false", "another word", "empty",
         "none", "a float"])
def test_a_flow_value_is_true_false_or_neither(value, said):
    assert rt.truth(value) is said


@pytest.mark.parametrize("line, named", [
    ("TEST: test_x in tests/test_a.py.", "tests/test_a.py::test_x"),
    ("TEST: `tests/test_a.py`", "tests/test_a.py")],
    ids=["a name in a file before a full stop", "a file in backticks"])
def test_a_test_line_is_read_to_what_test_becomes(line, named):
    assert rt.read_test(line) == (
        named, "test_x" if " in " in line else "", "")


@pytest.mark.parametrize("line", [
    "TEST: --collect-only", "TEST: tests/test_a.py ,"],
    ids=["an option", "a file and a stray comma"])
def test_a_test_line_that_is_no_test_is_refused_not_run(line):
    named, name, why = rt.read_test(line)
    assert (named, name) == ("", "")
    assert why.startswith("cannot read")


def test_a_step_says_it_wrote_no_test_only_on_its_test_line():
    assert rt.says_no_test("no line here") is False
    assert rt.says_no_test("TEST: none") is True


@pytest.mark.parametrize("marked", [
    "**TEST:** tests/test_b.py", "**TEST: tests/test_b.py**",
    "`TEST: tests/test_b.py`", "**TEST:** one new case", "**TEST:**",
    "**TEST:** none"])
@pytest.mark.parametrize("plain, named", [
    ("TEST: tests/test_a.py", "tests/test_a.py"), ("TEST: none", "none"),
    ("TEST: tests/a.py and tests/b.py", "")],
    ids=["a test", "none", "no form it reads"])
def test_the_plain_test_line_decides_beside_a_marked_one(marked, plain, named):
    for text in (marked + "\n" + plain, plain + "\n" + marked):
        assert rt.read_test(text) == rt.read_test(plain)
        assert rt.read_test(text)[0] == named


def test_a_test_line_quoted_in_a_fence_never_hides_that_none_was_written():
    assert rt.says_no_test(
        "```\nTEST: tests/test_a.py\n```\nTEST: none") is True


def test_a_marked_test_line_alone_names_no_test_so_the_step_is_asked_again():
    assert rt.read_test("**TEST:** tests/test_b.py") == ("", "", "")
