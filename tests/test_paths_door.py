"""the verbs' error paths: a leg file, a hold or a settle's lock that is
gone, cut short, of the wrong shape or a folder, and a run that is not
there, each refused or read as not known, never a traceback."""
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.runner import door, events, manifest, state

NL = chr(10)


def legs_folder():
    folder = Path(state.RUNS) / door.LEGS
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def test_a_pid_that_is_no_number_or_not_above_nought_reads_as_not_known():
    for pid in ("123", 0, -4, None, 1.5):
        assert door.alive(pid) is None, pid


def test_a_leg_file_that_is_not_json_is_passed_over_and_reads_as_no_leg():
    folder = legs_folder()
    (folder / "f-cut.json").write_text('{"pid": 12, "arg', encoding="utf-8")
    (folder / "f-ok.json").write_text(json.dumps(
        {"argv": ["f", "--resume", "f-first"]}), encoding="utf-8")
    assert door.leg_of(Path(state.RUNS) / "f-cut") == {}
    assert door.started_legs() == [("f-ok", "f-first")]
    assert door.up("f-cut") is None
    assert door.status("f-cut") is None


def test_a_leg_file_holding_json_that_is_no_object_reads_as_no_leg():
    folder = legs_folder()
    for name, said in (("f-list", "[1, 2]"), ("f-null", "null"),
                       ("f-text", '"f"')):
        (folder / (name + ".json")).write_text(said, encoding="utf-8")
        assert door.leg_of(Path(state.RUNS) / name) == {}, name
        assert door.up(name) is None, name
        assert door.status(name) is None, name
    assert door.started_legs() == []


def test_a_leg_file_whose_argv_is_no_list_carries_nothing_on():
    folder = legs_folder()
    (folder / "f-odd.json").write_text(json.dumps({"argv": 5}),
                                       encoding="utf-8")
    (folder / "f-word.json").write_text(json.dumps(
        {"argv": "f --resume f-first"}), encoding="utf-8")
    assert door.started_legs() == []
    assert door.run_of("f-odd") == "f-odd"
    assert door.run_of("f-word") == "f-word"
    assert door.status("f-odd") is None
    assert door.pending("f-first", after="f-first") is None


def test_a_run_with_no_legs_folder_has_no_leg_pending():
    (Path(state.RUNS) / "f-1").mkdir(parents=True)
    assert not (Path(state.RUNS) / door.LEGS).exists()
    assert door.pending("f-1", after="f-1") is None
    assert door.started_legs() == []


