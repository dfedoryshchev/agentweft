"""a named file with no logic lines is `not small` only because no risk map
says its blast is low: with no map the blast is unknown, never low, and a
change is small only with a low blast. given a map that ranks it cool, the
same change is small. the one line a session shows of a file nothing has
changed yet says that in words, since `not small` beside `0 logic lines`
reads as a contradiction."""
import json
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.mcp import preflight

NO_MAP = ("no risk map to rank the files against, so the blast radius is"
          " unknown")


def test_no_logic_lines_and_no_risk_map_is_not_small_for_the_blast_alone():
    got = preflight.size([("calc.py", [], 0)])
    assert (got["size"], got["blast"], got["logic"], got["logic_lines"]) == \
        (preflight.NOT_SMALL, "unknown", "low-logic", 0)
    assert got["why"] == [NO_MAP]
    assert preflight.size_line(got) == ("not small, unknown blast, low-logic: "
                                        + NO_MAP)


def test_the_same_file_with_a_map_that_ranks_it_cool_is_small():
    got = preflight.size([("calc.py", [], 0)], "calc.py 0.1\n")
    assert (got["size"], got["blast"], got["logic_lines"]) == \
        (preflight.SMALL, "low", 0)


@pytest.fixture
def place(tmp_path):
    from test_plain_console import git

    where = tmp_path / "place"
    where.mkdir()
    git(where, "init", "-q")
    (where / "calc.py").write_text("def total(xs):\n    return sum(xs)\n",
                                   encoding="utf-8")
    (where / "logo.png").write_bytes(b"\x89PNG\x00\x01")
    git(where, "add", ".")
    git(where, "commit", "-q", "-m", "start")
    return where


def said(capsys, place, *words):
    from agentweft.runner import sizing

    assert sizing.cmd_size(["agentweft", "size", "--workdir", str(place)]
                           + list(words)) == 0
    return capsys.readouterr().out


@pytest.mark.parametrize("score, line", [
    (None, "not called small: nothing has changed yet in 1 file, and unknown"
     " blast, as there is no risk map to read\n"),
    ("0.1", "small so far: nothing has changed yet in 1 file, and low blast on"
     " the risk map\n"),
    ("0.9", "not small: nothing has changed yet in 1 file, and high blast on"
     " the risk map\n")])
def test_a_file_the_task_has_not_touched_is_said_to_be_unchanged(
        capsys, place, tmp_path, score, line):
    more = []
    if score:
        (tmp_path / "map.txt").write_text("calc.py " + score + "\n",
                                          encoding="utf-8")
        more = ["--ranking", str(tmp_path / "map.txt")]
    assert said(capsys, place, "calc.py", "--brief", *more) == line


@pytest.mark.parametrize("more", [0, 1])
def test_the_brief_calls_small_only_what_the_long_form_does(capsys, place,
                                                           tmp_path, more):
    from test_plain_console import git

    names = ["f%d.py" % n for n in range(preflight.SMALL_FILES + more)]
    for name in names:
        (place / name).write_text("x = 1\n", encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-q", "-m", "more")
    (tmp_path / "map.txt").write_text("calc.py 0.1\n", encoding="utf-8")
    words = names + ["--ranking", str(tmp_path / "map.txt")]
    long = said(capsys, place, *words).split("\n")[0]
    line = said(capsys, place, "--brief", *words)
    count = str(len(names))
    if more:
        assert long.startswith("not small, low blast")
        assert line == ("not small: nothing has changed yet in " + count
                        + " files, and low blast on the risk map, but " + count
                        + " code files, more than 2\n")
    else:
        assert long.startswith("small, low blast")
        assert line == ("small so far: nothing has changed yet in " + count
                        + " files, and low blast on the risk map\n")


def test_a_clean_place_with_no_file_named_says_nothing_has_changed(capsys,
                                                                   place):
    assert said(capsys, place, "--brief") == (
        "not called small: nothing has changed yet, and unknown blast, as"
        " there is no risk map to read\n")


@pytest.mark.parametrize("rel, data", [
    ("logo.png", b"\x89PNG\x00\x02"), ("empty.py", b"")])
def test_a_change_with_no_lines_to_count_is_never_said_to_be_none(
        capsys, place, rel, data):
    (place / rel).write_bytes(data)
    assert said(capsys, place, rel, "--brief") == \
        "not small, unknown blast, 0 logic lines, 1 file\n"


def test_what_a_program_reads_of_an_untouched_file_is_as_it_was(capsys,
                                                                 place):
    got = json.loads(said(capsys, place, "calc.py", "--json"))
    assert set(got) == {"size", "blast", "logic", "logic_lines", "files",
                        "why", "read", "line", "place", "since", "paths",
                        "ranking"}
    assert (got["size"], got["blast"], got["logic_lines"], got["files"]) == (
        "not small", "unknown", 0, 1)
    assert got["line"] == "not small, unknown blast, low-logic: " + NO_MAP
    assert said(capsys, place, "calc.py").split("\n")[0] == got["line"]


def test_a_risk_map_saved_with_a_bom_ranks_its_first_file(capsys, place,
                                                          tmp_path):
    (tmp_path / "map.txt").write_bytes(b"\xef\xbb\xbfcalc.py 0.9\r\n")
    (place / "calc.py").write_text("x = 3\n", encoding="utf-8")
    line = said(capsys, place, "calc.py", "--brief", "--ranking",
                str(tmp_path / "map.txt"))
    assert line.startswith("not small, high blast")


def test_a_risk_map_that_is_not_utf8_is_named(capsys, place, tmp_path):
    from agentweft.runner import sizing

    named = str(tmp_path / "map.txt")
    (tmp_path / "map.txt").write_bytes(b"caf\xe9.py 0.9\n")
    assert sizing.cmd_size(["agentweft", "size", "--workdir", str(place),
                            "--ranking", named]) == 1
    out = capsys.readouterr().out
    assert "--ranking " + named in out and "not UTF-8" in out
