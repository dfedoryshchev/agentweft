"""a question a step asked in its handoff and went on past is handed to the
next step as asked and gone on past, never read as one the run parked on:
nothing waits on its answer, and the next step does not ask it again."""
import sys

sys.path.insert(0, ".")
from agentweft.runner import handoff

NL = chr(10)
BLOCK = ("HANDOFF" + NL + "DID:" + NL + "- wrote the test" + NL
         + "QUESTION: what should total([]) return?" + NL
         + "RECOMMEND: 0" + NL + "END HANDOFF" + NL)


def test_an_asked_question_is_labelled_asked_and_gone_on_past():
    h = handoff.Handoff("worker", "did it" + NL + NL + BLOCK)
    said = NL.join(handoff.brief(h))
    head = said.split(NL)[said.split(NL).index("") + 1]
    assert head == handoff.ASKED_HEAD
    assert "- what should total([]) return? (asked by worker and went on)" \
        in said
    assert "park" not in head


def test_a_question_carried_from_an_earlier_step_names_who_asked_it():
    h = handoff.Handoff("patcher", "patched it" + NL,
                        asked=[("worker", "what should total([]) return?")])
    said = NL.join(handoff.brief(h))
    assert handoff.ASKED_HEAD in said
    assert "- what should total([]) return? (asked by worker and went on)" \
        in said


ROUNDING = "should mul round a float product to an int?"


def test_a_question_the_operator_answered_is_listed_under_its_own_head():
    h = handoff.Handoff("worker", "built it" + NL,
                        asked=[("planner", ROUNDING),
                               ("tester", "is 0 a valid input?")],
                        answered=[("planner", ROUNDING)])
    said = NL.join(handoff.brief(h))
    assert handoff.ANSWERED_HEAD in said
    assert "- " + ROUNDING + " (asked by planner, answered by the operator)" \
        in said
    went = said[said.index(handoff.ASKED_HEAD):]
    assert ROUNDING not in went
    assert "- is 0 a valid input? (asked by tester and went on)" in went


def test_only_answered_questions_leave_no_went_on_head():
    h = handoff.Handoff("worker", "built it" + NL,
                        asked=[("planner", ROUNDING)],
                        answered=[("planner", ROUNDING)])
    said = NL.join(handoff.brief(h))
    assert handoff.ASKED_HEAD not in said
    assert handoff.ANSWERED_HEAD in said


def passes(*rows):
    return [dict(zip(("run", "step", "role", "outcome", "questions"), r),
                 block={"questions": [{"question": q} for q in r[4]]})
            for r in rows]


def test_the_asks_of_an_answered_leg_are_its_parked_pass_and_the_lead_s_go():
    from agentweft.runner import summary

    every = passes(
        ("leg-1", "planner.md", "planner", "ok", ["is it one or two?"]),
        ("leg-1", "worker.md", "worker", "parked", []),
        ("leg-1", "planner.md", "planner", "escalated", [ROUNDING]),
        ("leg-2", "worker.md", "worker", "ok", []))
    assert summary.answered_asks(every, ["leg-1"]) == [("planner", ROUNDING)]
    assert summary.answered_asks(every, []) == []


def test_after_an_escalation_the_operator_answered_no_later_step_is_told_it_went_on(
        tmp_path, monkeypatch, capsys):
    import test_golden as g

    seen = []
    real = g.Script.__init__

    def init(self, *a, **k):
        real(self, *a, **k)
        seen.append(self)

    monkeypatch.setattr(g.Script, "__init__", init)
    g.replay("build-feature", g.CASES[("build-feature", "escalated-resume")],
             tmp_path, monkeypatch, capsys)
    later = [(s, p) for s, _, n, p in seen[0].prompts
             if s in ("reviewer.md", "reviewer-runs.md")]
    assert later
    for step, prompt in later:
        assert "(asked by planner and went on)" not in prompt, step
        assert handoff.ANSWERED_HEAD in prompt, step
        assert ("- " + ROUNDING + " (asked by planner, answered by the"
                " operator)") in prompt, step
