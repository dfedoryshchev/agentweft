"""the shapes a client adapter reads from core and hands back, as JSON
Schema, each versioned with "v": 1 where core builds it. walked by the
checker the connectors file uses (`agentweft.providers.schema.check`), so
only its keywords appear; a value that may be null carries no type.
`python -m agentweft.clients.schema` prints them.
"""
import json
import sys

from .base import CAPABILITIES, CLASSES

DRAFT = "https://json-schema.org/draft/2020-12/schema"
TEXT = {"type": "string", "minLength": 1}
ANY_TEXT = {"type": "string"}
WORDS = {"type": "array", "items": ANY_TEXT}
V = {"const": 1}


def shape(title, required, properties, unknown):
    return {"$schema": DRAFT, "$id": "urn:agentweft:client-" + title + ":1",
            "title": "agentweft client " + title, "type": "object",
            "x-unknown": unknown, "required": required,
            "additionalProperties": False, "properties": properties}


OPTION = {"type": "object", "additionalProperties": False,
          "x-unknown": "is not a key of an option",
          "required": ["id", "label", "effect", "words"],
          "properties": {"id": TEXT, "label": ANY_TEXT, "effect": ANY_TEXT,
                         "words": {"enum": ["none", "may", "must"]}}}

NAMED = {"type": "array", "items": {
    "type": "object", "additionalProperties": False,
    "x-unknown": "is not a key of a named answer",
    "required": ["text", "recommended"],
    "properties": {"text": TEXT, "recommended": {"type": "boolean"},
                   "words": TEXT}}}

ASKING = shape("asking", [
    "v", "run", "question", "kind", "from", "step", "title", "body",
    "options", "free_text", "recommended", "cites", "notes", "later",
    "data_marked"], {
    "v": V, "run": TEXT, "question": TEXT, "kind": ANY_TEXT,
    "from": ANY_TEXT, "step": ANY_TEXT, "title": TEXT, "body": ANY_TEXT,
    "options": {"type": "array", "items": OPTION},
    "free_text": {"type": "boolean"}, "recommended": {},
    "cites": {"type": "array"}, "notes": WORDS, "later": ANY_TEXT,
    "data_marked": {"type": "boolean"},
    "named": NAMED, "cited": WORDS, "stays": WORDS,
    "recommends": ANY_TEXT,
    "parts": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "x-unknown": "is not a key of a question's part",
        "required": ["title", "named", "recommends"],
        "properties": {"title": TEXT, "named": NAMED, "cited": WORDS,
                       "recommends": ANY_TEXT}}}},
    "is not a key of an Asking")

PICKER = {"type": "object", "additionalProperties": False,
          "x-unknown": "is not a key of a picker",
          "required": ["question", "options", "other"],
          "properties": {
              "question": TEXT, "header": TEXT,
              "options": {"type": "array", "minItems": 1, "items": {
                  "type": "object", "additionalProperties": False,
                  "x-unknown": "is not a key of a picker option",
                  "required": ["label", "description"],
                  "properties": {"label": TEXT,
                                 "description": ANY_TEXT}}},
              "other": {"type": "boolean"},
              "then_words": {"type": "object",
                             "additionalProperties": ANY_TEXT}}}

WORDS_ASKED = {"type": "object", "additionalProperties": False,
               "x-unknown": "is not a key of a question asked in words",
               "required": ["question", "answers"],
               "properties": {"question": TEXT, "answers": WORDS,
                              "say": TEXT}}

ASK = shape("ask", ["route"], {
    "route": {"enum": list(CAPABILITIES["ask"])}, "picker": PICKER,
    "pickers": {"type": "array", "minItems": 2, "items": PICKER},
    "words": WORDS_ASKED, "show": ANY_TEXT}, "is not a key of an Ask")

NOTICE_FACTS = shape("notice-facts", ["v", "kind"], {
    "v": V, "kind": {"enum": ["start", "hello"]}, "flow": {}, "task": {},
    "place": {}, "changed": WORDS, "more": {"type": "integer", "minimum": 0},
    "run": {}, "state": {}, "waits_on": {}, "question_first": {},
    "unattended": {"type": "object"}, "ready": {"type": "boolean"}},
    "is not a key of a notice's facts")

NOTICE = shape("notice", ["envelope", "stamp"], {
    "envelope": {}, "stamp": {}}, "is not a key of a Notice")

CALL = shape("call", ["tool", "cwd", "class", "paths", "command"], {
    "tool": {}, "cwd": {}, "class": {"enum": list(CLASSES)},
    "paths": WORDS, "command": {}}, "is not a key of a Call")

VERDICT = shape("verdict", ["exit", "stdout", "stderr"], {
    "exit": {"type": "integer"}, "stdout": ANY_TEXT, "stderr": ANY_TEXT},
    "is not a key of a Verdict")

RESULT = shape("result", ["v", "kind", "run", "status", "line", "view"], {
    "v": V, "kind": {"enum": ["working", "asks", "ended"]}, "run": {},
    "status": {}, "said": {}, "head": {}, "record": {}, "handoff": {},
    "progress": {},
    "asking": {}, "line": ANY_TEXT, "view": {"type": "object"},
    "data_marked": {"type": "boolean"}, "ask": {}},
    "is not a key of a Result")

RENDERED = shape("rendered", ["text", "structured"], {
    "text": ANY_TEXT, "structured": {}, "show": ANY_TEXT},
    "is not a key of a Rendered")

SHAPES = {"asking": ASKING, "ask": ASK, "notice-facts": NOTICE_FACTS,
          "notice": NOTICE, "call": CALL, "verdict": VERDICT,
          "result": RESULT, "rendered": RENDERED}


def check(name, value):
    """-> complaints about `value` against the shape `name`."""
    from agentweft.providers.schema import check as walk

    return walk(value, SHAPES[name])


if __name__ == "__main__":
    sys.stdout.write(json.dumps(SHAPES, indent=2) + "\n")
