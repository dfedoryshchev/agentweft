"""on a declared suite a proved test file is held by its lines: one whose lines
were changed after the code is not counted as written first and red, and one
that only took more lines keeps its proof.
"""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import redorder
from agentweft.runner import stops

from test_commit_modes import read
from test_suite_flows import (A, CODE, NAMED, NL, OK, PLAN,  # noqa: F401
                              TESTER, WORKER, web)

NOT_BUILT = ("src/util.ts", "export const other = 1; export const more = 2")


def ran(web, tester, worker, reviewer=OK):
    code, _ = web.run("build-feature", {
        "planner.md": [PLAN], "tester.md": [TESTER, TESTER],
        "worker.md": [WORKER], "reviewer.md": [reviewer],
        "reviewer-runs.md": [OK]}, {"tester.md": tester, "worker.md": worker})
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_OK, page
    return page.split(NL + "## full record")[0], page


@pytest.mark.parametrize("tester, worker, reviewer, by", [
    ([[(A, "count")]], [[NOT_BUILT, (A, "other")]], OK, "worker.md"),
    ([[(A, "count")], [(A, "!pass")]], [[CODE]], NAMED, "tester.md"),
    ([[(A, "count")], [(A, "other")]], [[CODE]], NAMED, "tester.md"),
], ids=["the coder rewrites it", "the test writer empties it",
        "the test writer rewrites it"])
def test_a_proved_test_changed_after_the_code_is_not_counted_as_red_first(
        web, tester, worker, reviewer, by):
    head, page = ran(web, tester, worker, reviewer)
    assert ": 1 written first and red" not in page
    assert ("0 written first and red; 1 red before the code and changed since,"
            " so not counted") in head
    assert (A + ", proved red by the red-test gate on tester.md, has other code"
            " of its own as " + by + " left it") in head
    assert "nothing showed it red" not in head
    assert A + ": red without the fix" not in page


def test_a_test_added_beside_the_proved_ones_leaves_the_proof_standing(web):
    head, page = ran(web, [[(A, "count")], [(A, "count" + NL + "other")]],
                     [[(CODE[0], "export const more = 2 // count" + NL
                        + "other")]], NAMED)
    assert ": 1 written first and red" in head
    assert "holds other content" not in page
    assert "nothing showed it red" not in head
    assert head.count(A + " took more lines after the code was there and lost"
                      " none: the test that failed then passes now; not seen"
                      " red: `") == 1


# the late-fees run's own file: 14 red before the code, one more case after it
FEES = {"lateFee > case " + str(n): 1 for n in range(14)}
ADDED = "lateFee > counts every day when the clocks go forward in between"


@pytest.mark.parametrize("seen, cases, said", [
    (["red", "", FEES], dict({t: [1, 0, 0] for t in FEES}, **{ADDED: [1, 0, 0]}),
     "the 14 tests that failed then pass now; not seen red: `" + ADDED + "`"),
    (["red", "", FEES], {t: [1, 0, 0] for t in FEES},
     "the 14 tests that failed then pass now; no other test is in it"),
    (["red", "", {"a": 1}], {t: [1, 0, 0] for t in "abcdef"},
     "the test that failed then passes now; not seen red: `b`, `c`, `d` and 2"
     " more"),
    ([], {"a": [1, 0, 0]}, "which of its tests were red then is not known")],
    ids=["the live run", "a comment added", "many", "titles not kept"])
def test_the_tests_added_after_the_code_are_named(seen, cases, said):
    from types import SimpleNamespace

    from agentweft.guardrails import suitegates

    assert suitegates.more_said(seen, SimpleNamespace(cases=cases)) == \
        " took more lines after the code was there and lost none: " + said


@pytest.mark.parametrize("was, now, kept", [
    ("a\nb\n", "a\nx\nb\ny\n", True),
    ("a\r\nb\r\n", "a\n\nb\n", True),
    ("a\nb\n", "b\na\n", False),
    ("a\nb\n", "a\n", False),
    ("a\nb\n", "a\n  b\n", False),
    ("import { x } from './k'\na\n", "import { x, y } from './k'\na\nb\n", True),
    ("import { x } from './k'\na\n", "import { y } from './k'\na\n", False),
    ("import { x } from './k'\na\n", "import { x } from './z'\na\n", False),
    ("caf\u00e9\n", "caf\u00e9\nz\n", True)])
def test_lines_added_are_told_from_lines_changed(was, now, kept):
    assert redorder.only_added(was.encode("utf-8"), now.encode("utf-8")) \
        is kept
