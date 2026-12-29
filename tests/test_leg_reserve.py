"""a leg's id is reserved when it is picked, and a place is held while a leg
works in it: two starts in one second never share a run folder, and a
second start in a place a started leg holds is refused before it spawns.
no process is started here: the spawn is a stand-in."""
import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.runner import begin, door


@pytest.fixture
def frozen(tmp_path, monkeypatch):
    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(begin.state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(begin, "RESERVED", [])
    monkeypatch.setattr(begin, "MADE", [])
    at =datetime.datetime(2026, 12, 3, 13, 58, 26)
    monkeypatch.setattr(door, "now", lambda: at, raising=False)
    spawned = []

    def spawn(argv, run_id, env, detached):
        spawned.append((run_id, list(argv), dict(env)))
        door.kept(run_id).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "runs" / ".legs" / (run_id + ".json")).write_text(
            json.dumps({"pid": os.getpid(), "apart": "session",
                        "argv": list(argv)}), encoding="utf-8")
        return os.getpid()

    monkeypatch.setattr(door, "spawn", spawn)
    monkeypatch.setattr(door, "flow_args", lambda: [])
    return tmp_path, spawned


def a_place(tmp_path, name):
    p = tmp_path / name
    p.mkdir()
    return p


def test_two_starts_in_one_second_get_two_ids(frozen):
    tmp_path, spawned = frozen
    one = door.start("f", place=a_place(tmp_path, "a"), detached=True)
    two = door.start("f", place=a_place(tmp_path, "b"), detached=True)
    three = door.start("f", detached=True)
    ids = [one["run"], two["run"], three["run"]]
    assert len(set(ids)) == 3, ids
    assert ids[0] == "f-2026-12-03-135826"
    assert ids[1:] == ["f-2026-12-03-135826-2", "f-2026-12-03-135826-3"]


def test_an_id_a_verb_reserved_is_not_taken_by_a_run_on_the_text_face(
        frozen, monkeypatch):
    tmp_path, _ = frozen
    got = door.start("f", detached=True)
    monkeypatch.delenv(begin.RUN_ID, raising=False)
    assert begin.new_run_id("f", datetime.datetime(2026, 12, 3, 13, 58, 26)) \
        != got["run"]


def test_two_runs_on_the_text_face_in_one_second_get_two_ids(frozen,
                                                              monkeypatch):
    monkeypatch.delenv(begin.RUN_ID, raising=False)
    at = datetime.datetime(2026, 12, 3, 13, 58, 26)
    one = begin.new_run_id("f", at)
    two = begin.new_run_id("f", at)
    assert one == "f-2026-12-03-135826"
    assert two == "f-2026-12-03-135826-2"


def test_a_second_start_in_a_held_place_is_refused_before_it_spawns(frozen):
    tmp_path, spawned = frozen
    place = a_place(tmp_path, "a")
    door.start("f", place=place, detached=True)
    with pytest.raises(ValueError, match="in progress"):
        door.start("f", place=place, detached=True)
    assert len(spawned) == 1


def test_a_place_whose_leg_is_gone_is_free_again(frozen, monkeypatch):
    tmp_path, spawned = frozen
    place = a_place(tmp_path, "a")
    door.start("f", place=place, detached=True)
    monkeypatch.setattr(door, "alive", lambda pid, born=None: False)
    door.start("f", place=place, detached=True)
    assert len(spawned) == 2


def test_a_hold_with_no_pid_yet_is_held_while_it_is_fresh(frozen):
    tmp_path, spawned = frozen
    place = a_place(tmp_path, "a")
    door.hold(place, "f-other")
    with pytest.raises(ValueError, match="in progress"):
        door.start("f", place=place, detached=True)
    assert spawned == []


@pytest.mark.parametrize("raw", ["", "{", "[]", json.dumps({"run": 3})])
def test_an_unreadable_hold_is_held_while_it_is_fresh(frozen, raw):
    tmp_path, spawned = frozen
    place = a_place(tmp_path, "a")
    path = door.hold_path(place)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(raw, encoding="utf-8")
    with pytest.raises(ValueError, match="in progress"):
        door.start("f", place=place, detached=True)
    assert spawned == []


