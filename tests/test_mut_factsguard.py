"""how the facts guard reads a quote, a cited block, a test file's growth and
a random-looking string, held exactly: each case here kills a mutant the
guard's own tests let through."""
import sys
import types

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import factsguard as fg

import test_facts_guard as tfg

BS = "\\"
Q = '"'


@pytest.mark.parametrize("text, at, where", [
    ('ab"c', 0, 2),
    ('"x', 0, 0),
    ("a" + BS + Q + "b" + Q, 0, 4),
    (BS + Q + Q, 0, 2),
    ("abc", 0, -1),
    ('"a"', 1, 2)],
    ids=["a plain quote", "a quote first", "an escaped quote is passed over",
         "the quote right after an escaped one", "no quote", "from a place"])
def test_the_closing_quote_is_the_first_not_escaped(text, at, where):
    assert (fg.closing(text, at) if at else fg.closing(text)) == where


def test_a_quote_is_read_with_its_file_and_lines():
    assert fg.quote_of('a.py:3 "x = 1"') == ("a.py", 3, 3, "a.py:3", "x = 1")
    assert fg.quote_of('a.py:3-5 "x"') == ("a.py", 3, 5, "a.py:3-5", "x")


def test_a_quote_followed_by_words_ends_at_its_first_unescaped_quote():
    said = "a.py:3 " + Q + "say " + BS + Q + "hi" + BS + Q + Q + " because"
    assert fg.quote_of(said)[4] == "say " + BS + Q + "hi" + BS + Q


@pytest.mark.parametrize("said", [
    'a.py:3 "x" said "y" more', 'a.py:3 "x more'],
    ids=["cut at a quote of its own", "never closed"])
def test_a_quote_cut_short_or_left_open_is_not_read(said):
    quoted = fg.quote_of(said)
    assert quoted is None or quoted[4] is None


def test_the_lines_a_source_quotes():
    assert fg.evidence_lines('evidence: a.py:3-5 "x"') == "a.py:3-5"
    assert fg.evidence_lines("evidence: none") == ""
    assert fg.evidence_lines(None) == ""


def test_a_pipe_outside_any_quote_is_never_a_quoted_pipe(tmp_path):
    record = fg.Record(tmp_path)
    assert fg.quoted_pipe("no evidence | here", record) is False
    assert fg.quoted_pipe("evidence: a | b", record) is False


def test_a_pipe_inside_a_quote_held_at_its_line_is_quoted(tmp_path):
    (tmp_path / "a.py").write_text("x = a | b\n", encoding="utf-8")
    record = fg.Record(tmp_path)
    assert fg.quoted_pipe('evidence: a.py:1 "x = a | b"', record) is True
    assert fg.quoted_pipe('evidence: a.py:1 "y | z"', record) is False


def test_a_block_is_still_there_at_the_end_of_its_file(tmp_path):
    (tmp_path / "a.txt").write_text("a\nb\nc", encoding="utf-8")
    assert fg.still_there(tmp_path, "a.txt", ("b", "c")) is True
    assert fg.still_there(tmp_path, "a.txt", ("a", "c")) is False
    assert fg.still_there(tmp_path, "gone.txt", ("a",)) is False


@pytest.mark.parametrize("was, now, says", [
    ("x = 1", "x = 1", (False, True)),
    ("a", "a\n", (False, True)),
    ("a\nb", "a\nb\nc", (True, True)),
    ("a\nb", "a\nc", (True, False)),
    (None, "a", (False, False))],
    ids=["the same text with spaces", "only a blank line more",
         "a line more", "a line changed", "no text then"])
def test_a_test_file_in_another_language_grows_by_its_lines(was, now, says):
    assert fg.tests_grew("web/a.test.js", was, now) == says


PY = "def test_a():\n    assert 1\n"


@pytest.mark.parametrize("was, now, says", [
    (PY, PY, (False, True)),
    (PY, PY + "\n\ndef test_b():\n    assert 2\n", (True, True)),
    ("def test_a(:\n", PY, (False, False))],
    ids=["the same tests", "a test more", "then did not parse"])
def test_a_python_test_file_grows_by_its_tests(was, now, says):
    assert fg.tests_grew("tests/test_a.py", was, now) == says


