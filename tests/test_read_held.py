"""a file another process swaps in or holds is refused for a moment on
windows. a read tries again for that moment, and one that keeps failing says
it could not be read, never that the file or a line of it is not there."""
import os
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import snapshot
from agentweft.runner import manifest, result, resume, ruling

NL = chr(10)
SPEC = "# calc" + NL + NL + "mul(a, b) is a times b" + NL
QUOTE = 'TASK.md:3 "mul(a, b) is a times b"'
ADDED = QUOTE.replace(":3", ":4")
WHY = "could not be read: PermissionError"
FOR_GOOD = 10 ** 6


@pytest.fixture
def refused(monkeypatch):
    """-> refuse(times): each file is refused its first `times` reads."""
    opened, left = manifest.opened_shared, {}

    def refuse(times):
        def shared(path):
            n = left.get(str(path), times)
            left[str(path)] = n - 1
            if n > 0:
                raise PermissionError(13, "in use", str(path))
            return opened(path)
        monkeypatch.setattr(manifest, "opened_shared", shared)
        # one let go is read by the count of its tries, never by the clock
        monkeypatch.setattr(manifest, "READ_WAIT",
                            0.2 if times == FOR_GOOD else 60)
    return refuse


def a_place(where, moved=False):
    where.mkdir()
    (where / "TASK.md").write_text(SPEC, encoding="utf-8")
    start = snapshot.take(where)
    if moved:
        (where / "TASK.md").write_text("a line above" + NL + SPEC,
                                       encoding="utf-8")
    return start


def test_a_run_s_text_is_read_once_the_file_is_let_go(tmp_path, refused):
    (tmp_path / "handoff.md").write_text("# f f-1: done" + NL,
                                         encoding="utf-8")
    refused(3)
    assert resume.text_of(tmp_path / "handoff.md") == "# f f-1: done" + NL


def test_a_head_that_cannot_be_read_says_so(tmp_path, refused):
    (tmp_path / "handoff.md").write_text("# f f-1: done" + NL,
                                         encoding="utf-8")
    refused(FOR_GOOD)
    assert result.head_of(tmp_path) == "handoff.md " + WHY
    assert result.head_of(tmp_path / "gone") is None


@pytest.mark.parametrize("snapped", [False, True])
def test_a_quoted_line_is_found_once_the_file_is_let_go(tmp_path, refused,
                                                        snapped):
    start = a_place(tmp_path / "p")
    refused(3)
    assert ruling.misquote(QUOTE, tmp_path / "p",
                           start if snapped else None) == ""


# the line as the run found it is in the start snapshot, so only a quote of a
# line moved since needs the file as it is now
@pytest.mark.parametrize("quote, snapped", [
    (QUOTE, False), (ADDED, False), (ADDED, True)])
def test_a_quote_from_a_file_that_cannot_be_read_says_so(
        tmp_path, refused, snapped, quote):
    start = a_place(tmp_path / "p", moved=quote == ADDED)
    refused(FOR_GOOD)
    said = ruling.misquote(quote, tmp_path / "p", start if snapped else None)
    assert said.endswith("and TASK.md " + WHY), said


@pytest.mark.parametrize("snapped", [False, True])
def test_a_file_the_run_did_not_change_is_never_said_to_have(
        tmp_path, refused, snapped):
    start = a_place(tmp_path / "p")
    # with no copy of it kept, only its hash says it is as the run found it
    start.loose.pop("TASK.md", None)
    refused(FOR_GOOD)
    assert ruling.lines_of(tmp_path / "p", "TASK.md", 3, 3,
                           start if snapped else None) == (
        None, "TASK.md " + WHY)


@pytest.mark.parametrize("snapped", [False, True])
def test_a_file_in_a_folder_nobody_may_look_into_says_so(
        tmp_path, refused, monkeypatch, snapped):
    start = a_place(tmp_path / "p", moved=True)
    refused(FOR_GOOD)
    looked = Path.is_dir

    def is_dir(self, **how):
        if self.name == "TASK.md":
            raise PermissionError(13, "denied", str(self))
        return looked(self, **how)

    monkeypatch.setattr(Path, "is_dir", is_dir)
    assert ruling.now_of(tmp_path / "p", "TASK.md") is None
    assert ruling.misquote(ADDED, tmp_path / "p",
                           start if snapped else None).endswith(
        "and TASK.md " + WHY)


def test_a_file_that_is_not_there_is_not_waited_for(tmp_path, monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda s: pytest.fail("waited"))
    monkeypatch.setattr(manifest, "READ_WAIT", 60, raising=False)
    (tmp_path / "docs").mkdir()
    for rel in ("gone.md", "docs"):
        assert ruling.now_of(tmp_path, rel) is None
        assert "could not be read" not in ruling.misquote(
            rel + ':1 "a line"', tmp_path)


@pytest.mark.skipif(os.name != "nt", reason="the refusal is windows' own")
@pytest.mark.parametrize("read", [
    lambda place: ruling.now_of(place, "TASK.md"),
    lambda place: resume.text_of(place / "TASK.md")],
    ids=["a file of the place", "a file of the run"])
def test_a_file_another_handle_holds_is_read_when_it_closes(tmp_path, read):
    from ctypes import wintypes

    path = tmp_path / "TASK.md"
    path.write_text(SPEC, encoding="utf-8")
    k = manifest.kernel32()
    held = k.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)
    assert held != wintypes.HANDLE(-1).value
    with pytest.raises(PermissionError):
        path.read_bytes()
    letting_go = threading.Timer(0.1, k.CloseHandle, [held])
    letting_go.start()
    try:
        assert read(tmp_path) == SPEC
    finally:
        letting_go.join()
