"""the MCP server on revision 2026-07-28, driven over stdio by a scripted
client the way Claude Code drives it: discovery, the tool list, a run as a
task polled to its question, the answer through tasks/update, the same run
without the tasks extension (a park as an input_required result and the
retry), the older handshake, cancel, and a server started fresh answering
for a leg it did not start. every step is the stub provider; no model."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.orchestrate import decisions
from test_door import BOOT, NL, REPO, fake

SERVE = ("import sys" + NL + "from pathlib import Path" + NL
         + "from agentweft.runner import state, door, prompts" + NL
         + "state.RUNS = Path(sys.argv[1])" + NL
         + "prompts.FLOW_ROOT[0] = sys.argv[2]" + NL
         + "door.LAUNCH = [sys.executable, sys.argv[3], sys.argv[1]]" + NL
         + "import os" + NL
         + "if os.environ.get('SERVER_KILLS_NOTHING'):" + NL
         + "    from agentweft.runner import tree" + NL
         + "    tree.kill = lambda *a, **k: False" + NL
         + "from agentweft.mcp import server" + NL
         + "server.POLL_MS = 200" + NL
         + "sys.exit(server.serve())" + NL)
PROTOCOL = "2026-07-28"
TASKS = "io.modelcontextprotocol/tasks"


class Client(object):
    """one stdio server process and the requests sent to it."""

    def __init__(self, home, tasks=True, elicit=True, name="test-client",
                 env=None):
        self.home, self.tasks, self.elicit, self.name = home, tasks, elicit, \
            name
        self.n = 0
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8",
                   AGENTWEFT_CONNECTORS=str(home / "connectors.yml"),
                   # the server reads Claude Code's user settings at each
                   # answer; never the machine's own
                   CLAUDE_CONFIG_DIR=str(home / "claude-config"),
                   **(env or {}))
        self.err = open(home / ("server-%d.err" % id(self)), "wb")
        self.proc = subprocess.Popen(
            [sys.executable, str(home / "serve.py"), str(home / "runs"),
             str(home / "flows"), str(home / "boot.py")],
            cwd=str(home), env=env, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=self.err)

    def meta(self):
        caps = {}
        if self.elicit:
            caps["elicitation"] = {"form": {}}
        if self.tasks:
            caps["extensions"] = {TASKS: {}}
        return {"io.modelcontextprotocol/protocolVersion": PROTOCOL,
                "io.modelcontextprotocol/clientInfo": {"name": self.name,
                                                       "version": "1"},
                "io.modelcontextprotocol/clientCapabilities": caps}

    def send(self, method, params=None, meta=True):
        self.n = self.n + 1
        params = dict(params or {})
        if meta:
            params["_meta"] = self.meta()
        msg = {"jsonrpc": "2.0", "id": self.n, "method": method,
               "params": params}
        self.proc.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        assert line, "the server closed its output"
        reply = json.loads(line.decode("utf-8"))
        assert reply["id"] == self.n
        return reply

    def ok(self, method, params=None, meta=True):
        reply = self.send(method, params, meta)
        if "result" not in reply:
            self.err.flush()
            said = Path(self.err.name).read_text(encoding="utf-8",
                                                 errors="replace")
            raise AssertionError(json.dumps(reply) + "\n" + said[-3000:])
        return reply["result"]

    def call(self, name, **args):
        return self.ok("tools/call", {"name": name, "arguments": args})

    def poll(self, task, until, secs=60):
        end = time.monotonic() + secs
        while True:
            got = self.ok("tasks/get", {"taskId": task})
            if got["status"] in until:
                return got
            assert got["status"] == "working", got
            assert time.monotonic() < end, got
            time.sleep(0.2)

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(20)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()
            self.proc.wait(20)
        self.err.close()


@pytest.fixture
def home(tmp_path, monkeypatch):
    (tmp_path / "boot.py").write_text(BOOT, encoding="utf-8")
    (tmp_path / "serve.py").write_text(SERVE, encoding="utf-8")
    (tmp_path / "connectors.yml").write_text(
        "version: 1" + NL + "mcp:" + NL + "  flows: [f, g]" + NL,
        encoding="utf-8")
    (tmp_path / "place").mkdir()
    said = tmp_path / "b-says.txt"
    said.write_text("NEEDS: which colour?" + NL, encoding="utf-8")
    for name in ("f", "g"):
        d = tmp_path / "flows" / name
        d.mkdir(parents=True)
        body = "name: " + name + NL + "steps:" + NL
        for role in ("a", "b"):
            body = body + "  - role: " + role + NL + "    prompt: " + role \
                + ".md" + NL
            (d / (role + ".md")).write_text("you are " + role + ". {TASK}"
                                            + NL, encoding="utf-8")
        (d / "flow.yaml").write_text(body + fake({"a.md": ["done a"]},
                                                 file=said), encoding="utf-8")
    monkeypatch.setattr("agentweft.runner.state.RUNS", tmp_path / "runs")
    clients = []

    def open_(**kw):
        c = Client(tmp_path, **kw)
        clients.append(c)
        return c

    yield tmp_path, said, open_
    for c in clients:
        c.close()


def data(got):
    """-> what a result carries for the session: a claude-code result
    carries it as text below its one line."""
    from agentweft.mcp import server

    return server.unfolded(got)


def events_of(home, run):
    from agentweft.runner import door

    return door.of_events(run)


def test_discovery_and_the_tool_list(home):
    tmp_path, _, open_ = home
    c = open_()
    found = c.ok("server/discover")
    assert found["resultType"] == "complete"
    assert found["supportedVersions"] == [PROTOCOL]
    assert TASKS in found["capabilities"]["extensions"]
    assert found["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == \
        "agentweft"
    tools = c.ok("tools/list")["tools"]
    assert [t["name"] for t in tools] == ["run_start", "run_wait",
                                          "run_answer", "run_cancel",
                                          "run_offer"]
    start = tools[0]["inputSchema"]["properties"]
    assert start["flow"]["enum"] == ["f", "g"]
    for t in tools:
        names = set(t["inputSchema"]["properties"])
        assert not names & {"model", "connector", "tier", "budget", "by"}


def test_a_request_with_no_version_or_another_one_is_refused(home):
    tmp_path, _, open_ = home
    c = open_()
    reply = c.send("tools/list", meta=False)
    assert reply["error"]["code"] == -32602
    c.n = c.n + 1
    msg = {"jsonrpc": "2.0", "id": c.n, "method": "tools/list", "params": {
        "_meta": dict(c.meta(), **{
            "io.modelcontextprotocol/protocolVersion": "1900-01-01"})}}
    c.proc.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
    c.proc.stdin.flush()
    reply = json.loads(c.proc.stdout.readline().decode("utf-8"))
    assert reply["error"]["code"] == -32022
    assert PROTOCOL in reply["error"]["data"]["supported"]


def test_a_run_as_a_task_polled_to_its_question_and_answered(home):
    tmp_path, said, open_ = home
    c = open_()
    place = tmp_path / "place"
    got = c.call("run_start", flow="f", task="paint it", place=str(place))
    assert got["resultType"] == "task" and got["status"] == "working"
    run = got["taskId"]
    asked = c.poll(run, ("input_required",))
    [(qid, request)] = asked["inputRequests"].items()
    assert request["method"] == "elicitation/create"
    form = request["params"]["requestedSchema"]
    assert form["required"] == ["text"] and "option" not in form["properties"]
    assert "which colour?" in request["params"]["message"]
    fresh = open_()
    assert fresh.ok("tasks/get", {"taskId": run})["status"] == \
        "input_required"
    said.write_text("done b" + NL, encoding="utf-8")
    ack = c.ok("tasks/update", {"taskId": run, "inputResponses": {
        qid: {"action": "accept",
              "content": {"option": "answer", "text": "blue"}}}})
    assert ack["resultType"] == "complete"
    assert set(ack) == {"resultType", "_meta"}
    done = c.poll(run, ("completed", "failed"))
    assert done["status"] == "completed"
    assert done["result"]["structuredContent"]["status"] == "completed"
    assert decisions.read(place)[-1].decided == "ruling for b.md: blue"
    [answered] = [e for e in events_of(tmp_path, run)
                  if e["type"] == "question.answered"]
    assert answered["data"]["by"] == "operator:dialog"
    first = events_of(tmp_path, run)[0]
    assert first["data"]["task_by"] == "agent:test-client"


def test_an_answer_utf_8_cannot_hold_is_refused_and_the_run_stays_open(
        home):
    tmp_path, said, open_ = home
    c = open_()
    place = tmp_path / "place"
    run = c.call("run_start", flow="f", task="paint it",
                 place=str(place))["taskId"]
    asked = c.poll(run, ("input_required",))
    [(qid, _)] = asked["inputRequests"].items()
    half = c.send("tasks/update", {"taskId": run, "inputResponses": {
        qid: {"action": "accept",
              "content": {"option": "answer", "text": "blue \ud800"}}}})
    assert half["error"]["code"] == -32602
    relayed = c.call("run_answer", run=run, text="blue \ud800")
    assert relayed["isError"] is True
    said.write_text("done b" + NL, encoding="utf-8")
    c.ok("tasks/update", {"taskId": run, "inputResponses": {
        qid: {"action": "accept",
              "content": {"option": "answer", "text": "blue"}}}})
    assert c.poll(run, ("completed", "failed"))["status"] == "completed"


def test_a_task_utf_8_cannot_hold_is_refused_and_holds_no_place(home):
    tmp_path, said, open_ = home
    c = open_()
    place = tmp_path / "place"
    got = c.call("run_start", flow="f", task="paint \ud800",
                 place=str(place))
    assert got["isError"] is True
    again = c.call("run_start", flow="f", task="paint it", place=str(place))
    assert again["resultType"] == "task" and again["status"] == "working"


def test_without_the_tasks_extension_a_park_is_an_input_required_result(
        home):
    tmp_path, said, open_ = home
    c = open_(tasks=False)
    got = c.call("run_start", flow="f", task="paint it",
                 place=str(tmp_path / "place"))
    assert got["resultType"] == "input_required"
    [(qid, _)] = got["inputRequests"].items()
    said.write_text("done b" + NL, encoding="utf-8")
    done = c.ok("tools/call", {
        "name": "run_start", "arguments": {
            "flow": "f", "task": "paint it", "place": str(tmp_path / "place")},
        "inputResponses": {qid: {"action": "accept", "content": {
            "option": "answer", "text": "green"}}},
        "requestState": got["requestState"]})
    assert done.get("structuredContent", {}).get("status") == "completed", \
        done
    assert decisions.read(tmp_path / "place")[-1].decided == \
        "ruling for b.md: green"


def test_the_older_handshake_gets_the_question_as_data_and_a_relayed_answer(
        home):
    tmp_path, said, open_ = home
    c = open_()
    init = c.ok("initialize", {"protocolVersion": "2025-06-18"}, meta=False)
    assert init["protocolVersion"] == "2025-06-18"
    got = c.ok("tools/call", {"name": "run_start", "arguments": {
        "flow": "f", "task": "paint it", "place": str(tmp_path / "place")}},
        meta=False)
    view = got["structuredContent"]
    assert view["status"] == "input_required"
    [q] = view["questions"]
    said.write_text("done b" + NL, encoding="utf-8")
    c.ok("tools/call", {"name": "run_answer", "arguments": {
        "run": view["run"], "question": q["id"], "option": "answer",
        "text": "red"}}, meta=False)
    done = c.ok("tools/call", {"name": "run_wait",
                               "arguments": {"run": view["run"]}}, meta=False)
    assert done["structuredContent"]["status"] == "completed"
    [answered] = [e for e in events_of(tmp_path, view["run"])
                  if e["type"] == "question.answered"]
    assert answered["data"]["by"] == "relayed:mcp-client"
    assert done["structuredContent"]["relayed"][0]["by"] == \
        "relayed:mcp-client"


def test_a_client_named_like_the_operator_still_records_a_relay(home):
    from agentweft.mcp import server

    for name in ("operator:cli", "lead", "operator:dialog", ""):
        by = "relayed:" + server.client_of({"_meta": {
            "io.modelcontextprotocol/clientInfo": {"name": name}}})
        assert by.startswith("relayed:") and ":" not in by[len("relayed:"):]


def acked(got):
    """the revision's CancelTaskResult: an empty acknowledgement."""
    assert got["resultType"] == "complete", got
    assert set(got) == {"resultType", "_meta"}, got


