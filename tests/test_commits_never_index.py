"""`commits: never` takes no staging from a step either: the index can be the
operator's own mark of what they have reviewed. its entries are read as each
leg starts and after each step, a step that changed one stops the run with the
files named, and the runner puts nothing back and stages nothing itself."""
import os
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import owngit
from agentweft.runner import commits, stops

from test_commit_modes import TESTER, WORKER, a_place, git, head, read
from test_commits_never import (NEVER, SILENT, code_written, commit, leg,
                                new_test, one_step, project_yml)
from test_red_order import a_flow

NL = chr(10)


@pytest.fixture
def place(tmp_path):
    where = a_place(tmp_path / "repo")
    project_yml(where, NEVER)
    a_flow(tmp_path, "build", TESTER + WORKER)
    return where


def put(place, name, text):
    (place / name).write_text(text, encoding="utf-8")


def entries(place):
    return git(place, "ls-files", "--stage")


def reviewed(place):
    """the operator's own staging before a run: a new file and a change."""
    put(place, "note.md", "read" + NL)
    put(place, "report.py", "reviewed = 1" + NL)
    git(place, "add", "note.md", "report.py")


def said_after(place, *args, held=None):
    held = held or commits.Unmoved(place)
    assert held.said("tester.md") == ""
    git(place, *args)
    return held.said("tester.md")


def test_a_file_a_step_staged_is_said_by_name(place):
    put(place, "new.py", "x = 1" + NL)
    said = said_after(place, "add", "new.py")
    assert said.startswith("the index changed by the time tester.md"
                           " finished: new.py is new in it")
    assert "commits: never in project.yml" in said
    assert "the runner undid nothing" in said


@pytest.mark.parametrize("args, names", [
    (["reset", "-q"], ["note.md", "report.py"]),
    (["reset", "-q", "--", "report.py"], ["report.py"]),
    (["rm", "-q", "--cached", "note.md"], ["note.md"]),
    (["stash", "-q"], ["note.md", "report.py"]),
    (["checkout", "-q", "HEAD", "--", "report.py"], ["report.py"]),
    (["update-index", "--chmod=+x", "note.md"], ["note.md"]),
    (["update-index", "--assume-unchanged", "note.md"], ["note.md"]),
    (["update-index", "--skip-worktree", "report.py"], ["report.py"])])
def test_what_the_operator_staged_and_a_step_changed_is_said(place, args,
                                                             names):
    reviewed(place)
    git(place, "config", "user.name", "t")
    git(place, "config", "user.email", "t@t")
    said = said_after(place, *args)
    for name in ("note.md", "report.py"):
        assert (name in said) == (name in names), said


def test_the_words_for_an_entry_taken_away_hold_the_way_back(place):
    reviewed(place)
    was = entries(place)
    said = said_after(place, "reset", "-q")
    assert "note.md is out of it, was 100644," in said
    assert "report.py holds something else, was 100644," in said
    assert "git update-index --add --cacheinfo <was>,<file>" in said
    for name in ("note.md", "report.py"):
        was_ = said.split(name + " ", 1)[1].split("was ", 1)[1][:47]
        git(place, "update-index", "--add", "--cacheinfo",
            was_ + "," + name)
    assert entries(place) == was


def test_an_intent_to_add_is_said_both_ways(place):
    put(place, "empty.py", "")
    assert "empty.py is new in it" in said_after(place, "add", "-N",
                                                 "empty.py")
    assert "empty.py" in said_after(place, "add", "empty.py"), \
        "an empty file really staged has the same blob"


def test_a_rename_names_both_files(place):
    said = said_after(place, "mv", "report.py", "renamed.py")
    assert "report.py is out of it" in said
    assert "renamed.py is new in it" in said


