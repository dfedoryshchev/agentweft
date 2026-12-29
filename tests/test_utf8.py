import ast
import datetime
import io
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import gates
from agentweft.runner import cli, engine, prompts, resume

# an en dash, which cp1252 has under another byte, and a CJK word, which it
# has no byte for at all
SAID = chr(0x2013) + " " + chr(0x6f22) + chr(0x5b57)


def answer(text):
    return (0, json.dumps({"type": "result", "is_error": False, "result": text,
                           "session_id": "s", "usage": {"input_tokens": 1,
                                                        "output_tokens": 1}},
                          ensure_ascii=False).encode("utf-8"), b"")


def a_flow(tmp_path, monkeypatch, gate=None):
    flow = tmp_path / "flows" / "wide"
    flow.mkdir(parents=True)
    for step in ("worker.md", "reviewer.md"):
        (flow / step).write_text("# step\n\ndo the thing.\n", encoding="utf-8")
    (flow / "instructions.md").write_text("two steps.\n", encoding="utf-8")
    (flow / "flow.yaml").write_text(
        "name: wide\n"
        "steps:\n"
        "  - role: worker\n"
        "    prompt: worker.md\n"
        "    tools: [read]\n"
        + ("    gates:\n      - gate: command\n        command: "
           + json.dumps(gate) + "\n" if gate else "")
        + "  - role: reviewer\n"
        "    prompt: reviewer.md\n"
        "timeout: 120\n"
        "provider:\n"
        "  provider: cli\n"
        "  command: claude\n",
        encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.setattr(sys, "argv", ["run.py", "wide", "--force"])


def run_folder(tmp_path):
    return [p for p in (tmp_path / "runs").iterdir() if p.is_dir()][0]


def test_an_answer_outside_cp1252_reaches_the_files_and_the_next_prompt(
        tmp_path, monkeypatch, fake_cli, cp1252):
    """the step file, the boundary note, the saved run and the next step's
    prompt all carry it as it was said, on a machine whose default is cp1252."""
    a_flow(tmp_path, monkeypatch)
    asked = fake_cli(answer("VERDICT: ok\n\n$ echo " + SAID + "\n"),
                     answer("VERDICT: ok\n\nsaw " + SAID + "\n"))
    engine.main()
    where = run_folder(tmp_path)
    assert SAID in (where / "worker.md").read_text(encoding="utf-8")
    assert SAID in (where / "boundary.md").read_text(encoding="utf-8")
    assert SAID in asked.calls[1]["stdin"].decode("utf-8")
    saved = [p for p in (tmp_path / "runs").iterdir() if p.suffix == ".md"
             and p.name.startswith("wide-")]
    assert SAID in saved[0].read_text(encoding="utf-8")
    assert "  wide  ok  " in (tmp_path / "runs" / "journal.md").read_text(
        encoding="utf-8")


# a Cyrillic letter as well: its second UTF-8 byte is one cp1252 has no
# character for, so that decode does not just garble it, it raises
CRASH = "crash: " + SAID + " " + chr(0x41d)
SHOUTS = ("import sys; sys.stdout.buffer.write('crash: \\u2013 \\u6f22\\u5b57 "
          "\\u041d'.encode('utf-8')); sys.exit(1)")


def test_a_gate_command_that_answers_outside_cp1252_is_written_down_intact(
        tmp_path, monkeypatch, fake_cli, cp1252):
    """the failing command's own words are the finding. decoding them as the
    machine's default turned them into something else, and they were the only
    copy."""
    a_flow(tmp_path, monkeypatch, gate=[sys.executable, "-c", SHOUTS])
    fake_cli(answer("VERDICT: ok\n\ndone\n"))
    engine.main()
    note = (run_folder(tmp_path) / "gates.md").read_text(encoding="utf-8")
    assert CRASH in note


def test_the_red_test_gate_reads_its_command_as_utf8(tmp_path, cp1252):
    g = gates.build({"gate": "red-test", "red": False,
                     "command": [sys.executable, "-c", SHOUTS.replace(
                         "sys.exit(1)", "sys.exit(2)")]},
                    where=tmp_path)
    r = g.run("patched it")
    assert not r
    assert CRASH in r.detail


def test_a_journal_line_outside_cp1252_is_written_and_read_back(cp1252,
                                                                capsys):
    """a flow named outside cp1252 could not be written down, and once it was,
    resume read it back as something that matched no flow."""
    name = "digest-" + SAID
    engine.journal(name, "failed at worker.md", datetime.datetime.now(),
                   run="digest-1", cause="no answer", spend="1 call",
                   why="nothing came out of worker.md")
    stop = resume.last_stop(name)
    assert stop is not None and stop.step == "worker.md"
    cli.cmd_spend()
    assert name in capsys.readouterr().out


def end_lines(tmp_path):
    text = (tmp_path / "runs" / "journal.md").read_text(encoding="utf-8")
    return [l for l in text.split("\n") if l and "  running  " not in l]


def test_an_answer_the_console_cannot_show_does_not_fail_a_finished_run(
        tmp_path, monkeypatch, fake_cli):
    a_flow(tmp_path, monkeypatch)
    fake_cli(answer("VERDICT: ok\n\nmoved " + SAID + "\n"))
    monkeypatch.setattr(sys, "stdout",
                        io.TextIOWrapper(io.BytesIO(), encoding="cp1252"))
    assert engine.main() == 0
    [end] = end_lines(tmp_path)
    assert "  wide  ok  " in end


def test_an_index_a_full_disk_cut_mid_letter_takes_the_next_runs_line(
        tmp_path, monkeypatch, fake_cli):
    a_flow(tmp_path, monkeypatch)
    fake_cli(answer("VERDICT: ok\n\nmoved it\n"))
    index = tmp_path / "runs" / "index.md"
    index.parent.mkdir()
    index.write_bytes(("old-1.md  digest-" + SAID).encode("utf-8")[:-1])
    assert engine.main() == 0
    lines = index.read_text(encoding="utf-8", errors="replace").split("\n")
    assert any(l.endswith("  wide  2 steps") for l in lines)
    assert lines[0].startswith("old-1.md  digest-")


def test_the_index_written_twice_reads_back_its_exact_lines(
        tmp_path, monkeypatch):
    from agentweft.runner import ending, state
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    ending.write_index("b.md  first")
    ending.write_index("a.md  second " + SAID)
    ending.write_index("c.md  third")
    raw = (tmp_path / "runs" / "index.md").read_bytes()
    assert b"\r" not in raw
    assert raw.decode("utf-8").split("\n") == [
        "a.md  second " + SAID, "b.md  first", "c.md  third", ""]


def test_an_index_an_earlier_version_wrote_with_crlf_reads_back_without_cr(
        tmp_path, monkeypatch):
    from agentweft.runner import ending, state
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / "index.md").write_bytes(b"b.md  old\r\n")
    ending.write_index("a.md  new")
    assert (tmp_path / "runs" / "index.md").read_bytes() == \
        b"a.md  new\nb.md  old\n"


