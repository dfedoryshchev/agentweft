"""a leg owns its process tree by a kernel object made before any child: on
Windows a named job that ends every process in it when the leg ends, so a
leg killed alone still takes its orphans with it; elsewhere the leg's
session. the tree is read from outside by the leg's registration alone,
and a registration that is missing or cannot be read is never read as an
empty tree. the legs here are python stand-ins (tests/leg_stub.py): no
model, no network, every process killed and confirmed gone at the end."""
import json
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
        assert said["name"] == "agentweft-" + leg.leg
    else:
        assert said["kind"] == tree.SESSION and said["sid"] == leg.proc.pid
    assert tree.empty(leg.leg) is False
    assert leg.proc.pid in tree.members(leg.leg)


@pytest.mark.skipif(sys.platform != "win32", reason="the kernel's job is"
                    " Windows'; elsewhere the reaper ends an orphaned tree")
def test_a_leg_killed_alone_takes_its_orphan_with_it(legs):
    leg = legs("plain-orphan")
    leg.wait("ready")
    [orphan] = leg.pids("orphan")
    assert leg_stub.up(orphan)
    leg_stub.put_down(leg.proc.pid)
    assert leg.all_gone(10), "the orphan outlived its leg"
    assert tree.empty(leg.leg) is True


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


def test_a_test_process_owns_no_tree():
    assert tree.own("f-in-test") is None
    assert tree.owned() is None
    assert tree.close("f-in-test") is None
