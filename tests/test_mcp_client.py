import sys
import pytest

sys.path.insert(0, ".")
from agentweft.mcp import context
from agentweft.mcp.client import Client

SERVER = """
import json, sys
for line in sys.stdin:
    if not line.strip():
        continue
    m = json.loads(line)
    if m.get("id") is None:
        continue
    if m["method"] == "initialize":
        r = {"protocolVersion": "2024-11-05"}
    elif m["method"] == "tools/call":
        r = {"content": [{"type": "text", "text": "a.py 0.91" + chr(10) + "b.py 0.40"}]}
    elif m["method"] == "resources/read":
        r = {"contents": [{"text": "journal here"}]}
    else:
        r = {}
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}) + chr(10))
    sys.stdout.flush()
"""

FAKE = [sys.executable, "-c", SERVER]


def test_a_tool_call_gets_the_text_back():
    text, err = Client(FAKE).call_tool("hotspots")
    assert err == ""
    assert "a.py 0.91" in text


def test_a_resource_read_gets_the_text_back():
    text, err = Client(FAKE).read_resource("x://y")
    assert err == ""
    assert "journal here" in text


def test_a_missing_server_is_a_detail_not_a_crash():
    text, err = Client(["definitely-not-a-real-binary"]).call_tool("hotspots")
    assert text is None
    assert "PATH" in err


def test_no_server_configured_means_carry_on():
    text, err = context.risk_map({})
    assert text == ""
    assert "no server" in err


def test_the_risk_map_only_becomes_prompt_text_when_there_is_some():
    assert context.as_prompt("") == ""
    assert "risky places" in context.as_prompt("a.py 0.9")


def said(*lines):
    """-> a server that answers any input with these lines, as they are."""
    out = "".join(line + "\n" for line in lines)
    return [sys.executable, "-c",
            "import sys; sys.stdin.read(); sys.stdout.write(" + repr(out)
            + "); sys.stdout.flush()"]


INIT = '{"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2024-11-05"}}'
RANKED = ('{"jsonrpc": "2.0", "id": 2, "result": {"content": '
          '[{"type": "text", "text": "a.py 0.91"}]}}')
LOGGED = ('{"jsonrpc": "2.0", "method": "notifications/message", '
          '"params": {"level": "info", "data": "ranked"}}')


def test_a_notification_after_the_reply_leaves_the_reply_the_answer():
    text, err = Client(said(INIT, RANKED, LOGGED)).call_tool("hotspots")
    assert (text, err) == ("a.py 0.91", "")


def test_a_server_that_answers_only_the_handshake_has_not_answered_the_call():
    text, err = Client(said(INIT)).call_tool("hotspots")
    assert text is None
    assert err == "no reply to tools/call"


UNREAD = ("no reply to tools/call (1 line of the server's output could not be"
          " read as JSON)")


def test_a_reply_cut_off_where_the_server_closed_is_no_reply():
    text, err = Client(said(INIT, RANKED[:40])).call_tool("hotspots")
    assert text is None
    assert err == UNREAD


def test_a_reply_to_another_id_is_not_the_answer():
    text, err = Client(said(INIT, RANKED.replace('"id": 2', '"id": 7'))
                       ).call_tool("hotspots")
    assert text is None
    assert err == "no reply to tools/call"


def test_a_reply_with_no_id_is_not_the_answer():
    text, err = Client(said(INIT, RANKED.replace('"id": 2, ', ''))
                       ).call_tool("hotspots")
    assert text is None
    assert err == "no reply to tools/call"


PING = '{"jsonrpc": "2.0", "id": 2, "method": "ping"}'


def test_the_servers_own_request_with_our_id_is_not_the_answer():
    assert Client(said(INIT, PING, RANKED)).call_tool("hotspots") == (
        "a.py 0.91", "")
    assert Client(said(INIT, PING)).call_tool("hotspots") == (
        None, "no reply to tools/call")


def test_a_reply_with_no_result_is_unread():
    assert Client(said(INIT, '{"jsonrpc": "2.0", "id": 2}')
                  ).call_tool("hotspots") == (
        None, "the reply to tools/call is not what the protocol says")


REFUSED = ('{"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message":'
           ' "unsupported protocol version"}}')