def test_the_next_leg_of_a_run_holds_its_place_too(frozen, monkeypatch):
    tmp_path, spawned = frozen
    place = a_place(tmp_path, "a")
    door.start("g", place=place, detached=True)

    class Record:
        data = {"workdir": str(place)}
        folder = tmp_path / "runs" / "f-1"

    monkeypatch.setattr(door, "newest", lambda run: tmp_path / "runs" / run)
    monkeypatch.setattr(door.manifest, "load", lambda folder: Record())
    with pytest.raises(ValueError, match="in progress"):
        door.next_leg("f-1", {"flow": "f", "run": "f-1"}, [], {}, True)
    assert len(spawned) == 1


def a_dead_pid():
    import subprocess

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    p = subprocess.Popen([sys.executable, "-c", "pass"], creationflags=flags)
    p.wait()
    return p.pid


def test_a_stale_hold_is_taken_over_by_one_start_only(frozen):
    tmp_path, _ = frozen
    place = a_place(tmp_path, "a")
    door.hold(place, "f-dead", a_dead_pid())
    seen = door.hold_path(place).read_text(encoding="utf-8")
    door.take(place, "f-first")
    # a second start that read the same stale hold before the first took it
    # over must not take the fresh one
    assert door.taken_over(place, seen) is False
    held = json.loads(door.hold_path(place).read_text(encoding="utf-8"))
    assert held["run"] == "f-first"
    assert only_the_hold_and_its_lock(door.hold_path(place))


def only_the_hold_and_its_lock(path):
    return sorted(p.name for p in path.parent.iterdir()
                  if p.name.startswith("place-")) == sorted(
        [path.name, path.name + ".door"])


def a_stale_hold(tmp_path):
    place = a_place(tmp_path, "a")
    door.hold(place, "f-dead", a_dead_pid())
    return place, door.hold_path(place).read_text(encoding="utf-8")


def test_starts_arriving_mid_takeover_neither_take_nor_hold_the_place(
        frozen, monkeypatch):
    import pathlib

    tmp_path, _ = frozen
    monkeypatch.setattr(door, "DOOR_WAIT", 0.2, raising=False)
    place, seen = a_stale_hold(tmp_path)
    path = door.hold_path(place)
    read = pathlib.Path.read_text
    others = []

    def then_two_more_starts(self, *a, **k):
        text = read(self, *a, **k)
        if self == path and not others:
            others.append(door.taken_over(place, seen))
            try:
                door.hold(place, "f-third")
                others.append("held")
            except FileExistsError:
                others.append("refused")
        return text

    monkeypatch.setattr(pathlib.Path, "read_text", then_two_more_starts)
    assert door.taken_over(place, seen) is True
    monkeypatch.setattr(pathlib.Path, "read_text", read)
    assert others == [False, "refused"]
    assert not path.exists()
    door.hold(place, "f-first")
    assert door.taken_over(place, seen) is False
    held = json.loads(path.read_text(encoding="utf-8"))
    assert held["run"] == "f-first"
    assert only_the_hold_and_its_lock(path)


def a_child_holding_the_door(place):
    import subprocess

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    gate = door.hold_path(place).with_name(door.hold_path(place).name
                                           + ".door")
    root = Path(__file__).resolve().parents[1]
    code = ("import sys; from pathlib import Path;"
            " sys.path.insert(0, sys.argv[2]);"
            " from agentweft.guardrails import factsguard;"
            " fh = factsguard.take(Path(sys.argv[1]));"
            " print('held' if fh else 'none', flush=True); sys.stdin.read()")
    child = subprocess.Popen([sys.executable, "-c", code, str(gate),
                              str(root)], cwd=str(root),
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             text=True, creationflags=flags)
    try:
        assert child.stdout.readline().strip() == "held"
    except BaseException:
        ended(child)
        raise
    return child


def ended(child):
    child.kill()
    child.wait()
    child.stdin.close()
    child.stdout.close()


