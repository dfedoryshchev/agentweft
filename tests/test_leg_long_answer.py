"""a pasted answer of any length reaches the leg: it goes in a file beside
the leg's record, byte for byte the string `--answer` would have carried,
never on the command line; a task goes the same way and leaves nothing in
the system's temp folder. no process is started here."""
import os
import sys

sys.path.insert(0, ".")
from agentweft.runner import door, question, ruling


def test_a_long_answer_goes_in_a_file_byte_for_byte(tmp_path, monkeypatch):
    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    q = question.shaped("f-1", question.NEEDS, "worker", "worker.md",
                        "which colour?", [question.ANSWER], None)
    monkeypatch.setattr(door.result, "of_run", lambda run: {
        "status": "input_required", "questions": [q], "flow": "f",
        "run": "f-1"})

    class Record:
        data = {"workdir": "", "stopped": {"why": ""}}
        folder = tmp_path / "runs" / "f-1"

    monkeypatch.setattr(door, "newest", lambda run: tmp_path / "runs" / run)
    monkeypatch.setattr(door.manifest, "load", lambda folder: Record())
    monkeypatch.setattr(door, "flow_args", lambda: [])
    seen = []
    monkeypatch.setattr(door, "spawn", lambda argv, run_id, env, detached:
                        seen.append(argv) or 4242)
    text = "blue " + "x" * 40000 + " " + chr(233)
    door.answer("f-1", question.ANSWER, text, detached=True)
    [argv] = seen
    assert "--answer" not in argv
    path = argv[argv.index("--answer-file") + 1]
    assert open(path, "rb").read().decode("utf-8") == question.compose(
        q, question.ANSWER, text)
    said, wrong = ruling.answer_of(["--answer-file", path])
    assert (said, wrong) == (question.compose(q, question.ANSWER, text), "")


def test_a_task_goes_beside_the_leg_not_in_the_temp_folder(tmp_path,
                                                           monkeypatch):
    import tempfile

    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(door, "flow_args", lambda: [])
    monkeypatch.setattr(tempfile, "mkstemp", lambda *a, **k: (_ for _ in ())
                        .throw(AssertionError("a temp file")))
    seen = []
    monkeypatch.setattr(door, "spawn", lambda argv, run_id, env, detached:
                        seen.append(argv) or 4242)
    task = "paint it " + chr(233)
    got = door.start("f", task=task, detached=True)
    [argv] = seen
    path = argv[argv.index("--task-file") + 1]
    assert os.path.dirname(path) == str(tmp_path / "runs" / ".legs")
    assert os.path.basename(path).startswith(got["run"])
    assert open(path, "rb").read().decode("utf-8") == task
