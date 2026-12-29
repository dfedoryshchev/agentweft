"""one call's route: who serves it, with what, and where each part came from.

`route(ask, world)` is the one place that decides it, for every reader: the
run's table (`runner/selection.py`), the providers a run makes, and `build`,
the door the provider check, the served probe and the tests come in by. it
reads no file and no environment variable itself: `world()` reads them, once
per world, and nothing raises inside `route`. `construct` makes the provider
a route names and decides nothing.

who serves a call, highest first: the run's flags (`--connector-for`, then
`--connector`), the operator's `select:` rules other than its default, a
connector the step or the flow names (by name, or as the `provider:` of an
inline block, whose keys go over the connector's), the operator's `select:
default`, AGENTWEFT_PROVIDER in the operator's environment, then the built-in
`claude-sub`. a call ends on no connector (`inherit`) only through an inline
block, or AGENTWEFT_PROVIDER, naming a provider and no connector. a call the
runner makes itself, and one made through `build`, takes no rule by role or
tier.

on an adapter with no model of its own (`needs_model`), a call that asks no
tier takes the connector's `standard` rung; a call of a run left with no
model there is refused, so it fails at $0 and not at its first request.
"""
import os
import types

from . import connectors, schema
from .base import raised, registry

DEFAULT_PROVIDER = "cli"

UNKNOWN_CONNECTOR = "unknown-connector"
UNKNOWN_PROVIDER = "unknown-provider"
INLINE_CREDENTIAL = "inline-credential"
TIER_UNSERVED = "tier-unserved"
TIER_UNMAPPED = "tier-unmapped"
EFFORT_NOT_TAKEN = "effort-not-taken"
ENV_NAMES_MODEL = "env-names-model"
MODEL_UNSERVED = "model-unserved"
UNTIERED = "standard"
UNTIERED_FROM = ("connector, the step asks no tier: " + UNTIERED + " is"
                 " taken, since the adapter has no model of its own")

FIELDS = ("flow", "step", "role", "own_call", "step_provider",
          "flow_provider", "said", "said_from", "effort", "effort_from",
          "run_connector", "role_connector", "default")
DEFAULT_FROM = "shipped default"
FELL = "fell from "
FALL_FLOOR = "strong"
OWN_MODEL = "the provider's own model"


class Ask(object):
    """what one call asks, as written: the flow's and the step's
    `provider:`, the tier or id chosen and where (`models.choose`), the
    effort and where (`models.effort_of`), the run's connector flags, and
    the shipped table's default ask (`tiers.default_of`) taken when nothing
    else asks."""

    __slots__ = FIELDS

    def __init__(self, **said):
        for name in FIELDS:
            setattr(self, name, said.pop(name, None))
        if said:
            raise TypeError("an ask has no " + ", ".join(sorted(said)))

    @classmethod
    def of_block(cls, config, tier=""):
        """-> the ask of a provider block or a connector's name and a tier,
        as `build` is handed them."""
        return cls(own_call=True, step_provider=config or None,
                   said=tier or None, said_from="step" if tier else None)


class World(object):
    """what a route is read against: every connector there is, the
    operator's `select:`, AGENTWEFT_PROVIDER, the MODEL / EFFORT names set,
    the connectors file's name, and the shipped tier table and the price
    table, each read at most once."""

    def __init__(self, known, select, env_provider=None, env=None, file="",
                 priced=True):
        self.known = known
        self.select = select or {}
        self.env_provider = env_provider
        self.env = dict(env or {})
        self.file = file
        self.priced = priced
        self._shipped = {}
        self._prices = None

    def shipped(self, name):
        """-> the shipped tier table's map for `name`, or the ValueError
        reading it raised."""
        if name not in self._shipped:
            try:
                self._shipped[name] = connectors.shipped(name)
            except ValueError as e:
                self._shipped[name] = e
        return self._shipped[name]

    def price(self, model, kind=None):
        """-> {"input", "output", "cache_read"} as strings, or "unpriced", over
        an endpoint of `kind` (None: not known)."""
        if not model or not self.priced:
            return "unpriced"
        if self._prices is None:
            from agentweft.guardrails import prices

            try:
                self._prices = prices.load()
            except (OSError, ValueError):
                self._prices = False
        # `unlisted`, as the call is charged: a model with two kinds' prices
        # has none here while the kind is not known
        if not self._prices or self._prices.unlisted(model, kind):
            return "unpriced"
        rates = self._prices.rates(model, kind)
        return {"input": str(rates.input), "output": str(rates.output),
                "cache_read": str(rates.cache_read)}


