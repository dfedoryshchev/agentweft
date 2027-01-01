"""the command gate on a declared suite: a run of every test file, read from
the results file it wrote.
"""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import suites, testlog
from agentweft.guardrails.gates import build
from agentweft.guardrails.gates.base import machines

from test_suite_gates import A, B, NL, Bench, put
from test_vitest_results import FILE, RECORDED, SUITE, case, wrote

C = "src/c.test.ts"


@pytest.fixture
def web(tmp_path):
    return Bench(tmp_path / "my [web] (app)", tmp_path / "log.txt")


def whole(results, exit=1, console=""):
    return suites.whole(SUITE, exit, results, console)


@pytest.mark.parametrize("name, exit, state, words", [
    ("ok", 0, suites.GREEN, "exit 0: 2 tests ran in 1 file, none failed"),
    ("red", 1, suites.RED, "exit 1: 1 of 2 tests failed. src/red.test.js:"
     " sums > is red: AssertionError: expected 3 to be 4 // Object.is"
     " equality"),
    ("load", 1, suites.LOAD, "exit 1: src/load.test.js did not load: Error:"
     ' Failed to resolve import "./nope.js" from "src/load.test.js". Does the'
     " file exist?"),
    ("none", 1, suites.NONE, "exit 1, but no test ran: the results file holds"
     " none"),
    ("none", 0, suites.NONE, "exit 0, but no test ran: the results file holds"
     " none"),
    ("no-such-name", 0, suites.NONE, "exit 0, but no test ran: 2, all"
     " skipped"),
    ("stray", 1, suites.STRAY, "exit 1, but the 1 test that ran passed: an"
     " error outside the tests, as a promise nobody waited for gives, or a"
     " setting of the project"),
    ("hookall", 1, suites.NONE, "exit 1, but no test ran: src/hookall.test.js:"
     " a beforeAll or afterAll of the file threw: Error: the file setup"
     " broke"),
    ("hookafter", 1, suites.STRAY, "exit 1, but the 1 test that ran passed:"
     " src/hookafter.test.js: a beforeAll or afterAll of group threw, or a"
     " test of that name failed: Error: the group teardown broke"),
    ("only", 1, suites.REFUSED, "exit 1: src/only.test.js is refused by vitest:"
     " a test in it is marked .only, so none of its tests counts. take .only"
     " out"),
    ("empty-file", 1, suites.REFUSED, "exit 1: src/empty-file.test.js is"
     " refused by vitest: it holds no test. write one in it or take the file"
     " out"),
    ("killed", 0, suites.NONE, "exit 0, but not every file ran: the process of"
     " src/killed.test.js ended before its tests did (3 tests are written, and"
     " the time of the file is 0)"),
    ("killed", 1, suites.NONE, "exit 1, but not every file ran: the process of"
     " src/killed.test.js ended before its tests did (3 tests are written, and"
     " the time of the file is 0)"),
    ("killed-late", 0, suites.NONE, "exit 0, but not every file ran: the"
     " process of src/killed-late.test.js ended before its tests did (4 tests"
     " are written, and the time of the file is 0)"),
    ("skipif", 0, suites.GREEN, "exit 0: 1 test ran in 1 file, none failed, 1"
     " skipped"),
])
def test_a_whole_run_is_green_only_on_tests_that_ran(name, exit, state,
                                                     words):
    got = whole(RECORDED / (name + ".xml"), exit)
    assert (got.state, got.said) == (state, words)


def test_a_file_that_did_not_load_beside_passing_ones_is_not_green(tmp_path):
    other = "src/b.test.js"
    path = wrote(tmp_path, case("adds"), case(other, other, fails="Error: x"),
                 files=(FILE, other))
    assert whole(path).state == suites.LOAD


def test_a_file_whose_testsuite_is_empty_is_not_green(tmp_path):
    raw = "<testsuites><testsuite name='src/a.test.js'>" + case("adds") \
        + "</testsuite><testsuite name='src/b.test.js'/></testsuites>"
    got = whole(wrote(tmp_path, raw=raw), 0)
    assert (got.state, got.said) == (
        suites.NONE, "exit 0, but not every file ran: no test of src/b.test.js"
        " is in the results")


