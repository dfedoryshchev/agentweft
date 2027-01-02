"""a suite that is only a command, `run:`: green is the exit 0, and its red
then green is three readings of that one command.

`stub_command.py` stands in for the command.
"""
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, ".")
from agentweft.flow import spec as flowspec
from agentweft.guardrails import (redorder, retrofence, snapshot, suitegates,
                                  suites)
from agentweft.guardrails.gates import build
from agentweft.guardrails.gates.base import machines
from agentweft.mcp import projectfile
from agentweft.orchestrate import project
from agentweft.runner import doctor, retro, stops, summary, undone

from test_commit_modes import git, read
from test_suite_flows import OK, Web
from test_suite_gates import NL, put, said
from test_suite_several import FLOW, SHOP, bad, entry, held
from test_wrong_test import PLAN

STUB = str(Path(__file__).resolve().parent / "stub_command.py")
OLD, NEW = "api/tests/OldTests.cs", "api/tests/TotalTests.cs"
CODE = "api/src/Total.cs"
RED = "exit 1 (by exit code). the runner said: Error: TotalTests.cs asks for" \
    " discount"
WITH = "the command of api-unit was red with {} there"
WAS_RED = WITH + " before the code, and ends in exit 0 now"


def command(**more):
    out = dict({"name": "api-unit", "in": "api", "files": [
        "api/tests/**/*Tests.cs"], "run": ["dotnet", "test", "--no-restore"]},
        **more)
    return {k: v for k, v in out.items() if v is not None}


class Api(object):
    """a place whose api folder has a test command, and the gates on it."""

    def __init__(self, tmp, monkeypatch, *beside, ready=True, folder="api",
                 **more):
        self.place, self.log = tmp / "my [shop] (all)", tmp / "log.txt"
        put(self.place, folder + "/src/Total.cs", "old")
        put(self.place, folder + "/tests/OldTests.cs", "old")
        git(self.place, "init", "-q")
        git(self.place, "add", ".")
        git(self.place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
            "-qm", "start")
        self.fm = suites.apply(flowspec.FlowSpec(FLOW), held(command(**dict({
            "run": [sys.executable, STUB, str(self.log)]}, **more)), *beside))
        self.start = snapshot.take(self.place)
        if ready:
            suitegates.keep_start(self.start, self.ready())
        self.order = redorder.Order(self.start,
                                    cmd=redorder.test_command(self.fm))

    def ready(self, **how):
        return suitegates.ready(self.fm, lambda s, g: True, self.place, **how)

    def gate(self, name, answer="done", **opts):
        gate, = [g for s in self.fm.steps for g in s["gates"]
                 if g["gate"] == name]
        return build(dict(gate, **opts), where=str(self.place),
                     start=self.start, order=self.order).run(answer)

    def red(self, *files):
        return self.gate("red-test", said(*(files or (NEW,))))

    def proves(self, *files):
        r = self.red(*files)
        assert r.ok, r.detail
        assert self.order.proven("tester.md", [r], said(*(files or (NEW,))))
        return r

    def ran(self):
        return read(self.log).splitlines()


@pytest.fixture
def api(tmp_path, monkeypatch):
    return Api(tmp_path, monkeypatch)


# --- what the project file may say


def test_an_entry_that_is_only_a_command_reads_back():
    one, = suites.declared(held(command()))
    assert one.by_exit and one.runner == ""
    for whole in (True, False):
        assert one.command(whole, True) == ["dotnet", "test", "--no-restore"]
    assert not suites.declared(held(entry("web-unit", "web")))[0].by_exit


@pytest.mark.parametrize("more, wants", [
    ({"run": None}, "needs a runner, one of: vitest, or run:, a command that"
     " ends in exit 0 when its tests pass"),
    ({"run": []}, "run is empty"),
    ({"run": "dotnet test"}, "run should be a list"),
    ({"run": ["dotnet", "{test}"]}, "run: {test} is the runner's to fill in"),
    ({"run": ["npm", "test"]}, "run: npm is a .cmd file on Windows"),
    ({"runner": "vitest"}, "runner: goes with a runner that writes results,"
     " and run: is a command read by its exit. say one of them"),
    ({"start": ["node"]}, "start: goes with"),
    ({"args": ["-x"]}, "args: goes with"),
    ({"control": OLD}, "control: goes with"),
    ({"timeout": 9}, "timeout: goes with"),
    ({"files": None}, "needs files"),
])
def test_a_bad_command_entry_is_refused_in_plain_words(more, wants):
    found = bad(command(**more))
    assert len(found) == 1 and found[0].startswith("tests: api-unit: " + wants)