def test_the_index_is_kept_whole_when_the_disk_fills(tmp_path, monkeypatch):
    import pytest
    from test_path_safety import Full
    from agentweft.runner import ending, state
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    ending.write_index("a.md  first")
    was = (tmp_path / "runs" / "index.md").read_bytes()
    with monkeypatch.context() as m:
        Full(m)
        with pytest.raises(OSError):
            ending.write_index("b.md  second")
    assert (tmp_path / "runs" / "index.md").read_bytes() == was
    assert sorted(p.name for p in (tmp_path / "runs").iterdir()) == [
        "index.md"]


def test_a_run_that_breaks_after_its_last_step_writes_one_end_line(
        tmp_path, monkeypatch, fake_cli):
    a_flow(tmp_path, monkeypatch)
    fake_cli(answer("VERDICT: ok\n\nthe last words\n"))

    def shows(*args, **kw):
        if "the last words" in " ".join(str(a) for a in args):
            raise OSError("the console went away")
        print(*args, **kw)

    monkeypatch.setattr("agentweft.runner.ending.print", shows, raising=False)
    assert engine.main() == 2
    [end] = end_lines(tmp_path)
    assert "  exception  " in end


def test_the_env_file_is_read_as_utf8(tmp_path, monkeypatch, cp1252):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGENTWEFT_SPEC_GLOBS", "")
    (tmp_path / ".env").write_bytes(("AGENTWEFT_SPEC_GLOBS=" + SAID + "\n")
                                    .encode("utf-8"))
    engine.load_env()
    assert os.environ["AGENTWEFT_SPEC_GLOBS"] == SAID


def test_a_piped_console_gets_utf8_bytes(monkeypatch):
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout",
                        io.TextIOWrapper(raw, encoding="cp1252"))
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    engine.console()
    print(SAID)
    sys.stdout.flush()
    assert raw.getvalue().replace(b"\r\n", b"\n") == \
        (SAID + "\n").encode("utf-8")


def the_step_answer_printed(tmp_path, monkeypatch, start):
    a_flow(tmp_path, monkeypatch)
    said = SAID + " " + chr(0x2192)
    monkeypatch.setattr(sys, "argv", ["run.py", "step", "wide", "worker"])
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))

    class Out:
        output = said

    monkeypatch.setattr(engine.Run, "step", lambda self, *a, **k: Out())
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout",
                        io.TextIOWrapper(raw, encoding="cp1252"))
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    assert start() == 0
    sys.stdout.flush()
    assert raw.getvalue().replace(b"\r\n", b"\n") == \
        (said + "\n").encode("utf-8")


