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