def tier_table(name):
    """-> the shipped tier table's map for the connector `name`, as the route
    reads it, for a reader that lists its rungs and decides no route (the
    preflight, the served probe); raises the ValueError reading it raises."""
    return connectors.shipped(name)


def env_of(environ):
    """-> {name: value} for every MODEL / EFFORT name set in `environ`."""
    names = list(connectors.ENV_WORDS) + [w + "_" + t
                                          for w in connectors.ENV_WORDS
                                          for t in connectors.ENV_TIERS]
    return dict((n, environ[n].strip()) for n in names
                if (environ.get(n) or "").strip())


def world(declared=None, environ=None, priced=True):
    """-> the World of a run: the operator's file read once (raises
    ValueError naming what is wrong with it), or the connectors `declared`
    beside the built-ins when the caller already read them."""
    from agentweft.runner import settings

    environ = os.environ if environ is None else environ
    if declared is None:
        data = connectors.operator()
        declared = data.get("connectors") or {}
    else:
        try:
            data = connectors.operator()
        except ValueError:
            data = {}
    return World(connectors.merged(declared), data.get("select"),
                 settings.from_env("provider"), env_of(environ),
                 connectors.file_named(), priced)


class Route(object):
    """the route of one call. `block` is the provider's constructor keys
    and never part of `entry()`."""

    KEYS = ("step", "role", "connector", "connector_from", "standing_by",
            "adapter", "host", "auth", "auth_from", "tier", "tier_from",
            "model", "model_from", "effort", "effort_from",
            "effort_sent_back", "price", "cost")

    def __init__(self, ask):
        self.step, self.role = ask.step, ask.role
        self.connector = self.connector_from = None
        self.standing_by = []
        self.block = {}
        self.adapter = self.host = None
        self.auth, self.auth_from = connectors.INHERIT, "inherit"
        self.tier = self.tier_from = None
        self.model = self.model_from = None
        self.effort = self.effort_from = self.effort_sent_back = None
        self.price = "unpriced"
        self.cost = "unknown"
        self.refused = []

    def entry(self):
        """-> the route as `selection.json`, the console table and `show
        --resolved` hold it."""
        return dict((k, getattr(self, k)) for k in self.KEYS)

    def refuse(self, code, text):
        self.refused.append((code, text))


def split(said):
    """-> (tier word, pinned id) out of what a call was asked for."""
    if not said:
        return None, None
    if said in schema.TIERS:
        return said, None
    return None, said


def who(ask, world, tier):
    """-> (the connectors that serve the call, the first serving and the
    rest standing by, None for none; where they came from; the inline block
    it is built from, None for none)."""
    if not ask.own_call and ask.role_connector:
        return [ask.role_connector], "run", None
    if ask.run_connector:
        return [ask.run_connector], "run", None
    rule = {"default": world.select.get("default")} if ask.own_call \
        else world.select
    names, which = connectors.serving(
        rule, ask.flow, ask.role, tier if not ask.own_call else None)
    if names and which != "default":
        return names, "operator rule (" + which + ")", None
    for said, where in ((ask.step_provider, "step"),
                        (ask.flow_provider, "flow")):
        if isinstance(said, str) and said:
            return [said], where, None
        if isinstance(said, dict) and said:
            over = over_of(said, world)
            if over:
                return [over], where + " (inline block over " + over + ")", \
                    said
            return [None], where + " (inline block)", said
    if names:
        return names, "operator rule (default)", None
    if world.env_provider:
        if over_of({"provider": world.env_provider}, world):
            return [world.env_provider], "environment", None
        return [None], "environment", {"provider": world.env_provider}
    return [connectors.DEFAULT], connectors.FROM_DEFAULT, None


def over_of(block, world):
    """-> the connector an inline block is laid over, None for none."""
    if block.get("resolved") is connectors.RESOLVED:
        return block.get("connector")
    name = block.get("provider") or world.env_provider or DEFAULT_PROVIDER
    if name not in registry and name in world.known:
        return name
    return None


def route(ask, world, forced=None):
    """-> the Route of one call. pure and never raises: every way the call
    cannot be served is a (code, text) on `refused`, in the order a build
    meets them."""
    r = Route(ask)
    tier, pinned = split(ask.said)
    r.tier, r.tier_from = tier, ask.said_from if tier else None
    if forced is not None:
        names, r.connector_from, inline = [forced], "forced", None
    else:
        names, r.connector_from, inline = who(ask, world, tier)
    r.connector = names[0]
    if not tier and not pinned and r.connector is not None and ask.default:
        tier = by_default(r, ask, world)
    if r.connector is None:
        inherit(r, ask, world, inline or {}, tier, pinned)
    else:
        served(r, ask, world, inline, tier, pinned)
    if r.effort is None and ask.effort:
        r.effort, r.effort_from = ask.effort, ask.effort_from
    r.effort_sent_back = raised(r.effort, 1) if r.effort else None
    r.price = world.price(r.model, ((world.known.get(r.connector) or {}).get(
        "endpoint") or {}).get("kind"))
    for name in names[1:]:
        other = route(ask, world, forced=name)
        r.standing_by.append({"connector": name,
                              "takeover": connectors.takeover_of(
                                  world.known.get(name)),
                              "model": other.model})
        r.refused.extend(other.refused)
    return r


