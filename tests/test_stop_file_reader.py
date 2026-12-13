"""a file another process may be reading is swapped, not refused: the run's
stop file when a cancel closes the run on it while a status reads it, and a
flow's last-run file when it is saved while another run reads it."""
import json
import sys
import threading
import time

sys.path.insert(0, ".")
from agentweft.runner import state, stopping

SAID = {"by": "operator:cli", "at": "2026-12-03T12:00:00Z", "proof": "leg"}


def held_open_for_a_moment(path, secs=0.3):
    """-> a thread that opens `path` the way a plain reader does and lets
    it go after `secs`, started once the file is open."""
    opened = threading.Event()

    def read():
        with open(str(path), "rb"):
            opened.set()
            time.sleep(secs)
    t = threading.Thread(target=read, daemon=True)
    t.start()
    assert opened.wait(10)
    return t


def test_a_run_is_closed_while_a_plain_reader_holds_its_stop_file():
    stopping.stop_run("f-1", "operator:cli")
    reader = held_open_for_a_moment(stopping.run_path("f-1"))
    stopping.closed("f-1", SAID)
    reader.join(10)
    assert stopping.held("f-1")["cancelled"] == SAID


def test_a_run_is_closed_while_its_status_is_read_over_and_over():
    stopping.stop_run("f-1", "operator:cli")
    done = threading.Event()
    failed = []

    def look():
        while not done.is_set():
            try:
                stopping.held("f-1")
            except Exception as e:
                failed.append(e)
    t = threading.Thread(target=look, daemon=True)
    t.start()
    try:
        for i in range(200):
            stopping.closed("f-1", dict(SAID, proof=str(i)))
    finally:
        done.set()
        t.join(10)
    assert failed == []
    assert stopping.held("f-1")["cancelled"]["proof"] == "199"


def refusing(monkeypatch, error, times=None):
    """make every open of a stop file raise `error`, or only the first
    `times` opens; -> the count of opens tried."""
    from agentweft.runner import manifest

    tried = []
    real = manifest.opened_shared

    def opened(path):
        tried.append(path)
        if times is None or len(tried) <= times:
            raise error
        return real(path)
    monkeypatch.setattr(manifest, "opened_shared", opened)
    return tried


def test_a_stop_file_held_by_another_reader_still_stands(monkeypatch):
    stopping.stop_run("f-1", "operator:cli")
    tried = refusing(monkeypatch, PermissionError(13, "held"))
    asked = stopping.held("f-1")
    assert asked is not None and asked["by"] == "?"
    assert len(tried) > 1


def test_a_stop_file_held_for_a_moment_is_read_once_it_is_let_go(monkeypatch):
    stopping.stop_run("f-1", "operator:cli")
    refusing(monkeypatch, PermissionError(13, "held"), times=2)
    assert stopping.held("f-1")["by"] == "operator:cli"


def test_any_other_error_reading_a_stop_file_still_stands(monkeypatch):
    stopping.stop_run("f-1", "operator:cli")
    refusing(monkeypatch, OSError(5, "io"))
    assert stopping.held("f-1") is not None


def test_no_stop_file_is_no_stop():
    assert stopping.held("f-none") is None


def test_a_held_stop_file_keeps_a_leg_from_starting(monkeypatch):
    from agentweft.runner import door

    stopping.stop_run("f-1", "operator:cli")
    refusing(monkeypatch, PermissionError(13, "held"))
    found = {"run": "f-1", "flow": "f"}
    try:
        door.next_leg("f-1", found, [], {}, False)
    except ValueError as e:
        assert "being cancelled" in str(e)
    else:
        raise AssertionError("a leg started while the run's stop stood")


def test_a_flow_s_last_run_is_saved_while_a_reader_holds_it(tmp_path):
    state.save_state("f", {"last_run": "one"}, tmp_path)
    reader = held_open_for_a_moment(state._path("f", tmp_path, None))
    state.save_state("f", {"last_run": "two"}, tmp_path)
    reader.join(10)
    assert json.loads(state._path("f", tmp_path, None).read_text(
        encoding="utf-8")) == {"last_run": "two"}
