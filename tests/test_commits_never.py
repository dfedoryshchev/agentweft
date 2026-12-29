"""`commits: never` in project.yml: the project takes no commit from a run.

HEAD is read as each leg starts and after each step. a step that moved it
stops the run, the commits named, and the runner undoes nothing. every step
is told so at the end of its rules, and no shipped prompt file changes for it.
"""
import json
import os
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import redorder
from agentweft.orchestrate import project
from agentweft.runner import (cli, commits, engine, errors, once, prompts,
                              resume, state, stops)

from test_commit_modes import (COUNT, COUNT_SAID, COUNTED, TESTER, WORKER,
                               WORKER_SAID, a_place, git, head, read)
from test_red_order import a_flow

NL = chr(10)
NEVER = "project: {name: web}" + NL + "commits: never" + NL
SILENT = "project: {name: web}" + NL


def project_yml(place, text):
    path = place / "orchestrate" / "project.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def commit(place, message="one of its own"):
    git(place, "add", "-A")
    git(place, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q",
        "--allow-empty", "-m", message)
    return head(place)


def new_test(place):
    (place / "tests").mkdir(exist_ok=True)
    (place / "tests" / "test_count.py").write_text(COUNT, encoding="utf-8")
    return COUNT_SAID


def code_written(place):
    (place / "report.py").write_text(COUNTED, encoding="utf-8")
    return WORKER_SAID


def leg(tmp_path, monkeypatch, place, acts, *args):
    """main() over the flow `build`, each step doing `acts[step](place)`.
    -> (exit code, [(step, the prompt it was sent)], the newest folder)."""
    sent = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        sent.append((step, prompt))
        return acts[step](place), False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.setattr(sys, "argv", ["run.py", "build", "--force",
                                      "--workdir", str(place)] + list(args))
    code = engine.main()
    found = sorted((p for p in state.RUNS.iterdir() if p.is_dir()
                    and (p / "manifest.json").is_file()),
                   key=lambda p: resume.order_of(p.name)) \
        if state.RUNS.is_dir() else []
    return code, sent, found[-1] if found else None


@pytest.fixture
def place(tmp_path):
    where = a_place(tmp_path / "repo")
    project_yml(where, NEVER)
    a_flow(tmp_path, "build", TESTER + WORKER)
    return where


def test_a_step_that_commits_in_a_project_that_never_does_fails(
        place, tmp_path, monkeypatch):
    was = head(place)
    made = []

    def commits_it(where):
        said = new_test(where)
        made.append(commit(where))
        return said

    code, sent, folder = leg(tmp_path, monkeypatch, place, {
        "tester.md": commits_it, "worker.md": code_written})
    why = read(folder / "why.md")
    assert code == stops.EXIT_STOP
    assert [s for s, _ in sent] == ["tester.md"]
    assert "cause      " + stops.GATE in why
    assert "tester.md" in why and made[0][:12] in why and was[:12] in why
    assert "commits: never" in why
    assert head(place) == made[0], "the runner undid the commit"
    assert "FAIL commits" in read(folder / "handoff.md")


def test_with_no_word_on_commits_a_step_commit_stops_nothing(
        place, tmp_path, monkeypatch):
    project_yml(place, SILENT)

    def commits_it(where):
        said = new_test(where)
        commit(where)
        return said

    code, sent, _ = leg(tmp_path, monkeypatch, place, {
        "tester.md": commits_it, "worker.md": code_written})
    assert code == stops.EXIT_OK
    assert [s for s, _ in sent] == ["tester.md", "worker.md"]
    assert all(commits.TOLD not in p for _, p in sent)


def test_every_step_is_told_and_the_rest_of_its_prompt_is_as_it_was(
        place, tmp_path, monkeypatch):
    acts = {"tester.md": new_test, "worker.md": code_written}
    code, told, _ = leg(tmp_path, monkeypatch, place, acts)
    assert code == stops.EXIT_OK
    assert all(p.count(commits.TOLD) == 1 for _, p in told)
    git(place, "checkout", "-q", ".")
    (place / "tests" / "test_count.py").unlink()
    project_yml(place, SILENT)
    code, plain, _ = leg(tmp_path, monkeypatch, place, acts)
    assert code == stops.EXIT_OK
    assert [p.replace(commits.TOLD, "") for _, p in told][0] == plain[0][1]


@pytest.mark.parametrize("answer", ["", "CONFLICT", "NEEDS: which one?" + NL])
def test_a_commit_is_said_before_anything_else_the_step_came_back_with(
        place, tmp_path, monkeypatch, answer):
    def commits_it(where):
        commit(where)
        return answer

    code, _, folder = leg(tmp_path, monkeypatch, place, {
        "tester.md": commits_it})
    assert code == stops.EXIT_STOP
    assert head(place)[:12] in read(folder / "why.md")
    assert not (folder / "question.md").exists()


