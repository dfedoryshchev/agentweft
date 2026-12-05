"""the calls the finding route spends after the build are counted apart from
the call cap.

once the run has written product code, a step's finding goes to the lead,
and a FIX sends the step that writes tests back for the sibling test. those
two passes are work the plan did not hold: the lead's pass and the pass it
routes to are counted, priced and reported like any other, and kept apart
from the calls the call cap reads, so the flow's own steps (the reviewers,
then the retro) still run on the calls the cap left them. a run that spends
its calls on its own steps still stops at the cap, and the token cap reads
every call. the calls apart are said in the cap's why, on the spend line and
on the head.

`CAPPED` is a capped run's passes as (step, calls, a pass of the finding
route): the second reviewer's finding goes to the lead, whose FIX sends the
tester back for the sibling test, and the reviewer after the worker's redo
is the 13th call.
"""
import json
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails.budget import Budget
from agentweft.runner import manifest, stops

import test_already_broken as ab
import test_lead as tl

NL = chr(10)

CAPPED = [("planner.md", 1, False), ("tester.md", 1, False),
          ("worker.md", 1, False), ("reviewer.md", 1, False),
          ("tester.md", 1, False), ("reviewer-runs.md", 1, False),
          ("planner.md", 1, True), ("tester.md", 1, True),
          ("worker.md", 1, False), ("reviewer.md", 1, False),
          ("reviewer-runs.md", 1, False), ("worker.md", 1, False)]
AHEAD = ["reviewer.md", "reviewer-runs.md"]


def charged(b, n):
    for _ in range(n):
        b.charge("x" * 40, "y" * 40, provider="fake")


def walk(b, passes, apart=True):
    """-> the step the cap stops before, None when every pass and the retro
    were let through."""
    for step, calls, route in passes:
        if b.ahead(1):
            return step
        charged(b, calls)
        if route and apart:
            b.apart(calls)
    return "retro.md" if b.ahead(retro=True) else None


def capped():
    b = Budget(max_calls=13)
    b.retro = True
    return b


def test_the_finding_routes_calls_leave_the_closing_review_its_calls():
    b = capped()
    assert walk(b, CAPPED + [(s, 1, False) for s in AHEAD]) is None
    assert b.calls == 14
    assert b.ahead(retro=True) is None


def test_a_run_that_spends_its_calls_on_its_own_steps_still_stops_at_the_cap():
    b = capped()
    assert walk(b, CAPPED + [(s, 1, False) for s in AHEAD],
                apart=False) == "reviewer.md"
    word, why = b.ahead(1)
    assert word == "reached"
    assert why == ("call cap: 12 of 13 calls spent, and the next step takes 1;"
                   " 1 is kept for the retro")


def test_the_calls_apart_still_end_at_the_cap_once_the_steps_spend_the_rest():
    b = capped()
    more = CAPPED + [(s, 1, False) for s in AHEAD + ["worker.md"]]
    assert walk(b, more) == "worker.md"
    word, why = b.ahead(1)
    assert word == "reached"
    assert why == ("call cap: 12 of 13 calls spent, and the next step takes 1;"
                   " 1 is kept for the retro; 2 more calls were spent on what"
                   " was found after the build, counted apart from the cap")


def test_the_token_cap_reads_every_call_the_calls_apart_among_them():
    b = Budget(max_calls=13, max_tokens=100)
    charged(b, 6)
    b.apart(6)
    assert b.ahead(1)[0] == "reached"
    assert b.ahead(1)[1].startswith("token cap: 120 of 100 spent")


def test_no_more_calls_are_counted_apart_than_were_spent():
    b = capped()
    charged(b, 2)
    b.apart(5)
    b.apart(-3)
    assert b.apart_calls == 2


def test_the_calls_apart_are_kept_with_the_spend_and_carried_on_a_resume():
    b = capped()
    charged(b, 3)
    b.apart(2)
    kept = json.loads(json.dumps(b.saved()))
    assert kept["apart_calls"] == 2
    again = Budget(max_calls=13).restore(kept)
    assert (again.calls, again.apart_calls) == (3, 2)
    assert Budget(max_calls=13).restore({"calls": 3}).apart_calls == 0