def test_a_killed_start_holding_the_door_locks_nothing_out(
        frozen, monkeypatch):
    tmp_path, _ = frozen
    wait = door.DOOR_WAIT
    monkeypatch.setattr(door, "DOOR_WAIT", 0.2, raising=False)
    place, seen = a_stale_hold(tmp_path)
    child = a_child_holding_the_door(place)
    try:
        assert door.taken_over(place, seen) is False
        assert door.hold_path(place).read_text(encoding="utf-8") == seen
    finally:
        ended(child)
    # Windows lets a dead process's locks go only as system resources allow
    monkeypatch.setattr(door, "DOOR_WAIT", wait)
    assert door.taken_over(place, seen) is True
    assert not door.hold_path(place).exists()


def test_a_hold_named_while_it_is_taken_over_is_never_lost(
        frozen, monkeypatch):
    import pathlib
    import threading

    tmp_path, _ = frozen
    place, seen = a_stale_hold(tmp_path)
    path = door.hold_path(place)
    read, write = pathlib.Path.read_text, pathlib.Path.write_text
    written, naming = [], []

    def noted(self, text, *a, **k):
        if self == path:
            written.append(text)
        return write(self, text, *a, **k)

    def named_between_the_read_and_the_unlink(self, *a, **k):
        text = read(self, *a, **k)
        if self == path and not naming and \
                threading.current_thread() is threading.main_thread():
            # the started leg names its pid on the hold while a start that
            # judged it stale is between its re-read and its unlink
            naming.append(threading.Thread(
                target=door.held_by, args=(place, "f-dead", os.getpid())))
            naming[0].start()
            naming[0].join(0.5)
        return text

    monkeypatch.setattr(pathlib.Path, "write_text", noted)
    monkeypatch.setattr(pathlib.Path, "read_text",
                        named_between_the_read_and_the_unlink)
    taken = door.taken_over(place, seen)
    naming[0].join(10)
    monkeypatch.setattr(pathlib.Path, "read_text", read)
    if written:
        assert path.exists() and read(path, encoding="utf-8") == written[-1]
        assert taken is False
    else:
        assert taken is True and not path.exists()


def test_a_hold_another_process_is_reading_is_still_taken_over(
        frozen, monkeypatch):
    import pathlib

    tmp_path, _ = frozen
    place, seen = a_stale_hold(tmp_path)
    path = door.hold_path(place)
    unlink = pathlib.Path.unlink
    refused = []

    def open_elsewhere_once(self, *a, **k):
        if self == path and not refused:
            refused.append(True)
            raise PermissionError("the file is being used by another process")
        return unlink(self, *a, **k)

    monkeypatch.setattr(pathlib.Path, "unlink", open_elsewhere_once)
    assert door.taken_over(place, seen) is True
    monkeypatch.setattr(pathlib.Path, "unlink", unlink)
    assert not path.exists()


def test_a_stale_hold_read_as_it_is_is_taken_over(frozen):
    tmp_path, _ = frozen
    place = a_place(tmp_path, "a")
    door.hold(place, "f-dead", a_dead_pid())
    seen = door.hold_path(place).read_text(encoding="utf-8")
    assert door.taken_over(place, seen) is True
    assert not door.hold_path(place).exists()


def test_a_hold_let_go_between_its_two_reads_is_no_takeover(
        frozen, monkeypatch):
    tmp_path, _ = frozen
    place = a_place(tmp_path, "a")
    door.hold(place, "f-old", os.getpid())
    read = door.holder

    def let_go_then_read(where):
        # the leg before lets its hold go after the hold's text was read
        # and before it is judged
        door.release(place, "f-old")
        return read(where)

    monkeypatch.setattr(door, "holder", let_go_then_read)
    door.take(place, "f-next", after="f-old")
    held = json.loads(door.hold_path(place).read_text(encoding="utf-8"))
    assert held["run"] == "f-next"


