"""what a context server writes back, thrown at the client that reads it. a
reply the client can use is the answer; anything else, a server that logs or
notifies after its reply, a line it never finished, another request's id, a
line nested past what json reads or a reply of the wrong shape, is one reason
in words. neither ends in a traceback, and nothing but the reply to the
client's own request is ever read as its answer.

the server is stood in for by the output it would write, so a property runs
in process; the bytes a real child writes are held by tests/test_mcp_client.py.
"""
import json
import subprocess
import sys

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

sys.path.insert(0, ".")
from agentweft.mcp import client as client_module
from agentweft.mcp import context
from agentweft.mcp.client import Client

SEED = 20261221
RUNS = settings(max_examples=300, deadline=30000, derandomize=False,
                suppress_health_check=[HealthCheck.function_scoped_fixture,
                                       HealthCheck.too_slow])
SERVER = ["/the/server", "mcp"]
INIT = {"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2024-11-05"}}
NOTE = {"jsonrpc": "2.0", "method": "notifications/message",
        "params": {"level": "info", "data": "ranked"}}


def answering(monkeypatch, out):
    def run(argv, **kw):
        return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")
    monkeypatch.setattr(client_module.subprocess, "run", run)


values = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False)
    | st.text(max_size=8),
    lambda inner: st.lists(inner, max_size=3)
    | st.dictionaries(st.text(max_size=6), inner, max_size=3),
    max_leaves=8)


def reply(result):
    return {"jsonrpc": "2.0", "id": 2, "result": result}


GOOD = {
    "call": reply({"content": [{"type": "text", "text": "a.py 0.91"}]}),
    "list": reply({"tools": [{"name": "hotspots", "inputSchema": {}}]}),
    "read": reply({"contents": [{"text": "journal here"}]}),
}
WANTED = {"call": "a.py 0.91", "list": {"hotspots": {}},
          "read": "journal here"}


def damaged(good):
    """-> the good reply with one field given any value."""
    def put(at_value):
        at, value = at_value
        out = json.loads(json.dumps(good))
        holder = out
        for key in at[:-1]:
            holder = holder[key]
        holder[at[-1]] = value
        return out
    inner = list(good["result"])
    places = [("id",), ("result",), ("error",), ("jsonrpc",)] + [
        ("result", k) for k in inner] + [("result", "isError")]
    return st.tuples(st.sampled_from(places), values).map(put)


def lines(verb):
    good = GOOD[verb]
    text = json.dumps(good)
    return st.one_of(
        st.just(json.dumps(INIT)), st.just(text), st.just(json.dumps(NOTE)),
        damaged(good).map(json.dumps), values.map(json.dumps),
        st.text(max_size=20), st.integers(1, len(text) - 1).map(
            lambda n: text[:n]),
        st.just(json.dumps(INIT) + text), st.just("[" * 3000 + "]" * 3000))


def asked(verb):
    c = Client(SERVER)
    if verb == "call":
        return c.call_tool("hotspots")
    if verb == "list":
        return c.list_tools()
    return c.read_resource("x://y")


@RUNS
@given(st.sampled_from(sorted(GOOD)), st.data())
def test_any_output_is_the_answer_or_one_reason(monkeypatch, verb, data):
    out = data.draw(st.lists(lines(verb), max_size=5))
    answering(monkeypatch, "\n".join(out) + "\n")
    got, why = asked(verb)
    assert isinstance(why, str)
    assert (got is None) == bool(why)
    if why:
        assert "\n" not in why


@RUNS
@given(st.sampled_from(sorted(GOOD)), st.lists(
    st.sampled_from(["init", "note", "other id", "no id", "cut", "word"]),
    max_size=4), st.lists(st.sampled_from(["note", "other id", "cut", "word"]),
                          max_size=3))
def test_the_reply_to_the_request_is_the_answer_whatever_comes_around_it(
        monkeypatch, verb, before, after):
    good = GOOD[verb]
    around = {"init": json.dumps(INIT), "note": json.dumps(NOTE),
              "other id": json.dumps(dict(good, id=7)),
              "no id": json.dumps(dict((k, v) for k, v in good.items()
                                       if k != "id")),
              "cut": json.dumps(good)[:-3], "word": "ready"}
    out = [around[b] for b in before] + [json.dumps(good)] + [
        around[a] for a in after]
    answering(monkeypatch, "\n".join(out) + "\n")
    assert asked(verb) == (WANTED[verb], "")


@RUNS
@given(st.sampled_from(sorted(GOOD)), st.lists(
    st.sampled_from(["init", "note", "other id", "no id", "cut", "word"]),
    max_size=4))
def test_output_holding_no_reply_to_the_request_is_no_reply(monkeypatch, verb,
                                                            around):
    good = GOOD[verb]
    lines_ = {"init": json.dumps(INIT), "note": json.dumps(NOTE),
              "other id": json.dumps(dict(good, id=7)),
              "no id": json.dumps(dict((k, v) for k, v in good.items()
                                       if k != "id")),
              "cut": json.dumps(good)[:-3], "word": "ready"}
    answering(monkeypatch, "\n".join(lines_[a] for a in around) + "\n")
    method = {"call": "tools/call", "list": "tools/list",
              "read": "resources/read"}[verb]
    assert asked(verb) == (None, "no reply to " + method)


@RUNS
@given(values)
def test_a_risk_map_from_any_tool_list_is_a_ranking_or_a_reason(monkeypatch,
                                                                tools):
    out = [json.dumps(INIT), json.dumps(reply({"tools": tools}))]
    answering(monkeypatch, "\n".join(out) + "\n")
    text, why = context.risk_map({"command": SERVER})
    assert text == "" and isinstance(why, str) and why
