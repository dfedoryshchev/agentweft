"""the shipped tier table (`providers/tiers.yaml`) and the check that holds it.

`python -m agentweft.tiers check [<file>] [--flows <dir>]` says every way the
table does not hold, exit 1, or `tiers: ok`, exit 0. CI runs it through the
suite. `python -m agentweft.tiers schema` prints the file's JSON Schema.

a new model is a data change: a mapping enters here with its price in the
shipped price table, and a default moves only when a measured cell shows
it, or as a stated default whose evidence says nothing measured it yet.
the runner asks the retro's default (`default_of`); the others record what
the provider picked.
"""
import json
import sys
from pathlib import Path

import yaml

from agentweft.flow.spec import LEVELS
from agentweft.flow.spec import TIERS as MARKS
from agentweft.providers import connectors, schema

SHIPPED = Path(__file__).parent / "providers" / "tiers.yaml"
UNMEASURED = "unmeasured"
PROFILES = ("tuned",)
TEXT = {"type": "string", "minLength": 1}

RUNG = {"type": "object", "x-unknown": "is not a key of a tier's entry",
        "required": ["model"], "additionalProperties": False,
        "properties": {"model": TEXT, "effort": {"enum": list(LEVELS)}}}
DEFAULT = {"type": "object", "x-unknown": "is not a key of a default",
           "required": ["tier", "evidence"], "additionalProperties": False,
           "properties": {"tier": {"enum": list(MARKS)},
                          "effort": {"enum": list(LEVELS)},
                          "evidence": TEXT}}
SCHEMA = {
    "$schema": schema.DRAFT,
    "$id": "urn:agentweft:tiers:1",
    "title": "agentweft shipped tier table",
    "type": "object",
    "x-unknown": "is not a key of the tier table",
    "required": ["version", "connectors", "defaults", "profiles"],
    "additionalProperties": False,
    "properties": {
        "version": {"const": 1},
        "connectors": {
            "type": "object",
            "additionalProperties": {
                "type": "object",
                "x-unknown": "is not a key of a connector's entry",
                "required": ["endpoint", "models"],
                "additionalProperties": False,
                "properties": {
                    "endpoint": {"enum": list(schema.ENDPOINT_KINDS)},
                    "models": {
                        "type": "object",
                        "propertyNames": {
                            "enum": list(MARKS),
                            "x-message": "is not a tier; the tiers are "
                                         + ", ".join(MARKS)},
                        "additionalProperties": RUNG}}}},
        "defaults": {
            "type": "object",
            "additionalProperties": {"type": "object",
                                     "additionalProperties": DEFAULT}},
        "profiles": {
            "type": "object",
            "x-unknown": "is not a profile; the profiles are "
                         + ", ".join(PROFILES),
            "required": list(PROFILES),
            "additionalProperties": False,
            "properties": {"tuned": {
                "type": "object", "x-unknown": "tuned holds nothing until"
                " measured budget data exists", "additionalProperties": False,
                "properties": {}}}},
    },
}
# the shipped price table copies one endpoint kind's list prices; a gateway,
# a cloud or a local server charges its own, which no shipped table knows
PRICED = {connectors.FIRST_PARTY["kind"]: "the shipped price table"}


def load(path=None):
    """-> the parsed table, or ValueError naming what is wrong with the file."""
    path = Path(path) if path else SHIPPED
    if not path.is_file():
        raise ValueError(str(path) + " is not there")
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError(str(path) + " is empty")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        raise ValueError(str(path) + " is not yaml")
    if not isinstance(data, dict):
        raise ValueError(str(path) + " should be a mapping")
    return data


def default_of(flow, role, path=None):
    """-> the table's default ask for `role` in the shipped flow `flow`,
    {"tier"}, or {} when the table cannot be read or names no tier for it.
    a default's effort is not asked: the call takes the provider's own."""
    try:
        data = load(path)
    except ValueError:
        return {}
    entry = mapping(mapping(mapping(data.get("defaults")).get(flow)).get(role))
    if entry.get("tier") not in MARKS:
        return {}
    return {"tier": entry["tier"]}


def cost(rates):
    return (rates.input, rates.output)


def mapping(value):
    return value if isinstance(value, dict) else {}


def modelled():
    """-> the built-in connectors that reach a model: those with an
    endpoint (the stub answers from its script)."""
    return [n for n, b in connectors.BUILT_IN.items() if "endpoint" in b]