def by_default(r, ask, world):
    """-> the tier a call takes from its shipped default on connector
    `r.connector`: the default's own tier where the connector's ladder marks
    it, else the strongest mark the ladder has, said on `tier_from` (the
    run's table, `agentweft doctor` and the run's head say it); None (the
    provider's own model) for a ladder with no mark. an unknown connector or
    an unreadable table keeps the default's tier, which `served` then
    refuses as it does an asked one."""
    want = ask.default.get("tier")
    block = world.known.get(r.connector)
    shipped = world.shipped(r.connector)
    if block is None or isinstance(shipped, ValueError):
        marks = [want]
    else:
        marks = list(connectors.by_tier(block.get("models")) or {}) \
            + list(shipped)
    if want in marks:
        r.tier, r.tier_from = want, DEFAULT_FROM
        return want
    top = [m for m in schema.TIERS if m in marks]
    floor = schema.TIERS[schema.TIERS.index(FALL_FLOOR):]
    r.tier = top[-1] if top else None
    if r.tier:
        said = want + ("" if r.tier in floor else " or " + FALL_FLOOR) \
            + ", so the strongest it maps"
    else:
        said = "tier"
    r.tier_from = (DEFAULT_FROM + ", " + FELL + want + ": " + r.connector
                   + " maps no " + said)
    return r.tier


def served(r, ask, world, inline, tier, pinned):
    """a call on connector `r.connector`."""
    name = r.connector
    block = world.known.get(name)
    if isinstance(inline, dict) and inline.get("resolved") is \
            connectors.RESOLVED:
        opts, inline = dict(inline), None
        block = block or {}
    elif block is None:
        r.refuse(UNKNOWN_CONNECTOR, str(name) + " names no connector. there"
                 " is: " + ", ".join(sorted(world.known)))
        return
    elif connectors.ADAPTERS.get(block.get("adapter")) is None:
        r.refuse(UNKNOWN_PROVIDER, "connector " + str(name) + ": adapter "
                 + str(block.get("adapter")) + " is not installed")
        return
    else:
        opts = connectors.resolve(name, block)
    if inline:
        why = connectors.inline_refused(inline)
        if why:
            r.refuse(INLINE_CREDENTIAL, why)
        opts.update((k, v) for k, v in inline.items() if k != "provider")
    why = connectors.env_refused(types.SimpleNamespace(connector=name),
                                 world.env, world.file)
    if why:
        r.refuse(ENV_NAMES_MODEL, why)
    adapter = connectors.ADAPTERS.get(block.get("adapter"))
    r.adapter = block.get("adapter")
    r.host = connectors.endpoint_host(block.get("adapter"),
                                      block.get("endpoint")) or None
    r.auth, r.auth_from = opts.get("auth") or connectors.INHERIT, "connector"
    r.cost = adapter.capabilities()["cost"] if adapter else "unknown"
    if (inline or {}).get("model"):
        r.model_from = "block"
    if (inline or {}).get("effort") and not ask.effort:
        r.effort, r.effort_from = inline["effort"], "block"
    needs = getattr(adapter, "needs_model", False)
    if needs and not pinned and not tier and not opts.get("model") \
            and not ask.default \
            and (connectors.by_tier(block.get("models")) or {}).get(UNTIERED):
        tier = UNTIERED
        r.tier, r.tier_from = tier, UNTIERED_FROM
    if pinned:
        opts["model"], r.model_from = pinned, \
            (ask.said_from or "run") + " (pinned id)"
    elif tier:
        if ask.said_from == "run" and "model" in (inline or {}):
            opts.pop("model", None)
            r.model_from = None
        shipped = world.shipped(name)
        try:
            if isinstance(shipped, ValueError) and not (
                    connectors.by_tier(block.get("models")) or {}).get(tier):
                raise shipped
            rung = connectors.mapped(
                name, block.get("models"), tier,
                shipped if isinstance(shipped, dict) else {}, world.file)
        except ValueError as e:
            r.refuse(TIER_UNMAPPED, str(e))
            rung = None
        if rung is not None:
            if not opts.get("model"):
                opts["model"] = rung.get("model")
                own = (connectors.by_tier(block.get("models")) or {}).get(
                    tier)
                r.model_from = "operator map" if own else "shipped map"
            if rung.get("effort") and not opts.get("effort"):
                opts["effort"] = rung["effort"]
            if r.effort is None and not ask.effort and rung.get("effort"):
                r.effort, r.effort_from = rung["effort"], "connector"
            why = connectors.effort_refused(
                name, dict({"name": tier}, **rung),
                ask.effort or opts.get("effort"))
            if why:
                r.refuse(EFFORT_NOT_TAKEN, why)
    r.model = opts.get("model") or None
    r.block = opts
    if needs and r.model is None and not r.refused and ask.step is not None:
        r.refuse(MODEL_UNSERVED, unserved(r, ask, world))