def watched_by(tmp_path, notes=None):
    from test_door_stop import Watched

    notes = notes or tmp_path / "no-gate.txt"
    if not notes.exists():
        notes.write_text("", encoding="utf-8")
    return Watched(notes)


def test_cancel_closes_a_parked_task(home):
    tmp_path, _, open_ = home
    c = open_()
    watched = watched_by(tmp_path)
    try:
        run = c.call("run_start", flow="f", task="paint it",
                     place=str(tmp_path / "place"))["taskId"]
        watched.runs.append(run)
        c.poll(run, ("input_required",))
        acked(c.ok("tasks/cancel", {"taskId": run}))
        assert c.ok("tasks/get", {"taskId": run})["status"] == "cancelled"
        # a run that has ended is acknowledged the same way
        acked(c.ok("tasks/cancel", {"taskId": run}))
        tool = c.call("run_cancel", run=run)
        assert not tool["isError"]
        assert tool["structuredContent"]["status"] == "cancelled"
        assert watched.lies == []
    finally:
        watched.end()


def test_the_task_methods_need_the_tasks_extension(home):
    tmp_path, _, open_ = home
    c = open_()
    run = c.call("run_start", flow="f", task="paint it",
                 place=str(tmp_path / "place"))["taskId"]
    c.poll(run, ("input_required",))
    bare = open_(tasks=False)
    for method, params in (("tasks/get", {"taskId": run}),
                           ("tasks/update", {"taskId": run,
                                             "inputResponses": {}}),
                           ("tasks/cancel", {"taskId": run})):
        reply = bare.send(method, params)
        assert reply["error"]["code"] == -32021, reply
        assert TASKS in reply["error"]["data"]["requiredCapabilities"][
            "extensions"]
    assert c.ok("tasks/get", {"taskId": run})["status"] == "input_required"
    reply = c.send("tasks/cancel", {"taskId": "no-such-run"})
    assert reply["error"]["code"] == -32602, reply


