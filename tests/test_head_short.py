"""the head a person reads by default: at most front.MOST_LINES lines, each
whole, with one line at its end that counts what is only in the record. its
title is the state, the request's own first line and the run's own figures,
never a step's sentence.
"""
import json
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import skips
from agentweft.runner import front, handoff, manifest, summary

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


STOPPED = {"cause": "gate failed", "why": "a gate said no in 5s",
           "at": "worker.md"}


def test_a_stopped_run_s_title_says_why_and_its_run_line_what_it_took():
    lines = fees(stopped=STOPPED)
    assert lines[0] == "# build-feature build-feature-1: stopped: gate failed" \
        " at worker.md - a gate said no in 5s"
    assert lines[2].endswith(" in 17 min, $3.07, nothing staged, 0 commits on:"
                             " Show late fees on the member page.")


@pytest.mark.parametrize("stopped, at", [(None, 0), (STOPPED, 2)])
def test_after_the_retro_the_head_has_the_whole_run_s_figures(
        tmp_path, stopped, at):
    path = tmp_path / "handoff.md"
    before = head_of(fees(stopped=stopped))
    path.write_text(NL.join(before), encoding="utf-8")
    summary.after_retro(path, [], "8 calls, $4.0414 priced",
                        clock={"wall": 1147.0})
    after = path.read_text(encoding="utf-8").split(NL)
    assert after[at] == before[at].replace("17 min, $3.07", "19 min, $4.04")
    assert after[at] != before[at]
    assert after[:at] == before[:at]


def test_a_step_that_gave_no_reason_is_no_reason_held_back():
    full = (front.WOULD_STOP, ["line %d" % n for n in range(30)])
    for lines, last in (([front.NO_REASON], "- line 29"), (
            ["a: because b -> c"],
            "(+1 " + front.MORE + ": 1 reason)")):
        head = front.view(["# f f-1: done"], [], [
            ("worker" + front.REASONS, lines)], [full], [], spans=set())
        assert head[-1] == last


HOME = "take it home: agentweft patch build-feature-1"


@pytest.mark.parametrize("many", [1, 3, 12])
def test_the_command_that_takes_the_change_home_is_the_heads_last_line(many):
    head = head_of(fees(many, home=True))
    assert head[-2:] == [HOME, ""] and front.MORE in head[-3]
    assert len(head) <= front.MOST_LINES, NL.join(head)
    assert HOME not in head_of(fees(many))


def test_that_command_is_not_dropped_for_room_nor_given_on_a_stop():
    beside = [front.Observed("line " + str(n), front.WOULD_STOP)
              for n in range(30)]
    assert head_of(fees(3, lost=beside, home=True))[-2] == HOME
    assert HOME not in fees(stopped=STOPPED, home=True)
    lines = summary.build("f-2", "f", "t", [a_pass(
        "worker", "product", did=["mul added"])], {"git": False}, [], "1 call",
        origin="f-1", home=True)
    assert head_of(lines)[-3:] == ["", HOME.replace("build-feature-1", "f-1"),
                                   ""]


def test_what_the_retro_adds_to_the_head_goes_above_that_command(tmp_path):
    path = tmp_path / "handoff.md"
    path.write_text(NL.join(fees(home=True)), encoding="utf-8")
    summary.after_retro(path, [dict(a_pass("retro"), facts={"kept_facts": {
        "stale": [{"at": "TASK.md:3", "line": "a", "proposed": "b",
                   "quoted": True, "by": "the retro"}]}})],
                        "8 calls, $4.0414 priced", clock={"wall": 1147.0})
    head = head_of(path.read_text(encoding="utf-8").split(NL))
    assert head[-2] == HOME and len(head) <= front.MOST_LINES


@pytest.mark.parametrize("clock, spend, said", [
    ({"wall": 130.0, "before": 890.0}, SPEND, "17 min, $3.07"),
    ({"wall": 130.0, "before": None}, SPEND,
     "2 min in this leg, $3.07 over every leg"),
    ({"wall": 41.0}, "9 calls, $0.4000 priced + unpriced: claude-x x6,"
     " reported $4.0000 on 3 of 9 calls", "41s, at least $0.40, some calls"
     " unpriced"),
    ({"wall": 41.0}, "9 calls, ~$3.1000 priced (~$1.0000 of it estimated) +"
     " unpriced: claude-x x6", "41s, at least about $3.10, some calls"
     " unpriced"),
    ({"wall": 41.0}, "9 calls, ~$3.1000 priced", "41s, about $3.10"),
    ({"wall": 41.0}, "9 calls, unpriced: claude-x x9", "41s, cost not known"),
    ({"wall": 41.0}, "1 call, <$0.0001 priced", "41s, under $0.01"),
    ({"wall": 41.0}, "1 call, $0.0030 priced", "41s, under $0.01"),
    ({"wall": 41.0}, "2 calls, $0.0030 priced + unpriced: claude-x x1",
     "41s, under $0.01 priced, some calls unpriced"),
    ({"wall": 41.0}, "1 call, $0.0000 priced", "41s, $0.00"),
    ({"wall": 41.0}, "1 call", "41s")])