def test_the_spend_line_says_the_calls_apart():
    b = capped()
    charged(b, 3)
    assert "apart" not in b.summary()
    b.apart(2)
    assert b.summary().startswith(
        "3 calls (2 on what was found after the build, counted apart from the"
        " call cap), ")


FOUND_ITEM = ("- add returns a minus b, against TASK.md:3, at calc.py:2" + NL
              + "  fixed: no" + NL + "  test: none" + NL)
LEAD_MARKS = ("FIX 1: TASK.md:3 for add, which returns a minus b" + NL
              + 'spec: breaks TASK.md:3, already at calc.py:2 "return a - b"'
              + NL)
ROUTED = ("VERDICT: ok" + NL + NL + tl.WORKER + "WOULD PASS: mul that drops"
          " the sign" + NL + "CATCH: mul(-2, 3) is -6" + NL)
CASE = (NL + NL + "def test_mul_keeps_the_sign():" + NL
        + "    from calc import mul" + NL + NL
        + "    assert mul(-2, 3) == -6" + NL)
CASE_SAID = ("FAILS: ImportError: cannot import name 'mul' from 'calc'" + NL
             + "TEST: tests/test_mul.py::test_mul_keeps_the_sign" + NL)
REDO = ("VERDICT: redo" + NL + NL + "mul is not tried on zero" + NL)


def found(item=FOUND_ITEM):
    return (tl.OK + NL + "HANDOFF" + NL + "DID:" + NL + "- ran mul by hand"
            + NL + "ADJACENT:" + NL + item + "END HANDOFF" + NL)


def the_capped_run(tmp_path, monkeypatch, reviewer_runs=None):
    """the shipped build-feature flow, its own cap, on the shape above: the
    first reviewer routes a case to the tester, the second finds a spec line
    the code already breaks, the lead marks it, the tester writes its sibling
    test, the worker fixes it, and the second reviewer sends one redo."""
    monkeypatch.setattr(tl, "BEFORE", ab.BROKEN)
    answers = {"planner.md": [tl.PLAN, LEAD_MARKS],
               "tester.md": [tl.TESTER, CASE_SAID,
                             tl.TESTER + "SIBLING TEST: " + ab.SIBLING_ID
                             + NL],
               "worker.md": [tl.WORKER + "- calc.py: go " + str(n) + NL
                             for n in range(1, 5)],
               "reviewer.md": [ROUTED, tl.OK],
               "reviewer-runs.md": reviewer_runs or [found(), REDO, tl.OK]}
    with_case = tl.TEST + CASE
    writes = {"tester.md": [("tests/test_mul.py", tl.TEST),
                            ("tests/test_mul.py", with_case),
                            ("tests/test_mul.py", with_case + ab.with_sibling(
                                "add(2, 1) == 3")[len(tl.TEST):])],
              "worker.md": [("calc.py", ab.BROKEN + ab.MUL),
                            ("calc.py", ab.FIXED),
                            ("calc.py", ab.FIXED.replace("a * b", "b * a")),
                            ("calc.py",
                             ab.FIXED.replace("a * b", "a * b * 1"))]}
    return tl.run_it(tmp_path, monkeypatch, "build-feature", answers, writes)


def test_a_finding_after_the_build_leaves_the_flow_its_review_and_retro(
        tmp_path, monkeypatch):
    asked, _, code, folder, _ = the_capped_run(tmp_path, monkeypatch)
    assert asked == ["planner.md", "tester.md", "worker.md", "reviewer.md",
                     "tester.md", "reviewer-runs.md", "planner.md",
                     "tester.md", "worker.md", "reviewer.md",
                     "reviewer-runs.md", "worker.md", "reviewer.md",
                     "reviewer-runs.md", tl.RETRO]
    assert code == stops.EXIT_OK, (folder / "why.md").read_text(
        encoding="utf-8") if (folder / "why.md").exists() else ""
    spent = manifest.load(folder).spend
    assert (spent["calls"], spent["apart_calls"]) == (15, 2)
    handoff = (folder / "handoff.md").read_text(encoding="utf-8").split(NL)
    assert handoff[0].partition(": ")[2].startswith("done"), handoff[0]
    head = handoff[:handoff.index("", 2)]
    assert ("scope creep: 2 calls on what was found after the build, counted"
            " apart from the call cap.") in head
    [line] = [l for l in handoff if l.startswith("- spend: ")]
    assert line.startswith("- spend: 15 calls (2 on what was found after the"
                           " build, counted apart from the call cap), ")
    assert line.endswith(", the retro's call included")
    journal = (tmp_path / "runs" / "journal.md").read_text(encoding="utf-8")
    assert "  build-feature  ok" in journal


