"""what the retro's test gate lets a retro add to a start test module, where
it says a file first changed, and what the hook says of a notebook it could
not journal, held exactly: each case here kills a mutant the retro's own
tests let through."""
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import retrofence, shellwrite

from test_outside_writes import edit
from test_retro_hook import a_repo, argv, denied, journal_of

NL = "\n"
START = NL.join([
    '"""the start module."""',
    "import json",
    "LIMIT: int = 3",
    "",
    "",
    "def test_a():",
    "    assert json.dumps(LIMIT) == '3'",
    "",
    "",
    "class TestB:",
    "    def test_b(self):",
    "        assert LIMIT",
    ""])
CLASS_B = START[START.index("class TestB"):]
TEST_A = START[START.index("def test_a"):START.index("class TestB")]
DECORATED = START.replace("class TestB:",
                          "@pytest.mark.slow\nclass TestB(Base):")


def added(*lines, start=START):
    return start + NL.join(lines) + NL


def gate(was, has):
    return retrofence.only_added(
        None if was is None else was.encode(),
        None if has is None else has.encode(), "tests/test_m.py")


@pytest.mark.parametrize("was, has", [
    (START, added("import os")),
    (START, added("", "", "def test_c():", "    assert True")),
    (START, added("", "", "@pytest.mark.slow", "def test_d():",
                  "    assert True")),
    (START, added("", "", "class TestMore:", "    def test_e(self):",
                  "        pass")),
    (START, START.replace("        assert LIMIT\n",
                          "        assert LIMIT\n\n    def test_f(self):\n"
                          "        assert True\n")),
    (DECORATED, added("import os", start=DECORATED)),
    (None, "import os\n")],
    ids=["import", "test", "marked test", "collected class",
         "test inside a collected class", "decorated class kept",
         "nothing before"])
def test_a_new_import_test_or_collected_class_may_be_added(was, has):
    assert gate(was, has) == ""


@pytest.mark.parametrize("was, has, what", [
    (START, added("", "", "def test_a():", "    pass"), "test_a"),
    (START, added("from math import pi as LIMIT"), "LIMIT"),
    (START, added("import json.decoder"), "json"),
    (START, added("", "", "def helper():", "    return 1"), "helper"),
    (START, added("", "", "@pytest.fixture", "def test_data():",
                  "    return 1"), "test_data"),
    (START, added("", "", "class Helper:", "    pass"), "Helper"),
    (START, added("SIZE: int = 2"), "SIZE"),
    (START, START.replace("        assert LIMIT", "        assert not LIMIT"),
     "TestB::test_b"),
    (START, START.replace("class TestB:", "@pytest.mark.slow\nclass TestB:"),
     "TestB"),
    (START, START.replace("class TestB:", "class TestB(object):"), "TestB"),
    (START, START.replace(TEST_A + CLASS_B, CLASS_B + "\n\n" + TEST_A),
     "TestB"),
    (START, START.replace(CLASS_B, ""), "TestB"),
    (START + "\n\n" + CLASS_B, START, "TestB"),
    (None, "LIMIT = 3\n", "LIMIT"),
    (START, None, "line 1,")],
    ids=["a second test_a", "an import over an annotated name",
         "a dotted import over a name", "a helper", "a fixture named test",
         "a class pytest does not collect", "an annotated assignment",
         "a test changed inside a collected class",
         "a new decorator on a collected class",
         "a new base of a collected class",
         "a collected class moved before a test",
         "a collected class taken out",
         "a collected class written twice kept once",
         "an assignment with nothing before", "every statement taken out"])
def test_a_statement_that_is_no_plain_addition_moves_the_module(was, has,
                                                                what):
    why = gate(was, has)
    assert what in why, why


def test_a_byte_that_is_no_utf_8_does_not_make_the_module_unreadable():
    start = START.replace('"""the start module."""',
                          '"""the start module."""  # \xff').encode("latin-1")
    assert retrofence.only_added(start, start + b"import os\n",
                                 "tests/test_m.py") == ""


def test_a_start_test_with_no_start_commit_is_not_run():
    tests = retrofence.Tests(start=SimpleNamespace(start=""))
    assert retrofence.would_allow(tests, None, "tests/test_m.py", b"",
                                  ["tests/test_m.py::test_a"]) == \
        "there is no start commit to run it on"


@pytest.mark.parametrize("was, has, line", [
    (b"a\nc\n", b"a\nb\nc\n", (2, "", "b")),
    (b"a\nb\nc\n", b"a\nc\n", (2, "b", "")),
    (b"a\n", b"a\nb\n", (2, "", "b"))],
    ids=["a line put in", "a line taken out", "a line put at the end"])
def test_the_first_change_names_no_line_on_the_side_it_is_not(was, has,
                                                              line):
    assert retrofence.first_change(was, has) == line


def test_a_line_put_first_in_a_long_repetitive_file_is_seen_as_put_in():
    # difflib's autojunk would call the 300 lines a replacement of line 1
    was = b"".join(b"%d\n" % (i % 3) for i in range(300)) + b"a\n"
    has = b"z\n" + was[:-2] + b"b\n"
    assert retrofence.first_change(was, has) == (1, "", "z")


def test_a_notebook_the_journal_cannot_keep_is_refused_by_its_path(
        tmp_path):
    place, denials = a_repo(tmp_path)
    book = str(place / "pkg" / "n.ipynb")
    code, said = shellwrite.decide(
        argv(place, denials) + [shellwrite.JOURNAL, str(tmp_path / "none")],
        edit(book, "NotebookEdit", cwd=place))
    assert code == 2 and "n.ipynb" in said
    [got] = denied(denials)
    assert got["retro"] == "journal" and got["path"] == book


def test_a_notebook_s_second_spelling_is_refused_by_its_path(tmp_path):
    place, denials = a_repo(tmp_path)
    given = [shellwrite.JOURNAL, str(journal_of(place, tmp_path))]
    first, second = str(place / "N.ipynb"), str(place / "n.ipynb")
    assert shellwrite.decide(argv(place, denials) + given,
                             edit(first, "NotebookEdit", cwd=place)) == \
        (0, "")
    code, said = shellwrite.decide(argv(place, denials) + given,
                                   edit(second, "NotebookEdit", cwd=place))
    assert code == 2 and "n.ipynb" in said
    [got] = denied(denials)
    assert got["retro"] == "spelling" and got["path"] == second


def test_two_statements_swapped_move_the_module():
    swapped = START.replace("import json\nLIMIT: int = 3",
                            "LIMIT: int = 3\nimport json")
    assert "line 3, the assignment to LIMIT" in gate(START, swapped)
