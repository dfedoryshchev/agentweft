"""a fact is kept only where a program can re-read what holds it: an anchor,
a check that is not its own line again, or a ruling stamp. the check of an
anchored why or decision that only finds its own anchored line is dropped
and counted, never carried as `unchecked:`; a convention with no working
check, and a why or decision with no anchor, check or stamp, is still
written and counted as unheld."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import factsguard
from agentweft.orchestrate import facts
from agentweft.runner import brief, engine, upkeep
from test_facts_attached import a_run, put
from test_retro_maintains import CODE, block
from test_stops import answer

NL = chr(10)
STAMP = "2026-11-30 11:52"
SELF_CHECK = "  check: grep -n -F \"raise ValueError('empty')\" pkg/a.py exits 0"


def fact(kind, claim, *more, evidence='pkg/a.py:5 "raise ValueError"'):
    return NL.join(["fact:", "  scope: pkg/a.py", "  kind: " + kind,
                    "  claim: " + claim, "  why: the run settled it",
                    "  source: seq 1 worker.md; evidence: " + evidence]
                   + list(more))


def kept(tmp_path, *items):
    put(tmp_path, "pkg/a.py", CODE)
    store = factsguard.Store(tmp_path)
    record = factsguard.Record(tmp_path, stamps=[STAMP])
    done = upkeep.maintain(store, record, block(*items), "run-1")
    return store, done


def test_an_anchored_why_keeps_no_unchecked_and_its_check_is_dropped(
        tmp_path):
    store, done = kept(tmp_path, fact(
        "why", "parse raises on an empty line so the caller prints one error",
        "  anchor: pkg/a.py:3-6", SELF_CHECK))
    [written] = store.read()
    assert written.get("unchecked") == ""
    assert written.get("check") == ""
    assert done.dropped == [written.id]
    assert done.record()["checks_dropped"] == [written.id]
    assert done.lines == [
        "- wrote " + written.id + " (pkg/a.py, why): parse raises on an empty"
        " line so the caller prints one error (check dropped: tautology)"]


def test_a_convention_with_no_working_check_is_counted_as_unheld(tmp_path):
    store, done = kept(
        tmp_path,
        fact("convention", "parse raises ValueError on bad input",
             "  anchor: pkg/a.py:3-6", SELF_CHECK),
        fact("convention", "parse splits on whitespace"))
    written = [f.id for f in store.read()]
    assert len(written) == 2
    assert done.unheld == written
    assert done.dropped == []


def test_a_why_with_no_anchor_check_or_stamp_is_written_and_counted(
        tmp_path):
    store, done = kept(tmp_path, fact(
        "why", "parse raises so the caller prints one error line"))
    [written] = store.read()
    assert done.unheld == [written.id]
    assert done.record()["unheld"] == [written.id]


def test_a_decision_held_by_a_ruling_stamp_is_kept(tmp_path):
    store, done = kept(tmp_path, fact(
        "decision", "an empty line is an error, not a skip",
        evidence="decisions.md " + STAMP))
    [written] = store.read()
    assert written.kind == "decision" and written.get("unchecked") == ""
    assert done.unheld == []


def test_a_stamped_decisions_refused_check_is_dropped_and_counted(tmp_path):
    store, done = kept(tmp_path, fact(
        "decision", "an empty line is an error, not a skip",
        "  check: grep -n -E \"def parse|nothing\" pkg/a.py exits 0",
        evidence="decisions.md " + STAMP))
    [written] = store.read()
    assert written.get("check") == "" and written.get("unchecked") == ""
    assert done.record()["checks_dropped"] == [written.id]
    assert done.lines[-1].endswith("(check dropped: " + factsguard.PIPED
                                   + ")")
    assert done.unheld == []


def test_an_anchored_fact_with_a_check_that_holds_keeps_it(tmp_path):
    check = "  check: grep -n -F \"def parse\" pkg/a.py exits 0"
    store, done = kept(tmp_path, fact(
        "why", "parse raises on an empty line", "  anchor: pkg/a.py:4-5",
        check))
    [written] = store.read()
    assert written.get("check") == check.split(": ", 1)[1]
    assert done.dropped == []


def test_a_stored_anchor_held_fact_is_handed_with_no_unchecked_line(
        tmp_path):
    put(tmp_path, "pkg/a.py", CODE)
    put(tmp_path, "facts/pkg/a.py.md", NL.join([
        "## F-0001 live", "scope: pkg/a.py", "kind: why",
        "claim: parse raises on an empty line", "why: the caller counts on it",
        'source: seq 1 worker.md; evidence: pkg/a.py:5 "raise ValueError"',
        "anchor: pkg/a.py:3-6",
        "unchecked: its check was refused: the check only finds the fact's"
        " own anchored line, pkg/a.py:5, so it holds the code's text, not the"
        " claim", ""]))
    [stored] = factsguard.Store(tmp_path).read()
    text = brief.Brief(tmp_path).fact_chunk(stored)
    assert "unchecked:" not in text
    assert "parse raises on an empty line" in text


def test_a_fact_on_a_file_the_run_left_alone_is_a_would_refuse_line(
        tmp_path, monkeypatch):
    import json

    from test_commit_modes import CASES, TESTER, WORKER, a_place
    from test_retro_changes import folders, run_build

    place = a_place(tmp_path / "repo")
    on_report = NL.join([
        "fact:", "  scope: report.py", "  kind: why",
        "  claim: report sorts so the roster prints in name order",
        "  why: the task asks for name order",
        '  source: seq 2 worker.md; evidence: report.py:2 "return'
        ' sorted(names)"', "  anchor: report.py:1-2"])
    on_task = NL.join([
        "fact:", "  scope: tests/test_report.py", "  kind: why",
        "  claim: the start test checks two names in reverse order",
        "  why: the run read it",
        "  source: seq 2 worker.md; evidence: tests/test_report.py:1 \"from"
        " report import report\"", "  anchor: tests/test_report.py:4-5"])
    does = dict(CASES["red first, then the fix"][1])
    does["retro.md"] = ({}, block(on_report, on_task))
    run_build(tmp_path, monkeypatch, place,
              TESTER + WORKER + "retro: true" + NL, does)
    last = json.loads((folders()[-1] / "steps.jsonl").read_text(
        encoding="utf-8").strip().split(NL)[-1])
    written = last["facts"]["written"]
    assert len(written) == 2
    assert last["facts"]["would_refuse"] == [
        {"id": written[1], "scope": "tests/test_report.py"}]
    assert ("- would refuse " + written[1] + ": the run did not touch or"
            " discuss tests/test_report.py") in (folders()[-1] / "retro.md").read_text(
        encoding="utf-8")


@pytest.mark.parametrize("scope", ["{away}/b.py", "{away}/", "../b.py",
                                   "/b.py"])
@pytest.mark.parametrize("kind", ["convention", "nice-to-do"])
def test_a_fact_a_person_scoped_outside_the_place_ends_no_run(
        tmp_path, monkeypatch, fake_cli, scope, kind):
    away = tmp_path / "away"
    put(away, "b.py", "x = 1" + NL)
    place = tmp_path / "place"
    place.mkdir()
    put(place, "pkg/a.py", CODE)
    put(place, "facts/_project.md", NL.join([
        "## F-0001 live", "scope: " + scope.format(away=away.as_posix()),
        "kind: " + kind, "claim: x is one", "why: a person says so",
        "source: by hand", "check: grep -n -F \"x\" pkg/a.py exits 0", ""]))
    a_run(place, monkeypatch, fake_cli, ["planner"], answer("done" + NL),
          task="look at pkg/a.py")
    assert engine.main() == 0


def test_a_scope_that_names_a_file_of_the_place_whole_is_still_watched(
        tmp_path):
    path = put(tmp_path, "pkg/a.py", CODE)
    was = facts.scope_digest(tmp_path, [path.as_posix()])
    assert was != facts.scope_digest(tmp_path, [])
    put(tmp_path, "pkg/a.py", CODE + "x = 1" + NL)
    assert facts.scope_digest(tmp_path, [path.as_posix()]) != was


def test_a_merge_tickets_unchecked_line_is_still_handed(tmp_path):
    put(tmp_path, "tests/test_a.py", "def test_a():" + NL + "    pass" + NL)
    put(tmp_path, "facts/tests/test_a.py.md", NL.join([
        "## F-0001 live", "scope: tests/test_a.py", "kind: nice-to-do",
        "claim: fold test_a into one parametrized test",
        "why: look-alike tests",
        'source: seq 1 tester.md; evidence: tests/test_a.py:1 "def test_a():"',
        "unchecked: a merge ticket", ""]))
    [stored] = factsguard.Store(tmp_path).read()
    assert "  unchecked: a merge ticket" in brief.Brief(
        tmp_path).fact_chunk(stored)
