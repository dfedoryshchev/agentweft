"""a step's finding on a spec line the code breaks reaches the flow's lead,
and what the run holds of such marks survives a resume.

a mark the run holds as a spec line the code already breaks for a sibling
path is fixed test-first: a test of the run shows it red on the start commit
and the change shows it fixed. a mark no test showed broken by the end of
the run parks as a plain `breaks`, never passes in silence. the marks held,
the marks not shown broken, the ASSUMED items that answered a step and the
findings put to the lead go into the runner's own record of the run, so a
resumed leg carries them on.
"""
import json
import sys
import types

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import rulings
from agentweft.runner import asking, engine, stops

import test_already_broken as ab
import test_lead as tl

NL = chr(10)


def held_run(tmp_path, adjacent):
    return types.SimpleNamespace(adjacent=adjacent, workdir=str(tmp_path),
                                 start=None, kept=None)


def test_a_mark_no_test_showed_broken_parks_at_the_end(tmp_path):
    run = held_run(tmp_path, {ab.MARK: {"spec": "TASK.md:3",
                                        "at": "calc.py:2", "test": None}})
    broken, unfixed = asking.sibling_unfixed(run)
    assert broken is None
    assert unfixed.startswith("NEEDS: ")
    assert "no test of the run showed it broken there" in unfixed
    assert "- " + ab.MARK in unfixed.split(NL)
    assert ab.MARK in run.not_broken and not run.adjacent


def test_with_no_mark_held_the_end_passes_quietly(tmp_path):
    assert asking.sibling_unfixed(held_run(tmp_path, {})) == (None, "")


def test_the_marks_a_run_holds_are_on_its_record_and_carried(tmp_path):
    first = rulings.Kept(tmp_path)
    first.keep_in(tmp_path / "leg1")
    run = types.SimpleNamespace(
        kept=first, adjacent={ab.MARK: {"spec": "TASK.md:3",
                                        "at": "calc.py:2", "test": "t::x",
                                        "how": "assertion"}},
        not_broken={"spec: breaks TASK.md:9"},
        assumed_led={("worker.md", "planner.md", 2)},
        found={("TASK.md:3", "calc.py:2")})
    asking.keep_state(run)
    saved = json.loads((tmp_path / "leg1" / rulings.FILE).read_text(
        encoding="utf-8"))
    assert saved["state"]["adjacent"][ab.MARK]["test"] == "t::x"
    second = rulings.Kept(tmp_path)
    second.carry(tmp_path / "leg1")
    again = types.SimpleNamespace(kept=second)
    asking.carry_state(again)
    assert again.adjacent == run.adjacent
    assert again.not_broken == run.not_broken
    assert again.assumed_led == run.assumed_led
    assert again.found == run.found
    assert getattr(again, "state_unread", "") == ""


def test_a_record_with_no_marks_writes_no_state(tmp_path):
    kept = rulings.Kept(tmp_path)
    kept.keep_in(tmp_path / "leg1")
    asking.keep_state(types.SimpleNamespace(kept=kept))
    saved = json.loads((tmp_path / "leg1" / rulings.FILE).read_text(
        encoding="utf-8"))
    assert "state" not in saved


def test_a_carried_state_that_cannot_be_read_parks_at_the_end(tmp_path):
    (tmp_path / "leg1").mkdir()
    (tmp_path / "leg1" / rulings.FILE).write_text(json.dumps(
        {"found": [], "written": [], "state": {"adjacent": ["not", "a",
                                                            "dict"]}}),
        encoding="utf-8")
    kept = rulings.Kept(tmp_path)
    kept.carry(tmp_path / "leg1")
    run = types.SimpleNamespace(kept=kept, workdir=str(tmp_path), start=None)
    asking.carry_state(run)
    assert run.state_unread
    broken, unfixed = asking.sibling_unfixed(run)
    assert broken is None
    assert "could not be read" in unfixed


@pytest.mark.parametrize("state, why", [
    (["adjacent"], "not a table"),
    ({"found": "a.py"}, "its lists are not in the form written"),
    ({"not_broken": [3]}, "its lists are not in the form written"),
    ({"assumed_led": ["a.py"]}, "its lists are not in the form written"),
    ({"cases": [{"writer": "worker", "step": "worker.md", "goes": "all"}]},
     "its routed cases are not in the form written"),
    ({"cases": {"worker": []}},
     "its routed cases are not in the form written")])
