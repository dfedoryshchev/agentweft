"""a question is a start-test question only where it names a test: a test id
of a file the run started with, a cite with a line inside a test there, or a
test module named whole. a fixture's lines, a helper, `conftest.py` or
`__init__.py` name no test, so the lead is asked and the head says, observed
only, what the question named; a change the lead's answer then makes to such
a file is held by the test-edits check. a cite past a file's end, a file
that cannot be read back or does not parse, and a data file of the test tree
stay held. one reader (`start_tests`) for every entry of a question: another
step's NEEDS, the lead's decision of it, the lead's own question and its new
answer after a hand-back."""
import json
import subprocess
import sys
import types

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import snapshot
from agentweft.runner import asking, front, stops

import test_spec_files as sf

NL = chr(10)
LEAD = "planner.md"
FIXTURES = NL.join([
    "import pytest",
    "",
    "",
    "@pytest.fixture",
    "def names():",
    "    return ['b', 'a']",
    "",
    "",
    "@pytest.fixture",
    "def more(names):",
    "    return names + ['c']",
    ""])
CLI = NL.join([
    "import pytest",
    "",
    "",
    "@pytest.fixture",
    "def rows():",
    "    return [1, 2]",
    "",
    "",
    "def test_one(rows):",
    "    assert rows == [1, 2]",
    "",
    "",
    "class TestGroup:",
    "    def test_two(self):",
    "        assert True",
    "",
    "",
    "@pytest.mark.parametrize('case', ['a b', 'c'])",
    "def test_cases(case):",
    "    assert case",
    ""])
CAFE = "tests/test_caf" + chr(0xE9) + ".py"
FILES = {
    "TASK.md": sf.SPEC,
    "report.py": sf.SORTED,
    "tests/conftest.py": FIXTURES,
    "tests/sub/conftest.py": FIXTURES,
    "tests/test_cli.py": CLI,
    "tests/helpers/util.py": "def helper():" + NL + "    return 1" + NL,
    "tests/__init__.py": "",
    "tests/data/input.csv": "id,name" + NL + "1,a" + NL,
    "tests/test_made.py": "for n in range(2):" + NL
    + "    globals()['test_%d' % n] = lambda: None" + NL,
    "tests/x.test.ts": "it('works', () => {});" + NL,
    "tests/XTests.cs": "class XTests {}" + NL,
    "tests/x_test.go": "package x" + NL,
    "tests/test_broken.py": "def test_x(:" + NL + "    pass" + NL,
    CAFE: "def test_name():" + NL + "    assert True" + NL,
    "tests/test_gone.py": "def test_gone():" + NL + "    assert True" + NL,
}


def git(where, *args):
    return subprocess.run(["git", "-C", str(where)] + list(args),
                          capture_output=True, text=True, check=True).stdout


def a_place(where, files=FILES):
    where.mkdir(parents=True)
    git(where, "init", "-q")
    git(where, "config", "user.email", "t@t")
    git(where, "config", "user.name", "t")
    git(where, "config", "commit.gpgsign", "false")
    git(where, "config", "core.quotepath", "false")
    for rel, text in files.items():
        (where / rel).parent.mkdir(parents=True, exist_ok=True)
        (where / rel).write_text(text, encoding="utf-8")
    git(where, "add", ".")
    git(where, "commit", "-qm", "start")
    return where


@pytest.fixture
def started(tmp_path):
    """-> a run on a place with a start snapshot, then a test file the run
    added and a start test file the run deleted."""
    place = a_place(tmp_path / "p")
    start = snapshot.take(place)
    (place / "tests" / "test_new.py").write_text(
        "def test_new():" + NL + "    assert True" + NL, encoding="utf-8")
    (place / "tests" / "test_gone.py").unlink()
    return a_run(place, start)


def a_run(place, start):
    return types.SimpleNamespace(workdir=place, start=start, lead=LEAD,
                                 led={}, task_text="", kept=None,
                                 spec_line_covered=None,
                                 rule=lambda *a, **k: None,
                                 rulings=lambda: [])


