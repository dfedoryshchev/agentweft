"""a step granted a shell writes files with the write tool, not the shell."""
import importlib
import importlib.util
import inspect
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft import providers
from agentweft.guardrails import boundary
from agentweft.providers import cli_provider
from agentweft.runner import engine, handoff

from conftest import link_folder
from test_grant import claude, flag
from test_trace import a_flow, answer, folders, lines


def check():
    """the module, asserted rather than imported, so its absence is a failed
    test and not an error at collection."""
    found = importlib.util.find_spec("agentweft.guardrails.shellwrite")
    assert found is not None, "there is no shell-write check"
    return importlib.import_module("agentweft.guardrails.shellwrite")


def bash(command, session="s-1", tool="Bash", cwd=None):
    data = {"session_id": session, "hook_event_name": "PreToolUse",
            "tool_name": tool, "tool_input": {"command": command}}
    if cwd:
        data["cwd"] = str(cwd)
    return json.dumps(data)


def hook_of(argv):
    said = json.loads(flag(argv, "--settings"))
    assert "hooks" in said, "no hook handed to the cli"
    [entry] = said["hooks"]["PreToolUse"]
    [hook] = entry["hooks"]
    return entry["matcher"], hook


# the hook itself


def test_a_heredoc_into_a_file_is_refused_naming_write_and_noted(tmp_path):
    sw = check()
    denials = tmp_path / "tool-denials.jsonl"
    code, said = sw.decide([str(denials)],
                           bash("cat > notes.md <<EOF\na\\nb\nEOF\n",
                                cwd=tmp_path))
    assert code == 2
    assert "Write" in said and "Edit" in said
    [line] = [json.loads(l) for l in denials.read_text("utf-8").splitlines()]
    assert line["session"] == "s-1" and line["tool"] == "Bash"
    assert "notes.md" in line["refused"]


@pytest.mark.parametrize("command", [
    "echo x > out.txt",
    "printf 'a' >> calc.py",
    "cat <<'EOF' > calc.py\nimport os\nEOF",
    "echo hi | tee log.txt",
    "cp a.py b.py",
    "mv old.py new.py 2>/dev/null",
    "install -m 644 a b",
    "sed -i 's/a/b/' calc.py",
    "sed -Ei.bak 's/a/b/' calc.py",
    "perl -pi -e 's/a/b/' calc.py",
    "python -c \"open('calc.py', 'w').write('x')\"",
    "python3 -c \"import pathlib; pathlib.Path('a').write_text('x')\"",
    "python - <<EOF\nwith open('calc.py', 'a') as out:\n    out.write('x')\nEOF",
    "cd src && echo x > a.py",
    "FOO=1 echo x &> both.log",
])
def test_the_shells_write_shapes_are_refused(command, tmp_path):
    code, said = check().decide([], bash(command, cwd=tmp_path))
    assert code == 2, command
    assert "Write" in said


@pytest.mark.parametrize("command", [
    "Set-Content -Path calc.py -Value 'x'",
    "'x' | Out-File calc.py",
    "Add-Content calc.py 'x'",
    "[IO.File]::WriteAllText('calc.py', 'x')",
])
def test_powershells_writers_are_refused_too(command, tmp_path):
    code, _ = check().decide([], bash(command, tool="PowerShell",
                                      cwd=tmp_path))
    assert code == 2, command


@pytest.mark.parametrize("command", [
    "echo x > /dev/null",
    "git status 2>&1",
    "python -m pytest -q 2>&1 | tail -5",
    "echo oops >&2",
    "grep -n \">\" calc.py",
    "sed -n '1,5p' calc.py",
    "python -c \"print(open('calc.py').read())\"",
    "cat calc.py | head -3",
    "# a note > not a redirect\ngit diff",
    "ls > $null",
    "perl -Mstrict -e 'print 1'",
])
def test_reading_and_the_sinks_pass(command, tmp_path):
    code, said = check().decide([], bash(command, cwd=tmp_path))
    assert (code, said) == (0, ""), command


PRODUCT_REWRITE = ("python - <<'EOF'\n"
                   "p='pkg/filters.py'\n"
                   "s=open(p,encoding='utf-8').read()\n"
                   "s=s.replace('''a\n''','''b\n''',1)\n"
                   "open(p,'w',encoding='utf-8',newline='\\n').write(s)\n"
                   "EOF\n"
                   "git diff --stat; python -m pytest -q tests 2>&1 | tail -3")


def test_a_python_heredoc_that_rewrites_a_product_file_is_refused(tmp_path):
    code, said = check().decide([], bash(PRODUCT_REWRITE, cwd=tmp_path))
    assert code == 2
    assert "Write tool" in said and "Edit" in said


