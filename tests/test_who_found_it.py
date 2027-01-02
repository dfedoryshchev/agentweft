"""who found a defect the lead ruled on is told one way in a handoff: a recorded
run said "found by worker.md before patcher.md ran" and, two lines on, "rung:
patcher.md found it"."""
import datetime
import re
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.orchestrate.decisions import Decision

from test_handoff_rebuilt import DID, a_page, a_pass, answer

NL = chr(10)
FOUND = ("NEEDS: 1. average_line([]) divides by len(lines), so by reading"
         " (unsure, not run) it crashes with ZeroDivisionError for an invoice"
         " with no lines, at billing.py:6")


def the_decision(found_by):
    return Decision(
        "architect.md decided for patcher.md: beside the request", NL.join([
            "asked by patcher.md in r-1:", "", FOUND + found_by, "CITES:",
            '- billing.py:6 "return round(total(lines) / len(lines), 2)" (as'
            " the file is now)", "", "decided:", "",
            "DECIDED: beside the request", "why: the request's path is"
            " late_fee, which does not call it", "", "decided by architect.md,"
            " the flow's lead, before the operator was asked"]),
        datetime.datetime(2026, 12, 31, 15, 44))


@pytest.mark.parametrize("found_by, who", [
    (" (found by worker.md before patcher.md ran)", "worker.md"),
    ("", "patcher.md"),
    (" (found by the user before launch)", "patcher.md"),
    (" (found by worker.md before patcher.md ran), it says", "patcher.md")],
    ids=["an earlier step", "the step itself", "a step's own words",
         "not at the end"])
def test_who_found_a_finding_is_told_one_way(found_by, who):
    page = NL.join(a_page(a_pass("patcher.md", answer(DID[:1])),
                          decided=[the_decision(found_by)]))
    rung = re.search(r"  rung: (\S+) found it, then the lead, architect\.md,"
                     r" decided it", page)
    assert rung and rung.group(1) == who
