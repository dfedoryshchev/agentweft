"""what a run did, one json line per step it ran.

`runs/<run id>/steps.jsonl` gets a line every time a step is run - a redo's
second pass is a second line - and it is written whatever happened next: the
run went on, sent the work back, parked, stopped or crashed. what the pass
produced is kept beside it as `steps/<seq>-<step>.md` and the line names that
file, so a redo no longer writes over the review that asked for it.

a line is the same shape every time and in the same key order, so two runs
of the same flow differ only in the time, the ids and the seconds. a gate's
entry carries `tests` only when that gate ran tests one by one. `handoff`
is the step's HANDOFF block as `runner/handoff.py` parsed it, with each
VERIFIED claim marked against the step's transcript; null only on a line
closed before the step answered. `budget` is the pass against the run's
budget plan (spent, planned, buffer, risk), null when there is no plan and
on the retro's line, which the plan never held.
every line ends on `chain`, which ties it to the line before it
(`runner/chain.py`).

each gate a step ran is a line of its own in `gates.jsonl`: the step's seq,
the step, the gate, whether it passed and its seconds. a step's seconds are
its model's time only, so the gates' seconds sit beside them.
"""
import datetime
import json
import time
from decimal import Decimal

from agentweft.guardrails import redact, testlog
from agentweft.providers import served as served_kinds

from . import chain, considered, events, stops
from .task import FILE as TASK

FILE = "steps.jsonl"
GATES = "gates.jsonl"
FOLDER = "steps"
# the outcome of a line holding only the warm calls a step was kept warm
# with (`warm.py`), when no later go of it took them; it is not a pass
WARM = "warm"
# the outcome of a reviewer's line that let the work through and named a
# wrong implementation the tests would pass: the case goes to the test writer
ROUTED = "routed"


class Attempt(object):
    """one go at a step, from the moment it was asked until it answered.

    `replies` is every reply it took, failed goes included, because each of
    them was paid for. `retries` stays None until there is an answer: a step
    that crashed went some number of times, and nothing here knows how many.
    """

    __slots__ = ("task", "began", "started", "seconds", "cached", "replies",
                 "retries", "effort", "verbosity", "continued", "lapsed",
                 "advice", "facts", "docs", "folded", "fold_why", "coverage",
                 "by_name", "considered")

    def __init__(self, task=None):
        self.task = task
        self.effort = None
        # what it considered of the project's facts (`considered.of`): its
        # line, a fault said in words, or None for nothing to record
        self.considered = None
        # the ids of the project's facts this go was handed in its brief
        self.facts = None
        # the tickets among them the planner was handed only because a spec
        # names their file
        self.by_name = None
        # the project's docs this go was handed in its brief, by path
        self.docs = None
        # the tickets its `fold:` line took in, and the why of a `none`
        self.folded = None
        self.fold_why = ""
        # the test coverage it named as missing, for the step that writes
        # the tests
        self.coverage = None
        self.verbosity = None
        # the session this go carried on, None for one started fresh
        self.continued = None
        # seconds that session had waited, when that was past its cache's
        # lifetime
        self.lapsed = None
        # what its next go should do with the session it kept (`warm.advice`)
        self.advice = None
        self.began = datetime.datetime.now()
        # not the wall clock: the laps and the gates' spans are measured
        # against this, and a clock set back mid-run would put them below zero
        self.started = time.monotonic()
        self.seconds = None
        self.cached = False
        self.replies = []
        self.retries = None

    def answered(self, answer):
        """-> the answer, untouched, once what came with it is noted."""
        self.seconds = round(time.monotonic() - self.started, 1)
        self.cached = bool(answer[1])
        self.replies = list(getattr(answer, "replies", ()))
        self.retries = dict(getattr(answer, "retries", None) or {})
        return answer

    def took(self):
        if self.seconds is not None:
            return self.seconds
        return round(time.monotonic() - self.started, 1)


def tokens(attempts):
    """counted only when every reply was counted by whoever answered it. a sum
    with one estimate in it would read as a count."""
    replies = [r for a in attempts for r in a.replies]
    if not replies or any(r.usage is None for r in replies):
        return {"counted": False}
    return {"counted": True,
            "input": sum(r.usage.input_tokens for r in replies),
            "output": sum(r.usage.output_tokens for r in replies),
            "cache_read": sum(r.usage.cache_read_input_tokens for r in replies),
            "cache_creation": sum(r.usage.cache_creation_input_tokens
                                  for r in replies)}


def stated(r):
    c = r.cost
    return isinstance(c, (int, float)) and not isinstance(c, bool)


def one_go(table, r, model):
    """-> Priced for a go the provider never answered for."""
    from agentweft.guardrails import prices
    from agentweft.guardrails.budget import span_of

    if r.usage is not None:
        return prices.of_reply(table, r, asked=model)
    return table.estimate(r.model or model, r.guess or 0, 0,
                          getattr(r, "endpoint", None), span_of(r))


def or_answered(replies, model):
    """-> `model`, or when the call asked none by name, the model the last
    go of the same call (one attempt's replies, never a fanned step's other
    tasks) that said one says answered: the price a go that never answered
    is estimated at."""
    if model:
        return model
    said = [r.model for r in replies if getattr(r, "model", None)]
    return said[-1] if said else None


def cost(attempts, model=None):
    """USD as the providers stated it, None when any of them did not say.

    a go that never answered has no stated figure, and is priced from its
    transcript or its estimate instead: it was paid for all the same.
    `cost_from` says which figures the sum holds.
    """
    from agentweft.guardrails import prices

    if attempts and all(a.cached for a in attempts):
        return 0
    replies = [r for a in attempts if not a.cached for r in a.replies]
    if not replies:
        return None
    total = sum(r.cost for r in replies if stated(r))
    rest = [r for r in replies if not stated(r)]
    if any(getattr(r, "metered", None) is None for r in rest):
        return None
    if rest:
        table = prices.load()
        filled = prices.Priced(Decimal(0))
        for a in attempts:
            if a.cached:
                continue
            asked = or_answered(a.replies, model)
            for r in a.replies:
                if not stated(r):
                    filled = filled + one_go(table, r, asked)
        if filled.usd is None:
            return None
        total = total + float(filled.usd)
    return round(total, 6)


