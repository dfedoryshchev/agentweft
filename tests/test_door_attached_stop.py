"""a leg started attached (`door.start` or a verb that waits on it) whose
caller is interrupted is asked to stop as a ctrl-c asks it, and is waited
for, so it ends its calls, removes what it made and writes its end."""
import os
import signal
import sys
import threading

import pytest

sys.path.insert(0, ".")
from agentweft.runner import door, tree
import leg_stub
from test_door_stop import slow_flow, stop_legs  # noqa: F401

pytestmark = [pytest.mark.usefixtures("operator_home_for_legs"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="a ctrl-c is sent to one thread on"
                                 " POSIX only")]


def interrupted_in_its_gate(tmp_path, monkeypatch, watched):
    """-> (run, its place, the leg's temp folder): a leg started attached,
    its caller interrupted once the leg's gate is up."""
    place = slow_flow(tmp_path, monkeypatch, watched)
    made = tmp_path / "legtmp"
    made.mkdir()
    monkeypatch.setenv("TMPDIR", str(made))

    def interrupt():
        watched.wait("ready")
        signal.pthread_kill(threading.main_thread().ident, signal.SIGINT)

    threading.Thread(target=interrupt, daemon=True).start()
    with pytest.raises(KeyboardInterrupt):
        door.start("f", place=place)
    [said] = list(tree.folder().glob("*.tree.json"))
    run = said.name[:-len(".tree.json")]
    watched.runs.append(run)
    return run, place, made


def test_an_attached_leg_whose_caller_is_interrupted_writes_its_end(
        stop_legs, monkeypatch):
    tmp_path, watched = stop_legs
    run, place, made = interrupted_in_its_gate(tmp_path, monkeypatch,
                                               watched)
    assert tree.ended(run) is not None
    assert tree.empty(run) is True
    assert not [p for p in watched.noted() if leg_stub.up(p)]
    assert door.in_progress(place) is None
    assert not door.hold_path(place).exists()


def test_an_attached_leg_whose_caller_is_interrupted_leaves_no_temp_folder(
        stop_legs, monkeypatch):
    tmp_path, watched = stop_legs
    run, place, made = interrupted_in_its_gate(tmp_path, monkeypatch,
                                               watched)
    assert sorted(os.listdir(str(made))) == []
