"""the Claude Code plugin folder and its one hook: the manifest, the server
entry, the hook entry and the two skills are what Claude Code reads; the
hook refuses a session's write, edit or shell tool while a run works in its
folder, and lets it through otherwise. two cases start a process with no
window: the hook's entry through the system shell, and a guard held past
its deadline."""
import io
import json
import os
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
    [run] = guard_entry()["hooks"]
    assert (run["type"], run["command"]) == ("command", "agentweft mcp guard")
    assert "args" not in run and run["timeout"] > guard.DEADLINE_S
    [run] = writes_entry()["hooks"]
    assert run["command"].startswith("agentweft mcp ready || ")


def entries():
    return json.loads(read("hooks", "hooks.json"))["hooks"]["PreToolUse"]


def guard_entry():
    [hook] = [e for e in entries() if e["matcher"] == "*"]
    return hook


def writes_entry():
    [hook] = [e for e in entries() if e["matcher"] == "|".join(guard.WRITES)]
    return hook


def test_the_plugin_s_hooks_are_the_guard_s_two_entries_and_the_notices():
    assert sorted(e["matcher"] for e in entries()) == sorted(
        ["*", "|".join(guard.WRITES), "mcp__.*agentweft.*__run_start"])
    hooks = json.loads(read("hooks", "hooks.json"))["hooks"]
    assert sorted(hooks) == ["PreToolUse", "SessionStart"]
    assert "window" not in read("hooks", "hooks.json")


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


def test_the_hook_sees_every_tool():
    assert guard_entry()["matcher"] == "*"


@pytest.mark.parametrize("tool,given", [
    ("mcp__files__write_file", {"path": "{place}/a.py", "content": "x"}),
    ("mcp__files__move", {"to": {"dest": "{place}/b.py"}}),
    ("Frobnicate", {"anything": 1}),
    ("Write", {"file_path": "{place}/a.py"})])
def test_a_tool_that_may_write_into_a_held_folder_is_refused(held, tool,
                                                             given):
    place, other = held
    text = json.dumps(given).replace("{place}",
                                     str(place).replace("\\", "/"))
    cwd = place if tool == "Frobnicate" else other
    code, said = guarded({"tool_name": tool, "cwd": str(cwd),
                          "tool_input": json.loads(text)})
    assert code == guard.REFUSE, (tool, said)


@pytest.mark.parametrize("tool", ["Read", "Grep", "Glob",
                                  "mcp__agentweft__run_wait",
                                  "mcp__agentweft__run_cancel"])
def test_a_tool_that_only_reads_or_is_agentweft_s_own_runs(held, tool):
    place, _ = held
    code, said = guarded({"tool_name": tool, "cwd": str(place),
                          "tool_input": {"file_path": str(place / "a.py"),
                                         "run": "f-1"}})
    assert (code, said) == (0, "")


@pytest.mark.parametrize("spelt", [
    lambda p: "echo x > " + str(p / "a.py"),
    lambda p: "rm -rf '" + str(p).replace("\\", "/") + "/src'",
    lambda p: "cd " + str(p).upper() + " && make"])
def test_a_shell_command_naming_a_held_folder_from_elsewhere_is_refused(
        held, spelt):
    place, other = held
    if "upper" in spelt.__code__.co_names and sys.platform != "win32":
        pytest.skip("folder names are case-blind on Windows only")
    code, said = guarded({"tool_name": "Bash", "cwd": str(other),
                          "tool_input": {"command": spelt(place)}})
    assert code == guard.REFUSE, said


@pytest.mark.parametrize("command,refused", [
    ("agentweft answer f-1 --option answer --text blue", True),
    ("python -m agentweft answer f-1 --option go", True),
    ("python run.py answer f-1 --option go", True),
    ("agentweft mcp", True),
    ("agentweft.exe mcp < req.json", True),
    ("agentweft answer f-1 --option go --relayed codex", False),
    ("agentweft status f-1", False),
    ("echo agentweft answers questions", False),
    ("& '\\tools\\agentweft.exe' answer f-1 --option answer --text x", True),
    ("agentweft answer f-1 --option answer --text x; echo --relayed", True),
    ("agentweft answer f-1 --option go && echo --relayed codex", True),
    ("agentweft answer f-1 --option go --relayed", True),
    ("python -c \"from agentweft.mcp import server; server.serve()\"", True),
    ("venv\\Scripts\\python.exe -m agentweft mcp", True),
    ("echo $(agentweft answer f-1 --option go)", True),
    ("cmd /c \"agentweft answer f-1 --option go\"", True),
    ("FOO=1 agentweft answer f-1 --option go", True),
    ("agentweft answer 'f-1 --option go", True),
    ("git log --grep agentweft", False),
    ("python -m pytest tests/test_agentweft.py", False)])
