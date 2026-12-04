"""what a stop is read as before and after settle: a leg's end counts as
proof only when it proves the kind the leg registered, and the readers
outside door (the event stream, the JSON face, report) say working while a
stop stands and `cancelled` is unwritten; a nudge never lands in a leg's
last act, and the JSON face prints its result whatever interrupts its
tail."""
import json
import os
import sys
import time

import pytest

sys.path.insert(0, ".")
from agentweft.runner import (door, events, manifest, report, stopping,
                              taskstate, tree)
from agentweft.runner import state as runs_state
from test_output_format import TWO, ran
import leg_stub

pytestmark = pytest.mark.usefixtures("operator_home_for_legs")

LEG = "f-2026-12-04-100000"


def owned_by(monkeypatch, kind, end=None, members=None, empty=None):
    """a gone leg registered by `kind`, the end it wrote and its tree as
    read; -> the legs killed from outside."""
    said = {"pid": 4242, "born": "1", "kind": kind, "name": "x", "run": LEG}
    monkeypatch.setattr(tree, "registered",
                        lambda leg: dict(said) if leg == LEG else None)
    monkeypatch.setattr(tree, "ended", lambda leg: end if leg == LEG else None)
    monkeypatch.setattr(tree, "alive", lambda pid, born: False)
    monkeypatch.setattr(tree, "empty", lambda leg, said=None: empty)
    monkeypatch.setattr(tree, "members", lambda leg, said=None: members)
    killed = []
    monkeypatch.setattr(tree, "kill", lambda leg, tries=50, said=None:
                        killed.append(leg))
    return killed


def test_an_end_that_proves_nothing_leaves_a_job_leg_s_tree_to_be_read(
        monkeypatch):
    killed = owned_by(monkeypatch, tree.JOB,
                      end={"pid": 4242, "kind": tree.JOB,
                           "proof": tree.LEG_EXIT},
                      members=[777], empty=False)
    assert door.judged(LEG) == (False, [777])
    door.ended_from_outside({LEG: [777]})
    assert killed == [LEG]


def test_an_end_with_no_proof_and_a_tree_that_cannot_be_read_is_unknown(
        monkeypatch):
    owned_by(monkeypatch, tree.SESSION,
             end={"pid": 4242, "kind": tree.SESSION, "proof": None})
    assert door.judged(LEG)[0] is None
    assert door.swept(LEG) is None


def test_an_end_that_proves_the_registered_kind_is_the_proof(monkeypatch):
    killed = owned_by(monkeypatch, tree.JOB,
                      end={"pid": 4242, "kind": tree.JOB, "proof": tree.JOB},
                      members=[777], empty=False)
    assert door.judged(LEG) == (True, tree.JOB)
    door.ended_from_outside({LEG: []})
    assert killed == []
    owned_by(monkeypatch, tree.NONE,
             end={"pid": 4242, "kind": tree.NONE, "proof": tree.LEG_EXIT})
    assert door.judged(LEG) == (True, tree.LEG_EXIT)


def stopped_mid_step(monkeypatch):
    """a step that hears its run asked to stop, as a listener's ask is
    heard: the run's stop is written and the step raises the ask."""
    from agentweft.runner.begin import RUN_ID

    # the ask is the test's; a listener in this process would nudge pytest
    monkeypatch.setattr(stopping, "listen", lambda leg, run=None: None)

    def answer(step):
        stopping.stop_run(os.environ[RUN_ID], "operator:cli")
        return stopping.Asked()
    return answer


def test_a_stop_the_leg_saved_is_not_cancelled_on_any_reader_until_settle(
        tmp_path, monkeypatch, capsys):
    code, said, _ = ran(tmp_path, monkeypatch, capsys, TWO, fmt="stream-json",
                        answer=stopped_mid_step(monkeypatch))
    found = said[-1]
    assert code == 130
    assert (found["status"], found["stopping"]["by"]) == (
        taskstate.WORKING, "operator:cli")
    run = found["run"]
    kinds = [e["type"] for e in events.of_run(run)]
    assert events.LEG_ENDED not in kinds and events.RUN_ENDED not in kinds
    assert report.of_run(run)["status"] == taskstate.WORKING
    assert door.settle(run) == tree.LEG_EXIT
    [ended] = [e for e in events.of_run(run) if e["type"] == events.RUN_ENDED]
    assert (ended["data"]["state"], ended["data"]["proof"]) == (
        taskstate.CANCELLED, tree.LEG_EXIT)
    assert [e["type"] for e in events.of_run(run)].count(events.LEG_ENDED) == 1
    assert report.of_run(run)["status"] == taskstate.CANCELLED


def test_a_ctrl_c_with_no_stop_standing_is_still_cancelled(
        tmp_path, monkeypatch, capsys):
    code, said, _ = ran(tmp_path, monkeypatch, capsys, TWO, fmt="stream-json",
                        answer=lambda s: KeyboardInterrupt())
    assert (code, said[-1]["status"]) == (130, taskstate.CANCELLED)
    [ended] = [e for e in said if e.get("type") == events.RUN_ENDED]
    assert ended["data"]["state"] == taskstate.CANCELLED
    assert "proof" not in ended["data"]


def test_an_interrupt_in_the_leg_s_tail_still_prints_its_result(
        tmp_path, monkeypatch, capsys):
    real = stopping.ended

    def nudged_after():
        real()
        raise KeyboardInterrupt()

    monkeypatch.setattr(stopping, "ended", nudged_after)
    try:
        code, said, _ = ran(tmp_path, monkeypatch, capsys, TWO,
                            answer=lambda s: KeyboardInterrupt())
    except KeyboardInterrupt:
        pytest.fail("the interrupt escaped the JSON face")
    assert (code, said[-1]["status"]) == (130, taskstate.CANCELLED)


def test_a_nudge_never_lands_in_the_leg_s_last_act(tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    leg_id = "f-2026-12-04-110000"
    record = manifest.Manifest.new(runs_state.RUNS / leg_id, leg_id, "f", "f",
                                   ["a.md"], ("d", {}))
    record.data["workdir"] = str(place)
    record.save()
    door.hold(place, leg_id)
    leg = leg_stub.Leg(tmp_path, "listen nudge", leg=leg_id)
    try:
        code = leg.proc.wait(30)
        assert code == 130, leg.said()
        assert leg.saw("let-go"), leg.said()
        assert tree.ended(leg_id) is not None
        assert not door.hold_path(place).exists()
    finally:
        leg.end()
