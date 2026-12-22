"""where the word-led cite patterns of the ruling find their matches, held
exactly: each case here kills a mutant the ruling's own tests let
through."""
import pytest

from agentweft.runner.ruling import MARKED, NAMED_TEST, Words


def spans(words, text):
    return [m.span() for m in words.finditer(text)]


@pytest.mark.parametrize("text, found", [
    ("a.py:3", [(0, 6)]),
    ("see a.py:3 and b/c.py:4-5", [(4, 10), (15, 25)]),
    ("(a.py:3),`b.py:4'", [(1, 7), (10, 16)]),
    ("x" * 50 + "a.py:3", [(0, 56)]),
    ("a.py:3:b.py:4", [(0, 6), (7, 13)]),
    ("no cite here", []),
    ("", [])],
    ids=["alone", "two among words", "after each kind of mark",
         "at the end of a long word", "one right after another",
         "none", "nothing"])
def test_a_cite_is_found_at_a_word_s_start_or_where_the_last_ended(
        text, found):
    assert spans(MARKED, text) == found


def test_a_match_inside_a_word_is_not_tried():
    assert spans(Words(r"b"), "ab b") == [(3, 4)]


def test_an_empty_match_is_not_a_cite():
    assert spans(Words(r"(?=b)"), "a b") == []


def test_a_named_test_is_found_and_the_first_is_the_search():
    text = "ran tests/test_a.py::test_one and tests/test_b.py::T::t[x]"
    assert [m.group(0) for m in NAMED_TEST.finditer(text)] == [
        "tests/test_a.py::test_one", "tests/test_b.py::T::t[x]"]
    assert NAMED_TEST.search(text).group(0) == "tests/test_a.py::test_one"
    assert NAMED_TEST.search("nothing named") is None
