"""every command agentweft prints names the installed command, and each one
is a command the entry point takes: run with --help it prints the usage and
starts nothing."""
import re
import runpy
import shlex
import sys
from pathlib import Path

import pytest

from agentweft.runner import cli, engine, ending

ROOT = Path(__file__).resolve().parent.parent
LEGS = ROOT / "tests" / "fixtures" / "front-1205" / "records" / ".legs"
PRINTED = re.compile(r"^\s+(?:python run\.py|agentweft) (.+)$")


def usage_text(capsys):
    cli.cmd_help()
    return capsys.readouterr().out


def usage_commands(text):
    out = []
    for line in text.splitlines():
        first = re.split(r"\s{2,}", line.strip())[0]
        if not first.startswith("agentweft "):
            continue
        words = []
        for w in first.split()[1:]:
            if w.startswith("["):
                break
            words.append(w)
        verbs = words[0].split("|") if words else [""]
        for verb in verbs:
            out.append([verb] + words[1:])
    return out


def carried_on():
    out = []
    for path in sorted(LEGS.glob("*.out")):
        for line in path.read_text(encoding="utf-8").splitlines():
            found = PRINTED.match(line)
            if found:
                out.append(shlex.split(found.group(1)))
    return out


@pytest.fixture
def no_run(monkeypatch):
    started = []

    def main(*a, **kw):
        started.append(list(sys.argv))
        return 99

    monkeypatch.setattr(engine, "main", main)
    return started


def helped(argv, capsys, no_run, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["agentweft"] + argv)
    code = cli.entrypoint()
    out = capsys.readouterr().out
    assert no_run == [], argv
    assert code == 0, (argv, out)
    assert out.startswith("usage:"), (argv, out)


def test_no_printed_usage_line_names_python_run_py(capsys):
    text = usage_text(capsys)
    assert "python run.py" not in text
    assert len(usage_commands(text)) > 15


def test_a_flow_given_help_prints_the_usage_and_starts_no_run(
        capsys, no_run, monkeypatch):
    helped(["fix-with-test", "--help"], capsys, no_run, monkeypatch)
    helped(["build-feature", "--task", "x", "-h"], capsys, no_run,
           monkeypatch)


def test_help_given_as_a_flag_value_is_that_value(capsys, no_run,
                                                  monkeypatch):
    monkeypatch.setattr(sys, "argv", ["agentweft", "fix-with-test", "--task",
                                      "--help"])
    assert cli.entrypoint() == 99
    assert no_run == [["agentweft", "fix-with-test", "--task", "--help"]]


def test_every_usage_command_takes_help(capsys, no_run, monkeypatch):
    found = usage_commands(usage_text(capsys))
    assert len(found) > 15
    for argv in found:
        if argv[0] == "init":
            continue
        helped(argv + ["--help"], capsys, no_run, monkeypatch)


def test_init_help_is_its_own_part(capsys, no_run, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["agentweft", "init", "--help"])
    assert cli.entrypoint() == 0
    assert "--yes" in capsys.readouterr().out and no_run == []


def test_every_recorded_carry_on_command_takes_help(capsys, no_run,
                                                    monkeypatch):
    found = carried_on()
    assert len(found) >= 3
    for argv in found:
        helped(argv + ["--help"], capsys, no_run, monkeypatch)


def test_run_py_given_help_prints_the_usage_and_starts_no_run(
        capsys, monkeypatch):
    import agentweft.runner as runner

    started = []
    monkeypatch.setattr(runner, "main", lambda: started.append(1) or 99)
    monkeypatch.setattr(sys, "argv", ["run.py", "fix-with-test", "--help"])
    with pytest.raises(SystemExit) as ended:
        runpy.run_path(str(ROOT / "run.py"), run_name="__main__")
    assert ended.value.code == 0 and started == []
    assert capsys.readouterr().out.startswith("usage:")


def test_the_carry_on_command_names_the_installed_command(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["agentweft", "demo", "--force"])
    assert ending.resume_command("demo", "demo-1") == \
        "agentweft demo --resume demo-1 --force"
