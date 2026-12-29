import io
import json
import subprocess
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.mcp import server


def rpc(msgs):
    stdin = io.StringIO("".join(json.dumps(m) + "\n" for m in msgs))
    stdout = io.StringIO()
    server.serve(stdin, stdout)
    return [json.loads(l) for l in stdout.getvalue().split("\n") if l.strip()]


def test_initialize_echoes_the_clients_protocol_version():
    out = rpc([{"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-06-18"}}])
    assert out[0]["result"]["protocolVersion"] == "2025-06-18"


def test_a_notification_gets_no_reply():
    out = rpc([{"jsonrpc": "2.0", "method": "notifications/initialized"}])
    assert out == []


META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {}}


def test_the_journal_is_listed():
    out = rpc([{"jsonrpc": "2.0", "id": 1, "method": "resources/list",
                "params": {"_meta": META}}])
    uris = [r["uri"] for r in out[0]["result"]["resources"]]
    assert "flows://journal" in uris


def test_an_unknown_resource_is_an_error_not_an_empty_read():
    out = rpc([{"jsonrpc": "2.0", "id": 1, "method": "resources/read",
                "params": {"uri": "flows://nope", "_meta": META}}])
    assert out[0]["error"]["code"] == -32602


def test_a_run_folder_name_cannot_walk_out_of_the_runs():
    out = rpc([{"jsonrpc": "2.0", "id": 1, "method": "resources/read",
                "params": {"uri": "flows://run/../agentweft", "_meta": META}},
               {"jsonrpc": "2.0", "id": 2, "method": "resources/read",
                "params": {"uri": "flows://run/.legs", "_meta": META}}])
    assert "error" in out[0] and "error" in out[1]


def test_an_id_a_client_gives_is_one_folder_s_name():
    name = "fl" + chr(0xF6) + "w-2026-12-22-010203-2"
    assert server.plain_id(name)
    for given in ("", ".", "..", ".legs", "a/b", "a\\b", "a/", "/a", "a\\",
                  "\\\\host\\share\\" + name, str(Path.cwd() / name),
                  "../runs/" + name, "..\\runs\\" + name, "a" * 201,
                  "a\0b", "\ud800", "C:x", "c:", None, 5, ["a"], {"a": 1}):
        assert not server.plain_id(given), given


@pytest.mark.parametrize("folder", ["elsewhere", "an" + chr(0xE4) + " two"])
def test_the_rollup_resource_runs_agentweft_s_own_rollup_from_any_folder(
        tmp_path, monkeypatch, folder):
    away = tmp_path / folder
    away.mkdir()
    (away / "rollup.py").write_text("print('not the rollup')\n",
                                    encoding="utf-8")
    own = Path(server.__file__).resolve().parents[2]
    printed = subprocess.run([sys.executable, str(own / "rollup.py")],
                             cwd=str(own), capture_output=True)
    assert printed.returncode == 0 and printed.stdout, printed
    monkeypatch.chdir(away)
    assert server.read_resource("flows://rollup").split() == \
        printed.stdout.decode("utf-8").split()


def test_a_rollup_that_did_not_run_says_so(monkeypatch):
    from agentweft.runner import tree

    ran = []
    monkeypatch.setattr(server, "child", lambda argv, timeout, cwd=None:
                        ran.append(argv) or tree.Ran(2, "", "no file\n", 0))
    assert server.read_resource("flows://rollup") == \
        "the rollup did not run (exit 2)"
    monkeypatch.setattr(server, "child", lambda argv, timeout, cwd=None:
                        tree.Ran(None, "", "", 1, timed_out=True))
    assert server.read_resource("flows://rollup") == \
        "the rollup did not run (it took over 60s)"
    own = Path(server.__file__).resolve().parents[2]
    assert ran == [server.door.launched(own, own / "rollup.py")]


def test_a_call_answered_apart_with_no_id_is_done_and_gets_no_reply():
    done = []
    stdout = io.StringIO()
    server.transport.loop(lambda msg: done.append(msg["method"]) or {},
                          io.StringIO('{"method": "tools/call"}\n'), stdout,
                          apart=lambda msg: True)
    assert done == ["tools/call"] and stdout.getvalue() == ""


