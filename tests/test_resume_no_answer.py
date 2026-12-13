"""a resume never stands in for an answer: a run paused for the operator's
go, or waiting at its cap, is carried on by `answer`, which records who
answered and how, never by `agentweft resume`, which would pass for `go` or
lift the cap stamped operator:cli with no answer in the record."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import door, question


def waiting(monkeypatch, kind, ids):
    q = {"id": "f-1-q1", "kind": kind,
         "answer": {"option": {"enum": list(ids)}}}
    monkeypatch.setattr(door.result, "of_run", lambda run: {
        "status": "input_required", "flow": "f", "run": "f-1", "leg": "f-1",
        "alive": None, "questions": [q]})
    started = []
    monkeypatch.setattr(door, "next_leg",
                        lambda *a, **k: started.append(a) or {})
    return started


def test_a_resume_of_a_paused_run_is_refused_naming_answer(monkeypatch):
    started = waiting(monkeypatch, question.PAUSE, [question.GO])
    with pytest.raises(ValueError) as e:
        door.resume("f-1", [])
    assert "agentweft answer f-1" in str(e.value)
    assert "--option go" in str(e.value)
    assert started == []


@pytest.mark.parametrize("args", [[], ["--max-calls", "999"],
                                  ["--max-tokens", "9999999"]])
def test_a_resume_of_a_run_waiting_at_its_cap_is_refused(monkeypatch, args):
    started = waiting(monkeypatch, question.BUDGET,
                      [question.RAISE, question.YOU_DECIDE])
    with pytest.raises(ValueError) as e:
        door.resume("f-1", args)
    assert "--option raise" in str(e.value)
    assert started == []


def test_a_resume_of_a_run_waiting_on_other_words_is_left_as_it_was(
        monkeypatch):
    started = waiting(monkeypatch, question.NEEDS, [question.ANSWER])
    door.resume("f-1", [])
    assert len(started) == 1
