"""what the runs spent, grouped per flow and per provider.

the journal has one money figure per run. the steps of a run, in its
`steps.jsonl`, say which provider each one went to, so the grouping is read
from there: a run that went to two providers is split between them.

a step its provider did not count has no tokens and no money on its line, and
is called that rather than added in as nothing. `reported` is only what the
providers said; a go priced from its transcript is `table-priced` and one
priced from its prompt `estimated`, each beside it, never inside it.
"""
import json
from decimal import Decimal

from agentweft.guardrails import prices
from agentweft.guardrails.budget import plural

from . import stops, trace

LAST = 20


class Group(object):
    __slots__ = ("runs", "steps", "counted", "input", "output", "cache_read",
                 "cache_creation", "usd", "unpriced", "reported", "unreported",
                 "table_priced", "estimated", "unsplit", "again")

    def __init__(self):
        self.runs = set()
        self.steps = self.counted = 0
        self.input = self.output = self.cache_read = self.cache_creation = 0
        self.usd = Decimal(0)
        self.reported = Decimal(0)
        self.table_priced = Decimal(0)
        self.estimated = Decimal(0)
        self.unsplit = Decimal(0)
        self.unpriced = self.unreported = 0
        # the lines that wrote context again (`trace.written_again`)
        self.again = []

    def add(self, run, step):
        self.runs.add(run)
        if step.get("cached") or trace.no_call(step):
            return
        self.steps += 1
        if step.get("written_again"):
            self.again.append(step)
        tokens = step.get("tokens") or {}
        if tokens.get("counted"):
            self.counted += 1
            self.input += tokens.get("input", 0)
            self.output += tokens.get("output", 0)
            self.cache_read += tokens.get("cache_read", 0)
            self.cache_creation += tokens.get("cache_creation", 0)
            if step.get("priced") is None:
                self.unpriced += 1
            else:
                self.usd += Decimal(str(step["priced"]))
        if step.get("cost") is None:
            self.unreported += 1
            return
        parts = step.get("cost_parts")
        came = step.get("cost_from")
        if parts is None and came is None:
            parts = {"provider": step["cost"]}
        elif parts is None and len(came) == 1:
            parts = {list(came)[0]: step["cost"]}
        if parts is None:
            self.unsplit += Decimal(str(step["cost"]))
            return
        for kind, usd in parts.items():
            usd = Decimal(str(usd))
            if kind == "provider":
                self.reported += usd
            elif kind == "transcript":
                self.table_priced += usd
            else:
                self.estimated += usd

    def line(self, name):
        head = ("  " + name + "  " + plural(len(self.runs), "run") + ", "
                + plural(self.steps, "step"))
        if not self.counted:
            return head + ", estimated only: no counts, no money"
        out = (head + ", input " + str(self.input) + ", output "
               + str(self.output) + ", cache read " + str(self.cache_read)
               + ", cache write " + str(self.cache_creation) + ", "
               + prices.money(self.usd) + " priced")
        if self.unpriced:
            out = out + " + " + plural(self.unpriced, "unpriced step")
        if self.steps > self.counted:
            out = out + ", " + plural(self.steps - self.counted,
                                            "step") + " estimated, not counted"
        if self.steps > self.unreported:
            out = out + ", reported " + prices.money(self.reported)
            for usd, words in ((self.table_priced, "table-priced"),
                               (self.estimated, "estimated"),
                               (self.unsplit, "mixed, not split")):
                if usd:
                    out = out + ", " + words + " " + prices.money(usd)
            if self.unreported:
                out = out + " on " + str(self.steps - self.unreported) + " of " \
                    + plural(self.steps, "step")
        again = trace.again_said(self.again)
        return out + (", " + again if again else "")


def read_steps(folder):
    path = folder / trace.FILE
    if not path.exists():
        return []
    out = []
    for text in path.read_bytes().decode("utf-8", "replace").split("\n"):
        try:
            line = json.loads(text)
        except (ValueError, RecursionError):
            continue
        if isinstance(line, dict):
            out.append(line)
    return out


def report(runs):
    """-> the lines `agentweft spend` prints: the last runs that say what
    they spent, then the same runs per flow and per provider."""
    journal = runs / "journal.md"
    if not journal.exists():
        return ["no runs yet"]
    spent = [(text.rstrip("\r"), stops.read(text)) for text in
             journal.read_bytes().decode("utf-8", "replace").split("\n")]
    spent = [(text, line) for text, line in spent
             if line is not None and line.spend][-LAST:]
    out = [text for text, _ in spent]
    flows, providers, named, seen, answered = {}, {}, {}, set(), {}
    named_any = False
    for _, line in spent:
        if not line.run or line.run in seen:
            continue
        # a resumed run writes a journal line per leg into one folder
        seen.add(line.run)
        for step in read_steps(runs / line.run):
            flows.setdefault(line.flow, Group()).add(line.run, step)
            providers.setdefault(step.get("provider") or "?",
                                 Group()).add(line.run, step)
            named.setdefault(connector_of(step), Group()).add(line.run, step)
            named_any = named_any or bool(step.get("connector")) or \
                (step.get("auth") or "inherit") != "inherit"
            tasks = step.get("tasks")
            for one in tasks if isinstance(tasks, list) else [step]:
                model = one.get("model_reported") \
                    if isinstance(one, dict) else None
                if isinstance(model, str) and model:
                    answered[model] = answered.get(model, 0) + 1
    if not flows:
        return out + newer(answered)
    out = out + ["", "per flow"] + [flows[k].line(k) for k in sorted(flows)]
    out = out + ["", "per provider"] + [providers[k].line(k)
                                       for k in sorted(providers)]
    if named_any:
        out = out + ["", "per connector"] + [named[k].line(k)
                                            for k in sorted(named)]
    return out + newer(answered)


def newer(answered):
    """-> one notice per model that answered a step or a fanned step's task
    and is newer than the one its tier maps and unpriced
    (`tiers.newer_said`), with how many answers it gave."""
    from agentweft import tiers

    try:
        data, table = tiers.load(), prices.load()
    except (OSError, ValueError):
        return []
    out = []
    for model in sorted(answered):
        said = tiers.newer_said(model, data, table)
        if said:
            out.append("notice: " + said + " ("
                       + plural(answered[model], "answer") + ")")
    return [""] + out if out else []


def connector_of(step):
    """-> a step line's connector and the credential it paid with: an
    inline block is its provider's name, a line written before connectors
    existed reads as inherit."""
    return ((step.get("connector") or step.get("provider") or "?") + " ("
            + (step.get("auth") or "inherit") + ")")
