"""the error paths of the retro fence: a path whose name the system will not
stat, a repo with no hooks folder, a write to the runner's own file, a new
repo inside the place, a folder on the way that became a link or a file, a
held file become a link or a folder, a test gate with no start snapshot,
with tests that do not parse or a command that does not start, a journal
that is not there, cut or of the wrong shape, and a place git stops
listing. each change is put back or left with why, and nothing is written
through a link."""
import hashlib
import json
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import retrofence, snapshot
from agentweft.guardrails.shellwrite import JOURNAL_FILE, PRE
from conftest import link_file, link_folder
from test_commit_modes import git
from test_retro_fence import START, a_repo, put_all

NL = chr(10)
PASSES = "def test_mine():" + NL + "    assert 1" + NL


def place(tmp_path, files=None):
    return a_repo(tmp_path / "repo", dict(START, **(files or {})))


def kept(where, **kwargs):
    return retrofence.keep(where, own=where / "runs",
                           start=snapshot.take(where), **kwargs)


def gates(out):
    return dict((e["path"], (e["gate"], e["why"])) for e in out.entries)


@pytest.mark.skipif(os.name == "nt", reason="windows says a name past its"
                    " limit is not there")
def test_a_path_whose_name_is_too_long_to_stat_is_held_as_unreadable(
        tmp_path):
    seen = retrofence.look(tmp_path / ("x" * 300))
    assert (seen.kind, seen.state, seen.why) == (
        retrofence.OTHER, retrofence.UNHELD, retrofence.UNREADABLE)
    before = retrofence.Before(tmp_path, listed=False)
    before.seen["x" * 300] = seen
    assert retrofence.put_back(before, "x" * 300) == retrofence.NOTHING_KEPT


def test_a_repo_with_no_hooks_folder_is_still_held(tmp_path):
    where = place(tmp_path)
    shutil.rmtree(str(where / ".git" / "hooks"))
    before = kept(where)
    assert before is not None
    put_all(where, {"README.md": "# x" + NL + NL + "run it twice." + NL,
                    "app.py": "x = 2" + NL})
    out = retrofence.hold(before)
    assert gates(out) == {
        "README.md": ("kept", ""),
        "app.py": ("restored", retrofence.WHY[retrofence.PRODUCT])}
    assert (where / "app.py").read_text(encoding="utf-8") == "x = 1" + NL


def test_a_retro_write_to_the_runners_own_rulings_is_put_back(tmp_path):
    where = place(tmp_path, {"decisions.md": "# decisions" + NL})
    before = kept(where)
    put_all(where, {"decisions.md": "# decisions" + NL + "- forged" + NL})
    out = retrofence.hold(before)
    assert gates(out) == {"decisions.md": (
        "restored", "decisions.md is the runner's own")}
    assert (where / "decisions.md").read_text(encoding="utf-8") \
        == "# decisions" + NL


def test_a_repo_the_retro_makes_inside_the_place_is_left_as_a_new_folder(
        tmp_path):
    where = place(tmp_path)
    before = kept(where)
    git(where, "init", "-q", str(where / "inner"))
    (where / "inner" / "notes.md").write_text("x" + NL, encoding="utf-8")
    out = retrofence.hold(before)
    assert gates(out) == {"inner": ("left", retrofence.NEW_FOLDER)}
    assert (where / "inner" / "notes.md").is_file()


def test_a_put_back_never_writes_through_a_folder_on_the_way_that_is_a_link(
        tmp_path):
    where = place(tmp_path, {"docs/guide.md": "the guide" + NL})
    before = kept(where)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "guide.md").write_text("theirs" + NL, encoding="utf-8")
    shutil.rmtree(str(where / "docs"))
    link_folder(where / "docs", elsewhere)
    assert retrofence.put_back(before, "docs/guide.md") \
        == retrofence.LINKED_WAY.format("docs")
    assert (elsewhere / "guide.md").read_text(encoding="utf-8") \
        == "theirs" + NL


