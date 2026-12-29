"""what one test file did in a run of a declared vitest suite.

the files in fixtures/vitest-4.0.18 are what that version wrote for one small
project, its paths, host and times replaced. what no recording holds (nested
describes, the suite newer versions write for an unhandled error) is written
here in the shape vitest's own reporter gives it.
"""
import sys
import time
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import suites

RECORDED = Path("tests/fixtures/vitest-4.0.18")
NL = chr(10)
SUITE = suites.Suite({"name": "unit", "runner": "vitest",
                      "files": ["src/**/*.test.js"],
                      "start": ["node", "node_modules/vitest/vitest.mjs"]})
FILE = "src/a.test.js"


def case(name, file=FILE, fails=None, skipped=False):
    inner = "<skipped/>" if skipped else ""
    if fails is not None:
        inner = "<failure message=" + quoteattr(fails) + ">" + NL \
            + escape(fails) + NL + "</failure>"
    return "<testcase classname=" + quoteattr(file) + " name=" \
        + quoteattr(name) + ">" + inner + "</testcase>"


def wrote(tmp_path, *found, files=(FILE,), raw=None):
    path = tmp_path / "results.xml"
    text = raw if raw is not None else "<testsuites>" + "".join(
        "<testsuite name=" + quoteattr(f) + ">" + "".join(
            c for c in found if "classname=" + quoteattr(f) + " " in c)
        + "</testsuite>" for f in files) + "</testsuites>"
    path.write_bytes(text if isinstance(text, bytes)
                     else text.encode("utf-8"))
    return path


def read(results, exit=1, file=FILE, console=""):
    return suites.outcome(SUITE, file, exit, results, console)


