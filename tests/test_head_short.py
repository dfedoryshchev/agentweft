"""the head a person reads by default: at most front.MOST_LINES lines, each
whole, with one line at its end that counts what is only in the record. its
title is the state, the request's own first line and the run's own figures,
never a step's sentence.
"""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import front, handoff, summary

NL = chr(10)
# lines the late-fees run of 2026-12-28 left, as its steps wrote them
DID = ("The member page now shows late fees: a line on each loan card that has a"
       " fee, and a total in the summary that includes returned loans. The 14"
       " given tests and the rest of the suite pass")
TASK = ("Show late fees on the member page." + NL + NL
        + "The desk works the fee out by hand today and gets it wrong.")
BECAUSE = [
    "`daysLate(loan, today)` counts to whatever day it is given and stops at 0,"
    " so passing the return date gives the returned-book count",
    "The library's other numbers are kept as named constants in one file",
    "With no fee the summary must have exactly two `p` items, so the line is"
    " left out rather than left empty"]
UNSEEN = ["how the lines look in a browser - this step has no browser",
          "type checking of the new code and tests - no type check was run"]
DOUBTS = ["unsure whether a return date after today can occur: the fee then"
          " counts to that date. Options: leave it, or stop at today"]
SPEND = "7 calls, 1314697 tokens counted, $3.0673 priced, reported $3.0673"
CHANGES = {"git": True, "commits": [], "status": [
    " M src/shared/config/rules.ts", "?? src/entities/loan/lib/lateFee.ts"],
    "files": [("src/shared/config/rules.ts", 2, 0, "uncommitted"),
              ("src/entities/loan/lib/lateFee.ts", 8, 0, "untracked")]}


def a_pass(role, writes="", **sections):
    said = ["HANDOFF"]
    for name, items in sections.items():
        said.append(name.upper().replace("_", " ") + ":")
        said.extend("- " + i for i in items)
    p = summary.a_pass(role + ".md", role, 100.0, handoff.parse(NL.join(
        said + ["END HANDOFF", ""])), [], False, "ok", "")
    return dict(p, writes=writes)


def fees(many=1, **how):
    """-> the late-fees run's handoff, its step lines `many` times over."""
    more = [n + " (" + str(k) + ")" for k in range(many) for n in BECAUSE]
    passes = [a_pass("planner", because=more, not_verified=UNSEEN * many),
              a_pass("worker", "product", did=[DID], because=more),
              a_pass("tester", did=["The case across the clock change has a"
                                    " test"], doubts=DOUBTS, assumed=more)]
    return summary.build("build-feature-1", "build-feature", TASK, passes,
                         how.pop("changes", CHANGES), [], SPEND, clock={
                             "wall": 1021.2, "gates": 69.5, "runner": {}},
                         **how)


def head_of(lines):
    return lines[:lines.index("## full record")]


def test_the_title_is_the_state_the_request_and_the_run_s_own_figures():
    lines = fees()
    assert lines[0] == (
        "# build-feature build-feature-1: done - Show late fees on the member"
        " page. 17 min, $3.07, nothing staged, 0 commits")
    assert "member page now shows" not in lines[0]


def test_what_is_staged_and_committed_is_counted_from_git():
    lines = fees(changes=dict(CHANGES, status=["M  a.ts", "A  b.ts", " M c.ts"],
                              commits=["one"]))
    assert lines[0].endswith("$3.07, 2 files staged, 1 commit")


def test_the_head_says_one_time():
    head = head_of(fees())
    assert "300" not in NL.join(head) and "17 min" in head[0]
    assert head[2].startswith("build-feature ran planner.md -> worker.md ->"
                              " tester.md.")


def test_what_was_built_is_the_building_step_s_line_and_not_the_last_step_s():
    head = head_of(fees())
    assert head[head.index("worker did:") + 1] == "- " + DID


@pytest.mark.parametrize("many", [1, 3, 12])
def test_every_line_of_the_head_is_whole_and_the_rest_is_counted_once(many):
    head = head_of(fees(many))
    assert len(head) <= front.MOST_LINES, NL.join(head)
    assert not [l for l in head if l.endswith("...")]
    counted = [l for l in head if front.MORE in l]
    assert len(counted) == 1
    said = [l for l in head if any(b in l for b in BECAUSE + UNSEEN + DOUBTS)]
    whole = len(BECAUSE) * 3 * many + len(set(UNSEEN)) + len(DOUBTS)
    assert counted == [head[-2]]
    assert int(counted[0].split()[0][2:]) == whole - len(said)


def test_a_head_with_room_for_all_of_it_counts_nothing():
    lines = summary.build("f-1", "f", "t", [a_pass(
        "worker", "product", did=["mul added"])], {"git": False}, [], "1 call")
    assert not any(front.MORE in l for l in head_of(lines))


def test_what_the_runner_read_is_never_dropped_for_a_step_s_words():
    beside = [front.Observed("line " + str(n), front.WOULD_STOP)
              for n in range(30)]
    head = head_of(fees(3, lost=beside))
    assert [l for l in head if l.startswith("- line ")] == [
        "- line " + str(n) for n in range(30)]


def test_a_stopped_run_s_title_still_says_why_it_stopped():
    lines = fees(stopped={"cause": "gate failed", "why": "a gate said no",
                          "at": "worker.md"})
    assert lines[0] == "# build-feature build-feature-1: stopped: gate failed" \
        " at worker.md - a gate said no"
    assert "on: Show late fees on the member page." in lines[2]


def test_after_the_retro_the_title_has_the_whole_run_s_figures(tmp_path):
    path = tmp_path / "handoff.md"
    path.write_text(NL.join(head_of(fees())), encoding="utf-8")
    summary.after_retro(path, [],"8 calls, $4.0414 priced", wall=1147.0)
    assert path.read_text(encoding="utf-8").split(NL)[0].endswith(
        "Show late fees on the member page. 19 min, $4.04, nothing staged, 0"
        " commits")
