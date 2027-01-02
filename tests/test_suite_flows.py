"""the shipped flows whole on a declared vitest suite, on canned answers, and
the control test that is run before the first of them is asked for.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import suitegates, suites
from agentweft.orchestrate import project
from agentweft.runner import (engine, errors, once, prompts, resume, state,
                              stops)
from agentweft.runner.config import config

from test_already_broken import old_route
from test_commit_modes import git, read
from test_suite_gates import A, B, NL, STUB, put, said
from test_wrong_test import PLAN

FLOWS = Path(__file__).resolve().parents[1] / "flows"
CONTROL = "src/old.test.ts"
TESTER = said(A)
WORKER = "- src/util.ts: count" + NL
OK = "VERDICT: ok" + NL + NL + WORKER
NAMED = ("VERDICT: ok" + NL + "WOULD PASS: one that changes the default" + NL
         + "CATCH: the default is as it was" + NL + NL + WORKER)
CODE = ("src/util.ts", "export const other = 1; export const count = 2")


class Web(object):
    """a project with a declared suite and a model that answers in turn."""

    def __init__(self, tmp_path, monkeypatch):
        self.tmp, self.patch = tmp_path, monkeypatch
        self.place = tmp_path / "my [web] (app)"
        self.log = tmp_path / "log.txt"
        put(self.place, "TASK.md", "count the words")
        put(self.place, "src/util.ts", "export const other = 1")
        put(self.place, CONTROL, "!pass")
        git(self.place, "init", "-q")
        git(self.place, "add", ".")
        git(self.place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
            "-qm", "start")
        self.declare()
        monkeypatch.setattr(prompts, "FLOW_ROOT", [str(FLOWS)])
        monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs/journal.md")
        monkeypatch.chdir(tmp_path)

    def declare(self, **more):
        suite = dict({"name": "unit", "runner": "vitest", "files": [
            "src/**/*.test.ts"], "start": [sys.executable, STUB,
                                           str(self.log)],
            "control": CONTROL}, **more)
        (self.tmp / "web.yml").write_text(json.dumps({
            "project": {"name": "web"}, "tests": [
                {k: v for k, v in suite.items() if v is not None}]}),
            encoding="utf-8")

    def run(self, flow, answers, writes, *args, again=False):
        """-> (exit code, the steps asked). `writes` is {step: [the files
        each of its goes writes]}."""
        asked, self.sent = [], []

        def call(prompt, timeout=None, cap=3, step="?", provider=None):
            n = asked.count(step)
            asked.append(step)
            self.sent.append(prompt)
            goes = writes.get(step) or [()]
            for rel, text in goes[min(n, len(goes) - 1)]:
                put(self.place, rel, text)
            out = answers.get(step) or ["nothing to keep"]
            out = out[min(n, len(out) - 1)]
            if isinstance(out, Exception):
                raise out
            return out, False

        self.patch.setattr(engine, "call", call)
        self.patch.setattr(sys, "argv", ["run.py", flow, "--force"] + (
            [] if again else ["--workdir", str(self.place), "--task",
                              "count the words", "--project",
                              str(self.tmp / "web.yml")])
            + [str(a) for a in args])
        code = engine.main()
        return code, [s for s in asked if s != "retro.md"]

    def folder(self):
        return sorted(p for p in state.RUNS.iterdir()
                      if (p / "manifest.json").is_file())[-1]


@pytest.fixture
def web(tmp_path, monkeypatch):
    return Web(tmp_path, monkeypatch)


def test_build_feature_runs_whole_on_vitest(web, capsys):
    code, asked = web.run("build-feature", {
        "planner.md": [PLAN], "tester.md": [TESTER], "worker.md": [WORKER],
        "reviewer.md": [OK], "reviewer-runs.md": [OK]},
        {"tester.md": [[(A, "!load count")]],
         "worker.md": [[CODE, (B, "other")]]})
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_OK, page
    assert asked[:5] == ["planner.md", "tester.md", "worker.md",
                         "reviewer.md", "reviewer-runs.md"]
    out = capsys.readouterr().out
    assert "the control test src/old.test.ts is green" in out
    gates = read(web.folder() / "gates.md")
    assert "PASS red-test - red, src/a.test.ts did not load: Error: Failed" \
        in gates
    assert "PASS command - exit 0: 6 tests ran in 3 files, none failed" \
        in gates
    assert "PASS red-first - 1 test file red before the code and green now:" \
        " src/a.test.ts; not shown red" in gates
    assert "1 written first and red; 1 more, not shown red (no coverage)" \
        in page
    assert "- red before the code, as the run saw it, and green now" in page
    reviewer = web.sent[3]
    assert "red is as the run saw it before the code" in reviewer
    assert "on the start commit" not in reviewer.split("red-first gate")[1] \
        .split(NL)[0]


def test_a_run_whose_proved_test_is_skipped_now_is_not_done(web):
    code, asked = web.run("build-feature", {
        "planner.md": [PLAN], "tester.md": [TESTER], "worker.md": [WORKER],
        "reviewer.md": [OK], "reviewer-runs.md": [OK]},
        {"tester.md": [[(A, "!skipif count")]], "worker.md": [[CODE]]})
    assert code == stops.EXIT_STOP and "reviewer.md" not in asked
    assert "nothing shows the change mends it" in web.sent[-1]


@pytest.mark.parametrize("edited", [False, True])
def test_a_token_that_changes_on_each_load_does_not_end_the_run(web, edited):
    """each load of the file gives the title another token. with the file
    edited since, a title that is gone may be a test somebody took out."""
    real, loads = suites.outcome, []

    def outcome(suite, file, *a, **k):
        o = real(suite, file, *a, **k)
        if not file.endswith("a.test.ts"):
            return o
        loads.append(file)
        n = [1, 0, 0] if o.state == suites.GREEN else [0, 1, 0]
        return o._replace(cases={"rejects Bearer " + "z" * 12
                                 + str(len(loads)): n})

    web.patch.setattr(suites, "outcome", outcome)
    code, asked = web.run("build-feature", {
        "planner.md": [PLAN], "tester.md": [TESTER], "worker.md": [WORKER],
        "reviewer.md": [OK], "reviewer-runs.md": [OK]},
        {"tester.md": [[(A, "count")]], "worker.md": [
            [CODE] + ([(A, "count" + NL + "other")] if edited else [])]})
    page = read(web.folder() / "handoff.md")
    if not edited:
        assert code == stops.EXIT_OK, page
        assert ": 1 written first and red" in page
    else:
        assert ": 1 written first and red" not in page


def test_a_setup_that_throws_is_never_the_proof_of_a_run(web):
    code, asked = web.run("build-feature", {
        "planner.md": [PLAN], "tester.md": [TESTER], "worker.md": [WORKER],
        "reviewer.md": [OK], "reviewer-runs.md": [OK]},
        {"tester.md": [[(A, "!pass"), ("src/__tests__/setup.ts", "throw")]],
         "worker.md": [[CODE, ("src/__tests__/setup.ts", "fine")]]})
    assert code == stops.EXIT_STOP and "worker.md" not in asked
    assert "is not green at this moment either" in web.sent[2]


def test_a_guard_the_reviewer_asks_for_does_not_end_the_run(web):
    """the case is green on the code, as it was on the start: a pin, and the
    run goes on from the reviewer after."""
    code, asked = web.run("build-feature", {
        "planner.md": [PLAN], "tester.md": [TESTER, said(B)],
        "worker.md": [WORKER], "reviewer.md": [NAMED],
        "reviewer-runs.md": [OK]},
        {"tester.md": [[(A, "count")], [(B, "other")]],
         "worker.md": [[CODE]]})
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_OK, page
    assert asked[:6] == ["planner.md", "tester.md", "worker.md",
                         "reviewer.md", "tester.md", "reviewer-runs.md"]
    pin = B + " is a pin: every test in it passes as the code stands"
    assert "of the tests, to read by hand (it stops nothing):" + NL + "- " \
        + pin in page
    assert "to read: " not in page.split("## full")[0]


def test_a_case_the_reviewer_asks_for_that_fails_goes_to_the_code(web):
    code, asked = web.run("build-feature", {
        "planner.md": [PLAN], "tester.md": [TESTER, said(B)],
        "worker.md": [WORKER], "reviewer.md": [NAMED],
        "reviewer-runs.md": [OK]},
        {"tester.md": [[(A, "count")], [(B, "more")]],
         "worker.md": [[CODE], [(CODE[0], CODE[1] + "; const more = 3")]]})
    assert code == stops.EXIT_OK, read(web.folder() / "handoff.md")
    assert asked[:7] == ["planner.md", "tester.md", "worker.md",
                         "reviewer.md", "tester.md", "worker.md",
                         "reviewer.md"]
    gates = read(web.folder() / "gates.md")
    assert "PASS red-test - fails on the code as it is now, not shown red" \
        in gates


def test_fix_with_test_runs_whole_on_vitest(web):
    code, asked = web.run("fix-with-test", {
        "worker.md": [said(A + "::counts two words, not one")],
        "patcher.md": [WORKER], "verify.md": ["VERDICT: ok" + NL]},
        {"worker.md": [[(A, "count")]], "patcher.md": [[CODE]]})
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_OK, page
    gates = read(web.folder() / "gates.md")
    assert "PASS red-test - green: src/a.test.ts: 2 tests ran" in gates
    # the title is off the line the steps after it read
    assert TESTER.split(NL)[1] + NL in web.sent[1]
    assert "counts two words" not in web.sent[1]
    assert "run src/a.test.ts --allowOnly=false" in page


SPEC, FOUND = "docs/spec.md", "src/found.ts"
FINDS = (said(A) + "HANDOFF" + NL + "DID:" + NL + "- the count has a red test"
         + NL + "ADJACENT:" + NL + "- the search shows what it found in no order"
         ", against " + SPEC + ":3 - " + FOUND + ":1" + NL + "  fixed: no" + NL
         + "  test: none" + NL + "QUESTION: none" + NL + "END HANDOFF" + NL)
MARKS = ("FIX 1: " + SPEC + ":3 for the search results" + NL + "spec: breaks "
         + SPEC + ":3, already at " + FOUND + ':1 "export const found = 1"' + NL)


def finds_a_second_place(web):
    """a spec line the search breaks too, and a test file of the search that
    is green as the run starts. a run leaves a breach beside the request, so
    the route that held one to a test stands in for a second go of the step
    that writes tests."""
    old_route(web.patch)
    put(web.place, SPEC, "# lists" + NL + NL + "every list is in order.")
    put(web.place, FOUND, "export const found = 1")
    put(web.place, B, "other")
    git(web.place, "add", ".")
    git(web.place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-qm", "a search")


def test_a_case_added_to_a_test_file_on_a_second_go_is_shown_red(web):
    """the lead sends the worker back for a second place before any code is
    written, and the case for it goes into a test file that was there."""
    finds_a_second_place(web)
    code, asked = web.run("fix-with-test", {
        "worker.md": [FINDS, said(A, B)], "architect.md": [MARKS],
        "patcher.md": [WORKER]}, {
        "worker.md": [[(A, "count")], [(B, "other" + NL + "ordered")]],
        "patcher.md": [[("src/util.ts", "export const count = 2 // other" + NL
                         + "ordered")]]})
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_OK, page
    assert asked == ["worker.md", "architect.md", "worker.md", "patcher.md"]
    gates = read(web.folder() / "gates.md")
    assert "PASS red-first - 2 test files red before the code and green now:" \
        " src/a.test.ts, src/b.test.ts" + NL in gates
    head = page.split("## the one decision")[0]
    assert "red first: shown on patcher.md: 2 written first and red." in head
    assert "not shown red" not in page
    assert "red before any product code: red-test on worker.md (src/a.test.ts," \
        " written), then red-test on worker.md (src/b.test.ts, written)" in page


C = "src/c.test.ts"
CLAIM = ("WRONG TEST: {}" + NL + "why: it pins another order" + NL + "spec: "
         + SPEC + ':3 "every list is in order."' + NL)
CODED = ("src/util.ts", "export const other = 1, count = 2 // more")


def called_wrong(web, f, *last):
    """A is red on the worker's first go and C on its second. the patcher
    writes the code and calls `f` wrong, and the worker writes it again so
    that it passes at once. -> (exit code, the steps asked)."""
    finds_a_second_place(web)
    return web.run("fix-with-test", {
        "worker.md": [FINDS, said(A, C), said(f)], "architect.md": [MARKS],
        "patcher.md": [CLAIM.format(f), *last]}, {
        "worker.md": [[(A, "count")], [(C, "more")], [(f, "other")]],
        "patcher.md": [[CODED, ("src/keep.ts", "// other")]]})


def head_of(web):
    return read(web.folder() / "handoff.md").split("## the one decision")[0]


def test_a_joined_test_called_wrong_is_off_the_proof_on_a_resume_too(web):
    code, asked = called_wrong(web, C, errors.Outage("hit your limit", "7pm"))
    assert asked[-2:] == ["worker.md", "patcher.md"]
    code, _ = web.run("fix-with-test", {"patcher.md": [WORKER]}, {},
                      "--resume", web.folder().name, again=True)
    assert code == stops.EXIT_OK, read(web.folder() / "why.md")
    assert ": 1 written first and red; 1 more, not shown red" in head_of(web)


def unseen(f):
    return (f + " was rewritten after the code was there and never seen red:"
            " patcher.md called it wrong by " + SPEC + ':3 "every list is in'
            ' order." (it pins another order)')


@pytest.mark.parametrize("f", [A, C])
def test_a_test_called_wrong_once_code_is_there_does_not_end_the_run(web, f):
    """a coder that finds a wrong test while it codes is ordinary work."""
    code, asked = called_wrong(web, f, WORKER)
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_OK, page
    assert asked[-3:] == ["patcher.md", "worker.md", "patcher.md"]
    assert page.split(NL)[2] == unseen(f)
    assert page.count(unseen(f)) == 2
    assert ": 1 written first and red; 1 more, not shown red" in head_of(web)


def test_the_ruling_is_there_on_the_next_leg_too(web):
    """the only test of the run, cut off after it was written again."""
    put(web.place, SPEC, "# lists" + NL + NL + "every list is in order.")
    code, asked = web.run("fix-with-test", {
        "worker.md": [TESTER], "patcher.md": [
            CLAIM.format(A), errors.Outage("hit your limit", "7pm")]}, {
        "worker.md": [[(A, "count")], [(A, "other")]],
        "patcher.md": [[CODED]]})
    assert code == stops.EXIT_STOP and asked[-1] == "patcher.md"
    code, _ = web.run("fix-with-test", {"patcher.md": [WORKER]}, {},
                      "--resume", web.folder().name, again=True)
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_OK, page
    assert page.split(NL)[2] == unseen(A)
    assert ": 0 written first and red; 1 more, not shown red" in head_of(web)


def test_a_run_cut_off_as_its_only_test_is_written_again_carries_on(web):
    """no code is written yet and the test is as it was shown red: the next
    leg starts at the step that called it wrong."""
    put(web.place, SPEC, "# lists" + NL + NL + "every list is in order.")
    code, asked = web.run("fix-with-test", {
        "worker.md": [TESTER, errors.Outage("hit your limit", "7pm")],
        "patcher.md": [CLAIM.format(A)]}, {"worker.md": [[(A, "count")], []]})
    assert code == stops.EXIT_STOP and asked == ["worker.md", "patcher.md",
                                                 "worker.md"]
    code, asked = web.run("fix-with-test", {
        "patcher.md": [WORKER], "worker.md": [TESTER],
        "verify.md": ["VERDICT: ok" + NL]}, {"patcher.md": [[CODE]]},
        "--resume", web.folder().name, again=True)
    assert code == stops.EXIT_OK, read(web.folder() / "why.md")
    assert ": 1 written first and red" in head_of(web)


def test_a_first_red_is_counted_beside_a_helper_of_the_second(web):
    """the usual red of a new module, and a second go that brings a helper
    for its own test and names that test alone."""
    finds_a_second_place(web)
    kit = "more './__tests__/kit'"
    code, _ = web.run("fix-with-test", {
        "worker.md": [FINDS, said(C)], "architect.md": [MARKS],
        "patcher.md": [WORKER]}, {
        "worker.md": [[(A, "!load count")], [
            (C, kit), ("src/__tests__/kit.ts", "export const kit = 1")]],
        "patcher.md": [[(CODED[0], CODED[1] + " " + kit)]]})
    assert code == stops.EXIT_OK, read(web.folder() / "why.md")
    assert ": 2 written first and red." in head_of(web)


def test_a_step_whose_test_never_ran_is_sent_back_and_never_reaches_the_code(
        web):
    code, asked = web.run("fix-with-test", {"worker.md": [said(A)]},
                          {"worker.md": [[(A, "!skip")]]})
    assert code == stops.EXIT_STOP
    assert set(asked) == {"worker.md"} and len(asked) > 1
    assert "all skipped" in web.sent[1]


def test_a_new_file_of_todos_beside_the_red_one_is_the_step_s_that_wrote_it(
        web):
    later = "src/later.test.ts"
    code, asked = web.run("fix-with-test", {
        "worker.md": [TESTER], "patcher.md": [WORKER],
        "verify.md": ["VERDICT: ok" + NL]},
        {"worker.md": [[(A, "count"), (later, "!skip")], [(later, "!pass")]],
         "patcher.md": [[CODE]]})
    assert code == stops.EXIT_OK, read(web.folder() / "handoff.md")
    assert asked == ["worker.md", "worker.md", "patcher.md"]
    assert later + " was added and every test in it is a todo" in web.sent[1]


def test_a_runner_that_goes_missing_mid_run_stops_and_blames_no_step(web):
    code, asked = web.run("fix-with-test", {"worker.md": [said(A)]},
                          {"worker.md": [[(A, "!die")]]})
    assert code == stops.EXIT_STOP and asked == ["worker.md"]
    why = read(web.folder() / "why.md")
    assert "worker.md was not sent back: the gate could not run" in why


def test_a_resume_after_the_code_carries_on_with_its_proof(web, capsys):
    """the patcher rewrites the proved file and leaves the suite red, so the
    run stops; the next leg starts at the patcher."""
    answers = {"worker.md": [said(A)], "patcher.md": [WORKER],
               "verify.md": ["VERDICT: ok" + NL]}
    code, asked = web.run("fix-with-test", answers, {
        "worker.md": [[(A, "count")]],
        "patcher.md": [[CODE, (A, "more")]]})
    assert code == stops.EXIT_STOP and asked[-1] == "patcher.md"
    first = web.folder().name
    capsys.readouterr()
    code, asked = web.run("fix-with-test", answers, {
        "patcher.md": [[(CODE[0], CODE[1] + "; const more = 3")]]},
        "--resume", first, again=True)
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_OK, page
    assert asked[0] == "patcher.md"
    assert "the control test src/old.test.ts is green" \
        in capsys.readouterr().out
    assert "0 written first and red; 1 red before the code and changed since," \
        " so not counted" in page
    assert "(lines of it were changed or taken out since it was red)" \
        in read(web.folder() / "gates.md")


def test_a_whole_test_added_before_a_stop_leaves_the_proof_on_the_next_leg(
        web):
    """the text that was red is read from the first leg's record."""
    more = "count" + NL + "it('more', () => {})"
    answers = {"worker.md": [said(A)], "patcher.md": [WORKER],
               "verify.md": ["VERDICT: ok" + NL]}
    code, _ = web.run("fix-with-test", answers, {
        "worker.md": [[(A, "count")]], "patcher.md": [[CODE, (A, more)]]})
    assert code == stops.EXIT_STOP
    web.run("fix-with-test", answers, {
        "patcher.md": [[(CODE[0], CODE[1] + " // " + more)]]},
        "--resume", web.folder().name, again=True)
    page = read(web.folder() / "handoff.md")
    assert ": 1 written first and red" in page
    assert "changed since, so not counted" not in page


