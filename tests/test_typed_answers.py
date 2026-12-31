"""an open item a step hands on carries an id, and a later step answers it
by a typed `ANSWERS: <id> by <test id or file:line>` line a program checks.

a test answers only while the newest red-first record that holds it holds
it green at the end; a `<file>:<line>` only by a backed VERIFIED item of the
answering step that cites it. an id nobody handed on, a red test and a line
in no such form are printed as not taken, and the item stays open. the
shipped build-feature flow on canned answers, as `test_wrong_test.py` runs
it, plus the reader on blocks.
"""
import sys
import types

import pytest

sys.path.insert(0, ".")
from agentweft.runner import front, handoff, summary

from test_wrong_test import NL, PLAN, RIGHT, TESTER, AFTER, run_it

RETRO = "retro.md"
ITEM = "the add path was left as it was - not read"
DOUBT = "whether mul should round - the spec is silent"
TEST = "tests/test_mul.py::test_mul"


def block(*lines):
    return NL.join(["HANDOFF"] + list(lines) + ["END HANDOFF"]) + NL


WORKER = ("- calc.py: mul(a, b) added" + NL + NL
          + block("DID:", "- calc.py: mul added", "NOT VERIFIED:",
                  "- " + ITEM, "DOUBTS:", "- " + DOUBT))


def reviewer(*answers):
    return ("VERDICT: ok" + NL + NL
            + block("DID:", "- read calc.py", *answers))


def a_pass(step, role, text, gates=()):
    return {"step": step, "role": role, "block": handoff.parse(text),
            "gates": list(gates), "leg": None}


GREEN = {"gate": "red-first", "ok": True, "skipped": False, "detail": "1 of 1",
         "tests": [{"test": TEST, "before": "red", "after": "green"}]}
RED = dict(GREEN, tests=[{"test": TEST, "before": "red", "after": "red"}])


def test_the_items_handed_on_carry_their_ids():
    assert hasattr(handoff, "item_id"), "no handoff.item_id"
    h = types.SimpleNamespace(role="worker", block=handoff.parse(WORKER),
                              carried=(), asked=(), answered=(), meta={})
    said = NL.join(handoff.brief(h))
    assert "- [worker.n1] " + ITEM in said
    assert "- [worker.d1] " + DOUBT in said
    assert "[worker." not in said.split("did:")[1].split(NL + NL)[0]


def test_an_answers_line_is_read_in_its_form_only():
    assert hasattr(handoff, "answers"), "no handoff.answers"
    got, unread = handoff.answers(handoff.parse(reviewer(
        "ANSWERS: worker.n1 by " + TEST, "ANSWERS: [worker.d1] by calc.py:5",
        "ANSWERS: the add path is fine")))
    assert [g[:4] for g in got] == [("worker", "n", 0, TEST),
                                    ("worker", "d", 0, "calc.py:5")]
    assert unread == ["the add path is fine"]


def test_a_test_held_green_at_the_end_answers_and_a_red_one_does_not():
    assert hasattr(summary, "typed_answers"), "no summary.typed_answers"
    passes = [a_pass("worker.md", "worker", WORKER, [GREEN]),
              a_pass("reviewer.md", "reviewer",
                     reviewer("ANSWERS: worker.n1 by " + TEST))]
    got, refused = summary.typed_answers(passes)
    assert list(got) == [(0, "n", 0)] and refused == []
    assert "ANSWERS worker.n1 by " + TEST in got[(0, "n", 0)]
    passes[0]["gates"] = [RED]
    got, refused = summary.typed_answers(passes)
    assert got == {} and "not held green at the end" in refused[0]
    passes[0]["gates"] = []
    assert summary.typed_answers(passes)[0] == {}