def test_a_path_given_as_a_run_s_id_is_no_run_whatever_stands_there(home):
    import shutil

    tmp_path, _, open_ = home
    c = open_()
    run = c.call("run_start", flow="f", task="paint it",
                 place=str(tmp_path / "place"))["taskId"]
    asked = c.poll(run, ("input_required",))
    [qid] = asked["inputRequests"]
    away = tmp_path / ("aw" + chr(0xE4) + "y two")
    shutil.copytree(tmp_path / "runs" / run, away / run)
    for given in (str(away / run), (away / run).as_posix(),
                  "../" + away.name + "/" + run,
                  "..\\" + away.name + "\\" + run, run + "/../" + run,
                  run + "/"):
        for tool, args in (("run_wait", {}), ("run_cancel", {}),
                           ("run_answer", {"question": qid,
                                           "text": "blue"})):
            got = c.call(tool, run=given, **args)
            assert got["isError"] is True, (tool, given, got)
            assert given + " is no run here" in got["content"][0]["text"], got
        for method in ("tasks/get", "tasks/update", "tasks/cancel"):
            reply = c.send(method, {"taskId": given, "inputResponses": {}})
            assert reply.get("error", {}).get("message") == \
                "unknown task id", (method, given, reply)
        reply = c.send("tools/call", {
            "name": "run_start", "arguments": {}, "inputResponses": {},
            "requestState": json.dumps({"run": given, "question": qid})})
        assert "not one this server wrote" in reply.get("error", {}).get(
            "message", ""), (given, reply)
        reply = c.send("resources/read", {"uri": "flows://run/" + given})
        assert "no such run" in reply["error"]["message"], (given, reply)
    assert c.ok("tasks/get", {"taskId": run})["status"] == "input_required"


