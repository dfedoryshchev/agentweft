"""the readers of a step's own text, held to what the fuzz round found: a
step's text comes from a model, so a reader never raises on it, never takes
minutes on it, and never reads a thing that is not there."""
import time

import pytest

from agentweft.runner import question, ruling

LONG = "?" * 100000


def quick(fn, *args):
    started = time.monotonic()
    got = fn(*args)
    # a cap far above the milliseconds these take, far below the minute a
    # pattern that tries every start of a long word takes
    assert time.monotonic() - started < 5
    return got


def test_a_mark_with_a_long_word_in_it_is_read_at_once():
    assert quick(ruling.mark_lines, "spec: breaks " + LONG + " a.md:3") == \
        {("breaks", "a.md", 3)}


def test_a_test_question_with_a_long_word_in_it_is_read_at_once():
    assert quick(ruling.question_ids, "NEEDS: " + LONG + " t/test_a.py::"
                 "test_b fails", ["t/test_a.py"]) == ["t/test_a.py::test_b"]


@pytest.mark.parametrize("text", [
    "Is this one of many known flakes or a real failure?",
    "Is it one of several causes, or the only one?",
    "Pick either side or the middle?",
    "Should either side of the call change, or neither?",
])
def test_a_cue_that_opens_no_list_reads_no_answers(text):
    assert question.offered(text) == []