def test_a_put_back_blocked_by_a_file_on_the_way_says_why_and_writes_nothing(
        tmp_path):
    where = place(tmp_path, {"docs/guide.md": "the guide" + NL})
    before = kept(where)
    shutil.rmtree(str(where / "docs"))
    (where / "docs").write_text("a file now" + NL, encoding="utf-8")
    said = retrofence.put_back(before, "docs/guide.md")
    assert said.startswith("FileExistsError: ")
    assert (where / "docs").read_text(encoding="utf-8") == "a file now" + NL


def test_a_doc_the_retro_turns_into_a_link_is_saved_and_put_back(tmp_path):
    where = place(tmp_path)
    run = tmp_path / "run"
    before = kept(where)
    (where / "README.md").unlink()
    link_file(where / "README.md", "app.py")
    out = retrofence.hold(before, folder=run)
    [entry] = out.entries
    assert (entry["gate"], entry["why"]) == ("restored", retrofence.A_LINK)
    assert entry["saved"] == retrofence.SAVED + "/README.md.link"
    assert (run / entry["saved"]).read_text(encoding="utf-8") \
        == "app.py"
    assert not os.path.islink(str(where / "README.md"))
    assert (where / "README.md").read_text(encoding="utf-8") \
        == START["README.md"]


def test_a_doc_the_retro_turns_into_a_folder_is_saved_whole_and_put_back(
        tmp_path):
    where = place(tmp_path)
    run = tmp_path / "run"
    before = kept(where)
    for n in (1, 2):
        (where / "README.md").unlink()
        (where / "README.md").mkdir()
        (where / "README.md" / "part.md").write_text(
            "go " + str(n) + NL, encoding="utf-8")
        out = retrofence.hold(before, folder=run)
        entry = [e for e in out.entries if e["path"] == "README.md"][0]
        assert (entry["gate"], entry["why"]) == (
            "restored", retrofence.NOT_REGULAR)
        saved = run / entry["saved"]
        assert (saved / "part.md").read_text(encoding="utf-8") \
            == "go " + str(n) + NL
        assert (where / "README.md").read_text(encoding="utf-8") \
            == START["README.md"]


@pytest.mark.skipif(os.name == "nt", reason="windows has no execute bit")
def test_a_doc_whose_exec_bits_alone_moved_is_put_back(tmp_path):
    where = place(tmp_path)
    before = kept(where)
    os.chmod(str(where / "README.md"), 0o755)
    out = retrofence.hold(before)
    assert gates(out) == {"README.md": ("restored", retrofence.MODE)}
    assert os.stat(str(where / "README.md")).st_mode & 0o111 == 0


def test_a_new_doc_with_no_last_newline_goes_in_a_patch_git_reads(tmp_path):
    where = place(tmp_path)
    run = tmp_path / "run"
    before = kept(where)
    put_all(where, {"docs/new.md": "one line, no end"})
    out = retrofence.hold(before, folder=run)
    assert gates(out) == {"docs/new.md": ("kept", "")}
    patch = retrofence.write_out(out, before, run)
    text = patch.read_text(encoding="utf-8")
    assert "new file mode 100644" + NL in text
    assert "\\ No newline at end of file" + NL in text
    subprocess.run(["git", "-C", str(where), "apply", "--check", "-R",
                    str(patch)], check=True)
    gone = retrofence.hunks("old.md", b"was" + NL.encode(), None)
    assert gone[1] == "deleted file mode 100644" + NL


def start_and_before(where, after_start=None):
    """-> (the start snapshot, the Before) of `where`, with `after_start`
    written between them: files the run wrote before its retro."""
    start = snapshot.take(where)
    put_all(where, after_start or {})
    return start, retrofence.keep(where, start=start)