def gated(tmp_path):
    """a flow `h` whose first step waits in a gate command that notes its
    pid, allowed beside f and g; -> the notes file."""
    from test_door_stop import BOOT as STOP_BOOT

    import leg_stub

    notes = tmp_path / "gate-pids.txt"
    gate = leg_stub.noting_gate(notes)
    d = tmp_path / "flows" / "h"
    d.mkdir(parents=True)
    (d / "a.md").write_text("you are a. {TASK}" + NL, encoding="utf-8")
    (d / "flow.yaml").write_text(NL.join([
        "name: h", "steps:", "  - role: a", "    prompt: a.md",
        "    gates:", "      - gate: command",
        "        command: " + json.dumps([sys.executable, "-c", gate]),
        fake({"a.md": ["done a"]})]), encoding="utf-8")
    (tmp_path / "connectors.yml").write_text(
        "version: 1" + NL + "mcp:" + NL + "  flows: [f, g, h]" + NL,
        encoding="utf-8")
    (tmp_path / "boot.py").write_text(STOP_BOOT, encoding="utf-8")
    return notes


def gate_pids(notes):
    import leg_stub

    return [pid for pid, _ in leg_stub.noted_in(notes, "gate")]


def put_down(run, notes):
    from agentweft.runner import tree

    import leg_stub

    kept = leg_stub.Kept()
    said = tree.registered(run) or {}
    kept.see(said.get("pid"), said.get("born"))
    for pid, when in leg_stub.noted_in(notes, "gate"):
        kept.see(pid, when)
    tree.kill(run)
    for pid in list(kept.born):
        kept.put_down(pid)
    end = time.monotonic() + 10
    while time.monotonic() < end and kept.live():
        time.sleep(0.05)
    assert kept.live() == []