@pytest.mark.parametrize("temp_is,write_to", [
    ("linked", "real"), ("real", "linked")],
    ids=["temp through a link, write by its real path",
         "temp by its real path, write through the link"])
def test_a_write_into_the_system_temp_is_seen_whichever_way_it_is_spelled(
        tmp_path, monkeypatch, temp_is, write_to):
    real = tmp_path / "private-temp"
    real.mkdir()
    paths = {"real": real,
             "linked": link_folder(tmp_path / "temp", real)}
    monkeypatch.setattr(check().tempfile, "gettempdir",
                        lambda: str(paths[temp_is]))
    tree = tmp_path / "tree"
    tree.mkdir()
    target = str(paths[write_to] / "scratch.txt")
    temps = []
    assert check().is_sink(target, str(tree), temps=temps) is False
    assert temps == [target]


# the recorded shapes, re-cast: a probe script written by a step that writes
# nothing, a hunk cut out of a diff after a pipe, and both streams of a loop
RECORDED = [
    "cat > /tmp/probe_csv.py <<'EOF'\nimport csv\nprint(csv)\nEOF\n"
    "python /tmp/probe_csv.py",
    "cd \"{place}\" && git diff -U0 tests/test_a.py | sed -n '1,8p'"
    " > /tmp/hunk.patch; cat /tmp/hunk.patch",
    "for t in 1 2; do python -m calc --until \"$t\" >/tmp/rv_out"
    " 2>/tmp/rv_err; echo \"exit $?\"; done",
]


@pytest.mark.parametrize("command", RECORDED,
                         ids=["a heredoc probe", "after a pipe", "in a loop"])
def test_a_write_into_the_system_temp_is_refused_naming_the_runs_tmp(
        tmp_path, monkeypatch, command):
    denials, scratch = run_folder(tmp_path, monkeypatch)
    place = tmp_path / "place"
    place.mkdir()
    code, said = check().decide([str(denials)], bash(
        command.format(place=place.as_posix()), cwd=place))
    assert code == 2
    assert "system's temp folder" in said
    assert "`" + scratch.as_posix() + "`" in said
    [line] = [json.loads(l) for l in denials.read_text("utf-8").splitlines()]
    assert line["outside"] is True and line["path"].startswith("/tmp/")
    assert check().refused_outside(denials.parent, ["s-1"]) == [line["path"]]


@pytest.mark.parametrize("command", [
    "echo x > \"$TMPDIR/scratch.txt\"",
    "echo x > $TEMP\\scratch.txt",
    "cp calc.py /tmp/calc.py.orig",
    "echo hi | tee /tmp/seen.txt",
])
def test_every_spelling_of_the_temp_folder_is_a_write(tmp_path, monkeypatch,
                                                     command):
    denials, _ = run_folder(tmp_path, monkeypatch)
    place = tmp_path / "place"
    place.mkdir()
    code, said = check().decide([str(denials)], bash(command, cwd=place))
    assert code == 2, command
    assert "system's temp folder" in said


def test_with_no_run_folder_a_temp_write_is_refused_as_any_write(tmp_path):
    code, said = check().decide([], bash("echo x > /tmp/scratch.txt",
                                         cwd=tmp_path))
    assert code == 2
    assert "Write" in said


@pytest.mark.parametrize("platform, base", [
    ("win32", "system"), ("linux", "/tmp"), ("darwin", "/tmp")])
def test_tmp_is_the_users_temp_folder_on_windows_and_itself_elsewhere(
        tmp_path, monkeypatch, platform, base):
    sw = check()
    monkeypatch.setattr(sw, "PLATFORM", platform)
    monkeypatch.setattr(sw.tempfile, "gettempdir",
                        lambda: str(tmp_path / "system"))
    want = str(tmp_path / "system") if base == "system" else base
    assert sw.temp_named("/tmp/x.txt") == want + "/x.txt"
    assert sw.temp_named("$TMPDIR/x.txt") == str(tmp_path / "system") \
        + "/x.txt"
    assert sw.temp_named("/tmpx/a") is None


def test_a_runs_tmp_under_the_users_temp_folder_takes_bash_tmp_on_windows(
        tmp_path, monkeypatch):
    sw = check()
    monkeypatch.setattr(sw, "PLATFORM", "win32")
    monkeypatch.setattr(sw.tempfile, "gettempdir", lambda: str(tmp_path))
    run = tmp_path / "runs" / "r-1"
    run.mkdir(parents=True)
    place = tmp_path / "place"
    place.mkdir()
    command = "echo x > /tmp/runs/r-1/tmp/notes.txt"
    assert sw.decide([str(run / "tool-denials.jsonl")],
                     bash(command, cwd=place)) == (0, "")


