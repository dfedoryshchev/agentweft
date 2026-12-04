"""a plan's `already at` mark whose named line does not hold its quote is
placed by the quote, where the code file as the run found it holds it on
exactly one line.

a planner that counts lines over several files at once names a line past the
file's end, or a line that is some other line of it, while its quote is the
code line it means, word for word. the runner then holds the mark at the one
line of the file as the run found it that holds the quote, and the sibling
proof checks the test writer's test reaches that line before any code is
written. a quote on no line, or on more than one, is not placed and
parks as before; so does a quote in a test, spec or runner's file.
"""
import subprocess
import sys
import types

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import snapshot
from agentweft.runner import asking, handoff, stops

import test_already_broken as ab
import test_lead as tl

NL = chr(10)
RAISE = 'raise ValueError(f"bad --scale: {scale}")'
CODE = NL.join([
    "def check(scale, step):",
    "    if scale < 0:",
    "        " + RAISE,
    "    if step < 0:",
    '        raise ValueError(f"bad --step: {step}")',
    "    return scale",
    "",
]) + NL
SPEC = "# calc" + NL + NL + "an error is one line" + NL
HELPER = "".join("N" + str(i) + " = " + str(i) + NL for i in range(1, 71))


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t"] + list(args), check=True,
                   capture_output=True)


def place(tmp_path, files):
    """-> (the folder, its start snapshot): `files` committed as the start."""
    root = tmp_path / "place"
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "start")
    return root, snapshot.take(root)


def mark(at, quote=RAISE):
    return 'spec: breaks TASK.md:3, already at ' + at + ' "' + quote + '"'


def placed(tmp_path, at, files=None, quote=RAISE):
    files = files or {"calc.py": CODE, "TASK.md": SPEC}
    root, start = place(tmp_path, files)
    return asking.planned_at(mark(at, quote), str(root), start)


@pytest.mark.parametrize("at", [
    "calc.py:3", "calc.py:73", "calc.py:7", "calc.py:1"],
    ids=["the line it names", "a count over two files, past the end",
         "a blank line", "another line of the file"])
def test_a_quote_on_one_line_of_the_file_is_placed_there(tmp_path, at):
    assert placed(tmp_path, at) == ("TASK.md:3", "calc.py:3")


def test_a_quote_on_the_line_it_names_holds_there_beside_a_copy(tmp_path):
    files = {"calc.py": CODE + "    " + RAISE + NL, "TASK.md": SPEC}
    assert placed(tmp_path, "calc.py:8", files) == ("TASK.md:3", "calc.py:8")


@pytest.mark.parametrize("files, at", [
    ({"calc.py": CODE + "    " + RAISE + NL, "TASK.md": SPEC}, "calc.py:73"),
    ({"calc.py": CODE.replace(RAISE, "pass"), "TASK.md": SPEC}, "calc.py:73"),
    ({"tests/test_calc.py": CODE, "TASK.md": SPEC}, "tests/test_calc.py:73"),
    ({"calc.py": CODE, "TASK.md": SPEC + RAISE + NL}, "TASK.md:9"),
    ({"TASK.md": SPEC}, "calc.py:73"),
], ids=["on two lines", "on none", "in a test file", "in the spec file",
        "a file the run did not find"])
def test_a_quote_that_cannot_be_placed_on_one_line_is_not(tmp_path, files,
                                                          at):
    assert placed(tmp_path, at, files) is None


def test_a_quote_of_too_few_words_is_not_placed(tmp_path):
    assert placed(tmp_path, "calc.py:73", quote="--scale:") is None


def test_a_crlf_file_with_a_windows_path_is_placed(tmp_path):
    files = {"sub/calc.py": CODE.replace(NL, "\r" + NL), "TASK.md": SPEC}
    assert placed(tmp_path, "sub\\calc.py:73", files) == ("TASK.md:3",
                                                          "sub/calc.py:3")


def test_a_non_ascii_quote_is_placed(tmp_path):
    said = 'raise ValueError(f"' + chr(0xE9) + 'chelle invalide: {scale}")'
    files = {"calc.py": CODE.replace(RAISE, said), "TASK.md": SPEC}
    assert placed(tmp_path, "calc.py:73", files, said) == ("TASK.md:3",
                                                           "calc.py:3")


