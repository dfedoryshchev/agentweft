"""which flows the red-order proof watches, the command it runs one test
with, how it keys a test path and what a saved proof reads back as, held
exactly: each case here kills a mutant the proof's own tests let through."""
import json
import os
import types

import pytest

from agentweft.guardrails import redorder


def flow(*steps):
    return types.SimpleNamespace(steps=list(steps))


@pytest.mark.parametrize("steps, said", [
    ([{"writes": "tests"}], True),
    ([{"writes": "product"}], True),
    ([{"writes": "docs"}], False),
    ([{}], False),
    ([{"writes": "docs"}, {"writes": "tests"}], True)],
    ids=["tests", "product", "docs", "nothing said", "a later step"])
def test_a_flow_is_ordered_when_a_step_writes_tests_or_product(steps, said):
    assert redorder.ordered(flow(*steps)) is said


ONE = ["python", "-m", "pytest", "{test}"]


@pytest.mark.parametrize("steps, cmd", [
    ([{"gates": [{"gate": "red-test", "command": ONE}]}], ONE),
    ([{"gates": [{"gate": "red-first", "command": tuple(ONE)}]}], ONE),
    ([{"gates": [{"gate": "command", "command": ONE}]}], None),
    ([{"gates": [{"gate": "red-test", "command": ["pytest"]}]}], None),
    ([{"gates": [{"gate": "red-test", "command": "pytest {test}"}]}], None),
    ([{}, {"gates": [{"gate": "red-test", "command": ["pytest"]},
                     {"gate": "red-first", "command": ONE}]}], ONE)],
    ids=["a red-test gate", "a red-first gate as a tuple", "another gate",
         "no {test} in it", "a string", "the first that runs one test"])
def test_the_command_that_runs_one_test(steps, cmd):
    assert redorder.test_command(flow(*steps)) == cmd


@pytest.mark.parametrize("path, key", [
    ("tests\\test_a.py", "tests/test_a.py"),
    ("./tests/test_a.py", "tests/test_a.py"),
    ("Tests/Test_A.py", "tests/test_a.py" if os.name == "nt"
     else "Tests/Test_A.py"),
    (None, ".")],
    ids=["a windows separator", "a leading dot folder",
         "case kept where the system keeps it", "no path"])
def test_a_test_path_is_one_key(path, key):
    assert redorder.norm(path) == key


def test_a_saved_proof_reads_back_and_a_broken_one_reads_as_none(tmp_path):
    assert redorder.load(tmp_path) == ("", None)
    (tmp_path / redorder.FILE).write_text(
        json.dumps({"skip": "no tests", "proof": {"how": "gate"}}),
        encoding="utf-8")
    assert redorder.load(tmp_path) == ("no tests", {"how": "gate"})
    (tmp_path / redorder.FILE).write_text("[1]", encoding="utf-8")
    assert redorder.load(tmp_path) == ("", None)
    (tmp_path / redorder.FILE).write_bytes(b'{"skip": "caf\xc3\xa9"}')
    assert redorder.load(tmp_path) == ("caf\u00e9", None)
