import io
import json
import sys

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


def test_a_line_that_is_not_json_gets_a_parse_error_and_the_server_goes_on():
    stdin = io.StringIO("{nope\n" + json.dumps(
        {"jsonrpc": "2.0", "id": 7, "method": "ping",
         "params": {"_meta": META}}) + "\n")
    stdout = io.StringIO()
    server.serve(stdin, stdout)
    out = [json.loads(l) for l in stdout.getvalue().split("\n") if l.strip()]
    assert out[0]["error"]["code"] == -32700 and out[0]["id"] is None
    assert out[1]["id"] == 7 and out[1]["result"]["resultType"] == "complete"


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

