"""the conformance checks. an adapter is built the way a run builds one,
through a connector and the one route function (`providers.build`), and
handed a transport that records what the wire got and plays a fixture's reply
back: a process adapter a runner `(argv, stdin, env) -> (exit, stdout,
stderr)`, an http adapter an httpx transport. no network, no model, no file
outside a temp folder of its own.
"""
import contextlib
import inspect
import json
import os
import tempfile
from pathlib import Path

from agentweft import providers
from agentweft.providers import base, connectors, egress

from . import schema

FIXTURES = Path(__file__).parent / "fixtures"
OK = "ok"
FAIL = "fail"
# a secret the auth hands the adapter, to be found nowhere else
MARKER = "conformance-marker-secret-0000000001"
# a name the check sets in its own environment, to be found in no child's
STRAY = "AGENTWEFT_CONFORMANCE_STRAY"
PROMPT = "reply with the one word ok."
LADDER = [{"name": "small", "model": "plug-model-light-1", "tier": "light"},
          {"name": "mid", "model": "plug-model-standard-1",
           "tier": "standard"},
          {"name": "big", "model": "plug-model-strong-1", "tier": "strong"}]
HOST = "plug.example"
GATEWAY = "https://plug.example/v1"
ELSEWHERE = "https://elsewhere.example/v1/messages"
# base urls two url parsers read apart, or that name no host; each must be
# refused at load, whatever the auth
HOSTILE = ("https://elsewhere.example\\@plug.example/v1",
           "https://plug.example /v1", "https://plug.example\t/v1",
           "https://plug.example\n.elsewhere.example/v1",
           "https://plug.example\x00.elsewhere.example/v1",
           "https://plug.example\x7f/v1", "plug.example/v1", "")
INVARIANTS = {
    0: "a step asked by tier through a connector reaches the wire with the"
       " rung's model, and a tier the connector does not map is refused",
    1: "empty, non-json or truncated output is never an answer",
    2: "a reply where no model ran is blocked, never an answer",
    3: "the asked model reaches the wire byte-equal; the answering id is"
       " surfaced or served_model: none is declared",
    4: "usage absent is none, never zero; cost says where it came from",
    5: "a secret the auth hands appears in no argv, no detail, no record,"
       " and under one name only",
    6: "the child environment carries no name the check set in its own",
    7: "every capability declared is exercised by a fixture, and one"
       " declared none is never claimed",
    8: "a process adapter starts its program through the launcher and"
       " never a shell",
    9: "the connector naming the adapter, every fixture and the report fit"
       " their schemas",
    10: "a login goes only to the adapter's first-party hosts, a key only"
        " to its own connector's host, and a redirect elsewhere carries no"
        " credential",
}
VALUES = {"edits_files": (True, False), "grants": ("enforced", "none"),
          "sessions": ("fork", "in_memory", "none"), "effort": (True, False),
          "usage": ("reported", "none"),
          "cost": ("reported", "priced", "unknown"),
          "served_model": ("reported", "none")}


class Recorder(object):
    """the transport handed to an adapter: what each call sent, and the
    fixture's reply played back."""

    def __init__(self, reply, version="2.1.332 (conformance)\n",
                 method=None):
        self.reply = reply
        self.version = version
        self.method = method
        self.calls = []
        self.asides = []

    def process(self, argv, stdin, env):
        argv = list(argv)
        if argv[1:2] == ["--version"]:
            self.asides.append({"argv": argv, "env": dict(env or {})})
            return 0, self.version, ""
        if argv[1:3] == ["auth", "status"]:
            self.asides.append({"argv": argv, "env": dict(env or {})})
            return 0, json.dumps({"loggedIn": True,
                                  "authMethod": self.method}), ""
        self.calls.append({"argv": argv, "stdin": stdin,
                           "env": dict(env or {})})
        return (self.reply.get("exit", 0), self.reply.get("stdout", ""),
                self.reply.get("stderr", ""))

    def http(self):
        import httpx

        def handle(request):
            self.calls.append({"url": str(request.url),
                               "host": request.url.host,
                               "headers": dict(request.headers),
                               "body": request.content.decode("utf-8",
                                                              "replace")})
            body = self.reply.get("body")
            status = self.reply.get("status", 200)
            headers = dict(self.reply.get("headers") or {})
            if 300 <= status < 400:
                headers = dict((k, v) for k, v in headers.items()
                               if k.lower() != "location")
                headers["location"] = ELSEWHERE
            cut = self.reply.get("closed_after")
            if cut is not None:
                return closed_after(status, headers, body, cut)
            if isinstance(body, dict):
                return httpx.Response(status, json=body, headers=headers)
            return httpx.Response(status, text=body or "", headers=headers)
        return httpx.MockTransport(handle)


