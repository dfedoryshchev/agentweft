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
    "-W error::UserWarning", "--auth -pno:junitxml", "--auth -nauto",
    "--auth -kfoo", "--auth -Werror", "--auth -h", "--auth --cov_x"])
def test_options_with_no_secret_stay_as_they_were_written(opts):
    assert testlog.masked(opts) == opts


@pytest.mark.parametrize("opts", [
    "--ignore='old\\ tests\\'", "-k a\\ b\\", "\\ b\\", "-k 'a\\ b", "'",
    '"', "\\", "-x '\"", '-k "a\\ b\' -x', "--ignore='a \"b'",
    "--rootdir='..\\my dir\\' -x"])
def test_a_value_the_shell_split_refuses_is_masked_and_ends(opts):
    assert testlog.masked(opts) == opts


@pytest.mark.parametrize("opts, said", [
    ("--token abc def\\", "--token <hidden>"),
    ("--token=a\\ b\\", "--token=<hidden>"),
    ("'--token abc", "'--token <hidden>"),
    ("-o 'addopts=--token \"a b\" -x'", "-o 'addopts=--token <hidden>'"),
    ("--dsn https://u:abc@h '", "--dsn https://u:<hidden>@h '")])
def test_a_secret_in_options_that_do_not_split_is_hidden_to_the_end(opts,
                                                                    said):
    assert testlog.masked(opts) == said


@pytest.mark.parametrize("many", [
    "a", "'", '"', "\\", "'\"", "\\ ", "a ", "ab://", "ab:", "-o a=' ' ",
    "--token a ", "\"'\\ "])
def test_masking_ends_in_time_linear_in_the_options(many):
    import time

    for tail in ("", "'", "\\"):
        opts = many * (100000 // len(many)) + tail
        began = time.monotonic()
        testlog.masked(opts)
        assert time.monotonic() - began < 10, (many, tail)


def test_the_shell_line_of_a_run_holds_options_with_a_quoted_backslash(
        monkeypatch):
    opts = "--ignore='old\\ tests\\'"
    monkeypatch.setenv("PYTEST_ADDOPTS", opts)
    assert testlog.shell()["PYTEST_ADDOPTS"] == opts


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
