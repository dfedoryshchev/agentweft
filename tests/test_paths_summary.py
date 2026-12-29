"""the head's error paths: a place that is no repo or whose dirty file is
gone, a cite of a file that is a folder, gone or off the place, a step line
of the wrong shape, and a gate that failed or ran nothing, each read as
not known or said as it is, never as a pass."""
import json
import os
import subprocess
import sys
import types

import pytest

sys.path.insert(0, ".")
from agentweft.runner import handoff, summary

NL = chr(10)


def git(place, *args):
    subprocess.run(["git", "-C", str(place), "-c", "user.name=t",
                    "-c", "user.email=t@example.invalid", *args],
                   check=True, capture_output=True)


def a_repo(tmp_path, files):
    place = tmp_path / "place"
    place.mkdir()
    git(place, "init", "-q")
    for rel, text in files.items():
        path = place / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(place, "add", "-A")
    git(place, "commit", "-q", "-m", "start")
    return place


def test_a_place_that_is_no_repo_is_read_as_no_change_at_all(tmp_path):
    (tmp_path / "a.py").write_text("x = 1" + NL, encoding="utf-8")
    tree = summary.Tree(tmp_path)
    assert tree.git is False and tree.start is None and tree.dirty == set()
    changes = tree.changes()
    assert changes["git"] is False
    assert changes["files"] == [] and changes["status"] == []
    assert tree.edited("a.py") is False


def test_a_file_dirty_at_the_start_that_is_gone_has_no_bytes_and_is_edited_once_back(
        tmp_path):
    place = a_repo(tmp_path, {"pkg/a.py": "x = 1" + NL})
    (place / "pkg" / "a.py").unlink()
    tree = summary.Tree(place)
    assert tree.dirty == {"pkg/a.py"}
    assert tree.was == {"pkg/a.py": None}
    assert tree.bytes_of("pkg/a.py") is None
    assert tree.edited("pkg/a.py") is False
    (place / "pkg" / "a.py").write_text("x = 2" + NL, encoding="utf-8")
    assert tree.edited("pkg/a.py") is True


def test_a_dirty_path_that_is_a_folder_has_no_bytes(tmp_path):
    place = a_repo(tmp_path, {"a.py": "x = 1" + NL})
    tree = summary.Tree(place)
    (place / "sub").mkdir()
    assert tree.bytes_of("sub") is None
    assert tree.bytes_of("gone.py") is None


