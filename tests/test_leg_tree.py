"""a leg owns its process tree by a kernel object made before any child: on
Windows a named job that ends every process in it when the leg ends, so a
leg killed alone still takes its orphans with it; elsewhere the leg's
session. the tree is read from outside by the leg's registration alone,
and a registration that is missing or cannot be read is never read as an
empty tree. the legs here are python stand-ins (tests/leg_stub.py): no
model, no network, every process killed and confirmed gone at the end."""
import json
import os
import subprocess
import sys
import time

import pytest

sys.path.insert(0, ".")
from agentweft.runner import tree

import leg_stub

pytestmark = pytest.mark.usefixtures("operator_home_for_legs")


@pytest.fixture
def legs(tmp_path):
    started = []

    def start(what, **kw):
        leg = leg_stub.Leg(tmp_path, what, **kw)
        started.append(leg)
        return leg

    yield start
    for leg in started:
        leg.end()
    for leg in started:
        assert leg.lies == [], leg.lies


def test_a_leg_registers_the_tree_it_owns(legs):
    leg = legs("idle")
    leg.wait("ready")
    said = tree.registered(leg.leg)
    assert said["pid"] == leg.proc.pid
    assert said["born"] and said["run"] == leg.leg
    if sys.platform == "win32":
        assert said["kind"] == tree.JOB
        assert said["name"] == tree.name(leg.leg)
        assert said["name"].startswith("agentweft-" + leg.leg + "-")
    else:
        assert said["kind"] == tree.SESSION and said["sid"] == leg.proc.pid
    assert tree.empty(leg.leg) is False
    assert leg.proc.pid in tree.members(leg.leg)


def test_a_leg_killed_alone_takes_its_orphan_with_it(legs):
    leg = legs("plain-orphan")
    leg.wait("ready")
    [orphan] = leg.pids("orphan")
    assert leg_stub.up(orphan)
    leg_stub.put_down(leg.proc.pid)
    assert leg.all_gone(10), "the orphan outlived its leg"
    assert tree.empty(leg.leg) is True


@pytest.mark.skipif(sys.platform == "win32", reason="Windows' kernel ends"
                    " the job; the reaper is the other systems'")
def test_the_reaper_lives_as_long_as_its_leg(legs):
    leg = legs("idle")
    leg.wait("ready")
    reaper = tree.registered(leg.leg)["reaper"]
    assert leg_stub.up(reaper)
    assert reaper not in tree.members(leg.leg)
    leg_stub.put_down(leg.proc.pid)
    end = time.monotonic() + 10
    while leg_stub.up(reaper) and time.monotonic() < end:
        time.sleep(0.05)
    assert not leg_stub.up(reaper)


@pytest.mark.skipif(sys.platform == "win32", reason="the reaper is the"
                    " systems' with no job")
def test_the_reaper_imports_nothing_from_the_folder_the_leg_is_in(
        tmp_path, monkeypatch):
    import os

    foreign = tmp_path / "place"
    marker = tmp_path / "foreign-ran"
    (foreign / "agentweft" / "runner").mkdir(parents=True)
    (foreign / "agentweft" / "__init__.py").write_text("", encoding="utf-8")
    (foreign / "agentweft" / "runner" / "__init__.py").write_text(
        "", encoding="utf-8")
    (foreign / "agentweft" / "runner" / "reaper.py").write_text(
        "open(" + repr(str(marker)) + ", 'w').write('ran')\n",
        encoding="utf-8")
    monkeypatch.chdir(foreign)
    monkeypatch.setattr(tree, "OWNED", {})
    pid = tree.reaper("f-2026-12-03-160000")
    assert pid
    os.close(tree.OWNED.pop("pipe"))
    end = time.monotonic() + 10
    while leg_stub.up(pid) and time.monotonic() < end:
        time.sleep(0.05)
    assert not leg_stub.up(pid)
    assert not marker.exists()


def test_the_reaper_wants_its_leg_and_runs_folder():
    from agentweft.runner import reaper

    assert reaper.main([]) == 2
    assert reaper.main(["f-1"]) == 2


class PipeShut(object):
    """the reaper's view of its pipe once the leg is gone"""

    def read(self, fd, n):
        return b""


@pytest.mark.parametrize("ended, kept", [(True, False), (False, True),
                                         (None, True)])
def test_the_reaper_drops_a_ledger_only_once_the_tree_reads_empty(
        tmp_path, monkeypatch, ended, kept):
    from agentweft.runner import reaper, state

    leg = "f-2026-12-03-170000"
    runs = tmp_path / "runs"
    said = {"pid": 1000, "born": "b1000", "kind": tree.LEDGER, "run": leg}
    monkeypatch.setattr(state, "RUNS", runs)
    monkeypatch.setattr(reaper, "os", PipeShut())
    monkeypatch.setattr(tree, "kill", lambda name, said=None: ended)
    tree.folder().mkdir(parents=True)
    tree.groups_path(leg, said).write_text("2000 b2000\n", encoding="utf-8")
    assert reaper.main([leg, str(runs), json.dumps(said)]) == 0
    assert tree.groups_path(leg, said).exists() is kept