def test_a_commit_a_step_made_and_took_back_is_not_held(place, tmp_path,
                                                        monkeypatch):
    def takes_it_back(where):
        said = new_test(where)
        commit(where)
        git(where, "reset", "-q", "--soft", "HEAD~1")
        return said

    code, _, _ = leg(tmp_path, monkeypatch, place, {
        "tester.md": takes_it_back, "worker.md": code_written})
    assert code == stops.EXIT_OK


@pytest.mark.parametrize("kept", [True, False])
def test_what_the_operator_does_to_head_between_legs_is_not_the_steps(
        place, tmp_path, monkeypatch, kept):
    def commits_it(where):
        said = new_test(where)
        commit(where)
        return said

    _, _, first = leg(tmp_path, monkeypatch, place, {"tester.md": commits_it})
    if not kept:
        git(place, "reset", "-q", "--soft", "HEAD~1")
    commit(place, "the operator's")
    code, sent, folder = leg(
        tmp_path, monkeypatch, place,
        {"tester.md": new_test, "worker.md": code_written},
        "--resume", first.name)
    assert code == stops.EXIT_OK, read(folder / "why.md")
    assert [s for s, _ in sent] == ["tester.md", "worker.md"]


def test_a_resume_reads_the_word_the_run_started_with(place, tmp_path,
                                                      monkeypatch):
    _, _, first = leg(tmp_path, monkeypatch, place, {
        "tester.md": lambda where: ""})
    project_yml(place, SILENT)

    def commits_it(where):
        said = new_test(where)
        commit(where)
        return said

    code, sent, folder = leg(tmp_path, monkeypatch, place, {
        "tester.md": commits_it, "worker.md": code_written},
        "--resume", first.name)
    assert code == stops.EXIT_STOP
    assert [s for s, _ in sent] == ["tester.md"]
    assert head(place)[:12] in read(folder / "why.md")


def test_a_detached_head_is_read_like_any_other(place, tmp_path, monkeypatch):
    git(place, "checkout", "-q", "--detach")

    def commits_it(where):
        commit(where)
        return new_test(where)

    code, _, folder = leg(tmp_path, monkeypatch, place,
                          {"tester.md": commits_it})
    assert code == stops.EXIT_STOP
    assert head(place)[:12] in read(folder / "why.md")


def test_a_step_that_raises_after_its_commit_says_it(place, tmp_path,
                                                     monkeypatch):
    def commits_and_dies(where):
        commit(where)
        raise RuntimeError("the cli died")

    code, _, folder = leg(tmp_path, monkeypatch, place, {
        "tester.md": commits_and_dies})
    why = read(folder / "why.md")
    assert code == stops.EXIT_STOP
    assert "the cli died" in why and head(place)[:12] in why


def test_code_a_steps_gate_ran_is_read_after_the_last_step_too(
        place, tmp_path, monkeypatch):
    """the last gate runs the step's own code, which can commit after the
    step's answer was read."""
    seen = []

    def at_the_end(self, step, flow):
        if step == "worker.md":
            seen.append(commit(place))

    monkeypatch.setattr(commits.Committer, "step", at_the_end)
    code, _, folder = leg(tmp_path, monkeypatch, place, {
        "tester.md": new_test, "worker.md": code_written})
    assert code == stops.EXIT_STOP
    assert seen[0][:12] in read(folder / "why.md")


def test_a_place_outside_git_runs_as_it_did(tmp_path, monkeypatch):
    where = tmp_path / "plain"
    where.mkdir()
    (where / "report.py").write_text("x = 1" + NL, encoding="utf-8")
    project_yml(where, NEVER)
    a_flow(tmp_path, "build", "  - role: worker" + NL
           + "    prompt: worker.md" + NL)
    code, sent, _ = leg(tmp_path, monkeypatch, where, {
        "worker.md": lambda w: WORKER_SAID})
    assert code == stops.EXIT_OK and len(sent) == 1


def test_the_first_commit_of_a_repo_is_a_commit(tmp_path):
    where = tmp_path / "new"
    where.mkdir()
    git(where, "init", "-q")
    held = commits.Unmoved(where)
    assert held.said("tester.md") == ""
    sha = commit(where)
    assert sha[:12] in held.said("tester.md")


def test_a_folder_under_the_top_of_the_repo_reads_the_repos_head(tmp_path):
    where = a_place(tmp_path / "repo") / "tests"
    held = commits.Unmoved(where)
    assert held.said("tester.md") == ""
    assert commit(where)[:12] in held.said("tester.md")


