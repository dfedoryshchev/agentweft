"""a gate that could not run (no program, no rule to check, a setting it
cannot read) says nothing of the step's work, and a pass of the step cannot
change it: it stops the run at once and never spends a send-back."""
import json
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import stops

from test_host_fault import NL, TESTER, TIMEOUT, read, run, worker

NOWHERE = ("      - gate: command" + NL + "        command: [\"no-such-program-"
           "anywhere-x9\", \"-q\"]" + NL + "        expect: 0" + NL + TIMEOUT)
RED = ("      - gate: command" + NL + "        command: [\"python\", \"-c\","
       " \"import sys; sys.exit(1)\"]" + NL + "        expect: 0" + NL
       + TIMEOUT)


def steps(folder):
    return [json.loads(l) for l in read(folder / "steps.jsonl").split(NL)
            if l.strip()]


def test_a_gate_that_cannot_run_stops_with_no_send_back(tmp_path,
                                                        monkeypatch):
    code, called, folder = run(tmp_path, monkeypatch,
                               TESTER + worker(NOWHERE))
    assert called == ["tester.md", "worker.md", "retro.md"] or \
        called == ["tester.md", "worker.md"], called
    assert code == stops.exit_code(stops.GATE)
    why = read(folder / "why.md")
    assert "not on PATH: no-such-program-anywhere-x9" in why
    assert "worker.md was not sent back: the gate could not run" in why
    [last] = [s for s in steps(folder) if s["step"] == "worker.md"]
    assert last["outcome"] == "gate failed" and last["to"] is None


def test_a_gate_that_ran_and_failed_still_sends_the_step_back(tmp_path,
                                                              monkeypatch):
    code, called, folder = run(tmp_path, monkeypatch, TESTER + worker(RED))
    assert called.count("worker.md") == 2, called
    assert code == stops.exit_code(stops.GATE)
    assert "was sent back 1 time already" in read(folder / "why.md")


def test_a_broken_gate_beside_a_failed_one_is_the_step_s_to_fix(tmp_path,
                                                                monkeypatch):
    code, called, folder = run(tmp_path, monkeypatch,
                               TESTER + worker(RED, NOWHERE))
    assert called.count("worker.md") == 2, called


def gate_on(program):
    return ("      - gate: command" + NL + "        command: "
            + json.dumps([program, "-q"]) + NL + "        expect: 0" + NL
            + TIMEOUT)


@pytest.mark.parametrize("program", ["./check-gone.py", "scripts/lint.cmd",
                                     "scripts\\lint.cmd",
                                     "caf" + chr(233) + "/check.py"])
def test_a_gate_whose_script_in_the_place_is_gone_sends_the_step_back(
        tmp_path, monkeypatch, program):
    """a script in the place may be one the step deleted or moved: the step
    can put it back, so it goes back as before and stops on the cap."""
    code, called, folder = run(tmp_path, monkeypatch,
                               TESTER + worker(gate_on(program)))
    assert called.count("worker.md") == 2, called
    assert code == stops.exit_code(stops.GATE)
    assert "was not sent back" not in read(folder / "why.md")


def test_a_gate_whose_program_is_outside_the_place_stops_at_once(
        tmp_path, monkeypatch):
    elsewhere = str(tmp_path / "elsewhere" / "check.py")
    code, called, folder = run(tmp_path, monkeypatch,
                               TESTER + worker(gate_on(elsewhere)))
    assert called.count("worker.md") == 1, called
    assert "the gate could not run" in read(folder / "why.md")


def test_a_scored_run_sends_a_gate_on_a_gone_place_script_back(tmp_path,
                                                               monkeypatch):
    _, called, trail = run(tmp_path, monkeypatch,
                           TESTER + worker(gate_on("./check-gone.py")),
                           scored=True)
    assert called.count("worker.md") == 2, called


@pytest.mark.parametrize("needs, place, theirs", [
    (None, "P", True), ("prog", "P", True), ("prog.exe", "P", True),
    ("./x.py", "P", False), ("sub/x.py", "P", False),
    ("sub\\x.py", "P", False), ("OUT", "P", True), ("IN", "P", False),
    ("./x.py", None, True), ("sub/../../out.py", "P", True)])
def test_whose_a_broken_result_is(tmp_path, needs, place, theirs):
    from agentweft.guardrails.gates.base import Result, machines

    root = tmp_path / "place"
    root.mkdir()
    r = Result("command", False, "not on PATH", broke=True)
    r.needs = {"OUT": str(tmp_path / "out" / "x.py"),
               "IN": str(root / "x.py")}.get(needs, needs)
    assert machines(r, str(root) if place else None) is theirs


def test_a_quote_gate_whose_source_in_the_place_is_gone_is_the_step_s(
        tmp_path):
    from agentweft.guardrails import gates
    from agentweft.guardrails.gates.base import machines

    g = gates.build({"gate": "quote", "source": "docs/spec.md"},
                    where=str(tmp_path))
    r = g.run('the spec says "every line of the output is one record"')
    assert r.broke and r.needs.replace("\\", "/").endswith("docs/spec.md")
    assert not machines(r, str(tmp_path))


def test_a_result_that_did_not_break_or_passed_is_never_the_machines():
    from agentweft.guardrails.gates.base import Result, machines

    assert not machines(Result("command", False, "red"), ".")
    ok = Result("command", True, "", broke=True)
    assert not machines(ok, ".")


def test_a_scored_run_sends_no_broken_gate_back(tmp_path, monkeypatch):
    _, called, trail = run(tmp_path, monkeypatch, TESTER + worker(NOWHERE),
                           scored=True)
    assert called.count("worker.md") == 1, called
    last = [s for s in steps(trail) if s["step"] == "worker.md"][-1]
    assert last["cause"] == stops.GATE
    assert "the gate could not run" in last["why"]
