"""the error paths of the asking helpers: a lead the run cannot pay for or
whose go is held, a sibling test that cannot run, does not run to an
outcome or is not the run's, a test file that will not read or parse, a
cite whose file is gone. each one leaves the question with the operator,
or reads as no line and no proof, never as a pass.
"""
import json
import subprocess
import sys
import types

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import snapshot
from agentweft.guardrails.budget import Budget
from agentweft.runner import asking, handoff

NL = chr(10)
QUESTION = "NEEDS: keep amounts as strings, or make them numbers?"
FORGED = "planner.md changed decisions.md"
NEW = "tests/test_new.py::test_amount_is_a_string"


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


@pytest.fixture
def place(tmp_path):
    """a repo whose run added one test, tests/test_new.py."""
    where = tmp_path / "place"
    (where / "tests").mkdir(parents=True)
    (where / "a.py").write_text("def amount(v):" + NL + "    return str(v)"
                                + NL, encoding="utf-8")
    (where / "tests" / "test_a.py").write_text(
        "def test_one():" + NL + "    assert True" + NL, encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")
    start = snapshot.take(where)
    (where / "tests" / "test_new.py").write_text(NL.join([
        "import sys", "from pathlib import Path", "",
        "sys.path.insert(0, str(Path(__file__).resolve().parent.parent))", "",
        "from a import amount", "", "",
        "def test_amount_is_a_string():",
        "    assert amount(2) == 2"]) + NL, encoding="utf-8")
    return where, start


def spent():
    budget = Budget(max_calls=1)
    budget.charge("the prompt", "the answer")
    return budget


def a_run(where, start=None, **kw):
    run = types.SimpleNamespace(
        lead="planner.md", workdir=str(where), start=start, led={}, cut={},
        produced={}, task_text="add --sep",
        budget=types.SimpleNamespace(ahead=lambda n: None))
    run.step = lambda head, previous=None, last="": handoff.Handoff(
        head, "picked" + NL)
    for key, value in kw.items():
        setattr(run, key, value)
    return run


def gated(command):
    return types.SimpleNamespace(steps=[{"gates": [
        {"gate": "red-test", "command": command}]}])


def test_a_question_the_run_cannot_pay_the_lead_for_goes_to_the_operator(
        tmp_path):
    run = a_run(tmp_path, budget=spent())
    out, told, asked = asking.to_lead(run, "worker.md", QUESTION, {}, "run 1")
    assert (out, told) == (None, "")
    assert asked.startswith(QUESTION)
    assert "the run cannot pay for planner.md to decide it, call cap" in asked
    assert run.held_park == {"by": "the lead not asked",
                             "what": "the run cannot pay for planner.md"}


def test_a_lead_go_held_for_a_forged_ruling_is_held_with_why(tmp_path):
    run = a_run(tmp_path, forged={"planner.md": FORGED})
    out, held = asking.lead_go(run, "planner.md", {}, "decide it", None)
    assert held == FORGED
    assert out.meta["passed"] == FORGED
    assert run.forged == {}


def test_a_hand_back_pick_with_no_lead_or_no_budget_leaves_the_park(
        tmp_path):
    assert asking.hand_back_pick(a_run(tmp_path, lead=None), "edits",
                                 "worker.md", QUESTION) \
        == (None, "this flow names no lead to decide it")
    option, why = asking.hand_back_pick(a_run(tmp_path, budget=spent()),
                                        "edits", "worker.md", QUESTION)
    assert option is None
    assert why.startswith("the run cannot pay for planner.md to pick, call"
                          " cap: 1 of 1 calls spent")


def test_a_hand_back_pick_whose_lead_go_is_held_picks_nothing(tmp_path):
    run = a_run(tmp_path, forged={"planner.md": FORGED})
    assert asking.hand_back_pick(run, "conflict", "worker.md", QUESTION) \
        == (None, FORGED)
    out, step, _ = run.picked
    assert step == "worker.md" and out.meta["passed"] == FORGED


def test_a_redo_at_the_cap_the_lead_cannot_take_or_is_held_on_parks(
        tmp_path):
    out, how, why = asking.cap_pass(a_run(tmp_path, budget=spent()),
                                    "reviewer.md", "the work", "VERDICT: redo",
                                    "run 1")
    assert (out, how) == (None, None)
    assert why.startswith("the run cannot pay for planner.md to decide it")
    out, how, why = asking.cap_pass(
        a_run(tmp_path, forged={"planner.md": FORGED}), "reviewer.md",
        "the work", "VERDICT: redo", "run 1")
    assert how is None and why == FORGED
    assert out.meta["passed"] == FORGED


def test_a_sibling_test_with_no_start_commit_or_not_the_run_s_is_not_red(
        place):
    where, start = place
    how, why, left = asking.red_reached(a_run(where), NEW, ["a.py:2"])
    assert (how, left) == (None, {})
    assert why == "the run has no start commit to run " + NEW + " on"
    run = a_run(where, start, fm=gated([sys.executable, "-m", "pytest", "-q",
                                         "{test}"]))
    assert asking.red_reached(run, "tests/test_a.py::test_one", ["a.py:2"]) \
        == (None, "tests/test_a.py::test_one is not a test this run added", {})
    assert asking.red_reached(run, NEW, []) \
        == (None, "no code line is named for " + NEW + " to reach", {})


def test_a_sibling_test_with_no_command_to_run_it_alone_is_not_red(place):
    where, start = place
    assert asking.red_reached(a_run(where, start), NEW, ["a.py:2"]) \
        == (None, NEW + " could not be run alone", {})


def test_a_sibling_test_whose_command_is_not_there_could_not_be_run(place):
    where, start = place
    run = a_run(where, start, fm=gated([str(where / "no-such-python"), "-m",
                                        "pytest", "{test}"]))
    how, why, left = asking.red_reached(run, NEW, ["a.py:2"])
    assert (how, left) == (None, {})
    assert why == NEW + " could not be run on the start commit: not on PATH"


def test_a_sibling_test_that_exits_with_no_outcome_is_not_red(place):
    where, start = place
    run = a_run(where, start, fm=gated([
        sys.executable, "-c", "import sys; sys.exit(3)", "{test}"]))
    assert asking.red_reached(run, NEW, ["a.py:2"]) == (
        None, NEW + " does not run to an outcome on the start commit (exit 3)",
        {})


def test_a_green_check_that_cannot_run_or_finds_no_such_test_is_not_green(
        place):
    where, start = place
    run = a_run(where, start, fm=gated([str(where / "no-such-python"), "-m",
                                        "pytest", "{test}"]))
    said = asking.green_now(run, NEW)
    assert said.startswith(NEW + " could not be run on the code as the run"
                           " leaves it: ")
    run = a_run(where, start, fm=gated([sys.executable, "-m", "pytest", "-q",
                                        "-p", "no:cacheprovider", "{test}"]))
    gone = "tests/test_new.py::test_not_there"
    said = asking.greens_now(run, [gone, NEW])
    assert said[gone].startswith(gone + " could not be run on the code as the"
                                 " run leaves it: pytest exited 4")
    assert said[NEW].startswith(NEW + " could not be run")
    run.greens = None
    assert asking.green_now(run, NEW) \
        == NEW + " does not pass on the code as the run leaves it"


def test_the_asserts_of_a_test_file_that_is_gone_not_utf8_or_broken_are_none(
        tmp_path):
    test = "tests/test_a.py::test_x"
    assert asking.assert_lines(str(tmp_path), test) == []
    (tmp_path / "tests").mkdir()
    path = tmp_path / "tests" / "test_a.py"
    path.write_bytes(b"def test_x():" + NL.encode() + b"    assert '\xff'"
                     + NL.encode())
    assert asking.assert_lines(str(tmp_path), test) == []
    path.write_text("def test_x(:" + NL, encoding="utf-8")
    assert asking.assert_lines(str(tmp_path), test) == []


def test_a_test_name_that_is_a_class_or_not_there_has_no_asserts(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text(NL.join([
        "class TestA:", "    x = 1", "", "    class test_x:", "        pass",
        "", "    def test_y(self):", "        assert 1 == 1"]) + NL,
        encoding="utf-8")
    assert asking.assert_lines(str(tmp_path), "tests/test_a.py::TestA::test_x") \
        == []
    assert asking.assert_lines(str(tmp_path), "tests/test_a.py::test_z") == []
    assert asking.assert_lines(str(tmp_path), "tests/test_a.py::TestA::test_y") \
        == ["assert 1 == 1"]


def test_a_cite_of_a_file_neither_tree_has_reads_as_no_line(place):
    where, start = place
    run = a_run(where, start)
    assert asking.cite_line(run, "gone.py:3") == (None, "")
    assert asking.cite_line(run, "gone.py:3", now=False) == (None, "")
    assert asking.cite_line(run, "a.py:two") == (None, "")
    assert asking.line_seen(str(where), "gone.py", 3) == ""


def test_a_mark_on_a_file_gone_now_has_no_line_to_follow(place):
    where, start = place
    (where / "a.py").unlink()
    assert asking.changed_from(["def amount(v):"], str(where), "a.py", 1) \
        == []


def test_an_earlier_finding_on_a_file_the_run_never_had_is_not_touched(place):
    where, start = place
    earlier = [[{"id": "3.1", "cites": [
        {"as": "gone.py:2", "start": "gone.py:2", "seen": "abc"},
        {"as": "a.py:two", "start": "a.py:two", "seen": "abc"},
        "not a cite"]}, "not an entry"]]
    assert asking.touched_cites(a_run(where, start), earlier) == []


def test_a_kept_copy_already_back_in_place_is_cleared_and_nothing_written(
        tmp_path):
    folder, workdir = tmp_path / "run", tmp_path / "place"
    workdir.mkdir()
    data = ("def amount(v):" + NL + "    return str(v)" + NL).encode("utf-8")
    (workdir / "a.py").write_bytes(data)
    asking.keep(folder, "a.py", data, b"rewritten" + NL.encode())
    assert asking.restore_kept(folder, workdir) == []
    assert (workdir / "a.py").read_bytes() == data
    assert not (folder / asking.RECORD).exists()
    assert not (folder / asking.KEPT / "a.py").exists()


def test_a_kept_record_in_no_shape_the_runner_writes_puts_nothing_back(
        tmp_path):
    folder, workdir = tmp_path / "run", tmp_path / "place"
    folder.mkdir()
    workdir.mkdir()
    (folder / asking.RECORD).write_text(json.dumps(["a.py"]),
                                        encoding="utf-8")
    assert asking.restore_kept(folder, workdir) == []
    (folder / asking.RECORD).write_text("{cut", encoding="utf-8")
    assert asking.restore_kept(folder, workdir) == []
    (folder / asking.RECORD).write_text(json.dumps(
        {"rel": "../outside.py", "kept": "", "wrote": ""}), encoding="utf-8")
    assert asking.restore_kept(folder, workdir) == []


def test_a_record_of_a_fix_in_no_shape_the_runner_writes_says_nothing(place):
    where, start = place
    run = a_run(where, start)
    assert asking.record_fixed(run, {"record": "red then green"}) == ""
    assert asking.record_fixed(run, {"record": {"judged": ""}}) == ""
    assert asking.record_fixed(a_run(where), {"record": {"judged": "x",
                                                         "test": NEW}}) == ""


def test_a_step_off_the_route_or_with_no_red_step_before_it_has_no_test_writer(
        tmp_path):
    route = types.SimpleNamespace(order=["planner.md", "worker.md"])
    run = a_run(tmp_path, wants_red=lambda step: False)
    assert asking.test_writer(run, route, "reviewer.md") is None
    assert asking.test_writer(run, route, "worker.md") is None


def test_a_path_with_no_parts_names_no_test():
    assert asking.test_named("", None) == []
    assert asking.test_named("./", ["tests/test_a.py"]) == []
    assert asking.test_named("C:" + chr(92), None) == []


def test_doubts_and_findings_in_no_shape_a_block_holds_are_passed_over(place):
    where, start = place
    run = a_run(where, start)
    block = {"state": handoff.PRESENT, "doubts": [7, None],
             "adjacent": [["a.py:2"], 3]}
    out = types.SimpleNamespace(block=block, output="", meta={})
    assert asking.spec_doubts(run, "worker.md", out) == []
    assert asking.placed_findings(run, "worker.md", out, 4) == []


def test_a_finding_whose_lead_go_is_held_parks_for_the_operator(place):
    where, start = place
    run = a_run(where, start, forged={"planner.md": FORGED})
    run.rule = lambda *a, **k: pytest.fail("a held go records nothing")
    found = [("a.py:2 returns a string where TASK.md:3 wants a number",
              [("TASK.md:3", "a.py:2")])]
    out, then, asked = asking.finding_pass(run, "reviewer.md", found, {},
                                           "run 1", None)
    assert then == "park"
    assert out.meta["passed"] == FORGED
    assert FORGED in asked
    assert run.held_park["what"] == FORGED
    assert not getattr(run, "adjacent", None)


@pytest.mark.parametrize("broken", [
    {"test": None}, {"test": 7}, {"step": None}],
    ids=["no test", "a test that is no id", "no step"])
def test_a_picked_up_mark_whose_red_first_record_is_in_no_written_shape_reads_as_no_record(
        place, broken):
    where, start = place
    record = {"step": "worker.md", "test": NEW,
              "judged": asking.judged(start, NEW),
              "product": asking.product_seen(start)}
    record.update(broken)
    record = dict((k, v) for k, v in record.items() if v is not None)
    kept = types.SimpleNamespace(state={"adjacent": {"m1": {
        "spec": "TASK.md:3", "at": "a.py:2", "how": "assertion",
        "test": NEW, "record": record}}})
    run = a_run(where, start, kept=kept)
    asking.carry_state(run)
    assert not getattr(run, "state_unread", None)
    assert asking.record_fixed(run, run.adjacent["m1"]) == ""


def test_a_red_first_record_in_the_written_shape_is_read_off(place):
    where, start = place
    h = {"spec": "TASK.md:3", "at": "a.py:2", "how": "assertion",
         "test": NEW, "record": {"step": "worker.md", "test": NEW,
                                 "judged": asking.judged(start, NEW),
                                 "product": asking.product_seen(start)}}
    said = asking.record_fixed(a_run(where, start), h)
    assert said.startswith(NEW + " red on the start commit (assertion)")
    assert said.endswith("the test and the product as that gate ran them")
