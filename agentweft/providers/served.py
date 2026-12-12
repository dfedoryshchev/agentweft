"""which model answered a call, against the one it asked for.

an adapter reads its own record of a call into (asked, answered) pairs
(`Provider.served`); this module judges each pair. a pair is the same model
when the two ids are equal, when the route's tier entry says the asked id
answers as the other (`answers_as`), when one is the other in another id
scheme (`same`), or when the asked id is an alias the adapter resolves. a
model that answered with no ask beside it is held to the step's own model and
every id the route maps.

kinds: `same`; `provider-fallback`, another model answered and the adapter's
record says the provider switched on purpose; `route`, another model answered
and nothing says why (a gateway or a route that swaps the model); `unasked`, a
model answered that the step did not ask for and the route does not map; None
when there is nothing to hold an unasked answer to. a route that rewrites the
answering id back to the asked one cannot be caught from here.
"""
import re

SAME = "same"
FELL = "provider-fallback"
ROUTE = "route"
UNASKED = "unasked"
KINDS = (SAME, FELL, ROUTE, UNASKED)

# a probe's whole prompt: an answer of one word is all it needs to see who
# answers
PROBE = "reply with the one word ok."

# the records a cli writes itself, with no model behind them
NO_MODEL = ("<synthetic>",)
# a context-window suffix asks for the same model
WINDOW = re.compile(r"\[[0-9]+[km]\]$")
# a route's id schemes: dotted words in front (a region, a vendor), a version
# behind, a snapshot after an @. a word in front holds no digit, so a dot in a
# model's own name is never read as one
FRONT = re.compile(r"^(?:[a-z][a-z-]*\.)+")
VERSION = re.compile(r"-v[0-9]+(?::[0-9]+)?$")
AT_DATE = re.compile(r"@([0-9]{8})$")
DATED = re.compile(r"-(?:[0-9]{8}|[0-9]{4}-[0-9]{2}-[0-9]{2})$")


def plain(model):
    """-> `model` in the one scheme ids are compared in, "" for none."""
    if not isinstance(model, str):
        return ""
    out = WINDOW.sub("", model.strip().lower())
    out = FRONT.sub("", out)
    out = VERSION.sub("", out)
    return AT_DATE.sub(r"-\1", out)


def same(asked, answered):
    """-> whether `answered` is the model `asked` names: equal in one scheme,
    or `asked` undated and `answered` its dated snapshot. one snapshot is
    never another, and a shorter id is never a family."""
    a, b = plain(asked), plain(answered)
    if not a or not b:
        return False
    if a == b:
        return True
    return not DATED.search(a) and DATED.sub("", b) != b \
        and DATED.sub("", b) == a


def names(value):
    if isinstance(value, str):
        return [value]
    return [v for v in value or () if isinstance(v, str)]


def answers_as(models, asked):
    """-> the ids the route says `asked` answers as."""
    out = []
    for entry in (models or {}).values():
        if isinstance(entry, dict) and plain(entry.get("model")) == \
                plain(asked):
            out.extend(names(entry.get("answers_as")))
    return out


def mapped(models):
    """-> every id the route maps: each tier's model and what it answers
    as."""
    out = []
    for entry in (models or {}).values():
        if isinstance(entry, dict):
            out.extend(names(entry.get("model")))
            out.extend(names(entry.get("answers_as")))
    return out


def resolves(asked, answered, aliases, pins, models):
    """-> whether `asked` is one of the adapter's aliases and `answered` a
    model it resolves to: the id the route pins the alias to when it pins
    one, else one of the alias's families."""
    word = WINDOW.sub("", (asked or "").strip().lower())
    alias = (aliases or {}).get(word)
    if alias is None:
        return False
    pinned = [pins[n] for n in alias.get("pins", ()) if pins.get(n)]
    if pinned:
        return any(same(p, answered) or any(same(a, answered) for a in
                                            answers_as(models, p))
                   for p in pinned)
    return plain(answered).startswith(tuple(alias.get("families", ())))


def matched(asked, answered, models=None, aliases=None, pins=None):
    if same(asked, answered):
        return True
    if any(same(a, answered) for a in answers_as(models, asked)):
        return True
    return resolves(asked, answered, aliases, pins or {}, models)


