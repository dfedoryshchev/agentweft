"""the operator's connectors file, as a JSON Schema, and the check that holds a
file to it.

the schema is the contract a person or a tool writes the file against
(`python -m agentweft.providers.schema` prints it). `check` walks a parsed
file through it and says what does not fit, each complaint led by the path to
the value. it reads only the keywords the schema below uses; a keyword it
does not know fails the test that holds the two together.
"""
import json
import sys

from agentweft.flow.spec import LEVELS, TIERS

DRAFT = "https://json-schema.org/draft/2020-12/schema"
ADAPTERS = ("anthropic-messages", "claude-cli", "codex-cli", "openai-chat",
            "stub")
AUTH_KINDS = ("login", "key", "cloud-chain", "none")
# `api-key` is the header Azure's OpenAI door reads a key from
SCHEMES = ("x-api-key", "bearer", "api-key")
ENDPOINT_KINDS = ("anthropic", "openai", "gateway", "local", "bedrock")
CLOUDS = ("aws",)
# whether a run may move a step onto a connector by itself (`auto`), after
# the operator's answer (`ask`), or only when it was chosen at the start
TAKEOVER = ("auto", "ask", "never")

TEXT = {"type": "string", "minLength": 1}
COUNT = {"type": "integer", "minimum": 0}
TIER_KEYS = {"enum": list(TIERS),
             "x-message": "is not a tier; the tiers are " + ", ".join(TIERS)}
EFFORTS = {"type": "array", "minItems": 1, "items": {"enum": list(LEVELS)}}

SCHEMA = {
    "$schema": DRAFT,
    "$id": "urn:agentweft:connectors:1",
    "title": "agentweft connectors file",
    "type": "object",
    "x-unknown": "is not a key of the connectors file",
    "required": ["version"],
    "additionalProperties": False,
    "properties": {
        "version": {"const": 1},
        "connectors": {
            "type": "object",
            "additionalProperties": {"$ref": "#/$defs/connector"}},
        "select": {
            "type": "object",
            "x-unknown": "is not a key of select",
            "additionalProperties": False,
            "properties": {
                "default": {"$ref": "#/$defs/names"},
                "tiers": {"$ref": "#/$defs/by_tier"},
                "roles": {"$ref": "#/$defs/by_role"},
                "flows": {"type": "object",
                          "additionalProperties": {"$ref": "#/$defs/flow"}}}},
        "mcp": {
            "type": "object",
            "x-unknown": "is not a key of mcp",
            "additionalProperties": False,
            "properties": {
                "flows": {"type": "array", "minItems": 1, "items": TEXT},
                "places": {"type": "array", "minItems": 1, "items": TEXT},
                "flows_root": TEXT,
                "client": TEXT}},
    },
    "$defs": {
        "names": {"type": ["string", "array"], "minLength": 1, "minItems": 1,
                  "items": TEXT},
        "by_tier": {"type": "object", "propertyNames": TIER_KEYS,
                    "additionalProperties": {"$ref": "#/$defs/names"}},
        "by_role": {"type": "object",
                    "additionalProperties": {"$ref": "#/$defs/names"}},
        "flow": {"type": "object",
                 "x-unknown": "is not a key of a flow's rules",
                 "additionalProperties": False,
                 "properties": {"default": {"$ref": "#/$defs/names"},
                                "tiers": {"$ref": "#/$defs/by_tier"},
                                "roles": {"$ref": "#/$defs/by_role"}}},
        "connector": {
            "type": "object",
            "x-unknown": "is not a connector key",
            "required": ["adapter", "auth"],
            "additionalProperties": False,
            "properties": {
                "adapter": {"enum": list(ADAPTERS)},
                "endpoint": {
                    "type": "object",
                    "x-unknown": "is not an endpoint key",
                    "required": ["kind"],
                    "additionalProperties": False,
                    "properties": {"kind": {"enum": list(ENDPOINT_KINDS)},
                                   "base_url": TEXT, "region": TEXT}},
                "auth": {
                    "type": "object",
                    "x-unknown": "is not an auth key",
                    "required": ["kind"],
                    "additionalProperties": False,
                    "properties": {"kind": {"enum": list(AUTH_KINDS)},
                                   "file": TEXT,
                                   "scheme": {"enum": list(SCHEMES)},
                                   "cloud": {"enum": list(CLOUDS)},
                                   "profile": TEXT}},
                "models": {
                    "type": ["object", "array"],
                    "minItems": 1,
                    "items": {"$ref": "#/$defs/ladder_rung"},
                    "propertyNames": TIER_KEYS,
                    "additionalProperties": {"$ref": "#/$defs/rung"}},
                "takeover": {"enum": list(TAKEOVER)},
                "binary": TEXT,
                "max_turns": COUNT,
                "max_tokens": {"type": "integer", "minimum": 1},
            },
        },
        "rung": {
            "type": "object",
            "x-unknown": "is not a key of a tier's entry",
            "required": ["model"],
            "additionalProperties": False,
            "properties": {"model": TEXT, "effort": {"enum": list(LEVELS)},
                           "efforts": EFFORTS,
                           "answers_as": {"$ref": "#/$defs/names"}}},
        "ladder_rung": {
            "type": "object",
            "x-unknown": "is not a key of a rung",
            "required": ["name", "model"],
            "additionalProperties": False,
            "properties": {"name": TEXT, "model": TEXT,
                           "effort": {"enum": list(LEVELS)},
                           "efforts": EFFORTS,
                           "tier": {"enum": list(TIERS)},
                           "answers_as": {"$ref": "#/$defs/names"}}},
    },
}

