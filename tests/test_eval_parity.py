"""a scored case runs the flow the way a run started by hand does: the same
steps, in the same order, each charged the same, the retro and the preflight
included."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.evals import __main__ as evals_main
from agentweft.evals import recording, steps
from agentweft.runner import engine
from test_stops import (CLAUDE, a_flow, answer, no_waiting,
                        refused_by_the_limit, steps_of, the_folder)

GATED = "worker\ngates:\n  - gate: length\n    max_lines: 1"
PARKS = "worker\npreflight:\n  mode: park\n  threshold: 0.7"
NO_MAP = 'context:\n  command: ["not-a-real-server"]\n  tool: hotspots\n'


def both(tmp_path, monkeypatch, fake_cli, name, flow, tail, answers):
    """-> (the lines of a run started by hand, the lines of the same flow
    scored as an eval), each over the same answers."""
    a_flow(tmp_path, monkeypatch, name, flow, tail=tail + CLAUDE)
    fake_cli(*answers)
    engine.main()
    live = steps_of(the_folder())
    fake_cli(*answers)
    trail = tmp_path / "trail"
    trail.mkdir()
    engine.run_once(name, trail=trail)
    return live, steps.read(trail)


def shape(lines):
    return [(steps.said(l), l["cost"], l["won"]) for l in lines]


def test_an_eval_of_a_retro_flow_runs_the_retro(tmp_path, monkeypatch,
                                                fake_cli):
    live, scored = both(tmp_path, monkeypatch, fake_cli, "fails",
                        [GATED, "reviewer"], "retro: true\n",
                        [answer("one\ntwo\n"), answer("one\ntwo\nthree\n"),
                         answer("## seq 1 worker.md\n")])
    assert live[-1]["step"] == "retro.md"
    assert shape(scored) == shape(live)


def test_the_folder_a_cases_lines_go_to_is_not_part_of_a_prompts_hash(
        tmp_path):
    from agentweft.evals import recording

    one, two = tmp_path / "one" / "trail", tmp_path / "two" / "trail"
    said = "every pass in full: {}\n"
    assert recording.digest(said.format(one / "steps.jsonl"), trail=one) == \
        recording.digest(said.format(two / "steps.jsonl"), trail=two)
    assert recording.digest(said.format(one / "steps.jsonl")) != \
        recording.digest(said.format(two / "steps.jsonl"))


def shipped_both(tmp_path, monkeypatch, answers, writes):
    """-> (steps asked by a run of the shipped build-feature flow started by
    hand, steps asked by the same flow scored as an eval), each in a git
    place of its own over the same answers."""
    from agentweft.runner import state
    from test_wrong_test import run_it

    live = tmp_path / "live"
    live.mkdir()
    monkeypatch.setattr(state, "RUNS", live / "runs")
    asked, _, code, _, _ = run_it(live, monkeypatch, answers, writes)
    assert code == 0
    there = tmp_path / "eval"
    there.mkdir()
    scored, _, _, _, _ = run_it(there, monkeypatch, answers, writes,
                                scored=True)
    return asked, scored


def test_an_eval_sends_a_named_wrong_implementation_where_a_run_does(
        tmp_path, monkeypatch):
    import test_would_pass as wp

    answers = {"planner.md": [wp.PLAN], "tester.md": [wp.TESTER, wp.TESTER],
               "worker.md": [wp.WORKER], "reviewer.md": [wp.NAMED],
               "reviewer-runs.md": [wp.OK]}
    writes = {"tester.md": [("tests/test_mul.py", wp.RIGHT),
                            ("tests/test_mul.py", wp.MORE)],
              "worker.md": [("calc.py", wp.AFTER)]}
    live, scored = shipped_both(tmp_path, monkeypatch, answers, writes)
    assert live == ["planner.md", "tester.md", "worker.md", "reviewer.md",
                    "tester.md", "reviewer-runs.md", "acceptance.md",
                    "retro.md"]
    assert scored == live


def test_an_eval_leaves_out_the_reviewer_a_run_leaves_out_on_a_small_change(
        tmp_path, monkeypatch):
    import shutil

    import test_wrong_test as wt
    from agentweft.mcp import context

    flows = tmp_path / "flows"
    shutil.copytree(str(wt.FLOWS), str(flows))
    yml = flows / "build-feature" / "flow.yaml"
    yml.write_text(yml.read_text(encoding="utf-8").replace(
        "small_reviewers: 2", "small_reviewers: 1")
        + 'context:\n  command: ["ranker"]\n', encoding="utf-8")
    monkeypatch.setattr(wt, "FLOWS", flows)
    # a change sizes small only against a risk map that ranks it cold
    monkeypatch.setattr(context, "risk_map", lambda config, where=None: (
        "calc.py 0.1\n", ""))
    answers = {"planner.md": [wt.PLAN], "tester.md": [wt.TESTER],
               "worker.md": [wt.WORKER], "reviewer.md": [wt.OK],
               "reviewer-runs.md": [wt.OK]}
    writes = {"tester.md": [("tests/test_mul.py", wt.RIGHT)],
              "worker.md": [("calc.py", wt.AFTER)]}
    live, scored = shipped_both(tmp_path, monkeypatch, answers, writes)
    assert "reviewer-runs.md" not in live
    assert scored == live


def test_an_eval_hands_the_second_lensed_reviewer_the_work_as_a_run_does(
        tmp_path, monkeypatch):
    from agentweft.runner import state

    import test_wrong_test as wt

    said = "VERDICT: ok" + wt.NL + wt.NL + "the spec lines hold" + wt.NL
    answers = {"planner.md": [wt.PLAN], "tester.md": [wt.TESTER],
               "worker.md": [wt.WORKER], "reviewer.md": [said],
               "reviewer-runs.md": [wt.OK]}
    writes = {"tester.md": [("tests/test_mul.py", wt.RIGHT)],
              "worker.md": [("calc.py", wt.AFTER)]}
    handed = []
    for name, scored in (("live", False), ("eval", True)):
        place = tmp_path / name
        place.mkdir()
        monkeypatch.setattr(state, "RUNS", place / "runs")
        asked, sent, _, _, _ = wt.run_it(place, monkeypatch, answers, writes,
                                         scored=scored)
        handed.append(sent[asked.index("reviewer-runs.md")])
    live, scored = handed
    assert "mul(a, b) added" in live and "the spec lines hold" not in live
    assert "mul(a, b) added" in scored
    assert "the spec lines hold" not in scored


def test_an_eval_of_a_flow_with_preflight_holds_the_step_a_run_holds(
        tmp_path, monkeypatch, fake_cli):
    live, scored = both(tmp_path, monkeypatch, fake_cli, "risky",
                        ["planner", PARKS, "reviewer"], NO_MAP,
                        [answer("- edit a.py\n"), answer("done\n"),
                         answer("VERDICT: ok\n\nfine\n")])
    assert [l["outcome"] for l in live] == ["ok", "parked"]
    assert shape(scored) == shape(live)


NO_KEY = (1, b"", b"invalid api key")
DOWN = (1, b"", b"connection reset")


@pytest.mark.parametrize("name, flow, tail, answers", [
    ("fails", ["planner", "worker"], "", [answer(
        "HANDOFF\nDID:\n- the plan\nEND HANDOFF\n"), NO_KEY]),
    ("leadfails", ["lead", "worker"], "lead: lead\n",
     [answer("the plan\n"), answer("NEEDS: which db?\n"), NO_KEY]),
    ("leadwaits", ["lead", "worker"], "lead: lead\n",
     [answer("the plan\n"), answer("NEEDS: which db?\n"),
      refused_by_the_limit()])])
def test_an_eval_whose_provider_fails_keeps_what_the_run_paid_for(
        tmp_path, monkeypatch, fake_cli, name, flow, tail, answers):
    a_flow(tmp_path, monkeypatch, name, flow, tail=tail + CLAUDE)
    fake_cli(*answers)
    assert engine.main() == 2
    fake_cli(*answers)
    trail = tmp_path / "trail"
    trail.mkdir()
    _, budget, stopped = engine.run_once(name, trail=trail)
    live, scored = steps_of(the_folder()), steps.read(trail)
    assert shape(scored) == shape(live)
    for key in ("cause", "handoff"):
        assert scored[-1][key] == live[-1][key]
    assert budget.calls
    assert " at worker.md: " in stopped


def an_eval(tmp_path, monkeypatch, more=(), tail="", case_too=""):
    """-> the folder of the one case of a flow of two steps."""
    a_flow(tmp_path, monkeypatch, "dead", ["planner", "worker"],
           tail=tail + CLAUDE)
    no_waiting(monkeypatch)
    case = tmp_path / "evals" / "dead" / "cases" / "one"
    (case / "inbox").mkdir(parents=True)
    (case / "case.yaml").write_text("inbox: inbox\n" + CLAUDE + case_too,
                                    encoding="utf-8")
    if "--record" in more:
        (case / recording.FILE).write_text("{}", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["evals", "dead"] + list(more))
    return case


@pytest.mark.parametrize("more", [[], ["--record"], ["--accept"]])
@pytest.mark.parametrize("failed, why", [
    (NO_KEY, "failed at worker.md: Fatal: invalid api key"),
    (refused_by_the_limit(), "provider outage at worker.md: "),
    (DOWN, "nothing came out of worker.md")])
def test_an_eval_whose_provider_fails_keeps_no_score_and_no_recording(
        tmp_path, monkeypatch, fake_cli, capsys, more, failed, why):
    case = an_eval(tmp_path, monkeypatch, more)
    fake_cli(answer("the plan\n"), failed)
    assert evals_main.main() == 1
    said = capsys.readouterr().out
    assert why in said
    assert "one: the provider failed" in said
    assert not (tmp_path / "evals" / ".last.json").exists()
    if "--record" in more:
        assert (case / recording.FILE).read_text(encoding="utf-8") == "{}"


@pytest.mark.parametrize("failed", [NO_KEY, refused_by_the_limit(), DOWN])
def test_a_provider_that_fails_in_the_retro_writes_over_no_recording(
        tmp_path, monkeypatch, fake_cli, capsys, failed):
    """a run goes on past a retro that failed, so nothing it stopped on says
    that a call was never answered."""
    case = an_eval(tmp_path, monkeypatch, ["--record"], tail="retro: true\n")
    fake_cli(answer("the plan\n"), answer("done\n"), failed)
    assert evals_main.main() == 1
    said = capsys.readouterr().out
    assert "one: the provider failed at retro.md" in said
    assert (case / recording.FILE).read_text(encoding="utf-8") == "{}"
    assert not (tmp_path / "evals" / ".last.json").exists()


def test_a_go_that_failed_before_the_one_that_answered_is_still_recorded(
        tmp_path, monkeypatch, fake_cli):
    case = an_eval(tmp_path, monkeypatch, ["--record"])
    fake_cli(answer("the plan\n"), DOWN, answer("done\n"))
    assert evals_main.main() == 0
    kept = (case / recording.FILE).read_text(encoding="utf-8")
    assert "connection reset" in kept and "done" in kept


def test_a_case_that_expects_a_step_with_no_answer_is_scored_on_one(
        tmp_path, monkeypatch, fake_cli):
    from agentweft.runner import stops

    an_eval(tmp_path, monkeypatch, case_too="expect:\n  outcome: \""
            + stops.outcome(stops.NO_ANSWER) + "\"\n")
    fake_cli(answer("the plan\n"), answer(""))
    assert evals_main.main() == 0
    assert (tmp_path / "evals" / ".last.json").exists()
