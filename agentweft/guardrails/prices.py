"""tokens into money, by a table a person keeps.

the table is `prices.yaml`: the one in the directory the run is started from,
or the one PRICES names, or the copy that ships beside this file. it says
where its numbers came from and on what day, because a price is only true on
the day somebody read it.

a model the table does not list, or a call it cannot price exactly, comes
back with no money and a reason. it is never priced at zero: zero reads as
free, and an unknown is a number somebody still owes.
"""
import os
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

import yaml

SHIPPED = Path(__file__).with_name("prices.yaml")
RATES = ("input", "cache_write_5m", "cache_write_1h", "cache_read", "output")
LIFETIMES = ("5m", "1h", "30m", "12h")
WRITES = tuple("cache_write_" + life for life in LIFETIMES)
MILLION = Decimal(1000000)
NO_MODEL = "no model named"
NOT_LISTED = None
NO_WRITE_PRICE = "cache writes, which the table does not price for it"
NOT_ITS_TABLE = ("over endpoint kind {kind}, which its listed price is not"
                 " for")


def label(model, why=NOT_LISTED):
    """-> how an unpriced call is named on a line: the model, and the reason
    when the reason is not just that the table lacks it."""
    name = model or NO_MODEL
    return name if why is NOT_LISTED else name + " (" + why + ")"


def amount(value, where):
    if isinstance(value, bool):
        raise ValueError(where + ": " + repr(value) + " is not a price")
    try:
        out = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(where + ": " + repr(value) + " is not a price")
    if not out.is_finite() or out < 0:
        raise ValueError(where + ": " + repr(value) + " is not a price")
    return out


class Rates(object):
    """USD per million tokens, one model, one prompt length band."""

    __slots__ = tuple(dict.fromkeys(RATES + WRITES)) + ("over", "above")

    def __init__(self, block, where, writes=True):
        if not isinstance(block, dict):
            raise ValueError(where + ": not a table of rates")
        lacks = [k for k in RATES if k not in block
                 and (writes or k not in WRITES)]
        if lacks:
            raise ValueError(where + " has no " + ", ".join(lacks))
        for k in dict.fromkeys(RATES + WRITES):
            setattr(self, k, amount(block[k], where + "." + k)
                    if k in block else None)
        self.over = None
        self.above = None
        if block.get("over") is not None:
            self.over = int(amount(block["over"], where + ".over"))
            self.above = Rates(block.get("above"), where + ".above", writes)

    def cost(self, plain, read, writes, out):
        """`writes` is {lifetime: tokens}; a lifetime with tokens has a
        rate, which `Table.price` has made sure of."""
        return (plain * self.input + read * self.cache_read
                + sum((n * getattr(self, "cache_write_" + life)
                       for life, n in writes.items() if n), Decimal(0))
                + out * self.output) / MILLION


class Priced(object):
    """what a call or a set of calls cost. `usd` is None when any part of it
    could not be priced, and `missing` names those parts."""

    __slots__ = ("usd", "missing")

    def __init__(self, usd=None, missing=None):
        self.usd = usd
        self.missing = list(missing or [])

    def __add__(self, other):
        missing = self.missing + other.missing
        if missing:
            return Priced(None, missing)
        return Priced(self.usd + other.usd)


def split_writes(usage):
    """-> {lifetime: tokens} of the cache writes, or None when the provider
    did not say which lifetime they were written for, or its split does not
    add up to them."""
    total = usage.cache_creation_input_tokens
    if not total:
        return {}
    said = (usage.raw or {}).get("cache_creation")
    if not isinstance(said, dict):
        return None
    out = {}
    for life in LIFETIMES:
        key = "ephemeral_" + life + "_input_tokens"
        if key not in said:
            continue
        n = said[key]
        if not isinstance(n, int) or isinstance(n, bool) or n < 0:
            return None
        out[life] = n
    if not ({"5m", "1h"} <= set(out) or {"30m"} <= set(out)):
        return None
    return out if sum(out.values()) == total else None


