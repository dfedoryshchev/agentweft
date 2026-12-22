"""how the spec-files gate counts the lines a spec file gained, which line of
it each new one stands in for and where the lines it kept moved, held
exactly: each case here kills a mutant the gate's own tests let through."""
import pytest

from agentweft.guardrails import specfiles


@pytest.mark.parametrize("was, now, n", [
    ("a\nb", "a\nb", 0),
    ("a\nb", "a\nb\nc", 1),
    ("a\nb\nc", "x\na\nb\ny\nc", 2),
    ("a\nb\nc", "a\nB\nc", 0),
    ("a\nb\nc", "a\nB\nC2\nc", 1),
    ("a", "a\n\n\nb", 1),
    ("a b\nc", "a b\nc\nd", 1)],
    ids=["nothing", "a line at the end", "lines in two places",
         "a line rewritten", "a line rewritten as two",
         "blank lines left out", "a line with a space in it"])
def test_the_lines_a_spec_file_gained(was, now, n):
    assert specfiles.added(was, now) == n


def test_each_new_line_stands_in_for_the_line_it_rewrote_or_none():
    assert specfiles.became("a\nb\nc", "a\nB\nc\n\nd") == {2: "b", 5: None}


def test_a_kept_line_is_found_where_new_lines_moved_it():
    assert specfiles.stayed("a\nb", "x\na  \nb") == {2: 1, 3: 2}


@pytest.mark.parametrize("was, now, said", [
    ("  a\nb", "a\nb", {1: "  a"}),
    ("a\nb", "  a\nb", {1: "a"})],
    ids=["indentation taken off", "indentation put on"])
def test_a_line_whose_indentation_changed_is_a_line_rewritten(was, now, said):
    assert specfiles.became(was, now) == said


def test_an_indented_line_kept_is_found_where_it_moved():
    assert specfiles.stayed("  a", "x\n  a") == {2: 1}
