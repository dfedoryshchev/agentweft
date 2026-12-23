"""a handoff.md another program holds open as its run ends, as Word does: the
end says the file is behind and what the run cost, and the text it could not
take is kept with the run and written, once, by the next verb that finds the
file free. the recorded run finished with a file that said $0.40 for a run
that cost $1.16 and nothing the operator saw said so."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.clients.claude_code import ClaudeCode
from agentweft.mcp import server
from agentweft.runner import (door, doorcli, manifest, result, state,
                              stopping, stops, summary, taskstate)
from test_written_whole import NL, a_waiting_run, refusing

LATE = "handoff.late.md"
# the spend the recorded run's manifest holds, and the line its handoff kept
SPEND = {"calls": 5, "by_provider": {"claude-sub:login": 5},
         "counted": {"input": 280397, "output": 16148, "cache_read": 238525,
                     "cache_creation": 41776, "reasoning": 7555},
         "counted_calls": 5, "estimated": 0, "estimated_calls": 0,
         "priced_calls": 1, "unpriced": {"claude-opus-5-6": 4},
         "reported_calls": 5, "usd": "0.757927", "usd_estimated": "0",
         "reported": "1.15551039999999990"}
WAS = NL.join(["# f f-1: done", "", "suite: 5 of 5 gates passed", "", "## run",
               "- spend: 4 calls, reported $0.3976", ""])
NOW = WAS.replace("4 calls, reported $0.3976",
                  "5 calls, reported $1.1555, the retro's call included")


def windows_hold(path):
    """a handle as Word keeps one: others may read, none may write, swap or
    delete. -> what lets it go."""
    import ctypes
    from ctypes import wintypes

    k = manifest.kernel32()
    h = k.CreateFileW(str(path), 0x80000000, 1, None, 3, 0x80, None)
    assert h != wintypes.HANDLE(-1).value, ctypes.get_last_error()
    return lambda: k.CloseHandle(h)


@pytest.fixture(params=["refused", pytest.param("a handle", marks=(
    pytest.mark.skipif(os.name != "nt", reason="windows share modes")))])
def holding(request, monkeypatch):
    """-> hold(path) -> free()."""
    if request.param == "a handle":
        frees = []

        def hold(path):
            free = windows_hold(path)
            frees.append(free)

            def once():
                frees.remove(free)
                free()
            return once
        yield hold
        for free in frees:
            free()
        return

    def hold(path):
        held = refusing(monkeypatch, path.name)
        return held.clear
    yield hold


def a_finished_run(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "RUNS", tmp_path)
    m = manifest.Manifest.new(tmp_path / "f-1", "f-1", "f", "f", ["a.md"],
                              ("d", {}))
    m.mark("a.md", manifest.PASSED, "f-1")
    m.finish()
    m.ended(stops.DONE)
    m.data["spend"] = dict(SPEND)
    m.save()
    (m.folder / summary.FILE).write_bytes(WAS.encode("utf-8"))
    return m.folder


def behind(folder, holding):
    """the run's last write of its handoff, held. -> free()."""
    free = holding(folder / summary.FILE)
    assert manifest.written_whole(folder / summary.FILE,
                                  NOW.encode("utf-8")) is False
    return free


def text_of(folder):
    return (folder / summary.FILE).read_text(encoding="utf-8")


def show_of(run):
    found = door.status(run)
    return server.unfolded(server.called(found, client=ClaudeCode()))["show"]


def test_a_run_whose_handoff_is_held_through_its_retro(
        tmp_path, monkeypatch, holding, capsys):
    import test_record_wall as wall

    real, free = summary.write, []

    def write(folder, lines):
        path = real(folder, lines)
        free.append(holding(path))
        return path

    monkeypatch.setattr(summary, "write", write)
    _, record = wall.ran(tmp_path, monkeypatch)
    said = capsys.readouterr()
    assert record["outcome"] == stops.DONE
    assert "retro failed" not in said.out
    [line] = [l for l in said.out.split(NL)
              if l.startswith("handoff.md could not be updated")]
    assert "the run cost " in line
    folder = state.RUNS / record["run"]
    assert "the retro's call included" not in text_of(folder)
    assert "the retro's call included" in (folder / LATE).read_text(
        encoding="utf-8")
    assert door.status(record["run"])["handoff_late"] == line
    free[0]()
    monkeypatch.setattr(door, "RETOLD_S", 0)
    assert "handoff_late" not in door.status(record["run"])
    assert text_of(folder).count("the retro's call included") == 1
    assert not (folder / LATE).exists()


