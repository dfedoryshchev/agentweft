"""`list --json` names the steps the runner adds to a run of a flow, the
acceptance checks and the retro, beside the flow's own steps and marked as
the runner's, so a session reading it sees every step a run runs."""
import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.runner import cli, prompts

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def root_kept():
    # --flows sets the shared FLOW_ROOT list in place, so a later test on the
    # same worker would read this test's folder
    was = prompts.FLOW_ROOT[0]
    yield
    prompts.FLOW_ROOT[0] = was


def listed(monkeypatch, root):
    monkeypatch.setattr(sys, "argv", ["agentweft", "list", "--json",
                                      "--flows", str(root)])
    out = io.StringIO()
    with redirect_stdout(out):
        assert cli.entrypoint() == 0
    return dict((f["name"], f) for f in json.loads(out.getvalue())["flows"])


def test_a_flow_lists_the_acceptance_and_the_retro_as_the_runners(
        monkeypatch):
    by = listed(monkeypatch, REPO / "flows")
    fix = by["fix-with-test"]
    assert "acceptance" not in fix["steps"] and "retro" not in fix["steps"]
    assert fix["runner_steps"] == [
        {"role": "acceptance", "made_by": "runner", "conditional": False},
        {"role": "retro", "made_by": "runner", "conditional": False}]
    assert [s["role"] for s in by["code-review"]["runner_steps"]] == ["retro"]


def test_a_flow_that_turns_them_off_lists_none(monkeypatch, tmp_path):
    flow = tmp_path / "flows" / "mine"
    flow.mkdir(parents=True)
    (flow / "flow.yaml").write_text(
        "name: mine\nsteps:\n  - role: worker\n    prompt: worker.md\n",
        encoding="utf-8")
    (flow / "worker.md").write_text("you work. {TASK}\n", encoding="utf-8")
    assert listed(monkeypatch, tmp_path / "flows")["mine"][
        "runner_steps"] == []


def test_a_conditional_retro_is_listed_as_conditional(monkeypatch, tmp_path):
    flow = tmp_path / "flows" / "mine"
    flow.mkdir(parents=True)
    (flow / "flow.yaml").write_text(
        "name: mine\nretro: conditional\nsteps:\n  - role: worker\n"
        "    prompt: worker.md\n", encoding="utf-8")
    (flow / "worker.md").write_text("you work. {TASK}\n", encoding="utf-8")
    assert listed(monkeypatch, tmp_path / "flows")["mine"][
        "runner_steps"] == [{"role": "retro", "made_by": "runner",
                             "conditional": True}]
