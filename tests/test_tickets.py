"""each defect left beside the request is a ticket a run can be started on.

the runner writes it when the run got through: a small task spec with a
number, in the facts store under a kind of its own, one a defect however
often it is found while it stands, and every defect has one. the head's line
ends on the number, and one line gives the command; a task that is the number
alone is the ticket's text; the run that does it retires it; the retro may
not write it again, and no step is handed it by the files it names.
"""
import shutil
import sys
import types

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import factsguard
from agentweft.orchestrate import facts
from agentweft.runner import (besides, engine, front, loop, prompts, stops,
                              tickets, upkeep)

import test_already_broken as ab
import test_beside_request as br
import test_lead as tl

NL = chr(10)


@pytest.fixture
def place(tmp_path):
    root = tmp_path / "place"
    (root / "tests").mkdir(parents=True)
    (root / "reserved.py").write_text(br.RESERVED, encoding="utf-8")
    (root / "page.py").write_text("import reserved" + NL, encoding="utf-8")
    (root / "tests" / "test_reserved.py").write_text(
        "import reserved" + NL, encoding="utf-8")
    (root / "TASK.md").write_text(tl.SPEC, encoding="utf-8")
    return root


def defect(words="reserved books go by raw title", at="reserved.py:2",
           rules=("TASK.md:3",)):
    return {"defect": words, "fixed": False, "test": "", "rules": list(rules),
            "placed": [(at, at)] if at else [], "unplaced": []}


def store_of(root):
    return factsguard.Store(str(root))


def write(store, root, *found):
    """-> the words each line of the head ends on."""
    return [said for _, said, _ in tickets.write(
        store, [(f, ["planner"]) for f in found], root, "run-1")]


def live(root):
    return [f for f in facts.read(root) if f.kind == facts.TICKET
            and f.status == facts.LIVE]


def test_a_ticket_is_a_small_task_spec(place):
    assert write(store_of(place), place, defect()) == ["ticket F-0001"]
    [t] = live(place)
    assert tickets.task_of(t).split(NL) == [
        "ticket F-0001: reserved books go by raw title", "",
        "a small change of its own: put this right and nothing else.",
        'where: reserved.py:2 "return sorted(books)"',
        'the spec line it breaks: TASK.md:3 "mul(a, b) returns a times b"',
        'what right looks like: the spec holds there too: TASK.md:3 "mul(a,'
        ' b) returns a times b"',
        "how to show it red: a test of reserved.py:2 for that outcome, which"
        " fails on the code as it is and passes once it is right; tests that"
        " name the file: tests/test_reserved.py",
        "files a fix may reach, by their names in each other: reserved.py,"
        " page.py",
        "found in run run-1 by planner", ""]


def test_the_same_defect_writes_none_while_its_ticket_stands(place):
    store = store_of(place)
    write(store, place, defect())
    (place / "reserved.py").write_text("# moved" + NL + br.RESERVED,
                                       encoding="utf-8")
    again = [defect("said in other words", "reserved.py:3"),
             defect("reserved books go by title", "reserved.py:3", ())]
    assert write(store, place, *again) == [
        "its ticket already stands, F-0001, and these words are added to it",
        "its ticket already stands, F-0001"]
    [t] = live(place)
    assert t.all("also") == ["said in other words"]
    assert "also said of it: said in other words" in tickets.task_of(t)
    assert write(store, place, *again) == [
        "its ticket already stands, F-0001"] * 2
    assert write(store, place, defect("another", "reserved.py:3",
                                      ("TASK.md:1",))) == ["ticket F-0002"]


def test_another_fault_on_the_line_of_a_standing_ticket_is_another_ticket(
        place):
    store = store_of(place)
    write(store, place, defect())
    assert write(store, place, defect("listing(None) dies with a TypeError",
                                      rules=())) == ["ticket F-0002"]
    assert [t.claim for t in live(place)] == [
        "reserved books go by raw title",
        "listing(None) dies with a TypeError"]


def test_every_defect_of_a_run_gets_a_ticket_however_many(place):
    found = [defect("defect " + str(n), None, ()) for n in range(7)]
    assert write(store_of(place), place, *found) == [
        "ticket F-000" + str(n) for n in range(1, 8)]
    assert len(live(place)) == 7


def test_the_place_is_walked_once_for_all_the_tickets_of_a_run(
        place, monkeypatch):
    walked, real = [], facts.walk
    monkeypatch.setattr(facts, "walk", lambda *a: walked.append(a) or real(*a))
    store = store_of(place)
    found = [defect(), defect("the page is blank", "page.py:1", ()),
             defect("it is slow", None, ())]
    assert write(store, place, *found) == ["ticket F-000" + str(n)
                                           for n in (1, 2, 3)]
    assert len([a for a in walked if a[1] == place]) == 1
    assert dict((t.id, t.get("reach")) for t in live(place)) == {
        "F-0001": "reserved.py, page.py", "F-0002": "page.py",
        "F-0003": "not known"}
    del walked[:]
    write(store, place, *found)
    assert not [a for a in walked if a[1] == place]


