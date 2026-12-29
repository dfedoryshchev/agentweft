"""the error paths of a leg's tree reads: a registration that is missing, cut
short, a folder, a dangling link or a kind this system cannot read never
reads as an empty tree, a second leg of an id never takes a registration
it cannot show is gone, and a host that cannot list its processes reads
its tree as unknown. the processes here are short python stand-ins, each
ended and read back at the end."""
import json
import os
import subprocess
import sys
import time

import pytest

sys.path.insert(0, ".")
from agentweft.runner import state as runs_state
from agentweft.runner import tree
from conftest import link_file

WINDOWS = sys.platform == "win32"
ON_LEDGER = pytest.mark.skipif(WINDOWS, reason="a leg keeps a ledger of its"
                               " groups on the other systems, and a job here")
LEG = "f-2026-12-21-200004"
# no process is ever numbered past the system's pid_max
GONE = 4194305


@pytest.fixture
def legs(tmp_path, monkeypatch):
    monkeypatch.setattr(runs_state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(tree, "OWNED", {})
    tree.folder().mkdir(parents=True)
    return tree.folder()


def registered(said, leg=LEG):
    tree.registration(leg).write_text(json.dumps(said), encoding="utf-8")


def me():
    return {"pid": os.getpid(), "born": tree.born(os.getpid()), "run": LEG}


def sleeper():
    return subprocess.Popen([sys.executable, "-c",
                             "import time; time.sleep(60)"])


def deaf():
    """-> a process leading a group of its own that a SIGTERM does not end."""
    p = subprocess.Popen(
        [sys.executable, "-c", "import signal, time\n"
         "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
         "print('up', flush=True)\ntime.sleep(60)\n"],
        stdout=subprocess.PIPE, start_new_session=True)
    # the ask must not reach it before it ignores one
    p.stdout.readline()
    p.stdout.close()
    return p


def old(path, seconds=60):
    when = time.time() - seconds
    os.utime(str(path), (when, when))


def no_proc(tmp_path, monkeypatch):
    bare = tmp_path / "no-proc"
    bare.mkdir()
    monkeypatch.setattr(tree, "PROC", bare)


def bin_with(tmp_path, monkeypatch, **programs):
    where = tmp_path / "bin"
    where.mkdir()
    for name, body in programs.items():
        (where / name).write_text("#!/bin/sh\n" + body + "\n",
                                  encoding="utf-8")
        (where / name).chmod(0o755)
    monkeypatch.setenv("PATH", str(where))
    return where


def test_a_leg_with_no_registration_names_no_ledger_and_holds_no_groups(
        legs):
    assert tree.groups_path(LEG) is None
    assert tree.groups(LEG) == {}


def test_a_sweep_with_no_legs_folder_takes_nothing_away(tmp_path,
                                                        monkeypatch):
    monkeypatch.setattr(runs_state, "RUNS", tmp_path / "never-made")
    assert tree.swept(LEG) == []
    assert not (tmp_path / "never-made").exists()


@ON_LEDGER
def test_a_sweep_takes_away_each_ledger_a_gone_process_left(legs):
    first = legs / (LEG + "." + str(GONE) + "-" + "a" * 12 + ".groups")
    second = legs / (LEG + "." + str(GONE + 1) + "-" + "b" * 12 + ".groups")
    first.write_text(str(GONE) + " -\n", encoding="utf-8")
    second.write_text("", encoding="utf-8")
    assert sorted(tree.swept(LEG)) == sorted([first.name, second.name])
    assert not first.exists() and not second.exists()


def test_a_ledger_name_that_is_a_folder_is_kept_by_a_sweep(legs):
    held = legs / (LEG + "." + str(GONE) + "-" + "c" * 12 + ".groups")
    held.mkdir()
    (held / "inside").write_text("x", encoding="utf-8")
    assert tree.swept(LEG) == []
    assert (held / "inside").read_text(encoding="utf-8") == "x"


def test_a_birth_with_no_proc_entry_and_no_ps_reads_as_unknown(
        tmp_path, monkeypatch):
    bin_with(tmp_path, monkeypatch)
    assert tree.born(GONE) is None


@pytest.mark.parametrize("pid", [0, -4, "12", None, 1.5])
def test_a_pid_that_is_no_process_number_is_never_read_alive_or_gone(pid):
    assert tree.alive(pid, "1") is None
    assert tree.born(pid) is None


@pytest.mark.skipif(WINDOWS, reason="windows reads a birth of every process"
                    " this user may open")
def test_a_running_process_whose_birth_cannot_be_read_is_neither_alive_nor_gone(
        monkeypatch):
    monkeypatch.setattr(tree, "born", lambda pid: None)
    assert tree.alive(os.getpid(), "1") is None


@pytest.mark.skipif(not WINDOWS, reason="process 4 is windows' own")
def test_on_windows_a_process_this_user_may_not_open_is_no_leg_of_his():
    assert tree.alive(4, "1") is False


@pytest.mark.skipif(WINDOWS, reason="windows is asked for a handle, never"
                    " sent a signal")
def test_a_process_that_cannot_be_signalled_is_neither_alive_nor_gone(
        monkeypatch):
    def refused(pid, sig):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(tree, "born", lambda pid: None)
    monkeypatch.setattr(tree.os, "kill", refused)
    assert tree.alive(1, "1") is None


@pytest.mark.skipif(not hasattr(os, "waitid"), reason="needs a child kept"
                    " after its end, and ps")
def test_a_host_with_no_proc_reads_an_ended_child_as_ended_by_ps(
        tmp_path, monkeypatch):
    no_proc(tmp_path, monkeypatch)
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    try:
        # ended, and its exit not yet read
        os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT)
        assert tree.zombie(child.pid) is True
        assert tree.zombie(os.getpid()) is False
    finally:
        child.wait()