def test_a_test_file_off_the_place_is_a_test_file_and_no_spec(tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    assert summary.is_test_file("tests/test_a.py", tmp_path / "other", place)
    assert not summary.is_spec("TASK.md", tmp_path / "other", place)
    assert summary.is_spec("TASK.md", place, place)
    assert not summary.is_test_file("facts/tests/test_a.md", place, place)


def test_a_path_git_quotes_in_a_diff_is_read_unquoted():
    assert summary._unquote(' "a b" ') == "a b"
    assert summary._unquote('"') == '"'
    assert summary._unquote("a.py") == "a.py"


@pytest.mark.skipif(os.name == "nt", reason="windows takes no quote or"
                    " backslash in a file name")
def test_a_file_whose_name_git_escapes_keeps_its_lines_under_its_own_name(
        tmp_path):
    place = a_repo(tmp_path, {'we"ird.py': "x = 1" + NL,
                              "back\\slash.py": "x = 1" + NL})
    tree = summary.Tree(place)
    (place / 'we"ird.py').write_text("x = 2" + NL + "y = 3" + NL,
                                     encoding="utf-8")
    (place / "back\\slash.py").write_text("z = 4" + NL, encoding="utf-8")
    changes = tree.changes()
    assert changes["ranges"] == {('we"ird.py', "uncommitted"): "1-2",
                                 ("back\\slash.py", "uncommitted"): "1"}
    assert {"x", "y"} <= set(changes["names"]['we"ird.py'])
    assert "z" in changes["names"]["back\\slash.py"]


def test_a_struck_fix_that_is_no_object_is_passed_over():
    passes = [{"step": "fix.md", "struck": ["F-1", None, 3]}]
    assert summary.struck_lines(passes) == []
    passes = [{"step": "fix.md"}, {"step": "fix.md", "struck": None}]
    assert summary.struck_lines(passes) == []


def test_a_placement_out_of_shape_reads_as_none():
    good = {"id": "r1.1", "cites": [{"as": "a.py:3", "start": "3"},
                                    {"as": "b.py:9", "why": "gone"}]}
    assert summary.placement([good], 1) == {
        "id": "r1.1", "placed": [("a.py:3", "3")],
        "unplaced": [("b.py:9", "gone")], "rules": []}
    for entry, k in (({"id": "r1.1"}, 1), ([good], 0), ([good], 2),
                     (["r1.1"], 1), ([dict(good, id=7)], 1),
                     ([dict(good, id="r1.2")], 1),
                     ([dict(good, cites="a.py:3")], 1),
                     ([dict(good, cites=[good["cites"][0], "b.py:9"])], 1),
                     ([dict(good, cites=[{"as": 3}])], 1)):
        assert summary.placement(entry, k) is None, (entry, k)


def test_a_cite_of_a_folder_a_gone_file_or_one_off_the_place_is_never_past_its_end(
        tmp_path):
    place = tmp_path / "place"
    (place / "pkg").mkdir(parents=True)
    (place / "a.py").write_text("x = 1" + NL + "y = 2" + NL,
                                encoding="utf-8")
    (tmp_path / "out.py").write_text("z = 1" + NL, encoding="utf-8")
    block = ("see pkg:40, gone.py:9, ../out.py:7, and a.py:5 and a.py:5"
             " again")
    assert summary.past_end(block, place) == [
        {"cite": "a.py:5", "lines": 2, "changed": None}]
    assert summary.past_end(block, None) == []


def test_a_red_test_gate_that_failed_is_said_failed_and_never_proven():
    passes = [{"step": "tests.md", "gates": [
        {"gate": "red-test", "ok": False, "detail": "red: 0 of 1 red",
         "command": "pytest -q"}]}]
    assert summary.red_first(passes) == ("the red-test gate failed on"
                                         " tests.md: red: 0 of 1 red")


def test_a_red_test_gate_that_ran_nothing_is_a_claim_and_never_proven():
    passes = [{"step": "tests.md", "leg": "r-2", "gates": [
        {"gate": "red-test", "ok": True,
         "detail": "red, but nothing was run", "command": ""}]}]
    assert summary.red_first(passes) == ("claimed by tests.md in leg r-2,"
                                         " nothing was run")


def test_a_red_first_gate_that_failed_is_said_failed_and_never_shown():
    passes = [{"step": "fix.md", "gates": [
        {"gate": "red-first", "ok": False, "detail": "the test is green"
         " before the fix"}]}]
    assert summary.red_first(passes) == ("the red-first gate failed on"
                                         " fix.md: the test is green before"
                                         " the fix")


def test_an_answers_line_in_no_form_is_printed_and_never_taken():
    block = {"state": handoff.PRESENT,
             "other": {handoff.ANSWERS: ["the doubt is fine now",
                                         "r1.d0 by tests/test_a.py::t"]}}
    passes = [{"role": "reviewer", "step": "review.md", "block": block}]
    got, refused = summary.typed_answers(passes, end=object())
    assert got == {}
    assert refused == [
        "reviewer: ANSWERS: the doubt is fine now - not in the form"
        " `ANSWERS: <id> by <test id or file:line>`",
        "reviewer: ANSWERS: r1.d0 by tests/test_a.py::t - not in the form"
        " `ANSWERS: <id> by <test id or file:line>`"]


def test_an_answers_line_naming_no_open_item_is_printed_and_never_taken():
    asked = {"state": handoff.PRESENT, "doubts": []}
    block = {"state": handoff.PRESENT,
             "other": {handoff.ANSWERS: ["writer.d1 by tests/test_a.py::t"]}}
    passes = [{"role": "writer", "step": "write.md", "block": asked},
              {"role": "reviewer", "step": "review.md", "block": block}]
    got, refused = summary.typed_answers(passes, end=object())
    assert got == {}
    assert refused == ["reviewer: ANSWERS: writer.d1 by tests/test_a.py::t"
                       " - no open item by that id was handed on"]


def test_a_step_that_asked_twice_and_refused_says_the_refusal_too():
    each = types.SimpleNamespace(needs="which colour?", cites=["a.py:3"],
                                 options=["red", "blue"])
    other = types.SimpleNamespace(needs="which size?", cites=[], options=[])
    verbs = types.SimpleNamespace(needs="which colour?",
                                  refused="the spec forbids it")
    passes = [{"role": "worker", "verbs": verbs, "asks": [each, other]}]
    assert summary.asks(passes) == [
        "- worker asks 1: which colour?", "  cites: a.py:3",
        "  option: red", "  option: blue", "- worker asks 2: which size?",
        "- worker refused: the spec forbids it"]


def test_a_steps_file_cut_short_or_not_utf_8_keeps_only_whole_lines(
        tmp_path):
    path = tmp_path / "steps.jsonl"
    path.write_bytes(json.dumps({"case": {"test": "t1"}}).encode("utf-8")
                     + b"\n[1, 2]\n" + b"\xff\xfe not json\n"
                     + json.dumps({"case": "no object"}).encode("utf-8")
                     + b"\n" + b'{"case": {"test": "t2"')
    assert summary.cases(path) == [{"test": "t1"}]
    assert summary.cases(path, every=True) == [{"test": "t1"}, None]
