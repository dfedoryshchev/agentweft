"""a review that still asks for a redo once the work has gone back as often
as the flow allows goes to the flow's lead for one go before the operator is
asked: the lead gives it one more go past the cap (counted apart from the
call cap), sends it up, or lets the work through, which loosens the
reviewer's redo and so is observed only (`would_let`) while the run parks as
before. a flow with no lead parks as before, and so does an answer the
runner cannot read as one of the two picks.
"""
import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.orchestrate import decisions
from agentweft.runner import asking, engine, stops

from test_lead import (AFTER, FLOWS, NL, OK, PLAN, RETRO, TEST, TESTER,
                       WORKER, run_it)

REDO = "VERDICT: redo" + NL + NL + "mul is not tried on a negative number" + NL
THROUGH = ("DECIDED: let it through" + NL
           + "why: TASK.md:3 asks for a times b, which the tests prove; the"
           " negative case is a nicety" + NL)
AGAIN = ("DECIDED: one more go" + NL
         + "why: the finding is a missing case the tester can add" + NL)
UP = "ESCALATE: whether a negative case is wanted is the operator's" + NL
NEITHER = ("DECIDED: maybe later" + NL + "why: not sure" + NL)


def stubborn(tmp_path, monkeypatch, lead_says, reviews=(REDO,)):
    answers = {"planner.md": [PLAN] + list(lead_says),
               "tester.md": [TESTER],
               "worker.md": [WORKER + "- calc.py: go " + str(k) + NL
                             for k in range(6)],
               "reviewer.md": list(reviews), "reviewer-runs.md": [OK]}
    # each go says and writes other bytes: a prompt sent before is answered
    # from the run's cache, not asked
    writes = {"tester.md": [("tests/test_mul.py", TEST)],
              "worker.md": [("calc.py", AFTER + NL * k) for k in range(6)]}
    return run_it(tmp_path, monkeypatch, "build-feature", answers, writes)


def lines_of(folder):
    return [json.loads(x) for x in (folder / "steps.jsonl").read_text(
        encoding="utf-8").splitlines()]


def ran(folder, step):
    return sum(1 for r in lines_of(folder) if r["step"] == step)


def test_the_lead_is_asked_before_the_operator_at_the_cap(tmp_path,
                                                          monkeypatch):
    asked, sent, code, folder, project = stubborn(tmp_path, monkeypatch,
                                                  [UP])
    assert ran(folder, "reviewer.md") == 3
    assert asked.count("planner.md") == 2
    assert "A REDO PAST THE CAP" in sent[asked.index("planner.md", 1)]
    assert "mul is not tried on a negative number" in \
        sent[asked.index("planner.md", 1)]
    assert code == stops.EXIT_STOP
    why = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "still asks for a redo" in why
    assert "escalated it: whether a negative case is wanted" in why
    rows = lines_of(folder)
    assert [r["outcome"] for r in rows if r["step"] == "planner.md"][-1] \
        == "escalated"


def test_let_through_is_observed_and_the_run_parks_as_before(tmp_path,
                                                             monkeypatch):
    asked, sent, code, folder, project = stubborn(tmp_path, monkeypatch,
                                                  [THROUGH])
    assert code == stops.EXIT_STOP
    assert ran(folder, "reviewer.md") == 3
    assert "reviewer-runs.md" not in asked
    assert ran(folder, "worker.md") == 3
    kept = project / decisions.FILE
    assert not kept.is_file() or "let it through" not in kept.read_text(
        encoding="utf-8")
    rows = lines_of(folder)
    third = [r for r in rows if r["step"] == "reviewer.md"][-1]
    assert third["outcome"] == "parked"
    assert third["would_let"] == {
        "by": "planner.md",
        "why": "TASK.md:3 asks for a times b, which the tests prove; the"
               " negative case is a nicety"}
    assert [r["outcome"] for r in rows if r["step"] == "planner.md"][-1] \
        == "overruled"
    head = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "would go on past the cap on the lead's word, observed only" \
        in head
    assert "planner.md would let reviewer.md's redo through" in head
    assert "the negative case is a nicety" in head
    why = [r for r in rows if r["step"] == "reviewer.md"][-1]["why"]
    assert "still asks for a redo" in why
    assert "observed only" in why


