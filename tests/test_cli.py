import io
import json
import runpy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.runner import cli, doctor, prompts

REPO = Path(__file__).resolve().parent.parent


def run(argv):
    """call a command the way run.py does, with argv set up for it."""
    old = sys.argv
    sys.argv = argv
    try:
        return cli.COMMANDS[argv[1]]()
    finally:
        sys.argv = old


def test_show_without_a_flow_says_so(capsys):
    code = run(["run.py", "show"])
    assert code == 1
    assert "usage" in capsys.readouterr().out


def test_step_without_a_role_says_so(capsys):
    code = run(["run.py", "step", "weekly-digest"])
    assert code == 1
    assert "usage" in capsys.readouterr().out


def test_show_still_works_with_a_flow(capsys):
    assert run(["run.py", "show", "weekly-digest"]) == 0
    assert "weekly-digest" in capsys.readouterr().out


@pytest.fixture
def flow_root():
    """FLOW_ROOT is one list shared by reference, so it is put back by hand."""
    was = prompts.FLOW_ROOT[0]
    yield prompts.FLOW_ROOT
    prompts.FLOW_ROOT[0] = was


def from_run_py(argv, monkeypatch):
    """-> the exit code of run.py itself, argv and all."""
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as e:
        runpy.run_path(str(REPO / "run.py"), run_name="__main__")
    return e.value.code


def test_show_reads_the_flows_folder_it_is_given(capsys, monkeypatch,
                                                 flow_root):
    code = from_run_py(["run.py", "show", "risky-edit", "--flows",
                        str(REPO / "tests" / "flows")], monkeypatch)
    assert code == 0
    assert capsys.readouterr().out.startswith("risky-edit\n")


@pytest.mark.parametrize("name", ["no-such-flow", "a\nb", "a?b"])
def test_show_of_a_flow_that_is_not_there_says_so(capsys, name):
    assert run(["run.py", "show", name]) == 1
    assert "no flow called " + name in capsys.readouterr().out


def test_the_provider_check_says_each_provider_once(tmp_path, capsys,
                                                     flow_root):
    """a block that names the default provider and one that leaves it out
    build the same thing."""
    for name, block in (("bare", "provider:\n  command: python\n"),
                        ("named", "provider:\n  provider: cli\n"
                                  "  command: python\n")):
        d = tmp_path / name
        d.mkdir()
        (d / "flow.yaml").write_text(
            "name: " + name + "\nsteps:\n  - role: worker\n"
            "    prompt: worker.md\n" + block, encoding="utf-8")
        (d / "worker.md").write_text("# worker\n", encoding="utf-8")
    flow_root[0] = str(tmp_path)
    lines = doctor.provider_lines(doctor.flows_in(tmp_path))
    assert [(l.level, l.what) for l in lines] == [("ok", "cli")]


def test_vocab_prints_the_two_vocabularies(capsys):
    assert run(["run.py", "vocab"]) == 0
    out = capsys.readouterr().out
    assert "one idea, two names" in out
    assert "step.gates" in out and "phase.gate" in out


@pytest.fixture
def two_flows(tmp_path, flow_root):
    """tmp_path holds `good`, one worker step on the fake provider, and
    `bad`, whose flow.yaml is not yaml."""
    good = tmp_path / "good"
    good.mkdir()
    (good / "flow.yaml").write_bytes(
        b"name: good\r\nsteps:\r\n  - role: worker\r\n    prompt: worker.md\r\n"
        b"provider:\r\n  provider: fake\r\n")
    (good / "worker.md").write_text("# worker\n\ndo it.\n", encoding="utf-8")
    (good / "instructions.md").write_text("good.\n", encoding="utf-8")
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "flow.yaml").write_text("steps: [\n", encoding="utf-8")
    flow_root[0] = str(tmp_path)
    return tmp_path


@pytest.mark.parametrize("argv, said", [
    (["step", "nosuch", "worker"], "nosuch"),
    (["step", "good", "nosuch"], "nosuch"),
    (["step", "bad", "worker"], "flow.yaml"),
    (["show", "bad"], "flow.yaml")],
    ids=["no such flow", "no such step", "step of a flow not yaml",
         "show of a flow not yaml"])
def test_a_flow_or_step_show_and_step_cannot_find_or_read_is_one_line(
        two_flows, capsys, monkeypatch, argv, said):
    monkeypatch.chdir(two_flows)
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(""))
    assert run(["run.py"] + argv + ["--flows", str(two_flows)]) == 1
    out = capsys.readouterr().out
    assert said in out
    assert "Traceback" not in out


def test_list_of_a_flows_folder_that_is_a_file_says_so(tmp_path, capsys,
                                                       flow_root):
    named = tmp_path / "flows.txt"
    named.write_text("x\n", encoding="utf-8")
    flow_root[0] = str(named)
    assert run(["run.py", "list", "--flows", str(named)]) == 1
    assert str(named) in capsys.readouterr().out


