"""a reader the runner runs while it writes a handoff never costs the run
that handoff: an observed reader that raises is one line on the head that it
could not be read, its error on one line however many lines it held, and so
is the read of the tests a stop leaves red (`leftred.check`) and of the ones
it held after the stop. the shipped fix-with-test with one gate added that
never passes, on canned answers and a real pytest in a git repo."""
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

sys.path.insert(0, ".")
from agentweft.providers import cli_provider, fake_provider
from agentweft.runner import engine, leftred, loop, prompts, resume, state, \
    stops

NL = chr(10)
FLOWS = Path(__file__).resolve().parents[1] / "flows"
ADD_ID = "tests/test_calc.py::test_add"
START_TEST = "def test_start():" + NL + "    assert True" + NL
ADD_TEST = (NL + NL + "def test_add():" + NL + "    from calc import add" + NL
            + "    assert add(1, 2) == 3" + NL)


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


def a_stopped_run(tmp_path, monkeypatch):
    flows = tmp_path / "flows"
    shutil.copytree(FLOWS / "fix-with-test", flows / "fix-with-test")
    path = flows / "fix-with-test" / "flow.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    next(s for s in raw["steps"] if s["role"] == "patcher")["gates"].append(
        {"gate": "regex", "pattern": "a line no answer holds"})
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    project = tmp_path / "project"
    (project / "tests").mkdir(parents=True)
    (project / "calc.py").write_text("def add(a, b):" + NL + "    return a - b"
                                     + NL, encoding="utf-8")
    (project / "tests" / "test_calc.py").write_text(START_TEST,
                                                    encoding="utf-8")
    git(project, "init", "-q")
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "start")

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        if step == "worker.md":
            (project / "tests" / "test_calc.py").write_text(
                START_TEST + ADD_TEST, encoding="utf-8")
            return "FAILS: assert -1 == 3" + NL + "TEST: " + ADD_ID + NL, False
        if step == "patcher.md":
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
        "--workdir", "project", "--task", "add(1, 2) returns -1"])
    code = engine.main()
    folder = next(p for p in (tmp_path / "runs").iterdir()
                  if (p / "steps.jsonl").exists())
    return code, folder


def test_an_observed_readers_error_is_one_line():
    def broken():
        raise ValueError("fatal: one" + NL + "## two" + NL)

    found, why = loop.observed_or_why(broken)
    assert found == []
    assert why == "ValueError: fatal: one ## two"


def test_a_stop_whose_left_red_read_raises_keeps_its_handoff(tmp_path,
                                                            monkeypatch):
    def boom(*args, **kw):
        raise RuntimeError("the checkout" + NL + "went away")

    monkeypatch.setattr(leftred, "check", boom)
    code, folder = a_stopped_run(tmp_path, monkeypatch)
    assert code != stops.EXIT_OK
    head = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "could not compute the tests the stop left red: RuntimeError: the" \
        " checkout went away" in head
    journal = (tmp_path / "runs" / "journal.md").read_text(encoding="utf-8")
    assert folder.name in journal


def test_a_stop_whose_held_read_raises_keeps_its_handoff(tmp_path,
                                                         monkeypatch):
    def boom(run, left, folder):
        raise OSError("disk")

    monkeypatch.setattr(loop, "held_after_stop", boom)
    monkeypatch.setattr(leftred, "check", lambda *a, **kw: {
        "ids": [ADD_ID], "red": [(ADD_ID, "red")], "named": [],
        "command": True, "reverted": [], "kept": []})
    code, folder = a_stopped_run(tmp_path, monkeypatch)
    assert code != stops.EXIT_OK
    head = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "could not compute the tests the stop left red: OSError: disk" \
        in head


def test_a_raising_read_of_the_lines_changed_after_a_finding_keeps_the_handoff(
        tmp_path, monkeypatch):
    def boom(*args, **kw):
        raise PermissionError("denied")

    monkeypatch.setattr(loop, "touched_cites", boom)
    code, folder = a_stopped_run(tmp_path, monkeypatch)
    assert code != stops.EXIT_OK
    head = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "could not compute " + loop.CHANGED_AFTER + ": PermissionError:" \
        " denied" in head
    assert "could not compute " + loop.CHANGED_AFTER + " at worker.md:" \
        " PermissionError: denied" in head
    journal = (tmp_path / "runs" / "journal.md").read_text(encoding="utf-8")
    assert folder.name in journal
