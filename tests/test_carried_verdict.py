"""a start test file whose text is not kept, since it may hold a secret, was
read by the leg that still had it. what that leg's test-edits check passed
stays passed in a later one while the file holds the same bytes; any other
change to it is still asked about, and the question then offers no answer that
asks for a text nobody kept."""
import json
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import rulings, snapshot, testedits
from agentweft.orchestrate import decisions, park
from agentweft.runner import manifest, question, stops, summary
import test_test_edits as te
from test_commit_modes import read
from test_commits_never import code_written, leg
from test_record_secrets import (LOGIN, REL, holders, place,  # noqa: F401
                                 red_written)
from test_red_order import a_flow

NL = chr(10)
LOOSER = NL + NL + "def test_more():" + NL + "    assert True" + NL
WORDS = "put them back"


def first_leg(tmp_path, monkeypatch, where):
    """-> the folder of a leg whose tester added a test to a file with a
    login the check passed, and whose worker did nothing."""
    _, _, folder = leg(tmp_path, monkeypatch, where, {
        "tester.md": red_written, "worker.md": lambda p: ""})
    assert REL + ": 1 test added, none the run started with changed" in read(
        folder / "gates.md")
    return folder


def changed_again(where):
    said = code_written(where)
    with open(where / REL, "a", encoding="utf-8") as f:
        f.write(LOOSER)
    return said


def parked(tmp_path, monkeypatch, where):
    """-> the folder of a second leg parked on the file changed once more."""
    first = first_leg(tmp_path, monkeypatch, where)
    code, _, second = leg(tmp_path, monkeypatch, where, {
        "worker.md": changed_again}, "--resume", first.name)
    assert code == stops.exit_code(stops.PARKED)
    return second


def test_what_a_leg_passed_is_passed_in_the_one_that_picks_it_up(
        tmp_path, monkeypatch, place):  # noqa: F811
    first = first_leg(tmp_path, monkeypatch, place)
    state = json.loads(read(first / rulings.FILE))["state"]
    assert state["tests_passed"] == {
        REL: snapshot._sha((place / REL).read_bytes())}
    code, sent, second = leg(tmp_path, monkeypatch, place, {
        "worker.md": code_written}, "--resume", first.name)
    assert (code, [step for step, _ in sent]) == (0, ["worker.md"])
    assert REL + ": " + testedits.PASSED in read(second / "gates.md")
    assert "- start test " + REL + ": " + testedits.PASSED in read(
        second / "handoff.md")
    assert holders(first) == holders(second) == []


def test_a_ruling_that_let_a_start_test_change_is_named_by_each_later_leg(
        tmp_path, monkeypatch):
    where = te.a_place(tmp_path / "repo", baseline=te.WRONG)
    rel = "tests/test_report.py"
    (where / rel).write_text(LOGIN + NL + te.module(te.WRONG),
                             encoding="utf-8")
    decisions.record(where, "test_alphabetical asserted the input order",
                     "the spec asks for sorted output")
    [ruled] = decisions.read(where)
    a_flow(tmp_path, "build", te.TESTER + te.WORKER)

    def tester(p):
        (p / rel).write_text(LOGIN + NL + te.module(te.RIGHT, te.COUNT),
                             encoding="utf-8")
        return te.TESTER_SAID
    _, _, folder = leg(tmp_path, monkeypatch, where, {
        "tester.md": tester, "worker.md": lambda p: ""})
    for does in (lambda p: "", code_written):
        code, _, folder = leg(tmp_path, monkeypatch, where, {
            "worker.md": does}, "--resume", folder.name)
        let = (testedits.PASSED + "{0}, changed there: " + te.ID + " ("
               + testedits.CHANGED + ") <- ruling " + summary.stamp(ruled))
        assert "- start test " + rel + ": " + let.format(
            " (" + testedits.NAME + ")") in read(folder / "handoff.md")
    assert code == 0
    assert rel + ": " + let.format("") in read(folder / "gates.md")


