"""a run that waited for the operator and was carried on ends as the same run
ends with no wait: work a step left undone leaves it `done in part` unless a
later step worked after it, however many legs it took. what the operator
changed while it waited is said on the part's line and turns nothing `done`.

whole rounds on the shipped build-feature, on fake answers and a real git
place, held by the exit code and the head."""
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import front, stops
from test_spec_conflict import NL, a_place, folders, go, plain
from test_step_question_route import block

CALC = "def add(a, b):" + NL + "    return a + b" + NL
BUILT = CALC + NL + NL + "def mul(a, b):" + NL + "    return a * b" + NL
MUL = ("def test_mul():" + NL + "    from calc import mul" + NL + NL
       + "    assert mul(2, 3) == 6" + NL)
PLAN = ("- behaviour: mul(2, 3) is 6" + NL + "  file: calc.py" + NL
        + "  spec: nothing in the spec" + NL + block())
TESTER = ("FAILS: ImportError: cannot import name 'mul'" + NL
          + "TEST: tests/test_mul.py" + NL)
WORKER = "- calc.py: mul" + NL
OK = "VERDICT: ok" + NL
UP = "ESCALATE: the operator's call" + NL
PART = 'LEFT UNDONE: "round floats" - it needs a rule' + NL
LEFT = ('- "round floats" - worker.md left it undone: it needs a rule')


def needs(question):
    return "NEEDS: " + question + NL + block()


def feature(tmp_path, monkeypatch, said, *extra):
    place = tmp_path / "project"
    if not place.exists():
        a_place(place, {"calc.py": CALC, "conftest.py": "", "TASK.md":
                        "# calc" + NL + NL + "mul(a, b) is a times b" + NL})

    def edits(step, n):
        if step == "tester.md":
            (place / "tests").mkdir(exist_ok=True)
            (place / "tests" / "test_mul.py").write_text(MUL,
                                                         encoding="utf-8")
        if step == "worker.md" and not said.get(step, [""])[0].startswith(
                "NEEDS: "):
            (place / "calc.py").write_text(BUILT, encoding="utf-8")
    base = {"planner.md": [PLAN, UP], "tester.md": [TESTER + block()],
            "worker.md": [WORKER + block()], "reviewer.md": [OK],
            "reviewer-runs.md": [OK]}
    return go(tmp_path, monkeypatch, "build-feature",
              plain(dict(base, **said)), edits, *(extra or (
                  "--task", "add mul(a, b), and round floats")))


def carried(tmp_path, monkeypatch, said, answer="1. yes"):
    return feature(tmp_path, monkeypatch, dict({"planner.md": [UP]}, **said),
                   "--resume", folders(tmp_path)[-1].name, "--answer", answer)


def head(tmp_path):
    return (folders(tmp_path)[-1] / "handoff.md").read_text(
        encoding="utf-8").split(NL)


def left(lines):
    """the parts under `## left undone`."""
    out = []
    for line in lines[lines.index(front.LEFT) + 1:] if front.LEFT in lines \
            else ():
        if not line.startswith("- "):
            break
        out.append(line)
    return out


@pytest.mark.parametrize("parks", [0, 1, 2])
def test_a_part_nothing_worked_after_ends_the_run_done_in_part_however_it_ran(
        tmp_path, monkeypatch, parks):
    asks = [needs("which name, take %d?" % n) for n in range(parks)] + [OK]
    asked, _, code = feature(tmp_path, monkeypatch, {
        "worker.md": [WORKER + PART + block()], "reviewer.md": [asks[0]]})
    for said in asks[1:]:
        assert code == stops.EXIT_STOP, asked
        asked, _, code = carried(tmp_path, monkeypatch, {"reviewer.md": [said]})
        assert "worker.md" not in asked
    lines = head(tmp_path)
    assert code == stops.EXIT_PART, lines[:12]
    assert ": done in part" in lines[0]
    assert left(lines) == [LEFT]
    assert front.LEFT_EARLIER not in lines and front.TAKEN_ON not in lines


def by_hand(place, **files):
    for name, text in files.items():
        name = name.replace("__", "/").replace("_DOT_", ".")
        with open(str(place / name), "a", encoding="utf-8") as f:
            f.write(text)


