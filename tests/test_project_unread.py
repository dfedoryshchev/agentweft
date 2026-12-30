"""a project file that is there and cannot be read refuses the run by its name.

read as no file, all it says would fall away without a word: `commits: never`,
the declared suite and the fence.
"""
import os
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.orchestrate import project
from agentweft.runner import manifest

from test_commit_modes import TESTER, WORKER, a_place
from test_commits_never import code_written, leg, new_test, project_yml
from test_red_order import a_flow

NL = chr(10)
NEVER = "project: {name: web}" + NL + "commits: never" + NL
ACTS = {"tester.md": new_test, "worker.md": code_written}
STOPS = {"tester.md": lambda w: ""}


@pytest.fixture
def place(tmp_path):
    where = a_place(tmp_path / "repo")
    a_flow(tmp_path, "build", TESTER + WORKER)
    return where


@pytest.fixture
def refused(monkeypatch):
    """-> refuse(path, times): `path` is refused its first `times` reads."""
    opened = manifest.opened_shared

    def refuse(path, times=None):
        left = [10 ** 6 if times is None else times]
        # one let go is read by the count of its tries, never by the clock
        monkeypatch.setattr(manifest, "READ_WAIT", 0.1 if times is None
                            else 60)

        def shared(asked):
            if os.path.abspath(str(asked)) == os.path.abspath(str(path)):
                left[0] -= 1
                if left[0] >= 0:
                    raise PermissionError(13, "in use", str(asked))
            return opened(asked)
        monkeypatch.setattr(manifest, "opened_shared", shared)
    return refuse


def test_the_places_own_refuses_the_run_before_any_step(
        place, tmp_path, monkeypatch, capsys, refused):
    project_yml(place, NEVER)
    refused(project.path(place))
    code, sent, _ = leg(tmp_path, monkeypatch, place, ACTS)
    assert code == 1 and sent == []
    assert "project.yml: " + str(project.path(place)) \
        + " cannot be read: in use" in capsys.readouterr().out


def test_it_is_refused_before_the_gates_python_is_looked_for(
        place, tmp_path, monkeypatch, capsys, refused):
    from agentweft.runner import begin

    monkeypatch.setattr(begin, "gate_pythons",
                        lambda fm, runs: ("cannot start pytest", []))
    project_yml(place, NEVER)
    refused(project.path(place))
    leg(tmp_path, monkeypatch, place, ACTS)
    out = capsys.readouterr().out
    assert "cannot be read: in use" in out and "cannot start" not in out


def test_a_named_file_is_refused_by_its_path(place, tmp_path, monkeypatch,
                                             capsys, refused):
    field = tmp_path / "web.yml"
    field.write_text(NEVER, encoding="utf-8")
    refused(field)
    code, sent, _ = leg(tmp_path, monkeypatch, place, ACTS, "--project",
                        str(field))
    assert code == 1 and sent == []
    assert "--project: " + str(field) + " cannot be read: in use" in \
        capsys.readouterr().out


@pytest.mark.parametrize("named", [False, True])
def test_a_resume_is_refused_when_the_copy_the_run_held_cannot_be_read(
        place, tmp_path, monkeypatch, capsys, refused, named):
    field = tmp_path / "web.yml"
    field.write_text(NEVER, encoding="utf-8")
    if not named:
        project_yml(place, NEVER)
    _, _, first = leg(tmp_path, monkeypatch, place, STOPS,
                      *(["--project", str(field)] if named else []))
    capsys.readouterr()
    refused(first / project.KEPT)
    code, sent, _ = leg(tmp_path, monkeypatch, place, ACTS, "--resume",
                        first.name)
    out = capsys.readouterr().out
    assert code == 1 and sent == []
    assert project.KEPT + " cannot be read: in use" in out
    assert "is gone" not in out


def test_one_let_go_within_the_wait_starts_the_run(place, tmp_path,
                                                   monkeypatch, refused):
    project_yml(place, NEVER)
    refused(project.path(place), times=2)
    code, sent, folder = leg(tmp_path, monkeypatch, place, ACTS)
    assert code == 0 and len(sent) == 2
    assert (folder / project.KEPT).read_text(encoding="utf-8") == NEVER


def test_a_run_reads_the_places_own_once(place, tmp_path, monkeypatch):
    """a second read could be refused where the first was not, and the checks
    before the first step would then judge another flow than the run's."""
    opened, seen = manifest.opened_shared, []
    project_yml(place, NEVER)

    def shared(path):
        if str(path) == str(project.path(place)):
            seen.append(path)
        return opened(path)

    monkeypatch.setattr(manifest, "opened_shared", shared)
    leg(tmp_path, monkeypatch, place, ACTS)
    assert len(seen) == 1


def test_a_checkout_of_the_runs_own_is_read_for_its_own_file(
        place, tmp_path, monkeypatch, capsys):
    from test_commit_modes import git

    project_yml(place, NEVER)
    git(place, "add", "-A")
    git(place, "commit", "-q", "-m", "project file")
    project_yml(place, "project: {name: edited}" + NL)
    code, sent, folder = leg(tmp_path, monkeypatch, place, STOPS, "--worktree")
    assert (folder / project.KEPT).read_text(encoding="utf-8") == NEVER


def test_no_file_and_no_folder_for_one_stay_none(tmp_path):
    assert project.hold(tmp_path).text is None
    assert project.kept(tmp_path).text is None
    (tmp_path / "orchestrate").write_text("a file", encoding="utf-8")
    assert project.hold(tmp_path).text is None


def test_a_folder_by_that_name_is_no_missing_file(tmp_path):
    project.path(tmp_path).mkdir(parents=True)
    with pytest.raises(project.Unreadable, match="cannot be read"):
        project.hold(tmp_path)


def test_a_link_that_leads_nowhere_is_no_missing_file(tmp_path):
    where = project.path(tmp_path)
    where.parent.mkdir()
    try:
        where.symlink_to(tmp_path / "gone.yml")
    except OSError:
        pytest.skip("no links here")
    with pytest.raises(project.Unreadable, match="cannot be read"):
        project.hold(tmp_path)


def test_a_kept_copy_that_is_not_utf8_is_said_so(tmp_path):
    (tmp_path / project.KEPT).write_bytes(b"\xff\xfe")
    with pytest.raises(project.Unreadable, match="not utf-8 text"):
        project.kept(tmp_path)


@pytest.mark.skipif(os.name != "nt", reason="the refusal is windows' own")
def test_one_another_handle_holds_is_named(tmp_path, monkeypatch):
    from ctypes import wintypes

    monkeypatch.setattr(manifest, "READ_WAIT", 0.1)
    where = project.path(tmp_path)
    where.parent.mkdir()
    where.write_text(NEVER, encoding="utf-8")
    k = manifest.kernel32()
    held = k.CreateFileW(str(where), 0x80000000, 0, None, 3, 0x80, None)
    assert held != wintypes.HANDLE(-1).value
    try:
        with pytest.raises(project.Unreadable) as own:
            project.hold(tmp_path)
        with pytest.raises(ValueError) as named:
            project.hold(file=where)
    finally:
        k.CloseHandle(held)
    for e in (own, named):
        assert str(where) + " cannot be read: " in str(e.value)
