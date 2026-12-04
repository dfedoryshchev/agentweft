"""the MCP server as the lead's window sees it: with AGENTWEFT_WINDOW set
and the window's handshake written, the tool list is run_start {flow,
utterances}, run_wait and run_cancel, and no tool takes task text, an
answer, a model or a connector; with no handshake the window is unheld and
run_start takes the task as the window's model wrote it, recorded so. driven
over stdio by the scripted client of test_mcp_front; every step is the stub
provider, no model."""
import json
import os
import re
import sys

import pytest

sys.path.insert(0, ".")
from test_door import NL
from test_mcp_front import home  # noqa: F401  (the fixture)

FORBIDDEN = {"task", "task_file", "text", "answer", "model", "connector",
             "tier", "budget", "by", "place"}


def opened(home, monkeypatch, held=True, hooked=False):
    from agentweft.mcp import window

    tmp_path, said, open_ = home
    config = tmp_path / "claude-config"
    config.mkdir(exist_ok=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    wid = window.prepare(tmp_path / "place", "2.1.332", "haiku", hooked)
    if held:
        window.write_json(window.folder(wid) / "handshake.json",
                          {"window": wid})
    monkeypatch.setenv("AGENTWEFT_WINDOW", wid)
    return wid, open_()


def utter(wid, text):
    """what the heard hook writes for one typed line, written the way the
    hook writes it."""
    from agentweft.mcp import window

    return window.store(wid, text, session="s-1")


def events_of(run):
    from agentweft.runner import door

    return door.of_events(run)


def test_a_held_window_lists_three_tools_and_none_takes_words(home,
                                                              monkeypatch):
    wid, c = opened(home, monkeypatch)
    tools = c.ok("tools/list")["tools"]
    assert [t["name"] for t in tools] == ["run_start", "run_wait",
                                          "run_cancel"]
    start = tools[0]["inputSchema"]
    assert set(start["properties"]) == {"flow", "utterances"}
    assert start["properties"]["flow"]["enum"] == ["f", "g"]
    assert start["additionalProperties"] is False
    for t in tools:
        assert not set(t["inputSchema"]["properties"]) & FORBIDDEN, t


def test_an_unheld_window_takes_the_task_and_still_has_no_answer_tool(
        home, monkeypatch):
    wid, c = opened(home, monkeypatch, held=False)
    tools = c.ok("tools/list")["tools"]
    assert [t["name"] for t in tools] == ["run_start", "run_wait",
                                          "run_cancel"]
    assert set(tools[0]["inputSchema"]["properties"]) == {"flow", "task"}


def test_run_answer_is_no_tool_in_a_window(home, monkeypatch):
    wid, c = opened(home, monkeypatch)
    reply = c.send("tools/call", {"name": "run_answer", "arguments": {
        "run": "x", "question": "x", "option": "answer", "text": "t"}})
    assert reply["error"]["code"] == -32602


def test_a_window_id_with_no_window_behind_it_starts_nothing(home,
                                                             monkeypatch):
    tmp_path, _, open_ = home
    monkeypatch.setenv("AGENTWEFT_WINDOW", "w-20000101-000000")
    c = open_()
    names = [t["name"] for t in c.ok("tools/list")["tools"]]
    assert "run_answer" not in names
    got = c.call("run_start", flow="f", task="paint it")
    assert got["isError"] and "agentweft chat" in got["content"][0]["text"]
    assert not (tmp_path / "runs").exists() or not [
        p for p in (tmp_path / "runs").iterdir()
        if p.is_dir() and not p.name.startswith(".")]


def test_an_unheld_start_records_the_window_s_model_as_the_task_s_writer(
        home, monkeypatch):
    tmp_path, said, _ = home
    wid, c = opened(home, monkeypatch, held=False)
    got = c.call("run_start", flow="f", task="paint it")
    run = got["taskId"]
    c.poll(run, ("input_required",))
    first = events_of(run)[0]
    assert first["data"]["task_by"] == "window-model"
    assert first["data"]["place"] == str((tmp_path / "place").resolve())
    view = c.ok("tasks/get", {"taskId": run})
    asked = c.call("run_wait", run=run)["structuredContent"]
    assert asked["task_by"] == "window-model"
    assert "written by the window's model" in asked["said"]
    assert view["status"] == "input_required"


def test_a_start_in_a_window_takes_no_place_and_no_extra_argument(
        home, monkeypatch, tmp_path):
    wid, c = opened(home, monkeypatch, held=False)
    got = c.call("run_start", flow="f", task="x", place=str(tmp_path))
    assert got["isError"] and "takes" in got["content"][0]["text"]
    wid2, c2 = opened(home, monkeypatch)
    got = c2.call("run_start", flow="f", task="x", utterances=["u-0001"])
    assert got["isError"]


def test_a_dialog_answer_in_a_hooked_window_is_marked(home, monkeypatch):
    tmp_path, said, _ = home
    wid, c = opened(home, monkeypatch, held=False, hooked=True)
    run = c.call("run_start", flow="f", task="paint it")["taskId"]
    asked = c.poll(run, ("input_required",))
    [qid] = list(asked["inputRequests"])
    said.write_text("done b" + NL, encoding="utf-8")
    c.ok("tasks/update", {"taskId": run, "inputResponses": {qid: {
        "action": "accept", "content": {"option": "answer",
                                        "text": "blue"}}}})
    c.poll(run, ("completed", "failed"))
    [answered] = [e for e in events_of(run)
                  if e["type"] == "question.answered"]
    assert answered["data"]["by"] == "operator:dialog-hooked"


def test_a_hook_added_while_the_window_is_open_marks_the_dialog_answer(
        home, monkeypatch):
    tmp_path, said, _ = home
    wid, c = opened(home, monkeypatch, held=False)
    run = c.call("run_start", flow="f", task="paint it")["taskId"]
    asked = c.poll(run, ("input_required",))
    [qid] = list(asked["inputRequests"])
    (tmp_path / "claude-config" / "settings.json").write_text(json.dumps(
        {"hooks": {"Elicitation": [{"hooks": []}]}}), encoding="utf-8")
    said.write_text("done b" + NL, encoding="utf-8")
    c.ok("tasks/update", {"taskId": run, "inputResponses": {qid: {
        "action": "accept", "content": {"option": "answer",
                                        "text": "blue"}}}})
    done = c.poll(run, ("completed", "failed"))
    [answered] = [e for e in events_of(run)
                  if e["type"] == "question.answered"]
    assert answered["data"]["by"] == "operator:dialog-hooked"
    listed = done["result"]["structuredContent"]["decided_for_you"]
    assert [d["by"] for d in listed] == ["operator:dialog-hooked"]


CYRILLIC = "".join(map(chr, (0x43f, 0x440, 0x438, 0x432, 0x456, 0x442)))
TYPED = ("fix the empty case\r\n\tin caf" + chr(0xe9) + " " + CYRILLIC
         + " \"dq\" 'sq' $HOME %PATH%\n<pasted_content>\nline one\r\n"
         "</pasted_content>\n")


def test_the_task_recorded_is_the_typed_bytes(home, monkeypatch):
    from agentweft.runner import door

    tmp_path, said, _ = home
    wid, c = opened(home, monkeypatch)
    uid = utter(wid, TYPED)
    run = c.call("run_start", flow="f", utterances=[uid])["taskId"]
    c.poll(run, ("input_required",))
    kept = door.kept(run).parent / (run + ".task.md")
    assert kept.read_bytes() == TYPED.encode("utf-8")
    first = events_of(run)[0]
    assert first["data"]["task_by"] == "operator:typed"
    asked = c.call("run_wait", run=run)["structuredContent"]
    assert asked["task_by"] == "operator:typed" and "said" not in asked
    seq = [e["seq"] for e in events_of(run)
           if e["type"] == "question.asked"][-1]
    assert asked["marker"] == "[[aw " + run + " " + str(seq) + "]]"


def test_two_messages_make_one_task_in_their_order(home, monkeypatch):
    from agentweft.runner import door

    wid, c = opened(home, monkeypatch)
    a, b = utter(wid, "first"), utter(wid, "second")
    run = c.call("run_start", flow="f", utterances=[b, a])["taskId"]
    kept = door.kept(run).parent / (run + ".task.md")
    assert kept.read_bytes() == b"second\n\nfirst"


@pytest.mark.parametrize("ids", [["u-0009"], [], "u-0001", ["u-0001",
                                                             "u-0001"]])
def test_an_id_this_window_does_not_hold_starts_nothing(home, monkeypatch,
                                                        ids):
    tmp_path, _, _ = home
    wid, c = opened(home, monkeypatch)
    utter(wid, "paint it")
    got = c.call("run_start", flow="f", utterances=ids)
    assert got["isError"], got
    assert not [p for p in (tmp_path / "runs").iterdir()
                if p.is_dir() and not p.name.startswith(".")]


def test_another_window_s_message_or_an_edited_line_starts_nothing(
        home, monkeypatch):
    from agentweft.mcp import window

    tmp_path, _, open_ = home
    other = window.prepare(tmp_path / "place", "2.1.332", "haiku")
    uid = utter(other, "paint it")
    wid, c = opened(home, monkeypatch)
    assert c.call("run_start", flow="f", utterances=[uid])["isError"]
    mine = utter(wid, "paint it")
    path = window.folder(wid) / "utterances.jsonl"
    path.write_text(path.read_text(encoding="utf-8").replace(
        "paint it", "paint it red"), encoding="utf-8")
    got = c.call("run_start", flow="f", utterances=[mine])
    assert got["isError"] and "digest" in got["content"][0]["text"]


def test_a_typed_line_starts_one_run_only(home, monkeypatch):
    from agentweft.mcp import window

    tmp_path, _, _ = home
    wid, c = opened(home, monkeypatch)
    uid = utter(wid, "paint it")
    run = c.call("run_start", flow="f", utterances=[uid])["taskId"]
    again = c.call("run_start", flow="f", utterances=[uid])
    assert again["isError"] and "taken already" in again["content"][0]["text"]
    assert window.attached(wid) == [run]
    assert window.taken_ids(wid, run) == [uid]
    fresh = utter(wid, "paint it")
    assert window.task_of(wid, [fresh]) == "paint it"
    assert not window.is_taken(wid, fresh)


def test_a_start_whose_leg_cannot_be_spawned_spends_no_line(home,
                                                            monkeypatch):
    from agentweft.mcp import server, window
    from agentweft.runner import door

    wid, c = opened(home, monkeypatch)
    uid = utter(wid, "paint it")

    def broken(*a, **k):
        raise OSError(12, "not enough memory")

    monkeypatch.setattr(door, "start", broken)
    monkeypatch.setattr(server, "allowed", lambda: ["f"])
    with pytest.raises(OSError):
        server.window_start({"flow": "f", "utterances": [uid]}, {}, False,
                            window.current())
    assert not window.is_taken(wid, uid)
    assert window.attached(wid) == []


def legs_here(home, monkeypatch):
    """the legs a hook starts in this process take the test's runs and
    flows, as the server's do."""
    from agentweft.runner import door, prompts

    from test_door import REPO

    tmp_path, _, _ = home
    monkeypatch.setenv("PYTHONPATH", str(REPO))
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(tmp_path / "connectors.yml"))
    monkeypatch.setattr(door, "LAUNCH", [sys.executable,
                                         str(tmp_path / "boot.py"),
                                         str(tmp_path / "runs")])
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])


