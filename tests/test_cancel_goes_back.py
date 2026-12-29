"""a cancelled run gives the place back: once it is closed, a place still on
the run's own branch with no change to a tracked file is switched back to
the branch the run started from, so the next run does not start from the
cancelled one's branch; with changes, it is left where it is and the head
says so. nothing is refused for it."""
import json
import os
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
import front1205
from agentweft.mcp import server
from agentweft.runner import commits, door, manifest, state
from test_golden import git

NL = chr(10)


def on(place):
    return subprocess.run(["git", "-C", str(place), "symbolic-ref", "--short",
                           "HEAD"], capture_output=True, text=True,
                          check=True).stdout.strip()


def a_cancelled_place(tmp_path, monkeypatch):
    at = front1205.load(tmp_path)
    monkeypatch.setattr(state, "RUNS", at.runs)
    kept = commits.load(at.run(front1205.BUILD))
    (at.place / "calc.py").write_text("def total(xs):" + NL
                                      + "    return sum(xs)" + NL,
                                      encoding="utf-8")
    git(at.place, "init", "-q", "-b", kept["was"])
    git(at.place, "add", "-A")
    git(at.place, "commit", "-q", "-m", "start")
    git(at.place, "checkout", "-q", "-b", kept["branch"])
    path = at.run(front1205.BUILD) / manifest.FILE
    record = json.loads(path.read_text(encoding="utf-8"))
    del record["cancelled"]
    path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return at, kept


def head_of(at):
    return (at.run(front1205.BUILD) / "handoff.md").read_text(
        encoding="utf-8").split(NL)[:6]


def test_the_window_started_its_fix_run_on_the_cancelled_runs_branch():
    fixed = json.loads((front1205.RECORDS / front1205.FIX / "commits.json")
                       .read_text(encoding="utf-8"))
    built = json.loads((front1205.RECORDS / front1205.BUILD / "commits.json")
                       .read_text(encoding="utf-8"))
    assert fixed["was"] == built["branch"] == "agentweft/" + front1205.BUILD


def test_a_closed_cancel_switches_a_clean_place_back(tmp_path, monkeypatch):
    at, kept = a_cancelled_place(tmp_path, monkeypatch)
    door.closed_on(at.run(front1205.BUILD), {
        "by": "operator:cli", "at": "2026-12-05T13:07:34Z", "proof": "job"})
    assert on(at.place) == kept["was"]
    record = manifest.load(at.run(front1205.BUILD))
    assert record.data["cancelled"]["place"] == "back on " + kept["was"]
    assert any("back on " + kept["was"] in l for l in head_of(at))


CLOSED = {"by": "operator:cli", "at": "2026-12-05T13:07:34Z", "proof": "job"}


def test_a_branch_holding_the_runs_commits_is_never_left(tmp_path,
                                                         monkeypatch):
    at, kept = a_cancelled_place(tmp_path, monkeypatch)
    (at.place / "new.py").write_text("x = 1" + NL, encoding="utf-8")
    (at.place / "calc.py").write_text("edited beside the run" + NL,
                                      encoding="utf-8")
    git(at.place, "add", "-A")
    git(at.place, "commit", "-q", "-m", "wip(build-feature): coder.md")
    door.closed_on(at.run(front1205.BUILD), dict(CLOSED))
    assert on(at.place) == kept["branch"]
    assert (at.place / "new.py").read_text(encoding="utf-8") == "x = 1" + NL
    assert (at.place / "calc.py").read_text(encoding="utf-8") == \
        "edited beside the run" + NL
    said = manifest.load(at.run(front1205.BUILD)).data["cancelled"]["place"]
    assert said.startswith("left on " + kept["branch"])
    assert "calc.py" in said and "new.py" in said
    assert any(said in l for l in head_of(at))