def test_an_orphan_started_by_any_call_is_in_the_tree_and_has_no_window(
        legs):
    leg = legs("plain-orphan")
    leg.wait("ready")
    [orphan] = leg.pids("orphan")
    assert orphan in tree.members(leg.leg)
    assert "window 0" in leg.notes.read_text(encoding="utf-8")


def test_a_leg_that_ends_ends_its_tree_and_leaves_the_proof(legs):
    leg = legs("plain-orphan close")
    leg.wait("closing")
    [orphan] = leg.pids("orphan")
    assert leg.proc.wait(20) == 0
    assert not leg_stub.up(orphan)
    proof = tree.ended(leg.leg)
    assert proof["proof"] == (tree.JOB if sys.platform == "win32"
                              else tree.SESSION)
    # on Windows a child given a console of its own brings its console host,
    # which is in the job too
    assert proof["killed"] >= 1
    end = time.monotonic() + 10
    while tree.empty(leg.leg) is not True and time.monotonic() < end:
        time.sleep(0.05)
    assert tree.empty(leg.leg) is True


def test_kill_from_outside_ends_the_whole_tree(legs):
    leg = legs("plain-orphan")
    leg.wait("ready")
    assert tree.kill(leg.leg) is True
    assert leg.all_gone(10)


def test_no_registration_is_never_an_empty_tree(tmp_path):
    assert tree.empty("f-none") is None
    assert tree.members("f-none") is None
    tree.folder().mkdir(parents=True)
    tree.registration("f-bad").write_text("{not json", encoding="utf-8")
    assert tree.empty("f-bad") is None
    tree.registration("f-odd").write_text(json.dumps(
        {"pid": "12", "kind": "job"}), encoding="utf-8")
    assert tree.empty("f-odd") is None
    tree.registration("f-what").write_text(json.dumps(
        {"pid": 12, "kind": "box"}), encoding="utf-8")
    assert tree.empty("f-what") is None
    assert tree.kill("f-none") is None


def test_a_registered_pid_reused_by_another_process_is_not_the_leg(
        tmp_path):
    import os

    me = os.getpid()
    assert tree.alive(me, tree.born(me)) is True
    assert tree.alive(me, "0") is False
    tree.folder().mkdir(parents=True)
    tree.registration("f-reused").write_text(json.dumps(
        {"pid": me, "born": "0", "kind": tree.NONE, "run": "f-reused"}),
        encoding="utf-8")
    assert tree.empty("f-reused") is True


@pytest.mark.skipif(sys.platform == "win32", reason="an ended child is "
                    "kept for its parent to read only where there is no job")
def test_a_child_that_ended_and_is_not_read_yet_no_longer_runs():
    import os
    import subprocess

    proc = subprocess.Popen([sys.executable, "-c", leg_stub.SLEEPER],
                            stdin=subprocess.DEVNULL)
    try:
        when = tree.born(proc.pid)
        assert tree.alive(proc.pid, when) is True
        proc.kill()
        if hasattr(os, "waitid"):
            os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOWAIT)
        else:
            # macos has no waitid: the exit is left unread while the kill
            # lands
            end = time.monotonic() + 10
            while not tree.zombie(proc.pid) and time.monotonic() < end:
                time.sleep(0.05)
            assert tree.zombie(proc.pid)
        assert tree.alive(proc.pid, when) is False
        assert proc.pid not in [pid for pid, _ in tree.table()]
    finally:
        proc.kill()
        proc.wait(10)


@pytest.mark.skipif(sys.platform == "win32", reason="an ended child is "
                    "kept for its parent to read only where there is no job")
def test_a_child_that_ended_and_is_not_read_yet_reads_gone_with_no_birth():
    import os
    import subprocess

    from agentweft.runner import door

    proc = subprocess.Popen([sys.executable, "-c", leg_stub.SLEEPER],
                            stdin=subprocess.DEVNULL)
    try:
        assert door.alive(proc.pid) is True
        proc.kill()
        if hasattr(os, "waitid"):
            os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOWAIT)
        else:
            end = time.monotonic() + 10
            while not tree.zombie(proc.pid) and time.monotonic() < end:
                time.sleep(0.05)
            assert tree.zombie(proc.pid)
        assert door.alive(proc.pid) is False
    finally:
        proc.kill()
        proc.wait(10)


def test_two_installs_never_name_one_job_for_a_leg_id(tmp_path, monkeypatch):
    from agentweft.runner import state

    monkeypatch.setattr(state, "RUNS", tmp_path / "one" / "runs")
    one = tree.name("f-2026-12-03-120000")
    monkeypatch.setattr(state, "RUNS", tmp_path / "two" / "runs")
    assert tree.name("f-2026-12-03-120000") != one


def test_a_test_process_owns_no_tree():
    assert tree.own("f-in-test") is None
    assert tree.owned() is None
    assert tree.close("f-in-test") is None


def register(leg, **said):
    tree.folder().mkdir(parents=True, exist_ok=True)
    tree.registration(leg).write_text(json.dumps(dict(said, run=leg)),
                                      encoding="utf-8")


@pytest.mark.skipif(sys.platform != "win32", reason="the named job is "
                    "Windows'")
