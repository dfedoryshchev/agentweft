"""a fanned step stops with its leg: once the leg is asked, every worker's
call ends its process tree, the tasks not begun are dropped, and the fan's
own thread raises the stop within a poll, so the leg ends by itself and
nothing has to be killed; the tasks that finished stay written down for
the next leg. a leg that heard the ask where it was swallowed is still
saved as interrupted at its end."""
import sys
import threading
import time

import pytest

sys.path.insert(0, ".")
from agentweft.runner import (engine, fan, fanout, handoff, manifest, prompts,
                              stopping, stops, tree)

import leg_stub
from test_path_safety import Full


@pytest.fixture
def legs(tmp_path):
    started = []

    def start(what, **kw):
        leg = leg_stub.Leg(tmp_path, what, **kw)
        started.append(leg)
        return leg

    yield start
    for leg in started:
        leg.end()
    for leg in started:
        assert leg.lies == [], leg.lies


def test_a_leg_asked_in_a_fan_stops_with_every_worker_s_tree(legs):
    leg = legs("listen fan")
    leg.wait("ready")
    workers = leg.pids("worker")
    assert len(workers) == 3
    asked_at = time.monotonic()
    stopping.ask(leg.leg, "operator:cli")
    assert leg.proc.wait(10) == 130, leg.said()
    assert time.monotonic() - asked_at < 8
    assert leg.saw("asked") and not leg.saw("finished")
    assert leg.all_gone(5)
    assert tree.ended(leg.leg)["proof"] == (
        tree.JOB if sys.platform == "win32" else tree.SESSION)


class Fanned(object):
    fan = "work.md"
    workdir = None
    constraints = []
    questions = []

    def __init__(self, folder):
        self.folder = folder
        self.produced = {}
        self.begun = []

    def role_for(self, step):
        return "worker"

    def width_for(self, step):
        return 2

    def rulings(self):
        return []

    def step(self, step, previous=None, extra="", task=None):
        self.begun.append(task)
        if task == 1:
            return handoff.Handoff("worker", "done 1")
        while True:
            # a worker's call waiting on its process, as tree.run waits
            stopping.check()
            time.sleep(0.02)


def a_plan(n):
    return handoff.Handoff("planner", "\n".join(
        fan.TASK + " " + str(i) + "\n" + fan.FILES + "\n- f" + str(i) + ".py\n"
        for i in range(1, n + 1)))


def test_the_fan_raises_the_stop_drops_what_has_not_begun_and_keeps_what_is_done(
        tmp_path, monkeypatch):
    monkeypatch.setattr(fan, "hashes", lambda *a, **k: {})
    folder = tmp_path / "runs" / "f-1"
    manifest.Manifest.new(folder, "f-1", "f", "f", ["work.md"],
                          ("d", {})).save()
    run = Fanned(folder)

    def ask_once_one_is_done():
        end = time.monotonic() + 10
        while not manifest.tasks_done(folder, "work.md") and \
                time.monotonic() < end:
            time.sleep(0.02)
        stopping.halt()

    t = threading.Thread(target=ask_once_one_is_done)
    t.start()
    began = time.monotonic()
    with pytest.raises(stopping.Asked):
        fanout.run_fanout(run, a_plan(5))
    t.join(5)
    assert time.monotonic() - began < 8
    assert [k[0] for k in manifest.tasks_done(folder, "work.md")] == [1]
    assert 5 not in run.begun or len(run.begun) < 5


def test_a_fan_not_asked_runs_every_task_and_raises_a_worker_s_error_in_order(
        tmp_path, monkeypatch):
    monkeypatch.setattr(fan, "hashes", lambda *a, **k: {})

    class Wrong(Fanned):
        def step(self, step, previous=None, extra="", task=None):
            self.begun.append(task)
            if task in (2, 3):
                raise ValueError("task " + str(task))
            return handoff.Handoff("worker", "done " + str(task))

    run = Wrong(None)
    with pytest.raises(ValueError, match="task 2"):
        fanout.run_fanout(run, a_plan(3))
    assert sorted(run.begun) == [1, 2, 3]
    run = Wrong(None)
    run.step = lambda step, previous=None, extra="", task=None: \
        handoff.Handoff("worker", "done " + str(task))
    out = fanout.run_fanout(run, a_plan(3))
    assert out.output == "done 1\n\ndone 2\n\ndone 3"


NL = chr(10)