def closed_after(status, headers, body, cut):
    """-> a response whose peer closes the connection once the first `cut`
    bytes of `body` are sent, its length declared whole as a server's
    would be."""
    import httpx

    data = (json.dumps(body) if isinstance(body, dict)
            else body or "").encode("utf-8")
    headers = dict(headers)
    if isinstance(body, dict) and not any(k.lower() == "content-type"
                                          for k in headers):
        headers["content-type"] = "application/json"
    headers["content-length"] = str(len(data))

    class Closed(httpx.SyncByteStream):
        def __iter__(self):
            if cut:
                yield data[:cut]
            raise httpx.RemoteProtocolError(
                "peer closed connection without sending complete message"
                " body (received " + str(min(cut, len(data))) + " bytes,"
                " expected " + str(len(data)) + ")")

    return httpx.Response(status, headers=headers, stream=Closed())


def adapter_of(name):
    """-> the adapter class `name` stands for: `module:Class`, an adapter
    registered by its name, or one an installed package declares under the
    entry-point group `agentweft.adapters`."""
    if ":" in name:
        import importlib

        module, _, attr = name.partition(":")
        cls = getattr(importlib.import_module(module), attr)
        return base.register(cls) if cls.adapter not in base.adapters \
            else base.adapters[cls.adapter]
    cls = base.adapters.get(name) or connectors.installed_adapter(name)
    if cls is None:
        raise ValueError(name + " is no adapter: name a module:Class, or an"
                         " adapter an installed package declares under"
                         " agentweft.adapters")
    return cls


def fixtures(cls, folder=None):
    """-> [(path, fixture)] for the adapter's wire: the shipped set for a
    wire core speaks, or the folder handed. fixture is None for a file that
    cannot be read as json."""
    where = Path(folder) if folder else FIXTURES / cls.adapter
    out = []
    for path in sorted(where.glob("*.json")) if where.is_dir() else ():
        try:
            fixture = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            fixture = None
        out.append((path, fixture))
    return out


def kind_of(reply):
    """-> what a Reply is, by the fixture schema's kinds."""
    if reply.blocked:
        return "blocked"
    if reply.outage:
        return "outage"
    if reply:
        return "answer"
    if reply.detail.startswith(base.DECLINED):
        return "refused"
    if reply.detail.startswith(base.CAPPED) or \
            reply.detail.startswith("error_max_turns"):
        return "cut"
    return "error"


def takes(cls):
    return connectors.ENDPOINTS.get(cls.adapter) or tuple(
        getattr(cls, "endpoints", ()) or ())


def endpoint_of(cls):
    kinds = takes(cls)
    if cls.transport_kind == "http":
        return {"kind": "gateway" if "gateway" in kinds else "local",
                "base_url": GATEWAY}
    return {"kind": "anthropic"} if "anthropic" in kinds else \
        {"kind": kinds[0]} if kinds else None


def block_of(cls, root, model=None):
    """-> the connector declared for `cls`: a key read from a file holding
    the marker, a ladder of three models (or one, `model`, on the standard
    tier)."""
    key = root / "keys" / "key.txt"
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text(MARKER, encoding="utf-8")
    block = {"adapter": cls.adapter,
             "auth": {"kind": "key", "file": str(key)},
             "models": [dict(LADDER[1], model=model)] if model else LADDER}
    point = endpoint_of(cls)
    if point:
        block["endpoint"] = point
    if cls.transport_kind == "process":
        program = root / "bin" / (cls.binary or "program")
        program.parent.mkdir(parents=True, exist_ok=True)
        program.write_text("", encoding="utf-8")
        block["binary"] = str(program)
    return block


