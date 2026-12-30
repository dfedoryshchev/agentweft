"""the error paths of the ruling helpers: a cite whose file is gone, changed,
a folder or past its end, a line that quotes nothing, a record in the wrong
shape. each one reads as no ruling and no placed line, with a why that names
what is wrong, never a quote taken as found.
"""
import errno
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import snapshot
from agentweft.orchestrate.decisions import Decision
from agentweft.runner import ruling
from conftest import link_file, only_slashes, socket_file

NL = chr(10)
TASK = ["# task", "", "amounts are strings with 2 decimals.",
        "every command exits 0 on success."]


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


@pytest.fixture
def loose(tmp_path):
    """a place outside git: the spec is kept as it was, product files only
    by their hash."""
    where = tmp_path / "loose"
    where.mkdir()
    (where / "TASK.md").write_text(NL.join(TASK) + NL, encoding="utf-8")
    (where / "a.py").write_text("x = 1" + NL + "y = 2" + NL, encoding="utf-8")
    return where, snapshot.take(where)


@pytest.fixture
def repo(tmp_path):
    where = tmp_path / "repo"
    where.mkdir()
    (where / "TASK.md").write_text(NL.join(TASK) + NL, encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")
    return where, snapshot.take(where)


def everything(rel, line):
    return "a ruling for " + rel


def test_a_conflict_line_that_quotes_nothing_is_refused_with_its_cite(repo):
    where, start = repo
    cite, quote, words, why = ruling.checked_conflict(
        'TASK.md:3 "" | request: make them numbers', str(where), start)
    assert (cite, quote, words) == (None, None, None)
    assert why == "the CONFLICT line cites TASK.md:3 and quotes nothing"


def test_a_conflict_line_citing_a_file_the_run_never_had_is_refused(repo):
    where, start = repo
    _, _, _, why = ruling.checked_conflict('SPEC.md:1 "amounts"',
                                           str(where), start)
    assert why == ("the CONFLICT line cites SPEC.md:1, and SPEC.md was not"
                   " there when the run started")


def test_a_conflict_line_citing_past_the_spec_s_end_says_how_long_it_was(
        repo):
    where, start = repo
    _, _, _, why = ruling.checked_conflict('TASK.md:9 "amounts"', str(where),
                                           start)
    assert why.endswith("TASK.md had 4 lines when the run started")


def test_a_product_file_changed_outside_git_is_not_read_as_found(loose):
    where, start = loose
    (where / "a.py").write_text("x = 1" + NL + "y = 3" + NL, encoding="utf-8")
    assert ruling.as_found(str(where), "a.py", start) is None


def test_a_quote_check_with_no_cite_or_no_quote_finds_nothing_to_hold(repo):
    where, start = repo
    assert ruling.misquote("the amounts are fine", str(where), start) == ""
    assert ruling.misquote('TASK.md:3 ""', str(where), start) == ""


def test_a_quote_that_cites_a_file_gone_now_is_not_moved_anywhere(repo):
    where, start = repo
    (where / "TASK.md").unlink()
    assert ruling.moved_to(str(where), "TASK.md", 3, 3, "amounts are",
                           start) is None


def test_a_quote_cited_past_the_end_of_the_file_now_is_not_moved(repo):
    where, start = repo
    assert ruling.moved_to(str(where), "TASK.md", 8, 9, "amounts are",
                           start) is None


def test_a_ruled_quote_that_quotes_nothing_or_a_spec_gone_now_is_no_ruling(
        repo):
    where, start = repo
    assert ruling.ruled_quote('TASK.md:3 ""', str(where), start,
                              everything) is None
    (where / "TASK.md").unlink()
    assert ruling.ruled_quote('TASK.md:5 "amounts are strings"', str(where),
                              start, everything) is None


def test_a_quote_over_a_line_the_run_added_needs_a_ruling_for_that_line(
        repo):
    where, start = repo
    (where / "TASK.md").write_text(NL.join(
        ["# task", "", "amounts are numbers now.", "",
         "amounts are strings with 2 decimals.",
         "every command exits 0 on success."]) + NL, encoding="utf-8")
    said = 'TASK.md:3-5 "now. amounts are strings"'

    def strings_only(rel, line):
        return "the strings ruling" if "strings" in line else None

    assert ruling.ruled_quote(said, str(where), start, everything) \
        == "a ruling for TASK.md"
    assert ruling.ruled_quote(said, str(where), start, strings_only) is None


def test_a_quote_the_run_never_found_reads_as_no_lines(repo):
    where, start = repo
    assert ruling.quoted_as_found("amounts are fine", str(where),
                                  start) is None
    assert ruling.quoted_as_found('TASK.md:3 ""', str(where), start) is None
    assert ruling.quoted_as_found('SPEC.md:1 "amounts"', str(where),
                                  start) is None


def test_a_line_that_is_no_cite_is_spanned_as_it_was(repo):
    where, start = repo
    assert ruling.spanned("no cite here", str(where), start) == "no cite here"


def test_the_request_words_are_read_only_straight_after_a_conflict_line():
    told = ('CONFLICT: TASK.md:3 "amounts are strings"' + NL
            + "request: make them numbers" + NL)
    assert ruling.request_of(told) == "make them numbers"
    assert ruling.request_of('CONFLICT: TASK.md:3 "amounts are strings"'
                             + NL + "the rest" + NL) == ""
    assert ruling.request_of("request: make them numbers" + NL) == ""
    assert ruling.request_of("") == ""


def test_a_wrong_test_record_in_the_wrong_shape_names_no_tests():
    said = {"runner": {"id": ruling.WRONG_TESTS, "tests": "tests/test_a.py",
                       "lines": []}}
    assert ruling.asked_wrong(said) == ((), ())
    assert ruling.asked_wrong(None) == ((), ())


def test_a_let_stand_entry_with_a_stray_line_lets_nothing_stand():
    head, body = ruling.lead_let("planner.md", "worker.md", "run 1",
                                 "NEEDS: which?", [("tests/test_a.py::test_x",
                                                    "-old" + NL + "+new")],
                                 "it holds", "settled")
    good = Decision(head, body, "2026-12-21 10:00")
    assert list(ruling.let_tests(good)) == ["tests/test_a.py::test_x"]
    broken = body.replace("    -old", "stray words")
    assert ruling.let_tests(Decision(head, broken, "2026-12-21 10:00")) == {}


def test_a_conflict_whose_cite_cannot_be_read_asks_about_no_lines(repo):
    where, start = repo
    told = 'CONFLICT: SPEC.md:1 "amounts are strings"' + NL
    assert ruling.conflict_asked(told, str(where), start,
                                 lambda rel, line: None) is None
    assert ruling.conflict_asked("all done" + NL, str(where), start,
                                 lambda rel, line: None) is None


def test_an_answered_entry_without_the_runner_s_marker_is_not_an_answer():
    d = Decision("a question", "asked by worker.md in run 1:" + NL + NL
                 + "which?" + NL + NL + "answered by me, with --answer",
                 "2026-12-21 10:00")
    assert ruling.asked_and_answered(d) is None


def test_a_spec_change_answer_with_no_verdict_line_says_the_judge_gave_no_why():
    asked = ruling.spec_change_of("looked at it" + NL + "nothing more" + NL)
    assert "the judge did not say why" in asked
    assert asked.startswith("NEEDS: the judge answered spec change request")


def test_a_spec_change_reason_stops_at_the_next_verdict_line():
    asked = ruling.spec_change_of(
        "looked at it" + NL + "VERDICT: spec change request" + NL
        + "the request adds a field the spec forbids" + NL
        + "VERDICT: ok" + NL + "not part of it" + NL)
    assert "the request adds a field the spec forbids" in asked
    assert "not part of it" not in asked


def test_a_key_the_answer_never_writes_says_nothing():
    assert ruling.said_of("DECIDED: override" + NL, "SETTLED BY") == ""
    assert ruling.said_of("", "DECIDED") == ""


def test_a_hand_back_with_no_kept_test_file_lets_nothing_change():
    from agentweft.runner import stops

    stopped = {"step": "planner.md", "cause": stops.PARKED,
               "runner": {"id": "test-edits"}, "question": "NEEDS: which?"}
    assert ruling.handed_asked(stopped, "planner.md") == ((), (), ())
    assert ruling.handed_asked("not a record", "planner.md") == ((), (), ())


def test_a_cite_of_a_file_changed_outside_git_says_it_changed_not_that_it_was_never_there(
        loose):
    where, start = loose
    (where / "a.py").write_text("x = 1" + NL + "y = 3" + NL, encoding="utf-8")
    lines, why = ruling.lines_of(str(where), "a.py", 1, 1, start)
    assert lines is None
    assert why == ("a.py changed since the run started, and outside git the"
                   " run keeps no copy of it as it was")


def test_a_cite_of_a_folder_says_it_is_a_folder(repo):
    where, start = repo
    (where / "docs").mkdir()
    lines, why = ruling.lines_of(str(where), "docs", 1, 1, None)
    assert lines is None
    assert why == "docs is a folder, not a file"


def test_a_cite_out_of_the_place_is_never_read(repo, tmp_path):
    where, start = repo
    (tmp_path / "outside.md").write_text("amounts" + NL, encoding="utf-8")
    lines, why = ruling.lines_of(str(where), "../outside.md", 1, 1, None)
    assert lines is None
    assert why == "../outside.md is outside the place"


def test_a_cite_of_a_file_there_that_will_not_open_says_it_could_not_be_read(
        tmp_path):
    where = tmp_path / ("s" * 110)
    where.mkdir()
    with socket_file(where / "TASK.md"):
        lines, why = ruling.lines_of(str(where), "TASK.md", 1, 1, None)
    assert lines is None
    assert why == "TASK.md could not be read: OSError"


def test_a_file_that_will_not_open_is_told_from_one_that_is_not_there(
        loose, monkeypatch):
    where, start = loose
    (where / "a.py").write_text("x = 1" + NL + "y = 3" + NL, encoding="utf-8")
    real = ruling.manifest.read_again

    def read_again(path, secs=None):
        if path.name in ("TASK.md", "a.py"):
            # what linux says of a socket kept as a file
            raise OSError(errno.ENXIO, "No such device or address", str(path))
        return real(path, secs)

    monkeypatch.setattr(ruling.manifest, "read_again", read_again)
    for rel, at in (("TASK.md", None), ("a.py", None), ("a.py", start)):
        lines, why = ruling.lines_of(str(where), rel, 1, 1, at)
        assert lines is None and why == rel + " could not be read: OSError"
    assert ruling.now_read(str(where), "gone.md") == (None, "")
    assert ruling.now_read(str(where), "TASK.md/a.md") == (None, "")
    assert ruling.now_read(str(where), "n" * 300) == (None, "")


def test_a_cite_written_with_backslashes_is_read_on_every_system(
        repo, monkeypatch):
    where, _ = repo
    (where / "docs").mkdir()
    (where / "docs" / "a.md").write_text("one line here" + NL,
                                         encoding="utf-8")
    only_slashes(monkeypatch, ruling)
    start, said = snapshot.take(where), 'docs\\a.md:1 "one line here"'
    assert ruling.cited(said, (), str(where)) == said
    assert ruling.lines_of(str(where), "docs\\a.md", 1, 1, None) == (
        ["one line here"], "")
    assert ruling.misquote(said, str(where), start) == ""
    assert ruling.under(str(where), "..\\outside.md") is None


def test_a_cite_through_a_link_that_leads_to_itself_is_no_line_of_the_place(
        repo):
    where, start = repo
    link_file(where / "notes", "notes")
    said = 'notes/a.md:1 "amounts are strings"'
    assert ruling.cited(said, (), str(where)) is None
    assert ruling.place_cites("see notes/a.md:1", str(where)) == []
    for at in (start, None):
        cite, _, _, why = ruling.checked_conflict(said, str(where), at)
        assert cite is None and why.startswith("the CONFLICT line cites")
