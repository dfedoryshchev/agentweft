"""what a run's kept test output holds, held exactly: each case here kills
a mutant the keeper's own tests let through."""
import json

import pytest

from agentweft.guardrails import testlog


@pytest.mark.parametrize("opts, said", [
    ("tests -x", "tests -x"),
    ("--token abc tests", "--token <hidden> tests")],
    ids=["a first word with no option before it",
         "the word after a hidden value"])
def test_only_the_value_after_a_secret_option_is_hidden(opts, said):
    assert testlog.masked(opts) == said


@pytest.mark.parametrize("opts, said", [
    ('--db-password "two words" -x', "--db-password <hidden> -x"),
    ("--db-password 'two words' tests", "--db-password <hidden> tests"),
    ('--db-password="two words" -x', "--db-password=<hidden> -x"),
    ('-o "db_password=two words" -x', "-o db_password=<hidden> -x"),
    ("--db-password two\\ words -x", "--db-password <hidden> -x"),
    ("--db-password -abc -x", "--db-password <hidden> -x"),
    ("--db-password -9f", "--db-password <hidden>"),
    ("--dsn 'https://u:two words@h/db'", "--dsn 'https://u:<hidden>@h/db'"),
    ('--db-password "two words', "--db-password <hidden>"),
    ('-o "addopts=-x --token abc" -rs',
     "-o 'addopts=-x --token <hidden>' -rs"),
    ("-o addopts=--token=abc", "-o 'addopts=--token=<hidden>'"),
], ids=["double quotes", "single quotes", "quoted after =", "a quoted -o",
        "a blank escaped", "opens with a dash", "a dash and a digit",
        "a url password with a blank", "a quote never closed",
        "an option inside a quoted value", "an option as a value"])
def test_a_secret_is_hidden_whole(opts, said):
    assert testlog.masked(opts) == said


@pytest.mark.parametrize("opts", [
    "--auth -x", "--auth -rs", "--auth -vv -k a", "--auth -p no:junitxml",
    "--auth --maxfail=1", '-k "a or b" -x', "-m 'not slow'",
    "-W error::UserWarning"])
def test_options_with_no_secret_stay_as_they_were_written(opts):
    assert testlog.masked(opts) == opts


def test_a_kept_console_opens_on_the_shell_sorted_and_holds_no_more(
        tmp_path):
    testlog.Kept(tmp_path).keep("red-first", "without", None)
    text = (tmp_path / "results" / "001-red-first-without.txt").read_text(
        encoding="utf-8")
    assert text.startswith(testlog.SHELL) and text.endswith("}\n")
    shell = text[len(testlog.SHELL):]
    assert shell == json.dumps(json.loads(shell), sort_keys=True) + "\n"
    assert list(json.loads(shell)) == sorted(json.loads(shell))


def test_a_kept_results_file_with_a_byte_that_is_no_utf_8_is_kept(tmp_path):
    results = tmp_path / "junit.xml"
    results.write_bytes(b"<x>\xff</x>")
    testlog.Kept(tmp_path / "run").keep("red-first", "with", "", results)
    assert (tmp_path / "run" / "results" / "001-red-first-with.xml"
            ).read_bytes() == "<x>\ufffd</x>".encode("utf-8")


def test_nothing_printed_is_kept_as_nothing():
    assert testlog.capped(None) == b""
