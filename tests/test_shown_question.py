"""the operator is shown the question as the run wrote it: every line of the
text, to the byte, but the two lines the runner writes for the flow's lead.
each face (the dialog, `said`) holds the shown block as one run of whole
lines, compared with ==; the cites are in it once, and each answer says what
it does."""
import difflib
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import testedits
from agentweft.mcp import server
from agentweft.runner import (asking, events, question, ruling, said, stops,
                              verbs)
from agentweft.runner import run as run_mod

NL = chr(10)
REPO = Path(__file__).resolve().parent.parent
RECORDED = (REPO / "tests" / "fixtures" / "front-1205" / "records"
            / "build-feature-2026-12-05-125748" / "question.md")
SKILL = (REPO / "agentweft" / "integrations" / "claude-code" / "skills"
         / "agentweft" / "SKILL.md")


def dialog(q):
    return server.asking(q)["params"]["message"]


def said_of(q, monkeypatch):
    monkeypatch.setattr(said.door, "of_events", lambda run, since=None: [
        {"seq": 1, "type": events.QUESTION_ASKED, "data": {"question": q}}])
    return said.words_of(q["id"], 1)


def faces(q, monkeypatch):
    return [dialog(q), said_of(q, monkeypatch)]


def run_of(lines, block):
    """-> the index `block` starts at in `lines` as one run of whole lines,
    None when it is not there."""
    for i in range(len(lines) - len(block) + 1):
        if lines[i:i + len(block)] == block:
            return i
    return None


def kept(q, face):
    """the shown block is in `face` as one run of whole lines; in the dialog
    its first line ends the message's first line, after who asks."""
    block = question.shown(q).split(NL)
    lines = face.split(NL)
    if face == dialog(q):
        head = str(q["from"]) + " at " + str(q["step"]) + " asks: "
        assert lines[0] == head + block[0], (block, face)
        assert lines[1:len(block)] == block[1:], (block, face)
        return
    assert run_of(lines, block) is not None, (block, face)


def once(q, face):
    """each cite of `q` is in the face on one line only."""
    for said_ in verbs.parse(q["text"]).cites:
        said_ = said_.strip()
        hits = [l for l in face.split(NL)
                if l.strip() == said_ or l.strip() == "- " + said_]
        assert len(hits) == 1, (said_, hits)


def asked(text, ids, kind=question.NEEDS, edits=False, step="worker.md"):
    return question.shaped("r-1", kind, "worker", step, text, ids, None,
                           edits=edits)


# a closing claim's diff keeps its sign and indent under its own cite


WAS = ("def test_total():" + NL + "    assert total([]) == 0" + NL
       + "    assert total([1]) == 1" + NL)
NOW = ("def test_total():" + NL + "    assert total([]) == 1" + NL
       + "    assert total([1]) == 1" + NL)
TEST_ID = "tests/test_calc.py::test_total"


def closing_claim(monkeypatch):
    """-> the closing claim's question, written by `Run.closing_claim`, the
    one test changed after the operator's answer."""
    edit = types.SimpleNamespace(path="tests/test_calc.py", was=WAS, now=NOW)
    monkeypatch.setattr(testedits, "changes", lambda start: [edit])
    stub = types.SimpleNamespace(
        held_claims={TEST_ID: "worker.md"}, start=object(),
        spec_rulings=lambda: [],
        edits_ruled=lambda found, output="", decided=None: [
            (edit, TEST_ID, "changed", None, None)])
    return run_mod.Run.closing_claim(stub)


def test_a_closing_claim_s_diff_lines_are_shown_whole_under_their_test(
        monkeypatch):
    _, text, record = closing_claim(monkeypatch)
    stopped = {"step": "worker.md", "cause": stops.PARKED, "why": "x",
               "runner": record}
    q = question.of_stop(stopped, "r-1", role="worker", leads=True,
                         question=text)
    want = ["- " + TEST_ID + " - changed, by worker.md", "  @@ -2 +2 @@",
            "  -    assert total([]) == 0", "  +    assert total([]) == 1"]
    for face in faces(q, monkeypatch):
        kept(q, face)
        assert run_of(face.split(NL), want) is not None, face
        once(q, face)


def test_an_option_s_indented_continuation_stays_under_its_option(
        monkeypatch):
    text = NL.join(["NEEDS: which shape?", "OPTIONS:",
                    "- override: change the spec", "  so that it says floats",
                    "- keep ints", "  and round"])
    q = asked(text, [question.ANSWER])
    for face in faces(q, monkeypatch):
        kept(q, face)
        lines = face.split(NL)
        at = lines.index("- override: change the spec")
        assert lines[at + 1] == "  so that it says floats"
        at = lines.index("- keep ints")
        assert lines[at + 1] == "  and round"


# a split, an unread line, a long recommendation and a spec-lines option
# are shown whole


def test_the_recorded_split_park_shows_its_split_recommend_and_size(
        monkeypatch):
    text = RECORDED.read_bytes().decode("utf-8")
    q = asked(text, [question.ANSWER], step="planner.md")
    split, rec, size = text.split(NL)[1], text.split(NL)[4], \
        text.split(NL)[5]
    assert split.startswith("SPLIT: ") and rec.startswith("RECOMMEND: none")
    assert size.startswith("SIZE: ")
    for face in faces(q, monkeypatch):
        kept(q, face)
        lines = face.split(NL)
        for line in (split, rec, size):
            assert lines.count(line) == 1, line
        once(q, face)


