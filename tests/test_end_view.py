"""the end view his aw-try7 round read wrong: a run cancelled while it waited
waits on nothing, so its view has no "waits on you:" and says the question
went unanswered under "to know:"; the count of what is left out comes after
the last item, once; each block stands apart by a blank line, so a markdown
view never folds "to know:" or "handoff:" into the item above it; and the
session prints `show` once, never the data under the result's first line."""
import json
import re
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
import pytest

from agentweft.clients.claude_code import ClaudeCode
from agentweft.mcp import server
from agentweft.runner import front, taskstate

WAITING = "- should total on non-empty lists of non-numbers raise TypeError?"
CANCELLED_HEAD = "\n".join([
    "# fix-with-test f-1: cancelled at patcher.md by relayed:claude-code",
    "", "## the one decision", WAITING, "  raised by patcher",
    "  recommendation: raise TypeError", "",
    "## not done", "doubts, left as they are:",
    "- total(None) is untested (patcher)"])


@pytest.fixture(autouse=True)
def no_file(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "operator_mcp", lambda: {})
    monkeypatch.setattr("agentweft.runner.state.RUNS", tmp_path / "runs")
    monkeypatch.setattr(server, "policed", lambda found: False)
    monkeypatch.setattr(server, "words", lambda found, client=None: None)


def ended(head, status=taskstate.COMPLETED, **more):
    found = {"run": "f-1", "leg": "f-2", "flow": "fix-with-test",
             "status": status, "reason": None, "exit": 0, "outcome": "done",
             "head": head, "handoff": {"md": "runs/f-1/handoff.md",
                                       "json": None},
             "questions": [], "decided_for_you": [], "cost": None}
    found.update(more)
    return found


def show_of(found):
    return server.unfolded(server.called(found, client=ClaudeCode()))["show"]


def test_a_cancelled_run_waits_on_nothing_and_names_its_unanswered_question():
    show = show_of(ended(CANCELLED_HEAD, status=taskstate.CANCELLED,
                         reason=taskstate.INTERRUPTED,
                         outcome="stopped: interrupted"))
    assert "waits on you:" not in show
    lines = show.split("\n")
    know = lines.index("to know:")
    assert lines[know + 1] == "- unanswered when cancelled: " + WAITING[2:]
    assert "- total(None) is untested (patcher)" in lines[know:]
    assert "recommendation: raise TypeError" not in show


def test_a_completed_run_still_says_what_waits_on_the_operator():
    head = CANCELLED_HEAD.replace("cancelled at patcher.md by relayed:"
                                  "claude-code", "done")
    show = show_of(ended(head))
    assert "waits on you:" in show.split("\n")
    assert "unanswered when cancelled" not in show


def test_the_count_of_more_comes_after_the_last_item_once():
    head = "\n".join(["# f f-1: done", "", front.LEFT, "- left a", "",
                      "## not done", "doubts, left as they are:",
                      "- doubt a (worker)", "- (+3 " + front.MORE + ")",
                      front.BESIDE_LEFT, "- a.py:9 divides by zero (patcher)"])
    lines = show_of(ended(head)).split("\n")
    know = lines[lines.index("to know:") + 1:]
    know = know[:know.index("")] if "" in know else know
    assert know == ["- left a", "- doubt a (worker)",
                    "- a.py:9 divides by zero (patcher)",
                    "- and 3 more in the handoff"], lines
    assert sum("more in the handoff" in l for l in lines) == 1


@pytest.mark.parametrize("line", [
    "- It is folded into the QUESTION. (planner)",
    "- the NEEDS line above carries it (worker)",
    "- left to the HANDOFF block (tester)",
    "- RECOMMEND and SIZE were not given (patcher)",
    "- ASSUMED: the parser owns it (planner)",
])
def test_a_line_that_only_speaks_the_protocol_never_reaches_the_view(line):
    head = "\n".join(["# f f-1: done", "", "## not done",
                      "doubts, left as they are:",
                      "- bool counts as numeric? (planner)", line])
    lines = show_of(ended(head)).split("\n")
    assert line not in lines, lines
    assert "- bool counts as numeric? (planner)" in lines
    assert "- and 1 more in the handoff" in lines, lines


def test_a_lowercase_word_that_names_no_protocol_stays():
    head = "\n".join(["# f f-1: done", "", "## not done",
                      "doubts, left as they are:",
                      "- the question of bool stays open (planner)",
                      "- sizes over 2 GB are untested (tester)"])
    lines = show_of(ended(head)).split("\n")
    assert "- the question of bool stays open (planner)" in lines
    assert "- sizes over 2 GB are untested (tester)" in lines
    assert not any("more in the handoff" in l for l in lines), lines