@pytest.mark.parametrize("let, said", [
    ([], ", no ruling needed"),
    (None, "; whether a ruling let it change is not kept")])
def test_no_ruling_is_said_only_when_the_earlier_leg_kept_that(let, said):
    row = testedits.Row(REL, REL, "", testedits.CARRIED, None, "", 0, REL, let)
    assert summary.edit_line(row).endswith("(" + testedits.NAME + ")" + said)


def test_another_change_to_it_still_asks_and_offers_no_put_back(
        tmp_path, monkeypatch, place):  # noqa: F811
    second = parked(tmp_path, monkeypatch, place)
    asked = read(second / "question.md")
    assert REL + " - not compared, " + snapshot.NOT_KEPT in asked
    assert "- override: " in asked and WORDS not in asked
    pages = read(second / "handoff.md") + read(second / "gates.md")
    assert WORDS not in pages and "put each" not in pages
    record = manifest.load(second)
    for leads in (False, True):
        q = question.of_stop(record.data["stopped"], second.name, leads=leads,
                             question=record.question)
        assert question.ids_of(q) == [question.OVERRIDE]


@pytest.mark.parametrize("answer", [WORDS, "you decide"])
def test_an_answer_nobody_can_carry_out_decides_nothing(
        tmp_path, monkeypatch, capsys, place, answer):  # noqa: F811
    second = parked(tmp_path, monkeypatch, place)
    capsys.readouterr()
    code, sent, _ = leg(tmp_path, monkeypatch, place, {}, "--resume",
                        second.name, "--answer", answer)
    out = capsys.readouterr().out
    assert (code, sent) == (stops.exit_code(stops.PARKED), [])
    assert "decides nothing" in out and park.PUT_BACK not in out


def test_an_override_lets_that_change_stand_to_the_end(
        tmp_path, monkeypatch, place):  # noqa: F811
    second = parked(tmp_path, monkeypatch, place)
    code, _, third = leg(tmp_path, monkeypatch, place, {
        "worker.md": code_written}, "--resume", second.name, "--answer",
        "override: " + REL + " takes one more test")
    assert code == 0, read(third / "why.md")


@pytest.fixture
def start(tmp_path, place):  # noqa: F811
    snapshot.take(place).save(tmp_path / "run")
    red_written(place)
    return snapshot.load(tmp_path / "run")


def test_a_file_is_passed_at_that_content_alone(start, place):  # noqa: F811
    [edit] = testedits.changes(start)
    assert edit.unread and edit.items
    start.passed = {REL: snapshot._sha((place / REL).read_bytes())}
    [edit] = testedits.changes(start)
    assert edit.carried and not edit.items
    assert testedits.passed([edit], []).detail == REL + ": " + testedits.PASSED
    [row] = testedits.verdicts([edit], [])
    assert row.verdict == testedits.CARRIED
    (place / REL).write_text(LOGIN + LOOSER, encoding="utf-8")
    assert testedits.changes(start)[0].unread
    (place / REL).unlink()
    assert testedits.changes(start)[0].unread


def test_a_verdict_says_nothing_of_a_file_whose_text_is_known(start,
                                                              place):  # noqa: F811
    rel = "tests/test_report.py"
    (place / rel).write_text("def test_other():" + NL + "    assert True" + NL,
                             encoding="utf-8")
    start.passed = {rel: snapshot._sha((place / rel).read_bytes())}
    assert [e.path for e in testedits.changes(start) if e.items] == [REL, rel]


def test_a_carried_verdict_in_another_form_is_not_taken(tmp_path, place,
                                                        start):  # noqa: F811
    from agentweft.runner import asking
    from test_state_secrets import Leg

    run = Leg(place, tmp_path / "leg", start)
    run.kept.state = {"tests_passed": {REL: 1}}
    asking.carry_state(run)
    assert not hasattr(run, "state_unread") and start.passed == {}
    assert testedits.changes(start)[0].unread