def test_a_client_that_names_its_extensions_in_a_list_still_has_its_tasks():
    meta = dict(META)
    meta["io.modelcontextprotocol/clientCapabilities"] = {
        "extensions": [server.TASKS]}
    [out] = rpc([{"jsonrpc": "2.0", "id": 1, "method": "tasks/get",
                  "params": {"taskId": "none", "_meta": meta}}])
    assert out["error"]["message"] == "unknown task id"


def test_a_line_that_is_not_json_gets_a_parse_error_and_the_server_goes_on():
    stdin = io.StringIO("{nope\n" + json.dumps(
        {"jsonrpc": "2.0", "id": 7, "method": "ping",
         "params": {"_meta": META}}) + "\n")
    stdout = io.StringIO()
    server.serve(stdin, stdout)
    out = [json.loads(l) for l in stdout.getvalue().split("\n") if l.strip()]
    assert out[0]["error"]["code"] == -32700 and out[0]["id"] is None
    assert out[1]["id"] == 7 and out[1]["result"]["resultType"] == "complete"


def test_a_line_nested_past_what_json_can_read_gets_a_parse_error():
    stdin = io.StringIO("[" * 200000 + "\n" + json.dumps(
        {"jsonrpc": "2.0", "id": 7, "method": "ping",
         "params": {"_meta": META}}) + "\n")
    stdout = io.StringIO()
    server.serve(stdin, stdout)
    out = [json.loads(l) for l in stdout.getvalue().split("\n") if l.strip()]
    assert out[0]["error"]["code"] == -32700 and out[0]["id"] is None
    assert out[1]["id"] == 7 and out[1]["result"]["resultType"] == "complete"


def test_a_byte_that_is_not_utf_8_in_a_run_s_files_leaves_the_rest_readable():
    from agentweft.runner import state

    folder = state.RUNS / "f-1"
    folder.mkdir(parents=True)
    (folder / "worker.md").write_bytes(b"said \xff here\n")
    (folder / "gates.md").write_bytes(b"gate \xfe\n")
    (state.RUNS / "journal.md").write_bytes(b"line \xfd\n")
    out = rpc([{"jsonrpc": "2.0", "id": n, "method": "resources/read",
                "params": {"uri": uri, "_meta": META}}
               for n, uri in enumerate(("flows://run/f-1", "flows://gates",
                                        "flows://journal"))])
    assert [o.get("error") for o in out] == [None, None, None]
    texts = [o["result"]["contents"][0]["text"] for o in out]
    assert "said" in texts[0] and "here" in texts[0]
    assert "gate" in texts[1] and "line" in texts[2]


def test_a_meta_or_capabilities_of_the_wrong_shape_are_read_as_none():
    out = rpc([{"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-06-18"}},
               {"jsonrpc": "2.0", "id": 2, "method": "tools/list",
                "params": {"_meta": "x"}}])
    assert out[1].get("error") is None
    assert "tools" in out[1]["result"]
    meta = dict(META)
    meta["io.modelcontextprotocol/clientCapabilities"] = {"extensions": 5}
    out = rpc([{"jsonrpc": "2.0", "id": 3, "method": "tools/list",
                "params": {"_meta": meta}}])
    assert out[0].get("error") is None
    assert "tools" in out[0]["result"]


@pytest.mark.parametrize("msg, code", [
    ({"method": 5}, -32600),
    ({"method": ["ping"]}, -32600),
    ({"method": "resources/read", "params": {"uri": None}}, -32602),
    ({"method": "resources/read", "params": {"uri": ["flows://journal"]}},
     -32602),
    ({"method": "tools/call", "params": {"name": ["run_list"]}}, -32602),
    ({"method": "tools/call", "params": {"name": {"a": 1}}}, -32602)],
    ids=["method-a-number", "method-a-list", "uri-null", "uri-a-list",
         "tool-name-a-list", "tool-name-an-object"])
def test_a_field_of_the_wrong_type_is_refused_as_such(msg, code):
    msg = dict(msg, jsonrpc="2.0", id=1)
    msg["params"] = dict(msg.get("params") or {}, _meta=META)
    [out] = rpc([msg])
    assert out["error"]["code"] == code


