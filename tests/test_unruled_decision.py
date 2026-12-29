"""a decision fact is the project's way to hold to when the operator wrote it,
when it names a ruling decisions.md holds, or when the runner wrote it down as
one a step made. one that names a stamp decisions.md does not hold, or that the
runner wrote with nobody named, is handed as a claim nobody ruled."""
import datetime
import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import factsguard, rulings
from agentweft.orchestrate import decisions, facts
from agentweft.runner import brief, engine
from test_facts_attached import CODE, a_run, asked, headed, put
from test_stops import answer, the_folder

NL = chr(10)
AT = datetime.datetime(2026, 11, 9, 14, 20)
STAMPED = "seq 2 planner.md; evidence: decisions.md 2026-11-09 14:20"
FAKE_RUN = "run r-77 planner.md; evidence: decisions.md 2026-11-09 14:20"
QUOTED = 'evidence: pkg/parse.py:3 "def parse(line):"'
DONE = "done" + NL
TASK = "make pkg/parse.py stricter"


BY_RUNNER = "2026-11-09 14:20 by runner from retro"
BY_HAND = ["", "agreed on a call", "run r-77 planner.md; " + QUOTED,
           "seq 4 patcher.md; " + QUOTED]


def a_fact(id="F-0900", source=STAMPED, kind="decision", label="important",
           written=""):
    lines = ["## " + id + " live", "scope: pkg/parse.py", "kind: " + kind]
    if label:
        lines.append("label: " + label)
    lines.extend(["claim: a blank line may be stored as it is",
                  "why: agreed after the pivot"])
    if source:
        lines.append("source: " + source)
    if written:
        lines.append("written: " + written)
    return NL.join(lines) + NL


def place(tmp_path, *entries):
    put(tmp_path, "pkg/parse.py", CODE)
    put(tmp_path, "facts/pkg/parse.py.md", NL.join(entries))


def prompt_of(tmp_path, monkeypatch, fake_cli):
    fake = a_run(tmp_path, monkeypatch, fake_cli, ["planner"], answer(DONE),
                 task=TASK)
    assert engine.main() == 0
    return asked(fake)[0]


def under(prompt, id):
    """-> the header `id` is handed under."""
    heads = [h for h in brief.HEADS if h in prompt]
    lines = prompt[min(prompt.index(h) for h in heads):].split(NL)
    lines = lines[:max(n for n, l in enumerate(lines)
                       if l.startswith("- F-")) + 1]
    return next(h for h, ids in headed(lines).items() if id in ids)


@pytest.mark.parametrize("source, written", [
    (STAMPED, ""), (FAKE_RUN, ""), (STAMPED, BY_RUNNER),
    ("agreed on a call", BY_RUNNER)])
def test_a_decision_nothing_on_record_holds_is_a_claim_nobody_ruled(
        tmp_path, monkeypatch, fake_cli, source, written):
    place(tmp_path, a_fact(source=source, written=written))
    prompt = prompt_of(tmp_path, monkeypatch, fake_cli)
    assert "hold to them" not in prompt
    assert under(prompt, "F-0900") == brief.UNRULED_HEAD
    assert "(decision, important, nobody ruled it)" in prompt
    assert "a blank line may be stored as it is" in prompt


@pytest.mark.parametrize("source", [STAMPED, FAKE_RUN])
def test_a_decision_its_stamp_holds_is_handed_as_the_projects_way(
        tmp_path, monkeypatch, fake_cli, source):
    place(tmp_path, a_fact(source=source))
    decisions.record(tmp_path, "blank lines are stored", "asked", at=AT)
    prompt = prompt_of(tmp_path, monkeypatch, fake_cli)
    assert under(prompt, "F-0900") == brief.FACTS_HEAD
    assert "nobody ruled" not in prompt


@pytest.mark.parametrize("source", BY_HAND)
def test_a_decision_the_operator_wrote_by_hand_is_the_projects_way(
        tmp_path, monkeypatch, fake_cli, source):
    place(tmp_path, a_fact(source=source))
    prompt = prompt_of(tmp_path, monkeypatch, fake_cli)
    assert under(prompt, "F-0900") == brief.FACTS_HEAD
    assert "nobody ruled" not in prompt