def started_gate(c, tmp_path, notes):
    run = c.call("run_start", flow="h", task="paint it",
                 place=str(tmp_path / "place"))["taskId"]
    end = time.monotonic() + 60
    while not gate_pids(notes):
        assert time.monotonic() < end, c.ok("tasks/get", {"taskId": run})
        time.sleep(0.1)
    return run


def test_a_cancel_not_done_in_its_wait_says_working_then_settles(home):
    import leg_stub

    tmp_path, _, open_ = home
    notes = gated(tmp_path)
    c = open_(env={"LEG_DEAF": "1", "AGENTWEFT_ASKED_WAIT": "4",
                   "AGENTWEFT_KILLED_WAIT": "2"})
    watched = watched_by(tmp_path, notes)
    run = started_gate(c, tmp_path, notes)
    watched.runs.append(run)
    try:
        acked(c.ok("tasks/cancel", {"taskId": run}))
        got = c.ok("tasks/get", {"taskId": run})
        assert got["status"] == "working", got
        assert got["statusMessage"].startswith("asked to stop"), got
        done = c.poll(run, ("cancelled",), secs=30)
        assert done["status"] == "cancelled"
        assert not [p for p in gate_pids(notes) if leg_stub.up(p)]
        assert watched.lies == []
    finally:
        try:
            watched.end()
        finally:
            put_down(run, notes)


def test_a_run_still_running_after_its_tree_was_ended_says_its_pids_on_get(
        home):
    tmp_path, _, open_ = home
    notes = gated(tmp_path)
    c = open_(env={"LEG_DEAF": "1", "LEG_NO_DEADLINE": "1",
                   "AGENTWEFT_ASKED_WAIT": "1", "AGENTWEFT_KILLED_WAIT": "1",
                   "SERVER_KILLS_NOTHING": "1"})
    run = started_gate(c, tmp_path, notes)
    try:
        acked(c.ok("tasks/cancel", {"taskId": run}))
        got = c.ok("tasks/get", {"taskId": run})
        assert got["status"] == "working", got
        assert got["statusMessage"].startswith("asked to stop"), got
        for pid in gate_pids(notes):
            assert str(pid) in got["statusMessage"], got
        tool = c.call("run_cancel", run=run)
        assert tool["isError"] and "still runs" in tool["content"][0]["text"]
    finally:
        put_down(run, notes)


def test_a_flow_off_the_list_and_a_place_outside_are_refused(home, tmp_path):
    _, _, open_ = home
    c = open_()
    got = c.call("run_start", flow="weekly-digest", task="x",
                 place=str(tmp_path / "place"))
    assert got["isError"] and "not a flow this server starts" in \
        got["content"][0]["text"]
    got = c.call("run_start", flow="f", task="x",
                 place=str(tmp_path.parent))
    assert got["isError"] and "outside" in got["content"][0]["text"]
    assert not (tmp_path / "runs").exists() or not [
        p for p in (tmp_path / "runs").iterdir()
        if p.is_dir() and not p.name.startswith(".")]


def test_a_start_the_flow_refuses_reaches_the_client_in_words(home):
    tmp_path, _, open_ = home
    c = open_(tasks=False)
    got = c.call("run_start", flow="f", place=str(tmp_path / "place"))
    view = got["structuredContent"]
    assert got["isError"] and view["status"] == "failed", got
    assert "takes a task" in view["head"], view
    assert "Traceback" not in json.dumps(got)


