"""lists a step writes are read the way it wrote them: notes in backquotes,
star bullets, quotes in any order, a heading that opens no block."""
import itertools
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import acceptance, fan, investigate, upkeep

NL = chr(10)


def test_a_file_whose_note_holds_backquotes_is_still_its_task_s():
    one, two = fan.tasks(NL.join([
        "TASK: move total", "FILES:",
        "- src/a.py (moves `total` to `src/b.py`)", "",
        "TASK: tidy a", "FILES:", "- `src/a.py`: only `total`"]))
    assert one.names("src/a.py") and one.names("src/b.py")
    assert two.files == ("src/a.py", "total")
    assert [[t.n for t in r] for r in fan.turns([one, two])] == [[1, 2]]


@pytest.mark.parametrize("mark", ["*", "+", "-"])
def test_sites_under_any_bullet_are_sites(mark):
    said = NL.join(["CAUSE: x", "SITES:", mark + " a.py:3 - x",
                    "  and the line after", mark + " b.py:2 - y"])
    assert investigate.sections(said)["SITES"] == [
        "SITES:", "- a.py:3 - x and the line after", "- b.py:2 - y"]
    assert "- b.py:2 - y" in investigate.handed(said)
    assert investigate.scope("{SCOPE}", said) == investigate.NAMED
    assert investigate.scope("{SCOPE}", "SITES:" + NL + mark + " none") == \
        investigate.REACHED


def page(quotes):
    return "".join('ITEM: "' + q + '"' + NL + "```" + NL + "x = 1" + NL + "```" + NL
                   for q in quotes)


def test_what_is_claimed_does_not_hang_on_the_order_of_the_items():
    first = "the total rounds up to a whole cent"
    refund = "the refund rounds up to a whole cent, and is logged"
    asked = NL.join(["do it:", "- " + first, "- " + refund])
    for quotes, left in (
            (["the total rounds up", "rounds up to a whole cent"], []),
            (["the total rounds up", "the refund rounds up"], []),
            (["the total rounds up"], [refund]),
            (["rounds up to a whole cent"], [refund])):
        for order in itertools.permutations(quotes):
            taken, unclaimed, refused = acceptance.count(page(order), asked)
            assert (len(taken), unclaimed, refused) == (
                len(quotes), left, []), order


@pytest.mark.parametrize("head", ["**FACTS**", "`FACTS`", "**FACTS:**"])
def test_a_marked_facts_heading_over_prose_is_no_block(head):
    assert upkeep.parse(head + NL + NL + "nothing to write this time.") == (
        None, "")
    # an item under it was meant to be written, so its loss is said
    assert upkeep.parse(head + NL + "retire: F-0002" + NL) == (
        None, "no END FACTS line")
