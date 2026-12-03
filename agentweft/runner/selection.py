"""who serves each step of a run, and what it is asked, resolved once.

before the first call and at $0, every step of the flow and every call the
runner makes itself (the retro, a lead's consult) is resolved into one entry:
the connector that serves it and the ones standing by in order, its adapter,
host and auth kind, the tier, model id and effort it asks, the effort a send
back raises it to, its rates in the price table and how its cost is known,
and for the connector, the tier and the effort where each came from. the
whole table is checked before any of it is used: one refusal lists every
entry that fails.

what is asked, highest first: the run's flags, the step's key, the flow's
`tiers:` / `efforts:`, the connector's rung. who serves it, and with what,
is the one route function's (`providers/route.py`), the same one each
provider of the run is made from, so the table and the calls cannot
disagree. a step that ends on no connector runs as it always did
(`inherit`), and a run made only of such steps selects nothing, so it
writes no table.

a run on a connector writes the table to `runs/<id>/selection.json` (`v` 1,
each entry keyed by the step id `steps.jsonl` uses) with the digest of the
connectors file it was read from; a resume under a file whose digest moved
needs --force. `python run.py show <flow> --resolved` prints the table and
starts nothing.

`takeover` decides what a run does when a step's connector fails for a
reason that is the route's and not the work's (`ROUTE_CAUSES`): the next
connector standing by takes it only at the tier it was asked, `auto` only
onto the same model id, `ask` asks a typed question (`question`: kind
`takeover`, options move, wait, stop), `never` does not move. a connector
outside the step's set is never moved to. `auto` lands observing: it says
`would_move` and asks as `ask` does. nothing calls it at a step's start yet.
"""
import hashlib
import json

from agentweft.flow.spec import RETRO, off_lead, step_id
from agentweft.providers import connectors

V = 1
FILE = "selection.json"
CONNECTOR_FLAG = "--connector"
CONNECTOR_FOR_FLAG = "--connector-for"
KIND = "takeover"
OPTIONS = ("move", "wait", "stop")
WOULD_MOVE = "would_move"
# the typed causes a move may follow: about the route, never about the work
ROUTE_CAUSES = ("outage", "credential", "route-error")
INHERIT = None


def flags(argv):
    """-> (the run's default connector or None, {role: connector}) out of
    `--connector <name>` and `--connector-for role=<name>[,...]`."""
    from . import models

    named = None
    for i, word in enumerate(argv):
        if word != CONNECTOR_FLAG:
            continue
        if i + 1 >= len(argv) or argv[i + 1].startswith("--"):
            raise ValueError(CONNECTOR_FLAG + " needs a connector's name")
        if named is not None and named != argv[i + 1]:
            raise ValueError(CONNECTOR_FLAG + " is given twice")
        named = argv[i + 1]
    per = models.parse(models.pairs(argv, CONNECTOR_FOR_FLAG, "connector"),
                       "connector")
    return named, per


def digest_of_file():
    """-> the sha256 of the connectors file a run reads, None for none."""
    path = connectors.operator_path()
    if path is None:
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def calls(fm):
    """-> [(step id, role)] for every step of the flow and every call the
    runner makes itself in a run of it."""
    from . import consult, retro

    out = [(step_id(s), s["role"]) for s in fm.steps]
    if retro.on(fm):
        out.append((retro.STEP, RETRO))
    off = off_lead(fm)
    if consult.cap_of(fm) or off:
        for role in consult.ROLES:
            if not consult.cap_of(fm) and consult.step_of(role) != off:
                continue
            out.append((consult.step_of(role), role))
    return out


def step_of(fm, sid):
    for s in fm.steps:
        if step_id(s) == sid:
            return s
    return {}


def asks(fm, chosen=None, efforts=None, run_default=None, per=None):
    """-> [(step id, the route.Ask of that call)] for every call of a run
    of `fm` with the run's flags: what it asks, highest first, the run's
    flags, the step's key, the flow's `tiers:` / `efforts:`."""
    from agentweft.providers.route import Ask

    from . import models

    out = []
    for sid, role in calls(fm):
        step = step_of(fm, sid)
        if step:
            said, said_from = models.choose(step, fm, chosen)
            effort, effort_from = models.effort_of(dict(step, role=role), fm,
                                                   efforts)
        else:
            said = (chosen or {}).get(role)
            effort = (efforts or {}).get(role)
            said_from = "run" if said else None
            effort_from = "run" if effort else None
        out.append((sid, Ask(
            flow=fm.name, step=sid, role=role, own_call=not step,
            step_provider=step.get("provider"),
            flow_provider=fm.get("provider"), said=said, said_from=said_from,
            effort=effort, effort_from=effort_from, run_connector=run_default,
            role_connector=(per or {}).get(role))))
    return out


def routes(fm, chosen=None, efforts=None, run_default=None, per=None):
    """-> ({step id: route.Route}, every refusal, each naming its step) for
    one run of `fm`; ({}, refusals) when the flags or the connectors file do
    not hold."""
    from agentweft.providers import route as routing

    try:
        world = routing.world()
    except ValueError as e:
        return {}, [str(e)]
    bad = []
    for name in list((per or {}).values()) + (
            [run_default] if run_default else []):
        if name not in world.known:
            bad.append(name + " names no connector. there is: "
                       + ", ".join(sorted(world.known)))
    if bad:
        return {}, list(dict.fromkeys(bad))
    out = {}
    for sid, ask in asks(fm, chosen, efforts, run_default, per):
        out[sid] = routing.route(ask, world)
        bad.extend(sid + ": " + text for _, text in out[sid].refused)
    return out, list(dict.fromkeys(bad))


