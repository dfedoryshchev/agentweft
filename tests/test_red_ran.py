"""a red-test result keeps the tests it ran, and who names a test asks it.

the gate reads one line of an answer with its handoff block taken out. the red
proof, the steps after it and the handoff's command were each read off the whole
answer again, so an answer whose block names another test put them on a test no
gate had run.
"""
import json
import types

import pytest

from agentweft.guardrails import gates, redorder, suitegates, suites
from agentweft.guardrails.gates.base import Result
from agentweft.runner import gating, summary, trace
from agentweft.runner.handoff import without

from test_routed_pin import CMD, NL
from test_wrong_test import git

A, B = "tests/test_a.py", "tests/test_b.py"
BUGGY = "def add(a, b):" + NL + "    return a - b" + NL
FIXED = "def add(a, b):" + NL + "    return a + b" + NL
RED_A = ("from calc import add" + NL + NL + NL + "def test_add():" + NL
         + "    assert add(1, 2) == 3" + NL)
RED_B = RED_A.replace("test_add", "test_b").replace("(1, 2) == 3",
                                                    "(2, 2) == 4")
OLD = "def test_old():" + NL + "    pass" + NL
BLOCK_FIRST = ("FAILS: assert 0" + NL + "HANDOFF" + NL + "DID:" + NL + "- it"
               + NL + "TEST: " + B + NL + "END HANDOFF" + NL + "TEST: " + A
               + NL)
FLOW = types.SimpleNamespace(steps=[{"role": "tester", "gates": [
    {"gate": "red-test", "command": ["pytest", "{test}"]}]}])


