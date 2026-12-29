"""one reader of the `TEST:` line, held to a table of the shapes answers take.

it decides nothing: where its reading and the one the red-test gate goes by
differ, the gate's line keeps both.
"""
import json
from pathlib import Path

import pytest

from agentweft.guardrails import gates
from agentweft.guardrails.gates.redtest_gate import read_test, says_no_test
from agentweft.runner import testline, trace
from agentweft.runner.handoff import without

from test_redtest_gate import RUN, a_test

NL, F = chr(10), "`" * 3
ROOT = Path(__file__).resolve().parents[1]
A, B, T = "tests/test_a.py", "tests/test_b.py", "TEST: "
ID = A + "::test_add"
BLOCK = "HANDOFF" + NL + "DID:" + NL + "- it" + NL + "%sEND HANDOFF" + NL
IN_BLOCK = BLOCK % (T + B + NL)


def fenced(line):
    return F + NL + line + NL + F + NL


SHAPES = {
    "plain": (T + A, "named", [A]),
    "plain id": (T + ID, "named", [ID]),
    "indented": ("    " + T + A, "named", [A]),
    "words in backticks": (T + "`" + A + "`", "named", [A]),
    "name in file": (T + "test_add in " + A, "named", [ID]),
    "file dash name": (T + A + " - test_add", "named", [ID]),
    "bold key": ("**TEST:** " + A, "unread", []),
    "bold line": ("**" + T + A + "**", "unread", []),
    "code line": ("`" + T + A + "`", "unread", []),
    "heading": ("## " + T + A, "unread", []),
    "bullet": ("- " + T + A, "absent", []),
    "numbered": ("1. " + T + A, "absent", []),
    "quoted": ("> " + T + A, "absent", []),
    "lower case": ("test: " + A, "absent", []),
    "bare bold over plain": ("**TEST:**" + NL + T + A, "named", [A]),
    "empty over plain": ("TEST:" + NL + T + A, "named", [A]),
    "bold prose over plain": ("**TEST:** one case" + NL + T + A, "named", [A]),
    "bold none over plain": ("**TEST:** none" + NL + T + A, "named", [A]),
    "fenced": (fenced(T + A), "named", [A]),
    "fenced none over plain": (fenced(T + "none") + T + A, "named", [A]),
    "fenced over none": (fenced(T + A) + T + "none", "none", []),
    "fenced over plain": (fenced(T + B) + T + A, "named", [A]),
    "fenced over prose": (fenced(T + A) + T + "the one above", "unreadable",
                          []),
    "plain over block": (T + A + NL + IN_BLOCK, "named", [A]),
    "block over plain": (IN_BLOCK + T + A, "named", [A]),
    "two blocks over plain": (IN_BLOCK + IN_BLOCK + T + A, "named", [A]),
    "block only": (IN_BLOCK, "unread", []),
    "block none only": (BLOCK % (T + "none" + NL), "none", []),
    "bold over block": ("**TEST:** " + A + NL + IN_BLOCK, "unread", []),
    "block with a lower case none": (BLOCK % (
        "ADJACENT:" + NL + "- x" + NL + "  test: none" + NL), "absent", []),
    "twice": (T + A + NL + T + B, "named", [A]),
    "none over plain": (T + "none" + NL + T + A, "none", []),
    "plain over none": (T + A + NL + T + "none", "named", [A]),
    "no line": ("it fails", "absent", []),
    "empty": ("TEST:", "none", []),
    "none": (T + "none", "none", []),
    "none with a reason": (T + "none written. nothing to commit.", "none", []),
    "bold none": ("**TEST:** none", "none", []),
    "a file called none": (T + "none.py", "named", ["none.py"]),
    "prose": (T + "one new case, add(1, 2)", "unreadable", []),
    "an option": (T + A + " --co", "unreadable", []),
    "several files": (T + A + ", " + B, "named", [A, B]),
    "several ids": (T + ID + " " + B + "::test_b", "named",
                    [ID, B + "::test_b"]),
    "windows path": (T + "tests\\test_a.py", "named", ["tests\\test_a.py"]),
    "windows id": (T + "tests\\test_a.py::test_add", "named",
                   ["tests\\test_a.py::test_add"]),
    "param": (T + A + "::test_p[ab]", "named", [A + "::test_p[ab]"]),
    "param with a comma": (T + A + "::test_p[a,b]", "named",
                           [A + "::test_p[a,b]"]),
    "param with a space": (T + A + "::test_p[a b]", "named",
                           [A + "::test_p[a b]"]),
    "param with a dash": (T + A + "::TestX::test_p[a - b]", "named",
                          [A + "::TestX::test_p[a - b]"]),
    "remark": (T + "tests/test_gzip_cases.py::test_tgz_name_is_not_gz (already"
               " in commit 1741887, unchanged)", "named",
               ["tests/test_gzip_cases.py::test_tgz_name_is_not_gz"]),
    "remark on a file": (T + A + " (the test that came with the report)",
                         "named", [A]),
    "remark with brackets": (T + ID + " (over add(1, 2) too).", "named", [ID]),
    "remark with its own line": (T + ID + " (test_a.py:88)", "named", [ID]),
    "remark on a param": (T + A + "::test_p[a b] (one case)", "named",
                          [A + "::test_p[a b]"]),
    "remark naming another file": (T + A + " (and " + B + ")", "unreadable",
                                   []),
    "remark between": (T + A + " (new) and test_b (old)", "unreadable", []),
    "remark left open": (T + A + " (new", "unreadable", []),
    "remark after two": (T + A + " " + B + " (both new)", "unreadable", []),
    "form feed": (T + A + "\x0cmore", "unreadable", []),
    "line separator": (T + A + chr(0x2028) + "more", "unreadable", []),
}


