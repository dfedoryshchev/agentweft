"""`agentweft doctor` says which model a step asks for and whether the
price table lists it, and whether the python the gates call can start
pytest, before anything is paid for."""
import sys
import types

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import prices
from agentweft.providers import base
from agentweft.runner import doctor

from test_grant import claude

UNLISTED = "claude-fable-5-2"
LISTED = "claude-opus-5-5"


def test_a_model_the_table_lists_is_said_to_be_in_it():
    said = base.model_said(LISTED)
    assert said == ("model " + LISTED + ", in the price table ("
                    + prices.load().named + ")")


def test_a_model_the_table_lacks_is_said_to_run_unpriced():
    said = base.model_said(UNLISTED)
    assert said.startswith("model " + UNLISTED + ", not in the price table")
    assert "runs unpriced" in said


def test_no_model_asked_says_the_cli_names_it_only_when_a_step_answers():
    assert base.model_said(None) == base.CLI_DEFAULT
    assert "only once a step answers" in base.CLI_DEFAULT


def test_the_cli_check_carries_the_price_table_word(fake_cli):
    fake_cli()
    ok, detail = claude(model=UNLISTED).check()
    assert ok and (UNLISTED + ", not in the price table") in detail
    ok, detail = claude().check()
    assert ok and base.CLI_DEFAULT in detail
    assert "model the cli's default," in detail


def test_a_table_that_cannot_be_read_is_said_so(monkeypatch):
    def broken(path=None):
        raise ValueError("prices.yaml: no models")
    monkeypatch.setattr(prices, "load", broken)
    assert base.model_said(LISTED) == ("model " + LISTED + ", the price"
                                       " table could not be read:"
                                       " prices.yaml: no models")


def a_gated_flow(root, argv0="python"):
    d = root / "gated"
    d.mkdir()
    (d / "flow.yaml").write_text(
        "name: gated\nprovider:\n  provider: fake\nsteps:\n  - role: worker\n"
        "    prompt: worker.md\n    gates:\n      - gate: command\n"
        "        command: [\"" + argv0 + "\", \"-m\", \"pytest\", \"-q\"]\n"
        "        expect: 0\n", encoding="utf-8")
    (d / "worker.md").write_text("# worker\n", encoding="utf-8")


def run_provider(tmp_path, monkeypatch, capsys):
    lines, _ = doctor.checked(["agentweft", "doctor", "--flows",
                               str(tmp_path)])
    return ["  " + l.level.ljust(5) + l.what + "  " + l.detail
            for l in lines if l.what == "gates"]


def test_the_gates_python_that_can_start_pytest_is_said_ok(
        tmp_path, monkeypatch, capsys):
    a_gated_flow(tmp_path, sys.executable.replace("\\", "/"))
    [line] = run_provider(tmp_path, monkeypatch, capsys)
    assert line.startswith("  ok   gates  ")
    assert "pytest" in line


def test_a_gates_python_with_no_pytest_fails_and_says_what_to_install(
        tmp_path, monkeypatch, capsys):
    a_gated_flow(tmp_path)
    import os
    import subprocess

    folder = tmp_path / "venv-bin"
    folder.mkdir()
    exe = folder / ("python.exe" if os.name == "nt" else "python")
    exe.write_text("", encoding="utf-8")
    exe.chmod(0o755)
    only(monkeypatch, folder)
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw:
                        types.SimpleNamespace(
                            returncode=1, stdout="",
                            stderr=str(exe) + ": No module named pytest"))
    [line] = run_provider(tmp_path, monkeypatch, capsys)
    assert line.startswith("  FAIL gates  python -m pytest: " + str(exe)
                           + " cannot start pytest")
    assert "pip install pytest" in line
    assert "No module named pytest" in line


def test_a_first_word_that_is_no_python_is_never_looked_up(
        tmp_path, monkeypatch, capsys):
    a_gated_flow(tmp_path, "python-nowhere")
    [line] = run_provider(tmp_path, monkeypatch, capsys)
    assert line == ("  warn gates  python-nowhere -m pytest: "
                    + doctor.AS_WRITTEN)


def a_python_in(folder):
    import os

    folder.mkdir(parents=True, exist_ok=True)
    exe = folder / ("python.exe" if os.name == "nt" else "python")
    exe.write_text("", encoding="utf-8")
    exe.chmod(0o755)
    return exe


def pytest_starts(monkeypatch):
    import subprocess

    monkeypatch.setattr(subprocess, "run", lambda *a, **kw:
                        types.SimpleNamespace(returncode=0, stdout="pytest 9.9.9",
                                              stderr=""))


def only(monkeypatch, path, venv=None):
    # the suite itself may run in a venv, which words a hint of its own
    monkeypatch.setattr(sys, "prefix", sys.base_prefix)
    monkeypatch.setenv("PATH", str(path))
    monkeypatch.delenv("AGENTWEFT_PYTHON", raising=False)
    if venv is None:
        monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    else:
        monkeypatch.setenv("VIRTUAL_ENV", str(venv))


