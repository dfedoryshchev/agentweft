"""how a leg finds a bare program on the child's PATH, and what it starts it
as, held exactly: each case here kills a mutant the tree's own tests let
through."""
import os
import subprocess

import pytest

from agentweft.runner import tree

SHELL = pytest.mark.skipif(os.name == "nt", reason="the stand-in program is a"
                           " shell script, which windows does not start")


def program(folder, name="tool.exe" if os.name == "nt" else "tool"):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text("#!/bin/sh\necho ran\n", encoding="utf-8")
    path.chmod(0o755)
    return str(path)


def test_a_bare_program_is_the_first_full_folder_s_on_the_child_s_path(
        tmp_path):
    first = program(tmp_path / "a")
    program(tmp_path / "b")
    env = {"PATH": os.pathsep.join(["", ".", str(tmp_path / "a"),
                                    str(tmp_path / "b")])}
    assert tree.searched(["tool", "x", "y"], env) == [first, "x", "y"]


def test_a_path_on_the_child_s_path_only_as_a_relative_entry_is_not_found(
        tmp_path, monkeypatch):
    program(tmp_path)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(FileNotFoundError) as e:
        tree.searched(["tool"], {"PATH": os.pathsep.join(["", "."])})
    assert (e.value.errno, e.value.strerror, e.value.filename) == (
        2, "No such file or directory", "tool")


@pytest.mark.parametrize("argv", [["./tool", "x"], ["a/tool"]])
def test_a_program_named_by_a_path_is_left_as_it_is(argv):
    assert tree.searched(argv, {"PATH": "/nowhere"}) == argv


@SHELL
@pytest.mark.parametrize("keyword", sorted({tree.GROUP_KW, False}))
def test_a_bare_program_is_started_by_its_full_path(tmp_path, monkeypatch,
                                                    keyword):
    monkeypatch.setattr(tree, "GROUP_KW", keyword)
    path = program(tmp_path / "bin")
    env = dict(os.environ, PATH=str(tmp_path / "bin"))
    p = tree.started(["tool"], subprocess.Popen, env,
                     stdout=subprocess.PIPE)
    out, _ = p.communicate(timeout=30)
    assert out == b"ran\n"
    assert p.args[0] == path


def test_a_stand_in_for_popen_is_handed_argv_as_it_is():
    seen = []

    def start(argv, **kw):
        seen.append(argv)

    tree.started(["tool", "x"], start, {"PATH": ""})
    assert seen == [["tool", "x"]]


@SHELL
def test_a_leg_s_process_gets_the_environment_it_was_given(tmp_path):
    folder = tmp_path / "bin"
    folder.mkdir()
    path = folder / "tool"
    path.write_text("#!/bin/sh\nprintf %s \"$LANE_X_MARK\"\n",
                    encoding="utf-8")
    path.chmod(0o755)
    env = dict(os.environ, PATH=str(folder), LANE_X_MARK="given")
    p = tree.started(["tool"], subprocess.Popen, env, stdout=subprocess.PIPE)
    out, _ = p.communicate(timeout=30)
    assert out == b"given"