@pytest.mark.parametrize("source", [
    "seq 4 patcher.md; ", "run r-77 step worker.md seq 2; "])
def test_a_decision_a_runs_step_made_is_handed_as_the_projects_way(
        tmp_path, monkeypatch, fake_cli, source):
    place(tmp_path, a_fact(source=source + QUOTED, written=BY_RUNNER))
    prompt = prompt_of(tmp_path, monkeypatch, fake_cli)
    assert under(prompt, "F-0900") == brief.FACTS_HEAD


def test_other_kinds_and_open_ones_keep_their_header(tmp_path, monkeypatch,
                                                     fake_cli):
    place(tmp_path, a_fact("F-0001", kind="convention"),
          a_fact("F-0002", kind="why"),
          a_fact("F-0003", label="investigation"), a_fact("F-0004"))
    prompt = prompt_of(tmp_path, monkeypatch, fake_cli)
    assert under(prompt, "F-0001") == under(prompt, "F-0002") \
        == brief.FACTS_HEAD
    assert under(prompt, "F-0003") == brief.OPEN_HEAD
    assert under(prompt, "F-0004") == brief.UNRULED_HEAD


@pytest.mark.parametrize("lost", ["{", None])
@pytest.mark.parametrize("stamp, held", [("14:20", True), ("14:21", False)])
def test_a_lost_record_of_the_earlier_leg_makes_no_decision_unruled(
        tmp_path, monkeypatch, fake_cli, lost, stamp, held):
    place(tmp_path, a_fact(source="decisions.md 2026-11-09 " + stamp))
    decisions.record(tmp_path, "blank lines are stored", "asked", at=AT)
    a_run(tmp_path, monkeypatch, fake_cli, ["planner", "worker"],
          answer("NEEDS: which file?" + NL + "OPTIONS:" + NL + "- a.py" + NL
                 + "- b.py" + NL), task=TASK, head="lead: none" + NL)
    engine.main()
    first = the_folder()
    if lost is None:
        (first / rulings.FILE).unlink()
    else:
        (first / rulings.FILE).write_text(lost, encoding="utf-8")
    fake = fake_cli(answer(DONE), answer(DONE))
    monkeypatch.setattr(sys, "argv", ["run.py", "facts", "--force", "--resume",
                                      first.name, "--answer", "a.py"])
    assert engine.main() == 0
    assert under(asked(fake)[1], "F-0900") == (
        brief.FACTS_HEAD if held else brief.UNRULED_HEAD)


def test_the_facts_handed_on_a_read_say_nobody_ruled_it(
        tmp_path, monkeypatch, fake_cli):
    place(tmp_path, a_fact())
    prompt_of(tmp_path, monkeypatch, fake_cli)
    index = json.loads((the_folder() / "facts-index.json").read_text(
        encoding="utf-8"))
    [entry] = index["facts"]
    assert "(decision, important, nobody ruled it)" in entry["text"]


@pytest.mark.parametrize("source, stamps, said", [
    (STAMPED, ["2026-11-09 14:20"], False),
    (STAMPED, ["2026-11-09 14:21"], True),
    ("decisions.md 2026-11-01 09:00, then decisions.md 2026-11-09 14:20",
     ["2026-11-09 14:20"], False),
    ("seq 3 worker.md; evidence: python -m pytest exit 0", [], False),
    ("Seq 2 planner.md; " + QUOTED, [], False),
    ("planner.md seq 2; " + QUOTED, [], False),
    ("seq: 2 planner.md; " + QUOTED, [], False),
    ("run r-1; " + QUOTED, [], False),
    ("", [], True),
    ("sequel of a talk", [], True),
    ("run the parser first", [], True),
    ('evidence: pkg/parse.py:3 "seq 2"', [], True),
])
def test_what_holds_a_decision_the_runner_wrote_is_read_off_its_source(
        source, stamps, said):
    _, [fact] = facts.parse(a_fact(source=source, written=BY_RUNNER))
    assert factsguard.unruled(fact, stamps) is said
