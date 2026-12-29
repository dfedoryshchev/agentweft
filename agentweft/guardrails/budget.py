"""what a run is allowed to cost.

the digest is eight calls on a full inbox and a redo makes it twelve. i have
been running this for nine months with no idea what that adds up to, which is
fine right up until a prompt bug puts it in a loop.

a provider that says what a call used is charged exactly that, split the way
it said it. one that says nothing is charged an estimate from the length of
the text. the two are kept apart: a total with an estimate in it says so.

money is the tokens through the price table (`prices.py`), and beside it what
the provider said the calls cost, when it said. the two are both kept and
both printed: a provider figure is not a price check, and a priced figure is
not what the provider billed.

the fan-out charges one budget from every worker thread, so a charge is taken
whole or not at all: a total read by one thread and written back by it after
another has charged is a call that never happened.
"""
import threading
from decimal import Decimal

from . import prices


class OverBudget(Exception):
    pass


REACHED = "reached"
REACHING = "reaching"
NEAR = 0.8
FOUND = "what was found after the build"
APART = FOUND + ", counted apart from the call cap"
CAP = "the lead's call at the redo cap and the goes it gave"


# rough, and deliberately so. i want an order of magnitude, not an invoice.
CHARS_PER_TOKEN = 4

# a reply's `metered` for a go that was never sent: the provider refused it
# before any request (no key, not on PATH, the egress rule), so it cost nothing
UNSENT = "unsent"

# a reply's `metered` for a go whose own record says no model worked on it:
# the API answered an error status or was never connected to, or the cli
# exited with no transcript and printed nothing. a call at 0 tokens
NO_WORK = "no work"

# named after the OpenTelemetry GenAI usage attributes. `input` is the whole
# input, cache_read and cache_creation INCLUDED, and `output` includes reasoning:
# those three are parts of the two totals and are never added to them again.
SPLIT = ("input", "output", "cache_read", "cache_creation", "reasoning")


def copied(value):
    return {k: copied(v) for k, v in value.items()} \
        if isinstance(value, dict) else value


def plural(n, what):
    return str(n) + " " + what + ("" if n == 1 else "s")


def again_first(reply):
    """-> the tokens of a counted `reply` the token cap leaves out as written
    again: what its go's first request wrote again (`base.say_again`), never
    more than the reply was counted as writing."""
    usage = getattr(reply, "usage", None)
    return 0 if usage is None else min(
        usage.cache_creation_input_tokens, getattr(reply, "again_first", 0))


def span_of(reply):
    """-> the lifetime the call `reply` came from asked its prompt cache for,
    None for one that asked for none."""
    life = getattr(reply, "lifetime", None)
    return life.span if life is not None else None


