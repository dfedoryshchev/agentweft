"""start tests a step changed, after the operator's `you decide`.

once the operator has handed the call back in a run, the flow's lead may
let a start test a step changed stand: the test-edits check's question goes
to one go of the lead, which picks `override` or `put them back`, word for
word, with a why. `override` goes on record as the lead's, each test named
with its diff, and the head prints those tests first. with no `you decide`
in the run the check still parks for the operator's `override:`, as does a
pick the program cannot read.
"""
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.orchestrate import decisions
from agentweft.runner import ruling, stops

from test_test_edits import (COUNT, COUNTED, LOOSER, WORKER_SAID, folders,
                             module, read, running)
from test_you_decide_picks import (FILE, OTHER_ID, OTHER_LOOSE, TEST_Q,
                                   TEST_REC, page, start_test_parked)

NL = chr(10)
LETS = ("DECIDED: override" + NL + "why: the count makes the order of"
        " test_other's list moot" + NL)


def changed_beside(tmp_path, monkeypatch, lead_says):
    place, first, does = start_test_parked(tmp_path, monkeypatch)
    does["planner.md"] = [({}, page(TEST_Q, TEST_REC)), ({}, lead_says)]
    does["worker.md"] = ({"report.py": COUNTED,
                          FILE: module(LOOSER, OTHER_LOOSE, COUNT)},
                         WORKER_SAID)
    code, called = running(tmp_path, monkeypatch, place, does, False,
                           "--resume", first.name, "--answer", "you decide")
    return place, code, called


def test_under_you_decide_the_lead_lets_a_changed_start_test_stand(
        tmp_path, monkeypatch):
    place, code, called = changed_beside(tmp_path, monkeypatch, LETS)
    leg = folders()[-1]
    assert code == 0, read(leg / "why.md")
    assert called.count("planner.md") == 2, called
    [let] = [d for d in decisions.read(place)
             if d.decided.startswith(ruling.LEAD_LET_HEAD)]
    assert OTHER_ID in let.why
    assert "-    assert listed(['c']) == ['c']" in let.why
    assert "+    assert len(listed(['c'])) == 1" in let.why
    assert "the count makes the order" in let.why
    head = read(leg / "handoff.md").split(NL)
    first = next(i for i, l in enumerate(head) if l.startswith("## "))
    assert head[first] == "## start tests the lead let change", head[:12]
    assert any(OTHER_ID in l for l in head[first:first + 4])
    assert "each covered by a ruling" in read(leg / "gates.md")


def test_under_you_decide_a_lead_that_puts_them_back_leaves_the_park(
        tmp_path, monkeypatch):
    place, code, _ = changed_beside(
        tmp_path, monkeypatch, "DECIDED: put them back" + NL + "why: the"
        " list order still holds" + NL)
    assert code == stops.exit_code(stops.PARKED)
    question = read(folders()[-1] / "question.md")
    assert "- " + OTHER_ID + " - changed" in question
    assert "put them back" in question
    assert not [d for d in decisions.read(place)
                if d.decided.startswith(ruling.LEAD_LET_HEAD)]


def test_under_you_decide_an_unread_pick_leaves_the_park(tmp_path,
                                                         monkeypatch):
    place, code, _ = changed_beside(tmp_path, monkeypatch,
                                    "DECIDED: maybe" + NL + "why: either" + NL)
    assert code == stops.exit_code(stops.PARKED)
    assert "- " + OTHER_ID + " - changed" in read(folders()[-1]
                                                   / "question.md")
    assert not [d for d in decisions.read(place)
                if d.decided.startswith(ruling.LEAD_LET_HEAD)]


E = chr(233)
WAS = ("import pytest" + NL + NL + NL + "@pytest.fixture" + NL
       + "def value():" + NL + "    return 3" + NL + NL + NL
       + "def test_a(value):" + NL + "    assert value == 3" + NL + NL + NL
       + "@pytest.mark.parametrize('n', [1, 2])" + NL + "def test_b(n):" + NL
       + "    assert n > 0" + NL + NL + NL + "class TestC:" + NL
       + "    def test_c(self):" + NL + "        assert 'e' == 'e'" + NL)
NAME = "tests/test_a.py"
SHAPES = {
    "a decorator added": (NAME + "::test_a", WAS.replace(
        "def test_a(value):", "@pytest.mark.skip" + NL + "def test_a(value):"),
        "+@pytest.mark.skip"),
    "parametrize cases cut": (NAME + "::test_b", WAS.replace("[1, 2]", "[1]"),
                              "+@pytest.mark.parametrize('n', [1])"),
    "a fixture, an item of the file": (NAME, WAS.replace(
        "    return 3", "    return None"), "+    return None"),
    "a class method": (NAME + "::TestC::test_c", WAS.replace(
        "'e' == 'e'", "True"), "+        assert True"),
    "non-ascii": (NAME + "::TestC::test_c", WAS.replace(
        "'e' == 'e'", "'" + E + "' == 'e'"),
        "+        assert '" + E + "' == 'e'"),
    "crlf": (NAME + "::test_a", WAS.replace(
        "assert value == 3", "assert value").replace(NL, "\r" + NL),
        "+    assert value"),
}


def test_a_test_s_diff_holds_every_change_its_check_reads():
    from agentweft.guardrails import testedits

    for label, (test, now, line) in SHAPES.items():
        edit = testedits._python(NAME, WAS, now)
        edit.was, edit.now = WAS, now
        assert test in [t for t, _ in edit.items], label
        diff = testedits.diff_of(edit, test)
        assert line in diff.split(NL), (label, diff)


def test_a_cover_on_one_decorator_does_not_hold_for_the_next():
    from agentweft.guardrails import testedits

    test = NAME + "::test_a"
    diffs = []
    for mark in ("@pytest.mark.skip", "@pytest.mark.filterwarnings('error')"):
        now = WAS.replace("def test_a(value):",
                          mark + NL + "def test_a(value):")
        edit = testedits._python(NAME, WAS, now)
        edit.was, edit.now = WAS, now
        diffs.append(testedits.diff_of(edit, test))
    assert all(diffs) and diffs[0] != diffs[1]


def test_an_unparsed_file_is_its_whole_file_s_diff():
    from agentweft.guardrails import testedits

    now = WAS + "def broken(:" + NL
    edit = testedits._python(NAME, WAS, now)
    edit.was, edit.now = WAS, now
    assert edit.items == [(NAME, testedits.UNPARSED)]
    assert "+def broken(:" in testedits.diff_of(edit, NAME).split(NL)


def test_with_no_you_decide_the_lead_is_never_asked(tmp_path, monkeypatch):
    place, first, does = start_test_parked(tmp_path, monkeypatch)
    does["planner.md"] = [({}, page(TEST_Q, TEST_REC)), ({}, LETS)]
    does["worker.md"] = ({"report.py": COUNTED,
                          FILE: module(LOOSER, OTHER_LOOSE, COUNT)},
                         WORKER_SAID)
    code, called = running(tmp_path, monkeypatch, place, does, False,
                           "--resume", first.name, "--answer",
                           "loosen it to the length only")
    assert code == stops.exit_code(stops.PARKED)
    assert called.count("planner.md") <= 1, called
    assert not [d for d in decisions.read(place)
                if d.decided.startswith(ruling.LEAD_LET_HEAD)]
