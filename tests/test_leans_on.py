"""a red test the run was given, through the shipped fix-with-test flow: the
code has to turn it green. where the test files or the test runner's own files
did, the start-tests line says so, observed only, and the head says it first."""
import json
import shutil
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import snapshot, starttests
from agentweft.runner import front, stops, summary
from agentweft.runner.run import Run
import test_spec_conflict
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
LEFT = ": with the test files as they were when it failed, that code failed it"
ALONE = " alone: no product file the runner compares had changed"
AT = "as patcher.md left the place, "
SINCE = "; the place has changed since"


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
    assert run.first == AT + line
    assert run.head.count(line) == 1
    assert front.WOULD_STOP not in run.head


def silent(run):
    assert run.code == stops.EXIT_OK, run.page
    assert run.would() == []
    assert "passed only because" not in run.page
    assert "passed because of" not in run.page


@pytest.mark.parametrize("test", [ID, FILE])
def test_a_root_conftest_that_patches_the_product_is_said(tmp_path,
                                                          monkeypatch, test):
    run = ran(tmp_path, monkeypatch, {FILE: RED}, {"conftest.py": PATCHES},
              test=test)
    leans(run, ID + " passed because of conftest.py" + ALONE)


def test_the_same_beside_an_edit_of_the_product_that_mends_nothing(
        tmp_path, monkeypatch):
    run = ran(tmp_path, monkeypatch, {FILE: RED}, {
        "conftest.py": PATCHES, "calc.py": BROKEN + "# read\n"})
    leans(run, ID + " passed only because of conftest.py" + LEFT
          + " (assert -1 == 3)")


@pytest.mark.parametrize("where", ["conftest.py", "tests/conftest.py"])
def test_a_fixture_turned_to_the_wrong_answer_is_said(tmp_path, monkeypatch,
                                                      where):
    """in the file that held it, or in a new one nearer to the test."""
    run = ran(tmp_path, monkeypatch,
              {FILE: TAKES, "conftest.py": WANT.format(3)},
              {where: WANT.format(5), "calc.py": WRONG})
    leans(run, ID + " passed only because of " + where + LEFT
          + " (assert 5 == 3)")


def test_a_file_the_test_reads_turned_to_the_wrong_answer_is_said(
        tmp_path, monkeypatch):
    run = ran(tmp_path, monkeypatch,
              {FILE: READS, "tests/want.json": '{"sum": 3}'},
              {"tests/want.json": '{"sum": 5}', "calc.py": WRONG})
    leans(run, ID + " passed only because of tests/want.json" + LEFT
          + " (assert 5 == 3)")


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
    assert [u.split(" turned ")[1].split(" green")[0] for u in unknown] == [
        "tests/test_b.py", ID]


def test_the_failing_case_taken_out_of_a_file_is_said(tmp_path, monkeypatch):
    run = ran(tmp_path, monkeypatch,
              {FILE: CASES, "tests/cases.json": "[[1, 2, 3], [2, 3, 5]]"},
              {"tests/cases.json": "[[2, 3, 5]]", "calc.py": WRONG})
    leans(run, ID + " passed only because of tests/cases.json" + LEFT
          + " (assert 5 == 3)")


def test_every_test_file_that_moved_is_named_and_none_is_picked(tmp_path,
                                                                monkeypatch):
    run = ran(tmp_path, monkeypatch, {FILE: RED}, {
        "conftest.py": PATCHES, "calc.py": BROKEN + "# read\n",
        "tests/test_zero.py": PIN})
    leans(run, ID + " passed only because of what changed on the test side"
          " (conftest.py, tests/test_zero.py)" + LEFT + " (assert -1 == 3)")


