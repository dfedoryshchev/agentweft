"""a new test whose file cannot be loaded on the start commit for a name the
change adds is red by a missing name, as the red-first gate reads it.

once a product file has moved, the red-test gate runs the step's test on a
checkout of the start commit holding the run's test changes. a test file an
earlier step gave a module-level import of a name the change adds cannot be
loaded there, and pytest exits 4 or 2, not the 1 the gate wants. the output
is read by the red-first gate's own classifier: when the file is one the run
added or changed and what it misses is not in the start tree and is in the
code now, the test is red, labelled `red by a missing name the change adds`.
any other file that does not load (a syntax error, a name the change does not
add, a file the run did not touch) still fails, its cause said in a sentence
the step can act on. `expect` is untouched: exit 1 is red as before, a
missing fixture included, and exit 5 and a path outside the place still
fail.
"""
import subprocess
import sys

sys.path.insert(0, ".")
from agentweft.guardrails import gates, snapshot
from agentweft.runner import summary

NL = chr(10)
FOUND = "def total(xs):" + NL + "    return sum(xs)" + NL
ADDS = FOUND + NL + NL + "def parse(text):" + NL + "    return int(text)" + NL
START = ("from a import total" + NL + NL + NL + "def test_total():" + NL
         + "    assert total([1, 2]) == 3" + NL)
PARSES = (NL + NL + "from a import parse  # noqa: E402" + NL + NL + NL
          + "def test_parse():" + NL + "    assert parse('2') == 2" + NL)
CMD = ["python", "-m", "pytest", "-q", "{test}"]


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


def a_place(tmp_path, start=()):
    where = tmp_path / "place"
    (where / "tests").mkdir(parents=True)
    for rel, text in (("TASK.md", "# a" + NL), ("a.py", FOUND),
                      ("conftest.py", ""), ("tests/test_a.py", START)) \
            + tuple(start):
        (where / rel).write_text(text, encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")
    return where, snapshot.take(where)


def red_test(where, start, test, files):
    """the gate's result on `test` once the product adds `parse` and the run
    wrote `files`, {path: text}."""
    (where / "a.py").write_text(ADDS, encoding="utf-8")
    for rel, text in files.items():
        (where / rel).parent.mkdir(parents=True, exist_ok=True)
        (where / rel).write_text(text, encoding="utf-8")
    gate = gates.build({"gate": "red-test", "red": True, "command": CMD},
                       where=str(where), start=start)
    return gate.run("FAILS: ImportError" + NL + "TEST: " + test + NL)


def test_a_new_test_in_a_file_importing_a_name_the_change_adds_is_red(
        tmp_path):
    where, start = a_place(tmp_path)
    r = red_test(where, start, "tests/test_a.py::test_parse",
                 {"tests/test_a.py": START + PARSES})
    assert r.ok, r.detail
    assert r.detail.startswith("red by a missing name the change adds"
                               " (ImportError), exit ")
    assert r.detail.endswith("(on the start commit, without the product code"
                             " written since)")


def test_the_whole_file_named_is_read_the_same_way(tmp_path):
    where, start = a_place(tmp_path)
    r = red_test(where, start, "tests/test_a.py",
                 {"tests/test_a.py": START + PARSES})
    assert r.ok, r.detail
    assert r.named == ["tests/test_a.py::test_parse"]
    assert r.detail.startswith("red by a missing name the change adds")


def test_the_head_prints_the_label_the_gate_gave():
    detail = ("red by a missing name the change adds (ImportError), exit 4"
              " (on the start commit, without the product code written"
              " since)")
    passes = [{"step": "tester.md", "role": "tester", "seq": 1,
               "gates": [{"gate": "red-test", "ok": True, "detail": detail,
                          "command": "python -m pytest -q {test}"}]}]
    assert summary.red_first(passes) == (
        "gate-proven on tester.md (" + detail
        + ", python -m pytest -q {test})")


def test_a_file_that_does_not_parse_still_fails_saying_so(tmp_path):
    where, start = a_place(tmp_path)
    r = red_test(where, start, "tests/test_b.py::test_b",
                 {"tests/test_b.py": "def test_b(:" + NL + "    pass" + NL})
    assert not r.ok
    assert "tests/test_b.py did not load on the start commit, so no test in" \
        " it ran: " in r.detail
    assert "SyntaxError" in r.detail


def test_a_name_the_change_does_not_add_still_fails_saying_so(tmp_path):
    where, start = a_place(tmp_path)
    r = red_test(where, start, "tests/test_a.py::test_parse",
                 {"tests/test_a.py": START + PARSES.replace(
                     "import parse ", "import parsed ").replace(
                     "parse('2')", "parsed('2')")})
    assert not r.ok
    assert "did not load on the start commit" in r.detail
    assert r.detail.endswith("a missing name is red only when the start tree"
                             " lacks it and the code now has it, the name the"
                             " change adds (on the start commit, without the"
                             " product code written since)")


def test_a_file_the_run_did_not_touch_still_fails_saying_so(tmp_path):
    where, start = a_place(tmp_path, [(
        "tests/test_given.py", "from a import parse" + NL + NL + NL
        + "def test_given():" + NL + "    assert parse('1') == 1" + NL)])
    r = red_test(where, start, "tests/test_given.py::test_given",
                 {"tests/test_a.py": START + NL + NL + "def test_more():" + NL
                  + "    assert True" + NL})
    assert not r.ok
    assert "tests/test_given.py is not a test file this run added or" \
        " changed, so it shows nothing the run wrote" in r.detail


def test_exit_5_and_a_path_outside_the_place_still_fail(tmp_path):
    where, start = a_place(tmp_path)
    r = red_test(where, start, "tests/test_none.py",
                 {"tests/test_none.py": "x = 1" + NL})
    assert not r.ok
    assert r.detail.startswith("exit 5, wanted 1: ")
    r = red_test(where, start, "../outside.py::test_x", {})
    assert not r.ok
    assert "is outside" in r.detail


def test_a_missing_fixture_is_exit_1_and_red_as_before(tmp_path):
    """`expect` is untouched: pytest exits 1 on a test whose fixture is not
    there, and the gate reads exit 1 as red, as it did before."""
    where, start = a_place(tmp_path)
    r = red_test(where, start, "tests/test_a.py::test_fixture",
                 {"tests/test_a.py": START + NL + NL
                  + "def test_fixture(nowhere):" + NL + "    assert True" + NL})
    assert r.ok
    assert r.detail.startswith("red, exit 1")
