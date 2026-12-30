"""an end view as an operator reads it: a run cancelled while it waited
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
from agentweft.runner import front, leftred, summary, taskstate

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


def test_the_command_that_takes_the_change_home_is_a_block_of_its_own():
    home = front.TAKE_HOME.format(run="f-1")
    head = front.view(["# f f-1: done"], [], [], [
        (front.DOUBTS_LEFT, ["a junior is charged"])], [], spans=set(),
        home=home)
    assert head[-2:] == ["", home]
    show = show_of(ended("\n".join(head)))
    assert show.endswith("\n- a junior is charged\n\n" + home
                         + "\n\nhandoff: runs/f-1/handoff.md")
    assert front.open_items(head) == ["- a junior is charged"]


def test_a_doubt_on_a_full_head_is_in_the_view_and_the_rest_counted():
    head = front.view(["# f f-1: done"], [], [], [
        (front.WOULD_STOP, ["line %d" % n for n in range(30)]),
        ("not verified:", ["no browser was opened"]),
        (front.DOUBTS_LEFT, ["a junior is charged", "a lost book is not"])],
        [], spans=set())
    assert head[-1] == "(+2 " + front.MORE + ": 1 not verified, 1 doubt)"
    assert known_of(show_of(ended("\n".join(head)))) == [
        "- a junior is charged", "- and 2 more in the handoff"]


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


def doubted(line):
    head = "\n".join(["# f f-1: done", "", "## not done",
                      "doubts, left as they are:", line])
    return show_of(ended(head)).split("\n")


@pytest.mark.parametrize("line", [
    "- HTTP OPTIONS requests still answer 405 (worker)",
    "- the SIZE column is never read (patcher)",
    "- a file git marks CONFLICT is skipped (worker)",
    "- git prints CONFLICT: content, which nothing reads (worker)",
    "- a connection REFUSED twice is not tried again (tester)",
    "- the header is SIZE: 4 bytes, not 8 (worker)",
])
def test_a_line_of_the_work_that_holds_a_capital_word_stays_in_the_view(line):
    lines = doubted(line)
    assert line in lines, lines
    assert not any("more in the handoff" in l for l in lines), lines


@pytest.mark.parametrize("line", [
    "- OPTIONS: raise or return 0 (worker)",
    "- SIZE: small (planner)",
    "- `CONFLICT:` was not needed (worker)",
    "- the OPTIONS line names two answers (planner)",
    "- no SIZE line was given (planner)",
    "- the CONFLICT and REFUSED lines do not apply (worker)",
    "- RECOMMEND and OPTIONS were left out (planner)",
])
def test_a_shared_word_in_the_form_of_a_protocol_line_stays_in_the_handoff(
        line):
    lines = doubted(line)
    assert line not in lines, lines
    assert "- and 1 more in the handoff" in lines, lines


AFTER = '" - worker.md left it undone; patcher.md changed the product code' \
    ' after it'


def with_parts(parts, left=0, doubts=0):
    """the view's lines of a head with `parts` under the parts a step left."""
    head = front.view(
        ["# f f-1: done"], [], [], [
            (front.DOUBTS_LEFT, ["doubt %d" % i for i in range(doubts)]),
            (front.LOST_SEEN, [front.Observed('"' + p + AFTER, front.TAKEN_ON)
                               for p in parts])], [],
        part=["item %d" % i for i in range(left)], spans=set())
    return head, known_of(show_of(ended("\n".join(head))))


@pytest.mark.parametrize("count, more", [
    (1, []), (3, []),
    (4, ["- and 1 more of the parts a step left, in the handoff"]),
    (40, ["- and 37 more of the parts a step left, in the handoff"])])
def test_the_parts_a_step_left_are_three_at_most_then_counted(count, more):
    parts = ["part %d %s" % (i, "x" * 60) for i in range(count)]
    lines = ['- "' + p + AFTER for p in parts]
    head, know = with_parts(parts)
    kept = [l for l in head if l in lines]
    assert kept == lines[:len(kept)] and len(kept) >= min(count, 3)
    counted = "- (+%d %s)" % (count - len(kept), front.MORE)
    assert (counted in head) == (len(kept) < count)
    assert know == lines[:3] + more