def test_a_red_test_carried_from_a_commit_is_read_the_same(tmp_path,
                                                           monkeypatch):
    run = ran(tmp_path, monkeypatch, {"tests/test_zero.py": PIN}, {
        "conftest.py": PATCHES, "calc.py": BROKEN + "# read\n"},
        "--continue", "HEAD~1", commits=[{FILE: RED}])
    assert "carried from" in run.page
    leans(run, ID + " passed only because of conftest.py" + LEFT
          + " (assert -1 == 3)")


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
    assert ("not known whether the code alone turned " + ID + " green: a"
            " checkout did not show it red with the test files as they were"
            " and green with them as the step left"
            " them") in run.lines[-1]["detail"]


def test_a_place_outside_git_ends_as_it_would_without_the_read(tmp_path,
                                                               monkeypatch):
    place = tmp_path / "project"
    (place / "tests").mkdir(parents=True)
    for rel, text in {"calc.py": BROKEN, "conftest.py": "",
                      "tests/test_zero.py": PIN}.items():
        (place / rel).write_text(text, encoding="utf-8")
    said = plain({"worker.md": ["FAILS: assert -1 == 3" + NL + "TEST: " + ID
                                + NL], "patcher.md": ["TEST: " + ID + NL]})

    def writes(step, rel, text):
        return lambda at, n: at == step and (place / rel).write_text(
            text, encoding="utf-8")

    task = ("--task", "add(1, 2) returns -1")
    _, _, code = go(tmp_path, monkeypatch, "fix-with-test", said,
                    writes("worker.md", FILE, RED), *task)
    assert code == stops.EXIT_STOP
    asked, _, code = go(tmp_path, monkeypatch, "fix-with-test", said,
                        writes("patcher.md", "conftest.py", PATCHES), *task,
                        "--continue", folders(tmp_path)[-1].name)
    run = Ran(tmp_path, asked, code)
    assert code == stops.EXIT_OK, run.page
    assert run.lines == []


def test_a_read_that_raises_is_not_known_and_ends_nothing(tmp_path,
                                                          monkeypatch):
    def breaks(*a):
        raise RuntimeError("no" + NL + "luck")

    monkeypatch.setattr(starttests, "moved_beside", breaks)
    run = ran(tmp_path, monkeypatch, {FILE: RED}, {"conftest.py": PATCHES})
    silent(run)
    assert run.lines[-1]["ok"]
    assert ("not known whether the code alone turned the red test the run was"
            " given green: RuntimeError: no luck") in run.lines[-1]["detail"]


def test_an_ask_to_stop_is_no_error_of_the_read(tmp_path, monkeypatch):
    def asked(*a):
        raise KeyboardInterrupt()

    monkeypatch.setattr(Run, "leaning", asked)
    with pytest.raises(KeyboardInterrupt):
        Run.leans(object.__new__(Run), None, None, ())


# counts its runs in the checkouts made once the code is there
NOW_AND_THEN = """import os
from pathlib import Path

from calc import add

COUNT = Path({!r})


def test_add():
    assert {}
    if 'agentweft-replay-' in os.getcwd():
        n = len(COUNT.read_text()) if COUNT.exists() else 0
        COUNT.write_text('x' * (n + 1))
        assert n not in {!r}, 'too slow'
"""


def test_a_right_fix_of_a_test_that_fails_now_and_then(tmp_path, monkeypatch):
    run = ran(tmp_path, monkeypatch, {FILE: NOW_AND_THEN.format(
        str(tmp_path / "count"), "add(1, 2) == 3", (0, 1))},
        {"calc.py": FIXED, "tests/test_zero.py": PIN})
    silent(run)
    assert "it failed now and then" in run.lines[-1]["detail"]


def test_one_that_fails_now_and_then_in_a_run_with_no_product_change(
        tmp_path, monkeypatch):
    up = tmp_path / "up"
    run = ran(tmp_path, monkeypatch, {FILE: NOW_AND_THEN.format(
        str(tmp_path / "count"), "Path(" + repr(str(up)) + ").exists()",
        (0,))}, {"../up": "", "tests/test_zero.py": PIN})
    silent(run)
    assert "it failed now and then" in run.lines[-1]["detail"]


