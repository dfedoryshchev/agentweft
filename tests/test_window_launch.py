"""the lead's window launcher: `agentweft chat` composes the Claude Code
argument list, writes the window's settings and MCP files under the runs
folder (never under the operator's Claude Code folder), refuses a Claude
Code below the version floor, and marks a dialog a user-level Elicitation
hook could answer. Claude Code is a fake here: a script that records what
it was started with. no model, no real launch."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.mcp import window
from agentweft.runner import state

NL = chr(10)
FAKE = ("import json, os, sys" + NL
        + "if sys.argv[1:] == ['--version']:" + NL
        + "    print(os.environ.get('FAKE_VERSION', '2.1.332 (Claude Code)'))" + NL
        + "    sys.exit(0)" + NL
        + "with open(os.environ['FAKE_LOG'], 'w', encoding='utf-8') as f:" + NL
        + "    json.dump({'argv': sys.argv[1:], 'cwd': os.getcwd()," + NL
        + "               'window': os.environ.get('AGENTWEFT_WINDOW')}, f)" + NL
        + "sys.exit(7)" + NL)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    cfg = tmp_path / "claude-config"
    cfg.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(cfg))
    from agentweft.providers import cli_provider

    monkeypatch.setattr(cli_provider, "USER_SETTINGS",
                        str(cfg / "settings.json"))
    fake = tmp_path / "fake_claude.py"
    fake.write_text(FAKE, encoding="utf-8")
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "fake.json"))
    monkeypatch.setattr(window, "claude_cmd",
                        lambda environ=None: [sys.executable, str(fake)])
    place = tmp_path / "place ok"
    place.mkdir()
    return tmp_path, cfg, place


def test_the_launch_line_is_the_fixture_argument_for_argument():
    line = window.launch_line(["CLAUDE"], "w-1", Path("P") / "proj",
                              Path("W"), "haiku")
    assert line == [
        "CLAUDE", "--agent", "agentweft:lead",
        "--plugin-dir", str(window.PLUGIN),
        "--strict-mcp-config", "--mcp-config", str(Path("W") / "mcp.json"),
        "--tools", "",
        "--setting-sources", "user",
        "--settings", str(Path("W") / "settings.json"),
        "--model", "haiku", "--effort", "low",
        "-n", "agentweft proj"]


@pytest.mark.parametrize("platform", ["win32", "linux", "darwin"])
def test_the_claude_found_on_each_system(tmp_path, platform):
    exe = tmp_path / ("claude.exe" if platform == "win32" else "claude")
    exe.write_text("", encoding="utf-8")
    bat = tmp_path / "claude.bat"
    bat.write_text("", encoding="utf-8")
    found = window.claude_cmd(environ={"AGENTWEFT_CLAUDE": str(exe)},
                              platform=platform)
    assert found == [str(exe)]
    if platform == "win32":
        with pytest.raises(ValueError) as e:
            window.claude_cmd(environ={"AGENTWEFT_CLAUDE": str(bat)},
                              platform=platform)
        assert ".bat" in str(e.value)

        def which(name, path=None):
            return str(bat) if name == "claude" else None

        with pytest.raises(ValueError):
            window.claude_cmd(environ={"USERPROFILE": str(tmp_path / "x")},
                              platform=platform, which=which)


def test_the_window_files_go_under_the_runs_folder_and_the_launch_runs(home):
    tmp_path, cfg, place = home
    code = window.chat(["--place", str(place)])
    assert code == 7
    seen = json.loads((tmp_path / "fake.json").read_text(encoding="utf-8"))
    wid = seen["window"]
    folder = state.RUNS / ".windows" / wid
    assert Path(seen["cwd"]).resolve() == place.resolve()
    assert seen["argv"] == window.launch_line(
        [], wid, place.resolve(), folder, "haiku")
    assert "--tools" in seen["argv"] and \
        seen["argv"][seen["argv"].index("--tools") + 1] == ""
    for name in ("window.json", "settings.json", "mcp.json"):
        assert (folder / name).is_file()
    assert list(cfg.iterdir()) == []
    said = json.loads((folder / "window.json").read_text(encoding="utf-8"))
    assert said["place"] == str(place.resolve())
    assert said["dialog_hooked"] is False
    assert said["version"] == "2.1.332"


def test_the_settings_carry_the_hooks_and_the_status_line_and_no_gate(
        home):
    tmp_path, _, place = home
    wid = window.prepare(place, "2.1.332", "haiku")
    folder = state.RUNS / ".windows" / wid
    s = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    assert s["disableAllHooks"] is False
    assert sorted(s["hooks"]) == ["MessageDisplay", "PreToolUse",
                                  "SessionStart", "UserPromptSubmit"]
    for event, verb in (("SessionStart", "hello"),
                        ("UserPromptSubmit", "heard"),
                        ("MessageDisplay", "shown"),
                        ("PreToolUse", "starting")):
        [group] = s["hooks"][event]
        [hook] = group["hooks"]
        assert hook["type"] == "command"
        assert hook["args"][-4:] == ["window", verb, "--window", wid]
        assert Path(hook["command"]).name.lower().startswith("python")
    [notice] = s["hooks"]["PreToolUse"]
    assert notice["matcher"] == "mcp__agentweft__run_start"
    assert "Elicitation" not in s["hooks"]
    assert "window status --window " + wid in s["statusLine"]["command"]
    m = json.loads((folder / "mcp.json").read_text(encoding="utf-8"))
    entry = m["mcpServers"]["agentweft"]
    assert entry["args"][-1] == "mcp"
    assert entry["env"] == {"AGENTWEFT_WINDOW": wid}


def path_without_agentweft():
    names = ("agentweft", "agentweft.exe", "agentweft.cmd", "agentweft.bat")
    return os.pathsep.join(
        d for d in os.environ.get("PATH", "").split(os.pathsep)
        if d and not any((Path(d) / n).exists() for n in names))


def test_every_window_hook_runs_with_no_agentweft_on_the_path(home):
    """opened from `python run.py chat` or an unactivated venv, Claude Code
    hands its hooks a PATH with no `agentweft`: each entry of the window
    names this install's interpreter, and the start notice still shows."""
    tmp_path, _, place = home
    wid = window.prepare(place, "2.1.332", "haiku")
    folder = state.RUNS / ".windows" / wid
    window.store(wid, "fix the parser")
    s = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
    entries = [h for groups in s["hooks"].values() for g in groups
               for h in g["hooks"]]
    for hook in entries:
        assert Path(hook["command"]) == Path(sys.executable)
        assert hook["args"][:2] == ["-m", "agentweft"]
    assert s["statusLine"]["command"].replace("\"", "").startswith(
        window.python())
    [group] = s["hooks"]["PreToolUse"]
    [hook] = group["hooks"]
    boot = ("import sys; from pathlib import Path;"
            " from agentweft.runner import state;"
            " state.RUNS = Path(sys.argv.pop(1));"
            " from agentweft.runner.cli import entrypoint;"
            " sys.argv[0] = 'agentweft'; sys.exit(entrypoint())")
    env = dict(os.environ, PATH=path_without_agentweft(),
               PYTHONPATH=str(Path.cwd()))
    r = subprocess.run(
        [hook["command"], "-c", boot, str(state.RUNS)] + hook["args"][2:],
        input=json.dumps({"tool_name": "mcp__agentweft__run_start",
                          "tool_input": {"flow": "f",
                                         "utterances": ["u-0001"]}}).encode(),
        capture_output=True, timeout=60, env=env, cwd=str(place),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0, r.stderr
    said = json.loads(r.stdout.decode("ascii"))["systemMessage"]
    assert "u-0001" in said and "fix the parser" in said


@pytest.mark.parametrize("said,ok", [
    ("2.1.332 (Claude Code)", True), ("2.1.324", True),
    ("2.1.323 (Claude Code)", False), ("1.9.999", False),
    ("-", False), ("claude code", False)])
def test_the_version_floor(home, monkeypatch, said, ok):
    tmp_path, _, place = home
    monkeypatch.setenv("FAKE_VERSION", said)
    code = window.chat(["--place", str(place)])
    if ok:
        assert code == 7
    else:
        assert code == 1
        assert not (tmp_path / "fake.json").exists()
        assert not (state.RUNS / ".windows").exists() or \
            not list((state.RUNS / ".windows").iterdir())


@pytest.mark.parametrize("hooks,hooked", [
    ({}, False),
    ({"Elicitation": [{"matcher": "agentweft", "hooks": [
        {"type": "command", "command": "x"}]}]}, True),
    ({"Elicitation": [{"hooks": [{"type": "command", "command": "x"}]}]},
     True),
    ({"Elicitation": [{"matcher": "*", "hooks": []}]}, True),
    ({"Elicitation": [{"matcher": "other-server", "hooks": []}]}, False),
    ({"Elicitation": [{"matcher": "(", "hooks": []}]}, True),
    ({"PreToolUse": [{"matcher": "agentweft", "hooks": []}]}, False)])
def test_a_user_elicitation_hook_on_agentweft_is_marked(home, hooks, hooked):
    tmp_path, cfg, place = home
    (cfg / "settings.json").write_text(json.dumps({"hooks": hooks}),
                                       encoding="utf-8")
    assert window.dialog_hooked() is hooked


@pytest.mark.parametrize("plugins,hooked", [
    ({"tools@market": True}, True),
    ({"tools@market": False}, False),
    ({"agentweft@market": True}, False),
    ({"agentweft@market": True, "x@y": True}, True)])
def test_a_plugin_the_user_settings_enable_counts_as_a_hook(home, plugins,
                                                             hooked):
    tmp_path, cfg, place = home
    (cfg / "settings.json").write_text(json.dumps(
        {"enabledPlugins": plugins}), encoding="utf-8")
    assert window.dialog_hooked() is hooked


def test_an_unreadable_user_settings_file_holds_no_hook(home):
    tmp_path, cfg, place = home
    (cfg / "settings.json").write_text("{not json", encoding="utf-8")
    assert window.dialog_hooked() is False
    (cfg / "settings.json").write_text('{"hooks": "x"}', encoding="utf-8")
    assert window.dialog_hooked() is False


def test_the_notice_is_printed_and_recorded(home, capsys):
    tmp_path, cfg, place = home
    (cfg / "settings.json").write_text(json.dumps({"hooks": {"Elicitation": [
        {"matcher": "agentweft", "hooks": []}]}}), encoding="utf-8")
    window.chat(["--place", str(place)])
    out = capsys.readouterr().out
    assert "Elicitation hook" in out
    [folder] = list((state.RUNS / ".windows").iterdir())
    said = json.loads((folder / "window.json").read_text(encoding="utf-8"))
    assert said["dialog_hooked"] is True


def test_dry_run_prints_the_line_and_starts_nothing(home, capsys):
    tmp_path, _, place = home
    assert window.chat(["--place", str(place), "--dry-run"]) == 0
    assert not (tmp_path / "fake.json").exists()
    assert "--agent agentweft:lead" in capsys.readouterr().out


def test_a_place_that_is_not_a_folder_is_refused(home):
    tmp_path, _, place = home
    assert window.chat(["--place", str(tmp_path / "nowhere")]) == 1
    assert not (tmp_path / "fake.json").exists()


def test_the_command_line_names_it(home, monkeypatch):
    from agentweft.runner import cli

    assert "chat" in cli.COMMANDS and "window" in cli.COMMANDS
    tmp_path, _, place = home
    monkeypatch.setattr(sys, "argv", ["agentweft", "chat", "--place",
                                      str(place), "--dry-run"])
    assert cli.entrypoint() == 0