def full_head(parts, early=(), long=200):
    """the head of a run with five doubts of `long` characters and `parts`
    left before the product code changed, `early` ones before a park."""
    doubts = [("doubt %d: " % i).ljust(long, "x") for i in range(5)]
    return doubts, front.view(
        ["# f f-1: done", "", "task: " + "the request in a line " * 8], [],
        [("worker did:", ["did %d %s" % (i, "y" * 150) for i in range(6)])],
        [(front.LOST_SEEN,
          [front.Observed('"' + p + AFTER, front.TAKEN_ON) for p in parts]
          + [front.Observed('"' + p + '" - x left it undone',
                            front.LEFT_EARLIER) for p in early]),
         (front.DOUBTS_LEFT, doubts)], ["gap %d" % i for i in range(6)],
        spans=set())


@pytest.mark.parametrize("long", [100, 215, 280])
@pytest.mark.parametrize("count, size, early", [
    (1, 60, 0), (12, 60, 0), (40, 60, 0), (3, 700, 0), (20, 60, 20)])
def test_the_parts_a_step_left_push_no_other_line_out(count, size, early,
                                                      long):
    without = full_head([], long=long)[1]
    named = [("part %02d " % i).ljust(size, "z") for i in range(count + early)]
    doubts, head = full_head(named[:count], named[count:], long)
    others = [l for l in head if "left it undone" not in l
              and l not in front.AS_LEFT and front.MORE not in l]
    assert others == [l for l in without if front.MORE not in l]
    assert "- none" not in head[head.index("## not done"):]
    shown = [l for l in head if "left it undone" in l]
    assert shown and shown[0] == '- "' + named[0] + AFTER
    cost = front.tokens([l for l in shown[1:]])
    assert cost <= max(front.PARTS_LEAST, front.BUDGET - front.tokens(without))
    left_out = sum(int(l.split()[1][2:]) for l in head
                   if l.startswith("- (+"))
    assert [l for l in head if l.startswith("(+")] == [
        l for l in without if l.startswith("(+")]
    assert left_out == count + early - len(shown)
    seen = show_of(ended("\n".join(head))).split("\n")
    assert [l for l in seen if l.startswith("- doubt")] == [
        l for l in show_of(ended("\n".join(without))).split("\n")
        if l.startswith("- doubt")]
    more = count + early - 3
    assert any(l == "- and %d more of the parts a step left, in the handoff"
               % more for l in seen) == (more > 0)


def test_the_parts_a_step_left_take_no_place_from_what_else_is_known():
    head, know = with_parts(["neg(2) returns 2"], left=5, doubts=1)
    assert know == ['- "neg(2) returns 2' + AFTER] + [
        "- item %d" % i for i in range(5)] + ["- and 1 more in the handoff"]


@pytest.mark.parametrize("part", [
    "the QUESTION form NEEDS a title", 'he said " - x left it undone',
    "<the line, word for word> is lost"])
def test_a_part_a_step_left_is_shown_whatever_words_it_holds(part):
    assert with_parts([part])[1] == ['- "' + part + AFTER]


@pytest.mark.parametrize("part", [
    '"the QUESTION form NEEDS a title" - patcher.md left it undone',
    '"SIZE: is dropped" - patcher.md left it undone: no HANDOFF of it'])
def test_work_left_undone_is_shown_whatever_words_it_holds(part):
    head = front.view(["# f f-1: done in part"], [], [], [
        (front.DOUBTS_LEFT, ["the NEEDS line above carries it (worker)"])], [],
        part=[part], spans=set())
    assert known_of(show_of(ended("\n".join(head)))) == [
        "- " + part, "- and 1 more in the handoff"]


def test_a_long_part_a_step_left_is_cut_and_what_is_said_of_it_is_not():
    [line] = with_parts(["the list " * 30 + "`neg` is wrong"])[1]
    assert line.endswith(" the list..." + AFTER) and len(line) < 210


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


DECIDED = ["- decided by the lead: What should total([]) return? calc.py:2 has"
           " no value for the empty case, and there is no spec.",
           "  its decision: return 0 (on record in decisions.md; it rules no"
           " spec line or test, and is the operator's to overrule)"]
RUNG = "  rung: worker.md found it, then the lead, architect.md, decided it"
DOUBT = ("- The test name still says \"does_not_raise_index_error\" but it now"
         " checks for 0. (worker)")
# the head a recorded fix-with-test run left, its lead asked by the worker
DECIDED_HEAD = "\n".join(
    ["# fix-with-test f-1: done - patcher.md: a guard now returns 0 first", "",
     "suite: 4 of 4 gates passed; red first: shown on patcher.md: 1 written"
     " first and red.", "", "## the one decision"] + DECIDED + [RUNG, "",
     "## why", "- none", "", "## not done", "doubts, left as they are:", DOUBT,
     "- (+1 " + front.MORE + ")"])


