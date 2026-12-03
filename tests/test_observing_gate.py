"""a gate given `observe: true` in a flow runs observing: a fail is recorded
as what would have stopped the run, on the gate's line in gates.jsonl and on
the head under `would stop the run, observed only`, and the step goes on as
if it passed. the pass proves nothing (it is kept as skipped, so no reader
counts it as a check that held). the two gates the run's red proof is read
off never observe. the shipped fix-with-test with one gate added, on canned
answers and a real pytest in a git repo."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft.flow import spec
from agentweft.guardrails import gates
from agentweft.guardrails.gates import base
from agentweft.providers import cli_provider, fake_provider
from agentweft.runner import engine, front, prompts, resume, state, stops
from agentweft.runner import summary

NL = chr(10)
FLOWS = Path(__file__).resolve().parents[1] / "flows"
ADD_ID = "tests/test_calc.py::test_add"
START_TEST = "def test_start():" + NL + "    assert True" + NL
ADD_TEST = (NL + NL + "def test_add():" + NL + "    from calc import add" + NL
            + "    assert add(1, 2) == 3" + NL)
NEVER = "a line no answer holds"
MODE = "observe"


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


def a_flow(tmp_path, observe):
    flows = tmp_path / "flows"
    shutil.copytree(FLOWS / "fix-with-test", flows / "fix-with-test")
    path = flows / "fix-with-test" / "flow.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    gate = {"gate": "regex", "pattern": NEVER}
    if observe is not None:
        gate[MODE] = observe
    next(s for s in raw["steps"] if s["role"] == "patcher")["gates"].append(
        gate)
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return flows


def run_flow(tmp_path, monkeypatch, observe):
    flows = a_flow(tmp_path, observe)
    project = tmp_path / "project"
    (project / "tests").mkdir(parents=True)
    (project / "calc.py").write_text("def add(a, b):" + NL + "    return a - b"
                                     + NL, encoding="utf-8")
    (project / "tests" / "test_calc.py").write_text(START_TEST,
                                                    encoding="utf-8")
    git(project, "init", "-q")
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "start")
    asked = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        asked.append(step)
        if step == "worker.md":
            (project / "tests" / "test_calc.py").write_text(
                START_TEST + ADD_TEST, encoding="utf-8")
            return "FAILS: assert -1 == 3" + NL + "TEST: " + ADD_ID + NL, False
        if step == "patcher.md":
            (project / "calc.py").write_text(
                "def add(a, b):" + NL + "    return sum((a, b))" + NL,
                encoding="utf-8")
            return "TEST: " + ADD_ID + NL + "fixed add", False
        if step == "retro.md":
            return fake_provider.NOTHING_TO_KEEP, False
        return "", False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.setattr(cli_provider.CliProvider, "version",
                        lambda self: cli_provider.FLOOR)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(flows)])
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(state, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.setattr(sys, "argv", [
        "run.py", "fix-with-test", "--force", "--flows", str(flows),
        "--workdir", "project", "--task", "add(1, 2) returns -1"])
    code = engine.main()
    folder = next(p for p in (tmp_path / "runs").iterdir()
                  if (p / "steps.jsonl").exists())
    head = (folder / "handoff.md").read_text(encoding="utf-8").split(NL)
    lines = [json.loads(l) for l in (folder / "gates.jsonl").read_text(
        encoding="utf-8").splitlines() if l.strip()]
    return asked, code, head, lines


def test_an_observing_gate_that_fails_is_on_the_head_and_the_run_ends_done(
        tmp_path, monkeypatch):
    asked, code, head, lines = run_flow(tmp_path, monkeypatch, True)
    assert code == stops.EXIT_OK, head[:16]
    assert head[0].partition(": ")[2].partition(" - ")[0] == "done", head[0]
    assert asked.count("patcher.md") == 1
    seen = head.index(front.WOULD_STOP)
    assert head[seen + 1].startswith("- regex: "), head[seen:seen + 3]
    regex = [g for g in lines if g["gate"] == "regex"]
    assert regex and regex[-1]["ok"] and regex[-1]["would"][0].startswith(
        "regex: ")


def test_the_checks_line_counts_an_observed_fail_apart_from_a_skip(
        tmp_path, monkeypatch):
    """the run ran the gate and it failed, observing: the head's checks
    line says observed, never skipped, which is the operator's word."""
    _, _, head, _ = run_flow(tmp_path, monkeypatch, True)
    [suite] = [l for l in head if l.startswith("suite: ")]
    assert "1 observed" in suite, suite
    assert "skipped" not in suite.partition("; red first")[0], suite


