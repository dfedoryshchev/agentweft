"""a retro cut off before its fence is put back when the next run starts in
its place, but never over what may be the operator's later work: a path
changed after the retro's last write is left, every path is left when HEAD
moved since that run ended, a run whose liveness cannot be told is left,
and a journal that cannot be read, or a fault on one, is said in a line."""
import json
import os
import sys
import time

sys.path.insert(0, ".")
from agentweft.guardrails import retrofence
from agentweft.runner import door, retro, state

from test_retro_fence_shapes import by_tools, place

NL = chr(10)


def cut(tmp_path, monkeypatch, writes):
    where = place(tmp_path)
    run, opened = by_tools(where, writes)
    monkeypatch.setattr(state, "RUNS", run.parent)
    monkeypatch.setattr(door, "up", lambda leg: False)
    return where, run, opened


def aged(opened, seconds=600):
    log = opened / retrofence.JOURNAL_FILE
    then = time.time() - seconds
    os.utime(str(log), (then, then))


def test_a_path_the_operator_changed_after_the_cut_off_stays_as_found(
        tmp_path, monkeypatch):
    where, _, opened = cut(tmp_path, monkeypatch, {"app.py": "x = 2" + NL,
                                                   "docs/new.md": "n" + NL})
    aged(opened)
    (where / "app.py").write_text("x = 99 operator" + NL, encoding="utf-8")
    old = time.time() - 900
    os.utime(str(where / "docs" / "new.md"), (old, old))
    said = retro.cut_off(where)
    assert (where / "app.py").read_text(encoding="utf-8") \
        == "x = 99 operator" + NL
    assert not (where / "docs" / "new.md").exists()
    assert any(line.startswith("run-1: left app.py: ")
               and retrofence.LATER_WORK in line for line in said)
    assert ("run-1: " + retrofence.LEFT_LATER.format("app.py")) in said
    assert not retrofence.interrupted(opened)


def test_every_path_stays_when_head_moved_since_the_run_ended(
        tmp_path, monkeypatch):
    from agentweft.runner import manifest

    where, run, opened = cut(tmp_path, monkeypatch, {"app.py": "x = 2" + NL})
    (run / manifest.FILE).write_text(json.dumps(
        {"run": run.name, "state": "finished", "steps": [],
         "tree": {"head": "0" * 40, "dirty": {}}}),
        encoding="utf-8")
    said = retro.cut_off(where)
    assert (where / "app.py").read_text(encoding="utf-8") == "x = 2" + NL
    assert any(retrofence.HEAD_MOVED in line for line in said)


def test_a_squashed_run_s_cut_off_retro_is_held_to_the_head_it_started_on(
        tmp_path, monkeypatch):
    from agentweft.guardrails import shellwrite
    from agentweft.providers import cli_provider, fake_provider
    from agentweft.runner import manifest

    where = place(tmp_path)
    started = manifest.tree(where)["head"]
    run = where.parent / "runs" / "run-1"
    opened = retrofence.open_journal(run, where, head=started)
    fake_provider.write_into(where, {"app.py": "x = 2" + NL},
                             cli_provider.retro_hook(
                                 where, run / shellwrite.FILE, journal=opened))
    monkeypatch.setattr(state, "RUNS", run.parent)
    monkeypatch.setattr(door, "up", lambda leg: False)
    (run / manifest.FILE).write_text(json.dumps(
        {"run": run.name, "state": "finished", "steps": [],
         "tree": {"head": "0" * 40, "dirty": {}}}),
        encoding="utf-8")
    said = retro.cut_off(where)
    assert (where / "app.py").read_text(encoding="utf-8") == "x = 1" + NL
    assert not any(retrofence.HEAD_MOVED in line for line in said)


def test_a_run_whose_liveness_cannot_be_told_is_left_and_said(
        tmp_path, monkeypatch):
    where, _, opened = cut(tmp_path, monkeypatch, {"app.py": "x = 2" + NL})
    monkeypatch.setattr(door, "up", lambda leg: None)
    assert retro.cut_off(where) == ["run-1: " + retro.CUT_OFF_LIVE]
    assert (where / "app.py").read_text(encoding="utf-8") == "x = 2" + NL
    assert retrofence.interrupted(opened)


def test_a_journal_whose_copies_cannot_be_read_is_said_not_skipped(
        tmp_path, monkeypatch):
    where, _, opened = cut(tmp_path, monkeypatch, {"app.py": "x = 2" + NL})
    for blob in (opened / retrofence.PRE).iterdir():
        blob.write_bytes(b"not the copy")
    [line] = retro.cut_off(where)
    assert line.startswith("run-1: " + retro.CUT_OFF_UNREAD)
    assert (where / "app.py").read_text(encoding="utf-8") == "x = 2" + NL


def test_a_fault_on_one_journal_is_a_line_and_the_start_goes_on(
        tmp_path, monkeypatch):
    where, _, _ = cut(tmp_path, monkeypatch, {"app.py": "x = 2" + NL})

    def broken(where, folder, here):
        raise RuntimeError("boom")
    monkeypatch.setattr(retro, "cut_off_one", broken)
    assert retro.cut_off(where) == [
        "run-1: " + retro.CUT_OFF_FAULT + "RuntimeError: boom"]