def test_a_host_with_neither_proc_nor_ps_reads_no_process_as_ended(
        tmp_path, monkeypatch):
    no_proc(tmp_path, monkeypatch)
    bin_with(tmp_path, monkeypatch)
    assert tree.zombie(os.getpid()) is False


def test_a_host_whose_ps_fails_reads_a_ledger_tree_as_unknown(
        tmp_path, monkeypatch, legs):
    no_proc(tmp_path, monkeypatch)
    bin_with(tmp_path, monkeypatch, ps="echo refused >&2\nexit 1")
    registered(dict(me(), kind=tree.LEDGER))
    assert tree.table() is None
    assert tree.members(LEG) is None
    assert tree.empty(LEG) is None
    assert tree.kill(LEG) is None


def test_a_registration_cut_while_it_is_written_keeps_a_second_leg_out(legs):
    tree.registration(LEG).write_text('{"pid": 12', encoding="utf-8")
    with pytest.raises(tree.Taken):
        tree.claim(LEG, me())
    assert tree.registration(LEG).read_text(encoding="utf-8") == '{"pid": 12'


def test_a_registration_left_cut_short_long_ago_is_taken_over(legs):
    tree.registration(LEG).write_text('{"pid": 12', encoding="utf-8")
    old(tree.registration(LEG))
    tree.claim(LEG, me())
    said = json.loads(tree.registration(LEG).read_text(encoding="utf-8"))
    assert said == dict(me(), kind=tree.NONE)


def test_a_registration_that_is_a_dangling_link_is_taken_over(legs, tmp_path):
    link_file(tree.registration(LEG), tmp_path / "nowhere.json")
    tree.claim(LEG, me())
    assert not tree.registration(LEG).is_symlink()
    assert tree.registered(LEG)["pid"] == os.getpid()
    assert not (tmp_path / "nowhere.json").exists()


def test_a_registration_that_is_a_folder_keeps_every_leg_out(legs):
    tree.registration(LEG).mkdir()
    old(tree.registration(LEG))
    with pytest.raises(tree.Taken):
        tree.claim(LEG, me())
    assert tree.registration(LEG).is_dir()


def test_a_registration_of_this_same_process_is_written_again(legs):
    registered(dict(me(), kind=tree.SESSION, run="an-older-run"))
    tree.claim(LEG, me())
    assert tree.registered(LEG) == dict(me(), kind=tree.NONE)


def test_a_registration_of_a_gone_process_is_taken_over(legs):
    registered({"pid": GONE, "born": "1", "kind": tree.SESSION, "sid": GONE,
                "run": LEG})
    tree.claim(LEG, me())
    assert tree.registered(LEG)["pid"] == os.getpid()


FDS = "/dev/fd"


@pytest.mark.skipif(not os.path.isdir(FDS), reason="the reaper is the other"
                    " systems', and so is a list of the open files")
def test_a_reaper_that_cannot_start_is_none_and_leaves_no_pipe_open(
        tmp_path, monkeypatch, legs):
    monkeypatch.setattr(tree.sys, "executable", str(tmp_path / "no-python"))
    before = sorted(os.listdir(FDS))
    assert tree.reaper(LEG) is None
    assert sorted(os.listdir(FDS)) == before
    assert "pipe" not in tree.OWNED


def test_a_ledger_leg_with_nothing_registered_notes_and_forgets_nothing(
        legs, monkeypatch):
    monkeypatch.setattr(tree, "OWNED", {"leg": LEG, "kind": tree.LEDGER})
    tree.noted(os.getpid())
    tree.forgot(os.getpid())
    assert list(legs.iterdir()) == []


def test_a_session_registration_with_no_session_id_is_never_read_as_empty(
        legs):
    registered(dict(me(), kind=tree.SESSION))
    assert tree.members(LEG) is None
    assert tree.empty(LEG) is None
    assert tree.kill(LEG) is None


