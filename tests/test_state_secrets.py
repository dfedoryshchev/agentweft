"""the state a leg hands to the one that picks it up (`rulings.json`) keeps a
test file that may hold a secret by its hash, and the later leg reads its bytes
from the place while they are the same, else says the lost test was not run."""
import json
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft import runner
from agentweft.guardrails import rulings, snapshot
from agentweft.runner import asking, state, undone
from test_commit_modes import read
from test_commits_never import code_written, leg
from test_record_secrets import (ID, LOGIN, REL, holders, place,  # noqa: F401
                                 red_written)


class Leg(object):
    """what `undone` and `asking.keep_state` read of a run in `place`."""

    def __init__(self, place, folder, start):  # noqa: F811
        self.workdir, self.start = place, start
        self.kept = rulings.Kept(place)
        self.kept.keep_in(folder)
        self.produced = {}

    def writes_for(self, step):
        return "tests"


def picked_up(place, tmp_path, now=None):  # noqa: F811
    """-> the leg that picks up one whose tester added `test_count`, the
    file holding `now` since."""
    first = Leg(place, tmp_path / "one", snapshot.take(place))
    red_written(place)
    assert undone.written(first, "tester.md")
    asking.keep_state(first)
    if now is not None:
        (place / REL).write_text(now, encoding="utf-8")
    second = Leg(place, tmp_path / "two", first.start)
    second.kept.carry(tmp_path / "one")
    asking.carry_state(second)
    asking.keep_state(second)
    return second


def test_the_state_a_leg_hands_on_holds_no_text_of_a_file_with_a_login(
        tmp_path, place):  # noqa: F811
    picked_up(place, tmp_path)
    for name in ("one", "two"):
        said = json.loads(read(tmp_path / name / rulings.FILE))
        assert said["state"]["written_red"][ID] == {
            "file": REL, "step": "tester.md",
            "sha256": snapshot._sha((place / REL).read_bytes())}
        assert holders(tmp_path / name) == []


def test_a_test_lost_in_the_leg_that_still_held_its_file_is_run(
        tmp_path, place):  # noqa: F811
    second = picked_up(place, tmp_path)
    (place / REL).write_text(LOGIN, encoding="utf-8")
    [(test, step, did)] = undone.lost(second, runner.config("fix-with-test"))
    assert (test, step) == (ID, "tester.md") and did.startswith("red")


@pytest.mark.parametrize("stopped", [False, True])
def test_a_test_lost_between_two_legs_is_said_and_not_run(
        tmp_path, place, stopped):  # noqa: F811
    second = picked_up(place, tmp_path, now=LOGIN)
    assert not hasattr(second, "state_unread")
    assert undone.lost(second, runner.config("fix-with-test"),
                       stopped=stopped) == [
        (ID, "tester.md", "not run: " + undone.NO_TEXT)]


@pytest.mark.parametrize("entry", [
    {"file": REL, "step": "tester.md"},
    {"file": REL, "step": "tester.md", "bytes": 1},
    {"file": REL, "step": "tester.md", "sha256": None}])
def test_an_entry_with_neither_a_text_nor_a_hash_is_not_read(
        tmp_path, place, entry):  # noqa: F811
    run = Leg(place, tmp_path / "one", None)
    run.kept.state = {"written_red": {ID: entry}}
    asking.carry_state(run)
    assert "could not be read" in run.state_unread


def test_a_run_whose_test_file_holds_a_login_is_picked_up_and_ends(
        tmp_path, monkeypatch, place):  # noqa: F811
    (place / REL).unlink()
    _, _, first = leg(tmp_path, monkeypatch, place, {
        "tester.md": red_written, "worker.md": lambda p: ""})
    code, sent, second = leg(tmp_path, monkeypatch, place, {
        "worker.md": code_written}, "--resume", first.name)
    assert (code, [step for step, _ in sent]) == (0, ["worker.md"])
    assert json.loads(read(first / rulings.FILE))["state"]["written_red"]
    assert holders(state.RUNS) == []
