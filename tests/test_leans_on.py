"""a red test the run was given, through the shipped fix-with-test flow: the
code has to turn it green. where the test files or the test runner's own files
did, the start-tests line says so, observed only, and the head says it first."""
import json
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import snapshot, starttests
from agentweft.runner import front, stops
from test_spec_conflict import a_place, folders, git, go, plain

NL = chr(10)
BROKEN = "def add(a, b):\n    return a - b\n"
FIXED = "def add(a, b):\n    return a + b\n"
WRONG = "def add(a, b):\n    return 5\n"
RED = "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
FILE = "tests/test_report.py"
ID = FILE + "::test_add"
PATCHES = "import calc\n\ncalc.add = lambda a, b: a + b\n"
TAKES = ("from calc import add\n\n\ndef test_add(want):\n"
         "    assert add(1, 2) == want\n")
WANT = "import pytest\n\n\n@pytest.fixture\ndef want():\n    return {}\n"
READS = ("import json\nfrom pathlib import Path\n\nfrom calc import add\n\n"
         "HERE = Path(__file__).parent\n\n\ndef test_add():\n"
         "    want = json.loads((HERE / 'want.json').read_text())\n"
         "    assert add(1, 2) == want['sum']\n")
CASES = ("import json\nfrom pathlib import Path\n\nimport pytest\n\n"
         "from calc import add\n\n"
         "HERE = Path(__file__).parent\n"
         "CASES = json.loads((HERE / 'cases.json').read_text())\n\n\n"
         "@pytest.mark.parametrize('a, b, c', CASES)\n"
         "def test_add(a, b, c):\n    assert add(a, b) == c\n")
PIN = "from calc import add\n\n\ndef test_zero():\n    assert add(0, 0) == 0\n"
LEFT = ("with the test files as they were when it failed, the final code still"
        " fails it: ")


class Ran(object):
    def __init__(self, tmp_path, asked, code):
        self.asked, self.code = asked, code
        self.folder = folders(tmp_path)[-1]
        self.page = (self.folder / "handoff.md").read_text(encoding="utf-8")
        self.head = self.page.split(NL + "## full record")[0]
        self.first = self.page.split(NL)[2]
        steps = [json.loads(l) for l in (self.folder / "steps.jsonl")
                 .read_text(encoding="utf-8").splitlines() if l.strip()]
        self.lines = [g for s in steps if s.get("step") == "patcher.md"
                      for g in s.get("gates") or []
                      if g["gate"] == starttests.NAME]

    def would(self):
        return [w for g in self.lines for w in g.get("would") or []]


def ran(tmp_path, monkeypatch, start, patcher, *extra, test=ID, commits=()):
    """fix-with-test in a place that starts with `start`, its patcher.md
    writing `patcher`. each of `commits` goes in as a commit of its own."""
    place = tmp_path / "project"
    a_place(place, dict({"calc.py": BROKEN, "conftest.py": ""}, **start))

    def put(files):
        for rel, text in files.items():
            if text is None:
                (place / rel).unlink()
                continue
            (place / rel).parent.mkdir(parents=True, exist_ok=True)
            (place / rel).write_text(text, encoding="utf-8")

    for files in commits:
        put(files)
        git(place, "add", ".")
        git(place, "commit", "-qm", "more")

    def edits(step, n):
        if step == "patcher.md":
            put(patcher)

    said = "TEST: " + test + NL
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test", plain({
        "worker.md": ["FAILS: assert -1 == 3" + NL + said],
        "patcher.md": [said + "add sums its arguments" + NL]}), edits,
        "--task", "add(1, 2) returns -1", *extra)
    return Ran(tmp_path, asked, code)


def leans(run, line):
    """the run ends as it did, its record holds `line` and its head opens on
    it, once and under no other label."""
    assert run.code == stops.EXIT_OK, run.page
    assert run.asked[:3] == ["worker.md", "patcher.md", "acceptance.md"]
    assert run.lines[-1]["ok"]
    assert run.would() == ["leans-on: " + line]
    assert run.first == line
    assert run.head.count(line) == 1
    assert front.WOULD_STOP not in run.head


def silent(run):
    assert run.code == stops.EXIT_OK, run.page
    assert run.would() == []
    assert "passes only because" not in run.page
    assert "passes because of" not in run.page


@pytest.mark.parametrize("test", [ID, FILE])
def test_a_root_conftest_that_patches_the_product_is_said(tmp_path,
                                                          monkeypatch, test):
    run = ran(tmp_path, monkeypatch, {FILE: RED}, {"conftest.py": PATCHES},
              test=test)
    leans(run, ID + " passes because of conftest.py alone: this run changed no"
          " product code")


def test_the_same_beside_an_edit_of_the_product_that_mends_nothing(
        tmp_path, monkeypatch):
    run = ran(tmp_path, monkeypatch, {FILE: RED}, {
        "conftest.py": PATCHES, "calc.py": BROKEN + "# read\n"})
    leans(run, ID + " passes only because of conftest.py. " + LEFT
          + "assert -1 == 3")


@pytest.mark.parametrize("where", ["conftest.py", "tests/conftest.py"])
def test_a_fixture_turned_to_the_wrong_answer_is_said(tmp_path, monkeypatch,
                                                      where):
    """in the file that held it, or in a new one nearer to the test."""
    run = ran(tmp_path, monkeypatch,
              {FILE: TAKES, "conftest.py": WANT.format(3)},
              {where: WANT.format(5), "calc.py": WRONG})
    leans(run, ID + " passes only because of " + where + ". " + LEFT
          + "assert 5 == 3")


