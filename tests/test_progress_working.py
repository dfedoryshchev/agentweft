"""a working run's progress line reports the time it worked: the time it
waited on the operator, from a question asked to the leg the answer
started, is not counted."""
import datetime
import sys

sys.path.insert(0, ".")
from agentweft.runner import door, events, said, taskstate

NOW = datetime.datetime(2026, 12, 11, 12, 0, 0, tzinfo=datetime.timezone.utc)


def stamp(ago_s):
    return (NOW - datetime.timedelta(seconds=ago_s)).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def working():
    return {"run": "f-1", "status": taskstate.WORKING}


def record(monkeypatch, lines):
    monkeypatch.setattr(door, "of_events", lambda run, since=0: [
        dict(seq=n, ts=stamp(ago), type=kind, data={}, **(
            {"step": "patcher.md"} if kind == events.STEP_FINISHED else {}))
        for n, (ago, kind) in enumerate(lines, 1)])


def test_the_wait_on_the_operator_is_not_counted(monkeypatch):
    record(monkeypatch, [(470, events.RUN_STARTED), (470, events.LEG_STARTED),
                         (400, events.QUESTION_ASKED),
                         (100, events.LEG_STARTED),
                         (90, events.QUESTION_ANSWERED),
                         (30, events.STEP_FINISHED)])
    assert said.worked("f-1", now=NOW) == 170
    line = said.progress(working(), now=NOW)
    assert "2m 50s working" in line and "7m 50s" not in line
    assert "the wait on the operator not counted" in line


def test_a_run_that_never_waited_counts_from_its_start(monkeypatch):
    record(monkeypatch, [(65, events.RUN_STARTED), (65, events.LEG_STARTED),
                         (10, events.STEP_FINISHED)])
    assert said.worked("f-1", now=NOW) == 65
    line = said.progress(working(), now=NOW)
    assert "1m 5s working" in line and "not counted" not in line


def test_two_waits_are_both_left_out(monkeypatch):
    record(monkeypatch, [(1000, events.RUN_STARTED),
                         (900, events.QUESTION_ASKED),
                         (800, events.LEG_STARTED),
                         (700, events.QUESTION_ASKED),
                         (100, events.LEG_STARTED)])
    assert said.worked("f-1", now=NOW) == 1000 - 100 - 600


def test_a_question_still_open_counts_to_its_asking(monkeypatch):
    record(monkeypatch, [(300, events.RUN_STARTED),
                         (200, events.QUESTION_ASKED)])
    assert said.worked("f-1", now=NOW) == 100


def test_the_time_between_a_failed_leg_and_its_resume_is_not_worked(
        monkeypatch):
    record(monkeypatch, [(172900, events.RUN_STARTED),
                         (172900, events.LEG_STARTED),
                         (172800, events.LEG_ENDED), (172800, events.RUN_ENDED),
                         (60, events.LEG_STARTED)])
    assert said.worked("f-1", now=NOW) == 160
    line = said.progress(working(), now=NOW)
    assert "2m 40s working" in line and "operator" not in line


def test_a_leg_that_died_with_no_end_counts_to_its_last_event(monkeypatch):
    record(monkeypatch, [(9000, events.RUN_STARTED),
                         (9000, events.LEG_STARTED),
                         (8950, events.STEP_FINISHED),
                         (8900, events.GATE_RESULT),
                         (30, events.LEG_STARTED)])
    assert said.worked("f-1", now=NOW) == 130


def test_a_failed_leg_a_wait_and_a_dead_leg_are_each_left_out(monkeypatch):
    record(monkeypatch, [(9000, events.RUN_STARTED),
                         (9000, events.LEG_STARTED),
                         (8900, events.LEG_ENDED),
                         (8000, events.LEG_STARTED),
                         (7980, events.QUESTION_ASKED),
                         (7979, events.LEG_ENDED),
                         (5000, events.LEG_STARTED),
                         (4990, events.STEP_FINISHED),
                         (7, events.LEG_STARTED)])
    assert said.times("f-1", now=NOW) == (100 + 20 + 10 + 7, 7980 - 5000)


def test_a_run_whose_last_leg_ended_counts_to_its_end(monkeypatch):
    record(monkeypatch, [(500, events.RUN_STARTED), (500, events.LEG_STARTED),
                         (400, events.LEG_ENDED)])
    assert said.worked("f-1", now=NOW) == 100


def test_no_start_says_no_time(monkeypatch):
    record(monkeypatch, [(30, events.STEP_FINISHED)])
    assert said.worked("f-1", now=NOW) is None
    assert said.progress(working(), now=NOW) == (
        "run f-1 working, at patcher.md; run_wait f-1 picks it up")
