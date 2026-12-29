"""the Chat Completions wire, as OpenAI publishes it and as OpenRouter,
Azure's v1 door, Ollama and vLLM speak it.

http, no sdk. one call sends the step's messages and reads one choice's text
back. what the wire has and this adapter does not send is said where a step
would need it: tools (a reply that asks for one is no answer), images,
streaming. the replies it reads are shaped from OpenAI's published API
reference.
"""
import email.utils
import threading
import time
import uuid

import httpx

from . import connectors
from .base import (CAPPED, DECLINED, TERSE_SHARE, Provider, Reply, Usage,
                   again, cap_for, count, effort_said, model_said, no_work,
                   register, unsent)

HOME = "https://api.openai.com/v1"
PATH = "/chat/completions"
# the error codes OpenAI's error-codes guide names for an account out of
# credit or past a spend or usage limit; going again does not help
BILLING = ("credit_balance_exhausted", "organization_spend_limit_exceeded",
           "project_spend_limit_exceeded", "api_key_spend_limit_exceeded",
           "organization_usage_limit_exceeded")
QUOTA = "insufficient_quota"
API_KEY_HEADER = "api-key"
TOOLS_SAID = ("the model asked for a tool (finish_reason {}), and openai-chat"
              " sends no tools: a step that needs tools runs on a runner"
              " adapter (claude-cli, codex-cli)")
NO_CONNECTOR = ("openai-chat runs only on a connector, which names its"
                " endpoint and its key: declare one in the operator's"
                " connectors file ({}) and name it with `provider: <name>`")
UNSENDABLE = ("the key {} is handed holds a line break or a character outside"
              " ASCII, which no http header carries: save the key alone in its"
              " file, on one line")


def short(text, most):
    """-> the first `most` characters of a server's words, a key taken out
    first: one cut in two by the limit is no longer found by its value."""
    from agentweft.guardrails import redact

    return redact.redact(text or "").strip()[:most]