def cost_from(attempts):
    """-> how many goes each figure in `cost` came from, None when every go
    stated its own or nothing was asked."""
    out = {}
    for a in attempts:
        if a.cached:
            continue
        for r in a.replies:
            if stated(r):
                kind = "provider"
            else:
                kind = getattr(r, "metered", None) or "unreported"
            out[kind] = out.get(kind, 0) + 1
    if not out or list(out) == ["provider"]:
        return None
    return out


def cost_parts(attempts, model=None):
    """-> `cost` split by where each figure came from, the keys of
    `cost_from`; None when `cost_from` is, or `cost` is."""
    from agentweft.guardrails import prices

    came = cost_from(attempts)
    if came is None or cost(attempts, model) is None:
        return None
    table = None
    out = {}
    for a in attempts:
        if a.cached:
            continue
        asked = or_answered(a.replies, model)
        for r in a.replies:
            if stated(r):
                kind, usd = "provider", Decimal(str(r.cost))
            else:
                table = table or prices.load()
                kind, usd = r.metered, one_go(table, r, asked).usd
            out[kind] = out.get(kind, Decimal(0)) + usd
    return dict((k, round(float(v), 6)) for k, v in out.items())


def priced(attempts, model=None):
    """USD by the price table, None when any reply was not counted or could
    not be priced. `model` is the id asked for, for a reply that names none."""
    from agentweft.guardrails import prices

    if attempts and all(a.cached for a in attempts):
        return 0
    replies = [r for a in attempts if not a.cached for r in a.replies]
    if not replies or any(r.usage is None for r in replies):
        return None
    table = prices.load()
    total = prices.Priced(Decimal(0))
    for r in replies:
        total = total + prices.of_reply(table, r, asked=model)
    return prices.stored(total.usd)


def retries(attempts):
    out = {}
    for a in attempts:
        if a.retries is None:
            return None
        for cause, n in a.retries.items():
            out[cause] = out.get(cause, 0) + n
    return out


def killed(attempts):
    """the processes a step left running that were ended with it. None when no
    reply said, which a step that started no process never does."""
    said = [getattr(r, "killed", None) for a in attempts for r in a.replies]
    said = [n for n in said if n is not None]
    return sum(said) if said else None


def last(attempt, what):
    said = [getattr(r, what) for r in attempt.replies if getattr(r, what)]
    return said[-1] if said else None


def written_again(attempts):
    """-> {"tokens", "usd"} the goes wrote to the prompt cache that their
    session had read before, at the write price (None when the table does not
    price them all), and under FIRST the part the token cap leaves out, when
    there is any (`budget.again_first`); None when there were none or no go
    could tell."""
    from agentweft.guardrails import prices
    from agentweft.guardrails.budget import again_first
    from agentweft.providers.base import Usage

    found = [(r, one) for a in attempts for r in a.replies
             for one in getattr(r, "again", None) or ()]
    if not found:
        return None
    table = prices.load()
    paid = prices.Priced(Decimal(0))
    for r, (model, usage, tokens) in found:
        paid = paid + table.written(model or r.model, Usage(usage), tokens,
                                    getattr(r, "endpoint", None))
    out = {"tokens": sum(one[2] for _, one in found),
           "usd": prices.stored(paid.usd)}
    first = sum(again_first(r) for a in attempts for r in a.replies)
    return dict(out, **{FIRST: first}) if first else out


AGAIN = "written again: "
FIRST = "first"


def tokens_again(line, part="tokens"):
    """-> the tokens of a line's `written_again`, or of its FIRST `part`, 0
    for a line that has none in the shape `written_again` writes."""
    said = line.get("written_again") if isinstance(line, dict) else None
    n = said.get(part) if isinstance(said, dict) else None
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 \
        else 0


def again_of(line):
    """-> (USD, unpriced tokens) of a line's `written_again`, (0, 0) for a
    line that has none."""
    tokens = tokens_again(line)
    usd = line["written_again"].get("usd") if tokens else 0
    if usd is None:
        return Decimal(0), tokens
    if isinstance(usd, bool) or not isinstance(usd, (int, float)):
        return Decimal(0), 0
    return Decimal(str(usd)), 0


def again_said(lines):
    """-> "written again: $x" over step lines, "" when none wrote any."""
    from agentweft.guardrails import prices

    found = [again_of(line) for line in lines]
    usd, bare = sum(f[0] for f in found), sum(f[1] for f in found)
    parts = ([prices.money(usd)] if usd else []) + (
        [str(bare) + " tokens unpriced"] if bare else [])
    return AGAIN + " + ".join(parts) if parts else ""


def turns(attempts):
    """-> the turns the provider says every reply took, summed; None unless
    each one said."""
    said = [getattr(r, "turns", None) for a in attempts for r in a.replies]
    if not said or any(t is None for t in said):
        return None
    return sum(said)


def thinking(attempts):
    """-> the thinking tokens every reply says it spent, summed; None unless
    each one said."""
    said = [r.usage.reasoning_output_tokens if r.usage is not None else None
            for a in attempts for r in a.replies]
    if not said or any(t is None for t in said):
        return None
    return sum(said)


def seconds(attempts):
    if not attempts:
        return 0.0
    start = min(a.started for a in attempts)
    return round(max(a.started + a.took() for a in attempts) - start, 1)


def facts(attempts, model=None):
    return {"tokens": tokens(attempts), "cost": cost(attempts, model),
            "priced": priced(attempts, model),
            "cost_from": cost_from(attempts),
            "cost_parts": cost_parts(attempts, model),
            "seconds": seconds(attempts),
            "cached": bool(attempts) and all(a.cached for a in attempts),
            "retries": retries(attempts),
            "background_killed": killed(attempts),
            "turns": turns(attempts), "thinking": thinking(attempts)}


