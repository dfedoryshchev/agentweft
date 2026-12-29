"""`commits: never` in a place that holds repos of its own: a commit a step
makes in one is said with the repo's name. they are listed once, as the leg
starts, two folders deep and no further than a set number of folders."""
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


def repo(where):
    where.mkdir(parents=True)
    git(where, "init", "-q")
    commit(where, "its first")
    return where


@pytest.mark.parametrize("ingit", [True, False], ids=["in git", "outside"])
def test_a_commit_in_a_repo_under_the_place_stops_the_run(
        tmp_path, monkeypatch, ingit):
    place = tmp_path / "repo"
    if ingit:
        a_place(place)
    else:
        place.mkdir()
        (place / "report.py").write_text("x = 1" + NL, encoding="utf-8")
    project_yml(place, NEVER)
    a_flow(tmp_path, "build", TESTER + WORKER if ingit
           else "  - role: worker" + NL + "    prompt: worker.md" + NL)
    web = repo(place / "apps" / "web")
    repo(place / "api")
    made = []

    def does(where):
        made.append(commit(web))
        return new_test(where) if ingit else code_written(where)

    code, sent, folder = leg(tmp_path, monkeypatch, place, {
        "tester.md": does, "worker.md": does})
    why = read(folder / "why.md")
    assert code == stops.EXIT_STOP and len(sent) == 1
    assert "in the repo apps/web: HEAD moved from " in why
    assert made[0][:12] in why and "commits: never" in why
    assert "api" not in why


def test_a_repo_left_alone_is_asked_of_git_once(tmp_path, monkeypatch):
    place = a_place(tmp_path / "repo")
    repo(place / "api")
    held = commits.Unmoved(place)
    real, asked = commits._git, []
    monkeypatch.setattr(commits, "_git", lambda where, *a, given=None: (
        asked.append(str(where)) or real(where, *a, given=given)))
    (place / "api" / "a.py").write_text("x = 1" + NL, encoding="utf-8")
    assert held.said("tester.md") == ""
    assert not [w for w in asked if w.endswith("api")]


def test_packed_refs_and_a_new_branch_are_told_apart(tmp_path):
    place = a_place(tmp_path / "repo")
    api = repo(place / "api")
    held = commits.Unmoved(place)
    git(api, "pack-refs", "--all")
    assert held.said("tester.md") == ""
    git(api, "checkout", "-q", "-b", "agents")
    assert "in the repo api: HEAD was on branch" in held.said("tester.md")


def test_a_submodule_is_read_at_any_depth(tmp_path):
    far = a_place(tmp_path / "far")
    place = a_place(tmp_path / "repo")
    git(place, "-c", "protocol.file.allow=always", "submodule", "--quiet",
        "add", str(far), "a/b/c/far")
    commit(place, "the submodule")
    held = commits.Unmoved(place)
    assert held.said("tester.md") == ""
    sha = commit(place / "a" / "b" / "c" / "far")
    said = held.said("tester.md")
    assert "in the repo a/b/c/far: " in said and sha[:12] in said


def test_what_is_not_a_repo_of_the_places_own_is_left_out(tmp_path):
    place = a_place(tmp_path / "repo")
    for name in ("node_modules/dep", ".cache/tool", "a/b/deep"):
        repo(place / name)
    git(place, "worktree", "add", "-q", "--detach", str(place / "tree"))
    assert commits.repos_in(place) == []
    held = commits.Unmoved(place)
    repo(place / "made-by-a-step")
    assert held.said("tester.md") == ""


def test_the_looking_ends_on_a_place_with_many_folders(tmp_path, monkeypatch,
                                                       capsys):
    monkeypatch.setattr(commits, "LOOKED_IN", 5)
    monkeypatch.setattr(commits, "REPOS", 1)
    for n in range(9):
        (tmp_path / "wide" / ("d%d" % n)).mkdir(parents=True)
    seen, real = [], commits.os.scandir
    monkeypatch.setattr(commits.os, "scandir",
                        lambda p: seen.append(p) or real(p))
    assert commits.repos_in(tmp_path / "wide") == []
    assert len(seen) == 5
    for name in ("one", "two"):
        repo(tmp_path / "few" / name)
    assert [p.name for p in commits.repos_in(tmp_path / "few")] == ["one"]
    assert "more than 1 repo under" in capsys.readouterr().err


def test_both_the_places_own_commit_and_a_nested_one_are_said(tmp_path):
    place = a_place(tmp_path / "repo")
    api = repo(place / "api")
    held = commits.Unmoved(place)
    theirs = commit(api)
    ours = commit(place)
    said = held.said("tester.md")
    assert theirs[:12] in said and ours[:12] in said
    assert said.count("HEAD moved from ") == 2
    assert "api is new in it" in said, "the place's own commit staged it"
    assert head(place) == ours