class Budget(object):
    def __init__(self, max_calls=0, max_tokens=0, prices=None):
        self.max_calls = int(max_calls or 0)
        self.max_tokens = int(max_tokens or 0)
        self.table = prices
        self.usd = Decimal(0)
        self.usd_estimated = Decimal(0)
        self.priced_calls = 0
        self.unpriced = {}
        self.reported = Decimal(0)
        self.reported_calls = 0
        self.calls = 0
        self.by_provider = {}
        self.counted = dict.fromkeys(SPLIT, 0)
        self.counted_calls = 0
        # the part of `cache_creation` the token cap leaves out (`again_first`)
        self.again_first = 0
        self.estimated = 0
        self.estimated_calls = 0
        # failed goes the provider gave no usage for, by error kind. each is
        # charged as a call and an estimate of its prompt: unknown usage is
        # not zero. a go the provider knows ran, such as one that timed out,
        # is estimated as an answer is, and is not counted here
        self.unreported = {}
        # failed goes that were never sent (UNSENT), by error kind: calls
        # charged 0 tokens, as nothing reached a model
        self.unsent = {}
        # failed goes no model worked on (NO_WORK), by error kind: calls
        # charged 0 tokens
        self.unworked = {}
        # goes the provider turned away and counted at 0 tokens, such as the
        # account's limit: nothing was worked on, so they are not calls
        self.refused_calls = 0
        self.apart_calls = 0
        # the calls counted apart, by what they were spent on (FOUND, CAP)
        self.apart_by = {}
        # the run may end on a retro (`retro: true` or `conditional`), which
        # the steps leave a call for
        self.retro = False
        # the flow's lead reads the retro's edits on one page after it
        self.lead_page = False
        self.lock = threading.Lock()

    def charge(self, prompt, answer, provider="cli", error=None, model=None):
        """one go at a model.

        `answer` is the reply, or only its text when that is all there is.
        `error` is the kind of failure when the go failed, None when it
        answered. `model` is the id that was asked for; the one the reply
        says answered wins over it.
        """
        with self.lock:
            return self._charge(prompt, answer, provider, error, model)

    def _charge(self, prompt, answer, provider, error, model):
        usage = getattr(answer, "usage", None)
        if error and usage is not None and not (
                usage.input_tokens or usage.output_tokens):
            self.refused_calls += 1
            return self
        if usage is not None:
            self.counted["input"] += usage.input_tokens
            self.counted["output"] += usage.output_tokens
            self.counted["cache_read"] += usage.cache_read_input_tokens
            self.counted["cache_creation"] += usage.cache_creation_input_tokens
            self.counted["reasoning"] += usage.reasoning_output_tokens or 0
            self.counted_calls += 1
            self.again_first += again_first(answer)
            self.price(prices.of_reply(self.prices, answer, asked=model))
        elif error and getattr(answer, "metered", None) == UNSENT:
            self.unsent[error] = self.unsent.get(error, 0) + 1
        elif error and getattr(answer, "metered", None) == NO_WORK:
            self.unworked[error] = self.unworked.get(error, 0) + 1
        elif error and getattr(answer, "metered", None) != "estimate":
            self.unreported[error] = self.unreported.get(error, 0) + 1
            self.estimated += len(prompt) // CHARS_PER_TOKEN
            self.estimated_calls += 1
            self.price(self.prices.estimate(
                getattr(answer, "model", None) or model,
                len(prompt) // CHARS_PER_TOKEN, 0,
                getattr(answer, "endpoint", None),
                span_of(answer)), estimated=True)
        else:
            text = getattr(answer, "text", answer) or ""
            self.estimated += (len(prompt) + len(text)) // CHARS_PER_TOKEN
            self.estimated_calls += 1
            self.price(self.prices.estimate(
                getattr(answer, "model", None) or model,
                len(prompt) // CHARS_PER_TOKEN,
                len(text) // CHARS_PER_TOKEN,
                getattr(answer, "endpoint", None),
                span_of(answer)), estimated=True)
        cost = getattr(answer, "cost", None)
        if isinstance(cost, (int, float)) and not isinstance(cost, bool):
            self.reported += Decimal(str(cost))
            self.reported_calls += 1
        self.calls += 1
        self.by_provider[provider] = self.by_provider.get(provider, 0) + 1
        return self

    KEPT = ("calls", "by_provider", "counted", "counted_calls",
            "again_first", "estimated", "estimated_calls", "unreported",
            "unsent", "unworked", "priced_calls", "unpriced",
            "reported_calls", "refused_calls", "apart_calls", "apart_by")
    MONEY = ("usd", "usd_estimated", "reported")

    def saved(self):
        """-> what has been spent so far, as plain data a run can keep."""
        with self.lock:
            out = {k: getattr(self, k) for k in self.KEPT}
            for k in self.MONEY:
                out[k] = str(getattr(self, k))
            out.update(self.caps())
            return copied(out)

    def restore(self, spent):
        """carry on from what `saved` handed back. a resumed run starts at what
        the run it picks up had spent, or the cap is a cap per leg."""
        spent = spent or {}
        with self.lock:
            for k in self.KEPT:
                if k in spent:
                    setattr(self, k, copied(spent[k]))
            for k in self.MONEY:
                if k in spent:
                    setattr(self, k, Decimal(spent[k]))
        return self

    @property
    def prices(self):
        if self.table is None:
            self.table = prices.load()
        return self.table

    def price(self, priced, estimated=False):
        if priced.missing:
            for name in priced.missing:
                self.unpriced[name] = self.unpriced.get(name, 0) + 1
            return
        self.usd += priced.usd
        if estimated:
            self.usd_estimated += priced.usd
        self.priced_calls += 1

    def money(self):
        """-> what the run cost, for a record. `usd` is None when any call
        could not be priced; `priced_usd` is then the part that could.
        `reported_usd` is None unless every call that answered reported one.
        """
        answered = self.counted_calls + self.estimated_calls
        whole = answered and self.reported_calls >= answered
        return {"usd": None if self.unpriced else prices.stored(self.usd),
                "estimated": bool(self.usd_estimated),
                "priced_usd": prices.stored(self.usd),
                "estimated_usd": prices.stored(self.usd_estimated),
                "unpriced": dict(self.unpriced),
                "reported_usd": prices.stored(self.reported) if whole
                else None,
                "reported_calls": self.reported_calls,
                "prices": self.prices.named}

    def spent(self):
        """-> the money part of the summary, "" when no call answered."""
        if not (self.priced_calls or self.unpriced or self.reported_calls):
            return ""
        rough = "~" if self.usd_estimated else ""
        out = []
        if self.priced_calls:
            part = rough + prices.money(self.usd) + " priced"
            if self.usd_estimated and self.usd_estimated != self.usd:
                part = (part + " (~" + prices.money(self.usd_estimated)
                        + " of it estimated)")
            out.append(part)
        if self.unpriced:
            names = ", ".join(k + " x" + str(v)
                              for k, v in sorted(self.unpriced.items()))
            if out:
                out[0] = out[0] + " + unpriced: " + names
            else:
                out.append("unpriced: " + names)
        if self.reported_calls:
            part = "reported " + prices.money(self.reported)
            answered = self.counted_calls + self.estimated_calls
            if self.reported_calls < answered:
                part = (part + " on " + str(self.reported_calls) + " of "
                        + plural(answered, "call"))
            elif (self.priced_calls and not self.unpriced
                  and not self.usd_estimated
                  and prices.money(self.usd) != prices.money(self.reported)):
                part = (part + ", they differ by "
                        + prices.money(abs(self.usd - self.reported)))
            out.append(part)
        return ", ".join(out)

    @property
    def tokens(self):
        """everything counted plus the estimate."""
        return self.counted["input"] + self.counted["output"] + self.estimated

    @property
    def capped(self):
        """what the token cap reads: the total without the cache reads and
        without what each go's first request wrote again.

        a cache read is a prompt the provider already had, billed at a
        fraction of an input token. on a cli run it is often most of the
        count and little of the money, so a cap that counted it stopped cheap
        runs. context a go's first request writes again, its cache lapsed
        since the go before, is a read that came late: counted, the same work
        would stop at another place by how long the cache was asked to live.
        what the go's later requests write again counts, so a cache that is
        never read back does not take the cap away.
        """
        return self.tokens - self.counted["cache_read"] - self.again_first

    def capped_split(self):
        c = self.counted
        fresh = c["input"] - c["cache_read"] - c["cache_creation"]
        writes = c["cache_creation"] - self.again_first
        parts = ["input " + str(fresh)]
        if writes:
            parts.append("cache_creation " + str(writes))
        parts.append("output " + str(c["output"]))
        out = (str(fresh + writes + c["output"]) + " counted: "
               + ", ".join(parts))
        left = [name + " " + str(n) for name, n in (
            ("cache_read", c["cache_read"]),
            ("written again as a go began", self.again_first)) if n]
        return out + ("; " + " and ".join(left) + " not counted" if left
                      else "")

    def metered(self):
        """-> "counted", "estimated" or "mixed: N estimated calls"."""
        if self.counted_calls and self.estimated_calls:
            return "mixed: " + plural(self.estimated_calls, "estimated call")
        return "counted" if self.counted_calls else "estimated"

    def split(self):
        c = self.counted
        n = c["input"] + c["output"]
        inside = [k + " " + str(c[k]) for k in ("cache_read", "cache_creation")
                  if c[k]]
        out = "input " + str(c["input"]) \
            + (" incl. " + " and ".join(inside) if inside else "")
        out = out + ", output " + str(c["output"]) \
            + (" incl. reasoning " + str(c["reasoning"]) if c["reasoning"]
               else "")
        return str(n) + " tokens counted (" + out + ")"

    def token_parts(self):
        why = []
        if self.counted_calls:
            why.append(self.capped_split())
        if self.estimated_calls:
            why.append(("+ " if why else "") + "~" + str(self.estimated)
                       + " estimated")
        return ", ".join(why)

    def apart(self, calls, on=FOUND):
        """count `calls` the run has already spent as spent apart from the
        call cap: the finding route's own passes after the build, work the
        plan did not hold (FOUND), or the lead's call at the redo cap and
        the goes it gave (CAP). they stay among `calls`, priced and reported,
        and the token cap reads them; never more than the run spent, nor more
        than the call cap itself: past that they are the cap's, so a route
        that keeps finding ends the run at twice its cap at most."""
        with self.lock:
            top = min(self.calls, self.max_calls) if self.max_calls \
                else self.calls
            was = self.apart_calls
            self.apart_calls = min(top, self.apart_calls + max(0, int(calls)))
            if self.apart_calls > was:
                self.apart_by[on] = self.apart_by.get(on, 0) \
                    + self.apart_calls - was

    def apart_said(self):
        """-> what the calls counted apart were spent on, one phrase."""
        by = dict(self.apart_by)
        if sum(by.values()) < self.apart_calls:
            by[FOUND] = by.get(FOUND, 0) + self.apart_calls - sum(by.values())
        return " and ".join(str(by[k]) + " on " + k for k in (FOUND, CAP)
                            if by.get(k))

    @property
    def capped_calls(self):
        """what the call cap reads: every call but those counted apart."""
        return self.calls - self.apart_calls

    def over(self):
        if self.max_calls and self.capped_calls > self.max_calls:
            return ("call cap: " + str(self.capped_calls) + " > "
                    + str(self.max_calls))
        if self.max_tokens and self.capped > self.max_tokens:
            return ("token cap: " + str(self.capped) + " > "
                    + str(self.max_tokens) + " (" + self.token_parts() + ")")
        return None

    def kept(self):
        """-> the calls the steps leave for the retro: one when the run may
        end on a retro and its call cap has room for a step beside it, two
        when the lead also reads the retro's edits on its page and the cap
        has room for a step beside both, else 0."""
        if not self.retro:
            return 0
        for keep in ((2, 1) if self.lead_page else (1,)):
            if self.max_calls > keep:
                return keep
        return 0

    def ahead(self, charge=1, near=NEAR, retro=False):
        """-> (REACHED or REACHING, why) when the next step should wait for
        someone, None when it can go.

        the call cap is read before the step: a step of `charge` calls that
        would take the run past it does not start, so a cap of 20 spends 20.
        a step does not start on the call `kept` leaves for the retro either;
        `retro` is the retro asking, which may spend it. tokens are only
        known once a step has answered, so the token cap gets a warning as
        well, once `near` of it is spent. the calls counted `apart` are not
        the cap's.
        """
        keep = 0 if retro else self.kept()
        with self.lock:
            calls = self.capped_calls
            if self.max_calls and calls + charge + keep > self.max_calls:
                why = ("call cap: " + str(calls) + " of "
                       + str(self.max_calls) + " calls spent, and the next"
                       " step takes " + str(charge))
                if calls + charge <= self.max_calls:
                    why = why + "; " + str(keep) + " is kept for the retro"
                if self.apart_calls and not self.apart_by.get(CAP):
                    why = (why + "; " + plural(self.apart_calls, "more call")
                           + " " + ("was" if self.apart_calls == 1 else "were")
                           + " spent on " + FOUND + ", counted apart from the"
                           " cap")
                elif self.apart_calls:
                    why = (why + "; " + plural(self.apart_calls, "more call")
                           + " spent apart from the cap: "
                           + self.apart_said())
                return REACHED, why
            if not self.max_tokens:
                return None
            share = self.capped * 100 // self.max_tokens
            word = REACHED if self.capped >= self.max_tokens else (
                REACHING if self.capped >= near * self.max_tokens else None)
            if word is None:
                return None
            return word, ("token cap: " + str(self.capped) + " of "
                          + str(self.max_tokens) + " spent, " + str(share)
                          + "% (" + self.token_parts() + ")")

    def caps(self):
        return {"max_calls": self.max_calls, "max_tokens": self.max_tokens}

    def moved(self, kept):
        """-> one line per cap that is not what `kept`, the spend a run
        stopped with, says it had to go on."""
        out = []
        for key, name in (("max_calls", "call cap"), ("max_tokens",
                                                      "token cap")):
            was = (kept or {}).get(key)
            now = getattr(self, key)
            if was is not None and now != was:
                out.append(name + " from " + (str(was) if was else "off")
                           + " to " + (str(now) if now else "off"))
        return out

    def summary(self):
        refused = (str(self.refused_calls) + " refused, "
                   if self.refused_calls else "")
        if not self.calls:
            return "0 calls, " + refused + "0 tokens"
        out = plural(self.calls, "call") + (
            " (" + self.apart_said() + ", counted apart from the call cap)"
            if self.apart_calls else "") + ", " + refused
        estimate = "~" + str(self.estimated) + " tokens estimated"
        if self.counted_calls and self.estimated_calls:
            out = (out + self.metered() + ", " + self.split()
                   + " + ~" + str(self.estimated) + " estimated")
        elif self.counted_calls:
            out = out + self.split()
        elif self.estimated_calls:
            out = out + estimate
        else:
            out = out + "0 tokens"
        failed = sum(self.unreported.values())
        if failed:
            out = (out + ", " + plural(failed, "failed call")
                   + " estimated from the prompt ("
                   + ", ".join(k + " x" + str(v)
                               for k, v in sorted(self.unreported.items()))
                   + ")")
        never = sum(self.unsent.values())
        if never:
            out = (out + ", " + plural(never, "call") + " never sent, charged"
                   " 0 (" + ", ".join(k + " x" + str(v)
                                      for k, v in sorted(self.unsent.items()))
                   + ")")
        idle = sum(self.unworked.values())
        if idle:
            out = (out + ", " + plural(idle, "call") + " no model worked on,"
                   " charged 0 (" + ", ".join(
                       k + " x" + str(v)
                       for k, v in sorted(self.unworked.items())) + ")")
        money = self.spent()
        if money:
            out = out + ", " + money
        where = ", ".join(k + " x" + str(v)
                          for k, v in sorted(self.by_provider.items()))
        return out + (" (" + where + ")" if where else "")
