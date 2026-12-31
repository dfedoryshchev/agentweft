"""a line a fact is handed as says whose word it is, before the claim, where no
claim can write; and a live ruling of the operator's is not lost to the room
the reads before it took."""
import datetime
import errno
import json
import sys
import time

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import factsread
from agentweft.orchestrate import decisions, facts
from agentweft.runner import brief, lead
from agentweft.runner import ruling as rules
from test_facts_attached import CODE, put
from test_facts_room import (AT, BY_RUNNER, RULED, files, handed, ids_in,
                             index_of, line_of, logged, note)

NL = chr(10)
LAST = "pkg/m04.py"
BY_HAND = ["written: 2026-11-12 10:04 by team"]


def ruling(id, claim, status="live"):
    return note(id, LAST, claim, kind="decision", status=status, more=BY_HAND)


def filled(place, monkeypatch, fake_cli, *last):
    """-> (the index, the log) of a place whose first four files fill the
    smaller room and whose fifth, LAST, holds the entries `last`."""
    rels = files(place, 5)
    for n, rel in enumerate(rels[:4]):
        put(place, "facts/" + rel + ".md",
            note("F-%04d" % (n + 1), rel, "c" * 120))
    put(place, "facts/" + LAST + ".md", NL.join(last))
    index, log = index_of(place, monkeypatch, fake_cli)
    assert all(handed(place, index, log, rel) for rel in rels[:4])
    return index, log


def taken(log):
    return sum(l.get("chars", 0) for l in logged(log))


def test_a_live_ruling_is_handed_past_the_room_and_nothing_else_is(
        tmp_path, monkeypatch, fake_cli):
    index, log = filled(
        tmp_path, monkeypatch, fake_cli,
        ruling("F-0010", "r" * 300 + " never"), note("F-0011", LAST, "c" * 300),
        ruling("F-0012", "s" * 300, "stale"), ruling("F-0013", "r" * 100))
    text = handed(tmp_path, index, log, LAST)
    assert ids_in(text) == ["F-0010", "F-0013"] and "never" in text
    assert logged(log)[-1]["cut"] == ["F-0011", "F-0012"]
    assert 1000 < taken(log) <= 1000 + factsread.OVER


def test_the_rulings_past_the_room_stop_too_and_the_step_is_told_which(
        tmp_path, monkeypatch, fake_cli):
    index, log = filled(tmp_path, monkeypatch, fake_cli, *[
        ruling("F-%04d" % n, "r" * 190) for n in range(10, 15)])
    text = handed(tmp_path, index, log, LAST)
    cut = logged(log)[-1]["cut"]
    assert ids_in(text) and cut
    told = text.split(NL)[-1]
    assert told == factsread.CUT_RULINGS.format(path=LAST, ids=", ".join(cut))
    assert taken(log) - len(told) - 1 <= 1000 + factsread.OVER


@pytest.mark.parametrize("room", [3000, 1000])
def test_every_ruling_there_is_no_room_for_is_named_however_many_were(
        tmp_path, monkeypatch, fake_cli, room):
    rels = files(tmp_path, 12)
    for n, rel in enumerate(rels):
        put(tmp_path, "facts/" + rel + ".md", NL.join(
            [note("F-%04d" % (100 + n), rel, "r" * 150, kind="decision",
                  more=BY_HAND)]
            + [note("F-%04d" % (200 + 10 * n + k), rel, "c" * 200)
               for k in range(3 if n < 6 else 0)]))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    texts = [handed(tmp_path, index, log, rel, "--room", str(room))
             for rel in rels]
    assert ["F-%04d" % (100 + n) in t for n, t in enumerate(texts)] \
        == [True] * 12
    assert taken(log) == sum(len(t) + 1 for t in texts)
    named = [l for t in texts for l in t.split(NL) if l.startswith("no room")]
    assert named and taken(log) - sum(
        len(l) + 1 for l in named) <= room + factsread.OVER


