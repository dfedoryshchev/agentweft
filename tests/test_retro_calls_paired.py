"""a refusal of the retro's edit hook comes back to the cli as an error
result, so each refusal is paired first with a call of its path that came
back an error, and both are dropped: a refusal never stands for a later
write of the same path that the hook did not see."""
import sys
from types import SimpleNamespace

sys.path.insert(0, ".")
from agentweft.guardrails import retrofence, shellwrite
from agentweft.runner import handoff, retro, trace

from test_grant import claude

NL = chr(10)
REFUSED = [{"type": "tool_use", "id": "t1", "name": "Edit",
            "input": {"file_path": "/p/app.py", "old_string": "a",
                      "new_string": "b"}},
           {"type": "tool_result", "tool_use_id": "t1",
            "content": "the hook refused the write", "is_error": True},
           {"type": "tool_use", "id": "t2", "name": "Write",
            "input": {"file_path": "/p/app.py", "content": "x"}},
           {"type": "tool_result", "tool_use_id": "t2",
            "content": "File created successfully at: /p/app.py"}]


def test_the_cli_reads_the_calls_that_came_back_an_error_apart(monkeypatch):
    monkeypatch.setattr(handoff, "pieces", lambda s, earlier=None:
                        REFUSED if s == "s-1" else None)
    used = claude(grant=["read", "grep", "write", "edit"])
    assert used.edit_calls({"s-1"}) == [("Write", "/p/app.py")]
    assert used.failed_edit_calls({"s-1"}) == [("Edit", "/p/app.py")]
    assert used.failed_edit_calls(set()) is None


def test_a_refusal_pairs_with_its_errored_call_and_the_later_unseen_write_is_put_back(
        tmp_path, monkeypatch):
    def refusals(folder, sessions):
        return [{"tool": "Edit", "path": str(tmp_path / "app.py")}]
    monkeypatch.setattr(shellwrite, "refusals", refusals)
    used = SimpleNamespace(
        edit_calls=lambda s: [("Write", str(tmp_path / "app.py"))],
        failed_edit_calls=lambda s: [("Edit", str(tmp_path / "app.py"))],
        denials=str(tmp_path / "runs" / shellwrite.FILE))
    called, denied = retro.calls_of(used, trace.Attempt(), tmp_path)
    assert (called, denied) == (["app.py"], [])
    assert retrofence.unmatched(called, denied, {}, {}) == ["app.py"]


def test_a_refusal_with_no_errored_call_still_stands_for_one_call(
        tmp_path, monkeypatch):
    def refusals(folder, sessions):
        return [{"tool": "Edit", "path": str(tmp_path / "app.py")}]
    monkeypatch.setattr(shellwrite, "refusals", refusals)
    used = SimpleNamespace(
        edit_calls=lambda s: [("Write", str(tmp_path / "app.py"))],
        failed_edit_calls=lambda s: [],
        denials=str(tmp_path / "runs" / shellwrite.FILE))
    assert retro.calls_of(used, trace.Attempt(), tmp_path) \
        == (["app.py"], ["app.py"])


def test_errored_calls_that_cannot_be_read_read_no_calls(tmp_path,
                                                         monkeypatch):
    monkeypatch.setattr(shellwrite, "refusals", lambda folder, sessions: [])
    used = SimpleNamespace(edit_calls=lambda s: [],
                           failed_edit_calls=lambda s: None,
                           denials=str(tmp_path / shellwrite.FILE))
    assert retro.calls_of(used, trace.Attempt(), tmp_path) == (None, None)
