"""a run stopped in a go a step was sent back for, with nothing for a person to
judge, tells that step why it goes again when it is carried on: the send-back
is counted across the stop, so the go it bought is not spent blind.

the shipped build-feature flow and small ones, on canned answers, stopped by
a provider at its limit or by a kill.
"""
import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import engine, errors, stops

from test_manifest_resume import a_flow, asking, folders, run, steps_of
from test_would_pass import CASE, MORE, NAMED, SIX, WRONG_WAY
from test_wrong_test import (AFTER, FLOWS, NL, OK, PLAN, RIGHT, TESTER,
                             WORKER, WRONG, claim, run_it)

LIMIT, KILL = "limit", "kill"
HOWS = pytest.mark.parametrize("how", [LIMIT, KILL])
GATE = ["gates:", "  - gate: command", "    command: " + json.dumps(
    [sys.executable, "-c", "import os, sys; print('the total is off by one');"
     " sys.exit(0 if os.path.exists('ok') else 1)"])]
SAYS = "off by one"
REDO = "VERDICT: redo" + NL + "the ceiling is lost" + NL
LOST = "the ceiling is lost"
FINE = "VERDICT: ok" + NL


class Stopped(object):
    """raises the outage a go stops on. for a kill, the run's record is kept
    as it is on disk at that call and put back by `dead`, since a process that
    went away wrote nothing after it."""

    def __init__(self, tmp_path):
        self.tmp_path = tmp_path
        self.kept = []

    def at(self, how):
        if how == KILL:
            path = folders(self.tmp_path)[-1] / "manifest.json"
            self.kept.append((path, path.read_bytes()))
        raise errors.Outage("hit your limit", "7pm")

    def dead(self):
        for path, data in self.kept:
            path.write_bytes(data)
        del self.kept[:]


def small(tmp_path, monkeypatch, steps, answer, tail="send_backs: 1" + NL):
    """`answer(n, step, prompt)` is what the nth call says, LIMIT or KILL for
    one that stops the run. -> (the calls, go) where go(*flags) runs the
    flow, or its newest run on with `go.on()`."""
    a_flow(tmp_path, monkeypatch, "f", steps, tail=tail)
    stopped = Stopped(tmp_path)

    def said(step, prompt):
        out = answer(len(asked), step, prompt)
        return stopped.at(out) if out in (LIMIT, KILL) else out

    asked = asking(monkeypatch, said)

    def go(*flags):
        code = run(monkeypatch, "f", "--force", *flags)
        stopped.dead()
        return code

    go.on = lambda *flags: go("--resume", folders(tmp_path)[-1].name, *flags)
    return asked, go


@HOWS
def test_a_step_a_gate_sent_back_is_told_what_failed_after_a_stop(
        tmp_path, monkeypatch, how):
    def answer(n, step, prompt):
        if n == 2:
            return how
        if SAYS in prompt:
            (tmp_path / "ok").write_text("", encoding="utf-8")
        return "go " + str(n)

    asked, go = small(tmp_path, monkeypatch, [("a", GATE), ("b", [])], answer)
    go()
    assert go.on() == stops.EXIT_OK
    assert asked[2][1] == asked[1][1]
    assert SAYS not in asked[3][1]


@HOWS
def test_a_step_a_reviewer_sent_back_is_handed_its_page_after_a_stop(
        tmp_path, monkeypatch, how):
    def answer(n, step, prompt):
        if n == 4:
            return how
        if step == "reviewer.md":
            return REDO if n == 3 else FINE
        return "work " + str(n) + NL

    asked, go = small(tmp_path, monkeypatch,
                      [("planner", []), ("worker", []), ("reviewer", [])],
                      answer)
    go()
    assert go.on() == stops.EXIT_OK
    assert steps_of(asked) == ["planner.md", "worker.md", "reviewer.md",
                               "worker.md", "worker.md", "reviewer.md"]
    assert LOST in asked[4][1] and "here is what reviewer" in asked[4][1]
    line = json.loads((folders(tmp_path)[-1] / "steps.jsonl").read_text(
        encoding="utf-8").split(NL)[0])
    assert (line["step"], line["from"]) == ("worker.md", "reviewer.md")


def test_a_run_stopped_twice_in_the_same_go_still_tells_why(tmp_path,
                                                            monkeypatch):
    stopped = {3: LIMIT, 4: KILL, 5: LIMIT}

    def answer(n, step, prompt):
        if n in stopped:
            return stopped[n]
        if step == "reviewer.md":
            return REDO if n == 2 else FINE
        return "work " + str(n) + NL

    asked, go = small(tmp_path, monkeypatch,
                      [("worker", []), ("reviewer", [])], answer)
    go()
    go.on()
    go.on()
    assert go.on() == stops.EXIT_OK
    assert [LOST in p for _, p in asked[2:]] == [True] * 4 + [False]


