"""who answers a prompt.

one method. everything else - a cli, an http api, a canned file - is a detail
of whatever is implementing it, and the engine is not allowed to know.
"""
import collections

from agentweft.flow.spec import CACHE, LEVELS


def is_count(value):
    return isinstance(value, int) and not isinstance(value, bool) \
        and value >= 0


def count(value):
    return value if is_count(value) else 0


class Usage(object):
    """the tokens one call was counted at, by whoever answered it.

    `raw` is the block exactly as the provider sent it. the totals beside it
    are the OpenTelemetry GenAI ones (`gen_ai.usage.*`): there `input_tokens`
    INCLUDES the tokens read from and written to the cache, and anthropic's own
    `input_tokens` does not, so the two numbers named the same thing differ by
    the whole cache. cache read and cache write are parts of the input total,
    never added to it again.

    `requests` is how many requests the block sums, None when the provider
    did not say: the claude cli reports one block for a whole session.
    """

    __slots__ = ("raw", "input_tokens", "output_tokens", "cache_read_input_tokens",
                 "cache_creation_input_tokens", "reasoning_output_tokens",
                 "requests")

    def __init__(self, raw, requests=None):
        self.raw = raw
        self.requests = requests
        self.cache_read_input_tokens = count(raw.get("cache_read_input_tokens"))
        self.cache_creation_input_tokens = count(
            raw.get("cache_creation_input_tokens"))
        self.input_tokens = (count(raw.get("input_tokens"))
                             + self.cache_read_input_tokens
                             + self.cache_creation_input_tokens)
        self.output_tokens = count(raw.get("output_tokens"))
        details = raw.get("output_tokens_details")
        thinking = details.get("thinking_tokens") \
            if isinstance(details, dict) else None
        self.reasoning_output_tokens = count(thinking) \
            if isinstance(thinking, int) else None

    @classmethod
    def of(cls, raw, requests=None):
        """-> Usage, or None when there is no usage block to read."""
        return cls(raw, requests) if isinstance(raw, dict) else None

    def as_otel(self):
        out = {"gen_ai.usage.input_tokens": self.input_tokens,
               "gen_ai.usage.output_tokens": self.output_tokens,
               "gen_ai.usage.cache_read.input_tokens": self.cache_read_input_tokens,
               "gen_ai.usage.cache_creation.input_tokens":
                   self.cache_creation_input_tokens}
        if self.reasoning_output_tokens is not None:
            out["gen_ai.usage.reasoning.output_tokens"] = self.reasoning_output_tokens
        return out


class Reply(object):
    """what came back, and what it cost.

    `usage`, `cost`, `session` and `model` are None when the provider did not
    say, which is not the same as zero: a provider that reports nothing has to
    be estimated, and a zero would read as free. `cost` is in USD as the
    provider stated it. `retryable` is the provider's own word on whether going
    again can help, None when it has none. `outage` is set when the account's
    own limit refused the call: when the provider said it resets, or
    "unknown". `models` is the usage per model when more than one answered,
    None otherwise. `killed` is how many processes the call left running that
    were ended with it, None when it started none or could not tell.

    `metered` is None when what the reply says it used came with the answer.
    a go that never answered says where its figure came from instead:
    "transcript" when its usage was read back from what the session wrote
    down, "estimate" when there was nothing to read and `guess` input tokens
    were worked out from the length of the prompt.

    `writes` is {path: content} for the files a scripted answer left in the
    place, None for an answer that left none.

    `kept` is what the session this call wrote has used as a whole, for a
    call made to be carried on: {"usage": the raw block, "models": the raw
    per-model block, "cost"}. None for a call that keeps no session.

    `turns` is how many turns the provider says the call took, None when it
    did not say.

    `blocked` is True for a call the provider answered without the model
    running (no turn, no output token): the operator's own settings refused
    the prompt, and going again is refused the same way.

    `ended` says, for an answer taken from the session's transcript while
    the provider's process was still open, that it was ended after its
    reply and what was still running; None for every other answer.

    `unknown` is set by the runner on a failed go after which the place had
    moved (`runner/unknown.py`); None otherwise.

    `endpoint` is the endpoint kind of the connector the reply came over,
    for an adapter that serves more than one, so a price is read from that
    kind's own table only; None where the adapter does not say.

    `retry_after` is the seconds the server asked to be left before going
    again (its Retry-After), None when it asked none.

    `lifetime` is the Life the call asked its prompt cache for, None for a
    call that asked for none.

    `again` is what the call wrote to the prompt cache that its session had
    read before (`written_again`), None when the provider's usage does not
    tell. `again_first` is the tokens of it that the go's first request wrote,
    the part the token cap leaves out.

    `came_back` is whether a go that carried a session on read any of it from
    the cache (`came_back`), None when that was not told request by request.
    """

    __slots__ = ("text", "cached", "detail", "usage", "cost", "session", "model",
                 "retryable", "outage", "models", "killed", "metered", "guess",
                 "writes", "kept", "turns", "blocked", "ended", "unknown",
                 "endpoint", "retry_after", "lifetime", "again", "again_first",
                 "came_back")

    def __init__(self, text, cached=False, detail="", usage=None, cost=None,
                 session=None, model=None, retryable=None, outage=None,
                 models=None, killed=None, metered=None, guess=None,
                 writes=None, kept=None, turns=None, blocked=False,
                 ended=None):
        self.ended = ended
        self.unknown = None
        self.endpoint = None
        self.retry_after = None
        self.lifetime = None
        self.again = None
        self.again_first = 0
        self.came_back = None
        self.blocked = blocked
        self.turns = turns
        self.kept = kept
        self.writes = writes
        self.text = text
        self.cached = cached
        self.detail = detail
        self.usage = usage
        self.cost = cost
        self.session = session
        self.model = model
        self.retryable = retryable
        self.outage = outage
        self.models = models
        self.killed = killed
        self.metered = metered
        self.guess = guess

    def __bool__(self):
        return bool(self.text)

    @property
    def counted(self):
        return self.usage is not None