def test_every_file_is_counted_and_the_first_failures_are_named(tmp_path):
    files = ["src/%d.test.js" % i for i in range(5)]
    found = [case("adds", f, fails="Error: " + f) for f in files]
    found += [case("takes", files[0]), case("off", files[0], skipped=True)]
    got = whole(wrote(tmp_path, *found, files=files))
    assert got.state == suites.RED
    assert got.said == (
        "exit 1: 5 of 6 tests failed. src/0.test.js: adds: Error: src/0.test"
        ".js; src/1.test.js: adds: Error: src/1.test.js; src/2.test.js: adds:"
        " Error: src/2.test.js; and 2 more")


def test_a_skipped_test_beside_passing_ones_is_said(tmp_path):
    got = whole(wrote(tmp_path, case("adds"), case("off", skipped=True)), 0)
    assert got.said == "exit 0: 1 test ran in 1 file, none failed, 1 skipped"


def test_an_unhandled_errors_suite_is_no_test_that_ran(tmp_path):
    raw = ("<testsuites><testsuite name='vitest unhandled errors'><testcase"
           " classname='vitest unhandled errors' name='Error: stray'><error"
           " message='stray'/></testcase></testsuite></testsuites>")
    assert whole(wrote(tmp_path, raw=raw)).state == suites.NONE


@pytest.mark.parametrize("exit, raw", [
    (None, "<testsuites/>"), (0, ""), (1, "<html/>"),
    (0, "<testsuites><testsuite>" + case("a", fails="x")
     + "</testsuite></testsuites>")])
def test_what_does_not_read_as_this_runs_file_proves_nothing(tmp_path, exit,
                                                             raw):
    assert whole(wrote(tmp_path, raw=raw), exit).state == suites.BROKE


# --- the gate


@pytest.mark.parametrize("files, ok, words, own", [
    ({A: "!pass", B: "!pass"}, True, "exit 0: 6 tests ran in 3 files", False),
    ({A: "count"}, False, "exit 1: 1 of 4 tests failed. src/a.test.ts: sums",
     False),
    ({A: "!load count"}, False, "exit 1: src/a.test.ts did not load", False),
    ({A: "!stray"}, False, "an error outside the tests", False),
    ({A: "!die"}, False, "exit 1 and no results file", True)])
def test_the_suite_gate_reads_the_results_of_every_file(web, files, ok, words,
                                                        own):
    for f, how in files.items():
        put(web.place, f, how)
    kept = testlog.Kept(web.log.parent / "run")
    r = web.gate("command", one=False, kept=kept, expect=0).run("done")
    assert r.ok is ok and words in r.detail, r.detail
    assert machines(r, str(web.place)) is own and not r.would
    assert (kept.folder / "results" / "001-command-place.txt").is_file()


CONFIG = "vitest.config.ts"
OLD = "src/old.test.ts"


def every(web, **opts):
    return web.gate("command", one=False, **opts).run("done")


def test_a_test_file_the_run_no_longer_takes_in_fails_the_suite(web):
    put(web.place, A, "!pass")
    put(web.place, CONFIG, "exclude " + OLD)
    r = every(web)
    assert not r.ok and not r.broke and r.detail == (
        "exit 0, but not every file ran: src/old.test.ts is a test file of"
        " this suite (files:) and no test of it is in the results. a vitest"
        " or vite config that leaves it out does that. the rest: 2 tests ran"
        " in 1 file, none failed")


def test_a_file_left_out_as_the_run_started_is_said_and_fails_nothing(web):
    from agentweft.guardrails import snapshot

    put(web.place, A, "!pass")
    put(web.place, CONFIG, "exclude " + OLD)
    web.start.left_out = [OLD]
    r = every(web)
    assert r.ok and r.detail.endswith(
        "none failed. not run, as when the run started: src/old.test.ts")
    web.start.save(web.log.parent / "run")
    assert snapshot.load(web.log.parent / "run").left_out == [OLD]
    put(web.place, CONFIG, "exclude " + OLD + NL + "exclude " + A)
    put(web.place, B, "!pass")
    assert "src/a.test.ts is a test file of this suite" in every(web).detail


HELPER = "src/__tests__/helper.ts"


