"""the handoff names what agentweft itself wrote in the project, `decisions.md`
and `facts/`, beside its count of the files the run changed, and the changed
section prints git as it stands once the retro has written: before, a recorded
run's page said "changed: 3 files" and printed four rows of git status where
the project held five, `?? facts/` not among them.
"""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.clients.claude_code import render
from agentweft.runner import summary

import test_retro_changes as rc

NL = chr(10)
FILES = [("SPEC.md", 2, 2, "uncommitted"), ("billing.py", 1, 1, "uncommitted"),
         ("test_billing.py", 15, 0, "uncommitted"),
         ("decisions.md", 38, 0, "untracked")]
FACTS = [("facts/billing.py.md", 40, 0, "untracked"),
         ("facts/test_billing.py.md", 20, 0, "untracked")]
HEAD = ("changed: 3 files (SPEC.md, billing.py, test_billing.py), 0 commits"
        " (from git, below)")
STATUS = [" M SPEC.md", " M billing.py", " M test_billing.py",
          "?? decisions.md"]


def changes(files, status):
    return {"git": True, "start": "68296e2" + "0" * 33, "commits": [],
            "files": files, "status": status, "log": [], "ranges": {}}


def laid(files, status, tail="."):
    seen = changes(files, status)
    return ["# a title", "", HEAD + summary.own_files(seen) + tail, "",
            "## the one decision", "- nothing waits", "", "## changed"] \
        + summary.changed_lines(seen) + ["- unwired: none", "", "## read", "x"]


@pytest.mark.parametrize("tail", [".", "; 2 tests left red."])
def test_what_the_retro_wrote_is_said_once_it_is_written(tail):
    lines = laid(FILES, STATUS, tail)
    assert lines[2] == HEAD + summary.OWN_FILES + "decisions.md" + tail
    now = changes(FILES + FACTS, STATUS + ["?? facts/billing.py.md",
                                           "?? facts/test_billing.py.md"])
    summary.written_since(lines, now)
    assert lines[2] == HEAD + summary.OWN_FILES + "decisions.md, facts/" + tail
    first, end = summary.section(lines, "changed")
    assert lines[first:end] == summary.changed_lines(now) + ["- unwired: none"]
    assert "    ?? facts/billing.py.md" in lines
    # said again on the same page, it is said the same
    was = list(lines)
    summary.written_since(lines, now)
    assert lines == was


def test_a_record_the_run_found_and_left_is_not_its_own():
    before = "untracked, " + summary.BEFORE_RUN
    both = "untracked, " + summary.BY_RUN + ", " + summary.BEFORE_RUN
    assert summary.own_files(changes(
        [("decisions.md", 1, 0, before), ("facts/a.md", 1, 0, before)],
        [])) == ""
    assert summary.own_files(changes([("decisions.md", 1, 0, both)], [])) \
        == summary.OWN_FILES + "decisions.md"
    assert summary.own_files(changes([("facts/notes.txt", 1, 0, "untracked")],
                                     [])) == ""


def test_what_the_retro_added_to_the_change_is_said_as_its_own():
    """the head counts the files and commits the run left, so what the page
    lists past them says whose it is."""
    lines = laid(FILES, STATUS)
    now = changes(FILES + [("README.md", 1, 1, "committed")], STATUS)
    now.update(commits=["f" * 40], log=["fffffff a fact"])
    summary.written_since(lines, now)
    assert lines[2] == HEAD + summary.OWN_FILES + "decisions.md; 1 commit" \
        " more, by the retro."
    first, end = summary.section(lines, "changed")
    assert [l for l in lines[first:end] if l.endswith("(by the retro)")] == [
        "- README.md +1 -1 (committed) (by the retro)"]
    was = list(lines)
    summary.written_since(lines, now)
    assert lines == was


def test_the_end_names_the_records_this_run_wrote_and_no_others():
    """a record an earlier run left is in the changed section too."""
    left = [(f, a, d, "untracked, " + summary.BEFORE_RUN)
            for f, a, d, _ in FILES[3:] + FACTS]
    for files, said in ((FILES + FACTS, ["decisions.md, facts/"]),
                        (FILES[:3] + left, [])):
        page = laid(files, STATUS, "; 2 tests left red.")
        shown = [l for b in render.view(
            NL.join(page[:page.index("## changed")]), "completed",
            record=NL.join(page)) for l in b]
        assert [l.partition("project: ")[2] for l in shown
                if l.startswith("- also changed in the project: ")] == said


def test_a_place_with_no_git_is_left_as_it_was():
    lines = ["# t", "", "changed: not a git checkout, so what changed is not"
             " recorded here.", "", "## changed",
             "- not a git checkout, so what changed is not recorded"]
    was = list(lines)
    summary.written_since(lines, {"git": False})
    assert lines == was


def test_the_end_still_counts_the_files_the_run_left():
    m = render.CHANGED.match(HEAD + summary.OWN_FILES + "decisions.md.")
    assert m.group(1) == "3 files (SPEC.md, billing.py, test_billing.py)"


def test_a_run_s_page_prints_the_facts_its_retro_wrote(tmp_path, monkeypatch):
    place = rc.a_documented_place(tmp_path)
    code = rc.run_build(tmp_path, monkeypatch, place, rc.TESTER + rc.WORKER
                        + "retro: true" + NL, {
        "tester.md": ({"tests/test_count.py": rc.COUNT}, rc.COUNT_SAID),
        "worker.md": ({"report.py": rc.COUNTED}, rc.WORKER_SAID),
        "retro.md": ({}, rc.block(rc.DOC_REPORT))})
    assert code == 0
    page = (rc.folders()[-1] / "handoff.md").read_text(
        encoding="utf-8").split(NL)
    [said] = [l for l in page if l.startswith("changed: ")]
    assert said.startswith("changed: 2 files (report.py, tests/test_count.py)")
    assert "facts/" in said
    assert "    ?? facts/README.md.md" in page
    first, end = summary.section(page, "changed")
    listed = [l for l in page[first:end] if " +" in l and "facts/" not in l
              and not l.endswith("(by the retro)")]
    assert len(listed) == 2, listed