def heard(wid, text):
    import io

    from agentweft.mcp import window

    out = io.BytesIO()
    window.heard(["--window", wid], stdin=io.BytesIO(json.dumps(
        {"prompt": text}).encode("utf-8")), stdout=out)
    return json.loads(out.getvalue())["hookSpecificOutput"][
        "additionalContext"]


def test_a_typed_answer_is_the_operator_s_and_carries_the_run_on(
        home, monkeypatch):
    from agentweft.mcp import window
    from agentweft.orchestrate import decisions

    tmp_path, said, _ = home
    legs_here(home, monkeypatch)
    wid, c = opened(home, monkeypatch)
    told = heard(wid, "request: only before the question")
    assert "answered" not in told
    run = c.call("run_start", flow="f",
                 utterances=[utter(wid, "paint it")])["taskId"]
    c.poll(run, ("input_required",))
    said.write_text("done b" + NL, encoding="utf-8")
    assert "answered" not in heard(wid, "what colour was it again?")
    told = heard(wid, "answer: blue")
    assert "answered the open question of run " + run in told
    done = c.poll(run, ("completed", "failed"))
    assert done["status"] == "completed"
    [answered] = [e for e in events_of(run)
                  if e["type"] == "question.answered"]
    assert answered["data"]["by"] == "operator:typed"
    assert decisions.read(tmp_path / "place")[-1].decided == \
        "ruling for b.md: blue"
    kept = window.read_jsonl(window.folder(wid) / "utterances.jsonl")
    assert [k["prompt"] for k in kept][-1] == "answer: blue"
    got = c.call("run_start", flow="f", utterances=[kept[-1]["id"]])
    assert got["isError"] and "taken already" in got["content"][0]["text"]