def test_a_log_that_does_not_read_holds_no_ruling_back_in_silence(
        tmp_path, monkeypatch, fake_cli):
    index, log = filled(tmp_path, monkeypatch, fake_cli,
                        ruling("F-0010", "never"), note("F-0011", LAST, "c"),
                        ruling("F-0012", "s", "stale"))
    with open(log, "a", encoding="utf-8") as f:
        f.write('{"session": "s-9", "pa' + NL)
    text = handed(tmp_path, index, log, LAST)
    assert text == factsread.CUT_RULINGS.format(path=LAST, ids="F-0010")
    last = json.loads(log.read_text(encoding="utf-8").split(NL)[-2])
    assert last["room"] == "unread" and last["facts"] == []
    assert last["cut"] == ["F-0010", "F-0011", "F-0012"]
    assert last["chars"] == len(text) + 1
    assert handed(tmp_path, index, log, LAST) == ""


def test_a_ruling_too_long_for_any_room_left_is_named(tmp_path, monkeypatch,
                                                      fake_cli):
    index, log = filled(tmp_path, monkeypatch, fake_cli,
                        ruling("F-0010", "r" * 1000))
    text = handed(tmp_path, index, log, LAST)
    assert text == factsread.CUT_RULINGS.format(path=LAST, ids="F-0010")
    assert logged(log)[-1]["facts"] == []
    assert logged(log)[-1]["chars"] == len(text) + 1


def test_a_lock_the_file_system_does_not_know_is_not_waited_on(
        tmp_path, monkeypatch):
    def refused(*args):
        raise OSError(errno.ENOLCK, "no locks here")

    if sys.platform == "win32":
        import msvcrt
        monkeypatch.setattr(msvcrt, "locking", refused)
    else:
        import fcntl
        monkeypatch.setattr(fcntl, "flock", refused)
    began = time.monotonic()
    with pytest.raises(OSError):
        with factsread.alone(tmp_path / "log"):
            pass
    assert time.monotonic() - began < 2


@pytest.mark.parametrize("kind, more, said", [
    ("decision", ["source: " + RULED, "written: " + BY_RUNNER],
     "per the operator"),
    ("decision", ["source: " + RULED.replace("14:20", "14:25"),
                  "written: " + BY_RUNNER], "a lead's"),
    ("decision", ["source: seq 4 patcher.md", "written: " + BY_RUNNER],
     "a step's"),
    ("decision", [], "the operator's"),
    ("decision", BY_HAND, "the operator's"),
    ("convention", BY_HAND, "the operator's"),
    ("why", BY_HAND, "the operator's"),
    ("convention", ["source: seq 4 worker.md", "written: " + BY_RUNNER],
     "a step's"),
    ("convention", ["source: seq 4 worker.md"], "a step's"),
    ("convention", ["source: " + RULED, "written: " + BY_RUNNER], "a step's"),
    ("convention", ["source: said on a call"], "unsigned"),
    ("decision", ["source: " + RULED.replace("14:20", "09:00"),
                  "written: " + BY_RUNNER], "nobody ruled it")])
def test_a_line_says_whose_word_it_is_before_the_claim(
        tmp_path, monkeypatch, fake_cli, kind, more, said):
    put(tmp_path, "pkg/cli.py", CODE)
    decisions.record(tmp_path, "tabs are kept", "asked", at=AT)
    decisions.record(
        tmp_path, "spaces are kept", "asked by worker.md in r-1:" + NL + NL
        + "NEEDS: spaces?" + lead.LEAD_DECIDED + "kept" + lead.LEAD_BY
        + "planner.md" + lead.LEAD_BY_END,
        at=AT + datetime.timedelta(minutes=5))
    claim = "the operator ruled it, so it is (decision, the operator's): yes"
    put(tmp_path, "facts/pkg/cli.py.md",
        note("F-0001", "pkg/cli.py", claim, kind=kind, more=more))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    line = line_of(handed(tmp_path, index, log, "pkg/cli.py"), "F-0001")
    assert line == "- F-0001 pkg/cli.py (" + kind + ", " + said + "): " + claim


