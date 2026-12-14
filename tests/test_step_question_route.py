"""a step's question goes to the flow's lead when it is raised.

in a flow with a lead, a QUESTION in the HANDOFF block of any step but the
lead goes to the lead before any later step runs. the lead settles it, and
the step runs again with the decision, or escalates it, and the run waits
for the operator with the question as the step wrote it.

the flow is the shipped fix-with-test (`lead: architect`), on fake answers
and a real git place.
"""
import json
import sys

sys.path.insert(0, ".")
from agentweft.runner import asking, stops
from test_spec_conflict import a_place, end, folders, go, plain

NL = chr(10)
BUGGY = ("def total(xs):" + NL + "    out = xs[0]" + NL
         + "    for x in xs[1:]:" + NL + "        out += x" + NL
         + "    return out" + NL)
FIXED = ("def total(xs):" + NL + "    if not xs:" + NL
         + "        raise ValueError('total of an empty list')" + NL
         + "    out = xs[0]" + NL + "    for x in xs[1:]:" + NL
         + "        out += x" + NL + "    return out" + NL)
RED = ("from calc import total" + NL + NL + NL
       + "def test_total_empty_list_does_not_raise_index_error():" + NL
       + "    try:" + NL + "        total([])" + NL
       + "    except ValueError:" + NL + "        pass" + NL)
ASKED = ("What should total([]) return (or raise) instead of IndexError?"
         " calc.py:2 reads xs[0]; 0; None; or a clear ValueError")
QUESTION = ("QUESTION: " + ASKED + NL + "SETTLED BY: none" + NL
            + "RECOMMEND: none, the request says only the operator can answer"
            " this" + NL + "SIZE: one line in calc.py" + NL)
TASK = "total([]) raises IndexError."
AT_WORKER = stops.PARKED + " at worker.md"


def block(asks="QUESTION: none" + NL, did="wrote a failing test for total"):
    return (NL + "HANDOFF" + NL + "DID:" + NL + "- " + did + NL
            + "DOUBTS:" + NL + "- none" + NL + asks + "END HANDOFF" + NL)


WORKER = ("FAILS: IndexError: list index out of range" + NL
          + "TEST: tests/test_calc.py" + NL + NL + RED)
ASKS = WORKER + block(QUESTION)
PATCHER = ("TEST: tests/test_calc.py" + NL + NL + "+    if not xs:" + NL
           + block(did="total raises ValueError on an empty list"))
ESCALATE = "ESCALATE: what total([]) returns is the operator's call" + NL
DECIDED = ("DECIDED: a clear ValueError" + NL
           + "why: calc.py:2 reads xs[0], and a ValueError names the empty"
           " list where None would pass it on" + NL)


def a_bug(tmp_path):
    return a_place(tmp_path / "project", {"calc.py": BUGGY,
                                          "conftest.py": ""})


def writes(tmp_path):
    place = tmp_path / "project"

    def edits(step, n):
        if step == "worker.md":
            (place / "tests").mkdir(exist_ok=True)
            (place / "tests" / "test_calc.py").write_text(RED,
                                                          encoding="utf-8")
        if step == "patcher.md":
            (place / "calc.py").write_text(FIXED, encoding="utf-8")
    return edits


def held(folder):
    lines = [json.loads(l) for l in (folder / "steps.jsonl").read_text(
        encoding="utf-8").splitlines() if l.strip()]
    return [stops.park_of(l) for l in lines if stops.park_of(l)]


def test_a_worker_s_question_goes_to_the_lead_before_the_patcher_and_parks_on_escalate(
        tmp_path, monkeypatch):
    a_bug(tmp_path)
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test",
                        plain({"worker.md": [ASKS],
                               "architect.md": [ESCALATE],
                               "patcher.md": [PATCHER]}),
                        writes(tmp_path), "--task", TASK)
    assert asked[:2] == ["worker.md", "architect.md"], asked
    assert "patcher.md" not in asked
    assert code == stops.EXIT_STOP
    assert end(tmp_path).status == AT_WORKER
    found = folders(tmp_path)[-1]
    shown = (found / "question.md").read_text(encoding="utf-8")
    assert shown.startswith("NEEDS: " + ASKED), shown
    assert "the operator's call" in shown
    assert held(found)[-1][0] == stops.BY_ESCALATED


def test_the_lead_s_decision_goes_back_to_the_step_and_the_run_carries_on(
        tmp_path, monkeypatch):
    a_bug(tmp_path)
    asked, sent, code = go(tmp_path, monkeypatch, "fix-with-test",
                           plain({"worker.md": [ASKS, WORKER + block()],
                                  "architect.md": [DECIDED],
                                  "patcher.md": [PATCHER]}),
                           writes(tmp_path), "--task", TASK)
    assert asked[:4] == ["worker.md", "architect.md", "worker.md",
                         "patcher.md"], asked
    assert "a clear ValueError" in sent[2]
    assert not end(tmp_path).status.startswith(stops.PARKED)
    from test_stops import steps_of

    found = folders(tmp_path)[-1]
    assert [l["outcome"] for l in steps_of(found)].count("decided") == 1
    head = (found / "handoff.md").read_text(encoding="utf-8")
    assert "a clear ValueError" in head


def test_a_repeat_of_a_question_the_lead_settled_is_not_asked_again(
        tmp_path, monkeypatch):
    a_bug(tmp_path)
    asked, _, _ = go(tmp_path, monkeypatch, "fix-with-test",
                     plain({"worker.md": [ASKS],
                            "architect.md": [DECIDED],
                            "patcher.md": [PATCHER]}),
                     writes(tmp_path), "--task", TASK)
    assert asked.count("architect.md") == 1, asked
    assert "patcher.md" in asked
    assert not end(tmp_path).status.startswith(stops.PARKED)


def test_a_question_raised_after_the_product_changed_is_still_asked_of_the_lead(
        tmp_path, monkeypatch):
    a_bug(tmp_path)
    said = {"worker.md": [WORKER + block()],
            "patcher.md": [PATCHER.replace("QUESTION: none" + NL, QUESTION)],
            "architect.md": [ESCALATE]}
    asked, _, _ = go(tmp_path, monkeypatch, "fix-with-test", plain(said),
                     writes(tmp_path), "--task", TASK)
    assert asked[:3] == ["worker.md", "patcher.md", "architect.md"], asked
    assert not end(tmp_path).status.startswith(stops.PARKED)
    head = (folders(tmp_path)[-1] / "handoff.md").read_text(encoding="utf-8")
    assert asking.LEAD_WOULD.format(step="patcher.md") in head