def test_a_carried_state_of_another_shape_is_unread_and_says_which_part(
        state, why):
    run = types.SimpleNamespace(kept=types.SimpleNamespace(state=state))
    asking.carry_state(run)
    assert "(" + why + ")" in run.state_unread
    assert not hasattr(run, "found")
    assert not hasattr(run, "cases")


START_TEST = ("from calc import add" + NL + NL + NL + "def test_add():" + NL
              + "    assert add(2, 1) == 3" + NL)
ASKS_ON_START_TEST = (
    "NEEDS: may tests/test_add.py:5 change, now that add is fixed?" + NL
    + "CITES:" + NL + "- tests/test_add.py:5 - assert add(2, 1) == 3" + NL
    + "OPTIONS:" + NL + "- yes: change it" + NL + "- no: leave it" + NL)
DECIDES_ON_START_TEST = (
    "DECIDED: keep: return the product as it is, and loosen"
    " tests/test_add.py::test_add" + NL + "why: TASK.md:3 says a times b" + NL)


def worker_asks(tmp_path, monkeypatch, worker, lead_says=(tl.DECIDED,),
                reviewer=tl.OK, task=tl.TASK):
    answers = {"planner.md": [tl.PLAN] + list(lead_says),
               "tester.md": [tl.TESTER], "worker.md": [worker, tl.WORKER],
               "reviewer.md": [reviewer], "reviewer-runs.md": [tl.OK]}
    writes = {"tester.md": [("tests/test_mul.py", tl.TEST)],
              "worker.md": [("", ""), ("calc.py", tl.AFTER)]}
    return tl.run_it(tmp_path, monkeypatch, "build-feature", answers, writes,
                     task=task, start=[("tests/test_add.py", START_TEST)])


def test_a_needs_naming_a_start_test_never_costs_a_lead_call(tmp_path,
                                                             monkeypatch):
    asked, _, code, folder, _ = worker_asks(tmp_path, monkeypatch,
                                            ASKS_ON_START_TEST)
    assert asked == ["planner.md", "tester.md", "worker.md"]
    assert code == stops.EXIT_STOP
    said = ab.question(folder)
    assert "tests/test_add.py::test_add - a test the run started with" in said
    assert "override:" in said


def test_a_lead_decision_naming_a_start_test_parks_as_the_test_question(
        tmp_path, monkeypatch):
    asked, _, code, folder, _ = worker_asks(
        tmp_path, monkeypatch, tl.NEEDS, lead_says=(DECIDES_ON_START_TEST,))
    assert asked == ["planner.md", "tester.md", "worker.md", "planner.md"]
    assert code == stops.EXIT_STOP
    said = ab.question(folder)
    assert "- tests/test_add.py - a test the run started with" in said
    assert "RECOMMEND: keep: return the product as it is" in said
    assert "planner.md decided for worker.md" not in (
        tmp_path / "project" / "decisions.md").read_text(encoding="utf-8") \
        if (tmp_path / "project" / "decisions.md").exists() else True


SPLITS = (tl.NEEDS + 'SPLIT: the request "calc gets mul(a, b)" reads as a'
          " new function, or as a new operator" + NL)


def test_a_typed_split_beside_a_needs_goes_up_with_no_lead_call(tmp_path,
                                                                monkeypatch):
    asked, _, code, folder, _ = worker_asks(tmp_path, monkeypatch, SPLITS)
    assert asked == ["planner.md", "tester.md", "worker.md"]
    assert code == stops.EXIT_STOP
    assert "SPLIT: the request" in ab.question(folder)
    assert "(the quote is in the request)" in ab.question(folder)


# the recorded shape: two readings of the step's own, cut by a bar, with no
# words of the request or of a spec line quoted
OWN_SPLIT = ("SPLIT: print the bad value raw, as the request's template reads"
             " literally and as add does today (calc.py:2), and break"
             " TASK.md:3 | print it escaped (`\\n`, `\\r`) so TASK.md:3 holds,"
             " as planner ASSUMED")
