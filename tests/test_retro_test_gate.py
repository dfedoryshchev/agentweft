"""a test file the retro changes stays only when the run wrote it, the red
proof does not stand on it, and the tests it leaves pass on the tree as
left. a start test is the operator's; a test the red proof stands on is put
back, with whether a re-proof would allow the change."""
import json
import sys

sys.path.insert(0, ".")
from agentweft.guardrails import retrofence
from agentweft.runner import retro, stops
from test_commit_modes import (CASES, COUNT, TESTER, WORKER, a_place)
from test_retro_changes import folders, run_build
from test_retro_fence import explain
from test_retro_maintains import block

NL = chr(10)
REPORT_CITE = 'report.py:1 "def report(names):"'
NOTHING = "## change first" + NL + "- none" + NL
LETTER = ("from report import report" + NL + NL + NL
          + "def test_letter():" + NL
          + "    assert report(['q']) == ['q']" + NL)
LETTERS = ("import pytest" + NL + NL + "from report import report" + NL + NL
           + NL + "@pytest.mark.parametrize('name', ['q', '9'])" + NL
           + "def test_letter(name):" + NL
           + "    assert report([name]) == [name]" + NL)
COUNTED_TOO = ("import report" + NL + NL + NL + "def test_count():" + NL
               + "    assert callable(getattr(report, 'count', None))" + NL)
START_TEST_CHANGED = ("from report import report" + NL + NL + NL
                      + "def test_alphabetical():" + NL
                      + "    assert report(['c', 'b', 'a']) == ['a', 'b', 'c']"
                      + NL)


def the_run(tmp_path, monkeypatch, writes, said=NOTHING):
    place = a_place(tmp_path / "repo")
    does = dict(CASES["red first, then the fix"][1])
    worker_writes, worker_said = does["worker.md"]
    does["worker.md"] = (dict(worker_writes, **{
        "tests/test_letter.py": LETTER}), worker_said)
    does["retro.md"] = (writes, explain(sorted(writes), REPORT_CITE) + said)
    code = run_build(tmp_path, monkeypatch, place,
                     TESTER + WORKER + "retro: true" + NL + "retro_edits: on"
                     + NL, does)
    return code, place


def edits():
    text = (folders()[-1] / "steps.jsonl").read_text(encoding="utf-8")
    return json.loads(text.strip().split(NL)[-1])["facts"]["edits"]


def page():
    return (folders()[-1] / retro.FILE).read_text(encoding="utf-8")


def test_a_run_written_test_the_retro_extends_stays_when_it_passes(
        tmp_path, monkeypatch):
    code, place = the_run(tmp_path, monkeypatch,
                          {"tests/test_letter.py": LETTERS})
    assert code == stops.EXIT_OK
    assert (place / "tests" / "test_letter.py").read_text(
        encoding="utf-8") == LETTERS
    assert [(e["path"], e["class"], e["gate"]) for e in edits()] == [
        ("tests/test_letter.py", "test", "kept")]


def test_the_same_extension_with_a_broken_assertion_is_put_back(
        tmp_path, monkeypatch):
    broken = LETTERS.replace("== [name]", "== [name, name]")
    code, place = the_run(tmp_path, monkeypatch,
                          {"tests/test_letter.py": broken,
                           "tests/test_more.py": LETTER.replace(
                               "test_letter", "test_more")})
    assert code == stops.EXIT_OK
    assert (place / "tests" / "test_letter.py").read_text(
        encoding="utf-8") == LETTER
    assert not (place / "tests" / "test_more.py").exists()
    said = dict((e["path"], (e["gate"], e["why"])) for e in edits())
    assert said["tests/test_letter.py"][0] == "restored"
    assert said["tests/test_letter.py"][1].startswith(
        retrofence.NOT_GREEN)
    assert "test_letter[q]" in said["tests/test_letter.py"][1]
    assert said["tests/test_more.py"][0] == "restored"


def test_a_test_the_red_proof_stands_on_is_put_back_with_a_would_allow(
        tmp_path, monkeypatch):
    code, place = the_run(tmp_path, monkeypatch,
                          {"tests/test_count.py": COUNTED_TOO})
    assert code == stops.EXIT_OK
    assert (place / "tests" / "test_count.py").read_text(
        encoding="utf-8") == COUNT
    [entry] = edits()
    assert (entry["class"], entry["gate"]) == ("test", "restored")
    assert entry["why"] == (
        "it changes a test the red proof stands on"
        " (tests/test_count.py::test_count); would allow: red on the start"
        " commit's product code and green on the tree")
    assert entry["would"] == "allow"


def test_a_proven_test_rewritten_to_pass_anyway_is_not_one_it_would_allow(
        tmp_path, monkeypatch):
    green_anyway = COUNT.replace("assert hasattr(report, 'count')",
                                 "assert report")
    code, place = the_run(tmp_path, monkeypatch,
                          {"tests/test_count.py": green_anyway})
    assert code == stops.EXIT_OK
    [entry] = edits()
    assert entry["gate"] == "restored"
    assert entry["would"] == "refuse"
    assert "would not allow: green on the start commit's product code" \
        in entry["why"]


def test_a_start_test_the_retro_changes_is_put_back(tmp_path, monkeypatch):
    code, place = the_run(tmp_path, monkeypatch,
                          {"tests/test_report.py": START_TEST_CHANGED})
    assert code == stops.EXIT_OK
    [entry] = edits()
    assert (entry["gate"], entry["why"]) == (
        "restored", "it changes a test the run started with"
        " (tests/test_report.py::test_alphabetical): a start test is the"
        " operator's")
    assert "test_alphabetical():" + NL + "    assert report(['b', 'a'])" \
        in (place / "tests" / "test_report.py").read_text(encoding="utf-8")


def test_a_new_test_beside_a_defect_left_in_place_is_put_back(
        tmp_path, monkeypatch):
    defect = NL.join([
        "fact:", "  scope: report.py", "  kind: defect",
        "  claim: count counts a name twice when it is given twice",
        "  why: the run left it, the task asks for distinct names",
        '  source: seq 2 worker.md; evidence: report.py:6 "return'
        ' len(names)"'])
    code, place = the_run(tmp_path, monkeypatch, {
        "tests/test_twice.py": LETTER.replace("test_letter", "test_twice")},
        block(defect))
    assert code == stops.EXIT_OK
    assert not (place / "tests" / "test_twice.py").exists()
    [entry] = edits()
    assert entry["why"] == (
        "it adds a test while the run left a defect in place (the defect"
        " fact from seq 2 worker.md): a test that passes on the tree as left"
        " holds the defect, not its fix")


def test_with_no_test_command_a_test_edit_is_put_back(tmp_path):
    from test_retro_fence import START, a_repo, put_all
    from agentweft.guardrails import snapshot

    where = a_repo(tmp_path / "repo", dict(START, **{
        "tests/test_new.py": "def test_new():" + NL + "    assert 1" + NL}))
    start = snapshot.take(where)
    put_all(where, {"tests/test_mine.py": "def test_mine():" + NL
                    + "    assert 1" + NL})
    before = retrofence.keep(where, start=start)
    put_all(where, {"tests/test_mine.py": "def test_mine():" + NL
                    + "    assert 2" + NL})
    out = retrofence.hold(before, tests=retrofence.Tests(start=start))
    [entry] = out.entries
    assert (entry["gate"], entry["why"]) == ("restored", retrofence.NO_COMMAND)
