"""the server shows each request's results through a client adapter: the
operator's `mcp: client:` first, else the one whose names hold the
request's clientInfo name, else the plain one. both of core's adapters say
the same one line; the plain one carries the full view beside it, and
claude-code only what its session acts on (`test_client_render.py`, and
its picker, `test_client_ask.py`)."""
import io

import pytest

from agentweft.clients.claude_code import ClaudeCode
from agentweft.clients.plain import Plain
from agentweft.mcp import server
from agentweft.providers import schema
from agentweft.runner import question, stops


def params(name=None):
    meta = {server.META_CAPS: {"elicitation": {"form": {}}}}
    if name is not None:
        meta[server.META_CLIENT] = {"name": name, "version": "1"}
    return {"_meta": meta}


@pytest.fixture(autouse=True)
def no_file(monkeypatch):
    monkeypatch.setattr(server, "operator_mcp", lambda: {})


@pytest.mark.parametrize("name, cls", [("claude-code", ClaudeCode),
                                       ("some-client", Plain), (None, Plain)])
def test_the_client_info_name_picks_the_adapter(name, cls):
    assert type(server.client_adapter(params(name))) is cls


def test_the_operator_s_client_wins_over_the_client_s_own_name(monkeypatch):
    monkeypatch.setattr(server, "operator_mcp", lambda: {"client": "mcp"})
    assert type(server.client_adapter(params("claude-code"))) is Plain


def test_an_unknown_operator_client_is_refused_with_the_names_there_are(
        monkeypatch):
    monkeypatch.setattr(server, "operator_mcp", lambda: {"client": "nosuch"})
    with pytest.raises(server.Refused) as e:
        server.client_adapter(params("claude-code"))
    assert "claude-code" in str(e.value) and "mcp" in str(e.value)
    err = io.StringIO()
    monkeypatch.setattr("sys.stderr", err)
    assert server.serve(io.StringIO(""), io.StringIO()) == 1
    assert err.getvalue().startswith("mcp: client: nosuch is not a client")


def test_the_connectors_file_takes_the_client_key():
    assert schema.check({"version": 1, "mcp": {"client": "claude-code"}}) \
        == []


QUESTION = question.of_stop({"cause": stops.CONFLICT, "step": "b.md",
                             "why": "NEEDS: which colour?"}, "f-1", role="b",
                            leads=True)
FOUNDS = [
    {"run": "f-1", "leg": "f-1", "status": "working", "outcome": "leg 1"},
    {"run": "f-1", "leg": "f-1", "status": "completed", "outcome": "done",
     "head": "the head", "handoff": "h.md"},
    {"run": "f-1", "leg": "f-1", "status": "input_required",
     "questions": [QUESTION]}]


@pytest.mark.parametrize("found", FOUNDS[:2])
def test_both_adapters_say_the_same_line(tmp_path, monkeypatch, found):
    monkeypatch.setattr("agentweft.runner.state.RUNS", tmp_path / "runs")
    mine = [server.parked(found, params(n), False)
            for n in ("claude-code", "some-client", None)]
    assert mine[1] == mine[2]
    line = mine[1]["content"][0]["text"]
    assert mine[0]["content"][0]["text"].split(server.FOLD)[0] == line
    assert mine[0]["isError"] == mine[1]["isError"]
    assert mine[1]["structuredContent"] == server.view(found)


def test_claude_code_s_structured_half_is_what_the_session_acts_on(
        tmp_path, monkeypatch):
    monkeypatch.setattr("agentweft.runner.state.RUNS", tmp_path / "runs")
    working, ended, asks = [server.parked(f, params("claude-code"), False)
                            for f in FOUNDS]
    assert "structuredContent" not in working
    assert server.unfolded(working) is None
    ended, asks = server.unfolded(ended), server.unfolded(asks)
    assert set(ended) == {"run", "status", "show"}
    assert "the head" not in ended["show"]
    assert set(asks) == {"run", "status", "question", "ask"}
    assert asks["ask"]["picker"]["question"] == "which colour?"
    plain = server.parked(FOUNDS[2], params("some-client"), False)
    assert plain["resultType"] == "input_required"


def test_a_claude_code_wait_is_its_own_bound_and_a_plain_one_the_server_s(
        monkeypatch):
    monkeypatch.setattr(server, "WAIT_TOOL_S", 7)
    assert server.wait_of(params("claude-code")) == ClaudeCode.wait_s
    assert server.wait_of(params("some-client")) == 7
