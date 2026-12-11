"""a step that asks no tier on a connector whose adapter has no model of its
own (anthropic-messages): it takes the connector's standard rung, and a call
that still has no model is refused before any call, naming the step and the
fix, in the resolved table, `show --resolved` and doctor."""
import json
import os
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft import providers
from agentweft.flow import spec
from agentweft.providers import api_provider, route
from agentweft.runner import cli, doctor, prompts, selection
from agentweft.runner.config import config as load_flow

REPO = Path(__file__).resolve().parent.parent


def local(models, select=None):
    return {"version": 1,
            "connectors": {"dummy-local": {
                "adapter": "anthropic-messages",
                "endpoint": {"kind": "local",
                             "base_url": "http://127.0.0.1:8080"},
                "auth": {"kind": "none"}, "models": models}},
            "select": select or {"default": "dummy-local"}}


@pytest.fixture
def operator(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "environ", {k: v for k, v in os.environ.items()
                                        if not k.startswith("AGENTWEFT_")})
    was = prompts.FLOW_ROOT[0]
    prompts.FLOW_ROOT[0] = str(REPO / "flows")

    def write(body):
        path = tmp_path / "op" / "connectors.yml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(body), encoding="utf-8")
        os.environ["AGENTWEFT_CONNECTORS"] = str(path)
        return path
    yield write
    prompts.FLOW_ROOT[0] = was


def shipped(name="fix-with-test"):
    return load_flow(name)


STANDARD = {"standard": {"model": "dummy-model"}}
BOTH = {"standard": {"model": "dummy-model"},
        "strong": {"model": "dummy-strong"}}


def test_an_untiered_step_takes_the_standard_rung(operator):
    operator(local(BOTH))
    table, bad = selection.resolve(shipped())
    assert bad == []
    steps = [r for r in table if r["role"] != spec.RETRO]
    assert steps
    for r in steps:
        assert (r["connector"], r["tier"], r["model"]) == (
            "dummy-local", "standard", "dummy-model"), r
        assert "asks no tier" in r["tier_from"]
    retro = [r for r in table if r["role"] == spec.RETRO]
    assert [r["model"] for r in retro] == ["dummy-strong"]


def test_the_docs_local_example_serves_every_shipped_flow(operator,
                                                          monkeypatch):
    import re

    text = (REPO / "docs" / "connectors.md").read_text(encoding="utf-8")
    body = next(yaml.safe_load(e) for e in re.findall(
        r"```yaml\n(.*?)```", text, re.S)
        if "anthropic-messages" in e and "kind: local" in e)
    operator(body)
    names = [p.name for p in (REPO / "flows").iterdir()
             if (p / "flow.yaml").is_file() and not p.name.startswith("_")]
    assert names
    for name in names:
        table, bad = selection.resolve(shipped(name))
        assert bad == [], (name, bad)
        assert all(r["connector"] == "local" and r["model"] for r in table)


def test_a_step_asking_a_tier_keeps_it(operator):
    operator(local(BOTH))
    fm = spec.load({"name": "f", "steps": [
        {"role": "worker", "prompt": "worker.md", "tier": "strong"}]})
    table, bad = selection.resolve(fm)
    assert bad == [] and table[0]["model"] == "dummy-strong"


def test_a_map_with_no_standard_refuses_each_untiered_step_by_name(operator):
    operator(local({"strong": {"model": "dummy-strong"}}))
    fm = spec.load({"name": "f", "steps": [
        {"role": "worker", "prompt": "worker.md"},
        {"role": "reviewer", "prompt": "reviewer.md", "tier": "strong"}]})
    table, bad = selection.resolve(fm)
    assert len(bad) == 1, bad
    assert bad[0].startswith("worker.md: dummy-local maps no standard model,"
                             " which a step that asks no tier takes")
    assert "anthropic-messages has no model of its own" in bad[0]


