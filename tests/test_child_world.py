"""a step on a route that takes no login (a key, a cloud chain, none) starts
the cli in a config folder of its own, with no login stored in it, so the cli
finds no login of the person's to send to a host that is not its own. the
transcripts it writes there are read back like any other, and a session
carried on later in the run, or in a later leg, is found there too."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft import providers, runner
from agentweft.providers import cli_provider, connectors
from agentweft.runner import handoff, trace

from test_egress import bedrock, gateway

HOME = "CLAUDE_CONFIG_DIR"


def own_home(tmp_path, monkeypatch):
    mine = tmp_path / "my-claude"
    mine.mkdir()
    (mine / ".credentials.json").write_text(
        json.dumps({"claudeAiOauth": {"accessToken": "decoy-oauth-000"}}),
        encoding="utf-8")
    monkeypatch.setenv(HOME, str(mine))
    return mine


@pytest.mark.parametrize("route", [gateway, bedrock])
def test_a_route_that_takes_no_login_starts_in_a_folder_of_its_own(
        tmp_path, monkeypatch, route):
    mine = own_home(tmp_path, monkeypatch)
    p = providers.build(route(tmp_path, monkeypatch), where=tmp_path / "place")
    p.child_home = tmp_path / "runs" / "r1" / "child-home"
    env = p.child_env()
    assert env[HOME] == str(p.child_home)
    assert p.child_home.is_dir()
    assert list(p.child_home.iterdir()) == []
    assert str(mine) not in json.dumps(env)


def test_a_login_step_keeps_the_person_s_own_folder(tmp_path, monkeypatch):
    mine = own_home(tmp_path, monkeypatch)
    p = providers.build("claude-sub", where=tmp_path / "place")
    p.child_home = tmp_path / "runs" / "r1" / "child-home"
    assert p.child_env()[HOME] == str(mine)
    assert not p.child_home.exists()


def test_with_no_run_folder_such_a_step_gets_a_fresh_empty_folder(
        tmp_path, monkeypatch):
    mine = own_home(tmp_path, monkeypatch)
    p = providers.build(gateway(tmp_path, monkeypatch), where=tmp_path / "place")
    got = Path(p.child_env()[HOME])
    assert got != mine and got.is_dir() and list(got.iterdir()) == []
    assert Path(p.child_env()[HOME]) == got


def test_the_preflight_s_two_step_kinds_share_one_folder_and_one_route(
        tmp_path, monkeypatch):
    """the route preflight reads a step that acts and one that only looks
    through copies of one provider: both start in one folder, and the
    folder is no part of the route it compares."""
    from agentweft.providers import preflight

    own_home(tmp_path, monkeypatch)
    p = providers.build(gateway(tmp_path, monkeypatch), where=tmp_path / "place")
    acting = preflight.world(p, preflight.ACTS)
    looking = preflight.world(p, preflight.LOOKS)
    assert HOME not in acting[0] and HOME not in looking[0]
    assert acting[0] == looking[0]
    assert Path(p.child_env()[HOME]) == p.made["home"]


def test_a_child_folder_holding_a_stored_login_is_refused(tmp_path,
                                                         monkeypatch):
    p = providers.build(gateway(tmp_path, monkeypatch), where=tmp_path / "place")
    p.child_home = tmp_path / "runs" / "r1" / "child-home"
    p.child_home.mkdir(parents=True)
    (p.child_home / ".credentials.json").write_text("{}", encoding="utf-8")
    with pytest.raises(connectors.NoKey) as e:
        p.child_env()
    assert str(e.value) == (
        "gw starts the cli in " + str(p.child_home) + ", which holds a stored"
        " login (.credentials.json); a step on a route that takes no login"
        " starts with none: remove the file")


def transcript_in(home, session):
    path = home / "projects" / "place" / (session + ".jsonl")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "type": "assistant", "requestedModel": "m-a", "sessionId": session,
        "message": {"id": "a", "model": "m-a", "usage": {
            "input_tokens": 3, "output_tokens": 1}}}) + "\n",
        encoding="utf-8")
    return path


def test_a_transcript_written_in_a_child_folder_is_read_back(tmp_path,
                                                            monkeypatch):
    monkeypatch.setattr(handoff, "PROJECTS", str(tmp_path / "mine" /
                                                 "projects"))
    home = tmp_path / "runs" / "r1" / "child-home"
    transcript_in(home, "s-9")
    monkeypatch.setattr(handoff, "HOMES", [str(home)])
    assert trace.transcript("s-9")[0]["requestedModel"] == "m-a"
    assert cli_provider.read_session("s-9")[-1] == "s-9"
    monkeypatch.setattr(handoff, "HOMES", [])
    assert trace.transcript("s-9") is None


def test_a_call_outside_a_run_reads_back_its_own_made_folder(tmp_path,
                                                            monkeypatch):
    monkeypatch.setattr(handoff, "PROJECTS", str(tmp_path / "mine" /
                                                 "projects"))
    monkeypatch.setattr(handoff, "HOMES", [str(tmp_path / "an-old-run")])
    p = providers.build(gateway(tmp_path, monkeypatch), where=tmp_path / "place")
    made = Path(p.child_env()[HOME])
    transcript_in(made, "s-7")
    assert trace.transcript("s-7")[0]["requestedModel"] == "m-a"
    assert handoff.found("*/s-7.jsonl")


def test_every_leg_of_a_run_starts_such_steps_in_the_first_leg_s_folder(
        tmp_path, monkeypatch):
    """a session carried on in a later leg is looked for in the folder the
    leg before wrote it in."""
    monkeypatch.setattr(handoff, "HOMES", [])
    spec = runner.config("summarise-and-check")
    from agentweft.roles import resolver

    run = runner.Run("summarise-and-check", spec, resolver.resolve(
        spec.raw, runner.flow_path("summarise-and-check")),
        workdir=str(tmp_path))
    first = tmp_path / "runs" / "first-leg"
    later = tmp_path / "runs" / "later-leg"
    for folder in (first, later):
        folder.mkdir(parents=True)
    run.keep_in(later, origin="first-leg")
    want = first / "child-home"
    assert all(p.child_home == want for p in
               list(run.by_step.values()) + [run.provider])
    assert handoff.HOMES == [str(want)]
    run.keep_in(first)
    assert run.provider.child_home == want
