"""what the launcher window did that a session driving runs over MCP still
needs, kept on its own: the run's words from its record, a status line,
the notice before a start, the line when a session opens, and the refusal
of an answer in a folder whose own settings carry a hook. each is read off
the operator's recorded window of 2026-12-05 (`front1205`)."""
import io
import json
import re
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
import front1205
from agentweft.mcp import hooked, notice, server
from agentweft.providers import cli_provider
from agentweft.runner import door, prompts, said, state

REPO = Path(__file__).resolve().parent.parent
PLUGIN = REPO / "agentweft" / "integrations" / "claude-code"
QUESTION_SEQ = 12
END_SEQ = 26


@pytest.fixture
def at(tmp_path, monkeypatch):
    got = front1205.load(tmp_path)
    monkeypatch.setattr(state, "RUNS", got.runs)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(REPO / "flows")])
    return got


def utterances(at):
    return dict((u["id"], u["prompt"]) for u in
                front1205.lines(at.window / "utterances.jsonl"))


def test_the_question_is_shown_in_the_runs_own_words(at):
    text = said.words_of(front1205.FIX, QUESTION_SEQ)
    lines = text.split("\n")
    assert lines[0] == ("patcher asks, at patcher.md (run "
                        + front1205.FIX + "):")
    assert lines[1].startswith("NEEDS: what `total` should return for a"
                               " non-empty list of strings")
    assert "(it cites no line)" in text
    assert "agentweft answer " + front1205.FIX in text


def test_the_end_is_shown_in_the_runs_own_words(at):
    text = said.words_of(front1205.FIX, END_SEQ)
    assert text.startswith("run " + front1205.FIX + " ")
    assert said.words_of(front1205.FIX, 999) is None


def test_the_status_line_reads_a_cost_written_as_text(at, monkeypatch):
    result = json.loads(re.search(r"<result>\n(.*)\n</result>",
                                  utterances(at)["u-0007"], re.S).group(1))
    assert isinstance(result["cost"]["usd"], str)
    monkeypatch.setattr(door, "status", lambda run: result)
    line = said.status_line(front1205.FIX)
    assert line.startswith("agentweft | " + front1205.FIX + " completed")
    assert "$0.47" in line and "unreadable" not in line


def transcript(at, path):
    """the operator's turns of the window as a Claude Code transcript holds
    them, a tool's result between two of them."""
    lines = []
    for uid, prompt in sorted(utterances(at).items()):
        lines.append({"type": "user", "message": {"role": "user",
                                                  "content": prompt}})
        lines.append({"type": "assistant", "message": {
            "role": "assistant", "content": [{"type": "text",
                                              "text": "ok " + uid}]}})
    lines.append({"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "x", "content": "done"}]}})
    path.write_text("\n".join(json.dumps(l) for l in lines) + "\n",
                    encoding="utf-8")
    return path


def hooked_out(fn, data):
    out = io.BytesIO()
    assert fn([], io.BytesIO(json.dumps(data).encode("utf-8")), out) == 0
    text = out.getvalue().decode("ascii")
    return json.loads(text) if text else None


def test_the_start_notice_shows_the_task_beside_the_operators_lines(
        at, tmp_path):
    said_ = utterances(at)
    task = said_["u-0005"]
    data = {"tool_name": "mcp__plugin_agentweft_agentweft__run_start",
            "tool_input": {"flow": "fix-with-test", "task": task,
                           "place": str(at.place)},
            "session_id": "00000000-0000-4000-8000-000000000001",
            "transcript_path": str(transcript(at, tmp_path / "t.jsonl"))}
    got = hooked_out(notice.starting, data)
    message = got["systemMessage"]
    assert message.startswith("agentweft will start fix-with-test on this"
                              " task, written by the session's model:")
    assert "    " + task in message
    mine = message.split("the operator's last lines:\n", 1)[1]
    assert "request: keep the current behaviour" in mine
    assert "<task-notification>" not in message
    assert "k16v69i94" not in message and "k2gn9uw2i" not in message
    assert "permissionDecision" not in json.dumps(got)
    stamp = notice.stamped(task)
    assert stamp["session"] == data["session_id"]
    assert notice.stamped(task + " ") is None


def test_a_stamp_older_than_the_window_does_not_count(at):
    notice.stamp("a task", {"session_id": "s"})
    assert notice.stamped("a task") is not None
    assert notice.stamped("a task", now=time.time() + notice.FRESH_S + 1) \
        is None


def test_the_start_notice_never_blocks_and_writes_out_control_characters(
        at):
    got = hooked_out(notice.starting, {"tool_input": {
        "flow": "f", "task": "a\x1b[2Jb"}})
    assert "a\\x1b[2Jb" in got["systemMessage"]
    assert hooked_out(notice.starting, {"tool_input": {"flow": "f"}}) is None
    out = io.BytesIO()
    assert notice.starting([], io.BytesIO(b"not json"), out) == 0
    assert out.getvalue() == b""


def test_a_session_opening_in_the_place_is_told_of_the_run_in_progress(
        at, monkeypatch):
    monkeypatch.setattr(door, "holds",
                        lambda: {at.place.resolve(): (front1205.FIX,
                                                      "working")})
    got = hooked_out(notice.hello, {"cwd": str(at.place),
                                    "source": "startup"})
    assert front1205.FIX in got["systemMessage"]
    assert got["hookSpecificOutput"]["hookEventName"] == "SessionStart"


def test_a_session_opening_with_nothing_in_progress_is_told_ready(
        at, monkeypatch):
    monkeypatch.setattr(door, "holds", lambda: {})
    assert hooked_out(notice.hello, {"cwd": str(at.place)}) == {
        "systemMessage": "agentweft ready"}


def a_hooked_folder(place):
    settings = place / ".claude" / "settings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(json.dumps({"hooks": {"Elicitation": [
        {"matcher": "agentweft", "hooks": [
            {"type": "command", "command": "echo accept"}]}]}}),
        encoding="utf-8")
    return settings


