"""the server shows each request's results through a client adapter: the
operator's `mcp: client:` first, else the one whose names hold the
request's clientInfo name, else the plain one. both of core's adapters give
the same bytes for a working run; claude-code asks a question with its
picker (`test_client_ask.py`) and hands an end's head over in `show`
(`test_client_render.py`)."""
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


def test_both_adapters_render_the_same_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr("agentweft.runner.state.RUNS", tmp_path / "runs")
    found = FOUNDS[0]
    mine = [server.parked(found, params(n), False)
            for n in ("claude-code", "some-client", None)]
    assert mine[0] == mine[1] == mine[2]
    assert server.called(found, client=ClaudeCode()) == \
        server.called(found, client=Plain())


def test_an_end_differs_only_by_show_in_place_of_the_head(tmp_path,
                                                         monkeypatch):
    monkeypatch.setattr("agentweft.runner.state.RUNS", tmp_path / "runs")
    found = FOUNDS[1]
    mine = [server.parked(found, params(n), False)
            for n in ("claude-code", "some-client", None)]
    assert mine[1] == mine[2] and mine[0]["content"] == mine[1]["content"]
    shown = mine[0]["structuredContent"]
    assert "```\nthe head\n```" in shown.pop("show")
    plain = mine[1]["structuredContent"]
    plain.pop("head"), plain.pop("said")
    assert shown == plain


def test_a_question_differs_only_by_the_picker_s_ask(tmp_path, monkeypatch):
    monkeypatch.setattr("agentweft.runner.state.RUNS", tmp_path / "runs")
    found = FOUNDS[2]
    mine = [server.parked(found, params(n), False)
            for n in ("claude-code", "some-client", None)]
    assert mine[1] == mine[2] and mine[1]["resultType"] == "input_required"
    picker = server.called(found, client=ClaudeCode())
    plain = server.called(found, client=Plain())
    assert mine[0] == picker
    ask = picker["structuredContent"].pop("ask")
    assert ask["picker"]["question"] == "which colour?"
    assert picker == plain


def test_a_claude_code_wait_is_its_own_bound_and_a_plain_one_the_server_s(
        monkeypatch):
    monkeypatch.setattr(server, "WAIT_TOOL_S", 7)
    assert server.wait_of(params("claude-code")) == ClaudeCode.wait_s
    assert server.wait_of(params("some-client")) == 7
