"""every positive word the head prints (answered, decided by, fixed, shown
by, held and fixed) comes from one wording table, `front.CLAIMS`, keyed by
the claim's kind and the state `summary.settle` read for it off one reading
of the tree the run leaves, `summary.End`. a claim whose proof test is red
at the end prints its under-claim and the head counts the item open; a
decision is proved by its entry on record only, never denied by a test its
words name; a test's state is read off the newest record that holds it, and
only a whole id reads green."""
import ast
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import asking, front, handoff, summary

import test_head_reconciles as hr

NL = chr(10)
POSITIVE = re.compile(r"answered|decided by|fixed|shown by|\bdone\b")
NEGATED = re.compile(r"\b(?:not|no)\b[\w\s']{0,25}$")
# each a literal that holds a positive word and claims nothing: a key the
# runner reads, a word list, or a sentence about where a record is
NOT_CLAIMS = (
    "fixed:",
    "planner worker tester patcher reviewer architect lead runner because",
    "no step handed over a block, so what was done is only what git and the"
    " gates show in the full record.",
    " answered is in runs/",
    "the step's question repeats its prompt's template, not filled in; what"
    " it answered is in the full record below",
    "^would stop the run, observed only:",
)


def claims(text):
    for m in POSITIVE.finditer(text):
        if not NEGATED.search(text[:m.start()]) \
                and not text[m.end():].startswith((" or not", " in part")):
            return True
    return False


def outside_the_table(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    skip = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef,
                          ast.AsyncFunctionDef)) and n.body \
                and isinstance(n.body[0], ast.Expr) \
                and isinstance(n.body[0].value, ast.Constant):
            skip.add(id(n.body[0].value))
        if isinstance(n, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "CLAIMS"
                for t in n.targets):
            skip.update(id(c) for c in ast.walk(n.value))
    return [(n.lineno, n.value) for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
            and id(n) not in skip and not re.fullmatch(r"\w+", n.value)
            and not n.value.startswith(NOT_CLAIMS) and claims(n.value)]


@pytest.mark.parametrize("path", ["agentweft/runner/front.py",
                                  "agentweft/runner/summary.py"])
def test_no_positive_claim_is_written_outside_the_wording_table(path):
    assert outside_the_table(path) == []


def test_the_settled_lines_are_the_proved_column_of_the_table():
    proved = [v for (kind, state), v in front.CLAIMS.items()
              if state == front.PROVED and v.startswith("- ")]
    assert proved and all(p in front.SETTLED for p in proved)
    assert all(s in proved or s in (front.NOTHING_WAITS,
                                    front.SPREAD.split("{")[0])
               for s in front.SETTLED)


def red_first(*tests):
    return {"gate": "red-first", "ok": True, "skipped": False,
            "detail": "1 of 1", "command": "",
            "tests": [{"test": t, "before": "red", "after": a}
                      for t, a in tests]}


ITEM = "`" + hr.NEG + "` - not run here"
CLAIM = {"claim": hr.NEG + " passes", "cmd": "python -m pytest -q " + hr.NEG,
         "saw": "1 passed", "excerpts": ["1 passed"], "backed": "backed",
         "why": "", "by": None}


def built(passes, red, test):
    return summary.build("f-1", "f", "t", passes, {"git": False}, [],
                         "1 call",
                         left={"red": [[test, "assert 1 == 0"]]} if red
                         else None)


def answered_by_a_record(red):
    passes = [hr.step_pass("planner.md", not_verified=[ITEM]),
              hr.step_pass("tester.md", [hr.red_first("green")],
                           verified=[CLAIM])]
    return built(passes, red, hr.NEG), ITEM


TYPED_TEST = "tests/test_mul.py::test_mul"
TYPED_ITEM = "the add path was left as it was - not read"