def test_the_head_names_five_and_the_numbers_of_the_rest():
    lines = [({"ticket": "F-000" + str(n)}, "line " + str(n))
             for n in range(1, 8)]
    assert besides.first_few(lines) == [
        "line 1", "line 2", "line 3", "line 4", "line 5",
        "2 more, each in its ticket: F-0006, F-0007"]
    assert besides.first_few(lines[:5]) == [l for _, l in lines[:5]]
    lines[5] = ({"ticket": ""}, "no ticket holds it")
    assert besides.first_few(lines)[5:] == [
        "no ticket holds it", "1 more, each in its ticket: F-0007"]


def test_a_defect_that_cites_no_line_says_so_in_its_ticket(place):
    write(store_of(place), place, defect("it is slow", None, ()))
    [t] = live(place)
    assert t.get("where").startswith("no code line was cited")
    assert t.get("breaks") == "no spec line was cited"
    assert t.scopes == [facts.PROJECT] and not facts.project_wide(t)


SECRET = "AKIA" + "IOSFODNN7EXAMPLE"


@pytest.mark.parametrize("words, line, gone, kept", [
    ("it logs id_rsa", "    return 1", "id_rsa",
     "it logs (a credential file, left out)"),
    ("the key is in the code", '    KEY = "' + SECRET + '"', SECRET,
     "(the line is not quoted: it holds a token)"),
    ("the key " + SECRET + " is in the code", "    return 1", SECRET,
     "the key (a token, left out) is in the code"),
    ("the page goes to /" + "home/app/out.html for all", "    return 1", "/" + "home/",
     "the page goes to (a path on the machine, left out) for all"),
    ("it writes to the wrong disk", "    return '/tmp/x'", "/tmp/x",
     "(the line is not quoted: it holds a path on the machine)")],
    ids=["a credential file in the words", "a token on the line",
         "a token in the words", "a path in the words", "a path on the line"])
def test_what_no_fact_may_hold_is_left_out_and_the_ticket_is_written(
        place, words, line, gone, kept):
    (place / "reserved.py").write_text("def listing(books):" + NL + line + NL,
                                       encoding="utf-8")
    assert write(store_of(place), place, defect(words)) == ["ticket F-0001"]
    [t] = live(place)
    whole = NL.join(t.lines()) + tickets.task_of(t)
    assert gone not in whole and kept in whole
    assert "reserved.py:2" in t.get("where")


def test_a_task_that_is_the_number_alone_is_the_ticket(place):
    write(store_of(place), place, defect())
    for asked in ("F-0001", "ticket f-1.", " F-1 ", "F0001"):
        assert tickets.taken(asked, lambda: place).startswith(
            "ticket F-0001: reserved books")
    for asked in (None, "", "do F-0001 and more", "F1", "#1"):
        assert tickets.taken(asked, None) == asked
    with pytest.raises(ValueError, match="F-0009 is no ticket"):
        tickets.taken("F-0009", lambda: place)


def test_a_closed_ticket_is_no_task_and_its_defect_can_be_found_again(place):
    store = store_of(place)
    write(store, place, defect())
    store.status("F-0001", facts.RETIRED, "retired",
                 "2026-01-02 done in run run-2")
    assert live(place) == []
    with pytest.raises(ValueError, match="F-0001 is retired: 2026-01-02 done"
                                         " in run run-2"):
        tickets.taken("F-0001", lambda: place)
    assert write(store, place, defect()) == ["ticket F-0002"]


def test_no_step_is_handed_a_ticket_by_the_file_it_names(place):
    write(store_of(place), place, defect())
    assert facts.handed(place, ["reserved.py"]) == []


@pytest.mark.parametrize("kind, source, refused", [
    ("nice-to-do", 'evidence: reserved.py:2-2 "return sorted(books)"', True),
    ("defect", 'evidence: reserved.py:1-2 "def listing(books):"', True),
    ("nice-to-do", 'evidence: reserved.py:1-1 "def listing(books):"', False),
    ("why", 'evidence: reserved.py:2-2 "return sorted(books)"', False),
    ("nice-to-do", "", False)])
def test_the_retro_may_not_write_it_again(place, kind, source, refused):
    if source:
        assert upkeep.cite_of(source) is not None
    store = store_of(place)
    write(store, place, defect())
    why = upkeep.already_ticket(store, {"kind": kind, "source": source})
    assert bool(why) is refused
    assert not refused or "F-0001" in why


@pytest.mark.parametrize("value, said", [
    ("a place", '"a place"'), ("p&q", '"p&q"'), ("$HOME/p", "'$HOME/p'"),
    ("C:\\a b\\p", '"C:/a b/p"'), ("sub/p", "sub/p"),
    (chr(0xE9) + "t", '"' + chr(0xE9) + 't"')])
def test_the_command_quotes_a_path_for_the_shell_it_is_typed_in(value, said):
    assert tickets.command("F-0001", "fix-with-test", [
        ("--flows", "f"), ("--workdir", value), ("--project", "")]) == (
            "agentweft fix-with-test --task F-0001 --flows f --workdir "
            + said)