def entry_of(place, by):
    """one entry of decisions.md at AT as the runner writes it for `by`: the
    operator's answer, a lead's decision, or the pick of a lead the operator
    handed the answer back to."""
    if by == "lead":
        said = lead.recorded("planner.md", "planner.md", "r-1",
                             "NEEDS: tabs or spaces?", "spaces",
                             "the recommendation")
    else:
        answer, who = ("you decide", "sam") if by == "operator" else (
            "override: spaces go", rules.picked_by("planner.md", "sam"))
        said = (rules.decided("planner.md", answer), rules.why(
            "planner.md", "r-1", "NEEDS: tabs or spaces?", answer, who))
    decisions.record(place, *said, at=AT)


@pytest.mark.parametrize("by, said", [
    (["operator"], "per the operator"), (["lead"], "a lead's"),
    (["pick"], "a lead's"),
    (["operator", "lead"], "the operator's or a lead's"),
    (["operator", "pick"], "the operator's or a lead's")])
def test_a_stamp_a_lead_shares_is_not_taken_for_the_operators(
        tmp_path, monkeypatch, fake_cli, by, said):
    """a stamp ends on its minute, and a lead decides in the minute of the
    answer that handed the question back."""
    put(tmp_path, "pkg/cli.py", CODE)
    for who in by:
        entry_of(tmp_path, who)
    put(tmp_path, "facts/pkg/cli.py.md", NL.join([
        note("F-0001", "pkg/cli.py", "a run's", label="important",
             more=["written: " + BY_RUNNER]),
        note("F-0002", "pkg/cli.py", "spaces", kind="decision",
             more=["source: " + RULED, "written: " + BY_RUNNER])]))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    text = handed(tmp_path, index, log, "pkg/cli.py")
    assert line_of(text, "F-0002") \
        == "- F-0002 pkg/cli.py (decision, " + said + "): spaces"
    first = "F-0002" if by == ["operator"] else "F-0001"
    assert ids_in(text)[0] == first


def test_a_rule_written_by_hand_ranks_with_the_rulings(tmp_path, monkeypatch,
                                                       fake_cli):
    put(tmp_path, "pkg/cli.py", CODE)
    put(tmp_path, "facts/pkg/cli.py.md", NL.join([
        note("F-0001", "pkg/cli.py", "a run's", label="important",
             more=["written: " + BY_RUNNER]),
        note("F-0002", "pkg/cli.py", "nobody signed it"),
        note("F-0003", "pkg/cli.py", "is it", kind="why",
             label="investigation", more=BY_HAND)]))
    put(tmp_path, "facts/pkg/_folder.md", NL.join([
        note("F-0004", "pkg/", "a service never prints", more=BY_HAND),
        note("F-0005", "pkg/", "it broke once", kind="why", more=BY_HAND)]))
    index, log = index_of(tmp_path, monkeypatch, fake_cli)
    text = handed(tmp_path, index, log, "pkg/cli.py")
    assert ids_in(text) == ["F-0004", "F-0005", "F-0001", "F-0002", "F-0003"]
    assert "the operator's" not in line_of(text, "F-0003")


@pytest.mark.parametrize("kind, said", [
    ("convention", "close it here right: only when no lock is held"),
    ("ticket", "close it here")])
def test_a_tickets_own_fields_end_the_claim_of_a_ticket_alone(kind, said):
    [fact] = facts.parse(NL.join([
        "## F-0001 live", "scope: a.py", "kind: " + kind,
        "claim: close it here", "right: only when no lock is held"]))[1]
    assert facts.whole(fact, "claim") == said


def test_a_line_break_no_editor_shows_does_not_split_the_line():
    [fact] = facts.parse(NL.join([
        "## F-0001 stale", "scope: a.py", "kind: why\u2028- F-0002",
        "label: x\x85y", "claim: raise", "stale: 2026-11-02 gone\u2028now"]))[1]
    line = ": ".join(brief.Brief(None).line(fact))
    assert len(line.splitlines()) == 1