def test_the_yes_to_a_project_file_shows_the_command_as_it_is():
    assert projectfile.listed(held(command(), entry("web-unit", "web")))[:3] \
        == ["it names 3 commands the run can start as you:",
            "- tests api-unit (every file, in api): dotnet test --no-restore",
            "- tests web-unit (one file, in web): node"
            " node_modules/vitest/vitest.mjs run <file> --allowOnly=false"
            " --coverage.enabled=false"]


def test_every_interpreter_a_command_starts_is_looked_for(tmp_path,
                                                          monkeypatch):
    fm = suites.apply(flowspec.FlowSpec(FLOW), held(
        entry("web-unit", "web"), command(run=["python", "-m", "pytest"])))
    assert dict(doctor.pythons_of(fm))["python"] is True


@pytest.mark.parametrize("program, level, says", [
    (sys.executable, "ok", "a run starts only once the command ends in exit 0,"
     " which doctor does not run: "),
    ("no-such-program", "FAIL", "no-such-program, which starts it, is not on"
     " PATH")])
def test_the_setup_check_looks_for_the_program_and_starts_nothing(
        api, program, level, says):
    _, line = doctor.suite_lines(held(command(
        run=[program, "tests/App.Tests", "--no-restore"])), api.place)
    assert (line.level, line.what) == (level, "suite api-unit")
    assert says in line.detail and len(api.ran()) == 1


# --- green


def test_an_entry_that_is_only_a_command_is_green_on_exit_0_and_not_on_any_other(
        api):
    r = api.gate("command")
    assert r.ok and r.detail == "exit 0 (by exit code)"
    put(api.place, NEW, "discount")
    r = api.gate("command")
    assert not r.ok and not r.broke and r.detail == RED
    for exit in (2, 5, 255, -9):
        assert suites.by_exit(exit).state == suites.RED
    assert suites.by_exit(None).state == suites.BROKE


@pytest.mark.parametrize("folder", ["api", SHOP])
def test_it_is_started_in_its_own_folder(tmp_path, monkeypatch, folder):
    api = Api(tmp_path, monkeypatch, folder=folder, **{
        "in": folder, "files": [folder + "\\tests\\*Tests.cs"]})
    assert api.ran() == [ascii((api.place / folder).resolve().as_posix())]
    put(api.place, folder + "/tests/TotalTests.cs", "discount")
    r = api.proves(folder + "\\tests\\TotalTests.cs")
    assert list(r.files) == [folder + "/tests/TotalTests.cs"]


# --- red then green


def test_red_then_green_by_three_readings_of_one_command(api):
    put(api.place, NEW, "discount")
    r = api.proves()
    assert r.detail.startswith(
        "red, " + NEW + ": " + RED + ", and exit 0 as the run started, with"
        " no product file moved since. the whole command took ")
    assert api.order.before("worker.md", "product") == ""
    put(api.place, CODE, "old discount")
    r = api.gate("red-first")
    assert r.ok and r.detail == WAS_RED.format(NEW)
    test, = r.tests
    assert test["before"] == "red" and test["after"] == "green"
    assert test["kind"] == RED and "in api" in test["run"]
    assert not r.would
    assert len(api.ran()) == 3
    passes = [{"step": "worker.md", "gates": [
        {"gate": "red-first", "ok": True, "detail": r.detail, "tests": r.tests,
         "command": summary.gate_commands(api.fm, "worker.md", "", [r])[1]}]}]
    assert summary.by_hand(passes, api.order.proof)[1].endswith(
        "stub_command.py " + str(api.log) + " (in api)")


def test_a_command_that_stays_red_is_no_green(api):
    put(api.place, NEW, "discount")
    api.proves()
    put(api.place, CODE, "old price")
    r = api.gate("red-first")
    assert not r.ok and r.detail == NEW + " does not pass with the change: " \
        + NEW + ": " + RED


def test_several_files_are_one_start_and_one_reading(api):
    put(api.place, NEW, "discount")
    put(api.place, "api/tests/ZeroTests.cs", "discount")
    r = api.proves(NEW, "api/tests/ZeroTests.cs")
    assert len(r.files) == 2 and len(api.ran()) == 2
    put(api.place, CODE, "old discount")
    assert api.gate("red-first").detail == WAS_RED.format(
        NEW + ", api/tests/ZeroTests.cs")
    assert len(api.ran()) == 3


def test_a_test_added_once_the_command_is_red_is_not_shown_red(api):
    """its exit was not 0 before that test was there."""
    put(api.place, NEW, "discount")
    api.proves()
    more = "api/tests/ZeroTests.cs"
    put(api.place, more, "old")
    r = api.red(more)
    late = more + " is not shown red: the command of api-unit was red before" \
        " it was there, so its exit says nothing of it"
    assert r.ok and not r.files and r.detail == late
    assert r.would == ["to read: " + late]
    assert not api.order.joins("tester.md", [r])
    put(api.place, CODE, "old discount")
    r = api.gate("red-first")
    assert {t["test"]: t["before"] for t in r.tests} == {
        NEW: "red", more: "not shown red"}
    assert r.detail.startswith(WAS_RED.format(NEW) + "; not shown red")
    # with the first one gone, the red is of the one that is there
    (api.place / NEW).unlink()
    put(api.place, CODE, "old")
    put(api.place, more, "discount")
    assert list(api.red(more).files) == [more]


