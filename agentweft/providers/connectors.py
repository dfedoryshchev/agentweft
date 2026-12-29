"""a connector: a named route to a model, declared once by the operator.

a connector is an adapter (the wire the call is made on), an endpoint, an
auth (which credential, by kind, never its value), a model per tier, and what
the adapter can do. the built-ins below need no declaring; every other one
lives in the operator's own connectors file, found at AGENTWEFT_CONNECTORS,
else `connectors.yml` in the operator's folder (`settings.operator_home`,
the one place that finds it), and held to the
schema in `connector_schema.py`. a flow or project.yml names a connector and never
declares one: where a credential comes from and where it goes is the
person's to say, and project.yml is the repo's file, which a clone ships and
a step can write for the next run.

the auth kinds: `login` is the cli's own login and nothing that ranks above
it (every key, token and switch is stripped); `key` hands the process the key
read at the call from the auth's `file`, else from the file
AGENTWEFT_KEY_FILE names, and no login token, as `x-api-key` or, with
`scheme: bearer`, as a bearer token; `cloud-chain` hands only the names that
say where the cloud's own login lives (a profile, a region); `none` carries
nothing. where each may go is `egress.py`'s to decide.
"""
import os
from importlib.metadata import entry_points
from pathlib import Path

from agentweft.flow import spec

from . import connector_schema as schema
from .base import adapters as ADAPTERS
from .base import register

# the entry-point groups an installed package declares an adapter or an auth
# plug under: name = what a connector's `adapter:` or `auth: {kind:}` says,
# value = `module:Class`. read only for a name the operator's file uses that
# core does not have
ADAPTER_GROUP = "agentweft.adapters"
AUTH_GROUP = "agentweft.auth"
# the auth plugs loaded, by kind: each hands a key at the call
# (`credential(auth) -> str`), sent the way the auth's `scheme` says
AUTH_PLUGS = {}


def declared_under(group, name):
    """-> the object an installed package declares as `name` under `group`,
    loaded now; None when none does."""
    for point in entry_points(group=group):
        if point.name == name:
            return point.load()
    return None


def installed_adapter(name):
    """-> the adapter class `name` stands for, core's or one an installed
    package declares under ADAPTER_GROUP (registered on first use); None for
    none."""
    if not isinstance(name, str):
        return None
    if name in ADAPTERS:
        return ADAPTERS[name]
    cls = declared_under(ADAPTER_GROUP, name)
    if cls is None:
        return None
    if getattr(cls, "adapter", None) != name:
        raise ValueError(ADAPTER_GROUP + ": " + name + " loads a class whose"
                         " adapter is " + repr(getattr(cls, "adapter", None)))
    return register(cls)


def installed_auth(kind):
    """-> the auth plug `kind` stands for, one an installed package declares
    under AUTH_GROUP (made once); None for none or a kind core has."""
    if not isinstance(kind, str) or kind in schema.AUTH_KINDS:
        return None
    if kind not in AUTH_PLUGS:
        cls = declared_under(AUTH_GROUP, kind)
        if cls is None:
            return None
        AUTH_PLUGS[kind] = cls()
    return AUTH_PLUGS[kind]


def plugged(block):
    """-> the connector schema node for `block`: the shipped one, its
    adapter and auth kind lists widened by the plugs the block names that an
    installed package declares. raises ValueError for a name no package
    declares."""
    import copy

    node = schema.SCHEMA["$defs"]["connector"]
    adapter = block.get("adapter")
    auth = block.get("auth")
    kind = auth.get("kind") if isinstance(auth, dict) else None
    wide_adapter = isinstance(adapter, str) and adapter not in schema.ADAPTERS
    wide_auth = isinstance(kind, str) and kind not in schema.AUTH_KINDS
    if not wide_adapter and not wide_auth:
        return node
    node = copy.deepcopy(node)
    if wide_adapter:
        if installed_adapter(adapter) is None:
            raise ValueError("adapter: should be one of "
                             + ", ".join(schema.ADAPTERS) + ", or one an"
                             " installed package declares under "
                             + ADAPTER_GROUP + "; none declares " + adapter)
        node["properties"]["adapter"]["enum"].append(adapter)
    if wide_auth:
        plug = installed_auth(kind)
        if plug is None:
            raise ValueError("auth: kind: should be one of "
                             + ", ".join(schema.AUTH_KINDS) + ", or one an"
                             " installed package declares under "
                             + AUTH_GROUP + "; none declares " + kind)
        held = node["properties"]["auth"]
        held["properties"]["kind"]["enum"].append(kind)
        held["additionalProperties"] = True
    return node

