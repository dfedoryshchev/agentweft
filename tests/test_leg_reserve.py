"""a leg's id is reserved when it is picked, and a place is held while a leg
works in it: two starts in one second never share a run folder, and a
second start in a place a started leg holds is refused before it spawns.
no process is started here: the spawn is a stand-in."""
import datetime
import json
import os
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import begin, door


@pytest.fixture
def frozen(tmp_path, monkeypatch):
    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(begin.state, "RUNS", tmp_path / "runs")
    at = datetime.datetime(2026, 12, 3, 13, 58, 26)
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
    assert [p.name for p in door.hold_path(place).parent.iterdir()
            if p.name.startswith("place-")] == [door.hold_path(place).name]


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
