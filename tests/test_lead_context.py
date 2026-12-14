"""the lead decides with the run in front of it.

when a step asks the lead, the lead's go is handed, before the question,
what the run has done since the lead's own page: each later step's answer,
the asker's included, and the gate table so far, built by the runner and
capped. a lead that is no step of its route gets the same.
"""
import sys

sys.path.insert(0, ".")
from agentweft.runner import lead
from test_lead import DECIDED, build

TESTER_SAID = "FAILS: ImportError: cannot import name 'mul' from 'calc'"


def decided_prompt(tmp_path, monkeypatch):
    asked, sent, code, folder, _ = build(tmp_path, monkeypatch, [DECIDED])
    goes = [p for s, p in zip(asked, sent) if s == "planner.md"]
    assert len(goes) >= 2, asked
    return goes[1], code


def test_the_lead_is_handed_every_answer_since_its_own_page(tmp_path,
                                                            monkeypatch):
    prompt, code = decided_prompt(tmp_path, monkeypatch)
    assert code == 0
    track = prompt[:prompt.index("QUESTION FOR THE LEAD")]
    assert lead.TRACK_HEAD in track
    assert TESTER_SAID in track
    assert "NEEDS: should mul round a float product to an int?" in track


def test_the_lead_is_handed_the_gate_table_so_far(tmp_path, monkeypatch):
    prompt, _ = decided_prompt(tmp_path, monkeypatch)
    track = prompt[:prompt.index("QUESTION FOR THE LEAD")]
    assert "## tester.md" in track
    assert "red-test" in track


def test_a_lead_that_is_no_step_gets_the_track_too(tmp_path, monkeypatch):
    from test_fix_lead import CLOSE, LEAD, NO_RED_ASKS, NOTHING_TO_TEST, fix

    asked, sent, _, _, _ = fix(tmp_path, monkeypatch, {
        "worker.md": [NO_RED_ASKS, NOTHING_TO_TEST], LEAD: [CLOSE]})
    prompt = sent[asked.index(LEAD)]
    track = prompt[:prompt.index("QUESTION FOR THE LEAD")]
    assert prompt.index("the request:") < prompt.index(lead.TRACK_HEAD)
    assert "## worker.md" in track
    assert "wrote no test: add(1, 2) gives 3" in track


def test_the_track_is_capped_and_says_so():
    long = "\n".join("line " + str(n) for n in range(500))
    said = lead.track([("tester.md", long), ("worker.md", "- calc.py: mul")],
                      "## tester.md\nPASS red-test\n", per_step=40,
                      most=2000)
    assert "line 0" in said and "line 39" in said and "line 40" not in said
    assert "460 more lines" in said
    assert len(said) <= 2000 + 200
    assert "- calc.py: mul" in said


def test_with_nothing_done_since_the_lead_the_track_is_empty():
    assert lead.track([], "") == ""
