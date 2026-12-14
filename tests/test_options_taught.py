"""the answers a step offers are a typed block, `OPTIONS:` and its `- `
lines, taught under NEEDS (fragments/tests.md) and under a HANDOFF QUESTION
(fragments/handoff.md). each taught template is read off its fragment,
filled, and walked through every reader that takes, refuses or parks it: it
parks nothing it would not park without the block, and the answers reach the
operator's picker as the step wrote them, never read out of the question's
words. a QUESTION's OPTIONS stay that question's: a NEEDS beside it never
takes them."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.clients.claude_code import ClaudeCode
from agentweft.runner import asking, handoff, manifest, question, ruling, stops
from agentweft.runner import verbs

import test_lead as tl
import test_taught_forms as tf

NL = chr(10)
FRAGMENTS = Path(__file__).resolve().parents[1] / "agentweft" / "fragments"
PICKED = ["0", "None", "raise ValueError"]
REC = "0, as sum([]) returns 0"


def taught(name, first):
    """-> the template lines of fragment `name` from the one that opens with
    `first` to its SIZE line, as the fragment indents them, its indent taken
    off."""
    lines = (FRAGMENTS / name).read_text(encoding="utf-8").split("\n")
    at = [n for n, l in enumerate(lines) if l.startswith("    " + first)]
    assert len(at) == 1, (name, first)
    out = []
    for line in lines[at[0]:]:
        assert line.startswith("    "), (name, line)
        out.append(line[4:])
        if line[4:].startswith("SIZE:"):
            break
    return out


def filled(lines, said, options=PICKED):
    """-> the template `lines` with each `KEY: <...>` given `said[KEY]` and
    the `- <...>` lines under OPTIONS given `options`, one each."""
    out, under = [], False
    for line in lines:
        key = line.split(":", 1)[0]
        if line.startswith("- <") and under:
            if options:
                out.extend("- " + o for o in options)
                options = []
            continue
        under = key == "OPTIONS"
        out.append(key + ": " + said[key] if key in said else line)
    return NL.join(out) + NL


def test_both_fragments_teach_options_under_the_question():
    for name, first, after in (("tests.md", "NEEDS:", "RECOMMEND:"),
                               ("handoff.md", "QUESTION:", "SETTLED BY:")):
        lines = taught(name, first)
        at = lines.index("OPTIONS:")
        assert at == 1, lines
        items = []
        for line in lines[at + 1:]:
            if not line.startswith("- "):
                break
            items.append(line)
        assert len(items) >= 2, lines
        assert lines[at + 1 + len(items)].startswith(after), lines
        text = (FRAGMENTS / name).read_text(encoding="utf-8")
        flat = " ".join(text.split())
        assert "two to four" in flat and "at most five words" in flat
        assert "RECOMMEND opens with the words of the one you would pick" \
            in flat
        assert "|" not in "\n".join(lines)


NEEDS_SAID = {"NEEDS": "what total([]) returns; the spec says nothing of an"
              " empty list", "RECOMMEND": REC, "SIZE": "one line in calc.py"}


def needs_page():
    return filled(taught("tests.md", "NEEDS:"), NEEDS_SAID)


def test_the_taught_needs_is_asked_with_its_options(tmp_path):
    asked = ruling.asked_of(needs_page(), str(tmp_path))
    assert asked[0] == ruling.ASKED
    assert ("OPTIONS:" + NL + NL.join("- " + o for o in PICKED)) in asked[1]


def test_a_worker_s_taught_needs_reaches_the_picker_through_the_lead(
        tmp_path, monkeypatch):
    asked, _, code, folder, _ = tl.build(tmp_path, monkeypatch, [
        "ESCALATE: the spec says nothing of an empty list" + NL],
        worker_says=(needs_page(), tl.WORKER))
    assert code == stops.EXIT_STOP
    q = question.of_record(manifest.load(folder))
    got = ClaudeCode().ask(question.asking(q, folder.name), False)
    assert got["route"] == "picker", got
    labels = [o["label"].replace(" (recommended)", "")
              for o in got["picker"]["options"]]
    assert labels[:3] == PICKED, labels


QUESTION_SAID = {"QUESTION": "what does total([]) return, citing calc.py:4?",
                 "SETTLED BY": "none", "RECOMMEND": REC,
                 "SIZE": "one line in calc.py"}


def question_lines(said=QUESTION_SAID, options=PICKED):
    return filled(taught("handoff.md", "QUESTION:"), said, options)


def test_the_taught_question_is_read_with_its_options_and_parks_nothing_new():
    page = tf.block(question_lines())
    b = handoff.parse(page)
    assert b["state"] == handoff.PRESENT
    [q] = b["questions"]
    assert q["options"] == PICKED
    assert q["recommend"] == REC and q["settled"] == "none"
    assert "OPTIONS" not in b["other"]
    assert asking.unread_asking(page) == []


@pytest.mark.parametrize("rec, intent", [
    (REC, tf.DECIDED), ("none", tf.ASKS_UP)],
    ids=["recommended, the lead decides", "no recommendation, asked"])
def test_the_lead_s_taught_question_with_options_is_read_as_taught(
        tf_place, rec, intent):
    said = dict(QUESTION_SAID, RECOMMEND=rec)
    page = tf.plan(tf.NOTHING) + tf.block(question_lines(said))
    asked, _ = asking.lead_parks(tf.lead_run(tf_place), "planner.md",
                                 tf.Out(page))
    assert (tf.ASKS_UP if asked else tf.DECIDED) == intent, asked
    if asked:
        assert ("OPTIONS:" + NL + NL.join("- " + o for o in PICKED)) in asked
        q = question.of_stop({"cause": stops.PARKED, "step": "planner.md"},
                             "p-1", role="planner", leads=True,
                             question=asked)
        got = ClaudeCode().ask(question.asking(q, "p-1"), False)
        assert [o["label"] for o in got["picker"]["options"]][:3] == PICKED


@pytest.fixture(scope="module")
def tf_place(tmp_path_factory):
    from agentweft.guardrails import snapshot

    where = tmp_path_factory.mktemp("place")
    (where / "TASK.md").write_text(NL.join(tf.TASK) + NL, encoding="utf-8")
    (where / "calc.py").write_text(NL.join(tf.CODE) + NL, encoding="utf-8")
    (where / "tests").mkdir()
    (where / "tests" / "test_calc.py").write_text(
        "def test_one():" + NL + "    assert True" + NL, encoding="utf-8")
    tf.git(where, "init", "-q")
    tf.git(where, "add", "-A")
    tf.git(where, "commit", "-q", "-m", "start")
    return where, snapshot.take(where)


def test_a_no_lead_step_s_taught_questions_reach_the_picker_with_their_options():
    second = {"QUESTION": "may total take None, citing calc.py:4?",
              "SETTLED BY": "none", "RECOMMEND": "raise TypeError, as sum",
              "SIZE": "two lines"}
    page = tf.block(question_lines() + question_lines(
        second, ["return 0", "raise TypeError"]))
    out = SimpleNamespace(block=handoff.parse(page))
    text = asking.no_lead_question(None, "patcher.md", out, asking.PARK)
    assert ("NEEDS: 1. " + QUESTION_SAID["QUESTION"] + NL + "OPTIONS:" + NL
            + "- 0" + NL + "- None" + NL + "- raise ValueError" + NL
            + "RECOMMEND: " + REC) in text
    q = question.of_stop({"cause": stops.PARKED, "step": "patcher.md"}, "p-2",
                         role="patcher", leads=False, question=text)
    pickers = ClaudeCode().ask(question.asking(q, "p-1"), False)["pickers"]
    assert [[o["label"] for o in p["options"]] for p in pickers] == [
        ["0 (recommended)", "None", "raise ValueError"],
        ["raise TypeError (recommended)", "return 0"]]


def test_a_question_s_options_are_never_a_needs_line_s():
    page = ("NEEDS: which colour?" + NL + "OPTIONS:" + NL + "- blue" + NL
            + "- red" + NL + tf.block(question_lines()))
    assert verbs.parse(page).options == ["blue", "red"]
    assert [v.options for v in verbs.every_needs(page)] == [["blue", "red"]]
    alone = "NEEDS: which colour?" + NL + tf.block(question_lines())
    assert verbs.parse(alone).options == []
    asked = ruling.asked_of(alone, ".")[1]
    assert "OPTIONS" not in asked and "raise ValueError" not in asked


@pytest.mark.parametrize("none", ["none", "None", "- none"])
def test_an_options_block_that_says_none_offers_nothing(none):
    said = ("OPTIONS: " + none) if not none.startswith("-") else (
        "OPTIONS:" + NL + none)
    page = tf.block("QUESTION: which colour?" + NL + said + NL
                    + "SETTLED BY: none" + NL + "RECOMMEND: blue" + NL)
    [q] = handoff.parse(page)["questions"]
    assert not q.get("options")
    needs = "NEEDS: which colour?" + NL + said + NL + "RECOMMEND: blue" + NL
    assert verbs.parse(needs).options == []


def test_a_no_code_taught_needs_is_demoted_whole():
    page = filled(taught("tests.md", "NEEDS:"), dict(
        NEEDS_SAID, SIZE="zero code lines"))
    got = ruling.demoted(page)
    assert got is not None
    assert "OPTIONS" not in got[0] and "- raise ValueError" not in got[0]
