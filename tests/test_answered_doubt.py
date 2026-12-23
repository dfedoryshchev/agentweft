"""a step asked, the operator answered, and the step ran again on the answer:
what it noted beside its question is open only when it says it again. the
recorded run's worker noted that its test took any return value, was answered
`return 0`, wrote the test again with that value and noted no doubt, and the
end still told the operator that any return value turned the test green. the
pages are the recorded ones, cut, replayed on the shipped fix-with-test."""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
import test_golden as golden
from agentweft.clients.claude_code import render
from agentweft.runner import summary

NL = chr(10)
CALC = NL.join(["def total(xs):", "    result = xs[0]", "    for x in xs[1:]:",
                "        result += x", "    return result", ""])
FIXED = CALC.replace("    result = xs[0]", "    if len(xs) == 0:" + NL
                     + "        return 0" + NL + "    result = xs[0]")
ANY = NL.join(["from calc import total", "", "",
               "def test_total_of_empty_list_does_not_raise_index_error():",
               "    total([])", ""])
ZERO = NL.join(["from calc import total", "", "",
                "def test_total_of_empty_list_is_zero():",
                "    assert total([]) == 0", ""])
DOUBT = ("the test alone does not pin the operator's answer: any return value"
         " turns it green")
UNSEEN = "calc.py on a list of lists - not run"
ASK = ["QUESTION: What should `total([])` do, given that calc.py:2 reads"
       " `xs[0]`?", "OPTIONS:", "- return 0", "- return None",
       "SETTLED BY: none", "RECOMMEND: return 0", "SIZE: a few lines"]


def page(test, doubts=("none",), unseen=("none",), ask=("QUESTION: none",)):
    return NL.join(
        ["FAILS: IndexError: list index out of range", "TEST: test_calc.py", "",
         test, "HANDOFF", "DID:", "- wrote the failing test", "VERIFIED:",
         "- none", "NOT VERIFIED:"] + ["- " + u for u in unseen]
        + ["ASSUMED:", "- none", "DOUBTS:"] + ["- " + d for d in doubts]
        + list(ask) + ["MUST NOT MISS:", "- none", "TRIED:", "- none", "READ:",
                       "- calc.py:1-5 - the whole of `total`", "END HANDOFF",
                       ""])


ASKED = golden.say(page(ANY, [DOUBT], [UNSEEN], ASK), {"test_calc.py": ANY})
PATCH = golden.say("TEST: test_calc.py" + NL + golden.block(
    "total([]) returns 0", "the suite | cmd: python -m pytest -q | saw: 1"
    " passed"), {"calc.py": FIXED})
ANSWERED = [[], ["--resume", golden.LAST, "--answer", "return 0"]]


@pytest.fixture
def head(tmp_path, monkeypatch, capsys):
    """-> head(worker's pages, legs): the lines of the newest leg's
    handoff."""
    def go(*pages, legs=ANSWERED):
        got = golden.replay("fix-with-test", {
            "place": {"calc.py": CALC}, "git": True, "legs": legs,
            "args": ["--task", "total([]) raises IndexError"],
            "answers": {"worker.md": list(pages), "patcher.md": [PATCH]}},
            tmp_path, monkeypatch, capsys)
        lines = got["handoff"]
        at = [n for n, l in enumerate(lines) if l.startswith("# ")][-1]
        return lines[at:]
    return go


def above(lines):
    return lines[:lines.index("## full record")]


def earlier(lines):
    if summary.SUPERSEDED not in lines:
        return []
    out = lines[lines.index(summary.SUPERSEDED) + 1:]
    return out[:next(n for n, l in enumerate(out) if not l.startswith("- "))]


def test_a_doubt_the_step_drops_once_answered_is_said_earlier(head):
    lines = head(ASKED, golden.say(page(ZERO), {"test_calc.py": ZERO}))
    assert ": done" in lines[0], lines[0]
    assert not [l for l in above(lines) if DOUBT in l or UNSEEN in l]
    assert earlier(lines) == ["- worker: " + UNSEEN, "- worker: " + DOUBT]
    assert DOUBT not in NL.join(NL.join(b) for b in render.view(
        NL.join(summary.top(lines)), "completed"))


def test_a_doubt_the_step_says_again_after_the_answer_stays_open(head):
    lines = head(ASKED, golden.say(page(ZERO, [DOUBT]), {
        "test_calc.py": ZERO}))
    assert [l for l in above(lines) if DOUBT in l], lines
    assert earlier(lines) == ["- worker: " + UNSEEN]


def test_a_pass_after_the_answer_that_hands_over_no_block_hides_nothing(head):
    lines = head(ASKED, golden.say(page(ZERO).split("HANDOFF")[0],
                                   {"test_calc.py": ZERO}))
    assert [l for l in above(lines) if DOUBT in l], lines
    assert earlier(lines) == []


def test_a_doubt_of_a_leg_that_no_answer_closed_stands(monkeypatch):
    def a_pass(run, doubts):
        block = {"state": "present", "did": [], "because": [], "verified": [],
                 "not_verified": [], "assumed": [], "doubts": doubts,
                 "adjacent": [], "must_not_miss": [], "tried": [],
                 "read": [], "questions": [], "other": {}}
        out = summary.a_pass("worker.md", "worker", 1.0, block, [], False,
                             "ok", "")
        out["run"] = run
        return out

    passes = [a_pass("f-1", [DOUBT]), a_pass("f-2", [])]
    assert summary.said_again(passes, 0, "doubts", DOUBT, "f-2") is None
    assert summary.said_again(passes, 0, "doubts", DOUBT, "f-2", {0}) is False
    twice = passes + [a_pass("f-3", [DOUBT])]
    assert summary.said_again(twice, 0, "doubts", DOUBT, "f-3", {0}) is False
    assert summary.said_again(twice, 0, "doubts", DOUBT, "f-3", {0, 1}) is True
