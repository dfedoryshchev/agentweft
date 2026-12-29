"""a diff is read one way by all that read it: the size of a change, the
lines the handoff says it covers and the names it touches."""
import subprocess
import sys

sys.path.insert(0, ".")
from agentweft.runner import gating, summary

NL = chr(10)
SQL = NL.join(["diff --git a/a.sql b/a.sql", "--- a/a.sql", "+++ b/a.sql",
               "@@ -1,1 +1,2 @@", "--- drop the ledger", "+++ keep ledger",
               "+select total", "@@ -9 +10 @@ def later", "-old", "+new", ""])


def test_a_line_that_reads_like_a_header_is_the_file_s_own_for_every_reader():
    assert summary._ranges(SQL) == {"a.sql": "1-2, 10"}
    assert summary._touched(SQL) == {"a.sql": {
        "drop", "the", "ledger", "keep", "select", "total", "def", "later",
        "old", "new"}}
    assert gating.diffed(SQL) == {"a.sql": [
        [(1, "++ keep ledger"), (2, "select total"), (10, "new")], 2]}


def test_a_name_git_quotes_is_the_name_on_disk_for_every_reader():
    diff = NL.join(['--- "a/caf\\303\\251 \\"b\\".py"',
                    '+++ "b/caf\\303\\251 \\"b\\".py"',
                    "@@ -1 +1 @@", "-x = 1", "+x = 2", ""])
    name = 'caf\u00e9 "b".py'
    assert list(summary._ranges(diff)) == [name]
    assert list(summary._touched(diff)) == [name]
    assert list(gating.diffed(diff)) == [name]


def test_a_new_a_deleted_and_an_emptied_file_are_each_under_their_path(
        tmp_path):
    def git(*args):
        return subprocess.run(
            ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c",
             "user.email=t@t", "-c", "core.autocrlf=false"] + list(args),
            check=True, capture_output=True, encoding="utf-8").stdout

    git("init", "-q")
    (tmp_path / "gone file.py").write_bytes(b"a = 1\nb = 2\n")
    (tmp_path / "cut.py").write_bytes(b"c = 1\nd = 2")
    git("add", ".")
    git("commit", "-qm", "start")
    (tmp_path / "gone file.py").unlink()
    (tmp_path / "cut.py").write_bytes(b"c = 1\n")
    (tmp_path / "new file.py").write_bytes(b"e = 1\n")
    git("add", "-A")
    diff = git("diff", "--unified=0", "--no-renames", "HEAD")
    assert summary._ranges(diff) == {
        "cut.py": "removed after 1", "gone file.py": "removed after 0",
        "new file.py": "1"}
    assert gating.diffed(diff) == {
        "cut.py": [[], 1], "gone file.py": [[], 2],
        "new file.py": [[(1, "e = 1")], 0]}