def test_no_would_let_on_a_line_the_lead_did_not_let_through(tmp_path,
                                                             monkeypatch):
    asked, sent, code, folder, project = stubborn(tmp_path, monkeypatch,
                                                  [UP])
    assert all("would_let" not in r for r in lines_of(folder))
    head = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "on the lead's word, observed only" not in head


def test_one_more_go_sends_the_work_back_once_past_the_cap(tmp_path,
                                                           monkeypatch):
    asked, sent, code, folder, project = stubborn(
        tmp_path, monkeypatch, [AGAIN], reviews=(REDO, REDO, OK))
    assert ran(folder, "worker.md") == 4
    assert ran(folder, "reviewer.md") == 4
    assert "reviewer-runs.md" in asked, (folder / "handoff.md").read_text(
        encoding="utf-8")[:700]
    assert code == stops.EXIT_OK


def test_one_more_go_still_red_parks_with_no_second_lead_pass(tmp_path,
                                                              monkeypatch):
    asked, sent, code, folder, project = stubborn(tmp_path, monkeypatch,
                                                  [AGAIN])
    assert ran(folder, "reviewer.md") == 4
    assert asked.count("planner.md") == 2
    assert code == stops.EXIT_STOP
    why = [r for r in lines_of(folder) if r["step"] == "reviewer.md"][-1][
        "why"]
    assert "gone back 3 times already" in why
    assert "send_backs: 2, and one more go planner.md gave" in why
    assert "send_backs: 3" not in why


def test_the_head_says_the_cap_pass_as_itself(tmp_path, monkeypatch):
    asked, sent, code, folder, project = stubborn(tmp_path, monkeypatch,
                                                  [UP])
    head = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "scope creep" not in head
    assert "what was found after the build" not in head
    assert "redo cap: 1 call on the lead's call at the redo cap" in head
    assert head.count("- handoff missing: planner.md") == 1
    cap = [r for r in lines_of(folder) if r["step"] == "planner.md"][-1]
    assert cap["cap_pass"] is True
    assert cap["won"] == "ruling"


@pytest.mark.parametrize("says,won", [(AGAIN, "decided"),
                                      (THROUGH, "ruling")])
def test_the_cap_pass_won_reads_what_it_did(tmp_path, monkeypatch, says,
                                            won):
    asked, sent, code, folder, project = stubborn(tmp_path, monkeypatch,
                                                  [says])
    cap = [r for r in lines_of(folder) if r["step"] == "planner.md"][1]
    assert cap["cap_pass"] is True and cap["won"] == won
    head = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "scope creep" not in head


def test_a_plan_pass_carries_no_cap_mark(tmp_path, monkeypatch):
    asked, sent, code, folder, project = stubborn(tmp_path, monkeypatch,
                                                  [UP])
    plan = [r for r in lines_of(folder) if r["step"] == "planner.md"][0]
    assert "cap_pass" not in plan


def test_the_finding_pass_and_the_cap_pass_are_counted_apart_by_label():
    from agentweft.guardrails.budget import Budget, CAP, FOUND

    b = Budget(max_calls=10)
    for _ in range(4):
        b.charge("x", "y")
    b.apart(1)
    b.apart(2, CAP)
    said = b.summary()
    assert "(1 on " + FOUND + " and 2 on " + CAP + ", counted apart" in said
    assert b.apart_calls == 3
    again = Budget(max_calls=10).restore(b.saved())
    assert again.apart_by == {FOUND: 1, CAP: 2}
    c = Budget(max_calls=10)
    c.charge("x", "y")
    c.apart(1, CAP)
    assert "(1 on " + CAP + ", counted apart from the call cap)" in \
        c.summary()


