"""what is on the request's path is read the same wherever a run works: under
`commits: never`, with each step committed (`wip`) or squashed, with the
project file kept outside the repo, and in a place with no git, where the
runner has no copy of a file it changed, so every file reads as the run's.
"""
import shutil
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.orchestrate import facts
from agentweft.runner import engine, fate, front, stops

import test_already_broken as ab
import test_beside_request as br
import test_lead as tl
import test_own_path as op
import test_ticket_closed as tc

NL = chr(10)
NEVER = "project: {name: web}" + NL + "commits: never" + NL
FAR = "show ends in a second line, against TASK.md:4, at calc.py:6"


def in_place(tmp_path, monkeypatch, how):
    """set the run up to work in the place `how` names. -> what more the
    start commit holds."""
    real_git, real_main = tl.git, engine.main

    def git(where, *args):
        if how == "no git":
            return
        real_git(where, *args)
        if args[0] == "init":
            real_git(where, "config", "user.name", "t")
            real_git(where, "config", "user.email", "t@t")

    def main():
        if how == "outside":
            sys.argv = sys.argv + ["--project", str(tmp_path / "kept.yml")]
        if how == "no git":
            sys.argv = sys.argv + ["--skip-tests", "no git to replay in"]
        return real_main()

    monkeypatch.setattr(tl, "git", git)
    monkeypatch.setattr(engine, "main", main)
    if how in ("wip", "squash"):
        flows = tmp_path / "flows"
        shutil.copytree(tl.FLOWS, flows)
        for name in ("build-feature", "fix-with-test"):
            with open(flows / name / "flow.yaml", "a", encoding="utf-8") as f:
                f.write("commits: " + how + NL)
        monkeypatch.setattr(tl, "FLOWS", flows)
    if how == "outside":
        (tmp_path / "kept.yml").write_text(NEVER, encoding="utf-8")
    return [("project.yml", NEVER)] if how == "never" else []


PLACES = ["never", "wip", "squash", "outside"]


def through(tmp_path, monkeypatch, how, path):
    more = in_place(tmp_path, monkeypatch, how)
    monkeypatch.setattr(tl, "BEFORE", br.SHOW)
    return tl.run_it(
        tmp_path, monkeypatch, "build-feature", {
            "planner.md": [tl.PLAN, "FIX 1: TASK.md:4 for told" + NL + op.MARK
                           + NL], "tester.md": [tl.TESTER],
            "worker.md": [tl.WORKER], "reviewer.md": [
                br.page(tl.OK, op.SHARED, mark=path), tl.OK],
            "reviewer-runs.md": [tl.OK]}, {
            "tester.md": [("tests/test_mul.py", tl.TEST),
                          ("tests/test_mul.py", br.TOLD_TEST)],
            "worker.md": [("calc.py", br.THROUGH), ("calc.py",
                                                    op.PUT_RIGHT)]},
        start=[("TASK.md", br.ONE_LINE)] + more)


@pytest.mark.parametrize("how", PLACES)
@pytest.mark.parametrize("path", ["no", None])
def test_a_breach_through_a_shared_line_is_put_right(tmp_path, monkeypatch,
                                                     how, path):
    asked, _, code, folder, place = through(tmp_path, monkeypatch, how, path)
    assert asked.count("planner.md") == 2 and asked.count("tester.md") == 2
    assert code == stops.EXIT_OK
    assert "return said" + NL in (place / "calc.py").read_text(
        encoding="utf-8")
    assert op.SHARED in br.head_of(folder).split(front.PUT_RIGHT + NL)[1]


@pytest.mark.parametrize("path", ["no", None])
def test_with_no_git_the_lead_is_asked_and_the_head_says_it_is_not_fixed(
        tmp_path, monkeypatch, path):
    """such a run goes only with its tests skipped, so no step is held to a
    red test and none can be sent out."""
    asked, _, code, folder, _ = through(tmp_path, monkeypatch, "no git", path)
    assert asked.count("planner.md") == 2 and asked.count("tester.md") == 1
    assert code == stops.EXIT_PART
    line = tc.under(folder, front.OWN_LEFT)
    assert op.SHARED in line and fate.NO_STEP in line


@pytest.mark.parametrize("how", PLACES)
def test_what_lies_far_off_costs_one_pass_and_gets_its_ticket(
        tmp_path, monkeypatch, how):
    more = in_place(tmp_path, monkeypatch, how)
    monkeypatch.setattr(tl, "BEFORE", br.SHOW)
    asked, _, code, folder, place = tl.run_it(
        tmp_path, monkeypatch, "build-feature", {
            "planner.md": [br.page(tl.PLAN, FAR), br.BESIDE],
            "tester.md": [tl.TESTER],
            "worker.md": [br.page(tl.WORKER, FAR)],
            "reviewer.md": [br.page(tl.OK, FAR)],
            "reviewer-runs.md": [tl.OK]}, {
            "tester.md": [("tests/test_mul.py", tl.TEST)],
            "worker.md": [("calc.py", br.SHOW + ab.MUL)]},
        start=[("TASK.md", br.ONE_LINE)] + more)
    assert asked == br.ONCE + [tl.ACCEPT, tl.RETRO]
    assert code == stops.EXIT_OK and not (folder / "question.md").exists()
    [said] = br.left(folder)
    assert "; ticket F-0001 (" in said
    assert ("--project " in br.lines(folder)[-1]) is (how == "outside")
    [t] = [f for f in facts.read(place) if f.kind == facts.TICKET]
    assert t.get("where") == 'calc.py:6 "return said + chr(10)"'


@pytest.mark.parametrize("how", PLACES)
def test_a_named_ticket_is_closed_by_the_change(tmp_path, monkeypatch, how):
    more = in_place(tmp_path, monkeypatch, how)
    _, _, code, folder, place = tc.fix(tmp_path, monkeypatch, "do F-0001",
                                       start=more)
    assert code == stops.EXIT_OK
    assert tc.ticket_of(place).status == facts.RETIRED
    assert front.CLOSED in br.head_of(folder)


def test_with_no_git_a_named_ticket_stays_live_and_the_head_says_why(
        tmp_path, monkeypatch):
    in_place(tmp_path, monkeypatch, "no git")
    _, _, code, folder, place = tc.fix(tmp_path, monkeypatch, "do F-0001")
    assert code == stops.EXIT_OK
    assert tc.ticket_of(place).status == facts.LIVE
    assert "the runner holds no copy of calc.py as the run found it" \
        in tc.under(folder, front.STAY)