def test_a_test_edit_with_no_start_snapshot_is_put_back(tmp_path):
    where = place(tmp_path)
    _, before = start_and_before(where, {"tests/test_mine.py": PASSES})
    put_all(where, {"tests/test_mine.py": PASSES + NL + NL + PASSES.replace(
        "mine", "more")})
    out = retrofence.hold(before, tests=retrofence.Tests(
        start=None, cmd=["pytest"]))
    assert gates(out) == {"tests/test_mine.py": (
        "restored", retrofence.NO_START_SHOT)}
    assert (where / "tests" / "test_mine.py").read_text(encoding="utf-8") \
        == PASSES


def test_a_start_test_module_the_retro_leaves_unparseable_is_put_back(
        tmp_path):
    where = place(tmp_path, {"tests/test_mine.py": PASSES})
    start, before = start_and_before(where)
    put_all(where, {"tests/test_mine.py": PASSES + "def test_x(:" + NL})
    out = retrofence.hold(before, tests=retrofence.Tests(
        start=start, cmd=["pytest"]))
    assert gates(out) == {"tests/test_mine.py": (
        "restored", retrofence.UNPARSED)}
    assert (where / "tests" / "test_mine.py").read_text(encoding="utf-8") \
        == PASSES


def test_a_start_test_in_another_language_the_retro_edits_is_put_back(
        tmp_path):
    js = "test('adds', () => expect(1).toBe(1));" + NL
    where = place(tmp_path, {"web/add.test.js": js})
    start, before = start_and_before(where)
    put_all(where, {"web/add.test.js": js + js.replace("adds", "more")})
    out = retrofence.hold(before, tests=retrofence.Tests(
        start=start, cmd=["pytest"]))
    assert gates(out) == {"web/add.test.js": (
        "restored", retrofence.START_FILE)}
    assert (where / "web" / "add.test.js").read_text(encoding="utf-8") == js


def test_a_run_written_test_the_retro_leaves_unparseable_is_put_back(
        tmp_path):
    where = place(tmp_path)
    start, before = start_and_before(where, {"tests/test_mine.py": PASSES})
    put_all(where, {"tests/test_mine.py": PASSES + "def test_x(:" + NL})
    out = retrofence.hold(before, tests=retrofence.Tests(
        start=start, cmd=["pytest"]))
    assert gates(out) == {"tests/test_mine.py": (
        "restored", retrofence.UNPARSED)}
    assert (where / "tests" / "test_mine.py").read_text(encoding="utf-8") \
        == PASSES


def test_a_proven_test_edit_with_no_test_command_is_refused_and_put_back(
        tmp_path):
    where = place(tmp_path)
    start, before = start_and_before(where, {"tests/test_mine.py": PASSES})
    put_all(where, {"tests/test_mine.py": PASSES.replace("1", "2")})
    out = retrofence.hold(before, tests=retrofence.Tests(
        start=start, proven=["tests/test_mine.py::test_mine"]))
    [entry] = out.entries
    assert (entry["gate"], entry["would"]) == ("restored", "refuse")
    assert entry["why"] == (
        retrofence.PROVEN.format("tests/test_mine.py::test_mine")
        + retrofence.WOULD_NOT + retrofence.NO_COMMAND)
    assert (where / "tests" / "test_mine.py").read_text(encoding="utf-8") \
        == PASSES


