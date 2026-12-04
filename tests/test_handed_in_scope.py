"""what the runner hands a step to fix (a convention the run's own check
reads broken) is in every later reviewer's scope: the reviewer's brief names
each by its fact id and the line its check matched, and a redo that names one
(its id or that line) has it struck: the step the work goes back to is told
to keep the fix, the reviewer's line keeps `struck`, and the handoff says the
redo names the handed fix, never that the reviewer asked for anything. a fact
the runner never handed in strikes nothing.
"""
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import gating, stops, summary

from test_wrong_test import AFTER, NL, OK, PLAN, RIGHT, TESTER, run_it

SAID =('grep exits 0, the fact says 1: pantry/services/units.py:57:'
        '        print("clean_unit: trimmed %r" % unit)')
F51 = {"fact": "F-0051", "scope": ["pantry/services/"],
       "claim": "a service never prints; it returns a value or raises"
                " PantryError, and the handler shapes the response",
       "check": 'grep -rn -F "print(" pantry/services exits 1',
       "result": "broken", "said": SAID}
ROLES = {"worker.md": "worker", "reviewer.md": "reviewer",
         "reviewer-runs.md": "reviewer", "tester.md": "tester"}


def a_run(breaches=None):
    return types.SimpleNamespace(
        breaches=breaches if breaches is not None else {"F-0051": dict(F51)},
        writes_for=lambda step: {"worker.md": "product",
                                 "tester.md": "tests"}.get(step, ""),
        role_for=lambda step: ROLES[step])


def handed(run):
    gating.breach_brief(run, "worker.md")
    run.breaches = {}
    return run


def r30_page():
    """the recorded shape: a redo whose first finding undoes the handed fix
    and whose second is the review's own."""
    return NL.join([
        "VERDICT: redo", "",
        "**Finding 1: a file the feature does not need was changed.**"
        " `pantry/services/units.py` lost the `print(...)` in `clean_unit`."
        " Undo it in this change and report it as an ADJACENT item (F-0051:"
        " a service never prints) for its own change.", "",
        "**Finding 2: one planned behaviour has only half its code.** the"
        " check is still in the handler at `pantry/api/locations.py:27-29`.",
        "", "HANDOFF", "ADJACENT:",
        "- pantry/services/units.py:57 printed from a service (F-0051); it"
        " belongs in its own change, not in this one", "  fixed: no",
        "  test: none", "END HANDOFF", ""])


def typed_page(line="UNDO: F-0051 - the print belongs in its own change"):
    return NL.join(["VERDICT: redo", "", line, "",
                    "Finding 2: the check is still in the handler", ""])


def test_the_recorded_prose_undo_page_is_struck():
    run = handed(a_run())
    struck = gating.struck_of(run, "reviewer.md", r30_page())
    assert struck == [{"fact": "F-0051", "at": "pantry/services/units.py:57",
                       "to": "worker.md"}]
    note = gating.handed_brief(run, "worker.md")
    assert "STRUCK BY THE RUNNER" in note
    assert "F-0051" in note and "pantry/services/units.py:57" in note
    assert "names the handed fix" in note and "keep that fix" in note
    assert "asked to undo" not in note


def test_a_redo_naming_a_handed_fact_approvingly_is_said_as_a_name_only():
    run = handed(a_run())
    page = ("VERDICT: redo" + NL + NL + "F-0051 holds now, good." + NL + NL
            + "Finding 1: mul is not tried on a negative number" + NL)
    assert [s["fact"] for s in gating.struck_of(run, "reviewer.md", page)] \
        == ["F-0051"]
    note = gating.handed_brief(run, "worker.md")
    assert "asked to undo" not in note and "names the handed fix" in note


def test_the_review_s_typed_undo_of_a_handed_fix_is_struck():
    run = handed(a_run())
    struck = gating.struck_of(run, "reviewer.md", typed_page())
    assert struck == [{"fact": "F-0051", "at": "pantry/services/units.py:57",
                       "to": "worker.md"}]
    note = gating.handed_brief(run, "worker.md")
    assert "STRUCK BY THE RUNNER" in note
    assert "keep that fix" in note