def test_new_file_times_alone_are_no_change(place):
    reviewed(place)
    held = commits.Unmoved(place)
    index = place / ".git" / "index"
    was = index.read_bytes()
    os.utime(place / "report.py", (1, 1))
    git(place, "status", "--porcelain")
    assert index.read_bytes() != was, "git did not refresh its index"
    assert held.said("tester.md") == ""


def test_a_file_staged_and_then_changed_is_said_once_it_is_staged(place):
    reviewed(place)
    held = commits.Unmoved(place)
    put(place, "report.py", "x = 3" + NL)
    assert held.said("tester.md") == ""
    git(place, "add", "report.py")
    assert "report.py holds something else" in held.said("tester.md")


def test_the_index_of_the_whole_repo_is_read_from_a_folder_under_it(place):
    put(place, "new.py", "x = 1" + NL)
    held = commits.Unmoved(place / "tests")
    git(place, "add", "new.py")
    assert "new.py is new in it" in held.said("tester.md")


def test_many_files_are_counted_past_the_first_few(place):
    for n in range(12):
        put(place, "f%02d.py" % n, str(n))
    said = said_after(place, "add", "-A")
    assert said.count(" is new in it") == commits.SHOWN
    assert "and 5 more" in said, said


def test_a_worktree_has_an_index_of_its_own(place, tmp_path):
    near = tmp_path / "near"
    git(place, "worktree", "add", "-q", "--detach", str(near))
    held = commits.Unmoved(near)
    put(place, "mine.py", "x = 1" + NL)
    git(place, "add", "mine.py")
    assert held.said("tester.md") == ""
    put(near, "its.py", "x = 1" + NL)
    git(near, "add", "its.py")
    assert "its.py" in held.said("tester.md")


def test_a_submodule_and_a_repo_under_the_place_are_read_too(place, tmp_path):
    a_place(tmp_path / "lib")
    git(place, "-c", "protocol.file.allow=always", "submodule", "add", "-q",
        str(tmp_path / "lib"), "libs/deep/lib")
    a_place(place / "own")
    held = commits.Unmoved(place)
    sub = place / "libs" / "deep" / "lib"
    put(sub, "in-sub.py", "x = 1" + NL)
    git(sub, "add", "in-sub.py")
    said = held.said("tester.md")
    assert "in the repo libs/deep/lib: the index changed" in said
    assert "in-sub.py is new in it" in said
    put(place / "own", "in-own.py", "x = 1" + NL)
    git(place / "own", "add", "in-own.py")
    assert "in the repo own: the index changed" in held.said("tester.md")
    git(sub, "reset", "-q")
    git(place / "own", "reset", "-q")
    assert held.said("tester.md") == ""


def test_a_submodule_moved_on_in_the_index_is_said(place, tmp_path):
    a_place(tmp_path / "lib")
    git(place, "-c", "protocol.file.allow=always", "submodule", "add", "-q",
        str(tmp_path / "lib"), "lib")
    commit(place / "lib")
    said = said_after(place, "add", "lib")
    assert "lib holds something else, was 160000," in said


def test_both_sides_of_a_conflict_left_in_the_index_are_said(place):
    put(place, "report.py", "x = 1" + NL)
    git(place, "stash", "-q")
    put(place, "report.py", "x = 2" + NL)
    commit(place)
    held = commits.Unmoved(place)
    subprocess.run(["git", "-C", str(place), "stash", "apply", "-q"],
                   capture_output=True)
    said = held.said("tester.md")
    assert said.count("report.py") == 1 and "holds something else" in said


def test_an_index_that_cannot_be_read_any_more_is_said(place):
    held = commits.Unmoved(place)
    (place / ".git" / "index").write_bytes(b"not an index at all")
    assert "the index could be read" in held.said("tester.md")


def test_a_commit_taken_back_that_leaves_its_files_staged_is_said(place):
    held = commits.Unmoved(place)
    new_test(place)
    commit(place)
    git(place, "reset", "-q", "--soft", "HEAD~1")
    said = held.said("tester.md")
    assert "tests/test_count.py is new in it" in said
    assert "HEAD" not in said