def unserved(reply):
    """whether `reply` is a go the provider failed. a model's own empty
    answer is none: it comes with no reason, or with the tokens it took."""
    if reply:
        return False
    if reply.outage or reply.retryable:
        return True
    return bool(reply.detail) and not (reply.usage is not None
                                       and reply.usage.output_tokens)


def written_again(requests, start):
    """-> [(model, usage, tokens)] for each request of one conversation, from
    the `start`th on, that wrote to the cache what the request before it on
    the same model had read or written there: what it did not read back,
    never more than it wrote. `requests` is [(model, raw usage)] in order. a
    request smaller than what was held carries another context, so nothing
    of it is again. None when there is no such request, or one does not say
    what it read and wrote."""
    if not requests[start:]:
        return None
    out, held = [], {}
    for i, (model, usage) in enumerate(requests):
        if not isinstance(usage, dict):
            return None
        read, wrote = (usage.get("cache_read_input_tokens"),
                       usage.get("cache_creation_input_tokens"))
        if not (is_count(read) and is_count(wrote)):
            return None
        was = held.get(model, 0)
        if read + wrote + count(usage.get("input_tokens")) >= was:
            tokens = min(was - read, wrote)
            if tokens > 0 and i >= start:
                out.append((model, usage, tokens))
        held[model] = read + wrote
    return out


def say_again(reply, requests, start):
    """puts on `reply` what its go, the `requests` from the `start`th on,
    wrote again: `again` of them all, `again_first` of the first alone."""
    reply.again = written_again(requests, start)
    reply.again_first = sum(n for _, _, n in written_again(
        requests[:start + 1], start)) if reply.again else 0


def came_back(requests, start):
    """-> whether the `start`th of a session's `requests`, the first of a go
    that carried it on, read back any of what the session had written: more
    than the session's own first request found, which others had cached. None
    when no earlier go is there to tell by, or a request does not say."""
    if not 0 < start < len(requests):
        return None
    was, now = (usage.get("cache_read_input_tokens")
                if isinstance(usage, dict) else None
                for _, usage in (requests[0], requests[start]))
    return now > was if is_count(was) and is_count(now) else None


def unsent(detail):
    """-> the reply of a go refused before any request was made: it cost
    nothing, and the budget charges it no tokens (`budget.UNSENT`)."""
    from agentweft.guardrails.budget import UNSENT

    return Reply("", detail=detail, retryable=False, metered=UNSENT)


def no_work(reply):
    """-> `reply`, marked as a go no model worked on: its own record says so
    (an error status, no connection, no transcript), so the budget charges it
    no tokens (`budget.NO_WORK`)."""
    from agentweft.guardrails.budget import NO_WORK

    reply.metered = NO_WORK
    return reply


def model_for(opts):
    """the id its route named (`route.route` decides it, the environment's
    included), "" for none."""
    return opts.get("model") or ""


# a step that was sent back is raised this far and no further. `max` is only
# ever asked for by name.
CEILING = "xhigh"

