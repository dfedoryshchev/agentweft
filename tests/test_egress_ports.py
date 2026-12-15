"""a key goes to the port its connector declares: proved over real sockets,
two loopback servers, one declared and one not."""
import http.server
import json
import threading

import pytest
import yaml

from agentweft import providers

KEY = "decoy-port-key-00000000000000000001"


class Seen(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        size = int(self.headers.get("content-length") or 0)
        self.rfile.read(size)
        self.server.seen.append(
            {k.lower(): v for k, v in self.headers.items()})
        body = json.dumps({
            "id": "chatcmpl-1", "object": "chat.completion", "created": 1,
            "model": "gpt-test-1",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": "ok"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1,
                      "total_tokens": 2}}).encode("utf-8")
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def servers():
    made = []
    for _ in range(2):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Seen)
        server.daemon_threads = True
        server.seen = []
        threading.Thread(target=server.serve_forever, daemon=True).start()
        made.append(server)
    yield made
    for server in made:
        server.shutdown()
        server.server_close()


def at(server):
    return "http://127.0.0.1:%d/v1" % server.server_address[1]


def connector(tmp_path, monkeypatch, url):
    # a proxy named for the machine would take the loopback call in the
    # server's place
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    key = tmp_path / "keys" / "k.txt"
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text(KEY, encoding="utf-8")
    path = tmp_path / "operator" / "connectors.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"version": 1, "connectors": {"gw": {
        "adapter": "openai-chat",
        "endpoint": {"kind": "gateway", "base_url": url},
        "auth": {"kind": "key", "scheme": "bearer", "file": str(key)},
        "models": {"standard": {"model": "gpt-test-1"}}}}}),
        encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))
    place = tmp_path / "place"
    place.mkdir(exist_ok=True)
    return providers.build("gw", tier="standard", where=str(place))


def test_a_call_to_the_declared_port_carries_the_key(tmp_path, monkeypatch,
                                                     servers):
    declared, other = servers
    p = connector(tmp_path, monkeypatch, at(declared))
    reply = p.ask("go", timeout=10)
    assert reply.text == "ok", reply.detail
    [headers] = declared.seen
    assert headers["authorization"] == "Bearer " + KEY
    assert other.seen == []


def test_a_call_to_another_port_of_the_host_is_refused_before_any_request(
        tmp_path, monkeypatch, servers):
    declared, other = servers
    p = connector(tmp_path, monkeypatch, at(declared))
    p.endpoint = {"kind": "gateway", "base_url": at(other)}
    reply = p.ask("go", timeout=10)
    assert [h.get("authorization") for h in other.seen] == []
    assert other.seen == [] and declared.seen == []
    assert not reply and reply.retryable is False
    assert "never to 127.0.0.1:%d" % other.server_address[1] in reply.detail