@pytest.mark.parametrize("platform", ["linux", "win32"])
def test_a_place_under_tmp_takes_no_shell_write_into_itself(
        tmp_path, monkeypatch, platform):
    """a place under /tmp was let a write into itself by a `/tmp/...` path:
    the temp name was read before the tree."""
    sw = check()
    monkeypatch.setattr(sw, "PLATFORM", platform)
    monkeypatch.setattr(sw.tempfile, "gettempdir", lambda: str(tmp_path))
    place = tmp_path / "place"
    place.mkdir()
    for target in ("/tmp/place/calc.py", str(place / "calc.py"),
                   str(place).replace("/", "\\") + "\\calc.py"):
        code, said = sw.decide([], bash("echo x > " + target.replace(
            "\\", "\\\\"), cwd=place))
        assert code == 2, target


def test_a_write_into_the_runs_tmp_by_a_non_ascii_path_passes(tmp_path,
                                                             monkeypatch):
    elsewhere = str(tmp_path / "system-temp")
    monkeypatch.setattr(check().tempfile, "gettempdir", lambda: elsewhere)
    run = tmp_path / ("runs-" + chr(0xE9)) / "r-1"
    run.mkdir(parents=True)
    place = tmp_path / "place"
    place.mkdir()
    command = "echo x > \"" + (run / "tmp" / ("notes-" + chr(0xE9)
                                             + ".txt")).as_posix() + "\""
    assert check().decide([str(run / "tool-denials.jsonl")],
                          bash(command, cwd=place)) == (0, "")


def test_a_tree_inside_a_linked_temp_is_still_the_tree(tmp_path,
                                                        monkeypatch):
    real = tmp_path / "private-temp"
    (real / "tree").mkdir(parents=True)
    linked = link_folder(tmp_path / "temp", real)
    monkeypatch.setattr(check().tempfile, "gettempdir", lambda: str(linked))
    for cwd in (linked / "tree", real / "tree"):
        assert check().is_sink("calc.py", str(cwd)) is False, cwd


def run_folder(tmp_path, monkeypatch):
    """-> (the denials file, the run's tmp), with the system's temp folder
    somewhere else, so only the run's tmp can let a write through."""
    elsewhere = str(tmp_path / "system-temp")
    monkeypatch.setattr(check().tempfile, "gettempdir", lambda: elsewhere)
    run = tmp_path / "runs" / "r-1"
    run.mkdir(parents=True)
    return run / "tool-denials.jsonl", run / "tmp"


@pytest.mark.parametrize("shape", [
    "cat > {0}/notes.txt <<'EOF'\na\nEOF",
    "printf 'x' >> {0}/out.log",
    "echo hi | tee {0}/seen.txt",
    "cp calc.py {0}/calc.py.orig",
])
def test_a_write_into_the_runs_own_tmp_passes(tmp_path, monkeypatch, shape):
    denials, scratch = run_folder(tmp_path, monkeypatch)
    place = tmp_path / "place"
    place.mkdir()
    command = shape.format(scratch.as_posix())
    assert check().decide([str(denials)], bash(command, cwd=place)) \
        == (0, ""), command


def test_a_climb_out_of_the_runs_tmp_is_refused(tmp_path, monkeypatch):
    denials, scratch = run_folder(tmp_path, monkeypatch)
    place = tmp_path / "place"
    place.mkdir()
    command = "echo x > " + scratch.as_posix() + "/../../calc.py"
    assert check().decide([str(denials)], bash(command, cwd=place))[0] == 2


@pytest.mark.parametrize("command", [
    "python -m pytest -q",
    "git commit -m 'add the option'",
    "git add pkg/a.py tests/test_a.py && git commit -m x",
    "cat pkg/a.py | grep -n def",
])
def test_the_work_a_step_runs_passes(command, tmp_path, monkeypatch):
    denials, _ = run_folder(tmp_path, monkeypatch)
    assert check().decide([str(denials)], bash(command, cwd=tmp_path)) \
        == (0, ""), command


def test_a_temp_path_that_climbs_back_out_is_refused(tmp_path):
    code, _ = check().decide([], bash("echo x > /tmp/../calc.py",
                                      cwd=tmp_path))
    assert code == 2