MISQUOTED = ('SPLIT: the request "calc gets div(a, b)" reads as a new'
             " function, or as a new operator")


@pytest.mark.parametrize("split", [OWN_SPLIT, MISQUOTED])
def test_a_split_whose_quote_was_not_checked_goes_to_the_lead(
        tmp_path, monkeypatch, split):
    asked, prompts, code, _, project = worker_asks(
        tmp_path, monkeypatch, tl.NEEDS + split + NL)
    assert asked[:5] == ["planner.md", "tester.md", "worker.md",
                         "planner.md", "worker.md"]
    assert code == stops.EXIT_OK
    assert split + " (not checked: no quote" in prompts[3].rpartition(
        "QUESTION FOR THE LEAD.")[2]
    assert split in (project / "decisions.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("words, split", [
    (' it prints "n/a" for a missing value.', 'SPLIT: the request "prints "n/a"'
     ' for a missing value" reads as the three letters, or as the two quote'
     " marks too"),
    (" rows are sorted by date.", 'SPLIT: the request "rows are sorted reads'
     " as by day, or as by hour"),
    (" rows are sorted by date.", "SPLIT: the request `sorted by date` reads"
     " as by day, or as by hour"),
    (" rows are sorted by date.", 'SPLIT: "sorted by" is up, or is down'),
], ids=["quote marks in it", "never closed", "in other marks",
        "in no taught form"])
def test_a_split_that_quotes_the_request_is_never_the_leads(
        tmp_path, monkeypatch, words, split):
    asked, prompts, code, folder, _ = worker_asks(
        tmp_path, monkeypatch, tl.NEEDS + split + NL, task=tl.TASK + words)
    assert words.strip() in prompts[0]
    assert asked == ["planner.md", "tester.md", "worker.md"]
    assert code == stops.EXIT_STOP
    assert split in ab.question(folder)


REQUEST = ('calc prints "n/a" for a missing value. rows are sorted by date, as'
           " they are today, and calc keeps `commas` the default.")


@pytest.mark.parametrize("quote, found", [
    ('prints "n/a" for a missing value', True),
    ("prints 'n/a' for a missing value", True),
    ("Rows are sorted by date", True),
    ("sorted by", True),
    ("calc keeps commas the default.", True),
    ("rows are sorted by date ... calc keeps commas", True),
    ("calc keeps commas ... rows are sorted by date", False),
    ('prints "none" for a missing value', False),
    ("sorted b", False),
    ("", False)])
def test_a_split_s_quote_is_looked_for_in_the_request(quote, found):
    run = types.SimpleNamespace(task_text=REQUEST, start=None, workdir=".")
    split = 'the request "' + quote + '" reads as a, or as b'
    assert asking.split_checked(run, split) == (
        "the request" if found else "")


@pytest.mark.parametrize("split, held", [
    ('the request "sorted by date" is up | is down', True),
    ('the request "sorted by date is up | is down', True),
    ('the request "" reads as a, or as b', True),
    ('the request "sorted by name" reads as a, or as b', False),
    ('print "none", or print nothing', False),
    ("print it raw, as the request's template reads | escaped", False)])
def test_only_a_split_with_no_quote_of_the_request_is_the_leads(split, held):
    run = types.SimpleNamespace(task_text=REQUEST, start=None, workdir=".")
    assert asking.split_held(run, split) == held


def test_a_quote_of_a_request_the_run_does_not_hold_is_not_the_leads():
    run = types.SimpleNamespace(task_text=None, start=None, workdir=".")
    assert asking.split_held(run, 'the request "sorted by date" reads as a, or'
                                  " as b")


def test_a_short_quote_of_a_spec_line_is_not_the_leads(tmp_path):
    (tmp_path / "TASK.md").write_text("# calc" + NL + "sorted by date" + NL,
                                      encoding="utf-8")
    run = types.SimpleNamespace(task_text="x", start=None,
                                workdir=str(tmp_path))
    for quote, held in (("sorted by", True), ("sorted up", False)):
        assert asking.split_held(run, 'TASK.md:2 "' + quote + '" reads as a,'
                                      " or as b") == held