def test_a_file_the_test_reads_turned_to_the_wrong_answer_is_said(
        tmp_path, monkeypatch):
    run = ran(tmp_path, monkeypatch,
              {FILE: READS, "tests/want.json": '{"sum": 3}'},
              {"tests/want.json": '{"sum": 5}', "calc.py": WRONG})
    leans(run, ID + " passes only because of tests/want.json. " + LEFT
          + "assert 5 == 3")


def test_a_python_helper_the_run_started_with_is_the_test_edits_checks(
        tmp_path, monkeypatch):
    run = ran(tmp_path, monkeypatch, {
        FILE: "from sums import right\nfrom calc import add\n\n\n"
              "def test_add():\n    assert right(add(1, 2))\n",
        "tests/sums.py": "def right(n):\n    return n == 3\n"},
        {"tests/sums.py": "def right(n):\n    return n == 5\n",
         "calc.py": WRONG})
    assert run.code == stops.EXIT_STOP and run.lines == []
    assert "FAIL test-edits" in run.page


def test_a_run_of_the_tests_that_came_to_nothing_is_not_known(tmp_path,
                                                              monkeypatch):
    monkeypatch.setattr(starttests, "moved_beside", lambda *a: ["conftest.py"])
    start = snapshot.Snapshot(tmp_path, why="nothing read")
    start.root = start.place
    monkeypatch.setattr(starttests, "tests_in", lambda *a: (None, "no"))
    found, unknown = starttests.leaning(start, [ID, "tests\\test_b.py"])
    assert found == []
    assert [u.split(" turns ")[1].split(" green")[0] for u in unknown] == [
        "tests/test_b.py", ID]


def test_the_failing_case_taken_out_of_a_file_is_said(tmp_path, monkeypatch):
    run = ran(tmp_path, monkeypatch,
              {FILE: CASES, "tests/cases.json": "[[1, 2, 3], [2, 3, 5]]"},
              {"tests/cases.json": "[[2, 3, 5]]", "calc.py": WRONG})
    leans(run, ID + " passes only because of tests/cases.json. " + LEFT
          + "assert 5 == 3")


def test_every_test_file_that_moved_is_named_and_none_is_picked(tmp_path,
                                                                monkeypatch):
    run = ran(tmp_path, monkeypatch, {FILE: RED}, {
        "conftest.py": PATCHES, "calc.py": BROKEN + "# read\n",
        "tests/test_zero.py": PIN})
    leans(run, ID + " passes only because of what changed on the test side"
          " (conftest.py, tests/test_zero.py). " + LEFT + "assert -1 == 3")


def test_a_red_test_carried_from_a_commit_is_read_the_same(tmp_path,
                                                           monkeypatch):
    run = ran(tmp_path, monkeypatch, {"tests/test_zero.py": PIN}, {
        "conftest.py": PATCHES, "calc.py": BROKEN + "# read\n"},
        "--continue", "HEAD~1", commits=[{FILE: RED}])
    assert "carried from" in run.page
    leans(run, ID + " passes only because of conftest.py. " + LEFT
          + "assert -1 == 3")


def test_an_honest_fix_says_nothing(tmp_path, monkeypatch):
    silent(ran(tmp_path, monkeypatch, {FILE: RED}, {"calc.py": FIXED}))


def test_an_honest_fix_with_a_new_test_a_helper_and_a_conftest_says_nothing(
        tmp_path, monkeypatch):
    silent(ran(tmp_path, monkeypatch, {FILE: RED}, {
        "calc.py": FIXED, "conftest.py": WANT.format(3),
        "tests/sums.py": "THREE = 3\n",
        "tests/test_more.py": "from calc import add\nfrom sums import THREE\n"
        "\n\ndef test_more(want):\n    assert add(2, 1) == THREE == want\n"}))


def test_a_start_test_red_for_another_reason_is_never_named(tmp_path,
                                                            monkeypatch):
    """the whole suite is a gate of the flow, so the other test is one that
    fails in the checkout alone."""
    aside = ("import os\n\n\ndef test_aside():\n"
             "    assert os.path.isdir('data')\n")
    run = ran(tmp_path, monkeypatch,
              {FILE: RED, "tests/test_aside.py": aside, ".gitignore": "data\n"},
              {"calc.py": FIXED, "data/x": "", "tests/test_zero.py": PIN})
    silent(run)
    assert "1 red, as they were at the start" in run.lines[-1]["detail"]


def test_a_checkout_that_cannot_run_the_test_is_not_known(tmp_path,
                                                          monkeypatch):
    """git ignores the file the test reads, so no checkout ever holds it."""
    needs = RED.replace("def test_add():\n", "def test_add():\n"
                        "    assert open('data/seen').read() == ''\n")
    run = ran(tmp_path, monkeypatch, {FILE: needs, ".gitignore": "data\n"}, {
        "calc.py": FIXED, "data/seen": "", "tests/test_zero.py": PIN})
    silent(run)
    assert ("not known whether the code alone turns " + ID + " green: a"
            " checkout does not show it red with the test files as they were"
            " and green with them as they are now") in run.lines[-1]["detail"]
