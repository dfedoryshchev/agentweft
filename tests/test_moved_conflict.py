"""a CONFLICT line quoting a spec line that lines added in this run moved is the
same conflict: it is read at the line the run found. a line the run added is
no spec line it found, wherever it is quoted from."""
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import snapshot
from agentweft.runner import ruling

NL = chr(10)
COMMAS = "- Fields are separated by commas."
SPEC = "# roster" + NL + NL + "- One row a line." + NL + COMMAS + NL
ADDED = "- A blank row is skipped, " + chr(0xe9) + " or not."
MOVED = SPEC.replace("a line." + NL, "a line." + NL + ADDED + NL)
THREE = SPEC + "- Names are kept as given." + NL
THREE_MOVED = THREE.replace("- One row", ADDED + NL + "- One row")
THREE_SPLIT = THREE.replace(COMMAS, ADDED + NL + COMMAS)


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.name=t", "-c",
                    "user.email=t@t", "-c", "commit.gpgsign=false"]
                   + list(args), capture_output=True, check=True)


def started(where, now=MOVED, was=SPEC):
    """-> (the place, the start it had) with TASK.md holding `now` since."""
    where.mkdir()
    (where / "TASK.md").write_text(was, encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", ".")
    git(where, "commit", "-qm", "start")
    start = snapshot.take(where)
    (where / "TASK.md").write_text(now, encoding="utf-8")
    return where, start


def said(line, text):
    return ("CONFLICT: TASK.md:" + str(line) + ' "' + text + '"' + NL
            + "request: use a semicolon" + NL)


def test_a_conflict_at_the_number_the_line_has_now_stops_on_the_line_found(
        tmp_path):
    place, start = started(tmp_path / "place")
    question, wrong = ruling.conflict_of(said(5, COMMAS), place, start)
    assert wrong == ""
    assert "TASK.md:4" in question and COMMAS in question
    assert "TASK.md:5" not in question
    kept = ruling.conflict_asked(said(5, COMMAS), place, start)
    assert COMMAS in str(kept)


def test_a_conflict_at_the_number_the_line_had_stops_as_before(tmp_path):
    place, start = started(tmp_path / "place")
    question, wrong = ruling.conflict_of(said(4, COMMAS), place, start)
    assert wrong == "" and "TASK.md:4" in question


def test_a_line_the_run_added_is_no_conflict(tmp_path):
    place, start = started(tmp_path / "place")
    question, wrong = ruling.conflict_of(said(4, ADDED), place, start)
    assert question == "" and "as the run found it" in wrong


def test_a_line_the_run_rewrote_is_not_read_as_the_one_it_found(tmp_path):
    other = "- Fields are separated by semicolons."
    place, start = started(tmp_path / "place", MOVED.replace(COMMAS, other))
    question, wrong = ruling.conflict_of(said(5, other), place, start)
    assert question == "" and "TASK.md" in wrong


@pytest.mark.parametrize("cite, now", [
    ("3-5", THREE), ("4-6", THREE_MOVED), ("3-6", THREE_SPLIT)],
    ids=["unmoved", "moved", "over a line added"])
def test_a_cite_of_several_lines_asks_only_about_the_one_it_quotes(
        tmp_path, cite, now):
    place, start = started(tmp_path / "place", now, THREE)
    answer = said(cite, COMMAS)
    question, wrong = ruling.conflict_of(answer, place, start)
    assert wrong == "" and "TASK.md:4" in question
    assert "TASK.md:3-5" not in question
    assert ruling.conflict_asked(answer, place, start)["lines"] == [COMMAS]


SHORT = "- Fields are separated by commas"
TWO = "# roster" + NL + SHORT + NL + SHORT + " in the header too" + NL
TWO_MOVED = TWO.replace("# roster" + NL, "# roster" + NL + ADDED + NL)


def test_a_moved_line_whose_words_open_the_line_that_stood_there(tmp_path):
    place, start = started(tmp_path / "place", TWO_MOVED, TWO)

    def on_the_other(rel, line):
        return "the ruling" if line.endswith("header too") else None

    for ruled in (None, on_the_other):
        question, wrong = ruling.conflict_of(said(3, SHORT), place, start,
                                             ruled=ruled)
        assert wrong == "" and "TASK.md:2" in question
        assert "TASK.md:3" not in question
    # a part of the line that is there now as it was then is that line's
    question, wrong = ruling.conflict_of(said(4, SHORT + " in the"), place,
                                         start)
    assert wrong == "" and "TASK.md:3" in question


def test_a_part_of_a_line_that_did_not_move_is_read_where_it_stands(tmp_path):
    place, start = started(tmp_path / "place", TWO, TWO)
    question, wrong = ruling.conflict_of(said(3, SHORT), place, start)
    assert wrong == "" and "TASK.md:3" in question


def test_a_ruling_on_the_line_covers_it_at_its_new_number(tmp_path):
    place, start = started(tmp_path / "place")

    def ruled(rel, line):
        return "the ruling" if (rel, line) == ("TASK.md", COMMAS) else None

    assert ruling.conflict_of(said(5, COMMAS), place, start,
                              ruled=ruled) is None