def a_pidless_stale_hold_of(tmp_path, leg, pid):
    place = a_place(tmp_path, "a")
    door.hold(place, leg)
    path = door.hold_path(place)
    old = path.stat().st_mtime - door.HOLD_FRESH - 1
    os.utime(path, (old, old))
    door.tree.registration(leg).write_text(json.dumps(
        {"kind": door.tree.NONE, "pid": pid, "born": door.tree.born(pid),
         "run": leg}), encoding="utf-8")
    return place, path.read_text(encoding="utf-8")


def test_a_pidless_hold_whose_registered_leg_runs_is_not_taken_over(frozen):
    tmp_path, _ = frozen
    place, seen = a_pidless_stale_hold_of(tmp_path, "f-live", os.getpid())
    with pytest.raises(ValueError, match="in progress: f-live"):
        door.take(place, "f-next")
    assert door.read_hold(place) == seen


def test_a_pidless_hold_of_the_leg_carried_on_is_waited_for_while_it_runs(
        frozen, monkeypatch):
    tmp_path, _ = frozen
    monkeypatch.setattr(door.stopping, "ASKED_WAIT", 0.3)
    place, seen = a_pidless_stale_hold_of(tmp_path, "f-live", os.getpid())
    with pytest.raises(ValueError, match="in progress: f-live"):
        door.take(place, "f-next", after="f-live")
    assert door.read_hold(place) == seen


def test_a_pidless_hold_whose_registered_leg_is_gone_is_taken_over(frozen):
    tmp_path, _ = frozen
    place, _ = a_pidless_stale_hold_of(tmp_path, "f-dead", a_dead_pid())
    door.take(place, "f-next")
    assert door.hold_of(door.read_hold(place)) == "f-next"


@pytest.mark.parametrize("first", ["", "{\"run\": \"f-mi"])
def test_a_hold_read_mid_write_is_still_let_go(frozen, monkeypatch, first):
    import pathlib

    tmp_path, _ = frozen
    place = a_place(tmp_path, "a")
    door.hold(place, "f-mine", os.getpid())
    path = door.hold_path(place)
    read = pathlib.Path.read_text
    reads = []

    def mid_write_once(self, *a, **k):
        if self == path and not reads:
            # the pid is being written on the hold in place, under the door
            reads.append(first)
            return first
        return read(self, *a, **k)

    monkeypatch.setattr(pathlib.Path, "read_text", mid_write_once)
    door.release(place, "f-mine")
    monkeypatch.setattr(pathlib.Path, "read_text", read)
    assert reads == [first]
    assert not path.exists()


def test_a_hold_of_another_run_is_not_let_go_and_makes_no_door(frozen):
    tmp_path, _ = frozen
    place = a_place(tmp_path, "a")
    door.hold(place, "f-other", os.getpid())
    path = door.hold_path(place)
    door.release(place, "f-mine")
    door.release(a_place(tmp_path, "b"), "f-mine")
    assert door.hold_of(door.read_hold(place)) == "f-other"
    assert sorted(p.name for p in path.parent.iterdir()
                  if p.name.startswith("place-")) == [path.name]


def test_a_vanished_stale_hold_is_out_of_the_way(frozen):
    tmp_path, _ = frozen
    place = a_place(tmp_path, "a")
    door.hold(place, "f-dead", a_dead_pid())
    seen = door.hold_path(place).read_text(encoding="utf-8")
    door.hold_path(place).unlink()
    assert door.taken_over(place, seen) is True
    assert not door.hold_path(place).exists()


def test_the_same_place_spelt_two_ways_is_one_hold(frozen):
    tmp_path, _ = frozen
    place = a_place(tmp_path, "Mixed")
    assert door.hold_path(place) == door.hold_path(
        str(place) + os.sep + "." + os.sep)
    if sys.platform == "win32":
        assert door.hold_path(place) == door.hold_path(
            str(place).upper())