ID = "tests/test_cli.py::test_one"
SHAPES = [
    ("tests/test_cli.py::test_one", ["tests/test_cli.py"], [], []),
    ("tests/test_cli.py::TestGroup::test_two", ["tests/test_cli.py"], [], []),
    ("tests/test_cli.py::test_cases[a b]", ["tests/test_cli.py"], [], []),
    ("tests/test_cli.py::test_one?", ["tests/test_cli.py"], [], []),
    ("tests/test_cli.py::test_one:", ["tests/test_cli.py"], [], []),
    ("tests/test_cli.py::TestGroup::test_two!", ["tests/test_cli.py"], [],
     []),
    ("tests/test_cli.py::test_cases[c]?", ["tests/test_cli.py"], [], []),
    ("tests/test_cli.py::TestGroup", ["tests/test_cli.py"], [], []),
    ("tests/test_cli.py::TestGroup?", ["tests/test_cli.py"], [], []),
    ("tests/test_cli.py::[x]", ["tests/test_cli.py"], [], []),
    ("tests/test_cli.py::test_the_run_added?", [], [],
     ["tests/test_cli.py::test_the_run_added"]),
    ("tests/test_cli.py::TestOther", [], [],
     ["tests/test_cli.py::TestOther"]),
    ("tests/test_cli.py:10", ["tests/test_cli.py"], [ID], []),
    ("tests/test_cli.py:4-6", [], [], ["tests/test_cli.py:4-6"]),
    ("tests/test_cli.py:5-9", ["tests/test_cli.py"], [], []),
    ("tests/test_cli.py:18", ["tests/test_cli.py"],
     ["tests/test_cli.py::test_cases"], []),
    ("tests/test_cli.py", ["tests/test_cli.py"], [], []),
    ("tests/test_cli.py:99", ["tests/test_cli.py"], [], []),
    ("tests/test_cli.py::test_the_run_added", [], [],
     ["tests/test_cli.py::test_the_run_added"]),
    ("conftest.py", [], [], ["tests/conftest.py", "tests/sub/conftest.py"]),
    ("tests/conftest.py:5", [], [], ["tests/conftest.py:5"]),
    ("tests/conftest.py:44-51", [], [], ["tests/conftest.py:44-51"]),
    ("tests/sub/conftest.py:1", [], [], ["tests/sub/conftest.py:1"]),
    ("tests/helpers/util.py", [], [], ["tests/helpers/util.py"]),
    ("tests/__init__.py", [], [], ["tests/__init__.py"]),
    ("tests/data/input.csv", ["tests/data/input.csv"], [], []),
    ("tests/test_made.py", ["tests/test_made.py"], [], []),
    ("tests/test_made.py:2", ["tests/test_made.py"], [], []),
    ("tests/x.test.ts", ["tests/x.test.ts"], [], []),
    ("tests/XTests.cs", ["tests/XTests.cs"], [], []),
    ("tests/x_test.go", ["tests/x_test.go"], [], []),
    ("tests/test_broken.py:1", ["tests/test_broken.py"], [], []),
    ("tests/test_gone.py", ["tests/test_gone.py"], [], []),
    ("tests/test_new.py", [], [], []),
    ("TESTS/TEST_CLI.PY::test_one", ["tests/test_cli.py"], [], []),
    ("tests\\test_cli.py::test_one", ["tests/test_cli.py"], [], []),
    ("./tests/test_cli.py:10", ["tests/test_cli.py"], [ID], []),
    ("tests\\conftest.py:5", [], [], ["tests/conftest.py:5"]),
    (CAFE, [CAFE], [], []),
    ("test_caf" + chr(0xE9) + ".py:1", [CAFE],
     [CAFE + "::test_name"], []),
]


@pytest.mark.parametrize("text, files, ids, dropped", SHAPES,
                         ids=[s[0] for s in SHAPES])
def test_a_start_test_is_read_from_a_test_s_identity(started, text, files,
                                                     ids, dropped):
    said = "the question turns on " + text + " as it is"
    assert asking.start_tests(started, [said]) == (files, ids)
    seen = []
    asking.start_tests(started, [said], seen)
    assert seen == dropped


def test_an_absolute_path_is_read_as_its_place_path(started):
    named = str(started.workdir / "tests" / "conftest.py") + ":5"
    assert asking.start_tests(started, [named]) == ([], [])
    named = str(started.workdir / "tests" / "test_cli.py") + ":10"
    assert asking.start_tests(started, [named]) == (["tests/test_cli.py"],
                                                    [ID])


@pytest.mark.parametrize("text, held", [
    ("tests/test_cli.py", True),
    ("tests/test_cli.py:5", True),
    ("TESTS/TEST_CLI.PY", True),
    ("tests/x.test.ts", True),
    ("tests/data/input.csv", True),
    ("tests/conftest.py:44-51", False),
    ("tests\\helpers\\util.py", False),
    ("tests/__init__.py", False),
])
def test_with_no_snapshot_a_support_file_name_is_no_test(tmp_path, text,
                                                         held):
    run = a_run(a_place(tmp_path / "p"), None)
    files, _ = asking.start_tests(run, [text])
    assert bool(files) is held