# an answer that came back whole as far as the http status goes, and is not:
# each wire's reason starts with one of these words
CAPPED = "the answer was cut off at its token cap"
DECLINED = "the model declined to answer"
CUT = {"max_tokens": CAPPED + " (stop_reason max_tokens)",
       "refusal": DECLINED + " (stop_reason refusal)"}


# thinking is spent inside the cap, so a level that thinks longer gets a cap
# that leaves room to answer after it
TOKENS = 32000
DEEP_TOKENS = 64000
DEEP = ("high", "xhigh", "max")
# a terse step keeps this share of that cap: room to think, none for an essay
TERSE_SHARE = 4


def cap_for(effort):
    """-> the token cap a call at `effort` is given when nothing names one."""
    return DEEP_TOKENS if effort in DEEP else TOKENS


def effort_for(opts):
    """the level its route named, "" for none: the provider's own default
    answers."""
    return opts.get("effort") or ""


CLI_DEFAULT = ("model the cli's default, which the cli names only once a"
               " step answers (in steps.jsonl and the spend line); map one"
               " per tier under models: in the operator's connectors file to"
               " name one here")


def model_said(model, default=CLI_DEFAULT):
    """-> what `agentweft doctor` says about the model a step asks
    for: its name and whether the price table in force lists it, so a run on
    a model the table lacks is known before it is paid for."""
    if not model:
        return default
    from agentweft.guardrails import prices

    try:
        table = prices.load()
    except (OSError, ValueError) as e:
        return "model " + model + ", the price table could not be read: " \
            + str(e)
    if table.rates(model) is not None:
        return "model " + model + ", in the price table (" + table.named + ")"
    from agentweft import tiers

    try:
        newer = tiers.newer_said(model, tiers.load(), table)
    except ValueError:
        newer = ""
    return ("model " + model + ", not in the price table by that name ("
            + table.named + "): an alias is priced by the id that answers,"
            " an id the table lacks runs unpriced"
            + ("; " + newer if newer else ""))


def effort_said(p, default="provider default"):
    """-> what `agentweft doctor` says about p's effort."""
    return "effort " + (p.asks_effort() or default)


def raised(level, times):
    """-> `level` raised `times` levels, stopping at CEILING. a level at or
    above the ceiling, or one this does not know, is left as it is."""
    if not times or level not in LEVELS:
        return level
    i, top = LEVELS.index(level), LEVELS.index(CEILING)
    if i >= top:
        return level
    return LEVELS[min(i + times, top)]


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def less(now, then):
    """-> `now` with what `then` already counted taken out, number by number
    and through nested blocks; None when any count in `now` is below its
    own in `then`, which a running total never is."""
    if not isinstance(now, dict):
        return now
    then = then if isinstance(then, dict) else {}
    out = {}
    for key, value in now.items():
        was = then.get(key)
        if isinstance(value, dict):
            value = less(value, was)
            if value is None:
                return None
        elif number(value) and number(was):
            if value < was:
                return None
            value = value - was
        out[key] = value
    return out


def carry_of(kept):
    """-> the carry for a call that goes on from `kept`, a session the runner
    noted down. `effort` is the level the session was made at, "" for the
    provider's default and None when the note predates it: a warm call asks
    at it, since a call at another level is not shown to read the session's
    cache. `after` is the sessions it went on from itself, oldest first."""
    return {"from": kept["id"], "usage": kept.get("usage"),
            "models": kept.get("models"), "cost": kept.get("cost"),
            "effort": kept.get("effort"),
            "after": list(kept.get("after") or ())}


def again(status):
    """-> whether an http-style status is worth going again for."""
    if not isinstance(status, int) or isinstance(status, bool):
        return None
    return status in (408, 409, 429) or status >= 500


class Life(collections.namedtuple("Life", "span why")):
    """how long a call's prompt cache is asked to live, one of the flow
    file's `cache:` words, and the reason for it in words."""

    __slots__ = ()


OWN_CACHE = "its connector says so"
KEPT_WARM = "it keeps its session's cache"


def asked_for(reply, life):
    """-> `reply`, naming the Life its call asked for when it was sent."""
    from agentweft.guardrails.budget import UNSENT

    if reply is not None and reply.metered != UNSENT:
        reply.lifetime = life
    return reply