def last_seq(folder):
    """-> the highest seq written into folder's steps.jsonl, 0 when none."""
    path = folder / FILE
    if not path.exists():
        return 0
    seen = [0]
    for text in path.read_bytes().decode("utf-8", "replace").split("\n"):
        try:
            seen.append(int(json.loads(text)["seq"]))
        except (ValueError, KeyError, TypeError):
            # a line cut short by the process dying under it
            continue
    return max(seen)


def appended(path, data):
    """`data`, bytes, put at the end of `path` whole or not at all: a part a
    full disk took would run into the line written after it."""
    data = redact.kept(data, path.name)
    with open(path, "ab", buffering=0) as f:
        end = f.seek(0, 2)
        try:
            while data:
                data = data[f.write(data):]
        except OSError:
            f.truncate(end)
            raise


class Entry(object):
    """a line that has a number and a file but not yet an outcome."""

    __slots__ = ("cap_pass", "seq", "step", "attempts", "provider",
                 "came_from", "file", "fanned", "gates", "ungated", "handoff",
                 "written", "took",
                 "proved", "changed", "decided", "police", "facts",
                 "conformance", "past_end", "case", "held", "went_on",
                 "kind", "calls", "consulted", "waits", "parks", "takeover",
                 "spec_doubts", "would_let", "struck", "found", "park", "route",
                 "touched", "ruled")

    def __init__(self, seq, step, attempts, provider, came_from, file, fanned):
        self.written = None
        # the lead's go at a redo past the cap (`asking.lead_pass`)
        self.cap_pass = None
        self.seq = seq
        self.step = step
        self.attempts = sorted(attempts, key=lambda a: a.task or 0)
        self.provider = provider
        self.came_from = came_from
        self.file = file
        self.fanned = fanned
        self.gates = []
        self.ungated = None
        self.handoff = None
        self.took = None
        # what the record says of the pass, for `won`: the run's red proof
        # was written by it, the place differs from before it ran (None when
        # not read), a lead decision of it is on record
        self.proved = False
        self.changed = None
        self.decided = False
        self.police = None
        # on the retro's pass only: what the runner did with its FACTS block
        self.facts = None
        # what each fact's check said after this pass changed its scope
        self.conformance = None
        self.past_end = None
        self.found = None
        self.touched = None
        # how the lead ruled on what was found, put to it after this pass
        # (`asking.rule_found`)
        self.ruled = None
        # on the line of a step a park stopped at: what held it
        # (`stops.park_by`)
        self.park = None
        # the step's entry of the run's table (`selection.keyed`): its tier
        # and where each choice came from
        self.route = None
        # on the test writer's pass only: the case a reviewer named, as held
        # to the code (`wouldpass.held`)
        self.case = None
        # what the runner held back of a pass another model answered, under
        # `on_fallback: park`
        self.held = None
        # the question a pass asked that the run went on past, its work done
        # with every gate green, for the person to answer
        self.went_on = None
        # on a park only: what parked it, ASKED or HELD, for `won`
        self.kind = None
        # 0 on a line that ran no model (the runner's own), None otherwise
        self.calls = None
        self.waits = False
        # on a consult's line only: what the runner did with its answer
        self.consulted = None
        # the flow says `on_fallback: park` (`Trail.parks`)
        self.parks = False
        # on a step stopped for a route cause: what a move to a connector
        # standing by would do (`selection.at_step`)
        self.takeover = None
        # the DOUBTS items of the pass citing a spec line (`asking.spec_doubts`)
        self.spec_doubts = None
        # on a redo parked at the cap: the lead's let-through, observed only
        # ({by, why}, `asking.cap_pass`)
        self.would_let = None
        # on a reviewer's redo: the fixes the runner handed in that it
        # names, struck (`gating.struck_of`)
        self.struck = None