def pairs_of(records):
    """-> [(asked or None, answered)] from a cli transcript's records, one
    per message in the order they came, a message written as several records
    counted once. a record with no model, or the cli's own, is no answer."""
    out, seen = [], set()
    for n, data in enumerate(records or ()):
        message = data.get("message") if isinstance(data, dict) else None
        if data.get("type") != "assistant" or not isinstance(message, dict):
            continue
        answered = message.get("model")
        if not isinstance(answered, str) or not answered.strip() \
                or answered in NO_MODEL:
            continue
        key = message.get("id") or n
        if key in seen:
            continue
        seen.add(key)
        asked = data.get("requestedModel")
        out.append((asked if isinstance(asked, str) and asked.strip()
                    else None, answered))
    return out


def fell_back(records, subtype):
    return any(isinstance(d, dict) and d.get("type") == "system"
               and d.get("subtype") == subtype for d in records or ())


def judged(pairs, step_model, models=None, aliases=None, pins=None,
           fell=False):
    """-> one {"asked", "answered_by", "kind"} per distinct pair, in order."""
    out, seen = [], set()
    held = [m for m in [step_model] + mapped(models) if m]
    for asked, answered in pairs:
        if (asked, answered) in seen:
            continue
        seen.add((asked, answered))
        if asked is not None:
            kind = SAME if matched(asked, answered, models, aliases, pins) \
                else (FELL if fell else ROUTE)
        elif not held:
            kind = None
        elif any(matched(h, answered, models, aliases, pins) for h in held):
            kind = SAME
        else:
            kind = UNASKED
        out.append({"asked": asked, "answered_by": answered, "kind": kind})
    return out


def from_reply(asked, answered):
    """-> pairs when only the reply's list of answering models is known: the
    asked model among them pairs with itself and each other answered unasked;
    with the asked model not among them, each was answered in its place."""
    if not answered:
        return []
    if asked and any(same(asked, a) for a in answered):
        return [(asked if same(asked, a) else None, a) for a in answered]
    return [(asked, a) for a in answered]


def mismatched(said):
    """-> the entries of a `served` list that are not the same model."""
    return [s for s in said or () if s.get("kind") not in (SAME, None)]


def probe(name, connectors=None, where=None, timeout=120, every=False):
    """-> one entry per tier the connector `name` maps and model that
    answered it (one with tier None when it maps none): {"tier", "asked",
    "answered_by", "kind", "detail"}, from one call of a one-word prompt per
    tier. every call is priced; nothing calls this but an operator asking
    for it.

    a built-in answers each tier the operator's file does not map from the
    shipped tier table, so the calls made prove none of those ids: the
    entries end with one naming the shipped rungs that were not asked, and
    `every` asks each of them too."""
    from . import connectors as named
    from . import route, schema
    from .base import build

    declared = named.declared() if connectors is None else connectors
    block = named.merged(declared).get(name)
    if block is None:
        raise ValueError(str(name) + " names no connector. there is: "
                         + ", ".join(sorted(named.merged(declared))))
    own = named.by_tier(block.get("models")) or {}
    shipped = [t for t in schema.TIERS
               if t in route.tier_table(name) and t not in own]
    tiers = [t for t in schema.TIERS if t in own
             or (every and t in shipped)]
    out = []
    for tier in tiers or [None]:
        p = build(name, tier=tier or "", where=where, connectors=declared)
        line = {"tier": tier, "asked": p.asks_for(), "answered_by": None,
                "kind": None, "detail": ""}
        p.auth_method = p.read_auth()
        why = named.method_refused(p)
        if why:
            out.append(dict(line, detail=why))
            continue
        reply = p.ask(PROBE, timeout=timeout)
        said = p.served(reply) if reply else None
        if not reply or not said:
            out.append(dict(line, detail=reply.detail
                            or "no answering model named"))
            continue
        for entry in said:
            out.append(dict(line, asked=entry["asked"] or line["asked"],
                            answered_by=entry["answered_by"],
                            kind=entry["kind"]))
    if shipped and not every:
        out.append({"tier": None, "asked": None, "answered_by": None,
                    "kind": None,
                    "detail": "the shipped rungs " + ", ".join(shipped)
                    + " of " + name + " were not asked, and a tiered step"
                    " sends one of them: every=True asks each, one priced"
                    " call per rung"})
    return out
