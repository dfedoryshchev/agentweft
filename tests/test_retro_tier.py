"""the retro asks the frontier tier by default, a run moves it by
`--tier-for retro=<tier>`, and a ladder with no frontier mark serves it the
strongest mark it has when that is strong, said on the run's table."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, ".")
from agentweft import tiers
from agentweft.flow import reader, spec
from agentweft.runner import models, selection
from agentweft.runner.run import Run

from test_selection import STUB, THREE, by_step, flow, operator_file

FLOWS = Path("flows")


def shipped(name):
    return spec.load(reader.read((FLOWS / name / "flow.yaml").read_text(
        encoding="utf-8")))


def table_of(fm, chosen=None):
    table, bad = selection.resolve(fm, chosen)
    assert bad == []
    return by_step(table)


def test_every_shipped_flow_s_retro_defaults_to_the_frontier_tier():
    defaults = tiers.load()["defaults"]
    for flow_name, roles in tiers.roles_of(FLOWS).items():
        if spec.RETRO in roles:
            assert defaults[flow_name][spec.RETRO]["tier"] == "frontier", \
                flow_name


def test_the_retro_of_a_shipped_flow_resolves_to_the_frontier_model(
        tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"s1": STUB}})
    table = table_of(shipped("build-feature"))
    retro = table["retro.md"]
    assert (retro["connector"], retro["tier"], retro["model"]) == \
        ("claude-sub", "frontier", "claude-fable-5-1")
    assert retro["tier_from"] == "shipped default"
    assert retro["price"] != "unpriced"
    assert all(r["tier"] is None for sid, r in table.items()
               if sid != "retro.md")


def test_a_run_on_the_connector_init_names_asks_the_retro_s_frontier(
        tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch,
                  {"select": {"default": "claude-sub"}})
    table = table_of(shipped("fix-with-test"))
    assert sorted(table) == ["acceptance.md", "patcher.md", "retro.md",
                             "worker.md"]
    assert {r["connector_from"] for r in table.values()} == \
        {"operator rule (default)"}
    retro = table["retro.md"]
    assert (retro["tier"], retro["tier_from"], retro["model"]) == \
        ("frontier", "shipped default",
         tiers.load()["connectors"]["claude-sub"]["models"]["frontier"][
             "model"])
    assert retro["price"] != "unpriced"


def test_a_step_that_asks_no_model_is_unpriced_on_the_table_on_any_leg(
        tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch,
                  {"select": {"default": "claude-sub"}})
    for chosen in (None, {}):
        table = table_of(shipped("fix-with-test"), chosen)
        for sid in ("worker.md", "patcher.md"):
            assert (table[sid]["model"], table[sid]["price"]) == \
                (None, "unpriced"), sid


def test_the_frontier_tier_names_no_model_the_price_table_lacks():
    from agentweft.guardrails import prices

    table = prices.load()
    for name, c in tiers.load()["connectors"].items():
        model = c["models"]["frontier"]["model"]
        assert table.rates(model) is not None, (name, model)
    assert table.rates("claude-fable-5-2") is None


def test_a_run_s_tier_for_the_retro_moves_it_and_nothing_else(
        tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"s1": STUB}})
    fm = shipped("build-feature")
    assert models.unknown({"retro": "strong"}, fm) == ""
    before = table_of(fm)
    after = table_of(fm, {"retro": "strong"})
    assert (after["retro.md"]["tier"], after["retro.md"]["model"],
            after["retro.md"]["tier_from"]) == \
        ("strong", "claude-opus-5-5", "run")
    assert dict((k, v) for k, v in after.items() if k != "retro.md") == \
        dict((k, v) for k, v in before.items() if k != "retro.md")


def test_a_flow_with_no_retro_still_refuses_a_tier_for_one(tmp_path,
                                                           monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"s1": STUB}})
    assert "no role called retro" in models.unknown(
        {"retro": "strong"}, flow(retro=False))


def test_a_ladder_with_no_frontier_mark_serves_the_strongest_it_has(
        tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {
        "connectors": {"s1": THREE}, "select": {"default": "s1"}})
    table = table_of(shipped("build-feature"))
    retro = table["retro.md"]
    assert (retro["connector"], retro["tier"], retro["model"]) == \
        ("s1", "strong", "m-strong")
    assert retro["tier_from"] == ("shipped default, fell from frontier: s1"
                                  " maps no frontier, so the strongest it"
                                  " maps")
    shown = [line for line in selection.lines(list(table.values()))
             if " retro.md " in line]
    assert len(shown) == 1 and "fell from frontier" in shown[0]


def test_a_ladder_topped_below_strong_leaves_the_retro_on_its_default(
        tmp_path, monkeypatch):
    light = dict(STUB, models={"light": {"model": "m-light"}})
    operator_file(tmp_path, monkeypatch, {
        "connectors": {"s1": light}, "select": {"default": "s1"}})
    table = table_of(shipped("build-feature"))
    retro = table["retro.md"]
    assert (retro["connector"], retro["tier"], retro["model"]) == \
        ("s1", None, None)
    assert retro["tier_from"] == ("shipped default, fell from frontier: s1"
                                  " maps no frontier or strong")
    assert retro["model"] == table["worker.md"]["model"]
    shown = [line for line in selection.lines(list(table.values()))
             if " retro.md " in line]
    assert len(shown) == 1 and "fell from frontier" in shown[0]


def test_a_ladder_with_no_mark_at_all_leaves_the_retro_on_its_default(
        tmp_path, monkeypatch):
    bare = dict(STUB)
    bare.pop("models")
    operator_file(tmp_path, monkeypatch, {
        "connectors": {"s1": bare}, "select": {"default": "s1"}})
    table = table_of(shipped("build-feature"))
    retro = table["retro.md"]
    assert (retro["connector"], retro["tier"], retro["model"]) == \
        ("s1", None, None)
    assert "s1 maps no tier" in retro["tier_from"]
    shown = [line for line in selection.lines(list(table.values()))
             if " retro.md " in line]
    assert "fell from frontier" in shown[0]


def test_a_frontier_the_run_asks_for_is_still_refused_where_unmapped(
        tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {
        "connectors": {"s1": THREE}, "select": {"default": "s1"}})
    _, bad = selection.resolve(shipped("build-feature"),
                               {"retro": "frontier"})
    assert any(b.startswith("retro.md: s1 maps no frontier") for b in bad)


def test_a_flow_the_table_does_not_name_asks_no_tier_for_its_retro(
        tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"s1": STUB}})
    retro = table_of(flow())["retro.md"]
    assert (retro["tier"], retro["tier_from"]) == (None, None)


def test_a_retro_on_no_connector_takes_no_default_tier(tmp_path,
                                                       monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"s1": STUB}})
    fm = shipped("build-feature")
    fm.raw["provider"] = {"provider": "fake"}
    fm = spec.load(fm.raw)
    retro = table_of(fm)["retro.md"]
    assert (retro["connector"], retro["tier"]) == (None, None)


@pytest.mark.parametrize("role, sid", [("retro", "retro.md"),
                                       ("reviewer", "reviewer.md")])
def test_a_run_s_effort_for_the_retro_reaches_its_call_as_the_table_says(
        tmp_path, monkeypatch, role, sid):
    operator_file(tmp_path, monkeypatch, {"connectors": {"s1": STUB}})
    fm = shipped("build-feature")
    efforts = {role: "high"}
    assert models.unknown(efforts, fm) == ""
    table, _ = selection.resolve(fm, None, efforts)
    assert by_step(table)[sid]["effort"] == "high"
    used = SimpleNamespace(own_effort=lambda: None,
                           chooses_effort=lambda: True)
    held = SimpleNamespace(fm=fm, efforts=efforts, ups={})
    got = Run.effort_for(held, sid, used)
    assert (got["asked"], got["base"]) == ("high", "high")


@pytest.mark.parametrize("text", ["", "version: [", "version: 1\n"])
def test_an_unreadable_or_bare_table_gives_no_default(tmp_path, text):
    path = tmp_path / "tiers.yaml"
    path.write_text(text, encoding="utf-8")
    assert tiers.default_of("build-feature", spec.RETRO, path) == {}
    assert tiers.default_of("build-feature", spec.RETRO,
                            tmp_path / "absent.yaml") == {}
