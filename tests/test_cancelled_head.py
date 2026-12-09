"""a cancelled run takes no next leg, so its head names no carry-on line: not
the interrupt's "carry on as it is", not a waiting question's "to carry on";
it says the operator's next step is a new run."""
import sys

sys.path.insert(0, ".")
from test_door import asks_then_answers
from test_door_stop import slow_flow, stop_legs  # noqa: F401

from agentweft.runner import door, taskstate

NO_LEG = "a new run"


def carry_lines(head):
    return [l for l in (head or "").split("\n")
            if "--resume" in l or "carry on as it is" in l]


def test_a_run_cancelled_while_it_works_names_no_resume(stop_legs,
                                                        monkeypatch):
    tmp_path, watched = stop_legs
    place = slow_flow(tmp_path, monkeypatch, watched)
    got = door.start("f", place=place, detached=True)
    watched.runs.append(got["run"])
    watched.wait("ready")
    found = door.cancel(got["run"])
    assert found["status"] == taskstate.CANCELLED, found
    assert carry_lines(found["head"]) == [], found["head"]
    assert NO_LEG in found["head"]
    md = (tmp_path / "runs" / got["run"] / "handoff.md").read_text(
        encoding="utf-8")
    assert carry_lines(md) == []


def test_a_run_cancelled_while_it_waits_names_no_resume(stop_legs,
                                                        monkeypatch):
    tmp_path, watched = stop_legs
    asks_then_answers(tmp_path, monkeypatch)
    place = tmp_path / "place"
    place.mkdir()
    got = door.start("f", place=place)
    found = door.status(got["run"])
    assert found["status"] == taskstate.INPUT, found
    assert carry_lines(found["head"])
    found = door.cancel(got["run"])
    assert found["status"] == taskstate.CANCELLED, found
    assert carry_lines(found["head"]) == [], found["head"]
    assert NO_LEG in found["head"]