def test_a_step_s_unread_split_line_is_shown(monkeypatch):
    output = NL.join(["NEEDS: which total?", "SPLIT - the words read as one"
                      " sum, or as a running total"])
    stub = types.SimpleNamespace(lead="planner.md")
    text, _ = asking.needs_risk(stub, "worker.md", "NEEDS: which total?",
                                output)
    unread = [l for l in text.split(NL) if l.startswith("UNREAD: ")]
    assert unread
    q = asked(text, [question.ANSWER])
    for face in faces(q, monkeypatch):
        kept(q, face)
        for line in unread:
            assert line in face.split(NL)


def test_a_long_recommendation_is_never_cut(monkeypatch):
    rec = ("keep total an int and round each float the way SPEC.md:3 says,"
           " half to even, so sums of money never drift by a cent over a long"
           " list of entries, and say so in the docs")
    assert len(rec) >= 160
    text = ruling.red_asks("worker.md", "calc.py:2 already sums",
                           ["calc.py:2"], {"recommend": rec, "size": "small"})
    q = asked(text, [question.ANSWER, question.CLOSE])
    for face in faces(q, monkeypatch):
        kept(q, face)
        lines = face.split(NL)
        assert "RECOMMEND: " + rec in lines
        assert sum(1 for l in lines if l.endswith(rec)) == 1
        assert not any(l.endswith("...") for l in lines)


def test_the_spec_lines_option_is_shown_whole(monkeypatch):
    text = ruling.question_of_spec_lines(
        "implementer.md", [("SPEC.md", 3, "sums are ints", "sums are floats")])
    last = "- anything else is told to implementer.md, which runs again: to" \
        " keep the spec as it was, say put it back"
    assert last in text.split(NL)
    q = asked(text, [question.ANSWER])
    for face in faces(q, monkeypatch):
        kept(q, face)
        assert last in face.split(NL)


# the first no-red park offers close, which the runner takes


def red_text(step="worker.md"):
    return ruling.red_asks(step, "calc.py:2 already sums", ["calc.py:2"],
                           {"recommend": "close it", "size": "none"})


def test_a_first_no_red_park_offers_close():
    text = red_text()
    stopped = {"step": "worker.md", "cause": stops.PARKED, "why": "x"}
    led = question.of_stop(stopped, "r-1", leads=True, question=text)
    alone = question.of_stop(stopped, "r-1", leads=False, question=text)
    assert question.ids_of(led) == ["answer", "close", "override",
                                    "you-decide"]
    assert question.ids_of(alone) == ["answer", "close", "override"]
    assert question.compose(led, "close") == ruling.CLOSE
    pick = ruling.close_pick("worker.md", text)
    assert pick(question.compose(led, "close", "it holds"))[0] == ruling.CLOSE
    assert pick(question.compose(led, "close"))[0] == ruling.CLOSE
    other = question.of_stop(stopped, "r-1", leads=True,
                             question="NEEDS: which colour?")
    assert question.ids_of(other) == ["answer", "you-decide"]


def test_the_lead_s_two_lines_are_hidden_only_where_close_is_offered():
    text = red_text()
    lines = text.split(NL)
    lead_line = [l for l in lines if l.startswith("- anything else the flow")]
    note = [l for l in lines if l.startswith("the run ends with no change")]
    assert len(lead_line) == 1 and len(note) == 1
    offered = asked(text, [question.ANSWER, question.CLOSE])
    shown = question.shown(offered).split(NL)
    assert lead_line[0] not in shown and note[0] not in shown
    assert "- " + ruling.CLOSE in shown
    plain = asked(text, [question.ANSWER])
    shown = question.shown(plain).split(NL)
    assert lead_line[0] not in shown and note[0] in shown


# the faces


def test_each_face_lists_every_answer_with_what_it_does(monkeypatch):
    stopped = {"step": "worker.md", "cause": stops.PARKED, "why": "x"}
    q = question.of_stop(stopped, "r-1", role="worker", leads=True,
                         question=red_text())
    words = said_of(q, monkeypatch).split(NL)
    at = words.index("answers:")
    for n, o in enumerate(q["options"], 1):
        assert words[at + n] == "  " + o["id"] + " - " + o["label"] + ": " \
            + o["effect"]
    message = server.asking(q)["params"]["message"].split(NL)
    for o in q["options"]:
        assert message.count(o["label"] + ": " + o["effect"]) == 1, o


def test_the_cites_are_shown_once(monkeypatch):
    text = ruling.question_of_conflict(["SPEC.md:4"], ["the button is blue"],
                                       "make it red")
    q = asked(text, [question.OVERRIDE, question.REQUEST],
              kind=question.CONFLICT)
    assert q["cites"]
    for face in faces(q, monkeypatch):
        kept(q, face)
        once(q, face)


def test_agentweft_questions_prints_the_record_whole(monkeypatch, capsys):
    from agentweft.runner import door, doorcli

    text = red_text()
    q = asked(text, [question.ANSWER, question.CLOSE])
    monkeypatch.setattr(door, "questions", lambda run: [q])
    monkeypatch.setattr(sys, "argv", ["agentweft", "questions", "r-1"])
    assert doorcli.cmd_questions() == 0
    out = capsys.readouterr().out.replace("\r\n", NL)
    assert out == "r-1  needs  " + text + NL
    assert sum(1 for l in out.split(NL)
               if any(p.fullmatch(l) for p in question.PROTOCOL)) == 2


def test_skill_item_7_prints_said_in_one_fenced_block():
    text = SKILL.read_bytes().decode("utf-8")
    item = text[text.index(NL + "7. "):text.index(NL + "8. ")]
    flat = " ".join(item.split())
    assert "print `said` as it is, every line, inside one fenced code block" \
        in flat