class Provider(object):
    name = "provider"
    # whether a call on no connector takes the operator's MODEL / EFFORT when
    # its block names none (`route.inherit` reads them, never the provider)
    env_model = False
    env_effort = True
    # the adapter a connector names this by, None for a provider no connector
    # can name; and the program a credential may be handed to, None for none
    adapter = None
    binary = None
    reads_place = False
    where = None
    command = None
    grant = None
    denials = None
    # the place's instruction files as the run started on them, written under
    # the run's folder (`guardrails/briefing.py`), None when it has none
    brief_file = None
    # where the run's facts index and its on-read log are, {"place",
    # "index", "log"}, None when the place has no facts to hand on a read
    facts_read = None
    # the ids of the facts the go about to be made was handed in its brief,
    # None for a call that is no go of a step
    facts_handed = None
    # the level the runner settled on for the call about to be made
    going = None
    # whether the step about to ask said `verbosity: terse`
    terse = False

    # the session the call about to be made carries on: None for a call that
    # keeps none, else {"from": the session's id or None to start one, and
    # what it had used as a whole: "usage", "models", "cost"}
    carry = None
    # the Life the runner chose for the call about to be made's prompt cache,
    # None when nobody did
    cache = None
    # the connector a step picked this by, None for a block written inline,
    # and the credential its process is handed (`connectors.py`)
    connector = None
    auth = "inherit"
    key_file = None
    # how a key is handed and where the connector's calls go, None for a step
    # on no connector
    scheme = None
    endpoint = None
    profile = None
    # what `egress.allowed` is asked about this connector's credential
    cleared_as = None
    # the connector's model per tier, None when it maps none
    models = None
    # what the provider itself says it logs in with, None when not read
    auth_method = None
    # the file a command handed a credential starts, resolved, None when not
    # looked for (`connectors.started`)
    command_path = None
    # what the adapter's calls go through: "process", a runner `(argv, stdin,
    # env) -> (exit, stdout, stderr)`; "http", an httpx transport; None for
    # an adapter that makes no call. `transport` set stands in for the real
    # one, as the conformance check does; None makes the real call
    transport_kind = None
    transport = None

    def __init__(self, **opts):
        if "cache" in opts and opts["cache"] not in CACHE:
            raise ValueError("cache should be one of " + ", ".join(CACHE)
                             + ", not " + repr(opts["cache"]))
        self.opts = opts

    def cache_lives(self):
        """-> the lifetimes the call about to be made can ask its prompt
        cache for, () for a provider or a call that asks for none."""
        return ()

    def own_cache(self):
        """-> the Life this provider's block names, None for none."""
        said = self.opts.get("cache")
        return Life(said, OWN_CACHE) if said else None

    def cache_life(self):
        """-> the Life the call about to be made asks its prompt cache for:
        the runner's choice, else the provider's own; None when neither says
        or the call asks for none."""
        return (self.cache or self.own_cache()) if self.cache_lives() \
            else None

    def runs_commands(self):
        """-> whether a step on this provider can run a command itself: the
        adapter starts a program that works in the place, and the step's
        grant leaves it a shell."""
        return bool(self.capabilities().get("edits_files")) and (
            self.grant is None or "shell" in self.grant)

    @classmethod
    def capabilities(cls):
        """-> what the adapter can do, by the keys of
        `connectors.CAPABILITIES`. a step that needs one it lacks is
        refused, never run without it."""
        return {"edits_files": False, "grants": "none", "sessions": "none",
                "effort": False, "usage": "none", "cost": "unknown",
                "served_model": "none"}

    def hands_to(self, command):
        """-> whether `command` is this adapter's own binary, the one
        program a credential may be handed to."""
        return False

    def method_refused(self):
        """-> why the step may not start because the provider says it logs
        in another way than its auth, "" when it may or cannot say."""
        return ""

    def granted(self):
        """-> what the run record keeps about the step's grant: None when the
        step declared none, else the grant and whether anything below this
        process was handed it. here nothing was; a provider that passes it on
        says so itself."""
        if self.grant is None:
            return None
        return {"tools": list(self.grant), "enforced": False, "argv": None,
                "cli_version": None,
                "shell_writes": "not enforced" if "shell" in self.grant
                else None}

    def served(self, reply, records=None):
        """-> one {"asked", "answered_by", "kind"} per model that answered
        the call `reply` came from (`served.py`), read from the adapter's own
        record of it (`records`) when it keeps one; None when the adapter
        names no answering model."""
        return None

    def located(self):
        """-> the file the adapter's program is started from, None for an
        adapter that starts none or when there is no such file."""
        return None

    def pins(self):
        """-> {name: model id} the adapter hands its program so that every
        model it may call on its own is one the route maps; {} for none."""
        return {}

    def refuses(self):
        """-> why a step on this provider may not be asked at all, or ""."""
        from . import connectors

        return connectors.env_refused(self) or connectors.key_refused(self) \
            or self.unheld()

    def model_refused(self):
        """-> why a step on this provider names no model it may run on, ""
        when it does: read for every step as the run starts."""
        return ""

    def holds_grant(self):
        """whether the program this adapter starts is held to a step's grant:
        an adapter that starts none has no tool to hold, one that does holds
        it only when it says so (`capabilities`)."""
        return self.transport_kind != "process" or \
            self.capabilities().get("grants") == "enforced"

    def unheld(self):
        """-> why a step with a grant may not start on this provider, "" when
        it may: a program that would run its tools outside the grant."""
        if self.grant is None or self.holds_grant():
            return ""
        return (str(self.command or self.name) + " starts a program that is"
                " not held to a step's tools, and this step is granted "
                + (", ".join(self.grant) or "no tools")
                + ": give it a provider that holds a grant, such as the"
                " claude command, or take the step's `tools:` away")

    def ask(self, prompt, timeout=None):
        raise NotImplementedError

    def read_auth(self):
        """-> how the provider says it logs in, None when it has no way to
        say or did not."""
        return None

    def at(self, step, task):
        """the step about to ask, and the task when it is fanned out. only a
        recording has any use for it."""

    def asks_for(self):
        """-> the model id this provider sends with a prompt, None for none."""
        return None

    def chooses_model(self):
        """-> whether a model asked for by name or tier can reach the call."""
        return False

    def asks_effort(self):
        """-> the effort level this provider sends with a prompt, None for
        none."""
        return self.going or self.own_effort() or None

    def own_effort(self):
        """-> the level this provider's config sets, "" for none."""
        return effort_for(self.opts)

    def chooses_effort(self):
        """-> whether an effort level can reach the call."""
        return False

    def output_limit(self):
        """-> the token cap a terse step's answer is held to, None when the
        step is not terse or this provider cannot hold an answer to one."""
        return None

    def continues(self):
        """-> whether a call can carry an earlier session on."""
        return False

    def holds(self, session):
        """-> whether `session` can be carried on from here."""
        return False

    def warm(self, carry, timeout=None, stop=None):
        """-> the reply to a cheap call that reads `carry`'s session and
        keeps nothing, so its cache does not lapse; None when there is no
        such call to make. `stop` set ends a call in flight."""
        return None

    def check(self):
        """-> (ok, detail). is this thing usable right now."""
        return True, "no check implemented"

    # the version a step with tools needs of the adapter's program, None for
    # an adapter that starts none
    floor = None

    def world(self, grant):
        """-> ({name: value} of the route a step granted `grant` hands the
        adapter's process, {name: value} of what its call states over the
        person's own settings); ({}, {}) for an adapter that starts no
        process."""
        return {}, {}

    def settings_route(self):
        """-> (the route names the person's own settings file for the
        adapter's program sets, the keys there that hand it a credential of
        their own); ([], []) for none."""
        return [], []