class Trail(object):
    """the steps.jsonl of one run folder, and the per-pass step files.

    `after` is where the numbering carries on from: a resumed run counts on
    from the run it picked up, so the two files read as one sequence.
    """

    def __init__(self, folder, after=0, plan=None):
        self.folder = folder
        self.plan = plan
        self.seq = max(after, last_seq(folder))
        self.unclosed = []
        self.closed = []
        self.held = []
        self.gate_seconds = 0.0
        self.gated = []
        self.task_file = TASK if (folder / TASK).is_file() else None
        # whether the flow parks on another model answering: what a served
        # pair of a kind the park does not take yet would have done
        self.parks = False
        # each step's entry of the run's table, for its line (`keyed`)
        self.routes = {}
        # whether a fault in the record of the facts considered was said
        self.unconsidered = False
        self.lines = chain.raw(folder)
        chain.kept(folder)

    def head(self):
        """-> {"lines": n, "head": hash of the newest line} of the chain."""
        return chain.head(self.lines)

    def open(self, step, attempts, provider, came_from, output=None,
             fanned=False, calls=None):
        """`calls` is 0 for a line that runs no model: its line says so, and
        the spend and the token cap read it as nothing spent."""
        self.seq = self.seq + 1
        kept = None
        if output is not None:
            name = step if step.endswith(".md") else step + ".md"
            kept = FOLDER + "/" + "%03d" % self.seq + "-" + name
            path = self.folder / kept
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(redact.redact(output), encoding="utf-8")
        entry = Entry(self.seq, step, attempts, provider, came_from, kept,
                      fanned)
        entry.calls = calls
        entry.parks = self.parks
        entry.route = self.routes.get(step)
        if self.plan is not None:
            entry.took = self.plan.opened()
        self.unclosed.append(entry)
        return entry

    def close(self, entry, outcome, why=None, to=None, cause=None,
              planned=True, waits=False):
        """write entry's line, after the line of every entry opened before it
        that is still open: the lead's pass closes inside the pass of the
        step that asked it, and the file keeps the order the steps ran in.
        a pass that is not `planned` is kept off the budget plan. `waits` is
        a reviewer's line routed to the test writer, held until the line that
        holds its case (`flush`)."""
        self.folder.mkdir(parents=True, exist_ok=True)
        if entry in self.unclosed:
            self.unclosed.remove(entry)
        entry.written = line(entry, outcome, why, to, cause, self.task_file,
                             self.folder)
        if self.plan is not None and planned:
            entry.written["budget"] = self.plan.closed(entry.step, outcome,
                                                       entry.took)
        if entry.police is not None:
            entry.written["police"] = entry.police
        if entry.facts is not None:
            entry.written["facts"] = entry.facts
        if entry.conformance:
            entry.written["conformance"] = entry.conformance
        if entry.changed is not None:
            entry.written["changed"] = bool(entry.changed)
        if entry.past_end:
            entry.written["past_end"] = entry.past_end
        if entry.found:
            entry.written["found"] = entry.found
        if entry.touched:
            entry.written["touched"] = entry.touched
        if entry.ruled:
            entry.written["found_ruled"] = entry.ruled
        if entry.park:
            entry.written[stops.PARK] = entry.park
        if entry.went_on:
            entry.written["went_on"] = entry.went_on
        if entry.cap_pass:
            entry.written["cap_pass"] = True
        if entry.takeover:
            entry.written["takeover"] = entry.takeover
        if entry.spec_doubts:
            entry.written["spec_doubts"] = entry.spec_doubts
        if entry.would_let:
            entry.written["would_let"] = entry.would_let
        if entry.struck:
            entry.written["struck"] = entry.struck
        if entry.written.get("fallback"):
            print(switched_said(entry.step, entry.written["fallback"]))
        for e in entry.written.get("served") or ():
            if e.get("kind") != served_kinds.FELL or \
                    not entry.written.get("fallback"):
                print(served_said(entry.step, e))
        entry.waits = waits
        won = (entry.written.get("case") or {}).get("won") \
            if isinstance(entry.written.get("case"), dict) else None
        for waiting, _ in self.held:
            if waiting.waits and isinstance(entry.case, dict) \
                    and entry.case.get("seq") == waiting.seq:
                if won:
                    waiting.written["won"] = won
                waiting.waits = False
        self.held.append((entry, outcome))
        self.flush()
        self.consider(entry)

    def consider(self, entry):
        """write what each go of `entry` considered of the project's facts
        (`considered.FILE`), for a person. whatever goes wrong is said once a
        leg and ends nothing."""
        found = [a for a in entry.attempts if getattr(a, "considered", None)]
        fault = next((a.considered for a in found
                      if isinstance(a.considered, str)), "")
        try:
            data = "".join(considered.text(
                entry.seq, entry.step, a.task, sessions([a]), a.considered)
                for a in found if not isinstance(a.considered, str))
            if data:
                appended(self.folder / considered.FILE, data.encode("utf-8"))
        except Exception as e:
            fault = type(e).__name__ + ": " + str(e)
        if fault and not self.unconsidered:
            self.unconsidered = True
            print("facts: what a step considered is not on record: " + fault)

    def flush(self, every=False):
        """write each held line no open entry and no waiting line comes
        before. a reviewer's `routed` line waits for the test writer's line
        that holds its case, which says what it won (`routed`); `every`
        writes the waiting ones too, as they are, for a run that ends before
        that line."""
        if every:
            for waiting, _ in self.held:
                waiting.waits = False
        stops_at = [e.seq for e in self.unclosed] + [
            h[0].seq for h in self.held if h[0].waits]
        first = min(stops_at) if stops_at else None
        ready = sorted((h for h in self.held
                        if first is None or h[0].seq < first),
                       key=lambda h: h[0].seq)
        for done, said in ready:
            done.written[chain.FIELD] = {
                "prev": chain.head(self.lines)["head"],
                "files": chain.kept(self.folder)}
            text = redact.kept_text(json.dumps(redact.redacted(
                done.written), ensure_ascii=False), FILE)
            self.held = [h for h in self.held if h[0] is not done]
            try:
                appended(self.folder / FILE, (text + "\n").encode("utf-8"))
            except OSError:
                # a line the disk had no room for goes with the next one, and
                # the chain counts only what is in the file
                self.held.append((done, said))
                raise
            self.closed.append((done, said))
            self.lines.append(text)
            events.line_written(self.folder, len(self.lines), text,
                                done.written)
        for done, _ in ready:
            for g in done.gates:
                self.timed(g.gate, done.step, g.seconds, g.ok, done.seq,
                           issue_of(g), getattr(g, "began", None),
                           getattr(g, "would", ()))

    def timed(self, gate, step, seconds, ok, seq=None, issue="", began=None,
              would=()):
        """write one gate's seconds to gates.jsonl, and what it could not do
        when there was something. a gate the runner did not time and that
        says no issue has no line. `began` is when it started, None when
        nothing said: it is then taken to have ended now. `would` is what
        the gate observed would stop the run (`Result.would`), with `kinds`
        beside it when its lines carry one (`undone.Moved`)."""
        if seconds is None and not issue and not would:
            return
        if seconds is not None:
            self.gate_seconds = self.gate_seconds + seconds
            began = time.monotonic() - seconds if began is None else began
            self.gated.append((began, began + seconds))
        line = {"seq": seq, "step": step, "gate": gate, "ok": bool(ok),
                "seconds": seconds}
        if issue:
            line["issue"] = issue
        if would:
            line["would"] = [testlog.hidden(w) for w in would]
            kinds = [w.kind for w in would if hasattr(w, "kind")]
            if kinds:
                line["kinds"] = kinds
        self.folder.mkdir(parents=True, exist_ok=True)
        with open(self.folder / GATES, "a", encoding="utf-8") as f:
            f.write(redact.kept_text(json.dumps(redact.redacted(line)), GATES)
                    + "\n")
        events.gate_written(self.folder, line)

    def busy(self):
        """-> (start, end) of every go of a pass this trail closed and of
        every gate it timed: the seconds the wall puts under steps and
        gates, the rest being the runner's own."""
        out = list(self.gated)
        for entry, outcome in self.closed:
            if outcome == WARM:
                continue
            out.extend((a.started, a.started + a.took())
                       for a in entry.attempts)
        return out

    def opened(self):
        """-> every entry this trail opened, closed, held or still open, in
        seq order."""
        every = [e for e, _ in self.closed] + [e for e, _ in self.held] \
            + list(self.unclosed)
        return sorted(dict((id(e), e) for e in every).values(),
                      key=lambda e: e.seq)

    def still_open(self):
        """-> the entry opened and not yet given an outcome, or None."""
        return self.unclosed[-1] if self.unclosed else None


