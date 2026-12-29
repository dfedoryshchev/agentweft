"""the step that writes a wrong test again once the code is there: a suite with
no replay cannot show it failing, so nothing asks for a failure, and while no
code is written the red is asked for as it was.
"""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import redorder
from agentweft.runner import errors, stops

from test_claim_is_checked import (  # noqa: F401
    SOUND, VERIFY, claim, first_line, unseen, web)
from test_commit_modes import read
from test_suite_flows import (A, B, CODED, NL, OK, PLAN, TESTER, WORKER,
                              head_of)
from test_suite_gates import Bench, coded, put, said

HONEST = "the test passes on the code as it is." + NL + "TEST: " + A + NL


def rewrites(web, *again, flow="fix-with-test"):
    writer, coder = ("worker.md", "patcher.md") if flow == "fix-with-test" \
        else ("tester.md", "worker.md")
    return web.run(flow, dict({
        "planner.md": [PLAN], writer: [TESTER, *again],
        coder: [claim(SOUND), WORKER], "reviewer.md": [OK],
        "reviewer-runs.md": [OK]}, **VERIFY), {
            writer: [[(A, "count")], [(A, "other")]], coder: [[CODED]]})


@pytest.mark.parametrize("flow", ["fix-with-test", "build-feature"])
def test_a_writer_that_says_what_is_true_ends_the_run_done(web, flow):
    code, asked = rewrites(web, HONEST, flow=flow)
    assert code == stops.EXIT_OK, read(web.folder() / "why.md")
    writer = "worker.md" if flow == "fix-with-test" else "tester.md"
    assert asked.count(writer) == 2
    coder = "patcher.md" if flow == "fix-with-test" else "worker.md"
    assert first_line(web) == unseen(SOUND).replace("patcher.md", coder)
    assert ": 0 written first and red; 1 more, not shown red" in head_of(web)


def test_the_writer_is_told_what_can_be_done(web):
    rewrites(web, HONEST)
    told = web.sent[2][web.sent[2].index("found a test this step wrote"):]
    flat = " ".join(told.split())
    assert "fail again" not in flat
    assert "the code is written" in flat and "never seen failing" in flat
    assert "no FAILS: line is asked for" in flat
    assert "what the spec line says" in flat
    # the claim is still the last it reads
    assert told.rstrip().endswith("spec: " + SOUND)


def test_a_failure_it_names_all_the_same_does_no_harm(web):
    code, _ = rewrites(web, TESTER)
    assert code == stops.EXIT_OK and first_line(web) == unseen(SOUND)


def test_the_next_leg_asks_for_no_failure_either(web):
    """the writer named no test, went again and was cut off."""
    code, _ = rewrites(web, "it passes now." + NL,
                       errors.Outage("hit your limit", "7pm"))
    assert code == stops.EXIT_STOP and "no TEST: line" in web.sent[-1]
    code, asked = web.run("fix-with-test", dict({
        "patcher.md": [WORKER], "worker.md": [HONEST]}, **VERIFY), {},
        "--resume", web.folder().name, again=True)
    assert code == stops.EXIT_OK, read(web.folder() / "why.md")
    assert asked[:2] == ["worker.md", "patcher.md"]
    assert first_line(web) == unseen(SOUND)


def test_while_no_code_is_written_the_failure_is_asked_for(web):
    """the coder calls the test wrong before it writes a line."""
    code, asked = web.run("fix-with-test", dict({
        "worker.md": [TESTER, HONEST, TESTER],
        "patcher.md": [claim(SOUND), WORKER]}, **VERIFY), {
        "worker.md": [[(A, "count")], [(A, "count" + NL)]],
        "patcher.md": [[], [CODED]]})
    assert code == stops.EXIT_OK, read(web.folder() / "why.md")
    assert asked[:5] == ["worker.md", "patcher.md", "worker.md", "worker.md",
                         "patcher.md"]
    assert "it has to fail again on the code as it is" in web.sent[2]
    assert "no FAILS: line" in web.sent[3]
    assert ": 1 written first and red" in head_of(web)


@pytest.fixture
def bench(tmp_path):
    return Bench(tmp_path / "my [web] (app)", tmp_path / "log.txt")


def called(bench, *files):
    bench.order.called_wrong({redorder.norm(f) for f in files},
                             {f: "a ruling" for f in files})


def test_a_test_that_never_was_in_the_proof_is_written_again_the_same(bench):
    """it passed as it was written, so no red of it was ever counted."""
    put(bench.place, B, "!pass")
    coded(bench)
    called(bench, B)
    assert list(bench.order.rewritten) == [B]
    assert list(bench.order.proof["tests"]) == [A]
    put(bench.place, B, "other")
    answer = HONEST.replace(A, B)
    assert bench.gate("red-test", red=True).run(answer).ok


@pytest.mark.parametrize("answer, words", [
    ("it passes now." + NL, "no TEST: line"),
    ("it passes now." + NL + "TEST: " + B + NL, "no FAILS: line"),
    ("it passes now." + NL + "TEST: none" + NL, "no FAILS: line")])
def test_only_the_test_written_again_needs_no_failure(bench, answer, words):
    coded(bench)
    put(bench.place, B, "more")
    called(bench, A)
    r = bench.gate("red-test", red=True).run(answer)
    assert not r.ok and words in r.detail and not r.broke


def test_a_failure_is_asked_for_with_no_ruling_or_no_code(bench):
    coded(bench)
    r = bench.gate("red-test", red=True).run(HONEST)
    assert not r.ok and r.detail.startswith("no FAILS: line")


def test_a_rewritten_test_that_shows_nothing_still_goes_back(bench):
    coded(bench)
    called(bench, A)
    put(bench.place, A, "!skip")
    r = bench.gate("red-test", red=True).run(HONEST)
    assert not r.ok and "all skipped" in r.detail