def answered_by_a_typed_test(red):
    passes = [hr.step_pass("worker.md", [red_first((TYPED_TEST, "green"))],
                           not_verified=[TYPED_ITEM]),
              summary.a_pass("reviewer.md", "reviewer", 1.0, handoff.parse(
                  "HANDOFF" + NL + "DID:" + NL + "- read calc.py" + NL
                  + "ANSWERS: worker.n1 by " + TYPED_TEST + NL
                  + "END HANDOFF" + NL), [], False, "ok", "")]
    return built(passes, red, TYPED_TEST), TYPED_ITEM


STEP_TEST = "tests/test_reader.py::test_empty_file"


def fixed_by_a_step(red):
    block = handoff.parse(
        "HANDOFF" + NL + "DID:" + NL + "- cli.py: count" + NL + "ADJACENT:"
        + NL + "- reader.py:14 crashes on an empty file" + NL
        + "  fixed: yes" + NL + "  test: " + STEP_TEST + NL + "END HANDOFF"
        + NL)
    passes = [summary.a_pass("worker.md", "worker", 1.0, block, [], False,
                             "ok", "")]
    return built(passes, red, STEP_TEST), "reader.py:14 crashes"


MARK_TEST = "tests/test_a.py::test_x"
MARK = "TASK.md:3 already broken at a.py:30"


def fixed_by_the_runners_mark(red):
    detail = (MARK_TEST + " red on the start commit (assertion), green on the"
              " code as the run leaves it: " + MARK + NL + "    assert x")
    passes = [hr.step_pass("worker.md"),
              summary.a_pass("runner", "runner", 0.0, {"state": "absent"}, [
                  {"gate": "already-broken", "ok": True, "detail": detail,
                   "command": ""}], False, "ok", "")]
    return built(passes, red, MARK_TEST), MARK


def view_of(lines):
    return lines[:lines.index("## full record")]


def why_of(lines):
    view = view_of(lines)
    return view[view.index("## why"):view.index("## not done")]


ANSWERS = (answered_by_a_record, answered_by_a_typed_test)


@pytest.mark.parametrize("kind", [answered_by_a_record,
                                  answered_by_a_typed_test, fixed_by_a_step,
                                  fixed_by_the_runners_mark],
                         ids=["answered by a gate record",
                              "answered by a typed test",
                              "fixed, said by a step",
                              "fixed, the runner's mark"])
def test_a_claim_whose_proof_test_is_red_at_the_end_is_not_made(kind):
    lines, item = kind(False)
    if kind in ANSWERS:
        assert [l for l in lines if item in l and "answered by" in l], lines
    else:
        assert [l for l in why_of(lines) if item in l], why_of(lines)
    lines, item = kind(True)
    assert not [l for l in lines if item in l and "answered by" in l]
    assert not [l for l in why_of(lines) if item in l], why_of(lines)
    assert [l for l in front.open_items(view_of(lines)) if item in l], \
        view_of(lines)


def test_the_runners_mark_red_at_the_end_reads_held_never_fixed():
    lines, item = fixed_by_the_runners_mark(True)
    at = lines.index("## found beside the change")
    assert lines[at + 1] == (
        "- runner: " + MARK + ", red on the start commit (assertion); the test"
        " asserts: assert x - held, shown by " + MARK_TEST + ", which is red at"
        " the end of the run")


def test_a_decision_stays_decided_whatever_test_its_words_name(tmp_path,
                                                               monkeypatch):
    monkeypatch.setattr(summary, "red_in", lambda by, red=None: True)
    asked, _, code, folder, _ = hr.lead_decides(
        tmp_path, monkeypatch, [hr.ASKS_ON_CODE, hr.tl.WORKER])
    view = hr.head(folder).split(NL)
    assert ("- decided by the lead: should mul keep a float product as it is?"
            " This turns on calc.py:2") in hr.decision_of(folder)
    assert not [l for l in front.open_items(view)
                if "keep a float product" in l], front.open_items(view)


