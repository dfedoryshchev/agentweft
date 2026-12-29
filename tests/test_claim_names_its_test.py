"""a claim names the test it calls wrong as a step wrote it: by its path from
the place, as it is taught, by the whole path, with either separator, and on
windows in any case. each is the one file, wherever the claim is read.
"""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import redorder, snapshot
from agentweft.runner import engine, stops, undone, wrongtest

from test_claim_is_checked import (  # noqa: F401
    SOUND, VERIFY, bench, claim, first_line, goes, unseen, web)
from test_commit_modes import read
from test_suite_flows import (A, CODED, NL, SPEC, TESTER as TESTER_A, WORKER,
                              head_of)
from test_suite_gates import put
from test_wrong_test import (AFTER, OK, PLAN, RIGHT, TESTER, WRONG,
                             claim as claim_mul, run_it, two_tests)

WINDOWS = os.name == "nt"
SPELT = {
    "as taught": lambda place, f: f,
    "whole": lambda place, f: (place / f).resolve().as_posix(),
    "whole, the system's own": lambda place, f: str((place / f).resolve()),
    "backslashes": lambda place, f: f.replace("/", "\\"),
    "a dot first": lambda place, f: "./" + f,
    "a dot and a backslash": lambda place, f: ".\\" + f.replace("/", "\\"),
    "up and down again": lambda place, f: "src/../" + f,
}
if WINDOWS:
    SPELT["another case"] = lambda place, f: f.upper()
    SPELT["whole, another case"] = lambda place, f: str(
        (place / f).resolve()).swapcase()
AWAY = {
    "beside the place": lambda place: "../elsewhere/a.test.ts",
    "whole": lambda place: (place.parent / "elsewhere" / "a.test.ts")
    .resolve().as_posix(),
    "a share": lambda place: "//no-such-host/share/a.test.ts",
    "a folder that opens as the place does": lambda place: str(
        place.resolve()) + "-2/src/a.test.ts",
}


@pytest.mark.parametrize("how", sorted(SPELT))
@pytest.mark.parametrize("name", ["", "::counts :: two words"])
def test_every_spelling_of_the_test_is_the_one_file(bench, how, name):
    put(bench.place, A, "count")
    said = SPELT[how](bench.place, A) + name
    text = claim(SOUND, said)
    assert wrongtest.claims(text, bench.place) == [
        (A + name, "it pins another order", SOUND)]
    assert wrongtest.away(text, bench.place) == ""
    assert wrongtest.same_test(wrongtest.from_place(said, bench.place), A)
    # one file, so one claim
    assert len(wrongtest.claims(text + claim(SOUND, A + name),
                                bench.place)) == 1


@pytest.mark.parametrize("how", sorted(AWAY))
def test_a_test_outside_the_place_is_refused(bench, how):
    said = AWAY[how](bench.place)
    text = claim(SOUND, said + "::x")
    told = wrongtest.away(text, bench.place)
    assert said in told and "outside the place" in told
    assert "WRONG TEST: <file>::<name>" in told


@pytest.mark.parametrize("how", sorted(SPELT))
def test_a_test_called_wrong_by_any_path_leaves_the_proof(web, how):
    code, asked = goes(web, claim(SOUND, SPELT[how](web.place, A) + "::x"),
                       WORKER)
    assert code == stops.EXIT_OK, read(web.folder() / "why.md")
    assert asked[:4] == ["worker.md", "patcher.md", "worker.md",
                         "patcher.md"]
    assert ": 0 written first and red; 1 more, not shown red" in head_of(web)
    assert first_line(web) == unseen(SOUND)


def test_a_claim_on_a_test_outside_the_place_goes_back_to_who_made_it(web):
    code, asked = goes(web, claim(SOUND, "../elsewhere/a.test.ts"),
                       claim(SOUND), WORKER)
    assert code == stops.EXIT_OK, read(web.folder() / "why.md")
    assert asked[1:4] == ["patcher.md", "patcher.md", "worker.md"]
    assert "is outside the place" in web.sent[2].split("the gate said:")[1]
    code, asked = goes(web, claim(SOUND, "../elsewhere/a.test.ts"))
    assert code == stops.EXIT_STOP


@pytest.mark.parametrize("how", ["whole", "backslashes"])
def test_the_red_shown_again_is_the_proof_on_pytest_too(
        tmp_path, monkeypatch, how):
    node = SPELT[how](tmp_path / "project", "tests/test_mul.py")
    asked, sent, code, folder, project = run_it(tmp_path, monkeypatch, {
        "planner.md": [PLAN], "tester.md": [TESTER],
        "worker.md": [claim_mul(node + "::test_mul"), WORKER],
        "reviewer.md": [OK], "reviewer-runs.md": [OK]}, {
        "tester.md": [("tests/test_mul.py", WRONG),
                      ("tests/test_mul.py", RIGHT)],
        "worker.md": [("", ""), ("calc.py", AFTER)]})
    assert code == stops.EXIT_OK
    kept = json.loads(read(folder / redorder.FILE))["proof"]
    assert kept["tests"] == {"tests/test_mul.py": snapshot._sha(
        (project / "tests/test_mul.py").read_bytes())}


