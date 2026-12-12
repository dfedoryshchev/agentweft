"""a result as the claude-code adapter renders it: an end comes with `show`,
built by a program, which the session prints as it is: `said`, then the
head in a fence one backtick longer than the longest run of them in it, then
the handoff's path. the head is in what the model reads once. a policed
run's words stay marked as data for the model, and what the operator reads
holds no tag a markdown view would turn into "&gt;". a cancelled run's one
line says cancelled."""
import json

import pytest

from agentweft.clients.claude_code import ClaudeCode
from agentweft.clients.plain import Plain
from agentweft.guardrails import police
from agentweft.mcp import server
from agentweft.runner import taskstate

WORDS = server.words
HEAD = ("# f f-1: done\nworker.md -> patcher.md\n```\nprint(1)\n```\n"
        "the gates: 3 passed")


@pytest.fixture(autouse=True)
def no_file(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "operator_mcp", lambda: {})
    monkeypatch.setattr("agentweft.runner.state.RUNS", tmp_path / "runs")
    monkeypatch.setattr(server, "policed", lambda found: False)
    monkeypatch.setattr(server, "words", lambda found, client=None:
                        "run f-1 completed: done")


def ended(head=HEAD, status=taskstate.COMPLETED, **more):
    found = {"run": "f-1", "leg": "f-1", "flow": "f", "status": status,
             "reason": None, "exit": 0, "outcome": "done", "head": head,
             "handoff": {"md": "runs/f-1/handoff.md", "json": None},
             "questions": [], "decided_for_you": [], "cost": None}
    found.update(more)
    return found


def test_the_end_s_show_fences_the_head_one_backtick_past_its_longest_run():
    got = server.called(ended(), client=ClaudeCode())["structuredContent"]
    show = got["show"]
    assert show.split("\n")[0] == "run f-1 completed: done"
    assert "````\n" + HEAD + "\n````" in show
    assert show.endswith("handoff: runs/f-1/handoff.md")


def test_the_head_is_in_what_the_model_reads_once():
    got = server.called(ended(), client=ClaudeCode())
    text = json.dumps(got["structuredContent"])
    assert text.count(json.dumps("worker.md -> patcher.md")[1:-1]) == 1
    assert "head" not in got["structuredContent"]


def test_a_policed_end_is_marked_for_the_model_and_plain_for_the_operator(
        monkeypatch):
    monkeypatch.setattr(server, "policed", lambda found: True)
    show = server.called(ended(), client=ClaudeCode())[
        "structuredContent"]["show"]
    assert show.startswith(police.UNTRUSTED)
    assert "<untrusted-data-" not in show and "&gt;" not in show
    assert "worker.md -> patcher.md" in show
    fence = "````"
    assert show.index(fence) < show.index("run f-1 completed") < \
        show.rindex(fence)
    plain = server.called(ended(), client=Plain())["structuredContent"]
    assert "<untrusted-data-" in plain["head"]


def test_a_head_past_the_most_a_result_carries_is_still_cut():
    long = "x" * (server.MOST + 50)
    show = server.called(ended(head=long), client=ClaudeCode())[
        "structuredContent"]["show"]
    assert "[cut: the rest is in the handoff file]" in show
    assert long not in show


def test_a_cancelled_run_s_line_says_cancelled_not_interrupted():
    found = ended(head="# f f-1: cancelled at worker.md by relayed:x\nx",
                  status=taskstate.CANCELLED, reason=taskstate.INTERRUPTED,
                  outcome="stopped: interrupted")
    line = server.called(found)["content"][0]["text"]
    assert line == "run f-1 cancelled at worker.md by relayed:x", line
    from agentweft.runner import said

    assert said.ended_line("f-1", taskstate.CANCELLED,
                           taskstate.INTERRUPTED, "stopped: interrupted") \
        == "run f-1 cancelled"


def test_a_claude_code_working_result_is_one_line_and_nothing_else():
    found = ended(status=taskstate.WORKING, head=None)
    got = server.called(found, client=ClaudeCode())
    assert "structuredContent" not in got, got
    [block] = got["content"]
    assert "\n" not in block["text"]
    assert server.called(found, client=Plain())["structuredContent"]