def test_the_step_command_prints_an_answer_outside_cp1252_whole(
        tmp_path, monkeypatch):
    """the answer of `step` is paid for before it is printed and written
    nowhere else, so a print that raises loses it."""
    the_step_answer_printed(tmp_path, monkeypatch,
                            lambda: cli.command("step"))


def test_python_m_agentweft_step_prints_it_whole_too(tmp_path, monkeypatch):
    import agentweft.__main__ as m

    the_step_answer_printed(tmp_path, monkeypatch, m.entrypoint)


def printed_on_cp1252(monkeypatch, start):
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout",
                        io.TextIOWrapper(raw, encoding="cp1252"))
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    assert start() == 1
    sys.stdout.flush()
    return raw.getvalue().replace(b"\r\n", b"\n")


def test_python_m_agentweft_bench_prints_outside_cp1252_whole(tmp_path,
                                                              monkeypatch):
    from agentweft.bench import __main__ as bench

    monkeypatch.chdir(tmp_path)
    said = SAID + " " + chr(0x2192)
    out = printed_on_cp1252(monkeypatch, lambda: bench.main([said]))
    assert out == (said + ": no such folder\n").encode("utf-8")


def test_python_m_agentweft_evals_prints_outside_cp1252_whole(monkeypatch):
    from agentweft.evals import __main__ as evals

    said = SAID + " " + chr(0x2192)

    def refused(_):
        raise ValueError(said)

    monkeypatch.setattr(evals.history, "place", refused)
    monkeypatch.setattr(sys, "argv", ["agentweft.evals", "wide"])
    out = printed_on_cp1252(monkeypatch, evals.main)
    assert out == (said + "\n").encode("utf-8")


PROCESS = ("run", "Popen", "check_output", "call", "check_call")


def arg(call, name, at):
    """-> the argument `name` of `call`, by keyword or at position `at`."""
    for k in call.keywords:
        if k.arg == name:
            return k.value
    return call.args[at] if at is not None and len(call.args) > at else None


def on(node):
    return node is not None and not (isinstance(node, ast.Constant)
                                     and not node.value)


def no_encoding(call):
    """-> what kind of text call `call` is when it reads or writes text with
    the machine's code page, else None."""
    f = call.func
    name = f.id if isinstance(f, ast.Name) else getattr(f, "attr", None)
    owner = ast.unparse(f.value) if isinstance(f, ast.Attribute) else ""
    if name == "open" and owner != "os" or name == "fdopen":
        # open(file, mode, buffering, encoding) and os.fdopen(fd, ...) take
        # the file first; a path's own open(mode, buffering, encoding) does not
        first = owner in ("", "io", "os")
        mode = arg(call, "mode", 1 if first else 0)
        if isinstance(mode, ast.Constant) and "b" in str(mode.value):
            return None
        at = 3 if first else 2
        return None if arg(call, "encoding", at) else (owner + "." + name
                                                       ).lstrip(".")
    if name == "read_text":
        return None if arg(call, "encoding", 0) else name
    if name == "write_text":
        return None if arg(call, "encoding", 1) else name
    if name in PROCESS and owner in ("", "subprocess"):
        text = on(arg(call, "text", None)) or on(
            arg(call, "universal_newlines", None)) or arg(
            call, "errors", None) is not None
        return "subprocess." + name if text and not arg(
            call, "encoding", None) else None
    if name == "popen" and owner == "os":
        return "os.popen"
    return None


