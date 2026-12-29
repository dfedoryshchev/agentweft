import os
import threading
import uuid

import httpx

from agentweft.flow.spec import CACHE

from . import connectors
from .base import (CUT, KEPT_WARM, TERSE_SHARE, Life, Provider, Reply, Usage,
                   again, asked_for, cap_for, effort_said, model_said,
                   no_work, register, say_again, unsent)

VERSION = "2023-06-01"
FIRST_PARTY_URL = "https://api.anthropic.com/v1/messages"
MESSAGES_PATH = "/v1/messages"

# what a step that carries its session on asks the cache for when nothing chose
LONG_LIFE = CACHE[-1]
WARM = "reply with the one word ok."
WARM_TOKENS = 256


def said(role, text):
    return {"role": role, "content": [{"type": "text", "text": text}]}


def marked(messages, span):
    """-> messages with the last block of the last one marked for the cache,
    to live `span`. the kept history stays unmarked, so the marks never pile
    up."""
    last = dict(messages[-1])
    blocks = [dict(b) for b in last["content"]]
    blocks[-1]["cache_control"] = {"type": "ephemeral", "ttl": span}
    last["content"] = blocks
    return list(messages[:-1]) + [last]


@register
class ApiProvider(Provider):
    """http, no sdk. the model id comes from config or the environment and is
    never written down in here - a version string in the source is a thing that
    rots quietly."""

    name = "api"
    env_effort = False
    adapter = "anthropic-messages"
    kind = "api"
    plain = "Anthropic Messages API"
    endpoints = ("anthropic", "gateway", "local")
    auth_kinds = ("key", "none")
    providers = (("anthropic", "Anthropic", "https://api.anthropic.com",
                  True),)
    wire = "anthropic-messages"
    tier_table = "claude-sub"
    transport_kind = "http"
    needs_model = True
    # it has no login, so no host a login may go to
    first_party = ()
    home = FIRST_PARTY_URL

    @classmethod
    def capabilities(cls):
        return {"edits_files": False, "grants": "none",
                "sessions": "in_memory", "effort": True, "usage": "reported",
                "cost": "priced", "served_model": "reported"}

    def __init__(self, **opts):
        Provider.__init__(self, **opts)
        # the messages of each session a step can carry on, by id. they live
        # as long as this process: a run carried on in another one starts
        # the step afresh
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

    def served(self, reply, records=None):
        """the request body's `model` beside the response's own."""
        from . import served as judge

        asked = self._model() or None
        answered = [reply.model] if reply.model else []
        return judge.judged(judge.from_reply(asked, answered), asked,
                            self.models)

    def chooses_effort(self):
        return True

    def _cap(self, effort=None):
        return int(self.opts.get("max_tokens",
                                 cap_for(effort or self.asks_effort())))

    def output_limit(self):
        if not self.terse:
            return None
        return min(self._cap(), cap_for(self.asks_effort()) // TERSE_SHARE)

    def continues(self):
        return True

    def cache_lives(self):
        """only a call that carries a session on marks a block for the
        cache."""
        return CACHE if self.carry is not None else ()

    def holds(self, session):
        with self.lock:
            return session in self.kept

    def history(self, carry):
        with self.lock:
            return list(self.kept.get(carry.get("from")) or [])

    def ask(self, prompt, timeout=None):
        carry = self.carry
        if carry is None:
            return self.post([{"role": "user", "content": prompt}], timeout)
        sent = self.history(carry) + [said("user", prompt)]
        life = self.cache_life()
        reply = asked_for(self.post(marked(
            sent, life.span if life else LONG_LIFE), timeout), life)
        if reply.usage is not None:
            before = [(reply.model, carry.get("usage"))] \
                if carry.get("from") else []
            say_again(reply, before + [(reply.model, reply.usage.raw)],
                      len(before))
        if reply:
            # a new id for every answer: the session carried on is left as
            # it was, so a go that fails goes again from the same point
            chosen = str(uuid.uuid4())
            with self.lock:
                self.kept[chosen] = sent + [said("assistant", reply.text)]
                # the runner goes on only from a step's newest session
                self.kept.pop(carry.get("from"), None)
            reply.session = chosen
            reply.kept = {"usage": reply.usage.raw if reply.usage else None,
                          "models": None, "cost": None}
        return reply

    def warm(self, carry, timeout=None, stop=None):
        before = self.history(carry)
        if not before:
            return None
        span = carry.get("cache") or LONG_LIFE
        return asked_for(self.post(
            marked(before + [said("user", WARM)], span), timeout,
            carry.get("effort"), WARM_TOKENS), Life(span, KEPT_WARM))

    def key(self):
        """-> the key a request carries: the connector's key file, read now,
        none for a connector that carries none, else `API_KEY`. raises NoKey
        when the file cannot hand one."""
        if self.auth == connectors.KEY:
            return connectors.key_of(self)
        if self.auth == connectors.NONE:
            return ""
        return os.environ.get("API_KEY", "")

    def url(self):
        """-> where a request goes: the connector's endpoint, else the
        block's `url` or `API_URL`."""
        endpoint = self.endpoint
        if endpoint is None:
            return self.opts.get("url") or os.environ.get("API_URL", "")
        if endpoint.get("kind") == "anthropic":
            return FIRST_PARTY_URL
        return endpoint["base_url"].rstrip("/") + MESSAGES_PATH

    def may_have_worked(self, status):
        """whether a model may have run on a go answered with an error
        `status`: a 408 or a 5xx can come after the upstream took the request,
        and the status of a gateway or a local server, often a proxy, says
        nothing of what its upstream did."""
        return status == 408 or status >= 500 or \
            (self.endpoint or {}).get("kind") in ("gateway", "local")

    def post(self, messages, timeout, effort=None, cap=None):
        from . import egress

        url = self.url()
        credential = self.cleared_as or egress.Credential(
            connectors.INHERIT, self.adapter, None, None)
        host = egress.host_of(url)
        if not egress.allowed(credential, host):
            return unsent(egress.refusal(
                credential, host, self.connector or self.name))
        try:
            key = self.key()
        except connectors.NoKey as e:
            return unsent(str(e))
        if not key and self.auth != connectors.NONE:
            return unsent("no API_KEY set")
        if effort is None:
            effort = self.asks_effort()
        cap = cap or self.output_limit() or self._cap(effort)
        body = {"model": self._model(), "max_tokens": cap,
                "messages": messages}
        if effort:
            body["output_config"] = {"effort": effort}
        try:
            # this was httpx.Timeout(timeout, read=None), which is a real
            # setting and means wait forever for the body. connect was honored,
            # so it never failed - it just never came back. the flow said 300
            # and meant 300 to answer the phone and unlimited to talk.
            headers = {"anthropic-version": VERSION,
                       "content-type": "application/json"}
            if key and self.scheme == connectors.BEARER:
                headers["authorization"] = "Bearer " + key
            elif key:
                headers["x-api-key"] = key
            if self.transport is not None:
                with httpx.Client(transport=self.transport) as client:
                    r = client.post(url, json=body,
                                    timeout=httpx.Timeout(timeout),
                                    headers=headers)
            else:
                r = httpx.post(url, json=body,
                               timeout=httpx.Timeout(timeout),
                               headers=headers)
        except httpx.HTTPError as e:
            lost = isinstance(e, (httpx.TimeoutException, httpx.NetworkError,
                                  httpx.RemoteProtocolError))
            reply = Reply("", detail=str(e)[:200], retryable=lost)
            if isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout,
                              httpx.PoolTimeout)):
                return no_work(reply)
            return reply
        if r.status_code >= 400:
            from agentweft.runner import errors

            detail = str(r.status_code) + " " + r.text[:160]
            if errors.classify(r.text) is errors.Outage:
                reply = Reply("", detail=detail, retryable=False,
                              outage=errors.resets(r.text))
            else:
                reply = Reply("", detail=detail,
                              retryable=again(r.status_code))
            return reply if self.may_have_worked(r.status_code) \
                else no_work(reply)
        if not 200 <= r.status_code < 300:
            first = (r.text or "").strip()[:120]
            return Reply("", detail=str(r.status_code) + " is no answer, and"
                         " a redirect is not followed"
                         + (": " + first if first else ""), retryable=False)
        try:
            data = r.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            first = (r.text or "").strip()[:120]
            return Reply("", detail=str(r.status_code) + " and a body that is"
                         " not json" + (": " + first if first else ""),
                         retryable=False)
        said = dict(usage=Usage.of(data.get("usage"), requests=1),
                    model=data.get("model") or None)
        # a 200 that stopped at the cap or declined is not a whole answer
        cut = CUT.get(data.get("stop_reason"))
        if cut:
            return Reply("", detail=cut, retryable=False, **said)
        content = data.get("content", [])
        if not isinstance(content, list) or \
                not all(isinstance(b, dict) for b in content):
            return Reply("", detail=str(r.status_code) + " with a content"
                         " that is not a list of blocks", retryable=False,
                         **said)
        parts = [b.get("text", "") for b in content]
        return Reply("".join(parts), **said)

    def check(self):
        refused = self.refuses()
        if refused:
            return False, refused
        if self.auth == connectors.INHERIT and not os.environ.get("API_KEY"):
            return False, "no API_KEY set"
        if not self._model():
            mapped = [t for t in connectors.schema.TIERS
                      if t in (self.models or {})]
            if mapped:
                return False, ("no model: " + str(self.connector) + " maps "
                               + ", ".join(mapped) + " and no standard,"
                               " which a step that asks no tier takes: map"
                               " standard under models: in the operator's"
                               " connectors file (" + connectors.file_named()
                               + "), or name a tier on the step")
            return False, ("no model: map one per tier under models: in the"
                           " operator's connectors file ("
                           + connectors.file_named()
                           + "), or name one on the step")
        return True, model_said(self._model()) + ", " + effort_said(self)
