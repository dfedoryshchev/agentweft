"""the head's open items are one registered reading (`front.open_items`): the
top-level items of the default view's `## the one decision` that wait on the
person or were not waited on, and every top-level item under `## not done`;
never a decided line, an answer, a line under `## why` or the full record. a
count of "an item a later step answered, shown open" is taken over these
lines and no others, so two readers count the same part of the head."""
import sys

sys.path.insert(0, ".")
from agentweft.runner import front

NL = chr(10)
HEAD = [
    "# flow r: done - worker.md: added mul",
    "",
    "## the one decision",
    front.ANSWERED + "keep a float?",
    "  the answer: keep (on record in decisions.md, 12:00)",
    front.LED + "round 2.5?",
    "  rung: worker.md asked, then the lead, planner.md, decided it",
    front.LEAD_FIXED + "raw LF in the error (reviewer)",
    front.HELD_FIXED + "TASK.md:3 already broken at a.py:30",
    "- should --until take a date?",
    "  recommendation: a date",
    "",
    "## why",
    "worker did:",
    "- added mul",
    "",
    "## not done",
    "not verified:",
    "- mul(-1, 3) is not tried (worker)",
    "found beside the change, not fixed:",
    "- stats.py:30 rounds down (reviewer)",
    "",
    "## product gaps",
    "- none",
    "",
    "## full record",
    "## the one decision",
    "- a line of the record (worker)",
]


def test_the_open_items_are_the_waiting_questions_and_not_done():
    assert front.open_items(HEAD) == [
        "- should --until take a date?",
        "- mul(-1, 3) is not tried (worker)",
        "- stats.py:30 rounds down (reviewer)"]


def test_nothing_waiting_has_no_open_item():
    head = ["# flow r: done", "", "## the one decision", front.NOTHING_WAITS,
            "", "## not done", "- none", "", "## full record"]
    assert front.open_items(head) == []


def test_an_open_item_whose_words_start_with_none_is_open():
    head = ["# flow r: done", "", "## the one decision", front.NOTHING_WAITS,
            "", "## not done", "found beside the change, not fixed:",
            "- None is returned by parse() on an empty file (reviewer)", "",
            "## full record"]
    assert front.open_items(head) == [
        "- None is returned by parse() on an empty file (reviewer)"]


def test_a_head_with_no_sections_has_no_open_item():
    assert front.open_items([]) == []
    assert front.open_items(["# flow r: done"]) == []