def test_a_job_name_that_will_not_open_is_gone_only_once_the_leg_is(tmp_path):
    import os

    me = os.getpid()
    leg = "f-2026-12-03-140000"
    register(leg, pid=me, born=tree.born(me), kind=tree.JOB,
             name="agentweft-no-such-job-" + str(time.time()))
    assert tree.members(leg) is None
    assert tree.empty(leg) is None
    assert tree.kill(leg) is None
    register(leg, pid=me, born="0", kind=tree.JOB,
             name="agentweft-no-such-job-" + str(time.time()))
    assert tree.members(leg) == []
    assert tree.empty(leg) is True


@pytest.fixture
def listed(monkeypatch):
    """a process table of stand-ins, {pid: (pgid, sid, born)}: what the
    readers see of the system, and every signal they would send, recorded,
    so no real process is touched."""
    import os

    procs = {}
    sent = {"pids": [], "groups": []}

    def end_pid(pid):
        sent["pids"].append(pid)
        procs.pop(pid, None)

    def killpg(pgid, sig):
        sent["groups"].append(pgid)
        for pid in [p for p, v in procs.items() if v[0] == pgid]:
            procs.pop(pid)

    def no_kill(pid, sig):
        raise ProcessLookupError(pid)

    monkeypatch.setattr(tree, "table",
                        lambda: [(p, v[0]) for p, v in procs.items()])
    monkeypatch.setattr(tree, "exists", lambda pid: pid in procs)
    monkeypatch.setattr(tree, "session_of",
                        lambda pid: procs[pid][1] if pid in procs else None)
    monkeypatch.setattr(tree, "born",
                        lambda pid: procs[pid][2] if pid in procs else None)
    monkeypatch.setattr(tree, "running", lambda pid: pid in procs)
    monkeypatch.setattr(tree, "end_pid", end_pid)
    monkeypatch.setattr(os, "killpg", killpg, raising=False)
    monkeypatch.setattr(tree.signal, "SIGKILL", 9, raising=False)
    monkeypatch.setattr(os, "kill", no_kill)
    monkeypatch.setattr(tree.time, "sleep", lambda s: None)
    return procs, sent


def note(leg, *lines):
    tree.groups_path(leg).write_text("".join(line + "\n" for line in lines),
                                     encoding="utf-8")


@pytest.mark.parametrize("now, kept", [
    ({}, False),
    ({1000: (1, 1, "other")}, False),
    ({2001: (2000, 2000, "x")}, True),
    ({1000: (1, 1, "b1000")}, True),
], ids=["gone", "pid reused", "a group runs on", "leg runs"])
def test_a_ledger_an_earlier_leg_left_goes_only_once_its_leg_and_groups_are_gone(
        tmp_path, listed, monkeypatch, now, kept):
    from agentweft.runner import state

    procs, sent = listed
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(tree, "SWEEPS", True)
    leg = "f-2026-12-03-180000"
    earlier = tree.groups_path(leg, {"pid": 1000, "born": "b1000"})
    other = tree.groups_path("f-2026-12-03-180000-2",
                             {"pid": 1001, "born": "b1001"})
    tree.folder().mkdir(parents=True)
    earlier.write_text("2000 b2000\n", encoding="utf-8")
    other.write_text("3000 b3000\n", encoding="utf-8")
    procs.update(now)
    assert tree.swept(leg) == ([] if kept else [earlier.name])
    assert earlier.exists() is kept
    assert other.exists()
    assert sent == {"pids": [], "groups": []}


def test_no_ledger_goes_while_the_groups_cannot_be_listed(tmp_path, listed,
                                                          monkeypatch):
    from agentweft.runner import state

    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(tree, "SWEEPS", True)
    monkeypatch.setattr(tree, "table", lambda: None)
    leg = "f-2026-12-03-180000"
    earlier = tree.groups_path(leg, {"pid": 1000, "born": "b1000"})
    tree.folder().mkdir(parents=True)
    earlier.write_text("2000 b2000\n", encoding="utf-8")
    assert tree.swept(leg) == []
    assert earlier.exists()


@pytest.fixture(params=["not allowed", "not text"])
def unread(request, monkeypatch):
    """a function that makes one ledger unreadable from now on."""
    def damage(ledger):
        if request.param == "not text":
            ledger.write_bytes(b"2000 b2000\n\xff\xfe\n")
            return
        real = type(ledger).read_text

        def read(path, *a, **k):
            if path == ledger:
                raise PermissionError(13, "not allowed", str(path))
            return real(path, *a, **k)
        monkeypatch.setattr(type(ledger), "read_text", read)
    return damage


def test_a_ledger_that_cannot_be_read_is_not_an_empty_one(tmp_path, listed,
                                                          monkeypatch, unread):
    from agentweft.runner import state

    procs, sent = listed
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(tree, "SWEEPS", True)
    leg = "f-2026-12-03-180000"
    earlier = tree.groups_path(leg, {"pid": 1000, "born": "b1000"})
    tree.folder().mkdir(parents=True)
    assert tree.read_groups(earlier) == {}
    earlier.write_text("2000 b2000\n", encoding="utf-8")
    unread(earlier)
    assert tree.read_groups(earlier) is None
    assert tree.swept(leg) == []
    assert earlier.exists()