def test_doctor_names_the_file_and_how_it_was_found(tmp_path,
                                                        monkeypatch, capsys):
    import os

    a_gated_flow(tmp_path)
    first = a_python_in(tmp_path / "base")
    scripts = tmp_path / "app" / ".venv" / ("Scripts" if os.name == "nt"
                                            else "bin")
    mine = a_python_in(scripts)
    pytest_starts(monkeypatch)
    only(monkeypatch, tmp_path / "base", venv=tmp_path / "app" / ".venv")
    lines = run_provider(tmp_path, monkeypatch, capsys)
    assert lines[0] == ("  ok   gates  python -m pytest: pytest 9.9.9 ("
                        + str(mine) + ", the active VIRTUAL_ENV)")
    assert lines[1] == ("  warn gates  python: first on PATH is " + str(first)
                        + ", another file")
    only(monkeypatch, tmp_path / "base")
    assert run_provider(tmp_path, monkeypatch, capsys) == [
        "  ok   gates  python -m pytest: pytest 9.9.9 (" + str(first)
        + ", first on PATH)"]


def test_doctor_fails_with_the_cause_and_warns_on_a_kept_note(
        tmp_path, monkeypatch, capsys):
    a_gated_flow(tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()
    only(monkeypatch, empty)
    [line] = run_provider(tmp_path, monkeypatch, capsys)
    assert line.startswith("  FAIL gates  python -m pytest: no python to run"
                           " the gates on: AGENTWEFT_PYTHON is not set;"
                           " VIRTUAL_ENV is not set; no full PATH folder holds")
    a_python_in(tmp_path / "base")
    pytest_starts(monkeypatch)
    only(monkeypatch, "relative-bin" + __import__("os").pathsep
         + str(tmp_path / "base"))
    lines = run_provider(tmp_path, monkeypatch, capsys)
    assert lines[1] == ('  warn gates  python: PATH entries passed over as'
                        ' not full paths: "relative-bin"')


def test_doctor_says_agentweft_s_own_env_is_not_the_gates(
        tmp_path, monkeypatch, capsys):
    a_gated_flow(tmp_path)
    first = a_python_in(tmp_path / "base")
    pytest_starts(monkeypatch)
    only(monkeypatch, tmp_path / "base")
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "aw-env"))
    lines = run_provider(tmp_path, monkeypatch, capsys)
    assert lines[1].startswith("  warn gates  python: the gates run on "
                               + str(first) + " (first on PATH); agentweft"
                               " runs in " + str(tmp_path / "aw-env"))
    assert "set AGENTWEFT_PYTHON=" + str(tmp_path / "aw-env") in lines[1]


def test_a_python_gate_that_is_not_pytest_is_named_too(
        tmp_path, monkeypatch, capsys):
    d = tmp_path / "script"
    d.mkdir()
    (d / "flow.yaml").write_text(
        "name: script\nprovider:\n  provider: fake\nsteps:\n  - role: worker\n"
        "    prompt: worker.md\n    gates:\n      - gate: command\n"
        "        command: [\"python3\", \"check.py\"]\n", encoding="utf-8")
    (d / "worker.md").write_text("# worker\n", encoding="utf-8")
    import os

    base_bin = tmp_path / "base"
    base_bin.mkdir()
    exe = base_bin / ("python3.exe" if os.name == "nt" else "python3")
    exe.write_text("", encoding="utf-8")
    exe.chmod(0o755)
    only(monkeypatch, base_bin)
    assert run_provider(tmp_path, monkeypatch, capsys) == [
        "  ok   gates  python3: " + str(exe) + ", first on PATH"]


def test_doctor_json_carries_the_gates_python(tmp_path, monkeypatch,
                                                  capsys):
    import json

    a_gated_flow(tmp_path)
    first = a_python_in(tmp_path / "base")
    pytest_starts(monkeypatch)
    only(monkeypatch, tmp_path / "base")
    monkeypatch.setattr(sys, "argv", ["agentweft", "doctor", "--json",
                                      "--flows", str(tmp_path)])
    doctor.cmd_doctor()
    said = json.loads(capsys.readouterr().out)
    assert said["gates_python"] == [{"name": "python", "path": str(first),
                                     "by": "PATH", "notes": []}]


def test_a_flow_with_no_pytest_gate_gets_no_gates_line(tmp_path, monkeypatch,
                                                       capsys):
    d = tmp_path / "plain"
    d.mkdir()
    (d / "flow.yaml").write_text(
        "name: plain\nprovider:\n  provider: fake\nsteps:\n  - role: worker\n"
        "    prompt: worker.md\n", encoding="utf-8")
    (d / "worker.md").write_text("# worker\n", encoding="utf-8")
    assert run_provider(tmp_path, monkeypatch, capsys) == []