def test_a_helper_a_wide_glob_names_is_said_and_fails_nothing(web):
    web.suite.files = ["src/**/*.test.ts", "src/**/__tests__/**/*.ts"]
    web.start.left_out = []
    put(web.place, A, "!pass")
    put(web.place, HELPER, "export const text = 1")
    r = every(web)
    assert r.ok and r.detail == (
        "exit 0: 4 tests ran in 2 files, none failed. added, named by files:"
        " and not as a test is, with no test in the results: " + HELPER)
    # the name of a test says that it should have run
    put(web.place, CONFIG, "exclude " + A)
    r = every(web)
    assert not r.ok and "src/a.test.ts is a test file of this suite" \
        in r.detail and HELPER not in r.detail
    # and so does having been there, with tests that ran as the run started
    web.begin()
    web.start.left_out = [A]
    r = every(web)
    assert not r.ok and HELPER + " is a test file of this suite" in r.detail


@pytest.mark.parametrize("glob, file, named", [
    ("tests/**/*.ts", "tests/helper.ts", False),
    ("tests/**", "tests/helper.ts", False),
    ("src/**/__tests__/**/*.[jt]s?(x)", "src/__tests__/render.tsx", False),
    ("tests/**/*.{ts,js}", "tests/helper.js", False),
    ("tests/**/*.ts", "tests/a.test.ts", True),
    ("tests/**/*.ts", "tests/a.spec.tsx", True),
    ("tests/**/*.check.ts", "tests/a.check.ts", True),
    ("tests/**/*Test.ts", "tests/aTest.ts", True),
    ("tests/**/*.check.ts", "tests/helper.ts", False),
    ("tests/all.ts", "tests/all.ts", True),
    ("tests/**/*.cs", "tests/Builder.cs", False),
    ("tests/**/*.{cs,fs}", "tests/Builder.fs", False),
    ("tests/**/*.cs", "tests/TotalTests.cs", True),
    ("tests/**/test_*.py", "tests/test_total.py", True)])
def test_which_name_is_a_tests(glob, file, named):
    suite = suites.Suite({"name": "u", "runner": "vitest", "files": [glob],
                          "start": ["node", "v.mjs"]})
    assert suites.named_as_test(suite, file) is named


def test_a_deleted_file_and_one_the_globs_miss_are_not_asked_after(web):
    (web.place / OLD).unlink()
    put(web.place, A, "!pass")
    put(web.place, "e2e/login.spec.ts", "a test of another runner")
    assert every(web).ok
    web.start = None
    assert every(web).ok


def test_a_file_whose_every_test_is_skipped_is_named(tmp_path):
    other = "src/b.test.js"
    path = wrote(tmp_path, case("adds"), case("off", other, skipped=True),
                 files=(FILE, other))
    got = suites.whole(SUITE, 0, path, "", (FILE, other), ())
    assert got.said == ("exit 0: 1 test ran in 1 file, none failed, 1 skipped"
                        " (every test of src/b.test.js)")
    assert got.idle == (other,) and got.skipped == 1


def test_a_hook_that_threw_is_not_taken_for_a_file_that_runs_no_test():
    """a run may start red, and what it broke there is to run again."""
    got = whole(RECORDED / "hookall.xml")
    assert got.state == suites.NONE and got.idle == ()


def test_a_start_file_that_is_skipped_whole_now_fails_the_suite(web):
    from agentweft.guardrails import suitegates

    put(web.place, A, "!pass")
    put(web.place, OLD, "!skip")
    suitegates.keep_start(web.start, suitegates.Began([], idle=[]))
    r = every(web)
    assert not r.ok and not r.broke and r.detail == (
        "exit 0, but not every file ran: every test of src/old.test.ts is"
        " skipped, which is new since the run started. the rest: 2 tests ran"
        " in 1 file, none failed, 1 skipped")
    # skipped whole or left out then, so nothing that ran is lost now
    for began in (suitegates.Began([], idle=[OLD]),
                  suitegates.Began([OLD], idle=[])):
        for config in ("", "exclude " + OLD):
            put(web.place, CONFIG, config)
            suitegates.keep_start(web.start, began)
            assert every(web).ok, (began, config)
    # a start that kept nothing of it says only that it is so
    put(web.place, CONFIG, "")
    web.start.idle = None
    r = every(web)
    assert r.ok and "(every test of src/old.test.ts)" in r.detail


