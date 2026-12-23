"""the status line names the step at work. it named the last step that had
finished: the recorded run said `at acceptance.md` through the 97 s of its
retro, its longest step, and any step was called by the name of the one
before it."""
import json
import os
import sys
import time
import types

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
import test_record_wall as wall
from agentweft.runner import (door, engine, events, manifest, retro, said,
                              state)
from agentweft.runner.run import Run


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


def asking(tmp_path, monkeypatch):
    """-> (the run's record, what `Run.ask` is called on, the calls made)."""
    record = manifest.Manifest.new(tmp_path / "f-1", "f-1", "f", "f",
                                   ["a.md"], ("d", {}))
    record.save()
    called = []
    monkeypatch.setattr(engine, "call", lambda *a, **k: called.append(
        k["step"]) or engine.Answer("done", False))
    return record, types.SimpleNamespace(
        answers={}, record=record, budget=None, retries=1,
        timeout_for=lambda step: 5), called


class Used:
    going = carry = None


@pytest.mark.parametrize("held", ["a swap refused", pytest.param(
    "a handle", marks=pytest.mark.skipif(os.name != "nt",
                                         reason="windows share modes"))])
def test_a_record_that_cannot_be_written_never_stops_the_call(
        tmp_path, monkeypatch, held):
    record, run, called = asking(tmp_path, monkeypatch)
    path = record.folder / manifest.FILE
    before, free = path.read_bytes(), lambda: None
    if held == "a handle":
        from test_held_handoff import windows_hold

        free = windows_hold(path)
    else:
        def refused(tmp, to):
            raise PermissionError(13, "held", str(to))

        monkeypatch.setattr(manifest, "posix_replaced", refused)
        monkeypatch.setattr(manifest.os, "replace", refused)
    began = time.monotonic()
    try:
        assert Run.ask(run, "p", "a.md", Used())[0] == "done"
    finally:
        free()
        monkeypatch.undo()
    assert called == ["a.md"]
    assert time.monotonic() - began < 2
    assert path.read_bytes() == before
    assert [p.name for p in record.folder.iterdir()] == [manifest.FILE]
    record.save()
    assert manifest.load(record.folder).data["at_work"] == "a.md"


def test_a_record_another_call_of_the_step_changes_never_stops_the_call(
        tmp_path, monkeypatch):
    record, run, called = asking(tmp_path, monkeypatch)
    before = (record.folder / manifest.FILE).read_bytes()

    def changed(*a, **k):
        raise RuntimeError("it changed size as it was read")

    monkeypatch.setattr(manifest.json, "dumps", changed)
    assert Run.ask(run, "p", "a.md", Used())[0] == "done"
    monkeypatch.undo()
    assert called == ["a.md"]
    assert (record.folder / manifest.FILE).read_bytes() == before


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
