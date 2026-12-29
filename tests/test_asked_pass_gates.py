"""a pass that built, ran its gates and then asked keeps what the gates said on
its line, whoever answered it: the lead, or an ASSUMED item of the run."""
import json
import sys

sys.path.insert(0, ".")
from agentweft.runner import loop
from test_no_lead_question import ASKS, PATCHER, WORKER, a_bug, block, writes
from test_spec_conflict import folders, go, plain

LEAD = "architect.md"
NL = chr(10)
DECIDES = ("DECIDED: leave strings as they are" + NL
           + "why: calc.py:2 takes numbers" + NL)


def lines_of(folder, name):
    return [json.loads(l) for l in (folder / name).read_text(
        encoding="utf-8").splitlines() if l.strip()]


def a_question_answered(tmp_path, monkeypatch):
    a_bug(tmp_path)
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test", plain({
        "worker.md": [ASKS, WORKER + block()], LEAD: [DECIDES],
        "patcher.md": [PATCHER + block()]}), writes(tmp_path),
        "--task", "add(1, 2) returns -1.")
    [folder] = folders(tmp_path)
    return asked, code, folder


def kept(folder):
    """the gates a pass that asked ran are on its line, and timed under its
    number."""
    [asked] = [l for l in lines_of(folder, "steps.jsonl")
               if l["step"] == "worker.md" and l["outcome"] == "asked"]
    names = [g["gate"] for g in asked["gates"]]
    assert "red-test" in names, asked["gates"]
    assert all(g["ok"] for g in asked["gates"])
    timed = [l["gate"] for l in lines_of(folder, "gates.jsonl")
             if l["seq"] == asked["seq"]]
    assert "red-test" in timed
    assert asked["won"] == "built-then-asked"


def test_the_gates_of_a_pass_the_lead_answered_are_on_its_line(
        tmp_path, monkeypatch):
    asked, code, folder = a_question_answered(tmp_path, monkeypatch)
    assert asked[:3] == ["worker.md", LEAD, "worker.md"]
    assert code == 0
    kept(folder)


def test_the_gates_of_a_pass_an_assumed_item_answered_are_on_its_line(
        tmp_path, monkeypatch):
    once = []

    def assumed(run, step, question, run_id):
        once.append(step)
        return ("the plan assumed it", "") if len(once) == 1 else None

    monkeypatch.setattr(loop, "assumed_answer", assumed)
    asked, code, folder = a_question_answered(tmp_path, monkeypatch)
    assert asked[:2] == ["worker.md", "worker.md"]
    kept(folder)


def test_a_pass_that_asked_before_any_gate_ran_claims_none(
        tmp_path, monkeypatch):
    said = ("NEEDS: should add take strings?" + NL
            + "RECOMMEND: 0. leave them" + NL)
    a_bug(tmp_path)
    go(tmp_path, monkeypatch, "fix-with-test", plain({
        "worker.md": [said, WORKER + block()], LEAD: [DECIDES],
        "patcher.md": [PATCHER + block()]}), writes(tmp_path),
        "--task", "add(1, 2) returns -1.")
    [asked] = [l for l in lines_of(folders(tmp_path)[0], "steps.jsonl")
               if l["step"] == "worker.md" and l["outcome"] == "asked"]
    assert asked["gates"] == []