@pytest.mark.parametrize("how", sorted(SPELT))
def test_a_claim_on_a_test_the_run_was_given_is_read_the_same(
        bench, how, monkeypatch):
    old = "src/old.test.ts"
    text = claim(SPEC + ':3 "x"', SPELT[how](bench.place, old))
    run = SimpleNamespace(workdir=str(bench.place), start=bench.start,
                          produced={"worker.md": text},
                          spec_line_covered=None)
    assert undone.routed(run, old)
    from agentweft.runner import ruling
    monkeypatch.setattr(ruling, "ruled_quote", lambda *a: "a ruling")
    assert engine.Run.claimed_files(run, [text]) == {old}
    run.wrong_ruled = lambda test, spec="": "it" if spec else None
    assert engine.Run.wrong_covered(run, [text], [old]) == (
        "it", SPEC + ":3")


def test_a_file_goes_back_as_often_as_allowed_whatever_title_is_named(web):
    """a suite is read by the file, so no title in a claim is checked."""
    code, asked = goes(web, *[claim(SOUND, A + "::t" + str(n))
                              for n in range(6)])
    assert code == stops.EXIT_STOP
    assert asked == ["worker.md", "patcher.md", "worker.md", "patcher.md"]
    question = read(web.folder() / "question.md")
    assert A + "::t1" in question and "it went back to worker.md 1 time" \
        in question


def two_titles(web, second, writes, *last):
    """`::one` is called wrong, then `second`, each by a sound claim, and the
    worker writes the file again each time. `writes` is what each go of the
    patcher writes."""
    return web.run("fix-with-test", dict({
        "worker.md": [TESTER_A], "patcher.md": [
            claim(SOUND, A + "::one"), claim(SOUND, second), *last]},
        **VERIFY), {
        "worker.md": [[(A, "count")], [(A, "count" + NL)],
                      [(A, "count" + NL + NL)]], "patcher.md": writes})


def test_before_code_a_second_wrong_test_of_the_file_goes_back(web):
    """no code is there, so each one written again is shown red again."""
    code, asked = two_titles(web, A + "::two", [[], [], [CODED]], WORKER)
    assert code == stops.EXIT_OK, read(web.folder() / "why.md")
    assert asked[:6] == ["worker.md", "patcher.md"] * 3
    assert ": 1 written first and red" in head_of(web)
    assert "never seen red" not in read(web.folder() / "handoff.md")


@pytest.mark.parametrize("writes", [
    [[], []], [[], [CODED]], [[CODED], []]],
    ids=["no code", "code on the second go", "code from the first"])
def test_the_same_test_called_wrong_twice_asks_the_person(web, writes):
    code, asked = two_titles(web, A + "::one", writes)
    assert code == stops.EXIT_STOP
    assert asked == ["worker.md", "patcher.md"] * 2
    question = read(web.folder() / "question.md")
    assert A + "::one" in question and "it went back to worker.md 1 time" \
        in question


def test_the_file_is_counted_from_when_the_code_is_there(web):
    """one title goes back before the code, a second once it is there, and a
    third then asks."""
    code, asked = two_titles(web, A + "::two", [[], [CODED]],
                             claim(SOUND, A + "::three"))
    assert code == stops.EXIT_STOP
    assert asked == ["worker.md", "patcher.md"] * 3
    assert A + "::three" in read(web.folder() / "question.md")


def test_several_titles_of_one_file_go_back_in_one_round(web):
    both = claim(SOUND, A + "::one") + claim(SOUND, A + "::two")
    code, asked = goes(web, both, WORKER)
    assert code == stops.EXIT_OK, read(web.folder() / "why.md")
    assert asked[:4] == ["worker.md", "patcher.md", "worker.md",
                         "patcher.md"]


def test_on_pytest_each_test_of_a_file_has_its_own_count(
        tmp_path, monkeypatch):
    """its tests are read by their names, so a second wrong one is no
    repeat of the first."""
    f = "tests/test_mul.py"
    asked, _, code, _, _ = run_it(tmp_path, monkeypatch, {
        "planner.md": [PLAN], "tester.md": [TESTER],
        "worker.md": [claim_mul(f + "::test_mul"),
                      claim_mul(f + "::test_mul_zero"), WORKER],
        "reviewer.md": [OK], "reviewer-runs.md": [OK]}, {
        "tester.md": [(f, two_tests(5, 1)), (f, two_tests(6, 1)),
                      (f, two_tests(6, 0))],
        "worker.md": [("", ""), ("", ""), ("calc.py", AFTER)]})
    assert code == stops.EXIT_OK and asked.count("tester.md") == 3


def test_a_file_that_is_gone_is_named_from_the_place_too(bench):
    whole = str(Path(bench.place).resolve() / "src" / "gone.test.ts")
    assert wrongtest.from_place(whole + "::x", bench.place) \
        == "src/gone.test.ts::x"
