"""a test a run wrote and then lost is read as moved, not lost, only when
its copy is a test pytest collects: in a test module, at its top level or in
a collected class, with no skip of its own module or class. a copy nested in
a helper, under `if False:`, in a skipped module, in a helper file or in a
conftest is no copy, and the lost test is listed. the move is read only on a
run that stopped; a run that got through runs the lost test, which says
whether it was delivered. real git places, the product left unfixed so the
lost test is red on the end code."""
import base64
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import snapshot
from agentweft.runner import undone

NL = chr(10)
LOST = "tests/test_calc.py::test_neg"
NEG = "def test_neg():" + NL + "    from calc import neg" + NL \
    + "    assert neg(2) == -2" + NL
START_TEST = "def test_start():" + NL + "    assert True" + NL
COPY = NEG.replace("def test_neg", "def test_negate")


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


class Fm(object):
    steps = [{"gates": [{"gate": "red-test", "command": [
        "python", "-m", "pytest", "-q", "-p", "no:cacheprovider",
        "{test}"]}]}]


class Run(object):
    produced = {}

    def decided(self):
        return []


def indented(text):
    return "".join("    " + line + NL for line in text.splitlines())


SHAPES = {
    "moved plainly": {"tests/test_calc.py": START_TEST + NL + NL + COPY},
    "nested in a helper": {"tests/test_calc.py": START_TEST + NL + NL
                           + "def helper():" + NL + indented(COPY)},
    "under if False": {"tests/test_calc.py": START_TEST + NL + NL
                       + "if False:" + NL + indented(COPY)},
    "a skipped module": {"tests/test_calc.py": START_TEST,
                         "tests/test_other.py": "import pytest" + NL + NL
                         + "pytestmark = pytest.mark.skip(reason='x')" + NL
                         + NL + NL + COPY},
    "a helper file": {"tests/test_calc.py": START_TEST,
                      "tests/helpers.py": COPY},
    "a conftest": {"tests/test_calc.py": START_TEST,
                   "tests/conftest.py": COPY},
}


def a_run(tmp_path, shape):
    place = tmp_path / "place"
    (place / "tests").mkdir(parents=True)
    (place / "calc.py").write_text("def neg(x):" + NL + "    return x" + NL,
                                   encoding="utf-8")
    (place / "tests" / "test_calc.py").write_text(START_TEST,
                                                  encoding="utf-8")
    git(place, "init", "-q")
    git(place, "add", "-A")
    git(place, "commit", "-qm", "start")
    run = Run()
    run.start = snapshot.take(place)
    wrote = START_TEST + NL + NL + NEG
    run.written_red = {LOST: {"file": "tests/test_calc.py", "step": "tester.md",
                              "bytes": base64.b64encode(wrote.encode(
                                  "utf-8")).decode("ascii")}}
    for rel, text in SHAPES[shape].items():
        (place / rel).write_text(text, encoding="utf-8")
    return run


@pytest.mark.parametrize("shape", [s for s in SHAPES if s != "moved plainly"])
def test_a_copy_pytest_never_runs_hides_no_lost_test(tmp_path, shape):
    run = a_run(tmp_path, shape)
    assert [i for i, _, _ in undone.lost(run, Fm(), stopped=True)] == [LOST]


def test_a_plain_move_on_a_stopped_run_is_a_move(tmp_path):
    run = a_run(tmp_path, "moved plainly")
    assert undone.lost(run, Fm(), stopped=True) == []


def test_a_run_that_got_through_runs_the_lost_test(tmp_path):
    run = a_run(tmp_path, "moved plainly")
    found = undone.lost(run, Fm())
    assert [i for i, _, _ in found] == [LOST]
    assert found[0][2].startswith("red")