def test_more_tests_skipped_than_as_the_run_started_is_said(web):
    from agentweft.guardrails import suitegates

    put(web.place, A, "!skipif a")
    suitegates.keep_start(web.start, suitegates.Began([], idle=[]))
    r = every(web)
    line = ("tests skipped by the whole suite: 1 now, 0 as the run started, so"
            " read which are off")
    assert r.ok and r.would == ["to read: " + line]
    web.start.skipped = 1
    assert not every(web).would


def test_the_vitest_config_is_the_runners_own_for_a_declared_suite(
        web, monkeypatch):
    """with no suite declared the line on tooling is what it was."""
    from agentweft.guardrails import snapshot

    names = ["vitest.config.ts", "web/vite.config.mjs", "vitest.workspace.ts",
             "vitest.workspace.json", "src/__tests__/setup.ts",
             "test/init-dom.ts"]
    assert not any(snapshot.is_runner_config(n) for n in names)
    put(web.place, CONFIG, "test: { setupFiles: ['./test/init-dom.ts'] }")
    monkeypatch.setattr(snapshot, "suite_config",
                        suites.configs([web.suite], web.place))
    assert all(snapshot.is_runner_config(n) for n in names)
    assert not snapshot.is_runner_config("src/vite.ts")
    assert suites.configs([], web.place) is None


@pytest.mark.parametrize("snap, why, told", [
    ("a.test.ts.snap", "Error: Snapshot `stored 1` mismatched", True),
    ("a.test.ts.snap", "AssertionError: expected 1 to be 2", False),
    ("b.test.ts.snap", "Error: Snapshot `stored 1` mismatched", False),
    ("old.test.ts.snap", "Error: Snapshot `stored 1` mismatched", False)])
def test_a_snapshot_the_run_stored_before_the_code_is_named_as_the_cause(
        web, snap, why, told):
    from agentweft.guardrails import suitegates

    put(web.place, "src/__snapshots__/old.test.ts.snap", "as it was")
    web.begin()
    put(web.place, "src/__snapshots__/" + snap, "stored")
    file = OLD if snap.startswith("old") else A
    ran = suitegates.Ran(suites.Outcome(suites.RED, file + ": 1 of 2 tests"
                                        " failed. stored: " + why))
    r = suitegates.failed(web.gate("command", one=False), ran,
                          ran.outcome.said)
    assert not r.ok and r.detail == ran.outcome.said + (
        ". src/__snapshots__/a.test.ts.snap is new since the run started, so a"
        " run before the code stored the old output in it: take the snapshot"
        " test out and that file with it" if told else "")


def test_an_empty_run_is_a_failure(web):
    (web.place / "src/old.test.ts").unlink()
    r = web.gate("command", one=False).run("done")
    assert not r.ok and "no test ran: the results file holds none" in r.detail
    put(web.place, A, "!skip")
    r = web.gate("command", one=False).run("done")
    assert not r.ok and "no test ran: 1, all skipped" in r.detail


def test_a_suite_past_its_time_stops_and_names_the_key_to_raise(web):
    """a slow machine is not the step's to mend, and a go costs the same."""
    put(web.place, A, "!hang")
    r = web.gate("command", one=False, timeout=1).run("done")
    assert not r.ok and machines(r, str(web.place))
    assert r.detail.startswith("the whole suite timed out after 1s, so its"
                               " results are not read. the step is not sent"
                               " back for it: run `")
    assert r.detail.endswith("to see whether something in it hangs, or raise"
                             " suite_timeout: of the suite in the project"
                             " file")


def test_the_short_command_of_a_flow_runs_the_whole_suite_too(web):
    """what a flow narrows on its own pytest command are pytest's words, so
    both commands are the suite's, and each is read the same way."""
    put(web.place, A, "count")
    cmd = web.suite.command(False)
    r = build({"gate": "command", "command": cmd, "cold": {"command": cmd}},
              where=str(web.place)).run("nothing named")
    assert not r.ok and "1 of 4 tests failed" in r.detail
    assert r.detail.endswith("(no risk map, so the long command)")


def test_a_command_with_no_suite_is_read_by_its_exit_code(web):
    r = build({"gate": "command", "command": [sys.executable, "-c", "pass"]},
              where=str(web.place)).run("x")
    assert r.ok and r.detail == "exit 0" and r.files is None
    r = build({"gate": "command", "command": [
        sys.executable, "-c", "import sys; print('no'); sys.exit(3)"]},
        where=str(web.place)).run("x")
    assert r.detail == "exit 3: no" + NL.strip()