CALLERS = ["needs", "decided", "each", "own", "departs"]


def through(run, caller, text):
    """-> what goes to the operator, or "", for `text` reaching the reader
    through one of its callers."""
    asked = "NEEDS: should the run go on? it turns on " + text
    if caller == "needs":
        return asking.needs_risk(run, "worker.md", asked, asked)[0]
    if caller == "decided":
        return asking.decided_risk(run, "worker.md", asked,
                                   "go on as it is", "because " + text)[0]
    if caller == "each":
        run.budget = types.SimpleNamespace(ahead=lambda n: None)
        out = sf_handoff("DECIDED 1: go on as it is" + NL + "why: because "
                         + text + NL + "DECIDED 2: keep it" + NL
                         + "why: nothing turns on it" + NL)
        said = asking.each_to_lead(run, "worker.md", "NEEDS: 1. go on?" + NL
                                   + "NEEDS: 2. keep it?", {}, "w", None,
                                   out)[2]
        return said + NL + (out.meta.get("passed") or "")
    if caller == "own":
        out = sf_handoff(NL.join([
            "- behaviour: a behaviour of the plan", "  file: report.py",
            "  spec: nothing in the spec", "", "HANDOFF", "DID:",
            "- planned it", "QUESTION: should the run go on?",
            "SETTLED BY: " + text, "RECOMMEND: go on as it is",
            "SIZE: one line", "END HANDOFF"]))
        return asking.lead_parks(run, LEAD, out)[0]
    return asking.risk_of(run, LEAD, asked, [], "go on as it is", "",
                          ["go on as it is", "because " + text], "")[0]


def sf_handoff(text):
    from agentweft.runner.handoff import Handoff
    return Handoff(LEAD, text)


@pytest.mark.parametrize("caller", CALLERS)
@pytest.mark.parametrize("text, held", [
    ("tests/test_cli.py::test_one", True),
    ("tests/test_cli.py:10", True),
    ("tests/test_cli.py", True),
    ("tests/conftest.py:44-51", False),
    ("tests/test_cli.py:4-6", False),
    ("tests/helpers/util.py", False),
])
def test_every_entry_of_a_question_reads_it_the_same(started, caller, text,
                                                     held):
    said = through(started, caller, text)
    assert ("a test the run started with" in said) is held, said
    if caller != "departs":
        seen = list(getattr(started, "held_seen", None) or ())
        assert bool(seen) is not held
        assert all(s.label == front.WOULD_HOLD for s in seen)


def test_a_question_not_held_for_a_support_file_is_said_once(started,
                                                             capsys):
    asked = "NEEDS: the fixtures clash (tests/conftest.py:44-51)"
    for _ in range(2):
        assert asking.needs_risk(started, "worker.md", asked, asked) == (
            "", None)
    said = ("worker.md's question to planner.md names tests/conftest.py:44-51,"
            " which the run started with and which holds no test there")
    assert started.held_seen == [said]
    assert started.sibling_seen == [said]
    assert capsys.readouterr().out.count(said) == 1
    assert front.Observed(started.sibling_seen[0],
                          front.WOULD_STOP).label == front.WOULD_HOLD


def test_an_id_the_start_file_never_had_is_said_as_no_start_test(started):
    asked = "NEEDS: should tests/test_cli.py::test_the_run_added change?"
    assert asking.needs_risk(started, "worker.md", asked, asked) == ("", None)
    assert started.held_seen == [
        "worker.md's question to planner.md names"
        " tests/test_cli.py::test_the_run_added, a test the run did not start"
        " with"]


def test_a_split_beside_a_needs_naming_a_support_file_still_parks(started):
    started.task_text = "add --sep. it keeps commas the default."
    asked = "NEEDS: the fixtures clash (tests/conftest.py:44-51)"
    output = asked + NL + ('SPLIT: the request "keeps commas the default"'
                           " reads as the default, or as the only form")
    said, _ = asking.needs_risk(started, "worker.md", asked, output)
    assert said.startswith(asked)
    assert "SPLIT: " in said


# the shipped shape: a flow whose lead is the planner


ASKS = ("NEEDS: tests/test_count.py::test_count cannot pass as written."
        " Should it get its own names? The `names` and `more` fixtures share"
        " one list (tests/conftest.py:4-11)." + NL)
TESTER_FIX = ("DECIDED: the tester gives test_count its own list; the code"
              " does not change" + NL + "why: the fixtures share one list"
              " (tests/conftest.py:4-11), and TASK.md:3 is as it was" + NL)
