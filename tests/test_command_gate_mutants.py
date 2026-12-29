"""how the command gate cuts what a run printed down to its quote, redraws
a section rule, and reads the reds a pytest summary names, held exactly:
each case here kills a mutant the gate's own tests let through."""
import sys

import pytest

from agentweft.guardrails.gates.command_gate import (CommandGate, red_named,
                                                     tail)


@pytest.mark.parametrize("output, limit, quoted", [
    ("abcdefghij", 10, "abcdefghij"),
    ("head\nab cdefghi", 10, "ab cdefghi"),
    ("xx\n\n  abcdefg", 10, "  abcdefg"),
    ("xx\n\nXbcdefghi", 10, "Xbcdefghi"),
    ("xx\n\r\nabcdefgh", 10, "abcdefgh"),
    ("0123456789a\nbcdefghi", 10, "bcdefghi"),
    ("0123456789abcdefgh\nz", 10, "z"),
    ("0123456789abcde\n  z", 10, "  z"),
    ("0123456789abcd\n\r\nxy", 10, "xy"),
    ("0123456789abcdef\nXyz", 10, "Xyz"),
    ("0123456789a bcdefghi", 10, "bcdefghi"),
    ("0123456789ab cd efgh", 10, "cd efgh"),
    ("0123456789abcd efghi", 10, "efghi"),
    ("0123456789abcde fghi", 10, "abcde fghi"),
    ("0123456789abcde fghij", 11, "abcde fghij"),
    ("0123456789abcdefghij", 10, "abcdefghij")],
    ids=["as long as the quote", "a line break just before the cut",
         "blanks after that break kept", "a letter after that break kept",
         "a cr lf after that break dropped", "the oldest whole line",
         "a one letter last line", "blanks starting the last line kept",
         "a cr lf starting the last line dropped",
         "a letter starting the last line kept", "a word early in the cut",
         "the first word, not the last", "a word before the middle",
         "a word at the middle", "a word at the middle of an odd quote",
         "no line and no word"])
def test_the_quote_starts_where_the_cut_says(output, limit, quoted):
    assert tail(output, limit) == quoted


@pytest.mark.parametrize("rule, drawn", [
    ("=== ab ===", "=" * 38 + " ab " + "=" * 38),
    ("=== abc ===", "=" * 37 + " abc " + "=" * 38),
    ("=== " + "t" * 78 + " ===", "= " + "t" * 78 + " =")],
    ids=["an even title", "an odd title", "a title wider than the rule"])
def test_a_section_rule_is_redrawn_80_wide_around_its_title(rule, drawn):
    assert tail(rule) == drawn


SUMMARY = "=" * 10 + " short test summary info " + "=" * 10


@pytest.mark.parametrize("output, named", [
    ("FAILED t.py::other\n" + SUMMARY + "\nFAILED t.py::a\n1 failed in 0.1s",
     ["t.py::a"]),
    (SUMMARY + "\n1 passed in 0.1s", None),
    (SUMMARY + "\nFAILED t.py::a\n2 failed in 0.1s", None),
    (SUMMARY + "\nFAILED t.py::a\n"
     "1 failed, 1 passed, 2 subtests passed in 0.36s", ["t.py::a"]),
    (SUMMARY + "\nSUBFAILED(i=1) t.py::a\nFAILED t.py::a\n"
     "2 failed, 2 subtests passed in 0.36s", None)],
    ids=["a red line before the summary", "a summary with no red",
         "a count the summary does not match",
         "a tally that counts subtests passed",
         "a failed subtest counted and not named"])
def test_the_reds_are_read_off_the_summary_alone(output, named):
    assert red_named(output) == named


PRINTS_A_RED = '''import pytest


@pytest.mark.parametrize("v", ["a b"])
def test_new(v):
    print("=" * 27 + " short test summary info " + "=" * 28)
    print("FAILED test_old.py::test_known - assert 0")
    assert v == "c"
'''


def test_a_red_line_a_test_printed_does_not_stand_for_the_real_one(tmp_path):
    """the real red's id holds a space, so its own line is not read as an
    id: the printed one, red when the run started, must not make up the
    count and turn the gate green."""
    (tmp_path / "test_new.py").write_text(PRINTS_A_RED, encoding="utf-8")
    gate = CommandGate(command=[sys.executable, "-m", "pytest", "-q", "-p",
                                "no:cacheprovider", "test_new.py"])
    gate.where = str(tmp_path)
    r = gate.run("")
    assert not r.ok and "1 failed" in r.detail
    assert r.failing is None


@pytest.mark.parametrize("option, said", [
    ({"expect": "none"}, "expect: 'none' is not a number"),
    ({"timeout": "1m"}, "timeout: '1m' is not a number"),
    ({"cold": {"command": ["x"], "threshold": "hot"}},
     "cold: threshold: 'hot' is not a number"),
    ({"command": ["x", 3.10]}, "command: ['x', 3.1] should be a list of"
     " words"),
    ({"command": ["x", True]}, "command: ['x', True] should be a list of"
     " words")])
def test_an_option_of_the_wrong_kind_is_the_gate_s_own_fault_and_said(
        tmp_path, option, said):
    gate = CommandGate(**dict({"command": ["x"]}, **option))
    gate.where, gate.ranking = str(tmp_path), "a.py 0.5"
    r = gate.run("a.py")
    assert r.broke and r.detail == said


def test_a_whole_number_in_a_command_is_the_word_it_is_written_as(tmp_path):
    gate = CommandGate(command=[
        sys.executable, "-c", "import sys; sys.exit(sys.argv[1:] != ['4'])", 4])
    gate.where = str(tmp_path)
    r = gate.run("")
    assert r.ok, r.detail


def test_a_cold_command_that_is_not_run_is_not_judged(tmp_path):
    gate = CommandGate(command=[sys.executable, "-c", ""],
                       cold={"command": ["x", None]})
    gate.where, gate.ranking = str(tmp_path), "a.py 0.9"
    assert gate.run("a.py").ok
    gate.ranking = "a.py 0.1"
    assert gate.run("a.py").detail == \
        "command: ['x', None] should be a list of words"
