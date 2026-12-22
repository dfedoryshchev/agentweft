"""how the retro's fence counts an edit's lines, reads a file's text and
finds a link on the way to a path, held exactly: each case here kills a
mutant the fence's own tests let through."""
import pytest

from agentweft.guardrails import retrofence
from conftest import link_folder


@pytest.mark.parametrize("was, has, counted", [
    (b"a\nb\nc\n", b"a\nb\nc\n", (0, 0)),
    (b"a\nb\nc\n", b"a\nx\ny\nc\n", (2, 1)),
    (b"a\nb\nc\nd\n", b"a\nc\n", (0, 2)),
    (b"a\nb\nc\nd\ne\n", b"x\nb\nc\nd\ny\n", (2, 2)),
    (None, b"a\nb\n", (3, 0))],
    ids=["no change", "two lines for one", "two lines out",
         "two hunks apart", "a new file"])
def test_an_edit_is_counted_in_lines_added_and_taken_out(was, has, counted):
    assert retrofence.counts(was, has) == counted


def test_the_lines_an_edit_adds_are_read_whole():
    assert retrofence.added_lines(b"a\nb\n", b"a\n+b\nb\n") == ["+b"]
    assert retrofence.added_lines(b"a\nb\nc\nd\ne\n",
                                  b"x\nb\nc\nd\ny\n") == ["x", "y"]


def test_a_files_text_is_its_lines_with_windows_ends_read_as_one():
    assert retrofence.text_of(b"a b\r\nc\xff") == ["a b", "c\ufffd"]
    assert retrofence.text_of(None) == []


def test_the_first_link_on_the_way_to_a_path(tmp_path):
    (tmp_path / "real" / "deep").mkdir(parents=True)
    (tmp_path / "pkg").mkdir()
    link_folder(tmp_path / "pkg" / "out", tmp_path / "real")
    assert retrofence.linked_way(tmp_path, "pkg/out/deep/a.py") == "pkg/out"
    assert retrofence.linked_way(tmp_path, "pkg/a.py") == ""
    link_folder(tmp_path / "top", tmp_path / "real")
    assert retrofence.linked_way(tmp_path, "top/a.py") == "top"
    assert retrofence.linked_way(tmp_path, "top/deep/a.py") == "top"


@pytest.mark.parametrize("has", [
    b"a\n++token=sk-abcdefghijklmnopqrstuvwx\n",
    b"a\n+++ b/notes\n"],
    ids=["a line that starts with two plus signs",
         "a line that reads like a diff header"])
def test_an_added_line_that_starts_with_plus_signs_is_still_read(has):
    assert retrofence.added_lines(b"a\n", has) == [has.decode()[2:-1]]


def test_a_line_of_dashes_or_plus_signs_is_counted_like_any_other():
    assert retrofence.counts(b"a\n-- note\n", b"a\n++i;\n") == (1, 1)
