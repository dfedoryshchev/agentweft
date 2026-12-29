"""keeping a waiting step's session warm.

a step that carries its own session on (`continue: resume`) reads most of it
from the cache, and only while the cache still holds it. a step can wait a
long while for its next go: a send-back after a slow step, the lead asked
late in the run. with `--keep-warm`, a session left waiting close to the end
of its cache's lifetime gets one cheap call that reads it whole and keeps
nothing, so the session saved stays as it was.

it is off unless asked for: whether a warm call costs less than the cache
it saves has not been shown. a run that stopped to wait for a person has
no process left to warm anything, so this only covers waits inside one run.
"""
import threading
import time

from agentweft.flow.spec import CACHE
from agentweft.guardrails import redact

from .errors import kind_of

FLAG = "--keep-warm"
# the long cache lifetime and the short one (`spec.CACHE`), in seconds
LIFETIME = 3600
SHORT = 300
# how long before the end of its lifetime a waiting session is warmed, at
# most; a short lifetime gets a fifth of itself (`margin`)
MARGIN = 300
# warm calls per session, so a step that is never asked again stops costing
MOST = 3
# how often the waiting sessions are looked at
EVERY = 60
# how long one warm call may take; the run waits this long at most for one
# in flight when it ends
TIMEOUT = 120

STARTED = []

# the size line a carried session is read against, in tokens: under AIM it
# carries on, from EDGE on the advice is to start fresh. neither is measured
AIM = 400000
EDGE = 600000


UNKNOWN_SIZE = ("the size it holds is not known: a carried-on go does not say"
                " its turns, and its usage, summed over them, is not the"
                " session's size")


def context_of(reply, carried=False):
    """-> about how many tokens the session a go left holds: its input is
    summed over its turns, so with a context growing by turn the last turn
    read about twice the mean; None when the go said no usage, or when it
    carried a session on, made more than one request and said no turns."""
    usage = getattr(reply, "usage", None)
    if usage is None:
        return None
    turns = getattr(reply, "turns", None)
    if usage.requests == 1:
        turns = 1
    elif not turns and carried:
        return None
    turns = turns or 1
    taken = usage.input_tokens
    return int(min(taken, 2.0 * taken / max(turns, 1)) + usage.output_tokens)


def advice(context, lifetime, aim=AIM, edge=EDGE):
    """-> what a step's next go should do with the session this go left,
    read off the size it holds against the size line: carry it on, or start
    fresh once it is at the edge; no advice when the size is not known.
    `within` is how long its cache lives, past which carrying it on reads it
    whole again. observed only."""
    if context is None:
        nxt, why = None, UNKNOWN_SIZE
    elif context >= edge:
        nxt, why = "fresh", ("it holds about " + str(context) + " tokens, at"
                             " or past the edge of " + str(edge))
    elif context >= aim:
        nxt, why = "resume", ("it holds about " + str(context) + " tokens,"
                              " past the aim of " + str(aim) + " and short"
                              " of the edge of " + str(edge))
    else:
        nxt, why = "resume", ("it holds about " + str(context) + " tokens,"
                              " under the aim of " + str(aim))
    return {"next": nxt, "why": why, "context": context, "aim": aim,
            "edge": edge, "within": lifetime, "measured": False}


def wanted(argv):
    return FLAG in argv


