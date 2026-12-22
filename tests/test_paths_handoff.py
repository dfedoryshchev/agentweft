"""the error paths of the handoff reader: a transcript with calls in no shape
the cli writes, a search whose output never reaches the call's output, a
block that does not close. what cannot be read backs nothing and is said to
be unread, never taken for a step's account.
"""
import json
import socket
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import handoff

NL = chr(10)


def a_session(root, session, rows):
    """a cli transcript of `rows`, each a content list or a raw line."""
    folder = root / "D--some-place"
    folder.mkdir(parents=True, exist_ok=True)
    lines = []
    for row in rows:
        if isinstance(row, str):
            lines.append(row)
        else:
            lines.append(json.dumps({"type": "assistant",
                                     "message": {"content": row}}))
    (folder / (session + ".jsonl")).write_text(NL.join(lines) + NL,
                                                encoding="utf-8")
    return root


def use(i, name, given):
    return {"type": "tool_use", "id": "t" + str(i), "name": name,
            "input": given}


def result(i, content):
    return {"type": "tool_result", "tool_use_id": "t" + str(i),
            "content": content}


def test_calls_in_no_shape_the_cli_writes_are_left_out_of_the_transcript(
        tmp_path, monkeypatch):
    monkeypatch.setattr(handoff, "PROJECTS", a_session(tmp_path / "p", "s-1", [
        "{not json",
        [use(1, "Bash", {"command": ["pytest", "-q"]})],
        [result(1, "1 passed")],
        [use(2, "Read", {"file_path": None})],
        [result(2, "x = 1")],
        [use(3, "Grep", {"pattern": "def", "path": 7})],
        [result(3, "a.py:1:def f():")],
        [result(9, "a result whose call is not there")],
        [use(4, "Bash", {"command": "pytest -q"})],
        [result(4, [{"type": "text", "text": "1 passed"}, "in 0.01s",
                    [{"text": "ok"}]])]]))
    assert handoff.transcript("s-1") == [
        ("pytest -q", "1 passed" + NL + "in 0.01s" + NL + "ok")]


def test_a_content_piece_in_no_known_shape_is_no_text():
    assert handoff._text(None) == ""
    assert handoff._text({"text": "a dict alone"}) == ""


def test_a_read_call_with_no_id_is_read_each_time_and_an_offset_alone_reads_on(
        tmp_path, monkeypatch):
    piece = {"type": "tool_use", "name": "Read",
             "input": {"file_path": "TASK.md", "offset": 40}}
    monkeypatch.setattr(handoff, "PROJECTS", a_session(
        tmp_path / "p", "s-1", [[piece], [piece]]))
    assert handoff.reads("s-1") == [("TASK.md", "40-"), ("TASK.md", "40-")]


def test_a_grep_tool_call_with_a_path_in_no_known_shape_searched_nothing(
        tmp_path, monkeypatch):
    monkeypatch.setattr(handoff, "PROJECTS", a_session(tmp_path / "p", "s-1", [
        [use(1, "Grep", {"pattern": "def", "path": ["a.py"],
                         "output_mode": "content"})],
        [result(1, "a.py:1:def f():")]]))
    assert handoff.searches("s-1") == []


def test_a_search_written_to_a_file_before_a_pipe_searched_nothing(
        tmp_path, monkeypatch):
    monkeypatch.setattr(handoff, "PROJECTS", a_session(tmp_path / "p", "s-1", [
        [use(1, "Bash", {"command": "grep -n def a.py > hits.txt | cat"})],
        [result(1, "a.py:1:def f():")],
        [use(2, "Bash", {"command": "< a.py | grep -n def"})],
        [result(2, "1:def f():")]]))
    assert handoff.searches("s-1") == []


def test_a_git_log_that_prints_only_names_or_counts_printed_no_patch():
    assert handoff._git_blobs(["log", "--stat", "HEAD:a.py"]) == []
    assert handoff._git_blobs(["show", "--name-only", "HEAD:a.py"]) == []
    assert handoff._git_patch(["-C", "place", "log", "--stat"]) is False


def test_no_transcript_reads_and_searches_as_none_never_as_nothing_read(
        tmp_path, monkeypatch):
    monkeypatch.setattr(handoff, "PROJECTS", str(tmp_path / "none-here"))
    assert handoff.transcript("s-1") is None
    assert handoff.reads("s-1") is None
    assert handoff.searches("s-1") is None
    assert handoff.transcript("") is None