def resolve(fm, chosen=None, efforts=None, run_default=None, per=None):
    """-> (the table, every refusal) for one run of `fm`: an entry per call,
    each the `entry()` of its route, each refusal naming its step."""
    got, bad = routes(fm, chosen, efforts, run_default, per)
    return [r.entry() for r in got.values()], bad


def selects(table):
    """-> whether any entry of the table runs on a connector."""
    return any(r.get("connector") is not INHERIT for r in table)


def document(table, flow, run_default=None, per=None):
    return {"v": V, "flow": flow, "connectors_file": digest_of_file(),
            "flags": {"connector": run_default, "connector_for": per or {}},
            "table": table}


def save(folder, doc):
    (folder / FILE).write_text(json.dumps(doc, indent=2, sort_keys=True)
                               + "\n", encoding="utf-8")


def load(folder):
    """-> the table a run was started with, None for a run that wrote
    none."""
    path = folder / FILE
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def moved(was):
    """-> why a resume of a run started with table `was` may not carry on
    without --force: the connectors file changed under it; "" when it did
    not."""
    if not was:
        return ""
    now = digest_of_file()
    if now == was.get("connectors_file"):
        return ""
    return ("the connectors file changed since the run started ("
            + connectors.file_named() + "); the rest of it would run on other"
            " connectors than the part that ran")


def lines(table):
    """-> the table as the console shows it, one line a call."""
    out = []
    for r in table:
        who = r["connector"] or "no connector (inherit)"
        if r.get("standing_by"):
            who += " (then " + ", ".join(s["connector"] for s in
                                         r["standing_by"]) + ")"
        what = []
        if r.get("tier"):
            what.append("tier " + r["tier"])
        what.append("model " + (r.get("model") or "the provider's default"))
        what.append("effort " + (r.get("effort") or "the provider's default"))
        price = r.get("price")
        what.append("unpriced" if price == "unpriced" else
                    "priced " + str(price["input"]) + "/" + str(price["output"])
                    + " per MTok")
        out.append("  " + r["step"] + "  " + r["role"] + "  " + who + ": "
                   + ", ".join(what) + "  [connector from "
                   + r["connector_from"] + "]")
    return out


def apply(fm, table):
    """hands each step the connector its entry names where the runner would
    not reach it on its own (a run flag, an operator rule), and the run's
    default connector to the calls the runner makes itself."""
    by_step = dict((r["step"], r) for r in table)
    for s in fm.steps:
        r = by_step.get(step_id(s))
        if r and r["connector"] is not INHERIT and \
                not r["connector_from"].startswith(("step", "flow")):
            s["provider"] = r["connector"]
    own = [r for r in table if r["role"] == RETRO
           or not step_of(fm, r["step"])]
    for r in own:
        if r["connector"] is not INHERIT and r["connector_from"] == "run":
            fm.raw["provider"] = r["connector"]
            break


def takeover(entry, cause, to=None):
    """-> what the run does when `entry`'s connector failed for `cause`:
    {"decision": "move" | "ask" | "stay" | "refused", "to", "why"}, and for
    `auto` the observing mark. `to` is a connector the caller asks for, None
    for the next one standing by."""
    if cause not in ROUTE_CAUSES:
        return {"decision": "stay", "to": None,
                "why": cause + " is about the work, not the route"}
    standing = entry.get("standing_by") or []
    names = [s["connector"] for s in standing]
    if to is not None and to not in names:
        return {"decision": "refused", "to": to,
                "why": to + " is outside this step's connectors ("
                + ", ".join([entry["connector"]] + names) + ")"}
    if not standing:
        return {"decision": "stay", "to": None,
                "why": "no connector stands by for " + entry["step"]}
    nxt = standing[names.index(to)] if to else standing[0]
    if nxt["takeover"] == "never":
        return {"decision": "stay", "to": nxt["connector"],
                "why": nxt["connector"] + " says takeover: never"}
    if nxt["takeover"] == "auto" and nxt.get("model") == entry.get("model"):
        return {"decision": "ask", "to": nxt["connector"], "observing":
                WOULD_MOVE, "why": "takeover: auto onto the same model lands"
                " observing: it would move, and asks"}
    return {"decision": "ask", "to": nxt["connector"],
            "why": nxt["connector"] + " says takeover: " + nxt["takeover"]
            + ("" if nxt.get("model") == entry.get("model") else
               ", and serves another model at this tier")}


def question(entry, cause, decided):
    """-> the typed park a takeover asks: kind `takeover`, its options and
    the one recommended, read by the same answer parser as every park."""
    nxt = next(s for s in entry["standing_by"]
               if s["connector"] == decided["to"])
    same = nxt.get("model") == entry.get("model")
    return {"kind": KIND, "step": entry["step"], "cause": cause,
            "from": entry["connector"], "to": nxt["connector"],
            "changes": {"model": [entry.get("model"), nxt.get("model")]},
            "options": list(OPTIONS),
            "recommended": "move" if same else "wait"}
