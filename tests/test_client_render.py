"""a result as the claude-code adapter renders it: one short line in the
tool's box, the data the session acts on below two blank lines (Claude Code
folds a text result to its first three lines, and shows a structured half
as JSON). an end's `show` is the operator's view: the outcome line, what
waits on him, what he must know, read from the head's own sections, and the
handoff's path; the head itself is in no result. a policed run's words stay
marked as data, and what the operator reads holds no tag a markdown view
would turn into "&gt;". a cancelled run's one line says cancelled."""
import json

import pytest

from agentweft.clients.claude_code import ClaudeCode
from agentweft.clients.plain import Plain
from agentweft.guardrails import police
from agentweft.mcp import server
from agentweft.runner import front, taskstate

WORDS = server.words
HEAD = ("# f f-1: done\nworker.md -> patcher.md\n```\nprint(1)\n```\n"
        "the gates: 3 passed")
SECTIONED = "\n".join([
    "# f f-1: done in part", "suite: 3 passed", "",
    front.LEFT, "- the second total is not done", "",
    "## the one decision",
    front.ANSWERED + "which colour?", "  the answer: blue (on record)",
    "- may spec.md:3 change?", "  raised by worker; cites spec.md:3",
    "  recommendation: yes", "",
    "## why", "- the spec says so", "",
    "## not done", "not verified:", "- the cache path",
    "doubts, left as they are:", "- the empty list may not total 0 (worker)",
    front.BESIDE_LEFT, "- a.py:9 divides by zero (patcher)", "",
    "## assumed - tell me if wrong", "- worker: ints only"])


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


def seen(got):
    return server.unfolded(got)


def test_a_claude_code_result_is_one_line_above_its_fold():
    for found in (ended(), ended(status=taskstate.WORKING, head=None)):
        got = server.called(found, client=ClaudeCode())
        assert "structuredContent" not in got, got
        [block] = got["content"]
        lines = block["text"].split("\n")
        assert lines[0] and len(lines[0]) < 200
        assert lines[1:3] in ([], ["", ""]), lines[:4]
    assert seen(server.called(ended(), client=ClaudeCode()))["status"] == \
        "completed"
    assert "structuredContent" in server.called(ended(), client=Plain())


def test_an_end_shows_the_outcome_what_waits_what_to_know_and_the_path():
    show = seen(server.called(ended(head=SECTIONED), client=ClaudeCode()))[
        "show"]
    assert show.split("\n") == [
        "run f-1 completed: done", "",
        "waits on you:",
        "- may spec.md:3 change?", "  raised by worker; cites spec.md:3",
        "  recommendation: yes", "",
        "to know:",
        "- the second total is not done",
        "- the empty list may not total 0 (worker)",
        "- a.py:9 divides by zero (patcher)", "",
        "handoff: runs/f-1/handoff.md"]


def test_an_end_with_nothing_waiting_is_its_line_and_the_path():
    head = "# f f-1: done\n\n## the one decision\n" + front.NOTHING_WAITS
    show = seen(server.called(ended(head=head), client=ClaudeCode()))["show"]
    assert show == "run f-1 completed: done\n\nhandoff: runs/f-1/handoff.md"


def test_no_head_in_any_claude_code_result():
    for head in (HEAD, SECTIONED):
        got = json.dumps(server.called(ended(head=head), client=ClaudeCode()))
        assert "worker.md -> patcher.md" not in got
        assert "ints only" not in got and "the spec says so" not in got
        assert "# f f-1" not in got


def test_notes_past_the_most_are_counted():
    head = "\n".join(["# f f-1: done", front.LEFT]
                     + ["- item %d" % i for i in range(8)])
    show = seen(server.called(ended(head=head), client=ClaudeCode()))["show"]
    assert "- item 4" in show and "- item 5" not in show
    assert "- and 3 more in the handoff" in show


def test_the_view_reads_the_head_by_the_words_that_write_it(monkeypatch):
    from agentweft.runner import leftred, summary

    renamed = {(front, "OPEN"): ("## decide", "## open"),
               (summary, "NEEDS"): "## needs you",
               (front, "DOUBTS_LEFT"): "unsure:",
               (leftred, "LEFT_RED"): "still red"}
    for (module, name), value in renamed.items():
        monkeypatch.setattr(module, name, value, raising=False)
    head = "\n".join([
        "# f f-1: done", "", "## decide", "- may spec.md:3 change?",
        "  recommendation: yes", "", "## open", "unsure:",
        "- the empty list (worker)", "", "## needs you",
        "still red (run once after the stop):", "- t.py::a: changed"])
    show = seen(server.called(ended(head=head), client=ClaudeCode()))["show"]
    assert show.split("\n")[1:-1] == [
        "", "waits on you:", "- may spec.md:3 change?",
        "  recommendation: yes", "", "to know:", "- the empty list (worker)",
        "- t.py::a: changed", ""]


def test_a_count_of_more_points_at_the_handoff_not_the_record_below():
    head = "\n".join(["# f f-1: done", "", "## not done",
                      "doubts, left as they are:", "- a doubt (worker)",
                      "- (+4 " + front.MORE + ")"])
    show = seen(server.called(ended(head=head), client=ClaudeCode()))["show"]
    assert front.MORE not in show and "below" not in show
    assert "- and 4 more in the handoff" in show.split("\n")


def test_a_policed_end_is_marked_for_the_model_and_plain_for_the_operator(
        monkeypatch):
    monkeypatch.setattr(server, "policed", lambda found: True)
    show = seen(server.called(ended(head=SECTIONED), client=ClaudeCode()))[
        "show"]
    assert show.startswith(police.UNTRUSTED)
    assert "<untrusted-data-" not in show and "&gt;" not in show
    assert "may spec.md:3 change?" in show
    fence = "```"
    assert show.index(fence) < show.index("run f-1 completed") < \
        show.rindex(fence)
    plain = server.called(ended(), client=Plain())["structuredContent"]
    assert "<untrusted-data-" in plain["head"]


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
    got = seen(server.called(ended(), client=ClaudeCode()))
    assert set(got) == {"run", "status", "show"}


def test_a_claude_code_question_carries_the_picker_and_its_id_alone():
    from agentweft.runner import question, stops

    q = question.of_stop({"cause": stops.PARKED, "step": "b.md"}, "f-2",
                         role="b", leads=True, question="NEEDS: which one?")
    found = {"run": "f-1", "leg": "f-2", "status": "input_required",
             "questions": [q], "flow": "f"}
    got = seen(server.called(found, client=ClaudeCode()))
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
    got = seen(server.called(found, client=ClaudeCode()))
    assert "ask" not in got
    said = server.result_of(found, ClaudeCode())["said"]
    assert got["show"] == "````\n" + said + "\n````"
    monkeypatch.setattr(server, "policed", lambda found: True)
    got = seen(server.called(found, client=ClaudeCode()))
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


def test_a_policed_question_s_picker_is_marked_and_nothing_beside_it(
        monkeypatch):
    from agentweft.runner import question, stops

    q = question.of_stop({"cause": stops.PARKED, "step": "b.md"}, "f-2",
                         role="b", leads=True,
                         question="NEEDS: a.md -> b.md, or not?")
    monkeypatch.setattr(server, "policed", lambda found: True)
    found = {"run": "f-1", "leg": "f-2", "status": "input_required",
             "questions": [q], "flow": "f"}
    ask = seen(server.called(found, client=ClaudeCode()))["ask"]
    [(key, asked)] = ask.items()
    assert "<untrusted-data-" in asked["question"]
    assert "a.md -> b.md, or not?" in asked["question"]