def test_a_feature_run_ends_with_a_ticket_for_each_and_one_command(
        tmp_path, monkeypatch):
    _, _, code, folder, where = br.feature(tmp_path, monkeypatch)
    assert code == stops.EXIT_OK
    said = br.lines(folder)
    assert [t.id for t in live(where)] == ["F-0001", "F-0002"]
    for n, line in enumerate(said[:2], 1):
        assert "; ticket F-000" + str(n) + " (" in line
        assert "agentweft" not in line
    assert said[2:] == ["- " + front.TAKE_UP + tickets.command(
        "F-0001", "fix-with-test", [("--flows", tl.FLOWS.resolve()),
                                    ("--workdir", where.resolve())])]


def test_a_carried_on_run_still_names_its_place_in_the_command(tmp_path,
                                                               monkeypatch):
    _, _, code, first, where = br.feature(
        tmp_path, monkeypatch, worker=br.page(tl.NEEDS, br.UNSORTED),
        reviewer=tl.OK, lead="ESCALATE: the operator's call" + NL)
    assert code == stops.EXIT_STOP
    monkeypatch.setattr(sys, "argv", [
        "run.py", "build-feature", "--force", "--flows", str(tl.FLOWS),
        "--resume", first.name, "--answer", "keep"])
    engine.main()
    [again] = [p for p in (tmp_path / "runs").iterdir()
               if p.is_dir() and p != first]
    assert "--workdir " + tickets.quoted(str(where.resolve())) \
        in br.lines(again)[-1]


def test_two_faults_on_one_line_are_two_tickets_and_no_words_are_lost(
        tmp_path, monkeypatch):
    raw = "reserved books go by raw title, against TASK.md:3, at reserved.py:2"
    dies = "listing(None) dies with a TypeError, at reserved.py:2"
    sold = "sold ones are listed too, against TASK.md:3, reserved.py:2"
    _, _, code, folder, where = br.feature(
        tmp_path, monkeypatch, plan=br.page(tl.PLAN, raw),
        worker=br.page(tl.WORKER, dies), reviewer=br.page(tl.OK, sold))
    assert code == stops.EXIT_OK
    said = NL.join(br.lines(folder))
    held = [NL.join(t.lines()) for t in live(where)]
    assert len(held) == 2
    assert raw in held[0] and sold in held[0] and dies in held[1]
    assert raw in said and dies in said and besides.IN_TICKET in said


@pytest.mark.parametrize("only, flow", [
    (["build-feature"], "build-feature"), (["code-review"], ""),
    (["code-review", "build-feature"], "build-feature")])
def test_the_command_names_a_flow_that_takes_a_task_and_can_fix(
        tmp_path, monkeypatch, only, flow):
    for name in only:
        shutil.copytree(tl.FLOWS / name, tmp_path / "flows" / name)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    run = types.SimpleNamespace(flow="code-review", workdir=str(tmp_path),
                                project=None)
    assert loop.takes_up(run) == flow
    assert (flow or tickets.NO_FLOW) in loop.take_up(run, "F-0001")


def test_a_stopped_run_writes_none_yet(tmp_path, monkeypatch):
    _, _, code, folder, where = br.feature(
        tmp_path, monkeypatch, worker=br.page(
            tl.NEEDS, br.UNSORTED), reviewer=tl.OK)
    assert code == stops.EXIT_STOP
    assert tickets.WHEN_DONE in br.left(folder)[0]
    assert live(where) == []


def test_a_fix_run_started_on_a_ticket_is_handed_it_and_retires_it(
        tmp_path, monkeypatch):
    monkeypatch.setattr(tl, "BEFORE", ab.BROKEN)
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / "calc.py").write_text(ab.BROKEN, encoding="utf-8")
    (seed / "TASK.md").write_text(tl.SPEC, encoding="utf-8")
    write(store_of(seed), seed, defect("add takes away", "calc.py:2"))
    (tmp_path / "project" / "facts").mkdir(parents=True)
    held = [(p.relative_to(seed).as_posix(), p.read_text(encoding="utf-8"))
            for p in (seed / "facts").rglob("*.md")]
    test = ("def test_add():" + NL + "    from calc import add" + NL + NL
            + "    assert add(2, 1) == 3" + NL)
    asked, prompts, code, _, where = tl.run_it(
        tmp_path, monkeypatch, "fix-with-test",
        {"worker.md": [br.page(tl.TESTER.replace("test_mul", "test_add"))],
         "patcher.md": [br.page(tl.WORKER)]},
        {"worker.md": [("tests/test_add.py", test)],
         "patcher.md": [("calc.py", ab.BROKEN.replace("a - b", "a + b"))]},
        task="F-0001", start=held)
    assert code == stops.EXIT_OK
    assert "ticket F-0001: add takes away" in prompts[0]
    [t] = [f for f in facts.read(where) if f.id == "F-0001"]
    assert t.status == facts.RETIRED and "done in run" in t.get("retired")