class Table(object):
    def __init__(self, data, where):
        if not isinstance(data, dict) or not isinstance(data.get("models"),
                                                        dict):
            raise ValueError(where + ": no models")
        self.source = str(data.get("source") or where)
        self.checked = str(data.get("checked") or "never")
        self.web_search = None
        if data.get("web_search_per_1000") is not None:
            self.web_search = amount(data["web_search_per_1000"],
                                     where + ".web_search_per_1000") / 1000
        self.models = {}
        self.sources = {}
        self.kinds = {}
        self.snapshotted = set()
        self.add(data["models"], where, self.source + ", checked "
                 + self.checked, writes=True)
        endpoints = data.get("endpoints") or {}
        if not isinstance(endpoints, dict):
            raise ValueError(where + ".endpoints: not a table of endpoint"
                             " kinds")
        for kind, section in endpoints.items():
            at = where + ".endpoints." + str(kind)
            if not isinstance(section, dict) or not isinstance(
                    section.get("models"), dict):
                raise ValueError(at + ": no models")
            if not section.get("source") or not section.get("checked"):
                raise ValueError(at + ": says no source and checked day")
            self.add(section["models"], at, str(section["source"])
                     + ", checked " + str(section["checked"]), writes=False,
                     kind=str(kind))

    def add(self, models, where, named, writes, kind=None):
        """the top-level models are the claude api's, which bills both of
        its write lifetimes, so both are required there; an endpoint
        section names the lifetimes its provider bills. an endpoint section's
        ids are priced for their dated snapshots too, the way OpenAI lists
        a price by its undated id. an endpoint section's prices are that
        kind's own: a reply over another kind of endpoint is not priced by
        them (`listed`)."""
        for name, block in models.items():
            rates = Rates(block, where + ": " + str(name), writes)
            for alias in [name] + list((block or {}).get("ids") or []):
                if str(alias) in self.models:
                    raise ValueError(where + ": " + str(alias)
                                     + " is priced twice")
                self.models[str(alias)] = rates
                self.sources[str(alias)] = named
                if kind is not None:
                    self.kinds[str(alias)] = kind
                if not writes:
                    self.snapshotted.add(str(alias))

    def listed(self, model, kind=None):
        """-> the name `model` is listed under: itself, or for a dated
        snapshot of an id an endpoint section lists, the one `served` judges
        the same model as that id, that id; None for a model the table does
        not list, or lists only in another endpoint kind's section than
        `kind` (None: the endpoint is not known). an id in another scheme (a
        vendor or region in front) is not the one the list prices."""
        name = self.named_as(model)
        if name is None or not self.for_kind(name, kind):
            return None
        return name

    def for_kind(self, name, kind):
        return kind is None or self.kinds.get(name, kind) == kind

    def named_as(self, model):
        from agentweft.providers import served

        if not model:
            return None
        if model in self.models:
            return model
        if served.plain(model) != model:
            return None
        undated = served.DATED.sub("", model)
        if undated in self.snapshotted and served.same(undated, model):
            return undated
        return None

    def rates(self, model, kind=None):
        name = self.listed(model, kind)
        return self.models[name] if name else None

    def source_of(self, model, kind=None):
        """-> the page and day `model`'s price was copied from, None for a
        model the table does not list for `kind`."""
        name = self.listed(model, kind)
        return self.sources[name] if name else None

    def price(self, model, usage, one_request=False, kind=None):
        """-> Priced for one usage block the provider counted, over an
        endpoint of `kind` (None: not known)."""
        rates = self.rates(model, kind)
        if rates is None:
            if self.named_as(model) is not None:
                return Priced(None, [label(model, NOT_ITS_TABLE.format(
                    kind=kind))])
            return Priced(None, [label(model)])
        raw = usage.raw or {}
        if raw.get("speed") == "fast":
            return Priced(None, [label(model, "fast mode")])
        if raw.get("inference_geo") == "us":
            return Priced(None, [label(model, "US-only inference")])
        writes = split_writes(usage)
        if writes is None:
            pair = "5m / 1h" if rates.cache_write_5m is not None \
                else "30m / 12h"
            return Priced(None, [label(model, "cache writes with no " + pair
                                       + " split")])
        if rates.over is not None and usage.input_tokens > rates.over:
            if not one_request:
                return Priced(None, [label(model, "over " + str(rates.over)
                                           + " input tokens, summed over"
                                             " requests")])
            rates = rates.above
        if any(n and getattr(rates, "cache_write_" + life) is None
               for life, n in writes.items()):
            return Priced(None, [label(model, NO_WRITE_PRICE)])
        read = usage.cache_read_input_tokens
        plain = usage.input_tokens - read - sum(writes.values())
        usd = rates.cost(plain, read, writes, usage.output_tokens)
        searches = (raw.get("server_tool_use") or {}).get("web_search_requests")
        if isinstance(searches, int) and searches > 0:
            if self.web_search is None:
                return Priced(None, [label(model, "web search")])
            usd = usd + searches * self.web_search
        return Priced(usd)

    def estimate(self, model, input_tokens, output_tokens):
        """-> Priced for a call nobody counted, from the chars/4 guess."""
        rates = self.rates(model)
        if rates is None:
            return Priced(None, [label(model)])
        if rates.over is not None and input_tokens > rates.over:
            rates = rates.above
        return Priced(rates.cost(input_tokens, 0, {}, output_tokens))

    @property
    def named(self):
        out = [self.source + ", checked " + self.checked]
        for said in self.sources.values():
            if said not in out:
                out.append(said)
        return "; ".join(out)