KNOWN = {"$schema", "$id", "title", "type", "x-unknown", "required",
         "additionalProperties", "properties", "const", "$ref", "enum",
         "minLength", "minItems", "items", "propertyNames", "x-message",
         "minimum", "$defs"}

TYPES = {"object": (dict, "a mapping"), "string": (str, "text"),
         "array": (list, "a list"), "integer": (int, "a whole number"),
         "boolean": (bool, "true or false")}


def text():
    return json.dumps(SCHEMA, indent=2)


def resolved(node):
    ref = node.get("$ref")
    if ref is None:
        return node
    return SCHEMA["$defs"][ref.rsplit("/", 1)[1]]


def typed(value, name):
    kind, _ = TYPES[name]
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, kind)


def check(value, node=None, at=""):
    """-> complaints about `value` against `node` (the whole schema when
    None), each led by the path to the value it is about."""
    node = resolved(SCHEMA if node is None else node)
    lead = at + ": " if at else ""
    if "const" in node and value != node["const"]:
        return [lead + "should be " + json.dumps(node["const"])]
    if "enum" in node and value not in node["enum"]:
        return [lead + "should be one of " + ", ".join(map(str, node["enum"]))]
    names = node.get("type")
    if names is not None:
        names = [names] if isinstance(names, str) else names
        if not any(typed(value, n) for n in names):
            return [lead + "should be "
                    + " or ".join(TYPES[n][1] for n in names)]
    if isinstance(value, str) and len(value) < node.get("minLength", 0):
        return [lead + "should not be empty"]
    if isinstance(value, list):
        if len(value) < node.get("minItems", 0):
            return [lead + "should not be empty"]
        out = []
        for i, item in enumerate(value):
            out.extend(check(item, node.get("items", {}), at + "[" + str(i)
                             + "]"))
        return out
    if typed(value, "integer") and value < node.get("minimum", value):
        return [lead + "should be " + str(node["minimum"]) + " or more"]
    if not isinstance(value, dict):
        return []
    out = []
    props = node.get("properties", {})
    keys = node.get("propertyNames")
    for key in node.get("required", ()):
        if key not in value:
            out.append(lead + key + ": is required")
    for key, item in value.items():
        here = (at + ": " if at else "") + str(key)
        if keys is not None and key not in keys["enum"]:
            out.append(here + ": " + keys.get(
                "x-message", "should be one of " + ", ".join(keys["enum"])))
            continue
        if key in props:
            out.extend(check(item, props[key], here))
            continue
        more = node.get("additionalProperties", True)
        if more is False:
            out.append(here + ": " + node.get("x-unknown", "is not known"))
        elif isinstance(more, dict):
            out.extend(check(item, more, here))
    return out


if __name__ == "__main__":
    sys.stdout.write(text() + "\n")
