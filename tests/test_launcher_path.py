"""the launcher reads only the full folders on PATH: an empty, `.` or other
relative entry names a folder by the current one, and the program is then
started in the place, where a step can write a file of its name."""
import json
import os

import pytest

from agentweft import providers
from agentweft.providers import launcher

WINDOWS = os.name == "nt"
DRIVE = "X" + ":"


def executable(folder, name="claude"):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (name + (".exe" if WINDOWS else ""))
    path.write_bytes(b"")
    if not WINDOWS:
        path.chmod(0o755)
    return path


@pytest.mark.parametrize("entry", [".", "bin", os.path.join(".", "bin"),
                                   os.curdir + os.sep])
def test_a_relative_path_entry_is_passed_over(tmp_path, monkeypatch, entry):
    executable(tmp_path / "bin")
    executable(tmp_path)
    full = executable(tmp_path / "full")
    monkeypatch.chdir(tmp_path)
    found = launcher.on_path("claude", os.pathsep.join(
        [entry, str(tmp_path / "full")]))
    assert found == str(full)


def test_a_path_of_only_relative_entries_finds_nothing(tmp_path,
                                                        monkeypatch):
    executable(tmp_path / "bin")
    executable(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert launcher.on_path("claude", os.pathsep.join([".", "bin"])) is None


@pytest.mark.parametrize("folder, windows, full", [
    (DRIVE + "\\tools", True, True),
    (DRIVE + "/tools", True, True),
    (DRIVE + "tools", True, False),
    (DRIVE, True, False),
    ("\\tools", True, False),
    ("/tools", True, False),
    ("\\\\server\\share\\tools", True, True),
    ("//server/share/tools", True, True),
    ("\\\\?\\" + DRIVE + "\\tools", True, True),
    (DRIVE + "\\" + chr(0xfc) + "bung " + chr(0x5de5) + "\\bin", True, True),
    ("", True, False),
    ("/usr/bin", False, True),
    ("/" + chr(0xfc) + "bung", False, True),
    ("usr/bin", False, False),
    ("", False, False),
])
def test_a_path_entry_is_full_only_as_its_platform_spells_one(
        folder, windows, full):
    assert launcher.full_folder(folder, windows) is full


def test_a_full_folder_with_a_name_outside_ascii_is_searched(tmp_path,
                                                            monkeypatch):
    folder = tmp_path / (chr(0xfc) + "bung " + chr(0x5de5))
    found = executable(folder)
    monkeypatch.chdir(tmp_path)
    assert launcher.on_path("claude", str(folder)) == str(found)


def answer():
    return (0, json.dumps({"result": "done", "is_error": False,
                           "num_turns": 1, "usage": {"output_tokens": 1}}
                          ).encode("utf-8"), b"")


def test_a_program_in_the_place_is_not_started_through_a_dot_on_path(
        tmp_path, monkeypatch, fake_cli):
    place = tmp_path / "place"
    executable(place)
    full = executable(tmp_path / "full")
    monkeypatch.setattr(launcher, "search", launcher.on_path)
    monkeypatch.setenv("PATH", os.pathsep.join([".", str(tmp_path / "full")]))
    monkeypatch.chdir(place)
    cli = fake_cli(answer())
    p = providers.build({"provider": "cli", "command": "claude"},
                        where=place)
    assert p.ask("go", timeout=5)
    assert cli.calls[0]["argv"][0] == str(full.resolve())


@pytest.mark.skipif(WINDOWS or (hasattr(os, "geteuid") and os.geteuid() == 0),
                    reason="needs a folder whose exec bit keeps its user out,"
                           " which Windows and root do not honour")
def test_a_path_folder_that_cannot_be_entered_is_passed_over(tmp_path):
    closed = tmp_path / "closed"
    executable(closed)
    full = executable(tmp_path / "full")
    closed.chmod(0)
    try:
        found = launcher.on_path("claude", os.pathsep.join(
            [str(closed), str(tmp_path / "full")]))
    finally:
        closed.chmod(0o755)
    assert found == str(full)