def test_the_flows_a_run_loads_are_never_the_server_folder_s(tmp_path,
                                                             monkeypatch):
    from pathlib import Path

    from agentweft.runner import door, prompts, state

    repo = tmp_path / "some-repo"
    (repo / "flows" / "fix-with-test").mkdir(parents=True)
    monkeypatch.chdir(repo)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(server, "operator_mcp", lambda: {})
    server.rooted()
    said = Path(door.flow_args()[1])
    assert said != (repo / "flows").resolve()
    assert said == (state.HERE.parent / "flows").resolve()
    named = tmp_path / "my-flows"
    named.mkdir()
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(server, "operator_mcp",
                        lambda: {"flows_root": str(named)})
    server.rooted()
    assert Path(door.flow_args()[1]) == named.resolve()


def test_a_flows_root_that_is_no_full_folder_is_refused(tmp_path,
                                                        monkeypatch):
    import pytest

    from agentweft.runner import prompts

    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    for bad in ("relative/flows", str(tmp_path / "nowhere")):
        monkeypatch.setattr(server, "operator_mcp",
                            lambda bad=bad: {"flows_root": bad})
        with pytest.raises(ValueError):
            server.rooted()


def test_the_operator_s_file_takes_a_flows_root():
    from agentweft.providers import connectors

    assert connectors.check_file({"version": 1, "mcp": {
        "flows_root": "/srv/flows"}}) == []


def test_an_unknown_method_is_an_error():
    out = rpc([{"jsonrpc": "2.0", "id": 1, "method": "wat"}])
    assert "error" in out[0]



class Lines(object):
    """a client's lines, read by the server one by one; `spent` is set once
    it asks for one past the last, and the input ends when `over` is."""

    def __init__(self, *msgs):
        self.left = [json.dumps(dict(m, jsonrpc="2.0")) for m in msgs]
        self.spent, self.over = threading.Event(), threading.Event()

    def readline(self):
        if self.left:
            return self.left.pop(0) + "\n"
        self.spent.set()
        self.over.wait(20)
        return ""


def waiting(monkeypatch, lines, waits):
    """serve `lines` with every tool call waiting, at most `waits` seconds,
    for a cancel. -> ([whether each call was cancelled], the replies)."""
    stopped, out = [], io.StringIO()
    count = sum('"tools/call"' in line for line in lines.left)

    def call(params, legacy):
        stopped.append(server.ASKED.stop.wait(waits))
        if len(stopped) == count:
            lines.over.set()
        return {"content": []}

    monkeypatch.setattr(server, "tool_call", call)
    server.served(lines, out)
    return stopped, [json.loads(l) for l in out.getvalue().splitlines()]


CALL = {"id": 1, "method": "tools/call", "params": {"name": "run_wait"}}
CANCEL = {"method": "notifications/cancelled", "params": {"requestId": 1}}
OPEN = {"id": 0, "method": "initialize"}


def test_a_cancel_stops_every_request_in_flight_under_its_id(monkeypatch):
    lines = Lines(OPEN, CALL, CALL, CANCEL)
    stopped, replies = waiting(monkeypatch, lines, 5)
    assert stopped == [True, True]
    assert [r["id"] for r in replies] == [0]


def test_a_cancel_right_behind_its_request_is_not_lost(monkeypatch):
    lines = Lines(OPEN, CALL, CANCEL)
    real, main = threading.Thread, threading.current_thread()

    class Late(real):
        # a thread the system starts only once the next line is read
        def run(self):
            lines.spent.wait(10)
            real.run(self)

    monkeypatch.setattr(threading, "Thread", Late)
    stopped, replies = waiting(monkeypatch, lines, 1)
    assert threading.current_thread() is main
    assert stopped == [True]
    assert [r["id"] for r in replies] == [0]


@pytest.mark.parametrize("params", [[1], "x", 5])
def test_a_cancel_whose_params_are_no_object_is_refused_as_that(
        params, capsys):
    lines = Lines(OPEN, {"method": CANCEL["method"], "params": params},
                  {"id": 7, "method": CANCEL["method"], "params": params})
    lines.over.set()
    out = io.StringIO()
    server.served(lines, out)
    [_, reply] = [json.loads(l) for l in out.getvalue().splitlines()]
    assert reply["id"] == 7
    assert reply["error"] == {"code": -32602,
                              "message": "params is an object"}
    assert "Traceback" not in capsys.readouterr().err
