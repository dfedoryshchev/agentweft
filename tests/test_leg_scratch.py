"""what a leg makes for its gates while they run (the gate's own copy of the
step's output, the empty bytecode folder) is gone with the leg, killed or
not: it is made in the leg's own folder, which the reaper takes away with
the leg's tree."""
import os
import sys
import time

import pytest

sys.path.insert(0, ".")
from agentweft.runner import door, tree
from test_door_stop import (slow_flow, started_then_killed,  # noqa: F401
                            stop_legs)
import leg_stub

pytestmark = [pytest.mark.usefixtures("operator_home_for_legs"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="a killed leg's tree is the job's to"
                                 " end on Windows, with no reaper")]


def left_in_legs(run):
    """-> the folders the legs folder holds for `run`'s legs."""
    return sorted(p.name for p in tree.folder().iterdir()
                  if p.is_dir() and p.name.startswith(run))


def test_a_leg_killed_in_its_gate_leaves_no_temp_folder(stop_legs,
                                                         monkeypatch):
    tmp_path, watched = stop_legs
    made = tmp_path / "legtmp"
    made.mkdir()
    monkeypatch.setenv("TMPDIR", str(made))
    run = started_then_killed(tmp_path, monkeypatch, watched)
    end = time.monotonic() + 15
    while time.monotonic() < end and [p for p in watched.noted()
                                      if leg_stub.up(p)]:
        time.sleep(0.05)
    assert not [p for p in watched.noted() if leg_stub.up(p)]
    while time.monotonic() < end and (os.listdir(str(made)) or
                                      left_in_legs(run)):
        time.sleep(0.05)
    assert sorted(os.listdir(str(made))) == []
    assert left_in_legs(run) == []


def test_a_leg_that_ends_takes_its_own_folder_away(stop_legs, monkeypatch):
    tmp_path, watched = stop_legs
    made = tmp_path / "legtmp"
    made.mkdir()
    monkeypatch.setenv("TMPDIR", str(made))
    place = slow_flow(tmp_path, monkeypatch, watched)
    got = door.start("f", place=place, detached=True)
    watched.runs.append(got["run"])
    watched.wait("ready")
    door.cancel(got["run"])
    assert tree.ended(got["run"]) is not None
    assert sorted(os.listdir(str(made))) == []
    assert left_in_legs(got["run"]) == []