def test_an_append_to_a_tracked_file_is_refused_and_the_file_is_unchanged(
        tmp_path):
    kept = tmp_path / "calc.py"
    kept.write_bytes(b"def add(a, b):\n    return a + b\n")
    before = kept.read_bytes()
    code, _ = check().decide([], bash("echo '# more' >> calc.py",
                                      cwd=tmp_path))
    assert code == 2
    assert kept.read_bytes() == before


def test_input_it_cannot_read_is_refused_not_let_through():
    sw = check()
    assert sw.decide([], "this is not json")[0] == 2
    assert sw.decide([], json.dumps({"tool_name": "Bash",
                                     "tool_input": {}}))[0] == 2
    assert sw.decide([], bash("echo 'unclosed"))[0] == 2


def test_an_error_inside_the_check_refuses_the_call(monkeypatch):
    sw = check()

    def broken(command, cwd=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(sw, "writes", broken)
    code, said = sw.decide([], bash("ls"))
    assert code == 2 and "Write" in said


CALLS = json.loads((Path(__file__).parent / "shell_calls.json").read_text(
    encoding="utf-8").replace("SECTION SIGN", "\xa7"))


def lines_of(denials):
    if not denials.is_file():
        return []
    return [json.loads(l) for l in denials.read_text("utf-8").splitlines()]


@pytest.mark.parametrize("call", CALLS["read"], ids=lambda c: c["what"])
def test_a_recorded_command_the_shell_runs_and_that_writes_nothing_passes(
        call, tmp_path):
    denials = tmp_path / "tool-denials.jsonl"
    got = check().decide([str(denials)], bash(call["command"], cwd=tmp_path))
    assert got == (0, ""), call["what"]
    assert lines_of(denials) == []


@pytest.mark.parametrize("call", CALLS["refused"], ids=lambda c: c["what"])
def test_a_recorded_shell_write_stays_refused_and_noted(call, tmp_path):
    denials = tmp_path / "tool-denials.jsonl"
    code, said = check().decide([str(denials)],
                                bash(call["command"], cwd=tmp_path))
    assert code == 2, call["what"]
    assert "Write tool" in said
    [line] = lines_of(denials)
    assert line["refused"] and "unread" not in line


@pytest.mark.parametrize("command", [
    "echo \"$(cat > notes.txt)\"",
    "x=$(echo hi > out.txt)",
    "echo `tee log.txt < a`",
    "printf '%s' \"a\\\"b\" > calc.py",
    "echo $'it\\'s' > calc.py",
    "echo x > work\\out.txt",
])
def test_a_write_inside_a_substitution_or_after_an_escaped_quote_is_seen(
        command, tmp_path):
    code, said = check().decide([], bash(command, cwd=tmp_path))
    assert code == 2, command
    assert "Write tool" in said


@pytest.mark.parametrize("command", [
    "echo \"a \\\"quoted\\\" word\" | grep -c quoted",
    "echo \"$(git rev-parse HEAD)\" \"`date`\"",
    "printf %s $'tab\\there' | od -c",
    "type notes\\a.txt",
    "echo \"caf\xe9 \\\"x\\\"\" | head -1",
])
def test_quotes_escapes_and_substitutions_that_write_nothing_pass(command,
                                                                  tmp_path):
    assert check().decide([], bash(command, cwd=tmp_path)) == (0, ""), command


@pytest.mark.parametrize("command", [
    "echo a;>out.txt",
    "(echo a)>out.txt",
    "(cd sub && echo x)>out.txt",
    "true&&>out.txt",
    "echo a|>out.txt",
    "echo \"<<EOF\"\necho hi > out.txt",
    "echo '<<EOF'\necho hi > out.txt",
    "echo $((x<<y))\necho hi > out.txt",
    "bash -c 'echo a > out.txt'",
    "sh -c \"echo a > out.txt\"",
    "bash -lc 'cd sub && tee log.txt < a'",
    "zsh -c 'sed -i s/a/b/ calc.py'",
    "bash <<'EOF'\necho a > out.txt\nEOF",
    "sh -c 'echo \"$(cat > notes.txt)\"'",
])
def test_a_write_behind_joined_operators_a_quoted_marker_or_a_shell_c_is_seen(
        command, tmp_path):
    code, said = check().decide([], bash(command, cwd=tmp_path))
    assert code == 2, command
    assert "Write tool" in said


@pytest.mark.parametrize("command", [
    "echo a; ls -la",
    "(cd sub && ls)|head -3",
    "echo \"<<EOF\" | grep -c EOF",
    "bash -c 'git status 2>&1 | head -3'",
    "sh -c \"echo a > /dev/null\"",
    "bash -c 'python -m pytest -q'",
    "echo $(( 3 > 2 ))",
    "test $(( a << 2 )) -gt 3 && echo ok",
])
def test_joined_operators_quoted_markers_and_shell_c_that_write_nothing_pass(
        command, tmp_path):
    assert check().decide([], bash(command, cwd=tmp_path)) == (0, ""), command


@pytest.mark.parametrize("command", [
    "echo $(( $(>out.txt) 1 ))",
    "echo \"$(( $(>out.txt) 1 ))\"",
    "echo $(( `>out.txt` 1 ))",
    "x=$(( $(tee out.txt <<<y) + 0 ))",
])
def test_a_write_in_a_substitution_inside_an_arithmetic_is_seen(command,
                                                                tmp_path):
    code, said = check().decide([], bash(command, cwd=tmp_path))
    assert code == 2, command
    assert "Write tool" in said


@pytest.mark.parametrize("command", [
    "echo $(( $(wc -l < in.txt) + 1 ))",
    "echo \"$(( $(date +%s) > 5 ))\"",
])
def test_a_substitution_inside_an_arithmetic_that_writes_nothing_passes(
        command, tmp_path):
    assert check().decide([], bash(command, cwd=tmp_path)) == (0, ""), command


def test_a_call_the_check_cannot_read_is_noted_as_unread(tmp_path):
    sw = check()
    denials = tmp_path / sw.FILE
    code, said = sw.decide([str(denials)], bash("echo 'unclosed",
                                                session="s-9"))
    assert code == 2 and "could not read" in said
    code, _ = sw.decide([str(denials)], "this is not json")
    assert code == 2
    first, second = lines_of(denials)
    assert first["session"] == "s-9" and first["unread"] == "ValueError"
    assert first["command"] == "echo 'unclosed" and not first["refused"]
    assert second["session"] is None and second["unread"] == "JSONDecodeError"
    assert sw.denied(tmp_path, {"s-9"}) == 1


def test_an_unreadable_call_with_no_denials_file_is_still_refused():
    assert check().decide([], bash("echo 'unclosed"))[0] == 2


def test_another_tool_is_not_its_business():
    code, _ = check().decide([], json.dumps({"tool_name": "Edit",
                                             "tool_input": {}}))
    assert code == 0


def test_the_script_refuses_by_exit_code_when_run_as_the_cli_runs_it(
        tmp_path):
    sw = check()
    denials = tmp_path / "tool-denials.jsonl"
    r = subprocess.run([sys.executable, "-I", sw.__file__, str(denials)],
                       input=bash("echo x > a.txt", cwd=tmp_path),
                       capture_output=True, encoding="utf-8", timeout=60)
    assert r.returncode == 2
    assert "Write tool" in r.stderr
    assert denials.is_file()
    ok = subprocess.run([sys.executable, "-I", sw.__file__, str(denials)],
                        input=bash("git status", cwd=tmp_path),
                        capture_output=True, encoding="utf-8", timeout=60)
    assert ok.returncode == 0 and ok.stderr == ""


# what the cli is handed


def test_a_step_granted_a_shell_gets_the_hook_in_its_settings(fake_cli):
    cli_ = fake_cli(answer("ok\n"))
    p = claude(grant=["read", "shell"])
    p.denials = Path("runs/r-1/tool-denials.jsonl")
    p.ask("run it")
    argv = cli_.calls[0]["argv"]
    matcher, hook = hook_of(argv)
    assert matcher == "Bash|PowerShell"
    assert hook["type"] == "command"
    assert hook["command"] == Path(sys.executable).as_posix()
    assert hook["args"][0] == "-I"
    assert hook["args"][1].endswith("guardrails/shellwrite.py")
    assert hook["args"][2] == "runs/r-1/tool-denials.jsonl"
    # the attribution stays off alongside it
    assert json.loads(flag(argv, "--settings"))["attribution"]["commit"] == ""


def test_the_hook_reaches_the_write_or_edit_tool_only_with_a_kept_file(
        fake_cli, tmp_path):
    cli_ = fake_cli(answer("ok\n"))
    claude(grant=["read", "edit", "write", "shell"]).ask("x")
    matcher, hook = hook_of(cli_.calls[0]["argv"])
    for tool in ("Edit", "Write", "NotebookEdit"):
        assert tool not in matcher.split("|")
    placed = claude(grant=["read", "edit", "write", "shell"])
    placed.where = tmp_path
    placed.ask("x")
    matcher, hook = hook_of(cli_.calls[1]["argv"])
    assert matcher.split("|")[:2] == ["Bash", "PowerShell"]
    for tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        assert tool in matcher.split("|")
    assert "--keep" in hook["args"]


def test_a_step_granted_nothing_in_a_place_gets_the_shell_hook(fake_cli,
                                                                tmp_path):
    cli_ = fake_cli(answer("ok\n"))
    p = claude()
    p.where = tmp_path
    p.ask("x")
    matcher, _ = hook_of(cli_.calls[0]["argv"])
    assert matcher.split("|")[:2] == ["Bash", "PowerShell"]
    assert p.refuses_shell_writes()


def test_a_run_that_opts_into_the_trailer_still_gets_the_hook(fake_cli):
    cli_ = fake_cli(answer("ok\n"))
    claude(grant=["shell"], co_author=True).ask("x")
    assert "--settings" in cli_.calls[0]["argv"]
    said = json.loads(flag(cli_.calls[0]["argv"], "--settings"))
    assert "attribution" not in said and "hooks" in said


def test_a_step_without_a_shell_gets_no_shell_hook(fake_cli, tmp_path):
    cli_ = fake_cli(answer("ok\n"))
    claude(grant=["read", "edit"]).ask("x")
    claude(grant=["read"]).ask("x")
    claude().ask("x")
    for call in cli_.calls:
        assert "hooks" not in json.loads(flag(call["argv"], "--settings"))
    placed = claude(grant=["read", "edit"])
    placed.where = tmp_path
    placed.ask("x")
    matcher, _ = hook_of(cli_.calls[-1]["argv"])
    assert "Bash" not in matcher.split("|")


def test_the_record_says_whether_shell_writes_were_refused(fake_cli):
    fake_cli(answer("ok\n"))
    assert claude(grant=["read", "shell"]).granted().get("shell_writes") \
        == "refused"
    assert claude(grant=["read"]).granted().get("shell_writes", "unsaid") \
        is None
    other = providers.build({"provider": "cli", "command": "echo"},
                            grant=["shell"])
    assert other.granted().get("shell_writes") == "not enforced"
    assert "--settings" not in other.argv("x")[0]


# the prompt


def test_the_prompt_says_shell_writes_are_refused_when_they_are():
    assert "shell_writes" in inspect.signature(boundary.as_prompt).parameters
    said = boundary.as_prompt(["read", "shell", "edit"], shell_writes="refused")
    assert "refused" in said and "Edit" in said
    loose = boundary.as_prompt(["read", "shell"], shell_writes="not enforced")
    assert "refused" not in loose


def test_a_step_that_writes_is_told_the_write_tools_escape_trap():
    said = boundary.as_prompt(["read", "write"])
    assert "U+2028" in said
    assert "U+2028" not in boundary.as_prompt(["read", "shell"])


# a run


def refusing(cli_, monkeypatch, session):
    """every claude call with the hook refuses one write, as the cli would
    when the model tries one."""
    real = cli_provider.call

    def call(argv, **kw):
        if "--settings" in argv:
            said = json.loads(flag(argv, "--settings"))
            if "hooks" in said:
                path = said["hooks"]["PreToolUse"][0]["hooks"][0]["args"][2]
                with open(path, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"session": session,
                                        "refused": "echo x > a"}) + "\n")
        return real(argv, **kw)

    monkeypatch.setattr(cli_provider, "call", call)