def three_steps(tmp_path, monkeypatch):
    d = tmp_path / "flows" / "three"
    d.mkdir(parents=True)
    body = "name: three" + NL + "steps:" + NL
    for role in ("a", "b", "c"):
        body = body + "  - role: " + role + NL + "    prompt: " + role \
            + ".md" + NL
        (d / (role + ".md")).write_text("you are " + role + "." + NL,
                                        encoding="utf-8")
    (d / "flow.yaml").write_text(body, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(sys, "argv", ["run.py", "three", "--force"])


def the_record(tmp_path):
    [folder] = [p for p in (tmp_path / "runs").iterdir() if p.is_dir()
                and not p.name.startswith(".")]
    return manifest.load(folder)


def test_a_leg_whose_stop_was_swallowed_is_saved_as_interrupted(
        tmp_path, monkeypatch):
    three_steps(tmp_path, monkeypatch)
    calls = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        # refused once the leg is asked, as tree.run refuses a start
        stopping.check()
        calls.append(step)
        if len(calls) == 1:
            # the ask is heard inside step a's call, which swallows it and
            # returns its answer
            stopping.halt()
        return "done by " + str(step) + NL, False

    monkeypatch.setattr(engine, "call", fake_call)
    engine.main()
    record = the_record(tmp_path)
    assert len(calls) == 1
    assert record.data["state"] == manifest.STOPPED
    assert record.data["stopped"]["cause"] == stops.INTERRUPT
    assert record.data["outcome"] == stops.outcome(stops.INTERRUPT)
    assert not stopping.STOP.is_set()


def test_an_ask_heard_after_the_run_finished_leaves_it_finished(
        tmp_path, monkeypatch):
    three_steps(tmp_path, monkeypatch)
    calls = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        stopping.check()
        calls.append(step)
        return "done by " + str(step) + NL, False

    monkeypatch.setattr(engine, "call", fake_call)
    real_finish = manifest.Manifest.finish

    def finish_then_ask(self, *a, **k):
        # the ask lands once the record says finished, as it does during
        # the retro, which runs after that
        out = real_finish(self, *a, **k)
        stopping.halt()
        return out

    monkeypatch.setattr(manifest.Manifest, "finish", finish_then_ask)
    assert engine.main() == stops.EXIT_OK
    record = the_record(tmp_path)
    assert len(calls) == 3
    assert record.data["state"] == manifest.FINISHED
    assert record.data.get("stopped") is None
    assert not stopping.STOP.is_set()


def test_where_a_fan_started_is_kept_whole_when_the_disk_fills(tmp_path,
                                                               monkeypatch):
    folder = tmp_path / "run"
    was = {"a.py": "0" * 64, "b.py": "1" * 64}
    fan.save(folder, was)
    with monkeypatch.context() as m:
        Full(m)
        with pytest.raises(OSError):
            fan.save(folder, {"c.py": "2" * 64})
    assert fan.load(folder) == was
    assert sorted(p.name for p in folder.iterdir()) == [fan.FILE]


@pytest.mark.parametrize("held", ["[]", '"x"', "7", '{"a.py": 1}',
                                  "[" * 200000],
                         ids=["a list", "a string", "a number",
                              "a file with no hash", "nested too deep"])
def test_where_a_fan_started_in_a_shape_never_written_is_no_start(tmp_path,
                                                                  held):
    (tmp_path / fan.FILE).write_text(held, encoding="utf-8")
    assert fan.load(tmp_path) is None


def test_a_file_listed_with_a_note_or_on_one_line_is_named_by_its_task():
    [one, two, three] = fan.tasks("\n".join([
        "TASK: add the case", "FILES:", "- src/a.py (the parser)",
        "- `src/b c.py`: a new test", "- src/d.py - new",
        "- docs/e (1).md", "", "TASK: rename it",
        "FILES: src/a.py, `src/f.py` and nothing else", "",
        "TASK: only look", "FILES: none"]))
    for path in ("src/a.py", "src/b c.py", "src/d.py", "docs/e (1).md"):
        assert one.names(path), path
    assert two.names("src/a.py") and two.names("src/f.py")
    assert not one.names("src/f.py") and not three.names("src/a.py")
    # the two that share a file go one after another
    assert [[t.n for t in r] for r in fan.turns([one, two, three])] == [
        [1, 2], [3]]


def test_a_task_that_lists_none_with_a_note_shares_a_run_with_no_other():
    found = fan.tasks("\n".join([
        "TASK: read the parser", "FILES:", "- none (read only)", "",
        "TASK: read the docs", "FILES: none (docs)", "",
        "TASK: say what is new", "FILES:", "- None"]))
    assert [t.files for t in found] == [(), (), ()]
    assert [[t.n for t in r] for r in fan.turns(found)] == [[1], [2], [3]]