def test_a_leg_working_in_a_worktree_lets_go_of_the_place_it_was_started_in(
        frozen):
    tmp_path, _ = frozen
    place = a_place(tmp_path, "a")
    got = door.start("f", place=place, detached=True)
    folder = tmp_path / "runs" / got["run"]
    folder.mkdir(parents=True)
    worktree = tmp_path / "runs" / "worktrees" / got["run"]
    (folder / "manifest.json").write_text(json.dumps(
        {"run": got["run"], "origin": got["run"],
         "workdir": str(worktree)}), encoding="utf-8")
    assert door.hold_of(door.read_hold(place)) == got["run"]
    door.let_go(got["run"])
    assert door.read_hold(place) is None


def test_a_text_face_run_lets_its_reserved_id_go(frozen, monkeypatch):
    monkeypatch.delenv(begin.RUN_ID, raising=False)
    at = datetime.datetime(2026, 12, 3, 13, 58, 26)
    run_id = begin.new_run_id("f", at)
    assert (begin.state.RUNS / ".legs" / (run_id + ".json")).exists()
    begin.let_go_ids()
    assert not (begin.state.RUNS / ".legs").exists()


def test_a_reserved_id_goes_and_a_legs_folder_already_there_stays(frozen,
                                                                  monkeypatch):
    monkeypatch.delenv(begin.RUN_ID, raising=False)
    legs = begin.state.RUNS / ".legs"
    legs.mkdir(parents=True)
    begin.new_run_id("f", datetime.datetime(2026, 12, 3, 13, 58, 26))
    begin.let_go_ids()
    assert legs.is_dir() and list(legs.iterdir()) == []


def test_a_json_face_run_that_ends_before_its_start_lets_its_id_go(
        frozen, monkeypatch, capsys):
    from agentweft.runner import output

    monkeypatch.delenv(begin.RUN_ID, raising=False)
    monkeypatch.setattr(sys, "argv", ["run.py", "f"])
    output.run("json", lambda: 1)
    assert not (begin.state.RUNS / ".legs").exists()


@pytest.mark.parametrize("raw", ["", json.dumps({"run": "f-other"})],
                         ids=["unreadable", "with no pid"])
def test_a_hold_made_before_the_clock_was_set_back_holds_nothing_for_long(
        frozen, raw):
    tmp_path, spawned = frozen
    place = a_place(tmp_path, "a")
    path = door.hold_path(place)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(raw, encoding="utf-8")
    ahead = path.stat().st_mtime + 7200
    os.utime(str(path), (ahead, ahead))
    door.start("f", place=place, detached=True)
    assert len(spawned) == 1


def test_a_settle_s_lock_made_before_the_clock_was_set_back_is_taken(
        frozen, monkeypatch):
    # the process that died writing it had a pid another one has now
    monkeypatch.setattr(door, "alive", lambda pid, born=None: True)
    lock = Path(door.state.RUNS) / door.LEGS / "f-1.settling"
    lock.parent.mkdir(parents=True)
    lock.write_text("4242", encoding="utf-8")
    ahead = lock.stat().st_mtime + 7200
    os.utime(str(lock), (ahead, ahead))
    with door.settling("f-1") as mine:
        assert mine is True


def a_waiting_run(tmp_path, place, run="f-1"):
    """-> the result object of a run on record as waiting on a question."""
    record = door.manifest.Manifest.new(
        Path(door.state.RUNS) / run, run, "f", "f", ["a.md"], ("d", {}),
        workdir=str(place))
    record.data["state"] = door.manifest.STOPPED
    record.data["stopped"] = {"step": "a.md", "cause": "parked", "why": "?"}
    record.save()
    return {"run": run, "leg": run, "flow": "f"}


def test_a_start_or_an_answer_refused_its_place_leaves_no_id_behind(frozen):
    tmp_path, spawned = frozen
    place = a_place(tmp_path, "a")
    found = a_waiting_run(tmp_path, place)
    door.hold(place, "g-1", pid=os.getpid())
    with pytest.raises(ValueError, match="in progress"):
        door.start("f", place=place, detached=True)
    with pytest.raises(ValueError, match="in progress"):
        door.next_leg("f-1", found, [], {}, True)
    assert spawned == []
    legs = Path(door.state.RUNS) / door.LEGS
    assert sorted(p.name for p in legs.glob("*.json")) == []