def test_a_kill_with_an_unread_ledger_ends_the_leg_and_proves_nothing(
        tmp_path, listed, unread):
    procs, sent = listed
    leg = "f-2026-12-03-140000"
    register(leg, pid=1000, born="b1000", kind=tree.LEDGER)
    note(leg, "2000 b2000")
    unread(tree.groups_path(leg))
    procs.update({1000: (1, 1, "b1000"), 2001: (2000, 2000, "x")})
    assert tree.empty(leg) is False
    assert tree.kill(leg) is None
    assert set(procs) == {2001}
    assert tree.empty(leg) is None


def test_a_leg_that_cannot_read_its_ledger_ends_with_no_proof(
        tmp_path, listed, monkeypatch, unread):
    procs, sent = listed
    leg = "f-2026-12-03-140000"
    said = {"pid": os.getpid(), "born": "b1", "kind": tree.LEDGER}
    register(leg, **said)
    note(leg, "2000 b2000")
    ledger = tree.groups_path(leg)
    unread(ledger)
    procs.update({os.getpid(): (1, 1, "b1"), 2001: (2000, 2000, "x")})
    monkeypatch.setattr(tree, "OWNED", {"leg": leg, "kind": tree.LEDGER,
                                        "said": said})
    assert tree.close(leg)["proof"] is None
    assert ledger.exists()


def test_a_gone_leg_with_an_unread_ledger_does_not_hold_a_cancel_open(
        tmp_path, listed, monkeypatch, unread):
    from agentweft.runner import door, manifest, state, stopping

    procs, sent = listed
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr("agentweft.runner.ending.journal",
                        lambda *a, **k: None)
    leg = "f-2026-12-03-140000"
    manifest.Manifest.new(tmp_path / "runs" / leg, leg, "f", "f", ["a.md"],
                          ("d", {})).save()
    register(leg, pid=1000, born="b1000", kind=tree.LEDGER)
    note(leg, "2000 b2000")
    ledger = tree.groups_path(leg)
    unread(ledger)
    procs.update({2001: (2000, 2000, "x")})
    monkeypatch.setattr(stopping, "ASKED_WAIT", 3600)
    stopping.stop_run(leg, "operator:cli")
    assert door.settle(leg) is None
    monkeypatch.setattr(stopping, "ASKED_WAIT", 0)
    assert door.settle(leg) == tree.LEG_EXIT
    found = door.status(leg)
    assert found["status"] == "cancelled"
    assert found["unread"] == door.UNREAD_LEDGER % ledger
    assert set(procs) == {2001} and sent["groups"] == []
    assert ledger.exists()


def test_a_ledger_group_whose_number_another_process_now_leads_is_not_the_leg_s(
        tmp_path, listed):
    procs, sent = listed
    leg = "f-2026-12-03-140000"
    register(leg, pid=1000, born="b1000", kind=tree.LEDGER)
    note(leg, "2000 b2000")
    procs.update({1000: (1, 1, "b1000"), 2000: (2000, 2000, "foreign"),
                  2001: (2000, 2000, "x")})
    assert sorted(tree.members(leg)) == [1000]
    tree.kill(leg)
    assert 2000 not in sent["groups"]
    assert not {2000, 2001} & set(sent["pids"])
    assert set(procs) == {2000, 2001}


def test_a_ledger_group_still_led_by_its_call_or_left_by_it_is_the_leg_s(
        tmp_path, listed):
    procs, sent = listed
    leg = "f-2026-12-03-140000"
    register(leg, pid=1000, born="b1000", kind=tree.LEDGER)
    note(leg, "2000 b2000", "3000 b3000")
    procs.update({1000: (1, 1, "b1000"), 2000: (2000, 2000, "b2000"),
                  2001: (2000, 2000, "x"), 3001: (3000, 3000, "y")})
    assert sorted(tree.members(leg)) == [1000, 2000, 2001, 3001]


def test_a_ledger_group_noted_with_no_start_time_is_never_trusted(
        tmp_path, listed):
    procs, sent = listed
    leg = "f-2026-12-03-140000"
    register(leg, pid=1000, born="b1000", kind=tree.LEDGER)
    note(leg, "2000")
    procs.update({1000: (1, 1, "b1000"), 2000: (2000, 2000, "foreign")})
    assert sorted(tree.members(leg)) == [1000]


MOMENT = 1796288707
WORDED = "%a %b %d %H:%M:%S %Y"
BORN = time.strftime(WORDED, time.gmtime(MOMENT)) + " UTC"
# as births were written before they were read in one wording: the same
# moment in this shell's own zone, one a zone away, and one in french
HERE = time.strftime(WORDED, time.localtime(MOMENT))
AWAY = time.strftime(WORDED, time.localtime(MOMENT - 5 * 3600))
FRENCH = "jeu.  3 d" + chr(0xE9) + "c. 14:05:07 2026"
# in the old wording, but no zone's clock reads this at that moment
DAYS_OFF = time.strftime(WORDED, time.gmtime(MOMENT - 2 * 86400))
MINUTES_OFF = time.strftime(WORDED, time.gmtime(MOMENT - 5 * 3600 - 61))


