"""fix-with-test's promises are shown by programs, so its judge is off.

every check the verify step used to answer is a gate now: the red-test gate
shows the new test fails before the patch and passes after it, the red-first
gate shows each new test fails on the unpatched code, and the command gate
runs the suite. `verify: judge` puts the judge back for the one thing no
program shows, whether the patch is the smallest one.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft import runner
from agentweft.flow import spec
from agentweft.guardrails import promises
from agentweft.providers import fake_provider
from agentweft.roles import resolver
from agentweft.runner import engine, prompts, resume, state

NL = chr(10)
# the shipped flow looks back after every run that ends, once, last
RETRO = "retro.md"
ACCEPT = "acceptance.md"
FLOWS = Path(__file__).resolve().parent.parent / "flows"

BUGGY = "def add(a, b):" + NL + "    return a - b" + NL
FIXED = "def add(a, b):" + NL + "    return sum((a, b))" + NL
RED_TEST = ("from calc import add" + NL + NL + NL + "def test_add():" + NL
            + "    assert add(1, 2) == 3" + NL)
MORE_CASES = RED_TEST + (NL + NL + "def test_add_negative():" + NL
                         + "    assert add(-1, -2) == -3" + NL)
GUARD = ("from calc import add" + NL + NL + NL + "def test_zero():" + NL
         + "    assert add(0, 0) == 0" + NL)
WORKER = "FAILS: assert -1 == 3" + NL + "TEST: tests/test_calc.py::test_add" + NL
ORDER_FAIL = NL.join([
    "FAIL the test is written before the patch - test_add_negative came after",
    "PASS the test fails on the unpatched code",
    "PASS the patch is the smallest thing that turns it green"])


def git(where, *args):
    return subprocess.run(["git", "-C", str(where)] + list(args),
                          capture_output=True, text=True, check=True).stdout


def a_repo(where):
    where.mkdir(parents=True)
    git(where, "init", "-q")
    git(where, "config", "user.email", "t@t")
    git(where, "config", "user.name", "t")
    (where / "calc.py").write_text(BUGGY, encoding="utf-8")
    (where / "conftest.py").write_text("", encoding="utf-8")
    (where / "tests").mkdir()
    (where / "tests" / "test_old.py").write_text(
        "def test_old():" + NL + "    assert True" + NL, encoding="utf-8")
    git(where, "add", ".")
    git(where, "commit", "-qm", "start")
    return where


def go(tmp_path, monkeypatch, patcher_writes, patcher_says, verify=None,
       verify_says=ORDER_FAIL):
    """the shipped flow on fake answers in a real repo, with `verify:` set to
    `verify` when given. -> (steps asked, gates.md, prompts seen)."""
    place = a_repo(tmp_path / "repo")
    flows = tmp_path / "flows"
    shutil.copytree(FLOWS / "fix-with-test", flows / "fix-with-test")
    yml = flows / "fix-with-test" / "flow.yaml"
    text = yml.read_text(encoding="utf-8")
    if verify is not None:
        text = NL.join(l for l in text.split(NL)
                       if not l.startswith("verify:")) + NL
        text = text + "verify: " + verify + NL
    yml.write_text(text + "provider:" + NL + "  provider: fake" + NL,
                   encoding="utf-8")
    asked, seen = [], {}
    answers = {"worker.md": WORKER, "patcher.md": patcher_says,
               "verify.md": verify_says,
               RETRO: fake_provider.NOTHING_TO_KEEP}

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        asked.append(step)
        seen[step] = prompt
        if step == "worker.md":
            (place / "tests" / "test_calc.py").write_text(RED_TEST,
                                                          encoding="utf-8")
        if step == "patcher.md":
            for rel, body in patcher_writes.items():
                (place / rel).write_text(body, encoding="utf-8")
        return answers[step], False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(flows)])
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(state, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.setattr(sys, "argv", ["run.py", "fix-with-test", "--force",
                                      "--workdir", str(place),
                                      "--task", "add(1, 2) returns -1"])
    engine.main()
    written = "".join((p / "gates.md").read_text(encoding="utf-8")
                      for p in state.RUNS.iterdir()
                      if (p / "gates.md").exists())
    return asked, written, seen


def head(tmp_path):
    return "".join((p / "handoff.md").read_text(encoding="utf-8")
                   for p in state.RUNS.iterdir()
                   if (p / "handoff.md").exists()).split(NL)


def test_the_default_flow_makes_no_verify_call_and_runs_the_suite(
        tmp_path, monkeypatch):
    asked, written, _ = go(tmp_path, monkeypatch, {"calc.py": FIXED},
                           "TEST: tests/test_calc.py::test_add" + NL + "fixed")
    assert asked == ["worker.md", "patcher.md", ACCEPT, RETRO], written
    patcher = written.split("## patcher.md")[1]
    assert "PASS red-first" in patcher
    assert "PASS command" in patcher
    journal = (tmp_path / "runs" / "journal.md").read_text(encoding="utf-8")
    assert "not checked" not in journal


def test_the_default_flow_still_stops_a_new_test_that_passes_without_the_fix(
        tmp_path, monkeypatch):
    asked, written, _ = go(
        tmp_path, monkeypatch,
        {"calc.py": FIXED, "tests/test_calc.py": RED_TEST + NL + NL + GUARD
         .replace("from calc import add" + NL + NL + NL, "")},
        "TEST: tests/test_calc.py::test_zero" + NL + "fixed")
    assert "verify.md" not in asked
    assert "FAIL red-first" in written.split("## patcher.md")[1]
    assert "test_zero passes without the fix" in written


def test_cases_the_patcher_adds_after_the_fix_are_proven_by_the_gate(
        tmp_path, monkeypatch):
    """a judge asked about the order fails a test written after the patch;
    the red-first gate shows the late case red on the unpatched code."""
    asked, written, _ = go(tmp_path, monkeypatch,
                           {"calc.py": FIXED, "tests/test_calc.py": MORE_CASES},
                           "TEST: tests/test_calc.py::test_add" + NL + "fixed")
    assert asked == ["worker.md", "patcher.md", ACCEPT, RETRO], written
    assert "FAIL " not in written
    assert "2 of 2 new tests red without the fix" in written


def test_with_the_judge_on_it_asks_only_for_the_smallest_patch(tmp_path,
                                                              monkeypatch):
    asked, written, seen = go(
        tmp_path, monkeypatch, {"calc.py": FIXED},
        "TEST: tests/test_calc.py::test_add" + NL + "fixed", verify="judge",
        verify_says="PASS the patch is the smallest thing that turns it green")
    assert asked == ["worker.md", "patcher.md", "verify.md", ACCEPT,
                     RETRO], written
    assert "FAIL " not in written
    words = (FLOWS / "fix-with-test" / "verify.md").read_text(encoding="utf-8")
    assert "smallest" in words
    assert "before the patch" not in words.lower()
    assert "order" not in words.lower()
    assert "before the patch" not in seen["verify.md"].lower()


OFF_LINE = "off by the flow: verify.md (verify: off), so it did not run."


def test_the_head_names_the_step_the_flow_turned_off(tmp_path, monkeypatch):
    go(tmp_path, monkeypatch, {"calc.py": FIXED},
       "TEST: tests/test_calc.py::test_add" + NL + "fixed")
    lines = head(tmp_path)
    assert OFF_LINE in lines, lines[:12]
    assert lines.index(OFF_LINE) < lines.index("## run"), lines


def test_with_the_judge_on_the_head_names_no_step_off(tmp_path, monkeypatch):
    go(tmp_path, monkeypatch, {"calc.py": FIXED},
       "TEST: tests/test_calc.py::test_add" + NL + "fixed", verify="judge",
       verify_says="PASS the patch is the smallest thing that turns it green")
    assert not [l for l in head(tmp_path) if l.startswith("off by the flow")]


def test_the_loaded_flow_carries_the_steps_verify_off_took_out():
    assert spec.load(flow(verify="off")).off == ("verify.md",)
    assert spec.load(flow(verify=False)).off == ("verify.md",)
    assert spec.load(flow(verify="judge")).off == ()
    assert spec.load(flow()).off == ()
    two = flow(verify="off")
    two["steps"] = two["steps"] + [{"role": "verify", "prompt": "verify-2.md"}]
    assert spec.load(two).off == ("verify.md", "verify-2.md")
    assert runner.config("fix-with-test").off == ("verify.md",)


def test_the_shipped_flow_says_verify_off():
    fm = runner.config("fix-with-test")
    assert fm.raw["verify"] == "off"
    assert [s["role"] for s in fm.steps] == ["worker", "patcher"]


def test_no_promise_of_the_flow_is_left_to_a_model():
    fm = runner.config("fix-with-test")
    shown = promises.shown_by(fm.steps, fm.promises.invariants)
    assert shown and all(by for _inv, by in shown), shown
    assert not [i for i in fm.promises.invariants if "before the patch" in i]


@pytest.mark.parametrize("name", ["build-feature", "_preset"])
def test_the_promise_that_the_tests_fail_without_the_code_is_shown(name):
    fm = runner.config(name)
    shown = dict(promises.shown_by(fm.steps, fm.promises.invariants))
    assert shown["the tests are written before the code, and fail without"
                 " it"] == ["red-test on tester.md", "red-first on worker.md"]


def test_show_names_the_gate_behind_each_promise(monkeypatch, capsys):
    from agentweft.runner import cli
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(FLOWS)])
    monkeypatch.setattr(sys, "argv", ["run.py", "show", "fix-with-test"])
    cli.cmd_show()
    said = capsys.readouterr().out
    assert ("always: the whole suite passes with the patch  (shown by command"
            " on patcher.md)") in said
    assert "  verify: off" in said


def test_shown_by_names_the_gate_and_the_step():
    steps = [{"role": "worker", "prompt": "worker.md",
              "gates": [{"gate": "red-test", "red": True, "command": ["x"]}]},
             {"role": "patcher", "prompt": "patcher.md",
              "gates": [{"gate": "red-test", "red": False, "command": ["x"]},
                        {"gate": "command", "command": ["pytest"]}]}]
    got = dict(promises.shown_by(steps, [
        "the new test fails on the unpatched code",
        "the new test passes with the patch",
        "the whole suite passes with the patch",
        "the patch is the smallest thing that turns it green"]))
    assert got["the new test fails on the unpatched code"] == [
        "red-test on worker.md"]
    assert got["the new test passes with the patch"] == [
        "red-test on patcher.md"]
    assert got["the whole suite passes with the patch"] == [
        "command on patcher.md"]
    assert got["the patch is the smallest thing that turns it green"] == []


RED_SAID = "the tests are written before the code, and fail without it"


def promised(tmp_path, monkeypatch, worker, *args):
    """a run of a test writer with a red gate, then a worker that answers
    `worker`, in a flow that promises what that gate shows."""
    import test_red_order as ro

    place = tmp_path / "repo"
    if not place.exists():
        ro.a_repo(place)
        ro.a_flow(tmp_path, "build", ro.TESTER + ro.WORKER + "promises:" + NL
                  + "  invariants:" + NL + "    - " + RED_SAID + NL)
    return ro.running(tmp_path, monkeypatch, place, "build", {
        "tester.md": ({"tests/test_calc.py": ro.RED_TEST}, ro.TESTER_SAID),
        "worker.md": worker}, *args)


DONE = ({"calc.py": FIXED}, "done")


def test_a_red_gate_the_run_skipped_shows_no_promise(tmp_path, monkeypatch,
                                                     capsys):
    from agentweft.runner import stops

    code, _ = promised(tmp_path, monkeypatch, DONE, "--skip-tests", "hotfix")
    assert code == stops.EXIT_OK
    assert "promise not checked: " + RED_SAID in capsys.readouterr().out
    journal = (state.RUNS / "journal.md").read_text(encoding="utf-8")
    assert "1 promise(s) not checked" in journal


def test_a_red_gate_that_ran_shows_its_promise(tmp_path, monkeypatch, capsys):
    from agentweft.runner import stops

    code, _ = promised(tmp_path, monkeypatch, DONE)
    assert code == stops.EXIT_OK
    assert "promise not checked" not in capsys.readouterr().out


def test_a_gate_an_earlier_leg_ran_shows_its_promise(tmp_path, monkeypatch,
                                                     capsys):
    from agentweft.runner import stops

    code, _ = promised(tmp_path, monkeypatch, ({}, ""))
    assert code != stops.EXIT_OK
    [first] = [p.name for p in state.RUNS.iterdir()
               if p.is_dir() and not p.name.startswith(".")]
    capsys.readouterr()
    code, called = promised(tmp_path, monkeypatch, DONE, "--resume", first)
    assert (code, "tester.md" in called) == (stops.EXIT_OK, False)
    assert "promise not checked" not in capsys.readouterr().out


SUITE_SAID = "the whole suite passes with the patch"
SUITE = '["python", "-m", "pytest", "-q"]'
NO_TEST_RAN = '["python", "-m", "pytest", "-q", "slow"]'
LINT = '["python", "-c", "pass"]'


@pytest.mark.parametrize("first, second, shown", [
    (SUITE, LINT, True), (LINT, SUITE, True),
    (SUITE, NO_TEST_RAN, True), (NO_TEST_RAN, SUITE, True),
    (NO_TEST_RAN, LINT, False), (LINT, NO_TEST_RAN, False)],
    ids=["suite, lint", "lint, suite", "suite, none ran", "none ran, suite",
         "none ran, lint", "lint, none ran"])
def test_the_suite_s_promise_is_read_off_the_gate_that_ran_the_tests(
        tmp_path, monkeypatch, capsys, first, second, shown):
    import test_red_order as ro
    from agentweft.runner import stops

    place = ro.a_repo(tmp_path / "repo")
    (place / "slow").mkdir()
    (place / "slow" / "test_s.py").write_text(
        "import pytest" + NL + NL + NL + "@pytest.mark.skip" + NL
        + "def test_s():" + NL + "    pass" + NL, encoding="utf-8")
    ro.a_flow(tmp_path, "build", "  - role: worker" + NL
              + "    prompt: worker.md" + NL + "    gates:" + NL + "".join(
                  "      - gate: command" + NL + "        command: " + c + NL
                  for c in (first, second))
              + "promises:" + NL + "  invariants:" + NL + "    - " + SUITE_SAID
              + NL)
    code, _ = ro.running(tmp_path, monkeypatch, place, "build",
                         {"worker.md": ({}, "done")})
    assert code == stops.EXIT_OK
    assert ("promise not checked: " + SUITE_SAID
            not in capsys.readouterr().out) is shown


def test_each_of_two_red_test_gates_of_a_step_shows_its_own_promise():
    red, green = "it fails without the fix", "it passes with the fix"
    gates = [{"gate": "red-test", "red": True},
             {"gate": "red-test", "red": False}]
    for order in (gates, gates[::-1]):
        steps = [{"role": "worker", "prompt": "w.md", "gates": order}]
        for n, ran in enumerate(order):
            got = dict(promises.shown_by(steps, [red, green],
                                         {("red-test", "w.md", n)}))
            assert [i for i in got if got[i]] == [red if ran["red"]
                                                  else green]


def flow(**more):
    raw = {"name": "x", "steps": [{"role": "worker"}, {"role": "verify"}]}
    raw.update(more)
    return raw


def test_verify_off_drops_the_verify_steps_and_judge_keeps_them():
    assert [s["role"] for s in spec.load(flow(verify="off")).steps] == [
        "worker"]
    # a bare `off` in yaml is read as false
    assert [s["role"] for s in spec.load(flow(verify=False)).steps] == [
        "worker"]
    assert spec.load(flow(verify=False)).raw["verify"] == "off"
    assert [s["role"] for s in spec.load(flow(verify="judge")).steps] == [
        "worker", "verify"]
    assert [s["role"] for s in spec.load(flow()).steps] == ["worker", "verify"]


@pytest.mark.parametrize("raw, said", [
    (flow(verify="maybe"), "verify should be one of judge, off"),
    ({"name": "x", "steps": [{"role": "worker"}], "verify": "judge"},
     "verify: judge, but no step has the role verify"),
])
def test_a_wrong_verify_key_is_refused(raw, said):
    assert said in spec.check(raw)
