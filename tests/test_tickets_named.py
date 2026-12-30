"""the planner touches no file, so a ticket reaches it by name: the live ones on
a file the spec names are handed to it, after the facts it is handed anyway and
under a cap of their own. no other step gets one that way but a ticket the plan
folded, and one only named so is not counted as handed and not taken."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.orchestrate import facts
from agentweft.runner import brief, engine
from test_facts_attached import a_run, asked, entry, put
from test_stops import answer, steps_of, the_folder

NL = chr(10)
CODE = "def parse(line):" + NL + "    return line.split()" + NL
DONE = "done" + NL
ASKS = "add a shopping list"


def ticket(id, scope, status="live", more=(), claim="name the line it raises on"):
    return NL.join(["## " + id + " " + status, "scope: " + scope,
                    "kind: nice-to-do", "claim: " + claim,
                    "why: the caller prints it as it is",
                    "source: seq 2 worker.md; evidence: " + scope
                    + ':1 "def parse(line):"'] + list(more)) + NL


def spec(root, *names):
    put(root, "TASK.md", "# task" + NL + NL + "".join(
        "the code is in `" + n + "`." + NL for n in names or ("no file",)))


def tickets_on(root, *rels):
    for n, rel in enumerate(rels, 1):
        put(root, rel, CODE)
        put(root, "facts/" + rel + ".md", ticket("F-%04d" % n, rel))


def handed(prompt):
    return [l.split(" ")[1] for l in prompt.split(NL) if l.startswith("- F-")]


def test_the_planner_gets_the_tickets_on_a_file_the_spec_names(
        tmp_path, monkeypatch, fake_cli):
    tickets_on(tmp_path, "pkg/a.py", "pkg/b.py")
    put(tmp_path, "facts/pkg/_folder.md",
        entry("F-0009", "pkg/", "pkg raises", "said once"))
    spec(tmp_path, "pkg/a.py")
    fake = a_run(tmp_path, monkeypatch, fake_cli, ["planner", "worker"],
                 answer(DONE), answer(DONE), task=ASKS)
    assert engine.main() == 0
    first, second = asked(fake)
    assert handed(first) == ["F-0001"]
    assert "F-0001 pkg/a.py" in first.split(brief.TICKETS_HEAD)[1]
    assert handed(second) == []
    assert steps_of(the_folder())[0]["facts_attached"] == ["F-0001"]


def test_a_ticket_that_shares_its_id_with_a_rule_it_is_handed_still_reaches_it(
        tmp_path, monkeypatch, fake_cli):
    # two branches merged can leave two entries one id
    tickets_on(tmp_path, "pkg/a.py")
    put(tmp_path, "facts/TASK.md.md",
        entry("F-0001", "TASK.md", "the task is one page", "said once"))
    spec(tmp_path, "pkg/a.py")
    fake = a_run(tmp_path, monkeypatch, fake_cli, ["planner"], answer(DONE),
                 task=ASKS)
    assert engine.main() == 0
    [prompt] = asked(fake)
    assert "F-0001 TASK.md" in prompt
    assert "F-0001 pkg/a.py" in prompt.split(brief.TICKETS_HEAD)[1]


def test_a_ticket_folded_by_name_reaches_the_steps_after(
        tmp_path, monkeypatch, fake_cli):
    tickets_on(tmp_path, "pkg/a.py", "pkg/b.py")
    spec(tmp_path, "pkg/a.py", "pkg/b.py")
    fake = a_run(tmp_path, monkeypatch, fake_cli, ["planner", "worker"],
                 answer("a plan" + NL + NL + "fold: F-0002" + NL),
                 answer(DONE), task=ASKS + ", and do F-0002")
    assert engine.main() == 0
    planner, worker = steps_of(the_folder())
    assert planner["folded"] == ["F-0002"]
    assert worker["facts_attached"] == ["F-0002"]
    assert "F-0002 " + brief.FOLDED in asked(fake)[1]


@pytest.mark.parametrize("task, folded, kind", [
    (ASKS, [], "nice-to-do"), (ASKS + ", and do F-0001", ["F-0001"],
                               "nice-to-do"),
    (ASKS, [], "ticket"), (ASKS + ", and do f-1", ["F-0001"], "ticket")])
def test_a_standing_ticket_is_folded_only_when_the_request_names_it(
        tmp_path, monkeypatch, fake_cli, task, folded, kind):
    tickets_on(tmp_path, "pkg/a.py")
    put(tmp_path, "facts/pkg/a.py.md", ticket("F-0001", "pkg/a.py").replace(
        "kind: nice-to-do", "kind: " + kind))
    spec(tmp_path, "pkg/a.py")
    fake = a_run(tmp_path, monkeypatch, fake_cli, ["planner", "worker"],
                 answer("a plan" + NL + NL + "fold: F-0001" + NL),
                 answer(DONE), task=task)
    assert engine.main() == 0
    planner, worker = steps_of(the_folder())
    first, second = asked(fake)
    assert "F-0001 pkg/a.py" in first.split(brief.TICKETS_HEAD)[1]
    assert planner["folded"] == folded
    assert ("F-0001 " + brief.FOLDED in second) is bool(folded)


@pytest.mark.parametrize("request_, ids", [
    ("do F-0001", ["F-0001"]), ("fix f-1 and F0012 please", ["F-0001",
                                                            "F-0012"]),
    ("leave F-0001 alone", []), ("do F-0002, not F-0001", ["F-0002"]),
    ("everything on that page except F-0001", []),
    ("don't touch F-0001; do F-0002", ["F-0002"]),
    ("nothing else is left to do. do F-0001", ["F-0001"]),
    ("F-0001 and F-0001", ["F-0001"]), ("ticket #1", []), ("the F1 key", []),
    ("RF-1 and HALF-1", []), ("ticket F-0003: it is as F-0001 was", [
        "F-0003"]), ("", []), (None, [])])
def test_the_tickets_a_request_names(request_, ids):
    assert brief.named_tickets(request_) == ids


def test_the_planner_is_told_to_report_a_standing_ticket_not_to_fold_it():
    assert "none of them is this run's work unless the request names" \
        in brief.TICKETS_HEAD
    assert "do not plan, do or fold in" in brief.TICKETS_HEAD


@pytest.mark.parametrize("named", ["pkg/other.py", "a.py", "a page"])
def test_with_no_ticket_on_a_named_file_the_prompt_is_the_one_sent_before(
        tmp_path, monkeypatch, fake_cli, named):
    sent = []
    for name in ("without", "with"):
        root = tmp_path / name
        root.mkdir()
        monkeypatch.chdir(root)
        spec(root, named)
        put(root, "pkg/a.py", CODE)
        if name == "with":
            tickets_on(root, "pkg/a.py")
        fake = a_run(root, monkeypatch, fake_cli, ["planner"], answer(DONE),
                     task=ASKS)
        assert engine.main() == 0
        sent.extend(asked(fake))
    assert sent[0] == sent[1]


def test_only_live_tickets_and_three_at_most_are_handed_by_name(
        tmp_path, monkeypatch, fake_cli):
    rels = ["pkg/%s.py" % c for c in "abcde"]
    tickets_on(tmp_path, *rels)
    put(tmp_path, "facts/pkg/a.py.md", ticket("F-0001", "pkg/a.py", "stale"))
    spec(tmp_path, *rels)
    fake = a_run(tmp_path, monkeypatch, fake_cli, ["planner"], answer(DONE),
                 task=ASKS)
    assert engine.main() == 0
    assert handed(asked(fake)[0]) == ["F-0002", "F-0003", "F-0004"]


def test_a_named_ticket_takes_no_room_from_the_facts_and_has_a_cap(
        tmp_path):
    long = "x" * 300
    rules = [f for n in range(1, 9) for f in facts.parse(entry(
        "F-%04d" % n, "TASK.md", "rule %d " % n + long, "why " + long))[1]]
    named = [f for n in range(11, 14) for f in facts.parse(
        ticket("F-%04d" % n, "pkg/a.py", claim=long * 3))[1]]
    for f in named:
        f.put(brief.BY_NAME, "yes")
    notes = brief.Brief(tmp_path, ["planner.md"])
    alone, cut, _ = notes.fit(rules)
    shown, left, _ = notes.fit(rules + named)
    assert cut and shown[:len(alone)] == alone
    more = shown[len(alone):]
    assert [f.id for f, _ in more] == ["F-0011"]
    assert len(brief.TICKETS_HEAD) + sum(len(p) for _, p in more) \
        <= brief.TICKETS_CAP
    assert [f.id for f in left] == [f.id for f in cut] + ["F-0012", "F-0013"]


@pytest.mark.parametrize("task, untaken, status", [
    (ASKS, "4", facts.LIVE),
    ("make pkg/a.py stricter", "4", facts.LIVE)])
def test_a_ticket_beside_the_request_is_not_counted_as_not_taken(
        tmp_path, monkeypatch, fake_cli, task, untaken, status):
    tickets_on(tmp_path, "pkg/a.py")
    put(tmp_path, "facts/pkg/a.py.md",
        ticket("F-0001", "pkg/a.py", more=["untaken: 4"]))
    spec(tmp_path, "pkg/a.py")
    a_run(tmp_path, monkeypatch, fake_cli, ["planner"], answer(DONE),
          task=task)
    assert engine.main() == 0
    [line] = steps_of(the_folder())
    assert line["facts_attached"] == ["F-0001"]
    assert ("tickets_named" in line) is (task == ASKS)
    [kept] = facts.read(tmp_path)
    assert (kept.get("untaken"), kept.status) == (untaken, status)


def test_a_fold_is_carried_into_a_leg_that_goes_on(tmp_path, monkeypatch,
                                                   fake_cli):
    tickets_on(tmp_path, "pkg/a.py")
    spec(tmp_path, "pkg/a.py")
    a_run(tmp_path, monkeypatch, fake_cli, ["planner", "worker"],
          answer("a plan" + NL + NL + "fold: F-0001" + NL),
          answer("NEEDS: which file?" + NL + "OPTIONS:" + NL + "- a.py" + NL
                 + "- b.py" + NL), task=ASKS + ", and do F-0001",
          head="lead: none" + NL)
    engine.main()
    first = the_folder()
    assert steps_of(first)[-1]["facts_attached"] == ["F-0001"]
    fake_cli(answer(DONE))
    monkeypatch.setattr(sys, "argv", ["run.py", "facts", "--force", "--resume",
                                      first.name, "--answer", "a.py"])
    engine.main()
    [later] = [p for p in first.parent.iterdir()
               if p != first and (p / "steps.jsonl").is_file()]
    assert steps_of(later)[0]["facts_attached"] == ["F-0001"]


@pytest.mark.parametrize("plan, want", [
    ("fold: F-0001, F-0002", ["F-0001"]), ("fold: F-0002", []),
    ("fold: none - not now", [])])
@pytest.mark.parametrize("parks", [1, 2])
def test_a_leg_that_goes_on_folds_only_what_the_planner_was_handed(
        tmp_path, monkeypatch, fake_cli, parks, plan, want):
    tickets_on(tmp_path, "pkg/a.py", "pkg/b.py")
    spec(tmp_path, "pkg/a.py")
    asks = answer("NEEDS: which file?" + NL + "OPTIONS:" + NL + "- a.py" + NL
                  + "- b.py" + NL)
    a_run(tmp_path, monkeypatch, fake_cli, ["planner", "worker"],
          answer("a plan" + NL + NL + plan + NL), asks,
          task=ASKS + ", and do F-0001", head="lead: none" + NL)
    engine.main()
    last = the_folder()
    seen = [last]
    assert steps_of(last)[-1].get("facts_attached", []) == want
    for n in range(parks):
        fake_cli(answer(DONE) if n == parks - 1 else asks)
        monkeypatch.setattr(sys, "argv", [
            "run.py", "facts", "--force", "--resume", last.name, "--answer",
            "a.py"])
        engine.main()
        [last] = [p for p in last.parent.iterdir()
                  if p not in seen and (p / "steps.jsonl").is_file()]
        assert steps_of(last)[0].get("facts_attached", []) == want
        seen.append(last)
