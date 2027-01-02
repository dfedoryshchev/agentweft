"""a step that read its files in one shell command is not said to have read
none: the files the shell-read hook kept for it are named, as that. in a
recorded run the first step printed SPEC.md, billing.py and test_billing.py
with one grep, and its handoff said "read no file, by its transcript" and "not
in its transcript" of all three."""
import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import shellwrite
from agentweft.runner import handoff, summary

NL = chr(10)
COMMAND = ('git ls-files; ls -a . docs; grep -n "" SPEC*.md TASK.md billing.py'
           ' test_billing.py; grep -rn "late_fee" . --include=*'
           ' --exclude-dir=.git')
KEPT = {"session": "s-1", "tool": "Bash", "command": COMMAND,
        "refused": 'grep -n "" SPEC*.md TASK.md billing.py test_billing.py',
        "path": "SPEC.md",
        "paths": ["SPEC.md", "billing.py", "test_billing.py", "."],
        "observed": True}
READ = ["SPEC.md:1-5 - the late-fee rules that contradict the report",
        "billing.py:1-12 - the whole module; the day limit is at line 10",
        "notes.md:1-3 - never opened"]
NAMED = "  said, only named in a shell command: "


def lines(tmp_path, monkeypatch, *kept, read=(), searched=()):
    (tmp_path / shellwrite.READS_FILE).write_text(
        "".join(json.dumps(k) + NL for k in kept), encoding="utf-8")
    monkeypatch.setattr(summary, "read_of", lambda *a: list(read))
    monkeypatch.setattr(summary, "searched_of", lambda *a: list(searched))
    block = handoff.parse(NL.join(["HANDOFF", "DID:", "- it", "READ:"] + [
        "- " + r for r in READ] + ["END HANDOFF", ""]))
    facts = summary.facts_of({"session": "s-1"}, None, tmp_path)
    return summary.read_lines([{"step": "worker.md", "facts": facts,
                                "block": block}])


def test_the_files_of_the_recorded_command_are_named(tmp_path, monkeypatch):
    assert lines(tmp_path, monkeypatch, KEPT) == [
        "- worker.md read: in shell commands, by the files they name: SPEC.md,"
        " billing.py, test_billing.py",
        NAMED + READ[0], NAMED + READ[1],
        "  said, not in its transcript: " + READ[2]]


def test_a_file_its_transcript_shows_is_said_once_as_read(tmp_path,
                                                          monkeypatch):
    assert lines(tmp_path, monkeypatch, KEPT, read=[("SPEC.md", "")],
                 searched=["test_billing.py"]) == [
        "- worker.md read: SPEC.md (whole file); in shell commands, by the"
        " files they name: billing.py",
        "  said: " + READ[0], NAMED + READ[1],
        "  said, not in its transcript: " + READ[2]]


@pytest.mark.parametrize("kept", [
    [], [dict(KEPT, session="s-2")], [dict(KEPT, observed=False)],
    [{"session": "s-1", "refused": "", "unparsed": True, "observed": True}],
    [dict(KEPT, paths=["."])]],
    ids=["none kept", "another step's", "refused", "not parsed",
         "a whole folder"])
def test_with_no_file_named_it_still_says_none_was_read(tmp_path, monkeypatch,
                                                        kept):
    assert lines(tmp_path, monkeypatch, *kept)[0] \
        == "- worker.md read no file, by its transcript"


def test_no_run_folder_names_nothing():
    assert summary.shell_of(["s-1"], None) == []
    assert summary.facts_of({"session": "s-1"})["shell"] == []