def test_the_same_gate_not_observing_sends_the_step_back(tmp_path,
                                                         monkeypatch):
    asked, code, head, lines = run_flow(tmp_path, monkeypatch, None)
    assert code != stops.EXIT_OK, head[:6]
    assert asked.count("patcher.md") >= 2
    assert front.WOULD_STOP not in head


def test_an_observing_gate_that_passes_observes_nothing(tmp_path,
                                                         monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "NEVER", "fixed add")
    asked, code, head, lines = run_flow(tmp_path, monkeypatch, True)
    assert code == stops.EXIT_OK, head[:16]
    assert front.WOULD_STOP not in head
    assert not [g for g in lines if g.get("would")]


def test_an_observing_suite_gate_red_only_as_found_observes_nothing(
        tmp_path, monkeypatch):
    from test_red_as_found import SUITE, does_of
    from test_red_order import a_flow as a_build
    from test_test_edits import (COUNTED, TESTER, WRONG, a_place, folders,
                                 read, running)

    place = a_place(tmp_path / "repo", baseline=WRONG)
    a_build(tmp_path, "build", TESTER + SUITE + "        observe: true" + NL)
    code, called = running(tmp_path, monkeypatch, place, does_of(COUNTED),
                           False)
    assert code == 0
    gated = read(folders()[-1] / "gates.md")
    assert "PASS command - exit 1, red as found: " in gated, gated
    assert base.OBSERVED not in gated
    head = read(folders()[-1] / "handoff.md").split(NL)
    assert front.WOULD_STOP not in head, head


def test_a_newer_observed_suite_fail_is_not_read_past_to_an_older_green():
    green = {"gate": "command", "ok": True, "detail": "exit 0",
             "skipped": False, "command": "pytest"}
    observed = {"gate": "command", "ok": True, "skipped": True,
                "detail": base.OBSERVED + "exit 1", "command": "pytest",
                "would": ["command: exit 1"]}
    passes = [{"step": "worker.md", "gates": [green]},
              {"step": "worker.md", "gates": [observed]}]
    assert summary.suite_after(passes, 0) == ""
    assert summary.suite_after(passes[:1], 0).startswith("the command gate")


def build(**more):
    return gates.build(dict({"gate": "regex", "pattern": "x"}, **more))


def test_a_failed_observing_gate_is_a_pass_that_proves_nothing():
    g = build(observe=True)
    r = base.observing(g, g.run("y"))
    assert r.ok and r.skipped and r.detail.startswith(base.OBSERVED)
    assert r.would == ["regex: " + r.detail[len(base.OBSERVED):]]
    g = build()
    assert not base.observing(g, g.run("y")).ok
    g = build(observe=True)
    assert base.observing(g, g.run("x")).would == ()
    g = build(observe=False)
    assert base.observing(g, g.run("x")).ok


@pytest.mark.parametrize("name", ["red-test", "red-first"])
def test_the_gates_the_red_proof_is_read_off_never_observe(name):
    with pytest.raises(ValueError, match="cannot observe"):
        gates.build({"gate": name, MODE: True})
    said = spec.check_gates("step x: ", [{"gate": name, MODE: True}])
    assert said and "cannot observe" in said[0]


@pytest.mark.parametrize("value", ["yes", 1, None, [], ""])
def test_an_observe_value_that_is_not_true_or_false_is_refused(value):
    with pytest.raises(ValueError, match="true or false"):
        build(observe=value)
    said = spec.check_gates("step x: ", [{"gate": "regex", "pattern": "x",
                                          MODE: value}])
    assert said and "true or false" in said[0]


def test_the_flow_takes_observe_on_any_other_gate():
    for name in ("regex", "command", "length", "verdict"):
        assert spec.check_gates("s: ", [{"gate": name, MODE: True}]) == []
        assert spec.check_gates("s: ", [{"gate": name, MODE: False}]) == []


def test_the_head_takes_each_gates_newest_pass_at_its_step():
    obs = {"gate": "regex", "ok": True, "detail": base.OBSERVED + "a",
           "would": ["regex: a"]}
    held = {"gate": "regex", "ok": True, "detail": ""}
    red = {"gate": "red-first", "ok": True, "detail": "", "would": ["t s"]}
    assert summary.would_stop([{"step": "w", "gates": [obs]},
                               {"step": "w", "gates": [held]}]) == []
    assert summary.would_stop([{"step": "w", "gates": [held]},
                               {"step": "w", "gates": [obs, red]}]) == [
        "t s", "regex: a"]
    assert summary.would_stop([{"step": "w", "gates": [obs]},
                               {"step": "v", "gates": [held]}]) == [
        "regex: a"]
    assert summary.would_stop([]) == []
