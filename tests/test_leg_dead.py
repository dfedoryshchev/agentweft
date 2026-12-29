"""a leg that died without saving its stop reads failed / fault on every
reader: status (what tasks/get polls), the JSON face and the place check
share one function, so none of them says working for a run no one works
on. no process is started here."""
import sys

import pytest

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
    monkeypatch.setattr(door, "alive", lambda pid, born=None: False)
    found = door.status("f-1")
    assert (found["status"], found["reason"], found["alive"]) == (
        "failed", "fault", False)
    assert found["exit"] == taskstate.exit_of("failed", "fault")
    assert door.in_progress(tmp_path) is None
    monkeypatch.setattr(door, "alive", lambda pid, born=None: True)
    assert door.status("f-1")["status"] == "working"
    assert door.in_progress(tmp_path) == "f-1"


def test_a_leg_with_no_folder_yet_reads_from_its_pid_and_its_output(
        tmp_path, monkeypatch):
    import json

    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    assert door.unstarted("f-2") is None
    assert door.unstarted("../f-2") is None
    door.kept("f-2").parent.mkdir(parents=True, exist_ok=True)
    door.write_leg("f-2", {"pid": 4242, "apart": "group", "argv": ["f"]})
    monkeypatch.setattr(door, "alive", lambda pid, born=None: True)
    up = door.unstarted("f-2")
    assert (up["status"], up["run"], up["alive"]) == ("working", "f-2", True)
    monkeypatch.setattr(door, "alive", lambda pid, born=None: False)
    gone = door.unstarted("f-2")
    assert gone["status"] == "failed" and "before it wrote" in gone["head"]
    said = {"type": "result", "status": "failed", "reason": "could_not_start",
            "head": "f takes a task"}
    out = door.kept("f-2").parent / "f-2.out"
    out.write_text("noise\n" + json.dumps(said) + "\n", encoding="utf-8")
    read = door.unstarted("f-2")
    assert (read["head"], read["alive"]) == ("f takes a task", False)


@pytest.mark.parametrize("wrong", [
    {"stopped": "x"}, {"stopped": {"step": "a.md", "cause": None}},
    {"stopped": {"step": "a.md", "cause": "a-cause-not-named-here"}},
    {"stopped": {"step": "a.md", "cause": ["parked"]}},
    {"origin": 5}, {"resumes": ["f-0"]}],
    ids=["stopped a word", "no cause", "a cause of a newer version",
         "a cause that is a list", "origin", "resumes"])
def test_a_record_of_the_wrong_shape_costs_only_its_own_run(
        tmp_path, monkeypatch, wrong):
    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(door, "up", lambda leg: True)
    bad = manifest.Manifest.new(tmp_path / "runs" / "f-1", "f-1", "f", "f",
                                ["a.md"], ("d", {}), workdir=str(tmp_path))
    bad.data["state"] = manifest.STOPPED
    bad.data["stopped"] = {"step": "a.md", "cause": "gate failed",
                           "why": "red"}
    bad.data.update(wrong)
    bad.save()
    place = tmp_path / "place"
    place.mkdir()
    manifest.Manifest.new(tmp_path / "runs" / "g-1", "g-1", "g", "g",
                          ["a.md"], ("d", {}), workdir=str(place)).save()
    assert door.working() == {place.resolve(): "g-1"}
    assert door.holds() == {place.resolve(): ("g-1", "working")}
    assert door.status("h-1") is None
    assert door.status("g-1")["status"] == "working"
    found = door.status("f-1")
    assert found["status"] == "failed"
    assert found["reason"] == ("record" if "stopped" in wrong else "gate")
