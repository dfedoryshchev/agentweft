"""the status line names the step at work. it named the last step that had
finished: the recorded run said `at acceptance.md` through the 97 s of its
retro, its longest step, and any step was called by the name of the one
before it."""
import json
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
import test_record_wall as wall
from agentweft.runner import (door, engine, events, manifest, retro, said,
                              state)


class Watched:
    """a monkeypatch that asks for the run's two lines inside each call the
    run makes, as a session polling it does."""

    def __init__(self, monkeypatch):
        self.monkeypatch, self.lines = monkeypatch, []

    def __getattr__(self, name):
        return getattr(self.monkeypatch, name)

    def setattr(self, target, name, *value):
        if target is engine and name == "call":
            value = (self.watching(value[0]),)
        self.monkeypatch.setattr(target, name, *value)

    def watching(self, call):
        def watched(prompt, **kw):
            [run] = [p.name for p in state.RUNS.iterdir()
                     if (p / manifest.FILE).is_file()]
            found = {"run": run, "status": "working"}
            self.lines.append((kw["step"], said.status_line(run, found),
                               said.progress(found)))
            return call(prompt, **kw)
        return watched


def test_each_step_is_named_while_it_works(tmp_path, monkeypatch):
    monkeypatch.setenv(events.ON, "1")
    watched = Watched(monkeypatch)
    _, record = wall.ran(tmp_path, watched)
    assert [s for s, _, _ in watched.lines] == ["tester.md", "worker.md",
                                                retro.STEP]
    for step, line, progress in watched.lines:
        assert " | at " + step in line, line
        assert ", at " + step + ", " in progress, progress


def test_a_run_that_ended_names_the_step_its_events_do(tmp_path):
    record = manifest.Manifest.new(state.RUNS / "f-1", "f-1", "f", "f",
                                   ["a.md", "b.md"], ("d", {}))
    record.data["at_work"] = "b.md"
    record.save()
    (record.folder / events.FILE).write_text(json.dumps(
        {"seq": 1, "type": events.STEP_FINISHED, "step": "a.md"}) + "\n",
        encoding="utf-8")
    assert said.step_now("f-1") == "b.md"
    record.finish()
    record.save()
    assert door.newest("f-1") and said.step_now("f-1") == "a.md"
