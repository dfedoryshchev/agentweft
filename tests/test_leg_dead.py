"""a leg that died without saving its stop reads failed / fault on every
reader: status (what tasks/get polls), the JSON face and the place check
share one function, so none of them says working for a run no one works
on. no process is started here."""
import sys

sys.path.insert(0, ".")
from agentweft.runner import door, manifest, taskstate


def test_one_function_reads_a_dead_leg():
    assert taskstate.of_leg("working", None, False) == ("failed", "fault")
    assert taskstate.of_leg("working", None, None) == ("working", None)
    assert taskstate.of_leg("working", None, True) == ("working", None)
    assert taskstate.of_leg("input_required", None, False) == (
        "input_required", None)


def test_status_of_a_dead_leg_is_failed_not_working(tmp_path, monkeypatch):
    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    record = manifest.Manifest.new(tmp_path / "runs" / "f-1", "f-1", "f",
                                   "f", ["a.md"], ("d", {}),
                                   workdir=str(tmp_path))
    record.save()
    door.kept("f-1").parent.mkdir(parents=True, exist_ok=True)
    door.write_leg("f-1", {"pid": 4242, "apart": "session"})
    monkeypatch.setattr(door, "alive", lambda pid: False)
    found = door.status("f-1")
    assert (found["status"], found["reason"], found["alive"]) == (
        "failed", "fault", False)
    assert found["exit"] == taskstate.exit_of("failed", "fault")
    assert door.in_progress(tmp_path) is None
    monkeypatch.setattr(door, "alive", lambda pid: True)
    assert door.status("f-1")["status"] == "working"
    assert door.in_progress(tmp_path) == "f-1"
