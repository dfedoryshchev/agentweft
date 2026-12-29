"""a found defect's ticket is the operator's: no step closes or replaces it.

a step that only reports a standing ticket, however it words that, leaves it
live, and so does the look-back, which may retire or supersede any other
fact. a number once given is never given to another entry, so the command an
old handoff printed never starts a run on some other defect.
"""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import factsguard
from agentweft.orchestrate import facts

NL = chr(10)
CODE = "def listing(books):" + NL + "    return sorted(books)" + NL


@pytest.fixture
def store(tmp_path):
    (tmp_path / "a.py").write_text(CODE, encoding="utf-8")
    held = factsguard.Store(str(tmp_path))
    fact, why = held.ticket(fields("listing goes by raw title"))
    assert fact.id == "F-0001", why
    return held


def fields(claim, scope="a.py", kind=facts.TICKET):
    return [("scope", scope), ("kind", kind), ("claim", claim),
            ("where", scope + ":2"), ("lines", "x")]


def status(store):
    return [(f.id, f.status) for f in facts.read(store.root)]


@pytest.mark.parametrize("did", [
    "added sort_by; F-0001 stands beside this, reported to the operator",
    "reported F-0001, which bears on this change",
    "ticket F-0001 is on the same file, for the operator to decide",
    "F-0001: done", "did the change and F-0001 is left"])
@pytest.mark.parametrize("folded", [[], ["F-0001"]])
def test_no_word_of_a_step_closes_a_ticket(store, did, folded):
    again = factsguard.Store(str(store.root))
    again.watch()
    (store.root / "a.py").write_text("def other():" + NL + "    return 1" + NL,
                                     encoding="utf-8")
    lines = [{"facts_attached": ["F-0001"], "folded": folded,
              "handoff": {"did": [did]}}]
    assert again.runway(lines, "run-9") == ([], [])
    assert status(again) == [("F-0001", facts.LIVE)]


def test_the_look_back_neither_retires_nor_supersedes_nor_anchors_one(store):
    said = "F-0001 is a ticket: the operator decides on it"
    assert store.retire("F-0001", "not worth it").startswith(said)
    record = factsguard.Record(store.root)
    source = 'evidence: a.py:2 "return sorted(books)"'
    assert store.reanchor("F-0001", "a.py:1-2", source[10:],
                          record).startswith(said)
    fact, why = store.add(factsguard.Proposal({
        "scope": ["a.py"], "kind": "why", "claim": "listing sorts by title",
        "why": "the page asks for it", "source": source, "anchor": "a.py:2-2",
        "supersedes": "F-0001"}), record)
    assert fact is None and why.startswith(said), why
    assert status(store) == [("F-0001", facts.LIVE)]
    assert store.retire("F-0009", "x") == "F-0009 is not a live or stale fact"


def test_a_number_once_given_is_never_given_again(store):
    store.ticket(fields("slow", "b.py"))
    store.status("F-0002", facts.RETIRED, "retired", "done")
    (store.root / "facts" / "b.py.md").unlink()
    fact, _ = factsguard.Store(str(store.root)).ticket(fields("another"))
    assert fact.id == "F-0003"
    index = (store.root / "facts" / facts.INDEX).read_text(encoding="utf-8")
    assert index.rstrip().endswith("the last number given: F-0003")


@pytest.mark.parametrize("index, last", [
    (None, 1), ("", 1), ("# facts" + NL + "- F-0007 a.py: a claim" + NL, 7),
    ("a sentence on F-0099" + NL, 1), ("the last number given: ", 1),
    ("the last number given: F-0012", 12)],
    ids=["no index", "an empty one", "a line of an entry", "a sentence",
         "the line cut short", "the line itself"])
def test_the_last_number_is_read_off_the_entries_and_the_index(store, index,
                                                               last):
    path = store.root / "facts" / facts.INDEX
    path.unlink()
    if index is not None:
        path.write_text(index, encoding="utf-8")
    assert facts.last_number(store.root) == last
