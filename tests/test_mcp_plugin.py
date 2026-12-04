"""the Claude Code plugin folder and its one hook: the manifest, the server
entry, the hook entry and the two skills are what Claude Code reads; the
hook refuses a session's write, edit or shell tool while a run works in its
folder, and lets it through otherwise. no process is started here."""
import io
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.mcp import guard, server
from agentweft.runner import door

PLUGIN = Path(server.__file__).resolve().parents[1] / "integrations" / \
    "claude-code"


def read(*parts):
    return (PLUGIN.joinpath(*parts)).read_text(encoding="utf-8")


def front(text):
    m = re.match(r"---\n(.*?)\n---\n", text.replace("\r\n", "\n"), re.S)
    assert m, "no frontmatter"
    out = {}
    for line in m.group(1).split("\n"):
        key, _, value = line.partition(":")
        out[key.strip()] = value.strip()
    return out


def test_every_file_of_the_plugin_is_plain_ascii():
    for path in PLUGIN.rglob("*"):
        if path.is_file():
            path.read_bytes().decode("ascii")


def test_the_manifest_the_server_and_the_hook_entries():
    manifest = json.loads(read(".claude-plugin", "plugin.json"))
    assert manifest["name"] == "agentweft"
    entry = json.loads(read(".mcp.json"))["mcpServers"]["agentweft"]
    assert (entry["command"], entry["args"]) == ("agentweft", ["mcp"])
    [hook] = json.loads(read("hooks", "hooks.json"))["hooks"]["PreToolUse"]
    tools = hook["matcher"].split("|")
    for name in ("Write", "Edit", "MultiEdit", "NotebookEdit", "Bash",
                 "PowerShell"):
        assert name in tools
    [run] = hook["hooks"]
    assert (run["type"], run["command"], run["args"]) == (
        "command", "agentweft", ["mcp", "guard"])


def test_the_skills_name_only_tools_the_server_lists():
    names = set(t["name"] for t in server.tools())
    drive = read("skills", "agentweft", "SKILL.md")
    said = front(drive)
    assert said["name"] == "agentweft" and said["description"]
    used = set(re.findall(r"`(run_[a-z]+)`", drive))
    assert used and used <= names
    typed = read("skills", "run", "SKILL.md")
    said = front(typed)
    assert said["name"] == "run"
    assert said["disable-model-invocation"] == "true"
    assert "$ARGUMENTS" in typed
    assert set(re.findall(r"`(run_[a-z]+)`", typed)) <= names


def test_the_lead_s_voice_is_confined_to_the_window_s_three_tools():
    text = read("agents", "lead.md")
    said = front(text)
    assert said["name"] == "lead" and said["description"]
    assert said["tools"] == "mcp__agentweft__*"
    for kept in ("hooks", "mcpServers", "permissionMode", "model"):
        assert kept not in said
    used = set(re.findall(r"`(run_[a-z]+)`", text))
    assert used == {"run_start", "run_wait", "run_cancel"}
    assert "utterances" in text and "[[aw " in text


def test_the_plugin_s_files_ship_in_the_package():
    text = (PLUGIN.parents[2] / "pyproject.toml").read_text(encoding="utf-8")
    block = text.split("[tool.setuptools.package-data]", 1)[1]
    block = block.split("agentweft = [", 1)[1].split("]", 1)[0]
    globs = re.findall(r'"([^"]+)"', block)
    root = PLUGIN.parents[1]
    shipped = set()
    for g in globs:
        shipped |= set(p.resolve() for p in root.glob(g))
    for path in PLUGIN.rglob("*"):
        if path.is_file():
            assert path.resolve() in shipped, path


def test_no_skill_teaches_the_model_to_answer_a_question():
    for path in PLUGIN.rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        assert "agentweft answer" not in text, path
        assert "--relayed" not in text, path


def test_the_skills_say_what_run_start_takes_in_the_lead_s_window():
    for skill in (("skills", "agentweft", "SKILL.md"),
                  ("skills", "run", "SKILL.md")):
        assert "utterances" in read(*skill), skill


@pytest.fixture
def held(tmp_path, monkeypatch):
    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    place = tmp_path / "place"
    (place / "src").mkdir(parents=True)
    other = tmp_path / "other"
    other.mkdir()
    door.hold(place, "f-1")
    return place, other


def guarded(call):
    err = io.StringIO()
    code = guard.main(stdin=io.StringIO(json.dumps(call)), stderr=err)
    return code, err.getvalue()


def test_a_tool_in_a_folder_a_run_works_in_is_refused(held):
    place, _ = held
    code, said = guarded({"tool_name": "Bash", "cwd": str(place / "src"),
                          "tool_input": {"command": "ls"}})
    assert code == guard.REFUSE and "f-1" in said


def test_a_write_into_that_folder_from_elsewhere_is_refused(held):
    place, other = held
    code, said = guarded({"tool_name": "Write", "cwd": str(other),
                          "tool_input": {"file_path": str(place / "a.py")}})
    assert code == guard.REFUSE


def test_a_tool_anywhere_else_runs(held):
    _, other = held
    code, said = guarded({"tool_name": "Edit", "cwd": str(other),
                          "tool_input": {"file_path": str(other / "a.py")}})
    assert (code, said) == (0, "")


def test_an_unreadable_call_is_judged_by_the_folder_the_hook_runs_in(
        held, monkeypatch):
    place, other = held
    monkeypatch.chdir(place)
    code = guard.main(stdin=io.StringIO("not json"), stderr=io.StringIO())
    assert code == guard.REFUSE
    monkeypatch.chdir(other)
    assert guard.main(stdin=io.StringIO(""), stderr=io.StringIO()) == 0


def test_a_second_run_start_in_a_folder_a_leg_holds_is_refused(held,
                                                               monkeypatch):
    place, _ = held
    monkeypatch.chdir(place.parent)
    started = []
    monkeypatch.setattr(door, "spawn", lambda *a, **k: started.append(a))
    monkeypatch.setattr(server, "allowed", lambda: ["f"])
    got = server.run_start({"flow": "f", "task": "x", "place": str(place)},
                           {}, False)
    assert got["isError"] and "in progress" in got["content"][0]["text"]
    assert started == []
