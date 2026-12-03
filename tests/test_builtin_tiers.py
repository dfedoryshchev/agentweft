"""a built-in connector answers a tier from the shipped tier table, and an
operator's map on its name overrides it per tier."""
import sys

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft import providers, tiers
from agentweft.flow import spec
from agentweft.providers import connectors
from agentweft.runner import selection

SHIPPED = tiers.load()["connectors"]


def operator_file(tmp_path, monkeypatch, body):
    path = tmp_path / "op" / "connectors.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(dict({"version": 1}, **body)),
                    encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))


def flow(tier):
    return spec.load({"name": "f", "steps": [
        {"role": "worker", "prompt": "worker.md", "tier": tier},
        {"role": "reviewer", "prompt": "reviewer.md"}]})


def shipped(name, tier):
    return SHIPPED[name]["models"][tier]["model"]


@pytest.mark.parametrize("name", ["claude-sub", "claude-api"])
@pytest.mark.parametrize("tier", spec.TIERS)
def test_a_tiered_step_under_a_built_in_default_takes_the_shipped_id(
        tmp_path, monkeypatch, name, tier):
    operator_file(tmp_path, monkeypatch, {"select": {"default": name}})
    table, bad = selection.resolve(flow(tier))
    assert bad == []
    worker = dict((r["step"], r) for r in table)["worker.md"]
    assert (worker["connector"], worker["model"]) == (name, shipped(name, tier))


@pytest.mark.parametrize("name", ["claude-sub", "claude-api"])
def test_the_built_provider_asks_the_shipped_id(name):
    p = providers.build(name, tier="strong", where=None)
    assert p.opts["model"] == shipped(name, "strong")


def test_the_run_s_connector_flag_reaches_the_same_map(tmp_path, monkeypatch):
    table, bad = selection.resolve(flow("light"), run_default="claude-sub")
    assert bad == []
    assert table[0]["model"] == shipped("claude-sub", "light")


def test_an_operator_map_on_a_built_in_overrides_per_tier(tmp_path,
                                                          monkeypatch):
    operator_file(tmp_path, monkeypatch, {
        "connectors": {"claude-sub": {"models": {
            "strong": {"model": "my-strong"}}}},
        "select": {"default": "claude-sub"}})
    for tier, model in (("strong", "my-strong"),
                        ("light", shipped("claude-sub", "light"))):
        table, bad = selection.resolve(flow(tier))
        assert bad == [] and table[0]["model"] == model


def test_an_untiered_built_in_step_is_handed_no_map():
    # an untiered step keeps the cli's own default and pins no alias family:
    # only an asked tier takes an id from the table
    p = providers.build("claude-sub", where=None)
    assert p.models is None and not p.opts.get("model")


def test_the_stub_still_maps_no_tier():
    with pytest.raises(ValueError) as e:
        connectors.mapped("stub", None, "strong")
    assert "stub maps no strong model" in str(e.value)


def test_a_table_that_cannot_be_read_refuses_the_tier(monkeypatch, tmp_path):
    monkeypatch.setattr(tiers, "SHIPPED", tmp_path / "gone.yaml")
    with pytest.raises(ValueError) as e:
        connectors.mapped("claude-sub", None, "strong")
    assert "gone.yaml is not there" in str(e.value)