def test_a_run_counts_the_refused_writes_on_the_steps_line(
        tmp_path, monkeypatch, fake_cli):
    a_flow(tmp_path, monkeypatch, "shelled",
           ["worker\ntools: [read, shell]", "reviewer"])
    cli_ = fake_cli(answer("did it\n", session="s-1"),
                    answer("VERDICT: ok\n\nfine\n", session="s-2"))
    refusing(cli_, monkeypatch, "s-1")
    engine.main()
    [folder] = folders(tmp_path)
    first, second = lines(folder)
    assert first.get("shell_writes_denied") == 1
    assert second.get("shell_writes_denied", "unsaid") == 0
    _, hook = hook_of(cli_.calls[0]["argv"])
    assert Path(hook["args"][2]) == folder / "tool-denials.jsonl"


def test_a_step_granted_nothing_has_its_refused_writes_counted(
        tmp_path, monkeypatch, fake_cli):
    a_flow(tmp_path, monkeypatch, "open", ["worker"])
    cli_ = fake_cli(answer("did it\n", session="s-1"))
    refusing(cli_, monkeypatch, "s-1")
    engine.main()
    [line] = lines(folders(tmp_path)[0])
    assert line["grant"] is None
    assert line.get("shell_writes_denied") == 1


def test_a_step_that_writes_nothing_and_names_no_tools_gets_the_shell_hook(
        tmp_path, monkeypatch, fake_cli):
    """a `writes: none` step with no `tools:` line has every tool, so its
    shell calls are read like any other step's."""
    a_flow(tmp_path, monkeypatch, "looking", ["planner\nwrites: none"])
    cli_ = fake_cli(answer("looked\n", session="s-1"))
    refusing(cli_, monkeypatch, "s-1")
    engine.main()
    matcher, hook = hook_of(cli_.calls[0]["argv"])
    assert matcher.split("|")[:2] == ["Bash", "PowerShell"]
    assert hook["args"][1].endswith("guardrails/shellwrite.py")
    [line] = lines(folders(tmp_path)[0])
    assert line["grant"] is None
    assert line.get("shell_writes_denied") == 1