def test_an_unknown_id_a_bare_word_and_an_unbacked_cite_are_not_taken():
    assert hasattr(summary, "typed_answers"), "no summary.typed_answers"
    passes = [a_pass("worker.md", "worker", WORKER, [GREEN]),
              a_pass("reviewer.md", "reviewer",
                     reviewer("ANSWERS: worker.n7 by " + TEST,
                              "ANSWERS: tester.n1 by " + TEST,
                              "ANSWERS: worker.d1 by calc.py:5",
                              "ANSWERS: worker.d1 by the spec"))]
    got, refused = summary.typed_answers(passes)
    assert got == {}
    assert [r.split(" - ")[-1] for r in refused] == [
        "no open item by that id was handed on",
        "no open item by that id was handed on",
        "no backed VERIFIED item of its own cites calc.py:5",
        "the spec is neither a test id nor a <file>:<line>"]


def test_a_green_test_held_before_the_item_and_not_named_in_it_is_no_answer():
    passes = [a_pass("tester.md", "tester", "done" + NL, [GREEN]),
              a_pass("worker.md", "worker", WORKER),
              a_pass("reviewer.md", "reviewer",
                     reviewer("ANSWERS: worker.n1 by " + TEST))]
    got, refused = summary.typed_answers(passes)
    assert got == {}
    assert "is not tied to that item" in refused[0]
    passes[1] = a_pass("worker.md", "worker", WORKER.replace(
        ITEM, ITEM + ", see " + TEST.split("::")[0]))
    assert list(summary.typed_answers(passes)[0]) == [(1, "n", 0)]


@pytest.mark.parametrize("claim, taken", [
    ("calc.py:5 returns the product", True),
    ("calc.py:5, the product line", True),
    ("calc.py:52 returns the product", False),
    ("xcalc.py:5 returns the product", False),
    ("lib/calc.py:5 returns the product", False),
], ids=["the cite", "a comma after it", "a longer line number",
        "a longer file name", "another path"])
def test_a_cite_is_matched_by_its_file_and_exact_line(claim, taken):
    answering = reviewer("VERIFIED:", "- " + claim, "ANSWERS: worker.d1 by"
                         " calc.py:5")
    passes = [a_pass("worker.md", "worker", WORKER),
              a_pass("reviewer.md", "reviewer", answering)]
    passes[1]["block"]["verified"] = [
        dict(v, backed="backed") for v in passes[1]["block"].get("verified")
        or []]
    assert bool(summary.typed_answers(passes)[0]) is taken


@pytest.mark.parametrize("count, said", [
    (1, "1 answer the runner did not take"),
    (2, "2 answers the runner did not take")])
def test_one_answer_not_taken_is_counted_as_one(count, said):
    assert front.kinds([(front.NOT_TAKEN, count)]) == said


def test_the_head_prints_a_typed_answer_as_answered_and_a_refused_one(
        tmp_path, monkeypatch):
    assert hasattr(summary, "typed_answers"), "no summary.typed_answers"
    answers = {"planner.md": [PLAN], "tester.md": [TESTER],
               "worker.md": [WORKER],
               "reviewer.md": [reviewer("ANSWERS: worker.n1 by " + TEST,
                                        "ANSWERS: worker.n4 by " + TEST)],
               "reviewer-runs.md": [reviewer()]}
    writes = {"tester.md": [("tests/test_mul.py", RIGHT)],
              "worker.md": [("calc.py", AFTER)]}
    asked, sent, code, folder, project = run_it(tmp_path, monkeypatch,
                                                answers, writes)
    assert "[worker.n1] " + ITEM in sent[3]
    note = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "worker: " + ITEM + " - answered by reviewer.md" in note
    assert "ANSWERS worker.n1 by " + TEST in note
    head, record = note.split("## full record")
    refused = "reviewer: ANSWERS: worker.n4 by " + TEST
    assert "1 answer the runner did not take" in head or refused in head
    assert "- " + summary.NOT_TAKEN + " " + refused in record
    opened = note.split("not verified:")
    assert len(opened) == 1 or ITEM not in opened[1].split("##")[0]
