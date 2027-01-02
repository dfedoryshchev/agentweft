"""the red-first gate on a declared suite, which has no replay: a file is red
as the run saw it before the code, and green now.
"""
import copy
import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import (redorder, snapshot, suitegates, suites,
                                  testlog)
from agentweft.guardrails.gates.base import machines
from agentweft.guardrails.gates.redfirst_gate import RedFirstGate
from agentweft.runner import gating, leftred, summary, undone

from test_commit_modes import git
from test_suite_gates import A, B, NL, Bench, coded, put, said

DONE = "- src/util.ts: count" + NL


@pytest.fixture
def web(tmp_path):
    return Bench(tmp_path / "my [web] (app)", tmp_path / "log.txt")


def first(web, **opts):
    return web.gate("red-first", results="junit", **opts).run(DONE)


def test_a_file_red_before_the_code_and_green_now_is_shown(web, monkeypatch):
    def never(*a, **k):
        raise AssertionError("a declared suite was run in a checkout")

    monkeypatch.setattr(redorder.worktree, "temporary", never)
    coded(web)
    kept = testlog.Kept(web.log.parent / "run")
    r = first(web, kept=kept)
    assert r.ok and r.detail == ("1 test file red before the code and green"
                                 " now: src/a.test.ts")
    assert r.tests == [{"test": A, "before": "red", "after": "green",
                        "red_on": "assertion", "kind": "AssertionError:"
                        " expected 3 to be 4 // Object.is equality"}]
    assert not r.would
    assert sorted(p.name for p in (kept.folder / "results").iterdir()) == [
        "001-red-first-with.txt", "001-red-first-with.xml"]
    line, test = gating.shown("worker.md", [r], DONE)
    assert "red is as the run saw it before the code" in line
    assert "start commit" not in line
    assert test.startswith("  - src/a.test.ts: red without the fix (Assert")


def test_a_file_that_did_not_load_closes_when_it_is_green(web):
    put(web.place, A, "!load count")
    web.proves(said(A))
    r = first(web)
    assert not r.ok and "src/a.test.ts does not pass with the change: src/a" \
        ".test.ts did not load" in r.detail
    put(web.place, "src/util.ts", "export const count = 1")
    r = first(web)
    assert r.ok and r.tests[0]["red_on"] == "missing name"
    assert r.tests[0]["kind"].startswith("did not load: Error: Failed to")


def test_a_load_mended_in_the_test_itself_is_no_red_then_green(web):
    """a wrong path in the test: it would have passed on the old code."""
    put(web.place, A, "!load a-typo")
    web.proves(said(A))
    put(web.place, "src/util.ts", "export const count = 1")
    put(web.place, A, "!pass")
    r = first(web)
    assert r.ok and r.tests[0]["before"] == "not shown red"
    assert r.would == [
        "to read: "
        "src/a.test.ts is not counted as red then green: it did not load"
        " before the code and the file has changed since, so what kept it from"
        " loading may have been its own mistake", NOTHING]


def test_with_no_replay_a_test_added_after_the_code_is_not_called_red(web):
    coded(web)
    put(web.place, B, "other")
    r = first(web)
    assert r.ok and r.detail.endswith(
        "; not shown red, so not counted as coverage (this suite has no"
        " replay): src/b.test.ts")
    assert r.tests[1] == {"test": B, "before": "not shown red", "kind": "",
                          "after": "green"}
    counted = summary.red_counts({"tests": r.tests}, web.order.proof)
    assert counted == "1 written first and red; 1 more, not shown red (no" \
        " coverage)"
    assert "PASS red-first - " + counted in gating.printed(r, web.order.proof)
    # the proof is the one the red-test gate showed
    assert not web.order.proven("worker.md", [r], DONE)
    assert not web.order.kept("worker.md", [r])
    assert list(web.order.proof["tests"]) == [A]


@pytest.mark.parametrize("how, words, own", [
    ("missing", "1 of 2 tests failed", False),
    ("!skip", "but no test ran", False),
    ("!stray", "an error outside the tests", False),
    ("!die", "no results file", True)])
@pytest.mark.parametrize("file", [A, B])
def test_every_new_file_has_to_run_and_pass_now(web, file, how, words, own):
    coded(web)
    put(web.place, file, how)
    r = first(web)
    assert not r.ok and words in r.detail and file + " does not pass with" \
        " the change" in r.detail
    assert machines(r, str(web.place)) is own


@pytest.mark.parametrize("kept, why", [
    (True, "lines of it were changed or taken out since it was red"),
    (False, "it is not as it was when it was red, and that text was not"
     " kept")])
def test_a_proved_file_written_again_under_its_titles_is_not_counted(
        web, kept, why):
    coded(web)
    put(web.place, A, "other")
    if not kept:
        web.order.red_bytes.clear()
    r = first(web)
    assert r.ok and r.would == [NOTHING]
    assert "not counted as red then green: " + A + " (" + why + ")" in r.detail
    assert r.tests[0]["before"] == "not shown red"
    assert web.order.not_counted() == [A]


HELPER = "src/__tests__/helper.ts"
UTIL = "src/util.ts"
NOTHING = ("to read: no test of this run is shown red before the code and green"
           " now, so nothing here shows that the change is what makes one pass")