def issue_of(g):
    from agentweft.guardrails.gates.base import issue_of as said

    return said(g)


def gate_line(g):
    out = {"gate": g.gate, "ok": bool(g.ok), "detail": g.detail}
    if g.unproven:
        out["unproven"] = list(g.unproven)
    if getattr(g, "tests", None) is not None:
        # a later leg finds a test by its id, so the id is kept as it is
        out["tests"] = [dict((k, v if k == "test" else testlog.hidden(v))
                             for k, v in t.items()) for t in g.tests]
    if getattr(g, "ids", None):
        out["ids"] = list(g.ids)
    if getattr(g, "reads", None):
        out["reads"] = dict(g.reads)
    if getattr(g, "skipped", False):
        out["skipped"] = True
    if getattr(g, "broke", False):
        out["broke"] = True
    if getattr(g, "ran", True) is False:
        out["ran"] = False
    if getattr(g, "would", ()):
        out["would"] = [testlog.hidden(w) for w in g.would]
    said = issue_of(g)
    if said:
        out["issue"] = said
    if not out["ok"] and not out.get("broke") and not out.get("skipped"):
        out["prevented"] = g.detail or g.gate
    return out


def sessions(attempts):
    return {r.session for a in attempts for r in a.replies
            if getattr(r, "session", None)}


FALLBACK = "model_refusal_fallback"


def transcript(session):
    """-> every record of `session`'s transcript, None when there is none
    to read."""
    from agentweft.runner import handoff

    return handoff.records(session)


def effort_used(attempts):
    """-> the level the step's sessions ran at, as the newest model turn of
    each transcript names it; None when no transcript names one."""
    used = set()
    for s in sessions(attempts):
        turns = [d.get("effort") for d in transcript(s) or ()
                 if d.get("type") == "assistant"
                 and isinstance(d.get("effort"), str) and d.get("effort")]
        if turns:
            used.add(turns[-1])
    return ", ".join(sorted(used)) or None


def fallback(attempts):
    """-> {"asked", "answered_by", "kind"} for the first model a session of
    the step had answer in place of the one it asked: kind
    `provider-fallback` when the session records the provider's fallback
    (the first such session wins), `route` when nothing records why; None for
    a step answered by the model it asked, or with no transcript to tell.
    only the first kind is what `on_fallback: park` holds."""
    route = None
    for s in sorted(sessions(attempts)):
        records = transcript(s)
        if records is None:
            continue
        fell = switched = None
        for data in records:
            if data.get("type") == "system" and data.get("subtype") == FALLBACK:
                fell = True
            message = data.get("message")
            asked = data.get("requestedModel")
            if switched is None and data.get("type") == "assistant" \
                    and isinstance(message, dict) and asked \
                    and message.get("model") and message["model"] != asked:
                switched = {"asked": asked, "answered_by": message["model"]}
        if fell and switched:
            return dict(switched, kind=served_kinds.FELL)
        if switched and route is None and not served_kinds.same(
                switched["asked"], switched["answered_by"]):
            route = dict(switched, kind=served_kinds.ROUTE)
    return route


def fell_back(fell):
    """whether `fallback`'s answer is the provider's own switch."""
    return bool(fell) and fell.get("kind") == served_kinds.FELL


def served_of(p, attempts):
    """-> each pair the step's adapter judged another model than asked
    (`Provider.served`), read from each call's transcript where it has one,
    in the order they came; [] when every answer was the model asked; None
    when the adapter judged no call (it names no answering model)."""
    said = getattr(p, "served", None)
    if said is None:
        return None
    out, read = [], False
    for a in attempts:
        for r in a.replies:
            session = getattr(r, "session", None)
            records = transcript(session) if session else None
            try:
                judged = said(r, records)
            except (AttributeError, TypeError, ValueError):
                judged = None
            read = read or judged is not None
            for e in served_kinds.mismatched(judged):
                e = {"asked": e.get("asked"), "answered_by":
                     e.get("answered_by"), "kind": e.get("kind")}
                if e not in out:
                    out.append(e)
    return out if read else None


SWITCHED = ": the provider switched models; its output is that model's"
ROUTE_SWAPPED = (": nothing records the provider switching, so the route swapped the"
          " model; its output is that model's")
WOULD_PARK = " (on_fallback: park would hold it; observing)"


def switched_said(where, fell):
    """-> the line that says another model answered `where`."""
    return (where + " was answered by " + str(fell.get("answered_by"))
            + ", not " + str(fell.get("asked")) + SWITCHED)


def served_said(where, e):
    """-> the line that says a model other than the one asked answered
    `where`, by the kind of the pair (`served_of`)."""
    if e.get("kind") == served_kinds.FELL:
        said = switched_said(where, e)
    elif e.get("kind") == served_kinds.UNASKED:
        said = (where + " was also answered by " + str(e.get("answered_by"))
                + ", which it did not ask for and its route does not map")
    else:
        said = (where + " was answered by " + str(e.get("answered_by"))
                + ", not " + str(e.get("asked")) + ROUTE_SWAPPED)
    return said + (WOULD_PARK if e.get("would_park") else "")


