"""a park whose question names an `override:` offers it as an answer: the
start-test hold, the spec-lines park and the no-red park. the option is
decided on the runner's record of the stop, never on the question's words,
and the answer composed for it is the very string a raw `--resume --answer`
takes, which carries the run on."""
import shutil
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
import test_golden as golden
from agentweft.runner import manifest, question, resume, ruling, stops

WHY = "the change holds"


def case_of(base, legs, **answers):
    case = dict(golden.CASES[base], legs=legs)
    case.pop("ends", None)
    case["answers"] = dict(case["answers"], **answers)
    return case


def park_of(flow, base, tmp_path, monkeypatch, capsys):
    """-> the question object the first leg of golden `base` parks on, read
    from its record as every face reads it."""
    golden.replay(flow, case_of((flow, base), [[]]), tmp_path, monkeypatch,
                  capsys)
    record = manifest.load(tmp_path / "runs" / resume.runs_for(flow)[-1])
    return record, question.of_record(record)


PARKS = [
    ("build-feature", "lead-asks-on-a-start-test", "let the change stand"),
    ("build-feature", "spec-rewrite", "let the spec change"),
    ("fix-with-test", "no-red-asks", "insist on a change"),
]


def test_the_no_red_override_says_what_it_does_there():
    text = ruling.red_asks("worker.md", "calc.py:2 already sums",
                           ["calc.py:2"], {})
    stopped = {"step": "worker.md", "cause": stops.PARKED, "why": "x"}
    q = question.of_stop(stopped, "r-1", leads=True, question=text)
    said = dict((o["id"], (o["label"], o["effect"])) for o in q["options"])
    assert said["override"] == (
        "insist on a change", "the run cannot end with no change: the step runs"
        " again under the ruling")
    again = question.of_stop(dict(stopped, cause=stops.NONE_AGAIN), "r-1",
                             question=text)
    assert dict((o["id"], (o["label"], o["effect"]))
                for o in again["options"])["override"] == said["override"]


@pytest.mark.parametrize("flow, base, label", PARKS)
def test_the_door_relays_the_override_the_question_names(
        flow, base, label, tmp_path, monkeypatch, capsys):
    record, q = park_of(flow, base, tmp_path, monkeypatch, capsys)
    assert "override:" in q["text"]
    assert question.resume_args(q, "override", WHY) == [
        "--answer", "override: " + WHY]
    assert dict((o["id"], o["label"]) for o in q["options"])[
        "override"] == label


def test_the_override_is_offered_on_the_record_never_on_the_words():
    worded = ruling.question_of_spec_lines("worker.md", [
        ("SPEC.md", 3, "sums are ints", None)])
    plain = {"step": "worker.md", "cause": stops.PARKED, "why": "x"}
    q = question.of_stop(plain, "r-1", leads=True, question=worded)
    assert question.ids_of(q) == ["answer", "you-decide"]
    for runner, label in ((ruling.edits_asked(["tests/t.py::test_a"]),
                           question.STANDS),
                          (ruling.lines_asked(["sums are ints"]),
                           question.SPEC_STANDS)):
        q = question.of_stop(dict(plain, runner=runner), "r-1", leads=False,
                             question="NEEDS: which one holds?")
        assert question.ids_of(q) == ["answer", "override"]
        assert (q["options"][1]["label"], q["options"][1]["effect"]) == label
        assert question.compose(q, "override", WHY) == "override: " + WHY
    held = question.of_stop(dict(plain, runner=ruling.edits_asked(
        ["tests/t.py::test_a"], held=True)), "r-1", question="NEEDS: x")
    assert question.ids_of(held) == ["override", "put-back"]


BUILT = ["VERDICT: ok\n\n" + golden.MUL_BUILT]
GOES_ON = {
    "lead-asks-on-a-start-test": dict(
        planner=[golden.MUL_PLAN + golden.MUL_ON_A_TEST, golden.MUL_PLAN],
        tester=[golden.MUL_RED],
        worker=[golden.say(golden.MUL_BUILT, {"calc.py": golden.WITH_MUL})],
        reviewer=BUILT, reviewer_runs=BUILT),
    "spec-rewrite": dict(
        worker=golden.CASES[("build-feature", "spec-rewrite")]["answers"][
            "worker.md"] * 2, reviewer=BUILT, reviewer_runs=BUILT),
    "no-red-asks": dict(worker=[golden.NO_RED_ASKS] + golden.FIXES[
        "worker.md"][:1] * 2),
}


def named(answers):
    return dict((k.replace("_", "-") + ".md", v) for k, v in answers.items())


@pytest.mark.parametrize("flow, base, label", PARKS)
def test_the_relayed_override_carries_the_run_on(flow, base, label, tmp_path,
                                                 monkeypatch, capsys):
    _, q = park_of(flow, base, tmp_path, monkeypatch, capsys)
    more = question.resume_args(q, "override", WHY)
    monkeypatch.chdir(tmp_path)
    for left in ("runs", "place", "flows"):
        shutil.rmtree(tmp_path / left, ignore_errors=True)
    case = case_of((flow, base), [[], ["--resume", golden.LAST] + more],
                   **named(GOES_ON[base]))
    got = golden.replay(flow, case, tmp_path, monkeypatch, capsys)
    first, then = got["printed"]
    assert any("waiting for a ruling" in l for l in first)
    assert not any("waiting for a ruling" in l for l in then), then
    step = q["step"]
    assert "ruled: " + step + " runs again with the answer" in then
    assert "started " + step in then
