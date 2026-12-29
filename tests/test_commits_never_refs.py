"""`commits: never` reads the branch HEAD is on, every branch and every tag,
not HEAD's commit alone: what a step did to any of them is said by name. what
a fetch brings, and what the operator does in another work tree of the repo,
stops nothing."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import commits, stops

from test_commit_modes import TESTER, WORKER, a_place, git, head, read
from test_commits_never import (code_written, commit, leg, new_test,
                                project_yml)
from test_red_order import a_flow

NL = chr(10)
NEVER = "project: {name: web}" + NL + "commits: never" + NL


@pytest.fixture
def place(tmp_path):
    where = a_place(tmp_path / "repo")
    project_yml(where, NEVER)
    a_flow(tmp_path, "build", TESTER + WORKER)
    return where


def branch(where):
    return git(where, "rev-parse", "--abbrev-ref", "HEAD").strip()


def new_branch(where):
    git(where, "checkout", "-q", "-b", "agents")
    return ["HEAD was on branch ", "is on branch agents by the time",
            "branch agents is new"]


def elsewhere(where):
    was = branch(where)
    git(where, "checkout", "-q", "-b", "agents")
    sha = commit(where)
    git(where, "checkout", "-q", was)
    return ["branch agents is new at " + sha[:12], "1 commit"]


def a_tag(where):
    git(where, "tag", "v9")
    return ["tag v9 is new at " + head(where)[:12], "with no commit added"]


def a_named_tag(where):
    git(where, "-c", "user.email=t@t", "-c", "user.name=t", "tag", "-a",
        "v9", "-m", "nine")
    return ["tag v9 is new at "]


def a_deleted_branch(where):
    git(where, "branch", "-D", "old")
    return ["branch old is gone (it was at "]


def a_forced_branch(where):
    was = git(where, "rev-parse", "old").strip()
    git(where, "branch", "-f", "old", "HEAD")
    return ["branch old moved from " + was[:12] + " to " + head(where)[:12]]


def detached(where):
    git(where, "checkout", "-q", "--detach")
    return ["HEAD was on branch ", "is on no branch by the time"]


@pytest.mark.parametrize("act", [new_branch, elsewhere, a_tag, a_named_tag,
                                 a_deleted_branch, a_forced_branch, detached],
                         ids=lambda f: f.__name__)
def test_what_a_step_did_to_a_ref_stops_the_run_by_name(place, tmp_path,
                                                        monkeypatch, act):
    git(place, "branch", "old")
    commit(place, "the operator's")
    wants = []

    def does(where):
        wants.extend(act(where))
        return new_test(where)

    code, sent, folder = leg(tmp_path, monkeypatch, place, {
        "tester.md": does, "worker.md": code_written})
    why = read(folder / "why.md")
    assert code == stops.EXIT_STOP
    assert [s for s, _ in sent] == ["tester.md"]
    assert "commits: never" in why and "the runner undid nothing" in why
    for said in wants:
        assert said in why


def test_the_way_back_is_named_only_for_commits_that_are_the_steps(tmp_path):
    where = a_place(tmp_path / "repo")
    held = commits.Unmoved(where)
    was = head(where)
    commit(where)
    assert "if it is the step's, `git reset --soft " + was[:12] \
        in held.said("tester.md")
    commit(where)
    assert "if they are the step's, `git reset --soft " + was[:12] \
        in held.said("tester.md")


def test_a_tag_beside_a_commit_is_said_with_it(tmp_path):
    where = a_place(tmp_path / "repo")
    held = commits.Unmoved(where)
    sha = commit(where)
    git(where, "tag", "v9")
    said = held.said("tester.md")
    assert "HEAD moved from " in said and "tag v9 is new at " + sha[:12] \
        in said


def cloned(tmp_path):
    """-> (a repo, the clone of it a run works in)."""
    far = a_place(tmp_path / "far")
    git(tmp_path, "clone", "-q", str(far), "near")
    return far, tmp_path / "near"


def test_a_fetch_stops_nothing_whatever_it_brings(tmp_path):
    far, near = cloned(tmp_path)
    held = commits.Unmoved(near)
    git(far, "tag", "on-old")
    commit(far)
    git(far, "tag", "light")
    git(far, "-c", "user.email=t@t", "-c", "user.name=t", "tag", "-a",
        "heavy", "-m", "heavy")
    git(far, "branch", "their-branch")
    git(near, "fetch", "-q")
    assert "light" in git(near, "tag") and "on-old" in git(near, "tag")
    assert held.said("tester.md") == ""


def test_a_second_fetch_does_not_turn_the_first_ones_tags_into_the_steps(
        tmp_path):
    far, near = cloned(tmp_path)
    held = commits.Unmoved(near)
    commit(far)
    git(far, "tag", "light")
    git(near, "fetch", "-q")
    git(near, "fetch", "-q")
    assert held.said("tester.md") == ""


def test_a_tag_of_the_steps_own_is_said_after_a_fetch_too(tmp_path):
    far, near = cloned(tmp_path)
    held = commits.Unmoved(near)
    git(near, "fetch", "-q")
    git(near, "tag", "v9")
    assert "tag v9 is new" in held.said("tester.md")


def test_a_pull_moves_the_branch_and_is_said(tmp_path):
    far, near = cloned(tmp_path)
    held = commits.Unmoved(near)
    sha = commit(far)
    git(near, "pull", "-q")
    assert sha[:12] in held.said("tester.md")


def test_the_operators_commit_in_another_work_tree_is_not_the_steps(
        tmp_path, capsys):
    """a run in a worktree of its own leaves the operator's tree free to work
    in, and both share their branches."""
    where = a_place(tmp_path / "repo")
    git(where, "worktree", "add", "-q", "--detach", str(tmp_path / "own"))
    held = commits.Unmoved(tmp_path / "own")
    commit(where)
    was = branch(where)
    assert held.said("tester.md") == ""
    assert held.said("tester.md") == ""
    assert capsys.readouterr().err.count("branch " + was + " moved") == 1
    git(where, "checkout", "-q", "-b", "next")
    assert held.said("tester.md") == ""
    git(where, "checkout", "-q", was)
    assert held.said("tester.md") == ""
    sha = commit(tmp_path / "own")
    assert sha[:12] in held.said("tester.md")


def test_packing_the_refs_moves_nothing(tmp_path):
    where = a_place(tmp_path / "repo")
    held = commits.Unmoved(where)
    git(where, "pack-refs", "--all")
    assert held.said("tester.md") == ""


def failing(monkeypatch, times):
    """git answering nothing for its first `times` calls."""
    real, left = commits._git, [times]

    def _git(where, *args, given=None):
        if left[0]:
            left[0] -= 1
            return 128, "", "fatal: could not read"
        return real(where, *args, given=given)

    monkeypatch.setattr(commits, "_git", _git)
    return left


def test_git_failing_once_as_the_leg_starts_hides_nothing(tmp_path,
                                                          monkeypatch):
    where = a_place(tmp_path / "repo")
    commit(where, "history")
    failing(monkeypatch, 1)
    held = commits.Unmoved(where)
    assert held.said("tester.md") == ""
    sha = commit(where)
    said = held.said("tester.md")
    assert sha[:12] in said and "with 1 commit under it" in said


def test_git_failing_for_good_as_the_leg_starts_stops_no_step(
        tmp_path, monkeypatch, capsys):
    where = a_place(tmp_path / "repo")
    old = head(where)
    left = failing(monkeypatch, 99)
    held = commits.Unmoved(where)
    left[0] = 0
    assert held.said("tester.md") == ""
    assert "could not be read as the run started" in capsys.readouterr().err
    sha = commit(where)
    said = held.said("worker.md")
    assert sha[:12] in said and "from " + old[:12] in said


def test_git_failing_once_after_a_step_is_asked_again(tmp_path, monkeypatch):
    where = a_place(tmp_path / "repo")
    held = commits.Unmoved(where)
    failing(monkeypatch, 1)
    assert held.said("tester.md") == ""


def test_a_repo_no_longer_readable_after_a_step_stops_the_run(tmp_path,
                                                              monkeypatch):
    where = a_place(tmp_path / "repo")
    held = commits.Unmoved(where)
    failing(monkeypatch, 99)
    assert "cannot be read" in held.said("tester.md")
