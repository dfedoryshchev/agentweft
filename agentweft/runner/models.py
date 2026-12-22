"""which model each role runs on, chosen by the run, the step or the flow.

a step's `tier:` asks for a class of model, and changing it meant editing the
flow.
comparing two models on the same reviewer should not need a different flow
file, so a run can say it: `--tier-for reviewer=light` asks a tier of the
connector's map (light, standard, strong, frontier), `--model-for
planner=<model id>` pins an id, handed over as typed; an old tier word
(high, mid, low) is refused with the tier to write.

order, highest first: the run, the step, the flow's `tiers:`, then whatever
the provider would have used anyway (on a connector its map; on no connector
its block, then MODEL). the retro is no step: the run's `--tier-for retro=`
moves it, else it asks its shipped default (`runner/selection.py`).

the same map for how hard each role's model thinks is `--effort-for
reviewer=high`, a step's `effort:` and the flow's `efforts:`, in the same
order, before the provider's own.
"""
from agentweft.flow.spec import LEVELS, OLD_TIERS, RETRO, TIERS
from agentweft.providers import schema

from .manifest import written_whole

FLAG = "--model-for"
TIER_FLAG = "--tier-for"
FILE = "models"
EFFORT_FLAG = "--effort-for"
EFFORT_FILE = "efforts"


def pairs(argv, flag=FLAG, what="model"):
    """-> every value given after `flag`, in the order typed."""
    out = []
    for i, word in enumerate(argv):
        if word != flag:
            continue
        if i + 1 >= len(argv) or argv[i + 1].startswith("--"):
            raise ValueError(flag + " needs role=" + what)
        out.append(argv[i + 1])
    return out


def parse(values, what="model"):
    """-> {role: model} out of `role=model[,role=model]` values."""
    out = {}
    for value in values:
        for pair in value.split(","):
            pair = pair.strip()
            if not pair:
                continue
            if "=" not in pair:
                raise ValueError(pair + " is not role=" + what)
            role, model = (part.strip() for part in pair.split("=", 1))
            if not role:
                raise ValueError(pair + " has no role")
            if not model:
                raise ValueError(role + " has no " + what)
            if role in out:
                raise ValueError(role + " is given twice")
            out[role] = model
    return out


def chosen(argv):
    """-> {role: tier or model id} out of every `--model-for` and
    `--tier-for` typed: a tier for --tier-for, an id for --model-for, a role
    once across both."""
    ids = parse(pairs(argv, FLAG))
    for role, value in ids.items():
        if value in schema.TIERS:
            raise ValueError(FLAG + " takes a model id; " + value + " is a"
                             " tier: " + TIER_FLAG + " " + role + "=" + value)
        if value in OLD_TIERS:
            raise ValueError(FLAG + " takes a model id; " + value + " is an"
                             " old tier word: " + TIER_FLAG + " " + role + "="
                             + OLD_TIERS[value])
    tiers = parse(pairs(argv, TIER_FLAG, "tier"), "tier")
    for role, value in tiers.items():
        if value in OLD_TIERS:
            raise ValueError(TIER_FLAG + ": " + role + "=" + value + " is an"
                             " old tier word; write " + OLD_TIERS[value])
        if value not in schema.TIERS:
            raise ValueError(TIER_FLAG + ": " + role + " should be one of "
                             + ", ".join(schema.TIERS))
    for role in tiers:
        if role in ids:
            raise ValueError(role + " is given twice")
    return dict(ids, **tiers)


def efforts(argv):
    """-> {role: level} out of every `--effort-for` typed, each level one
    the providers take."""
    return levels(parse(pairs(argv, EFFORT_FLAG, "level"), "level"),
                  EFFORT_FLAG)


def levels(chosen, where):
    """-> chosen, once each level in it is one the providers take."""
    for role, level in chosen.items():
        if level not in LEVELS:
            raise ValueError(where + ": " + role + " should be one of "
                             + ", ".join(LEVELS))
    return chosen


def effort_of(step, fm, chosen):
    """-> (the level asked for, where it was asked) for this step, or
    (None, None) when nothing chose and the provider decides."""
    role = step["role"]
    if chosen and chosen.get(role):
        return chosen[role], "run"
    if step.get("effort"):
        return step["effort"], "step"
    flow = fm.get("efforts") or {}
    if flow.get(role):
        return flow[role], "flow"
    return None, None


def roles(fm):
    out = []
    for s in fm.steps:
        if s["role"] not in out:
            out.append(s["role"])
    return out


def unknown(chosen, fm):
    """-> why the map names a role this flow does not have, or "". the
    retro is a role of every flow that runs one."""
    from . import retro

    known = roles(fm)
    for role in chosen:
        if role == RETRO and retro.on(fm):
            continue
        if role not in known:
            return ("no role called " + role + " in " + str(fm.name)
                    + ". there is: " + ", ".join(known))
    return ""


def said(chosen):
    return ",".join(r + "=" + m for r, m in sorted(chosen.items()))


def choose(step, fm, chosen):
    """-> (what was asked for, where it was asked) for this step, or
    (None, None) when nothing chose and the provider decides."""
    role = step["role"]
    if chosen and chosen.get(role):
        return chosen[role], "run"
    if step.get("tier"):
        return step["tier"], "step"
    flow = fm.get("tiers") or {}
    if flow.get(role):
        return flow[role], "flow"
    return None, None


def is_tier(value):
    return value in TIERS


def save(folder, chosen, name=FILE):
    if chosen:
        written_whole(folder / name, said(chosen).encode("utf-8"))


def load(folder, name=FILE):
    """-> the map a run was started with, {} for one that had none."""
    p = folder / name
    if not p.exists():
        return {}
    chosen = parse([p.read_text(encoding="utf-8").strip()])
    # the file can be edited by hand between legs, and the cli takes any word
    return levels(chosen, str(p)) if name == EFFORT_FILE else chosen
