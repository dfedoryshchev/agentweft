"""a run says it ended only once it has: its end is the last event of each
leg and of the run, and no reader sees it completed while its acceptance
checks or its retro still run, or before its head, its handoff and its
whole spend are written."""
import json
import os
import subprocess
import sys
import time

import pytest

sys.path.insert(0, ".")
import front1205
from agentweft.mcp import server
from agentweft.providers import cli_provider, fake_provider
from agentweft.runner import (acceptance, door, engine, events, leftred,
                              manifest, prompts, result, resume, state,
                              stopping, taskstate)
from agentweft.runner.loop import LEFT_RED
from test_fix_with_test_flow import (BROKEN, FIXED, FLOWS, NL, PATCHER, RETRO,
                                     TEST, WORKER)

NEEDS = ("NEEDS: should add round a float sum, or keep it as it is?" + NL
         + "TEST: tests/test_calc.py::test_add" + NL)


def test_the_windows_records_hold_both_ends_out_of_order(tmp_path):
    at = front1205.load(tmp_path)
    late = events.out_of_order(front1205.FIX, runs=at.runs)
    assert [(e["seq"], e["type"], e["step"]) for e in late] == [
        (14, events.GATE_RESULT, "patcher.md"),
        (27, events.STEP_FINISHED, "retro.md")]


def test_the_window_was_told_completed_before_the_run_ended(tmp_path):
    at = front1205.load(tmp_path)
    told = [u for u in front1205.lines(at.window / "utterances.jsonl")
            if "<status>completed</status>" in u["prompt"]]
    [ended] = [e for e in events.of_run(front1205.FIX, runs=at.runs)
               if e["type"] == events.RUN_ENDED]
    assert told[0]["t"] < ended["ts"]
    assert '"head":null' in told[0]["prompt"]


def git(where, *args):
    return subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t",
                           "-c", "user.name=t", "-c", "commit.gpgsign=false"]
                          + list(args), check=True, capture_output=True,
                          text=True).stdout