def test_a_test_command_that_does_not_start_puts_every_test_edit_back(
        tmp_path):
    where = place(tmp_path)
    start, before = start_and_before(where, {
        "tests/test_mine.py": PASSES,
        "tests/test_other.py": PASSES.replace("mine", "other")})
    put_all(where, {"tests/test_mine.py": PASSES.replace("1", "2"),
                    "tests/test_other.py": PASSES.replace("mine", "other")
                    + NL + NL + PASSES.replace("mine", "third")})
    missing = str(tmp_path / "no-such" / "pytest")
    out = retrofence.hold(before, tests=retrofence.Tests(
        start=start, cmd=[missing],
        proven=["tests/test_mine.py::test_mine"]))
    said = gates(out)
    assert sorted(said) == ["tests/test_mine.py", "tests/test_other.py"]
    mine, other = said["tests/test_mine.py"], said["tests/test_other.py"]
    assert mine[0] == other[0] == "restored"
    assert mine[1].startswith(retrofence.PROVEN.format(
        "tests/test_mine.py::test_mine") + retrofence.WOULD_NOT
        + "could not start " + missing)
    assert other[1].startswith(retrofence.NOT_GREEN + "could not start "
                               + missing)
    assert [e["would"] for e in out.entries
            if e["path"] == "tests/test_mine.py"] == ["refuse"]
    assert (where / "tests" / "test_other.py").read_text(encoding="utf-8") \
        == PASSES.replace("mine", "other")


def test_a_journal_folder_that_cannot_be_made_is_none(tmp_path):
    run = tmp_path / "run"
    run.write_text("a file, not a folder" + NL, encoding="utf-8")
    assert retrofence.open_journal(run, tmp_path) is None
    retrofence.close_journal(tmp_path / "gone")
    assert not (tmp_path / "gone").exists()


def test_a_journal_head_that_is_not_there_or_does_not_parse_is_none(
        tmp_path):
    assert retrofence.journal_head(tmp_path) is None
    (tmp_path / JOURNAL_FILE).write_bytes(b"\xff{not json" + NL.encode())
    assert retrofence.journal_head(tmp_path) is None
    (tmp_path / JOURNAL_FILE).write_text('["opened"]' + NL, encoding="utf-8")
    assert retrofence.journal_head(tmp_path) is None
    (tmp_path / JOURNAL_FILE).write_text(json.dumps(
        {"opened": "x", "head": 7}) + NL, encoding="utf-8")
    assert retrofence.journal_head(tmp_path) is None


def journal(where, lines):
    where.mkdir(parents=True, exist_ok=True)
    (where / JOURNAL_FILE).write_text(
        "".join(json.dumps(l) + NL for l in lines), encoding="utf-8")
    return where


def test_a_journal_with_no_opening_line_or_a_line_with_no_path_is_unread(
        tmp_path):
    assert retrofence.interrupted(tmp_path / "none") is False
    for n, lines in enumerate([
            [{"path": "README.md", "kind": "absent"}],
            [{"opened": 7}],
            [{"opened": str(tmp_path)}, {"kind": "absent"}],
            [{"opened": str(tmp_path)}, ["README.md"]],
            [{"opened": str(tmp_path)}, {"path": "README.md",
                                         "kind": "file", "sha256": "ab",
                                         "mode": 0}]]):
        where = journal(tmp_path / ("j" + str(n)), lines)
        assert retrofence.interrupted(where) is True
        out = retrofence.undo(where)
        assert out.entries == []
        assert out.note.startswith(retrofence.JOURNAL_UNREAD)


def test_an_unread_journal_with_no_read_of_the_place_keeps_nothing(tmp_path):
    where = journal(tmp_path / "j", [{"path": "x"}])
    out = retrofence.hold(None, journal=where)
    assert out.entries == []
    assert out.note == retrofence.JOURNAL_UNREAD + "it has no opening line"


def test_an_unread_journal_in_a_place_git_stops_listing_puts_all_back(
        tmp_path):
    where = place(tmp_path)
    before = kept(where)
    put_all(where, {"README.md": "# changed" + NL, "app.py": "x = 2" + NL})
    # moved, not removed: git's objects are read-only, which windows holds
    os.rename(str(where / ".git"), str(tmp_path / "git-gone"))
    out = retrofence.hold(before, journal=journal(tmp_path / "j", [
        {"path": "README.md"}]))
    why = retrofence.JOURNAL_UNREAD + "it has no opening line"
    said = gates(out)
    assert (said["README.md"], said["app.py"]) == (("restored", why),
                                                   ("restored", why))
    assert set(g for g, _ in said.values()) == {"restored"}
    assert (where / "README.md").read_text(encoding="utf-8") \
        == START["README.md"]
    assert (where / "app.py").read_text(encoding="utf-8") == "x = 1" + NL


