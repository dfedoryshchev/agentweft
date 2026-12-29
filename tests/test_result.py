"""the result object and handoff.json are read off a run's folders: the state,
the open question, what the operator did not decide in person, and the cost
said with its kind."""
import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import events, report, result
from test_golden import CASES, replay


def answered(by, answer="blue"):
    return {"type": events.QUESTION_ANSWERED,
            "data": {"question": "q-1", "answer": answer, "by": by}}


def test_the_lead_s_answer_and_a_hooked_one_are_decided_for_the_operator():
    answers = [answered("lead", "you decide"), answered("relayed:codex"),
               answered("operator:cli"), answered("operator:dialog"),
               answered("operator:typed"), answered("operator:dialog-hooked")]
    said = result.decided_for_you(answers)
    assert [d["by"] for d in said] == ["lead", "operator:dialog-hooked"]
    assert "you decide" in said[0]["said"]
    assert "no person" in said[1]["said"]
    assert all(d["reverse"] for d in said)
    assert [d["said"] for d in result.relayed(answers)] == [
        "the operator's answer, relayed by codex"]


@pytest.mark.parametrize("spend, kind, usd", [
    ({}, "nothing spent", None),
    ({"calls": 2, "priced_calls": 2, "usd": "0.40"}, "priced", "0.40"),
    ({"calls": 2, "priced_calls": 1, "unpriced": 1, "usd": "0.20"},
     "partly priced", "0.20"),
    ({"calls": 2, "unpriced": 2, "usd": "0"}, "unpriced", None)])
def test_the_cost_says_what_its_dollars_are(spend, kind, usd):
    assert result.cost_of(spend) == {"usd": usd, "kind": kind}


def a_replay(tmp_path, monkeypatch, capsys, path, by=None):
    monkeypatch.setenv(events.ON, "1")
    if by:
        monkeypatch.setenv(events.ANSWER_BY, by)
    events._KNOWN.clear()
    replay("fix-with-test", CASES[("fix-with-test", path)], tmp_path,
           monkeypatch, capsys)
    first = sorted(p for p in (tmp_path / "runs").iterdir() if p.is_dir())[0]
    return first.name


def test_a_parked_run_s_result_carries_its_question(tmp_path, monkeypatch,
                                                    capsys):
    run = a_replay(tmp_path, monkeypatch, capsys, "conflict")
    found = result.of_run(run)
    assert (found["status"], found["exit"]) == ("input_required", 5)
    [q] = found["questions"]
    assert q["kind"] == "conflict" and q["id"] == found["leg"]
    assert found["decided_for_you"] == []
    assert result.of_run("no-such-run") is None


@pytest.mark.parametrize("by, listed", [("relayed:codex", True),
                                        ("operator:cli", False)])
def test_a_relayed_answer_is_on_the_result_and_a_typed_one_is_not(
        tmp_path, monkeypatch, capsys, by, listed):
    run = a_replay(tmp_path, monkeypatch, capsys, "ruling-resume", by=by)
    found = result.of_run(run)
    assert found["run"] == run and found["leg"] != run
    assert bool(found["relayed"]) == listed
    assert found["decided_for_you"] == []


def test_run_ended_names_handoff_json_as_the_result_does(tmp_path,
                                                         monkeypatch, capsys):
    run = a_replay(tmp_path, monkeypatch, capsys, "pass")
    [ended] = [e for e in events.read(tmp_path / "runs" / run)
               if e["type"] == events.RUN_ENDED]
    found = result.of_run(run)
    assert found["status"] == "completed"
    assert ended["data"]["handoff"]["json"] == found["handoff"]["json"]
    assert ended["data"]["handoff"]["md"] == "handoff.md"


def test_handoff_json_holds_the_gates_with_their_commands(tmp_path,
                                                          monkeypatch,
                                                          capsys):
    run = a_replay(tmp_path, monkeypatch, capsys, "pass")
    path, found = report.write(run)
    assert path.name == "handoff.json" and path.parent.name == run
    assert (found["v"], found["status"], found["run"]) == (1, "completed",
                                                           run)
    assert found["gates"] and all(
        set(g) == {"step", "gate", "ok", "command", "detail", "skipped"}
        for g in found["gates"])
    assert any(g["command"] for g in found["gates"])
    assert found["passes"] and all(p["leg"] == 1 for p in found["passes"])
    assert found["files"]["changed"] == sorted(found["files"]["changed"])
    assert report.write("no-such-run") == (None, None)


def test_a_report_reads_the_flow_where_the_run_read_it(tmp_path, monkeypatch,
                                                       capsys):
    from agentweft.runner import prompts

    run = a_replay(tmp_path, monkeypatch, capsys, "pass")
    # asked for from another folder, whose own `flows` holds no such flow
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "elsewhere")])
    path, found = report.write(run)
    assert "unread" not in found, found["unread"]
    assert found["passes"]


def test_a_report_is_printed_though_its_file_cannot_be_written(
        tmp_path, monkeypatch, capsys):
    from agentweft.runner import cli

    run = a_replay(tmp_path, monkeypatch, capsys, "pass")
    path = tmp_path / "runs" / run / report.FILE
    if path.is_file():
        path.unlink()
    # nothing can be written over a folder, whoever asks
    path.mkdir()
    monkeypatch.setattr(sys, "argv", ["agentweft", "report", run, "--json"])
    capsys.readouterr()
    assert cli.entrypoint() == 0
    said = capsys.readouterr()
    assert json.loads(said.out)["run"] == run
    assert report.FILE in said.err
