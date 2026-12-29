"""the shipped tier table: each built-in connector's four tiers as full model
ids, the default ask per shipped flow and role with the record it stands on,
and the one profile there is. `python -m agentweft.tiers check` holds it, and
this file runs that check in CI."""
import copy
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft import tiers
from agentweft.guardrails import prices

REPO = Path(__file__).resolve().parent.parent
ALIASES = ("haiku", "sonnet", "opus", "fable", "best", "default", "opusplan")


@pytest.fixture
def table():
    return copy.deepcopy(tiers.load())


def complaints(data, flows=REPO / "flows"):
    return tiers.check(data, prices.load(prices.SHIPPED), flows)


def test_the_shipped_table_checks_clean():
    assert complaints(tiers.load()) == []


def test_the_check_runs_as_a_module_and_says_ok(capsys, monkeypatch):
    monkeypatch.chdir(REPO)
    assert tiers.main(["check"]) == 0
    assert capsys.readouterr().out.strip().startswith("tiers: ok")


def test_every_built_in_maps_all_four_tiers_by_full_id():
    from agentweft.providers import connectors

    data = tiers.load()
    reach = {n for n, b in connectors.BUILT_IN.items() if "endpoint" in b}
    assert reach == {"claude-sub", "claude-api"}
    assert set(data["connectors"]) == reach
    for name, entry in data["connectors"].items():
        assert list(entry["models"]) == list(tiers.MARKS), name
        for rung in entry["models"].values():
            model = rung["model"]
            assert model not in ALIASES and "[" not in model, (name, model)


def test_both_built_ins_map_the_newest_models_and_no_default_claims_them():
    data = tiers.load()
    for name, entry in data["connectors"].items():
        assert [entry["models"][t]["model"] for t in tiers.MARKS] == [
            "claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6",
            "claude-fable-5-2"], name
    said = [e["evidence"] for roles in data["defaults"].values()
            for e in roles.values()]
    assert not [s for s in said if "5-6" in s or "fable-5-2" in s]
    assert sum("answered by claude-opus-5-5" in s for s in said) == 6


def test_an_unpriced_id_is_refused_with_where_it_is(table):
    table["connectors"]["claude-api"]["models"]["frontier"]["model"] = \
        "m-unlisted-9"
    got = complaints(table)
    assert any("claude-api" in c and "frontier" in c and "m-unlisted-9" in c
               and "no price" in c for c in got), got


def test_a_built_in_missing_a_tier_is_refused(table):
    del table["connectors"]["claude-sub"]["models"]["light"]
    assert any("claude-sub maps no light" in c for c in complaints(table))


def test_a_connector_that_is_no_built_in_is_refused(table):
    table["connectors"]["gw-other"] = copy.deepcopy(
        table["connectors"]["claude-api"])
    assert any("gw-other is not a built-in connector" in c
               for c in complaints(table))


def test_the_stub_reaches_no_model_and_maps_no_tier(table):
    table["connectors"]["stub"] = copy.deepcopy(
        table["connectors"]["claude-api"])
    assert any("stub reaches no model" in c for c in complaints(table))


def test_a_built_in_with_no_entry_is_refused(table):
    del table["connectors"]["claude-api"]
    assert any("claude-api has no entry" in c for c in complaints(table))


def test_a_ladder_that_gets_dearer_downward_is_refused(table):
    models = table["connectors"]["claude-sub"]["models"]
    models["standard"], models["strong"] = models["strong"], models["standard"]
    got = complaints(table)
    assert any("claude-sub" in c and "standard" in c and "strong" in c
               and "dearer" in c for c in got), got


def test_a_ladder_out_of_order_is_refused(table):
    models = table["connectors"]["claude-sub"]["models"]
    table["connectors"]["claude-sub"]["models"] = {
        k: models[k] for k in ("standard", "light", "strong", "frontier")}
    assert any("claude-sub" in c and "order" in c for c in complaints(table))


@pytest.mark.parametrize("evidence", ["", None, "   "])
def test_a_default_with_no_evidence_is_refused(table, evidence):
    entry = table["defaults"]["fix-with-test"]["worker"]
    if evidence is None:
        del entry["evidence"]
    else:
        entry["evidence"] = evidence
    got = complaints(table)
    assert any("fix-with-test" in c and "worker" in c and "evidence" in c
               for c in got), got


def test_unmeasured_is_an_evidence_line(table):
    table["defaults"]["fix-with-test"]["worker"]["evidence"] = "unmeasured"
    assert complaints(table) == []


@pytest.mark.parametrize("key, value, why", [
    ("tier", "high", "should be one of light, standard, strong, frontier"),
    ("tier", None, "is required"),
    ("effort", "huge", "should be one of low, medium, high, xhigh, max"),
    ("model", "m-1", "model: is not a key of a default"),
])
def test_a_default_says_a_tier_and_maybe_an_effort_and_nothing_else(
        table, key, value, why):
    entry = table["defaults"]["build-feature"]["planner"]
    if value is None:
        del entry[key]
    else:
        entry[key] = value
    got = complaints(table)
    assert any(why in c for c in got), got


def test_a_default_for_a_role_the_flow_lacks_is_refused(table):
    table["defaults"]["fix-with-test"]["tester"] = {
        "tier": "strong", "evidence": "unmeasured"}
    assert any("fix-with-test has no role tester" in c
               for c in complaints(table))


def test_a_shipped_flow_with_no_defaults_is_refused(table):
    del table["defaults"]["code-review"]
    assert any("code-review" in c and "no default" in c
               for c in complaints(table))