def unchecked(p):
    """-> why the hook's count on this step cannot be read, "" when it can
    (`CliProvider.hook_unchecked`)."""
    said = getattr(p, "hook_unchecked", None)
    return said() if said is not None else ""


def shell_writes_denied(p, attempts, folder):
    """-> how many shell writes the cli refused this step, None when it was
    not handed the check or no session says which refusals were its own."""
    from agentweft.guardrails import shellwrite

    if unchecked(p):
        return None
    granted = p.granted()
    refuses = getattr(p, "refuses_shell_writes", None)
    if (granted or {}).get("shell_writes") != "refused" and not (
            granted is None and refuses is not None and refuses()):
        return None
    seen = sessions(attempts)
    if folder is None or not seen:
        return None
    return shellwrite.denied(folder, seen)


def shell_reads_seen(attempts, folder):
    """-> {"observed", "refused", "unparsed": counts} of this step's shell
    reads of the place's files, from the run folder's shell-reads file;
    None when there are none or no session says which are its own."""
    from agentweft.guardrails import shellwrite

    seen = sessions(attempts)
    if folder is None or not seen:
        return None
    lines = shellwrite.read_refusals(folder, seen)
    if not lines:
        return None
    return {"observed": sum(1 for l in lines if l.get("observed")),
            "refused": sum(1 for l in lines if l.get("observed") is False),
            "unparsed": sum(1 for l in lines
                            if l.get("unparsed") or l.get("unread"))}


def facts_unhanded(attempts, folder):
    """-> the on-read hook's count of this step's facts by how they were or
    were not handed (`factsread.causes`), only the causes that hold any;
    None when none does."""
    from agentweft.guardrails import factsread

    seen = sessions(attempts)
    if folder is None or not seen:
        return None
    said = factsread.causes(folder, seen)
    out = dict((k, v) for k, v in said.items() if v)
    return out or None


def fenced_why(attempts, folder, why):
    """-> the step's why with the writes the hook refused outside the place
    said on it, `why` itself when there were none."""
    from agentweft.guardrails import shellwrite

    seen = sessions(attempts)
    if folder is None or not seen:
        return why
    paths = shellwrite.refused_outside(folder, seen)
    if not paths:
        return why
    said = shellwrite.outside_said(paths)
    return said if not why else why + "; " + said


def shell_trap_recoveries(attempts):
    """-> the model's messages naming a shell trap it walked into, summed over
    the step's sessions; None when no transcript could be read. a session
    carried on is a copy of the one before it, whose messages are not this
    go's."""
    from agentweft.guardrails import shellwrite

    found = []
    for a in attempts:
        before = shellwrite.recovered(a.continued) if a.continued else None
        for s in sorted(sessions([a])):
            n = shellwrite.recovered(s)
            if n is not None:
                found.append(max(0, n - (before or 0)))
    return sum(found) if found else None


WON = ("caught", "caught-test-gap", "stopped", "delivered", "built-then-asked",
       "proved", "decided", "found", "ruling", "maintained", "held",
       "gate-checked", "said-checked", "checked", "evidence", "cite", "none")
# what the record shows a pass bought in clarity rather than in a defect, a
# stop or a proof: a gate that could have refused ran green on it, or an
# executing gate passed it and it found nothing. `checked` is the label of a
# line written before the two kinds of check were told apart
CLARITY = ("held", "gate-checked", "checked")
SAID = "said-checked"
# the gates that run the suite or the project's own check on a tree they
# could refuse
HOLDS = ("start-tests", "command", "project")

# what parked a run, as the runner knows it when it parks: a question it
# sent to the person (ASKED), or a check of its own that held the step
# (HELD: a fence, a gate's ruling, a preflight, the redo cap, a fallback)
ASKED, HELD = "asked", "held"