def text_of(content):
    """-> a message's text: a string as it is, or the text parts of a list of
    parts joined, which some servers send beside the parts of a model's
    thinking; None when it holds none."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return None
    parts = [p.get("text") for p in content
             if isinstance(p, dict) and p.get("type") == "text"]
    return "".join(parts) if parts and all(
        isinstance(t, str) for t in parts) else None


def said(role, text):
    return {"role": role, "content": text}


def usage_of(raw):
    """-> Usage of a Chat Completions usage block, None for none. the wire's
    `prompt_tokens` holds its cached reads and its cache writes, so both are
    taken out of the plain input; the writes go under `cache_creation` by
    lifetime, all on the 30m one unless the wire splits them. the block as
    sent is kept under `wire`."""
    if not isinstance(raw, dict):
        return None
    prompt = count(raw.get("prompt_tokens"))
    details = raw.get("prompt_tokens_details")
    details = details if isinstance(details, dict) else {}
    cached = min(count(details.get("cached_tokens")), prompt)
    written = min(count(details.get("cache_write_tokens")), prompt - cached)
    block = {"input_tokens": prompt - cached - written,
             "cache_read_input_tokens": cached,
             "cache_creation_input_tokens": written,
             "output_tokens": count(raw.get("completion_tokens")),
             "wire": dict(raw)}
    if written:
        split = details.get("cache_write_tokens_details")
        if isinstance(split, dict):
            block["cache_creation"] = {
                "ephemeral_30m_input_tokens": split.get("ttl_30m_tokens"),
                "ephemeral_12h_input_tokens": split.get("ttl_12h_tokens")}
        else:
            block["cache_creation"] = {"ephemeral_30m_input_tokens": written}
    said = raw.get("completion_tokens_details")
    reasoning = said.get("reasoning_tokens") if isinstance(said, dict) \
        else None
    if isinstance(reasoning, int) and not isinstance(reasoning, bool):
        block["output_tokens_details"] = {"thinking_tokens": reasoning}
    return Usage(block, requests=1)


clock = time.time


def wait_of(said):
    """-> the seconds a Retry-After asks, in its seconds or its HTTP-date
    form, None for a header that is missing or says no wait."""
    said = (said or "").strip()
    try:
        wait = float(said)
    except ValueError:
        try:
            when = email.utils.parsedate_to_datetime(said)
        except (TypeError, ValueError, IndexError):
            return None
        if when.tzinfo is None:
            return None
        # a date already past means go again now, not a header to ignore
        wait = max(0.0, when.timestamp() - clock())
    if wait != wait or wait < 0 or wait == float("inf"):
        return None
    return int(wait) if wait == int(wait) else wait


def error_of(text):
    """-> (type, code) of an OpenAI error body, (None, None) for a body that
    is not one."""
    import json

    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return None, None
    error = data.get("error") if isinstance(data, dict) else None
    if not isinstance(error, dict):
        return None, None
    return error.get("type"), error.get("code")


@register
class OpenAIChat(Provider):
    """the step's messages in, one choice's text out. the model id comes from
    the connector's map, never from the source."""

    name = "openai"
    adapter = "openai-chat"
    wire = "openai-chat"
    kind = "api"
    plain = "OpenAI-compatible chat API"
    env_effort = False
    transport_kind = "http"
    needs_model = True
    home = HOME
    endpoints = ("openai", "gateway", "local")
    auth_kinds = ("key", "none")
    first_party = ()
    schemes = ("bearer", API_KEY_HEADER)
    providers = (("openai", "OpenAI", HOME, True),
                 ("openrouter", "OpenRouter", "https://openrouter.ai/api/v1",
                  False),
                 ("azure", "Azure OpenAI", "", False),
                 ("ollama", "Ollama", "http://localhost:11434/v1", False),
                 ("vllm", "vLLM", "http://localhost:8000/v1", False))
    provider_endpoints = {"openai": "openai", "openrouter": "gateway",
                          "azure": "gateway", "ollama": "local",
                          "vllm": "local"}
    provider_schemes = {"azure": API_KEY_HEADER}
    # the provider whose fourth field is True takes this map; the other
    # servers list their own models. no frontier rung: OpenAI lists none
    # above its flagship, so a frontier ask falls to strong, said
    default_models = {"light": {"model": "gpt-6-luna"},
                      "standard": {"model": "gpt-6.2-sol"},
                      "strong": {"model": "gpt-6.3-astra"}}

    @classmethod
    def capabilities(cls):
        return {"edits_files": False, "grants": "none",
                "sessions": "in_memory", "effort": True, "usage": "reported",
                "cost": "unknown", "served_model": "reported"}

    def __init__(self, **opts):
        Provider.__init__(self, **opts)
        self.kept = {}
        self.lock = threading.Lock()

    def _model(self):
        return self.opts.get("model") or ""

    def own_effort(self):
        return self.opts.get("effort") or ""

    def asks_for(self):
        return self._model() or None

    def chooses_model(self):
        return True

    def chooses_effort(self):
        return True

    def served(self, reply, records=None):
        from . import served as judge

        asked = self._model() or None
        answered = [reply.model] if reply.model else []
        return judge.judged(judge.from_reply(asked, answered), asked,
                            self.models)

    def output_limit(self):
        if not self.terse:
            return None
        limit = cap_for(self.asks_effort()) // TERSE_SHARE
        own = self.opts.get("max_tokens")
        return min(limit, int(own)) if own else limit

    def cap(self):
        """-> the token cap a call is sent, None to leave it to the server:
        a model's own limit may be below any figure chosen here."""
        return self.output_limit() or self.opts.get("max_tokens") or None

    def continues(self):
        return True

    def holds(self, session):
        with self.lock:
            return session in self.kept

    def history(self, carry):
        with self.lock:
            return list(self.kept.get(carry.get("from")) or [])

    def refuses(self):
        if self.connector is None:
            return NO_CONNECTOR.format(connectors.file_named())
        return Provider.refuses(self)

    def ask(self, prompt, timeout=None):
        refused = self.refuses()
        if refused:
            return unsent(refused)
        carry = self.carry
        sent = (self.history(carry) if carry is not None else []) \
            + [said("user", prompt)]
        reply = self.post(sent, timeout)
        reply.endpoint = (self.endpoint or {}).get("kind")
        if reply and carry is not None:
            chosen = str(uuid.uuid4())
            with self.lock:
                self.kept[chosen] = sent + [said("assistant", reply.text)]
                self.kept.pop(carry.get("from"), None)
            reply.session = chosen
            reply.kept = {"usage": reply.usage.raw if reply.usage else None,
                          "models": None, "cost": None}
        return reply

    def key(self):
        if self.auth == connectors.KEY:
            return connectors.key_of(self)
        return ""

    def url(self):
        endpoint = self.endpoint or {}
        if endpoint.get("kind") == "openai":
            return HOME + PATH
        return (endpoint.get("base_url") or "").rstrip("/") + PATH

    def may_have_worked(self, status):
        """a 408 or a 5xx can come after the upstream took the request, and
        a gateway's or a local server's status says nothing of its
        upstream."""
        return status == 408 or status >= 500 or \
            (self.endpoint or {}).get("kind") in ("gateway", "local")

    def headers(self, key):
        out = {"content-type": "application/json"}
        if key and self.scheme == API_KEY_HEADER:
            out[API_KEY_HEADER] = key
        elif key:
            out["authorization"] = "Bearer " + key
        return out

    def post(self, messages, timeout):
        from . import egress

        url = self.url()
        host = egress.host_of(url)
        if not egress.allowed(self.cleared_as, host):
            return unsent(egress.refusal(
                self.cleared_as, host, self.connector or self.name))
        try:
            key = self.key()
        except connectors.NoKey as e:
            return unsent(str(e))
        if not key.isascii() or any(c in key for c in "\r\n\v\f\0"):
            # refused here, as the http library's own words quote the key
            return unsent(UNSENDABLE.format(self.connector or self.name))
        body = {"model": self._model(), "messages": messages}
        effort = self.asks_effort()
        if effort:
            body["reasoning_effort"] = effort
        cap = self.cap()
        if cap:
            body["max_completion_tokens"] = int(cap)
        try:
            with httpx.Client(transport=self.transport) as client:
                r = client.post(url, json=body, timeout=httpx.Timeout(timeout),
                                headers=self.headers(key))
        except httpx.HTTPError as e:
            lost = isinstance(e, (httpx.TimeoutException, httpx.NetworkError,
                                  httpx.RemoteProtocolError))
            reply = Reply("", detail=short(str(e), 200), retryable=lost)
            if isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout,
                              httpx.PoolTimeout)):
                return no_work(reply)
            return reply
        if r.status_code >= 400:
            return self.failed(r)
        if not 200 <= r.status_code < 300:
            first = short(r.text, 120)
            return Reply("", detail=str(r.status_code) + " is no answer, and"
                         " a redirect is not followed"
                         + (": " + first if first else ""), retryable=False)
        try:
            data = r.json()
        except (ValueError, RecursionError):
            data = None
        if not isinstance(data, dict):
            first = short(r.text, 120)
            return Reply("", detail=str(r.status_code) + " and a body that is"
                         " not json" + (": " + first if first else ""),
                         retryable=False)
        return self.read(data, r.status_code)

    def failed(self, r):
        from agentweft.runner import errors

        detail = str(r.status_code) + " " + short(r.text, 160)
        kind, code = error_of(r.text)
        if kind == QUOTA or code in BILLING:
            reply = Reply("", detail=detail, retryable=False,
                          outage=errors.resets(r.text))
        elif errors.classify(r.text) is errors.Outage:
            reply = Reply("", detail=detail, retryable=False,
                          outage=errors.resets(r.text))
        else:
            reply = Reply("", detail=detail, retryable=again(r.status_code))
            if reply.retryable and r.status_code in (429, 503):
                reply.retry_after = wait_of(r.headers.get("retry-after"))
        return reply if self.may_have_worked(r.status_code) \
            else no_work(reply)

    def read(self, data, status):
        model = data.get("model")
        got = dict(usage=usage_of(data.get("usage")),
                   model=model if isinstance(model, str) and model else None)
        choices = data.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices else None
        message = choice.get("message") if isinstance(choice, dict) else None
        if not isinstance(message, dict):
            # a gateway that has begun its answer can only say it failed here
            error = data.get("error")
            why = error.get("message") if isinstance(error, dict) else error
            why = short(why, 120) if isinstance(why, str) else ""
            return Reply("", detail=str(status) + " with no choice holding a"
                         " message" + (": " + why if why else ""),
                         retryable=False, **got)
        refusal = message.get("refusal")
        if isinstance(refusal, str) and refusal.strip():
            return Reply("", detail=DECLINED + " (message refusal): "
                         + short(refusal, 120), retryable=False, **got)
        finish = choice.get("finish_reason")
        if finish == "length":
            return Reply("", detail=CAPPED + " (finish_reason length)",
                         retryable=False, **got)
        if finish == "content_filter":
            return Reply("", detail=DECLINED
                         + " (finish_reason content_filter)",
                         retryable=False, **got)
        if finish in ("tool_calls", "function_call") or \
                message.get("tool_calls"):
            return Reply("", detail=TOOLS_SAID.format(finish or "tool_calls"),
                         retryable=False, **got)
        content = text_of(message.get("content"))
        if content is None:
            return Reply("", detail=str(status) + " with a content that is"
                         " not text", retryable=False, **got)
        if not content:
            return Reply("", detail="an empty answer", **got)
        return Reply(content, **got)

    def check(self):
        refused = self.refuses()
        if refused:
            return False, refused
        if not self._model():
            return False, ("no model: map one per tier under models: in the"
                           " operator's connectors file ("
                           + connectors.file_named()
                           + "), or name one on the step")
        return True, model_said(self._model()) + ", " + effort_said(self)