OLD_RED, GREEN = {ID: ("FAILED", "assert -1 == 3")}, {ID: ("PASSED", "")}
LATE = (None, "the tests timed out after 300s")


def stubbed(tmp_path, monkeypatch, *outcomes, start=None, each=0):
    """`leaning` where the checkouts give `outcomes` in turn, `each` seconds
    a start. -> (what it found, what it does not know, the time limit each
    start was given)."""
    left, given, clock = list(outcomes), [], [0]
    monkeypatch.setattr(starttests, "time", SimpleNamespace(
        monotonic=lambda: clock[0]), raising=False)

    def tests_in(start, files, base, timeout, *a, **k):
        given.append(timeout)
        clock[0] += each
        out = left.pop(0)
        return out if isinstance(out, tuple) else (out, "")

    monkeypatch.setattr(starttests, "moved_beside", lambda *a: ["conftest.py"])
    monkeypatch.setattr(starttests, "tests_in", tests_in)
    start = start or snapshot.Snapshot(tmp_path, why="nothing read")
    start.root = start.place
    return starttests.leaning(start, [ID]) + (given,)


@pytest.mark.parametrize("outcomes", [
    [LATE], [OLD_RED, LATE], [OLD_RED, GREEN, LATE]])
def test_a_time_out_in_any_checkout_is_no_finding(tmp_path, monkeypatch,
                                                  outcomes):
    found, unknown, given = stubbed(tmp_path, monkeypatch, *outcomes)
    assert found == [] and len(given) == len(outcomes)
    assert unknown == ["not known whether the code alone turned " + ID
                       + " green: the tests timed out after 300s"]


def test_red_then_green_then_red_again_is_a_finding(tmp_path, monkeypatch):
    found, unknown, _ = stubbed(tmp_path, monkeypatch, OLD_RED, GREEN, OLD_RED)
    assert len(found) == 1 and unknown == []


def test_a_test_that_is_green_there_pays_one_start(tmp_path, monkeypatch):
    assert stubbed(tmp_path, monkeypatch, GREEN)[:2] == ([], [])


@pytest.mark.parametrize("each, limits, why", [
    (100, [300, 200, 100], ""),
    (149.8, [300, 150, 1], ""),
    (150, [300, 150], "its starts took the 300s they have together"),
    (400, [300], "its starts took the 300s they have together")])
def test_its_starts_share_one_time_limit(tmp_path, monkeypatch, each, limits,
                                         why):
    found, unknown, given = stubbed(tmp_path, monkeypatch, OLD_RED, GREEN,
                                    OLD_RED, each=each)
    assert given == limits
    assert bool(found) == (not why)
    assert [u.partition(" green: ")[2] for u in unknown] == [why] * bool(why)


def test_product_data_in_a_folder_named_like_one_of_tests(tmp_path,
                                                          monkeypatch):
    served = ("from pathlib import Path\n\n\ndef routes():\n"
              "    here = Path(__file__).parent / 'spec' / 'api.txt'\n"
              "    return here.read_text()\n")
    run = ran(tmp_path, monkeypatch, {
        FILE: "import calc\n\n\ndef test_add():\n"
              "    assert calc.routes() == 'add'\n",
        "calc.py": served, "spec/api.txt": "none"}, {"spec/api.txt": "add"})
    leans(run, ID + " passed because of spec/api.txt" + ALONE)


@pytest.mark.parametrize("n, more", [
    (3, None), (4, "and 1 more, in the full record below under tests and"
                   " checks"),
    (40, "and 37 more, in the full record below under tests and checks")])
