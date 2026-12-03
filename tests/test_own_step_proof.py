"""`red_proof: own-step` in a flow lets a `writes: product` step that carries
its own red-first gate (a command with `{test}`) start with no red proof
held: the gate after it replays each new test on the start commit, red
without the change and green with it, and that result is the run's proof.
without the key the step is refused, as before. the key takes only that
value, and a flow whose product step carries no such gate is refused before
anything runs. the shipped fix-with-test with its test-writing step taken
out, on canned answers and a real pytest in a git repo."""
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

sys.path.insert(0, ".")
from agentweft.flow import spec
from agentweft.guardrails import redorder
from agentweft.providers import cli_provider, fake_provider
from agentweft.runner import engine, prompts, resume, state, stops

NL = chr(10)
FLOWS = Path(__file__).resolve().parents[1] / "flows"
ADD_ID = "tests/test_calc.py::test_add"
START_TEST = "def test_start():" + NL + "    assert True" + NL
ADD_TEST = (NL + NL + "def test_add():" + NL + "    from calc import add" + NL
            + "    assert add(1, 2) == 3" + NL)
KEY = "red_proof"
OWN = "own-step"


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


def one_step_raw(own):
    raw = yaml.safe_load((FLOWS / "fix-with-test" / "flow.yaml").read_text(
        encoding="utf-8"))
    raw["steps"] = [s for s in raw["steps"] if s["role"] != "worker"]
    for s in raw["steps"]:
        s.pop("on_redo", None)
    if own is not None:
        raw[KEY] = own
    return raw


def run_flow(tmp_path, monkeypatch, own, extra=()):
    flows = tmp_path / "flows"
    shutil.copytree(FLOWS / "fix-with-test", flows / "fix-with-test")
    (flows / "fix-with-test" / "flow.yaml").write_text(
        yaml.safe_dump(one_step_raw(own), sort_keys=False), encoding="utf-8")
    # the task's place was in the step taken out
    patcher = flows / "fix-with-test" / "patcher.md"
    patcher.write_text(patcher.read_text(encoding="utf-8") + NL + "{TASK}"
                       + NL, encoding="utf-8")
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
        if step == "patcher.md":
            (project / "tests" / "test_calc.py").write_text(
                START_TEST + ADD_TEST, encoding="utf-8")
            (project / "calc.py").write_text(
                "def add(a, b):" + NL + "    return a + b" + NL,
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
        "--workdir", "project", "--task", "add(1, 2) returns -1"]
        + list(extra))
    code = engine.main()
    folder = next(p for p in (tmp_path / "runs").iterdir()
                  if (p / "steps.jsonl").exists())
    head = (folder / "handoff.md").read_text(encoding="utf-8")
    return asked, code, head


def test_without_the_key_the_product_step_is_refused(tmp_path, monkeypatch):
    asked, code, head = run_flow(tmp_path, monkeypatch, None)
    assert code != stops.EXIT_OK
    assert "patcher.md" not in asked
    assert "holds no red test yet" in head


def test_with_the_key_its_own_red_first_gate_is_the_proof(tmp_path,
                                                          monkeypatch):
    asked, code, head = run_flow(tmp_path, monkeypatch, OWN)
    assert code == stops.EXIT_OK, head[:2000]
    assert asked.count("patcher.md") == 1
    assert "red before any product code: red-first on patcher.md" \
        " (tests/test_calc.py, written)" in head


def test_skipping_the_own_steps_red_first_is_read_as_skipping_tests(
        tmp_path, monkeypatch):
    """the own step's red-first gate is the run's only red proof, so a skip
    of it leaves product code with none: the head says tests were
    skipped."""
    asked, code, head = run_flow(tmp_path, monkeypatch, OWN, (
        "--skip", "red-first", "no test runner on this box"))
    assert "tests skipped: no test runner on this box (given as --skip" \
        " red-first, read as --skip tests under red_proof: own-step, so the" \
        " red-test gates do not run either)" in head
    assert "red before any product code: red-first" not in head


def test_without_the_key_a_red_first_skip_is_no_tests_skip():
    from agentweft.guardrails import skips
    said = {"red-first": "why"}
    assert skips.widened(said, one_step_raw(None)) == {"red-first": "why"}
    assert skips.widened(said, one_step_raw(OWN)) == {
        "red-first": "why", "tests": "why" + skips.WIDE}
    assert skips.widened({"red-first": "a", "tests": "b"},
                         one_step_raw(OWN))["tests"] == "b"
    assert skips.widened({}, one_step_raw(OWN)) == {}


def test_the_key_takes_only_own_step():
    bad = spec.check(dict(one_step_raw("yes")))
    assert KEY + " should be " + OWN + " or absent" in bad


def test_a_product_step_with_no_red_first_gate_is_refused():
    raw = one_step_raw(OWN)
    for s in raw["steps"]:
        if s["writes"] == "product":
            s["gates"] = [g for g in s["gates"] if g["gate"] != "red-first"]
    bad = spec.check(raw)
    assert any(KEY + ": " + OWN + " needs a red-first gate with {test} in its"
               " command" in b for b in bad), bad


def test_the_order_lets_only_a_step_with_its_own_gate_start():
    order = redorder.Order(object(), own={"patcher.md"})
    order.start = type("S", (), {"hashed": True})()
    assert order.before("patcher.md", "product") == ""
    assert "holds no red test yet" in order.before("other.md", "product")