T = "tests/test_a.py::test_x"


def passes_of(*gates):
    return [{"gates": [g], "step": "s.md", "role": "s"} for g in gates]


@pytest.mark.parametrize("gates, state", [
    ((red_first((T, "red")), red_first((T, "green"))), "green"),
    ((red_first((T, "green")), red_first((T, "red"))), "red"),
    ((red_first((T, "red")), red_first(("tests/test_b.py::test_y",
                                        "green"))), "red"),
    ((red_first(("tests/other.py::test_x", "green")),), "not held"),
    ((red_first(("tests/other.py::test_x", "red")),), "red"),
    ((), "not held"),
], ids=["the newer record green", "the newer record red",
        "the newest record does not hold it, an older one red",
        "a name-only match green", "a name-only match red", "no record"])
def test_a_tests_state_at_the_end_is_the_newest_record_that_holds_it(gates,
                                                                     state):
    assert summary.End(passes_of(*gates)).state(T)[0] == state


def test_the_stop_naming_a_test_reads_it_red_whatever_a_record_says():
    end = summary.End(passes_of(red_first((T, "green"))),
                      left={"red": [[T, "assert 1 == 0"]]})
    assert end.state(T)[0] == "red"
    assert end.state("tests/test_a.py::test_y")[0] == "not held"


def runner_check(*lines):
    return summary.a_pass("runner", "runner", 0.0, {"state": "absent"}, [
        {"gate": "already-broken", "ok": True, "detail": NL.join(lines),
         "command": ""}], False, "ok", "")


SHOWN = (MARK_TEST + " red on the start commit (assertion), green on the code"
         " as the run leaves it: " + MARK)
UNSHOWN = asking.WOULD + asking.UNSHOWN.format(
    mark=MARK, why="the test does not pass on the code as the run leaves it")


def product_pass():
    return summary.a_pass("worker.md", "worker", 1.0, handoff.empty(), [],
                          False, "ok", "", writes="product")


def test_a_newer_runner_check_supersedes_an_older_one_for_its_marks():
    """the runner checks every mark it carries again at each finish, so its
    newest `already-broken` record is the one read: a mark it could not show
    fixed there is not green, whatever an older record or replay said."""
    old, newer = runner_check(SHOWN), runner_check(UNSHOWN)
    assert summary.End([old, newer]).state(MARK_TEST)[0] != "green"
    assert summary.already_broken([old, product_pass(), newer]) == []
    replayed = {"gates": [red_first((MARK_TEST, "green"))], "step": "t.md",
                "role": "t"}
    assert summary.End([replayed, old, product_pass(), newer]).state(
        MARK_TEST)[0] == "not held"
    assert summary.End([old, product_pass(), runner_check(SHOWN)]).state(
        MARK_TEST)[0] == "green"
    assert len(summary.already_broken([old, runner_check(SHOWN)])) == 1


def test_a_stopped_run_whose_end_was_not_read_holds_no_older_runner_record():
    passes = [runner_check(SHOWN), product_pass()]
    stopped = {"cause": "gate", "at": "worker.md", "why": "x"}
    assert summary.End(passes).state(MARK_TEST)[0] == "green"
    assert summary.End(passes, stopped=stopped).state(
        MARK_TEST)[0] == "not held"
    assert summary.End(passes[1:] + passes[:1], stopped=stopped).state(
        MARK_TEST)[0] == "green"


def test_a_kind_with_no_under_claim_words_prints_nothing_for_it():
    assert front.claim("decision", front.UNREAD) == ""
    assert front.claim("decision", front.DENIED) == ""
    assert front.claim("decision") == front.LED


def test_a_typed_answer_not_held_green_names_both_records_that_could():
    lines, item = answered_by_a_typed_test(True)
    said = [l for l in lines if "is not held green at the end" in l]
    assert said and all("a red-first record or the runner's already-broken"
                        " check" in l for l in said), said