def test_the_gate_s_words_and_the_reviewer_s_page_are_both_handed_on(
        tmp_path, monkeypatch):
    def answer(n, step, prompt):
        if n == 4:
            return LIMIT
        if step == "reviewer.md":
            (tmp_path / "ok").unlink()
            return REDO if n == 2 else FINE
        if n == 1 or n == 5:
            (tmp_path / "ok").write_text("", encoding="utf-8")
        return "work " + str(n) + NL

    asked, go = small(tmp_path, monkeypatch,
                      [("worker", GATE), ("reviewer", [])], answer)
    go()
    assert steps_of(asked) == ["worker.md", "reviewer.md", "worker.md",
                               "worker.md"]
    assert go.on() == stops.EXIT_OK
    assert SAYS in asked[4][1] and LOST in asked[4][1]


def test_a_go_a_person_answered_in_starts_from_the_answer(tmp_path,
                                                          monkeypatch):
    def answer(n, step, prompt):
        if n == 3:
            return LIMIT
        if n == 4:
            return "NEEDS: round up or down?" + NL
        if n == 6:
            return LIMIT
        if step == "reviewer.md":
            return REDO if n in (2, 7) else FINE
        return "work " + str(n) + NL

    asked, go = small(tmp_path, monkeypatch,
                      [("worker", []), ("reviewer", [])], answer)
    go()
    assert go.on() == stops.exit_code(stops.PARKED)
    go.on("--answer", "round up")
    assert LOST in asked[3][1]
    assert "round up" in asked[4][1]
    # the answer gave the run its send-backs again, so the redo after it goes
    # back once more
    assert go.on() == stops.EXIT_OK
    assert steps_of(asked)[4:] == ["worker.md", "reviewer.md", "reviewer.md",
                                   "worker.md", "reviewer.md"]
    assert LOST in asked[7][1]


def test_a_fanned_step_sent_back_is_told_the_finding_beside_its_own_tasks(
        tmp_path, monkeypatch):
    def answer(n, step, prompt):
        if step == "planner.md":
            return ("TASK: a.py" + NL + "FILES:" + NL + "- a.py" + NL + NL
                    + "TASK: b.py" + NL + "FILES:" + NL + "- b.py" + NL)
        if n == 5:
            return LIMIT
        if step == "reviewer.md":
            return REDO if n == 4 else FINE
        return "- looked" + NL

    asked, go = small(tmp_path, monkeypatch, [
        ("planner", []), ("worker", ["fanout: true", "workers: 1"]),
        ("reviewer", [])], answer)
    go()
    assert go.on() == stops.EXIT_OK
    again = [p for s, p in asked if s == "worker.md"][-2:]
    assert ["TASK: a.py" in p for p in again] == [True, False]
    assert ["TASK: b.py" in p for p in again] == [False, True]
    assert all(LOST in p for p in again)


@pytest.mark.parametrize("bad", [None, [], "x", {"a.md": 3}, {"gone.md": "x"}])
def test_words_kept_in_no_form_written_are_left_out(tmp_path, monkeypatch,
                                                    bad):
    def answer(n, step, prompt):
        return LIMIT if n == 2 else "go " + str(n)

    asked, go = small(tmp_path, monkeypatch, [("a", GATE), ("b", [])], answer)
    go()
    path = folders(tmp_path)[-1] / "manifest.json"
    said = json.loads(path.read_text(encoding="utf-8"))
    assert SAYS in said["told"]["a.md"]
    said["told"], said["case"] = bad, bad
    path.write_text(json.dumps(said), encoding="utf-8")
    assert go.on() == stops.EXIT_STOP
    assert steps_of(asked) == ["a.md"] * 3
    assert SAYS not in asked[2][1]


class Goes(list):
    """what a step of `run_it` says, go by go, with LIMIT and KILL in it."""

    def __init__(self, stopped, said):
        list.__init__(self, said)
        self.stopped = stopped

    def __getitem__(self, i):
        out = list.__getitem__(self, i)
        return self.stopped.at(out) if out in (LIMIT, KILL) else out


def shipped(tmp_path, monkeypatch, answers, writes):
    """build-feature, stopped where `answers` says and carried on until it
    is not. -> (steps asked, prompts, exit code, its last folder)."""
    stopped = Stopped(tmp_path)
    answers = dict({"planner.md": [PLAN], "reviewer-runs.md": [OK]},
                   **answers)
    asked, sent, code, folder, _ = run_it(
        tmp_path, monkeypatch, dict((s, Goes(stopped, said))
                                    for s, said in answers.items()), writes)
    for _ in range(sum(said.count(LIMIT) + said.count(KILL)
                       for said in answers.values())):
        assert code == stops.EXIT_STOP
        stopped.dead()
        monkeypatch.setattr(sys, "argv", [
            "run.py", "build-feature", "--force", "--flows", str(FLOWS),
            "--workdir", "project", "--resume", folder.name])
        code = engine.main()
        folder = folders(tmp_path)[-1]
    return asked, sent, code, folder