def test_a_marker_shows_the_record_s_words(home, monkeypatch):
    import io

    from agentweft.mcp import window

    tmp_path, said, _ = home
    wid, c = opened(home, monkeypatch)
    run = c.call("run_start", flow="f",
                 utterances=[utter(wid, "paint it")])["taskId"]
    asked = c.poll(run, ("input_required",))
    marker = c.call("run_wait", run=run)["structuredContent"]["marker"]
    out = io.BytesIO()
    window.shown(["--window", wid], stdin=io.BytesIO(json.dumps(
        {"delta": "the run asks:\n" + marker + "\n"}).encode("utf-8")),
        stdout=out)
    shown = json.loads(out.getvalue())["hookSpecificOutput"]["displayContent"]
    seq = int(marker.rstrip("]").split()[-1])
    assert shown == "window: the run asks:\n" + window.said_of(run, seq) + "\n"
    assert "which colour?" in shown and "b asks" in shown
    assert asked["status"] == "input_required"


def test_a_window_opened_again_carries_on_with_the_runs_left_in_its_folder(
        home, monkeypatch):
    import io

    from agentweft.mcp import window

    tmp_path, said, open_ = home
    monkeypatch.delenv("AGENTWEFT_WINDOW", raising=False)
    other = open_()
    run = other.call("run_start", flow="g", task="paint it",
                     place=str(tmp_path / "place"))["taskId"]
    other.poll(run, ("input_required",))
    wid, c = opened(home, monkeypatch, held=False)
    out = io.BytesIO()
    window.hello(["--window", wid], stdin=io.BytesIO(b'{"source": "startup"}'),
                 stdout=out)
    told = json.loads(out.getvalue())["hookSpecificOutput"][
        "additionalContext"]
    assert "run " + run + " is input required here" in told
    assert c.call("run_wait", run=run)["structuredContent"]["status"] == \
        "input_required"
    assert run in window.attached(wid)