def test_an_answer_to_a_question_another_answer_took_is_refused(frozen,
                                                                monkeypatch):
    tmp_path, spawned = frozen
    place = a_place(tmp_path, "a")
    found = a_waiting_run(tmp_path, place)
    pick = door.new_id

    def picked_late(flow):
        # the other answer's leg starts and ends here, at a question of its
        # own, between this one's read of the run and its start
        later = door.manifest.Manifest.new(
            Path(door.state.RUNS) / "f-2", "f-2", "f", "f", ["a.md"],
            ("d", {}), workdir=str(place), origin="f-1", resumes="f-1")
        later.data["state"] = door.manifest.STOPPED
        later.data["stopped"] = {"step": "a.md", "cause": "parked",
                                 "why": "another question"}
        later.save()
        return pick(flow)

    monkeypatch.setattr(door, "new_id", picked_late)
    with pytest.raises(ValueError, match="f-2"):
        door.next_leg("f-1", found, ["--answer", "red"], {}, True)
    assert spawned == []
    assert door.holder(place) is None
    legs = Path(door.state.RUNS) / door.LEGS
    assert [p.name for p in legs.iterdir() if p.suffix != ".door"] == []


def test_a_cancel_beside_an_answer_waits_for_the_leg_it_starts(frozen,
                                                               monkeypatch):
    tmp_path, spawned = frozen
    place = a_place(tmp_path, "a")
    found = a_waiting_run(tmp_path, place)
    seen = []

    def spawn(argv, run_id, env, detached):
        # the cancel comes once the leg's process is started and before it
        # has registered itself
        door.stopping.stop_run("f-1", "operator:cli")
        seen.append((door.settle("f-1"), door.status("f-1")["status"]
                     == "cancelled"))
        return 1

    monkeypatch.setattr(door, "spawn", spawn)
    door.next_leg("f-1", found, [], {}, False)
    assert seen == [(None, False)]
    assert door.status("f-1")["status"] == "cancelled"


def test_an_answer_a_cancel_came_before_starts_no_leg(frozen, monkeypatch):
    tmp_path, spawned = frozen
    place = a_place(tmp_path, "a")
    found = a_waiting_run(tmp_path, place)
    pick = door.new_id

    def picked_late(flow):
        door.stopping.stop_run("f-1", "operator:cli")
        assert door.settle("f-1") is not None
        return pick(flow)

    monkeypatch.setattr(door, "new_id", picked_late)
    with pytest.raises(ValueError, match="cancelled"):
        door.next_leg("f-1", found, [], {}, False)
    assert spawned == []
    assert door.holder(place) is None


def test_an_attached_answer_whose_leg_is_refused_can_be_given_again(
        frozen, monkeypatch):
    tmp_path, spawned = frozen
    found = a_waiting_run(tmp_path, a_place(tmp_path, "a"))

    def spawn(argv, run_id, env, detached):
        Path(str(door.kept(run_id)) + ".out").write_text(
            "f has changed since\n", encoding="utf-8")
        return 1

    monkeypatch.setattr(door, "spawn", spawn)
    door.next_leg("f-1", found, [], {}, False)
    assert door.status("f-1")["status"] == "input_required"


def test_the_scratch_folder_of_a_leg_killed_with_its_reaper_goes(
        tmp_path, monkeypatch):
    from agentweft.runner import door, state, tree

    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    p = subprocess.Popen([sys.executable, "-S", "-c", "input()"],
                         stdin=subprocess.PIPE)
    said = {"pid": p.pid, "born": tree.born(p.pid), "kind": tree.NONE,
            "run": "f-1"}
    p.communicate(b"\n")
    left = tree.scratch_path("f-1")
    left.mkdir(parents=True)
    (left / "half.txt").write_text("half", encoding="utf-8")
    tree.registration("f-1").write_text(json.dumps(said), encoding="utf-8")
    place = tmp_path / "place"
    place.mkdir()
    door.hold(place, "f-1", p.pid)
    door.take(place, "f-2")
    assert not left.exists()
