"""the shell-write hook looks at the paths a command names, a share among them:
what it answers for the place by each name windows has for it. every look is
answered here, so no disk and no host is asked."""
import glob
import json
import ntpath
import os
import sys
import time

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import shellwrite

pytestmark = pytest.mark.skipif(os.name != "nt",
                                reason="only windows names a disk so")
SHARE = "//host.invalid/s/repo"
# what windows resolves each of these to; a share's own path comes back as is
LEADS = [("\\\\.\\D:\\", "D:\\"), ("\\\\.\\HarddiskVolume9\\", "D:\\"),
         ("\\\\.\\Volume{9-9}\\", "D:\\"),
         ("\\\\.\\GLOBALROOT\\Device\\HarddiskVolume9\\", "D:\\"),
         ("Z:\\", "\\\\host.invalid\\s\\")]


@pytest.fixture(autouse=True)
def answered(monkeypatch):
    def real(p, **how):
        whole = ntpath.normpath(os.fspath(p))
        for name, disk in LEADS:
            if whole.lower().startswith(name.lower()):
                return disk + whole[len(name):]
        return whole[:2] + whole[2:].replace("\\\\", "\\")

    def there(p):
        whole = real(p).lower()
        return "\\d\\repo" not in whole and whole.endswith(
            ("\\repo", "\\repo\\a.py"))

    monkeypatch.setattr(os.path, "realpath", real)
    monkeypatch.setattr(os.path, "lexists", there)
    monkeypatch.setattr(os.path, "isfile", there)
    monkeypatch.setattr(os.path, "isdir", lambda p: False)
    monkeypatch.setattr(glob, "glob", lambda p: [p.replace("*.py", "a.py")])
    monkeypatch.setattr(shellwrite, "tracked_of", lambda top, rels: set(rels))


CASES = [
    # (the place, the folder the call runs in, the command, the exit code)
    ("D:/repo", "D:/repo", "git -C D:/repo stash", 2),
    ("D:/repo", "D:/repo", "git -C 'd:\\repo' reset --hard", 2),
    ("D:/repo", "D:/repo", "git checkout a.py", 2),
    ("D:/repo", "D:/repo", "git checkout main", 0),
    ("D:/repo", "D:/repo", "git -C D:/other stash", 0),
    ("D:/repo", "D:/repo", "git -C //./D:/repo stash", 2),
    ("D:/repo", "D:/repo", "git -C //./Volume{9-9}/repo stash", 2),
    ("D:/repo", "D:/repo", "git -C //./HarddiskVolume9/repo clean -fd", 2),
    ("D:/repo", "C:/", "git -C //./HarddiskVolume9/repo checkout a.py", 2),
    ("D:/repo", "D:/repo", "git checkout //./HarddiskVolume9/repo/a.py", 2),
    ("D:/repo", "D:/repo",
     "git -C //./GLOBALROOT/Device/HarddiskVolume9/repo checkout -- a.py", 2),
    ("D:/repo", "D:/repo",
     "GIT_WORK_TREE=//./Volume{9-9}/repo git checkout a.py", 2),
    ("D:/repo", "D:/repo",
     "bash -c \"git -C //./Volume{9-9}/repo restore a.py\"", 2),
    ("D:/repo", "D:/repo", "git checkout //localhost/D$/repo/a.py", 2),
    ("D:/repo", "D:/repo", "git checkout //127.0.0.1/D$/repo/a.py", 2),
    ("D:/repo", "D:/repo", "cd //localhost/D$/repo && git checkout .", 2),
    ("D:/repo", "D:/repo", "git -C //localhost/D$/repo stash", 0),
    ("D:/repo", "D:/repo", "git -C /d/other stash", 0),
    ("D:/repo", "D:/repo", "git -C /mnt/d/other reset --hard", 0),
    ("D:/repo", "D:/repo", "git -C //?/D:/other stash", 0),
    ("D:/repo", "D:/repo", "git -C /d/repo status", 0),
    ("D:/repo", "D:/repo", "git -C /d/repo checkout main", 0),
    ("D:/repo", "D:/repo", "git -C /d stash", 0),
    ("D:/repo", "D:/repo", "git -C /d -C repo stash", 2),
    ("D:/repo", "C:/", "git -C ~/repo stash", 2),
    (None, "D:/repo", "git -C /d/repo checkout a.py", 2),
    ("D:/d/repo", "D:/d/repo", "git -C /d/repo stash", 2),
    ("D:/a/repo", "D:/a/repo", "git -C /a/repo stash", 2),
    ("D:/repo", "D:/repo", "cat D:/repo/*.py", 2),
    ("D:/repo", "D:/repo", "cat //host.invalid/s/*.py", 0),
    (None, "D:/repo", "git -C //localhost/D$/repo checkout a.py", 2),
    (None, "D:/repo", "git -C //localhost/D$/repo stash", 2),
    (None, "D:/repo", "git -C //./HarddiskVolume9/repo checkout a.py", 2),
    (SHARE, SHARE, "git -C //HOST.invalid/S/repo stash", 2),
    (SHARE, SHARE, "git -C //host.invalid//s/repo stash", 2),
    (SHARE, "C:/", "git -C z:/repo reset --hard", 2),
    (SHARE, SHARE, "git -C //other.invalid/s/repo stash", 0),
    (SHARE, SHARE, "cd $X && cat " + SHARE + "/*.py", 2),
    (SHARE, "C:/", "cat " + SHARE + "/*.py", 2),
    (SHARE, "C:/", "cd " + SHARE + " && cat *.py", 2),
    ("Z:/repo", "Z:/repo", "git -C " + SHARE + " stash", 2),
    ("Z:/repo", "Z:/", "cd $X && cat " + SHARE + "/*.py", 2)]


