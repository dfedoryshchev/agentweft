"""the guard split in two: Claude Code's adapter reads its payload into a
Call and core judges the Call. a tool the adapter does not list is "other",
which core treats as able to write."""
import io
import json

import pytest

from agentweft import clients
from agentweft.clients import guard as rule
from agentweft.clients import schema
from agentweft.clients.claude_code import ClaudeCode
from agentweft.mcp import guard, server
from agentweft.runner import door, manifest, stops, typed


@pytest.fixture
def held(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    monkeypatch.setattr(door.state, "RUNS", runs)
    place = tmp_path / "place"
    place.mkdir()
    rec = manifest.Manifest.new(runs / "f-1", "f-1", "f", "f", ["a.md"],
                                ("d", {}), workdir=str(place))
    rec.data["state"] = manifest.STOPPED
    rec.data["stopped"] = {"step": "a.md", "cause": stops.PARKED,
                           "why": "asks"}
    rec.save()
    return place


def test_an_unknown_tool_is_other_and_refused_in_a_held_place(held):
    raw = {"tool_name": "SomeNewTool", "cwd": str(held),
           "tool_input": {"x": 1}}
    call = ClaudeCode().call_of(raw)
    assert call["class"] == "other"
    assert schema.check("call", call) == []
    err = io.StringIO()
    assert guard.main(stdin=io.StringIO(json.dumps(raw)), stderr=err) == \
        guard.REFUSE
    assert "SomeNewTool may change files under it" in err.getvalue()


def test_an_unreadable_payload_is_other_in_the_hook_s_folder():
    call = ClaudeCode().call_of("not a payload")
    assert call == {"tool": None, "cwd": None, "class": "other",
                    "paths": [], "command": None}


@pytest.mark.parametrize("tool, kind", [
    ("Read", "read"), ("TaskStop", "session"), ("AskUserQuestion", "session"),
    ("mcp__agentweft__run_wait", "own"), ("Bash", "shell"),
    ("Edit", "write"), ("Skill", "other")])
def test_claude_code_s_tools_land_in_their_classes(tool, kind):
    assert ClaudeCode().call_of({"tool_name": tool})["class"] == kind


def test_the_old_spelling_is_the_adapter_s_module():
    from agentweft.clients.claude_code import guard as theirs

    assert guard is theirs


def test_core_finds_both_of_its_adapters_without_the_entry_points():
    assert clients.found("claude-code") is ClaudeCode
    assert clients.found("mcp").client == "mcp"
    with pytest.raises(ValueError) as e:
        clients.found("nosuch")
    assert "claude-code" in str(e.value) and "mcp" in str(e.value)


def test_every_core_adapter_declares_exactly_the_capability_keys():
    from agentweft.clients.base import CAPABILITIES

    for cls in clients.core():
        caps = cls.capabilities()
        assert set(caps) == set(CAPABILITIES), cls.client
        assert all(caps[k] in CAPABILITIES[k] for k in caps), cls.client
    assert clients.found("mcp").capabilities()["guard"] == "none"


def test_a_shell_call_names_no_paths_and_keeps_its_command(tmp_path):
    call = ClaudeCode().call_of({"tool_name": "Bash", "cwd": str(tmp_path),
                                 "tool_input": {"command": "ls /x"}})
    assert (call["paths"], call["command"]) == ([], "ls /x")
    assert rule.targets(call) == [str(tmp_path)]


@pytest.fixture
def installed(tmp_path, monkeypatch):
    """this install's commands kept in a folder with a space, an apostrophe
    and the word `mcp` in its path."""
    scripts = tmp_path / "o'neil mcp" / "Scripts"
    scripts.mkdir(parents=True)
    (scripts / "agentweft.exe").write_text("", encoding="utf-8")
    monkeypatch.setattr(typed.sysconfig, "get_path", lambda *a: str(scripts))
    return '"' + (scripts / "agentweft.exe").as_posix() + '"'


def shelled(held, command):
    raw = {"tool_name": "Bash", "cwd": str(held),
           "tool_input": {"command": command}}
    return guard.main(stdin=io.StringIO(json.dumps(raw)),
                      stderr=io.StringIO())


def test_the_full_path_passes_where_the_name_does_and_no_further(
        held, installed):
    assert typed.program() == installed
    for start in ("", "& "):
        for line in ("status f-1", "doctor --brief", "cancel f-1",
                     "answer f-1 --option go --relayed claude-code"):
            assert shelled(held, start + installed + " " + line) == 0, line
        for line in ("status f-1; rm a.py", "answer f-1 --text no", "mcp",
                     "fix-with-test --task x"):
            assert shelled(held, start + installed + " " + line) == \
                guard.REFUSE, line
    assert shelled(held, '"D:/other/agentweft.exe" status f-1') == \
        guard.REFUSE
    assert shelled(held, installed) == guard.REFUSE


def test_the_server_gives_the_session_the_full_path_to_type(installed):
    for said in (server.discovered()["instructions"],
                 server.Server().handle({"method": "initialize",
                                         "params": {}})["instructions"]):
        assert installed + " doctor --brief" in said
        assert "& " + installed in said


def test_a_path_a_shell_would_read_is_not_given(tmp_path, monkeypatch):
    for name in ("a$b", "a`b", "a!b", "none"):
        scripts = tmp_path / name
        scripts.mkdir()
        if name != "none":
            (scripts / "agentweft").write_text("", encoding="utf-8")
        monkeypatch.setattr(typed.sysconfig, "get_path",
                            lambda *a, at=scripts: str(at))
        assert typed.program() == ""
        assert server.discovered()["instructions"] == server.INSTRUCTIONS
        assert typed.by_name("agentweft status f-1") == "agentweft status f-1"


@pytest.mark.parametrize("tool", [
    "mcp__agentweft__files__write_file",
    "mcp__plugin_agentweft_agentweft__files__write_file"])
def test_another_server_whose_name_opens_with_agentweft_s_is_not_its_own(
        held, tool):
    raw = {"tool_name": tool, "cwd": str(held),
           "tool_input": {"path": str(held / "a.py"), "content": "x"}}
    assert guard.main(stdin=io.StringIO(json.dumps(raw)),
                      stderr=io.StringIO()) == guard.REFUSE


def test_every_tool_of_agentweft_s_own_server_passes_in_a_held_place(held):
    from agentweft.mcp import server

    for name in server.TOOLS:
        raw = {"tool_name": "mcp__agentweft__" + name, "cwd": str(held)}
        assert guard.main(stdin=io.StringIO(json.dumps(raw)),
                          stderr=io.StringIO()) == 0, name
