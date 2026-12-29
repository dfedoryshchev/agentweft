import sys

import pytest

sys.path.insert(0, ".")
from agentweft import runner


def test_every_flow_loads():
    for flow in ["weekly-digest", "ops-check", "summarise-and-check", "release-notes"]:
        cfg = runner.config(flow)
        assert cfg.get("name")
        assert cfg["steps"]


def test_step_files_are_md():
    for flow in ["weekly-digest", "ops-check"]:
        for s in runner.steps(flow):
            assert s.endswith(".md")


def test_only_the_digest_fans_out():
    assert runner.fanout_step("weekly-digest") == "worker.md"
    assert runner.fanout_step("ops-check") is None


def test_verdict_reads_the_first_line_only():
    assert runner.verdict("VERDICT: redo\nbecause x") == "redo"
    assert runner.verdict("VERDICT: ok") == "ok"
    assert runner.verdict("no verdict here") == "ok"


def a_monday(monkeypatch):
    import datetime
    import importlib
    import types

    held = importlib.import_module("agentweft.runner.config")
    monday = datetime.date(2026, 12, 21)
    monkeypatch.setattr(held, "datetime", types.SimpleNamespace(
        date=types.SimpleNamespace(today=lambda: monday)))


def test_a_schedule_day_is_read_in_any_case(monkeypatch):
    a_monday(monkeypatch)
    for said in ("monday", "Monday", "MONDAY", " Monday "):
        assert runner.due({"schedule": said})
    assert not runner.due({"schedule": "Tuesday"})


def test_a_flow_name_too_long_for_the_file_system_is_no_such_flow(
        tmp_path, monkeypatch):
    from agentweft.runner import prompts

    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path)])
    with pytest.raises(FileNotFoundError):
        runner.config("a" * 300)
