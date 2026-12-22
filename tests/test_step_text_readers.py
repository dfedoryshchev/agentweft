"""the readers of a step's own text, held to what the fuzz round found: a
step's text comes from a model, so a reader never raises on it, never takes
minutes on it, and never reads a thing that is not there."""
import time

from agentweft.runner import ruling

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