def test_a_helper_on_the_test_line_is_no_test(api):
    helper = "api/tests/Fixture.cs"
    none = helper + " is no test file of api-unit (files:" \
        " api/tests/**/*Tests.cs), so no exit shows a red of it"
    put(api.place, helper, "discount")
    r = api.red(helper)
    assert not r.ok and not r.broke and r.detail == none + ". name the test" \
        " file on the TEST: line"
    assert len(api.ran()) == 1
    put(api.place, NEW, "discount")
    r = api.red(helper)
    assert r.ok and list(r.files) == [NEW] and "to read: " + none in r.would


def test_an_exit_that_changed_with_no_product_file_moved_is_not_counted(
        tmp_path, monkeypatch):
    """a command that is red once in a while."""
    count = tmp_path / "n.txt"
    put(tmp_path, "flicker.py", NL.join((
        "import pathlib, sys", "p = pathlib.Path(sys.argv[1])",
        "n = int(p.read_text()) if p.exists() else 0",
        "p.write_text(str(n + 1))", "sys.exit(n == 1)")))
    api = Api(tmp_path, monkeypatch, run=[
        sys.executable, str(tmp_path / "flicker.py"), str(count)])
    put(api.place, NEW, "old")
    api.proves()
    r = api.gate("red-first")
    assert r.ok and [t["before"] for t in r.tests] == ["not shown red"]
    assert r.would[0] == (
        "to read: " + NEW + " is not counted as red then green: no product"
        " file has moved since the run started, so nothing here shows what"
        " turned the command")


def test_a_second_reading_that_is_still_0_is_no_red(tmp_path, monkeypatch):
    """a command that never takes the new test in."""
    log = str(tmp_path / "log.txt")
    api = Api(tmp_path, monkeypatch, run=[sys.executable, STUB, log, "deaf"])
    put(api.place, NEW, "discount")
    r = api.red()
    assert not r.ok and not r.broke and r.detail == (
        "the test passed before the patch: " + NEW + ". api-unit still ends in"
        " exit 0 with it there, so its command may not take that file in")
    assert not api.order.proven("tester.md", [r], said(NEW))


def test_a_product_file_changed_before_the_second_reading_is_no_red(api):
    put(api.place, NEW, "discount")
    put(api.place, CODE, "older")
    r = api.red()
    assert not r.ok and r.broke and r.detail.startswith(
        "could not show red: product code is written (" + CODE + ")")


def test_with_no_start_reading_no_red_is_shown(tmp_path, monkeypatch):
    api = Api(tmp_path, monkeypatch, ready=False)
    put(api.place, NEW, "discount")
    r = api.red()
    assert not r.ok and r.broke and r.detail == (
        "could not show red: api-unit was not seen green as the run started,"
        " and an exit says nothing of which test failed")


def test_a_test_file_changed_after_the_second_reading_voids_the_proof(api):
    put(api.place, NEW, "discount")
    api.proves()
    put(api.place, CODE, "old price")
    put(api.place, NEW, "price")
    r = api.gate("red-first")
    assert r.tests[0]["before"] == "not shown red"
    assert r.would[0] == (
        "to read: " + NEW + " is not counted as red then green: it has changed"
        " since the red was read, and an exit says nothing of which test"
        " failed then")


def test_the_head_calls_a_file_changed_since_no_red_test_either(api):
    put(api.place, NEW, "discount")
    api.proves()
    put(api.place, CODE, "old discount")
    passes = [{"gates": [{"gate": "red-first", "ok": True, "tests": api.gate(
        "red-first").tests}]}]
    put(api.place, NEW, "old")
    gate, = summary.uncounted(passes, api.order.not_counted())[0]["gates"]
    assert summary.red_counts(gate, api.order.proof) == (
        "0 written first and red; " + NEW + " changed since the command of"
        " api-unit was red with it there, so not counted")


def test_lines_only_added_later_void_it_too_and_as_the_run_ends(api):
    """of a runner whose results are read a whole test added voids nothing:
    there the test that failed is known by its title."""
    more = "discount" + NL + "// more"
    put(api.place, NEW, "discount")
    api.proves()
    put(api.place, CODE, "old " + more)
    assert api.gate("red-first").tests[0]["before"] == "red"
    assert api.order.not_counted() == []
    put(api.place, NEW, more)
    assert api.order.not_counted() == [NEW]
    line, = undone.unproved(SimpleNamespace(order=api.order), "worker.md")
    assert line.endswith("took lines since as worker.md left it: its red was"
                         " read by an exit, which does not say which test"
                         " failed")
    assert api.gate("red-first").tests[0]["before"] == "not shown red"