def test_a_step_granted_by_what_it_writes_still_has_its_refused_writes_counted(
        tmp_path, monkeypatch, fake_cli):
    a_flow(tmp_path, monkeypatch, "working", ["worker\nwrites: product"],
           args=("--skip-tests", "the step only writes"))
    cli_ = fake_cli(answer("did it\n", session="s-1"))
    refusing(cli_, monkeypatch, "s-1")
    engine.main()
    [line] = lines(folders(tmp_path)[0])
    assert line["grant"]["tools"] == ["read", "grep", "write", "edit",
                                      "shell"]
    assert line["grant"]["shell_writes"] == "refused"
    assert line.get("shell_writes_denied") == 1


def transcript(home, session, said):
    d = home / "a-project"
    d.mkdir(parents=True, exist_ok=True)
    rows = [{"type": "user", "message": {"role": "user", "content": "go"}}]
    for n, text in enumerate(said):
        rows.append({"type": "assistant", "sessionId": session,
                     "message": {"id": "m-" + str(n), "role": "assistant",
                                 "content": [{"type": "text", "text": text}]}})
    (d / (session + ".jsonl")).write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


def test_a_run_counts_the_shell_traps_the_step_recovered_from(
        tmp_path, monkeypatch, fake_cli):
    home = tmp_path / "projects"
    transcript(home, "s-1", [
        "The heredoc turned the \\n escapes into real newlines; rewriting.",
        "sed didn't match anything, the file still has the old line.",
        "The python script flipped the file to CRLF line endings.",
        "All tests pass now.",
    ])
    monkeypatch.setattr(handoff, "PROJECTS", str(home))
    a_flow(tmp_path, monkeypatch, "trapped",
           ["worker\ntools: [read, shell]", "reviewer"])
    fake_cli(answer("did it\n", session="s-1"),
             answer("VERDICT: ok\n\nfine\n", session="s-2"))
    engine.main()
    first, second = lines(folders(tmp_path)[0])
    assert first.get("shell_trap_recoveries") == 3
    assert second.get("shell_trap_recoveries", "unsaid") is None


