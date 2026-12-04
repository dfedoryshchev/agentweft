"""a step's shell may not throw away or hide work in the place's tree: `git
stash`, `git restore`, `git reset` and `git checkout --` there are refused,
naming the edit tool; reading git, and git pointed at a folder outside the
place, pass."""
import sys

import pytest

sys.path.insert(0, ".")
from test_shellwrite import bash, check


@pytest.mark.parametrize("command", [
    "git stash",
    "git stash push -m keep",
    "git stash -u",
    "git restore calc.py",
    "git restore --staged .",
    "git reset",
    "git reset --hard HEAD",
    "git reset --soft HEAD~1",
    "git checkout -- calc.py",
    "git checkout HEAD -- calc.py",
    "git -C . reset --hard",
    "git -c core.pager=cat stash",
    "git --no-pager reset --hard",
    "GIT_TRACE=1 git reset --hard",
    "cd sub && git stash",
    "pytest -q; git checkout -- .",
    "echo $(git reset --hard)",
    "\"git\" reset --hard",
    "git.exe stash",
    "\"C:/Program Files/Git/bin/git.exe\" restore x",
])
def test_git_that_throws_away_work_in_the_place_is_refused(command, tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    code, said = check().decide(["--place", str(place)],
                                bash(command, cwd=place))
    assert code == 2, command
    assert said.startswith("refused: `")
    assert "edit tool" in said


@pytest.mark.parametrize("command", [
    "git status",
    "git diff",
    "git log --oneline -3",
    "git stash list",
    "git stash show -p",
    "git checkout -b topic",
    "git show HEAD:calc.py",
    "echo git reset --hard",
    "grep -r 'git stash' docs",
])
def test_git_that_reads_or_only_names_the_verbs_passes(command, tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    code, said = check().decide(["--place", str(place)],
                                bash(command, cwd=place))
    assert (code, said) == (0, ""), command


def test_git_pointed_at_a_folder_outside_the_place_passes(tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    other = tmp_path / "scratch-clone"
    other.mkdir()
    code, said = check().decide(["--place", str(place)], bash(
        "git -C " + other.as_posix() + " reset --hard", cwd=place))
    assert (code, said) == (0, "")


def test_with_no_place_named_every_such_git_is_refused(tmp_path):
    code, _ = check().decide([], bash("git -C /elsewhere reset --hard",
                                      cwd=tmp_path))
    assert code == 2


@pytest.mark.parametrize("command", [
    "bash -c 'git reset --hard'",
    "bash -lc \"git stash\"",
    "bash <<'EOF'\ngit reset --hard\nEOF",
    "sh -c 'git checkout sub/calc.py'",
])
def test_git_handed_to_a_shell_by_c_or_a_heredoc_is_read(command, tmp_path):
    place = tmp_path / "place"
    (place / "sub").mkdir(parents=True)
    (place / "sub" / "calc.py").write_text("x = 1\n", encoding="utf-8")
    code, said = check().decide(["--place", str(place)],
                                bash(command, cwd=place))
    assert code == 2, command
    assert "edit tool" in said


@pytest.mark.parametrize("command", [
    "git checkout .",
    "git checkout calc.py",
    "git checkout HEAD calc.py",
    "git checkout -f",
    "git checkout --force topic",
    "git checkout -p",
    "git switch --discard-changes main",
    "git switch -f main",
    "git clean -fd",
    "git clean -fdx",
    "git clean -f -- build",
])
def test_the_same_act_spelt_without_checkout_dashes_is_refused(command,
                                                               tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    (place / "calc.py").write_text("x = 1\n", encoding="utf-8")
    code, said = check().decide(["--place", str(place)],
                                bash(command, cwd=place))
    assert code == 2, command
    assert "edit tool" in said


@pytest.mark.parametrize("command", [
    "git checkout topic",
    "git checkout -B topic",
    "git switch main",
    "git switch -c topic",
    "git clean -n",
    "git clean -nd",
    "git clean --dry-run -d",
    "git reset --help",
    "git stash --help",
    "git checkout -h",
    "git stash create",
])
def test_a_branch_switch_a_dry_run_and_help_still_pass(command, tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    (place / "calc.py").write_text("x = 1\n", encoding="utf-8")
    code, said = check().decide(["--place", str(place)],
                                bash(command, cwd=place))
    assert (code, said) == (0, ""), command


@pytest.mark.parametrize("command", [
    "git -c alias.u=reset u --hard",
    "git -c 'alias.u=!git reset --hard' u",
    "git -C {other} --work-tree {place} stash",
    "git --work-tree={place} --git-dir={place}/.git -C {other} reset --hard",
    "git -C {other} --git-dir {place}/.git reset --hard",
    "GIT_WORK_TREE={place} GIT_DIR={place}/.git git -C {other} reset --hard",
    "nice git reset --hard",
    "nice -n 5 git stash",
    "timeout 30 git reset --hard",
    "echo calc.py | xargs git checkout",
    "find . -name '*.py' -exec git checkout {{}} ';'",
])
def test_aliases_work_trees_and_launchers_are_read(command, tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    (place / "calc.py").write_text("x = 1\n", encoding="utf-8")
    other = tmp_path / "other"
    other.mkdir()
    command = command.format(place=place.as_posix(), other=other.as_posix())
    code, said = check().decide(["--place", str(place)],
                                bash(command, cwd=place))
    assert code == 2, command


def test_a_work_tree_outside_the_place_passes(tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    code, said = check().decide(["--place", str(place)], bash(
        "git --work-tree " + other.as_posix() + " reset --hard", cwd=place))
    assert (code, said) == (0, "")


def test_powershell_start_process_git_is_read(tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    code, _ = check().decide(["--place", str(place)], bash(
        "Start-Process git -ArgumentList 'reset','--hard' -Wait",
        tool="PowerShell", cwd=place))
    assert code == 2


def test_an_unreadable_command_is_refused(tmp_path):
    code, said = check().decide([], bash("git reset 'unclosed", cwd=tmp_path))
    assert code == 2
    assert said.startswith("refused: the shell-write check could not read")
