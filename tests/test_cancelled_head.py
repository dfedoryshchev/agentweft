"""a cancelled run takes no next leg, so its head names no carry-on line: not
the interrupt's "carry on as it is", not a waiting question's "to carry on";
it says the operator's next step is a new run."""
import sys

import pytest

sys.path.insert(0, ".")
from test_door import asks_then_answers
from test_door_stop import slow_flow, stop_legs  # noqa: F401
from test_handoff import CHANGED, not_done_of, stopped_build

from agentweft.orchestrate import park
from agentweft.runner import door, manifest, stops, summary, taskstate

NO_LEG = "a new run"


def carry_lines(head):
    return [l for l in (head or "").split("\n")
            if "--resume" in l or "carry on as it is" in l]


CARRY_WORDS = ("carry on", "carries on", "carried on", "carrying on",
               "runs again")


def carried_lines(head):
    """-> each line of a cancelled head that says the run is carried on,
    beside the one saying nothing carries it on."""
    return [l for l in (head or "").split("\n")
            if any(w in l for w in CARRY_WORDS)
            and door.NO_NEXT_LEG not in l]


BEFORE = [("calc.py", 1, 1, "uncommitted, " + summary.BEFORE_RUN),
          ("tests/test_calc.py", 4, 0, "untracked, " + summary.BEFORE_RUN)]


@pytest.mark.parametrize("files, changed, clause", [
    (BEFORE, "changed: nothing in the tree (and 2 changed before the run)",
     "; nothing in the tree changed"),
    (BEFORE[:1] + [("tests/test_calc.py", 4, 0, "untracked")],
     "changed: 1 file (tests/test_calc.py) (and 1 changed before the run)",
     "; the file it changed is not taken as done"),
], ids=["changed only before the run", "one of its own beside one before"])
def test_a_stopped_head_counts_the_files_the_run_changed_once_alike(
        files, changed, clause):
    needs = park.lines("worker.md", None, [("worker.md", 2)],
                       ["worker.md", "reviewer.md"],
                       "agentweft demo --resume demo-1",
                       why="regex failed", cause=stops.GATE)
    lines = stopped_build({"cause": stops.GATE, "why": "regex failed",
                           "at": "worker.md"}, needs, dict(CHANGED,
                                                           files=files))
    assert any(l.startswith(changed) for l in lines), lines[:8]
    [line] = [l for l in not_done_of(lines) if l.startswith("- not done: ")]
    assert line.endswith(clause), line


def test_a_run_cancelled_while_it_works_names_no_resume(stop_legs,
                                                        monkeypatch):
    tmp_path, watched = stop_legs
    place = slow_flow(tmp_path, monkeypatch, watched)
    got = door.start("f", place=place, detached=True)
    watched.runs.append(got["run"])
    watched.wait("ready")
    found = door.cancel(got["run"])
    assert found["status"] == taskstate.CANCELLED, found
    assert carry_lines(found["head"]) == [], found["head"]
    assert carried_lines(found["head"]) == [], found["head"]
    assert NO_LEG in found["head"]
    md = (tmp_path / "runs" / got["run"] / "handoff.md").read_text(
        encoding="utf-8")
    assert carry_lines(md) == []


def test_a_run_cancelled_while_it_waits_names_no_resume(stop_legs,
                                                        monkeypatch):
    tmp_path, watched = stop_legs
    asks_then_answers(tmp_path, monkeypatch)
    place = tmp_path / "place"
    place.mkdir()
    got = door.start("f", place=place)
    found = door.status(got["run"])
    assert found["status"] == taskstate.INPUT, found
    assert carry_lines(found["head"])
    found = door.cancel(got["run"])
    assert found["status"] == taskstate.CANCELLED, found
    assert carry_lines(found["head"]) == [], found["head"]
    assert carried_lines(found["head"]) == [], found["head"]
    assert NO_LEG in found["head"]
    record = manifest.load(tmp_path / "runs" / got["run"])
    said = stops.outcome(stops.INTERRUPT)
    assert record.data["outcome"] == said
    assert titled(found["head"]).startswith(
        door.CANCELLED + " at b.md by "), found["head"][:200]
    md = (tmp_path / "runs" / got["run"] / "handoff.md").read_text(
        encoding="utf-8")
    assert titled(md) == titled(found["head"])


def test_a_run_cancelled_while_it_waits_reads_cancelled_once(stop_legs,
                                                             monkeypatch):
    tmp_path, watched = stop_legs
    asks_then_answers(tmp_path, monkeypatch)
    place = tmp_path / "place"
    place.mkdir()
    got = door.start("f", place=place)
    found = door.cancel(got["run"])
    head = found["head"]
    assert titled(head).startswith("cancelled at b.md by "), head[:200]
    assert stops.outcome(stops.INTERRUPT) not in head.split("\n")[0]
    assert "waiting for the operator" not in head
    assert "asked for a ruling" not in head
    record = manifest.load(tmp_path / "runs" / got["run"])
    assert record.data["outcome"] == stops.outcome(stops.INTERRUPT)


def no_red_head():
    import json
    from pathlib import Path

    golden = json.loads(Path("tests/golden/fix-with-test/no-red-asks.json")
                        .read_text(encoding="utf-8"))
    return golden["handoff"]


def test_a_cancelled_no_red_park_shows_the_question_once_as_shown(tmp_path):
    from agentweft.runner import question, ruling

    lines = no_red_head()
    [at] = [n for n, l in enumerate(lines) if l.startswith("  NEEDS: ")]
    end = next(n for n in range(at, len(lines))
               if not lines[n].startswith("  "))
    text = "\n".join(l[2:] for l in lines[at:end])
    asked = question.shaped("r", question.NEEDS, "worker", "worker.md", text,
                            [question.ANSWER, question.CLOSE,
                             question.OVERRIDE], None)
    (tmp_path / summary.FILE).write_text("\n".join(lines), encoding="utf-8")
    door.uncarried(tmp_path, asked)
    head = (tmp_path / summary.FILE).read_text(encoding="utf-8")
    asks = head.partition("\n")[2].count("was the report about another"
                                         " input?")
    assert asks == 1, head
    assert "waiting for" not in head and "asked for a ruling" not in head
    assert ruling.LEAD_TOLD not in head and ruling.RED_NOTE_A not in head
    assert door.WAITED in head
    shown = question.shown(asked)
    assert ruling.LEAD_TOLD not in shown and ruling.RED_NOTE_A not in shown


def titled(head):
    return (head or "").split("\n")[0].partition(": ")[2]
