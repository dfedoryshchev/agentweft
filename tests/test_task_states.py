"""a run is in one of the five task states on every face, read off its record
by one table, and its exit code is read from that state: a route that failed
exits 4, apart from a stop that wants a fix."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import engine, errors, manifest, prompts, stops, taskstate

NL = chr(10)


def test_every_cause_a_run_stops_for_has_one_state():
    for cause in stops.CAUSES:
        status, reason = taskstate.of_cause(cause)
        assert status in taskstate.STATES, cause
        assert reason is None or reason in taskstate.REASONS, cause


def test_a_run_stopped_on_none_after_the_answer_waits_for_the_operator():
    assert taskstate.of_cause(stops.NONE_AGAIN) == ("input_required", None)
    assert stops.exit_code(stops.NONE_AGAIN) == 2


def test_a_cause_off_the_list_has_no_state():
    with pytest.raises(ValueError):
        taskstate.of_cause("tired")


def test_the_states_are_the_five_mcp_task_names():
    assert taskstate.STATES == ("working", "input_required", "completed",
                                "failed", "cancelled")


def test_a_route_that_failed_exits_4_and_2_on_the_text_face():
    assert taskstate.of_cause(stops.OUTAGE) == ("failed", "route")
    assert taskstate.of_cause(stops.BLOCKED) == ("failed", "route")
    assert taskstate.exit_of("failed", "route") == stops.EXIT_ROUTE == 4
    assert taskstate.exit_of("failed", "route", textual=True) == 2
    assert stops.exit_code(stops.OUTAGE) == 2
    assert stops.exit_code(stops.BLOCKED) == 2


def test_the_exit_code_is_read_from_the_state():
    assert taskstate.exit_of("completed", None) == 0
    assert taskstate.exit_of("completed", "declined") == 0
    assert taskstate.exit_of("completed", "no_change") == 0
    assert taskstate.exit_of("completed", "part") == stops.EXIT_PART == 3
    assert taskstate.exit_of("failed", "could_not_start") == 1
    assert taskstate.exit_of("failed", "gate") == 2
    assert taskstate.exit_of("failed", "fault") == 2
    assert taskstate.exit_of("failed", "route") == 4
    assert taskstate.exit_of("cancelled", "interrupted") == 130


def test_a_run_waiting_for_the_operator_exits_5_and_2_on_the_text_face():
    assert taskstate.exit_of("input_required", None) == \
        taskstate.EXIT_WAITING == 5
    assert taskstate.exit_of("input_required", None, textual=True) == \
        stops.EXIT_STOP == 2
    for cause in (stops.PARKED, stops.CONFLICT, stops.BUDGET, stops.OFF_TASK):
        assert taskstate.of_cause(cause)[0] == "input_required", cause
        assert stops.exit_code(cause) == 2, cause
    assert len({stops.EXIT_OK, stops.EXIT_START, stops.EXIT_STOP,
                stops.EXIT_PART, stops.EXIT_ROUTE, stops.EXIT_INTERRUPT,
                taskstate.EXIT_WAITING}) == 7


def test_stops_and_the_states_share_one_classifier(monkeypatch):
    for cause in stops.CAUSES:
        assert stops.exit_code(cause) == taskstate.exit_of(
            *taskstate.of_cause(cause), textual=True), cause
    monkeypatch.setitem(taskstate.BY_CAUSE, stops.GATE,
                        (taskstate.COMPLETED, None))
    assert stops.exit_code(stops.GATE) == 0


def a_record(tmp_path, **data):
    m = manifest.Manifest.new(tmp_path, "r-1", "f", "f", ["a.md"],
                              ("d", {}))
    m.data.update(data)
    return m


def test_the_state_of_a_record(tmp_path):
    assert taskstate.of_record(None) == ("failed", "could_not_start")
    assert taskstate.of_record(a_record(tmp_path)) == ("working", None)
    assert taskstate.of_record(a_record(
        tmp_path, state=manifest.FINISHED, outcome=stops.DONE)) == \
        ("completed", None)
    assert taskstate.of_record(a_record(
        tmp_path, state=manifest.FINISHED, outcome=stops.done(part=True))) == \
        ("completed", "part")
    assert taskstate.of_record(a_record(
        tmp_path, state=manifest.STOPPED,
        stopped={"step": "a.md", "cause": stops.CONFLICT, "why": "x"})) == \
        ("input_required", None)
    assert taskstate.of_record(a_record(
        tmp_path, state=manifest.STOPPED,
        stopped={"step": "a.md", "cause": stops.GATE, "why": "x"})) == \
        ("failed", "gate")
    assert taskstate.of_record(a_record(
        tmp_path, state=manifest.STOPPED, cancelled={"by": "operator:cli"},
        stopped={"step": "a.md", "cause": stops.PARKED, "why": "x"})) == \
        ("cancelled", "interrupted")


def test_a_record_with_an_unknown_cause_is_read_as_a_failed_record(tmp_path):
    # every start reads every run's record, so an unknown one raises nothing
    assert taskstate.of_record(a_record(
        tmp_path, state=manifest.STOPPED,
        stopped={"step": "a.md", "cause": "tired", "why": "x"})) == \
        (taskstate.FAILED, taskstate.RECORD)


def test_a_run_whose_provider_hit_its_limit_is_failed_on_its_route(
        tmp_path, monkeypatch):
    d = tmp_path / "flows" / "lim"
    d.mkdir(parents=True)
    (d / "flow.yaml").write_text("name: lim" + NL + "steps:" + NL
                                 + "  - role: a" + NL + "    prompt: a.md" + NL,
                                 encoding="utf-8")
    (d / "a.md").write_text("you are a." + NL, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])

    def limited(prompt, timeout=None, cap=3, step="?", provider=None):
        raise errors.Outage("hit your limit", "7pm")

    monkeypatch.setattr(engine, "call", limited)
    monkeypatch.setattr(sys, "argv", ["run.py", "lim", "--force"])
    assert engine.main() == 2
    [folder] = [p for p in (tmp_path / "runs").iterdir() if p.is_dir()]
    assert taskstate.of_record(manifest.load(folder)) == ("failed", "route")