@pytest.mark.parametrize("name, file, exit, state, words", [
    ("ok", "src/ok.test.js", 0, suites.GREEN, "2 tests ran, none failed"),
    ("red", "src/red.test.js", 1, suites.RED,
     "1 of 2 tests failed. sums > is red: AssertionError: expected 3 to be 4"
     " // Object.is equality"),
    ("named", "src/named.test.js", 1, suites.RED,
     "1 of 1 test failed. uses a name not written yet: TypeError: (0 ,"
     " __vite_ssr_import_0__.subtract) is not a function"),
    ("load", "src/load.test.js", 1, suites.LOAD,
     'src/load.test.js did not load, so no test in it ran: Error: Failed to'
     ' resolve import "./nope.js" from "src/load.test.js". Does the file'
     ' exist?'),
    ("none", "src/none.test.js", 1, suites.NONE,
     "exit 1, but no test of src/none.test.js is in the results"),
    ("no-such-name", "src/ok.test.js", 0, suites.NONE,
     "exit 0, but no test ran: src/ok.test.js has 2, all skipped"),
    ("skip", "src/skip.test.js", 0, suites.NONE,
     "exit 0, but no test ran: src/skip.test.js has 1, all skipped"),
    ("stray", "src/stray.test.js", 1, suites.STRAY,
     "exit 1, but the 1 test that ran passed: an error outside the tests,"
     " as a promise nobody waited for gives, or a setting of the project"),
    ("stray", "src/stray.test.js", 0, suites.GREEN,
     "1 test ran, none failed"),
    ("brackets", "src/[id]/p.test.js", 0, suites.GREEN,
     "1 test ran, none failed"),
    # the tests are skipped, and the hook is one more failing case, named as
    # the describe it is in, or as the file
    ("hookall", "src/hookall.test.js", 1, suites.NONE,
     "exit 1, but no test ran: a beforeAll or afterAll of the file threw:"
     " Error: the file setup broke"),
    ("hookall-inner", "src/hookall-inner.test.js", 1, suites.STRAY,
     "exit 1, but the 1 test that ran passed: a beforeAll or afterAll of"
     " group threw, or a test of that name failed: Error: the group setup"
     " broke"),
    ("hookafter", "src/hookafter.test.js", 1, suites.STRAY,
     "exit 1, but the 1 test that ran passed: a beforeAll or afterAll of"
     " group threw, or a test of that name failed: Error: the group teardown"
     " broke"),
    ("hookafter-file", "src/hookafter-file.test.js", 1, suites.STRAY,
     "exit 1, but the 1 test that ran passed: a beforeAll or afterAll of the"
     " file threw: Error: the file teardown broke"),
    # what vitest itself refuses is written as a test that failed
    ("only", "src/only.test.js", 1, suites.REFUSED,
     "src/only.test.js is refused by vitest: a test in it is marked .only, so"
     " none of its tests counts. take .only out"),
    ("empty-describe", "src/empty-describe.test.js", 1, suites.REFUSED,
     "src/empty-describe.test.js is refused by vitest: the describe `nothing"
     " here` holds no test. write one in it or take it out"),
    ("empty-file", "src/empty-file.test.js", 1, suites.REFUSED,
     "src/empty-file.test.js is refused by vitest: it holds no test. write one"
     " in it or take the file out"),
    # a worker that was killed: its tests are written as if they had run
    ("killed", "src/killed.test.js", 1, suites.NONE,
     "exit 1, but the process of src/killed.test.js ended before its tests did"
     " (3 tests are written, and the time of the file is 0)"),
    ("killed", "src/killed.test.js", 0, suites.NONE,
     "exit 0, but the process of src/killed.test.js ended before its tests did"
     " (3 tests are written, and the time of the file is 0)"),
    # killed by its third test: the two before it ended and have their times
    ("killed-late", "src/killed-late.test.js", 1, suites.NONE,
     "exit 1, but the process of src/killed-late.test.js ended before its"
     " tests did (4 tests are written, and the time of the file is 0)"),
    ("killed-late", "src/killed-late.test.js", 0, suites.NONE,
     "exit 0, but the process of src/killed-late.test.js ended before its"
     " tests did (4 tests are written, and the time of the file is 0)"),
    ("killed", "src/ok.test.js", 0, suites.GREEN, "1 test ran, none failed"),
    ("setup-throws", "src/setup-throws.test.js", 1, suites.LOAD,
     "src/setup-throws.test.js did not load, so no test in it ran: Error: the"
     " shared setup broke"),
    ("skipif", "src/skipif.test.js", 0, suites.GREEN,
     "1 test ran, none failed, 1 skipped"),
])
def test_a_vitest_file_is_red_only_on_a_case_that_failed(name, file, exit,
                                                         state, words):
    got = read(RECORDED / (name + ".xml"), exit, file)
    assert (got.state, got.said) == (state, words)


def test_a_runner_that_is_not_there_broke_and_its_own_words_are_said(tmp_path):
    console = (RECORDED / "missing-runner.txt").read_text(encoding="utf-8")
    got = read(tmp_path / "results.xml", 1, console=console)
    assert got.state == suites.BROKE
    assert got.said == (
        "exit 1 and no results file, so what ran is not known. the runner"
        " said: Error: Cannot find module"
        " '/work/web/node_modules/vitest/vitest.mjs'")


def test_a_results_file_the_projects_config_took_is_said_to_be_that(tmp_path):
    console = (RECORDED / "junit-elsewhere.txt").read_text(encoding="utf-8")
    for exit in (0, 1):
        got = read(tmp_path / "results.xml", exit, console=console)
        assert got.state == suites.BROKE
        assert got.said == (
            "exit " + str(exit) + " and no results file, so what ran is not"
            " known. the likely cause: a junit reporter with an outputFile of"
            " its own in the project's vitest config, which takes the results"
            " there. take that outputFile out of the config, or give it to"
            " agentweft in a config of its own (args: [--config, <file>])."
            " the runner said: JUNIT report written to /work/web/own-junit"
            ".xml")
    assert "the likely cause: a junit reporter" in read(None, 0).said