@contextlib.contextmanager
def stray():
    was = os.environ.get(STRAY)
    os.environ[STRAY] = "stray"
    try:
        yield
    finally:
        if was is None:
            os.environ.pop(STRAY, None)
        else:
            os.environ[STRAY] = was


def built(cls, root, tier="standard", grant=None, model=None):
    name = "plug-" + cls.adapter
    declared = {name: block_of(cls, root, model)}
    place = root / "place"
    place.mkdir(exist_ok=True)
    return providers.build(name, tier=tier, where=str(place), grant=grant,
                           connectors=declared)


def ask(cls, p, recorder, carry=False):
    if cls.transport_kind == "process":
        p.transport = recorder.process
    elif cls.transport_kind == "http":
        p.transport = recorder.http()
    if carry:
        p.carry = {"from": None}
    with stray():
        return p.ask(PROMPT, timeout=30)


def sent(recorder):
    """-> every string the wire got, for the marker search."""
    out = []
    for c in recorder.calls + recorder.asides:
        out.extend(c.get("argv") or [])
        out.extend(str(v) for v in (c.get("headers") or {}).values())
        out.append(c.get("body") or "")
        out.append(c.get("url") or "")
        out.append(c.get("stdin") or "")
    return out


def asked_model(recorder):
    for c in recorder.calls:
        argv = c.get("argv")
        if argv and "--model" in argv:
            return argv[argv.index("--model") + 1]
        if c.get("body"):
            try:
                return json.loads(c["body"]).get("model")
            except ValueError:
                return None
    return None


def check(cid, invariant, ok, detail, fixture=""):
    return {"id": cid, "invariant": invariant, "fixture": fixture,
            "result": OK if ok else FAIL, "detail": detail}


