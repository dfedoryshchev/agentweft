"""a step's line carries what the shell-read check and the on-read hook saw
of its own sessions, so the measurement reads the observing leg's would-be
refusals and the facts no call handed without opening the run folder."""
import json
import sys
import types

sys.path.insert(0, ".")
from agentweft.guardrails import factsread, shellwrite
from agentweft.runner import trace


def attempts(*ids):
    return [types.SimpleNamespace(replies=[types.SimpleNamespace(session=s)
                                           for s in ids])]


def lines(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows),
                    encoding="utf-8")


def test_the_step_s_shell_reads_are_counted_by_kind(tmp_path):
    lines(tmp_path / shellwrite.READS_FILE, [
        {"session": "s-1", "path": "a.py", "observed": True},
        {"session": "s-1", "path": "b.py", "observed": False},
        {"session": "s-1", "unparsed": True, "observed": True},
        {"session": "s-1", "unread": "RuntimeError", "observed": True},
        {"session": "other", "path": "c.py", "observed": True}])
    assert trace.shell_reads_seen(attempts("s-1"), tmp_path) == {
        "observed": 3, "refused": 1, "unparsed": 2}


def test_no_reads_or_no_session_puts_nothing_on_the_line(tmp_path):
    assert trace.shell_reads_seen(attempts("s-1"), tmp_path) is None
    lines(tmp_path / shellwrite.READS_FILE,
          [{"session": "s-1", "path": "a.py", "observed": True}])
    assert trace.shell_reads_seen(attempts(), tmp_path) is None
    assert trace.shell_reads_seen(attempts("s-1"), None) is None


def test_the_facts_no_call_handed_are_counted_by_cause(tmp_path):
    lines(tmp_path / factsread.FILE, [
        {"session": "s-1", "path": "a.py", "tool": "Bash", "facts": ["F-1"]},
        {"session": "s-1", "path": "b.py", "tool": "Write", "facts": [],
         "write": True, "held": ["F-2"]},
        {"session": "s-1", "path": "c.py", "tool": "Read", "facts": [],
         "cut": ["F-3"]},
        {"session": "s-1", "path": None, "tool": "Bash", "facts": [],
         "unparsed": True}])
    assert trace.facts_unhanded(attempts("s-1"), tmp_path) == {
        "bash": ["F-1"], "write_only": ["F-2"], "cut_by_cap": ["F-3"],
        "unparsed": 1}
    assert trace.facts_unhanded(attempts("s-2"), tmp_path) is None