def test_a_claude_code_end_carries_only_what_the_session_prints():
    got = server.called(ended(), client=ClaudeCode())["structuredContent"]
    assert set(got) == {"run", "status", "show"}


def test_a_claude_code_question_carries_the_picker_and_its_id_alone():
    from agentweft.runner import question, stops

    q = question.of_stop({"cause": stops.PARKED, "step": "b.md"}, "f-2",
                         role="b", leads=True, question="NEEDS: which one?")
    found = {"run": "f-1", "leg": "f-2", "status": "input_required",
             "questions": [q], "flow": "f"}
    got = server.called(found, client=ClaudeCode())["structuredContent"]
    assert set(got) == {"run", "status", "question", "ask"}
    assert got["question"] == q["id"]


def asked_record(monkeypatch, q):
    from agentweft.runner import door, events

    monkeypatch.setattr(door, "of_events", lambda run, since=0: [
        {"seq": 1, "type": events.QUESTION_ASKED, "data": {"question": q}}])
    monkeypatch.setattr(server, "words", WORDS)


def test_said_names_only_the_ways_the_client_has_to_answer(monkeypatch):
    from agentweft.runner import question, stops

    q = question.of_stop({"cause": stops.PARKED, "step": "b.md"}, "f-2",
                         role="b", leads=True, question="NEEDS: which one?")
    asked_record(monkeypatch, q)
    found = {"run": "f-1", "leg": "f-2", "status": "input_required",
             "questions": [q], "flow": "f"}
    mine = server.result_of(found, ClaudeCode())["said"]
    assert "answer through the session, or with agentweft answer f-1" in mine
    assert "dialog" not in mine
    plain = server.result_of(found, Plain())["said"]
    assert "answer in the dialog, through the session, or with agentweft" \
        " answer f-1" in plain


def test_a_question_without_the_picker_comes_with_show_too(monkeypatch):
    from agentweft.runner import question, stops

    q = question.of_stop({"cause": stops.PARKED, "step": "b.md"}, "f-2",
                         role="b", leads=True,
                         question="NEEDS: which one?\n```\nx\n```")
    q["options"] = [dict(q["options"][0], id="o%d" % i, label="pick %d" % i)
                    for i in range(5)]
    asked_record(monkeypatch, q)
    found = {"run": "f-1", "leg": "f-2", "status": "input_required",
             "questions": [q], "flow": "f"}
    got = server.called(found, client=ClaudeCode())["structuredContent"]
    assert "ask" not in got
    said = server.result_of(found, ClaudeCode())["said"]
    assert got["show"] == "````\n" + said + "\n````"
    monkeypatch.setattr(server, "policed", lambda found: True)
    got = server.called(found, client=ClaudeCode())["structuredContent"]
    assert got["show"].startswith(police.UNTRUSTED)
    assert "<untrusted-data-" not in got["show"]


def test_no_client_is_told_of_a_screen_it_does_not_have():
    from agentweft.runner import question, stops

    q = question.of_stop({"cause": stops.PARKED, "step": "b.md"}, "f-2",
                         role="b", leads=True, question="NEEDS: which one?")
    for client in (Plain(), ClaudeCode()):
        message = server.asking(q, client=client)["params"]["message"]
        assert "/tasks" not in message
        assert "answer it later with agentweft answer" in message


def test_a_policed_question_s_show_carries_no_tag(monkeypatch):
    from agentweft.runner import question, stops

    q = question.of_stop({"cause": stops.PARKED, "step": "b.md"}, "f-2",
                         role="b", leads=True,
                         question="NEEDS: a.md -> b.md, or not?")
    monkeypatch.setattr(server, "policed", lambda found: True)
    found = {"run": "f-1", "leg": "f-2", "status": "input_required",
             "questions": [q], "flow": "f"}
    ask = server.called(found, client=ClaudeCode())["structuredContent"]["ask"]
    assert ask["show"].startswith(police.UNTRUSTED)
    assert "<untrusted-data-" not in ask["show"]
    assert "a.md -> b.md, or not?" in ask["show"]