def test_a_birth_from_ps_reads_the_same_from_any_shell(monkeypatch):
    import types

    def ps(argv, env=None, **how):
        env = os.environ if env is None else env
        zone = 9 * 3600 if env.get("TZ") == "Asia/Tokyo" else 0
        said = time.strftime(WORDED, time.gmtime(MOMENT + zone))
        if (env.get("LC_ALL") or env.get("LC_TIME")) == "fr_FR.UTF-8":
            said = FRENCH
        return types.SimpleNamespace(returncode=0, stdout=said + "\n")

    monkeypatch.setattr(tree, "sys", types.SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(tree.subprocess, "run", ps)
    monkeypatch.delenv("LC_ALL", raising=False)
    # no process is ever numbered this high, so no /proc entry answers
    seen = []
    for words, zone in (("C", "UTC"), ("fr_FR.UTF-8", "UTC"),
                        ("C", "Asia/Tokyo")):
        monkeypatch.setenv("LC_TIME", words)
        monkeypatch.setenv("TZ", zone)
        seen.append(tree.born(4194305))
    assert seen == [BORN] * 3


@pytest.mark.parametrize("kept, said", [
    (BORN, True), (HERE, True), (AWAY, None), (FRENCH, None),
    (DAYS_OFF, False), (MINUTES_OFF, False),
    ("Thu Dec  3 09:05:08 2026 UTC", False), ("1234", False)],
    ids=["this wording", "the old one, here", "the old one, a zone away",
         "the old one, in french", "the old one, days off",
         "the old one, minutes off", "another moment", "no date"])
def test_a_birth_kept_in_the_old_wording_is_never_another_process_s(
        listed, monkeypatch, kept, said):
    procs, sent = listed
    monkeypatch.setattr(tree, "zombie", lambda pid: False)
    procs.update({1000: (1000, 1000, BORN)})
    assert tree.alive(1000, kept) is said
    assert tree.ours(1000, kept) is said


@pytest.mark.parametrize("kept, driven", [
    (BORN, True), (HERE, True), (AWAY, True), (FRENCH, True), (None, True),
    ("Thu Dec  3 09:05:08 2026 UTC", False), ("1234", False)],
    ids=["as now", "here", "a zone away", "in french", "none kept",
         "another moment", "another system's"])
def test_a_run_is_driven_by_an_owner_kept_in_the_old_wording(
        monkeypatch, kept, driven):
    from agentweft.guardrails import worktree
    from agentweft.runner import manifest

    monkeypatch.setattr(worktree, "alive", lambda pid: True)
    monkeypatch.setattr(manifest, "born", lambda pid: BORN)
    assert manifest.driving({"pid": 4242, "born": kept},
                            {"pid": 1}) is driven


@pytest.mark.parametrize("kept, left, shown", [
    (HERE, set(), True), (AWAY, {2000}, None), (FRENCH, {2000}, None)],
    ids=["here", "a zone away", "in french"])
def test_a_ledger_group_kept_in_the_old_wording_is_ended_or_said_to_be_unknown(
        tmp_path, listed, monkeypatch, kept, left, shown):
    procs, sent = listed
    monkeypatch.setattr(tree, "zombie", lambda pid: False)
    leg = "f-2026-12-03-140000"
    register(leg, pid=1000, born=BORN, kind=tree.LEDGER)
    note(leg, "2000 " + kept)
    procs.update({1000: (1, 1, BORN), 2000: (2000, 2000, BORN)})
    assert tree.kill(leg) is shown
    assert set(procs) == left


@pytest.mark.parametrize("kind", [tree.SESSION, tree.LEDGER, tree.NONE])
def test_a_leg_kept_in_the_old_wording_is_never_read_as_gone(
        tmp_path, listed, monkeypatch, kind):
    procs, sent = listed
    monkeypatch.setattr(tree, "zombie", lambda pid: False)
    leg = "f-2026-12-03-140000"
    procs.update({1000: (1000, 1000, BORN)})
    register(leg, pid=1000, born=AWAY, kind=kind, sid=1000)
    assert tree.empty(leg) is not True
    assert tree.kill(leg) is not True
    register(leg, pid=1000, born=HERE, kind=kind, sid=1000)
    assert tree.empty(leg) is False
    assert tree.kill(leg) is True
    assert procs == {}


def test_a_ledger_named_in_the_old_wording_is_kept_while_its_leg_runs(
        tmp_path, listed, monkeypatch):
    from agentweft.runner import state

    procs, sent = listed
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(tree, "SWEEPS", True)
    leg = "f-2026-12-03-180000"
    earlier = tree.groups_path(leg, {"pid": 1000, "born": AWAY})
    tree.folder().mkdir(parents=True)
    earlier.write_text("", encoding="utf-8")
    procs.update({1000: (1, 1, BORN)})
    assert tree.swept(leg) == []
    procs.clear()
    assert tree.swept(leg) == [earlier.name]


def test_a_session_is_judged_by_its_leader_alone(tmp_path, listed):
    procs, sent = listed
    leg = "f-2026-12-03-140000"
    register(leg, pid=1000, born="b1000", kind=tree.SESSION, sid=1000)
    note(leg, "3000 z")
    procs.update({1000: (1000, 1000, "b1000"), 1001: (1000, 1000, "y"),
                  3000: (3000, 3000, "z")})
    assert sorted(tree.members(leg)) == [1000, 1001]


def test_a_dead_leg_s_session_number_held_by_another_leader_is_not_its_tree(
        tmp_path, listed):
    procs, sent = listed
    leg = "f-2026-12-03-140000"
    register(leg, pid=1000, born="b1000", kind=tree.SESSION, sid=1000)
    note(leg, "3000 z")
    procs.update({1000: (1000, 1000, "other"), 1001: (1000, 1000, "y"),
                  3000: (3000, 3000, "z")})
    assert tree.members(leg) == []
    assert tree.empty(leg) is True
    tree.kill(leg)
    assert sent == {"pids": [], "groups": []}
    assert set(procs) == {1000, 1001, 3000}


def test_a_leg_s_end_reads_the_tree_it_owns_not_the_file(tmp_path, listed,
                                                          monkeypatch):
    procs, sent = listed
    leg = "f-2026-12-03-140000"
    mine = {"pid": 1000, "born": "b1000", "kind": tree.LEDGER, "run": leg}
    monkeypatch.setattr(tree, "OWNED", {"leg": leg, "kind": tree.LEDGER,
                                        "job": None, "run": leg,
                                        "said": mine})
    register(leg, pid=5000, born="b5000", kind=tree.LEDGER)
    note(leg, "2000 b2000")
    procs.update({1000: (1, 1, "b1000"), 2000: (2000, 2000, "b2000"),
                  5000: (5000, 5000, "b5000")})
    proof = tree.close(leg)
    assert 2000 in sent["pids"] and 5000 not in sent["pids"]
    assert proof["proof"] == tree.LEDGER


def test_a_ledger_leg_that_shows_its_tree_empty_leaves_no_ledger_behind(
        tmp_path, listed, monkeypatch):
    procs, sent = listed
    leg = "f-2026-12-03-140000"
    mine = {"pid": 1000, "born": "b1000", "kind": tree.LEDGER, "run": leg}
    monkeypatch.setattr(tree, "OWNED", {"leg": leg, "kind": tree.LEDGER,
                                        "job": None, "run": leg,
                                        "said": mine})
    register(leg, **mine)
    note(leg, "2000 b2000")
    procs.update({1000: (1, 1, "b1000"), 2000: (2000, 2000, "b2000")})
    proof = tree.close(leg)
    assert proof["proof"] == tree.LEDGER
    assert not tree.groups_path(leg).exists()


def test_a_ledger_leg_that_cannot_show_its_tree_empty_keeps_its_ledger(
        tmp_path, listed, monkeypatch):
    procs, sent = listed
    leg = "f-2026-12-03-140000"
    mine = {"pid": 1000, "born": "b1000", "kind": tree.LEDGER, "run": leg}
    monkeypatch.setattr(tree, "OWNED", {"leg": leg, "kind": tree.LEDGER,
                                        "job": None, "run": leg,
                                        "said": mine})
    monkeypatch.setattr(tree, "table", lambda: None)
    register(leg, **mine)
    note(leg, "2000 b2000")
    proof = tree.close(leg)
    assert proof["proof"] is None
    assert tree.groups_path(leg).read_text(encoding="utf-8") == "2000 b2000\n"


@pytest.mark.skipif(sys.platform == "win32", reason="the reaper owns a dead "
                    "leg's tree only where there is no job")
def test_a_leg_whose_reaper_did_not_start_says_so(tmp_path, monkeypatch,
                                                  capsys):
    leg = "f-2026-12-03-140000"
    monkeypatch.setattr(tree, "reaper", lambda leg: None)
    monkeypatch.setattr(tree, "ON", True)
    try:
        assert tree.own(leg, leg) in (tree.SESSION, tree.LEDGER)
        assert tree.registered(leg)["reaper"] is None
        assert "no reaper" in capsys.readouterr().err
    finally:
        tree.OWNED.clear()


def test_a_call_s_group_leaves_the_ledger_once_the_call_has_ended_it(
        tmp_path, listed, monkeypatch):
    procs, sent = listed
    leg = "f-2026-12-03-140000"
    mine = {"pid": 1000, "born": "b1000", "kind": tree.LEDGER, "run": leg}
    monkeypatch.setattr(tree, "OWNED", {"leg": leg, "kind": tree.LEDGER,
                                        "job": None, "run": leg,
                                        "said": mine})
    tree.folder().mkdir(parents=True, exist_ok=True)
    procs.update({2000: (2000, 2000, "b2000"), 3000: (3000, 3000, "b3000")})
    tree.noted(2000)
    tree.noted(3000)
    assert tree.groups(leg) == {2000: "b2000", 3000: "b3000"}
    tree.end_group(2000)
    assert sent["groups"] == [2000]
    assert tree.groups(leg) == {3000: "b3000"}


def test_a_leg_id_clash_is_refused_and_leaves_the_other_leg_s_registration(
        tmp_path, monkeypatch):
    import os

    leg = "f-2026-12-03-140000"
    other = os.getppid()
    register(leg, pid=other, born=tree.born(other), kind=tree.JOB,
             name=tree.name(leg))
    before = tree.registration(leg).read_text(encoding="utf-8")
    held = None
    if sys.platform == "win32":
        # the other leg's job, as it holds it
        held = tree.kernel32().CreateJobObjectW(None, tree.name(leg))
    monkeypatch.setattr(tree, "ON", True)
    try:
        with pytest.raises(tree.Taken):
            tree.own(leg, leg)
        assert tree.registration(leg).read_text(encoding="utf-8") == before
        assert tree.owned() is None
    finally:
        tree.OWNED.clear()
        if held:
            tree.kernel32().CloseHandle(held)


@pytest.mark.skipif(sys.platform != "win32", reason="the named job is "
                    "Windows'")
def test_a_leg_that_cannot_own_its_tree_says_so(tmp_path, monkeypatch,
                                                capsys):
    import os

    leg = "f-2026-12-03-140000"
    k = tree.kernel32()
    held = k.CreateJobObjectW(None, tree.name(leg))
    assert held
    monkeypatch.setattr(tree, "ON", True)
    try:
        assert tree.own(leg, leg) == tree.NONE
        said = tree.registered(leg)
        assert said["kind"] == tree.NONE and said["pid"] == os.getpid()
        assert "could not own" in capsys.readouterr().err
    finally:
        tree.OWNED.clear()
        k.CloseHandle(held)


@pytest.mark.skipif(not hasattr(os, "waitid"), reason="windows keeps no"
                    " zombie, and an exit is waited for and left unread")
def test_an_owner_that_ended_with_no_parent_to_read_its_exit_drives_no_run():
    # the first process of a container often reads no exit, so a leg that was
    # killed stays listed under its pid and birth until the container stops
    from agentweft.guardrails import worktree
    from agentweft.runner import manifest

    p = subprocess.Popen([sys.executable, "-S", "-c", "input()"],
                         stdin=subprocess.PIPE)
    try:
        kept = {"pid": p.pid, "born": tree.born(p.pid)}
        assert manifest.driving(kept, {"pid": 1}) is True
        p.stdin.close()
        os.waitid(os.P_PID, p.pid, os.WEXITED | os.WNOWAIT)
        assert manifest.driving(kept, {"pid": 1}) is False
        assert worktree.alive(p.pid) is False
    finally:
        p.wait()


def ledger_leg(monkeypatch, leg="f-2026-12-03-190000"):
    """this process as a leg that owns its tree by a ledger."""
    me = os.getpid()
    said = {"pid": me, "born": tree.born(me), "kind": tree.LEDGER,
            "run": leg}
    tree.folder().mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(tree, "OWNED", {"leg": leg, "kind": tree.LEDGER,
                                        "said": said})
    return leg


@pytest.mark.skipif(sys.platform == "win32", reason="no ledger on windows")
def test_a_call_that_could_not_be_noted_is_not_left_running(tmp_path,
                                                            monkeypatch):
    import errno

    from agentweft.runner import state

    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    leg = ledger_leg(monkeypatch)
    # nothing can be appended to a folder, as nothing can to a full disk
    tree.groups_path(leg).mkdir()
    procs = []

    def start(*a, **kw):
        if not tree.GROUP_KW:
            # before 3.11 only the runner's own start makes the group
            kw["start_new_session"] = True
        procs.append(subprocess.Popen(*a, **kw))
        return procs[0]

    try:
        with pytest.raises(OSError) as e:
            tree.run([sys.executable, "-S", "-c", "input()"], stdin="",
                     start=start)
        assert e.value.errno == errno.EISDIR
        assert procs[0].poll() is not None
    finally:
        procs[0].kill()
        procs[0].wait()


def test_a_ledger_the_disk_has_no_room_for_keeps_the_groups_it_held(
        tmp_path, monkeypatch):
    from agentweft.runner import manifest, state

    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    leg = ledger_leg(monkeypatch)
    note(leg, "2000 b2000", "3000 b3000")

    def full(tmp, path, secs=5.0):
        raise OSError(28, "No space left on device", str(path))

    with monkeypatch.context() as m:
        m.setattr(manifest, "replaced", full)
        m.setattr(tree.Path, "write_text", lambda self, *a, **kw: (
            self.write_bytes(b""), full(None, self)))
        tree.forgot(2000)
    assert set(tree.groups(leg)) == {2000, 3000}
    tree.forgot(2000)
    assert set(tree.groups(leg)) == {3000}
    assert [p.name for p in tree.folder().iterdir()] == [
        tree.groups_path(leg).name]


# holds a file and takes it away when asked to end, as git does its
# index.lock: killed outright, it leaves the file, and the next git in the
# folder refuses to start
LOCKER = ("import os, signal, sys\n"
          "def end(*a):\n"
          "    os.unlink(sys.argv[1])\n"
          "    os._exit(1)\n"
          "signal.signal(signal.SIGTERM, end)\n"
          "open(sys.argv[1], 'w').close()\n"
          "with open(sys.argv[1] + '.made', 'w') as f:\n"
          "    f.write('x')\n"
          "while True:\n"
          "    signal.pause()\n")


def made(lock):
    """-> a wait for the locker of `lock` to say that it has it."""
    import select

    os.mkfifo(str(lock) + ".made")
    fd = os.open(str(lock) + ".made", os.O_RDONLY | os.O_NONBLOCK)

    def wait():
        said = select.select([fd], [], [], 60)[0]
        os.close(fd)
        assert said, "never made " + str(lock)
    return wait


@pytest.mark.skipif(sys.platform == "win32", reason="SIGTERM asks on POSIX")
def test_what_a_call_prints_as_it_is_ended_is_no_part_of_its_answer(
        monkeypatch):
    monkeypatch.setattr(tree, "GRACE", 0.1)
    said = ("import signal, sys, time\n"
            "def bye(*a):\n    print('interrupted', flush=True)\n"
            "    sys.exit(1)\n"
            "signal.signal(signal.SIGTERM, bye)\n"
            "print('{}', flush=True)\ntime.sleep(60)\n")
    r = tree.run([sys.executable, "-c", said], timeout=30,
                 done=lambda text: "}" in text)
    assert (r.returncode, r.stdout.strip()) == (0, "{}")


@pytest.mark.skipif(sys.platform == "win32", reason="SIGTERM asks on POSIX")
def test_a_number_free_since_it_was_asked_to_go_is_not_killed(monkeypatch):
    killed, seen = [], [[7001, 7002], [7002], [], []]
    monkeypatch.setattr(tree, "members", lambda leg, said: seen.pop(0))
    monkeypatch.setattr(tree, "asked_to_go", lambda pids: None,
                        raising=False)
    monkeypatch.setattr(tree, "held_groups", lambda leg, said: set())
    monkeypatch.setattr(tree, "end_pid", killed.append)
    monkeypatch.setattr(tree, "alive", lambda pid, born=None: False)
    monkeypatch.setattr(tree, "empty", lambda leg, said: True)
    assert tree.kill("f-1", said={"pid": 7000, "kind": tree.SESSION}) is True
    assert killed == [7002]


@pytest.mark.skipif(sys.platform == "win32", reason="SIGTERM asks on POSIX")
def test_a_call_ended_early_takes_its_lock_away_first(tmp_path):
    import threading

    lock, stop = tmp_path / "index.lock", threading.Event()
    wait = made(lock)
    t = threading.Thread(target=lambda: (wait(), stop.set()))
    t.start()
    ran = tree.run([sys.executable, "-S", "-c", LOCKER, str(lock)], stop=stop)
    t.join()
    assert ran.timed_out is True
    assert not lock.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="SIGTERM asks on POSIX")
