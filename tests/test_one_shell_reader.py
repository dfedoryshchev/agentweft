"""the handoff's reads and the shell-read check answer "which files does
this command read" with one reader, the check's: a `cd` before a reader, a
quoted separator, a heredoc's body, an option's value and a launcher are
read the same way by both."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import shellwrite
from agentweft.runner import handoff

NL = chr(10)


def checked(command):
    found, _ = shellwrite.shell_reads(command, ".")
    return sorted(set(p for _, paths in found for p in paths))


@pytest.mark.parametrize("command,read", [
    ("cd pkg && cat repo.py", [("pkg/repo.py", "")]),
    ("cd pkg; head -n 3 repo.py", [("pkg/repo.py", "1-3")]),
    ("echo \"x && cat b.py && y\"", []),
    ("git commit -F - <<'EOF'" + NL + "head -n 5 calc.py" + NL + "EOF", []),
    ("tail -s 2 a.py", [("a.py", "last 10")]),
    ("nl -b a a.py", [("a.py", "")]),
    ("timeout 5 cat a.py", [("a.py", "")]),
    ("bash -c 'cat a.py'", [("a.py", "")]),
    ("x=$(cat a.py); echo $x", [("a.py", "")]),
    ("cat < a.py", [("a.py", "")]),
    ("type a.py", []),
    ("bat -l py a.py", [("a.py", "")]),
])
def test_the_handoff_reads_the_files_the_shell_read_check_reads(command,
                                                                 read):
    got = handoff._shell_reads(command)
    assert got == read, command
    assert sorted(set(p for p, _ in got)) == checked(command), command


def test_a_filled_in_name_leaves_the_other_files_read():
    found, lost = shellwrite.shell_reads("cat \"$F\" a.py", ".")
    assert lost is True
    assert [paths for _, paths in found] == [["a.py"]]
    assert handoff._shell_reads("cat \"$F\" a.py") == [("a.py", "")]