def check_ladders(data, table):
    bad = []
    named = mapping(data.get("connectors"))
    for name in modelled():
        if name not in named:
            bad.append(name + " has no entry: a built-in maps all four tiers")
    for name, entry in named.items():
        if name in connectors.BUILT_IN and name not in modelled():
            bad.append(name + " reaches no model, so it maps no tier")
            continue
        if name not in connectors.BUILT_IN:
            bad.append(name + " is not a built-in connector; one of the"
                       " operator's own is mapped in the operator's"
                       " connectors file")
            continue
        entry = mapping(entry)
        models = mapping(entry.get("models"))
        for mark in MARKS:
            if mark not in models:
                bad.append(name + " maps no " + mark)
        order = [m for m in models if m in MARKS]
        if order != [m for m in MARKS if m in models]:
            bad.append(name + ": the tiers are out of order (" + ", ".join(
                order) + "); write them " + ", ".join(MARKS))
        if entry.get("endpoint") not in PRICED:
            bad.append(name + ": no price table for the endpoint "
                       + str(entry.get("endpoint")))
            continue
        priced = []
        for mark in MARKS:
            rung = models.get(mark)
            if not isinstance(rung, dict) or not rung.get("model"):
                continue
            rates = table.rates(rung["model"])
            if rates is None:
                bad.append(name + " " + mark + ": " + rung["model"]
                           + " has no price in " + PRICED[entry["endpoint"]])
                continue
            priced.append((mark, rung["model"], cost(rates)))
        for (low, a, x), (high, b, y) in zip(priced, priced[1:]):
            if x > y:
                bad.append(name + ": " + low + " (" + a + ") is dearer than "
                           + high + " (" + b + "); the ladder goes cheapest"
                           " first")
    return bad


def roles_of(flows):
    """-> {flow: [role, ...]} for each flow folder under `flows`, the roles
    of its steps and the runner's own calls it makes."""
    from agentweft.flow import reader, spec

    out = {}
    for d in sorted(Path(flows).iterdir()):
        if not d.is_dir() or d.name.startswith("_") \
                or not (d / "flow.yaml").is_file():
            continue
        fm = spec.load(reader.read((d / "flow.yaml").read_text(
            encoding="utf-8")))
        roles = []
        for s in fm.steps:
            if s["role"] not in roles:
                roles.append(s["role"])
        lead = fm.get("lead")
        if lead and lead != spec.NO_LEAD and lead not in roles:
            roles.append(lead)
        if fm.get("retro", True) is not False:
            roles.append(spec.RETRO)
        if fm.get(spec.ACCEPTANCE) is True:
            roles.append(spec.ACCEPTANCE)
        out[d.name] = roles
    return out


def check_defaults(data, flows):
    bad = []
    defaults = {flow: mapping(by_role) for flow, by_role
                in mapping(data.get("defaults")).items()}
    for flow, by_role in defaults.items():
        for role, entry in by_role.items():
            if isinstance(entry, dict) and isinstance(entry.get("evidence"),
                                                      str) \
                    and not entry["evidence"].strip():
                bad.append(flow + " " + role + ": evidence says nothing; name"
                           " the record or write " + UNMEASURED)
    if flows is None or not Path(flows).is_dir():
        return bad
    shipped = roles_of(flows)
    for flow, roles in shipped.items():
        if flow not in defaults:
            bad.append(flow + " has no default ask in the table")
            continue
        for role in roles:
            if role not in defaults[flow]:
                bad.append(flow + " " + role + " has no default ask")
    for flow, by_role in defaults.items():
        if flow not in shipped:
            bad.append(flow + " is not a shipped flow")
            continue
        for role in by_role:
            if role not in shipped[flow]:
                bad.append(flow + " has no role " + role)
    return bad


def check(data, table, flows=None):
    """-> every way `data` does not hold, [] when it does."""
    return (schema.check(data, SCHEMA) + check_ladders(data, table)
            + check_defaults(data, flows))


def main(argv):
    from agentweft.guardrails import prices

    if argv[:1] == ["schema"]:
        sys.stdout.write(json.dumps(SCHEMA, indent=2) + "\n")
        return 0
    if argv[:1] != ["check"]:
        print("usage: python -m agentweft.tiers check [<file>] [--flows <dir>]"
              " | schema")
        return 1
    rest = argv[1:]
    flows = Path("flows")
    if "--flows" in rest:
        i = rest.index("--flows")
        if len(rest) <= i + 1:
            print("--flows needs a directory")
            return 1
        flows = Path(rest[i + 1])
        rest = rest[:i] + rest[i + 2:]
    path = rest[0] if rest else None
    try:
        data = load(path)
    except ValueError as e:
        print("tiers: " + str(e))
        return 1
    bad = check(data, prices.load(prices.SHIPPED),
                flows if flows.is_dir() else None)
    for line in bad:
        print("tiers: " + line)
    if bad:
        return 1
    print("tiers: ok, " + str(len(data["connectors"])) + " connectors, "
          + str(sum(len(r) for r in data["defaults"].values()))
          + " defaults" + ("" if flows.is_dir() else
                           ", no flows folder to hold them to"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