def a_run(tmp_path, monkeypatch, patcher, hook=None, left_red=None,
          in_git=False):
    project = tmp_path / "project"
    (project / "tests").mkdir(parents=True)
    (project / "conftest.py").write_text("", encoding="utf-8")
    (project / "calc.py").write_text(BROKEN, encoding="utf-8")
    if in_git:
        git(project, "init", "-q")
        git(project, "add", ".")
        git(project, "commit", "-q", "-m", "start")
    seen = {}

    def leg():
        return sorted(p for p in (tmp_path / "runs").iterdir()
                      if (p / manifest.FILE).is_file())[-1]

    def looked(at):
        found = door.status(leg().name)
        seen[at] = (found["status"], found["head"], found["handoff"]["md"])

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        if step == "worker.md":
            (project / "tests" / "test_calc.py").write_text(TEST,
                                                            encoding="utf-8")
        if step == "patcher.md":
            (project / "calc.py").write_text(FIXED, encoding="utf-8")
        if step == RETRO:
            looked(RETRO)
            return fake_provider.NOTHING_TO_KEEP, False
        return {"worker.md": WORKER, "patcher.md": patcher}.get(step, ""), \
            False

    def checks(run, trail, fm):
        looked(acceptance.STEP)
        if hook is not None:
            hook(leg())
        return None

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.setattr(acceptance, "asked", checks)
    if left_red is not None:
        real = leftred.check

        def red_then_look(*args, **kw):
            looked(LEFT_RED)
            return real(*args, **kw)

        monkeypatch.setattr(leftred, "check", red_then_look)
    monkeypatch.setattr(cli_provider.CliProvider, "version",
                        lambda self: cli_provider.FLOOR)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(events.ON, "1")
    events._KNOWN.clear()
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(FLOWS)])
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(state, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.setattr(sys, "argv", ["run.py", "fix-with-test", "--force",
                                      "--flows", str(FLOWS),
                                      "--workdir", "project",
                                      "--task", "add(1, 2) returns -1"])
    engine.main()
    return leg(), seen


def test_a_run_reads_working_until_its_end_is_written(tmp_path, monkeypatch):
    folder, seen = a_run(tmp_path, monkeypatch, PATCHER)
    assert seen[acceptance.STEP][0] == taskstate.WORKING
    assert seen[RETRO][0] == taskstate.WORKING
    found = door.status(folder.name)
    assert found["status"] == taskstate.COMPLETED
    assert found["head"] and found["handoff"]["md"]
    assert os.path.isfile(found["handoff"]["md"])
    [ended] = [e for e in events.of_run(folder.name)
               if e["type"] == events.RUN_ENDED]
    assert ended["data"]["spend"] == manifest.load(folder).data["spend"]
    assert found["cost"] == result.cost_of(ended["data"]["spend"])
    assert events.out_of_order(folder.name) == []


def test_a_parked_run_ends_its_leg_after_its_left_red_check(tmp_path,
                                                            monkeypatch):
    folder, _ = a_run(tmp_path, monkeypatch, NEEDS)
    said = events.of_run(folder.name)
    assert taskstate.of_record(manifest.load(folder))[0] == taskstate.INPUT
    assert "left-red" in [e["data"].get("gate") for e in said]
    assert events.out_of_order(folder.name) == []


def test_a_parked_run_reads_working_until_its_head_is_written(tmp_path,
                                                             monkeypatch):
    folder, seen = a_run(tmp_path, monkeypatch, NEEDS, left_red=True)
    assert seen[LEFT_RED][0] == taskstate.WORKING
    found = door.status(folder.name)
    assert found["status"] == taskstate.INPUT
    assert found["head"] and found["handoff"]["md"]
    assert found["questions"]


def every_step_passed(folder):
    return [s["state"] for s in manifest.load(folder).data["steps"]] == \
        [manifest.PASSED] * len(manifest.load(folder).data["steps"])


def test_a_cancel_after_every_step_passed_lets_the_run_finish(tmp_path,
                                                             monkeypatch):
    told = {}

    def cancel(leg):
        try:
            door.cancel(leg.name, wait=0)
        except door.Ended as e:
            told["said"] = str(e)
        stopping.STOP.wait(1)

    folder, _ = a_run(tmp_path, monkeypatch, PATCHER, hook=cancel)
    assert "every step passed" in told["said"], told
    assert manifest.load(folder).data["state"] == manifest.FINISHED
    assert every_step_passed(folder)
    assert door.status(folder.name)["status"] == taskstate.COMPLETED


def test_a_stop_heard_after_every_step_passed_is_not_taken(tmp_path,
                                                          monkeypatch):
    def asked(leg):
        stopping.stop_run(leg.name, "operator:cli")
        time.sleep(4 * stopping.EVERY)

    folder, _ = a_run(tmp_path, monkeypatch, PATCHER, hook=asked)
    assert manifest.load(folder).data["state"] == manifest.FINISHED
    assert every_step_passed(folder)
    assert door.status(folder.name)["status"] == taskstate.COMPLETED


def cut_in_its_end(tmp_path, monkeypatch, in_git=False):
    """-> the folder of a leg cut off after every step passed, before its
    end was written: its record as it was saved at the acceptance check."""
    cut = {}

    def kept(leg):
        cut["leg"] = leg
        cut["record"] = (leg / manifest.FILE).read_text(encoding="utf-8")

    a_run(tmp_path, monkeypatch, PATCHER, hook=kept, in_git=in_git)
    folder = cut["leg"]
    (folder / manifest.FILE).write_text(cut["record"], encoding="utf-8")
    (folder / "handoff.md").unlink()
    return folder


def its_leg(folder, monkeypatch, living):
    (folder.parent / door.LEGS).mkdir(exist_ok=True)
    (folder.parent / door.LEGS / (folder.name + ".json")).write_text(
        json.dumps({"pid": 4242}), encoding="utf-8")
    monkeypatch.setattr(door, "alive", lambda pid, born=None: living)


def resumed(folder, monkeypatch, capsys):
    capsys.readouterr()
    monkeypatch.setattr(sys, "argv", ["run.py", "fix-with-test", "--resume",
                                      folder.name, "--flows", str(FLOWS)])
    code = engine.main()
    return code, capsys.readouterr().out


def test_a_resume_that_only_writes_the_end_needs_no_price_table(
        tmp_path, monkeypatch, capsys):
    folder = cut_in_its_end(tmp_path, monkeypatch)
    monkeypatch.setenv("PRICES", str(tmp_path / "nope.yaml"))
    code, said = resumed(folder, monkeypatch, capsys)
    assert "its end runs now" in said
    assert code == 0


def test_a_leg_cut_off_in_its_end_is_finished_by_a_resume(tmp_path,
                                                          monkeypatch,
                                                          capsys):
    folder = cut_in_its_end(tmp_path, monkeypatch)
    assert door.status(folder.name)["status"] != taskstate.COMPLETED
    code, said = resumed(folder, monkeypatch, capsys)
    assert "nothing left to run" not in said
    assert "its end runs now" in said
    assert code == 0
    found = door.status(folder.name)
    assert found["status"] == taskstate.COMPLETED, said
    assert found["leg"] != folder.name
    assert found["handoff"]["md"] and os.path.isfile(found["handoff"]["md"])
    assert every_step_passed(tmp_path / "runs" / found["leg"])


def test_a_leg_killed_in_its_end_reads_failed_saying_every_step_passed(
        tmp_path, monkeypatch):
    folder = cut_in_its_end(tmp_path, monkeypatch)
    its_leg(folder, monkeypatch, False)
    found = door.status(folder.name)
    assert (found["status"], found["reason"]) == (taskstate.FAILED,
                                                  taskstate.FAULT)
    assert "every step passed" in found["outcome"]
    assert "resume" in found["outcome"]


def test_a_leg_killed_in_its_end_is_closed_by_a_cancel(tmp_path,
                                                        monkeypatch):
    folder = cut_in_its_end(tmp_path, monkeypatch)
    its_leg(folder, monkeypatch, False)
    monkeypatch.setattr(stopping, "ASKED_WAIT", 0)
    monkeypatch.setattr(stopping, "KILLED_WAIT", 0.5)
    found = door.cancel(folder.name)
    assert found["status"] == taskstate.CANCELLED
    assert every_step_passed(folder)


def turning_finishing(folder, monkeypatch):
    """the record of `folder` reads working, and turns finishing at the
    first settle a cancel makes after its ask: -> the real settle."""
    finishing = (folder / manifest.FILE).read_text(encoding="utf-8")
    working = json.loads(finishing)
    working["tree"] = None
    (folder / manifest.FILE).write_text(json.dumps(working), encoding="utf-8")
    its_leg(folder, monkeypatch, True)
    real = door.settle

    def turned(run):
        (folder / manifest.FILE).write_text(finishing, encoding="utf-8")
        return real(run)

    monkeypatch.setattr(door, "settle", turned)
    return real


def test_a_cancel_told_the_run_is_in_its_end_takes_back_its_ask(
        tmp_path, monkeypatch, capsys):
    folder = cut_in_its_end(tmp_path, monkeypatch)
    real = turning_finishing(folder, monkeypatch)
    with pytest.raises(door.Ended) as told:
        door.cancel(folder.name)
    assert "every step passed" in str(told.value)
    assert stopping.held(folder.name) is None
    monkeypatch.setattr(door, "settle", real)
    its_leg(folder, monkeypatch, False)
    code, said = resumed(folder, monkeypatch, capsys)
    assert "being cancelled" not in said
    assert door.status(folder.name)["status"] == taskstate.COMPLETED, said


def test_a_cancel_of_a_run_already_asked_to_stop_keeps_that_ask(
        tmp_path, monkeypatch):
    folder = cut_in_its_end(tmp_path, monkeypatch)
    turning_finishing(folder, monkeypatch)
    stopping.stop_run(folder.name, "operator:dialog")
    with pytest.raises(door.Ended):
        door.cancel(folder.name)
    assert stopping.held(folder.name)["by"] == "operator:dialog"


def parked_and_killed_in_its_end(tmp_path, monkeypatch):
    """-> the folder of a parked leg killed while it wrote its end: its
    record and its events as they were at the left-red check, the stop
    kept held."""
    cut = {}
    real = leftred.check

    def kept(*args, **kw):
        leg = sorted(p for p in (tmp_path / "runs").iterdir()
                     if (p / manifest.FILE).is_file())[-1]
        cut["leg"] = leg
        cut["record"] = (leg / manifest.FILE).read_text(encoding="utf-8")
        cut["events"] = (leg / events.FILE).read_text(encoding="utf-8")
        return real(*args, **kw)

    monkeypatch.setattr(leftred, "check", kept)
    a_run(tmp_path, monkeypatch, NEEDS)
    folder = cut["leg"]
    (folder / manifest.FILE).write_text(cut["record"], encoding="utf-8")
    (folder / events.FILE).write_text(cut["events"], encoding="utf-8")
    (folder / "handoff.md").unlink()
    events._KNOWN.clear()
    assert json.loads(cut["record"])["state"] == manifest.RUNNING
    assert json.loads(cut["record"])["stopped"]["question"]
    return folder


def asked_events(folder):
    return [e for e in events.of_run(folder.name)
            if e["type"] == events.QUESTION_ASKED]


def test_a_live_leg_writing_a_parks_end_reads_working(tmp_path, monkeypatch):
    folder = parked_and_killed_in_its_end(tmp_path, monkeypatch)
    its_leg(folder, monkeypatch, True)
    found = door.status(folder.name)
    assert found["status"] == taskstate.WORKING
    assert asked_events(folder) == []
    assert manifest.load(folder).data["state"] == manifest.RUNNING


def test_a_leg_killed_in_a_parks_end_reads_as_its_question(tmp_path,
                                                          monkeypatch):
    folder = parked_and_killed_in_its_end(tmp_path, monkeypatch)
    its_leg(folder, monkeypatch, False)
    found = door.status(folder.name)
    assert found["status"] == taskstate.INPUT, found
    assert found["questions"]
    assert len(asked_events(folder)) == 1
    waited = server.run_wait({"run": folder.name}, {}, False)
    assert waited["structuredContent"]["status"] == taskstate.INPUT
    assert waited["structuredContent"]["questions"]
    assert len(asked_events(folder)) == 1


def test_a_leg_killed_in_a_parks_end_takes_the_answer(tmp_path, monkeypatch):
    folder = parked_and_killed_in_its_end(tmp_path, monkeypatch)
    its_leg(folder, monkeypatch, False)
    spawned = []
    monkeypatch.setattr(door, "spawn", lambda argv, run_id, env, detached:
                        spawned.append(argv) or 0)
    q = door.questions(folder.name)
    assert q, "the run reads no question"
    option = q[0]["options"][0]["id"]
    got = door.answer(folder.name, option, "keep it", question_id=q[0]["id"])
    assert got["run"] == folder.name
    assert spawned and spawned[0][1:3] == ["--resume", folder.name]


def closed_over_a_moved_place(folder, monkeypatch, capsys, moved):
    """resume the cut end of `folder`: it closes with no step run again,
    reads completed, and says on its output and its head that the place
    changed in `moved` with no gate reading it."""
    called = []
    real = engine.call

    def counted(prompt, timeout=None, cap=3, step="?", provider=None):
        called.append(step)
        return real(prompt, timeout=timeout, cap=cap, step=step,
                    provider=provider)

    monkeypatch.setattr(engine, "call", counted)
    code, said = resumed(folder, monkeypatch, capsys)
    assert "its end runs now" in said, said
    assert "runs again and its gates read it" not in said
    assert [s for s in called if s in ("worker.md", "patcher.md")] == []
    found = door.status(folder.name)
    assert found["status"] == taskstate.COMPLETED, said
    warned = ("the place has changed since every step passed: ", moved,
              "no gate read those changes")
    assert all(w in said for w in warned), said
    with open(found["handoff"]["md"], encoding="utf-8") as f:
        handoff = f.read()
    assert all(w in handoff for w in warned), handoff
    assert "would stop the run, observed only" in handoff
    return said


def test_a_cut_end_resumed_over_an_edited_place_closes_and_says_so(
        tmp_path, monkeypatch, capsys):
    folder = cut_in_its_end(tmp_path, monkeypatch, in_git=True)
    calc = tmp_path / "project" / "calc.py"
    calc.write_text(calc.read_text(encoding="utf-8") + "\nEDITED = 1\n",
                    encoding="utf-8")
    closed_over_a_moved_place(folder, monkeypatch, capsys, "calc.py")


def test_a_cut_end_resumed_after_its_retro_committed_closes(
        tmp_path, monkeypatch, capsys):
    folder = cut_in_its_end(tmp_path, monkeypatch, in_git=True)
    project = tmp_path / "project"
    (project / "facts").mkdir()
    (project / "facts" / "x.md").write_text("a fact\n", encoding="utf-8")
    git(project, "add", "facts/x.md")
    git(project, "commit", "-q", "-m", "retro")
    closed_over_a_moved_place(folder, monkeypatch, capsys, "HEAD ")


def test_a_cut_end_resumed_over_an_unmoved_place_closes(tmp_path,
                                                        monkeypatch, capsys):
    folder = cut_in_its_end(tmp_path, monkeypatch, in_git=True)
    code, said = resumed(folder, monkeypatch, capsys)
    assert "its end runs now" in said, said
    assert code == 0
    assert door.status(folder.name)["status"] == taskstate.COMPLETED, said


def test_a_head_moved_to_a_commit_of_the_same_tree_is_no_move(tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    (place / "a.py").write_text("x = 1\n", encoding="utf-8")
    git(place, "init", "-q")
    git(place, "add", ".")
    git(place, "commit", "-q", "-m", "one")
    (place / "a.py").write_text("x = 2\n", encoding="utf-8")
    git(place, "commit", "-q", "-am", "two")
    before = manifest.tree(place)
    git(place, "reset", "-q", "--soft", "HEAD~1")
    git(place, "commit", "-q", "-m", "squashed")
    now = manifest.tree(place)
    assert manifest.moved(before, now)
    assert manifest.moved(before, now, place) == []
    (place / "a.py").write_text("x = 3\n", encoding="utf-8")
    git(place, "commit", "-q", "-am", "three")
    assert manifest.moved(before, manifest.tree(place), place)


def test_two_runs_ending_at_once_both_keep_their_line_in_the_index(
        tmp_path, monkeypatch):
    import threading

    from agentweft.runner import ending, manifest

    monkeypatch.setattr(ending.state, "RUNS", tmp_path / "runs")
    ending.write_index("f-1.md  f  1 steps")
    whole, other, inside = manifest.written_whole, [], []

    def written_whole(path, data):
        # the other run ends here, between this one's read and its write
        if not inside:
            inside.append(1)
            t = threading.Thread(target=ending.write_index,
                                 args=("f-3.md  f  1 steps",))
            t.start()
            t.join(1)
            other.append(t)
        return whole(path, data)

    monkeypatch.setattr(manifest, "written_whole", written_whole)
    ending.write_index("f-2.md  f  1 steps")
    other[0].join(30)
    said = (tmp_path / "runs" / "index.md").read_text(encoding="utf-8")
    assert said.splitlines() == ["f-1.md  f  1 steps", "f-2.md  f  1 steps",
                                 "f-3.md  f  1 steps"]