@pytest.mark.parametrize("beside, then, counted", [
    ("api/tests/Fixture.cs", "mended", False),
    ("api/tests/Fixture.cs", None, False),
    (OLD, "old ", False),
    # of another folder, and no other suite says that it is its own
    ("web/tests/fixture.ts", "mended", False)])
def test_what_else_the_tests_hold_has_to_be_as_it_was(api, beside, then,
                                                      counted):
    if beside != OLD:
        put(api.place, beside, "broken")
    put(api.place, NEW, "discount")
    api.proves()
    put(api.place, CODE, "old discount")
    if then is None:
        (api.place / beside).unlink()
    else:
        put(api.place, beside, then)
    r = api.gate("red-first")
    by = {t["test"]: t["before"] for t in r.tests}
    assert r.ok and (by[NEW] == "red") is counted
    assert any(beside + ", which it may use, has moved" in w
               for w in r.would) is not counted


@pytest.mark.parametrize("beside, then", [
    ("api/tests/Fixture.cs", "mended"), ("api/tests/Fixture.cs", None),
    ("api/tests/Added.cs", "new")])
def test_a_helper_moved_before_the_code_has_the_red_shown_again(api, beside,
                                                                then):
    """by another go of the tests step, which names another test: the whole
    command is read again and the proof holds the helper as it is now."""
    if beside.endswith("Fixture.cs"):
        put(api.place, beside, "broken")
    put(api.place, NEW, "discount")
    api.proves()
    if then is None:
        (api.place / beside).unlink()
    else:
        put(api.place, beside, then)
    more = "api/tests/ZeroTests.cs"
    put(api.place, more, "discount")
    r = api.red(more)
    assert r.ok and list(r.files) == [NEW]
    assert api.order.proven("tester.md", [r], said(more))
    put(api.place, CODE, "old discount")
    assert {t["test"]: t["before"] for t in api.gate("red-first").tests} == {
        NEW: "red", more: "not shown red"}


def test_a_test_called_wrong_ends_the_proof_of_the_files_beside_it(api):
    """an exit does not say which test failed, so once one that was red is
    written again, none beside it is known to have been red by itself."""
    more = "api/tests/ZeroTests.cs"
    put(api.place, NEW, "discount")
    put(api.place, more, "price")
    api.proves(NEW, more)
    put(api.place, CODE, "old discount price")
    api.order.called_wrong({redorder.norm(more)},
                           {more: 'spec TASK.md:1 "one"'})
    put(api.place, more, "discount price")
    r = api.gate("red-first")
    assert r.ok and [t["before"] for t in r.tests] == ["not shown red"] * 2
    assert "to read: " + NEW + " is not counted as red then green: " + more \
        + ", which it may use, has moved since it was red, so what failed" \
        " then may have been in there" in r.would
    assert api.order.unseen()[0].startswith(
        more + " was rewritten after the code was there and never seen red:")


@pytest.mark.parametrize("word, gate", [("old", "kept"),
                                        ("gone", "restored")])
def test_tests_the_retro_adds_are_judged_by_one_start(api, word, gate):
    """the command says nothing of one file, so what it ends in is said of
    each that was added, and it is not started for each."""
    before = retrofence.keep(api.place, start=api.start)
    more = "api/tests/ZeroTests.cs"
    put(api.place, NEW, word)
    put(api.place, more, "old")
    out = retrofence.hold(before, tests=retro.test_gate(SimpleNamespace(
        start=api.start, fm=api.fm, order=api.order), ""))
    held = dict((e["path"], (e["gate"], e["why"])) for e in out.entries)
    assert held[NEW][0] == held[more][0] == gate
    assert gate == "kept" or "the whole suite: " + RED.replace(
        "discount", "gone") in held[NEW][1]
    # the first is the one as the run started
    assert len(api.ran()) == 2


def test_what_the_command_prints_is_hidden_wherever_it_is_kept(api, tmp_path):
    word = "sk-ant-api03-" + "Ab9" * 20
    put(api.place, NEW, word)
    r = api.proves()
    assert word not in json.dumps(api.order.proof)
    seen = suitegates.as_kind(suites.by_exit(1, "Error: " + word))
    assert word not in str(seen)
    assert r.files