def not_counted(*moved):
    return ("to read: " + A + " is not counted as red then green: " + ", ".join(
        moved) + ", which it may use, " + ("has" if len(moved) == 1 else "have")
        + " moved since it was red, so what failed then may have been in there")


@pytest.mark.parametrize("how", ["count", "!load count"])
@pytest.mark.parametrize("then", ["export const text = 1", None])
def test_a_helper_mended_after_the_red_is_no_red_then_green(web, how, then):
    """broken as the test was red, and mended or taken out beside the code:
    the test would have passed on the old code."""
    put(web.place, A, how)
    put(web.place, HELPER, "throw new Error('not finished')")
    web.proves(said(A))
    put(web.place, UTIL, "export const count = 1")
    if then is None:
        (web.place / HELPER).unlink()
    else:
        put(web.place, HELPER, then)
    r = first(web)
    assert r.ok and r.tests == [{"test": A, "before": "not shown red",
                                 "kind": "", "after": "green"}]
    assert r.would == [not_counted(HELPER), NOTHING]
    assert summary.red_counts({"tests": r.tests}, web.order.proof) == (
        "0 written first and red; 1 more, not shown red (no coverage)")


def test_a_helper_left_as_it_was_keeps_the_red(web):
    put(web.place, HELPER, "export const text = 1")
    web.begin()
    coded(web)
    put(web.place, B, "other")
    put(web.place, "src/__tests__/new.ts", "for the new test alone")
    put(web.place, "src/__snapshots__/a.test.ts.snap", "stored by the run")
    put(web.place, "tools/test_x.py", "def test_x(): pass")
    r = first(web)
    assert r.ok and r.tests[0]["before"] == "red" and not r.would


def test_a_start_helper_and_a_config_that_moved_are_named_too(web):
    put(web.place, HELPER, "export const text = 1")
    put(web.place, "init/dom.ts", "globalThis.x = 1")
    put(web.place, "vitest.config.ts", "setupFiles: ['./init/dom.ts']")
    web.begin()
    coded(web)
    for f in (HELPER, "init/dom.ts", "vitest.config.ts"):
        put(web.place, f, read_of(web, f) + "// more")
    r = first(web)
    assert r.ok and r.would[0] == not_counted("init/dom.ts", HELPER,
                                              "vitest.config.ts")


def read_of(web, f):
    return (web.place / f).read_text(encoding="utf-8")


@pytest.mark.parametrize("asks, beside, counted", [
    # the file was not there as the test was red: missing, or a new one
    ("'./__tests__/helper'", HELPER, False),
    ("'./__tests__'", "src/__tests__/index.ts", False),
    ("'./__tests__/rows.json'", "src/__tests__/rows.json", False),
    ("'./__tests__/helpers'", HELPER, True),
    ("nothing", HELPER, True),
    # another test file is read by this one only when it names it
    ("'./b.test'", B, False), ("'./b.test.ts'", B, False),
    ("nothing", B, True)])
@pytest.mark.parametrize("at_start", [None, "!pass and as it was", "!pass"])
def test_a_file_the_test_names_counts_from_the_moment_it_is_there(
        web, asks, beside, counted, at_start):
    if at_start:
        put(web.place, beside, at_start)
        web.begin()
    if at_start == "!pass":
        # taken out as the test was red, and put back as it was
        (web.place / beside).unlink()
    put(web.place, A, "count " + asks)
    web.proves(said(A))
    put(web.place, UTIL, "export const count = 1 // count " + asks)
    put(web.place, beside, "!pass")
    r = first(web)
    # any helper that was there and moved may be one it uses
    counted = counted and (at_start != "!pass and as it was" or beside == B)
    assert r.ok and (r.tests[0]["before"] == "red") is counted
    assert (r.would[:1] == [not_counted(beside)]) is not counted


@pytest.mark.parametrize("how, beside, put_back, counted", [
    # what it lacked may be the helper, under an alias of any name
    ("!load count from '@kit'", HELPER, False, False),
    # and so it may when the helper was there as the run started
    ("!load count from '@kit'", HELPER, True, False),
    ("!load count from '@kit'", "src/kit.ts", False, True),
    ("!load count from '@kit'", B, False, True),
    ("count from '@kit'", HELPER, False, True)])
def test_a_helper_added_since_a_red_that_did_not_load_may_be_what_it_lacked(
        web, how, beside, put_back, counted):
    if put_back:
        put(web.place, beside, "!pass")
        web.begin()
        (web.place / beside).unlink()
    put(web.place, A, how)
    web.proves(said(A))
    put(web.place, UTIL, "export const count = 1 // " + how)
    put(web.place, beside, "!pass")
    r = first(web)
    assert r.ok and (r.tests[0]["before"] == "red") is counted
    assert (r.would[:1] == [not_counted(beside)]) is not counted


@pytest.mark.parametrize("beside", ["api/Shop.UnitTests/Fixture.cs",
                                    "src/Shop.WebTests/helper.ts"])
@pytest.mark.parametrize("earlier, more", [(True, False), (False, False),
                                           (False, True)])