def test_a_hold_cut_short_but_fresh_holds_the_place_for_a_leg_starting(
        tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    path = door.hold_path(place)
    path.parent.mkdir(parents=True)
    path.write_text('{"run": "f-1", "pi', encoding="utf-8")
    assert door.holder(place) == ""
    assert door.holder_run(place) == ("", "")
    with pytest.raises(ValueError) as e:
        door.take(place, "f-2")
    assert "has a run in progress: a leg starting" in str(e.value)
    assert path.read_text(encoding="utf-8") == '{"run": "f-1", "pi'


def test_a_hold_cut_short_and_old_is_taken_over(tmp_path):
    import os

    place = tmp_path / "place"
    place.mkdir()
    path = door.hold_path(place)
    path.parent.mkdir(parents=True)
    path.write_text('{"run": "f-1", "pi', encoding="utf-8")
    old = time.time() - door.HOLD_FRESH - 5
    os.utime(path, (old, old))
    assert door.holder(place) is None
    door.take(place, "f-2")
    assert json.loads(path.read_text(encoding="utf-8"))["run"] == "f-2"


def test_a_hold_that_is_a_folder_refuses_a_start_with_a_line(tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    path = door.hold_path(place)
    path.mkdir(parents=True)
    assert door.holder(place) is None
    assert door.read_hold(place) is None
    with pytest.raises(ValueError) as e:
        door.take(place, "f-2")
    assert str(place) + " has a run in progress" in str(e.value)
    assert path.is_dir() and list(path.iterdir()) == []


@pytest.fixture
def being_deleted():
    """-> being_deleted(path): the file at `path` is deleted while a program
    still has it open, so its name stands until that program closes it."""
    if sys.platform != "win32":
        pytest.skip("only windows keeps the name of a deleted file")
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel.SetFileInformationByHandle.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    opened = []

    def delete(path):
        read_and_delete, shared_by_all, there_already = 0x80010000, 7, 3
        handle = kernel.CreateFileW(str(path), read_and_delete, shared_by_all,
                                    None, there_already, 0, None)
        opened.append(handle)
        disposition, yes = 4, ctypes.c_ubyte(1)
        assert kernel.SetFileInformationByHandle(
            handle, disposition, ctypes.byref(yes), 1)

    yield delete
    for handle in opened:
        kernel.CloseHandle(handle)


def test_a_hold_being_deleted_refuses_a_start_with_a_line(
        tmp_path, being_deleted):
    place = tmp_path / "place"
    place.mkdir()
    door.hold(place, "f-1")
    being_deleted(door.hold_path(place))
    with pytest.raises(ValueError) as e:
        door.take(place, "f-2")
    assert str(place) + " has a run in progress" in str(e.value)


def test_a_settle_s_lock_being_deleted_is_not_taken(tmp_path, being_deleted):
    lock = tmp_path / "f-1.settling"
    lock.write_text("1", encoding="utf-8")
    being_deleted(lock)
    assert door.took(lock) is False


def test_a_lock_deleted_as_it_is_asked_for_is_taken(tmp_path, monkeypatch):
    lock, real, asked = tmp_path / "f-1.settling", open, []

    def refused_once(path, *args, **kwargs):
        asked.append(str(path))
        if len(asked) == 1:
            raise PermissionError(13, "Permission denied", str(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(door, "open", refused_once, raising=False)
    assert door.took(lock) is True
    assert asked == [str(lock)] * 2


def test_a_folder_no_file_can_be_made_in_is_no_hold(tmp_path, monkeypatch):
    def refused(path, *args, **kwargs):
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr(door, "open", refused, raising=False)
    with pytest.raises(PermissionError):
        door.hold(tmp_path, "f-1")


def test_an_id_whose_file_is_a_folder_is_stepped_over(monkeypatch):
    import datetime

    at = datetime.datetime(2026, 3, 2, 10, 0, 0)
    monkeypatch.setattr(door, "now", lambda: at)
    (legs_folder() / "f-2026-03-02-100000.json").mkdir()
    assert door.new_id("f") == "f-2026-03-02-100000-2"


def test_a_hold_s_text_that_names_no_leg_names_none():
    for seen in (None, "", "{cut", "[]", '{"run": 3}', '{"run": ""}',
                 '"f-1"'):
        assert door.hold_of(seen) is None, seen
    assert door.hold_of('{"run": "f-1"}') == "f-1"


def test_a_leg_that_registered_no_tree_cannot_be_told_swept():
    assert door.swept("f-none") is None


def test_a_stale_hold_turned_folder_under_the_door_is_not_taken_over(
        tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    path = door.hold_path(place)
    path.mkdir(parents=True)
    assert door.taken_over(place, '{"run": "f-1"}') is False
    assert path.is_dir()


def test_a_hold_already_gone_reads_as_removed_and_a_folder_as_not(tmp_path):
    gone = tmp_path / "gone.lock"
    assert door.removed(gone) is True
    folder = tmp_path / "folder.lock"
    folder.mkdir()
    (folder / "inside").write_text("x", encoding="utf-8")
    assert door.removed(folder) is False
    assert (folder / "inside").is_file()


def test_a_hold_for_another_leg_gets_no_pid_named_on_it(tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    door.hold(place, "f-1", origin="f-1")
    path = door.hold_path(place)
    before = path.read_text(encoding="utf-8")
    door.held_by(place, "f-2", 4242)
    assert path.read_text(encoding="utf-8") == before
    door.release(place, "f-2")
    assert path.read_text(encoding="utf-8") == before


def test_a_start_of_a_name_kept_for_a_command_is_refused_and_starts_nothing(
        tmp_path):
    with pytest.raises(ValueError) as e:
        door.start("status", task="x", place=tmp_path)
    assert "a name agentweft keeps for a command" in str(e.value)
    assert not (Path(state.RUNS) / door.LEGS).exists()
    assert not door.hold_path(tmp_path).exists()


def test_a_start_whose_task_is_by_no_one_known_is_refused_and_starts_nothing(
        tmp_path):
    with pytest.raises(ValueError) as e:
        door.start("f", task="x", place=tmp_path, task_by="somebody")
    assert "is not who can write a task" in str(e.value)
    assert not (Path(state.RUNS) / door.LEGS).exists()
    assert not door.hold_path(tmp_path).exists()


@pytest.mark.parametrize("verb", [
    lambda: door.answer("f-none", "go"),
    lambda: door.resume("f-none"),
    lambda: door.cancel("f-none"),
])
def test_a_verb_on_a_run_that_is_not_there_says_no_run_called_it(verb):
    with pytest.raises(ValueError) as e:
        verb()
    assert str(e.value) == "no run called f-none"
    assert not (Path(state.RUNS) / door.LEGS).exists()


def test_a_leg_with_no_record_and_nothing_registered_is_shown_stopped():
    assert door.judged("f-none") == (True, None)


def test_a_settle_s_lock_that_is_a_folder_is_not_taken(tmp_path):
    lock = tmp_path / "f-1.settling"
    lock.mkdir()
    assert door.took(lock) is False
    assert lock.is_dir()


def test_a_settle_s_lock_held_by_a_live_writer_is_not_taken(tmp_path):
    import os

    lock = tmp_path / "f-1.settling"
    lock.write_text(str(os.getpid()), encoding="utf-8")
    assert door.took(lock) is False
    assert lock.read_text(encoding="utf-8") == str(os.getpid())


def test_a_settle_s_lock_cut_short_and_old_is_taken(tmp_path):
    import os

    lock = tmp_path / "f-1.settling"
    lock.write_text("", encoding="utf-8")
    old = time.time() - door.SETTLE_STALE - 5
    os.utime(lock, (old, old))
    assert door.took(lock) is True
    assert lock.read_text(encoding="utf-8") == str(os.getpid())


def test_a_leg_whose_first_event_has_no_time_began_now(tmp_path):
    folder = tmp_path / "f-1"
    folder.mkdir()
    (folder / events.FILE).write_text(
        json.dumps({"seq": 1, "ts": "yesterday"}) + NL, encoding="utf-8")
    before = door.now()
    began = door.leg_began(folder)
    assert before <= began <= door.now()
    (folder / events.FILE).write_text(
        json.dumps({"seq": 1, "ts": 7}) + NL, encoding="utf-8")
    assert before <= door.leg_began(folder) <= door.now()


def test_a_cancel_s_close_on_a_leg_with_no_record_writes_nothing(tmp_path):
    folder = Path(state.RUNS) / "f-1"
    folder.mkdir(parents=True)
    door.closed_on(folder, {"by": "operator:cli", "at": "x", "proof": "y"})
    assert list(folder.iterdir()) == []
    assert not (Path(state.RUNS) / "journal.md").exists()


def test_a_head_that_is_not_there_is_neither_retitled_nor_written(tmp_path):
    from agentweft.runner import summary

    folder = tmp_path / "f-1"
    folder.mkdir()
    door.uncarried(folder)
    door.retitled(folder, "cancelled")
    door.on_head(folder, door.NO_NEXT_LEG)
    assert not (folder / summary.FILE).exists()
    assert door.section_of(["# f f-1: x", "", "## left"],
                           "## the one decision") == []


def test_a_working_run_whose_record_keeps_no_path_for_its_place_holds_none(
        tmp_path):
    folder = Path(state.RUNS) / "f-1"
    folder.mkdir(parents=True)
    record = manifest.Manifest.new(folder, "f-1", "f", "f", ["a.md"],
                                   ("d", {}))
    # windows resolves a name with a NUL byte, to a path no place can have
    odd = [] if sys.platform == "win32" else ["a" + chr(0) + "b"]
    for workdir in odd + [5, ["x"]]:
        record.data.update(workdir=workdir)
        record.save()
        assert door.working() == {}, workdir
        assert door.holds() == {}, workdir
        assert door.in_progress(tmp_path) is None, workdir


def test_a_head_whose_first_line_is_no_title_is_not_retitled(tmp_path):
    from agentweft.runner import summary

    folder = tmp_path / "f-1"
    folder.mkdir()
    for text in ("", "no title here" + NL + "# f f-1: done", "# no colon"):
        (folder / summary.FILE).write_text(text, encoding="utf-8")
        door.retitled(folder, "cancelled")
        assert (folder / summary.FILE).read_text(encoding="utf-8") == text


def test_a_run_ended_or_working_on_a_leg_known_dead_holds_no_place(tmp_path):
    import subprocess

    place = tmp_path / "place"
    place.mkdir()
    done = subprocess.Popen([sys.executable, "-c", "pass"])
    done.wait()
    for name, data in (("f-1", {"state": manifest.FINISHED,
                                "outcome": "done"}),
                       ("f-2", {})):
        folder = Path(state.RUNS) / name
        folder.mkdir(parents=True)
        record = manifest.Manifest.new(folder, name, "f", "f", ["a.md"],
                                       ("d", {}))
        record.data.update(workdir=str(place), **data)
        record.save()
    (legs_folder() / "f-2.json").write_text(json.dumps(
        {"pid": done.pid, "argv": ["f"]}), encoding="utf-8")
    assert door.up("f-2") is False
    assert door.holds() == {}
    assert door.working() == {}
    assert door.in_progress(place) is None