def test_an_only_on_a_describe_is_no_hook_that_threw(tmp_path):
    only = "[Vitest] Unexpected .only modifier. Remove it or pass --allowOnly" \
        " argument to bypass this error"
    got = read(wrote(tmp_path, case("group > one", skipped=True),
                     case("group", fails=only)))
    assert got.state == suites.REFUSED and "beforeAll" not in got.said


def test_a_test_that_failed_beside_what_vitest_refuses_is_not_red_yet(
        tmp_path):
    """the file can not go green while the empty describe is in it."""
    got = read(wrote(tmp_path, case("adds", fails="AssertionError: 1"),
                     case("later", fails="Error: No test found in suite"
                                         " later")))
    assert got.state == suites.REFUSED


@pytest.mark.parametrize("said", [
    "Error: No test found in suite later\n \u276f src/a.test.js:3:7",
    "AssertionError: expected 'No test found in suite x' to be ''"])
def test_a_tests_own_words_are_not_vitests_refusal(tmp_path, said):
    assert read(wrote(tmp_path, case("adds", fails=said))).state == suites.RED


def at_nought(tmp_path, *cases, suite="0"):
    return wrote(tmp_path, raw="<testsuites><testsuite name='src/a.test.js'"
                 " time='" + suite + "'>" + "".join(
                     c.replace("<testcase ", "<testcase time='0' ")
                     for c in cases) + "</testsuite></testsuites>")


def test_a_killed_file_with_a_skipped_test_in_it_never_ran_either(tmp_path):
    path = at_nought(tmp_path, case("adds"), case("off", skipped=True))
    assert read(path, 0).state == suites.NONE
    assert read(at_nought(tmp_path, case("adds"), suite="0.001"),
                0).state == suites.GREEN


@pytest.mark.parametrize("console, words", [
    ("", ""),
    (NL + " \n", ""),
    ("\x1b[31mone\x1b[0m\ntwo\n\n", ". the runner said: two"),
    ("one\n\x1b[31mError: two\x1b[0m\nthree", ". the runner said: Error: two"),
    ("x" * 5000, ". the runner said: " + "x" * 200 + "..."),
])
def test_what_the_runner_said_is_one_short_plain_line(tmp_path, console,
                                                      words):
    said = read(None, 1, console=console).said
    assert said == "exit 1 and no results file, so what ran is not known" \
        + words


def test_a_beforeeach_that_throws_reads_as_the_test_failing():
    """the file names the test and gives the place of the throw, and a body
    that threw looks the same: nothing in it says the body never ran."""
    got = read(RECORDED / "hook.xml", 1, "src/hook.test.js")
    assert got.state == suites.RED
    assert "the setup broke" in got.said


@pytest.mark.parametrize("inner", ["inner", "outer"])
def test_a_nested_describes_setup_is_told_by_its_bare_name(tmp_path, inner):
    got = read(wrote(tmp_path, case("outer > inner > adds", skipped=True),
                     case(inner, fails="Error: no database")))
    assert got.state == suites.NONE


def test_a_describe_whose_title_holds_the_separator_is_told_too(tmp_path):
    got = read(wrote(tmp_path, case("a > b > adds", skipped=True),
                     case("a > b", fails="Error: no database")))
    assert got.state == suites.NONE


def test_a_test_that_failed_beside_a_broken_setup_is_red(tmp_path):
    got = read(wrote(tmp_path, case("sums > adds", skipped=True),
                     case("takes", fails="AssertionError: 1"),
                     case("sums", fails="Error: no database")))
    assert got.state == suites.RED
    assert got.said == "1 of 1 test failed. takes: AssertionError: 1"


def test_a_failing_test_beside_others_with_its_words_inside_is_red(tmp_path):
    got = read(wrote(tmp_path, case("sum > adds"), case("the sum"),
                     case("adds", fails="AssertionError: 1")))
    assert got.state == suites.RED


