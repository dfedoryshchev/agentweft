"""a leg's record is read by other processes while the leg runs (a server
polling a task, the window's status line, `agentweft status`). on Windows a
reader that has the file open makes the leg's swap of a new copy fail, and a
leg whose save raised ended its run as a fault. its save waits the read
out. no process is started here: a thread holds the file."""
import json
import os
import sys
import threading
import time

import pytest

sys.path.insert(0, ".")
from agentweft.runner import manifest


def made(tmp_path):
    record = manifest.Manifest.new(tmp_path / "f-1", "f-1", "f", "f",
                                   ["a.md"], ("d", {}))
    record.save()
    return record


def test_a_save_waits_out_a_reader_that_holds_the_record(tmp_path):
    record = made(tmp_path)
    held = open(tmp_path / "f-1" / manifest.FILE, "rb")
    closer = threading.Timer(0.3, held.close)
    closer.start()
    try:
        record.data["outcome"] = "done"
        record.save()
    finally:
        closer.join()
        held.close()
    assert manifest.load(tmp_path / "f-1").data["outcome"] == "done"


def test_two_writers_held_up_by_one_reader_each_swap_their_own_copy(
        tmp_path):
    a, b = made(tmp_path), manifest.load(tmp_path / "f-1")
    held = open(tmp_path / "f-1" / manifest.FILE, "rb")
    errors = []

    def save(record, outcome):
        try:
            record.data["outcome"] = outcome
            record.save()
        except Exception as e:
            errors.append(type(e).__name__)

    one = threading.Thread(target=save, args=(a, "from a"))
    one.start()
    time.sleep(0.2)
    two = threading.Thread(target=save, args=(b, "from b"))
    two.start()
    time.sleep(0.2)
    held.close()
    one.join(10)
    two.join(10)
    assert errors == []
    now = json.loads((tmp_path / "f-1" / manifest.FILE).read_text(
        encoding="utf-8"))
    assert now["outcome"] in ("from a", "from b")
    assert [p.name for p in (tmp_path / "f-1").iterdir()
            if p.name.endswith(".tmp")] == []


@pytest.mark.skipif(os.name != "nt", reason="the swap refusal is Windows's")
def test_our_own_reader_never_holds_a_save_up(tmp_path):
    record = made(tmp_path)
    held = manifest.opened_shared(tmp_path / "f-1" / manifest.FILE)
    try:
        record.data["outcome"] = "done"
        began = time.monotonic()
        manifest.replaced(*swap_of(record), secs=0.5)
        assert time.monotonic() - began < 0.5
        assert held.read()
    finally:
        held.close()
    assert manifest.load(tmp_path / "f-1").data["outcome"] == "done"


def swap_of(record):
    path = record.folder / manifest.FILE
    tmp = manifest.writer_tmp(path)
    tmp.write_bytes(json.dumps(record.data).encode("utf-8"))
    return tmp, path