@pytest.mark.parametrize("rel, test", [
    ("tests/test_a.py", True), ("src/util.py", False),
    ("web/a.test.ts", True), ("tests/data.json", False)],
    ids=["a python test", "python code", "a test by its name", "test data"])
def test_what_counts_as_test_code(rel, test):
    assert fg.test_code(rel) is test


def test_the_entropy_of_a_string():
    assert fg.entropy("abcd") == 2.0
    assert fg.entropy("aaab") == pytest.approx(0.8113, abs=1e-4)


def test_a_long_string_is_secret_only_when_it_is_random():
    assert fg.secret_in("q8Zr2Lx0Vt7Wn4Ys1Bk9Hd6Jm3Pf5Gc2Rx") == \
        "a long random string"
    assert fg.secret_in("aA1" * 12) == ""


def test_a_claim_is_compared_without_case_spacing_or_closing_dots():
    assert fg.norm_claim(".Fact  Holds..") == ".fact holds"


@pytest.mark.parametrize("cite, lines", [
    ("a.py:1-2", ("a", "b")),
    ("a.py:1", ("a",)),
    ("a.py:3", ("c",)),
    ("a.py:3-2", None),
    ("a.py:4", None),
    ("b.py:1", None)],
    ids=["the first two lines", "the first line", "the last line",
         "an upside-down range", "past the end", "another file"])
def test_the_lines_a_source_cites_in_its_file(tmp_path, cite, lines):
    (tmp_path / "a.py").write_text("a\nb\nc", encoding="utf-8")
    (tmp_path / "b.py").write_text("a\nb\nc", encoding="utf-8")
    source = "evidence: " + cite + ' "a"'
    assert fg.cited_lines(tmp_path, source, "a.py") == (
        lines if not cite.startswith("b.py") else None)


def test_a_source_with_no_evidence_cites_no_lines(tmp_path):
    (tmp_path / "a.py").write_text("a\n", encoding="utf-8")
    assert fg.cited_lines(tmp_path, "a claim and nothing more", "a.py") is None


@pytest.mark.parametrize("text, scope, spread", [
    ("the same in pkg/b.py", "pkg/a.py", True),
    ("the same in pkg/a.py", "pkg/a.py", False),
    ("the same in a.py", "src/pkg/a.py", False),
    ("the same in `b.py`", "pkg/a.py", True),
    ("across modules and the same in pkg/b.py", "pkg/a.py", True),
    ("across a/b", "x.py", True),
    ("the same in https://example.org/a", "pkg/a.py", False),
    ("the same in b.py", "a.py", True),
    ("the same in pkg" + BS + "a.py", "pkg/a.py", False),
    (None, "a.py", False)],
    ids=["another file", "its own file", "its own file by name",
         "a quoted file name", "after a word that is no path",
         "a short folder path", "a link", "a scope with no folder",
         "its own file in windows spelling", "no text"])
def test_a_change_carried_to_another_path(text, scope, spread):
    assert fg.spread_to(text, scope) is spread


@pytest.mark.parametrize("paths, scopes, inside", [
    (["pkg"], ["pkg/"], True),
    (["other"], ["pkg/"], False)],
    ids=["the folder itself", "another folder"])
def test_a_check_reads_its_folder_scope_and_nothing_beside_it(
        paths, scopes, inside):
    check = types.SimpleNamespace(paths=paths)
    assert (fg.beyond(check, scopes) == "") is inside


RANDOM = "q8Zr2Lx0Vt7Wn4Ys1Bk9Hd6Jm3Pf5Gc2Rx"


def a_fact(tmp_path):
    store, record = tfg.a_store(tmp_path)
    fact, why = store.add(tfg.proposal(), record)
    assert why == ""
    return store, fact


def test_a_fact_is_retired_with_a_plain_why(tmp_path):
    store, fact = a_fact(tmp_path)
    assert store.retire(fact.id, "the caller no longer counts on it") == ""
    assert store.held(fact.id) is None


@pytest.mark.parametrize("why", [
    None, "the key " + RANDOM + " went", "a | b"],
    ids=["no why", "a secret", "a pipe"])
def test_a_fact_is_not_retired_on_a_why_that_cannot_be_kept(tmp_path, why):
    store, fact = a_fact(tmp_path)
    assert store.retire(fact.id, why) != ""
    assert store.held(fact.id) is not None


