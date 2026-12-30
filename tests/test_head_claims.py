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
    assert all(s in proved or s in (front.NOTHING_WAITS, front.NOTHING_HOLDS,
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


STOP = None


def left_read(*red):
    return {"ids": [t for t, _ in red], "red": [list(r) for r in red],
            "named": [], "command": True, "reverted": [], "kept": []}


def built(passes, red, test):
    left = {"red": [[test, "assert 1 == 0"]]} if red else None
    if STOP:
        return summary.build("f-1", "f", "t", passes, {"git": False}, [],
                             "1 call", stopped=STOP,
                             left=left_read((test, "assert 1 == 0")) if red
                             else left_read())
    return summary.build("f-1", "f", "t", passes, {"git": False}, [],
                         "1 call", left=left)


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
@pytest.mark.parametrize("stop", [None, {"cause": "gate failed",
                                         "at": "worker.md", "why": "x"}],
                         ids=["no stop", "a stop whose end was read"])
def test_a_claim_whose_proof_test_is_red_at_the_end_is_not_made(
        kind, stop, monkeypatch):
    monkeypatch.setitem(globals(), "STOP", stop)
    lines, item = kind(False)
    if kind in ANSWERS:
        assert [l for l in lines if item in l and "answered by" in l], lines
    elif kind is fixed_by_a_step:
        assert not [l for l in why_of(lines) if item in l], why_of(lines)
        assert [l for l in front.open_items(view_of(lines)) if item in l]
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


STALE_STOP = {"cause": "gate", "at": "worker.md", "why": "x"}
LEFT_READ = left_read()
OTHER = "tests/test_b.py::test_y"


def replayed(test, after="green"):
    return {"gates": [red_first((test, after))], "step": "t.md", "role": "t"}


def wrote_tests():
    return summary.a_pass("tester.md", "tester", 1.0, handoff.empty(), [],
                          False, "ok", "", writes="tests")


def test_a_red_first_record_older_than_the_last_product_pass_on_a_stale_stop():
    passes = [replayed(TYPED_TEST), product_pass()]
    assert summary.End(passes).state(TYPED_TEST)[0] == "green"
    assert summary.End(passes, stopped=STALE_STOP).state(
        TYPED_TEST)[0] == "not held"
    assert summary.End(passes[1:] + passes[:1], stopped=STALE_STOP).state(
        TYPED_TEST)[0] == "green"


def test_the_runner_mark_through_a_stale_replay_newer_than_its_record():
    passes = [runner_check(SHOWN), replayed(MARK_TEST), product_pass()]
    assert summary.End(passes, stopped=STALE_STOP).state(
        MARK_TEST)[0] == "not held"
    assert summary.End(passes).state(MARK_TEST)[0] == "green"


def stale_red_then_product():
    return [replayed(STEP_TEST, "red"), product_pass()]


def test_a_stale_red_replay_proves_no_step_s_fix():
    end = summary.End(stale_red_then_product(), stopped=STALE_STOP)
    assert end.state(STEP_TEST)[0] == "not held"
    assert summary.settle(summary.FIX_SAID, STEP_TEST, end)[1] == front.UNREAD


def test_a_stale_red_replay_proves_no_answer_naming_its_test():
    end = summary.End(stale_red_then_product(), stopped=STALE_STOP)
    assert summary.settle(summary.ANSWER, "test_empty_file passes",
                          end)[1] == front.UNREAD


def test_a_step_s_fix_on_a_stale_red_replay_is_said_not_held_and_stays_open():
    block = handoff.parse(
        "HANDOFF" + NL + "DID:" + NL + "- cli.py: count" + NL + "ADJACENT:"
        + NL + "- reader.py:14 crashes on an empty file" + NL
        + "  fixed: yes" + NL + "  test: " + STEP_TEST + NL + "END HANDOFF"
        + NL)
    passes = [summary.a_pass("worker.md", "worker", 1.0, block, [], False,
                             "ok", ""),
              summary.a_pass("tester.md", "tester", 1.0, handoff.empty(),
                             [red_first((STEP_TEST, "red"))], False, "ok", ""),
              product_pass()]
    lines = summary.build("f-1", "f", "t", passes, {"git": False}, [],
                          "1 call", stopped=dict(STALE_STOP,
                                                 cause="gate failed"),
                          left=None)
    view = view_of(lines)
    hits = [l for l in view if "reader.py:14" in l]
    assert hits and all("not held green at the end of the run" in l
                        and "which is red" not in l for l in hits), hits
    assert [l for l in front.open_items(view) if "reader.py:14" in l], view


def red_under_a_newer_unshown_record():
    return [runner_check(SHOWN), replayed(MARK_TEST, "red"), product_pass(),
            runner_check(UNSHOWN)]


def test_an_answer_on_a_stale_red_under_a_newer_unshown_record():
    end = summary.End(red_under_a_newer_unshown_record(), stopped=STALE_STOP)
    assert summary.settle(summary.ANSWER, "test_x passes", end)[1] \
        == front.UNREAD


def test_a_step_s_fix_on_a_stale_red_under_a_newer_unshown_record():
    end = summary.End(red_under_a_newer_unshown_record(), stopped=STALE_STOP)
    assert summary.settle(summary.FIX_SAID, MARK_TEST, end)[1] == front.UNREAD


ASKER = "green with the change not shown: " + MARK_TEST + " - not run here"
COLUMNS = {
    "A fresh green": [product_pass(), replayed(MARK_TEST)],
    "B fresh red": [product_pass(), replayed(MARK_TEST, "red")],
    "C stale green": [replayed(MARK_TEST), product_pass()],
    "D stale red": [replayed(MARK_TEST, "red"), product_pass()],
    "E unshown over a red": red_under_a_newer_unshown_record(),
    "F no reading": [product_pass()],
}
P, D, U, NO = front.PROVED, front.DENIED, front.UNREAD, "no answer"
KINDS = ("the runner's mark", "a typed answer", "a gate record",
         "a step's fix", "a step's answer link")
# columns A-F, one row per kind of KINDS
STALE_TABLE = ((P, D, U, U, U, U), (P, D, U, U, U, U), (P, NO, NO, NO, NO, NO),
               (P, D, P, U, U, P), (P, D, P, U, U, P))
FRESH_TABLE = ((P, D, P, D, D, U), (P, D, P, D, D, U), (P, NO, P, NO, NO, NO),
               (P, D, P, D, D, P), (P, D, P, D, D, P))


def settled_as(kind, passes, stopped, left, ends=True):
    if kind == "a gate record":
        passes = [hr.step_pass("worker.md", not_verified=[ASKER])] + passes
        end = summary.End(passes, left, stopped=stopped)
        by = summary.gate_answered(ASKER, 0, passes,
                                   *([end] if ends else []))
        return summary.settle(summary.ANSWER, by, end)[1] if by else NO
    end = summary.End(passes, left, stopped=stopped)
    return summary.settle(*{
        "the runner's mark": (summary.FIX_MARK, MARK_TEST),
        "a typed answer": (summary.ANSWER_TYPED, MARK_TEST),
        "a step's fix": (summary.FIX_SAID, MARK_TEST),
        "a step's answer link": (summary.ANSWER, "test_x passes"),
    }[kind], end)[1]


@pytest.mark.parametrize("kind", KINDS)
def test_each_kind_on_a_stopped_run_whose_end_was_not_read(kind):
    """the registry of the staleness rule: each claim kind against each
    newest reading of its test; a new record kind adds a column here."""
    row = STALE_TABLE[KINDS.index(kind)]
    got = {c: settled_as(kind, list(p), STALE_STOP, None)
           for c, p in COLUMNS.items()}
    assert got == dict(zip(COLUMNS, row))


@pytest.mark.parametrize("stopped, left", [(None, None),
                                           (STALE_STOP, LEFT_READ)],
                         ids=["no stop", "a stop whose end was read"])
@pytest.mark.parametrize("kind", KINDS)
def test_each_kind_where_the_end_was_read_or_the_run_did_not_stop(
        kind, stopped, left):
    row = FRESH_TABLE[KINDS.index(kind)]
    got = {c: settled_as(kind, list(p), stopped, left, ends=False)
           for c, p in COLUMNS.items()}
    assert got == dict(zip(COLUMNS, row))


@pytest.mark.parametrize("stopped, left", [(None, None),
                                           (STALE_STOP, LEFT_READ)],
                         ids=["no stop", "a stop whose end was read"])
def test_nothing_is_withheld_where_the_end_was_read(stopped, left):
    for passes in COLUMNS.values():
        assert not summary.End(list(passes), left, stopped=stopped).withheld
    assert summary.End(COLUMNS["D stale red"], stopped=STALE_STOP).withheld \
        == {MARK_TEST}


GREEN_ASKED = "green with the change not shown: " + STEP_TEST + " - not run"
SUITE_ASKED = "suite not run: this step only needs the new test to fail"


def asked_then_stale(item, gate):
    return [hr.step_pass("worker.md", not_verified=[item]),
            hr.step_pass("tester.md", [gate]), product_pass()]


@pytest.mark.parametrize("item, gate", [
    (GREEN_ASKED, red_first((STEP_TEST, "green"))),
    (SUITE_ASKED, {"gate": "command", "ok": True, "command": "pytest -q",
                   "detail": "exit 0"})], ids=["green not shown",
                                               "suite not run"])
def test_a_gate_record_older_than_the_last_write_answers_nothing_on_a_stale_stop(
        item, gate):
    passes = asked_then_stale(item, gate)
    lines = summary.build("f-1", "f", "t", passes, {"git": False}, [],
                          "1 call", left=None)
    assert [l for l in lines if item in l and " - answered by" in l], lines
    lines = summary.build("f-1", "f", "t", passes, {"git": False}, [],
                          "1 call", stopped=dict(STALE_STOP,
                                                 cause="gate failed"),
                          left=None)
    assert not [l for l in lines if item in l and " - answered by" in l]
    assert [l for l in front.open_items(view_of(lines)) if item in l], \
        view_of(lines)


def test_a_test_writing_step_after_a_replay_leaves_it_unread_on_a_stale_stop():
    passes = [replayed(STEP_TEST), wrote_tests()]
    assert summary.End(passes).state(STEP_TEST)[0] == "green"
    end = summary.End(passes, stopped=STALE_STOP)
    assert end.state(STEP_TEST)[0] != "green"
    assert summary.settle(summary.ANSWER_TYPED, STEP_TEST, end)[1] \
        == front.UNREAD


def test_a_could_not_show_entry_hides_no_older_red_reading():
    """the newest runner record could not show the mark fixed: that is no
    reading of its test, so the older red replay still decides."""
    passes = [runner_check(SHOWN), replayed(MARK_TEST, "red"),
              replayed(OTHER), runner_check(UNSHOWN)]
    end = summary.End(passes)
    assert summary.settle(summary.FIX_SAID, MARK_TEST, end)[1] == front.DENIED
    assert summary.settle(summary.ANSWER, "test_x passes", end)[1] \
        == front.DENIED


@pytest.mark.parametrize("stopped, left", [(None, None),
                                           (STALE_STOP, LEFT_READ)],
                         ids=["no stop", "a stop whose end was read"])
def test_where_the_end_was_read_the_records_read_as_before(stopped, left):
    red = summary.End(stale_red_then_product(), left, stopped=stopped)
    assert summary.settle(summary.ANSWER, "test_empty_file passes",
                          red)[1] == front.DENIED
    assert summary.settle(summary.FIX_SAID, STEP_TEST, red)[1] == front.DENIED
    unshown = summary.End(red_under_a_newer_unshown_record(), left,
                          stopped=stopped)
    assert summary.settle(summary.ANSWER, "test_x passes", unshown)[1] \
        == front.DENIED
    green = summary.End(stale_red_then_product() + [replayed(STEP_TEST)],
                        left, stopped=stopped)
    assert summary.settle(summary.FIX_SAID, STEP_TEST, green)[1] \
        == front.PROVED
    assert summary.settle(summary.ANSWER, "test_empty_file passes",
                          green)[1] == front.PROVED
    old, newer = runner_check(SHOWN), runner_check(UNSHOWN)
    assert summary.End([runner_check(SHOWN), replayed(MARK_TEST),
                        product_pass(), newer], left,
                       stopped=stopped).state(MARK_TEST)[0] == "not held"
    assert summary.End([old, product_pass(), runner_check(SHOWN)], left,
                       stopped=stopped).state(MARK_TEST)[0] == "green"


def test_green_after_the_last_write_proves_on_a_stale_stop():
    passes = stale_red_then_product() + [replayed(STEP_TEST)]
    end = summary.End(passes, stopped=STALE_STOP)
    assert summary.settle(summary.FIX_SAID, STEP_TEST, end)[1] == front.PROVED
    assert summary.settle(summary.ANSWER, "test_empty_file passes",
                          end)[1] == front.PROVED


def test_a_kind_with_no_under_claim_words_prints_nothing_for_it():
    assert front.claim("decision", front.UNREAD) == ""
    assert front.claim("decision", front.DENIED) == ""
    assert front.claim("decision") == front.LED


def test_a_typed_answer_not_held_green_names_both_records_that_could():
    lines, item = answered_by_a_typed_test(True)
    said = [l for l in lines if "is not held green at the end" in l]
    assert said and all("a red-first record or the runner's already-broken"
                        " check" in l for l in said), said
