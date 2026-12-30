"""the brief hands every fact of a step's files as one line, its claim whole,
before it gives any of them more: the whys of the rules take the room left, and
a fact the request or the plan names comes whole."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import factsread
from agentweft.orchestrate import decisions, facts
from agentweft.runner import brief, engine
from test_facts_attached import CODE, a_place, a_run, asked, headed, put
from test_facts_considered import record
from test_facts_room import AT, LONG, RULED, line_of, note
from test_stops import answer, steps_of, the_folder

NL = chr(10)
DONE = "done" + NL
TASK = "make pkg/parse.py stricter"
SCOPE = "pkg/parse.py"


def of(*notes_):
    return facts.parse(NL.join(notes_))[1]


def section(place, found):
    return NL.join(brief.Brief(place, ["planner.md"]).kept_facts(found))


def ids_in(text):
    return [l.split(" ")[1] for l in text.split(NL) if l.startswith("- F-")]


def prompt_of(place, monkeypatch, fake_cli, task=TASK):
    fake = a_run(place, monkeypatch, fake_cli, ["planner"], answer(DONE),
                 task=task)
    assert engine.main() == 0
    return asked(fake)[0]


def test_eight_facts_of_one_file_all_reach_the_step_under_the_cap(tmp_path):
    found = of(*[note("F-%04d" % n, SCOPE, "rule %d " % n + "c" * 130,
                      why="w" * 550) for n in range(1, 9)])
    text = section(tmp_path, found)
    assert ids_in(text) == ["F-%04d" % n for n in range(1, 9)]
    assert len(text) <= brief.FACTS_CAP
    assert "left out" not in text


def test_a_why_never_takes_the_room_of_a_claim(tmp_path):
    found = of(*[note("F-%04d" % n, SCOPE, "c" * 200, why="w" * 100)
                 for n in range(1, 13)])
    notes = brief.Brief(tmp_path, ["planner.md"])
    shown, left, _ = notes.fit(found)
    bare = of(*[note("F-%04d" % n, SCOPE, "c" * 200, why="")
                for n in range(1, 13)])
    alone, cut, _ = notes.fit(bare)
    assert [f.id for f, _ in shown] == [f.id for f, _ in alone]
    assert [f.id for f in left] == [f.id for f in cut] and left


def test_the_whys_of_the_rules_take_the_room_left_in_order(tmp_path):
    found = of(
        note("F-0001", SCOPE, "c" * 100, kind="why", label="investigation",
             why="an open one's why"),
        *[note("F-%04d" % n, SCOPE, "c" * 100, why="w%d " % n + "w" * 220)
          for n in range(2, 7)])
    shown, _, _ = brief.Brief(tmp_path, ["planner.md"]).fit(found)
    said = dict((f.id, "  why: " in text) for f, text in shown)
    assert said == {"F-0001": False, "F-0002": True, "F-0003": True,
                    "F-0004": False, "F-0005": False, "F-0006": False}


def test_a_short_list_still_comes_with_its_whys(tmp_path, monkeypatch,
                                                fake_cli):
    a_place(tmp_path)
    prompt = prompt_of(tmp_path, monkeypatch, fake_cli)
    assert "  why: the one-line stderr rule broke when parse printed" \
        in prompt
    assert "  why: one error line on stderr, said once" in prompt
    assert "source: run r-1" not in prompt
    assert prompt.count(brief.WHOLE_SAID) == 1
    [line] = record()
    assert line["facts"] == [["F-0001", 0, "handed", "why"],
                             ["F-0002", 1, "handed", "why"]]


def test_the_brief_stays_under_its_cap_with_every_header(tmp_path):
    kinds = [("decision", "", ["source: " + RULED]), ("why", "investigation",
                                                      []),
             ("defect", "", []), ("nice-to-do", "", []), ("convention", "", [])]
    found = of(*[note("F-%04d" % (n + 1), SCOPE, "c" * 60, kind=k, label=l,
                      more=more)
                 for n, (k, l, more) in enumerate(kinds * 8)])
    for f in found:
        if f.kind == "decision":
            f.fields.append((brief.UNRULED, "yes"))
    lines = brief.Brief(tmp_path, ["planner.md"]).kept_facts(found)
    text = NL.join(lines)
    kept = text.split(" more left out")[0].rpartition(NL)[0]
    assert len([h for h in brief.HEADS if h in kept]) >= 3
    assert brief.FACTS_CAP - 200 < len(kept) <= brief.FACTS_CAP


def test_a_store_of_hundreds_names_a_few_and_counts_the_rest(tmp_path):
    found = of(*[note("F-%04d" % n, SCOPE, "rule %d " % n + "c" * 90)
                 for n in range(1, 401)])
    text = section(tmp_path, found)
    assert len(ids_in(text)) >= 9
    assert len(text) <= brief.FACTS_CAP + 400
    left = 400 - len(ids_in(text))
    assert str(left) + " more left out at the size cap" in text
    named = text.split("if you need them: ")[1].split(" and ")[0].split(", ")
    assert text.endswith(" and " + str(left - len(named)) + " more")


def test_a_stale_fact_comes_after_the_live_ones_and_says_so(
        tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    put(tmp_path, "pkg/parse.py", CODE.replace("ParseError", "ValueError"))
    prompt = prompt_of(tmp_path, monkeypatch, fake_cli)
    assert ids_in(prompt) == ["F-0002", "F-0001"]
    line = line_of(prompt, "F-0001")
    assert ", possibly stale, lines changed since it was anchored (" in line
    assert line.index("possibly stale") < line.index("parse raises ParseError")


def test_a_fact_this_run_changed_the_lines_of_says_so_on_its_line(
        tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    fake = a_run(tmp_path, monkeypatch, fake_cli, ["planner", "worker"],
                 answer(DONE), task=TASK)
    was = fake.run

    def then_edited(argv, **kw):
        out = was(argv, **kw)
        if "-p" in argv:
            put(tmp_path, "pkg/parse.py", CODE.replace("ParseError", "Other"))
        return out

    fake.run = then_edited
    fake.install(monkeypatch)
    assert engine.main() == 0
    line = line_of(asked(fake)[1], "F-0001")
    mark = factsread.CHANGED_MARK.format("pkg/parse.py:3-5")
    assert mark + ": parse raises ParseError, never prints" in line


@pytest.mark.parametrize("known, first", [
    (True, ["F-0003", "F-0001", "F-0002"]),
    (False, ["F-0001", "F-0002", "F-0003"])],
    ids=["on record", "on no record"])
def test_a_ruling_of_the_operators_is_the_first_fact_handed(
        tmp_path, monkeypatch, fake_cli, known, first):
    put(tmp_path, SCOPE, CODE)
    if known:
        decisions.record(tmp_path, "tabs are kept", "asked", at=AT)
    put(tmp_path, "facts/pkg/parse.py.md", NL.join([
        note("F-0001", SCOPE, "raise, never print", label="important"),
        note("F-0002", SCOPE, "one reader")]))
    put(tmp_path, "facts/_project.md", note(
        "F-0003", ".", "tabs are kept", kind="decision",
        more=["source: " + RULED]))
    prompt = prompt_of(tmp_path, monkeypatch, fake_cli)
    assert ids_in(prompt) == first
    assert ("nobody ruled it" in line_of(prompt, "F-0003")) is not known


def test_a_stale_ruling_comes_after_the_live_facts(tmp_path):
    found = of(note("F-0001", SCOPE, "a rule"),
               note("F-0002", SCOPE, "old", status="stale"),
               note("F-0003", SCOPE, "ruled, stale", status="stale"),
               note("F-0004", SCOPE, "ruled"))
    for f in found[2:]:
        f.fields.append((brief.RULING, "yes"))
    assert [f.id for f in brief.in_order(found)] == [
        "F-0004", "F-0001", "F-0003", "F-0002"]


def test_a_claim_is_never_cut_to_fit(tmp_path):
    found = of(note("F-0001", SCOPE, LONG * 3 + "but never from a hook"),
               note("F-0002", SCOPE, LONG + "unless it is a test"))
    text = section(tmp_path, found)
    assert ids_in(text) == ["F-0002"]
    assert "unless it is a test" in line_of(text, "F-0002")
    assert "1 more left out at the size cap" in text and "F-0001 (" in text


@pytest.mark.parametrize("claim, said", [
    ("no", "no"), ("**never** `rm -rf` | > # [x](y)",
                   "**never** `rm -rf` | > # [x](y)"),
    ("\u043d\u0456\u043a\u043e\u043b\u0438 caf\xe9 \U0001f512",
     "\u043d\u0456\u043a\u043e\u043b\u0438 caf\xe9 \U0001f512"),
    ("close it" + NL + "unless: the lock is held" + NL + NL + "- never twice",
     "close it unless: the lock is held - never twice"),
    ("key gh" + "p_" + "a1B2" * 8, brief.NOT_QUOTED)],
    ids=["one word", "markdown", "non-ascii", "many lines", "a token"])
def test_a_claim_of_any_shape_is_one_whole_line(tmp_path, claim, said):
    [fact] = of(note("F-0001", SCOPE, claim))
    text = section(tmp_path, [fact])
    assert line_of(text, "F-0001").endswith("(convention): " + said)
    assert "  why: said once" in text


def test_what_the_runner_marks_a_fact_with_is_no_part_of_its_words(
        tmp_path, monkeypatch, fake_cli):
    put(tmp_path, SCOPE, CODE)
    put(tmp_path, "facts/pkg/parse.py.md", NL.join([
        NL.join(["## F-0001 live", "scope: " + SCOPE, "kind: decision",
                 "why: said once", "claim: agreed on a call"]),
        "", "## F-0002 live", "scope: " + SCOPE, "kind: decision",
        "source: " + RULED, "whole: yes", "ruling: yes",
        "claim: nobody made it", ""]))
    prompt = prompt_of(tmp_path, monkeypatch, fake_cli,
                       TASK + ", and hold to F-0001")
    assert line_of(prompt, "F-0001").endswith(": agreed on a call")
    assert line_of(prompt, "F-0002").endswith(
        "(decision, nobody ruled it): nobody made it")


def a_ticket(id="F-0007", kind="ticket"):
    return note(id, SCOPE, "an empty file is read as one line", kind=kind,
                why="" if kind == "ticket" else "it is a small change",
                more=["where: pkg/parse.py:3", "right: it is no line"]
                if kind == "ticket" else ["source: seq 2 worker.md"])


@pytest.mark.parametrize("kind", ["ticket", "nice-to-do"])
@pytest.mark.parametrize("task, whole", [
    (TASK, False), (TASK + ", and do F-0007", True),
    (TASK + ", but leave F-0007 alone", False)],
    ids=["beside", "named", "left alone"])
def test_a_ticket_is_named_by_its_number_and_comes_whole_when_asked_for(
        tmp_path, monkeypatch, fake_cli, kind, task, whole):
    put(tmp_path, SCOPE, CODE)
    put(tmp_path, "facts/pkg/parse.py.md", a_ticket(kind=kind))
    prompt = prompt_of(tmp_path, monkeypatch, fake_cli, task)
    under = prompt.split(brief.TICKETS_HEAD)[1]
    assert "an empty file is read as one line" in line_of(under, "F-0007")
    more = "right: it is no line" if kind == "ticket" \
        else "source: seq 2 worker.md"
    assert (more in under) is whole
    [line] = record()
    assert ("whole" in line["facts"][0]) is whole
    assert (brief.WHOLE_SAID in prompt) is not whole


def test_a_rule_the_request_names_by_its_number_comes_whole(
        tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    prompt = prompt_of(tmp_path, monkeypatch, fake_cli,
                       TASK + ", and hold to F-0001")
    assert prompt.count("source: run r-1") == 1
    assert "3: def parse(line):" in prompt
    assert ids_in(prompt) == ["F-0001", "F-0002"]


def test_a_whole_fact_there_is_no_room_for_comes_as_its_claim(tmp_path):
    [fact] = of(note("F-0001", SCOPE, "raise here", why="w" * 2500))
    fact.fields.append((brief.WHOLE, "yes"))
    text = section(tmp_path, [fact])
    assert line_of(text, "F-0001").endswith(": raise here")
    assert "www" not in text and brief.WHOLE_SAID in text


def test_what_the_record_counts_is_what_the_brief_shows(
        tmp_path, monkeypatch, fake_cli):
    a_place(tmp_path)
    prompt = prompt_of(tmp_path, monkeypatch, fake_cli)
    start = prompt.index(brief.FACTS_HEAD)
    end = prompt.index(brief.WHOLE_SAID) + len(brief.WHOLE_SAID)
    [line] = record()
    assert abs(line["chars"] - (end - start)) <= 2
    assert steps_of(the_folder())[0]["facts_attached"] == ["F-0001", "F-0002"]


def test_the_headers_still_stand_over_what_they_name(tmp_path):
    found = of(note("F-0001", SCOPE, "raise"),
               note("F-0002", SCOPE, "is it", kind="why",
                    label="investigation"),
               note("F-0003", SCOPE, "lost tab", kind="defect"),
               a_ticket(kind="nice-to-do"))
    lines = brief.Brief(tmp_path, ["planner.md"]).kept_facts(found)
    assert lines[-1] == brief.WHOLE_SAID
    assert headed(lines) == {
        brief.FACTS_HEAD: ["F-0001"], brief.OPEN_HEAD: ["F-0002"],
        brief.TROUBLE_HEAD: ["F-0003"], brief.TICKETS_HEAD: ["F-0007"]}