def test_a_projects_folder_that_is_a_file_is_an_error_when_asked_strictly(
        tmp_path, monkeypatch):
    import pytest

    (tmp_path / "projects").write_text("not a folder", encoding="utf-8")
    monkeypatch.setattr(handoff, "PROJECTS", str(tmp_path / "projects"))
    assert handoff.found("*/s-1.jsonl") == []
    with pytest.raises(OSError):
        handoff.found("*/s-1.jsonl", strict=True)


def test_a_block_with_no_end_is_handed_on_as_unread_with_the_raw_answer():
    answer = ("fixed it" + NL + "HANDOFF" + NL + "DID:" + NL + "- fixed it"
              + NL)
    h = handoff.Handoff("worker", answer)
    assert h.block["state"] == handoff.UNREADABLE
    lines = handoff.brief(h)
    assert lines[-1] == ("worker's HANDOFF block could not be read (HANDOFF"
                         " with no END HANDOFF after it), so its raw answer"
                         " is all there is.")
    assert not any(line.startswith("worker did:") for line in lines)
    assert h.as_prompt().endswith("here is what worker produced:" + NL + NL
                                  + answer)


def test_a_step_that_answered_nothing_hands_on_nothing():
    h = handoff.Handoff("worker", "")
    assert not h
    assert h.as_brief() == ""
    assert h.as_prompt() == ""


def test_options_on_the_question_s_own_line_are_kept_and_none_is_no_option():
    block = handoff.parse(NL.join([
        "HANDOFF", "DID:", "- asked", "QUESTION: strings or numbers?",
        "OPTIONS: strings", "END HANDOFF"]) + NL)
    assert block["questions"][-1]["options"] == ["strings"]
    block = handoff.parse(NL.join([
        "HANDOFF", "DID:", "- asked", "QUESTION: strings or numbers?",
        "OPTIONS: none", "END HANDOFF"]) + NL)
    assert not block["questions"][-1].get("options")


def test_a_transcript_that_is_a_folder_reads_as_no_transcript_not_a_traceback(
        tmp_path, monkeypatch):
    (tmp_path / "p" / "D--some-place" / "s-1.jsonl").mkdir(parents=True)
    monkeypatch.setattr(handoff, "PROJECTS", str(tmp_path / "p"))
    assert handoff.transcript("s-1") is None
    assert handoff.pieces("s-1") is None
    assert handoff.reads("s-1") is None
    assert handoff.searches("s-1") is None


def test_both_readers_of_a_transcript_pass_over_one_that_will_not_read(
        tmp_path, monkeypatch):
    from pathlib import Path
    from types import SimpleNamespace

    from agentweft.runner import trace

    root = tmp_path / "p"
    (root / "D--a" / "s-1.jsonl").mkdir(parents=True)
    monkeypatch.setattr(handoff, "PROJECTS", str(root))
    assert trace.transcript("s-1") is None
    went = [SimpleNamespace(replies=[SimpleNamespace(session="s-1")])]
    assert trace.effort_used(went) is None
    assert trace.fallback(went) is None

    row = {"type": "assistant", "effort": "high", "message": {"content": [
        {"type": "text", "text": "hi"}]}}
    for folder in ("D--b", "D--c"):
        (root / folder).mkdir()
        (root / folder / "s-1.jsonl").write_text(json.dumps(row) + NL,
                                                 encoding="utf-8")
    real = Path.read_text

    def refused(self, *args, **kw):
        if self.parent.name == "D--b":
            raise PermissionError(13, "Permission denied", str(self))
        return real(self, *args, **kw)

    monkeypatch.setattr(Path, "read_text", refused)
    assert trace.transcript("s-1") == [row]
    assert trace.effort_used(went) == "high"
    assert handoff.pieces("s-1") == row["message"]["content"]


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"),
                    reason="needs a socket kept as a file")
def test_a_transcript_that_will_not_open_reads_as_no_transcript(
        tmp_path, monkeypatch):
    folder = tmp_path / "p" / "D--x"
    folder.mkdir(parents=True)
    held = socket.socket(socket.AF_UNIX)
    try:
        held.bind(str(folder / "s-1.jsonl"))
        monkeypatch.setattr(handoff, "PROJECTS", str(tmp_path / "p"))
        assert handoff.transcript("s-1") is None
    finally:
        held.close()


def test_a_session_carried_on_from_a_transcript_that_will_not_read_keeps_its_own_calls(
        tmp_path, monkeypatch):
    root = a_session(tmp_path / "p", "s-2", [
        [use(1, "Bash", {"command": "pytest -q"})], [result(1, "1 passed")]])
    (root / "D--some-place" / "s-1.jsonl").mkdir()
    monkeypatch.setattr(handoff, "PROJECTS", str(root))
    assert handoff.transcript("s-2", earlier="s-1") == [("pytest -q",
                                                         "1 passed")]
