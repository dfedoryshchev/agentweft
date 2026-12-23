"""a run cancelled while a step works, read off the recorded run of the hand
test: no question was asked, so none is said unanswered; the view names the
files the run left in the place, as the handoff does; and it says what was
spent, or that the call the cancel cut off left its cost unsaid."""
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.clients.claude_code import ClaudeCode
from agentweft.mcp import server
from agentweft.runner import door, doorcli, manifest, state, stops, summary

KEPT = Path(__file__).parent / "fixtures" / "cancelled-working"
RUN = "fix-with-test-2026-12-22-225703"
UNANSWERED = "unanswered when cancelled"
LEFT = "- left in the place, changed or new: 1 file (test_calc.py)"
CUT = "a call the cancel cut off, its cost not known"


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "RUNS", tmp_path)
    monkeypatch.setattr(server, "operator_mcp", lambda: {})
    shutil.copytree(KEPT, tmp_path / RUN)
    return tmp_path / RUN


def known(show):
    lines = show.split("\n")
    if "to know:" not in lines:
        return []
    out = lines[lines.index("to know:") + 1:]
    return out[:out.index("")] if "" in out else out


def show_of(run=RUN):
    return server.unfolded(server.called(door.status(run),
                                         client=ClaudeCode()))["show"]


def changed(folder, **data):
    path = folder / manifest.FILE
    was = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(dict(was, **data)), encoding="utf-8")


def test_the_recorded_cancel_of_a_working_step(folder):
    show = show_of()
    assert UNANSWERED not in show and "stopped: interrupted" not in show
    assert show.split("\n")[0] == "run " + RUN + " cancelled at worker.md by" \
        " operator:cli"
    assert known(show) == [LEFT, "- spent: " + CUT]


def test_the_terminal_says_the_cost_too(folder, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["run.py", "status", RUN])
    assert doorcli.cmd_status() == 0
    assert "spent: " + CUT in capsys.readouterr().out.split("\n")


SPENT = {"calls": 1, "counted_calls": 1, "reported_calls": 1,
         "unpriced": {"claude-opus-5-6": 1}, "usd": "0",
         "reported": "0.08221419999999999"}


def test_what_was_spent_before_the_cut_call_is_said_beside_it(folder):
    changed(folder, spend=SPENT)
    assert "- spent: $0.08 and " + CUT in known(show_of())


@pytest.mark.parametrize("lines", ["", "not json\n[1]\n"])
def test_a_leg_killed_before_it_wrote_its_step_leaves_the_cost_unknown(
        folder, lines):
    (folder / "steps.jsonl").write_text(lines, encoding="utf-8")
    changed(folder, at_work="worker.md")
    assert "- spent: " + CUT in known(show_of())


@pytest.mark.parametrize("spend, said", [
    ({}, "$0.00, with no call of it on the record"), ("SPENT", "$0.08")])
def test_a_leg_killed_before_its_first_call_had_none_cut_off(folder, spend,
                                                             said):
    (folder / "steps.jsonl").write_text("", encoding="utf-8")
    changed(folder, spend=SPENT if spend else {})
    assert "- spent: " + said in known(show_of())


def test_a_cancel_between_two_calls_cut_none_off(folder):
    line = json.loads((folder / "steps.jsonl").read_text(encoding="utf-8"))
    for more in ({"seconds": 0.0}, {"tokens": {"counted": True}, "cost": 0.08}):
        (folder / "steps.jsonl").write_text(json.dumps(dict(line, **more))
                                            + "\n", encoding="utf-8")
        changed(folder, spend=SPENT)
        assert "- spent: $0.08" in known(show_of())


ASKED = "- what should total([]) return?"


def test_a_question_that_was_asked_is_still_said_unanswered(folder):
    changed(folder, spend=SPENT, stopped={
        "step": "worker.md", "cause": stops.PARKED, "why": "needs a ruling",
        "question": "NEEDS: what should total([]) return?"},
        steps=[{"step": "worker.md", "state": manifest.RULING}])
    path = folder / summary.FILE
    path.write_text(path.read_text(encoding="utf-8").replace(
        "- stopped: interrupted at worker.md - interrupted while worker.md"
        " was running", ASKED + "\n  raised by worker"), encoding="utf-8")
    assert known(show_of()) == ["- unanswered when cancelled: " + ASKED[2:],
                                LEFT, "- spent: $0.08"]


def test_a_stop_that_was_no_question_is_named_as_the_stop_it_was(folder):
    stop = "- stopped: gate failed at worker.md - red-test: exit 0"
    changed(folder, spend=SPENT, stopped={
        "step": "worker.md", "cause": stops.GATE, "why": "red-test: exit 0"})
    path = folder / summary.FILE
    path.write_text(path.read_text(encoding="utf-8").replace(
        "- stopped: interrupted at worker.md - interrupted while worker.md"
        " was running", stop), encoding="utf-8")
    assert known(show_of()) == [stop, LEFT, "- spent: $0.08"]


@pytest.mark.parametrize("said, left", [
    ("nothing in the tree", None),
    ("nothing in the tree (and 2 changed before the run)", None),
    ("2 files (a (b).py, c.py) (and 1 changed before the run)",
     "2 files (a (b).py, c.py)"),
    ("5 files (a, b, c and 2 more)", "5 files (a, b, c and 2 more)")])
def test_the_files_are_the_ones_the_handoff_counts(folder, said, left):
    path = folder / summary.FILE
    path.write_text(path.read_text(encoding="utf-8").replace(
        "changed: 1 file (test_calc.py)", "changed: " + said),
        encoding="utf-8")
    assert [l for l in known(show_of()) if l.startswith("- left ")] == (
        ["- left in the place, changed or new: " + left] if left else [])


def test_a_run_that_was_not_cancelled_says_neither(folder):
    changed(folder, cancelled=None, state=manifest.FINISHED, stopped=None,
            outcome=stops.DONE)
    show = show_of()
    assert "left in the place" not in show and "spent: " not in show
