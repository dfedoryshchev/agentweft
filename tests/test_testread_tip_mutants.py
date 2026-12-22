"""what the result reader makes of the tally, a torn teardown, an exit 0, a
collection error and a junit file that lists more than it counts, held
exactly: each case here kills a mutant the reader's own tests let through."""
import subprocess
import sys
from pathlib import Path

import pytest

from agentweft.guardrails import testread
from agentweft.guardrails.testread import Case

REPO = Path(__file__).resolve().parent.parent
NL = "\n"
F = "tests/test_a.py"
T = F + "::test_one"


def junit(tmp_path, body):
    path = tmp_path / "results.xml"
    path.write_text("<testsuites>" + body + "</testsuites>", encoding="utf-8")
    return path


@pytest.mark.parametrize("console, counts", [
    ("", {}),
    ("== 1 passed, 1 warning in 0.10s ==", {"passed": 1}),
    ("== 2 failed, 3 warnings in 0.10s ==", {"failed": 2}),
    ("1 failed, 2 skipped, 3 subtests passed in 0.36s",
     {"failed": 1, "skipped": 2}),
    ("3 subtests passed, 1 error in 0.36s", {"error": 1})],
    ids=["no tally", "one warning", "warnings", "subtests last",
         "subtests first"])
def test_the_tally_counts_tests_and_no_warnings_or_subtests(console, counts):
    assert testread.tally_of(console) == counts


def test_a_method_torn_after_failing_is_found_by_its_class_and_name():
    console = NL.join([
        "____________ ERROR at teardown of TestBox.test_m ____________",
        "== 1 failed, 1 error in 0.10s =="])
    test = F + "::TestBox::test_m"
    assert testread.torn_after_failing(console, test)
    assert not testread.torn_after_failing(console, F + "::TestBox::test_n")
    assert testread.read_exit(1, console, test) == Case(
        "FAILED", "call", "", console)


def test_a_failed_line_is_read_over_the_tally():
    console = NL.join(["FAILED " + T + " - boom",
                       "== 1 failed in 0.10s =="])
    assert testread.read_exit(1, console, T) == Case(
        "FAILED", "call", "boom", console)


def test_a_pass_with_nothing_printed_keeps_no_text():
    assert testread.read_exit(0, "", T) == Case("PASSED", "call", "", "")
    assert testread.read_exit(0, None, T) == Case("PASSED", "call", "", "")


@pytest.mark.parametrize("console, state", [
    ("\x1b[33m== 1 skipped in 0.01s ==\x1b[0m", "SKIPPED"),
    ("== 1 passed, 1 skipped in 0.01s ==", "PASSED"),
    ("== 1 xpassed, 1 skipped in 0.01s ==", "PASSED"),
    ("1 skipped, 2 subtests passed in 0.01s", "SKIPPED")],
    ids=["a coloured skip", "a pass beside a skip", "an xpass beside a skip",
         "a skip after its subtests passed"])
def test_an_exit_0_is_read_by_its_tally(console, state):
    assert testread.unran_green(console) == state


LONG = 200000
READERS = {
    "tally_of": "testread.tally_of(text)",
    "unran_green": "testread.unran_green(text)",
    "read_exit": "testread.read_exit(1, text, 'tests/test_a.py::test_a')",
    "fixture_missing": "testread.fixture_missing(testread.Case("
                       "'ERROR', 'setup', '', text))",
    "no_test_ran": "command_gate.no_test_ran(['pytest'], text)",
    "red_named": "command_gate.red_named(text)"}
SHAPES = {
    "numbers": "' '.join(map(str, range(1000, 1000 + n // 5)))",
    "one long number": "'1' * n",
    "counts that never end": "'1 a, ' * (n // 5)",
    "a tally, then a long number": "'== 1 failed in 0.10s == ' + '1' * n",
    "a tally of words, then a long number": "'1 ' + 'a' * n + ' in ' + '1' * n",
    "blank lines": "chr(10) * n",
    "spaces": "' ' * n + '!'",
    "rules": "'=' * n + '!'"}


@pytest.mark.parametrize("reader", sorted(READERS))
def test_a_reading_of_a_console_takes_no_longer_than_its_length(reader):
    # in a process of its own: a pattern that hangs cannot be stopped here
    said = NL.join(["from agentweft.guardrails import testread",
                    "from agentweft.guardrails.gates import command_gate",
                    "n = " + str(LONG)] + [
        "text = " + text + NL + READERS[reader] + NL + "print("
        + repr(shape) + ", flush=True)" for shape, text in SHAPES.items()])
    done = subprocess.Popen([sys.executable, "-c", said], cwd=str(REPO),
                            stdout=subprocess.PIPE, text=True)
    try:
        out = done.communicate(timeout=60)[0]
    except subprocess.TimeoutExpired:
        done.kill()
        out = done.communicate()[0]
    assert out.splitlines() == list(SHAPES)


def test_the_tally_is_looked_for_at_the_end_of_a_long_console():
    filler = ("x" * 99 + NL) * (testread.TALLY_FROM // 100 + 1)
    assert testread.tally_of("1 failed in 1s" + NL + filler) == {}
    assert testread.tally_of(filler + "1 failed in 1s") == {"failed": 1}
    cut = "x" * 9 + "1 failed in 1s"
    end = NL + "x" * (testread.TALLY_FROM - len(cut) + 8)
    assert testread.tally_of(cut + end) == {}


def test_a_tally_alone_with_one_failed_is_a_failed_call():
    assert testread.failed_in_call(1, "== 1 failed in 0.10s ==", T)


@pytest.mark.parametrize("line, test, said", [
    (F + "::test_one[a] - see x[1] - y", F + "::test_one", "see x[1] - y"),
    (F + "::test_one - a - b", F, "a - b"),
    (F + "::test_one", F, "")],
    ids=["the first close of a parameter", "the first dash after the name",
         "a test of the file with no message"])
def test_a_message_starts_where_the_first_mark_says(line, test, said):
    assert testread.named(line, test) == said


def test_a_collection_error_with_no_e_line_says_its_last_line(tmp_path):
    text = "Traceback:" + NL + "  first" + NL + "last words"
    path = junit(tmp_path, '<testsuite tests="1"><testcase classname=""'
                 ' name="tests.test_a"><error message="x">' + text
                 + "</error></testcase></testsuite>")
    assert testread.read(path, [F]) == {
        F: Case("ERROR", "collection", "last words", text)}


def test_a_later_suite_that_lists_more_than_it_counts_is_still_read(
        tmp_path):
    path = junit(tmp_path, '<testsuite name="a"></testsuite>'
                 '<testsuite tests="1">'
                 '<testcase classname="tests.test_a" name="test_one"/>'
                 '<testcase classname="tests.test_a" name="test_two"/>'
                 "</testsuite>")
    assert testread.read(path, [F]) is None


@pytest.mark.parametrize("cases", [
    '<testcase classname="tests.test_a.A" name="test_one"/>'
    '<testcase classname="tests.test_a.B" name="test_one"/>',
    '<testcase classname="tests.test_a" name="test_one"/>'
    '<testcase classname="tests.test_a" name="test_two"/>'],
    ids=["one name in two classes", "two names in one class"])
def test_each_case_counts_toward_the_listed(tmp_path, cases):
    path = junit(tmp_path, '<testsuite tests="1">' + cases + "</testsuite>")
    assert testread.read(path, [F]) is None