# what Claude Code 2.1.332 sent on every request to a stdio server in a
# headless session (written down from its wire log on 2026-12-03): the
# revision, roots and form and url elicitation, and no tasks extension
CLAUDE_CODE_META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {
        "roots": {"listChanged": True},
        "elicitation": {"form": {}, "url": {}}}}


def test_claude_code_s_recorded_requests_get_the_plain_call_tier(home):
    tmp_path, said, open_ = home
    c = open_()
    c.meta = lambda: dict(CLAUDE_CODE_META)
    assert c.ok("server/discover")["supportedVersions"] == [PROTOCOL]
    assert [t["name"] for t in c.ok("tools/list")["tools"]][0] == "run_start"
    got = c.call("run_start", flow="f", task="paint it",
                 place=str(tmp_path / "place"))
    assert got["resultType"] == "input_required", got
    [(qid, request)] = got["inputRequests"].items()
    assert request["method"] == "elicitation/create"
    assert request["params"]["mode"] == "form"
    assert json.loads(got["requestState"])["question"] == qid


def test_claude_code_gets_a_park_inside_the_start_s_wait_as_a_picker(home):
    tmp_path, said, open_ = home
    c = open_(tasks=False, name="claude-code")
    got = c.call("run_start", flow="f", task="paint it",
                 place=str(tmp_path / "place"))
    assert got.get("resultType") != "input_required", got
    view = data(got)
    assert view["status"] == "input_required"
    assert view["ask"]["words"] == {
        "question": "which colour?", "answers": [],
        "say": "which colour?\nthe run is waiting for it: type it here and"
        " press Enter"}
    said.write_text("done b" + NL, encoding="utf-8")
    sent = c.call("run_answer", run=view["run"], question=view["question"],
                  picked="green")
    assert not sent["isError"], sent
    done = c.call("run_wait", run=view["run"])
    assert data(done)["status"] == "completed", done
    assert decisions.read(tmp_path / "place")[-1].decided == \
        "ruling for b.md: green"
    [answered] = [e for e in events_of(tmp_path, view["run"])
                  if e["type"] == "question.answered"]
    assert answered["data"]["by"] == "relayed:claude-code"


def opened_older(c, version="2.1.354", **info):
    """the older handshake, which carries the client's name and nothing
    after it does. -> what the server told the session."""
    return c.ok("initialize", {
        "protocolVersion": "2025-11-25", "capabilities": {},
        "clientInfo": dict({"name": c.name, "version": version}, **info)},
        meta=False)["instructions"]


def test_claude_code_gets_its_picker_over_the_older_handshake_too(home):
    tmp_path, said, open_ = home
    said.write_text("NEEDS: is it red? Options are yes, no" + NL,
                    encoding="utf-8")
    c = open_(name="claude-code")
    opened_older(c)

    def call(name, **args):
        return c.ok("tools/call", {"name": name, "arguments": args},
                    meta=False)
    got = call("run_start", flow="f", task="paint it",
               place=str(tmp_path / "place"))
    view = data(got)
    assert [o["label"] for o in view["ask"]["picker"]["options"]] == [
        "yes", "no"], got
    said.write_text("done b" + NL, encoding="utf-8")
    assert not call("run_answer", run=view["run"], question=view["question"],
                    picked="yes")["isError"]
    assert data(call("run_wait", run=view["run"]))["status"] == "completed"
    seen = events_of(tmp_path, view["run"])
    assert seen[0]["data"]["task_by"] == "agent:claude-code"
    [answered] = [e for e in seen if e["type"] == "question.answered"]
    assert answered["data"]["by"] == "relayed:claude-code"


def test_a_client_that_opens_the_older_way_is_told_the_way_out(home):
    tmp_path, _, open_ = home
    file = tmp_path / "claude-config" / "state" / "mcp-discover-verdicts.json"
    said = opened_older(open_(name="claude-code"))
    assert "tell the operator this once" in said
    assert "close the session and open it again" in said
    assert "delete" not in said
    file.parent.mkdir(parents=True)
    file.write_text("{}", encoding="utf-8")
    said = opened_older(open_(name="claude-code"))
    assert 'delete "' + file.as_posix() + '"' in said
    for name, version in (("claude-code", "2.1.200"), ("other", "1")):
        assert "older way" not in opened_older(open_(name=name), version)
    new = open_(name="claude-code").ok("server/discover")["instructions"]
    assert "older way" not in new


