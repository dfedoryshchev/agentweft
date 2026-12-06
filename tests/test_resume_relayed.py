"""an answer through the flow's own carry-on form, `agentweft <flow> --resume
<run> --answer ...`, is an answer like `agentweft answer`: the guard refuses
it from a session's shell, relayed or not (only `agentweft answer <run>
--option <id> --relayed <client>` passes there), `--relayed <client>` records
it as relayed and
is refused where the folder's own settings carry a hook, and a person's own
terminal stays `operator:cli`."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.mcp import guard, hooked
from agentweft.runner import door, events, question
from test_budget_pause import a_flow
from test_door import NL, a_place, asks_then_answers, fake, legs  # noqa: F401

pytestmark = pytest.mark.usefixtures("operator_home_for_legs")


@pytest.mark.parametrize("command, answers", [
    ('agentweft fix --resume r-1 --answer "a: x"', True),
    ("agentweft fix --resume r-1 --answer-file a.txt", True),
    ('python run.py fix --resume r-1 --answer "a: x"', True),
    ('agentweft fix --resume r-1 --answer "a: x" --relayed claude-code', True),
    ("agentweft fix --resume r-1 --answer x --relayed", True),
    ("agentweft fix --resume r-1", False),
    ('agentweft fix --resume r-1 --k --answer "a: x"', True),
    ("agentweft fix --resume r-1 --since --answer-file a.txt", True),
    ('agentweft fix --resume r-1 --option --answer "a: x"', True),
    ('agentweft fix --task "--answer"', True),
    ("agentweft answer r-1 --option answer --relayed claude-code", False)])
def test_the_guard_reads_a_carry_on_answer_as_an_answer(command, answers):
    assert guard.names_an_answer(command) is answers


def waiting(legs, monkeypatch):
    said = asks_then_answers(legs, monkeypatch)
    place = a_place(legs)
    got = door.start("f", place=place)
    said.write_text("done b" + NL, encoding="utf-8")
    found = door.status(got["run"])
    assert found["status"] == "input_required"
    return got["run"], found, place


def carried(run, found, *extra):
    more = question.resume_args(found["questions"][0], "answer", "blue")
    return door.next_leg(run, found, list(more) + list(extra),
                         {events.ANSWER_BY: "operator:cli"}, False)


def answered_by(run):
    return [e["data"]["by"] for e in door.of_events(run)
            if e["type"] == events.QUESTION_ANSWERED]


def out_of(got):
    return Path(str(door.kept(got["leg"])) + ".out").read_text(
        encoding="utf-8")


def test_a_relayed_carry_on_answer_is_recorded_as_relayed(legs, monkeypatch):
    run, found, _ = waiting(legs, monkeypatch)
    got = carried(run, found, "--relayed", "claude-code")
    assert got["exit"] == 0, out_of(got)
    assert door.status(run)["status"] == "completed"
    assert answered_by(run) == ["relayed:claude-code"]
    assert door.status(run)["decided_for_you"][0]["by"] == \
        "relayed:claude-code"


def test_what_a_relayed_leg_runs_does_not_inherit_the_relayed_mark(
        legs, monkeypatch):
    seen = legs / "seen.txt"
    said = legs / "b-says.txt"
    said.write_text("NEEDS: which colour?" + NL, encoding="utf-8")
    probe = ("import os; open(" + json.dumps(str(seen).replace("\\", "/"))
             .replace('"', "'") + ", 'w').write(os.environ.get("
             + repr(events.ANSWER_BY) + ", 'none'))")
    a_flow(legs, monkeypatch, "f", [("a", []), ("b", [
        "gates:", "  - gate: command",
        "    command: [" + json.dumps(sys.executable).replace("\\\\", "/")
        + ", -c, " + json.dumps(probe) + "]"])],
        tail=fake({"a.md": ["done a"]}, file=said))
    got = door.start("f", place=a_place(legs))
    said.write_text("done b" + NL, encoding="utf-8")
    run, found = got["run"], door.status(got["run"])
    assert carried(run, found, "--relayed", "claude-code")["exit"] == 0
    assert answered_by(run) == ["relayed:claude-code"]
    assert seen.read_text(encoding="utf-8") == "operator:cli"


def test_a_terminal_carry_on_answer_stays_the_operators(legs, monkeypatch):
    run, found, _ = waiting(legs, monkeypatch)
    assert carried(run, found)["exit"] == 0
    assert answered_by(run) == ["operator:cli"]


def test_a_relayed_carry_on_answer_is_refused_where_the_folder_holds_a_hook(
        legs, monkeypatch):
    run, found, place = waiting(legs, monkeypatch)
    own = place / ".claude" / "settings.json"
    own.parent.mkdir()
    own.write_text(json.dumps({"hooks": {"Elicitation": [{"hooks": []}]}}),
                   encoding="utf-8")
    got = carried(run, found, "--relayed", "claude-code")
    assert got["exit"] not in (0, None)
    assert hooked.FOLDER_HOOK in out_of(got)
    assert door.status(run)["status"] == "input_required"
    assert answered_by(run) == []


@pytest.mark.parametrize("extra, said", [
    (["--relayed", "--x"], "--relayed names the program"),
    (["--relayed", "!!!"], "--relayed names the program")])
def test_a_relayed_with_no_client_is_refused(legs, monkeypatch, extra, said):
    run, found, _ = waiting(legs, monkeypatch)
    got = carried(run, found, *extra)
    assert got["exit"] not in (0, None) and said in out_of(got)
    assert door.status(run)["status"] == "input_required"
