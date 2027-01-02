"""each line a handoff's head counts as "in the full record below" is there.
the page is built from the answers of a recorded run on the late fee, whose
head said "+25 more in the full record below", three of them what the patcher
did: those three were in no section of it, only in the step's own answer.
"""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import front, handoff, summary

NL = chr(10)
DID = [
    "An invoice is now charged the 2% late fee from its first day late, so 200"
    " at 10 days late gives 4.0. The cause was the old 14-day limit in"
    " late_fee; the limit is now 0 days.",
    "billing.py: line 10 changed from `if days_late <= 14:` to `if days_late"
    " <= 0:`. This is the one cause the worker named.",
    "test_billing.py: added test_billing.py::test_late_fee_starts_on_the_first"
    "_day_late, a new test because no existing one checks day 1.",
    "test_billing.py: added test_billing.py::test_no_late_fee_when_not_late"
    "[due_today] and test_billing.py::test_no_late_fee_when_not_late[not_yet"
    "_due], new because no existing test checks an invoice that is not late."]
ASSUMED = [
    "A negative days_late means the invoice is not yet due, so it carries no"
    " fee" + NL + "  why: SPEC.md:4 says an invoice that is not late carries"
    " no late fee, and the code already returned 0.0 there" + NL
    + "  if wrong: only the check at billing.py:10 changes",
    "The fee is still rounded to two decimals, and no test covers rounding"
    + NL + "  why: billing.py:12 already did this and the report does not"
    " mention it" + NL + "  if wrong: fees that do not come out to whole cents"
    " would differ, now for days 1 to 14 as well"]
UNSURE = ["Negative amounts, fractional days, and missing or non-numeric"
          " inputs to late_fee - SPEC.md does not say what they should return,"
          " so no test was written"]
CHANGES = {"git": True, "start": "68296e2" + "0" * 33, "commits": [],
           "files": [("billing.py", 1, 1, "uncommitted")], "status": [],
           "log": []}


def answer(did, **more):
    out = ["HANDOFF", "DID:"] + ["- " + d for d in did]
    for name in sorted(more):
        out += [name.replace("_", " ").upper() + ":"] + [
            "- " + i for i in more[name]]
    return NL.join(out + ["END HANDOFF", ""])


def a_pass(step, said, outcome="ok"):
    return dict(summary.a_pass(step, step[:-3], 1.0, handoff.parse(said), [],
                               "no gates", outcome, said, facts={}), run="r-1")


def a_page(*passes, stopped=None, decided=()):
    return summary.build("r-1", "fix-with-test", "a report", list(passes),
                         CHANGES, list(decided), "2 calls, $0.10 priced",
                         stopped=stopped)


def sections(page):
    return NL.join(page).split(NL + "## full record" + NL)


@pytest.mark.parametrize("stopped", [None, {
    "cause": "gate failed", "why": "a gate said no", "at": "patcher.md"}],
    ids=["got through", "stopped"])
def test_every_line_the_head_counts_is_in_the_record(stopped):
    page = a_page(a_pass("patcher.md", answer(
        DID, assumed=ASSUMED,not_verified=UNSURE,
        tried=["idea %d %s" % (n, "word " * 40) for n in range(12)])),
        stopped=stopped)
    head, record = sections(page)
    [count] = [front.COUNTED.match(l) for l in head.split(NL)
               if front.COUNTED.match(l)]
    left = [d for d in DID if "- " + d not in head.split(NL)]
    assert left and ("%d of what a step did" % len(left)) in count.group(0)
    assert record.split(NL)[record.split(NL).index(summary.DID_MORE) + 1:][
        :len(left)] == ["- patcher: " + d for d in left]


def test_a_head_that_says_it_all_has_no_such_section():
    page = a_page(a_pass("patcher.md", answer(DID[:1])))
    assert "- " + DID[0] in sections(page)[0].split(NL)
    assert summary.DID_MORE not in page


def test_what_a_step_did_is_told_of_the_step_that_did_it():
    """a step's account is counted for the step the head opens on."""
    page = a_page(a_pass("worker.md", answer(["wrote the test"])),
                  a_pass("patcher.md", answer(DID)))
    assert not any(l.startswith("- worker: wrote") for l in page)