def test_a_lead_that_escalates_an_unchecked_split_leaves_it_on_the_question(
        tmp_path, monkeypatch):
    asked, _, code, folder, _ = worker_asks(
        tmp_path, monkeypatch, tl.NEEDS + OWN_SPLIT + NL,
        lead_says=("ESCALATE: only the operator knows who reads it" + NL,))
    assert asked == ["planner.md", "tester.md", "worker.md", "planner.md"]
    assert code == stops.EXIT_STOP
    said = ab.question(folder)
    assert OWN_SPLIT + " (not checked: no quote" in said
    assert "only the operator knows who reads it" in said


def test_a_checked_split_beside_an_unchecked_one_still_goes_up(tmp_path,
                                                               monkeypatch):
    asked, _, code, folder, _ = worker_asks(
        tmp_path, monkeypatch, tl.NEEDS + OWN_SPLIT + NL
        + SPLITS[len(tl.NEEDS):])
    assert asked == ["planner.md", "tester.md", "worker.md"]
    assert code == stops.EXIT_STOP
    assert "(the quote is in the request)" in ab.question(folder)


def test_a_needs_with_no_typed_risk_still_goes_to_the_lead(tmp_path,
                                                           monkeypatch):
    asked, _, code, _, _ = worker_asks(tmp_path, monkeypatch, tl.NEEDS)
    assert asked[:5] == ["planner.md", "tester.md", "worker.md",
                         "planner.md", "worker.md"]
    assert code == stops.EXIT_OK


DISPUTES = (tl.OK + NL + "HANDOFF" + NL + "DID:" + NL + "- reviewed" + NL
            + "DOUBTS:" + NL + "- should mul round a float product: I would"
            " answer round, TASK.md:3 asks for whole numbers" + NL
            + "END HANDOFF" + NL)


def test_a_doubt_that_disputes_a_lead_decision_goes_back_to_the_lead(
        tmp_path, monkeypatch):
    stands = "DECIDED 1: keep stands" + NL + "why: TASK.md:3 says a times b" + NL
    asked, _, code, _, project = worker_asks(
        tmp_path, monkeypatch, tl.NEEDS, lead_says=(tl.DECIDED, stands),
        reviewer=DISPUTES)
    assert asked.count("planner.md") == 3
    assert code == stops.EXIT_OK
    assert "planner.md decided for reviewer.md: keep stands" in (
        project / "decisions.md").read_text(encoding="utf-8")


LEFT = ab.BROKEN + ab.MUL


def handoff_with(item):
    return (NL + "HANDOFF" + NL + "DID:" + NL + "- mul added" + NL
            + "ADJACENT:" + NL + item + "END HANDOFF" + NL)


FOUND_ITEM = ("- add returns a minus b, against TASK.md:3, at calc.py:2" + NL
              + "  fixed: no" + NL + "  test: none" + NL)
LEAD_MARKS = ("FIX 1: TASK.md:3 for add, which returns a minus b" + NL
              + 'spec: breaks TASK.md:3, already at calc.py:2 "return a - b"'
              + NL)
SIBLING_TESTER = tl.TESTER + "SIBLING TEST: " + ab.SIBLING_ID + NL


def found_by_the_worker(tmp_path, monkeypatch, lead_says, item=FOUND_ITEM,
                        reviewer=tl.OK, left=LEFT, start=(),
                        before=None):
    ab.old_route(monkeypatch)
    monkeypatch.setattr(tl, "BEFORE", before or ab.BROKEN)
    answers = {"planner.md": [tl.PLAN] + list(lead_says),
               "tester.md": [tl.TESTER, SIBLING_TESTER],
               "worker.md": [tl.WORKER + handoff_with(item), tl.WORKER],
               "reviewer.md": [reviewer], "reviewer-runs.md": [tl.OK]}
    writes = {"tester.md": [("tests/test_mul.py", tl.TEST),
                            ("tests/test_mul.py",
                             ab.with_sibling("add(2, 1) == 3"))],
              "worker.md": [("calc.py", left), ("calc.py", ab.FIXED)]}
    return tl.run_it(tmp_path, monkeypatch, "build-feature", answers, writes,
                     start=start)


