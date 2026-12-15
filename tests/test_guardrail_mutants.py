"""what the guardrails exist to stop, in shapes the rest of the suite never
tried: each case let a wrong tree through once one token of the guardrail
was changed, and no other test failed."""
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import fence

from test_fence import a_repo
from test_shellwrite import bash, check, run_folder


def git(place, *args):
    subprocess.run(["git", "-C", str(place), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


def a_place(tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    (place / "calc.py").write_text("x = 1\n", encoding="utf-8")
    return place


def writes_a_file(place, command):
    code, said = check().decide([], bash(command, cwd=place))
    return code == 2 and "Write" in said


def test_an_env_change_is_caught_when_another_file_was_gone_at_the_start(
        tmp_path, monkeypatch):
    place = a_repo(tmp_path / "p")
    read = fence._stat

    def gone(p):
        if p.name == "wip.md":
            raise FileNotFoundError(str(p))
        return read(p)

    monkeypatch.setattr(fence, "_stat", gone)
    f = fence.Fence(place)
    monkeypatch.setattr(fence, "_stat", read)
    (place / ".env").write_text("TOKEN=two\n", encoding="utf-8")
    assert f.crossed() == [(".env", "changed")]


def test_an_untracked_file_listed_after_a_staged_rename_is_still_fenced(
        tmp_path):
    place = tmp_path / "p"
    place.mkdir()
    git(place, "init", "-q")
    # an old name whose first two letters are a rename's and a copy's code
    (place / "CR.txt").write_text("kept\n", encoding="utf-8")
    git(place, "add", "CR.txt")
    git(place, "commit", "-q", "-m", "one")
    git(place, "mv", "CR.txt", "moved.txt")
    (place / "notes.md").write_text("mine\n", encoding="utf-8")
    f = fence.Fence(place)
    (place / "notes.md").write_text("theirs\n", encoding="utf-8")
    assert f.crossed() == [("notes.md", "changed")]


def test_a_climb_through_a_link_in_the_runs_tmp_is_refused(tmp_path,
                                                           monkeypatch):
    denials, scratch = run_folder(tmp_path, monkeypatch)
    place = a_place(tmp_path)
    (place / "src").mkdir()
    scratch.mkdir()
    try:
        (scratch / "src").symlink_to(place / "src", target_is_directory=True)
    except OSError:
        pytest.skip("no symlinks here")
    # the shell takes `..` after the link, so this lands on place/calc.py
    command = "echo x > " + scratch.as_posix() + "/src/../calc.py"
    assert check().decide([str(denials)], bash(command, cwd=place))[0] == 2


def test_dd_writing_a_file_of_the_place_is_refused(tmp_path):
    assert writes_a_file(a_place(tmp_path),
                         "dd if=/dev/zero of=calc.py bs=1 count=1")


def test_truncate_of_a_file_of_the_place_is_refused(tmp_path):
    assert writes_a_file(a_place(tmp_path), "truncate -s 0 calc.py")


def test_sed_in_place_spelt_in_full_is_refused(tmp_path):
    assert writes_a_file(a_place(tmp_path),
                         "sed --in-place 's/1/2/' calc.py")


def test_a_write_after_a_tab_stripped_heredoc_is_refused(tmp_path):
    assert writes_a_file(a_place(tmp_path),
                         "cat <<-EOF\n\tx\n\tEOF\necho x > out.txt")


def test_a_write_in_backquotes_inside_double_quotes_is_refused(tmp_path):
    assert writes_a_file(a_place(tmp_path), 'echo "`echo x > out.txt`"')


def test_both_streams_redirected_into_a_file_are_refused(tmp_path):
    assert writes_a_file(a_place(tmp_path), "python calc.py >& out.log")


def test_git_reset_with_the_git_dir_set_in_the_env_is_refused(tmp_path):
    place = a_place(tmp_path)
    code, said = check().decide(["--place", str(place)],
                                bash("GIT_DIR=place/.git git reset --hard",
                                     cwd=tmp_path))
    assert code == 2 and "edit tool" in said
