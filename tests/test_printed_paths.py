"""every command agentweft prints for a person to paste, with a path in it that
holds a backslash, a space and an apostrophe: bash reads the path as one word
and whole. Git Bash eats a backslash outside quotes, and an apostrophe opens
a quote it never closes."""
import shlex
import sys
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace

import pytest

sys.path.insert(0, ".")
from agentweft.clients.claude_code import doctor as client_doctor
from agentweft.mcp import projectfile
from agentweft.runner import (ending, init, patch, summary, tickets, typed,
                              worktrees)

PLACE = "C:\\work\\o'neil dir\\place"
WHOLE = PLACE.replace("\\", "/")
RUN = "f-2026-12-30-1"


def carry_on(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", ["agentweft", "f", "--flows", PLACE])
    return ending.resume_command("f", RUN, {"max_calls": 3})


def take_up(monkeypatch, tmp_path):
    return tickets.command("F-0001", "f", [("--flows", PLACE),
                                           ("--workdir", PLACE)])


def patch_in(monkeypatch, tmp_path):
    return patch.way_in(PureWindowsPath(PLACE))


def checkout(monkeypatch, tmp_path):
    # the branch takes the folder's name, which a posix Path reads as all of it
    monkeypatch.setattr(worktrees, "Path", PureWindowsPath)
    [line] = [l for l in worktrees.lines({"path": PLACE, "base": "a" * 40})
              if "switch -c" in l]
    return line


def checkout_left(monkeypatch, tmp_path):
    [line] = [l for l in worktrees.lines({"path": PLACE, "base": "a" * 40},
                                         "b") if "git -C" in l]
    return line.split("commit: ", 1)[1]


def refused_start(monkeypatch, tmp_path):
    said = projectfile.refusal(SimpleNamespace(path=PLACE), PLACE, "f", "why")
    return said.split("terminal: ", 1)[1]


def next_step(monkeypatch, tmp_path):
    monkeypatch.setattr(init, "found", lambda folder, flow: PLACE)
    return init.quick_start()[0].split("$0: ", 1)[1]


def start_client(monkeypatch, tmp_path):
    root = tmp_path / "o'neil dir" / "place"
    (root / "agentweft" / "integrations").mkdir(parents=True)
    monkeypatch.setattr(init, "__file__", str(
        root / "agentweft" / "runner" / "init.py"))
    return init.placed("claude --plugin-dir <clone>/agentweft/integrations")


def forget_older(monkeypatch, tmp_path):
    monkeypatch.setattr(client_doctor, "config_home", lambda: Path(PLACE))
    return "rm " + client_doctor.older_file()[1]


def own_program(monkeypatch, tmp_path):
    scripts = tmp_path / "o'neil dir" / "place"
    scripts.mkdir(parents=True)
    (scripts / "agentweft.exe").write_text("", encoding="utf-8")
    return typed.program(scripts) + " doctor"


@pytest.mark.parametrize("printed", [
    carry_on, take_up, patch_in, checkout, checkout_left, refused_start,
    next_step, start_client, forget_older, own_program],
    ids=lambda f: f.__name__)
def test_a_path_in_a_printed_command_is_one_word_in_bash(
        printed, monkeypatch, tmp_path):
    line = printed(monkeypatch, tmp_path)
    words = shlex.split(line.replace("<", "").replace(">", ""))
    named = [w for w in words if "o'neil dir/place" in w]
    assert named, line
    assert all(w.startswith((WHOLE, tmp_path.as_posix())) for w in named), line
    assert not [w for w in words if "\\" in w], line


def test_a_plain_path_is_printed_with_no_quotes(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["agentweft", "f", "--flows", "examples"])
    assert ending.resume_command("f", RUN) == \
        "agentweft f --resume " + RUN + " --flows examples"


@pytest.mark.parametrize("nt", [True, False])
@pytest.mark.parametrize("test", ["o'neil dir/test_a.py::test_x",
                                  "o'neil/test_a.py::test_x",
                                  "t.py::test_x[a\\b]", "t.py::test_x"])
def test_a_test_named_in_the_fix_by_hand_is_one_word_in_bash(nt, test):
    line = summary.shown("python -m pytest -q {test}", test, nt=nt)
    assert shlex.split(line) == ["python", "-m", "pytest", "-q", test]


def test_what_a_shell_reads_inside_double_quotes_goes_in_single_ones():
    for name in ("a$b", "a`b", "a!b"):
        assert typed.quoted("C:\\" + name) == "'C:/" + name + "'"


@pytest.mark.parametrize("odd", ["o'neil/$x", "o'neil/`x`", "o'neil/x!",
                                 "o'neil/\u201cx\u201d", "\u2019s/$x"])
def test_a_path_no_one_pair_of_quotes_carries_says_so_in_every_command(
        odd, monkeypatch, tmp_path):
    path = "C:\\" + odd.replace("/", "\\")
    told = "<C:/" + odd + ", quoted by hand>"
    assert typed.quoted(path) == told
    monkeypatch.setattr(sys, "argv", ["agentweft", "f", "--flows", path])
    assert ending.resume_command("f", RUN).endswith(" --flows " + told)
    assert told in tickets.command("F-0001", "f", [("--workdir", path)])
    assert patch.way_in(PureWindowsPath(path)).endswith(" apply " + told)
    assert told in "".join(worktrees.lines({"path": path, "base": "a" * 40}))
    assert told in projectfile.refusal(SimpleNamespace(path=path), path, "f",
                                       "why")


@pytest.mark.skipif(sys.platform == "win32", reason="there it parts folders")
def test_a_backslash_in_a_name_is_kept_where_it_is_one():
    assert typed.quoted("/srv/a\\b") == "'/srv/a\\b'"