def won(outcome, cause=None, gates=(), to=None, proved=False, changed=None,
        decided=False, kind=None, block=None, facts=None, checks=0, said=0):
    """-> what a pass bought, one of WON, from its line and what the record
    says of it, never from what a gate or the model wrote.

    caught: a gate failed on the step's work, or the step sent the work
    back. a gate that broke (it could not run) caught nothing. proved: the
    run's red proof was written by this pass. a stop the step made is
    stopped when the place is as the step found it, and delivered when the
    step's work is in it. a park is that stop only by its `kind`: HELD is,
    ASKED (a question sent to the person, the place as the step found it) is
    ruling, the cost of asking, neither a stop that caught something nor
    spend that bought nothing; a park of no kind, or one not known, bought
    nothing. a pass that went on is delivered too when its work
    is in the place and a gate that ran, and did not break, passed it having
    done its job: a pass from a gate that could not (a replay with no start,
    say) checked nothing. decided: the lead's decision is on record. a stop
    for the budget, an outage, a crash or no answer bought nothing; a redo
    that only switched the cause step on was the runner's choice, not a
    defect the step found. a reviewer's `routed` line bought nothing yet: its
    case is held to the code on the test writer's line (`case`), and the
    reviewer caught something only when that case failed there, and a test
    gap (`caught-test-gap`) when it passed there and the test writer's
    red-test gate showed it red on the start commit (`routed`). the
    reviewer's own line is written once that line is (`Trail.flush`), with
    what the case won; `summary.passes_of` reads an older line's off the
    test writer's.

    built-then-asked: a pass that changed the place and then asked
    (`asked`): it runs again with the answer, so a gate that passed it held
    no work the run went on with.

    past those, what the rest of the record shows: found, the pass's
    handoff `block` names an adjacent defect or asks a question nothing
    settles; maintained, the retro wrote or refused facts or tickets
    (`facts`, what the runner did with its FACTS block); held, a gate of
    HOLDS ran green on it; gate-checked, of its `checks` checks (`checked`)
    at least one was an executing gate that passed, and it found nothing;
    said-checked, its only checks were the `said` VERIFIED lines of its own
    handoff its transcript backed, so nothing but its own word checked it.
    none is a pass the record shows no effect of. the runner's acceptance
    call reads its count: every requested item met is held, one not met is
    found; a count not made, and one with an item no check could show, is
    none, its why on the line.
    """
    from . import acceptance
    from .investigate import STEP
    from .stops import (CONFLICT, DECLINED, NO_CHANGE, NONE_AGAIN, OFF_TASK,
                        PARKED, REFUSED)

    failed = [g for g in gates or () if not g.get("ok")]
    if any(not g.get("broke") for g in failed):
        return "caught"
    if outcome == "gate failed" and not failed:
        return "caught"
    if outcome == "redo" and to and to != STEP:
        return "caught"
    if cause == OFF_TASK:
        return "stopped"
    if proved:
        return "proved"
    if cause == PARKED and kind == ASKED:
        return "delivered" if changed else "ruling"
    if cause == PARKED and kind != HELD:
        return "none"
    if cause in (CONFLICT, REFUSED, DECLINED, PARKED, NO_CHANGE, NONE_AGAIN):
        return "delivered" if changed else "stopped"
    counted = [g for g in gates or () if g.get("gate") == acceptance.GATE
               and not g.get("skipped")]
    if outcome == "ok" and counted:
        return "found" if counted[-1].get("would") else \
            "none" if counted[-1].get("issue") else "held"
    if decided:
        return "decided"
    if outcome == "asked" and changed:
        return "built-then-asked"
    if outcome == "ok" and changed and any(
            g.get("ok") and not g.get("skipped") and not g.get("broke")
            and not g.get("issue") for g in gates or ()):
        return "delivered"
    if outcome == "ok" and found_in(block):
        return "found"
    if isinstance(facts, dict) and any(
            facts.get(k) for k in ("written", "tickets", "refused", "changed",
                                   "pins")):
        return "maintained"
    if any(g.get("gate") in HOLDS and g.get("ok") and not g.get("skipped")
           and not g.get("broke") and not g.get("issue")
           for g in gates or ()):
        return "held"
    if checks > said:
        return "gate-checked"
    if checks:
        return SAID
    return "none"


def routed(case, gates=()):
    """-> what the reviewer's pass a test writer's `case` came from won, read
    off the test writer's line: caught when the case failed on the code,
    caught-test-gap when it passed there and the test writer's red-test gate
    showed it red on the start commit, None when the record shows neither, as
    for a case that is green there too, a pin."""
    if not isinstance(case, dict):
        return None
    if case.get("red"):
        return "caught"
    if case.get("red") is False and shown_on_start(gates)[0]:
        return "caught-test-gap"
    return None


def shown_on_start(gates):
    """-> (red, pin) of the red-test gates that passed in `gates`, the lines
    of a pass: whether one showed a test red on the start commit, and whether
    one took a test that is green there as a pin (`RedTestGate.pinned`), which
    shows no red. a gate that kept no `tests` ran nothing but reds."""
    ran = [g.get("tests") for g in gates or () if isinstance(g, dict)
           and g.get("gate") == "red-test" and g.get("ok")
           and not g.get("skipped") and not g.get("broke")
           and not g.get("issue")]
    return (any(not tests or any(t.get("before") == "red" for t in tests)
                for tests in ran),
            any(t.get("counts") == "pin" for tests in ran
                for t in tests or ()))


def found_in(block):
    """whether a handoff block names a defect beside the change, an ADJACENT
    item whose typed `fixed:` line reads yes or no (`summary.beside`), or
    asks a QUESTION its own SETTLED BY line says nothing settles. a defect
    with no `fixed:` line, or one that reads neither, and a question with no
    SETTLED BY line found nothing the record can show."""
    from .ruling import says_none
    from .summary import beside

    if not isinstance(block, dict):
        return False
    for item in block.get("adjacent") or ():
        if isinstance(item, str) and not says_none(item.split("\n")[0]) \
                and beside(item)["fixed"] is not None:
            return True
    for q in block.get("questions") or ():
        if isinstance(q, dict) and q.get("question") \
                and not says_none(q["question"]) \
                and q.get("settled") and says_none(q["settled"]):
            return True
    return False


RUNNER = "runner"
NO_TOKENS = {"counted": True, "input": 0, "output": 0, "cache_read": 0,
             "cache_creation": 0}


def no_call(line):
    """whether a steps.jsonl line ran no model (`calls: 0`), so it spent
    nothing and is no step of the spend."""
    return isinstance(line, dict) and line.get("calls") == 0


EXECUTES = ("command", "project", "start-tests", "red-test", "red-first",
            "conformance", "quote", "sibling-red", "already-broken")


def said_checked(block):
    """-> the VERIFIED lines of a pass's HANDOFF block its transcript backed,
    by any kind: the checks only its own word says it made."""
    verified = (block or {}).get("verified") if isinstance(block, dict) \
        else None
    return sum(1 for i in verified or ()
               if isinstance(i, dict) and i.get("backed") == "backed")


def checked(block, gates=()):
    """-> what a pass checked, whatever it won: the VERIFIED lines of its
    HANDOFF block its transcript backed (`said_checked`), and the gates of
    EXECUTES that ran on its work and passed. a failed gate prevented
    something and is not a check; a skipped or broken one, one that could
    not do its job (`issue`), and one that ran nothing (`ran: false`, a
    red-test taking the step's word, a quote gate given no quote) checked
    nothing."""
    return said_checked(block) + sum(1 for g in gates or ()
                        if g.get("gate") in EXECUTES and g.get("ok")
                        and g.get("ran") is not False
                        and not g.get("skipped") and not g.get("broke")
                        and not g.get("issue"))