def test_a_helper_added_beside_the_code_is_named_and_a_new_test_is_not(api):
    put(api.place, NEW, "discount")
    api.proves()
    put(api.place, CODE, "old discount")
    put(api.place, "api/tests/MoreTests.cs", "old")
    r = api.gate("red-first")
    assert [t["before"] for t in r.tests] == ["red", "not shown red"]
    put(api.place, "api/tests/Fixture.cs", "new")
    r = api.gate("red-first")
    assert r.tests[0]["before"] == "not shown red"


def test_an_existing_test_that_was_updated_is_red_then_green_too(api):
    put(api.place, OLD, "discount")
    r = api.proves(OLD)
    assert list(r.files) == [OLD] and not r.would
    put(api.place, CODE, "old discount")
    r = api.gate("red-first")
    assert r.ok and [t["before"] for t in r.tests] == ["red"]
    assert summary.red_counts({"tests": r.tests}, api.order.proof) == \
        WITH.format(OLD)


def test_a_program_that_is_not_there_is_never_red(tmp_path, monkeypatch):
    api = Api(tmp_path, monkeypatch, ready=False, run=["no-such-program"])
    with pytest.raises(ValueError, match="nothing is spent: the whole suite is"
                                         " not green as it is: not on PATH"):
        api.ready()
    api.start.exits = {"api-unit": suites.GREEN}
    put(api.place, NEW, "discount")
    r = api.red()
    assert not r.ok and r.broke and "not on PATH: no-such-program" in r.detail
    assert machines(r, str(api.place))


def test_a_timeout_is_sent_back_and_is_no_red(tmp_path, monkeypatch):
    api = Api(tmp_path, monkeypatch, suite_timeout=4)
    put(api.place, NEW, "!hang")
    r = api.red()
    assert not r.ok and not machines(r, str(api.place))
    assert "timed out after 4s" in r.detail and r.detail.endswith(
        "raise suite_timeout: of the suite in the project file")


def test_a_red_read_by_results_is_not_closed_by_an_exit(api):
    """a proof carried from a run whose project file was another."""
    put(api.place, NEW, "discount")
    api.proves()
    put(api.place, CODE, "old discount")
    api.order.proof["seen"][NEW][0] = suites.RED
    r = api.gate("red-first")
    assert r.tests[0]["before"] == "not shown red"
    assert "its red was not read by an exit" in r.would[0]


# --- as a run starts, and one picked up


def test_the_start_reading_is_said_and_a_red_one_refuses(api, capsys):
    began = api.ready()
    assert began.exits == {"api-unit": suites.GREEN}
    out = capsys.readouterr().out.splitlines()
    assert out[0].endswith(" (in api). this runs the project's own test"
                           " commands, and whatever they reach (a database, a"
                           " service, what a .env names)")
    assert out[1:] == ["the whole suite is green as the run starts: exit 0"
                       " (by exit code)"]
    put(api.place, OLD, "gone")
    with pytest.raises(ValueError) as e:
        api.ready()
    assert "the whole suite is not green as it is: exit 1 (by exit code)" \
        in str(e.value)
    assert "a failing test that is there for this very task is given with" \
        " --continue HEAD" in str(e.value)
    began = api.ready(carrying=True)
    assert began.exits["api-unit"].startswith("exit 1 (by exit code). the")
    assert "red as the run starts, and carried: exit 1" \
        in capsys.readouterr().out


def test_a_flow_with_no_command_gate_still_takes_the_start_reading(
        tmp_path, monkeypatch):
    monkeypatch.setitem(FLOW, "steps", [FLOW["steps"][0]])
    api = Api(tmp_path, monkeypatch)
    assert api.start.exits == {"api-unit": suites.GREEN}


def test_a_picked_up_run_holds_the_reading_and_the_proof(api, tmp_path):
    put(api.place, NEW, "discount")
    api.proves()
    api.start.save(tmp_path / "run")
    api.order.save(tmp_path / "run")
    api.start = snapshot.load(tmp_path / "run")
    assert api.start.exits == {"api-unit": suites.GREEN}
    api.order = redorder.Order(api.start, cmd=api.order.cmd, proof=redorder
                               .load(tmp_path / "run")[1])
    assert api.order.recheck() == ""
    put(api.place, CODE, "old discount")
    assert api.gate("red-first").tests[0]["before"] == "red"


def test_a_run_goes_on_from_another_runs_proof(api, tmp_path):
    put(api.place, NEW, "discount")
    api.proves()
    api.order.save(tmp_path / "run")
    now = snapshot.take(api.place)
    assert redorder.carry_run(tmp_path / "run", "one", now)[0]["seen"][NEW][
        0] == suites.EXIT


# --- a failing test the operator gives, --continue <commit>


GIVEN = "red as given, by exit code: exit 1. the runner said: Error:" \
    " TotalTests.cs asks for discount"