def test_a_retro_on_a_standard_only_connector_falls_to_standard_and_says_so(
        operator):
    operator(local(STANDARD))
    table, bad = selection.resolve(shipped())
    assert bad == []
    [retro] = [r for r in table if r["role"] == spec.RETRO]
    assert (retro["tier"], retro["model"]) == ("standard", "dummy-model")
    assert route.FELL in retro["tier_from"]
    assert "maps no frontier or strong" in retro["tier_from"]


def test_a_retro_on_a_connector_that_maps_no_tier_is_still_refused(operator):
    body = local(STANDARD)
    body["connectors"]["dummy-local"].pop("models")
    operator(body)
    table, bad = selection.resolve(shipped())
    retro = [b for b in bad if b.startswith("retro")]
    assert len(retro) == 1, bad
    assert "has no model of its own" in retro[0]
    assert "select: roles" not in retro[0]
    assert "map frontier or strong" in retro[0]
    assert "the strongest tier it maps" in retro[0]


def test_a_cli_connector_keeps_its_own_default_for_an_untiered_step(
        operator):
    body = local(STANDARD)
    body["connectors"]["dummy-local"] = {
        "adapter": "claude-cli",
        "endpoint": {"kind": "gateway",
                     "base_url": "https://gateway.example/anthropic"},
        "auth": {"kind": "key", "scheme": "bearer",
                 "file": str(REPO / "no-such-key")},
        "models": STANDARD}
    operator(body)
    fm = spec.load({"name": "f", "steps": [
        {"role": "worker", "prompt": "worker.md"}]})
    table, bad = selection.resolve(fm)
    assert bad == [] and table[0]["model"] is None


def test_show_resolved_flags_the_step_it_cannot_serve(operator, monkeypatch,
                                                      capsys):
    operator(local({"strong": {"model": "dummy-strong"}}))
    monkeypatch.setattr(sys, "argv", ["agentweft", "show", "fix-with-test",
                                      "--resolved"])
    assert cli.entrypoint() == 1
    out = capsys.readouterr().out
    assert "maps no standard model" in out
    assert "worker.md" in out or "planner.md" in out


def test_the_built_provider_check_names_the_missing_rung(operator):
    operator(local({"strong": {"model": "dummy-strong"}}))
    p = providers.build("dummy-local", tier="strong", where=None)
    p.opts.pop("model")
    ok, said = p.check()
    assert not ok
    assert "maps strong and no standard" in said


class Closed(object):
    def close(self):
        pass


def checks(monkeypatch, capsys):
    monkeypatch.setattr(doctor, "gate_pythons", lambda names: [])
    monkeypatch.setattr(doctor.socket, "create_connection",
                        lambda address, timeout=None: Closed())
    monkeypatch.setattr(sys, "argv", ["agentweft", "doctor", "--json",
                                      "--flows", str(REPO / "flows")])
    cli.entrypoint()
    return json.loads(capsys.readouterr().out)["checks"]


def test_doctor_passes_a_tier_mapped_local_connector(operator, monkeypatch,
                                                     capsys):
    operator(local(BOTH))
    got = checks(monkeypatch, capsys)
    local_lines = [c for c in got if c["what"].startswith("dummy-local")]
    assert local_lines and all(c["level"] != "FAIL" for c in local_lines), got
    main = [c["level"] for c in local_lines
            if c["what"].startswith("dummy-local (api, none)")]
    assert main and set(main) == {"ok"}
    assert not any("no model: map one per tier" in c["detail"] for c in got)


def test_doctor_warns_once_naming_the_tier_the_retro_runs_on(
        operator, monkeypatch, capsys):
    operator(local(STANDARD))
    got = checks(monkeypatch, capsys)
    assert not any("no model: map one per tier" in c["detail"] for c in got)
    assert not [c for c in got if c["level"] == "FAIL"], got
    fell = [c for c in got if c["level"] == "warn"
            and "retro.md" in c["detail"]]
    assert len(fell) == 1, fell
    assert "runs on standard (dummy-model)" in fell[0]["detail"]
    assert "maps no frontier or strong" in fell[0]["detail"]
    assert "fix-with-test" in fell[0]["what"] + fell[0]["detail"] \
        or fell[0]["what"].endswith(" flows")
    assert api_provider.ApiProvider.needs_model is True