registry = {}
# by the name a connector's `adapter:` gives
adapters = {}


def register(cls):
    registry[cls.name] = cls
    if cls.adapter:
        adapters[cls.adapter] = cls
    return cls


def build(config, tier="", where=None, grant=None, connectors=None):
    """the provider a step talks to, and which class of model it should ask for.

    `config` is a provider block or a connector's name, and `connectors` the
    ones the operator's file declares beside the built-ins (`connectors.py`),
    read from that file when None. what serves it is decided by
    `route.route`, the one function every reader of a route goes through;
    this is its door, and raises ValueError with the first refusal's words.
    a model or effort the environment names beside a connector is refused at
    the call (`refuses`), not here.

    the tier is not part of the provider block on purpose. the block says HOW
    to ask - which provider, which url, how many tokens - and the tier says
    what to ask FOR, and it is declared by whoever declared the step. a
    provider that has nothing to choose between ignores it.

    `where` is the run's place, and it is not in the block either: the flow
    file says who answers, the run says where. None is the directory this
    process was started in.

    `grant` is the step's `tools`, None when it declared none. it belongs to
    the step for the same reason the tier does, so a step with a grant gets a
    provider of its own.
    """
    from . import route as routing

    return routing.construct(routing.route(
        routing.Ask.of_block(config, tier),
        routing.world(connectors, priced=False)), where, grant)