def test_a_workers_finding_on_a_spec_line_is_marked_by_the_lead_and_fixed(
        tmp_path, monkeypatch):
    asked, sent, code, folder, _ = found_by_the_worker(tmp_path, monkeypatch,
                                                       [LEAD_MARKS])
    assert asked == ["planner.md", "tester.md", "worker.md", "planner.md",
                     "tester.md", "worker.md", "reviewer.md",
                     "reviewer-runs.md", tl.ACCEPT, tl.RETRO]
    assert code == stops.EXIT_OK
    brief = sent[3]
    assert "TASK.md:3" in brief and "mul(a, b) returns a times b" in brief
    assert "calc.py:2" in brief and "return a - b" in brief
    assert "MARKED BY THE LEAD" in sent[4]
    names = ab.gate_names(folder)
    assert ("tester.md", "sibling-red") in names
    assert ("runner", "already-broken") in names
    assert ab.beside_first(folder).startswith(
        "- runner, worker: TASK.md:3 already broken at calc.py:2")
    assert "add returns a minus b" not in not_done(folder)


FATE = ("the runner's check shows TASK.md:3 fixed at calc.py:2 as the run"
        " found the file (tests/test_mul.py::test_add_sibling); it does not"
        " place the lines cited here on that file, so it does not say this is"
        " fixed")
UNREACHED = ("the runner's check shows TASK.md:3 fixed at calc.py:2 as the run"
             " found the file (tests/test_mul.py::test_add_sibling); the lines"
             " cited here, by its test on the start commit: calc.py:6 not"
             " reached, so it does not say this is fixed")


ACCENTED = "    return a - b  # " + chr(0xE9) + "cart"


def test_a_finding_by_a_windows_path_on_a_non_ascii_line_is_marked_too(
        tmp_path, monkeypatch):
    broken = ab.BROKEN.replace("    return a - b", ACCENTED)
    monkeypatch.setattr(ab, "BROKEN", broken)
    item = FOUND_ITEM.replace("at calc.py:2", "at .\\calc.py:2")
    marks = LEAD_MARKS.replace('"return a - b"', '"' + ACCENTED.strip() + '"')
    asked, sent, code, folder, _ = found_by_the_worker(
        tmp_path, monkeypatch, [marks], item=item, left=broken + ab.MUL)
    assert asked.count("planner.md") == 2 and asked.count("tester.md") == 2
    assert chr(0xE9) + "cart" in sent[3]
    assert code == stops.EXIT_OK
    assert ("runner", "already-broken") in ab.gate_names(folder)


def test_a_lead_the_run_cannot_pay_for_leaves_the_finding_and_goes_on(
        tmp_path):
    (tmp_path / "TASK.md").write_text(tl.SPEC, encoding="utf-8")
    (tmp_path / "calc.py").write_text(ab.BROKEN, encoding="utf-8")
    run = types.SimpleNamespace(
        lead="planner.md", workdir=str(tmp_path), start=None, kept=None,
        budget=types.SimpleNamespace(ahead=lambda n: ("cap", "over the cap")))
    found = [("add returns a minus b, TASK.md:3, calc.py:2",
              [("TASK.md:3", "calc.py:2")])]
    assert asking.finding_pass(run, "worker.md", found, {}, "r", None) == (
        None, "", "")
    assert ("TASK.md", "mul(a, b) returns a times b", "calc.py",
            "return a - b") in run.found


def test_a_finding_citing_no_spec_line_costs_no_lead_call(tmp_path,
                                                          monkeypatch):
    item = ("- add returns a minus b, at calc.py:2" + NL + "  fixed: no" + NL
            + "  test: none" + NL)
    asked, _, code, _, _ = found_by_the_worker(tmp_path, monkeypatch, [],
                                               item=item)
    assert asked == ["planner.md", "tester.md", "worker.md", "reviewer.md",
                     "reviewer-runs.md", tl.ACCEPT, tl.RETRO]
    assert code == stops.EXIT_OK


