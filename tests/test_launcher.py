"""how the claude-cli adapter starts its program (`providers/launcher.py`):
one resolved file for every start, and every argument arriving as built."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agentweft import providers
from agentweft.providers import cli_provider, connectors, launcher

WINDOWS = os.name == "nt"
only_windows = pytest.mark.skipif(not WINDOWS, reason="a shim is Windows'")

ECHO = ("import json, sys\n"
        "data = sys.stdin.buffer.read()\n"
        "sys.stdout.write(json.dumps({'argv': sys.argv[1:],"
        " 'stdin': data.decode('utf-8')}))\n")


@pytest.fixture
def real_path(monkeypatch):
    """the launcher's own PATH search, in place of the suite's stand-in."""
    monkeypatch.setattr(launcher, "search", launcher.on_path)


def executable(folder, name="claude"):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (name + (".exe" if WINDOWS else ""))
    path.write_bytes(b"")
    if not WINDOWS:
        path.chmod(0o755)
    return path


def shim(folder, name="claude", body="@echo off\r\n"):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (name + ".cmd")
    path.write_text(body, encoding="ascii")
    return path


def place_in(tmp_path):
    out = tmp_path / "place"
    out.mkdir(exist_ok=True)
    return out


def answer(text="done\n"):
    return (0, json.dumps({"result": text, "is_error": False, "num_turns": 1,
                           "usage": {"output_tokens": 1}}).encode("utf-8"),
            b"")


def test_the_file_judged_is_the_file_every_call_starts(tmp_path, monkeypatch,
                                                       fake_cli, real_path):
    if WINDOWS:
        shim(tmp_path / "first")
    exe = executable(tmp_path / "later")
    monkeypatch.setenv("PATH", os.pathsep.join(
        [str(tmp_path / "first"), str(tmp_path / "later")]))
    cli = fake_cli(answer())
    p = providers.build("claude-sub", where=place_in(tmp_path), grant=["read"])
    assert p.refuses() == "" and p.ask("go", timeout=5)
    started = str(exe.resolve())
    assert p.command_path == started
    assert cli.calls[0]["argv"][0] == started
    assert cli.asides and {a[0] for a in cli.asides} == {started}


def test_a_step_on_no_connector_starts_the_resolved_file_too(
        tmp_path, monkeypatch, fake_cli, real_path):
    exe = executable(tmp_path / "bin")
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    cli = fake_cli(answer())
    p = providers.build({"provider": "cli", "command": "claude"},
                        where=place_in(tmp_path))
    assert p.ask("go", timeout=5)
    assert cli.calls[0]["argv"][0] == str(exe.resolve())


def test_a_folder_with_a_space_and_a_non_ascii_name_is_found(
        tmp_path, monkeypatch, fake_cli, real_path):
    exe = executable(tmp_path / "a b" / ("caf" + chr(0xE9)))
    monkeypatch.setenv("PATH", str(exe.parent))
    cli = fake_cli(answer())
    p = providers.build("claude-sub", where=place_in(tmp_path))
    assert p.ask("go", timeout=5)
    assert cli.calls[0]["argv"][0] == p.command_path == str(exe.resolve())


@pytest.mark.skipif(WINDOWS, reason="a link to a file needs a privilege")
def test_a_linked_program_is_started_and_named_by_its_target(
        tmp_path, monkeypatch, fake_cli, real_path):
    target = executable(tmp_path / "real")
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "claude").symlink_to(target)
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    cli = fake_cli(answer())
    p = providers.build("claude-sub", where=place_in(tmp_path))
    assert p.ask("go", timeout=5)
    assert cli.calls[0]["argv"][0] == p.command_path == str(target.resolve())


def test_nothing_on_path_is_said_before_any_call(tmp_path, monkeypatch,
                                                 fake_cli, real_path):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    cli = fake_cli(answer())
    reply = providers.build("claude-sub", where=place_in(tmp_path)).ask("go", timeout=5)
    assert not reply and "claude is not on PATH" in reply.detail
    assert cli.calls == []
    ok, said = providers.build("claude-sub").check()
    assert not ok and "claude is not on PATH" in said


def test_the_path_search_takes_folders_in_order(tmp_path):
    one = executable(tmp_path / "one")
    executable(tmp_path / "two")
    path = os.pathsep.join([str(tmp_path / "none"), str(tmp_path / "one"),
                            str(tmp_path / "two")])
    assert launcher.on_path("claude", path) == str(one)


@pytest.mark.skipif(WINDOWS, reason="Windows has no execute bit")
def test_a_file_that_cannot_run_is_not_found(tmp_path):
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "claude").write_bytes(b"")
    (tmp_path / "bin" / "claude").chmod(0o644)
    assert launcher.on_path("claude", str(tmp_path / "bin")) is None


def test_an_executable_later_on_path_wins_over_a_shim_first(tmp_path):
    shim(tmp_path / "first")
    (tmp_path / "later").mkdir()
    exe = tmp_path / "later" / "claude.exe"
    exe.write_bytes(b"")
    path = os.pathsep.join([str(tmp_path / "first"), str(tmp_path / "later")])
    assert launcher.on_path("claude", path, windows=True) == str(exe)


def test_a_shim_alone_is_found_and_a_powershell_script_last(tmp_path):
    found = shim(tmp_path / "a")
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "claude.ps1").write_text("", encoding="ascii")
    path = os.pathsep.join([str(tmp_path / "b"), str(tmp_path / "a")])
    assert launcher.on_path("claude", path, windows=True) == str(found)
    assert launcher.on_path("claude", str(tmp_path / "b"), windows=True) == \
        str(tmp_path / "b" / "claude.ps1")


def test_a_powershell_script_is_refused_with_the_fix(tmp_path, fake_cli):
    script = tmp_path / "claude.ps1"
    script.write_text("", encoding="ascii")
    with pytest.raises(launcher.Unlaunchable) as e:
        launcher.plan(str(script))
    assert "PowerShell" in str(e.value) and "binary:" in str(e.value)
    cli = fake_cli(answer())
    reply = providers.build({"provider": "cli", "command": str(script)},
                            where=place_in(tmp_path)).ask("go", timeout=5)
    assert not reply and "binary:" in reply.detail and cli.calls == []


@only_windows
def test_a_shim_alone_starts_through_cmd_with_the_settings_as_a_file(
        tmp_path, monkeypatch, fake_cli, real_path):
    found = shim(tmp_path / "bin")
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    cli = fake_cli(answer())
    p = providers.build("claude-sub", where=place_in(tmp_path), grant=["read"])
    assert p.ask("go", timeout=5)
    argv = cli.calls[0]["argv"]
    assert argv[0] == str(found.resolve())
    said = argv[argv.index("--settings") + 1]
    assert not said.startswith("{")
    assert all(launcher.cmd_safe(a) for a in argv[1:])
    assert not Path(said).exists()


@only_windows
def test_an_argument_a_shim_would_change_is_refused_with_its_class(
        tmp_path, monkeypatch, fake_cli, real_path):
    shim(tmp_path / "bin")
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    cli = fake_cli(answer())
    p = providers.build({"provider": "cli", "command": "claude",
                         "model": "m-%PATH%"}, where=place_in(tmp_path))
    reply = p.ask("go", timeout=5)
    assert not reply and cli.calls == []
    assert "a percent sign" in reply.detail and "binary:" in reply.detail


def test_binary_on_the_connector_is_the_file_started(tmp_path, monkeypatch,
                                                     fake_cli):
    import yaml

    exe = executable(tmp_path / "opt")
    path = tmp_path / "connectors.yml"
    path.write_text(yaml.safe_dump({"version": 1, "connectors": {
        "mine": {"adapter": "claude-cli", "endpoint": {"kind": "anthropic"},
                 "auth": {"kind": "login"}, "binary": str(exe)},
        "claude-sub": {"binary": str(exe)}}}), encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))
    cli = fake_cli(answer(), answer())
    for name in ("mine", "claude-sub"):
        p = providers.build(name, where=place_in(tmp_path))
        assert p.ask("go", timeout=5)
        assert p.command_path == str(exe.resolve())
    assert [c["argv"][0] for c in cli.calls] == [str(exe.resolve())] * 2


@pytest.mark.parametrize("block,said", [
    ({"adapter": "claude-cli", "endpoint": {"kind": "anthropic"},
      "auth": {"kind": "login"}, "binary": "claude.exe"},
     "binary: should be a full path"),
    ({"adapter": "anthropic-messages", "endpoint": {"kind": "anthropic"},
      "auth": {"kind": "none"}, "binary": "/opt/claude"},
     "binary: belongs to claude-cli"),
    ({"adapter": "stub", "auth": {"kind": "none"}, "binary": "/opt/claude"},
     "binary: belongs to claude-cli"),
])
def test_binary_is_a_full_path_on_a_claude_cli_connector(block, said):
    assert any(said in c for c in connectors.check_connector("k", block))


def test_binary_on_the_stub_built_in_is_refused():
    assert any("binary: belongs to claude-cli" in c for c in
               connectors.check_connector("stub", {"binary": "/opt/claude"}))


def test_binary_is_not_a_key_of_an_inline_block():
    with pytest.raises(ValueError) as e:
        providers.build({"provider": "cli", "binary": "/opt/claude"})
    assert "binary: is declared only on a connector" in str(e.value)


# what a step's arguments can hold: a flag, a tool list, a path with a space
# or a non-ASCII folder, and what cmd would read again
HOSTILE = ["--settings", "Read,Glob,Grep", "mcp__*", "top\\Program Files\\a b",
           "caf\u00e9-\u0434\u0430", "%PATH%", "a&b", "a^b", 'a"b', "a|b",
           "a<b>c", "a!b", "a\nb", "", "trailing\\", '{"a":"b c"}']
STDIN = "the prompt %PATH% & caf\u00e9\n"


def echo_script(tmp_path):
    path = tmp_path / "echo.py"
    path.write_text(ECHO, encoding="utf-8")
    return path


def stub_shim(tmp_path):
    return shim(tmp_path, "stub", '@echo off\r\n"' + sys.executable + '" "'
                + str(echo_script(tmp_path)) + '" %*\r\n')


def round_trip(argv, stdin):
    r = subprocess.run(argv, input=stdin.encode("utf-8"),
                       capture_output=True, timeout=60)
    try:
        return json.loads(r.stdout.decode("utf-8"))
    except ValueError:
        return {"argv": None, "stdin": None}


def test_a_direct_start_hands_every_argument_over_as_built(tmp_path):
    echo = echo_script(tmp_path)
    plan = launcher.plan(sys.executable)
    assert plan.how == launcher.DIRECT
    got = round_trip(launcher.argv_of(plan, [str(echo)] + HOSTILE), STDIN)
    assert got == {"argv": HOSTILE, "stdin": STDIN}


@only_windows
@pytest.mark.parametrize("arg", HOSTILE + [
    "plain", "top/x/y.z:1", "a=b+c@d", "a b", "a(b)c", "a;b", "a[b]{c}",
    "#$~`", "a?b", "a'b", "50%", "a\tb"])
def test_cmd_safe_admits_only_what_a_shim_hands_over_as_built(tmp_path, arg):
    plan = launcher.plan(str(stub_shim(tmp_path)))
    assert plan.how == launcher.CMD
    if launcher.cmd_safe(arg):
        got = round_trip(launcher.argv_of(plan, ["x", arg, "y"]), STDIN)
        assert got == {"argv": ["x", arg, "y"], "stdin": STDIN}
    else:
        with pytest.raises(launcher.Unlaunchable):
            launcher.argv_of(plan, ["x", arg])


@only_windows
def test_every_admitted_argument_together_arrives_as_built(tmp_path):
    plan = launcher.plan(str(stub_shim(tmp_path)))
    args = [a for a in HOSTILE + ["a b", "a(b)c", "a'b", "top\\x y\\", "a;b"]
            if launcher.cmd_safe(a)]
    assert len(args) > 6
    got = round_trip(launcher.argv_of(plan, args), STDIN)
    assert got == {"argv": args, "stdin": STDIN}


def test_no_shell_is_asked_for_on_the_provider_path():
    for path in Path(cli_provider.__file__).parent.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "shell=True" not in text, path.name
        assert "COMSPEC" not in text.replace('"COMSPEC"', ""), path.name


def test_an_argument_ending_in_a_line_break_is_not_handed_to_a_shim(
        tmp_path):
    """cmd ends the command there, so the tool limits after it would be
    dropped."""
    through = launcher.Plan(str(tmp_path / "claude.cmd"), launcher.CMD)
    with pytest.raises(launcher.Unlaunchable) as e:
        launcher.argv_of(through, ["--model", "m\n", "--tools", ""])
    assert "a line break" in str(e.value)