@pytest.mark.parametrize("place, cwd, command, code", CASES)
def test_the_hook_answers_for_the_place_by_any_name_of_it(
        place, cwd, command, code, monkeypatch):
    monkeypatch.setenv("USERPROFILE", "D:\\")
    args = [shellwrite.DENY_READS] + (
        [shellwrite.PLACE, place] if place else [])
    assert shellwrite.decide(args, json.dumps({
        "tool_name": "Bash", "cwd": cwd,
        "tool_input": {"command": command}}))[0] == code


@pytest.mark.parametrize("cwd", ["D:/repo", "C:/"])
@pytest.mark.parametrize("command", [
    "git -C '{}' stash", "git --work-tree='{}' reset --hard",
    "git --git-dir='{}/.git' clean -fd", "GIT_WORK_TREE='{}' git restore a.py",
    "GIT_DIR='{}/.git' git stash", "git -C '{}' checkout a.py",
    "git -C D:/repo checkout '{}/a.py'"])
@pytest.mark.parametrize("name", [
    "/d/repo", "/D/Repo/", "/./d/repo", "/d/../d/repo", "/cygdrive/d/repo",
    "/proc/cygdrive/d/repo", "/mnt/d/repo", "//?/D:/repo", "/??/D:/repo",
    "//?/Volume{9-9}/repo", "//?/UNC/../D:/repo", "\\\\?\\D:\\repo"])
def test_git_is_refused_in_the_place_by_each_spelling_of_it(
        name, command, cwd):
    assert shellwrite.undoes(command.format(name), cwd, ["D:/repo"])


@pytest.mark.parametrize("command, code", [
    ("git checkout '*.py'", 2), ("git checkout *.py", 2),
    ("git checkout main 'a?.py'", 2), ("git checkout [ab].py", 2),
    ("git checkout :/", 2), ("git checkout ':(top)a.py'", 2),
    ("git checkout ':/the words of a commit'", 2),
    ("git -C D:/other checkout '*.py'", 0),
    ("git checkout -b x", 0), ("git checkout feature/x", 0),
    ("git checkout v1.2", 0), ("git checkout HEAD~2", 0),
    ("git checkout HEAD^", 0), ("git checkout @{u}", 0),
    ("git checkout 1f3c9ab", 0), ("git checkout ${BRANCH##*/}", 0),
    ("git checkout $(git branch --list 'x*')", 0),
    ("git checkout \"$(git branch --list 'x*')\"", 0),
    ("git checkout `git branch --list x*`", 0),
    ("git checkout //?/D:/repo/gone.py", 0),
    ("git checkout $branches[0]", 0), ("git checkout $b[-1].Name", 0),
    ("git checkout $b[$i]", 0), ("git checkout $b?.Name", 0),
    ("git checkout $(git branch)[0]", 0),
    ("git checkout ${X:-${Y[0]}}", 0), ("git checkout $b[0]*", 2),
    ("git checkout '${X}*.py'", 2), ("git checkout \"$DIR/*.py\"", 2),
    ("git checkout $X[ab].py", 2), ("git checkout \"$(pwd)/*.py\"", 2),
    ("git --git-dir=D:/other/.git reset --hard", 2),
    ("git --git-dir D:/other/.git checkout .", 2),
    ("GIT_DIR=/d/other/.git git stash", 2),
    ("git -C /d/repo --git-dir=../other/.git clean -fd", 2),
    ("git -C D:/other --git-dir=.git reset --hard", 0),
    ("git --git-dir=D:/other/.git --work-tree=D:/other reset --hard", 0),
    ("git --git-dir=D:/other/.git log", 0)])
def test_a_checkout_of_a_pattern_and_a_git_folder_elsewhere_are_the_place_s(
        command, code):
    assert shellwrite.decide([shellwrite.PLACE, "D:/repo"], json.dumps({
        "tool_name": "Bash", "cwd": "D:/repo",
        "tool_input": {"command": command}}))[0] == code


@pytest.mark.parametrize("command, code", [
    ("git " + "-C ~ " * 4000 + "-C D:/repo stash", 2),
    ("git " + "-C ~x " * 3300 + "stash", 2),
    ("git -C D:/other " + "-C ~ " * 60 + "-C x " * 3900 + "stash", 0),
    ("git " + "-C ~ " * 60 + "checkout " + "x " * 9800, 0),
    ("git checkout '" + "${" * 60000 + "'", 0),
    ("git checkout '" + "$(" * 60000 + "'", 0)],
    ids=["home", "a user's home", "folders after home", "words", "braces",
         "brackets"])
def test_a_long_command_is_answered_before_the_hook_is_timed_out(command,
                                                                 code):
    start = time.process_time()
    assert shellwrite.decide([shellwrite.PLACE, "D:/repo"], json.dumps({
        "tool_name": "Bash", "cwd": "D:/repo",
        "tool_input": {"command": command}}))[0] == code
    assert time.process_time() - start < 1


def test_a_share_by_its_device_name_is_looked_at_once():
    name = "//?/UNC/host.invalid/s/repo"
    assert shellwrite.readings(["D:/repo"], name) == [name]


@pytest.mark.parametrize("path", [
    "D:/repo", "//./Volume{9-9}/repo", "//./HarddiskVolume9/repo",
    "/mnt/d/repo", "//?/D:/repo", "//?/Volume{9-9}/repo", "~/repo"])
def test_a_kept_file_is_held_by_any_name_of_it_with_no_place_handed(
        path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", "D:\\")
    assert shellwrite.decide(
        [shellwrite.KEEP, "D:/repo/decisions.md"], json.dumps({
            "tool_name": "Write", "cwd": "D:/repo",
            "tool_input": {"file_path": path + "/decisions.md"}}))[0] == 2