def margin(span):
    """-> how long before the end of a `span`-second lifetime a waiting
    session is warmed."""
    return min(MARGIN, span // 5)


def lifetime(usage, before=None):
    """-> how long the cache of a session that used `usage` lives, from
    where its cache writes went; `before` when it wrote none, None when that
    is not known either."""
    said = usage.get("cache_creation") if isinstance(usage, dict) else None
    if isinstance(said, dict):
        if said.get("ephemeral_1h_input_tokens"):
            return LIFETIME
        if said.get("ephemeral_5m_input_tokens"):
            return SHORT
    return before


def left(reply, before, carried):
    """-> how long the cache of the session `reply` left lives. a go that
    `carried` it on and read any of it back still leans on what an earlier go
    wrote, which lives `before`, so the shorter of the two holds; one that
    read nothing back wrote it all anew. a go that does not say what it read
    is taken to have read some."""
    usage = reply.kept.get("usage")
    lives = lifetime(usage, before)
    back = reply.came_back
    if back is None:
        back = not isinstance(usage, dict) \
            or usage.get("cache_read_input_tokens") != 0
    return min(lives, before) if carried and back and lives and before \
        else lives


class Warmer(object):
    """looks over `run.sessions` and warms the ones that are due. the run
    hands it `sessions`, `busy` (the steps in a call now), `lock`, `budget`,
    `record` and `provider_for(step)`."""

    def __init__(self, run, most=MOST):
        self.run = run
        self.most = most
        self.stopped = threading.Event()
        self.thread = None

    def due(self, kept, now):
        """a session is due once it has waited its cache's lifetime less the
        margin, and not once that lifetime is over: a lapsed cache is built
        again by the step's own next call, which costs no more. the margin
        is a fifth of a short lifetime, so a five-minute cache is warmed
        after four minutes. a session whose lifetime is not known is never
        due."""
        span = kept.get("lifetime")
        if not span:
            return False
        idle = now - kept.get("at", now)
        return kept.get("warmed", 0) < self.most \
            and span - margin(span) <= idle < span

    def tick(self, now=None):
        from agentweft.providers.base import carry_of

        now = time.time() if now is None else now
        run = self.run
        with run.lock:
            waiting = [(step, dict(kept)) for step, kept in run.sessions.items()
                       if step not in run.busy and self.due(kept, now)]
        for step, kept in waiting:
            if self.stopped.is_set() or run.budget.ahead(1):
                return
            used = run.provider_for(step)
            carry = carry_of(kept)
            carry["cache"] = CACHE[kept["lifetime"] > SHORT]
            try:
                reply = used.warm(carry, timeout=TIMEOUT, stop=self.stopped)
            except Exception as e:
                # an adapter someone installed: its session is let lapse, and
                # the thread goes on for the others
                print("the session of " + step + " is not kept warm: "
                      + type(e).__name__ + ": " + redact.redact(str(e)))
                reply = None
            if reply is not None:
                error = None if reply else kind_of(reply).__name__.lower()
                from agentweft.providers.connectors import label

                run.budget.charge("", reply, provider=label(used), error=error,
                                  model=used.asks_for())
            with run.lock:
                if reply is not None and hasattr(run, "warm_calls"):
                    run.warm_calls.setdefault(step, []).append(reply)
                held = run.sessions.get(step)
                if held is None or held["id"] != kept["id"]:
                    continue
                held["warmed"] = self.most if reply is None \
                    else held.get("warmed", 0) + 1
                if reply:
                    held["at"] = now

    def start(self):
        def loop():
            while not self.stopped.wait(EVERY):
                self.tick()

        STARTED.append(self)
        self.thread = threading.Thread(target=loop, name="keep-warm")
        self.thread.daemon = True
        self.thread.start()
        return self

    def stop(self):
        """end the warm call in flight, if any, and wait for its charge."""
        self.stopped.set()
        if self in STARTED:
            STARTED.remove(self)
        if self.thread is not None:
            self.thread.join(TIMEOUT)


def stop_all():
    while STARTED:
        STARTED.pop().stop()


def taken(run, step):
    """-> the warm calls made for `step` since it last took them, each one
    once, so the step's next line carries what keeping it warm cost."""
    with run.lock:
        return (getattr(run, "warm_calls", None) or {}).pop(step, [])


def leftover(run, trail):
    """a line `warm` for each step whose session was warmed and that was not
    asked again, so the run's spend is the sum of its lines."""
    from . import trace

    for step in sorted(getattr(run, "warm_calls", None) or {}):
        went = trace.Attempt()
        went.replies = taken(run, step)
        went.seconds = 0.0
        entry = trail.open(step, [went], run.provider_for(step), None)
        trail.close(entry, trace.WARM, why="its session was kept warm and it was"
                    " not asked again", planned=False)