def test_a_head_moved_with_nothing_new_under_it_names_no_commit(tmp_path):
    where = a_place(tmp_path / "repo")
    old = head(where)
    commit(where)
    held = commits.Unmoved(where)
    git(where, "reset", "-q", "--soft", old)
    said = held.said("tester.md")
    assert old[:12] in said and "no commit" in said
    assert "git reset" not in said


def test_a_scored_run_is_held_the_same(place, tmp_path, monkeypatch):
    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        commit(place)
        return new_test(place), False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    _, _, why = once.run_once("build", workdir=str(place),
                              trail=tmp_path / "trail")
    assert head(place)[:12] in why
    last = json.loads((tmp_path / "trail" / "steps.jsonl").read_text(
        encoding="utf-8").splitlines()[-1])
    assert last["step"] == "tester.md" and last["outcome"] == "gate failed"


def test_a_scored_run_is_read_after_its_last_gate_too(place, tmp_path,
                                                      monkeypatch):
    acts = {"tester.md": new_test, "worker.md": code_written}

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        return acts[step](place), False

    made = []
    passed = redorder.Order.passed

    def at_the_end(self, step):
        if step == "worker.md":
            made.append(commit(place))
        return passed(self, step)

    monkeypatch.setattr(redorder.Order, "passed", at_the_end)
    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    _, _, why = once.run_once("build", workdir=str(place),
                              trail=tmp_path / "trail")
    assert made[0][:12] in why
    last = json.loads((tmp_path / "trail" / "steps.jsonl").read_text(
        encoding="utf-8").splitlines()[-1])
    assert last["step"] == "worker.md" and last["outcome"] == "gate failed"


def one_step(tmp_path, monkeypatch, place, act):
    """`agentweft step build tester`, the step doing `act(place)`.
    -> its exit code."""
    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        return act(place), False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(os, "isatty", lambda fd: True)
    monkeypatch.setattr(sys, "argv", [
        "agentweft", "step", "build", "tester", "--workdir", str(place)])
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    return cli.cmd_step()


def answers(where):
    commit(where)
    return "done"


def test_one_step_that_commits_is_said_and_exits_as_a_stop(
        place, tmp_path, monkeypatch, capsys):
    code = one_step(tmp_path, monkeypatch, place, answers)
    said = capsys.readouterr()
    assert code == stops.EXIT_STOP
    assert said.out == "done" + NL, "the answer is still handed over whole"
    assert head(place)[:12] in said.err and "commits: never" in said.err


def test_one_step_that_commits_nothing_reads_as_before(place, tmp_path,
                                                       monkeypatch, capsys):
    assert one_step(tmp_path, monkeypatch, place, lambda w: "done") == 0
    assert capsys.readouterr() == ("done" + NL, "")
    project_yml(place, SILENT)
    assert one_step(tmp_path, monkeypatch, place, answers) == 0
    assert capsys.readouterr() == ("done" + NL, "")


@pytest.mark.parametrize("raised, code", [
    (errors.Outage("noon"), 2), (errors.Fatal("the cli died"), 1)])
def test_one_step_that_fails_after_its_commit_says_both(
        place, tmp_path, monkeypatch, capsys, raised, code):
    def dies(where):
        commit(where)
        raise raised

    assert one_step(tmp_path, monkeypatch, place, dies) == code
    said = capsys.readouterr()
    assert said.out and head(place)[:12] in said.err


@pytest.mark.parametrize("mode", ["wip", "squash"])
def test_a_flow_that_commits_is_refused_before_any_step(
        tmp_path, monkeypatch, capsys, mode):
    where = a_place(tmp_path / "repo")
    project_yml(where, NEVER)
    a_flow(tmp_path, "build", TESTER + WORKER + "commits: " + mode + NL)
    was = git(where, "branch", "--format=%(refname)")
    code, sent, _ = leg(tmp_path, monkeypatch, where, {})
    said = capsys.readouterr().out
    assert code == 1 and sent == []
    assert "commits: never" in said and "commits: " + mode in said
    assert git(where, "branch", "--format=%(refname)") == was


@pytest.mark.parametrize("said", ["none", "wip", "Never", True, ["never"]])
def test_any_other_word_in_project_yml_is_refused(said):
    bad = project.check({"project": {"name": "x"}, "commits": said})
    assert bad == ["commits: should be never, or left out, not " + repr(said)
                   + ". what a run commits is the flow's `commits:`"]


def test_the_word_reads_back_and_absent_is_none():
    assert project.load({"project": {"name": "x"},
                         "commits": "never"}).commits() == "never"
    assert project.load({"project": {"name": "x"}}).commits() is None