def test_a_resume_names_no_check_on_the_start_state_for_there_is_none(
        web, capsys):
    """a declared suite is never run on the start commit, so a file the start
    holds by its hash alone is not laid out for one."""
    settings = "appsettings.json"
    put(web.place, settings, json.dumps({"password": "hunter2-hunter2"}))
    answers = {"worker.md": [said(A)], "patcher.md": [WORKER],
               "verify.md": ["VERDICT: ok" + NL]}
    web.run("fix-with-test", answers, {
        "worker.md": [[(A, "count")]], "patcher.md": [[CODE, (A, "more")]]})
    put(web.place, settings, "{}")
    capsys.readouterr()
    code, _ = web.run("fix-with-test", answers, {
        "patcher.md": [[(CODE[0], CODE[1] + "; const more = 3")]]},
        "--resume", web.folder().name, again=True)
    out = capsys.readouterr().out
    assert code == stops.EXIT_OK, out
    noted = "with " + settings + " as the place holds it now"
    pages = "".join(read(p) for p in web.folder().rglob("*.md"))
    for text in (out, pages):
        assert noted in text
        assert "it may hold a secret." in text
        assert "a check on the start state" not in text


def test_a_step_a_suite_gate_sent_back_is_told_why_after_an_outage(web):
    """the go the provider's limit cut is the last one there is: the next leg
    hands it what the suite said, and holds the red the first leg saw."""
    code, asked = web.run("fix-with-test", {
        "worker.md": [said(A)],
        "patcher.md": [WORKER, errors.Outage("hit your limit", "7pm")]},
        {"worker.md": [[(A, "count")]],
         "patcher.md": [[(CODE[0], "export const other = 2")], []]})
    assert asked == ["worker.md", "patcher.md", "patcher.md"]
    told = web.sent[2][web.sent[2].index("your last answer failed a gate"):]
    assert "not green: src/a.test.ts" in told
    code, asked = web.run("fix-with-test", {
        "patcher.md": [WORKER], "verify.md": ["VERDICT: ok" + NL]},
        {"patcher.md": [[CODE]]}, "--resume", web.folder().name, again=True)
    assert code == stops.EXIT_OK, read(web.folder() / "handoff.md")
    assert asked[0] == "patcher.md" and web.sent[0].endswith(told)
    assert "PASS red-test - green: src/a.test.ts" \
        in read(web.folder() / "gates.md")


