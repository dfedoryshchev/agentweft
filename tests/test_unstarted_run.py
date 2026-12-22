"""a run whose first leg was killed before it wrote anything is the same
run to every verb: status reads it failed, so resume and answer refuse it
as a run that is there, and events prints none of its events, rather than
each saying there is no run of that name."""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.runner import cli, door, taskstate
from test_door_stop import slow_flow, stop_legs  # noqa: F401
import leg_stub

pytestmark = pytest.mark.usefixtures("operator_home_for_legs")


@pytest.fixture
def unstarted(stop_legs, monkeypatch):
    """-> the run of a verb-started leg killed while it was held before it
    began, so it wrote no folder of its own."""
    tmp_path, watched = stop_legs
    place = slow_flow(tmp_path, monkeypatch, watched)
    hold = tmp_path / "hold"
    monkeypatch.setenv("LEG_HOLD", str(hold))
    got = door.start("f", place=place, detached=True)
    run = got["run"]
    watched.runs.append(run)
    seen = Path(str(hold) + ".seen")
    end = time.monotonic() + 30
    while not seen.exists():
        assert time.monotonic() < end
        time.sleep(0.05)
    leg_stub.put_down(got["pid"])
    while leg_stub.up(got["pid"]):
        assert time.monotonic() < end
        time.sleep(0.05)
    door.reap()
    assert not (Path(door.state.RUNS) / run).exists()
    assert door.status(run)["status"] == taskstate.FAILED
    return run


def test_resume_refuses_a_run_that_never_started_as_one_that_is_there(
        unstarted):
    with pytest.raises(ValueError) as said:
        door.resume(unstarted)
    assert "no run called" not in str(said.value)
    assert "nothing to carry on" in str(said.value)


def test_answer_refuses_a_run_that_never_started_as_one_that_is_there(
        unstarted):
    with pytest.raises(ValueError) as said:
        door.answer(unstarted, "answer", "blue")
    assert "no run called" not in str(said.value)
    assert "not waiting on a question" in str(said.value)


def test_events_of_a_run_that_never_started_prints_none(unstarted,
                                                        monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["agentweft", "events", unstarted])
    assert cli.entrypoint() == 0
    assert capsys.readouterr().out == ""