# Windows says of such a name only that nothing has it
LONG_NAMES = pytest.mark.skipif(
    sys.platform == "win32", reason="needs a system with an error of its own"
    " for a name past 255 bytes")


@LONG_NAMES
@pytest.mark.parametrize("argv", [
    ["good", "--force"], ["good", "--force", "--output-format", "json"],
    ["list"], ["list", "--json"], ["list", "--brief"], ["show", "good"],
    ["show", "good", "--resolved"], ["step", "good", "worker"], ["doctor"],
    ["doctor", "--json"], ["size", "--flow", "good"], ["vocab"]],
    ids=lambda argv: " ".join(argv))
def test_a_flows_folder_no_disk_can_name_is_said_so(
        two_flows, capsys, monkeypatch, argv):
    word = "z" * 300
    monkeypatch.chdir(two_flows)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    monkeypatch.setattr(sys, "argv", ["agentweft"] + argv
                        + ["--flows", word])
    assert cli.entrypoint() == 1
    out = capsys.readouterr().out
    assert word in out and len(out.splitlines()) == 1, out
    if "json" in " ".join(argv):
        json.loads(out)


@LONG_NAMES
@pytest.mark.parametrize("argv", [
    ["good", "--force"], ["good", "--force", "--output-format", "json"],
    ["step", "good", "worker"]], ids=lambda argv: " ".join(argv))
def test_a_workdir_no_disk_can_name_is_said_so(two_flows, capsys, monkeypatch,
                                               argv):
    word = "z" * 300
    monkeypatch.chdir(two_flows)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    monkeypatch.setattr(sys, "argv", ["agentweft"] + argv
                        + ["--flows", str(two_flows), "--workdir", word])
    assert cli.entrypoint() == 1
    out = capsys.readouterr().out
    assert word in out and len(out.splitlines()) == 1, out


@pytest.mark.parametrize("argv, how", [
    (["show", "good"], "not utf-8"), (["step", "good", "worker"], "not utf-8"),
    (["step", "good", "worker"], "missing"),
    (["step", "good", "worker"], "a folder")],
    ids=lambda v: v if isinstance(v, str) else v[0])
def test_a_prompt_file_show_and_step_cannot_read_is_named(
        two_flows, capsys, monkeypatch, argv, how):
    path = two_flows / "good" / "worker.md"
    path.unlink()
    if how == "not utf-8":
        path.write_bytes(b"caf\xe9\n")
    elif how == "a folder":
        path.mkdir()
    monkeypatch.chdir(two_flows)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert run(["run.py"] + argv + ["--flows", str(two_flows)]) == 1
    out = capsys.readouterr().out
    assert str(path) in out and len(out.splitlines()) == 1, out


def test_the_list_a_program_reads_names_the_flow_whose_words_are_not_text(
        two_flows, capsys, monkeypatch):
    path = two_flows / "good" / "worker.md"
    path.write_bytes(b"caf\xe9\n")
    assert run(["run.py", "list", "--json", "--flows", str(two_flows)]) == 0
    said = dict((f["name"], f) for f in
                json.loads(capsys.readouterr().out)["flows"])
    assert str(path) in said["good"]["broken"]


@pytest.mark.parametrize("how", ["not utf-8", "a folder"])
def test_the_vocabulary_is_counted_past_a_prompt_that_cannot_be_read(
        two_flows, capsys, monkeypatch, how):
    path = two_flows / "good" / "worker.md"
    path.unlink()
    if how == "a folder":
        path.mkdir()
    else:
        path.write_bytes(b"caf\xe9\n")
    assert run(["run.py", "vocab", "--flows", str(two_flows)]) == 0
    assert "names a path in its prose" in capsys.readouterr().out


@pytest.mark.parametrize("argv", [["odd", "--force"], ["show", "odd"],
                                  ["step", "odd", "worker"]], ids=str)
@pytest.mark.parametrize("how", ["the flow is a file",
                                 "flow.yaml is a folder"])
def test_a_flow_whose_file_cannot_be_opened_is_said_in_one_line(
        two_flows, capsys, monkeypatch, argv, how):
    if how == "the flow is a file":
        (two_flows / "odd").write_text("notes\n", encoding="utf-8")
    else:
        (two_flows / "odd" / "flow.yaml").mkdir(parents=True)
    monkeypatch.chdir(two_flows)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    monkeypatch.setattr(sys, "argv", ["agentweft"] + argv
                        + ["--flows", str(two_flows)])
    assert cli.entrypoint() == 1
    out = capsys.readouterr().out
    assert "odd" in out and len(out.splitlines()) == 1, out
