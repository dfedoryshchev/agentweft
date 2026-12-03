"""a step that changed nothing and says no test can fail is a claim, never a
failed gate.

a step held to a red test whose `TEST:` line says it wrote none, whose
`FAILS:` line names no failure, and that changed no file of the place makes
a claim: there is nothing to prove red. it is read before the red-test gate.
in a flow with a lead the claim goes to the lead, and the lead's decision
ends the run `done: no change` once the step says none again (the plan's
ASSUMED item that answers the question it asks on a cited line is no such
decision); in a flow with no lead it parks for the operator on the first
go. a step that
changed a file, that names a test, or that has no `TEST:` line at all is
judged by the gate as before.

the pages under tests/no_change_claims/ are answers recorded on runs, word
for word but for a few VERIFIED items, a branch name and a label of the
request cut: the planner's plan that plans no
behaviour, the tester's first, second and third goes of that run, and a
fix-with-test worker that wrote no test.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import gates
from agentweft.orchestrate import decisions
from agentweft.runner import ruling, stops
from test_spec_conflict import a_place, end, folders, go, plain

NL = chr(10)
HERE = Path(__file__).resolve().parent / "no_change_claims"
PLANNER = "planner.md"
TESTER = "tester.md"
WORKER = "worker.md"


def page(name):
    return (HERE / name).read_text(encoding="utf-8")


def numbered(lines, count):
    return NL.join(lines.get(n, "line " + str(n)) for n in range(1, count + 1)) + NL


API = numbered({1: "# API", 39: '- `locations`: a list of `{"location_id",'
                ' "qty"}`, one entry per location the item is stocked in'}, 50)
CONSUMERS = numbered({1: "# consumers", 7: "| pantry-labels | `GET /items/{id}`"
                      " | `name`, `unit`, `locations` (`location_id`, `qty`) |"},
                     7)
APP = "def entry(location_id, qty):" + NL + \
    '    return {"location_id": location_id, "qty": qty}' + NL
STOCK = ("from pantry.app import entry" + NL + NL + NL
         + "def test_entry_shape():" + NL
         + '    assert entry(1, 2) == {"location_id": 1, "qty": 2}' + NL)
LEAD_CLOSES = ("DECIDED: " + ruling.CLOSE + NL
               + "why: docs/api.md:39 already says `qty`, so there is nothing to"
               " build" + NL)


def pantry(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTWEFT_SPEC_GLOBS", "docs")
    return a_place(tmp_path / "project", {
        "docs/api.md": API, "docs/consumers.md": CONSUMERS,
        "pantry/__init__.py": "", "pantry/app.py": APP, "conftest.py": "",
        "tests/test_stock.py": STOCK})


def outcome(folder):
    return json.loads((folder / "manifest.json").read_text(
        encoding="utf-8"))["outcome"]


def read(path):
    return path.read_text(encoding="utf-8") if path.exists() else ""


def feature(tmp_path, monkeypatch, planner, tester, edits=None):
    before = pantry(tmp_path, monkeypatch)
    asked, _, code = go(tmp_path, monkeypatch, "build-feature",
                        plain({PLANNER: planner, TESTER: tester}),
                        edits or (lambda s, n: None), "--task",
                        "Drop `quantity`; we are going back to `qty` only.")
    return asked, code, folders(tmp_path)[-1], before


def unchanged(place, before):
    return all((place / rel).read_bytes() == data
               for rel, data in before.items())


def test_the_plans_assumed_item_answers_and_the_lead_closes_the_claim(
        tmp_path, monkeypatch):
    """the tester asks on docs/api.md:39, the plan's ASSUMED 1 rests on that
    line and answers it, and the tester's next go says none again: as
    recorded, that go failed the red-test gate. the claim it makes then goes
    to the lead, whose decision ends the run."""
    asked, code, folder, before = feature(
        tmp_path, monkeypatch, [page("feature-planner-nothing.md"),
                                LEAD_CLOSES],
        [page("feature-tester-asks.md"), page("feature-tester-none-again.md")])
    assert outcome(folder) == stops.outcome(stops.NO_CHANGE), \
        read(folder / "gates.md")
    assert code == stops.EXIT_OK
    assert asked[:5] == [PLANNER, TESTER, TESTER, PLANNER, TESTER], asked
    assert "worker.md" not in asked
    assert "FAIL red-test" not in read(folder / "gates.md")
    line = end(tmp_path)
    assert line.cause == stops.NO_CHANGE
    assert "the lead's decision" in line.why
    ruled = decisions.read(tmp_path / "project")
    assert ruled[-1].at.strftime(stops.STAMP) in line.why
    assert unchanged(tmp_path / "project", before)


LEAD_BUILDS = ("DECIDED: the request does not hold yet; pantry/app.py still has"
               " to change, so write a red test for the planned behaviour" + NL
               + "why: docs/api.md:39 lists the entry the request changes" + NL)


def test_a_lead_decision_to_build_never_ends_the_run_with_no_change(
        tmp_path, monkeypatch):
    """the lead decides the claim with something other than the close
    option, and the tester says none again: the run never ends `done: no
    change` under a decision that said to build."""
    asked, code, folder, before = feature(
        tmp_path, monkeypatch,
        [page("feature-planner-nothing.md"), LEAD_BUILDS],
        [page("feature-tester-none.md"), page("feature-tester-none-again.md")])
    assert asked[:4] == [PLANNER, TESTER, PLANNER, TESTER], asked
    assert outcome(folder) != stops.outcome(stops.NO_CHANGE)
    assert code == stops.EXIT_STOP
    assert end(tmp_path).cause != stops.NO_CHANGE
    assert unchanged(tmp_path / "project", before)


@pytest.mark.parametrize("decided", [
    "close: the request already holds", "`close: the request already holds`",
    "Close: the request already holds, docs/api.md:39 says qty"])
def test_the_lead_closes_a_claim_only_by_the_close_option(decided):
    question = ruling.no_change_claim(TESTER, page("feature-tester-none.md"))
    assert "- " + ruling.CLOSE in question.split(NL)
    pick = ruling.close_pick(TESTER, question)
    assert pick(decided) == (ruling.CLOSE, "")


@pytest.mark.parametrize("decided", [
    "close the request as already done", "the request does not hold yet",
    "do not close: write a test", "closed", "",
    "close: not yet, write the test first",
    "close: the request already holds nothing, write a test"])
def test_any_other_decision_is_told_to_the_step_as_written(decided):
    question = ruling.no_change_claim(TESTER, page("feature-tester-none.md"))
    assert ruling.close_pick(TESTER, question)(decided) == (decided, "")


def test_a_question_that_is_no_claim_takes_no_close_pick():
    assert ruling.close_pick(TESTER, "NEEDS: which key?") is None
    assert ruling.close_pick(TESTER, None) is None
    question = ruling.no_change_claim(TESTER, page("feature-tester-none.md"))
    assert ruling.close_pick(WORKER, question) is None


def other_choice(plan):
    out = []
    for line in plan.split(NL):
        if line.startswith("- behaviour: none planned."):
            line = ("- behaviour: `GET /items/{id}` entries drop the"
                    " `quantity` key and keep `qty`.")
        elif line == "  file: none":
            line = "  file: pantry/app.py"
        elif line.startswith("- No behaviour is planned and no test"):
            line = ("- The entry keeps `location_id` first, in the order the"
                    " spec lists it")
        elif line.startswith("  why: docs/api.md:39 and docs/consumers.md:7"):
            line = ("  why: docs/api.md:39 and docs/consumers.md:7 list"
                    " `location_id` before `qty`")
        out.append(line)
    return NL.join(out)


def test_an_assumed_item_on_the_cited_line_never_closes_the_run(
        tmp_path, monkeypatch):
    """a plan that plans a behaviour and holds an ASSUMED item on another
    choice resting on the same lines: the item answers the tester's question
    by its cite, and the tester saying none again is a claim for the lead,
    never a run ended with no change that nobody decided."""
    plan = other_choice(page("feature-planner-nothing.md"))
    assert "file: pantry/app.py" in plan and "`location_id` first" in plan
    asked, code, folder, _ = feature(
        tmp_path, monkeypatch, [plan, LEAD_CLOSES],
        [page("feature-tester-asks.md"), page("feature-tester-none-again.md")])
    assert asked[:4] == [PLANNER, TESTER, TESTER, PLANNER], asked
    assert "ASSUMED" not in end(tmp_path).why


def test_a_tester_that_says_none_with_no_question_goes_to_the_lead(
        tmp_path, monkeypatch):
    """the tester's first go as recorded: `TEST: none`, nothing changed, no
    QUESTION. it failed the red-test gate twice and stopped the run."""
    asked, code, folder, before = feature(
        tmp_path, monkeypatch,
        [page("feature-planner-nothing.md"), LEAD_CLOSES],
        [page("feature-tester-none.md"), page("feature-tester-none-again.md")])
    assert "FAIL red-test" not in read(folder / "gates.md")
    assert asked[:4] == [PLANNER, TESTER, PLANNER, TESTER], asked
    assert outcome(folder) == stops.outcome(stops.NO_CHANGE)
    assert code == stops.EXIT_OK
    line = end(tmp_path)
    assert "the lead's decision" in line.why
    [ruled] = decisions.read(tmp_path / "project")
    assert "tester.md could not make a test fail" in ruled.why
    assert unchanged(tmp_path / "project", before)


def test_a_fix_worker_that_says_none_parks_on_the_first_go(tmp_path,
                                                           monkeypatch):
    """fix-with-test names no lead: the worker's first go as recorded, whose
    question cites only decisions.md, failed the red-test gate twice."""
    a_place(tmp_path / "project", {
        "pantry/api/app.py": numbered({1: "ROUTES = []"}, 21),
        "conftest.py": "", "TASK.md": "# pantry" + NL})
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test",
                        plain({WORKER: [page("fix-worker-none.md")]}),
                        lambda s, n: None, "--task",
                        "Revert the shopping list: remove the endpoints and"
                        " the page.")
    folder = folders(tmp_path)[-1]
    assert asked.count(WORKER) == 1, read(folder / "gates.md")
    assert outcome(folder) == "needs the operator: ruling"
    assert code == stops.EXIT_STOP
    question = read(folder / "question.md")
    assert question.startswith("NEEDS: worker.md could not make a test fail,"
                               " and asks: Was the shopping list built")
    assert "Close the request as already done" in question
    assert "FAIL red-test" not in read(folder / "gates.md")


@pytest.mark.parametrize("rel,text", [
    ("tests/test_more.py", "def test_more():" + NL + "    assert True" + NL),
    ("pantry/app.py", APP + NL + "# seen" + NL)], ids=["test", "product"])
def test_a_step_that_changed_a_file_is_still_judged_by_the_gate(
        tmp_path, monkeypatch, rel, text):
    place = tmp_path / "project"

    def edits(step, n):
        if step == TESTER:
            (place / rel).write_text(text, encoding="utf-8")
    asked, code, folder, _ = feature(
        tmp_path, monkeypatch, [page("feature-planner-nothing.md"),
                                LEAD_CLOSES],
        [page("feature-tester-none.md")], edits)
    assert asked.count(TESTER) == 2
    assert PLANNER not in asked[2:]
    assert outcome(folder) == stops.outcome(stops.GATE)
    assert "FAIL red-test" in read(folder / "gates.md")


def test_a_test_that_is_not_there_and_no_claim_is_still_a_failed_gate(
        tmp_path, monkeypatch):
    named = ("FAILS: assert 'quantity' not in entry(1, 2)" + NL
             + "TEST: tests/test_gone.py" + NL + NL)
    asked, code, folder, _ = feature(
        tmp_path, monkeypatch, [page("feature-planner-nothing.md")], [named])
    assert outcome(folder) == stops.outcome(stops.GATE)
    assert "tests/test_gone.py is not in" in read(folder / "gates.md")


def test_a_claim_under_needs_parks_in_one_leg_as_before(tmp_path,
                                                        monkeypatch):
    a_place(tmp_path / "project", {"pantry/api/app.py": "ROUTES = []" + NL,
                                   "conftest.py": "", "TASK.md": "# p" + NL})
    asks = ("NEEDS: nothing was built, so nothing can fail; close the request?"
            + NL + "TEST: none" + NL)
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test",
                        plain({WORKER: [asks]}), lambda s, n: None,
                        "--task", "remove the list page")
    assert asked.count(WORKER) == 1
    assert code == stops.EXIT_STOP
    assert "FAIL red-test" not in read(folders(tmp_path)[-1] / "gates.md")


TOP = "nothing to build here." + NL + NL


@pytest.mark.parametrize("said", [
    "FAILS: none" + NL + "TEST: none" + NL,
    "FAILS: nothing. No test was written." + NL + "TEST: none." + NL,
    "FAILS: none" + NL + "TEST: no test file was written." + NL,
    "FAILS: none" + NL + "TEST:" + NL,
    "TEST: none written. No file was added and there is nothing to commit."
    + NL],
    ids=["none", "none-dot", "sentence", "blank", "no-fails-line"])
def test_the_claim_reads_every_way_the_test_line_says_none(said):
    claim = ruling.no_change_claim(TESTER, TOP + said)
    assert claim.startswith("NEEDS: tester.md" + ruling.NO_RED)


@pytest.mark.parametrize("said", [
    "FAILS: none" + NL,
    "FAILS: assert 1 == 2" + NL + "TEST: none" + NL,
    "FAILS: none" + NL + "TEST: tests/test_a.py" + NL,
    "FAILS: none" + NL + "- TEST: none" + NL,
    "FAILS: none" + NL + "test: none" + NL],
    ids=["no-test-line", "a-failure", "a-test", "bulleted", "lower-case"])
def test_anything_else_is_no_claim(said):
    assert ruling.no_change_claim(TESTER, TOP + said) is None


def test_the_claim_carries_the_steps_own_question_and_recommendation():
    claim = ruling.no_change_claim(WORKER, page("fix-worker-none.md"))
    first = claim.split(NL)[0]
    assert first.startswith("NEEDS: worker.md could not make a test fail, and"
                            " asks: Was the shopping list built")
    assert "RECOMMEND: Close the request as already done" in claim
    plain_claim = ruling.no_change_claim(TESTER, page("feature-tester-none.md"))
    assert plain_claim.split(NL)[0] == (
        "NEEDS: tester.md could not make a test fail, and asks: it wrote no"
        " test and changed no file of the place, and says: nothing. No test"
        " was written. does the request already hold?")


def test_a_test_file_whose_name_opens_with_none_is_a_test(tmp_path):
    (tmp_path / "nonempty_test.py").write_text(
        "def test_x():" + NL + "    assert [] == [1]" + NL, encoding="utf-8")
    said = "FAILS: assert [] == [1]" + NL + "TEST: nonempty_test.py::test_x" + NL
    assert not ruling.unnamed(said, "TEST", missing=False)
    gate = gates.build({"gate": "red-test", "command": [
        sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
        "{test}"]}, where=tmp_path)
    r = gate.run(said)
    assert r, r.detail


@pytest.mark.parametrize("said", ["none", "none.", "no test file was written.",
                                  "none written. No file was added"])
def test_the_red_test_gate_reads_a_test_line_saying_none_as_no_test(
        tmp_path, said):
    gate = gates.build({"gate": "red-test", "command": [
        "python", "-m", "pytest", "-q", "{test}"]}, where=tmp_path)
    r = gate.run("FAILS: none" + NL + "TEST: " + said + NL)
    assert not r
    assert "says no test was written" in r.detail
    assert "is not in" not in r.detail
    assert "cannot read" not in r.detail
