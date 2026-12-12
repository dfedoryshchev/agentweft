import runpy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.runner import cli, prompts

REPO = Path(__file__).resolve().parent.parent
VERBS = ("status", "events", "questions", "answer", "cancel", "resume",
         "report", "capabilities", "doctor", "check", "provider", "mcp", "acp",
         "settings", "size", "client")


@pytest.fixture
def flow_root(tmp_path, monkeypatch):
    was = prompts.FLOW_ROOT[0]
    root = tmp_path / "flows"
    root.mkdir()
    prompts.FLOW_ROOT[0] = str(root)
    monkeypatch.chdir(tmp_path)
    yield root
    prompts.FLOW_ROOT[0] = was


def a_flow(root, name):
    d = root / name
    d.mkdir()
    (d / "flow.yaml").write_text(
        "name: " + name + "\nsteps:\n  - role: worker\n    prompt: worker.md\n",
        encoding="utf-8")
    (d / "worker.md").write_text("# worker\n", encoding="utf-8")
    return d


def from_run_py(argv, monkeypatch):
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as e:
        runpy.run_path(str(REPO / "run.py"), run_name="__main__")
    return e.value.code


def test_every_front_door_verb_is_reserved():
    assert set(cli.RESERVED) == set(VERBS)


@pytest.mark.parametrize("name", [v for v in VERBS if v not in cli.COMMANDS])
def test_a_flow_named_for_a_front_door_verb_is_refused_before_the_run(
        name, flow_root, monkeypatch, capsys):
    a_flow(flow_root, name)
    code = from_run_py(["run.py", name, "--flows", str(flow_root)],
                       monkeypatch)
    out = capsys.readouterr().out
    assert code == 1
    assert name + " is a name agentweft keeps for a command" in out
    assert "rename the folder" in out
    assert not (flow_root.parent / "runs").exists()


@pytest.mark.parametrize("name", [v for v in VERBS if v in cli.COMMANDS])
def test_a_flow_named_for_a_verb_built_today_runs_the_verb_never_the_flow(
        name, flow_root, monkeypatch, capsys):
    a_flow(flow_root, name)
    code = from_run_py(["run.py", name, "--flows", str(flow_root)],
                       monkeypatch)
    assert code == (0 if name == "settings" else 1)
    runs = flow_root.parent / "runs"
    assert not runs.exists() or not [
        p for p in runs.iterdir() if p.is_dir() and not p.name.startswith(".")]


@pytest.mark.parametrize("name", ["Status", "DOCTOR", "Mcp"])
def test_the_reserved_names_are_refused_in_any_case(name, flow_root,
                                                    monkeypatch, capsys):
    """a case-blind file system finds `Status` for `status`, so the folder and
    the command would be one name there."""
    a_flow(flow_root, name)
    assert from_run_py(["run.py", name, "--flows", str(flow_root)],
                       monkeypatch) == 1
    assert "keeps for a command" in capsys.readouterr().out


def test_show_and_step_refuse_a_reserved_flow(flow_root, capsys):
    a_flow(flow_root, "doctor")
    for argv in (["run.py", "show", "doctor"],
                 ["run.py", "step", "doctor", "worker"]):
        was = sys.argv
        sys.argv = argv
        try:
            assert cli.COMMANDS[argv[1]]() == 1
        finally:
            sys.argv = was
        assert "doctor is a name agentweft keeps" in capsys.readouterr().out


def test_list_marks_a_reserved_flow_and_lists_the_rest(flow_root, capsys):
    a_flow(flow_root, "acp")
    a_flow(flow_root, "tidy")
    assert cli.cmd_list() == 0
    lines = capsys.readouterr().out.splitlines()
    assert any(l.startswith("acp  REFUSED  ") for l in lines)
    assert any(l.startswith("tidy  [worker]") for l in lines)


@pytest.mark.parametrize("name", ["statuses", "my-status", "chatter", "",
                                  "st" + chr(0xE4) + "tus"])
def test_a_name_that_only_looks_like_a_verb_is_not_reserved(name):
    assert cli.reserved(name) == ""


def test_no_shipped_flow_uses_a_reserved_name():
    shipped = [p.name for p in (REPO / "flows").iterdir() if p.is_dir()]
    assert shipped and not [n for n in shipped if cli.reserved(n)]
