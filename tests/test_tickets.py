"""each defect left beside the request is a ticket a run can be started on.

the runner writes it when the run got through: a small task spec with a
number, in the facts store under a kind of its own, one a defect however
often it is found while it stands, five a run at most. the head's line ends
on the number and the command; a task that is the number alone is the
ticket's text; the run that does it retires it; the retro may not write it
again, and no step is handed it by the files it names.
"""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import factsguard
from agentweft.orchestrate import facts
from agentweft.runner import stops, tickets, upkeep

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
    return tickets.write(store, [(f, ["planner"]) for f in found], root,
                         "run-1", lambda fid: "start " + fid)


def live(root):
    return [f for f in facts.read(root) if f.kind == facts.TICKET
            and f.status == facts.LIVE]


def test_a_ticket_is_a_small_task_spec(place):
    assert write(store_of(place), place, defect()) == [
        "ticket F-0001: start F-0001"]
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
             defect("with no spec line", "reserved.py:3", ())]
    assert write(store, place, *again) == [
        "its ticket already stands, F-0001: start F-0001"] * 2
    assert write(store, place, defect("another", "reserved.py:3",
                                      ("TASK.md:1",)))[0].startswith("ticket")
    assert len(live(place)) == 2


def test_a_run_writes_five_at_most_and_says_which_it_left(place):
    found = [defect("defect " + str(n), None, ()) for n in range(7)]
    said = write(store_of(place), place, *found)
    assert [s.split(":")[0] for s in said] == [
        "ticket F-000" + str(n) for n in range(1, 6)] + ["no ticket"] * 2
    assert "5 at most" in said[-1]
    assert len(live(place)) == 5


def test_a_defect_that_cites_no_line_says_so_in_its_ticket(place):
    write(store_of(place), place, defect("it is slow", None, ()))
    [t] = live(place)
    assert t.get("where").startswith("no code line was cited")
    assert t.get("breaks") == "no spec line was cited"
    assert t.scopes == [facts.PROJECT] and not facts.project_wide(t)


def test_words_that_hold_a_secret_write_no_ticket(place):
    [said] = write(store_of(place), place, defect("it logs id_rsa"))
    assert said == "no ticket: its claim holds a credential file"
    assert live(place) == []


def test_a_task_that_is_the_number_alone_is_the_ticket(place):
    write(store_of(place), place, defect())
    for asked in ("F-0001", "ticket f-1.", " F-1 "):
        assert tickets.taken(asked, lambda: place).startswith(
            "ticket F-0001: reserved books")
    for asked in (None, "", "do F-0001 and more"):
        assert tickets.taken(asked, None) == asked
    with pytest.raises(ValueError, match="F-0009 is no ticket"):
        tickets.taken("F-0009", lambda: place)


def test_the_run_started_on_it_retires_it_and_it_can_be_found_again(place):
    store = store_of(place)
    write(store, place, defect())
    text = tickets.taken("F-0001", lambda: place)
    assert tickets.done(store, "another task, F-0001", "run-2", "d") == ""
    assert tickets.done(store, text, "run-2", "2026-01-02") == "F-0001"
    assert live(place) == []
    with pytest.raises(ValueError, match="F-0001 is retired: 2026-01-02 done"
                                         " in run run-2"):
        tickets.taken("F-0001", lambda: place)
    assert write(store, place, defect()) == ["ticket F-0002: start F-0002"]


def test_no_step_is_handed_a_ticket_by_the_file_it_names(place):
    write(store_of(place), place, defect())
    assert facts.handed(place, ["reserved.py"]) == []


@pytest.mark.parametrize("kind, source, refused", [
    ("nice-to-do", 'evidence: reserved.py:2-2 "return sorted(books)"', True),
    ("defect", 'evidence: reserved.py:1-2 "def reserved(books):"', True),
    ("nice-to-do", 'evidence: reserved.py:1-1 "def reserved(books):"', False),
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


def test_the_command_takes_the_fix_flow_and_the_run_s_own_flags():
    argv = ["agentweft", "build-feature", "--workdir", "a place", "--task",
            "x", "--flows", "f"]
    assert tickets.command("F-0001", argv, ["fix-with-test"]) == (
        'agentweft fix-with-test --task F-0001 --flows f --workdir "a place"')
    assert tickets.command("F-0001", argv).startswith(
        "agentweft build-feature --task F-0001")


def test_a_feature_run_ends_with_a_ticket_for_each_and_the_command(
        tmp_path, monkeypatch):
    _, _, code, folder, where = br.feature(tmp_path, monkeypatch)
    assert code == stops.EXIT_OK
    said = br.left(folder)
    assert [t.id for t in live(where)] == ["F-0001", "F-0002"]
    for n, line in enumerate(said, 1):
        assert "ticket F-000" + str(n) + ": agentweft fix-with-test --task" \
            " F-000" + str(n) in line
    tl.git(where, "add", "facts")
    tl.git(where, "commit", "-q", "-m", "tickets")
    print(tickets.task_of(live(where)[0]))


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