@pytest.mark.parametrize("end", ["\n", "\r\n", "\r"], ids=["lf", "crlf", "cr"])
@pytest.mark.parametrize("name", sorted(SHAPES))
def test_a_test_line_is_read_one_way(name, end):
    page, kind, ids = SHAPES[name]
    found = testline.read((page + NL + "more" + NL).replace(NL, end))
    assert (found.kind, found.ids) == (kind, ids)
    assert bool(found.why) == (kind == "unreadable")


@pytest.mark.parametrize("text", ["", None, NL, "HANDOFF" + NL])
def test_an_answer_of_nothing_names_none(text):
    assert testline.read(text) == ("absent", [], "", "", None)


def test_the_line_read_keeps_its_place_in_the_answer():
    assert testline.read(IN_BLOCK + "x" + NL + T + A).at == 6
    assert testline.read(fenced(T + "none") + T + A).at == 3
    assert testline.read("x" + NL + T + "test_add in " + A)[2:] == (
        "test_add", "", 1)


def red(tmp_path, page):
    a_test(tmp_path, "raise SystemExit(1)")
    return gates.build({"gate": "red-test", "command": RUN},
                       where=str(tmp_path)).run("FAILS: x" + NL + page)


def test_a_reading_that_differs_is_kept_and_changes_nothing(tmp_path):
    bare = red(tmp_path, "**TEST:**" + NL + T + "test_bug.py" + NL)
    assert not bare.ok
    assert "no test was written" in bare.detail
    assert bare.reads == {"now": "none", "one": ["test_bug.py"]}
    assert json.loads(json.dumps(trace.gate_line(bare)))["reads"] == bare.reads
    remark = red(tmp_path, T + "test_bug.py (new)" + NL)
    assert not remark.ok
    assert remark.reads == {"now": "unreadable", "one": ["test_bug.py"]}


def test_one_reading_keeps_nothing(tmp_path):
    for page in (T + "test_bug.py", "**TEST:** test_bug.py", "no line",
                 T + "none", T + "some prose"):
        r = red(tmp_path, page + NL)
        assert r.reads is None
        assert "reads" not in trace.gate_line(r)


def test_a_reader_that_raises_changes_nothing(tmp_path, monkeypatch):
    def broken(text):
        raise ValueError("no")

    monkeypatch.setattr(testline, "read", broken)
    r = red(tmp_path, T + "test_bug.py" + NL)
    assert r.ok and r.reads == {"now": ["test_bug.py"], "one": "not read"}


def pages():
    for path in sorted((ROOT / "evals").rglob("recording.json")):
        for call in json.loads(path.read_text(encoding="utf-8"))["calls"]:
            if call.get("say"):
                yield path.parent.name + " " + call["step"], call["say"]
    for path in sorted((ROOT / "tests" / "fixtures").rglob("steps/*.md")):
        yield path.name, path.read_text(encoding="utf-8")
    for folder in ("no_change_claims", "lead_questions", "marks_answered"):
        for path in sorted((ROOT / "tests" / folder).glob("*.md")):
            yield path.name, path.read_text(encoding="utf-8")


@pytest.mark.parametrize("end", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_every_recorded_answer_reads_as_the_gate_reads_it(end):
    read = 0
    for name, page in pages():
        page = page.replace("\r\n", NL).replace(NL, end)
        for text in (page, without(page)):
            named, _, why = read_test(text)
            line = testline.read(text)
            read += line.kind == "named"
            assert testline.differs(line, named, why,
                                    says_no_test(text)) is None, name
    assert read > 20