def known_of(show):
    lines = show.split("\n")
    lines = lines[lines.index("to know:") + 1:]
    return lines[:lines.index("")]


def test_the_lead_s_decision_is_first_of_what_the_operator_must_know():
    show = show_of(ended(DECIDED_HEAD))
    assert known_of(show) == DECIDED + [DOUBT, "- and 1 more in the handoff"]
    assert "waits on you:" not in show and RUNG not in show
    assert show.count("What should total([]) return?") == 1


def test_a_head_with_no_decision_reads_as_before():
    head = DECIDED_HEAD.replace("\n".join(DECIDED + [RUNG]),
                                front.NOTHING_WAITS)
    assert known_of(show_of(ended(head))) == [DOUBT,
                                              "- and 1 more in the handoff"]
    assert "decided" not in show_of(ended(head))


@pytest.mark.parametrize("opens", [front.LED, front.LED_HANDED,
                                   front.LED_DEPARTS])
def test_each_way_the_lead_decides_is_on_the_list(opens):
    head = DECIDED_HEAD.replace(front.LED, opens)
    assert known_of(show_of(ended(head)))[0] == \
        DECIDED[0].replace(front.LED, opens)


def test_decisions_come_before_a_cancelled_run_s_open_question():
    head = CANCELLED_HEAD.replace(WAITING, "\n".join(DECIDED + [WAITING]))
    know = known_of(show_of(ended(head, status=taskstate.CANCELLED)))
    assert know == DECIDED + ["- unanswered when cancelled: " + WAITING[2:],
                              "- total(None) is untested (patcher)"]


def test_a_decision_takes_no_place_from_the_work_left_undone():
    second = [l.replace("total([])", "total(None)") for l in DECIDED]
    head = DECIDED_HEAD.replace("\n".join(DECIDED), "\n".join(
        DECIDED + second)).replace("## the one decision", "\n".join(
            [front.LEFT] + ["- item %d" % i for i in range(5)]
            + ["", "## the one decision"]))
    assert known_of(show_of(ended(head))) == DECIDED + second + [
        "- item %d" % i for i in range(5)] + ["- and 2 more in the handoff"]


def test_a_decision_that_names_the_protocol_s_words_stays_on_the_list():
    asked = "- decided by the lead: is the RECOMMEND line or OPTIONS the answer?"
    head = DECIDED_HEAD.replace(DECIDED[0], asked)
    assert known_of(show_of(ended(head)))[0] == asked


def test_an_answer_the_operator_gave_is_not_told_to_them():
    answered = [front.ANSWERED + "which colour?",
                "  the answer: blue (on record in decisions.md, x)"]
    head = DECIDED_HEAD.replace("\n".join(DECIDED + [RUNG]),
                                "\n".join(answered))
    assert "which colour?" not in show_of(ended(head))


def test_a_replayed_run_s_decision_is_on_its_end_view():
    from pathlib import Path

    kept = json.loads((Path(__file__).parent / "golden" / "build-feature"
                       / "lead-decides.json").read_text(encoding="utf-8"))
    head = "\n".join(kept["handoff"])
    asked = next(l for l in kept["handoff"] if l.startswith(front.LED))
    lines = show_of(ended(head)).split("\n")
    assert lines[lines.index("to know:") + 1] == asked
    assert lines[lines.index(asked) + 1].startswith("  its decision: keep:"
                                                    " return the product")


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


@pytest.mark.parametrize("label, line", [
    (leftred.LEFT_RED, "- tests/test_state.py::test_next[DECIDED]: failed on"
     " assert None == 'DECIDED'"),
    (leftred.NAMED_RED, "- tests/test_vote.py::test_total: failed on KeyError:"
     " 'VERDICT'")], ids=["left red", "named by the stop"])
def test_a_test_left_red_is_shown_whatever_words_it_holds(label, line):
    head = "\n".join(["# f f-1: stopped", "", summary.NEEDS,
                      label + " (run once after the stop):", line])
    lines = show_of(ended(head)).split("\n")
    assert line in lines, lines
    assert not any("more in the handoff" in l for l in lines), lines


@pytest.mark.parametrize("line", [
    front.STALE_LINE.format(at="spec.md:4", line="a VERDICT line ends it"),
    front.BROKEN_LINE + "a reply opens with its VERDICT"],
    ids=["a spec line", "a convention"])
def test_a_line_the_run_did_not_wait_on_is_shown_whatever_words_it_holds(
        line):
    head = "\n".join(["# f f-1: done", "", front.OPEN[0], line])
    assert line in show_of(ended(head)).split("\n")