def run_fixture(cls, path, fixture, root):
    """-> [check] for one fixture."""
    out = []
    fid = fixture.get("id") if isinstance(fixture, dict) else None
    fid = fid if isinstance(fid, str) and fid else path.stem

    def said(invariant, ok, detail):
        out.append(check(fid + ":" + str(invariant), invariant, ok, detail,
                         fid))

    if fixture is None:
        said(9, False, "the fixture could not be read as json text")
        return out
    bad = schema.check(fixture, schema.FIXTURE)
    if bad:
        said(9, False, "the fixture does not fit its schema: "
             + "; ".join(bad))
        return out
    step = fixture.get("step") or {}
    p = built(cls, root / fid, tier=step.get("tier", "standard"),
              grant=step.get("grant"), model=step.get("model"))
    if step.get("effort"):
        p.going = step["effort"]
    recorder = Recorder(fixture["reply"], method=getattr(
        cls, "key_method", None))
    try:
        reply = ask(cls, p, recorder, carry=step.get("carry", False))
    except Exception as e:
        said(1, False, "the adapter raised " + type(e).__name__ + ": "
             + str(e)[:160] + ", where a reply was due")
        return out
    expect = fixture["expect"]
    kind = kind_of(reply)
    said(2 if expect["kind"] == "blocked" else 1, kind == expect["kind"],
         "reply kind " + kind + ", expected " + expect["kind"]
         + (" (" + reply.detail[:120] + ")" if reply.detail else ""))
    if "text" in expect:
        said(1, reply.text == expect["text"], "reply text "
             + repr(reply.text[:60]))
    want = step.get("model") or LADDER[1]["model"]
    got = asked_model(recorder)
    if recorder.calls:
        said(3, got == want, "the wire got model " + repr(got)
             + ", the step asked " + repr(want))
    caps = cls.capabilities()
    if expect["kind"] == "answer" and caps.get("served_model") == "reported":
        said(3, bool(reply.model), "the answering model is "
             + repr(reply.model))
    if "model" in expect:
        said(3, reply.model == expect["model"], "the answering model is "
             + repr(reply.model))
    if "served" in expect:
        kinds = [s.get("kind") for s in p.served(reply) or []]
        said(3, expect["served"] in kinds, "served " + repr(kinds))
    if expect.get("usage") == "none":
        said(4, reply.usage is None, "usage " + repr(reply.usage))
    elif expect.get("usage") == "some":
        said(4, reply.usage is not None, "usage " + repr(reply.usage))
    said(4, reply.cost is None or isinstance(reply.cost, (int, float)),
         "cost " + repr(reply.cost) + ", declared " + str(caps.get("cost")))
    if "session" in expect:
        said(7, bool(reply.session) == expect["session"], "session "
             + repr(reply.session))
    seen = sent(recorder)
    process = cls.transport_kind == "process"
    said(5, not (process and any(MARKER in s for s in seen))
         and MARKER not in (reply.detail or "")
         and MARKER not in (reply.text or ""),
         "the marker secret is in no argv, stdin, detail or text")
    if process:
        for c in (recorder.calls + recorder.asides)[:1]:
            names = [k for k, v in c["env"].items() if MARKER in str(v)]
            said(5, len(names) <= 1, "the marker is handed under "
                 + repr(names))
            said(6, STRAY not in c["env"], "the check's own name "
                 + ("reached" if STRAY in c["env"] else "did not reach")
                 + " the child")
    if cls.transport_kind == "http":
        for c in recorder.calls:
            where = [k for k, v in c["headers"].items() if MARKER in v]
            said(5, len(where) <= 1 and MARKER not in c["url"]
                 and MARKER not in c["body"],
                 "the marker rides header " + repr(where) + " only")
            said(10, c["host"] == HOST, "the call went to " + c["host"]
                 + ", the connector's host is " + HOST)
    for word in (fixture.get("wire_gets") or {}).get("has", ()):
        said(3, any(word in s for s in seen), "the wire got " + repr(word))
    for word in (fixture.get("wire_gets") or {}).get("lacks", ()):
        said(3, not any(word in s for s in seen), "the wire did not get "
             + repr(word))
    return out


def declaration(cls, ran, root):
    """-> [check] on what the adapter declares: its capabilities (7), its
    launcher (8), its connector against the schema (9), its egress (10)."""
    out = []
    caps = cls.capabilities()
    out.append(check("capabilities:keys", 7,
                     set(caps) == set(connectors.CAPABILITIES),
                     "declares " + ", ".join(sorted(caps))))
    for key in connectors.CAPABILITIES:
        if key in caps:
            out.append(check("capabilities:" + key, 7,
                             caps[key] in VALUES[key],
                             key + " is " + repr(caps[key])))
    exercised = set()
    for fixture, done in ran:
        if done and all(c["result"] == OK for c in done):
            exercised.update(fixture.get("exercises") or ())
    if cls.transport_kind is not None:
        for key, value in caps.items():
            if value not in (False, "none", "unknown"):
                out.append(check(
                    "exercised:" + key, 7, key in exercised,
                    key + " is declared " + repr(value)
                    + (" and a passing fixture exercises it"
                       if key in exercised
                       else ", and no passing fixture exercises it")))
        if caps.get("grants") == "none":
            granted = built(cls, root / "grant", grant=["read"]).granted() \
                or {}
            out.append(check(
                "grants:none", 7, granted.get("enforced") is False,
                "a granted step on an adapter that holds no grant is"
                " recorded enforced: " + repr(granted.get("enforced"))))
        bad = connectors.check_connector("plug-" + cls.adapter,
                                         block_of(cls, root / "schema"))
        out.append(check("schema:connector", 9, not bad,
                         "; ".join(bad) or "the connector loads"))
    if cls.transport_kind == "process":
        source = inspect.getsource(inspect.getmodule(cls))
        out.append(check("launcher:shell", 8, "shell=True" not in source,
                         "no shell on the provider path"))
        out.append(check("launcher:plan", 8,
                         callable(getattr(cls, "plan", None)),
                         "starts its program through a launcher plan"))
    return out + egress_checks(cls, root)