@pytest.mark.parametrize("info", [None, "x", {"name": 3}, {"name": "a:b"}])
def test_an_older_handshake_with_no_readable_name_still_opens(home, info):
    c = home[2]()
    got = c.ok("initialize", {"clientInfo": info}, meta=False)
    assert "older way" not in got["instructions"]
    assert c.ok("tools/list", meta=False)["tools"]


def test_claude_code_asks_every_part_and_sends_their_answers_as_one(home):
    tmp_path, said, open_ = home
    said.write_text("NEEDS: is it red? Options are yes, no" + NL + NL
                    + "NEEDS: is it round? Options are yes, no" + NL,
                    encoding="utf-8")
    c = open_(tasks=False, name="claude-code")
    got = c.call("run_start", flow="f", task="paint it",
                 place=str(tmp_path / "place"))
    view = data(got)
    pickers = view["ask"]["pickers"]
    assert [p["question"] for p in pickers] == [
        "1. is it red? Options are yes, no",
        "2. is it round? Options are yes, no"], view
    assert [[o["label"] for o in p["options"]] for p in pickers] == [
        ["yes", "no"], ["yes", "no"]]
    said.write_text("done b" + NL, encoding="utf-8")
    sent = c.call("run_answer", run=view["run"], question=view["question"],
                  parts=[{"picked": "yes"}, {"picked": "no"}])
    assert not sent["isError"], sent
    done = c.call("run_wait", run=view["run"])
    assert data(done)["status"] == "completed", done
    ruled = decisions.read(tmp_path / "place")[-1]
    assert ruled.decided == "ruling for b.md: 1. yes; 2. no"
    assert "1. yes\n2. no" in ruled.why


def test_claude_code_s_task_ends_at_the_question_and_the_answer_opens_another(
        home):
    tmp_path, said, open_ = home
    c = open_(name="claude-code")
    got = c.call("run_start", flow="f", task="paint it",
                 place=str(tmp_path / "place"))
    assert got["resultType"] == "task" and got["status"] == "working", got
    run = got["taskId"]
    assert run in got["statusMessage"]
    asked = c.poll(run, ("completed", "failed", "input_required"))
    assert asked["status"] == "completed", asked
    view = data(asked["result"])
    assert view["ask"]["words"]["question"] == "which colour?"
    said.write_text("done b" + NL, encoding="utf-8")
    sent = c.call("run_answer", run=run, question=view["question"],
                  picked="green")
    assert sent["resultType"] == "task", sent
    leg = sent["taskId"]
    assert leg != run and run in sent["statusMessage"]
    assert c.ok("tasks/get", {"taskId": run})["status"] == "completed"
    done = c.poll(leg, ("completed", "failed", "cancelled"))
    assert done["status"] == "completed", done
    assert data(done["result"])["status"] == "completed"
    again = c.call("run_wait", run=run)
    assert again.get("resultType") != "task"
    assert data(again)["status"] == "completed"
    [answered] = [e for e in events_of(tmp_path, run)
                  if e["type"] == "question.answered"]
    assert answered["data"]["by"] == "relayed:claude-code"


def test_claude_code_s_wait_on_a_working_run_is_a_task_a_later_session_takes(
        home):
    tmp_path, _, open_ = home
    c = open_(name="claude-code")
    run = c.call("run_start", flow="g", task="paint it",
                 place=str(tmp_path / "place"))["taskId"]
    c.proc.kill()
    c.proc.wait(20)
    later = open_(name="claude-code")
    got = later.call("run_wait", run=run)
    if got.get("resultType") == "task":
        assert got["taskId"] == run
        got = later.poll(run, ("completed",))["result"]
    assert data(got)["status"] == "input_required", got