def unserved(r, ask, world):
    """-> why a call on an adapter with no model of its own is handed none:
    the rung it would take is not mapped."""
    where = (" under models: in the operator's connectors file ("
             + world.file + ")")
    own = ", and its adapter " + str(r.adapter) + " has no model of its own"
    if not ask.default:
        return (r.connector + " maps no " + UNTIERED + " model, which a step"
                " that asks no tier takes" + own + ": map " + UNTIERED
                + where + ", or name a tier on the step")
    want = ask.default["tier"]
    return (r.connector + " maps no model for this call (" + str(r.tier_from)
            + ")" + own + ": map " + want + " or " + FALL_FLOOR + where
            + "; with a lower tier mapped instead, the " + str(r.role)
            + " runs on the strongest tier it maps, said on the run's table,"
            " by agentweft doctor and on the run's head")


def inherit(r, ask, world, inline, tier, pinned):
    """a call on no connector: the run's environment passed on."""
    opts = dict(inline)
    why = connectors.inline_refused(opts)
    if why:
        r.refuse(INLINE_CREDENTIAL, why)
    name = opts.get("provider") or world.env_provider or DEFAULT_PROVIDER
    if name not in registry:
        r.refuse(UNKNOWN_PROVIDER, "unknown provider: " + str(name)
                 + ". there is: " + ", ".join(sorted(registry)))
    opts["provider"] = name
    cls = registry.get(name)
    r.cost = cls.capabilities()["cost"] if cls else "unknown"
    if opts.get("model"):
        r.model_from = "block"
    if opts.get("effort") and not ask.effort:
        r.effort, r.effort_from = opts["effort"], "block"
    if pinned:
        opts["model"], r.model_from = pinned, \
            (ask.said_from or "run") + " (pinned id)"
    elif tier:
        if ask.said_from == "run" and opts.pop("model", None):
            r.model_from = None
        if tier in schema.TIERS and not opts.get("model"):
            r.refuse(TIER_UNSERVED, "tier " + tier + " is mapped by a"
                     " connector, and this step runs on none: name one under"
                     " select: default in the operator's connectors file ("
                     + world.file + ")")
        else:
            opts["tier"] = tier
    takes = getattr(cls, "env_model", False), getattr(cls, "env_effort", False)
    if takes[0] and not opts.get("model") and not tier and \
            world.env.get("MODEL"):
        opts["model"], r.model_from = world.env["MODEL"], "environment"
    r.model = opts.get("model") or None
    if takes[1] and not opts.get("effort") and world.env.get("EFFORT"):
        opts["effort"] = world.env["EFFORT"]
        if r.effort is None and not ask.effort:
            r.effort, r.effort_from = opts["effort"], "environment"
    r.block = opts


def construct(r, where=None, grant=None):
    """-> the provider route `r` names, made from its block and nothing
    else. a refused route has no provider, but for a model or effort the
    environment names beside a connector: the provider refuses that at the
    call (`Provider.refuses`), as it always has."""
    for code, text in r.refused:
        if code != ENV_NAMES_MODEL:
            raise ValueError(text)
    opts = dict(r.block)
    name = opts.pop("provider")
    own = dict((k, opts.pop(k, None)) for k in connectors.OWN)
    p = registry[name](**opts)
    p.where = where
    p.grant = list(grant) if grant is not None else None
    p.connector = own["connector"]
    p.connector_from = r.connector_from
    p.auth = own["auth"] or connectors.INHERIT
    p.key_file = own["key_file"]
    p.scheme = own["scheme"]
    p.endpoint = own["endpoint"]
    p.profile = own["profile"]
    p.cleared_as = own["cleared_as"]
    p.models = own["models"]
    return p
