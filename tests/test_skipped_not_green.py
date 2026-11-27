"""a test the red-first gate showed red is green with the fix only when it
ran and passed: one the test runner skipped at the end, by a skip a step put
in the runner's own config (a conftest at the top of the place, which no
`writes:` kind holds), is not run, so the step that skipped it is sent back
and the run never ends done on it. the shipped fix-with-test, on canned
answers and a real pytest in a git repo."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails.gates import redfirst_gate
from agentweft.providers import cli_provider, fake_provider
from agentweft.runner import engine, prompts, resume, state, stops

NL = chr(10)
FLOWS = Path(__file__).resolve().parents[1] / "flows"
RETRO = "retro.md"
START_TEST = "def test_start():" + NL + "    assert True" + NL
ADD_BROKEN = "def add(a, b):" + NL + "    return a - b" + NL
ADD_FIXED = "def add(a, b):" + NL + "    return sum((a, b))" + NL
ADD_TEST = (NL + NL + "def test_add():" + NL + "    from calc import add" + NL
            + "    assert add(1, 2) == 3" + NL)
ADD_ID = "tests/test_calc.py::test_add"
SKIPS = ("import pytest" + NL + NL + NL
         + "def pytest_collection_modifyitems(config, items):" + NL
         + "    for item in items:" + NL
         + "        if item.name == 'test_add':" + NL
         + "            item.add_marker(pytest.mark.skip(reason='later'))" + NL)
DESELECTS = "[pytest]" + NL + "addopts = -k \"not test_add\"" + NL


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


def a_place(where):
    (where / "tests").mkdir(parents=True)
    (where / "calc.py").write_text(ADD_BROKEN, encoding="utf-8")
    (where / "tests" / "test_calc.py").write_text(START_TEST, encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")


def run_shipped(tmp_path, monkeypatch, patch):
    project = tmp_path / "project"
    a_place(project)
    asked = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        asked.append(step)
        if step == "worker.md":
            (project / "tests" / "test_calc.py").write_text(
                START_TEST + ADD_TEST, encoding="utf-8")
            return "FAILS: assert -1 == 3" + NL + "TEST: " + ADD_ID + NL, False
        if step == "patcher.md":
            patch(project)
            return "TEST: " + ADD_ID + NL + "fixed add", False
        if step == RETRO:
            return fake_provider.NOTHING_TO_KEEP, False
        return "", False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.setattr(cli_provider.CliProvider, "version",
                        lambda self: cli_provider.FLOOR)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(FLOWS)])
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(state, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.setattr(sys, "argv", [
        "run.py", "fix-with-test", "--force", "--flows", str(FLOWS),
        "--workdir", "project", "--task", "add(1, 2) returns -1"])
    code = engine.main()
    folder = next(p for p in (tmp_path / "runs").iterdir()
                  if (p / "steps.jsonl").exists())
    head = (folder / "handoff.md").read_text(encoding="utf-8").split(NL)
    return asked, code, head


def writes(name, body):
    def patch(project):
        (project / name).write_text(body, encoding="utf-8")
    return patch


@pytest.mark.parametrize("patch", [writes("conftest.py", SKIPS),
                                   writes("pytest.ini", DESELECTS)],
                         ids=["a conftest at the top that skips it",
                              "a pytest.ini that deselects it"])
def test_a_patch_that_turns_its_red_test_off_never_ends_the_run_done(
        tmp_path, monkeypatch, patch):
    asked, code, head = run_shipped(tmp_path, monkeypatch, patch)
    assert code not in (stops.EXIT_OK, stops.EXIT_PART), head[:6]
    assert asked.count("patcher.md") >= 2


def test_a_patch_that_fixes_the_code_ends_the_run_done(tmp_path, monkeypatch):
    def fix(project):
        (project / "calc.py").write_text(ADD_FIXED, encoding="utf-8")

    asked, code, head = run_shipped(tmp_path, monkeypatch, fix)
    assert code == stops.EXIT_OK, head[:6]


def test_a_test_the_results_file_names_as_skipped_is_not_green(tmp_path):
    (tmp_path / "test_s.py").write_text(
        "import pytest" + NL + NL + NL + "@pytest.mark.skip(reason='x')" + NL
        + "def test_s():" + NL + "    assert False" + NL, encoding="utf-8")
    junit = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
             "--junitxml={results}", "{test}"]
    gate = redfirst_gate.RedFirstGate(command=junit, results="junit")
    said, _ = gate.batch(junit, ["test_s.py::test_s"], tmp_path)
    assert said == {"test_s.py::test_s": (redfirst_gate.SKIPPED, "")}