def test_no_text_call_leaves_the_encoding_to_the_machine():
    """the default is the code page on Windows, cp1252 there, which garbles or
    refuses what a tool or a model said outside it."""
    root = Path(__file__).resolve().parent.parent
    found = []
    for path in sorted((root / "agentweft").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                kind = no_encoding(node)
                if kind:
                    found.append(path.relative_to(root).as_posix() + ":"
                                 + str(node.lineno) + " " + kind)
    assert found == [], "\n".join(found)


def test_a_piped_run_on_an_ascii_locale_prints_utf8():
    import subprocess
    env = dict(os.environ, LC_ALL="C", LANG="C", PYTHONUTF8="0",
               PYTHONCOERCECLOCALE="0")
    env.pop("PYTHONIOENCODING", None)
    out = subprocess.run(
        [sys.executable, "-c", "from agentweft.runner import engine;"
         " engine.console(); print(" + ascii(SAID) + ")"],
        capture_output=True, env=env, cwd=os.getcwd()).stdout
    assert out.replace(b"\r\n", b"\n") == (SAID + "\n").encode("utf-8")


def a_run_printing_to(tmp_path, stdout, *flags, first="",
                      argv=("f", "--force")):
    """start a two-step run on the fake provider in a process of its own,
    its runs in tmp_path/runs. -> the process, its stderr in tmp_path/err."""
    import subprocess

    flow = tmp_path / "flows" / "f"
    flow.mkdir(parents=True)
    (flow / "flow.yaml").write_text(
        "name: f\nsteps:\n  - role: worker\n  - role: closer\n"
        "provider:\n  provider: fake\n  reply: done\n", encoding="utf-8")
    for step in ("worker.md", "closer.md"):
        (flow / step).write_text("do the thing.\n", encoding="utf-8")
    boot = tmp_path / "boot.py"
    boot.write_text(
        "import sys\nfrom pathlib import Path\n"
        "from agentweft.runner import state\n"
        "state.RUNS = Path('runs').resolve()\n"
        "from agentweft.runner.cli import entrypoint\n"
        + first + "sys.exit(entrypoint())\n", encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=os.getcwd())
    env.pop("AGENTWEFT_RUN_ID", None)
    with open(tmp_path / "err", "wb") as err:
        return subprocess.Popen(
            [sys.executable, str(boot)] + list(argv) + list(flags),
            cwd=str(tmp_path), env=env, stdin=subprocess.DEVNULL,
            stdout=stdout, stderr=err)


def went_to_its_end(tmp_path, proc):
    code = proc.wait(timeout=300)
    err = (tmp_path / "err").read_bytes().decode("utf-8", "replace")
    assert "Traceback" not in err and "Exception ignored" not in err, err
    assert code == 0, err
    [made] = (tmp_path / "runs").glob("*/handoff.md")
    assert ": done" in made.read_text(encoding="utf-8").splitlines()[0]


@pytest.mark.parametrize("flags", [
    (), ("--output-format", "json"), ("--output-format", "stream-json")],
    ids=["text", "json", "stream-json"])
def test_a_run_whose_reader_went_away_goes_on_to_its_end(tmp_path, flags):
    import subprocess

    proc = a_run_printing_to(tmp_path, subprocess.PIPE, *flags)
    # what `| head -1` does, before the first line
    proc.stdout.close()
    went_to_its_end(tmp_path, proc)


@pytest.mark.parametrize("code, whole", [
    ("EPIPE", True), ("ECONNRESET", True),
    ("EINVAL", sys.platform == "win32"), ("EAGAIN", False), ("EIO", False),
    ("ENOSPC", False)])
def test_only_a_reader_that_went_away_leaves_the_exit_code_as_it_is(
        monkeypatch, code, whole):
    import errno

    spare = os.open(os.devnull, os.O_WRONLY)

    class Refusing(object):
        def write(self, text):
            raise OSError(getattr(errno, code), "not taken")

        def flush(self):
            pass

        def fileno(self):
            return spare

    said = io.StringIO()
    monkeypatch.setattr(sys, "stdout", engine.Quiet(Refusing()))
    monkeypatch.setattr(sys, "stderr", said)
    try:
        print('{"type": "result"}')
        assert engine.cut_short() is not whole
    finally:
        os.close(spare)
    assert ("not taken" in said.getvalue()
            and "cut short" in said.getvalue()) is not whole


@pytest.mark.skipif(not os.path.exists("/dev/full"),
                    reason="needs a device that is always full")
def test_a_run_whose_log_is_on_a_full_disk_goes_on_to_its_end(tmp_path):
    with open("/dev/full", "wb") as full:
        proc = a_run_printing_to(tmp_path, full)
    went_to_its_end(tmp_path, proc)


@pytest.mark.skipif(not os.path.exists("/dev/full"),
                    reason="needs a device that is always full")
@pytest.mark.parametrize("argv", [["f", "--force", "--output-format", "json"],
                                  ["list", "--json"]], ids=["run", "list"])
def test_an_answer_a_full_disk_cut_short_is_no_success(tmp_path, argv):
    with open("/dev/full", "wb") as full:
        proc = a_run_printing_to(tmp_path, full, argv=argv)
    assert proc.wait(timeout=300) == 1
    err = (tmp_path / "err").read_text(encoding="utf-8")
    assert "Traceback" not in err
    assert "the disk is full" in err.splitlines()[-1]


@pytest.mark.parametrize("flags", [
    ("--output-format", "json"), ("--output-format", "stream-json")],
    ids=["json", "stream-json"])
@pytest.mark.parametrize("closed", ["stdout", "stderr"])
def test_a_run_started_with_a_stream_closed_goes_on_to_its_end(
        tmp_path, closed, flags):
    with open(tmp_path / "out", "wb") as out:
        # python has None for a stream that was closed when it was started
        proc = a_run_printing_to(tmp_path, out, *flags,
                                 first="sys." + closed + " = None\n")
    went_to_its_end(tmp_path, proc)
    said = (tmp_path / "out").read_text(encoding="utf-8")
    assert ('"type": "result"' in said) == (closed == "stderr")