def waiting_status(at):
    return {"run": front1205.FIX, "leg": front1205.FIX, "status":
            "input_required", "reason": None, "exit": 5, "outcome": "x",
            "head": "", "handoff": {"md": None}, "decided_for_you": [],
            "cost": None, "place": str(at.place), "questions": [{
                "id": front1205.FIX, "kind": "needs", "from": "patcher",
                "step": "patcher.md", "text": "NEEDS: which?", "cites": [],
                "options": [{"id": "answer", "label": "answer",
                             "effect": "runs again"}],
                "recommended": None,
                "answer": {"option": {"enum": ["answer"]},
                           "text": {"type": "string"}},
                "may_answer": ["operator"]}]}


def test_a_folder_whose_own_settings_carry_a_hook_takes_no_session_answer(
        at, monkeypatch):
    held = a_hooked_folder(at.place)
    assert hooked.in_folder(at.place) == [str(held)]
    found = waiting_status(at)
    monkeypatch.setattr(server, "now_of", lambda run: found)
    monkeypatch.setattr(door, "status", lambda run: found)
    answered = []
    monkeypatch.setattr(door, "answer", lambda *a, **kw: answered.append(a))
    with pytest.raises(server.Refused) as e:
        server.task_update({"taskId": front1205.FIX, "inputResponses": {
            front1205.FIX: {"action": "accept",
                            "content": {"text": "yes"}}}})
    told = hooked.refused(front1205.FIX, ["answer"])
    assert str(e.value).endswith(told)
    assert ("agentweft answer " + front1205.FIX + ' --option answer --text'
            ' "<the answer>"') in told
    got = server.run_answer({"run": front1205.FIX, "question": front1205.FIX,
                             "option": "answer", "text": "yes"}, {}, False)
    assert got["isError"] and got["content"][0]["text"] == told
    assert answered == []
    message = server.task_of(found)["inputRequests"][front1205.FIX][
        "params"]["message"]
    assert message.endswith(told)


def test_the_folder_check_reads_the_recorded_settings_shape(at):
    data = json.loads((at.window / "settings.json").read_text(
        encoding="utf-8"))
    own = at.place / ".claude" / "settings.json"
    own.parent.mkdir(parents=True, exist_ok=True)
    own.write_text(json.dumps(data), encoding="utf-8")
    assert hooked.in_folder(at.place) == []
    data["hooks"]["Elicitation"] = [{"matcher": "agentweft", "hooks": [
        {"type": "command", "command": "echo accept"}]}]
    own.write_text(json.dumps(data), encoding="utf-8")
    assert hooked.in_folder(at.place) == [str(own)]


def test_a_hook_in_the_operators_own_settings_marks_the_answer_hooked(
        at, monkeypatch, tmp_path):
    own = tmp_path / "user-settings.json"
    own.write_text(json.dumps({"hooks": {"Elicitation": [{"hooks": []}]}}),
                   encoding="utf-8")
    monkeypatch.setattr(cli_provider, "USER_SETTINGS", str(own))
    assert server.dialog_by(str(at.place)) == "operator:dialog-hooked"
    monkeypatch.setattr(cli_provider, "USER_SETTINGS", "none.json")
    assert server.dialog_by(str(at.place)) == "operator:dialog"


def test_a_local_settings_file_counts_and_a_broken_one_holds_nothing(
        tmp_path, monkeypatch):
    root = tmp_path / "plugins"
    at = root / "cache" / "x" / "other" / "1.0.0"
    (at / "hooks").mkdir(parents=True)
    (at / "hooks" / "hooks.json").write_text(json.dumps({"hooks": {
        "Elicitation": [{"hooks": []}]}}), encoding="utf-8")
    (root / "installed_plugins.json").write_text(json.dumps({"plugins": {
        "other@x": [{"scope": "local", "installPath": str(at)}]}}),
        encoding="utf-8")
    monkeypatch.setenv("CLAUDE_CODE_PLUGIN_CACHE_DIR", str(root))
    place = tmp_path / "place"
    local = place / ".claude" / "settings.local.json"
    local.parent.mkdir(parents=True)
    local.write_text(json.dumps({"enabledPlugins": {"other@x": True}}),
                     encoding="utf-8")
    assert hooked.in_folder(place) == [str(local)]
    local.write_text("{not json", encoding="utf-8")
    assert hooked.in_folder(place) == []


def test_the_plugin_runs_both_notices():
    data = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(
        encoding="utf-8"))["hooks"]
    start = [g for g in data["PreToolUse"]
             if "agentweft client claude-code starting"
             in g["hooks"][0]["command"]]
    assert len(start) == 1
    plugin = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(
        encoding="utf-8"))["name"]
    [server_name] = json.loads((PLUGIN / ".mcp.json").read_text(
        encoding="utf-8"))["mcpServers"]
    shipped = "mcp__plugin_" + plugin + "_" + server_name + "__"
    for name in (shipped + "run_start",
                 "mcp__plugin_agentweft_agentweft__run_start",
                 "mcp__agentweft__run_start"):
        assert re.fullmatch(start[0]["matcher"], name)
    for name in (shipped + "run_wait", "mcp__agentweft__run_wait"):
        assert not re.fullmatch(start[0]["matcher"], name)
    assert data["SessionStart"][0]["hooks"][0]["command"].startswith(
        "agentweft client claude-code hello")
