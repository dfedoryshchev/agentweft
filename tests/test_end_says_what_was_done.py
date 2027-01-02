"""an end says what was done before what is left to know: the building step's
own first line as its word, each spec line changed where the operator's answer
lets it, as it was and is, what the gates printed of the tests, never added up,
what the run changed in the project beside it, and the command that shows it.
never that the defect is fixed: no line of it is the runner's word for that."""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from test_end_view import ended, no_file, show_of  # noqa: F401

from agentweft.guardrails import starttests, testread
from agentweft.runner import front

DID = ("An invoice is now charged the 2% late fee from its first day late, so"
       " 200 at 10 days late gives 4.0.")
BESIDE = ("average_line([]) divides by len(lines), so it crashes for an invoice"
          " with no lines, at billing.py:6; SPEC.md does not mention it")
OPENED = ("- SPEC.md:4 changed by the operator's answer of 2026-12-31 15:41: was"
          ' "- up to 14 days late carries no late fee.", now "- not late'
          ' carries no late fee."')
OPENED_TOO = OPENED.replace("SPEC.md:4", "docs/my spec.md:5")
STILL = ("- SPEC.md:9: worker.md changed it and it was put back. an answer that"
         ' opens with "override:" to a spec conflict that cites it lets it'
         ' change, or edit it by hand. it says: "the 14 day rule holds."')
DOUBT = "- rounding has no test (patcher)"
WROTE = ("tests: added 3 to files the run started with / added 0 in new files /"
         " changed 0 the run started with / in files test_billing.py.")
HEAD = "\n".join([
    "# fix-with-test f-1: done - late_fee(200, 10) returns 0.0. 4 min, $0.91",
    "", "fix-with-test ran worker.md -> patcher.md.",
    "changed: 3 files (SPEC.md, billing.py, test_billing.py), 0 commits (from"
    " git, below).", WROTE,
    "", "## the one decision",
    "- the operator answered: NEEDS: which one holds?",
    front.LED + BESIDE + " (found by worker.md before patcher.md ran)",
    front.LED_SO.format(rec="beside the request"),
    "", "## why", "patcher did:", "- " + DID,
    "", "## not done", front.DOUBTS_LEFT, DOUBT,
    front.BESIDE_LEFT,
    "- " + BESIDE + "; ruled beside by architect.md; a step says it in other"
    " words too, kept in the ticket; same user flow, as a program reads it:"
    " the run changed billing.py; ticket F-0001 (worker, patcher)",
    "- " + front.TAKE_UP + "agentweft fix-with-test --task F-0001",
    "", "## product gaps", "- SPEC.md +2 -2 - the spec text changed in this"
    " run", OPENED, OPENED_TOO, STILL])
SUITE = "patcher.md: PASS command - exit 0 (python -m pytest -q)"
START = "patcher.md: PASS start-tests - " + starttests.ok_line(
    dict((n, ("PASSED", "")) for n in "abc"))
RED_THEN = "patcher.md: PASS start-tests - " + starttests.ok_line(
    {"a": ("PASSED", ""), "b": (sorted(testread.RED)[0], "")})
BY_HAND = "python -m pytest -q test_billing.py::test_ten"
HAND = ["", "## see the fix by hand",
        "- red without the fix and green with it, as the red-first gate on"
        " patcher.md ran them:", "    " + BY_HAND,
        "    python -m pytest -q test_billing.py::test_first",
        "- without the fix: the run started at 68296e2; the same command there,"
        " with test_billing.py as it is now, fails"]
RECORD = "\n".join([
    HEAD, "", "## full record", "", "## changed",
    "- SPEC.md +2 -2 (uncommitted), lines 4-5",
    "- decisions.md +38 -0 (untracked), lines 1-38",
    "", "## tests and checks",
    "- worker.md: PASS start-tests - 1 test the run started with",
    "- " + SUITE, "- patcher.md: PASS spec-files - as it was", "- " + START,
    "- test_billing.py::test_ten: red without the fix (assertion), green with"
    " it",
    "- test_billing.py::test_first: red without the fix (assertion), green"
    " with it; added after green, coverage",
    "- test_billing.py::test_not_late: green without the fix, green with it;"
    " added after green, pins current behaviour, not counted as coverage"]
    + HAND + ["", "## the retro's changes (unstaged, the operator's to stage)",
              "", "- facts/test_billing.py.md: F-0006 live"])
NAMES = (" (test_billing.py::test_first, test_billing.py::test_not_late,"
         " test_billing.py::test_ten)")


@pytest.fixture
def record(tmp_path):
    leg = tmp_path / "runs" / "f-2"
    leg.mkdir(parents=True)

    def write(text):
        (leg / "handoff.md").write_text(text, encoding="utf-8")
    write(RECORD)
    return write


def done(head=HEAD, **more):
    lines = show_of(ended(head, **more)).split("\n")
    at = lines.index("what was done:")
    return lines[at + 1:lines.index("", at)]


def test_the_end_opens_on_what_was_done_in_order(record):
    assert show_of(ended(HEAD)).split("\n")[2] == "what was done:"
    assert done() == [
        "- patcher says: " + DID,
        "- the spec changed where the operator's answer lets it:",
        '  SPEC.md:4 was "- up to 14 days late carries no late fee.", now'
        ' "- not late carries no late fee."',
        '  docs/my spec.md:5 was "- up to 14 days late carries no late fee.",'
        ' now "- not late carries no late fee."',
        "- the runner says: " + SUITE, "- the runner says: " + START,
        "- tests this run added: 3, changed: 0" + NAMES,
        "- to see it: " + BY_HAND]


def test_no_line_of_the_end_says_the_defect_is_fixed(record):
    show = show_of(ended(HEAD)).lower()
    for word in ("fixed", "red without", "green with", "proved", "verified"):
        assert word not in show, word