def test_a_call_that_waits_never_holds_the_others_and_ends_when_cancelled(
        home):
    import queue
    import threading

    from agentweft.runner import door

    tmp_path, _, open_ = home
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    sleeper = subprocess.Popen([sys.executable, "-c",
                                "import time; time.sleep(120)"],
                               creationflags=flags)
    try:
        door.kept("f-waits").parent.mkdir(parents=True, exist_ok=True)
        Path(str(door.kept("f-waits")) + ".json").write_text(json.dumps(
            {"pid": sleeper.pid, "apart": "group", "argv": ["f"]}),
            encoding="utf-8")
        c = open_(tasks=False)
        lines = queue.Queue()

        def read():
            for line in iter(c.proc.stdout.readline, b""):
                lines.put(json.loads(line.decode("utf-8")))

        threading.Thread(target=read, daemon=True).start()

        def send(msg):
            msg = dict(msg, jsonrpc="2.0")
            msg.setdefault("params", {})["_meta"] = c.meta()
            c.proc.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
            c.proc.stdin.flush()

        send({"id": 1, "method": "tools/call", "params": {
            "name": "run_wait", "arguments": {"run": "f-waits"}}})
        send({"id": 2, "method": "tools/list"})
        assert lines.get(timeout=20)["id"] == 2
        send({"method": "notifications/cancelled",
              "params": {"requestId": 1}})
        send({"id": 3, "method": "ping"})
        assert lines.get(timeout=20)["id"] == 3
        time.sleep(1)
        assert lines.empty()
    finally:
        sleeper.kill()
        sleeper.wait(20)


def test_a_call_that_waits_sent_with_no_id_holds_no_other_request(home):
    import queue
    import threading

    from agentweft.runner import door

    tmp_path, _, open_ = home
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    sleeper = subprocess.Popen([sys.executable, "-c",
                                "import sys; sys.stdin.read()"],
                               stdin=subprocess.PIPE, creationflags=flags)
    try:
        door.kept("f-waits").parent.mkdir(parents=True, exist_ok=True)
        Path(str(door.kept("f-waits")) + ".json").write_text(json.dumps(
            {"pid": sleeper.pid, "apart": "group", "argv": ["f"]}),
            encoding="utf-8")
        c = open_(tasks=False)
        lines = queue.Queue()

        def read():
            for line in iter(c.proc.stdout.readline, b""):
                lines.put(json.loads(line.decode("utf-8")))

        threading.Thread(target=read, daemon=True).start()

        def send(msg):
            msg = dict(msg, jsonrpc="2.0")
            msg.setdefault("params", {})["_meta"] = c.meta()
            c.proc.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
            c.proc.stdin.flush()

        send({"method": "tools/call", "params": {
            "name": "run_wait", "arguments": {"run": "f-waits"}}})
        send({"id": 2, "method": "tools/list"})
        assert lines.get(timeout=20)["id"] == 2
    finally:
        sleeper.kill()
        sleeper.wait(20)
        sleeper.stdin.close()


def test_a_leg_outlives_its_server(home):
    tmp_path, _, open_ = home
    c = open_()
    run = c.call("run_start", flow="g", task="paint it",
                 place=str(tmp_path / "place"))["taskId"]
    c.proc.kill()
    c.proc.wait(20)
    again = open_()
    assert again.poll(run, ("input_required",))["taskId"] == run


def test_a_request_part_of_the_wrong_kind_is_named_and_not_an_internal_error(
        home):
    tmp_path, said, open_ = home
    c = open_()
    place = str(tmp_path / "place")
    run = c.call("run_start", flow="f", task="paint it",
                 place=place)["taskId"]
    asked = c.poll(run, ("input_required",))
    [(qid, _)] = asked["inputRequests"].items()
    state = json.dumps({"run": run, "question": qid})
    for wrong in ([1], "x", 5, True):
        for method, params in (
                ("tasks/update", {"taskId": run, "inputResponses": wrong}),
                ("tools/call", {"name": "run_start", "arguments": {},
                                "requestState": state,
                                "inputResponses": wrong})):
            error = c.send(method, params)["error"]
            assert error["code"] == -32602, (method, wrong)
            assert "inputResponses" in error["message"]
        if wrong != "x":
            got = c.call("run_answer", run=run, question=qid, text=wrong)
            assert got["isError"] is True and "text" in \
                got["content"][0]["text"], wrong
    for name in ("\ud800.md", "a\0b.md"):
        got = c.call("run_start", flow="f", task_file=name, place=place)
        assert got["isError"] is True
        assert "task_file could not be read" in got["content"][0]["text"]
    assert c.ok("tasks/get", {"taskId": run})["status"] == "input_required"
    said.write_text("done b" + NL, encoding="utf-8")
    c.ok("tasks/update", {"taskId": run, "inputResponses": {
        qid: {"action": "accept",
              "content": {"option": "answer", "text": "blue"}}}})
    assert c.poll(run, ("completed", "failed"))["status"] == "completed"
