"""a `reject` gate with no rule it can check is refused before any step
runs, so it never spends a call and a send-back on a config it cannot
change: no project.yml, no standards, an empty rule list and rules that are
only sentences all refuse at the start; a rule with a pattern runs as it
did."""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import engine

from test_trace import CLAUDE, a_flow, answer, no_waiting

NL = chr(10)
VARIANTS = {
    "no-standards": "project:" + NL + "  name: toy" + NL,
    "empty-list": "project:" + NL + "  name: toy" + NL + "standards:" + NL
                  + "  immediate_reject: []" + NL,
    "prose-only": "project:" + NL + "  name: toy" + NL + "standards:" + NL
                  + "  immediate_reject:" + NL + "    - never leave a TODO"
                  + NL,
}
ONE_PATTERN = ("project:" + NL + "  name: toy" + NL + "standards:" + NL
               + "  immediate_reject:" + NL + "    - rule: no TODO" + NL
               + "      pattern: TODO" + NL)


def a_reject_flow(tmp_path, monkeypatch, project_yml):
    a_flow(tmp_path, monkeypatch, "rj", ["worker\ngates:\n  - gate: reject"],
           tail=CLAUDE)
    if project_yml is not None:
        (tmp_path / "orchestrate").mkdir()
        (tmp_path / "orchestrate" / "project.yml").write_text(
            project_yml, encoding="utf-8")
    no_waiting(monkeypatch)


@pytest.mark.parametrize("variant", [None] + sorted(VARIANTS))
def test_a_reject_gate_with_nothing_to_check_refuses_before_any_call(
        tmp_path, monkeypatch, fake_cli, capsys, variant):
    a_reject_flow(tmp_path, monkeypatch,
                  None if variant is None else VARIANTS[variant])
    cli = fake_cli(answer("done\n"), answer("done\n"), answer("done\n"))
    assert engine.main() != 0
    workers = [c for c in cli.calls if b"# worker" in (c["stdin"] or b"")]
    assert workers == []
    out = capsys.readouterr().out
    assert "gate reject needs" in out


@pytest.mark.parametrize("said, failed", [("all done\n", False),
                                          ("left a TODO here\n", True)])
def test_a_rule_with_a_pattern_runs_as_it_did(tmp_path, monkeypatch,
                                              fake_cli, said, failed):
    a_reject_flow(tmp_path, monkeypatch, ONE_PATTERN)
    cli = fake_cli(answer(said), answer(said), answer(said))
    code = engine.main()
    workers = [c for c in cli.calls if b"# worker" in (c["stdin"] or b"")]
    assert len(workers) >= 1
    assert (code != 0) == failed