def test_every_face_says_the_file_is_behind_and_the_right_cost(
        tmp_path, monkeypatch, holding, capsys):
    folder = a_finished_run(tmp_path, monkeypatch)
    free = behind(folder, holding)
    show = show_of("f-1").split(NL)
    [line] = [l for l in show if l.startswith("handoff.md could not be ")]
    assert "older than the run's end" in line and "$1.16" in line
    assert "agentweft status f-1" in line
    at = show.index(line)
    assert show[at - 1] == "" and show[at + 2].startswith("handoff: ")
    capsys.readouterr()
    monkeypatch.setattr(sys, "argv", ["run.py", "status", "f-1"])
    assert doorcli.cmd_status() == 0
    assert line in capsys.readouterr().out.split(NL)
    free()


@pytest.mark.parametrize("verb", ["status", "cancel", "the next leg"])
def test_the_next_verb_writes_what_is_missing_once(tmp_path, monkeypatch,
                                                   holding, verb):
    folder = a_finished_run(tmp_path, monkeypatch)
    behind(folder, holding)()
    if verb == "status":
        assert "handoff_late" not in door.status("f-1")
    elif verb == "cancel":
        with pytest.raises(door.Ended):
            door.cancel("f-1")
    else:
        monkeypatch.setattr(door, "spawn", lambda *a, **k: 0)
        door.next_leg("f-1", {"run": "f-1", "flow": "f"}, [], {}, False)
    assert text_of(folder) == NOW
    assert not (folder / LATE).exists()
    assert "untold" not in manifest.load(folder).data
    (folder / summary.FILE).write_bytes(b"# f f-1: done, my notes")
    door.status("f-1")
    assert text_of(folder) == "# f f-1: done, my notes"


def test_a_held_handoff_is_not_tried_at_each_poll(tmp_path, monkeypatch,
                                                  holding, capsys):
    folder = a_finished_run(tmp_path, monkeypatch)
    behind(folder, holding)
    tried, real = [], manifest.replaced

    def counted(tmp, path, *a, **k):
        tried.extend([path] if Path(path).name == summary.FILE else [])
        return real(tmp, path, *a, **k)

    monkeypatch.setattr(manifest, "replaced", counted)
    for _ in range(6):
        assert door.status("f-1")["handoff_late"]
    assert len(tried) == 2
    assert capsys.readouterr().err.count("not written: ") == 1


def test_a_handoff_changed_since_is_never_written_over(tmp_path, monkeypatch,
                                                       holding):
    folder = a_finished_run(tmp_path, monkeypatch)
    behind(folder, holding)()
    time.sleep(0.05)
    (folder / summary.FILE).write_bytes(b"# f f-1: done, my notes")
    line = door.status("f-1")["handoff_late"]
    assert text_of(folder) == "# f f-1: done, my notes"
    assert "is not written over it" in line and LATE in line
    assert "$1.16" in line
    assert (folder / LATE).read_bytes() == NOW.encode("utf-8")


FIRST = "handoff.late-1.md"
EDIT = b"# f f-1: done, my notes"
MORE = EDIT + b"\n\nretro: one line"


def written_behind_an_edit(folder, holding):
    """an update held and kept, an edit of the file, then the next write of
    it, built on that edit, held too. -> free()."""
    behind(folder, holding)()
    time.sleep(0.05)
    (folder / summary.FILE).write_bytes(EDIT)
    time.sleep(0.05)
    free = holding(folder / summary.FILE)
    assert manifest.newest_handoff(folder).read_bytes() == EDIT
    assert manifest.written_whole(folder / summary.FILE, MORE) is False
    return free


