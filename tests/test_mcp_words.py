"""what the server says to a person, on the words of the 12-05 window: the
dialog asking the fix run's question says what it cites, asks only for the
words when an answer is the one choice, says Decline leaves the run parked
and how to answer later, and why a flow with no lead offers no "you
decide"; a cancel or a wait given a client's own task id says it is not a
run id and names the runs in progress."""
import re
import sys

sys.path.insert(0, ".")
import front1205
from agentweft.mcp import server
from agentweft.runner import door, events, manifest, prompts, question, state


def asked(tmp_path):
    at = front1205.load(tmp_path)
    [q] = [e["data"]["question"]
           for e in events.of_run(front1205.FIX, runs=at.runs)
           if e["type"] == events.QUESTION_ASKED]
    return q


def test_the_dialog_says_the_question_cites_nothing(tmp_path):
    message = server.asking(asked(tmp_path))["params"]["message"]
    assert "cites nothing" in message


def test_a_lone_answer_asks_for_the_words_alone(tmp_path):
    q = asked(tmp_path)
    schema = server.asking(q)["params"]["requestedSchema"]
    assert schema["required"] == ["text"]
    assert "option" not in schema["properties"]
    assert question.from_form(q, {"text": "keep it"}) == ("answer", "keep it")


def test_the_dialog_says_decline_leaves_the_run_parked(tmp_path):
    q = asked(tmp_path)
    message = server.asking(q)["params"]["message"]
    assert "Decline" in message and "parked" in message
    assert "/tasks" not in message
    assert "agentweft answer " + q["id"] in message


def test_a_flow_with_no_lead_says_why_there_is_no_you_decide(tmp_path):
    q = asked(tmp_path)
    assert "leads" not in q
    assert "named no lead, or could not be read" in server.asking(q)[
        "params"]["message"]
    said = server.asking(dict(q, leads=False))["params"]["message"]
    assert "this flow names no lead" in said
    led = question.shaped(q["id"], question.NEEDS, "patcher", "patcher.md",
                          q["text"] + "\nCITES: calc.py:2 \"result = xs[0]\"",
                          [question.ANSWER, question.YOU_DECIDE], None)
    said = server.asking(led)
    assert "no lead" not in said["params"]["message"]
    assert "cites nothing" not in said["params"]["message"]
    assert said["params"]["requestedSchema"]["required"] == []
    assert set(said["params"]["requestedSchema"]["properties"]) == {
        "option", "text"}


def test_a_flow_that_will_not_load_is_not_said_to_name_no_lead(
        tmp_path, monkeypatch):
    at = front1205.load(tmp_path)
    monkeypatch.setattr(state, "RUNS", at.runs)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "gone")])
    record = manifest.load(at.run(front1205.FIX))
    q = question.of_record(record)
    message = server.asking(q)["params"]["message"]
    assert "names no lead" not in message
    assert "could not be read" in message


def test_the_answer_later_line_suggests_no_option(tmp_path):
    q = question.shaped("r-1", question.CONFLICT, "planner", "planner.md",
                        "NEEDS: which one holds?" + chr(10) + "RECOMMEND: you"
                        " decide", [question.OVERRIDE, question.REQUEST,
                                    question.YOU_DECIDE], question.YOU_DECIDE)
    message = server.asking(q)["params"]["message"]
    assert "--option you-decide" not in message
    assert "--option <one of: you-decide, override, request>" in message
    assert "--option answer" in server.asking(asked(tmp_path))["params"][
        "message"]


def test_a_line_named_in_the_words_is_not_cites_nothing(tmp_path):
    q = dict(asked(tmp_path))
    q["text"] = q["text"] + chr(10) + "calc.py:2 returns xs[0]"
    message = server.asking(q)["params"]["message"]
    assert "cites nothing" not in message
    assert "no CITES line" in message


def client_task_id(tmp_path):
    at = front1205.load(tmp_path)
    [u] = [u for u in front1205.lines(at.window / "utterances.jsonl")
           if "<status>cancelled</status>" in u["prompt"]]
    return at, re.search(r"<task-id>(\w+)</task-id>", u["prompt"]).group(1)


def test_a_clients_task_id_is_said_to_be_no_run_id(tmp_path, monkeypatch):
    at, task_id = client_task_id(tmp_path)
    monkeypatch.setattr(state, "RUNS", at.runs)
    monkeypatch.setattr(server, "roots", lambda: [at.place.resolve()])
    monkeypatch.setattr(door, "working",
                        lambda: {at.place.resolve(): front1205.FIX})
    for tool in (server.run_cancel, server.run_wait):
        out = tool({"run": task_id}, {}, False)
        text = out["content"][0]["text"]
        assert out["isError"]
        assert task_id in text and "not the run id" in text, text
        assert front1205.FIX in text, text


def test_with_nothing_in_progress_it_says_so(tmp_path, monkeypatch):
    at, task_id = client_task_id(tmp_path)
    monkeypatch.setattr(state, "RUNS", at.runs)
    monkeypatch.setattr(server, "roots", lambda: [at.place.resolve()])
    monkeypatch.setattr(door, "working", lambda: {})
    text = server.run_cancel({"run": task_id}, {}, False)["content"][0]["text"]
    assert "no run is in progress" in text, text