def test_a_step_that_stages_stops_the_run_and_nothing_is_undone(
        place, tmp_path, monkeypatch):
    reviewed(place)
    was, commit_ = entries(place), head(place)
    left = []

    def stages(where):
        out = new_test(where)
        git(where, "add", "tests/test_count.py")
        left.append(entries(where))
        return out

    code, sent, folder = leg(tmp_path, monkeypatch, place, {
        "tester.md": stages, "worker.md": code_written})
    why = read(folder / "why.md")
    assert code == stops.EXIT_STOP
    assert [s for s, _ in sent] == ["tester.md"]
    assert "cause      " + stops.GATE in why
    assert "tests/test_count.py is new in it" in why
    assert "note.md" not in why, "the operator's own staging is not the step's"
    assert "FAIL commits" in read(folder / "handoff.md")
    assert entries(place) == left[0] != was and head(place) == commit_
    code, sent, folder = leg(
        tmp_path, monkeypatch, place,
        {"tester.md": new_test, "worker.md": code_written},
        "--resume", folder.name)
    assert code == stops.EXIT_OK, read(folder / "why.md")
    assert entries(place) == left[0]


def test_the_operator_staging_in_the_middle_is_told_how_to_go_on(
        place, tmp_path, monkeypatch):
    def beside(where):
        reviewed(where)
        return new_test(where)

    code, _, folder = leg(tmp_path, monkeypatch, place, {
        "tester.md": beside})
    why = read(folder / "why.md")
    assert code == stops.EXIT_STOP
    assert "if it was the operator's, leave it as it is" in why
    assert "carry the run on" in why
    code, _, folder = leg(
        tmp_path, monkeypatch, place,
        {"tester.md": new_test, "worker.md": code_written},
        "--resume", folder.name)
    assert code == stops.EXIT_OK, read(folder / "why.md")


def test_a_whole_run_leaves_the_operators_index_as_it_was(
        place, tmp_path, monkeypatch):
    reviewed(place)
    put(place, "report.py", "x = 3" + NL)
    was = entries(place)
    code, _, folder = leg(tmp_path, monkeypatch, place, {
        "tester.md": new_test, "worker.md": code_written})
    assert code == stops.EXIT_OK, read(folder / "why.md")
    assert entries(place) == was


def test_agentwefts_own_status_does_not_take_the_index_s_lock(place):
    index = place / ".git" / "index"
    was = index.read_bytes()
    os.utime(place / "report.py", (1, 1))
    subprocess.run(owngit.argv("-C", str(place), "status", "--porcelain"),
                   env=owngit.env(), check=True, capture_output=True)
    assert index.read_bytes() == was


def test_every_step_is_told_to_stage_nothing(place, tmp_path, monkeypatch):
    _, sent, _ = leg(tmp_path, monkeypatch, place, {
        "tester.md": new_test, "worker.md": code_written})
    assert len(sent) == 2
    for _, prompt in sent:
        assert "never run `git add`" in prompt
        assert "changes the index" in prompt


def test_with_no_word_on_commits_a_step_may_stage(place, tmp_path,
                                                  monkeypatch):
    project_yml(place, SILENT)

    def stages(where):
        out = new_test(where)
        git(where, "add", "tests/test_count.py")
        return out

    code, sent, _ = leg(tmp_path, monkeypatch, place, {
        "tester.md": stages, "worker.md": code_written})
    assert code == stops.EXIT_OK
    assert all("git add" not in p for _, p in sent)


def test_one_step_that_stages_is_said(place, tmp_path, monkeypatch, capsys):
    def stages(where):
        put(where, "new.py", "x = 1" + NL)
        git(where, "add", "new.py")
        return "done"

    assert one_step(tmp_path, monkeypatch, place, stages) == stops.EXIT_STOP
    assert "new.py is new in it" in capsys.readouterr().err