def given(api, word="discount"):
    """a run started on NEW, which fails and is not committed."""
    put(api.place, NEW, word)
    began = api.ready(carrying=True)
    api.start = snapshot.take(api.place)
    suitegates.keep_start(api.start, began)
    api.order = redorder.Order(api.start, cmd=api.order.cmd)
    api.order.proof, why = redorder.carry_commit(api.start, "HEAD",
                                                 api.order.cmd)
    return why


def test_a_failing_test_that_is_given_is_the_red_and_its_exit_0_the_green(api):
    assert given(api) == ""
    # the reading the start took is the red: no second start of the command
    assert len(api.ran()) == 2
    seen, = api.order.proof["seen"].values()
    assert seen[:2] == [suites.EXIT, GIVEN]
    assert list(api.order.proof["tests"]) == [NEW]
    assert api.order.before("worker.md", "product") == ""
    r = api.gate("red-first")
    assert not r.ok and "does not pass with the change" in r.detail
    put(api.place, CODE, "old discount")
    r = api.gate("red-first")
    assert r.ok and [(t["before"], t["kind"]) for t in r.tests] == [
        ("red", GIVEN)]
    assert r.detail == WAS_RED.format(NEW) + "; red as given, by exit code: " \
        + NEW


def test_a_given_test_that_is_green_as_the_run_starts_is_no_red(api):
    put(api.place, NEW, "old")
    began = api.ready(carrying=True)
    api.start = snapshot.take(api.place)
    suitegates.keep_start(api.start, began)
    proof, why = redorder.carry_commit(api.start, "HEAD", api.order.cmd)
    assert proof is None and why == NEW + " is not red in the place as it" \
        " starts (green, api-unit ends in exit 0 with it there)"


def test_a_command_that_did_not_start_or_end_is_no_given_red(tmp_path,
                                                             monkeypatch):
    api = Api(tmp_path, monkeypatch, ready=False, run=["no-such-program"])
    put(api.place, NEW, "discount")
    with pytest.raises(ValueError, match="not on PATH"):
        api.ready(carrying=True)
    api.start = snapshot.take(api.place)
    proof, why = redorder.carry_commit(api.start, "HEAD", api.order.cmd)
    assert proof is None and "could not run: not on PATH" in why


def test_a_given_test_that_moved_since_is_not_counted(api):
    given(api)
    put(api.place, CODE, "old price")
    put(api.place, NEW, "price")
    r = api.gate("red-first")
    assert r.tests[0]["before"] == "not shown red"
    assert "it has changed since the red was read" in r.would[0]