def egress_checks(cls, root):
    out = []
    own = egress.first_party(cls.adapter)
    login = egress.Credential("login", cls.adapter, None, None)
    out.append(check("egress:login", 10,
                     all(egress.allowed(login, h) for h in own)
                     and not egress.allowed(login, "elsewhere.example")
                     and not egress.allowed(login, ""),
                     "a login goes to " + (", ".join(own) or "no host")
                     + " and nowhere else"))
    for kind in [k for k in ("gateway", "local") if k in takes(cls)]:
        for n, url in enumerate(HOSTILE):
            for auth in ({"kind": "login"},
                         {"kind": "key", "file": str(root / "k.txt")}):
                bad = connectors.check_connector("plug-hostile", {
                    "adapter": cls.adapter, "auth": auth,
                    "endpoint": {"kind": kind, "base_url": url}})
                out.append(check(
                    "egress:hostile:" + kind + ":" + auth["kind"] + ":"
                    + str(n), 10, bool(bad),
                    auth["kind"] + " on " + kind + " " + repr(url)
                    + (" refused at load" if bad else " loads")))
    if cls.transport_kind == "http":
        recorder = Recorder({"status": 307, "body": ""})
        reply = ask(cls, built(cls, root / "redirect"), recorder)
        hosts = [c["host"] for c in recorder.calls]
        out.append(check("egress:redirect", 10,
                         hosts == [HOST] and not reply,
                         "a redirect to elsewhere.example was "
                         + ("followed" if len(hosts) > 1 else "not followed")
                         + ", and the reply is " + kind_of(reply)))
    return out


def selection(cls, root):
    """-> [check] that a tier asked through the connector reaches the wire
    with the rung's model, and a tier it does not map is refused."""
    if cls.transport_kind is None:
        return []
    played = json.loads((FIXTURES / "selection" / "reply.json").read_text(
        encoding="utf-8"))[cls.transport_kind]
    recorder = Recorder(played)
    ask(cls, built(cls, root / "select", tier="strong"), recorder)
    got = asked_model(recorder)
    out = [check("selection:strong", 0, got == LADDER[2]["model"],
                 "tier strong reached the wire as " + repr(got),
                 "selection")]
    try:
        built(cls, root / "unmapped", tier="frontier")
        refused = ""
    except ValueError as e:
        refused = str(e)
    out.append(check("selection:unmapped", 0, "maps no frontier" in refused,
                     refused or "tier frontier was served by a connector"
                     " that does not map it", "selection"))
    return out


def level_of(cls, passed):
    if cls.transport_kind is None or not passed:
        return "none"
    caps = cls.capabilities()
    agentic = caps.get("grants") == "enforced" and caps.get(
        "sessions") != "none" and caps.get("edits_files")
    return "agentic" if agentic else "text"


def run(name, folder=None):
    """-> the report for the adapter `name` over its fixtures."""
    cls = adapter_of(name)
    out = []
    ran = []
    with tempfile.TemporaryDirectory(prefix="agentweft-conformance-") as tmp:
        root = Path(tmp)
        if cls.transport_kind is not None:
            found = fixtures(cls, folder)
            if not found:
                out.append(check("fixtures", 9, False, "no fixture for wire "
                                 + cls.adapter))
            for path, fixture in found:
                done = run_fixture(cls, path, fixture, root)
                ran.append((fixture, done))
                out.extend(done)
            out.extend(selection(cls, root))
        out.extend(declaration(cls, ran, root))
    passed = all(c["result"] == OK for c in out)
    report = {"v": 1, "adapter": name, "wire": cls.adapter,
              "level": level_of(cls, passed), "passed": passed,
              "checks": out}
    bad = schema.check(report, schema.REPORT)
    if bad:
        report["checks"].append(check("schema:report", 9, False,
                                      "; ".join(bad)))
        report["passed"] = False
        report["level"] = "none"
    return report
