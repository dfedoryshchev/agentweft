"""a 429 that says how long to wait: the openai-chat adapter reads the
server's Retry-After, both its seconds and its HTTP-date form, and the retry
loop waits what was asked, never past its ceiling. no real sleep happens and
no host but 127.0.0.1 is reached."""
import datetime
import email.utils
import http.server
import json
import threading

import httpx
import pytest

from agentweft import providers
from agentweft.providers import openai_chat
from agentweft.providers.base import Reply
from agentweft.runner import engine
from test_openai_chat import OPENAI, answer, ask, operator

NOW = datetime.datetime(2026, 12, 14, 21, 0, 0,
                        tzinfo=datetime.timezone.utc).timestamp()
RATE = {"error": {"message": "Rate limit reached for requests in organization"
                             " org-test on requests per min. Please try again"
                             " in 7s.",
                  "type": "requests", "param": None,
                  "code": "rate_limit_exceeded"}}
QUOTA = {"error": {"message": "You exceeded your current quota, please check"
                              " your plan and billing details.",
                   "type": "insufficient_quota", "param": None,
                   "code": "insufficient_quota"}}


def http_date(epoch):
    return email.utils.formatdate(epoch, usegmt=True)


class Throttled(object):
    def __init__(self, body, retry_after, status=429):
        self.body, self.retry_after, self.status = body, retry_after, status

    def __call__(self, request):
        return httpx.Response(self.status, json=self.body,
                              headers={"retry-after": self.retry_after})


def test_a_rate_limit_429_carries_the_seconds_its_retry_after_asks(
        tmp_path, monkeypatch):
    _, reply = ask(tmp_path, monkeypatch, OPENAI, Throttled(RATE, "7"))
    assert not reply and reply.retryable is True and not reply.outage
    assert reply.retry_after == 7


@pytest.mark.parametrize("ahead, wait", [(30, 30), (-30, 0)],
                         ids=["30s ahead", "in the past"])
def test_a_rate_limit_429_carries_the_wait_to_its_retry_after_date(
        tmp_path, monkeypatch, ahead, wait):
    monkeypatch.setattr(openai_chat, "clock", lambda: NOW, raising=False)
    _, reply = ask(tmp_path, monkeypatch, OPENAI,
                   Throttled(RATE, http_date(NOW + ahead)))
    assert not reply and reply.retryable is True
    assert reply.retry_after == wait


@pytest.mark.parametrize("said", ["soon", "", "-5"],
                         ids=["a word", "empty", "negative"])
def test_a_retry_after_that_is_no_wait_asks_none(tmp_path, monkeypatch, said):
    _, reply = ask(tmp_path, monkeypatch, OPENAI, Throttled(RATE, said))
    assert not reply and reply.retryable is True
    assert reply.retry_after is None


def test_a_quota_429_stays_an_outage_whatever_its_retry_after_says(
        tmp_path, monkeypatch):
    _, reply = ask(tmp_path, monkeypatch, OPENAI, Throttled(QUOTA, "7"))
    assert not reply and reply.outage and reply.retryable is False
    assert reply.retry_after is None


class Said(object):
    """a provider that plays its replies back in order."""

    where = None

    def __init__(self, *replies):
        self.replies = list(replies)
        self.asked = 0

    def ask(self, prompt, timeout=None):
        self.asked += 1
        return self.replies.pop(0)


def throttled(wait):
    reply = Reply("", detail="429 rate limited", retryable=True)
    reply.retry_after = wait
    return reply


@pytest.fixture
def slept(monkeypatch):
    out = []
    real = engine.retry
    monkeypatch.setattr(engine, "retry",
                        lambda fn, cap=3: real(fn, cap, sleep=out.append))
    return out


def test_the_loop_waits_the_seconds_the_server_asked(slept, capsys):
    text, _ = engine.call("go", step="s",
                          provider=Said(throttled(7), Reply("ok")))
    assert text == "ok"
    assert slept == [7]
    assert "cli failed, waiting 7s" in capsys.readouterr().out


def test_the_loop_keeps_its_own_backoff_when_the_server_asks_less(slept):
    text, _ = engine.call("go", step="s",
                          provider=Said(throttled(1), Reply("ok")))
    assert text == "ok"
    assert slept == [2]


def test_the_loop_never_waits_past_its_ceiling(slept):
    text, _ = engine.call("go", step="s",
                          provider=Said(throttled(3600), Reply("ok")))
    assert text == "ok"
    assert slept == [60]
    assert engine.LONGEST_WAIT == 60


class Stub(http.server.BaseHTTPRequestHandler):
    """429 with a Retry-After on the first post, a chat completion after."""

    def do_POST(self):
        self.rfile.read(int(self.headers.get("content-length") or 0))
        self.server.seen.append(self.path)
        if self.path != "/v1/chat/completions":
            status, body, extra = 404, {"error": {"message": "no"}}, {}
        elif len(self.server.seen) == 1:
            status, body = 429, RATE
            extra = {"Retry-After": self.server.retry_after}
        else:
            status, body, extra = 200, answer(), {}
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for name, value in extra.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def stub(monkeypatch):
    # a proxy in the environment must not stand between httpx and the stub
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy",
                 "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    server.seen = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()
    thread.join(5)


@pytest.mark.parametrize("form", ["seconds", "date"])
def test_a_step_over_a_socket_waits_what_the_429_asked(
        tmp_path, monkeypatch, stub, slept, form):
    monkeypatch.setattr(openai_chat, "clock", lambda: NOW, raising=False)
    stub.retry_after = "7" if form == "seconds" else http_date(NOW + 7)
    block = {"adapter": "openai-chat",
             "endpoint": {"kind": "local",
                          "base_url": "http://127.0.0.1:%d/v1"
                                      % stub.server_address[1]},
             "auth": {"kind": "none"},
             "models": {"standard": {"model": "gpt-test-1"}}}
    operator(tmp_path, monkeypatch, {"oa": block})
    place = tmp_path / "place"
    place.mkdir()
    p = providers.build("oa", tier="standard", where=str(place))
    text, _ = engine.call("go", timeout=30, step="s", provider=p)
    assert text == "ok"
    assert stub.seen == ["/v1/chat/completions"] * 2
    assert slept == [7]