@pytest.fixture
def place(tmp_path):
    where = tmp_path / "repo"
    (where / "tests").mkdir(parents=True)
    (where / "conftest.py").write_text("", encoding="utf-8")
    (where / "calc.py").write_text(BUGGY, encoding="utf-8")
    (where / "tests" / "test_kept.py").write_text(OLD, encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", ".")
    git(where, "commit", "-q", "-m", "start")
    return where


@pytest.fixture
def start(place):
    from agentweft.guardrails import snapshot

    found = snapshot.take(place)
    (place / A).write_text(RED_A, encoding="utf-8")
    (place / B).write_text(RED_B, encoding="utf-8")
    return found


def ran(place, start, said, **how):
    how = dict({"red": True, "earlier": ()}, **how)
    return gates.build({"gate": "red-test", "command": CMD, "red": how["red"]},
                       where=str(place), start=start,
                       earlier=how["earlier"]).run(without(said))


def test_the_red_proof_is_on_the_test_the_gate_ran(place, start):
    r = ran(place, start, BLOCK_FIRST)
    assert r.ok, r.detail
    proof = redorder.Order(start, cmd=CMD).shown_red("t", [r], BLOCK_FIRST)
    assert list(proof["tests"]) == [A]
    assert proof["named"] == [A]


def test_a_later_step_is_told_the_test_the_gate_ran(place, start):
    [line] = gating.shown("tester.md", [ran(place, start, BLOCK_FIRST)],
                          BLOCK_FIRST)
    assert "gate ran " + A + " before" in line


def test_a_result_with_no_tests_on_it_is_proved_by_the_line_named(place,
                                                                  start):
    whole = gates.build({"gate": "red-test", "red": True, "command":
                         [a for a in CMD if a != "{test}"]}, where=str(place),
                        start=start)
    said = "FAILS: assert 0" + NL + "TEST: " + A + NL
    r = whole.run(said)
    assert r.ok and r.ids == [], r.detail
    order = redorder.Order(start, cmd=CMD)
    proof = order.shown_red("t", [r], said)
    assert list(proof["tests"]) == [A]
    assert proof["named"] == [A]
    assert order.shown_red("t", [r], "FAILS: assert 0" + NL) is None
    held = Result("red-test", True, "red, exit 1")
    held.ids = [B]
    assert order.shown_red("t", [held], said)["named"] == [B]


def test_the_handoff_names_the_test_a_patcher_borrowed(place, start):
    (place / "calc.py").write_text(FIXED, encoding="utf-8")
    r = ran(place, start, "fixed" + NL, red=False, earlier=["TEST: " + B + NL])
    assert r.ok, r.detail
    line = json.loads(json.dumps(trace.gate_line(r)))
    assert line["ids"] == [B]
    for kept in ([r], [line]):
        assert summary.gate_commands(FLOW, "tester.md", "fixed" + NL,
                                     kept) == ["pytest " + B]


def supplied_as(proof, said):
    from agentweft.runner.run import Run

    run = types.SimpleNamespace(produced={"tester.md": said},
                                order=types.SimpleNamespace(proof=dict({
                                    "how": "gate", "source": "supplied",
                                    "step": "tester.md",
                                    "tests": {A: "0"}}, **proof)))
    return Run.supplied(run, "patcher.md")


def test_the_next_step_is_told_the_supplied_test_the_gate_ran():
    said = BLOCK_FIRST.replace(B, A + "::test_other")
    assert supplied_as({"named": [A + "::test_add"]}, said) == [
        A + "::test_add"]
    assert supplied_as({"named": ["./" + A + "::test_add"]}, "") == [
        "./" + A + "::test_add"]
    assert supplied_as({"named": [B]}, said) == [A]


@pytest.mark.parametrize("proof", [{}, {"named": []}])
def test_a_proof_that_names_no_test_is_read_off_the_step_s_line(proof):
    line = "TEST: " + A + "::test_add" + NL
    assert supplied_as(proof, line) == [A + "::test_add"]
    assert supplied_as(proof, "done" + NL) == [A]


def test_the_retro_s_record_holds_the_command_of_a_borrowed_test(tmp_path):
    from agentweft.runner import retro

    (tmp_path / "a.md").write_text("fixed" + NL, encoding="utf-8")
    line = {"step": "tester.md", "file": "a.md", "gates": [
        "a gate that raised", {"gate": "red-test", "ok": True, "ids": [B],
                               "detail": "green, exit 0"}]}
    assert retro.gate_runs([(line, tmp_path)], FLOW) == [("pytest " + B, 0)]
    del line["gates"][1]["ids"]
    (tmp_path / "a.md").write_text("TEST: " + A + NL, encoding="utf-8")
    assert retro.gate_runs([(line, tmp_path)], FLOW) == [("pytest " + A, 0)]


def test_a_record_with_no_tests_on_it_is_read_off_the_answer():
    kept = [{"gate": "red-test", "ok": True, "detail": "red, exit 1"}]
    assert summary.gate_commands(FLOW, "tester.md", "TEST: " + A + NL,
                                 kept) == ["pytest " + A]


def test_each_red_test_gate_of_a_step_has_its_own_tests():
    flow = types.SimpleNamespace(steps=[{"role": "tester", "gates": [
        {"gate": "command", "command": "true"},
        {"gate": "red-test", "command": ["one", "{test}"]},
        {"gate": "red-test", "command": ["two", "{test}"]}]}])
    kept = [{"gate": "quote"}, {"gate": "red-test", "ids": [A]},
            {"gate": "command"}, {"gate": "red-test", "ids": [B]}]
    assert summary.gate_commands(flow, "tester.md", "", kept) == [
        "true", "one " + A, "two " + B]


@pytest.mark.parametrize("line, ids", [
    (A, [A]), (A + "::test_add", [A + "::test_add"]),
    (A + " " + B, [A, B]), ("test_add in " + A, [A + "::test_add"]),
    (A + ", " + B + "::test_b", [A, B + "::test_b"])])
def test_a_red_result_keeps_each_test_that_ran(place, start, line, ids):
    r = ran(place, start, "FAILS: x" + NL + "TEST: " + line + NL)
    assert r.ok, r.detail
    assert r.ids == ids


def test_a_whole_file_the_run_added_to_is_kept_as_the_tests_added(place,
                                                                 start):
    kept = "tests/test_kept.py"
    (place / kept).write_text(OLD + NL + NL + RED_A, encoding="utf-8")
    r = ran(place, start, "FAILS: x" + NL + "TEST: " + kept + NL)
    assert r.ok, r.detail
    assert r.ids == [kept + "::test_add"]


def test_a_failed_result_keeps_what_ran_and_nothing_that_did_not(place,
                                                                start):
    green = "tests/test_green.py"
    (place / green).write_text(OLD, encoding="utf-8")
    r = ran(place, start, "FAILS: x" + NL + "TEST: " + " ".join(
        [A, green, B]) + NL)
    assert not r.ok
    assert r.ids == [A, green]
    gone = ran(place, start, "FAILS: x" + NL + "TEST: tests/test_no.py" + NL)
    assert not gone.ok and gone.ids == []
    assert "ids" not in trace.gate_line(gone)


def test_a_declared_suite_keeps_its_files(monkeypatch, place, start):
    def red(gate, suite, text, want_red):
        r = gate.ok("red, a.test.ts")
        r.named = ["a.test.ts"]
        return r

    monkeypatch.setattr(suitegates, "red_test", red)
    monkeypatch.setattr(suitegates, "of", lambda cmd: object())
    cmd = suites.Command(CMD)
    cmd.suite = None
    r = gates.build({"gate": "red-test", "command": cmd}, where=str(place),
                    start=start).run("FAILS: x" + NL)
    assert r.ids == ["a.test.ts"]