def test_every_later_reviewer_is_handed_the_fix_in_scope():
    run = handed(a_run())
    for step in ("reviewer.md", "reviewer-runs.md"):
        brief = gating.handed_brief(run, step)
        assert "WHAT THE RUNNER HANDED IN TO FIX" in brief
        assert "F-0051 on pantry/services/" in brief
        assert "pantry/services/units.py:57" in brief
        assert "handed to worker.md" in brief
        assert "UNDO" not in brief and "REVERT" not in brief
    assert "HANDED IN" not in gating.handed_brief(run, "tester.md")


@pytest.mark.parametrize("line", [
    "UNDO: F-0051",
    "REVERT: F-0051 put the print back",
    "- UNDO: F-0051: not this change's",
    "undo F-0051",
    "please UNDO: the print (F-0051)",
    "see f-0051",
    "UNDO: pantry/services/units.py:57",
    "KEEP: F-0051",
    "F-0024 and F-0051 both",
])
def test_any_mention_of_a_handed_fact_is_struck(line):
    run = handed(a_run())
    assert [s["fact"] for s in gating.struck_of(
        run, "reviewer.md", typed_page(line))] == ["F-0051"]


@pytest.mark.parametrize("line", [
    "UNDO: F-00510",
    "UNDO: pantry/services/units.py:570",
    "the print is gone",
])
def test_a_page_naming_no_handed_fact_strikes_nothing(line):
    run = handed(a_run())
    assert gating.struck_of(run, "reviewer.md", typed_page(line)) == []


def test_nothing_handed_hands_nothing():
    run = a_run(breaches={})
    gating.breach_brief(run, "worker.md")
    assert gating.handed_brief(run, "reviewer.md") == ""
    assert gating.struck_of(run, "reviewer.md", r30_page()) == []
    assert gating.handed_brief(types.SimpleNamespace(), "reviewer.md") == ""
    assert gating.struck_of(types.SimpleNamespace(), "reviewer.md",
                            "VERDICT: redo F-0051") == []


def test_an_undo_of_a_change_the_runner_did_not_hand_in_is_not_struck():
    run = handed(a_run())
    page = ("VERDICT: redo" + NL + "undo the edit at pantry/services/units.py:56"
            " (F-0024: a unit is trimmed by the caller)" + NL)
    assert gating.struck_of(run, "reviewer.md", page) == []
    assert "STRUCK" not in gating.handed_brief(run, "worker.md")


def test_a_fact_id_inside_a_longer_id_is_not_named():
    run = handed(a_run())
    assert gating.struck_of(run, "reviewer.md",
                            "VERDICT: redo" + NL + "see F-00510" + NL) == []


def test_the_handed_line_alone_names_it_in_any_spelling():
    run = handed(a_run())
    for at in ("pantry/services/units.py:57", "pantry\\services\\units.py:57",
               "./pantry/services/units.py:57"):
        page = "VERDICT: redo" + NL + "put back " + at + NL
        assert [s["fact"] for s in gating.struck_of(
            run, "reviewer.md", page)] == ["F-0051"], at


def test_a_review_that_is_not_a_redo_strikes_nothing_and_clears_a_strike():
    run = handed(a_run())
    assert gating.struck_of(run, "reviewer.md", typed_page())
    assert gating.struck_of(run, "reviewer.md", "VERDICT: ok" + NL
                            + "UNDO: F-0051" + NL) == []
    assert "STRUCK" not in gating.handed_brief(run, "worker.md")


def test_a_non_reviewer_page_strikes_nothing():
    run = handed(a_run())
    assert gating.struck_of(run, "worker.md", r30_page()) == []


def test_a_handed_fact_with_no_line_matched_is_named_by_its_scope():
    no_line = dict(F51, said="grep exits 1, the fact says 0")
    run = handed(a_run({"F-0051": no_line}))
    brief = gating.handed_brief(run, "reviewer.md")
    assert "F-0051 on pantry/services/" in brief
    assert gating.struck_of(run, "reviewer.md", "VERDICT: redo" + NL
                            + "UNDO: F-0051" + NL)[0]["at"] == ""