def test_a_shipped_role_with_no_default_is_refused(table):
    del table["defaults"]["build-feature"]["tester"]
    assert any("build-feature" in c and "tester" in c and "no default" in c
               for c in complaints(table))


def test_with_no_flows_folder_the_defaults_are_only_held_to_their_shape(table):
    table["defaults"]["fix-with-test"]["tester"] = {
        "tier": "strong", "evidence": "unmeasured"}
    assert complaints(table, flows=None) == []


@pytest.mark.parametrize("profiles, why", [
    ({"tuned": {}, "lean": {}}, "lean: is not a profile"),
    ({"tuned": {"x": 1}}, "tuned holds nothing"),
    ({}, "tuned: is required"),
])
def test_the_only_profile_is_tuned_and_it_holds_nothing(table, profiles, why):
    table["profiles"] = profiles
    assert any(why in c for c in complaints(table)), complaints(table)


@pytest.mark.parametrize("text, why", [
    ("", "is empty"),
    (":\n  - [", "is not yaml"),
    ("- a\n", "should be a mapping"),
    ("version: 2\n", "version: should be 1"),
])
def test_a_table_that_is_missing_empty_or_broken_is_refused(tmp_path, text,
                                                            why, capsys):
    path = tmp_path / "tiers.yaml"
    path.write_text(text, encoding="utf-8")
    assert tiers.main(["check", str(path)]) == 1
    assert why in capsys.readouterr().out


def test_a_file_that_is_not_there_is_refused(tmp_path, capsys):
    assert tiers.main(["check", str(tmp_path / "none.yaml")]) == 1
    assert "is not there" in capsys.readouterr().out


def test_the_check_lists_every_complaint_and_exits_1(tmp_path, capsys, table):
    del table["connectors"]["claude-sub"]["models"]["light"]
    table["defaults"]["fix-with-test"]["worker"]["evidence"] = ""
    path = tmp_path / "tiers.yaml"
    path.write_text(yaml.safe_dump(table), encoding="utf-8")
    assert tiers.main(["check", str(path), "--flows",
                       str(REPO / "flows")]) == 1
    out = capsys.readouterr().out
    assert "claude-sub maps no light" in out and "evidence" in out


def priced_with(**more):
    data = yaml.safe_load(prices.SHIPPED.read_text(encoding="utf-8"))
    for name, like in more.items():
        data["models"][name.replace("_", "-")] = dict(data["models"][like])
    return prices.Table(data, "prices.yaml")


def test_a_tier_on_an_older_model_than_its_family_s_newest_priced_is_refused(
        table):
    got = tiers.check(table, priced_with(claude_opus_5_9="claude-opus-5-6"),
                      REPO / "flows")
    assert ("claude-sub strong: claude-opus-5-6 is older than claude-opus-5-9,"
            " the newest of its family the price table prices; a tier maps"
            " the newest priced model") in got
    assert sum("claude-opus-5-9" in c for c in got) == 2


@pytest.mark.parametrize("model, want", [
    ("claude-opus-5-5", ("claude-opus", (5, 5))),
    ("claude-opus-5", ("claude-opus", (5, 0))),
    ("claude-opus-4-5-20251101", ("claude-opus", (4, 5))),
    ("claude-haiku-4-5-20251001", ("claude-haiku", (4, 5))),
    ("opus", None), ("m-strong", None), ("", None), (None, None),
    ("claude-opus-latest", None), ("claude-opus-5-5[1m]", None),
    ("claude-opus-4-20250514", ("claude-opus", (4, 0))),
    ("claude-opus-20270101", None), ("claude-opus-123", None)])
def test_a_model_s_family_and_version_are_read_off_its_full_id(model, want):
    assert tiers.version_of(model) == want


def test_the_newest_priced_of_a_family_is_its_own_name_not_a_dated_id():
    shipped = prices.load(prices.SHIPPED)
    assert tiers.newest_priced("claude-opus-4-5", shipped) == "claude-opus-5-6"
    assert tiers.newest_priced("claude-haiku-4-5-20251001", shipped) == \
        "claude-haiku-5-5"
    assert tiers.newest_priced("m-strong", shipped) is None
    assert tiers.newest_priced("claude-newfamily-1", shipped) is None


def test_the_table_ships_with_the_package():
    text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    assert '"providers/tiers.yaml"' in text
    assert tiers.SHIPPED == REPO / "agentweft" / "providers" / "tiers.yaml"


def test_the_schema_is_printed_as_json_schema(capsys):
    import json

    assert tiers.main(["schema"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert printed["$id"] == "urn:agentweft:tiers:1"


def a_number_for_a_connector(table):
    table["connectors"][5] = table["connectors"]["claude-api"]


def a_number_for_a_flow(table):
    table["defaults"][7] = {"worker": {"tier": "light", "evidence": "x"}}


def a_list_for_an_endpoint(table):
    table["connectors"]["claude-api"]["endpoint"] = ["x"]


def a_number_for_a_model(table):
    table["connectors"]["claude-api"]["models"]["light"]["model"] = 31


@pytest.mark.parametrize("wrong", [a_number_for_a_connector,
                                   a_number_for_a_flow,
                                   a_list_for_an_endpoint,
                                   a_number_for_a_model])
def test_a_wrong_typed_entry_is_said_in_lines_not_a_traceback(
        tmp_path, capsys, table, wrong):
    wrong(table)
    path = tmp_path / "tiers.yaml"
    path.write_text(yaml.safe_dump(table), encoding="utf-8")
    assert tiers.main(["check", str(path), "--flows",
                       str(REPO / "flows")]) == 1
    out = capsys.readouterr().out.strip().splitlines()
    assert out and all(line.startswith("tiers: ") for line in out)
