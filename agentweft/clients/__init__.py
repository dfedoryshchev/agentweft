"""client adapters: one per program the operator drives runs from (`base.py`).

core's own are in CORE, declared under the `agentweft.clients` entry points
the same way an installed package declares one: name = `module:Class`. the
entry points are read only for a name core does not have, and never on the
guard's path, which runs before every tool call.
"""
import importlib

GROUP = "agentweft.clients"
PLAIN = "mcp"
CORE = {"claude-code": "agentweft.clients.claude_code:ClaudeCode",
        PLAIN: "agentweft.clients.plain:Plain"}


def loaded(spec):
    module, _, name = spec.partition(":")
    return getattr(importlib.import_module(module), name)


def core():
    """-> core's adapter classes, in CORE's order."""
    return [loaded(spec) for spec in CORE.values()]


def found(name):
    """-> the adapter class declared as `name`: core's, else one an
    installed package declares under GROUP. raises ValueError for none,
    naming the ones there are, and for a class whose `client` is not the
    name it was declared under."""
    if name in CORE:
        return loaded(CORE[name])
    from agentweft.providers import connectors

    cls = connectors.declared_under(GROUP, name) if isinstance(name, str) \
        else None
    if cls is None:
        raise ValueError(str(name) + " is not a client adapter; there are: "
                         + ", ".join(sorted(set(CORE) | set(declared()))))
    if getattr(cls, "client", None) != name:
        raise ValueError(GROUP + ": " + name + " loads a class whose client"
                         " is " + repr(getattr(cls, "client", None)))
    return cls


def declared():
    """-> the names installed packages declare under GROUP."""
    from importlib.metadata import entry_points

    return [p.name for p in entry_points(group=GROUP)]


def refused_in(place, run=None, options=()):
    """-> the refusal for an answer from a session to `run` (its option ids
    `options`) in `place`, "" when no adapter core has reads a hook there
    that could answer with no person: a folder's own hook runs in whichever
    client the operator opens there."""
    for cls in core():
        got = cls().unattended(place, run, options, False)
        if got["folder"]:
            return got["refused"]
    return ""


def answering(name):
    """-> core's adapter class whose `names` hold the clientInfo name
    `name` (as the record keeps it), the plain one for none."""
    for cls in core():
        if name and name in cls.names:
            return cls
    return loaded(CORE[PLAIN])