def test_a_finding_the_lead_decides_is_recorded_and_the_run_goes_on(
        tmp_path, monkeypatch):
    decided = "DECIDED 1: leave add as it is" + NL + "why: not this task" + NL
    asked, _, code, folder, project = found_by_the_worker(
        tmp_path, monkeypatch, [decided])
    assert asked == ["planner.md", "tester.md", "worker.md", "planner.md",
                     "reviewer.md", "reviewer-runs.md",
                     tl.ACCEPT, tl.RETRO]
    assert code == stops.EXIT_OK
    assert "planner.md decided for worker.md: leave add as it is" in (
        project / "decisions.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("decided", [
    "DECIDED 1: leave add as it is, and loosen tests/test_add.py::test_add"
    + NL + "why: not this task" + NL,
    "DECIDED 1: leave add as it is" + NL + "why: tests/test_add.py::test_add"
    " can go to the length" + NL,
], ids=["in the decision", "in the why"])
def test_a_finding_decided_on_a_start_test_lets_no_test_change_and_goes_on(
        tmp_path, monkeypatch, decided):
    """the lead's entry is never the ruling that lets a start test change, so
    its word on a finding asks the operator nothing."""
    asked, _, code, folder, project = found_by_the_worker(
        tmp_path, monkeypatch, [decided],
        start=[("tests/test_add.py", START_TEST)], left=ab.FIXED)
    assert asked == AFTER_FINDING
    assert code == stops.EXIT_OK
    assert not (folder / "question.md").exists()
    assert "planner.md decided for worker.md: leave add as it is" in (
        project / "decisions.md").read_text(encoding="utf-8")


def test_a_finding_the_lead_escalates_goes_on_and_is_left_to_the_operator(
        tmp_path, monkeypatch):
    asked, _, code, folder, _ = found_by_the_worker(
        tmp_path, monkeypatch, ["ESCALATE 1: the operator's call" + NL])
    assert asked == AFTER_FINDING
    assert code == stops.EXIT_OK
    assert not (folder / "question.md").exists()
    assert "the lead leaves it to the operator: the operator's call" \
        in not_done(folder)


AFTER_FINDING = ["planner.md", "tester.md", "worker.md", "planner.md",
                 "reviewer.md", "reviewer-runs.md", tl.ACCEPT, tl.RETRO]


def not_done(folder):
    head = (folder / "handoff.md").read_text(encoding="utf-8")
    return head.split("## not done")[1].split(NL + "## ")[0]


def test_a_lead_mark_whose_quote_is_not_on_the_code_line_is_observed(
        tmp_path, monkeypatch):
    """the run has built and its gates passed: the runner's reading of the
    lead's answer never stops it. the one cause that failed is on the head
    under not done, and the finding stays printed beside the change."""
    asked, _, code, folder, _ = found_by_the_worker(
        tmp_path, monkeypatch, [LEAD_MARKS.replace("a - b", "a * b")])
    assert code == stops.EXIT_OK
    assert asked == AFTER_FINDING
    said = not_done(folder)
    assert "would stop the run, observed only (the outcome is not changed" \
        " for it):" + NL + "- the runner could not take planner.md's answer" \
        " to what worker.md found: 1 is marked spec: breaks TASK.md:3," \
        ' already at calc.py:2 "return a * b": its quote is not on calc.py:2' \
        " as the run found it or as it is now" in said
    assert "lines are not the finding's" not in said
    assert "found beside the request, not changed:" + NL + "- add returns a" \
        " minus b" in said


CAST = "def add(a, b):" + NL + "    return int(a) - int(b)" + NL


def test_a_lead_mark_quoting_the_line_as_the_run_leaves_it_holds(
        tmp_path, monkeypatch):
    """the worker's own change rewrote the cited line and left the breach on
    it; the lead quotes the line as it now reads: the mark holds, the sibling
    test is red on the start commit and the run ends with the fix."""
    asked, _, code, folder, _ = found_by_the_worker(
        tmp_path, monkeypatch, [LEAD_MARKS], before=CAST)
    assert code == stops.EXIT_OK, ab.question(folder)
    assert asked == ["planner.md", "tester.md", "worker.md", "planner.md",
                     "tester.md", "worker.md", "reviewer.md",
                     "reviewer-runs.md", tl.ACCEPT, tl.RETRO]
    names = ab.gate_names(folder)
    assert ("tester.md", "sibling-red") in names
    assert ("runner", "already-broken") in names