def test_a_red_that_lacks_a_helper_once_read_as_product_code_is_not_counted(
        web, tmp_path, beside, earlier, more):
    """on a start an `earlier` version kept: its own red says nothing of that
    file, and a red of this version lacks the file when it was out then."""
    put(web.place, beside, "x")
    if more:
        put(web.place, "api/Shop.UnitTests/More.cs", "x")
    web.begin()
    kept = web.start.to_json()
    kept["product"][beside] = kept["tests"].pop(beside)
    put(tmp_path, "old/" + snapshot.FILE, json.dumps(kept))
    web.start = web.order.start = snapshot.load(tmp_path / "old")
    if not earlier:
        (web.place / beside).unlink()
    put(web.place, A, "!load count")
    web.proves(said(A))
    if earlier:
        del web.order.proof["seen"][A][3][beside]
    put(web.place, UTIL, "export const count = 1")
    put(web.place, beside, "x")
    r = first(web)
    assert r.ok and r.tests[0]["before"] == "not shown red"
    assert r.would == [not_counted(beside), NOTHING]


def test_one_file_that_shows_red_first_is_enough_for_the_run(web):
    put(web.place, A, "count './b'")
    put(web.place, B, "count")
    web.proves(said(A, B))
    put(web.place, UTIL, "export const count = 1 // count './b'")
    put(web.place, "src/__tests__/b.ts", "new, and named by the first alone")
    r = first(web)
    assert r.ok and [t["before"] for t in r.tests] == ["not shown red", "red"]
    assert len(r.would) == 1 and "not counted" in r.would[0]


def test_a_proof_that_kept_nothing_of_the_helpers_is_not_counted(web):
    """one written before they were kept, picked up now."""
    coded(web)
    web.order.proof["seen"][A] = web.order.proof["seen"][A][:3]
    r = first(web)
    assert r.ok and r.tests[0]["before"] == "not shown red"
    assert r.would[0] == ("to read: " + A + " is not counted as red then green:"
                          " what else the suite read as it failed was not kept")