def test_an_unhandled_errors_suite_gives_the_words_and_counts_no_test(
        tmp_path):
    """in the shape of vitest's newer reporter; 4.0.18 writes none."""
    got = read(wrote(tmp_path, raw=(
        "<testsuites><testsuite name='src/a.test.js'>" + case("adds")
        + "</testsuite><testsuite name='vitest unhandled errors'>"
        "<testcase classname='vitest unhandled errors' name='Error: stray'>"
        "<error message='stray' type='Error'>\nError: stray\n</error>"
        "</testcase></testsuite></testsuites>")))
    assert got.state == suites.STRAY
    assert got.said == ("exit 1, but the 1 test that ran passed: an error"
                        " outside the tests: Error: stray")


def test_a_second_file_the_filter_caught_does_not_count(tmp_path):
    other = "src/aa.test.js"
    path = wrote(tmp_path, case("adds"),
                 case("takes", other, fails="AssertionError: 1"),
                 files=(FILE, other))
    got = read(path)
    assert got.state == suites.STRAY
    assert got.said == (
        "exit 1, but the 1 test that ran passed: the run took in"
        " src/aa.test.js too, which failed")
    assert read(path, file=other).state == suites.RED
    got = read(path, file="src/aaa.test.js")
    assert got.state == suites.NONE
    assert got.said == ("exit 1, but no test of src/aaa.test.js is in the"
                        " results, which hold src/a.test.js, src/aa.test.js")


def test_a_file_loaded_in_one_project_and_not_in_another_did_not_load(
        tmp_path):
    raw = "<testsuites><testsuite name='src/a.test.js'>" + case("adds") \
        + "</testsuite><testsuite name='src/a.test.js'>" \
        + case(FILE, fails="Error: no such module") \
        + "</testsuite></testsuites>"
    assert read(wrote(tmp_path, raw=raw)).state == suites.LOAD


@pytest.mark.parametrize("asked, written", [
    ("src\\[id]\\a b.test.js", "src/[id]/a b.test.js"),
    ("./src/(group)/a.test.js", "src/(group)/a.test.js"),
    ("src/caf\u00e9/\u6e2c\u8a66.test.js", "src/caf\u00e9/\u6e2c\u8a66.test.js"),
    ("src/a&b's.test.js", "src/a&b's.test.js"),
    ("src/a.test.js", "src\\a.test.js"),
])
def test_an_odd_path_finds_its_own_cases(tmp_path, asked, written):
    path = wrote(tmp_path, case("adds", written), files=(written,))
    assert read(path, 0, asked).state == suites.GREEN
    path = wrote(tmp_path, case(written, written, fails="Error: x"),
                 files=(written,))
    assert read(path, 1, asked).state == suites.LOAD


@pytest.mark.parametrize("raw", [
    b"", b"   ", b"\x00\x00", b"\xff\xfe<\x00", b"not xml",
    b"<testsuites><testsuite name='src/a.test.js'><testcase classname='src",
    b"<html/>", b"<coverage><testsuite/></coverage>",
])
def test_a_file_that_does_not_read_as_results_proves_nothing(tmp_path, raw):
    for exit in (0, 1):
        got = read(wrote(tmp_path, raw=raw), exit)
        assert got.state == suites.BROKE
        assert got.said.startswith("exit " + str(exit) + " and a results"
                                   " file that does not read as one, so")


def test_a_folder_where_the_results_should_be_proves_nothing(tmp_path):
    assert read(tmp_path, 0).state == suites.BROKE


def test_every_cut_of_a_file_proves_nothing(tmp_path):
    whole = (RECORDED / "red.xml").read_bytes().rstrip()
    for at in range(0, len(whole) - 1, 7):
        got = read(wrote(tmp_path, raw=whole[:at]), 1, "src/red.test.js")
        assert got.state == suites.BROKE, at


@pytest.mark.parametrize("exit, found", [
    (0, [case("adds", fails="AssertionError: 1")]),
    (0, [case(FILE, fails="Error: x")]),
    (0, [case("s > adds", skipped=True), case("s", fails="Error: x")]),
])
def test_a_failure_beside_an_exit_0_is_not_believed(tmp_path, exit, found):
    got = read(wrote(tmp_path, *found), exit)
    assert got.state == suites.BROKE
    assert got.said == ("exit 0, but the results file holds a failure: the"
                        " two are not of one run, or something changed the"
                        " exit")


