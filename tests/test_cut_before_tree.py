"""a leg killed after its last step passed and before it kept its work's
tree is cut off in its end all the same: it reads failed saying every step
passed, and a resume writes its end instead of finding nothing to run."""
import json
import sys

sys.path.insert(0, ".")
from agentweft.runner import door, manifest, taskstate
from test_run_end_order import (cut_in_its_end, every_step_passed, its_leg,
                                resumed)


def cut_before_its_tree(tmp_path, monkeypatch):
    folder = cut_in_its_end(tmp_path, monkeypatch)
    record = json.loads((folder / manifest.FILE).read_text(encoding="utf-8"))
    record["tree"] = None
    (folder / manifest.FILE).write_text(json.dumps(record), encoding="utf-8")
    return folder


def test_a_leg_killed_before_it_kept_its_tree_reads_every_step_passed(
        tmp_path, monkeypatch):
    folder = cut_before_its_tree(tmp_path, monkeypatch)
    its_leg(folder, monkeypatch, False)
    found = door.status(folder.name)
    assert (found["status"], found["reason"]) == (taskstate.FAILED,
                                                  taskstate.FAULT)
    assert "every step passed" in (found["outcome"] or "")


def test_a_leg_killed_before_it_kept_its_tree_is_finished_by_a_resume(
        tmp_path, monkeypatch, capsys):
    folder = cut_before_its_tree(tmp_path, monkeypatch)
    code, said = resumed(folder, monkeypatch, capsys)
    assert "nothing left to run" not in said
    assert "its end runs now" in said
    assert code == 0
    found = door.status(folder.name)
    assert found["status"] == taskstate.COMPLETED, said
    assert every_step_passed(tmp_path / "runs" / found["leg"])
