import datetime
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.orchestrate import decisions

AT = datetime.datetime(2026, 9, 24, 14, 3)


def test_an_entry_is_the_decision_as_a_heading_and_the_why_under_it():
    assert decisions.lines("keep three retries", "the limit resets each minute", AT) == [
        "## 2026-09-24 14:03  keep three retries",
        "",
        "the limit resets each minute",
        "",
    ]


def test_a_decision_with_no_why_is_refused():
    with pytest.raises(ValueError) as e:
        decisions.lines("keep three retries", "  \n", AT)
    assert "keep three retries" in str(e.value)


def test_an_empty_decision_is_refused():
    with pytest.raises(ValueError):
        decisions.lines("", "because", AT)


def test_the_decision_is_one_line_and_the_why_can_be_many():
    with pytest.raises(ValueError):
        decisions.lines("keep three\nretries", "because", AT)
    with pytest.raises(ValueError):
        decisions.lines("keep three\rretries", "because", AT)
    assert decisions.lines("keep three retries", "one\ntwo", AT)[2:4] == ["one", "two"]


def test_it_writes_into_the_folder_it_is_given(tmp_path):
    path = decisions.record(tmp_path / "docs", "keep three retries", "because", AT)
    assert path == tmp_path / "docs" / "decisions.md"
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# decisions\n\n## 2026-09-24 14:03  keep three retries")
    assert text.endswith("\n")


def test_a_second_decision_is_appended_and_the_first_stays(tmp_path):
    decisions.record(tmp_path, "keep three retries", "the limit resets each minute", AT)
    later = AT + datetime.timedelta(days=2)
    decisions.record(tmp_path, "drop to two retries", "three was hiding a real outage", later)
    text = (tmp_path / "decisions.md").read_text(encoding="utf-8")
    assert text.count("# decisions") == 1
    assert text.index("keep three retries") < text.index("drop to two retries")


def test_what_was_written_reads_back_the_same(tmp_path):
    decisions.record(tmp_path, "keep three retries", "the limit resets\neach minute", AT)
    decisions.record(tmp_path, "no cache", "it went stale twice", AT)
    back = decisions.read(tmp_path)
    assert [(d.at, d.decided, d.why) for d in back] == [
        (AT, "keep three retries", "the limit resets\neach minute"),
        (AT, "no cache", "it went stale twice"),
    ]


def test_no_log_is_no_decisions(tmp_path):
    assert decisions.read(tmp_path) == []


def test_a_hand_written_entry_reads_back_too(tmp_path):
    (tmp_path / "decisions.md").write_text(
        "# decisions\n\nsome notes first\n\n"
        "## 2026-01-02 09:00  one repo, not two\n\n"
        "the two halves were the same shape.\n\n- and a list\n",
        encoding="utf-8")
    [d] = decisions.read(tmp_path)
    assert d.decided == "one repo, not two"
    assert d.why == "the two halves were the same shape.\n\n- and a list"


def test_a_log_that_is_not_utf_8_is_refused_naming_the_file(tmp_path):
    (tmp_path / decisions.FILE).write_bytes(
        b"# decisions\n\n## 2026-01-01 10:00  caf\xe9\n\nwhy\n")
    with pytest.raises(ValueError) as e:
        decisions.read(tmp_path)
    assert str(e.value).startswith(str(tmp_path / decisions.FILE) + ": ")
    assert "utf-8" in str(e.value)


def test_an_entry_after_a_hand_edit_with_no_last_newline_reads_back(tmp_path):
    (tmp_path / "decisions.md").write_bytes(
        b"# decisions\n\n## 2026-03-02 10:00  keep the v1 api for now\n\n"
        b"bob asked, until the migration lands")
    decisions.record(tmp_path, "round the product", "the operator said so",
                     at=datetime.datetime(2026, 3, 4, 9, 0))
    assert [d.decided for d in decisions.read(tmp_path)] == [
        "keep the v1 api for now", "round the product"]
    assert decisions.read(tmp_path)[0].why == \
        "bob asked, until the migration lands"


HEADING = "## 2026-01-01 10:00  no cache"
NO_DATE = "## 2026-99-99 10:00  no cache"


@pytest.mark.parametrize("date", ["2026-13-45", "2026-02-30", "0000-01-01"])
def test_a_heading_with_an_impossible_date_is_text(tmp_path, date):
    line = "## " + date + " 10:00  x"
    log = tmp_path / decisions.FILE
    log.write_text(line + "\n\nwhy\n", encoding="utf-8")
    assert decisions.read(tmp_path) == []
    log.write_text("# decisions\n\n" + HEADING + "\n\nwhy\n\n" + line
                   + "\n\nmore\n", encoding="utf-8")
    [d] = decisions.read(tmp_path)
    assert d.why == "why\n\n" + line + "\n\nmore"


@pytest.mark.parametrize("why", [
    HEADING, NO_DATE, "as we said:\n\n" + HEADING + "\n\nbecause\n\nis void",
    "\\" + HEADING, "\\\\" + HEADING + "\n" + HEADING, "\\" + NO_DATE,
    " " + HEADING, "> " + HEADING, "\\n is not a line", "\\# a title",
    HEADING.replace("no cache", "caf\u00e9 \u2028 x")])
def test_a_why_that_holds_a_heading_reads_back_whole(tmp_path, why):
    decisions.record(tmp_path, "keep three retries", why, AT)
    decisions.record(tmp_path, "no log", "it is long", AT)
    assert [(d.at, d.decided, d.why) for d in decisions.read(tmp_path)] == [
        (AT, "keep three retries", why.strip()), (AT, "no log", "it is long")]


@pytest.mark.parametrize("end", ["\r\n", "\r"])
def test_a_heading_after_another_line_end_is_no_entry(tmp_path, end):
    decisions.record(tmp_path, "keep three retries", "one" + end + HEADING,
                     AT)
    [d] = decisions.read(tmp_path)
    assert d.why == "one\n" + HEADING