def test_a_run_that_was_ended_proves_nothing_whatever_it_wrote(tmp_path):
    for found in (case("adds"), case("adds", fails="AssertionError: 1")):
        got = read(wrote(tmp_path, found), None)
        assert got.state == suites.BROKE
        assert got.said == "the run did not end by itself, so its results" \
            " are not read"


def bomb(prolog=""):
    return prolog + "<!DOCTYPE t [<!ENTITY a0 'aaaaaaaaaa'>" + "".join(
        "<!ENTITY a%d '%s'>" % (i, ("&a%d;" % (i - 1)) * 10)
        for i in range(1, 12)) + "]><testsuites><testsuite>&a11;" \
        "</testsuite></testsuites>"


@pytest.mark.parametrize("raw", [
    bomb(), bomb("<?xml version='1.0'?><!-- <testsuites> -->\n"),
    bomb("\ufeff<?xml version='1.0' encoding='UTF-8'?>"),
    bomb("<?xml version='1.0' encoding='UTF-16'?>").encode("utf-16"),
    "<!DOCTYPE t SYSTEM 'other.xml'><testsuites><testsuite name='src/a.test"
    ".js'>" + case("adds") + "</testsuite></testsuites>",
])
def test_a_file_that_declares_entities_is_not_parsed(tmp_path, raw):
    at = time.monotonic()
    assert read(wrote(tmp_path, raw=raw), 0).state == suites.BROKE
    assert time.monotonic() - at < 2


def test_a_doctype_a_test_printed_is_only_text(tmp_path):
    said = "Error: expected <!DOCTYPE html> to be absent"
    got = read(wrote(tmp_path, case("page", fails=said)))
    assert got.said == "1 of 1 test failed. page: " + said


def test_a_big_file_is_read_whole_and_in_time(tmp_path):
    many = [case("group %d > test %d" % (i % 50, i), fails="E" * 60)
            for i in range(45000)]
    path = wrote(tmp_path, raw="<testsuites><testsuite name='src/a.test.js'>"
                 + "".join(many) + "</testsuite></testsuites>")
    assert path.stat().st_size > 10 * 1000 * 1000
    at = time.monotonic()
    got = read(path)
    assert got.state == suites.RED
    assert got.said.startswith("45000 of 45000 tests failed. group 0 > test"
                               " 0: EEE")
    assert time.monotonic() - at < 20


def test_a_long_name_or_message_is_cut(tmp_path):
    got = read(wrote(tmp_path, case("n" * 9000, fails="m" * 9000)))
    assert len(got.said) < 500


def test_a_title_with_a_line_end_in_it_is_said_on_one_line(tmp_path):
    raw = "<testsuites><testsuite>" + case("one&two", fails="") \
        .replace("&amp;", "&#10;") + "</testsuite></testsuites>"
    got = read(wrote(tmp_path, raw=raw))
    assert got.said == "1 of 1 test failed. one two"


def test_a_failure_with_no_words_still_counts(tmp_path):
    got = read(wrote(tmp_path, case("adds", fails="")))
    assert (got.state, got.said) == (suites.RED, "1 of 1 test failed. adds")


def test_colour_codes_in_a_failure_are_taken_out(tmp_path):
    got = read(wrote(tmp_path, case("adds", fails="#x1B[31mError: x#x1B[39m")))
    assert got.said == "1 of 1 test failed. adds: Error: x"


def test_an_earlier_runs_file_is_not_this_runs(tmp_path):
    """each run is given a path of its own, so what an earlier one wrote is
    never the file that is read."""
    wrote(tmp_path, case("adds"))
    assert read(tmp_path / "second" / "results.xml", 0).state == suites.BROKE