FIXTURES_FIX = ("DECIDED: change the `more` fixture in tests/conftest.py:9-11"
                " so it copies the list" + NL + "why: the fixtures share one"
                " list" + NL)
COPIED = FIXTURES.replace("names + ['c']", "list(names) + ['c']")


def lead_flow(tmp_path):
    sf.a_flow(tmp_path, "build", "  - role: planner" + NL
              + "    prompt: planner.md" + NL + "    writes: none" + NL
              + sf.TESTER + sf.WORKER + "lead: planner" + NL)
    (tmp_path / "flows" / "build" / "planner.md").write_text(
        "# planner" + NL + NL + "plan it." + NL, encoding="utf-8")


def asked_the_lead(tmp_path, monkeypatch, asks, decided, writes):
    """-> (exit code, steps called, the run's folder): the worker asks
    `asks`, the lead decides `decided`, and each later go of the worker
    writes `writes`."""
    place = a_place(tmp_path / "repo", {
        "TASK.md": sf.SPEC, "report.py": sf.SORTED, "conftest.py": "",
        "tests/conftest.py": FIXTURES, "tests/test_report.py": sf.BASELINE})
    lead_flow(tmp_path)
    does = {"planner.md": [({}, "- report.py: count" + NL), ({}, decided)],
            "tester.md": ({"tests/test_count.py": sf.COUNT},
                          sf.TESTER_SAID),
            "worker.md": [({}, asks), (writes, sf.WORKER_SAID)]}
    code, called = sf.running(tmp_path, monkeypatch, place, does, False)
    return code, called, sf.folders()[-1]


def test_a_workers_question_naming_a_fixture_file_goes_to_the_lead(
        tmp_path, monkeypatch):
    code, called, folder = asked_the_lead(tmp_path, monkeypatch, ASKS,
                                          TESTER_FIX,
                                          {"report.py": sf.COUNTED})
    assert called == ["planner.md", "tester.md", "worker.md", "planner.md",
                      "worker.md"]
    assert code == 0
    head = (folder / "handoff.md").read_text(encoding="utf-8")
    assert front.WOULD_HOLD in head
    assert ("worker.md's question to planner.md names tests/conftest.py:4-11,"
            " which the run started with and which holds no test there"
            in head)
    assert not (folder / "question.md").exists()


def test_a_decision_to_change_the_fixtures_stands_and_the_edit_is_held(
        tmp_path, monkeypatch):
    code, called, folder = asked_the_lead(
        tmp_path, monkeypatch, ASKS, FIXTURES_FIX,
        {"report.py": sf.COUNTED, "tests/conftest.py": COPIED})
    assert called[:4] == ["planner.md", "tester.md", "worker.md",
                          "planner.md"]
    assert called[4:] and set(called[4:]) == {"worker.md"}
    assert code == stops.EXIT_STOP
    question = (folder / "question.md").read_text(encoding="utf-8")
    assert question.startswith("NEEDS: worker.md changed a test the run"
                               " started with")
    assert "- tests/conftest.py - the code its tests share" in question
    decided = (tmp_path / "repo" / "decisions.md").read_text(encoding="utf-8")
    assert "change the `more` fixture in tests/conftest.py:9-11" in decided


def test_a_workers_question_naming_a_start_test_module_parks_unasked(
        tmp_path, monkeypatch):
    code, called, folder = asked_the_lead(
        tmp_path, monkeypatch,
        "NEEDS: should the report keep its order, or should"
        " tests/test_report.py be removed?" + NL, TESTER_FIX,
        {"report.py": sf.COUNTED})
    assert called == ["planner.md", "tester.md", "worker.md"]
    assert code == stops.EXIT_STOP
    question = (folder / "question.md").read_text(encoding="utf-8")
    assert "- tests/test_report.py - a test the run started with" in question
    kept = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert kept["stopped"]["runner"]["tests"] == ["tests/test_report.py"]


def test_a_workers_question_naming_a_start_test_by_id_parks_unasked(
        tmp_path, monkeypatch):
    code, called, folder = asked_the_lead(
        tmp_path, monkeypatch,
        "NEEDS: the report cannot keep its order and count. Should I change"
        " tests/test_report.py::test_alphabetical?" + NL, TESTER_FIX,
        {"report.py": sf.COUNTED})
    assert called == ["planner.md", "tester.md", "worker.md"]
    assert code == stops.EXIT_STOP
    question = (folder / "question.md").read_text(encoding="utf-8")
    assert "- tests/test_report.py - a test the run started with" in question