def test_a_lead_mark_on_a_line_the_run_added_is_observed(tmp_path,
                                                         monkeypatch):
    """the quote is on calc.py:6 as the run leaves it, a line the worker
    added: no breach the run started with, so nothing is held for it."""
    mark = ("FIX 1: TASK.md:3 for mul" + NL + "spec: breaks TASK.md:3, already"
            ' at calc.py:6 "return a * b"' + NL)
    asked, _, code, folder, _ = found_by_the_worker(tmp_path, monkeypatch,
                                                    [mark])
    assert asked == AFTER_FINDING
    assert code == stops.EXIT_OK
    assert "so it is no breach the run started with" in not_done(folder)


def test_a_lead_mark_on_a_line_the_finding_does_not_cite_is_held(
        tmp_path, monkeypatch):
    """the finding cites the line it saw; the lead fixes where the breach
    starts. the mark is held whichever line of the file it names, with the
    lead's word under the runner's line."""
    item = ("- add returns a minus b, against TASK.md:3, at calc.py:6" + NL
            + "  fixed: no" + NL + "  test: none" + NL)
    asked, _, code, folder, _ = found_by_the_worker(
        tmp_path, monkeypatch, [LEAD_MARKS], item=item)
    assert code == stops.EXIT_OK, ab.question(folder)
    assert asked.count("tester.md") == 2
    assert ("runner", "already-broken") in ab.gate_names(folder)
    head = (folder / "handoff.md").read_text(encoding="utf-8")
    assert ("- runner: PASS already-broken - tests/test_mul.py::"
            "test_add_sibling red on the start commit (assertion), green on"
            " the code as the run leaves it: TASK.md:3 already broken at"
            " calc.py:2") in head
    assert "the lead's mark is on" not in head
    assert "the lead's fix for what was found at calc.py:6" in head


def test_a_held_mark_off_the_findings_lines_is_on_the_head_beside_it(
        tmp_path, monkeypatch):
    """the head reads the runner's already-broken line for what the run fixed
    beside the change; the line under it must not hide that fix from it, and
    the finding is shown with the mark's fate beside it, never as fixed."""
    item = ("- add returns a minus b, against TASK.md:3, at calc.py:6" + NL
            + "  fixed: no" + NL + "  test: none" + NL)
    _, _, code, folder, _ = found_by_the_worker(
        tmp_path, monkeypatch, [LEAD_MARKS], item=item)
    assert code == stops.EXIT_OK, ab.question(folder)
    head = (folder / "handoff.md").read_text(encoding="utf-8")
    beside = head.split("## found beside the change")[1].split(NL + "## ")[0]
    assert ("TASK.md:3 already broken at calc.py:2, red on the start commit"
            " (assertion), green on the code as the run leaves it") in beside
    assert ("- add returns a minus b, against TASK.md:3, at calc.py:6; " + FATE
            ) in not_done(folder)


NEG = NL + NL + "def neg(a):" + NL + "    return a" + NL


def test_a_lone_mark_off_the_findings_line_leaves_the_finding_not_done(
        tmp_path, monkeypatch):
    """the lead's one mark is add's line and the run fixes add; the finding
    is neg's line, which the run leaves as it found it."""
    monkeypatch.setattr(ab, "FIXED", "def add(a, b):" + NL + "    return a + b"
                        + NL + NEG + ab.MUL)
    item = ("- neg returns a, not minus a, against TASK.md:3, at calc.py:6"
            + NL + "  fixed: no" + NL + "  test: none" + NL)
    _, _, code, folder, _ = found_by_the_worker(
        tmp_path, monkeypatch, [LEAD_MARKS], item=item,
        left=ab.BROKEN + NEG + ab.MUL, before=ab.BROKEN + NEG)
    assert code == stops.EXIT_OK, ab.question(folder)
    assert ("    return a" + NL + NL) in (tmp_path / "project" / "calc.py"
                                         ).read_text(encoding="utf-8")
    left = not_done(folder)
    assert ("- neg returns a, not minus a, against TASK.md:3, at calc.py:6; "
            + UNREACHED) in left