def test_a_second_closer_writes_nothing_over_the_first(tmp_path,
                                                       monkeypatch):
    at, kept = a_cancelled_place(tmp_path, monkeypatch)
    folder = at.run(front1205.BUILD)
    real = commits.back

    def slow_back(f, place):
        said = real(f, place)
        first = manifest.load(folder)
        first.data["cancelled"] = dict(CLOSED, place=said)
        first.save()
        return real(f, place)

    journal = at.runs / "journal.md"

    def lines():
        return journal.read_text(encoding="utf-8").count(NL) \
            if journal.is_file() else 0

    before = lines()
    monkeypatch.setattr(commits, "back", slow_back)
    door.closed_on(folder, dict(CLOSED))
    record = manifest.load(folder)
    assert record.data["cancelled"]["place"] == "back on " + kept["was"]
    assert lines() == before


def test_a_place_left_is_said_with_no_handoff_written(tmp_path,
                                                      monkeypatch):
    at, kept = a_cancelled_place(tmp_path, monkeypatch)
    (at.place / "new.py").write_text("x = 1" + NL, encoding="utf-8")
    git(at.place, "add", "-A")
    git(at.place, "commit", "-q", "-m", "wip(build-feature): coder.md")
    (at.run(front1205.BUILD) / "handoff.md").unlink()
    door.closed_on(at.run(front1205.BUILD), dict(CLOSED))
    found = door.status(front1205.BUILD)
    assert found["status"] == "cancelled"
    assert found["place"].startswith("left on " + kept["branch"])
    assert "new.py" in found["place"]
    assert server.view(found)["place"] == found["place"]


def test_what_git_said_of_the_place_is_redacted(tmp_path, monkeypatch):
    at, kept = a_cancelled_place(tmp_path, monkeypatch)
    key = "sk-ant-" + "x" * 24
    monkeypatch.setattr(commits, "back", lambda folder, place:
                        "left on " + kept["branch"] + ": fatal: " + key)
    door.closed_on(at.run(front1205.BUILD), dict(CLOSED))
    found = door.status(front1205.BUILD)
    assert key not in found["place"]
    assert key not in json.dumps(
        manifest.load(at.run(front1205.BUILD)).data)
    assert not any(key in l for l in head_of(at))


def test_a_place_with_changes_is_left_and_the_head_says_so(tmp_path,
                                                          monkeypatch):
    at, kept = a_cancelled_place(tmp_path, monkeypatch)
    (at.place / "calc.py").write_text("changed" + NL, encoding="utf-8")
    door.closed_on(at.run(front1205.BUILD), {
        "by": "operator:cli", "at": "2026-12-05T13:07:34Z", "proof": "job"})
    assert on(at.place) == kept["branch"]
    said = manifest.load(at.run(front1205.BUILD)).data["cancelled"]["place"]
    assert said.startswith("left on " + kept["branch"])
    assert any(said in l for l in head_of(at))


def test_a_commits_record_nested_too_deep_leaves_the_close_whole(
        tmp_path, monkeypatch):
    at, kept = a_cancelled_place(tmp_path, monkeypatch)
    (at.run(front1205.BUILD) / commits.FILE).write_bytes(b"[" * 200000)
    door.closed_on(at.run(front1205.BUILD), dict(CLOSED))
    assert on(at.place) == kept["branch"]
    assert "cancelled" in manifest.load(at.run(front1205.BUILD)).data


@pytest.mark.parametrize("started_by", ["a verb", "a terminal"])
def test_a_place_another_run_works_in_by_then_is_not_switched_under_it(
        tmp_path, monkeypatch, started_by):
    at, kept = a_cancelled_place(tmp_path, monkeypatch)
    # the run waited on an answer, so another one could start in its place
    if started_by == "a verb":
        door.hold(at.place, "other-1", os.getpid())
    else:
        manifest.Manifest.new(at.runs / "other-1", "other-1", "other",
                              "other", ["a.md"], ("d", {}),
                              workdir=str(at.place)).save()
    door.closed_on(at.run(front1205.BUILD), dict(CLOSED))
    assert on(at.place) == kept["branch"]
    said = manifest.load(at.run(front1205.BUILD)).data["cancelled"]["place"]
    assert said.endswith(": other-1 works there now")
