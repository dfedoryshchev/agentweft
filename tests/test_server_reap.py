"""elsewhere than Windows a leg the MCP server started apart from itself is
its child, and a child that ended stays in the process table, reading as
running, until its parent reads its exit: the server reads it on every
request and every look at a leg."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.mcp import server
from agentweft.runner import door, tree


class Table(object):
    """the children the kernel holds for this process: pid -> exit code,
    None while the child runs."""

    def __init__(self):
        self.rows = {}
        self.read = []

    def popen(self, table):
        class Child(object):
            def __init__(self, argv, **kw):
                self.pid = 4000 + len(table.rows)
                self.returncode = None
                table.rows[self.pid] = None

            def poll(self):
                if self.returncode is None and self.pid in table.rows and \
                        table.rows[self.pid] is not None:
                    self.returncode = table.rows.pop(self.pid)
                    table.read.append(self.pid)
                return self.returncode

        return Child


@pytest.fixture
def table(tmp_path, monkeypatch):
    t = Table()
    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(door.subprocess, "Popen", t.popen(t))
    monkeypatch.setattr(tree, "born", lambda pid: "1")
    # no process has a stand-in's pid: reading it as ended would ask ps
    monkeypatch.setattr(tree, "zombie", lambda pid: False)
    monkeypatch.setattr(door, "STARTED", [], raising=False)
    return t


def started(monkeypatch, platform, name):
    monkeypatch.setattr(door.sys, "platform", platform)
    return door.spawn(["flow"], name, {}, True)


def test_a_detached_leg_that_ended_is_read_on_the_server_s_next_request(
        table, monkeypatch):
    pid = started(monkeypatch, "linux", "flow-1")
    other = started(monkeypatch, "linux", "flow-2")
    table.rows[pid] = 0
    server.Server().handle({"method": "initialize", "params": {}})
    assert table.read == [pid]
    assert other in table.rows
    table.rows[other] = 1
    server.Server().handle({"method": "initialize", "params": {}})
    assert table.read == [pid, other]
    assert table.rows == {}


def test_a_look_at_a_leg_reads_the_exit_of_one_that_ended(table, monkeypatch):
    pid = started(monkeypatch, "linux", "flow-1")
    table.rows[pid] = 0
    door.up("flow-1")
    assert table.read == [pid]


def test_a_leg_still_running_is_left_in_the_table(table, monkeypatch):
    pid = started(monkeypatch, "linux", "flow-1")
    door.reap()
    assert table.read == [] and table.rows == {pid: None}


def test_on_windows_no_child_is_kept_to_be_read(table, monkeypatch):
    for flag in ("CREATE_NO_WINDOW", "CREATE_NEW_PROCESS_GROUP"):
        monkeypatch.setattr(door.subprocess, flag, 0, raising=False)
    started(monkeypatch, "win32", "flow-1")
    assert door.STARTED == []
    monkeypatch.setattr(door.sys, "platform", "linux")
    assert door.reap() == []


def state_of(pid):
    """-> the one-letter state /proc gives the process `pid`, None once the
    kernel holds no row for it."""
    try:
        raw = open("/proc/%d/stat" % pid).read()
    except OSError:
        return None
    # the second field is the command in brackets and may hold spaces
    return raw[raw.rindex(")") + 2:].split()[0]


@pytest.mark.skipif(not sys.platform.startswith("linux"),
                    reason="reads a child's state from /proc")
def test_a_real_detached_leg_that_ended_is_no_zombie_after_a_request(
        tmp_path, monkeypatch):
    import time

    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(door, "LAUNCH", [sys.executable, "-c", "pass"])
    monkeypatch.setattr(door, "STARTED", [])
    pid = door.spawn(["flow"], "flow-1", {}, True)
    child = door.STARTED[0]
    try:
        assert child.pid == pid
        born = tree.born(pid)
        end = time.monotonic() + 30
        while state_of(pid) != "Z" and time.monotonic() < end:
            time.sleep(0.05)
        assert state_of(pid) == "Z"
        server.Server().handle({"method": "initialize", "params": {}})
        # a pid freed by the read may be handed to a new process at once
        assert state_of(pid) is None or tree.born(pid) != born
        assert child.returncode == 0 and door.STARTED == []
    finally:
        if child.returncode is None:
            child.kill()
            child.wait()
