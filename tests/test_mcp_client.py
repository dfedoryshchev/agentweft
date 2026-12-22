import sys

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


def test_a_reply_cut_off_where_the_server_closed_is_no_reply():
    text, err = Client(said(INIT, RANKED[:40])).call_tool("hotspots")
    assert text is None
    assert err == "no reply to tools/call"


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