UNPARSED = ('{"jsonrpc": "2.0", "id": null, "error": {"code": -32700,'
            ' "message": "parse error"}}')


@pytest.mark.parametrize("lines, err", [
    ((REFUSED,), "unsupported protocol version"),
    ((INIT, UNPARSED), "parse error"),
    ((REFUSED, UNPARSED), "parse error"),
    ((INIT, '{"jsonrpc": "2.0", "id": null, "error": {}}'),
     "the server refused tools/call and gave no reason")],
    ids=["initialize-refused", "parse-error-no-id", "the-last-of-two",
         "no-reason"])
def test_with_no_answer_the_servers_last_error_is_the_reason(lines, err):
    assert Client(said(*lines)).call_tool("hotspots") == (None, err)


def test_an_answer_wins_over_an_error_on_another_line():
    assert Client(said(REFUSED, RANKED, UNPARSED)).call_tool("hotspots") == (
        "a.py 0.91", "")


def raw(data):
    return [sys.executable, "-c",
            "import sys; sys.stdin.read(); sys.stdout.buffer.write("
            + repr(data) + "); sys.stdout.flush()"]


def test_a_server_whose_output_is_not_utf_8_is_a_reason_not_a_crash():
    text, err = Client(raw(b"\xff\n")).call_tool("hotspots")
    assert text is None
    assert err == "the server's output is not UTF-8 text"


def test_a_line_nested_past_what_json_reads_is_no_reply():
    deep = [sys.executable, "-c",
            "import sys; sys.stdin.read(); print(" + repr(INIT)
            + "); print('[' * 200000 + ']' * 200000)"]
    text, err = Client(deep).call_tool("hotspots")
    assert text is None
    assert err == UNREAD


def test_two_replies_on_one_line_are_said_to_be_unread_not_missing():
    text, err = Client(said(INIT + RANKED)).call_tool("hotspots")
    assert text is None
    assert err == UNREAD


def test_no_reply_with_every_line_read_says_nothing_of_unread_lines():
    text, err = Client(said(INIT)).call_tool("hotspots")
    assert "could not be read" not in err


SHAPE = "the reply to tools/call is not what the protocol says"


@pytest.mark.parametrize("line, err", [
    ('1', "no reply to tools/call"),
    ('null', "no reply to tools/call"),
    ('["x"]', "no reply to tools/call"),
    ('{"jsonrpc": "2.0", "id": 2, "error": "boom"}', "boom"),
    ('{"jsonrpc": "2.0", "id": 2, "error": ""}',
     "the server refused tools/call and gave no reason"),
    ('{"jsonrpc": "2.0", "id": 2, "error": {"message": ""}}',
     "the server refused tools/call and gave no reason"),
    ('{"jsonrpc": "2.0", "id": 2, "result": []}', SHAPE),
    ('{"jsonrpc": "2.0", "id": 2, "result": {"content": ["a.py"]}}', SHAPE),
    ('{"jsonrpc": "2.0", "id": 2, "result": {"content": [{"text": 5}]}}',
     SHAPE),
    ('{"jsonrpc": "2.0", "id": 2, "result": {"content": {"text": "a"}}}',
     SHAPE),
])
def test_a_call_reply_of_the_wrong_shape_is_a_reason_not_a_crash(line, err):
    assert Client(said(INIT, line)).call_tool("hotspots") == (None, err)


@pytest.mark.parametrize("tools", ['["hotspots"]', '[{"name": null}]',
                                   '[{"name": 5}]', '{"hotspots": {}}',
                                   '[{"name": "x", "inputSchema": ["dir"]}]'])
def test_a_tool_list_of_the_wrong_shape_is_a_reason_not_a_crash(tools):
    line = '{"jsonrpc": "2.0", "id": 2, "result": {"tools": ' + tools + '}}'
    assert context.risk_map({"command": said(INIT, line)}) == (
        "", "the reply to tools/list is not what the protocol says")


def test_a_resource_reply_of_the_wrong_shape_is_a_reason_not_a_crash():
    line = '{"jsonrpc": "2.0", "id": 2, "result": {"contents": ["x"]}}'
    assert Client(said(INIT, line)).read_resource("x://y") == (
        None, "the reply to resources/read is not what the protocol says")
