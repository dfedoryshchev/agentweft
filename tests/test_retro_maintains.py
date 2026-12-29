"""the retro, with `retro: true`, runs after every run that ends, is handed
the run's record, and proposes facts, supersessions, re-anchors, retirements,
guards and doc changes in one typed block. the runner holds each to the
record and writes the facts; a guard or doc change is never made, only
proposed (`test_retro_tickets.py` holds the nice-to-do it becomes)."""
import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import factsguard
from agentweft.orchestrate import facts
from agentweft.runner import engine, retro, upkeep
from test_stops import CLAUDE, a_flow, answer, steps_of, the_folder

NL = chr(10)
CODE = NL.join(["import os", "", "def parse(line):", "    if not line:",
                "        raise ValueError('empty')", "    return line.split()",
                ""])
REPLAYS = ("worker\ngates:\n  - gate: red-first\n    command: [python, -m,"
           " pytest, '{test}']")


def put(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def asked(fake):
    return [c["stdin"].decode("utf-8") for c in fake.calls]


def block(*items):
    return "## change first\n- none\n\nFACTS\n" + NL.join(items) + "\nEND FACTS\n"


GOOD = NL.join(["fact:", "  scope: pkg/a.py", "  kind: why",
                "  label: important",
                "  claim: parse raises on an empty line, never returns []",
                "  why: the caller counts on the raise for its one error line",
                '  source: seq 1 worker.md; evidence: pkg/a.py:5 "raise'
                ' ValueError"', "  anchor: pkg/a.py:3-6"])
BAD = NL.join(["fact:", "  scope: pkg/gone.py", "  kind: why",
               "  claim: a file that is not there", "  why: made up",
               '  source: seq 1 worker.md; evidence: pkg/a.py:5 "raise'
               ' ValueError"'])
GUARD = NL.join(["guard: seq 1", "  kind: test", "  where: tests/test_a.py",
                 "  what: an empty line raises ValueError"])
DOC = NL.join(["doc: README.md", "  now: parse returns a list",
               "  after: parse returns a list and raises on an empty line",
               "  because: the run found the raise undocumented"])


ONE_FILE = "a nice-to-do names the one file it is done in"


def clean(tmp_path, monkeypatch, fake_cli, said, steps=("worker",)):
    a_flow(tmp_path, monkeypatch, "keeps", list(steps),
           tail="retro: true\n" + CLAUDE)
    put(tmp_path, "pkg/a.py", CODE)
    return fake_cli(*([answer("done\n")] * len(steps) + [answer(said)]))


def test_a_clean_run_still_calls_the_retro_to_maintain(tmp_path, monkeypatch,
                                                       fake_cli):
    fake = clean(tmp_path, monkeypatch, fake_cli, "## change first\n- none\n")
    assert engine.main() == 0
    assert len(fake.calls) == 2
    prompt = asked(fake)[-1]
    assert "- none failed" in prompt
    assert (the_folder() / "retro.md").is_file()


def test_one_valid_fact_is_written_one_refused_and_a_guard_proposed(
        tmp_path, monkeypatch, fake_cli):
    clean(tmp_path, monkeypatch, fake_cli, block(GOOD, BAD, GUARD, DOC))
    assert engine.main() == 0
    [fact] = facts.read(tmp_path)
    assert fact.id == "F-0001" and fact.status == "live"
    assert fact.get("written").endswith(" by runner from retro")
    assert fact.get("label") == "important"
    assert fact.get("anchor").startswith("pkg/a.py:3-6 sha256:")
    folder = the_folder()
    said = (folder / "retro.md").read_text(encoding="utf-8")
    assert ("- refused a fact on pkg/gone.py: the scope pkg/gone.py is not in"
            " the place") in said
    proposed = (tmp_path / "facts" / "PROPOSED.md").read_text(
        encoding="utf-8")
    assert "kind: test" in proposed and "where: tests/test_a.py" in proposed
    assert "refused: " + upkeep.NO_WRITE in proposed
    assert "now: parse returns a list" in proposed
    assert "## edit README.md" in proposed
    last = steps_of(folder)[-1]
    assert last["step"] == "retro.md"
    assert last["facts"]["written"] == ["F-0001"]
    assert last["facts"]["refused"] == [
        {"item": "fact on pkg/gone.py",
         "why": "the scope pkg/gone.py is not in the place"},
        {"item": "guard for seq 1", "why": upkeep.NO_WRITE + ONE_FILE},
        {"item": "doc change to README.md",
         "why": upkeep.NO_WRITE + ONE_FILE}]
    assert last["facts"]["proposed"] == 2
    note = (folder / "handoff.md").read_text(encoding="utf-8")
    part = note.split("## the retro's proposals")[1]
    assert "- wrote F-0001 (pkg/a.py, why): parse raises" in part
    assert "- refused a fact on pkg/gone.py: the scope" in part
    assert ("- refused a guard for seq 1: " + upkeep.NO_WRITE + ONE_FILE
            + " (in facts/PROPOSED.md)") in part
    assert ("- refused a doc change to README.md: " + upkeep.NO_WRITE
            + ONE_FILE + " (in facts/PROPOSED.md)") in part
    assert "won facts 1, tickets 0 (3 refused)" in note
    index = (tmp_path / "facts" / "INDEX.md").read_text(encoding="utf-8")
    assert "- F-0001 pkg/a.py important: parse raises on an empty line" \
        in index
    assert factsguard.Store(tmp_path).check("next") == ""


def test_a_block_that_does_not_parse_writes_nothing_and_says_so(
        tmp_path, monkeypatch, fake_cli):
    clean(tmp_path, monkeypatch, fake_cli, "FACTS\n" + GOOD + "\n")
    assert engine.main() == 0
    assert not (tmp_path / "facts").exists()
    said = (the_folder() / "retro.md").read_text(encoding="utf-8")
    assert "- the FACTS block did not parse: no END FACTS line, so" \
        " nothing was written" in said


def test_an_item_the_block_cannot_read_writes_nothing(tmp_path, monkeypatch,
                                                      fake_cli):
    clean(tmp_path, monkeypatch, fake_cli,
          block(GOOD, "this line is no item"))
    assert engine.main() == 0
    assert facts.read(tmp_path) == []
    said = (the_folder() / "retro.md").read_text(encoding="utf-8")
    assert ("- the FACTS block did not parse: \"this line is no item\" is"
            " neither an item nor one of its fields, so nothing was written"
            in said)


def test_blank_lines_and_fences_in_the_block_are_passed_over_and_a_field_said_twice_keeps_the_first():
    said = NL.join(["FACTS", "```", "retire: F-0002", "",
                    "  why: parse no longer has that path",
                    "  why: a second why", "```", "END FACTS"])
    assert upkeep.parse(said) == (
        [("retire", "F-0002", {"scope": [],
                               "why": "parse no longer has that path"})], "")


def test_a_field_before_any_item_does_not_parse():
    items, why = upkeep.parse(NL.join(["FACTS", "  why: no item yet",
                                       "END FACTS"]))
    assert items is None
    assert why == ('"why: no item yet" is neither an item nor one of its'
                   " fields")


def test_a_stale_fact_at_the_start_is_in_the_retros_inputs(
        tmp_path, monkeypatch, fake_cli):
    fake = clean(tmp_path, monkeypatch, fake_cli, "## change first\n- none\n")
    at = facts.anchored(tmp_path, "pkg/a.py", 3, 6)
    put(tmp_path, "facts/pkg/a.py.md",
        "## F-0001 live\nscope: pkg/a.py\nkind: why\nclaim: parse raises\n"
        "why: the caller\nanchor: " + str(at) + "\n")
    put(tmp_path, "pkg/a.py", CODE.replace("ValueError", "KeyError"))
    engine.main()
    prompt = asked(fake)[-1]
    assert "facts marked stale, to re-anchor, retire or supersede:" in prompt
    assert "- F-0001 pkg/a.py: parse raises (stale: " in prompt


def test_the_record_hands_the_retro_handoff_lines_and_the_issue(
        tmp_path, monkeypatch, fake_cli):
    a_flow(tmp_path, monkeypatch, "keeps", [REPLAYS],
           tail="retro: true\n" + CLAUDE)
    said = ("done\n\nHANDOFF\nDID:\n- pkg/a.py: raise on empty\nTRIED:\n"
            "- a print, dropped: stderr took two lines\nDOUBTS:\n"
            "- reader.py may print too\nEND HANDOFF\n")
    fake = fake_cli(answer(said), answer("## change first\n- none\n"))
    engine.main()
    prompt = asked(fake)[-1]
    assert "what each step handed over, from steps.jsonl:" in prompt
    assert "- seq 1 worker.md did: pkg/a.py: raise on empty" in prompt
    assert "- seq 1 worker.md tried: a print, dropped" in prompt
    assert "- seq 1 worker.md doubts: reader.py may print too" in prompt
    assert ("- seq 1 worker.md: red-first could not replay: the place is not"
            " in a git work tree") in prompt
    assert "rulings written in this run, from decisions.md:" in prompt


def test_a_ruling_answered_in_this_leg_reaches_the_retro(tmp_path,
                                                        monkeypatch, fake_cli):
    a_flow(tmp_path, monkeypatch, "asks", ["worker"],
           tail="retro: true\nlead: none\n" + CLAUDE)
    fake_cli(answer("NEEDS: which file?\nOPTIONS:\n- a.py\n- b.py\n"))
    engine.main()
    first = the_folder()
    again = fake_cli(answer("done in a.py\n"),
                     answer("## change first\n- none\n"))
    monkeypatch.setattr(sys, "argv", ["run.py", "asks", "--force", "--resume",
                                      first.name, "--answer", "a.py"])
    assert engine.main() == 0
    prompt = asked(again)[-1]
    part = prompt.split("rulings written in this run, from decisions.md:")[1]
    assert "- decisions.md " in part.split("\n\n")[0]
    assert "(answer)" in part.split("\n\n")[0]


def test_a_retire_and_a_re_anchor_are_done_by_the_runner(tmp_path,
                                                        monkeypatch, fake_cli):
    at = None
    put(tmp_path, "pkg/a.py", CODE)
    at = facts.anchored(tmp_path, "pkg/a.py", 3, 6)
    put(tmp_path, "facts/pkg/a.py.md",
        "## F-0001 live\nscope: pkg/a.py\nkind: why\nclaim: parse raises\n"
        "why: the caller\nanchor: " + str(at) + "\n\n"
        "## F-0002 live\nscope: pkg/a.py\nkind: why\nclaim: old\nwhy: gone\n")
    put(tmp_path, "pkg/a.py", CODE.replace("ValueError", "KeyError"))
    moved = NL.join(["re-anchor: F-0001", "  anchor: pkg/a.py:3-6",
                     '  evidence: pkg/a.py:5 "raise KeyError"'])
    gone = NL.join(["retire: F-0002", "  why: parse no longer has that path"])
    clean(tmp_path, monkeypatch, fake_cli, block(moved, gone))
    put(tmp_path, "pkg/a.py", CODE.replace("ValueError", "KeyError"))
    engine.main()
    found = dict((f.id, f) for f in facts.read(tmp_path))
    assert found["F-0001"].status == "live"
    assert found["F-0001"].get("anchor") == str(facts.anchored(
        tmp_path, "pkg/a.py", 3, 6))
    assert found["F-0002"].status == "retired"
    assert found["F-0002"].get("retired").endswith(
        "by the retro: parse no longer has that path")


def test_a_re_anchor_whose_evidence_does_not_hold_is_refused(
        tmp_path, monkeypatch, fake_cli):
    put(tmp_path, "pkg/a.py", CODE)
    put(tmp_path, "facts/pkg/a.py.md",
        "## F-0001 stale\nscope: pkg/a.py\nkind: why\nclaim: parse raises\n"
        "why: the caller\nanchor: pkg/a.py:3-6 sha256:" + "0" * 64 + "\n")
    moved = NL.join(["re-anchor: F-0001", "  anchor: pkg/a.py:3-6",
                     '  evidence: pkg/a.py:5 "raise nothing"'])
    clean(tmp_path, monkeypatch, fake_cli, block(moved))
    engine.main()
    [fact] = facts.read(tmp_path)
    assert fact.status == "stale"
    said = (the_folder() / "retro.md").read_text(encoding="utf-8")
    assert ('- refused a re-anchor of F-0001: the evidence does not hold:'
            ' "raise nothing" is not at pkg/a.py:5') in said


def test_a_gate_issue_seen_again_climbs_the_ladder(tmp_path):
    put(tmp_path, "pkg/a.py", CODE)
    item = {"scope": ["pkg/"], "kind": "gate-issue", "label": "none",
            "claim": "the suite times out on pkg at 60 seconds",
            "why": "the gate could not finish in this run",
            "source": 'seq 1 worker.md; evidence: pkg/a.py:5 "raise'
                      ' ValueError"'}
    said = []
    for run in range(4):
        store = factsguard.Store(tmp_path)
        record = factsguard.Record(tmp_path)
        done = retro.Maintained()
        retro.execute(store, record, [("fact", "", dict(item))], done,
                      "run-" + str(run))
        said.append(done)
    [fact] = facts.read(tmp_path)
    assert fact.get("seen").startswith("proposed 4,")
    assert fact.get("label") == "important"
    proposed = (tmp_path / "facts" / "PROPOSED.md").read_text(
        encoding="utf-8")
    assert proposed.count("recurring: ") == 1
    assert "recurring: " + fact.id + " seen in 3 runs" in proposed
    assert said[3].owed == [fact.id + " seen in 4 runs (gate-issue on pkg/):"
                            " the suite times out on pkg at 60 seconds"]
    assert said[1].owed == []


def test_one_run_counts_a_fact_once_however_often_it_is_proposed(tmp_path):
    put(tmp_path, "pkg/a.py", CODE)
    item = {"scope": ["pkg/a.py"], "kind": "why", "claim": "one claim",
            "why": "a why", "source": 'seq 1 w.md; evidence: pkg/a.py:5'
                                      ' "raise ValueError"'}
    store = factsguard.Store(tmp_path)
    record = factsguard.Record(tmp_path)
    done = retro.Maintained()
    retro.execute(store, record, [("fact", "", dict(item))] * 3, done, "r")
    [fact] = facts.read(tmp_path)
    assert fact.get("seen").startswith("proposed 1,")


def test_facts_per_run_is_a_count(tmp_path):
    from agentweft.flow import spec

    base = {"name": "f", "steps": [{"role": "worker"}]}
    assert spec.check(dict(base, facts_per_run=1)) == []
    assert spec.check(dict(base, facts_per_run="lots")) == [
        "facts_per_run should be a whole number, 0 or more"]


def test_the_flows_cap_holds_the_retros_new_facts(tmp_path, monkeypatch,
                                                  fake_cli):
    second = GOOD.replace("never returns []", "and says which line")
    a_flow(tmp_path, monkeypatch, "keeps", ["worker"],
           tail="retro: true\nfacts_per_run: 1\n" + CLAUDE)
    put(tmp_path, "pkg/a.py", CODE)
    fake_cli(answer("done\n"), answer(block(GOOD, second)))
    engine.main()
    assert [f.id for f in facts.read(tmp_path)] == ["F-0001"]
    said = (the_folder() / "retro.md").read_text(encoding="utf-8")
    assert "per-run cap: 1 new facts are already written this run" in said
    data = json.loads((the_folder() / "facts.json").read_text(
        encoding="utf-8"))
    assert [w["id"] for w in data["written"]][:1] == ["F-0001"]


PINNED_FILE = NL.join(["from calc import add", "", "", "def test_add():",
                       "    assert add(1, 2) == 3", "", "",
                       "def test_zero():", "    assert add(0, 0) == 0", ""])
MORE_FILE = NL.join(["import pytest", "", "",
                     "@pytest.mark.parametrize('n', [1])",
                     "def test_one(n):", "    assert n", ""])


def red_first(*tests, ok=True, seq=2, step="patcher.md"):
    return ({"seq": seq, "step": step, "gates": [
        {"gate": "red-first", "ok": ok, "tests": [
            {"test": t, "before": before, "after": "green"}
            for t, before in tests]}]}, None)


GREEN_TWO = red_first(("tests/test_cases.py::test_add", "red"),
                      ("tests/test_cases.py::test_zero", "green"),
                      ("tests/test_more.py::test_one[1]", "green"))


def pinned_place(tmp_path):
    put(tmp_path, "tests/test_cases.py", PINNED_FILE)
    put(tmp_path, "tests/test_more.py", MORE_FILE)
    put(tmp_path, "pkg/a.py", CODE)
    return factsguard.Store(tmp_path), factsguard.Record(tmp_path)


def test_the_tests_the_red_first_gate_found_green_without_the_change_are_one_runner_fact(
        tmp_path):
    store, record = pinned_place(tmp_path)
    found = retro.pins_of([GREEN_TWO])
    assert found == (["tests/test_cases.py::test_zero",
                      "tests/test_more.py::test_one[1]"], 2, "patcher.md")
    fact, line = retro.upkeep.pins(store, record, found, "run-1")
    assert fact is not None, line
    assert (fact.kind, fact.label) == ("why", "pins")
    assert fact.scopes == ["tests/test_cases.py", "tests/test_more.py"]
    assert "tests/test_cases.py::test_zero" in fact.claim
    assert "tests/test_more.py::test_one[1]" in fact.claim
    assert fact.get("source") == ('seq 2 patcher.md; evidence:'
                                  ' tests/test_cases.py:8 "def test_zero():"')
    assert fact.get("written").endswith(" by runner from the red-first gate")
    assert line.startswith("- the runner wrote " + fact.id
                           + " (tests/test_cases.py, tests/test_more.py, why,"
                           " pins) from the red-first gate: ")
    assert store.new == 0


def test_the_runners_pins_fact_leaves_the_retro_its_whole_cap(tmp_path):
    store, record = pinned_place(tmp_path)
    retro.upkeep.pins(store, record, retro.pins_of([GREEN_TWO]), "run-1")
    items = [("fact", "", {"scope": ["pkg/a.py"], "kind": "why",
                           "claim": "claim " + str(n), "why": "a why",
                           "source": 'seq 1 w.md; evidence: pkg/a.py:5'
                                     ' "raise ValueError"'})
             for n in range(3)]
    done = retro.Maintained()
    retro.execute(store, record, items, done, "run-1")
    assert len(done.written) == 3 and done.refused == []


@pytest.mark.parametrize("fields, why", [
    ({"scope": ["tests/test_cases.py"], "label": "investigation",
      "claim": "test_zero passes on the old code too, so it pins what the code"
               " does"}, "it restates F-0001"),
    ({"scope": ["tests/test_cases.py"], "label": "pins",
      "claim": "the case of zero is held"}, "a pins fact is the runner's"),
])
def test_a_retro_fact_that_restates_the_runners_pins_is_refused(
        tmp_path, fields, why):
    store, record = pinned_place(tmp_path)
    retro.upkeep.pins(store, record, retro.pins_of([GREEN_TWO]), "run-1")
    item = dict({"kind": "why", "why": "the gate said so",
                 "source": 'seq 2 patcher.md; evidence: tests/test_cases.py:8'
                           ' "def test_zero():"'}, **fields)
    done = retro.Maintained()
    retro.execute(store, record, [("fact", "", item)], done, "run-1",
                  pins=store.pinned)
    assert done.written == []
    assert done.refused[0][1].startswith(why), done.refused


@pytest.mark.parametrize("kind, claim", [
    ("why", "test_zero holds without the change as well"),
    ("why", "test_zero is green on the code before the change"),
    ("decision", "test_zero passed before the fix and pins the old output"),
])
def test_a_retro_fact_that_says_a_pinned_test_passes_without_the_change_is_refused(
        tmp_path, kind, claim):
    store, record = pinned_place(tmp_path)
    retro.upkeep.pins(store, record, retro.pins_of([GREEN_TWO]), "run-1")
    item = {"scope": ["tests/test_cases.py"], "kind": kind, "claim": claim,
            "why": "the gate said so",
            "source": 'seq 2 patcher.md; evidence: tests/test_cases.py:8'
                      ' "def test_zero():"'}
    done = retro.Maintained()
    retro.execute(store, record, [("fact", "", item)], done, "run-1",
                  pins=store.pinned)
    assert done.written == []
    assert done.refused[0][1].startswith("it restates F-0001"), done.refused


AT_RAISE = 'seq 4 reviewer.md; evidence: pkg/a.py:5 "raise ValueError"'
DEFECT = {"scope": ["pkg/a.py"], "kind": "defect",
          "claim": "parse raises a bare ValueError on an empty line, so the"
                   " caller prints a traceback",
          "why": "the reviewer ran it with an empty line and saw the traceback",
          "source": AT_RAISE, "anchor": "pkg/a.py:3-6"}
TICKET = {"scope": ["tests/test_a.py"], "kind": "nice-to-do",
          "claim": "add a test that an empty line gives one error line, not"
                   " a traceback",
          "why": "the reviewer found the traceback and no test shows it",
          "source": AT_RAISE}


def ran_block(store, record, *items):
    done = retro.Maintained()
    retro.execute(store, record, [("fact", "", dict(f)) for f in items], done,
                  "run-1")
    return done


def test_a_defect_a_ticket_of_the_block_carries_from_its_line_is_refused(
        tmp_path):
    store, record = pinned_place(tmp_path)
    put(tmp_path, "tests/test_a.py", "def test_a():" + NL + "    pass" + NL)
    done = ran_block(store, record, DEFECT, TICKET)
    [ticket] = facts.read(tmp_path)
    assert ticket.kind == "nice-to-do" and done.written == [ticket.id]
    [(what, why)] = done.refused
    assert what == "fact on pkg/a.py"
    assert why.startswith("it is the finding " + ticket.id + " already"
                          " carries, cited at pkg/a.py:5"), why


def test_a_defect_a_live_ticket_carries_from_its_line_is_refused(tmp_path):
    store, record = pinned_place(tmp_path)
    put(tmp_path, "tests/test_a.py", "def test_a():" + NL + "    pass" + NL)
    ran_block(store, record, TICKET)
    done = ran_block(store, record, DEFECT)
    assert done.written == []
    assert done.refused[0][1].startswith("it is the finding F-0001"), \
        done.refused


@pytest.mark.parametrize("defect, ticket", [
    (DEFECT, dict(TICKET, source='seq 4 reviewer.md; evidence: pkg/a.py:6'
                                 ' "return line.split()"')),
    (DEFECT, dict(TICKET, scope=["tests/test_gone.py"])),
    (dict(DEFECT, source='seq 4 reviewer.md; evidence: pkg/a.py:5-6 "raise'
                         ' ValueError"'), TICKET),
    (DEFECT, dict(TICKET, source='seq 6 reviewer-runs.md; evidence:'
                                 ' tests/test_a.py:1 "def test_a():"')),
    (DEFECT, dict(TICKET, source='seq 2 patcher.md; evidence: TASK.md:2'
                                 ' "an empty line is skipped"'))],
    ids=["another line", "a ticket the store refused",
         "a ticket on one line of the defect's range",
         "a ticket cited at its test file", "a ticket cited at the spec"])
def test_a_defect_no_ticket_carries_is_refused_as_a_fact_naming_its_line(
        tmp_path, defect, ticket):
    """a defect is ticket material, never a fact: whatever ticket the block
    carries, the defect itself is refused, with the product line its ticket
    is to cite."""
    store, record = pinned_place(tmp_path)
    put(tmp_path, "tests/test_a.py", "def test_a():" + NL + "    pass" + NL)
    put(tmp_path, "TASK.md", "# a" + NL + "an empty line is skipped" + NL)
    done = ran_block(store, record, defect, ticket)
    kinds = sorted(f.kind for f in facts.read(tmp_path))
    assert "defect" not in kinds, kinds
    [why] = [w for what, w in done.refused if what == "fact on pkg/a.py"]
    assert why.startswith("a defect is not kept as a fact"), why
    assert "pkg/a.py:5" in why, why


RULED = "seq 1 planner.md; evidence: decisions.md 2026-10-19 14:31"
RESTATES = {"scope": ["pkg/a.py"], "kind": "decision", "label": "important",
            "claim": "`parse` raises `ValueError` on an empty line and"
                     " returns `line.split()` otherwise",
            "why": "the lead ruled an empty line is an error the caller"
                   " reports, never an empty list",
            "source": RULED, "anchor": "pkg/a.py:3-6"}


def ruled_place(tmp_path):
    store, _ = pinned_place(tmp_path)
    return store, factsguard.Record(tmp_path, stamps=["2026-10-19 14:31"])


def test_a_ruled_decision_whose_claim_restates_its_lines_keeps_the_ruling(
        tmp_path):
    store, record = ruled_place(tmp_path)
    done = ran_block(store, record, RESTATES)
    [fact] = facts.read(tmp_path)
    assert done.refused == [] and done.written == [fact.id]
    assert fact.claim == RESTATES["why"]
    assert fact.get("anchor") == ""
    assert "pkg/a.py:3-6" in fact.get("why")
    assert fact.get("source") == RULED and fact.kind == "decision"
    assert any("kept the ruling alone" in l and "pkg/a.py:3-6" in l
               for l in done.lines), done.lines


@pytest.mark.parametrize("change", [
    {"claim": "`parse` strips the line with `line.strip()` first"},
    {"claim": "parse raises on an empty line and splits otherwise"},
    {"claim": "`line.split()` stays, and a blank line is never logged"},
    {"claim": "`line.split()` is not for an empty line"},
    {"kind": "why", "label": "investigation"},
    {"source": 'seq 1 planner.md; evidence: pkg/a.py:5 "raise ValueError"'}],
    ids=["a code span not on its lines", "no code span",
         "words past its code span", "a negation over its code span",
         "not a decision", "not backed by a ruling"])
def test_a_fact_that_does_not_restate_its_lines_under_a_ruling_is_kept_as_said(
        tmp_path, change):
    store, record = ruled_place(tmp_path)
    proposed = dict(RESTATES, **change)
    done = ran_block(store, record, proposed)
    [fact] = facts.read(tmp_path)
    assert done.refused == []
    assert fact.claim == proposed["claim"]
    assert fact.get("anchor").startswith("pkg/a.py:3-6 sha256:")


@pytest.mark.parametrize("kind, label, claim", [
    ("why", "investigation",
     "test_zero encodes a reading of the spec no ruling made"),
])
def test_another_point_about_a_pinned_test_is_written(tmp_path, kind, label,
                                                      claim):
    store, record = pinned_place(tmp_path)
    retro.upkeep.pins(store, record, retro.pins_of([GREEN_TWO]), "run-1")
    item = {"scope": ["tests/test_cases.py"], "kind": kind, "label": label,
            "claim": claim, "why": "two steps doubted it",
            "source": 'seq 2 patcher.md; evidence: tests/test_cases.py:8'
                      ' "def test_zero():"'}
    done = retro.Maintained()
    retro.execute(store, record, [("fact", "", item)], done, "run-1",
                  pins=store.pinned)
    assert done.refused == [] and len(done.written) == 1, done.refused


def test_a_retro_fact_on_a_pinned_file_about_another_test_is_written(tmp_path):
    store, record = pinned_place(tmp_path)
    retro.upkeep.pins(store, record, retro.pins_of([GREEN_TWO]), "run-1")
    item = {"scope": ["tests/test_cases.py"], "kind": "why",
            "label": "investigation",
            "claim": "test_add encodes a reading of the spec no ruling made",
            "why": "two steps doubted it",
            "source": 'seq 2 patcher.md; evidence: tests/test_cases.py:4'
                      ' "def test_add():"'}
    done = retro.Maintained()
    retro.execute(store, record, [("fact", "", item)], done, "run-1",
                  pins=store.pinned)
    assert len(done.written) == 1 and done.refused == []


@pytest.mark.parametrize("lines", [
    [],
    [red_first(("tests/test_cases.py::test_zero", "green"), ok=False)],
    [GREEN_TWO, red_first(("tests/test_cases.py::test_add", "red"), seq=4)],
], ids=["no gate", "the gate failed", "the last proof has none green"])
def test_no_pins_fact_without_a_passing_proof_that_found_one(tmp_path, lines):
    store, record = pinned_place(tmp_path)
    found = retro.pins_of(lines)
    assert found[0] == []
    assert retro.upkeep.pins(store, record, found, "run-1") == (None, "")
    assert facts.read(tmp_path) == []


def answered_by_another(tmp_path, monkeypatch, fake_cli, tail):
    """a worker run, then a retro proposing GOOD that the provider switched
    to another model for."""
    from agentweft.runner import handoff
    from test_trace import fell_back

    monkeypatch.setattr(handoff, "PROJECTS", str(tmp_path / "projects"))
    fell_back(tmp_path / "projects", "s-r", "m-small-1", "m-big-1")
    a_flow(tmp_path, monkeypatch, "keeps", ["worker"],
           tail="retro: true\n" + tail + CLAUDE)
    put(tmp_path, "pkg/a.py", CODE)
    fake_cli(answer("done\n"), answer(block(GOOD), session="s-r"))
    return engine.main()


HELD = ("- retro.md was answered by m-big-1, not m-small-1: the provider"
        " switched models; its output is that model's")


def test_a_retro_another_model_answered_under_park_writes_nothing(
        tmp_path, monkeypatch, fake_cli, capsys):
    assert answered_by_another(tmp_path, monkeypatch, fake_cli,
                               "on_fallback: park\n") == 0
    assert facts.read(tmp_path) == []
    assert not (tmp_path / "facts" / "PROPOSED.md").exists()
    folder = the_folder()
    last = steps_of(folder)[-1]
    assert last["step"] == "retro.md" and "facts" not in last
    assert last["fallback"]["held"] == retro.HELD_BACK
    note = (folder / "handoff.md").read_text(encoding="utf-8").split(NL)
    run = note[note.index("## run") + 1:]
    assert run[0] == HELD + "; " + retro.HELD_BACK
    assert "## the retro's proposals" not in note
    assert "fact:" in (folder / "retro.md").read_text(encoding="utf-8")
    printed = capsys.readouterr().out
    assert HELD[2:] in printed
    assert "retro.md: " + retro.HELD_BACK in printed


def test_a_retro_another_model_answered_is_flagged_and_kept_by_default(
        tmp_path, monkeypatch, fake_cli):
    assert answered_by_another(tmp_path, monkeypatch, fake_cli, "") == 0
    assert [f.id for f in facts.read(tmp_path)] == ["F-0001"]
    note = (the_folder() / "handoff.md").read_text(encoding="utf-8").split(NL)
    assert note[note.index("## run") + 1] == HELD


def test_the_def_of_a_pinning_test_is_found_by_its_id_or_is_none(tmp_path):
    put(tmp_path, "tests/test_a.py", NL.join([
        "import pytest", "", "", "async def test_wait():", "    pass", "",
        "", "class TestParse:", "    def test_empty(self, n):", "        pass",
        ""]))
    (tmp_path / "tests" / "test_b.py").write_bytes(b"def test_x():\xff\n")
    assert upkeep.def_line(tmp_path, "tests/test_a.py::test_wait") == (
        "tests/test_a.py", 4, "async def test_wait():")
    assert upkeep.def_line(
        tmp_path, "tests/test_a.py::TestParse::test_empty[1-2]") == (
        "tests/test_a.py", 9, "def test_empty(self, n):")
    assert upkeep.def_line(tmp_path, "tests/test_a.py") is None
    assert upkeep.def_line(tmp_path, "tests/test_a.py::test_gone") is None
    assert upkeep.def_line(tmp_path, "tests/test_gone.py::test_x") is None
    assert upkeep.def_line(tmp_path, "tests/test_b.py::test_x") is None


@pytest.mark.parametrize("opened, closed", [
    ("**FACTS**", "**END FACTS**"), ("`FACTS`", "`END FACTS`"),
    ("FACTS", "END FACTS."), ("FACTS:", "END FACTS:"),
], ids=["bold", "code", "end-dot", "end-colon"])
def test_a_facts_block_with_marks_on_its_lines_is_read(opened, closed):
    plain = upkeep.parse(block(GOOD))
    said = block(GOOD).replace("\nFACTS\n", "\n" + opened + "\n").replace(
        "\nEND FACTS\n", "\n" + closed + "\n")
    assert plain[0] and upkeep.parse(said) == plain
    # a line of marks is read at once
    assert not upkeep.OPEN.match("FACTS" + "*" * 1000000 + "x")
    assert not upkeep.CLOSE.match("END FACTS" + "*" * 1000000 + "x")


def test_a_bold_facts_heading_after_the_block_is_no_second_block():
    said = block(GOOD)
    assert upkeep.parse(said)[0]
    assert upkeep.parse(said + "\n**FACTS**\n\none was proposed.\n") \
        == upkeep.parse(said)


def test_an_example_facts_block_in_a_fence_is_not_done():
    real = NL.join(["FACTS", "fact:", "  scope: pkg/a.py", "  kind: why",
                    "END FACTS"])
    shown = NL.join(["a later run retires it like this:", "", "```",
                     "FACTS", "retire: F-0001", "  why: gone", "END FACTS",
                     "```", ""])
    alone, why = upkeep.parse(real)
    assert why == "" and alone[0][0] == "fact"
    assert upkeep.parse(real + NL + NL + shown) == (alone, "")
    assert upkeep.parse(shown + NL + real + NL) == (alone, "")


def test_a_facts_block_that_stands_in_a_fence_is_still_read():
    block = ["FACTS", "retire: F-0001", "  why: gone", "END FACTS"]
    want = ([("retire", "F-0001", {"scope": [], "why": "gone"})], "")
    for lines in (["```"] + block + ["```"], ["```text"] + block,
                  ["an odd fence", "```"] + block,
                  block[:1] + ["```"] + block[1:3] + ["```"] + block[3:],
                  ["# FACTS", "", "what i found:", "```"] + block + ["```"]):
        assert upkeep.parse(NL.join(lines)) == want, lines


def test_an_example_edits_block_in_a_fence_is_not_the_edits():
    real = NL.join(["EDITS", "edit: README.md", "  why: it was wrong",
                    "END EDITS"])
    shown = NL.join(["```", "EDITS", "edit: other.md", "END EDITS", "```"])
    said, why = upkeep.edits_of(real + NL + shown)
    assert why == "" and [e["path"] for e in said] == ["README.md"]
    said, why = upkeep.edits_of(shown)
    assert why == "" and [e["path"] for e in said] == ["other.md"]