def test_past_the_most_the_count_adds_what_the_head_already_counted():
    head = "\n".join(["# f f-1: done", "", front.LEFT]
                     + ["- item %d" % i for i in range(6)]
                     + ["- (+2 " + front.MORE + ")"])
    lines = show_of(ended(head)).split("\n")
    assert "- and 3 more in the handoff" in lines
    assert lines[lines.index("- and 3 more in the handoff") - 1] == "- item 4"


def test_every_block_stands_apart_so_markdown_folds_none_into_an_item():
    lines = show_of(ended(CANCELLED_HEAD.replace(
        "cancelled at patcher.md by relayed:claude-code", "done"))).split("\n")
    for label in ("waits on you:", "to know:"):
        assert lines[lines.index(label) - 1] == "", lines
    handoff = [i for i, l in enumerate(lines) if l.startswith("handoff: ")]
    assert handoff and lines[handoff[0] - 1] == "", lines
    for line in lines:
        assert line == "" or re.match(r"^(?:  )?\S", line), line


COMMAND = "agentweft fix-with-test --resume f-1"
STOPPED = ("- stopped: gate failed at patcher.md - red-test: exit 1, wanted 0:"
           " FAILED test_calc.py::test_total_empty_list")
FAILED_HEAD = "\n".join([
    "# fix-with-test f-1: failed at patcher.md", "", "## the one decision",
    STOPPED, "  " + front.CARRY, "", "## not done",
    "- not done: the run stopped at patcher.md, which runs again when carried"
    " on; what carries it on is under needs the operator", "",
    "## full record", "", "## needs the operator",
    "- the red test still fails", "", "to carry on", "  " + COMMAND])


def test_a_failed_run_s_view_never_points_at_a_section_it_does_not_show():
    show = show_of(ended(FAILED_HEAD, status=taskstate.FAILED, exit=1,
                         reason="gate_failed"))
    lines = show.split("\n")
    assert "needs the operator" not in show and "below" not in show, lines
    waits = lines[lines.index("waits on you:") + 1:]
    assert waits[:2] == [STOPPED, "  to carry on: " + COMMAND], lines


def test_a_stop_whose_head_lost_its_command_names_the_handoff_for_it():
    head = FAILED_HEAD.split("\n## full record")[0]
    show = show_of(ended(head, status=taskstate.FAILED, exit=1))
    lines = show.split("\n")
    assert "needs the operator" not in show and "below" not in show, lines
    waits = lines[lines.index("waits on you:") + 1:]
    assert waits[:2] == [STOPPED, "  to carry on: the command is in the"
                         " handoff"], lines


def test_a_declined_run_s_view_says_nothing_carries_it_on_in_itself():
    head = FAILED_HEAD.replace(front.CARRY, front.DECLINED)
    show = show_of(ended(head, status=taskstate.COMPLETED))
    lines = show.split("\n")
    assert "needs the operator" not in show and "below" not in show, lines
    waits = lines[lines.index("waits on you:") + 1:]
    assert waits[:2] == [STOPPED, "  nothing carries it on."], lines


def test_a_stop_whose_recommendation_holds_the_command_says_it_once():
    head = FAILED_HEAD.replace(
        "  " + front.CARRY, "  " + front.CARRY + "\n  recommendation: raise"
        " the cap and carry on: " + COMMAND + " --max-usd 4")
    lines = show_of(ended(head, status=taskstate.FAILED)).split("\n")
    waits = lines[lines.index("waits on you:") + 1:]
    assert waits[:2] == [STOPPED, "  recommendation: raise the cap and carry"
                         " on: " + COMMAND + " --max-usd 4"], lines


def test_the_skill_prints_show_once_and_never_the_data_block():
    from test_supervisor_skill import item

    eight = " ".join(item(8).split())
    assert "print `show` once, as it is" in eight
    assert "At an end the text under the result's first line is `show`" \
        " itself, with no data around it: print it once, never a second" \
        " time." in eight


def test_the_box_shows_the_line_alone_and_the_data_is_below_the_fold():
    got = server.called(ended(CANCELLED_HEAD), client=ClaudeCode())
    text = got["content"][0]["text"]
    first = text.split("\n")[:3]
    assert "{" not in "".join(first) and first[1:] == ["", ""]
    below = text.split(server.FOLD, 1)[1]
    assert below == server.unfolded(got)["show"] and "{" not in below
