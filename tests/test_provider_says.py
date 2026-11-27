"""`agentweft provider` says which model a step asks for and whether the
price table lists it, and whether the python the gates call can start
pytest, before anything is paid for."""
import sys
import types

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import prices
from agentweft.providers import base, cli_provider
from agentweft.runner import cli, prompts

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


def test_the_cli_check_carries_the_price_table_word(fake_cli, monkeypatch):
    monkeypatch.setattr(cli_provider.shutil, "which", lambda c: "/bin/claude")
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
    was = prompts.FLOW_ROOT[0]
    prompts.FLOW_ROOT[0] = str(tmp_path)
    try:
        assert cli.cmd_provider() == 0
    finally:
        prompts.FLOW_ROOT[0] = was
    return [l for l in capsys.readouterr().out.split("\n")
            if "gates " in l]


def test_the_gates_python_that_can_start_pytest_is_said_ok(
        tmp_path, monkeypatch, capsys):
    a_gated_flow(tmp_path, sys.executable.replace("\\", "/"))
    [line] = run_provider(tmp_path, monkeypatch, capsys)
    assert line.startswith("  ok   gates  ")
    assert "pytest" in line


def test_a_gates_python_with_no_pytest_fails_and_says_what_to_install(
        tmp_path, monkeypatch, capsys):
    a_gated_flow(tmp_path)
    import shutil
    import subprocess

    monkeypatch.setattr(shutil, "which", lambda c: "/venv/bin/python")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw:
                        types.SimpleNamespace(
                            returncode=1, stdout="",
                            stderr="/venv/bin/python: No module named pytest"))
    [line] = run_provider(tmp_path, monkeypatch, capsys)
    assert line.startswith("  FAIL gates  python -m pytest: /venv/bin/python"
                           " cannot start pytest")
    assert "pip install pytest" in line
    assert "No module named pytest" in line


def test_a_gates_python_not_on_path_fails(tmp_path, monkeypatch, capsys):
    a_gated_flow(tmp_path, "python-nowhere")
    [line] = run_provider(tmp_path, monkeypatch, capsys)
    assert line == ("  FAIL gates  python-nowhere -m pytest: python-nowhere"
                    " is not on PATH")


def test_a_flow_with_no_pytest_gate_gets_no_gates_line(tmp_path, monkeypatch,
                                                       capsys):
    d = tmp_path / "plain"
    d.mkdir()
    (d / "flow.yaml").write_text(
        "name: plain\nprovider:\n  provider: fake\nsteps:\n  - role: worker\n"
        "    prompt: worker.md\n", encoding="utf-8")
    (d / "worker.md").write_text("# worker\n", encoding="utf-8")
    assert run_provider(tmp_path, monkeypatch, capsys) == []
