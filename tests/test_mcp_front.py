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
         + "from agentweft.mcp import server" + NL
         + "server.POLL_MS = 200" + NL
         + "sys.exit(server.serve())" + NL)
PROTOCOL = "2026-07-28"
TASKS = "io.modelcontextprotocol/tasks"


class Client(object):
    """one stdio server process and the requests sent to it."""

    def __init__(self, home, tasks=True, elicit=True, name="test-client"):
        self.home, self.tasks, self.elicit, self.name = home, tasks, elicit, \
            name
        self.n = 0
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8",
                   AGENTWEFT_CONNECTORS=str(home / "connectors.yml"))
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
                                          "run_answer", "run_cancel"]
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
    assert form["properties"]["option"]["oneOf"][0]["const"] == "answer"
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
    assert done["structuredContent"]["decided_for_you"][0]["by"] == \
        "relayed:mcp-client"


def test_a_client_named_like_the_operator_still_records_a_relay(home):
    from agentweft.mcp import server

    for name in ("operator:cli", "lead", "operator:dialog", ""):
        by = "relayed:" + server.client_of({"_meta": {
            "io.modelcontextprotocol/clientInfo": {"name": name}}})
        assert by.startswith("relayed:") and ":" not in by[len("relayed:"):]


def test_cancel_closes_a_parked_task(home):
    tmp_path, _, open_ = home
    c = open_()
    run = c.call("run_start", flow="f", task="paint it",
                 place=str(tmp_path / "place"))["taskId"]
    c.poll(run, ("input_required",))
    assert c.ok("tasks/cancel", {"taskId": run})["resultType"] == "complete"
    assert c.ok("tasks/get", {"taskId": run})["status"] == "cancelled"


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


def test_a_leg_outlives_its_server(home):
    tmp_path, _, open_ = home
    c = open_()
    run = c.call("run_start", flow="g", task="paint it",
                 place=str(tmp_path / "place"))["taskId"]
    c.proc.kill()
    c.proc.wait(20)
    again = open_()
    assert again.poll(run, ("input_required",))["taskId"] == run