def test_a_proposal_that_holds_a_secret_is_never_kept(tmp_path):
    store, _ = tfg.a_store(tmp_path)
    assert store.propose(["## guard (r)", "token " + RANDOM]).startswith(
        "it looks like a secret")
    assert not (tmp_path / "facts" / "PROPOSED.md").exists()


def test_a_refused_proposal_names_the_machine_path_it_holds(tmp_path):
    store, _ = tfg.a_store(tmp_path)
    said = store.propose(["## guard (r)", "run /opt/me/tool"])
    assert said.endswith("(/opt/me/tool)")


def test_proposals_are_added_under_one_head(tmp_path):
    store, _ = tfg.a_store(tmp_path)
    assert store.propose(["## one (r)"]) == ""
    assert store.propose(["## two (r)"]) == ""
    text = (tmp_path / "facts" / "PROPOSED.md").read_text(encoding="utf-8")
    assert text.startswith("# proposed\n")
    assert text.count("# proposed\n") == 1
    assert text.index("## one (r)") < text.index("## two (r)")


@pytest.mark.parametrize("text, what", [
    ("Q8ZR2LX0VT7WN4YS1BK9HD6JM3PF5GC2RX", ""),
    ("q8zr2lx0vt7wn4ys1bk9hd6jm3pf5gc2rx", ""),
    ("aB3dE5gH7jK9mN1p" * 2, "a long random string"),
    ("the login is in .pypirc.", "a credential file"),
    ("it reads ~/.ssh/config", "a credential file")],
    ids=["no small letter", "no capital", "an entropy of exactly 4",
         "a credential file before a full stop", "the ssh folder"])
def test_what_looks_like_a_secret(text, what):
    assert fg.secret_in(text) == what


def test_a_quote_is_read_as_written_and_with_its_escapes_read():
    body = "say " + BS + Q + "hi" + BS + Q + " a" + BS + BS + "b"
    assert fg.read_as(body) == [
        body, "say " + Q + "hi" + Q + " a" + BS + BS + "b",
        "say " + Q + "hi" + Q + " a" + BS + "b"]
    assert fg.read_as("x") == ["x"]


def test_an_empty_quote_before_words_is_read_and_a_second_quote_cuts_it():
    assert fg.quote_of('a.py:3 "" more')[4] == ""
    assert fg.quote_of('a.py:3 "x""y z')[4] is None


@pytest.mark.parametrize("seen, said", [
    ("proposed 3, attached 2", {"proposed": 3, "attached": 2}),
    ("honoured 4", {"proposed": 1, "honoured": 4}),
    ("", {"proposed": 1})],
    ids=["both said", "proposed unsaid", "nothing said"])
def test_a_facts_counters_are_read_from_its_seen_line(seen, said):
    fact = types.SimpleNamespace(get=lambda key: seen)
    assert fg.seen_of(fact) == said


@pytest.mark.parametrize("scope, inside", [
    ("pkg/sub/*.py", True),
    ("pkg/sub/*.md", False),
    ("other/*.py", False),
    ("*.py", True),
    ("facts/*.md", False)],
    ids=["a glob in a folder", "a glob nothing matches", "a folder not there",
         "a glob at the top", "only the store"])
def test_a_glob_scope_is_in_the_place_when_a_file_matches(
        tmp_path, scope, inside):
    for rel in ("pkg/sub/a.py", "top.py", "facts/conventions.md"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x\n", encoding="utf-8")
    assert fg.in_place(tmp_path, scope) is inside


def test_a_gate_issue_naming_one_shell_is_this_hosts_and_refused(tmp_path):
    store, record = tfg.a_store(tmp_path)
    fact, why = store.add(tfg.proposal(
        kind="gate-issue", claim="the gates run under git bash here",
        why="the step reads its paths in that form"), record)
    assert fact is None
    assert "(git bash)" in why


def test_a_convention_naming_two_shells_is_this_hosts_and_refused(tmp_path):
    store, record = tfg.a_store(tmp_path)
    fact, why = store.add(tfg.proposal(
        kind="convention", claim="scripts run in powershell and in cmd.exe",
        why="the step reads its paths in that form"), record)
    assert fact is None
    assert "(powershell)" in why
