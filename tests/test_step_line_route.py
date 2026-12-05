"""each step's line says the tier the run's table resolved it to and where
each choice came from (the connector, the tier, the model, the effort), the
same entry `selection.json` holds, so a record keyed by role, tier, effort
and connector needs no second reading of the table."""
import json

import pytest

import test_lead_own_question as own
from agentweft.runner import selection, stops

NL = chr(10)


def lines_of(found):
    return [json.loads(l) for l in (found / "steps.jsonl").read_text(
        encoding="utf-8").splitlines() if l.strip()]


def test_every_step_line_carries_its_table_entry_s_tier_and_where_from(
        tmp_path, monkeypatch):
    own.a_flow(tmp_path, monkeypatch)
    own.answering(monkeypatch, own.block(own.ASK, own.REC))
    assert own.run(monkeypatch) == stops.EXIT_OK
    found = own.folder(tmp_path)
    table = dict((r["step"], r) for r in selection.load(found)["table"])
    stepped = [l for l in lines_of(found) if l["step"] in table]
    assert [l["step"] for l in stepped][:2] == ["planner.md", "worker.md"]
    for line in stepped:
        r = table[line["step"]]
        assert line["tier"] == r["tier"]
        assert line["where_from"] == {
            "connector": r["connector_from"], "tier": r["tier_from"],
            "model": r["model_from"], "effort": r["effort_from"]}
        assert line["where_from"]["connector"]


@pytest.mark.parametrize("written", [
    None, "not json", "[]", '{"table": "x"}', '{"table": [1, {"tier": "x"}]}'])
def test_a_table_that_is_not_there_or_not_read_keys_nothing(tmp_path,
                                                             written):
    if written is not None:
        (tmp_path / selection.FILE).write_text(written, encoding="utf-8")
    assert selection.keyed(tmp_path) == {}


def test_an_entry_keys_its_step_with_each_choice_s_source(tmp_path):
    (tmp_path / selection.FILE).write_text(json.dumps({"table": [{
        "step": "caf" + chr(0xE9) + ".md", "tier": "strong",
        "connector_from": "flag --connector", "tier_from": "step",
        "model_from": None, "effort_from": "flow"}]}), encoding="utf-8")
    assert selection.keyed(tmp_path) == {"caf" + chr(0xE9) + ".md": {
        "tier": "strong", "where_from": {
            "connector": "flag --connector", "tier": "step", "model": None,
            "effort": "flow"}}}