LOGIN = "login"
KEY = "key"
CLOUD = "cloud-chain"
NONE = "none"
BEARER = "bearer"
# a step on no connector (an inline block naming a provider and no
# connector): it passes the run's environment on as it is. nobody may write it
INHERIT = "inherit"
# who serves a call nothing else names
DEFAULT = "claude-sub"
FROM_DEFAULT = "built-in default"
FROM_DEFAULT_FIX = ("{} serves this call as the built-in default, since nothing"
                " named a connector for it: name another under `select:"
                " default` in the operator's connectors file, or set"
                " AGENTWEFT_PROVIDER")

CAPABILITIES = ("edits_files", "grants", "sessions", "effort", "usage", "cost",
                "served_model")

ENV = "AGENTWEFT_CONNECTORS"
FILE = "connectors.yml"

FIRST_PARTY = {"kind": "anthropic"}

BUILT_IN = {"claude-sub": {"adapter": "claude-cli", "endpoint": FIRST_PARTY,
                           "auth": {"kind": LOGIN}},
            "claude-api": {"adapter": "claude-cli", "endpoint": FIRST_PARTY,
                           "auth": {"kind": KEY, "scheme": "x-api-key"}},
            "stub": {"adapter": "stub", "auth": {"kind": NONE}}}
# what the operator's file may set on a built-in's name
BUILT_IN_KEYS = ("models", "binary", "takeover", "cache")
ASK = "ask"
# the adapters that start a program of their own, the ones `binary:` is for
STARTS = ("claude-cli", "codex-cli")
# the adapters that ask for a prompt cache's lifetime, the ones `cache:` is for
CACHES = ("claude-cli", "anthropic-messages")

# the keys of a resolved block that are the connector's, not the provider's
OWN = ("connector", "auth", "key_file", "scheme", "endpoint", "models",
       "profile", "cleared_as", "resolved")
# an inline block may not say any of these: they pick a credential or where
# it goes, which only a connector declares
INLINE_REFUSED = ("auth", "key_file", "scheme", "endpoint", "models",
                  "profile", "cleared_as", "connector", "resolved",
                  "key_plug")
# a resolved block carries this, which no yaml can write
RESOLVED = object()

# the connector-file keys that were spellings once, and what replaced them
OLD_KINDS = {"cli": "claude-cli", "api": "anthropic-messages", "fake": "stub"}
NEW_KEY = "`auth: {kind: key, file: <full path>}`"
OLD_AUTH = {"subscription": "auth: subscription is an old spelling; write"
                            " `auth: {kind: login}`",
            "api-key": "auth: api-key is an old spelling; write " + NEW_KEY,
            INHERIT: "auth: inherit is removed: every connector declares its"
                     " credential, `auth: {kind: login}`, `{kind: key, file:"
                     " <full path>}` or `{kind: none}`"}
WHERE = ("are declared only in the operator's connectors file ("
         + ENV + ", else " + FILE + " in the operator's folder:"
         " AGENTWEFT_HOME, else the user config folder)")


def named_path():
    """-> the file AGENTWEFT_CONNECTORS names, None when it names none."""
    named = os.environ.get(ENV, "").strip()
    return Path(named).expanduser() if named else None


def file_named():
    """-> the connectors file a run reads, or the one it would read once it
    is written, as text for a message."""
    from agentweft.runner import settings

    path = named_path()
    if path is not None:
        return str(path)
    try:
        return str(settings.operator_home() / FILE)
    except ValueError:
        return FILE + " in the folder " + settings.HOME + " names"


# the names a model or an effort was once read from per tier (no longer read,
# so one set beside a connector step is refused with the fix), and the bare
# pair a step on no connector still reads
ENV_WORDS = ("MODEL", "EFFORT")
ENV_TIERS = tuple(t.upper() for t in spec.OLD_TIERS) \
    + tuple(t.upper() for t in schema.TIERS)


def env_set(names, environ=None):
    """-> (the names of `names` the environment sets, sorted, where they came
    from: the place's `.env` that set them, else the shell)."""
    from agentweft.runner import settings

    environ = os.environ if environ is None else environ
    set_ = sorted(n for n in names if (environ.get(n) or "").strip())
    whose = sorted(set(settings.DOTENV.get(n, "") for n in set_))
    said = ", ".join(w for w in whose if w) or "the shell"
    if "" in whose and said != "the shell":
        said = "the shell and " + said
    return set_, said


def env_notice():
    """-> the one line a run on a connector prints when the environment
    sets a bare MODEL or EFFORT, which other tools set too and no step on
    a connector reads; "" when neither is set."""
    set_, whose = env_set(ENV_WORDS)
    if not set_:
        return ""
    return (", ".join(set_) + (" is" if len(set_) == 1 else " are")
            + " set in " + whose + "; a step on a connector does not read "
            + ("it" if len(set_) == 1 else "them"))