def test_the_session_s_shell_never_answers_as_the_operator(held, command,
                                                           refused):
    _, other = held
    code, said = guarded({"tool_name": "Bash", "cwd": str(other),
                          "tool_input": {"command": command}})
    assert (code == guard.REFUSE) is refused, said


def test_a_guard_that_breaks_refuses(held, monkeypatch):
    place, other = held
    monkeypatch.setattr(door, "working", lambda: 1 / 0)
    code, said = guarded({"tool_name": "Edit", "cwd": str(other),
                          "tool_input": {"file_path": str(other / "a.py")}})
    assert code == guard.REFUSE and "could not" in said


@pytest.mark.parametrize("tool,refused", [
    ("Edit", True), ("Frobnicate", True), ("Read", False),
    ("mcp__agentweft__run_start", False)])
def test_a_guard_whose_import_fails_refuses_only_what_may_write(
        held, monkeypatch, tool, refused):
    import agentweft.runner

    _, other = held
    monkeypatch.delattr(agentweft.runner, "door")
    monkeypatch.setitem(sys.modules, "agentweft.runner.door", None)
    code, said = guarded({"tool_name": tool, "cwd": str(other),
                          "tool_input": {"file_path": str(other / "a.py")}})
    assert (code == guard.REFUSE) is refused, said
    assert not refused or "could not" in said


def child(code, stdin=b"{}"):
    import subprocess

    from test_door import REPO

    return subprocess.run(
        code, input=stdin, capture_output=True, timeout=60, shell=True,
        env=dict(os.environ, PYTHONPATH=str(REPO)),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def matched(matcher, tool):
    """as Claude Code reads a matcher: `*`, names joined by `|`, or else a
    pattern."""
    if re.fullmatch(r"\*|[A-Za-z_|]+", matcher):
        return matcher == "*" or tool in matcher.split("|")
    return re.fullmatch(matcher, tool) is not None


@pytest.mark.parametrize("tool,refused", [
    ("Read", False), ("Grep", False), ("mcp__agentweft__run_start", False),
    ("mcp__agentweft__run_wait", False), ("Write", True), ("Edit", True),
    ("Bash", True), ("PowerShell", True)])
def test_with_no_agentweft_to_start_only_a_tool_that_may_write_is_refused(
        tool, refused):
    """a session started with --plugin-dir where no `agentweft` is on the
    PATH: the entries matching the tool run as Claude Code runs them, through
    the shell, and only a tool that may write is refused, saying why."""
    codes, said = [], b""
    call = json.dumps({"tool_name": tool, "cwd": os.getcwd(),
                       "tool_input": {}}).encode()
    for entry in entries():
        if not matched(entry["matcher"], tool):
            continue
        command = entry["hooks"][0]["command"]
        r = child(command.replace("agentweft ", "agentweft-not-here ", 1),
                  stdin=call)
        codes.append(r.returncode)
        said += r.stderr
    assert (guard.REFUSE in codes) is refused, (codes, said)
    if refused:
        assert b"guard" in said and b"agentweft" in said


def test_with_agentweft_to_start_the_write_entry_lets_the_guard_judge(
        tmp_path):
    import shlex
    import subprocess

    command = writes_entry()["hooks"][0]["command"]
    here = subprocess.list2cmdline([sys.executable]) if os.name == "nt" \
        else shlex.quote(sys.executable)
    r = child(command.replace("agentweft ", here + " -m agentweft ", 1),
              stdin=json.dumps({"tool_name": "Write", "cwd": str(tmp_path),
                                "tool_input": {}}).encode())
    assert r.returncode == 0, r.stderr


def test_a_guard_past_its_deadline_refuses():
    r = child(subprocess_line(
        "import time; from agentweft.mcp import guard;"
        " guard.judged = lambda call: time.sleep(30) or '';"
        " raise SystemExit(guard.main(secs=0.5))"))
    assert r.returncode == guard.REFUSE
    assert b"did not finish in time" in r.stderr


def subprocess_line(code):
    import subprocess

    return subprocess.list2cmdline([sys.executable, "-c", code]) \
        if os.name == "nt" else sys.executable + " -c " + json.dumps(code)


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
