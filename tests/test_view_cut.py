"""a line the head cut short reaches the end view cut at a word boundary:
never inside a word, a code span or a link, with no backtick left open
(an operator reported a line that ended "on `total([]...")."""
import pytest

from agentweft.clients.claude_code import render

I = chr(0xef)
NON_ASCII = ("- caf" + chr(0xe9) + " cr" + chr(0xe8) + "me br" + chr(0xfb) + "l"
             + chr(0xe9) + "e")
CUTS = [
    ("- The options are: the operator rules on `total([]...",
     "- The options are: the operator rules on..."),
    ("- the parser keeps the separ...", "- the parser keeps the..."),
    ("- see [the spec](docs/spec.md#sepa...", "- see..."),
    ("- `a b` then `c d...", "- `a b` then..."),
    ("- ``x ` y`` and ``z ...", "- ``x ` y`` and..."),
    (NON_ASCII + " na" + I + "v...", NON_ASCII + "..."),
    ("- " + "x" * 40 + "...", "- " + "x" * 40 + "..."),
    ("- `" + "x" * 40 + "...", "- `" + "x" * 40 + "`..."),
    ("  raised by patcher; cites spec.md:4, spec.md:9-1...",
     "  raised by patcher; cites spec.md:4,..."),
]
WHOLE = [
    "- the parser keeps the separator (worker)",
    "- total([]) returns `0`",
    "- wait...",
    "- it says `a...b` is a range",
    "",
]


@pytest.mark.parametrize("line, want", CUTS)
def test_a_cut_line_ends_at_a_word_outside_code_and_links(line, want):
    assert render.clipped(line) == want


@pytest.mark.parametrize("line", WHOLE)
def test_a_line_that_was_not_cut_is_left_as_it_is(line):
    assert render.clipped(line) == line


def test_his_to_know_line_reaches_the_view_cut_at_a_word():
    head = "\n".join(["# f f-1: done", "", "## not done",
                      "doubts, left as they are:",
                      "- The options are: the operator rules on `total([]..."])
    know = render.view(head)[0]
    assert know == ["to know:", "- The options are: the operator rules on..."]


@pytest.mark.parametrize("line, want", [
    ("- the reader takes [a, b and then drops each line that follows it in th"
     "...", "- the reader takes [a, b and then drops each line that follows it"
     " in..."),
    ("- `x` is read as x[1 and the rest of the ro...",
     "- `x` is read as x[1 and the rest of the..."),
    ("- see the notes and [the long name of a page](docs/pag...",
     "- see the notes and...")],
    ids=["a list never closed", "an index never closed", "a link"])
def test_a_bracket_that_opens_no_link_cuts_no_words_off(line, want):
    assert render.clipped(line) == want