@pytest.mark.parametrize("command", [
    "[[ 2 > 1 ]] && echo ok",
    "if [[ $a > $b ]]; then echo y; fi",
    "while [[ x > y ]]; do break; done"])
def test_a_comparison_inside_double_brackets_writes_nothing(tmp_path,
                                                            command):
    from agentweft.guardrails import shellwrite

    assert shellwrite.writes(command, str(tmp_path)) == ""


@pytest.mark.parametrize("command", [
    "sh -c '[[ 2 > kept ]]'",
    "dash -c 'if [[ a > kept ]]; then echo y; fi'",
    "sh <<'E'" + chr(10) + "[[ a > kept ]]" + chr(10) + "E"])
def test_double_brackets_handed_to_a_plain_sh_still_write(tmp_path, command):
    from agentweft.guardrails import shellwrite

    assert "> kept" in shellwrite.writes(command, str(tmp_path))
    assert shellwrite.writes(command.replace("dash", "sh").replace(
        "sh", "bash", 1), str(tmp_path)) == ""


@pytest.mark.parametrize("command", [
    "[[ 2 > 1 ]] > kept", "echo [[ 2 > kept ]]", "[[ a ]] && echo b > kept"])
def test_a_redirect_beside_double_brackets_still_writes(tmp_path, command):
    from agentweft.guardrails import shellwrite

    assert "> kept" in shellwrite.writes(command, str(tmp_path))


def copied(command):
    """-> how many items `segments` puts into lists it makes anew while it
    reads `command`: a list that grows in place is counted once."""
    segments = check().segments
    seen, count, before = {}, [0], sys.gettrace()

    def trace(frame, event, _):
        if frame.f_code is not segments.__code__:
            return None
        for name, value in frame.f_locals.items():
            if isinstance(value, list) and \
                    seen.get((id(frame), name)) is not value:
                seen[(id(frame), name)] = value
                count[0] += len(value)
        return trace

    sys.settrace(trace)
    try:
        segments(command)
    finally:
        sys.settrace(before)
    return count[0]


