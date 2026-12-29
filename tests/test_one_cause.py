"""a refusal or a reason a cite is not placed names the one cause that held.

a sentence that joins two causes with "or" tells its reader one of them is
false, and which one the program already knew: a file gone and a line past a
file's end, a line the run added and one no line as the run found it surely
is, a kept copy missing and the place's file missing, a DEPARTS line naming
no question and one naming several.
"""
import sys
import types

import pytest

sys.path.insert(0, ".")
from agentweft.runner import asking, ruling

NL = chr(10)
START = "def add(a, b):" + NL + "    return a - b" + NL


def a_run(tmp_path, monkeypatch, rel, start, now):
    if now is not None:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(now, encoding="utf-8")
    real = ruling.as_found

    def found(workdir, path, begun=None):
        return start if begun and path == rel else real(workdir, path, None)

    monkeypatch.setattr(ruling, "as_found", found)
    return types.SimpleNamespace(workdir=tmp_path, start="the start commit")


@pytest.mark.parametrize("now, n, why", [
    (None, 2, asking.GONE),
    (START, 9, asking.PAST_NOW),
    ("def add(a, b):" + NL + "    x = 1" + NL + "    return a - b" + NL, 2,
     asking.ADDED_HERE),
    ("def add(a, b):" + NL + "    print('caf" + chr(233) + "')" + NL
     + "    raise SystemExit(3)" + NL, 2, asking.NOT_SURE),
], ids=["the file is gone", "past the file's end", "a line the run added",
        "a block no line of which surely is the one"])
def test_a_cite_not_placed_says_the_one_reason(tmp_path, monkeypatch, now, n,
                                               why):
    run = a_run(tmp_path, monkeypatch, "pkg/calc.py", START, now)
    assert asking.place_cite(run, "pkg/calc.py", n) == (None, why)


def test_no_reason_a_cite_is_not_placed_joins_two_with_or():
    for why in (asking.GONE, asking.PAST_NOW, asking.ADDED_HERE,
                asking.NOT_SURE, asking.NOT_AT_START):
        assert " or " not in why, why


def kept_place(tmp_path):
    folder, place = tmp_path / "run", tmp_path / "place"
    place.mkdir()
    (place / "calc.py").write_text("now" + NL, encoding="utf-8")
    asking.keep(folder, "calc.py", b"before" + NL.encode(), b"now\n")
    return folder, place


def test_a_kept_copy_gone_is_said_as_the_copy(tmp_path, capsys):
    folder, place = kept_place(tmp_path)
    (folder / asking.KEPT / "calc.py").unlink()
    assert asking.restore_kept(folder, place) == []
    said = capsys.readouterr().out
    assert "the copy the check kept is not there" in said, said
    assert " or the file" not in said


def test_the_place_s_file_gone_is_said_as_the_file(tmp_path, capsys):
    folder, place = kept_place(tmp_path)
    (place / "calc.py").unlink()
    assert asking.restore_kept(folder, place) == []
    said = capsys.readouterr().out
    assert "calc.py is not in the place" in said, said
    assert "the copy or" not in said


def locked(monkeypatch, name):
    import pathlib

    from agentweft.runner import manifest

    def refusing(real):
        def read(path, *a, **k):
            if pathlib.Path(path).name == name:
                raise PermissionError(13, "locked")
            return real(path, *a, **k)
        return read

    for owner, how in ((manifest, "opened_shared"),
                       (pathlib.Path, "read_text"),
                       (pathlib.Path, "read_bytes")):
        monkeypatch.setattr(owner, how, refusing(getattr(owner, how)))
    monkeypatch.setattr(manifest, "READ_WAIT", 0.05)


def test_a_read_error_is_never_said_as_the_file_gone(tmp_path, monkeypatch):
    run = a_run(tmp_path, monkeypatch, "calc.py", START, START)
    locked(monkeypatch, "calc.py")
    assert (tmp_path / "calc.py").is_file()
    assert asking.place_cite(run, "calc.py", 2) == (
        None, "could not be read: PermissionError")


@pytest.mark.parametrize("which, said", [
    ("copy", "the copy the check kept could not be read: PermissionError"),
    ("place", "calc.py could not be read: PermissionError")])
def test_a_kept_copy_or_file_that_cannot_be_read_is_not_said_gone(
        tmp_path, monkeypatch, capsys, which, said):
    folder, place = kept_place(tmp_path)
    import pathlib
    real = pathlib.Path.read_bytes
    target = (folder / asking.KEPT / "calc.py") if which == "copy" \
        else (place / "calc.py")

    def refused(self, *a, **k):
        if self.resolve() == target.resolve():
            raise PermissionError(13, "locked")
        return real(self, *a, **k)

    monkeypatch.setattr(pathlib.Path, "read_bytes", refused)
    assert asking.restore_kept(folder, place) == []
    out = capsys.readouterr().out
    assert said in out, out
    assert "is not there" not in out and "not in the place" not in out


def test_a_cited_file_that_cannot_be_read_is_no_change(tmp_path, monkeypatch):
    run = a_run(tmp_path, monkeypatch, "calc.py", START, START)
    seen = asking.seen_of("    return a - b")
    entry = [{"id": "1.1", "spec": [], "cites": [
        {"as": "calc.py:2", "start": "calc.py:2", "why": "", "seen": seen}]}]
    locked(monkeypatch, "calc.py")
    assert asking.touched_cites(run, [entry]) == []


@pytest.mark.parametrize("words, said", [
    ("what does the flag do", "names no question of the page the run stopped"
     " on"),
    ("may", "names more than one question of the page the run stopped on"),
], ids=["none", "several"])
def test_a_departs_line_that_names_no_one_question_says_which(words, said):
    stood = {"needs: may the flag be renamed?": ("q", "r"),
             "needs: may the file move?": ("q", "r")}
    assert asking.departs_named(stood, words) == [
        k for k in stood if k.startswith("needs: " + words)]
    assert said in asking.departs_refused(stood, words)
    assert " or more than one" not in asking.departs_refused(stood, words)


def test_a_departs_line_naming_one_question_is_that_key():
    stood = {"needs: may the flag be renamed?": ("q", "r"),
             "needs: may the file move?": ("q", "r")}
    assert asking.departs_key(stood, "may the file") == \
        "needs: may the file move?"
    assert asking.departs_refused(stood, "may the file") == ""
