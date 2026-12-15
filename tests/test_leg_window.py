"""a leg started apart from its caller opens no window: on Windows it is
started with a console of its own that is never shown, so what it starts in
turn (python, a test command, a model's cli) shares that hidden console
instead of each opening a new one."""
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import door

NO_WINDOW = 0x08000000
DETACHED = 0x00000008
NEW_GROUP = 0x00000200
NEW_CONSOLE = 0x00000010


def started(monkeypatch, tmp_path, refuse_breakaway=False):
    calls = []

    class FakePopen:
        def __init__(self, argv, creationflags=0, **kw):
            calls.append(creationflags)
            if refuse_breakaway and creationflags & door.BREAKAWAY:
                raise OSError("access is denied")
            self.pid = 4242

    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(door.sys, "platform", "win32")
    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    monkeypatch.setattr(subprocess, "DETACHED_PROCESS", DETACHED,
                        raising=False)
    monkeypatch.setattr(subprocess, "CREATE_NEW_PROCESS_GROUP", NEW_GROUP,
                        raising=False)
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", NO_WINDOW,
                        raising=False)
    door.spawn(["f", "--force"], "f-20261203-120000", {}, detached=True)
    return calls


def test_a_detached_leg_on_windows_has_a_hidden_console(monkeypatch,
                                                        tmp_path):
    [flags] = started(monkeypatch, tmp_path)
    assert flags & NO_WINDOW
    assert flags & NEW_GROUP
    assert flags & door.BREAKAWAY
    assert not flags & DETACHED
    assert not flags & NEW_CONSOLE


def test_a_job_that_refuses_breakaway_still_gets_no_window(monkeypatch,
                                                           tmp_path):
    first, second = started(monkeypatch, tmp_path, refuse_breakaway=True)
    assert first & door.BREAKAWAY
    assert second & NO_WINDOW and second & NEW_GROUP
    assert not second & door.BREAKAWAY
    assert not (first | second) & DETACHED


def test_nothing_in_the_package_starts_a_process_without_a_console():
    from pathlib import Path

    root = Path(door.__file__).resolve().parents[1]
    offenders = [str(p.relative_to(root)) for p in root.rglob("*.py")
                 if "DETACHED_PROCESS" in p.read_text(encoding="utf-8")
                 or "CREATE_NEW_CONSOLE" in p.read_text(encoding="utf-8")]
    assert offenders == []


@pytest.mark.skipif(sys.platform == "win32", reason="the other systems' leg")
def test_elsewhere_a_detached_leg_is_a_session_of_its_own(monkeypatch,
                                                          tmp_path):
    seen = {}

    class FakePopen:
        def __init__(self, argv, **kw):
            seen.update(kw)
            self.pid = 4242

    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    # no process has the stand-in's pid: reading its birth would ask ps
    monkeypatch.setattr(door.tree, "born", lambda pid: None)
    door.spawn(["f"], "f-20261203-120000", {}, detached=True)
    assert seen.get("start_new_session") is True
    assert "creationflags" not in seen