def test_a_helper_moved_beside_a_given_red_has_it_not_counted(api):
    """the command was red before the helper moved, so no start of it since
    shows the given test red beside the helper as it is now."""
    fixture = "api/tests/Fixture.cs"
    put(api.place, fixture, "broken")
    git(api.place, "add", ".")
    git(api.place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-qm", "a fixture")
    assert given(api) == ""
    put(api.place, fixture, "mended")
    r = api.red(NEW)
    assert r.ok and not r.files and " is still red as given: " in r.detail
    assert not api.order.joins("tester.md", [r])
    put(api.place, CODE, "old discount")
    r = api.gate("red-first")
    assert r.ok and r.tests[0]["before"] == "not shown red"
    assert r.would[0].startswith(
        "to read: " + NEW + " is not counted as red then green: " + fixture)


def test_a_helper_beside_a_given_test_is_no_red_test_of_its_own(api):
    """the exit is not 0 whatever file is asked after."""
    put(api.place, "api/tests/Fixture.cs", "new")
    assert given(api) == (
        "api/tests/Fixture.cs is not red in the place as it starts (files: of"
        " api-unit do not name it, so the exit of api-unit shows no red of"
        " it)")
    assert api.order.proof is None


def test_a_word_a_given_red_printed_is_hidden_as_it_is_kept(api, tmp_path):
    word = "sk-ant-api03-" + "Ab9" * 20
    assert given(api, word) == ""
    assert api.start.exits["api-unit"].startswith("exit 1 ")
    api.start.save(tmp_path / "run")
    api.order.save(tmp_path / "run")
    for path in (tmp_path / "run").iterdir():
        assert word not in read(path), path.name


def test_beside_a_given_red_a_new_test_is_no_red_of_its_own(api):
    """the command was red before the new test was written, so its exit says
    nothing of that one, and the step is neither stopped nor believed."""
    given(api)
    r = api.red(NEW)
    assert r.ok and r.detail == NEW + " is still red as given: exit 1 (by" \
        " exit code). the runner said: Error: TotalTests.cs asks for discount"
    put(api.place, "api/tests/ZeroTests.cs", "zero")
    r = api.red(NEW, "api/tests/ZeroTests.cs")
    assert r.ok and not r.files
    assert r.would == [
        "to read: api/tests/ZeroTests.cs is not shown red: api-unit was red as"
        " the run started, so its exit says nothing of a test written since"]
    api.order.proof = None
    r = api.red("api/tests/ZeroTests.cs")
    assert not r.ok and r.broke


# --- what is said, and a whole run


def test_of_a_build_that_failed_the_error_is_said_and_not_the_last_line():
    line = "Total.cs(3,5): error CS0246: The type 'Rate' could not be found"
    assert suites.by_exit(1, NL.join([
        "  Determining projects to restore...", line, "Build FAILED.",
        "    1 Error(s)", "", "Time Elapsed 00:00:01.23"])).said == \
        "exit 1 (by exit code). the runner said: " + line


VSTEST = """  Shop -> /shop/api/bin/Debug/net10.0/Shop.dll
Test run for /shop/api/bin/Debug/net10.0/Shop.UnitTests.dll (.NETCoreApp)
Starting test execution, please wait...
[xUnit.net 00:00:00.35]     Shop.TotalTests.Is_red [FAIL]
  {}
  Error Message:
   Assert.Equal() Failure: Values differ
  Stack Trace:
     at Shop.TotalTests.Is_red() in /shop/api/TotalTests.cs:line 21

Failed!  - Failed:     1, Passed:     2, Skipped:     0, Total:     3
"""
TESTING_PLATFORM = """Running tests from /shop/api/bin/Shop.UnitTests.dll (net10.0)
{}
  Assert.Equal() Failure: Values differ
/shop/api/bin/Shop.UnitTests.dll (net10.0) failed with 1 error(s) (649ms)
Test run completed with non-success exit code: 2
"""


@pytest.mark.parametrize("printed, line", [
    (VSTEST, "Failed Shop.TotalTests.Is_red [12 ms]"),
    (VSTEST, "Failed Shop.TotalTests.Sums(a: 1, b: 2) [< 1 ms]"),
    (VSTEST, "Failed Shop.TotalTests.Is_red [1 s]"),
    (VSTEST, "Failed Shop.TotalTests.Is_red [2 m]"),
    (TESTING_PLATFORM, "failed Shop.TotalTests.Is_red (35ms)"),
    (TESTING_PLATFORM, "failed Shop.TotalTests.Is_red (1m 02s 345ms)")],
    ids=["vstest", "cases", "seconds", "minutes", "testing platform", "long"])
def test_of_a_dotnet_test_that_failed_its_name_is_said(printed, line):
    """in the shapes its two runners print."""
    assert suites.by_exit(1, printed.format(line)).said == \
        "exit 1 (by exit code). the runner said: " + line


@pytest.mark.parametrize("before", [
    "failed to fetch fonts (using fallbacks)",
    "Failed to load an optional plugin (tried 3 times)"])
def test_a_line_that_only_opens_as_a_failed_test_hides_no_error(before):
    line = "TypeError: x is not a function"
    assert suites.by_exit(1, before + NL + line).said == \
        "exit 1 (by exit code). the runner said: " + line


@pytest.mark.parametrize("again", [" (", " [", " (1 ms", " (1 1 1 1 1 1 1 1"])
def test_a_long_line_that_opens_as_a_failed_test_is_read_at_once(again):
    """a tool may print the whole source line it failed on. read in the square
    of its length, this one takes the better part of a minute."""
    line = "failed x" + again * (80000 // len(again))
    began = time.monotonic()
    assert suites.by_exit(1, line + NL + "Error: no").said.endswith("Error: no")
    assert time.monotonic() - began < 10


def test_every_step_is_told_how_the_command_is_read():
    told = suites.told(suites.declared(held(command())))
    assert told.startswith(
        NL * 2 + "THIS PROJECT'S TESTS: a command read by its exit. a test"
        " file matches api/tests/**/*Tests.cs. all of them run, in the folder"
        " api, with `dotnet test --no-restore`, and one alone does not. ")
    assert "red is that command not ending in exit 0 once the tests are" \
        " written and before any product code" in told
    several = suites.told(suites.declared(held(command(), entry("web-unit",
                                                                "web"))))
    assert "- api-unit, by exit code: a test file matches api/" in several


def test_python_tests_a_command_runs_are_not_said_to_be_left_out(tmp_path):
    put(tmp_path, "tests/test_a.py", "def test_a(): pass")
    put(tmp_path, "tools/test_b.py", "def test_b(): pass")
    found = suites.declared(held(command(
        files=["tests/test_*.py"], run=["python", "-m", "pytest"],
        **{"in": None})))
    assert suites.said(found, snapshot.take(tmp_path)) == (
        "tests: api-unit by exit code. the 1 python test file beside it"
        " (tools/test_b.py) is not run again after a change.")


@pytest.mark.parametrize("given", [True, False])
def test_a_whole_run_on_a_given_failing_test_ends_done(tmp_path, monkeypatch,
                                                       given):
    web = Web(tmp_path, monkeypatch)
    put(web.place, CODE, "old")
    put(web.place, NEW, "discount")
    (web.tmp / "web.yml").write_text(json.dumps({
        "project": {"name": "shop"}, "tests": [command(run=[
            sys.executable, STUB, str(tmp_path / "api.txt")])]}),
        encoding="utf-8")
    code, asked = web.run("fix-with-test", {
        "worker.md": [said(NEW)],
        "patcher.md": ["- " + CODE + ": discount" + NL],
        "verify.md": ["VERDICT: ok" + NL]},
        {"patcher.md": [[(CODE, "old discount")]]},
        *(["--continue", "HEAD"] if given else []))
    if not given:
        assert code == 1 and asked == []
        return
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_OK, page
    head = page.split("## ")[0]
    assert ": done - " in head.split(NL)[0]
    assert "red as given, by exit code" in head


@pytest.mark.parametrize("folder, beside, write, counts", [
    ("Shop.Tests", [("api/Shop.Tests/Fixture.cs", "x")],
     (CODE, "old discount"), True),
    ("Shop.UnitTests", [("api/Shop.UnitTests/Fixture.cs", "x")],
     (CODE, "old discount"), True),
    ("Shop.Tests", [("api/Shop.Tests/Shop.Tests.csproj", "<P/>")],
     (CODE, "old discount"), True),
    # a green the fixture alone gives shows nothing of the code
    ("Shop.Tests", [], ("api/Shop.Tests/Fixture.cs", "discount"), False)])
def test_the_files_of_a_dotnet_test_project_are_no_product_code(
        tmp_path, monkeypatch, folder, beside, write, counts):
    web = Web(tmp_path, monkeypatch)
    put(web.place, CODE, "old")
    put(web.place, "api/" + folder + "/OldTests.cs", "old")
    git(web.place, "add", ".")
    git(web.place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-qm", "api")
    (web.tmp / "web.yml").write_text(json.dumps({
        "project": {"name": "shop"}, "tests": [command(
            files=["api/" + folder + "/**/*Tests.cs"], run=[
                sys.executable, STUB, str(tmp_path / "api.txt"), folder])]}),
        encoding="utf-8")
    new = "api/" + folder + "/TotalTests.cs"
    code, asked = web.run("build-feature", {
        "planner.md": [PLAN], "tester.md": [said(new)],
        "worker.md": ["- " + write[0] + ": discount" + NL],
        "reviewer.md": [OK], "reviewer-runs.md": [OK]},
        {"tester.md": [[(new, "discount")] + beside], "worker.md": [[write]]})
    page = read(web.folder() / "handoff.md")
    assert asked.count("tester.md") == 1 and code == stops.EXIT_OK, page
    gates = read(web.folder() / "gates.md")
    assert "PASS red-first - " in gates
    assert ("; not counted as red then green: " + new not in gates) is counts


@pytest.mark.parametrize("beside", [False, True])
def test_such_a_run_ends_done_and_its_head_says_by_exit_code(
        tmp_path, monkeypatch, beside):
    web = Web(tmp_path, monkeypatch)
    put(web.place, CODE, "old")
    put(web.place, OLD, "old")
    from test_suite_gates import STUB as VITEST

    (web.tmp / "web.yml").write_text(json.dumps({
        "project": {"name": "shop"}, "tests": [command(run=[
            sys.executable, STUB, str(tmp_path / "api.txt")])] + ([
                {"name": "web-unit", "runner": "vitest", "files": [
                    "src/**/*.test.ts"], "start": [
                        sys.executable, VITEST, str(web.log)]}]
                if beside else [])}), encoding="utf-8")
    code, asked = web.run("build-feature", {
        "planner.md": [PLAN], "tester.md": [said(NEW)],
        "worker.md": ["- " + CODE + ": discount" + NL], "reviewer.md": [OK],
        "reviewer-runs.md": [OK]},
        {"tester.md": [[(NEW, "discount")]],
         "worker.md": [[(CODE, "older old")], [(CODE, "old discount")]]})
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_OK, page
    head = page.split("## ")[0]
    assert head.startswith("# build-feature ") and ": done - " in head.split(NL)[0]
    assert "tests: api-unit by exit code in api" in head
    gates = read(web.folder() / "gates.md")
    assert "FAIL command - " + ("api-unit: " if beside else "") + "exit 1" \
        in gates
    assert "PASS red-first - " + WAS_RED.format(NEW) in gates
    assert WITH.format(NEW) in head and "written first and red" not in page \
        and "test file red" not in page
    assert "PASS red-test - red, " + NEW + ": exit 1 (by exit code)" in gates
    assert asked.count("worker.md") == 2