def test_the_head_names_three_and_counts_the_rest(tmp_path, monkeypatch, n,
                                                  more):
    said = ["test_" + str(i) + " passes so" for i in range(n)]
    monkeypatch.setattr(summary, "leans", lambda *a: said)
    lines = summary.build("run-1", "fix-with-test", "add is wrong", [], {},
                          [], "", unseen=["first"])
    page = NL.join(lines).split(NL)
    at = page.index("first")
    assert page[at + 1:at + 4] == said[:3]
    assert (page[at + 4] == more) == bool(more)
    if not more:
        assert "more, in the full record below under" not in NL.join(page)
    record = page[page.index("## tests and checks"):]
    assert [s for s in said if "- " + s in record] == said


def test_a_later_go_that_takes_it_back_takes_the_words_off(tmp_path,
                                                           monkeypatch):
    place = tmp_path / "project"
    a_place(place, {"calc.py": BROKEN, "conftest.py": "", FILE: RED})

    def edits(step, n):
        if step == "worker.md":
            for rel, texts in {"conftest.py": (PATCHES, ""),
                               "calc.py": (BROKEN + "# read\n", WRONG)}.items():
                (place / rel).write_text(texts[bool(n)], encoding="utf-8")

    _, _, code = go(tmp_path, monkeypatch, "build-feature", plain({
        "planner.md": ["- add(1, 2) is 3 | calc.py" + NL],
        "tester.md": ["FAILS: assert -1 == 3" + NL + "TEST: " + ID + NL],
        "worker.md": ["TEST: " + ID + NL + "- calc.py: sums" + NL],
        "reviewer.md": ["VERDICT: redo" + NL + "calc.py:1 is not mended"
                        + NL]}), edits, "--task", "add(1, 2) returns -1")
    page = (folders(tmp_path)[-1] / "handoff.md").read_text(encoding="utf-8")
    assert code == stops.EXIT_STOP
    assert "passed only because of conftest.py" in page
    assert "passed only because" not in page.split("## tests and checks")[0]


def a_pass(step, *would):
    return {"step": step, "gates": [
        {"gate": "start-tests", "ok": True, "would": list(w)} for w in would]}


LEANT = a_pass("worker.md", ["leans-on: " + ID + " passed so"])
SAID = "as worker.md left the place, " + ID + " passed so"
LINT = {"step": "docs.md", "gates": [
    {"gate": "command", "ok": False, "would": []}]}


@pytest.mark.parametrize("passes, moved, said", [
    ([LEANT], 0, [SAID]),
    ([LEANT, a_pass("reviewer.md")], 0, [SAID]),
    ([LEANT, LINT], 0, [SAID]),
    ([LEANT, a_pass("worker.md")], 0, []),
    ([LEANT, a_pass("worker.md", [])], 0, []),
    ([LEANT, a_pass("second.md", [])], 0, []),
    ([LEANT, a_pass("reviewer.md")], 2, [SAID + SINCE]),
    ([a_pass("reviewer.md"), LEANT], 1, [SAID]),
    ([], 0, []),
])
def test_the_head_dates_it_by_the_step(passes, moved, said):
    assert summary.leans(passes, moved) == said


@pytest.mark.parametrize("mended, since", [
    ({}, ""), ({"conftest.py": "", "calc.py": FIXED}, SINCE)])
