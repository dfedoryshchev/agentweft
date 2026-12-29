"""a snapshot a js test runner keeps beside its tests is part of the test.

`toMatchSnapshot` holds what a test expects in `__snapshots__/<file>.snap`, so
a start test is weakened by an edit there as by one in the test itself.
"""
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import snapshot, testedits

NL = chr(10)
SNAP = "tests/__snapshots__/sum.test.ts.snap"
HEAD = "// Vitest Snapshot v1, https://vitest.dev/guide/snapshot.html" + NL
ADDS = NL + "exports[`adds 1`] = `3`;" + NL
FILES = {"tests/sum.test.ts": "test('adds', () => {})" + NL,
         SNAP: HEAD + ADDS}


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.name=t", "-c",
                    "user.email=t@t", "-c", "commit.gpgsign=false"]
                   + list(args), capture_output=True, check=True)


def put(place, rel, text):
    (place / rel).parent.mkdir(parents=True, exist_ok=True)
    (place / rel).write_text(text, encoding="utf-8", newline="")


@pytest.fixture
def place(tmp_path):
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "core.autocrlf", "false")
    for rel, text in FILES.items():
        put(tmp_path, rel, text)
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "start")
    return tmp_path


def edits(start):
    return [(e.path, [how for _, how in e.items], e.added)
            for e in testedits.changes(start)]


def test_a_rewritten_snapshot_of_a_start_test_is_a_change_to_it(place):
    start = snapshot.take(place)
    put(place, SNAP, HEAD + ADDS.replace("3", "4"))
    assert edits(start) == [(SNAP, ["1 line removed or rewritten"], 0)]


def test_a_deleted_snapshot_of_a_start_test_is_a_change_to_it(place):
    start = snapshot.take(place)
    (place / SNAP).unlink()
    assert edits(start) == [(SNAP, [testedits.DELETED], 0)]


def test_a_snapshot_added_to_the_file_is_the_runs_own(place):
    start = snapshot.take(place)
    put(place, SNAP, HEAD + ADDS + NL + "exports[`takes 1`] = `1`;" + NL)
    assert [how for _, how, _ in edits(start)] == [[]]


def test_a_new_snapshot_file_is_a_test_change_and_no_test_to_run(place):
    start = snapshot.take(place)
    rel = "tests/__snapshots__/new.test.ts.snap"
    put(place, rel, HEAD)
    assert edits(start) == []
    assert start.product_changed() == []
    assert [r for r, _ in start.test_changes()] == [rel]
    assert start.new_test_ids() == []


@pytest.mark.parametrize("rel, read", [
    (SNAP, True), ("src/__snapshots__/a b.test.tsx.snap", True),
    ("src/[id]/__snapshots__/a.snap", True),
    ("tests/data/rows.snap", False), ("tests/__snapshots__/notes.md", False),
    ("tests/my__snapshots__/a.snap", False),
])
def test_only_a_snap_file_in_a_snapshots_folder_is_read(rel, read):
    assert testedits.reads(rel) is read