# --- the control test


@pytest.mark.parametrize("how, more, words", [
    ("!fail", {}, "the control test src/old.test.ts: 1 of 2 tests failed"),
    ("!load x y", {}, "the control test src/old.test.ts did not load"),
    ("!skip", {}, "but no test ran"),
    ("!pass", {"start": [sys.executable, "gone.mjs"]}, "no results file"),
    ("!pass", {"start": ["no-such-program"]},
     "not on PATH: no-such-program"),
    ("!hang", {"timeout": 1}, "timed out after 1s"),
    ("!pass", {"control": "src/gone.test.ts"},
     "the control test src/gone.test.ts is no file in"),
])
def test_a_run_is_refused_when_its_control_test_is_not_green(web, capsys, how,
                                                             more, words):
    put(web.place, CONTROL, how)
    web.declare(**more)
    code, asked = web.run("fix-with-test", {}, {})
    out = capsys.readouterr().out
    assert code == 1 and asked == []
    line, = [l for l in out.splitlines() if l.startswith("refused before")]
    assert line.startswith("refused before any step, nothing is spent: ")
    assert words in line
    assert ("raise timeout: of the suite" in line) is ("timed out" in words)
    assert "then start it again" in line or "as control:" in line
    assert not state.RUNS.is_dir() or not [
        p for p in state.RUNS.iterdir() if (p / "manifest.json").exists()]