@HOWS
def test_a_hole_a_reviewer_named_reaches_the_tester_after_a_stop(
        tmp_path, monkeypatch, how):
    asked, sent, code, folder = shipped(tmp_path, monkeypatch, {
        "tester.md": [TESTER, how, TESTER], "worker.md": [WORKER],
        "reviewer.md": [NAMED, OK]}, {
        "tester.md": [("tests/test_mul.py", RIGHT), ("", ""),
                      ("tests/test_mul.py", MORE)],
        "worker.md": [("calc.py", SIX), ("calc.py", AFTER)]})
    assert code == stops.EXIT_OK
    assert [s for s in asked if s != "retro.md"][:8] == [
        "planner.md", "tester.md", "worker.md", "reviewer.md", "tester.md",
        "tester.md", "worker.md", "reviewer.md"]
    told = [p for s, p in zip(asked, sent) if s == "tester.md"][2]
    assert told.rstrip().endswith("CATCH: " + CASE)
    assert WRONG_WAY in [p for s, p in zip(asked, sent)
                         if s == "worker.md"][1]
    case = [l["case"] for l in map(json.loads, (
        folder / "steps.jsonl").read_text(encoding="utf-8").split(NL)[:-1])
        if l.get("case")]
    assert [(c["step"], c["red"], c["won"]) for c in case] == [
        ("reviewer.md", True, "caught")]


def test_a_case_the_code_holds_already_skips_the_worker_after_a_stop(
        tmp_path, monkeypatch):
    asked, sent, code, folder = shipped(tmp_path, monkeypatch, {
        "tester.md": [TESTER, LIMIT, TESTER], "worker.md": [WORKER],
        "reviewer.md": [NAMED]}, {
        "tester.md": [("tests/test_mul.py", RIGHT), ("", ""),
                      ("tests/test_mul.py", MORE)],
        "worker.md": [("calc.py", AFTER)]})
    assert code == stops.EXIT_OK
    assert asked.count("worker.md") == 1 and asked.count("reviewer.md") == 1
    # what the reviewer before it was handed, never the test writer's page
    last = sent[asked.index("reviewer-runs.md")]
    assert "here is what worker produced" in last


def test_a_tester_that_adds_no_case_after_a_stop_never_ends_in_silence(
        tmp_path, monkeypatch):
    asked, sent, code, folder = shipped(tmp_path, monkeypatch, {
        "tester.md": [TESTER, LIMIT, TESTER, LIMIT, TESTER],
        "worker.md": [WORKER, LIMIT, WORKER],
        "reviewer.md": [NAMED, NAMED]}, {
        "tester.md": [("tests/test_mul.py", RIGHT)],
        "worker.md": [("calc.py", AFTER)]})
    assert code == stops.EXIT_OK
    of = lambda step: [p for s, p in zip(asked, sent) if s == step]
    assert "added no case" in of("tester.md")[4]
    assert WRONG_WAY in of("tester.md")[4]
    assert len(of("tester.md")) == 5
    assert "no case was added for it" in of("worker.md")[2]
    assert WRONG_WAY in of("worker.md")[2]


def test_a_case_go_its_gate_sent_back_is_still_the_case_s_after_a_stop(
        tmp_path, monkeypatch):
    no_collect = RIGHT + NL + NL + "def test_mul_two_five(:" + NL
    asked, sent, code, _ = shipped(tmp_path, monkeypatch, {
        "tester.md": [TESTER, LIMIT, TESTER, LIMIT, TESTER],
        "worker.md": [WORKER], "reviewer.md": [NAMED]}, {
        "tester.md": [("tests/test_mul.py", RIGHT), ("", ""),
                      ("tests/test_mul.py", no_collect), ("", ""),
                      ("tests/test_mul.py", MORE)],
        "worker.md": [("calc.py", AFTER)]})
    assert code == stops.EXIT_OK
    last = [p for s, p in zip(asked, sent) if s == "tester.md"][4]
    assert "your last answer failed a gate" in last
    assert "this go is still for the case reviewer.md named" in last
    assert last.rstrip().endswith("CATCH: " + CASE)


@HOWS
def test_a_test_called_wrong_goes_back_with_the_claim_after_a_stop(
        tmp_path, monkeypatch, how):
    asked, sent, code, _ = shipped(tmp_path, monkeypatch, {
        "tester.md": [TESTER, how, TESTER],
        "worker.md": [claim("tests/test_mul.py::test_mul"), WORKER],
        "reviewer.md": [OK]}, {
        "tester.md": [("tests/test_mul.py", WRONG), ("", ""),
                      ("tests/test_mul.py", RIGHT)],
        "worker.md": [("", ""), ("calc.py", AFTER)]})
    assert code == stops.EXIT_OK
    told = [p for s, p in zip(asked, sent) if s == "tester.md"][2]
    assert told.rstrip().endswith('TASK.md:3 "mul(a, b) returns a times b"')
    assert "you said tests/test_mul.py::test_mul was wrong" in [
        p for s, p in zip(asked, sent) if s == "worker.md"][1]