def test_a_second_held_write_after_an_edit_keeps_the_first_update(
        tmp_path, monkeypatch, holding):
    folder = a_finished_run(tmp_path, monkeypatch)
    free = written_behind_an_edit(folder, holding)
    assert (folder / FIRST).read_bytes() == NOW.encode("utf-8")
    assert (folder / LATE).read_bytes() == MORE
    line = door.status("f-1")["handoff_late"]
    assert "its last update is kept in " + LATE in line
    assert line.endswith("; an earlier one, which handoff.md was changed after,"
                         " is not written in: it is in " + FIRST)
    free()
    monkeypatch.setattr(door, "RETOLD_S", 0)
    line = door.status("f-1")["handoff_late"]
    assert text_of(folder).encode("utf-8") == MORE
    assert not (folder / LATE).exists()
    assert (folder / FIRST).read_bytes() == NOW.encode("utf-8")
    assert line == ("handoff.md was changed after an update of it could not be"
                    " written, so that update is not written over it: it is in "
                    + FIRST + ". the run cost $1.16")


def test_a_third_held_write_takes_the_next_number(tmp_path, monkeypatch,
                                                  holding):
    folder = a_finished_run(tmp_path, monkeypatch)
    written_behind_an_edit(folder, holding)()
    time.sleep(0.05)
    (folder / summary.FILE).write_bytes(b"more notes")
    free = holding(folder / summary.FILE)
    assert manifest.written_whole(folder / summary.FILE, b"third") is False
    assert [(folder / n).read_bytes() for n in (
        FIRST, "handoff.late-2.md", LATE)] == [NOW.encode("utf-8"), MORE,
                                               b"third"]
    line = door.status("f-1")["handoff_late"]
    assert line.endswith("are not written in: they are in " + FIRST
                         + " and handoff.late-2.md")
    free()


def test_a_kept_update_that_cannot_be_moved_is_not_replaced(
        tmp_path, monkeypatch, holding):
    folder = a_finished_run(tmp_path, monkeypatch)
    behind(folder, holding)()
    time.sleep(0.05)
    (folder / summary.FILE).write_bytes(EDIT)
    frees = [holding(folder / summary.FILE)]
    real = manifest.replaced

    def refused(tmp, path, *a, **k):
        if LATE in (Path(tmp).name, Path(path).name):
            raise PermissionError(13, "held", str(path))
        return real(tmp, path, *a, **k)

    monkeypatch.setattr(manifest, "replaced", refused)
    assert manifest.written_whole(folder / summary.FILE, MORE) is False
    assert (folder / LATE).read_bytes() == NOW.encode("utf-8")
    assert (folder / FIRST).read_bytes() == MORE
    line = door.status("f-1")["handoff_late"]
    assert LATE in line and FIRST in line
    assert text_of(folder).encode("utf-8") == EDIT
    frees[0]()


def test_a_cancel_of_a_run_whose_handoff_is_held(tmp_path, monkeypatch,
                                                 holding):
    folder = a_waiting_run(tmp_path, monkeypatch)
    free = holding(folder / summary.FILE)
    stopping.stop_run("f-1", "operator:cli")
    found = door.status("f-1")
    assert found["status"] == taskstate.CANCELLED
    assert found["head"].startswith("# f f-1: cancelled at a.md by ")
    assert found["handoff_late"]
    free()
    monkeypatch.setattr(door, "RETOLD_S", 0)
    assert "handoff_late" not in door.status("f-1")
    assert text_of(folder).startswith("# f f-1: cancelled at a.md by ")
    assert text_of(folder).count(door.NO_NEXT_LEG) == 1
    assert "untold" not in json.dumps(manifest.load(folder).data)


@pytest.mark.parametrize("spend, said", [
    (SPEND, "$1.16"),
    (dict(SPEND, reported_calls=4), "$0.76 and more: 4 of 5 calls have no"
     " price"),
    (dict(SPEND, reported_calls=0, unpriced={}, priced_calls=5), "$0.76"),
    (dict(SPEND, reported_calls=0, priced_calls=0),
     "an amount not known: no call of it has a price"),
    ({}, "$0.00")])
def test_the_cost_is_what_every_call_reported_or_the_part_with_a_price(
        spend, said):
    assert result.dollars(spend) == said


def test_a_file_a_step_put_under_the_kept_name_is_never_the_run_s(tmp_path):
    for name in (LATE, FIRST):
        (tmp_path / name).write_text("put there", encoding="utf-8")
    summary.write(tmp_path, ["# f f-1: done"])
    assert [p.name for p in tmp_path.iterdir()] == [summary.FILE]