def test_the_file_as_the_run_found_it_places_the_mark(tmp_path):
    root, start = place(tmp_path, {"calc.py": CODE, "TASK.md": SPEC})
    (root / "calc.py").write_text(NL + NL + CODE, encoding="utf-8")
    assert asking.planned_at(mark("calc.py:73"), str(root), start) == (
        "TASK.md:3", "calc.py:3")


PAGE = NL.join([
    "- behaviour: an error with a line break in --step is one line",
    "  file: calc.py",
    "  " + mark("calc.py:73"),
    "- behaviour: fix: TASK.md:3 for --scale",
    "  file: calc.py",
    "  " + mark("calc.py:73"),
    "",
    "HANDOFF",
    "QUESTION: How does an error with a line break stay one line"
    " (TASK.md:3)?",
    "CITES:",
    "- " + mark("calc.py:73"),
    "RECOMMEND: escape the break in the one place errors are printed",
    "",
])


def test_the_two_marks_of_a_plan_are_one_fix_held_at_the_placed_line(
        tmp_path):
    root, start = place(tmp_path, {"calc.py": CODE, "TASK.md": SPEC,
                                   "helper.py": HELPER})
    run = types.SimpleNamespace(lead="planner.md", workdir=str(root),
                                start=start, kept=None)
    out = handoff.Handoff("planner.md", PAGE)
    assert asking.marked(run, "planner.md", out) == []
    assert run.adjacent == {mark("calc.py:73"): {
        "spec": "TASK.md:3", "at": "calc.py:3", "test": None}}
    said, _ = asking.lead_parks(run, "planner.md", out)
    assert mark("calc.py:73") not in said


def test_with_no_fix_planned_the_placed_mark_still_parks(tmp_path):
    root, start = place(tmp_path, {"calc.py": CODE, "TASK.md": SPEC})
    run = types.SimpleNamespace(lead="planner.md", workdir=str(root),
                                start=start, kept=None)
    page = PAGE.replace("fix: TASK.md:3 for --scale", "--scale stays")
    out = handoff.Handoff("planner.md", page)
    assert asking.marked(run, "planner.md", out) == [mark("calc.py:73")] * 3


def test_a_shipped_run_whose_plan_counts_over_two_files_fixes_test_first(
        tmp_path, monkeypatch):
    """the planner names calc.py:72, its count over helper.py (70 lines)
    and calc.py; the quote is calc.py:2. the run builds, and the sibling
    test proves the mark there."""
    wrong = 'spec: breaks TASK.md:3, already at calc.py:72 "return a - b"'
    monkeypatch.setattr(tl, "BEFORE", ab.BROKEN)
    answers = {"planner.md": [ab.plan_of(wrong)],
               "tester.md": [tl.TESTER + "SIBLING TEST: " + ab.SIBLING_ID
                             + NL],
               "worker.md": [tl.WORKER], "reviewer.md": [tl.OK],
               "reviewer-runs.md": [tl.OK]}
    writes = {"tester.md": [("tests/test_mul.py",
                             ab.with_sibling("add(2, 1) == 3"))],
              "worker.md": [("calc.py", ab.FIXED)]}
    asked, _, code, folder, _ = tl.run_it(
        tmp_path, monkeypatch, "build-feature", answers, writes,
        start=[("helper.py", HELPER)])
    assert code == stops.EXIT_OK, ab.question(folder)
    assert asked == ab.ALL + [tl.ACCEPT, tl.RETRO]
    gates = (folder / "gates.md").read_text(encoding="utf-8")
    tester = gates.split("## tester.md")[-1].split("## ")[0]
    assert ab.SIBLING_ID + " red on the start commit (assertion): TASK.md:3" \
        " already broken at calc.py:2" in tester
    first = ab.beside_first(folder)
    assert first.startswith("- runner: TASK.md:3 already broken at calc.py:2,")
    assert "fixed, shown by " + ab.SIBLING_ID in first