def test_what_a_killed_leg_left_running_takes_its_lock_away_first(tmp_path):
    lock = tmp_path / "index.lock"
    wait = made(lock)
    leg = subprocess.Popen(
        [sys.executable, "-S", "-c", "import subprocess, sys\n"
         "subprocess.Popen([sys.executable, '-S', '-c'] + sys.argv[1:])"
         ".wait()", LOCKER, str(lock)], start_new_session=True)
    said = {"pid": leg.pid, "born": tree.born(leg.pid), "sid": leg.pid,
            "kind": tree.SESSION}
    try:
        wait()
    finally:
        leg.kill()
        leg.wait()
        done = tree.kill("f-1", said=said)
    assert done is True
    assert not lock.exists()


def test_a_killed_leg_s_session_number_used_again_is_not_its_tree(
        tmp_path, listed, monkeypatch):
    from agentweft.runner import door, reaper, state

    procs, sent = listed
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(tree, "zombie", lambda pid: False)
    leg = "f-2026-12-03-200000"
    said = {"pid": 1000, "born": "b1000", "sid": 1000, "kind": tree.SESSION}
    register(leg, **said)
    procs[1500] = (1500, 1000, "b1500")
    monkeypatch.setattr(reaper.os, "read", lambda fd, n: b"")
    assert reaper.main([leg, str(tmp_path / "runs"), json.dumps(said)]) == 0
    assert procs == {}
    # days later another session has the number, its leader gone as well
    procs[2001] = (2001, 1000, "b2001")
    assert door.swept(leg) is True
    assert door.judged(leg) == (True, tree.SESSION)
    assert set(procs) == {2001}


def test_a_reaper_calls_no_later_leg_of_the_id_empty(
        tmp_path, listed, monkeypatch):
    from agentweft.runner import reaper, state

    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    leg = "f-2026-12-03-200000"
    register(leg, pid=3000, born="b3000", sid=3000, kind=tree.SESSION)
    monkeypatch.setattr(reaper.os, "read", lambda fd, n: b"")
    reaper.main([leg, str(tmp_path / "runs"), json.dumps(
        {"pid": 1000, "born": "b1000", "sid": 1000, "kind": tree.SESSION})])
    listed[0][3000] = (3000, 3000, "b3000")
    assert tree.members(leg) == [3000]


def test_a_group_noted_after_a_line_the_disk_cut_short_is_in_the_ledger(
        tmp_path, monkeypatch):
    from agentweft.runner import state

    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    leg = ledger_leg(monkeypatch)
    tree.folder().mkdir(parents=True, exist_ok=True)
    tree.groups_path(leg).write_bytes(b"2000 b2000\n300")
    monkeypatch.setattr(tree, "born", lambda pid: "b" + str(pid))
    tree.noted(4000)
    assert tree.groups(leg)[4000] == "b4000"