def test_an_answer_that_is_neither_pick_parks(tmp_path, monkeypatch):
    asked, sent, code, folder, project = stubborn(tmp_path, monkeypatch,
                                                  [NEITHER])
    assert code == stops.EXIT_STOP
    why = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "neither let it through nor one more go" in why
    assert "reviewer-runs.md" not in asked


def test_a_lead_answer_with_no_decision_parks(tmp_path, monkeypatch):
    asked, sent, code, folder, project = stubborn(tmp_path, monkeypatch,
                                                  [PLAN])
    assert code == stops.EXIT_STOP
    assert "reviewer-runs.md" not in asked


def test_a_flow_with_no_lead_parks_with_no_lead_call(tmp_path, monkeypatch):
    answers = {"worker.md": ["FAILS: assert add(1, 2) == 3" + NL
                             + "TEST: tests/test_add.py" + NL, WORKER],
               "patcher.md": [WORKER], "reviewer.md": [REDO]}
    asked, sent, code, folder, project = run_it(
        tmp_path, monkeypatch, "fix-with-test", answers, {}, task="x")
    assert "A REDO PAST THE CAP" not in "".join(sent)


def test_the_cap_brief_drops_the_escalation_under_a_hand_back():
    said = asking.cap_brief("reviewer.md", 2, "VERDICT: redo", True)
    assert "ESCALATE" not in said
    assert "`DECIDED: let it through`" in said
    assert "`DECIDED: one more go`" in said
    assert "ESCALATE" in asking.cap_brief("reviewer.md", 2, "x", False)


@pytest.mark.parametrize("must", [True, False])
def test_the_cap_brief_says_a_let_through_is_recorded_and_parks(must):
    said = asking.cap_brief("reviewer.md", 2, "VERDICT: redo", must)
    through = said.split("`DECIDED: let it through`", 1)[1].split("\n")[0]
    assert "goes on" not in through
    assert "recorded" in through
    assert "parks for the operator" in through


def test_the_lead_s_own_redo_never_asks_itself():
    class Run:
        lead = "reviewer.md"
    assert asking.cap_pass(Run(), "reviewer.md", 2, "x", "w") == \
        (None, None, "")


def test_no_lead_parks_as_before():
    class Run:
        lead = None
    assert asking.cap_pass(Run(), "reviewer.md", 2, "x", "w") == \
        (None, None, "")


def test_the_lead_gets_one_go_per_step():
    class Run:
        pass
    run = Run()
    assert asking.cap_once(run, "reviewer.md")
    assert not asking.cap_once(run, "reviewer.md")
    assert asking.cap_once(run, "reviewer-runs.md")


def test_a_hand_back_on_a_park_that_takes_no_answer_carries_it_on(
        tmp_path, monkeypatch, capsys):
    asked, sent, code, folder, project = stubborn(tmp_path, monkeypatch,
                                                  [UP])
    assert code == stops.EXIT_STOP
    monkeypatch.setattr(sys, "argv", [
        "run.py", "build-feature", "--force", "--flows", str(FLOWS),
        "--resume", folder.name, "--answer", "you decide"])
    capsys.readouterr()
    again = engine.main()
    said = capsys.readouterr().out
    assert "is not waiting for a ruling" not in said
    assert "takes no answer: you decide is taken as carrying it on" in said
    assert again != 1


def test_any_other_answer_on_such_a_park_is_still_refused(
        tmp_path, monkeypatch, capsys):
    asked, sent, code, folder, project = stubborn(tmp_path, monkeypatch,
                                                  [UP])
    monkeypatch.setattr(sys, "argv", [
        "run.py", "build-feature", "--force", "--flows", str(FLOWS),
        "--resume", folder.name, "--answer", "keep it"])
    capsys.readouterr()
    assert engine.main() == 1
    assert "is not waiting for a ruling" in capsys.readouterr().out


def test_a_let_through_park_asks_nothing_past_the_lead_s_pass(tmp_path,
                                                             monkeypatch):
    asked = stubborn(tmp_path, monkeypatch, [THROUGH])[0]
    assert asked[-1] == "planner.md"
    assert asked.count("planner.md") == 2
    assert RETRO not in asked