def journaled_write(folder, where, rel):
    """open a journal for `where` and note `rel` as its hook would just
    before a tool writes it."""
    data = (where / rel).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    opened = retrofence.open_journal(folder, where)
    (opened / PRE).mkdir(exist_ok=True)
    (opened / PRE / sha).write_bytes(data)
    with open(str(opened / JOURNAL_FILE), "a", encoding="utf-8") as f:
        f.write(json.dumps({"path": rel, "kind": "file", "sha256": sha,
                            "mode": 0}) + NL)
    return opened


def test_a_journaled_write_in_a_place_git_stops_listing_says_so(tmp_path):
    where = place(tmp_path)
    before = kept(where)
    opened = journaled_write(tmp_path / "run", where, "app.py")
    put_all(where, {"app.py": "x = 2" + NL})
    # moved, not removed: git's objects are read-only, which windows holds
    os.rename(str(where / ".git"), str(tmp_path / "git-gone"))
    out = retrofence.hold(before, journal=opened)
    assert out.note.startswith(retrofence.NOT_SAID + "Unlisted: ")
    assert gates(out) == {"app.py": (
        "restored", retrofence.WHY[retrofence.PRODUCT])}
    assert (where / "app.py").read_text(encoding="utf-8") == "x = 1" + NL


def test_a_write_call_no_journal_line_accounts_for_is_said(tmp_path):
    where = place(tmp_path)
    before = kept(where)
    opened = journaled_write(tmp_path / "run", where, "README.md")
    out = retrofence.hold(before, journal=opened,
                          called=["README.md", "docs/ghost.md"], denied=[])
    assert out.entries == []
    assert out.note == retrofence.UNSEEN_NOT_LISTED.format(1, "docs/ghost.md")


def test_a_file_the_tests_write_that_git_ignores_is_left_and_test_edits_go(
        tmp_path):
    test = ("from pathlib import Path" + NL + NL + NL + "def test_mine():"
            + NL + "    with open(Path(__file__).parent.parent / 'out.log',"
            + " 'a') as f:" + NL + "        f.write('ran\\n')" + NL)
    where = place(tmp_path, {".gitignore": "*.log" + NL,
                             "out.log": "before" + NL})
    start, before = start_and_before(where, {"tests/test_mine.py": test})
    put_all(where, {"tests/test_mine.py": test + NL + NL
                    + "def test_more():" + NL + "    assert 1" + NL})
    out = retrofence.hold(before, tests=retrofence.Tests(
        start=start, cmd=[sys.executable, "-m", "pytest"]))
    said = gates(out)
    assert said["out.log"] == ("left", retrofence.IGNORED)
    assert said["tests/test_mine.py"] == (
        "restored", retrofence.TESTS_CHANGED.format("out.log"))
    assert (where / "tests" / "test_mine.py").read_text(encoding="utf-8") \
        == test


def test_a_doc_inside_a_folder_put_back_as_a_file_is_not_said_kept(tmp_path):
    where = place(tmp_path)
    run = tmp_path / "run"
    before = kept(where)
    (where / "README.md").unlink()
    (where / "README.md").mkdir()
    (where / "README.md" / "part.md").write_text("go" + NL, encoding="utf-8")
    out = retrofence.hold(before, folder=run)
    said = gates(out)
    assert said["README.md"] == ("restored", retrofence.NOT_REGULAR)
    assert said["README.md/part.md"][0] == "restored"
    assert out.kept() == []
    assert retrofence.write_out(out, before, run) is None
    assert (run / retrofence.SAVED / "README.md" / "part.md").read_text(
        encoding="utf-8") == "go" + NL
    assert (where / "README.md").read_text(encoding="utf-8") \
        == START["README.md"]
