"""the gates on a declared suite: what each says is read from the results
file its runner wrote in that run, never from the exit code alone.

`stub_vitest.py` stands in for the runner and writes what vitest 4.0.18 was
recorded writing.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import redorder, snapshot, suites, testlog
from agentweft.guardrails.gates import build
from agentweft.guardrails.gates.base import machines

from conftest import only_slashes
from test_commit_modes import git, read

NL = chr(10)
STUB = str(Path(__file__).resolve().parent / "stub_vitest.py")
A, B = "src/a.test.ts", "src/b.test.ts"
SETUP = "src/__tests__/setup.ts"


def put(place, rel, text):
    path = place / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + NL, encoding="utf-8")


def said(*files, more=""):
    return "FAILS: not there" + NL + "TEST: " + " ".join(files) + NL + more


class Bench(object):
    """a place with a declared suite, and its gates run by hand."""

    def __init__(self, place, log, ingit=True, **more):
        self.place, self.log = place, log
        self.suite = suites.Suite(dict({
            "name": "unit", "runner": "vitest", "files": ["src/**/*.test.ts"],
            "start": [sys.executable, STUB, str(log)],
            "control": "src/old.test.ts"}, **more))
        put(place, "src/util.ts", "export const a = 1")
        put(place, "src/old.test.ts", "!pass")
        if ingit:
            git(place, "init", "-q")
            git(place, "add", ".")
            git(place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
                "-qm", "start")
        self.begin()

    def begin(self):
        self.start = snapshot.take(self.place)
        self.order = redorder.Order(self.start, cmd=self.suite.command(True))

    def gate(self, name, one=True, earlier=(), kept=None, **opts):
        return build(dict(opts, gate=name, command=self.suite.command(one)),
                     where=str(self.place), earlier=earlier, start=self.start,
                     order=self.order, kept=kept)

    def red(self, answer, red=True, **opts):
        if not red:
            answer = answer.replace("FAILS: not there" + NL, "")
        return self.gate("red-test", red=red, **opts).run(answer)

    def proves(self, answer, step="tester.md"):
        r = self.red(answer)
        assert r.ok, r.detail
        assert self.order.proven(step, [r], answer)
        return r

    def ran(self):
        return read(self.log)


@pytest.fixture
def web(tmp_path):
    return Bench(tmp_path / "my [web] (app)", tmp_path / "log.txt")


def test_a_failing_test_is_red_and_becomes_the_runs_proof(web):
    put(web.place, A, "count")
    r = web.proves(said(A))
    assert r.detail == ("red, src/a.test.ts: 1 of 2 tests failed. sums > is"
                        " red: AssertionError: expected 3 to be 4 // Object.is"
                        " equality")
    proof = web.order.proof
    assert list(proof["tests"]) == [A] and proof["source"] == "written"
    # the green side asks after the tests that failed, by their names, and
    # after what else they may have read
    assert proof["seen"][A] == ["red", "AssertionError: expected 3 to be 4 //"
                                " Object.is equality", {"sums > is red": 1},
                                {}]
    assert web.order.before("worker.md", "product") == ""


@pytest.mark.parametrize("how, words, own", [
    # no exit code alone is red: each of these but the first two exits 1
    ("!pass", "the test passed before the patch: src/a.test.ts", False),
    ("!skip", "not red: src/a.test.ts: exit 0, but no test ran: src/a.test.ts"
     " has 1, all skipped", False),
    ("!stray", "not red: src/a.test.ts: exit 1, but the 1 test that ran"
     " passed: an error outside the tests", False),
    ("!hookall", "a beforeAll or afterAll of the file threw: Error: the file"
     " setup broke", False),
    ("!hookafter", "a beforeAll or afterAll of group threw", False),
    ("!only", "not red: src/a.test.ts is refused by vitest: a test in it is"
     " marked .only", False),
    ("!empty", "not red: src/a.test.ts is refused by vitest: the describe"
     " `nothing here` holds no test. write one in it or take it out", False),
    ("!die", "exit 1 and no results file, so what ran is not known. the"
     " runner said: Error: the config does not load", True),
])
def test_nothing_but_a_failed_test_is_red(web, how, words, own):
    put(web.place, A, how)
    r = web.red(said(A))
    assert not r.ok and words in r.detail, r.detail
    assert machines(r, str(web.place)) is own
    assert not web.order.proven("tester.md", [r], said(A))


@pytest.mark.parametrize("how, ok", [
    # what no later step can mend goes back to the step that wrote it
    ("!skip", False), ("!empty", False), ("!pass", True), ("!hookall", True)])
def test_a_new_file_beside_the_red_one_that_holds_only_todos_goes_back(
        web, how, ok):
    put(web.place, A, "count")
    put(web.place, B, how)
    r = web.red(said(A))
    assert r.ok is ok and not r.broke, r.detail
    if how == "!skip":
        assert r.detail == (
            "src/b.test.ts was added and every test in it is a todo or"
            " skipped, so it shows nothing and the whole suite fails on it."
            " write a test in it that runs, or take the file out: exit 0, but"
            " no test ran: src/b.test.ts has 1, all skipped")


def test_a_file_that_was_there_with_only_todos_goes_back_to_no_step(web):
    put(web.place, B, "!skip")
    web.begin()
    put(web.place, A, "count")
    put(web.place, B, "!skip // one more to do")
    r = web.red(said(A))
    assert r.ok, r.detail


def test_a_missing_runner_is_no_red_proof(web):
    put(web.place, A, "count")
    web.suite.start = [sys.executable, str(web.place / "gone.mjs")]
    r = web.red(said(A))
    assert not r.ok and r.broke and "no results file" in r.detail
    web.suite.start = ["no-such-program-here"]
    r = web.red(said(A))
    assert r.broke and "not on PATH: no-such-program-here" in r.detail


def test_a_runner_killed_at_its_timeout_shows_nothing(web):
    put(web.place, A, "!hang")
    r = web.red(said(A), timeout=1)
    assert not r.ok and "timed out after 1s" in r.detail
    # a test the step wrote can hang, so the step is sent back for it
    assert not machines(r, str(web.place))
    assert r.issue == "could not finish: timed out after 1s, so its results" \
        " are not read"
    assert r.detail.endswith("a test or code that hangs does that; for a file"
                             " that only needs longer, raise timeout: of the"
                             " suite in the project file")


def test_a_results_file_left_from_an_earlier_run_is_not_read(web):
    put(web.place, "results.xml", "<testsuites/>")
    web.begin()
    put(web.place, A, "count")
    kept = testlog.Kept(web.log.parent / "run")
    assert web.red(said(A), kept=kept).ok
    where = [l for l in web.ran().splitlines() if "--outputFile=" in l]
    assert len(where) == 1 and "agentweft-results-" in where[0]
    put(web.place, A, "!die")
    assert web.red(said(A), kept=kept).broke
    names = sorted(p.name for p in (kept.folder / "results").iterdir())
    assert names == ["001-red-test-place.txt", "001-red-test-place.xml",
                     "002-red-test-place.txt"]


def test_a_file_that_does_not_load_is_red_only_once_the_change_loads_it(web):
    put(web.place, A, "!load count")
    r = web.proves(said(A))
    assert r.detail.startswith("red, src/a.test.ts did not load: Error: Failed"
                               " to resolve import")
    assert r.detail.endswith("; red only if the change adds it")
    r = web.red(said(A), red=False)
    assert not r.ok and "not green: src/a.test.ts did not load" in r.detail
    put(web.place, "src/util.ts", "export const count = 1")
    assert web.red(said(A), red=False).ok


BROKEN = "throw"


@pytest.mark.parametrize("also, words", [
    # nothing loads: the new test would have passed on the old code
    ((SETUP, BROKEN), "not red: src/a.test.ts did not load, so no test in it"
     " ran: Error: the shared setup broke. the control test src/old.test.ts"
     " is not green at this moment either (it did not load, so no test in it"
     " ran: Error: the shared setup broke), so what is broken is not the"
     " missing code"),
    (("src/old.test.ts", "!fail"), "the control test src/old.test.ts is not"
     " green at this moment either (1 of 2 tests failed"),
])
def test_a_file_that_does_not_load_is_no_red_while_the_control_is_not_green(
        web, also, words):
    put(web.place, A, "!load count")
    put(web.place, *also)
    r = web.red(said(A))
    assert not r.ok and not r.broke and words in r.detail, r.detail
    assert not web.order.proven("tester.md", [r], said(A))


def test_with_no_control_a_file_that_does_not_load_is_no_red(web):
    web.suite.control = None
    put(web.place, A, "!load count")
    r = web.red(said(A))
    assert not r.ok and r.detail.endswith(
        ". with no control: in the project file, a file that does not load is"
        " no proof. import what is missing inside the test, so that the file"
        " loads and the test fails, or have a control: named")
    put(web.place, B, "count")
    r = web.red(said(B))
    assert r.ok and [f for f in r.files] == [B]
    assert A + " was added, the TEST: line does not name it, and it shows" \
        " nothing: " in r.would[0]


def test_a_failure_in_a_shared_setup_is_no_red(web, monkeypatch):
    """the control is green, so only the place the failure names tells."""
    from agentweft.guardrails import suitegates

    recorded = suites.outcome(
        web.suite, "src/setup-throws.test.js", 1,
        "tests/fixtures/vitest-4.0.18/setup-throws.xml")
    assert recorded.at == ("setup-throws.js",)
    put(web.place, "vitest.config.ts",
        "export default { test: { setupFiles: ['./setup-throws.js'] } }")
    put(web.place, A, "!pass")
    assert suitegates.no_load_proof(web.suite, A, recorded, web.place)[0] == (
        "what failed is setup-throws.js, a setup the test files share, and"
        " not the missing code")
    put(web.place, "vitest.config.ts", "export default {}")
    assert suitegates.no_load_proof(web.suite, A, recorded,
                                    web.place)[0] == ""


@pytest.mark.parametrize("path, shared", [
    ("src/__tests__/setup.ts", True), ("vitest.setup.mts", True),
    ("src/setupTests.js", True), ("test/setup-env.ts", True),
    ("src/useSetup.ts", False), ("src/setupWizard.tsx", False),
    ("src/a.test.ts", False)])
def test_a_setup_file_is_told_by_its_name(tmp_path, path, shared):
    assert suites.is_setup(path, tmp_path) is shared


@pytest.mark.parametrize("line, files", [
    ("src/a.test.ts", [A]),
    ("`src/a.test.ts`.", [A]),
    ("src\\a.test.ts", [A]),
    ("./src/a.test.ts", [A]),
    ("src/a.test.ts::sums > is red, with two", [A]),
    ("src/a.test.ts - is red", [A]),
    ("src/a.test.ts (the new case)", [A]),
    ("src/a.test.ts, src/b.test.ts", [A, B]),
    ("src/a.test.ts::one two src/b.test.ts::three", [A, B]),
    ("src/a.test.ts src/a.test.ts", [A]),
    ("src/[id]/(group)/a b.test.ts", ["src/[id]/(group)/a b.test.ts"]),
    ("src/[id]/(group)/a b.test.ts::is red", ["src/[id]/(group)/a b.test.ts"]),
])
def test_the_file_on_the_line_is_the_one_that_runs(web, line, files):
    for f in {A, B, "src/[id]/(group)/a b.test.ts"} & set(files):
        put(web.place, f, "count")
    answer = "FAILS: x" + NL + "TEST: " + line + NL
    r = web.proves(answer)
    assert r.named == files and sorted(web.order.proof["tests"]) == files
    assert len(web.ran().splitlines()) == len(files)


def test_a_file_written_with_backslashes_is_read_on_every_system(
        web, monkeypatch):
    from agentweft.guardrails import suitegates

    only_slashes(monkeypatch, suitegates)
    put(web.place, A, "count")
    r = web.proves(said("src\\a.test.ts::sums > is red"))
    assert r.named == [A] and list(web.order.proof["tests"]) == [A]
    put(web.place.parent, "out.test.ts", "count")
    r = web.red(said("..\\out.test.ts"))
    assert not r.ok and "is no file in" in r.detail


@pytest.mark.parametrize("line, words", [
    ("", "no test was written"), ("none", "no test was written"),
    ("src/gone.test.ts", "src/gone.test.ts on the TEST: line is no file in"),
    ("the new test", "the, new, test on the TEST: line is no file in"),
    ("--config=x src/a.test.ts", "--config=x on the TEST: line is no file"),
    ("../out.test.ts", "../out.test.ts on the TEST: line is no file in"),
])
def test_a_line_that_names_no_file_runs_nothing(web, line, words):
    put(web.place, A, "count")
    put(web.place.parent, "out.test.ts", "count")
    r = web.red("FAILS: x" + NL + "TEST: " + line + NL)
    assert not r.ok and words in r.detail, r.detail
    assert web.ran() == ""


def test_every_test_file_the_step_added_is_run_not_only_the_named_one(web):
    put(web.place, A, "count")
    put(web.place, B, "count")
    r = web.proves(said(A))
    assert "src/a.test.ts: 1 of 2" in r.detail and B in r.detail
    assert sorted(web.order.proof["tests"]) == [A, B]


def test_an_added_file_that_passes_is_listed_as_a_pin(web):
    put(web.place, A, "count")
    put(web.place, B, "!pass")
    put(web.place, "src/c.test.ts", "!stray")
    r = web.proves(said(A))
    assert "not shown red, listed as a pin: src/b.test.ts" in r.detail
    assert list(web.order.proof["tests"]) == [A]
    # it would stop nothing, and the head does not say that it would
    assert r.would[0] == ("to read: " + B + " is a pin: every test in it"
                          " passes as the code"
                          " stands, so nothing showed it red")
    assert "src/c.test.ts was added, the TEST: line does not name it, and it" \
        " shows nothing: " in r.would[1]


@pytest.mark.parametrize("how", ["!only", "!empty"])
def test_an_added_file_vitest_refuses_goes_back_to_the_step_that_added_it(
        web, how):
    """the whole suite is red for as long as it is there."""
    put(web.place, A, "count")
    put(web.place, B, how)
    r = web.red(said(A))
    assert not r.ok and not r.broke and B + " is refused by vitest" \
        in r.detail


def test_a_file_the_filter_also_catches_does_not_make_the_asked_one_red(web):
    other = "src/a.test.tsx"
    put(web.place, A, "!pass")
    put(web.place, other, "count")
    web.begin()
    put(web.place, A, "!pass and more")
    r = web.red(said(A))
    assert not r.ok
    assert "the run took in src/a.test.tsx too, which failed" in r.detail


def test_a_file_of_that_path_in_another_folder_is_not_taken_in(web):
    put(web.place, "lib/src/b.test.ts", "!fail")
    web.begin()
    put(web.place, A, "count")
    web.proves(said(A))
    put(web.place, "src/util.ts", "export const count = 1")
    put(web.place, B, "!pass")
    assert web.red(said(B), red=False).ok
    assert repr((web.place / B).resolve().as_posix()) in web.ran()


def test_the_shells_word_to_rewrite_snapshots_does_not_reach_the_runner(
        web, monkeypatch):
    from agentweft.guardrails import suitegates

    seen = []
    monkeypatch.setenv("UPDATE_SNAPSHOT", "1")
    monkeypatch.setattr(suitegates, "captured", lambda argv, run, **how: (
        seen.append(how["env"]), subprocess.CompletedProcess(argv, 1, "", ""))[
            1])
    web.red(said("src/old.test.ts"))
    assert seen and "UPDATE_SNAPSHOT" not in seen[0]


# --- a test sent back for once the code is written


def coded(web, *also):
    put(web.place, A, "count")
    web.proves(said(A))
    put(web.place, "src/util.ts", "export const count = 1; const other = 2")


def test_a_guard_the_reviewer_asked_for_is_a_pin_and_ends_nothing(web):
    """a default left alone is green as the run started too: nothing can show
    it red, and a go sent back for that could only end the run."""
    coded(web)
    put(web.place, B, "other")
    r = web.red(said(B))
    assert r.ok and r.detail == ("not shown red, listed as a pin: src/b.test"
                                 ".ts")
    assert r.would == ["to read: " + B + " is a pin: every test in it passes"
                       " as the code"
                       " stands, so nothing showed it red"]
    assert not web.order.shown_again("tester.md", "tests", [r], said(B))
    assert list(web.order.proof["tests"]) == [A]


def test_a_guard_put_beside_the_proved_test_is_a_pin_too(web):
    coded(web)
    put(web.place, A, "count" + NL)
    r = web.red(said(A))
    assert r.ok and "listed as a pin: src/a.test.ts" in r.detail


def test_a_case_that_fails_on_the_written_code_is_not_told_as_red_first(web):
    from agentweft.runner.gating import shown

    coded(web)
    put(web.place, B, "more")
    r = web.red(said(B))
    assert r.ok and r.detail.startswith(
        "fails on the code as it is now, not shown red on the start (product"
        " code is written and this suite has no replay): src/b.test.ts: 1 of")
    assert r.files is None and shown("tester.md", [r], said(B)) == []


def test_a_case_that_does_not_load_on_the_written_code_goes_back(web):
    coded(web)
    put(web.place, B, "!load more")
    r = web.red(said(B))
    assert not r.ok and not r.broke
    assert "did not load" in r.detail and "on the code as it is now" \
        in r.detail


def test_with_code_written_and_no_proof_nothing_is_guessed(web):
    put(web.place, A, "count")
    put(web.place, "src/util.ts", "export const other = 1")
    r = web.red(said(A))
    assert r.detail == ("could not show red: product code is written"
                        " (src/util.ts) and this suite has no replay")
    assert machines(r, str(web.place)) and web.ran() == ""


def test_the_proved_test_made_to_pass_before_any_code_is_refused(web):
    put(web.place, A, "count")
    web.proves(said(A))
    put(web.place, A, "!pass")
    r = web.red(said(A))
    assert not r.ok and "passes before the patch, and the run showed it red" \
        in r.detail


# --- a test the run was given


def test_a_test_the_run_started_with_is_a_supplied_proof(web):
    put(web.place, A, "count")
    web.begin()
    r = web.proves(said(A))
    assert web.order.proof["source"] == "supplied"
    assert "the run found this file" not in r.detail


@pytest.mark.parametrize("rel, text", [
    ("src/util.ts", "export const b = 1"),
    ("src/__tests__/setup.ts", "globalThis.x = 1")])
def test_a_given_test_red_after_something_else_moved_proves_nothing(web, rel,
                                                                    text):
    put(web.place, A, "count")
    web.begin()
    put(web.place, rel, text)
    r = web.red(said(A))
    assert not (r.ok and web.order.proven("tester.md", [r], said(A)))


@pytest.mark.parametrize("snap, there, proves", [
    # vitest stores a first snapshot in a run that fails too
    ("a.test.ts.snap", False, True), ("a.test.ts.snap", True, False),
    ("b.test.ts.snap", False, False)])
def test_a_snapshot_stored_by_the_red_run_leaves_a_given_test_its_proof(
        web, snap, there, proves):
    put(web.place, A, "count")
    if there:
        put(web.place, "src/__snapshots__/" + snap, "as it was")
    web.begin()
    put(web.place, "src/__snapshots__/" + snap, "stored")
    r = web.red(said(A))
    assert r.ok and web.order.proven("tester.md", [r], said(A)) is proves


def test_a_red_in_a_file_the_run_found_says_to_read_which_test_it_was(web):
    put(web.place, "src/old.test.ts", "count")
    r = web.proves(said("src/old.test.ts"))
    assert r.detail.endswith("(the run found this file: read that the failing"
                             " test is one the step wrote)")
    assert r.would == ["to read: src/old.test.ts was there before the run:"
                       " read that the test that failed in it is one the step"
                       " wrote"]


def test_once_the_whole_suite_was_green_at_the_start_a_red_is_the_runs(web):
    web.start.left_out = []
    put(web.place, "src/old.test.ts", "count")
    r = web.proves(said("src/old.test.ts"))
    assert not r.would and "the run found this file" not in r.detail


def test_a_suite_carried_red_was_not_seen_green_though_its_files_are_known(
        web):
    from agentweft.guardrails import suitegates

    suitegates.keep_start(web.start, suitegates.Began([], red=True))
    web.start.save(web.log.parent / "run")
    web.start = snapshot.load(web.log.parent / "run")
    assert web.start.left_out == [] and web.start.suite_red is True
    put(web.place, "src/old.test.ts", "count")
    r = web.red(said("src/old.test.ts"))
    assert r.ok and "was there before the run: read that" in r.would[0]


def test_a_place_with_no_declared_suite_keeps_nothing_of_one(web):
    assert not {"left_out", "suite_red"} & set(web.start.to_json())


# --- the green side


def test_green_takes_the_proofs_files_when_the_step_names_none(web):
    coded(web)
    r = web.red("- src/util.ts: count", red=False)
    assert r.ok and r.detail == ("green: src/a.test.ts: 2 tests ran, none"
                                 " failed")
    web.order.proof = None
    r = web.red("- src/util.ts: count", red=False, earlier=[said(A)])
    assert r.ok
    r = web.red("- src/util.ts: count", red=False)
    assert not r.ok and "no TEST: line" in r.detail


@pytest.mark.parametrize("how, words", [
    ("missing", "1 of 2 tests failed"), ("!skip", "but no test ran"),
    ("!stray", "an error outside the tests")])
def test_green_needs_a_test_that_ran_and_passed(web, how, words):
    coded(web)
    put(web.place, A, how)
    r = web.red(said(A), red=False)
    assert not r.ok and r.detail.startswith("not green: ") \
        and words in r.detail


def test_a_place_outside_git_is_judged_the_same(tmp_path):
    web = Bench(tmp_path / "plain", tmp_path / "log.txt", ingit=False)
    put(web.place, A, "count")
    web.proves(said(A))
    put(web.place, "src/util.ts", "export const count = 1")
    put(web.place, B, "count")
    assert "listed as a pin" in web.red(said(B)).detail
    web.order.proof = None
    assert web.red(said(B)).broke


def test_the_command_printed_for_a_step_names_its_file():
    from agentweft.guardrails import suitegates
    from agentweft.runner.config import config
    from agentweft.runner.summary import gate_commands

    suite = suites.Suite({"name": "u", "runner": "vitest", "files": ["*"],
                          "start": ["node", "v.mjs"]})
    fm = config("fix-with-test")
    for s in fm.steps:
        for g in s.get("gates") or []:
            if g["gate"] == "red-test":
                g["command"] = suite.command(True)
    said_so = gate_commands(fm, "worker.md", "TEST: src/a b.test.ts" + NL)
    assert said_so == ["node v.mjs run src/a b.test.ts --allowOnly=false"
                       " --coverage.enabled=false"]
    assert suitegates.on_line("no line") == ""


def test_the_line_handed_on_names_the_file_alone():
    from agentweft.guardrails import suitegates

    text = "FAILS: x" + NL + "TEST: src/a.test.ts::is red" + NL + "rest" + NL
    assert suitegates.on_files(text, [A]) == "FAILS: x" + NL + "TEST: " + A \
        + NL + "rest" + NL
    same = "TEST: `src/a.test.ts`" + NL
    assert suitegates.on_files(same, [A]) == same
    assert suitegates.on_files("no line", [A]) == "no line"


def test_a_command_with_no_suite_never_reaches_the_suites_gates(
        tmp_path, monkeypatch):
    from agentweft.guardrails import suitegates

    def never(*a, **k):
        raise AssertionError("a command with no suite was judged as one")

    for name in ("started", "red_test"):
        monkeypatch.setattr(suitegates, name, never)
    put(tmp_path, "test_a.py", "def test_a():" + NL + "    assert 0")
    r = build({"gate": "red-test", "command": [
        sys.executable, "-m", "pytest", "-q", "{test}"]},
        where=str(tmp_path)).run(said("test_a.py"))
    assert r.ok and r.detail == "red, exit 1" and r.files is None