def test_twice_the_substitutions_are_twice_the_work_to_read():
    once, twice = ("echo" + " $(true) `true`" * n for n in (40, 80))
    assert copied(twice) < 3 * copied(once)


@pytest.mark.parametrize("command", [
    "(( x > 3 )) && echo ok", "x=5; (( x > 3 )) || echo small",
    "if (( $x > 3 )); then echo big; fi",
    "for ((i=0; 3>i; i++)); do echo $i; done",
    "while ! (( n >> 2 )); do n=$((n+1)); done",
    "(( $(wc -l < in.txt) > 5 )) && echo long"])
def test_a_comparison_in_double_parentheses_writes_nothing(command,
                                                           tmp_path):
    assert check().writes(command, str(tmp_path)) == ""
    assert check().writes("bash -c '" + command + "'", str(tmp_path)) == ""


@pytest.mark.parametrize("command", [
    "((echo hi > out.txt); cat out.txt)", "( (echo hi > out.txt) )",
    "((echo hi) > out.txt)", "(( $(echo 1 > out.txt) > 3 ))",
    "(( x > 3 )) > out.txt", "(( x > 3 )) && echo hi > out.txt",
    "for f in a; do ((x > 3)); echo $f > out.txt; done",
    "sh -c '(( x > 3 ))'", "dash -c '((x > 3)) && echo ok'"])
def test_a_write_in_or_beside_double_parentheses_is_still_one(command,
                                                              tmp_path):
    assert check().writes(command, str(tmp_path))


@pytest.mark.parametrize("command", [
    "((echo a; ls) # don't mind\n)", "((", "(" * 3000 + "a" + ")" * 3000,
    "((ls))", "(((a+b) - 3)) && ls"])
def test_double_parentheses_that_pass_unread_still_pass(command, tmp_path):
    assert check().writes(command, str(tmp_path)) == ""


def test_double_parentheses_are_no_comparison_to_powershell(tmp_path):
    for tool, code in (("PowerShell", 2), ("Bash", 0)):
        got = check().decide([], bash("((x > out.txt))", tool=tool,
                                      cwd=tmp_path))
        assert got[0] == code, tool


@pytest.mark.parametrize("code", [
    "print(open('app.py').read())", "print(open(r'web/index.html').read())",
    "import json; print(json.load(open('api.json'))['a'])",
    "open(p, encoding='ascii').read()", "fit(xs, mode='exact')",
    "import os; print(os.read(os.open('app.py', os.O_RDONLY), 9))",
    "x = dict(mode='max')", "open('tax.csv', 'rb').read()"])
def test_python_that_reads_a_file_named_like_a_mode_writes_nothing(
        code, tmp_path):
    for command in ('python -c "' + code + '"',
                    "python3 - <<'EOF'\n" + code + "\nEOF"):
        assert check().writes(command, str(tmp_path)) == "", command


@pytest.mark.parametrize("code", [
    "open('app.py', 'w')", "open(p, 'wb+')", "open(p, 'at')", "open(p, 'x')",
    "Path('a').open('w')", "open(p, mode='a')",
    "os.open('a.txt', os.O_WRONLY | os.O_CREAT)", "os.open(f(p), O_RDWR)",
    "os.open(p, os.O_APPEND)",
    "tarfile.open('x.tgz', 'w:gz')", "tarfile.open(p, mode='x:bz2')",
    "open(p, 'w' if new else 'a')", "gzip.open(f(p), 'rwb')",
    "h5py.File(p, mode='w-')", "zarr.open(p, 'w-')", "gzip.open(p, 'w9')"])
def test_python_that_opens_a_file_to_write_is_still_seen(code, tmp_path):
    for command in ('python -c "' + code + '"',
                    'python -c "' + code.replace("'", '\\"') + '"',
                    "python -c '" + code.replace("'", '"') + "'",
                    "python -c $'" + code.replace("'", "\\'") + "'",
                    "python3 - <<'EOF'\n" + code + "\nEOF"):
        assert check().writes(command, str(tmp_path)), command


@pytest.mark.parametrize("code", ["f(p, mode = 'wt')",
                                  "df.write.csv(p, mode='overwrite')",
                                  "table.save(p, mode='write')"])
def test_a_mode_to_write_in_handed_to_another_call_is_still_seen(code,
                                                                 tmp_path):
    assert check().writes('python -c "' + code + '"', str(tmp_path))