def env_refused(p, environ=None, file=None):
    """-> why a step on a connector may not start while the environment
    names a model or an effort per tier, which only agentweft wrote and it
    would not read, "" when it may: where each came from and the fix."""
    if p.connector is None:
        return ""
    set_, whose = env_set([w + "_" + t for w in ENV_WORDS for t in ENV_TIERS],
                          environ)
    if not set_:
        return ""
    return (", ".join(set_) + (" is" if len(set_) == 1 else " are")
            + " set in " + whose + ", and a step on a connector reads no"
            " model or effort from the environment: unset "
            + ("it" if len(set_) == 1 else "them") + "; a model per tier is"
            " mapped under models: in the"
            " operator's connectors file (" + (file or file_named()) + ")")


def operator_path():
    """-> the operator's connectors file, None when there is none. a file
    AGENTWEFT_CONNECTORS names has to be there."""
    from agentweft.runner import settings

    path = named_path()
    if path is not None:
        if path.is_dir():
            raise ValueError(ENV + " names " + str(path) + ", which is a"
                             " folder: name the connectors file in it")
        if not path.is_file():
            raise ValueError(ENV + " names " + str(path) + ", which is not"
                             " there")
        return path
    path = settings.operator_home() / FILE
    return path if path.is_file() else None


def operator():
    """-> the operator's connectors file as read and checked, {} when there
    is none. raises ValueError naming the file and every complaint."""
    import yaml

    from agentweft.flow import reader

    path = operator_path()
    if path is None:
        return {}
    try:
        data = reader.read(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
        raise ValueError(str(path) + ": could not be read: "
                         + (str(e) if isinstance(e, reader.Refused)
                            else type(e).__name__))
    except ValueError as e:
        raise ValueError(str(path) + ": could not be read: " + str(e))
    if data is None:
        raise ValueError(str(path) + ": is empty; it needs at least"
                         " `version: 1`")
    bad = check_file(data)
    if bad:
        raise ValueError(str(path) + ": " + "; ".join(bad))
    return data


def check_file(data):
    """-> complaints about a parsed connectors file."""
    if not isinstance(data, dict):
        return ["should be a mapping"]
    declared = data.get("connectors")
    bad = []
    if isinstance(declared, dict):
        for name, block in declared.items():
            if not isinstance(name, str):
                bad.append("connectors: " + untext(name, "a connector's"))
                continue
            bad.extend("connectors: " + str(name) + ": " + c
                       for c in check_connector(name, block))
        rest = dict(data, connectors={})
    else:
        rest = data
    bad = schema.check(rest) + names_refused(data.get("select")) + bad
    if bad:
        return bad
    known = merged(declared if isinstance(declared, dict) else {})
    for where, names in rules_of(data.get("select")):
        names = [names] if isinstance(names, str) else names
        for name in dict.fromkeys(names):
            if name not in known:
                bad.append("select: " + where + ": " + name + " names no"
                           " connector")
            elif names.count(name) > 1:
                bad.append("select: " + where + ": names " + name + " twice")
    return bad


READ_AS = ((bool, "true or false"), (int, "a number"), (float, "a number"),
           (type(None), "null"))


def untext(name, whose):
    """-> the line for a name yaml read as something other than text."""
    import datetime

    what = next((w for t, w in READ_AS if isinstance(name, t)), None) or (
        "a date" if isinstance(name, datetime.date) else type(name).__name__)
    return (str(name) + ": " + whose + " name should be text; yaml reads this"
            " one as " + what + ": write it in quotes")


def names_refused(select):
    """-> a line for each role or flow `select:` keys by a name yaml read as
    something other than text, which no step's role or flow would match."""
    bad = []
    select = select if isinstance(select, dict) else {}
    flows = select.get("flows") if isinstance(select.get("flows"), dict) \
        else {}
    for where, rules in [("select: ", select)] + [
            ("select: flows: " + str(f) + ": ", r) for f, r in flows.items()
            if isinstance(f, str)]:
        roles = rules.get("roles") if isinstance(rules, dict) else None
        for role in roles if isinstance(roles, dict) else ():
            if not isinstance(role, str):
                bad.append(where + "roles: " + untext(role, "a role's"))
    for flow in flows:
        if not isinstance(flow, str):
            bad.append("select: flows: " + untext(flow, "a flow's"))
    return bad


def rules_of(select):
    """-> (where, names) for every rule of a checked `select:`."""
    select = select or {}
    out = []
    if select.get("default"):
        out.append(("default", select["default"]))
    for key in ("tiers", "roles"):
        for said, names in (select.get(key) or {}).items():
            out.append((key + ": " + str(said), names))
    for flow, rules in (select.get("flows") or {}).items():
        if rules.get("default"):
            out.append(("flows: " + str(flow) + ": default", rules["default"]))
        for key in ("tiers", "roles"):
            for said, names in (rules.get(key) or {}).items():
                out.append(("flows: " + str(flow) + ": " + key + ": "
                            + str(said), names))
    return out


# the order a rule of `select:` is read in, most specific first
SPECIFICITY = ("flow + role", "flow + tier", "the flow's default", "role",
               "tier", "default")


def serving(select, flow, role, tier):
    """-> (the connectors a step's rule names, the first serving and the rest
    standing by in order, and which rule it was), (None, None) when no rule
    of the operator's `select:` names one."""
    select = select or {}
    own = (select.get("flows") or {}).get(flow) or {}
    said = ((own.get("roles") or {}).get(role),
            (own.get("tiers") or {}).get(tier) if tier else None,
            own.get("default"),
            (select.get("roles") or {}).get(role),
            (select.get("tiers") or {}).get(tier) if tier else None,
            select.get("default"))
    for names, where in zip(said, SPECIFICITY):
        if names:
            return ([names] if isinstance(names, str) else list(names)), where
    return None, None


def takeover_of(block):
    """-> whether a run may move a step onto the connector `block` declares
    by itself: auto, ask (when it says nothing) or never."""
    return (block or {}).get("takeover") or ASK


def ladder(models):
    """-> a connector's models as its ladder, cheapest first: rungs of
    {name, model, effort, ...}, four of them carrying a tier mark. the
    mapping keyed by tier is the short form: a ladder of one rung per tier
    it names, each its own mark."""
    if isinstance(models, list):
        return [dict(rung) for rung in models]
    out = []
    for tier in schema.TIERS:
        entry = (models or {}).get(tier)
        if isinstance(entry, dict):
            out.append(dict({"name": tier, "tier": tier}, **entry))
    return out


def by_tier(models):
    """-> {tier: rung} for the rungs of a connector's ladder that carry a
    tier mark, None for a connector that maps no models."""
    if models is None:
        return None
    return {rung["tier"]: rung for rung in ladder(models) if rung.get("tier")}


def ladder_refused(models):
    """-> what a checked `models:` breaks that its schema cannot say: two
    rungs of one name, a mark on two rungs, marks out of order, a rung's
    effort that its model does not take."""
    rungs = ladder(models)
    bad = []
    names = [rung["name"] for rung in rungs]
    for name in dict.fromkeys(names):
        if names.count(name) > 1:
            bad.append("models: rung " + name + " is named twice")
    marks = [rung["tier"] for rung in rungs if rung.get("tier")]
    for mark in dict.fromkeys(marks):
        if marks.count(mark) > 1:
            bad.append("models: " + mark + " marks two rungs")
    if marks != sorted(marks, key=schema.TIERS.index):
        bad.append("models: the tier marks are out of order (" + ", ".join(
            marks) + "); the ladder goes cheapest first: "
            + ", ".join(schema.TIERS))
    for rung in rungs:
        efforts = rung.get("efforts")
        if efforts and rung.get("effort") and rung["effort"] not in efforts:
            bad.append("models: " + rung["name"] + ": effort "
                       + rung["effort"] + " is not one " + rung["model"]
                       + " takes (" + ", ".join(efforts) + ")")
    return bad


def effort_refused(name, rung, level):
    """-> why a step on connector `name`'s `rung` may not ask `level`, ""
    when it may: a rung that lists the levels its model takes takes no
    other, since the cli would lower it to one it does without saying."""
    efforts = (rung or {}).get("efforts")
    if not level or not efforts or level in efforts:
        return ""
    return (name + " " + rung["name"] + " (" + rung["model"] + ") takes"
            " effort " + ", ".join(efforts) + ", not " + level + ": ask one"
            " of those, or map a rung that takes it")


def check_connector(name, block):
    """-> complaints about one connector of the operator's file: an old
    spelling named with its new one first, else the schema's and the rules a
    schema cannot say."""
    if not isinstance(block, dict):
        return ["should be a mapping"]
    if name in BUILT_IN:
        off = [k for k in block if k not in BUILT_IN_KEYS]
        if off:
            return ["is a built-in connector; the operator's file may set"
                    " only " + ", ".join(BUILT_IN_KEYS) + " on it, not "
                    + ", ".join(map(str, off))]
        node = schema.SCHEMA["$defs"]["connector"]["properties"]
        bad = [c for key in block for c in schema.check(block[key],
                                                        node[key], key)]
        whole = dict(block, **BUILT_IN[name])
        return bad or (binary_refused(whole) + cache_refused(whole)
                       + ladder_refused(block.get("models")))
    old = old_spellings(block)
    if old:
        return old
    try:
        node = plugged(block)
    except ValueError as e:
        return [str(e)]
    bad = schema.check(block, node)
    if bad:
        return bad
    return rules(block) + ladder_refused(block.get("models"))


def old_spellings(block):
    out = []
    if "provider" in block:
        was = block["provider"]
        out.append("provider: is not a connector key; name the adapter: "
                   + ("`adapter: " + OLD_KINDS[was] + "`"
                      if isinstance(was, str) and was in OLD_KINDS
                      else "one of " + ", ".join(sorted(ADAPTER_NAMES))))
    auth = block.get("auth")
    if isinstance(auth, str):
        out.append(OLD_AUTH.get(auth, "auth: should be a mapping, as"
                                " `auth: {kind: login}`"))
    if "key_file" in block:
        out.append("key_file: is an old spelling; write " + NEW_KEY)
    for key in ("model", "tier", "effort"):
        if key in block:
            out.append(key + ": is not a connector key; map a model per tier"
                       " under models:")
    return out


ADAPTER_NAMES = schema.ADAPTERS


def binary_refused(block):
    """-> complaints about a connector's `binary:`, the file its program is
    started from."""
    if "binary" not in block:
        return []
    if block.get("adapter") not in STARTS:
        return ["binary: belongs to " + ", ".join(STARTS) + ", which starts"
                " a program; " + str(block.get("adapter")) + " starts none"]
    if not full(block["binary"]):
        return ["binary: should be a full path (or start with ~), not "
                + repr(block["binary"])]
    return []


def cache_refused(block):
    """-> complaints about a connector's `cache:`, the lifetime its calls'
    prompt cache is asked for. an adapter of an installed package is not
    held to it: core does not know what it asks."""
    adapter = block.get("adapter")
    if "cache" not in block or adapter in CACHES \
            or adapter not in schema.ADAPTERS:
        return []
    return ["cache: " + str(adapter) + " asks for no cache lifetime; it"
            " belongs to " + ", ".join(CACHES)]


ENDPOINTS = {"claude-cli": ("anthropic", "gateway", "bedrock"),
             "anthropic-messages": ("anthropic", "gateway", "local")}
# the endpoint kinds that are a vendor's own door: no base_url, the adapter's
# `home` is where its calls go
FIRST_PARTY_KINDS = ("anthropic", "openai")
DEFAULT_SCHEMES = ("x-api-key", "bearer")
# the endpoint kind each cloud chain reaches
CLOUD_ENDPOINT = {"aws": "bedrock"}


def rules(block):
    """-> what the schema cannot say: which adapter takes which endpoint,
    auth and tuning key, and where its credential may go (`egress`)."""
    adapter = block["adapter"]
    auth = block["auth"]
    kind = auth["kind"]
    plug = kind in AUTH_PLUGS
    if plug:
        # a plug hands a key, so it is held where a key is: to the
        # connector's own host, in the scheme it declares
        kind = KEY
        block = dict(block, auth=dict(auth, kind=KEY))
    point = block.get("endpoint") or {}
    endpoint = point.get("kind")
    bad = binary_refused(block) + cache_refused(block)
    if adapter == "stub":
        if kind != NONE:
            bad.append("auth: the stub answers without a credential, so its"
                       " auth is {kind: none}")
        if "endpoint" in block:
            bad.append("endpoint: the stub goes nowhere")
        return bad
    if endpoint is None:
        return ["endpoint: is required"]
    takes = ENDPOINTS.get(adapter) or tuple(
        getattr(ADAPTERS.get(adapter), "endpoints", ()) or ())
    if endpoint not in takes:
        bad.append("endpoint: kind " + endpoint + " is not built for "
                   + adapter + "; it takes kind " + ", ".join(takes))
    if adapter == "claude-cli":
        if kind == NONE:
            bad.append("auth: claude-cli logs in; its auth is {kind: login},"
                       " {kind: key, file: <full path>} or {kind:"
                       " cloud-chain}")
        if "max_tokens" in block:
            bad.append("max_tokens: is not a claude-cli key; it takes"
                       " max_turns")
    if adapter in ("anthropic-messages", "openai-chat"):
        if kind in (LOGIN, CLOUD):
            bad.append("auth: " + adapter + " has no " + kind + "; its"
                       " auth is {kind: key, file: <full path>} or {kind:"
                       " none}")
        if "max_turns" in block:
            bad.append("max_turns: is not an " + adapter + " key; it"
                       " takes max_tokens")
    if adapter == "codex-cli":
        fits = {"openai": (LOGIN, KEY), "local": (NONE,)}.get(endpoint, ())
        if fits and kind not in fits:
            bad.append("auth: codex-cli on endpoint kind " + endpoint
                       + " signs in with " + " or ".join(
                           "{kind: " + k + "}" for k in fits) + ", not "
                       + kind)
        for key in ("max_turns", "max_tokens"):
            if key in block:
                bad.append(key + ": is not a codex-cli key; codex holds no"
                           " turn or token cap a call can set")
    scheme = auth.get("scheme")
    schemes = getattr(ADAPTERS.get(adapter), "schemes", None) \
        or DEFAULT_SCHEMES
    if scheme and kind == KEY and scheme not in schemes:
        bad.append("auth: scheme " + scheme + " is not one " + adapter
                   + " sends a key by; it takes " + ", ".join(schemes))
    url = point.get("base_url")
    if endpoint in ("gateway", "local") and not url:
        bad.append("endpoint: kind " + endpoint + " needs base_url")
    elif endpoint in ("gateway", "local") and kind != LOGIN and \
            not endpoint_host(adapter, point):
        bad.append("endpoint: base_url names no host it can be read for: "
                   + repr(url) + ": write it as scheme://host[:port]/path,"
                   " with no backslash, space or control character")
    elif endpoint in ("gateway", "local") and kind == KEY and \
            url.lower().startswith("http:"):
        import ipaddress
        from urllib.parse import urlsplit

        named = urlsplit(url).hostname.lower()
        try:
            near = ipaddress.ip_address(named).is_loopback
        except ValueError:
            near = named == "localhost"
        if not near:
            bad.append("endpoint: a key goes over plain http only to a"
                       " loopback host (localhost, 127.0.0.0/8, ::1), never"
                       " to " + endpoint_host(adapter, point) + ": write"
                       " base_url with https, or with a loopback address")
    if endpoint in FIRST_PARTY_KINDS + ("bedrock",) and url:
        bad.append("endpoint: kind " + endpoint + " takes no base_url")
    if endpoint == "bedrock" and not point.get("region"):
        bad.append("endpoint: kind bedrock needs region")
    if endpoint != "bedrock" and "region" in point:
        bad.append("endpoint: region belongs to kind bedrock")
    if kind == KEY and plug:
        if "file" in auth:
            bad.append("auth: file belongs to {kind: key}; the plug "
                       + auth["kind"] + " hands its own key")
    elif kind == KEY:
        path = auth.get("file")
        if path is None:
            bad.append("auth: file: is required for {kind: key}")
        elif not full(path):
            bad.append("auth: file: should be a full path (or start with ~),"
                       " not " + repr(path))
    elif "file" in auth or "scheme" in auth:
        bad.append("auth: file and scheme belong to {kind: key}")
    if kind == CLOUD:
        if not auth.get("cloud"):
            bad.append("auth: cloud: is required for {kind: cloud-chain}")
        elif CLOUD_ENDPOINT.get(auth["cloud"]) != endpoint:
            bad.append("auth: a cloud chain goes only to its cloud's"
                       " endpoint; the endpoint is kind " + endpoint)
    elif "cloud" in auth or "profile" in auth:
        bad.append("auth: cloud and profile belong to {kind: cloud-chain}")
    if endpoint == "bedrock" and kind != CLOUD:
        bad.append("endpoint: kind bedrock takes auth {kind: cloud-chain,"
                   " cloud: aws}")
    if not bad and kind == LOGIN:
        from . import egress

        credential = credential_of(block)
        host = endpoint_host(adapter, point)
        if not egress.allowed(credential, host):
            bad.append(egress.refusal(credential, host, ""))
        elif endpoint not in FIRST_PARTY_KINDS:
            # a base_url naming a first-party host is still text the cli's
            # url parser may read as another host; the adapter's own url is
            # not
            own = [k for k in FIRST_PARTY_KINDS if k in takes] or ["anthropic"]
            bad.append("auth: a login goes only to " + adapter + "'s own"
                       " hosts (" + ", ".join(egress.first_party(adapter))
                       + "), through endpoint kind " + own[0] + ", never a"
                       " base_url: write `endpoint: {kind: " + own[0] + "}`")
    return bad


def endpoint_host(adapter, point):
    """-> the host a connector's calls go to, "" when the endpoint names
    none it can say."""
    from . import egress

    kind = (point or {}).get("kind")
    if kind in FIRST_PARTY_KINDS:
        cls = ADAPTERS.get(adapter)
        return egress.host_of(getattr(cls, "home", "") or "")
    if kind in ("gateway", "local"):
        return egress.host_of(point.get("base_url") or "")
    if kind == "bedrock":
        return egress.cloud_host("aws:" + str(point.get("region") or ""))
    return ""


def credential_of(block):
    """-> the egress credential a connector's block declares."""
    from . import egress

    auth = block.get("auth") or {}
    point = block.get("endpoint") or {}
    cloud = None
    kind = KEY if auth.get("kind") in AUTH_PLUGS else auth.get("kind")
    if kind == CLOUD:
        cloud = str(auth.get("cloud")) + ":" + str(point.get("region") or "")
    return egress.Credential(kind, block.get("adapter"),
                             endpoint_host(block.get("adapter"), point) or None,
                             cloud)


def merged(declared=None):
    """-> every connector there is: the built-ins, the operator's own, and a
    model map the operator's file sets on a built-in's name."""
    out = {name: dict(block) for name, block in BUILT_IN.items()}
    for name, block in (declared or {}).items():
        out[name] = dict(out.get(name) or {}, **(block or {}))
    return out


def full(path):
    return isinstance(path, str) and bool(path.strip()) \
        and Path(path).expanduser().is_absolute()


def check(declared):
    """-> complaints about a `connectors:` block in a flow, which declares
    none any more."""
    return [WHERE + "; a flow names one by `provider: <name>`"]


def check_project(declared):
    """-> complaints about a `connectors:` block in project.yml, which
    declares none any more."""
    return [WHERE + "; project.yml names one by `provider: <name>` on a step"]


def declared(fm=None, held=None):
    """-> the connectors the operator's file declares. a flow and project.yml
    declare none: their `connectors:` is refused at load (`check`,
    `check_project`)."""
    return dict(operator().get("connectors") or {})


def resolve(name, block):
    adapter = installed_adapter(block.get("adapter"))
    if adapter is None:
        raise ValueError("connector " + name + ": adapter "
                         + str(block.get("adapter")) + " is not installed")
    auth = block.get("auth") or {}
    kind = auth.get("kind")
    out = {}
    if installed_auth(kind) is not None:
        out["key_plug"] = dict(auth)
        kind = KEY
    out.update({"provider": adapter.name, "connector": name,
                "auth": kind, "key_file": auth.get("file"),
                "scheme": auth.get("scheme"),
                "endpoint": block.get("endpoint"),
                "models": by_tier(block.get("models")),
                "profile": auth.get("profile"),
                "cleared_as": credential_of(block), "resolved": RESOLVED})
    for key in ("max_turns", "max_tokens", "binary", "cache"):
        if key in block:
            out[key] = block[key]
    return out


def inline_refused(config):
    """-> why an inline block may not be built, "" when it may."""
    if config.get("resolved") is RESOLVED:
        return ""
    if "binary" in config:
        return ("binary: is declared only on a connector in the operator's"
                " connectors file; an inline block names its program with"
                " `command:`")
    for key in INLINE_REFUSED:
        if key in config:
            return (key + ": a credential is declared only on a connector in"
                    " the operator's connectors file; name the connector with"
                    " `provider: <name>`")
    return ""


def shipped(name):
    """-> {tier: entry} the shipped tier table maps for a built-in connector,
    {} for any other. raises ValueError when the table cannot be read."""
    if name not in BUILT_IN:
        return {}
    from agentweft import tiers

    block = (tiers.load().get("connectors") or {}).get(name) or {}
    return by_tier(block.get("models")) or {}


def mapped(name, models, tier, table=None, file=None):
    """-> {model, effort} a connector maps for `tier`: the operator's map
    first, then, on a built-in, the shipped tier table's (`table`, read
    here when None). raises ValueError when neither maps it."""
    word = tier
    entry = (by_tier(models) or {}).get(word)
    if not entry:
        entry = (shipped(name) if table is None else table).get(word)
    if not entry:
        raise ValueError((name or "the connector") + " maps no " + word
                         + " model: map it under models: in the operator's"
                         " connectors file (" + (file or file_named())
                         + "), or name another connector")
    return entry


def kind(value, declared=None):
    """-> the provider a block or a connector's name runs on, None when it
    names none."""
    if isinstance(value, dict):
        return value.get("provider")
    if isinstance(value, str):
        block = merged(declared).get(value)
        if block is None:
            return value
        adapter = ADAPTERS.get(block.get("adapter"))
        return adapter.name if adapter is not None else None
    return None


def label(p):
    """-> what a cost line calls p's calls: its provider's name for a step on
    no connector, else its connector and its auth."""
    connector = getattr(p, "connector", None)
    auth = getattr(p, "auth", INHERIT)
    if connector is None and auth == INHERIT:
        return p.name
    return (connector or p.name) + ":" + auth


def command_refused(p):
    """-> why p's command may not be handed the credential its auth names,
    "" when it may: a credential goes to the adapter's own binary only, and
    never to one a step could have written: one inside the place, or in
    agentweft's runs folder, whose runs' `tmp` the steps write and which
    outlives each run. a bare name is judged where PATH finds it."""
    command = getattr(p, "command", None)
    if p.auth in (INHERIT, NONE) or command is None:
        return ""
    who = p.connector or p.name
    if not p.hands_to(command):
        what = {KEY: "key", LOGIN: "login"}.get(p.auth, "credential")
        return (who + " hands its " + what + " to " + str(p.binary)
                + " only, never to " + command)
    path = started(p)
    if path is None:
        return ""
    from agentweft.runner import state

    if p.where is not None and inside(path, p.where):
        return (who + " starts " + shown(command, path) + ", inside the"
                " place, where a step can write it: a credential goes only to"
                " a " + p.binary + " outside the place")
    if inside(path, state.RUNS):
        return (who + " starts " + shown(command, path) + ", in agentweft's"
                " runs folder, where a step can write it: a credential goes"
                " only to a " + p.binary + " outside the place and the runs"
                " folder")
    return ""


def started(p):
    """-> the file p's command starts, found once per provider (a run builds
    its own) by the launcher every start of it goes through (`launcher.py`),
    put on `p.command_path` for its step line; None when there is no such
    file. a path that cannot be resolved is kept as written, and `inside`
    counts it as inside."""
    if p.command_path is None:
        p.command_path = p.located()
    return p.command_path


def shown(command, path):
    return command if command == path else command + " (" + path + ")"


def method_refused(p):
    """-> why a step on p may not start because its adapter says it logs in
    another way than p's auth, "" when it may. a step on no connector is
    never refused; a method that could not be read is refused."""
    if p.auth in (INHERIT, NONE):
        return ""
    return p.method_refused()


def key_refused(p):
    """-> why p cannot be handed its key, "" when it can or needs none."""
    why = command_refused(p)
    if why or p.auth != KEY:
        return why
    who = p.connector or p.name
    if plug_of(p) is not None:
        try:
            plug_key(p)
        except NoKey as e:
            return str(e)
        return ""
    named, var = key_file_of(p)
    if not named:
        return (who + " has auth: {kind: key} and no key file: set "
                + key_var() + " in the operator's environment, or the auth's"
                " file on the connector in the operator's connectors file")
    if var:
        if not full(named):
            return (who + " reads its key from " + var + ", which should be a"
                    " full path (or start with ~), not " + repr(named))
    path = Path(named).expanduser()
    if p.where is not None:
        place = Path(p.where).resolve()
        try:
            within = path.resolve() == place or place in path.resolve().parents
        except OSError:
            within = False
        if within:
            return (who + " reads its key from " + str(path) + ", inside the"
                    " place, where every step's tools can read it: keep the"
                    " key file outside the place")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return (who + " reads its key from " + str(path) + ", which is not"
                " there: write the key into it, or pick another connector")
    except OSError as e:
        return (who + " could not read its key file " + str(path) + ": "
                + type(e).__name__)
    except UnicodeDecodeError:
        return (who + " could not read its key file " + str(path) + ": it is"
                " not UTF-8 text; save the key in it as UTF-8")
    if not text.strip():
        return str(path) + " is empty, and " + who + " reads its key from it"
    from agentweft.guardrails.redact import SHORTEST

    if len(text.strip()) < SHORTEST:
        return (str(path) + " holds " + str(len(text.strip())) + " characters,"
                " and a key is " + str(SHORTEST) + " or more: " + who
                + " reads its key from it")
    return ""


class NoKey(Exception):
    """the step's key could not be read at the call."""


def key_of(p):
    """-> the key p's step is handed, read now. its value is kept nowhere
    but this process's memory, where the redaction looks for it."""
    from agentweft.guardrails import redact

    plugged = plug_of(p) is not None
    why = command_refused(p) if plugged else key_refused(p)
    if why:
        raise NoKey(why)
    if plugged:
        key = plug_key(p)
    else:
        named, _ = key_file_of(p)
        key = Path(named).expanduser().read_text(
            encoding="utf-8-sig").strip()
    redact.handed(key)
    return key


def plug_of(p):
    """-> the auth plug p's connector names, None for none."""
    said = (getattr(p, "opts", None) or {}).get("key_plug")
    return installed_auth(said.get("kind")) if isinstance(said, dict) \
        else None


def plug_key(p):
    """-> the key p's auth plug hands, asked now. raises NoKey when it
    hands none a key could be."""
    from agentweft.guardrails.redact import SHORTEST

    said = p.opts["key_plug"]
    who = p.connector or p.name
    try:
        key = plug_of(p).credential(dict(said))
    except Exception as e:
        raise NoKey(who + ": the auth plug " + str(said.get("kind"))
                    + " failed: " + type(e).__name__)
    if not isinstance(key, str) or len(key.strip()) < SHORTEST:
        raise NoKey(who + ": the auth plug " + str(said.get("kind"))
                    + " handed no key of " + str(SHORTEST)
                    + " characters or more")
    return key.strip()


def key_var():
    from agentweft.runner import settings

    return settings.env_name("key_file")


def key_file_of(p):
    """-> (the key file p reads, the environment name it came from or None
    when the connector names it itself); ("", None) when there is none."""
    if p.key_file:
        return p.key_file, None
    said = os.environ.get(key_var(), "").strip()
    return (said, key_var()) if said else ("", None)


def inside(path, place):
    """-> whether `path` is the place or under it; a path that cannot be
    resolved counts as inside."""
    try:
        here = Path(place).resolve()
        there = Path(path).expanduser().resolve()
    except OSError:
        return True
    return there == here or here in there.parents