def test_a_carried_proof_holds_the_helpers_too(web):
    put(web.place, HELPER, "export const text = 1")
    git(web.place, "add", ".")
    git(web.place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-qm", "a helper")
    put(web.place, A, "count")
    web.begin()
    proof, why = redorder.carry_commit(web.start, "HEAD", web.order.cmd)
    assert list(proof["seen"][A][3]) == [HELPER], why
    web.order.proof = proof
    put(web.place, UTIL, "export const count = 1")
    assert first(web).tests[0]["before"] == "red"
    put(web.place, HELPER, "export const text = 2")
    assert first(web).tests[0]["before"] == "not shown red"


def test_a_test_that_failed_and_is_skipped_now_is_no_red_then_green(web):
    """nothing in the file moved: a condition in it reads the new code."""
    put(web.place, A, "!skipif count")
    web.proves(said(A))
    put(web.place, "src/util.ts", "export const count = 1")
    r = first(web)
    assert not r.ok and not r.broke
    assert r.detail == (
        "src/a.test.ts holds what it held when it was shown red, and `sums >"
        " is red`, which failed before the code, is skipped now."
        " nothing shows the change mends it until that test runs and passes")
    assert r.tests == [{"test": A, "before": "not shown red", "kind": "",
                        "after": "green"}]


@pytest.mark.parametrize("cases, words", [
    ({"sums > is red": [0, 0, 1]}, "is skipped now"),
    ({}, "is not in the results now. a title made as the file loads (a date,"
     " a random value) does that: give the test a fixed one"),
    ({"sums > is red": [1, 0, 1]}, "is skipped now"),
    ({"sums > is red": [1, 0, 0]}, "ran 2 times then and 1 now"),
    ({"sums > is red": [2, 0, 0], "more": [0, 0, 1]}, "")])
def test_each_test_that_failed_has_to_run_and_pass(cases, words):
    seen = ["red", "AssertionError: 1", {"sums > is red": 2}]
    green = suites.Outcome(suites.GREEN, "", "", cases)
    got = suitegates.not_mended(seen, green, False)
    assert got == (words and "`sums > is red`, which failed before the code, "
                   + words)


def test_a_renamed_test_in_a_moved_file_is_said_and_not_counted(web):
    coded(web)
    put(web.place, A, "!pass and the red one has another name")
    r = first(web)
    assert r.ok and r.detail.startswith(
        "no test file is shown red before the code and green now; not counted"
        " as red then green: src/a.test.ts (`sums > is red`, which failed")
    assert r.would == [
        "to read: "
        "src/a.test.ts is not counted as red then green: `sums > is red`,"
        " which failed before the code, is not in the results now: renamed or"
        " taken out", NOTHING]
    assert summary.red_counts({"tests": r.tests}, web.order.proof) == (
        "0 written first and red; 1 more, not shown red (no coverage)")


def test_a_second_red_of_the_same_file_is_the_one_asked_after(web):
    """a tests step that goes again before any code shows its rewrite red."""
    put(web.place, A, "count")
    web.proves(said(A))
    web.order.proof["seen"][A][2] = {"an older name": 1}
    put(web.place, A, "other")
    r = web.red(said(A))
    assert web.order.shown_again("tester.md", "tests", [r], said(A))
    put(web.place, "src/util.ts", "export const other = 1")
    r = first(web)
    assert r.ok and not r.would and r.tests[0]["before"] == "red"


def test_a_proved_file_that_is_gone_is_named_and_never_the_only_proof(web):
    put(web.place, A, "count")
    put(web.place, B, "count")
    web.proves(said(A, B))
    put(web.place, "src/util.ts", "export const count = 1")
    (web.place / B).unlink()
    r = first(web)
    assert r.ok and r.would == ["to read: " + B + ", shown red before the"
                                " code, is gone from the place"]
    (web.place / A).unlink()
    put(web.place, "src/c.test.ts", "count")
    r = first(web)
    assert not r.ok and "nothing shows the change is tested" in r.detail


def test_with_no_proof_held_nothing_is_guessed(web):
    put(web.place, A, "count")
    put(web.place, "src/util.ts", "export const count = 1")
    r = first(web)
    assert not r.ok and r.broke and web.ran() == ""
    assert r.detail.startswith("could not show red: no red-test gate saw a"
                               " test fail before the code")
    web.start = None
    assert first(web).broke


def test_a_new_file_of_another_runner_is_said_and_stops_nothing(web):
    coded(web)
    put(web.place, "tools/test_x.py", "def test_x(): pass")
    put(web.place, "e2e/login.spec.ts", "count")
    put(web.place, "src/__tests__/setup.ts", "globalThis.x = 1")
    r = first(web)
    assert r.ok and [t["test"] for t in r.tests] == [A]
    assert r.would == ["to read: e2e/login.spec.ts was added and this suite"
                       " does not run it, so nothing shows it passes"]
    assert "login" not in web.ran()


def test_a_helper_a_wide_glob_names_is_said_and_stops_nothing(web):
    web.suite.files = ["src/**/*.test.ts", "src/**/__tests__/**/*.ts"]
    helper = "src/__tests__/helper.ts"
    line = ("to read: " + helper + " was added, files: names it, and it is not"
            " named as a test is and holds none, so nothing here runs it by"
            " itself")
    put(web.place, A, "count")
    put(web.place, helper, "export const text = 1")
    assert web.proves(said(A)).would == [line]
    put(web.place, "src/util.ts", "export const count = 1")
    r = first(web)
    assert r.ok and [t["test"] for t in r.tests] == [A]
    assert r.would == [line] and "helper" not in r.detail
    # one that holds tests is judged by them, whatever its name is
    put(web.place, "src/__tests__/b.test.more.ts", "!fail")
    assert "b.test.more.ts does not pass with the change" in first(web).detail


def test_a_helper_the_run_found_and_changed_is_judged_the_same(web):
    helper = "src/__tests__/helper.ts"
    web.suite.files = ["src/**/*.test.ts", "src/**/__tests__/**/*.ts"]
    put(web.place, helper, "export const text = 1")
    web.begin()
    web.start.left_out = [helper]
    coded(web)
    put(web.place, helper, "export const text = 2")
    r = first(web)
    assert r.ok and any(helper + " was changed, files: names it" in w
                        for w in r.would)
    # its tests ran as the run started, and none of them does now
    web.start.left_out = []
    r = first(web)
    assert not r.ok and helper + " does not pass with the change" in r.detail


def test_a_supplied_test_is_red_then_green_with_no_new_test(web):
    put(web.place, A, "count")
    web.begin()
    web.proves(said(A))
    put(web.place, "src/util.ts", "export const count = 1")
    r = first(web)
    assert r.ok and [t["before"] for t in r.tests] == ["red"]


# --- a run picked up later


def picked_up(web, folder):
    web.start.save(folder)
    web.order.save(folder)
    start = snapshot.load(folder)
    order = redorder.Order(start, proof=redorder.load(folder)[1],
                           cmd=web.suite.command(True))
    web.start, web.order = start, order
    return order


def test_a_resume_keeps_the_proof_once_the_code_is_written(web, tmp_path):
    """the worker writes the file the tester proved again. the red was seen
    before the code, and dropping it would refuse every later leg; it is not
    counted, since the text that was red is not in this leg's hands."""
    coded(web)
    put(web.place, A, "other")
    order = picked_up(web, tmp_path / "run")
    assert order.recheck() == "" and order.proof
    assert order.before("worker.md", "product") == ""
    assert "would drop it, observed only: src/a.test.ts is not as the proof" \
        " found it" in order.said()
    r = first(web)
    assert r.ok and r.tests[0]["before"] == "not shown red"
    assert "that text was not kept" in r.detail


def test_a_resume_drops_a_proof_moved_before_any_code(web, tmp_path):
    put(web.place, A, "count")
    web.proves(said(A))
    put(web.place, A, "other")
    assert "src/a.test.ts" in picked_up(web, tmp_path / "run").recheck()


def test_a_resume_drops_a_proof_whose_file_is_gone(web, tmp_path):
    coded(web)
    (web.place / A).unlink()
    assert "src/a.test.ts" in picked_up(web, tmp_path / "run").recheck()


# --- a red shown on a later go, before any code


def second_go(web, how="a" + NL + "more", files=(A, B)):
    """the red of a second go of the tests step, in a test file that was there
    and green as the run started."""
    put(web.place, B, "a")
    web.begin()
    put(web.place, A, "count")
    web.proves(said(A))
    put(web.place, B, how)
    return web.red(said(*files))


def joined(web):
    r = second_go(web)
    assert web.order.proven("tester.md", [r], said(A, B))


CODED = "export const count = 1 // a" + NL + "more"


def test_a_red_of_a_later_go_joins_the_proof_and_is_counted(web):
    r = second_go(web)
    first_red = copy.deepcopy(web.order.proof)
    assert web.order.proven("tester.md", [r], said(A, B))
    proof = web.order.proof
    assert sorted(proof["tests"]) == [A, B]
    assert proof["tests"][B] == suitegates.sha_now(web.place, B)
    assert proof["seen"][B] == ["red", "AssertionError: expected 3 to be 4 //"
                                " Object.is equality", {"sums > is red": 1},
                                {}]
    # what the first go showed is as it was
    for key, was in first_red.items():
        now = proof[key]
        if key in ("tests", "seen"):
            now = {f: v for f, v in now.items() if f != B}
        assert now == was, key
    put(web.place, UTIL, CODED)
    r = first(web)
    assert r.ok and r.detail == ("2 test files red before the code and green"
                                 " now: src/a.test.ts, src/b.test.ts")
    assert not r.would and summary.red_counts(
        {"tests": r.tests}, proof) == "2 written first and red"
    assert web.order.said() == (
        "red before any product code: red-test on tester.md (src/a.test.ts,"
        " written), then red-test on tester.md (src/b.test.ts, written)")


def test_the_test_that_failed_in_a_file_that_was_there_is_the_one_asked_after(
        web):
    """its other tests were green before the run, and say nothing."""
    joined(web)
    put(web.place, UTIL, CODED)
    put(web.place, B, "!pass and the red one is taken out")
    r = first(web)
    assert r.ok and [t["before"] for t in r.tests] == ["red", "not shown red"]
    assert "src/b.test.ts (`sums > is red`, which failed before the code, is" \
        " not in the results now" in r.detail


def test_a_helper_that_moved_after_a_later_go_is_asked_after_too(web):
    put(web.place, HELPER, "export const text = 1")
    joined(web)
    assert list(web.order.proof["seen"][B][3]) == [HELPER]
    put(web.place, UTIL, CODED)
    put(web.place, HELPER, "export const text = 2")
    assert [t["before"] for t in first(web).tests] == ["not shown red"] * 2


@pytest.mark.parametrize("how, ok", [("!pass", True), ("!skip", False),
                                     ("!stray", False), ("!die", False)])
def test_only_a_red_the_gate_saw_joins(web, how, ok):
    r = second_go(web, how)
    assert r.ok is ok
    words = "FAILS: AssertionError" + NL + "TEST: " + A + " " + B + NL
    assert not web.order.proven("tester.md", [r], words)
    assert list(web.order.proof["tests"]) == [A]


def test_a_red_seen_once_code_is_written_joins_nothing(web):
    second_go(web)
    put(web.place, UTIL, "export const other = 1")
    r = web.red(said(A, B))
    assert r.ok and "fails on the code as it is now" in r.detail
    assert not web.order.proven("tester.md", [r], said(A, B))
    assert list(web.order.proof["tests"]) == [A]


def test_a_later_go_moves_no_proof_of_a_pytest_place(web, monkeypatch):
    """its gate shows the red again on the start commit."""
    from agentweft.guardrails.gates.base import Result

    def never(*a, **k):
        raise AssertionError("a test was run again for a proof that is held")

    second_go(web)
    monkeypatch.setattr(redorder.Order, "red_at_start", never)
    r = Result("red-test", True, "red, exit 1")
    r.ids = [B]
    assert not web.order.proven("tester.md", [r], said(B))
    assert list(web.order.proof["tests"]) == [A]


def test_a_test_the_run_was_given_stays_the_whole_of_its_proof(web):
    put(web.place, A, "count")
    web.begin()
    web.proves(said(A))
    put(web.place, B, "count")
    r = web.red(said(A, B))
    assert web.order.proof["source"] == "supplied"
    assert not web.order.proven("tester.md", [r], said(A, B))
    assert list(web.order.proof["tests"]) == [A]


def test_a_later_rewrite_of_the_first_test_leaves_what_joined(web):
    joined(web)
    put(web.place, A, "count" + NL)
    r = web.red(said(A))
    assert web.order.shown_again("tester.md", "tests", [r], said(A))
    put(web.place, "src/c.test.ts", "count")
    r = web.red(said(A, "src/c.test.ts"))
    assert web.order.proven("tester.md", [r], "")
    assert web.order.stands() == []
    assert sorted(suitegates.held(web.order)) == [A, B, "src/c.test.ts"]
    put(web.place, "src/c.test.ts", "count and more")
    assert [t for t, _ in web.order.stands()] == ["src/c.test.ts"]


def test_a_resume_reads_what_joined(web, tmp_path):
    joined(web)
    order = picked_up(web, tmp_path / "run")
    assert order.recheck() == "" and sorted(suitegates.held(order)) == [A, B]
    assert "would drop it" not in order.said()
    put(web.place, UTIL, CODED)
    assert [t["before"] for t in first(web).tests] == ["red", "red"]


def test_a_joined_test_moved_before_any_code_leaves_the_proof_alone(
        web, tmp_path):
    joined(web)
    put(web.place, B, "a" + NL + "more by hand")
    order = picked_up(web, tmp_path / "run")
    assert order.recheck() == "" and list(suitegates.held(order)) == [A]
    assert order.before("worker.md", "product") == ""
    assert order.said() == (
        "red before any product code: red-test on tester.md (src/a.test.ts,"
        " written); taken off it, not as it was shown red: src/b.test.ts")
    put(web.place, A, "count and more")
    assert "src/a.test.ts" in order.recheck() and order.proof is None


@pytest.mark.parametrize("f", [A, B])
def test_a_test_shown_red_again_as_it_is_stands_on_a_resume(web, tmp_path, f):
    """the second case goes into the file a go before showed red."""
    joined(web)
    put(web.place, f, "a" + NL + "third")
    r = web.red(said(A, B))
    assert web.order.shown_again("tester.md", "tests", [r], said(A, B))
    order = picked_up(web, tmp_path / "run")
    assert order.recheck() == "" and sorted(suitegates.held(order)) == [A, B]
    assert "taken off" not in order.said() and "would drop" not in order.said()
    proof, why = redorder.carry_run(tmp_path / "run", "one", snapshot.take(
        web.place))
    assert sorted(proof["tests"]) == [A, B], why
    assert proof["tests"][f] == suitegates.sha_now(web.place, f)


def test_a_run_carries_what_joined_the_proof_of_another(web, tmp_path):
    joined(web)
    web.order.save(tmp_path / "run")

    def carried():
        return redorder.carry_run(tmp_path / "run", "one",
                                  snapshot.take(web.place))

    proof, _ = carried()
    assert sorted(proof["tests"]) == sorted(proof["seen"]) == [A, B]
    put(web.place, B, "a" + NL + "more by hand")
    assert list(carried()[0]["tests"]) == [A]
    put(web.place, A, "count by hand")
    assert carried() == (None, "the tests one proved red are not as they were:"
                         " src/a.test.ts, src/b.test.ts")


def test_a_red_the_run_shows_joins_one_it_carries(web):
    put(web.place, A, "count")
    web.begin()
    web.order.proof, _ = redorder.carry_commit(web.start, "HEAD",
                                               web.order.cmd)
    came = web.order.said()
    put(web.place, B, "count")
    assert web.order.proven("tester.md", [web.red(said(A, B))], "")
    assert list(web.order.given()[0]) == [A]
    assert web.order.said() == came + ", then red-test on tester.md" \
        " (src/b.test.ts, written)"
    put(web.place, UTIL, "export const count = 1")
    assert [t["before"] for t in first(web).tests] == ["red", "red"]


@pytest.mark.parametrize("given", [False, True])
def test_a_red_shown_again_beside_a_mended_helper_is_counted(web, tmp_path,
                                                             given):
    """the tests step adds to a helper after the red, and its gate sees the
    same test red with the helper as it is then."""
    put(web.place, HELPER, "export const text = 1")
    git(web.place, "add", ".")
    git(web.place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-qm", "a helper")
    if given:
        put(web.place, A, "count")
    web.begin()
    if given:
        web.order.proof, _ = redorder.carry_commit(web.start, "HEAD",
                                                   web.order.cmd)
    else:
        put(web.place, A, "count")
        web.proves(said(A))
    put(web.place, HELPER, "export const text = 2")
    r = web.red(said(A))
    assert web.order.proven("tester.md", [r], said(A))
    assert not web.order.proven("tester.md", [r], said(A))
    picked_up(web, tmp_path / "run")
    put(web.place, UTIL, "export const count = 1")
    r = first(web)
    assert r.ok and [t["before"] for t in r.tests] == ["red"] and not r.would
    # the helper mended beside the code says nothing of the code
    put(web.place, HELPER, "export const text = 3")
    r = first(web)
    assert [t["before"] for t in r.tests] == ["not shown red"]
    assert r.would[0] == not_counted(HELPER)


def goes_again(web, *files):
    """what a tests step whose gates passed leaves on the order."""
    r = web.red(said(*files))
    assert r.ok, r.detail
    web.order.proven("tester.md", [r], said(*files))
    web.order.shown_again("tester.md", "tests", [r], said(*files))
    return r


@pytest.mark.parametrize("how", ["!load count", "count"])
@pytest.mark.parametrize("there", [False, True])
def test_a_helper_a_second_go_adds_for_its_own_test_uncounts_no_first_one(
        web, how, there):
    """the line names the second test alone. the first is run again beside
    the helper, before any code, and is as red as it was."""
    if there:
        put(web.place, HELPER, "export const text = 1")
        web.begin()
    put(web.place, A, how)
    goes_again(web, A)
    put(web.place, HELPER, "export const text = 2")
    put(web.place, B, "count './helper'")
    r = goes_again(web, B)
    assert sorted(r.files) == [A, B] and r.named == [B]
    put(web.place, UTIL, "export const count = 1 // count './helper'")
    r = first(web)
    assert [t["before"] for t in r.tests] == ["red", "red"], r.would


def test_a_carried_test_is_run_again_beside_a_new_helper_too(web):
    put(web.place, HELPER, "export const text = 1")
    git(web.place, "add", ".")
    git(web.place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-qm", "a helper")
    put(web.place, A, "count")
    web.begin()
    web.order.proof, _ = redorder.carry_commit(web.start, "HEAD",
                                               web.order.cmd)
    put(web.place, HELPER, "export const text = 2")
    put(web.place, B, "count")
    goes_again(web, B)
    put(web.place, UTIL, "export const count = 1")
    assert [t["before"] for t in first(web).tests] == ["red", "red"]


def test_a_proved_test_no_go_moved_anything_of_is_not_run_again(web):
    put(web.place, A, "count")
    goes_again(web, A)
    web.log.unlink()
    put(web.place, B, "count")
    assert list(goes_again(web, B).files) == [B]
    assert "a.test.ts" not in web.ran()


def test_a_test_whose_red_was_a_missing_helper_goes_back_with_it(web):
    """it passes on the code as it was, so it asks for none."""
    put(web.place, A, "throws './__tests__/helper'")
    goes_again(web, A)
    # the stub runs no import: what the helper would do to it is put in here
    put(web.place, A, "!pass")
    web.order.proof["tests"][A] = suitegates.sha_now(web.place, A)
    put(web.place, HELPER, "export const text = 1")
    put(web.place, B, "count")
    r = web.red(said(B))
    assert not r.ok and not r.broke
    assert r.detail.startswith(A + " passes before the patch, and the run"
                               " showed it red")


@pytest.mark.parametrize("both", [True, False])
def test_a_renamed_test_keeps_its_new_name_when_another_is_written_again(
        web, both):
    """each go of the tests step before the code writes one file again."""
    put(web.place, A, "count")
    if both:
        put(web.place, B, "count")
    r = web.red(said(*([A, B] if both else [A])))
    how, why, _, beside = r.files[A]
    r.files[A] = (how, why, {"sums > its old title": 1}, beside)
    web.order.proven("tester.md", [r], said(A))
    put(web.place, A, "count" + NL)
    goes_again(web, A)
    if not both:
        put(web.place, B, "count")
        goes_again(web, B)
    put(web.place, B, "count" + NL)
    goes_again(web, B)
    put(web.place, UTIL, "export const count = 1 // count" + NL)
    r = first(web)
    assert r.ok and [t["before"] for t in r.tests] == ["red"] * 2, r.detail


def test_a_file_taken_off_the_proof_and_shown_red_again_is_said_once(
        web, tmp_path):
    joined(web)
    put(web.place, B, "a" + NL + "by hand")
    order = picked_up(web, tmp_path / "run")
    assert order.recheck() == "" and "taken off" in order.said()
    goes_again(web, A, B)
    assert sorted(suitegates.held(order)) == [A, B]
    assert "taken off" not in order.said() and B in order.said()


def test_a_test_that_no_longer_loads_beside_a_helper_keeps_its_first_red(web):
    """a file that does not load names no test that has to pass."""
    put(web.place, HELPER, "export const text = 1")
    web.begin()
    put(web.place, A, "count")
    web.proves(said(A))
    was = copy.deepcopy(web.order.proof)
    put(web.place, HELPER, "export const text = 2")
    r = web.red(said(A))
    how, why, _, beside = r.files[A]
    r.files[A] = (suites.LOAD, why, {}, beside)
    assert not web.order.proven("tester.md", [r], said(A))
    assert web.order.proof == was


@pytest.mark.parametrize("wrong, left", [(B, [A]), (A, [])])
def test_a_joined_test_called_wrong_leaves_the_proof_alone(web, wrong, left):
    joined(web)
    web.order.called_wrong({redorder.norm(wrong)})
    assert list(suitegates.held(web.order)) == left
    assert bool(web.order.proof) is bool(left)
    assert B not in web.order.said()


RULED = 'worker.md called it wrong by docs/spec.md:3 "in order."'


def ruled_wrong(web, *files):
    keys = {redorder.norm(f) for f in files}
    web.order.called_wrong(keys, {k: RULED for k in keys})


def test_a_test_ruled_wrong_once_code_is_there_does_not_end_the_run(
        web, tmp_path):
    coded(web)
    ruled_wrong(web, A)
    assert web.order.proof is None
    put(web.place, A, "other")
    r = web.red(said(A))
    assert r.ok and "not shown red" in r.detail and not r.files
    order = picked_up(web, tmp_path / "run")
    order.rewritten = redorder.rewritten(tmp_path / "run")
    assert order.before("worker.md", "product") == ""
    r = first(web)
    assert r.ok and [t["before"] for t in r.tests] == ["not shown red"]
    assert summary.red_counts({"tests": r.tests}, order.proof) == (
        "0 written first and red; 1 more, not shown red (no coverage)")
    assert order.unseen() == [A + " was rewritten after the code was there and"
                              " never seen red: " + RULED]
    # a case a reviewer asks for after it is no end of the run either
    put(web.place, B, "more")
    assert web.red(said(B)).ok
    (web.place / A).unlink()
    (web.place / B).unlink()
    assert not first(web).ok and order.unseen() == []


def test_a_test_ruled_wrong_that_fails_now_goes_on_to_the_code(web):
    coded(web)
    ruled_wrong(web, A)
    put(web.place, A, "more")
    r = web.red(said(A))
    assert r.ok and "fails on the code as it is now" in r.detail
    assert not first(web).ok
    put(web.place, UTIL, "export const more = 1")
    assert first(web).ok


def test_a_test_ruled_wrong_and_left_as_it_was_is_not_said_to_be_rewritten(
        web):
    coded(web)
    ruled_wrong(web, A)
    assert web.order.unseen() == [
        A + " was called wrong after the code was there and is as it was, so"
        " its red is not counted: " + RULED]


@pytest.mark.parametrize("code", [True, False])
def test_with_no_ruling_or_no_code_a_wrong_test_is_shown_red_again(web, code):
    if code:
        coded(web)
        web.order.called_wrong({redorder.norm(A)})
    else:
        put(web.place, A, "count")
        web.proves(said(A))
        ruled_wrong(web, A)
    assert web.order.proof is None and web.order.unseen() == []
    assert "holds no red test yet" in web.order.before("w.md", "product")
    put(web.place, A, "more")
    r = web.red(said(A))
    assert r.ok is not code and r.broke is code


@pytest.mark.parametrize("wrong, left", [(A, B), (B, A)])
def test_a_true_red_beside_a_test_ruled_wrong_stays_counted(
        web, tmp_path, wrong, left):
    joined(web)
    put(web.place, UTIL, CODED)
    ruled_wrong(web, wrong)
    put(web.place, wrong, "!pass")
    assert web.red(said(wrong)).ok
    order = picked_up(web, tmp_path / "run")
    assert order.recheck() == "" and list(suitegates.held(order)) == [left]
    assert order.said() == ("red before any product code: red-test on tester.md"
                            " (" + left + ", written)")
    r = first(web)
    assert r.ok and {t["test"]: t["before"] for t in r.tests} == {
        left: "red", wrong: "not shown red"}
    assert summary.red_counts({"tests": r.tests}, order.proof) == (
        "1 written first and red; 1 more, not shown red (no coverage)")


def test_a_test_ruled_wrong_that_is_seen_red_after_all_is_counted(web):
    """the code was taken out again, so the place is the start."""
    coded(web)
    ruled_wrong(web, A)
    assert web.order.unseen()
    git(web.place, "checkout", "--", UTIL)
    put(web.place, A, "more")
    web.proves(said(A))
    assert web.order.unseen() == []


# --- the other readers of one test


@pytest.mark.parametrize("how, state", [
    ("count", "red"), ("!pass", "green"), ("!load nope", "error"),
    ("!skip", "exit 0, but no test ran: src/a.test.ts has 1, all skipped"),
    ("!die", "could not run: exit 1 and no results file")])
def test_one_file_is_read_from_its_results_everywhere(web, how, state):
    put(web.place, A, how)
    cmd = web.suite.command(True)
    got, _ = RedFirstGate(command=cmd).one(cmd, A, web.place)
    assert got.startswith(state)


def test_a_stop_names_the_files_it_leaves_red(web):
    class Flow(object):
        steps = [{"gates": [{"gate": "red-test",
                             "command": web.suite.command(True)}]}]

    put(web.place, A, "count")
    left = leftred.check(web.start, Flow())
    assert left["red"] == [(A, "red (AssertionError: expected 3 to be 4 //"
                            " Object.is equality)")]


def test_tests_carried_from_a_commit_have_to_be_red_by_their_results(web):
    cmd = web.suite.command(True)
    for how, held in (("count", True), ("!load nope", True), ("!stray", False),
                      ("!die", False)):
        put(web.place, A, how)
        proof, why = redorder.carry_commit(snapshot.take(web.place), "HEAD",
                                           cmd)
        assert bool(proof) is held, why
        if how == "count":
            carried = proof
    put(web.place, A, "!load nope")
    web.suite.control = None
    proof, why = redorder.carry_commit(snapshot.take(web.place), "HEAD",
                                       web.suite.command(True))
    assert not proof and "with no control:" in why
    assert carried["seen"][A][2] == {"sums > is red": 1}
    web.order.proof = carried
    put(web.place, A, "count")
    web.order.save(web.log.parent / "run")
    assert redorder.carry_run(web.log.parent / "run", "one", snapshot.take(
        web.place))[0]["seen"] == carried["seen"]


def test_a_lost_test_is_not_run_in_a_checkout(web):
    class Run(object):
        start = web.start
        written_red = {B: {"file": B, "step": "tester.md", "bytes": ""}}

    class Flow(object):
        steps = [{"gates": [{"gate": "red-test",
                             "command": web.suite.command(True)}]}]

    assert undone.lost(Run(), Flow()) == [
        (B, "tester.md", "not run: this suite has no replay")]


def test_the_lines_to_see_it_by_hand_do_not_promise_a_red_checkout(web):
    coded(web)
    r = first(web)
    passes = [{"step": "worker.md", "gates": [
        {"gate": "red-first", "ok": True, "detail": r.detail, "tests": r.tests,
         "command": "node v.mjs run {test} --reporter=junit"
         " --outputFile={results} --allowOnly=false"}]}]
    lines = summary.by_hand(passes, web.order.proof, "abcdef0123")
    assert lines[1] == "    node v.mjs run src/a.test.ts --allowOnly=false"
    assert "needs the project's packages" in lines[2] and len(lines) == 3