def test_with_no_control_the_run_says_so_and_goes_on(web, capsys):
    web.declare(control=None)
    code, asked = web.run("fix-with-test", {}, {})
    assert asked and "tests: unit names no control:" \
        in capsys.readouterr().out


def test_what_the_control_writes_is_part_of_the_start(web, monkeypatch):
    real = suitegates.one

    def one(suite, file, place, *args, **how):
        if file == CONTROL:
            put(web.place, "coverage.txt", "a report")
        return real(suite, file, place, *args, **how)

    monkeypatch.setattr(suitegates, "one", one)
    code, _ = web.run("fix-with-test", {
        "worker.md": [said(A)], "patcher.md": [WORKER],
        "verify.md": ["VERDICT: ok" + NL]},
        {"worker.md": [[(A, "count")]], "patcher.md": [[CODE]]})
    assert code == stops.EXIT_OK, read(web.folder() / "handoff.md")


CONFIG = "vitest.config.ts"


def test_python_tests_beside_the_suite_are_said_and_start_no_pytest(
        web, monkeypatch, capsys):
    """a web repo with one python script's test, on a machine whose python
    holds no pytest: nothing of it can end the run."""
    from agentweft.guardrails import starttests

    ran = []
    monkeypatch.setattr(starttests, "pytest_ran",
                        lambda *a: ran.append(a) or (None, "no pytest"))
    put(web.place, "tools/test_x.py", "def test_x(): pass")
    git(web.place, "add", ".")
    git(web.place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-qm", "tools")
    code, _ = web.run("build-feature", {
        "planner.md": [PLAN], "tester.md": [TESTER], "worker.md": [WORKER],
        "reviewer.md": [OK], "reviewer-runs.md": [OK]},
        {"tester.md": [[(A, "count")]], "worker.md": [[CODE]]})
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_OK and ran == [], page
    said_so = "tests: unit on vitest. the 1 python test file beside it (tools" \
        "/test_x.py) is not run again after a change."
    assert said_so in capsys.readouterr().out
    assert page.count(said_so) == 1
    cmd = suites.Suite({"name": "u", "runner": "vitest", "files": ["*"],
                        "start": ["node", "v.mjs"]}).command(True)
    assert starttests.base_of(cmd) == []
    assert starttests.run_tests([], ["tools/test_x.py"], web.place, 9) == (
        None, "the project's tests are on a declared suite, so no pytest is"
        " started")
    assert ran == []


def test_a_worker_that_narrows_the_suite_does_not_end_the_run_done(web):
    code, asked = web.run("build-feature", {
        "planner.md": [PLAN], "tester.md": [TESTER], "worker.md": [WORKER],
        "reviewer.md": [OK], "reviewer-runs.md": [OK]},
        {"tester.md": [[(A, "count")]],
         "worker.md": [[CODE, (CONFIG, "exclude " + CONTROL)]]})
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_STOP and "reviewer.md" not in asked
    assert "src/old.test.ts is a test file of this suite" in page
    assert "tooling: the run changed vitest.config.ts" in page


def test_a_file_the_project_leaves_out_already_is_said_and_stops_nothing(
        web, capsys):
    put(web.place, "src/slow.test.ts", "!fail")
    put(web.place, CONFIG, "exclude src/slow.test.ts")
    answers = {"worker.md": [said(A)], "patcher.md": [WORKER],
               "verify.md": ["VERDICT: ok" + NL]}
    code, _ = web.run("fix-with-test", answers, {
        "worker.md": [[(A, "count")]], "patcher.md": [[CODE, (A, "more")]]})
    assert code == stops.EXIT_STOP
    assert "left out by the project, so no gate runs it: src/slow.test.ts" \
        in capsys.readouterr().out
    code, _ = web.run("fix-with-test", answers, {
        "patcher.md": [[(CODE[0], CODE[1] + "; const more = 3")]]},
        "--resume", web.folder().name, again=True)
    assert code == stops.EXIT_OK, read(web.folder() / "handoff.md")
    assert "not run, as when the run started: src/slow.test.ts" \
        in read(web.folder() / "gates.md")


def test_a_start_file_the_change_turns_off_does_not_end_the_run_done(web):
    """the one test the change breaks is in it, and it no longer runs."""
    put(web.place, "src/legacy.test.ts", "!offif count")
    code, asked = web.run("fix-with-test", {
        "worker.md": [said(A)], "patcher.md": [WORKER]},
        {"worker.md": [[(A, "count")]], "patcher.md": [[CODE]]})
    assert code == stops.EXIT_STOP and "verify.md" not in asked
    assert "every test of src/legacy.test.ts is skipped, which is new since" \
        " the run started" in web.sent[-1]


def test_a_file_skipped_whole_as_the_run_started_stops_nothing_on_a_resume(
        web):
    put(web.place, "src/later.test.ts", "!skip")
    answers = {"worker.md": [said(A)], "patcher.md": [WORKER],
               "verify.md": ["VERDICT: ok" + NL]}
    code, _ = web.run("fix-with-test", answers, {
        "worker.md": [[(A, "count")]], "patcher.md": [[CODE, (A, "more")]]})
    assert code == stops.EXIT_STOP
    code, _ = web.run("fix-with-test", answers, {
        "patcher.md": [[(CODE[0], CODE[1] + "; const more = 3")]]},
        "--resume", web.folder().name, again=True)
    assert code == stops.EXIT_OK, read(web.folder() / "handoff.md")


def test_tests_the_change_turns_off_are_on_the_head(web):
    put(web.place, "src/legacy.test.ts", "!partoff count")
    code, _ = web.run("fix-with-test", {
        "worker.md": [said(A)], "patcher.md": [WORKER],
        "verify.md": ["VERDICT: ok" + NL]},
        {"worker.md": [[(A, "count")]], "patcher.md": [[CODE]]})
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_OK, page
    assert "- tests skipped by the whole suite: 1 now, 0 as the run started" \
        in page.split("## full")[0]


def test_a_suite_red_before_the_run_refuses_it(web, capsys):
    """no step is paid to mend what was red before it."""
    put(web.place, "src/broken.test.ts", "!fail")
    code, asked = web.run("build-feature", {}, {})
    assert code == 1 and asked == []
    line, = [l for l in capsys.readouterr().out.splitlines()
             if l.startswith("refused before")]
    assert ("the whole suite is not green as it is: exit 1: 1 of 4 tests"
            " failed. src/broken.test.ts: sums > is red: ") in line
    assert "each step would be sent back for what was there before it. make" \
        in line and "or take out what fails, then start it again" in line
    assert line.endswith(CARRY)


CARRY = (". a failing test that is there for this very task is given with"
         " --continue HEAD while it is not committed, and with --continue <the"
         " commit before it> once it is")


@pytest.mark.parametrize("how, told", [("!load x y", True), ("!stray", False)])
def test_only_a_red_that_can_be_carried_is_told_how(web, capsys, how, told):
    put(web.place, "src/broken.test.ts", how)
    web.run("fix-with-test", {}, {})
    line, = [l for l in capsys.readouterr().out.splitlines()
             if l.startswith("refused before")]
    assert line.endswith(CARRY) is told


def test_what_is_run_first_is_said_before_it_starts(web, capsys, monkeypatch):
    before = []
    real = suitegates.started
    monkeypatch.setattr(suitegates, "started", lambda *a, **k: (
        before.append(capsys.readouterr().out), real(*a, **k))[1])
    web.run("fix-with-test", {}, {})
    line, = [l for l in before[0].splitlines()
             if l.startswith("before any step, in ")]
    assert "run src/old.test.ts --allowOnly=false" in line
    assert "` and then `" in line and line.endswith(
        "this runs the project's own vitest config, setup files and tests,"
        " and whatever they reach (a database, a service, what a .env names)")


def test_a_whole_suite_past_its_time_refuses_and_names_the_key(web, capsys):
    put(web.place, "src/slow.test.ts", "!hang")
    web.declare(suite_timeout=1)
    code, asked = web.run("build-feature", {}, {})
    assert code == 1 and asked == []
    assert "or raise suite_timeout: of the suite in the project file, then" \
        " start it again" in capsys.readouterr().out


def test_a_run_that_carries_red_tests_starts_on_them(web, capsys):
    put(web.place, A, "count")
    code, asked = web.run("fix-with-test", {
        "worker.md": [said(A)], "patcher.md": [WORKER],
        "verify.md": ["VERDICT: ok" + NL]}, {"patcher.md": [[CODE]]},
        "--continue", "HEAD")
    assert "red as the run starts, and carried: exit 1: 1 of 4" \
        in capsys.readouterr().out
    assert "patcher.md" in asked


@pytest.mark.parametrize("how", ["count", "!load count"])
def test_a_carried_run_goes_on_past_a_file_the_project_leaves_out(
        web, capsys, how):
    put(web.place, "src/slow.test.ts", "!fail")
    put(web.place, CONFIG, "exclude src/slow.test.ts")
    git(web.place, "add", ".")
    git(web.place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-qm", "a slow one, left out")
    put(web.place, A, how)
    answers = {"worker.md": [said(A)], "patcher.md": [WORKER],
               "verify.md": ["VERDICT: ok" + NL]}
    code, _ = web.run("fix-with-test", answers, {
        "patcher.md": [[(CODE[0], "export const other = 2")]]},
        "--continue", "HEAD")
    assert code == stops.EXIT_STOP
    out = capsys.readouterr().out
    assert "red as the run starts, and carried: exit 1" in out
    assert "left out by the project, so no gate runs it: src/slow.test.ts" \
        in out
    # the next leg has it from the run's folder
    code, _ = web.run("fix-with-test", answers, {"patcher.md": [[CODE]]},
                      "--resume", web.folder().name, again=True)
    assert code == stops.EXIT_OK, read(web.folder() / "gates.md")
    assert "not run, as when the run started: src/slow.test.ts" \
        in read(web.folder() / "gates.md")


@pytest.mark.parametrize("sep", ["/", "\\", "\\\\"])
def test_the_checkouts_path_is_taken_out_of_what_a_runner_said(tmp_path, sep):
    place = tmp_path / "a & b" / "run-1"
    path = str(place).replace("\\", "/").replace("/", sep)
    said = "Error: no '" + path + sep + "web" + sep + "v.mjs', in " + path
    assert suitegates.bare(said, place) == "Error: no 'web" + sep \
        + "v.mjs', in the checkout"
    assert suitegates.bare(said.replace("&", "&amp;"), place) == \
        "Error: no 'web" + sep + "v.mjs', in the checkout"
    other = "Error: no '" + path + "0" + sep + "v.mjs'"
    assert suitegates.bare(other, place) == other


# what is quoted is cut at a length, which a long path to the checkout fills
@pytest.mark.parametrize("longest", [200, 5000])
def test_a_runner_missing_in_a_runs_own_checkout_is_named_from_its_top(
        web, capsys, monkeypatch, longest):
    monkeypatch.setattr(suites, "LONGEST", longest)
    web.declare(start=[sys.executable, "node_modules/vitest/vitest.mjs"])
    code, _ = web.run("fix-with-test", {}, {}, "--worktree")
    line, = [l for l in capsys.readouterr().out.splitlines()
             if l.startswith("refused before")]
    assert code == 1 and "worktrees" not in line
    assert "'node_modules/vitest/vitest.mjs'" in line.replace(
        "\\\\", "/").replace("\\", "/")


PACKAGES = ". a checkout made with --worktree holds no installed packages and" \
    " is gone again: start it without --worktree, in a clone that has them"
COMMITTED = ". the checkout --worktree made holds what is committed and is" \
    " gone again: commit a tree whose tests pass, or take out what fails, then" \
    " start it again"
BROKEN = "src/broken.test.ts"
BY_EXIT = {"runner": None, "start": None, "control": None,
           "run": [sys.executable, "-c", "raise SystemExit(1)"]}


@pytest.mark.parametrize("file, how, more, ends", [
    ("", "", {"start": [sys.executable, "node_modules/vitest/vitest.mjs"]},
     PACKAGES),
    (BROKEN, "!load count", {}, PACKAGES),
    (CONTROL, "!load count", {}, PACKAGES),
    (BROKEN, "!fail", {}, COMMITTED),
    (CONTROL, "!fail", {}, COMMITTED),
    (BROKEN, "!stray", {}, COMMITTED),
    # an exit does not say whether a test or a package is behind it
    ("", "", BY_EXIT, COMMITTED + ", or start it without --worktree where a"
     " package is what is missing: that checkout holds none"),
    (BROKEN, "!hang", {"suite_timeout": 1}, ". the checkout --worktree made"
     " holds what is committed and is gone again: commit a tree whose tests end"
     " in that time, or raise suite_timeout: of the suite in the project file,"
     " then start it again"),
    (CONTROL, "!hang", {"timeout": 1}, "or raise timeout: of the suite in the"
     " project file, then start it again"),
], ids=["no runner", "not loaded", "control not loaded", "red", "control red",
        "stray", "by exit", "late", "control late"])
def test_a_refusal_in_a_runs_own_checkout_names_no_folder_that_is_gone(
        web, capsys, file, how, more, ends):
    """the checkout --worktree made is taken away with the refusal, and the
    next start makes another. packages are what is missing only where the suite
    did not start or a file did not load."""
    web.declare(**more)
    if file:
        put(web.place, file, how)
        git(web.place, "add", ".")
        git(web.place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
            "-qm", "broken")
    code, asked = web.run("fix-with-test", {}, {}, "--worktree")
    line, = [l for l in capsys.readouterr().out.splitlines()
             if l.startswith("refused before")]
    assert code == 1 and asked == []
    assert " pass in " not in line and "worktrees" not in line
    assert line.endswith(ends)
    assert ("holds no installed packages" in line) is (ends == PACKAGES)


def test_the_projects_ceiling_is_no_word_on_how_long_the_suite_takes(web):
    """an hour's cache costs more to write: only a measured wait buys it."""
    from agentweft.runner import cachelife

    class Used(object):
        carry = None

        def cache_lives(self):
            return ("5m", "1h")

        def own_cache(self):
            return None

        def runs_commands(self):
            return True

    class Run(object):
        timeout = 600
        keeps_warm = False
        command_took = {}

        def timeout_for(self, step):
            return self.timeout

    web.declare(suite_timeout=900)
    run = Run()
    run.fm = suites.apply(config("build-feature"),
                          project.hold(file=str(web.tmp / "web.yml")))
    assert cachelife.chosen(run, "worker.md", Used()).span == "5m"
    gate, = [g for s in run.fm.steps for g in s.get("gates") or []
             if g["gate"] == "command"]
    run.command_took = {cachelife.key_of("command", gate): 400}
    assert cachelife.chosen(run, "worker.md", Used()).span == "1h"


def ready(web, flow, runs=lambda s, g: True, raw=None, **how):
    fm = config(flow)
    fm.raw.update(raw or {})
    held = project.hold(file=str(web.tmp / "web.yml"))
    return suitegates.ready(suites.apply(fm, held), runs, web.place, **how)


def test_a_resumed_leg_is_refused_only_for_a_runner_that_does_not_run(
        web, capsys):
    put(web.place, CONTROL, "!fail")
    ready(web, "fix-with-test", resuming=True)
    assert "failed. sums > is red" in capsys.readouterr().out
    (web.place / CONTROL).unlink()
    ready(web, "fix-with-test", resuming=True)
    assert "is no file in" in capsys.readouterr().out
    put(web.place, CONTROL, "!die")
    with pytest.raises(ValueError, match="the config does not load"):
        ready(web, "fix-with-test", resuming=True)


def test_no_control_is_run_for_a_flow_that_starts_no_suite(web):
    ready(web, "fix-with-test", runs=lambda s, g: False)
    suitegates.ready(config("fix-with-test"), lambda s, g: True, web.place)
    assert not web.log.exists()


def test_a_flow_that_shows_its_red_by_a_replay_alone_is_refused(web):
    with pytest.raises(ValueError, match="own-step shows its red by a replay"):
        ready(web, "fix-with-test", raw={"red_proof": "own-step"})
    assert not web.log.exists()


def test_a_scored_run_is_refused_the_same(web, monkeypatch):
    own = web.place / "orchestrate" / "project.yml"
    own.parent.mkdir()
    put(web.place, CONTROL, "!fail")
    own.write_bytes((web.tmp / "web.yml").read_bytes())
    asked = []
    monkeypatch.setattr(engine, "call", lambda *a, **k: asked.append(k))
    with pytest.raises(ValueError, match="nothing is spent"):
        once.run_once("fix-with-test", workdir=str(web.place), task="count")
    assert asked == []