def test_a_did_line_the_head_cut_is_left_out_never_shown_cut(record):
    show = show_of(ended(HEAD.replace(DID, "word " * 99 + "..." + front.REST)))
    assert "patcher says:" not in show
    show = show_of(ended(HEAD.replace(
        "patcher did:\n- " + DID, "patcher did:")))
    assert "patcher says:" not in show


def test_a_test_red_at_the_start_stays_in_the_gate_s_own_line(record):
    assert "1 red, as they were at the start" in RED_THEN
    record(RECORD.replace(START, RED_THEN))
    assert "- the runner says: " + RED_THEN in done()


@pytest.mark.parametrize("now, line", [
    (WROTE.replace("changed 0", "changed 2"),
     ["- tests this run added: 3, changed: 2"]),
    ("tests: wrote 3 in files the run started with, whether any it started with"
     " changed not read / added 0 in new files / in files t.py.", [])],
    ids=["more changed than the record names", "the changed ones not read"])
def test_the_added_and_changed_are_the_head_s_own_counts(record, now, line):
    assert [l for l in done(HEAD.replace(WROTE, now))
            if "this run added" in l] == line


def test_a_changed_test_on_the_red_first_list_is_not_called_added(record):
    head = HEAD.replace("added 3", "added 1").replace("changed 0", "changed 2")
    assert "- tests this run added: 1, changed: 2" + NAMES in done(head)


def test_many_new_tests_are_counted_and_not_named(record):
    more = "\n".join("- t.py::test_%d: red without the fix (assertion), green"
                     " with it" % n for n in range(9))
    record(RECORD.replace("\n## see", more + "\n## see"))
    assert "- tests this run added: 12, changed: 0" in done(
        HEAD.replace("added 3", "added 12"))


def test_two_suites_each_keep_their_own_line_and_a_linter_none(record):
    js = "patcher.md: PASS command - exit 0: 6 tests ran in 3 files (npx vitest)"
    record(RECORD.replace("- " + SUITE, "- " + js + "\n- " + SUITE
                          + "\n- patcher.md: PASS command - exit 0 (ruff .)"))
    said = [l for l in done() if l.startswith("- the runner says: ")]
    assert said == ["- the runner says: " + l for l in (js, SUITE, START)]


@pytest.mark.parametrize("line", [
    "- without the fix: the run started at 68296e2; test_billing.py, which the"
    " command names, is gone from the place, so the command has no test to run"
    " there", "- without the fix: the run started at 68296e2; t.py::a no longer"
    " runs, though its code is in its file, so the command there does not show"
    " it red"])
def test_a_command_whose_test_is_gone_is_not_given(record, line):
    assert done()[-1] == "- to see it: " + BY_HAND
    record(RECORD.replace(HAND[-1], line))
    assert not any("to see it" in l for l in done())


def test_an_end_with_no_readable_record_keeps_to_the_head(tmp_path):
    assert done()[-1] == "- tests this run added: 3, changed: 0"


def test_one_finding_is_said_once_beside_the_request_and_last(record):
    lines = show_of(ended(HEAD)).split("\n")
    know = lines[lines.index("to know:") + 1:]
    assert know[:4] == [
        STILL, DOUBT,
        "- beside the request, ticket F-0001: " + BESIDE + "; ruled beside by"
        " architect.md (worker, patcher)",
        "- " + front.TAKE_UP + "agentweft fix-with-test --task F-0001"]
    assert sum("average_line" in l for l in lines) == 1


@pytest.mark.parametrize("was, now", [
    (DOUBT, "\n".join("- doubt %d (patcher)" % n for n in range(5))),
    ("average_line([]) divides", "average_line([]) NEEDS a guard, it divides")],
    ids=["behind five others", "a protocol word in it"])
def test_a_decision_is_dropped_only_where_its_defect_is_shown(record, was,
                                                              now):
    lines = show_of(ended(HEAD.replace(was, now))).split("\n")
    assert sum("average_line" in l for l in lines) == 1, lines
    assert "  its decision: beside the request" in "\n".join(lines)


@pytest.mark.parametrize("label, line", [
    (front.UNSETTLED, "; its record does not hold how the code stood when it"
     " was ruled on (worker)"),
    (front.DOUBTS_LEFT, ", I left it (patcher)"),
    (front.BESIDE_LEFT, " too, in total; ruled beside by architect.md; ticket"
     " F-0002 (worker)")])
def test_a_decision_stays_where_its_defect_is_said_another_way(record, label,
                                                               line):
    """only the line that says it was left beside the request says what was
    decided."""
    at = HEAD.index("## not done")
    lines = show_of(ended(HEAD[:at] + "\n".join([
        "## not done", label, "- " + BESIDE + line]))).split("\n")
    assert lines[lines.index("to know:") + 1:][:2] == [
        front.LED + BESIDE + " (found by worker.md before patcher.md ran)",
        front.LED_SO.format(rec="beside the request")]


def test_a_failed_end_says_no_test_line_of_a_run_that_stopped(record):
    show = show_of(ended(HEAD.replace(": done -", ": stopped -"),
                         status="failed", outcome="stopped: gate"))
    assert "the runner says" not in show and "to see it" not in show
    assert "patcher says: " + DID in show


def test_an_end_shows_no_secret_and_no_control_character(record):
    show = show_of(ended(HEAD.replace(DOUBT, DOUBT + " \x1b[2J" + chr(0x202e)
                                      + " sk-ant-api03-" + "a1B2" * 12)))
    assert "\x1b" not in show and chr(0x202e) not in show
    assert "a1B2a1B2" not in show and "\\x1b[2J\\u202e" in show