def test_the_window_end_to_end_with_its_hooks_run_as_claude_code_runs_them(
        home, monkeypatch):
    """the launcher's files, then each hook as a process from its settings
    entry (`agentweft window <verb> --window <id>`, scripted stdin), the
    server from its MCP entry's environment, a stub run to its question and
    a typed answer to its end. no Claude Code, no model."""
    import subprocess

    from agentweft.mcp import window
    from test_door import REPO

    tmp_path, said, open_ = home
    wid = window.prepare(tmp_path / "place", "2.1.332", "haiku")
    settings = json.loads((window.folder(wid) / "settings.json").read_text(
        encoding="utf-8"))
    entry = json.loads((window.folder(wid) / "mcp.json").read_text(
        encoding="utf-8"))["mcpServers"]["agentweft"]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    # the flows come from the operator's file, as an installed hook finds
    # them; the hook's own folder, the place, holds none
    (tmp_path / "connectors.yml").write_text(
        "version: 1" + NL + "mcp:" + NL + "  flows: [f, g]" + NL
        + "  flows_root: " + json.dumps(str(tmp_path / "flows")) + NL,
        encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8",
               AGENTWEFT_CONNECTORS=str(tmp_path / "connectors.yml"))
    # what `-m agentweft` is in this test: the test's runs, and the legs a
    # hook starts take them too
    (tmp_path / "hook.py").write_text(
        "import sys" + NL + "from pathlib import Path" + NL
        + "from agentweft.runner import state, door" + NL
        + "state.RUNS = Path(sys.argv.pop(1))" + NL
        + "door.LAUNCH = [sys.executable, sys.argv.pop(1), str(state.RUNS)]"
        + NL + "from agentweft.runner.cli import entrypoint" + NL
        + "sys.exit(entrypoint())" + NL, encoding="utf-8")
    assert not (tmp_path / "place" / "flows").exists()

    def run_hook(event, payload):
        [group] = settings["hooks"][event]
        [hook] = group["hooks"]
        assert hook["args"][:2] == ["-m", "agentweft"]
        argv = [sys.executable, str(tmp_path / "hook.py"),
                str(tmp_path / "runs"),
                str(tmp_path / "boot.py")] + hook["args"][2:]
        r = subprocess.run(argv, input=json.dumps(payload).encode("utf-8"),
                           capture_output=True, env=env, timeout=60,
                           creationflags=flags, cwd=str(tmp_path / "place"))
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout.decode("ascii")) if r.stdout else None

    run_hook("SessionStart", {"session_id": "s", "source": "startup",
                              "agent_type": "agentweft:lead"})
    for k, v in entry["env"].items():
        monkeypatch.setenv(k, v)
    c = open_()
    assert [t["name"] for t in c.ok("tools/list")["tools"]] == [
        "run_start", "run_wait", "run_cancel"]
    got = run_hook("UserPromptSubmit", {"prompt": TYPED})
    [uid] = re.findall(r"u-[0-9]+", got["hookSpecificOutput"][
        "additionalContext"])
    shown = run_hook("PreToolUse", {
        "tool_name": "mcp__agentweft__run_start",
        "tool_input": {"flow": "f", "utterances": [uid]}})
    assert uid in shown["systemMessage"] and set(shown) == {"systemMessage"}
    run = c.call("run_start", flow="f", utterances=[uid])["taskId"]
    c.poll(run, ("input_required",))
    said.write_text("done b" + NL, encoding="utf-8")
    got = run_hook("UserPromptSubmit", {"prompt": "answer: blue"})
    assert "answered" in got["hookSpecificOutput"]["additionalContext"]
    done = c.poll(run, ("completed", "failed"))
    assert done["status"] == "completed"
    marker = done["result"]["structuredContent"]["marker"]
    got = run_hook("MessageDisplay", {"delta": marker + "\n", "final": True})
    assert "run " + run + " completed" in got["hookSpecificOutput"][
        "displayContent"]
    assert [e["data"]["task_by"] for e in events_of(run)
            if e["type"] == "run.started"] == ["operator:typed"]


def test_a_window_waits_on_and_cancels_only_its_own_runs(home, monkeypatch):
    tmp_path, said, open_ = home
    monkeypatch.delenv("AGENTWEFT_WINDOW", raising=False)
    other = open_()
    run = other.call("run_start", flow="g", task="paint it",
                     place=str(tmp_path / "place"))["taskId"]
    other.poll(run, ("input_required",))
    wid, c = opened(home, monkeypatch)
    for name in ("run_wait", "run_cancel"):
        got = c.call(name, run=run)
        assert got["isError"] and "not a run of this window" in \
            got["content"][0]["text"]
    assert other.ok("tasks/get", {"taskId": run})["status"] == \
        "input_required"