def line(entry, outcome, why=None, to=None, cause=None, task_file=None,
         folder=None):
    attempts = entry.attempts
    first = attempts[0] if attempts else None
    p = entry.provider
    said = facts(attempts, p.asks_for())
    one = attempts[0] if len(attempts) == 1 and not entry.fanned else None
    tasks = None
    if entry.fanned:
        tasks = []
        for a in attempts:
            task = {"task": a.task}
            task.update(facts([a], p.asks_for()))
            for key in ("turns", "thinking"):
                if task[key] is None:
                    del task[key]
            task["session"] = last(a, "session")
            task["model_reported"] = last(a, "model")
            tasks.append(task)
    gates = [gate_line(g) for g in entry.gates]
    checks = checked(entry.handoff, gates)
    said_checks = said_checked(entry.handoff)
    effort = first.effort if first else None
    used = effort_used(attempts) if isinstance(effort, dict) else None
    if used:
        effort = dict(effort, used=used)
    out = {"seq": entry.seq,
           "time": (first.began if first else datetime.datetime.now())
           .isoformat(timespec="seconds"),
           "step": entry.step,
           "from": entry.came_from,
           "to": to,
           "provider": p.name,
           "connector": getattr(p, "connector", None),
           "auth": getattr(p, "auth", "inherit"),
           "command": p.command,
           "model": p.asks_for(),
           "model_reported": last(one, "model") if one else None,
           "model_choice": getattr(p, "choice", None),
           "effort": effort,
           "verbosity": first.verbosity if first else None,
           "grant": p.granted(),
           "tokens": said["tokens"],
           "cost": said["cost"],
           "priced": said["priced"],
           "cost_from": said["cost_from"],
           "cost_parts": said["cost_parts"],
           "budget": None,
           "session": last(one, "session") if one else None,
           "seconds": said["seconds"],
           "cached": said["cached"],
           "retries": said["retries"],
           "background_killed": said["background_killed"],
           "shell_writes_denied": shell_writes_denied(p, attempts, folder),
           "shell_trap_recoveries": shell_trap_recoveries(attempts),
           "gates": gates,
           "ungated": entry.ungated,
           "outcome": outcome,
           "won": entry.consulted or won(
               outcome, cause, gates, to, entry.proved, entry.changed,
               entry.decided, entry.kind, entry.handoff, entry.facts, checks,
               said_checks),
           "checked": checks,
           "checked_said": said_checks,
           "cause": cause,
           "why": fenced_why(attempts, folder, why),
           "file": entry.file,
           "task_file": task_file,
           "tasks": tasks,
           "handoff": entry.handoff}
    if getattr(p, "auth_method", None):
        out["auth_method"] = p.auth_method
    if getattr(p, "command_path", None):
        out["command_path"] = p.command_path
    if isinstance(entry.route, dict):
        out["tier"] = entry.route.get("tier")
        out["where_from"] = entry.route.get("where_from")
    if entry.calls == 0:
        out["calls"] = 0
        out["tokens"] = dict(NO_TOKENS)
        out["shell_writes_denied"] = None
    elif unchecked(p):
        out["shell_writes_unchecked"] = "not checked: " + unchecked(p)
    if said["turns"] is not None:
        out["turns"] = said["turns"]
    if said["thinking"] is not None:
        out["thinking"] = said["thinking"]
    ended = [r.ended for a in attempts for r in a.replies
             if getattr(r, "ended", None)]
    if ended:
        out["ended"] = ended[-1]
    from . import unknown

    if unknown.of(attempts):
        out["outcome_unknown"] = unknown.of(attempts)
    from .stops import OFF_TASK

    if cause == OFF_TASK and why:
        out["prevented"] = why
    went_on = [a.continued for a in attempts if a.continued]
    if went_on:
        out["continued"] = went_on[-1]
    lapsed = [a.lapsed for a in attempts if getattr(a, "lapsed", None)]
    if lapsed:
        out["lapsed"] = lapsed[-1]
    again = written_again(attempts)
    if again:
        out["written_again"] = again
    advised = [a.advice for a in attempts if getattr(a, "advice", None)]
    if advised:
        out["session_advice"] = advised[-1]
    handed = []
    for a in attempts:
        handed.extend(i for i in getattr(a, "facts", None) or []
                      if i not in handed)
    if handed:
        out["facts_attached"] = handed
    by_name = []
    for a in attempts:
        by_name.extend(i for i in getattr(a, "by_name", None) or []
                       if i not in by_name)
    if by_name:
        out["tickets_named"] = by_name
    for key, said in (("shell_reads", shell_reads_seen(attempts, folder)),
                      ("facts_unhanded", facts_unhanded(attempts, folder))):
        if said:
            out[key] = said
    docs = []
    for a in attempts:
        docs.extend(d for d in getattr(a, "docs", None) or [] if d not in docs)
    if docs:
        out["docs_handed"] = docs
    folds = [a for a in attempts if getattr(a, "folded", None) is not None]
    if folds:
        out["folded"] = list(folds[-1].folded)
        if folds[-1].fold_why:
            out["fold_why"] = folds[-1].fold_why
    named = [a.coverage for a in attempts if getattr(a, "coverage", None)]
    if named:
        out["coverage"] = [dict(n) for n in named[-1]]
    if entry.case:
        verdict = routed(entry.case, gates)
        out["case"] = dict(entry.case, won=verdict) if verdict \
            else entry.case
    raw = fallback(attempts)
    if fell_back(raw):
        fell = {"asked": raw["asked"], "answered_by": raw["answered_by"]}
        if entry.held:
            fell["held"] = entry.held
        out["fallback"] = fell
    said = served_of(p, attempts)
    if said is None:
        said = [raw] if raw and not fell_back(raw) else []
    if said:
        out["served"] = [dict(e, would_park=True) if entry.parks and
                         e.get("kind") in (served_kinds.ROUTE,
                                           served_kinds.UNASKED) else e
                         for e in said]
    return out