@pytest.mark.skipif(sys.platform == "win32", reason="a job opens there")
def test_a_job_registration_read_off_windows_is_never_read_as_empty(legs):
    registered(dict(me(), kind=tree.JOB, name=tree.name(LEG)))
    assert tree.members(LEG) is None
    assert tree.empty(LEG) is None
    assert tree.kill(LEG) is None


def test_a_kill_of_an_unowned_leg_that_is_gone_reads_its_tree_empty(legs):
    registered({"pid": GONE, "born": "1", "kind": tree.NONE, "run": LEG})
    assert tree.kill(LEG) is True


def test_a_kill_of_an_unowned_leg_that_runs_ends_it(legs):
    leg = sleeper()
    try:
        registered({"pid": leg.pid, "born": tree.born(leg.pid),
                    "kind": tree.NONE, "run": LEG})
        assert tree.empty(LEG) is False
        tree.kill(LEG)
        assert leg.wait(10) == (1 if WINDOWS else -9)
        assert tree.empty(LEG) is True
    finally:
        if leg.poll() is None:
            leg.kill()
            leg.wait()


def test_a_short_call_with_no_timeout_is_refused_before_it_runs():
    calls = []
    with pytest.raises(ValueError):
        tree.ran(["true"], run=lambda *a, **k: calls.append(a))
    assert calls == []


INSIDE = """
import os, sys
from agentweft.runner import state, tree
state.RUNS = sys.argv[1]
tree.folder().mkdir(parents=True)
said = {"pid": os.getpid(), "born": tree.born(os.getpid()),
        "kind": tree.LEDGER, "run": "f-inside"}
tree.kill("f-inside", said=said)
print("still here")
"""


@ON_LEDGER
def test_a_kill_from_inside_the_leg_ends_the_leg_itself(tmp_path):
    r = subprocess.run([sys.executable, "-c", INSIDE, str(tmp_path / "runs")],
                       capture_output=True, encoding="utf-8", timeout=60)
    assert (r.returncode, r.stdout) == (1, ""), r.stderr


DATED = "Thu Dec  3 09:05:07 2026"


def test_a_birth_said_as_a_date_is_read_back_whole_from_a_ledger(tmp_path):
    ledger = tmp_path / "a.groups"
    ledger.write_text("12 " + DATED + "\n34 5678\n56 -\n78\n",
                      encoding="utf-8")
    assert tree.read_groups(ledger) == {12: DATED, 34: "5678", 56: None,
                                        78: None}


@ON_LEDGER
@pytest.mark.parametrize("dated", [False, True])
def test_a_kill_out_of_tries_still_ends_the_leg_and_its_groups(
        legs, monkeypatch, dated):
    if dated:
        # as `ps -o lstart=` words it where there is no /proc
        monkeypatch.setattr(tree, "born", lambda pid: DATED)
    leg = sleeper()
    group = subprocess.Popen([sys.executable, "-c",
                              "import time; time.sleep(60)"],
                             start_new_session=True)
    held = deaf()
    try:
        said = {"pid": leg.pid, "born": tree.born(leg.pid),
                "kind": tree.LEDGER, "run": LEG}
        registered(said)
        tree.groups_path(LEG, said).write_text("".join(
            "%d %s\n" % (p.pid, tree.born(p.pid)) for p in (group, held)),
            encoding="utf-8")
        assert sorted(tree.members(LEG)) == sorted([leg.pid, group.pid,
                                                    held.pid])
        tree.kill(LEG, tries=1)
        # what is ended is asked to go first
        assert group.wait(10) in (-15, -9)
        assert leg.wait(10) in (-15, -9)
        assert held.wait(10) == -9
        assert tree.empty(LEG) is True
    finally:
        for p in (leg, group, held):
            if p.poll() is None:
                p.kill()
                p.wait()


@ON_LEDGER
def test_a_call_that_ignores_the_ask_to_go_is_killed():
    held = deaf()
    try:
        tree.end_group(held.pid)
        assert held.wait(10) == -9
    finally:
        if held.poll() is None:
            held.kill()
            held.wait()


def test_a_child_that_exits_before_reading_its_input_ends_the_call_cleanly():
    r = tree.run([sys.executable, "-c", "import sys; sys.exit(3)"],
                 stdin="x" * (8 << 20), timeout=60)
    assert (r.returncode, r.timed_out) == (3, False)


def test_a_ledger_leg_whose_ledger_is_gone_forgets_a_group_and_writes_none(
        legs, monkeypatch):
    said = dict(me(), kind=tree.LEDGER)
    registered(said)
    monkeypatch.setattr(tree, "OWNED", {"leg": LEG, "kind": tree.LEDGER,
                                        "said": said})
    tree.forgot(os.getpid())
    assert not tree.groups_path(LEG).exists()