def test_the_time_and_the_cost_are_of_the_whole_run_or_say_what_they_miss(
        clock, spend, said):
    assert summary.cost(clock, spend) == said
    line = "a task of 5 min on: it. " + said + ", nothing staged, 0 commits"
    assert list(summary.COST.finditer(line))[-1].group(0) == said


def test_the_wall_of_the_legs_before_is_their_records(tmp_path):
    def leg(name, runner, back=None):
        (tmp_path / name).mkdir()
        (tmp_path / name / manifest.FILE).write_text(json.dumps({
            "run": name, "origin": "f-1", "resumes": back, "steps": [],
            "runner": runner}), encoding="utf-8")
        return manifest.legs(tmp_path / name)

    assert summary.wall_before(leg("f-1", {"wall": 100.0})) == 100.0
    assert summary.wall_before(leg("f-2", {
        "wall": 50.0, "wall_with_retro": 60.0}, "f-1")) == 160.0
    assert summary.wall_before(leg("f-3", None, "f-2")) is None
    assert summary.wall_before(leg("f-4", {"wall": 1.0}, "f-0")) is None


STAGED = dict(CHANGES, status=["M  mine.py", "M  src/shared/config/rules.ts",
                               'A  "a b.ts"'],
              files=[("mine.py", 1, 0, "uncommitted, " + summary.BEFORE_RUN),
                     ("x/a b.ts", 1, 0, "untracked, " + summary.BEFORE_RUN),
                     ("a b.ts", 1, 0, "uncommitted"),
                     ("src/shared/config/rules.ts", 2, 0, "uncommitted")])


def test_a_file_staged_that_was_changed_before_the_run_is_counted_apart():
    assert fees(changes=STAGED)[0].endswith(
        "$3.07, 3 files staged (1 changed before the run), 0 commits")


@pytest.mark.parametrize("task, said", [
    ("# Late fees" + NL + "body", "Late fees."),
    ("---" + NL + "id: 4" + NL + "---" + NL + NL + "- Show fees", "Show fees."),
    ("---" + NL + NL + "> Show fees?", "Show fees?"),
    ("<what to build, in one line>" + NL + "Show fees", "Show fees."),
    ("<!-- one ask -->" + NL + "Show fees", "Show fees."),
    ("***bold*** words", "***bold*** words."),
    ("---" + NL + "---", ""), ("", "")])
def test_the_title_s_request_is_its_first_line_of_words(task, said):
    title = summary.build("f-1", "f", task, [], CHANGES, [], SPEND)[0]
    assert title == "# f f-1: done - " + said + (" " if said else "") \
        + "$3.07, nothing staged, 0 commits"


ASKED = ["should case " + str(n) + " of the fee rules round half up, as the"
         " desk does by hand today?" for n in range(9)]


def test_a_section_with_items_left_out_never_reads_as_none():
    passes = [a_pass("planner", doubts=ASKED),
              a_pass("worker", "product", did=[DID]),
              a_pass("reviewer", not_verified=UNSEEN, assumed=["a", "b"])]
    head = head_of(summary.build("f-1", "f", TASK, passes, CHANGES, [], SPEND))
    assert "- none" not in head
    assert head[head.index("## not done") + 1] == \
        "2 not verified: in the full record below."
    assert head[-2] == "(+4 " + front.MORE + ": 2 not verified, 2 assumed)"
    assert all(any(q in l for l in head) for q in ASKED)


@pytest.mark.parametrize("asked", [0, 9])
def test_the_first_doubt_is_on_the_head_whatever_else_is(asked):
    passes = [a_pass("planner", doubts=ASKED[:asked]),
              a_pass("worker", "product", did=[DID]),
              a_pass("reviewer", not_verified=UNSEEN * 1, doubts=DOUBTS + [
                  "a junior is charged in the total"])]
    head = head_of(summary.build("f-1", "f", TASK, passes, CHANGES, [], SPEND,
                                 beyond=["src/" + str(n) + ".ts: no reason"
                                         for n in range(9)]))
    assert any(DOUBTS[0] in l for l in head), NL.join(head)
    assert "- none" not in head[head.index("## not done"):]
    assert ", 1 doubt" in head[-2]


def test_every_kind_of_line_the_runner_wrote_is_whole_on_a_full_head():
    gate = {"gate": "suite", "ok": True, "detail": "ok", "command": "",
            "tests": None, "skipped": False, "unproven": ["the red of a test"]}
    fact = {"fact": "F-1", "scope": ["a.py"], "result": "could not run",
            "said": "no such command"}
    passes = [dict(a_pass("worker", "product", did=[DID]), gates=[gate],
                   facts={"conformance": [fact]})]
    head = NL.join(head_of(summary.build(
        "f-1", "f", TASK, passes, CHANGES, [], SPEND, shadowed=["seen"],
        told=["TASK.md:9 speaks to an agent"], lost=[front.Observed(
            "line " + str(n), front.WOULD_STOP) for n in range(30)],
        skipped=["reviewer.md skipped: " + skips.BUDGET + "no room left"])))
    for said in ("- seen", "- TASK.md:9 speaks to an agent",
                 "- worker.md unproven: the red of a test",
                 "F-1 on a.py, its check could not run", "- reviewer.md: "):
        assert said in head, said