RULES = 12
RULED = (ab.tl.SPEC + "".join("rule " + str(n) + " holds" + NL
                              for n in range(4, 4 + RULES)))


def at(n):
    return "TASK.md:" + str(n) + ", at calc.py:2"


def finds(n, said=ab.tl.TESTER + "SIBLING TEST: " + ab.SIBLING_ID + NL):
    return (said + NL + "HANDOFF" + NL + "DID:" + NL + "- wrote the sibling"
            + NL + "ADJACENT:" + NL + "- rule " + str(n) + " broken, against "
            + at(n) + NL + "  fixed: no" + NL + "  test: none" + NL
            + "END HANDOFF" + NL)


def marks(n):
    return ("FIX 1: TASK.md:" + str(n) + " for add, which returns a minus b"
            + NL + "spec: breaks TASK.md:" + str(n) + ', already at calc.py:2'
            ' "return a - b"' + NL)


def test_a_finding_route_that_keeps_finding_still_ends_at_twice_the_cap(
        tmp_path, monkeypatch):
    monkeypatch.setattr(tl, "BEFORE", ab.BROKEN)
    rules = list(range(4, 4 + RULES))
    answers = {"planner.md": [tl.PLAN] + [marks(n) for n in rules],
               "tester.md": [tl.TESTER] + [finds(n) for n in rules[1:]]
               + [tl.TESTER + "SIBLING TEST: " + ab.SIBLING_ID + NL],
               "worker.md": [tl.WORKER, tl.WORKER + "- calc.py: add fixed"
                             + NL],
               "reviewer.md": [found("- rule 4 broken, against " + at(4) + NL
                                     + "  fixed: no" + NL + "  test: none"
                                     + NL), tl.OK],
               "reviewer-runs.md": [tl.OK]}
    writes = {"tester.md": [("tests/test_mul.py", tl.TEST)]
              + [("tests/test_mul.py", ab.with_sibling("add(2, 1) == 3"))
                 for _ in rules],
              "worker.md": [("calc.py", ab.BROKEN + ab.MUL),
                            ("calc.py", ab.FIXED)]}
    asked, _, code, folder, _ = tl.run_it(
        tmp_path, monkeypatch, "build-feature", answers, writes,
        start=[("TASK.md", RULED)])
    spent = manifest.load(folder).spend
    assert spent["calls"] <= 28, (spent, asked)
    assert spent["apart_calls"] == 14, spent
    assert code == stops.EXIT_STOP
    why = (folder / "why.md").read_text(encoding="utf-8")
    assert "cause      budget" in why
    assert ("14 more calls were spent on what was found after the build,"
            " counted apart from the cap") in why


def test_no_more_calls_are_counted_apart_than_the_cap_itself():
    b = capped()
    charged(b, 20)
    b.apart(18)
    assert b.apart_calls == 13
    assert Budget().apart_calls == 0
    free = Budget()
    charged(free, 20)
    free.apart(18)
    assert free.apart_calls == 18


def test_the_flows_own_redos_still_stop_at_its_cap(tmp_path, monkeypatch):
    asked, _, code, folder, _ = the_capped_run(
        tmp_path, monkeypatch,
        reviewer_runs=[found(), REDO, REDO, tl.OK])
    assert asked[-1] != tl.RETRO
    assert code == stops.EXIT_STOP
    why = (folder / "why.md").read_text(encoding="utf-8")
    assert "cause      budget" in why
    assert ("2 more calls were spent on what was found after the build,"
            " counted apart from the cap") in why
