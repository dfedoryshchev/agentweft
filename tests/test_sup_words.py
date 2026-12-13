"""the supervisor hands the operator the run's own words: every result that
carries a question or an end carries `said`, read off the run's record, and
the task's status line says where a run is (its step, its state, its spend)
from the record, a cost written as text included. each is read off the
operator's recorded window of 2026-12-05 (`front1205`)."""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
import front1205
from agentweft.mcp import server
from agentweft.runner import door, events, prompts, said, state
from test_mcp_front import home  # noqa: F401

REPO = Path(__file__).resolve().parent.parent
QUESTION_SEQ = 12
END_SEQ = 26


@pytest.fixture
def at(tmp_path, monkeypatch):
    got = front1205.load(tmp_path)
    monkeypatch.setattr(state, "RUNS", got.runs)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(REPO / "flows")])
    return got


def the_result(at):
    """the result object Claude Code was handed at 13:23:26 (u-0007)."""
    said_ = dict((u["id"], u["prompt"]) for u in
                 front1205.lines(at.window / "utterances.jsonl"))
    return json.loads(re.search(r"<result>\n(.*)\n</result>",
                                said_["u-0007"], re.S).group(1))


def test_an_end_carries_the_runs_own_words(at):
    found = door.status(front1205.FIX)
    assert found["status"] == "completed"
    got = server.view(found)
    assert got["said"] == said.words_of(front1205.FIX, END_SEQ)
    assert got["said"].startswith("run " + front1205.FIX + " completed")


def test_a_question_carries_the_runs_own_words(at):
    [asked] = [e for e in events.of_run(front1205.FIX)
               if e["seq"] == QUESTION_SEQ]
    found = dict(door.status(front1205.FIX), status="input_required",
                 questions=[asked["data"]["question"]])
    got = server.view(found)
    assert got["said"] == said.words_of(front1205.FIX, QUESTION_SEQ)
    assert "NEEDS: what `total` should return" in got["said"]


def test_a_run_still_working_carries_no_words_of_its_own(at):
    found = dict(door.status(front1205.FIX), status="working", questions=[])
    assert server.view(found)["said"] is None


@pytest.mark.parametrize("status", ["working", "completed"])
def test_the_status_message_reads_a_cost_written_as_text(at, status):
    found = dict(the_result(at), status=status)
    assert isinstance(found["cost"]["usd"], str)
    message = server.task_of(found)["statusMessage"]
    assert message == said.status_line(front1205.FIX, found)
    assert "$0.47" in message and "unreadable" not in message
    assert " " + status in message


def test_the_status_line_names_the_step_the_run_is_at(at):
    line = said.status_line(front1205.FIX)
    newest = [e for e in events.of_run(front1205.FIX) if e.get("step")][-1]
    assert "at " + newest["step"] in line


def test_a_stop_asked_for_still_says_so(at):
    found = dict(the_result(at), status="working",
                 stopping={"by": "x", "at": 10 ** 12})
    assert server.task_of(found)["statusMessage"] == server.ASKED_TO_STOP


def test_the_words_of_a_policed_run_are_marked_as_data(at, monkeypatch):
    monkeypatch.setattr(server, "policed", lambda found: True)
    got = server.view(door.status(front1205.FIX))
    assert got["said"] != said.words_of(front1205.FIX, END_SEQ)
    assert said.words_of(front1205.FIX, END_SEQ) in got["said"]


def test_over_stdio_the_question_and_the_end_come_in_the_runs_words(home):
    tmp_path, said_, open_ = home
    c = open_(tasks=False, elicit=False)
    got = c.call("run_start", flow="f", task="paint it",
                 place=str(tmp_path / "place"))
    data = got["structuredContent"]
    assert data["status"] == "input_required"
    assert data["said"].startswith("b asks, at b.md (run " + data["run"])
    assert "which colour?" in data["said"]
    said_.write_text("done b\n", encoding="utf-8")
    q = data["questions"][0]
    c.call("run_answer", run=data["run"], question=q["id"], option="answer",
           text="blue")
    done = c.call("run_wait", run=data["run"])["structuredContent"]
    assert done["status"] == "completed"
    assert done["said"].startswith("run " + data["run"] + " completed")
    assert "written by the session's model (test-client)" in done["said"]


def test_the_skill_hands_on_the_run_s_words_as_they_are():
    text = " ".join((REPO / "agentweft" / "integrations" / "claude-code"
                     / "skills" / "agentweft" / "SKILL.md").read_text(
        encoding="utf-8").split())
    assert text.count("print `show` as it is") == 1
    assert text.count("print `show` once, as it is") == 1
    assert "ask.show" not in text
    assert "Print nothing beside the picker" in text