@pytest.mark.parametrize("changed, commits, said", [
    ({"calc_DOT_py": " "}, False, "calc.py"),
    ({"README_DOT_md": "floats round half up"}, False, "README.md"),
    ({"tests__test_mul_DOT_py": "# more" + NL}, False, "tests/test_mul.py"),
    ({"calc_DOT_py": " ", "notes_DOT_md": "a", "one_DOT_py": "a = 1",
      "two_DOT_py": "b = 2"}, True, "calc.py, notes.md, one.py and 1 more"),
    ({}, True, "")],
    ids=["a space in the code", "a doc", "a test", "four files, committed",
         "a commit of the work as it was"])
def test_what_the_operator_changed_while_the_run_waited_is_said_on_the_part(
        tmp_path, monkeypatch, changed, commits, said):
    place = tmp_path / "project"
    feature(tmp_path, monkeypatch, {
        "worker.md": [WORKER + PART + block()],
        "reviewer.md": [needs("which name, take 0?")]})
    by_hand(place, **changed)
    if commits:
        for args in (["add", "-A"], ["commit", "-q", "-m", "by hand"]):
            subprocess.run(["git", "-C", str(place), "-c", "user.email=t@t",
                            "-c", "user.name=t", "-c", "commit.gpgsign=false"]
                           + args, check=True, capture_output=True)
    # a second wait, with nothing changed in it, keeps what the first noted
    carried(tmp_path, monkeypatch, {
        "reviewer.md": [needs("which name, take 1?")]})
    _, _, code = carried(tmp_path, monkeypatch, {"reviewer.md": [OK]})
    lines = head(tmp_path)
    assert code == stops.EXIT_PART, lines[:12]
    assert left(lines) == [LEFT + (
        "; " + said + " changed while the run waited" if said else "")]


def test_a_part_left_again_after_the_wait_says_nothing_of_it(
        tmp_path, monkeypatch):
    place = tmp_path / "project"
    feature(tmp_path, monkeypatch, {
        "worker.md": [WORKER + PART + block()],
        "reviewer.md": [needs("which name, take 0?")]})
    by_hand(place, README_DOT_md="floats round half up")
    carried(tmp_path, monkeypatch, {
        "worker.md": [WORKER + PART + block()],
        "reviewer.md": ["VERDICT: redo" + NL + "1. calc.py: round floats" + NL,
                        needs("which name, take 1?")]})
    _, _, code = carried(tmp_path, monkeypatch, {"reviewer.md": [OK]})
    assert code == stops.EXIT_PART
    assert left(head(tmp_path)) == [LEFT]


def test_every_part_left_before_a_park_is_listed_once(tmp_path, monkeypatch):
    more = 'LEFT UNDONE: "add mul" - "half" of it' + NL
    feature(tmp_path, monkeypatch, {
        "worker.md": [WORKER + PART + more + block()],
        "reviewer.md": [needs("which name?")]})
    _, _, code = carried(tmp_path, monkeypatch, {})
    assert code == stops.EXIT_PART
    assert left(head(tmp_path)) == [
        LEFT, '- "add mul" - worker.md left it undone: "half" of it']


def test_a_part_the_step_does_on_a_later_leg_leaves_the_run_done(
        tmp_path, monkeypatch):
    feature(tmp_path, monkeypatch, {
        "worker.md": [WORKER + PART + block()],
        "reviewer.md": [needs("which name?")]})
    asked, _, code = carried(tmp_path, monkeypatch, {
        "reviewer.md": ["VERDICT: redo" + NL + "1. calc.py: round floats" + NL,
                        OK]})
    lines = head(tmp_path)
    assert "worker.md" in asked and code == stops.EXIT_OK, lines[:12]
    assert left(lines) == []


def test_a_part_a_later_leg_s_product_step_worked_after_leaves_the_run_done(
        tmp_path, monkeypatch):
    feature(tmp_path, monkeypatch, {
        "tester.md": [TESTER + PART + block()],
        "worker.md": [needs("which name?")]})
    asked, _, code = carried(tmp_path, monkeypatch, {})
    lines = head(tmp_path)
    assert asked[0] == "worker.md" and code == stops.EXIT_OK, lines[:12]
    assert left(lines) == []
    assert ('- "round floats" - tester.md left it undone; worker.md changed'
            " the product code after it") in lines
