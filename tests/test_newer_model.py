"""a model the provider says answered that is newer than the one its tier
maps, and that the price table does not price, is said: the run's calls on it
are unpriced, and its tier stays on the newest priced model until the table
prices it."""
import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft import tiers
from agentweft.guardrails import prices
from agentweft.providers import base
from agentweft.runner import spend

NEWER = "claude-opus-5-9"
SAID = ("claude-opus-5-9 is newer than claude-opus-5-5, the model the strong"
        " tier maps, and the price table does not price it: its calls run"
        " unpriced, and strong stays on claude-opus-5-5 until its price is in"
        " the table")


def shipped():
    return prices.load(prices.SHIPPED)


def test_a_newer_unpriced_model_of_a_mapped_family_is_said():
    assert tiers.newer_said(NEWER, tiers.load(), shipped()) == SAID


@pytest.mark.parametrize("model", [
    "claude-opus-5-5", "claude-opus-4-5-20251101", "claude-opus-4-1",
    "opus", "m-strong", "claude-newfamily-9", "claude-opus-20270101", "",
    None])
def test_a_priced_older_alias_or_unmapped_model_says_nothing(model):
    assert tiers.newer_said(model, tiers.load(), shipped()) == ""


@pytest.mark.parametrize("data", [{}, {"connectors": None},
                                  {"connectors": {"claude-sub": "x"}}])
def test_a_tier_table_with_no_ladder_says_nothing(data):
    assert tiers.newer_said(NEWER, data, shipped()) == ""


def test_the_provider_check_says_it_beside_the_unpriced_line():
    said = base.model_said(NEWER)
    assert said.startswith("model " + NEWER + ", not in the price table")
    assert said.endswith("; " + SAID)


def test_the_provider_check_of_a_priced_model_says_no_more():
    assert "newer" not in base.model_said("claude-opus-5-5")


def a_run(runs, models, tasks=None):
    run = "f-2026-01-22-091402"
    (runs / run).mkdir(parents=True)
    (runs / "journal.md").write_text(
        "2026-01-22 09:14  f  ok  42s  " + run + "  f-2026-01-22-1.md  "
        + str(len(models)) + " calls, 600 tokens counted (input 500, output"
        " 100), $0.0010 priced, reported $0.0010 (cli x1)  " + run
        + "/handoff.md\n", encoding="utf-8")
    lines = [json.dumps({"seq": i + 1, "step": "s" + str(i) + ".md",
                         "provider": "cli", "model_reported": m,
                         "tokens": {"counted": False}, "cost": None,
                         "tasks": tasks})
             for i, m in enumerate(models)]
    (runs / run / "steps.jsonl").write_text("\n".join(lines) + "\n",
                                            encoding="utf-8")


def test_spend_says_it_once_for_every_newer_model_that_answered(tmp_path):
    a_run(tmp_path, [NEWER, "claude-opus-5-5", NEWER, None])
    out = spend.report(tmp_path)
    assert out.count("notice: " + SAID + " (2 answers)") == 1
    assert sum("notice:" in line for line in out) == 1


def test_spend_reads_the_model_each_task_of_a_fanned_step_says_answered(
        tmp_path):
    a_run(tmp_path, [None], tasks=[{"model_reported": NEWER},
                                   {"model_reported": "claude-opus-5-5"},
                                   {"model_reported": NEWER}, "not a task"])
    out = spend.report(tmp_path)
    assert out.count("notice: " + SAID + " (2 answers)") == 1


def test_spend_says_nothing_when_every_model_is_priced(tmp_path):
    a_run(tmp_path, ["claude-opus-5-5", "claude-sonnet-5-5"])
    assert not any("notice:" in line for line in spend.report(tmp_path))