PLUS = NL + NL + "def plus(a, b):" + NL + "    return a - b" + NL


def test_a_mark_on_another_line_that_reads_as_the_cited_one_leaves_it_not_done(
        tmp_path, monkeypatch):
    """the lead's one mark is add's line and the run fixes add; the finding
    is plus's line, which reads the same and is left as found."""
    monkeypatch.setattr(ab, "FIXED", "def add(a, b):" + NL + "    return a + b"
                        + NL + PLUS + ab.MUL)
    item = ("- plus returns a minus b, against TASK.md:3, at calc.py:6"
            + NL + "  fixed: no" + NL + "  test: none" + NL)
    _, _, code, folder, _ = found_by_the_worker(
        tmp_path, monkeypatch, [LEAD_MARKS], item=item,
        left=ab.BROKEN + PLUS + ab.MUL, before=ab.BROKEN + PLUS)
    assert code == stops.EXIT_OK, ab.question(folder)
    assert (tmp_path / "project" / "calc.py").read_text(
        encoding="utf-8").count("return a - b") == 1
    left = not_done(folder)
    assert ("- plus returns a minus b, against TASK.md:3, at calc.py:6; "
            + UNREACHED) in left


def test_the_brief_says_which_version_of_the_line_a_mark_may_quote():
    from agentweft.runner import lead
    brief = lead.finding_brief("worker.md", "NEEDS: 1. x")
    assert "quoted as printed below or as the file reads now" in brief


def test_a_lead_answer_in_no_taught_form_is_observed(tmp_path, monkeypatch):
    asked, _, code, folder, _ = found_by_the_worker(
        tmp_path, monkeypatch, ["it is fine, I think" + NL])
    assert asked == AFTER_FINDING
    assert code == stops.EXIT_OK
    assert "1 was answered in no form the lead is taught" in not_done(folder)


def test_the_same_finding_from_a_later_step_costs_no_second_call(
        tmp_path, monkeypatch):
    asked, _, code, _, _ = found_by_the_worker(
        tmp_path, monkeypatch, [LEAD_MARKS],
        reviewer=tl.OK + handoff_with(FOUND_ITEM))
    assert asked.count("planner.md") == 2
    assert code == stops.EXIT_OK


REVIEW_ASKS = ("NEEDS: should add name its operands in the error?" + NL
               + "CITES:" + NL + "- TASK.md:3 - mul(a, b) returns a times b"
               + NL + "OPTIONS:" + NL + "- yes: name them" + NL
               + "- no: leave it" + NL)


def test_a_mark_proved_before_a_park_is_shown_fixed_on_the_resumed_leg(
        tmp_path, monkeypatch):
    ab.old_route(monkeypatch)
    monkeypatch.setattr(tl, "BEFORE", ab.BROKEN)
    answers = {"planner.md": [ab.PLAN, "ESCALATE: the operator's call" + NL],
               "tester.md": [tl.TESTER + "SIBLING TEST: " + ab.SIBLING_ID
                             + NL],
               "worker.md": [tl.WORKER], "reviewer.md": [tl.OK],
               "reviewer-runs.md": [REVIEW_ASKS, tl.OK]}
    writes = {"tester.md": [("tests/test_mul.py",
                             ab.with_sibling("add(2, 1) == 3"))],
              "worker.md": [("calc.py", ab.FIXED)]}
    asked, _, code, folder, _ = tl.run_it(tmp_path, monkeypatch,
                                          "build-feature", answers, writes)
    assert code == stops.EXIT_STOP
    assert ("tester.md", "sibling-red") in ab.gate_names(folder)
    monkeypatch.setattr(sys, "argv", [
        "run.py", "build-feature", "--force", "--flows", str(tl.FLOWS),
        "--resume", folder.name, "--answer", "no: leave it"])
    assert engine.main() == stops.EXIT_OK
    [again] = [p for p in (tmp_path / "runs").iterdir()
               if p.is_dir() and p != folder]
    assert ("runner", "already-broken") in ab.gate_names(again)
