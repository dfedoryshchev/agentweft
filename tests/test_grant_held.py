"""a step with a grant starts only on a provider that holds its program to
it; one that would run its tools unheld is refused before its call."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft import providers, runner
from agentweft.providers.base import Provider
from agentweft.runner import engine

from test_trace import a_flow, answer


@pytest.mark.parametrize("grant", [["read"], [], ["read", "shell"]])
def test_a_granted_step_on_a_command_that_holds_no_grant_is_refused(
        fake_cli, grant):
    cli_ = fake_cli(answer("ok\n"))
    p = providers.build({"provider": "cli", "command": "sometool"},
                        grant=grant)
    said = p.refuses()
    assert "sometool" in said and "tools" in said
    r = p.ask("x")
    assert not r and r.retryable is False and r.detail == said
    assert cli_.calls == [] and cli_.asides == []


def test_a_step_with_no_grant_on_another_command_still_runs(fake_cli):
    cli_ = fake_cli(answer("ok\n"))
    p = providers.build({"provider": "cli", "command": "sometool"})
    assert p.refuses() == ""
    assert p.ask("x") and len(cli_.calls) == 1


def test_a_program_adapter_that_says_it_holds_no_grant_is_refused():
    class Loose(Provider):
        name = "loose"
        transport_kind = "process"

    granted = Loose()
    granted.grant = ["read"]
    assert "loose" in granted.refuses()
    assert Loose().refuses() == ""


@pytest.mark.parametrize("config", [{"provider": "fake"},
                                    {"provider": "api"}])
def test_an_adapter_that_starts_no_program_has_no_tool_to_hold(config):
    assert providers.build(config, grant=["read", "shell"]).unheld() == ""


@pytest.mark.parametrize("grant", [["read"], ["read", "grep"],
                                   ["read", "shell"]])
def test_codex_holding_a_grant_in_part_is_not_refused_for_it(grant):
    p = providers.build({"provider": "codex"}, grant=grant)
    assert p.unheld() == ""
    assert p.granted()["enforced"] in (True, "in part")


@pytest.mark.parametrize("command", ["claude", "sometool"])
def test_no_grant_is_never_refused_for_its_holding(command):
    assert providers.build({"provider": "cli", "command": command}
                           ).unheld() == ""


SOMETOOL = "provider:\n  provider: cli\n  command: sometool\n"


@pytest.mark.parametrize("steps", [
    ["planner", "worker\ntools: [read]"],
    ["planner", "reviewer", "worker\ntools: []"],
])
def test_a_run_with_any_unheld_granted_step_is_refused_before_its_first_step(
        tmp_path, monkeypatch, fake_cli, capsys, steps):
    a_flow(tmp_path, monkeypatch, "late", steps, tail=SOMETOOL)
    cli_ = fake_cli(answer("did it\n"))
    assert engine.main() == 1
    assert cli_.calls == [] and cli_.asides == []
    out = capsys.readouterr().out
    assert "refused before any step" in out and "sometool" in out
    assert "worker.md" in out


def test_a_run_with_no_grant_on_another_command_starts(tmp_path, monkeypatch,
                                                       fake_cli):
    a_flow(tmp_path, monkeypatch, "plain", ["planner", "reviewer"],
           tail=SOMETOOL)
    cli_ = fake_cli(answer("did it\n"))
    engine.main()
    assert len(cli_.calls) >= 1


def test_a_run_whose_local_codex_steps_ask_no_model_is_refused_before_its_first_step(
        tmp_path, monkeypatch):
    from test_codex_cli import LOCAL, build
    a_flow(tmp_path, monkeypatch, "local", ["planner", "worker\ntools: [read]"])
    p = build(tmp_path, monkeypatch, dict(LOCAL, models={}), tier=None)
    run = engine.Run("local", runner.config("local"),
                     {"planner": "", "worker": ""}, provider=p)
    said = dict(run.unheld_calls())
    assert "planner.md" in said and "worker.md" in said
    assert all("gpt-oss:20b" in why for why in said.values())


def test_a_run_whose_granted_step_has_another_command_stops_before_it(
        tmp_path, monkeypatch, fake_cli):
    a_flow(tmp_path, monkeypatch, "loose",
           ["worker\ntools: [read]", "reviewer"])
    cli_ = fake_cli(answer("did it\n"))
    fm = runner.config("loose")
    run = engine.Run("loose", fm, {"worker": "", "reviewer": ""},
                     provider={"provider": "cli", "command": "sometool"})
    assert "sometool" in run.refused("worker.md")
    assert cli_.calls == []