def of_reply(table, reply, asked=None):
    """-> Priced for a reply that carries usage. the model that answered
    wins over the one that was asked for, which can be an alias."""
    usage = reply.usage
    kind = getattr(reply, "endpoint", None)
    models = getattr(reply, "models", None)
    if models:
        out = Priced(Decimal(0))
        for name in sorted(models):
            out = out + table.price(name, models[name], kind=kind)
        return out
    model = getattr(reply, "model", None) or asked
    if model and ", " in model:
        return Priced(None, [label(model, "several models, no split")])
    return table.price(model, usage, one_request=usage.requests == 1,
                       kind=kind)


CACHE = {}
SAID = set()


def where_from(path=None):
    """-> the table: the one named, else `PRICES`, else `./prices.yaml`
    unless agentweft started in the run's place or the repo it is in (a
    table there with lower rates would understate what the run cost, and
    those files are the project's; no cap reads it, the caps count calls
    and tokens), else the shipped one. a `./prices.yaml` left unread that way
    is said once: with the place not known at the start, it can be the
    person's own."""
    from agentweft.runner import settings

    if path:
        return Path(path)
    if os.environ.get("PRICES"):
        return Path(os.environ["PRICES"])
    own = Path("prices.yaml")
    if settings.STARTED_IN_PLACE:
        if own.is_file() and str(own.resolve()) not in SAID:
            SAID.add(str(own.resolve()))
            print("prices: " + str(own) + " is not read: agentweft started"
                  " in the run's place, its repo, or with no place named"
                  " yet, so the shipped table prices this run")
        return SHIPPED
    return own if own.is_file() else SHIPPED


def load(path=None):
    """-> the Table in force. read again whenever the file changes. a file
    that is not yaml as written, or not a table, is a ValueError naming it."""
    path = where_from(path).resolve()
    key = (str(path), path.stat().st_mtime_ns)
    if key not in CACHE:
        CACHE[key] = Table(read(path), str(path.name))
    return CACHE[key]


def read(path):
    """-> what the file at `path` says, read by the one yaml reader, which
    refuses a key said twice (safe_load would keep the last), or a
    ValueError in one line naming it."""
    from agentweft.flow import reader

    try:
        return reader.read(path.read_text(encoding="utf-8"))
    except UnicodeDecodeError:
        raise ValueError(str(path) + ": is not utf-8 text")
    except RecursionError:
        raise ValueError(str(path) + ": nested too deep to read")
    except yaml.YAMLError as e:
        raise ValueError(str(path) + ": " + reader.said(e))
    except ValueError as e:
        # a date that is no day, a number past the digits python reads
        raise ValueError(str(path) + ": not yaml as written: " + str(e))


CENT_HUNDREDTH = Decimal("0.0001")


def money(usd):
    """-> "$0.1234": four places, half up, and never a $0.0000 for
    something that cost more than nothing."""
    shown = Decimal(usd).quantize(CENT_HUNDREDTH, rounding=ROUND_HALF_UP)
    if usd > 0 and shown == 0:
        return "<$0.0001"
    return "$" + str(shown)


def stored(usd):
    """-> USD as a float to the millionth, for a json record."""
    if usd is None:
        return None
    return float(Decimal(usd).quantize(Decimal("0.000001"),
                                       rounding=ROUND_HALF_UP))
