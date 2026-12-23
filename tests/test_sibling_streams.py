"""the sibling proof reads a pytest run's closing tally off the stream pytest
wrote it to: words a test or a plugin prints on stderr after it, a tally of
their own among them, are not the run's. on a real pytest run in a git
place."""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import snapshot
from agentweft.runner import asking
from test_plain_console import ALONE, NL, a_place, write

NEW = "tests/test_new.py::test_x"


@pytest.mark.parametrize("after", ["", "1 error in 0.01s", "2 passed in 0.10s"])
def test_a_tally_on_stderr_is_not_the_run_s(tmp_path, after):
    place = a_place(tmp_path, {"a.py": "def f():" + NL + "    return 2" + NL})
    start_ = snapshot.take(place)
    write(place, {
        "tests/conftest.py": "import sys" + NL + NL
        + "def pytest_unconfigure(config):" + NL
        + "    sys.__stderr__.write(" + repr(after + NL) + ")" + NL,
        "tests/test_new.py": "import a" + NL + NL + "def test_x():" + NL
        + "    assert a.f() == 1" + NL})

    class Run:
        class fm:
            steps = [{"gates": [{"gate": "red-first",
                                 "command": ALONE[:-1] + ["-rN", "{test}"]}]}]
        start = start_
        workdir = str(place)

    assert asking.sibling_red(Run, NEW, ["a.py:2"]) == ("assertion", "")