def test_the_head_says_what_was_struck():
    p = summary.a_pass("reviewer.md", "reviewer", 1, None, [], None, "redo",
                       "VERDICT: redo", struck=[{
                           "fact": "F-0051",
                           "at": "pantry/services/units.py:57",
                           "to": "worker.md"}])
    assert summary.struck_lines([p]) == [
        "reviewer.md's redo names the handed fix F-0051 at"
        " pantry/services/units.py:57, which the runner handed worker.md to"
        " fix: keep that fix"]
    assert summary.struck_lines([summary.a_pass(
        "reviewer.md", "reviewer", 1, None, [], None, "ok", "VERDICT: ok")]) \
        == []


# --- the shipped flow, canned answers ---------------------------------------

CHECK = 'grep -n -F "print(" calc.py exits 1'
PRINTS = AFTER.replace("    return a * b", "    print(a)" + NL
                       + "    return a * b")
WORKER = ("- calc.py: mul(a, b) added" + NL + NL + "HANDOFF" + NL + "DID:" + NL
          + "- calc.py:4-6 - mul added beside add" + NL + "END HANDOFF" + NL)
FIRST = ("VERDICT: redo" + NL + NL + "mul is not tried on a zero" + NL + NL
         + WORKER)
UNDO = ("VERDICT: redo" + NL + NL + "UNDO: F-0001 the print at calc.py:6 was"
        " taken out, which the feature does not need" + NL + NL
        + "mul is not tried on a negative number" + NL + NL + WORKER)


def the_fact():
    return NL.join(["## F-0001 live", "scope: calc.py", "kind: convention",
                    "claim: calc never prints",
                    "why: one error line on stderr, said by the caller",
                    "source: run r-1 step worker.md seq 2; evidence: TASK.md:3"
                    ' "mul(a, b) returns a times b"', "check: " + CHECK, ""])


def with_a_fact(tmp_path, monkeypatch, answers, writes):
    import test_wrong_test

    real = test_wrong_test.git

    def seeded(where, *args):
        if args[:1] == ("add",):
            path = Path(where) / "facts" / "calc.py.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(the_fact(), encoding="utf-8", newline=NL)
        return real(where, *args)

    monkeypatch.setattr(test_wrong_test, "git", seeded)
    return run_it(tmp_path, monkeypatch, answers, writes)


def test_the_shipped_flow_hands_the_fix_to_the_reviewer_and_strikes_its_undo(
        tmp_path, monkeypatch):
    import json

    answers = {"planner.md": [PLAN], "tester.md": [TESTER],
               # each go says other bytes: a prompt sent before is answered
               # from the run's cache, not asked
               "worker.md": [WORKER + "- calc.py: go " + str(k) + NL
                             for k in range(3)],
               "reviewer.md": [FIRST, UNDO, OK], "reviewer-runs.md": [OK]}
    writes = {"tester.md": [("tests/test_mul.py", RIGHT)],
              "worker.md": [("calc.py", PRINTS), ("calc.py", AFTER),
                            ("calc.py", AFTER + NL)]}
    asked, sent, code, folder, project = with_a_fact(tmp_path, monkeypatch,
                                                     answers, writes)
    goes = [n for n, s in enumerate(asked) if s == "reviewer.md"]
    assert len(goes) == 3, asked
    assert "WHAT THE RUNNER HANDED IN TO FIX" not in sent[goes[0]]
    assert "F-0001 on calc.py" in sent[goes[1]]
    workers = [n for n, s in enumerate(asked) if s == "worker.md"]
    assert "STRUCK BY THE RUNNER" in sent[workers[2]]
    assert "STRUCK BY THE RUNNER" not in sent[workers[1]]
    lines = [json.loads(x) for x in (folder / "steps.jsonl").read_text(
        encoding="utf-8").splitlines()]
    second = [r for r in lines if r["step"] == "reviewer.md"][1]
    assert second["struck"] == [{"fact": "F-0001", "at": "calc.py:6",
                                 "to": "worker.md"}]
    head = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "reviewer.md's redo names the handed fix F-0001 at calc.py:6" \
        in head
    assert "asked to undo" not in head
    assert code == stops.EXIT_OK
