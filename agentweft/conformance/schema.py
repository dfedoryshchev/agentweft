"""the conformance check's contracts, as JSON Schema: a fixture (what a
step asked, what the wire must get, the raw reply the transport plays back,
the reply the adapter must make of it) and the report it prints, and for a
client adapter (`--client`) its fixture (a hook payload only its client
knows, with the class or notice it must make of it) and its report.

both are walked by the same checker as the connectors file
(`agentweft.providers.schema.check`), so they use only its keywords.
`python -m agentweft.conformance.schema` prints them.
"""
import json
import sys

from agentweft.flow.spec import LEVELS, TIERS
from agentweft.providers.connectors import CAPABILITIES

DRAFT = "https://json-schema.org/draft/2020-12/schema"
KINDS = ("answer", "blocked", "refused", "outage", "cut", "error")
TEXT = {"type": "string", "minLength": 1}
WORDS = {"type": "array", "items": TEXT}

PROCESS_REPLY = {
    "type": "object", "x-unknown": "is not a key of a process reply",
    "required": ["exit", "stdout"], "additionalProperties": False,
    "properties": {"exit": {"type": "integer"}, "stdout": {"type": "string"},
                   "stderr": {"type": "string"}}}
HTTP_REPLY = {
    "type": "object", "x-unknown": "is not a key of an http reply",
    "required": ["status", "body"], "additionalProperties": False,
    "properties": {"status": {"type": "integer", "minimum": 100},
                   "headers": {"type": "object",
                               "additionalProperties": {"type": "string"}},
                   "body": {"type": ["object", "string"]},
                   "closed_after": {"type": "integer", "minimum": 0}}}

FIXTURE = {
    "$schema": DRAFT,
    "$id": "urn:agentweft:conformance-fixture:1",
    "title": "agentweft conformance fixture",
    "type": "object",
    "x-unknown": "is not a key of a fixture",
    "required": ["v", "id", "wire", "source", "says", "reply", "expect"],
    "additionalProperties": False,
    "properties": {
        "v": {"const": 1},
        "id": TEXT,
        "wire": TEXT,
        "source": TEXT,
        "says": TEXT,
        "exercises": {"type": "array",
                      "items": {"enum": list(CAPABILITIES)}},
        "step": {
            "type": "object", "x-unknown": "is not a key of a fixture's step",
            "additionalProperties": False,
            "properties": {"tier": {"enum": list(TIERS)},
                           "model": TEXT,
                           "effort": {"enum": list(LEVELS)},
                           "grant": WORDS,
                           "carry": {"type": "boolean"}}},
        "reply": {"type": "object"},
        "wire_gets": {
            "type": "object", "x-unknown": "is not a key of wire_gets",
            "additionalProperties": False,
            "properties": {"has": WORDS, "lacks": WORDS}},
        "expect": {
            "type": "object", "x-unknown": "is not a key of expect",
            "required": ["kind"], "additionalProperties": False,
            "properties": {"kind": {"enum": list(KINDS)},
                           "text": {"type": "string"},
                           "model": TEXT,
                           "usage": {"enum": ["none", "some"]},
                           "served": {"enum": ["same", "route", "unasked",
                                               "provider-fallback"]},
                           "session": {"type": "boolean"}}},
    },
}

RESULTS = ("ok", "fail")

REPORT = {
    "$schema": DRAFT,
    "$id": "urn:agentweft:conformance-report:1",
    "title": "agentweft conformance report",
    "type": "object",
    "x-unknown": "is not a key of a report",
    "required": ["v", "adapter", "wire", "level", "passed", "checks"],
    "additionalProperties": False,
    "properties": {
        "v": {"const": 1},
        "adapter": TEXT,
        "wire": TEXT,
        "level": {"enum": ["none", "text", "agentic"]},
        "passed": {"type": "boolean"},
        "checks": {"type": "array", "items": {
            "type": "object", "x-unknown": "is not a key of a check",
            "required": ["id", "invariant", "result", "detail"],
            "additionalProperties": False,
            "properties": {"id": TEXT,
                           "invariant": {"type": "integer", "minimum": 0},
                           "fixture": {"type": "string"},
                           "result": {"enum": list(RESULTS)},
                           "detail": {"type": "string"}}}},
    },
}


CLIENT_FIXTURE = {
    "$schema": DRAFT,
    "$id": "urn:agentweft:conformance-client-fixture:1",
    "title": "agentweft client conformance fixture",
    "type": "object",
    "x-unknown": "is not a key of a client fixture",
    "required": ["v", "id", "client", "says", "kind", "payload"],
    "additionalProperties": False,
    "properties": {
        "v": {"const": 1},
        "id": TEXT,
        "client": TEXT,
        "says": TEXT,
        "kind": {"enum": ["guard", "notice"]},
        "payload": {"type": "object"},
        "class": {"enum": ["read", "session", "own", "own_skill", "shell",
                           "write", "other"]},
        "verb": {"enum": ["starting", "hello"]},
        "task": {"type": "string"},
    },
}

CLIENT_REPORT = {
    "$schema": DRAFT,
    "$id": "urn:agentweft:conformance-client-report:1",
    "title": "agentweft client conformance report",
    "type": "object",
    "x-unknown": "is not a key of a client report",
    "required": ["v", "client", "passed", "checks"],
    "additionalProperties": False,
    "properties": {
        "v": {"const": 1},
        "client": TEXT,
        "passed": {"type": "boolean"},
        "checks": REPORT["properties"]["checks"],
    },
}


def check(value, node):
    """-> complaints about `value` against `node`, each led by its path."""
    from agentweft.providers import schema

    return schema.check(value, node)


if __name__ == "__main__":
    sys.stdout.write(json.dumps({"fixture": FIXTURE, "report": REPORT,
                                 "client-fixture": CLIENT_FIXTURE,
                                 "client-report": CLIENT_REPORT},
                                indent=2) + "\n")