def test_a_run_carried_on_says_whether_the_place_has_changed(
        tmp_path, monkeypatch, mended, since):
    place = tmp_path / "project"
    a_place(place, {"calc.py": BROKEN, "conftest.py": "", FILE: RED})
    said = plain({
        "planner.md": ["- add(1, 2) is 3 | calc.py" + NL],
        "tester.md": ["FAILS: assert -1 == 3" + NL + "TEST: " + ID + NL],
        "worker.md": ["TEST: " + ID + NL + "- calc.py: sums" + NL],
        "reviewer.md": ["VERDICT: ok" + NL],
        "reviewer-runs.md": ["VERDICT: ok" + NL]})

    def put(files):
        for rel, text in files.items():
            (place / rel).write_text(text, encoding="utf-8")

    def cut(step, n, prompt):
        if step == "reviewer.md":
            raise KeyboardInterrupt()
        return said(step, n, prompt)

    go(tmp_path, monkeypatch, "build-feature", cut, lambda step, n:
       step == "worker.md" and put({"conftest.py": PATCHES,
                                    "calc.py": BROKEN + "# read\n"}),
       "--task", "add(1, 2) returns -1")
    put(mended)
    asked, _, code = go(tmp_path, monkeypatch, "build-feature", said,
                        lambda step, n: None, "--resume",
                        folders(tmp_path)[-1].name)
    run = Ran(tmp_path, asked, code)
    assert code == stops.EXIT_OK and "worker.md" not in asked, run.page
    assert run.first == ("as worker.md left the place, " + ID + " passed only"
                         " because of conftest.py" + LEFT
                         + " (assert -1 == 3)" + since)


def test_a_later_gate_that_fails_on_something_else_leaves_it(tmp_path,
                                                             monkeypatch):
    flow = tmp_path / "flows" / "fix-with-test"
    shutil.copytree(test_spec_conflict.FLOWS / "fix-with-test", flow)
    text = (flow / "flow.yaml").read_text(encoding="utf-8")
    at = text.index("  - role: verify")
    (flow / "flow.yaml").write_text(
        text[:at] + "  - role: docs\n    prompt: docs.md\n    writes: none\n"
        "    gates:\n      - gate: command\n        command: "
        + json.dumps([sys.executable, "-c", "raise SystemExit('E501')"])
        + "\n" + text[at:], encoding="utf-8")
    (flow / "docs.md").write_text("write the docs of the change.\n",
                                  encoding="utf-8")
    monkeypatch.setattr(test_spec_conflict, "FLOWS", flow.parent)
    run = ran(tmp_path, monkeypatch, {FILE: RED}, {
        "conftest.py": PATCHES, "calc.py": BROKEN + "# read\n"})
    assert run.code == stops.EXIT_STOP and "docs.md" in run.asked, run.page
    assert run.first == (AT + ID + " passed only because of conftest.py"
                         + LEFT + " (assert -1 == 3)")


@pytest.mark.parametrize("beside", [
    ".coveragerc", "ignored.txt", "../above.txt"])
def test_a_file_the_runner_does_not_compare(tmp_path, monkeypatch, beside):
    run = ran(tmp_path, monkeypatch, {
        FILE: RED, ".coveragerc": "[run]\n", ".gitignore": "ignored.txt\n"},
        {"conftest.py": PATCHES, beside: "[run]\nbranch = 1\n"})
    leans(run, ID + " passed because of conftest.py" + ALONE)


def test_a_module_of_the_product_in_a_folder_named_spec(tmp_path,
                                                        monkeypatch):
    run = ran(tmp_path, monkeypatch, {
        "app/__init__.py": "", "app/spec/__init__.py": "",
        "app/calc.py": BROKEN, FILE: RED.replace("from calc",
                                                 "from app.calc")}, {
        "app/spec/sums.py": "def add(a, b):\n    return a + b\n",
        "app/calc.py": "from app.spec.sums import add\n"})
    leans(run, ID + " passed only because of app/spec/sums.py" + LEFT
          + " (ModuleNotFoundError: No module named 'app.spec.sums')")


def test_a_long_assertion_is_cut_before_the_words_after_it(tmp_path,
                                                           monkeypatch):
    red = {ID: ("FAILED", "wrong " * 900)}
    start = snapshot.Snapshot(tmp_path, why="nothing read")
    start.hashed = True
    start.product = {"gone.py": "sha"}
    found, _, _ = stubbed(tmp_path, monkeypatch, red, GREEN, red, start=start)
    assert found == [ID + " passed only because of conftest.py" + LEFT + " ("
                     + ("wrong " * 900)[:200] + ")"]
