"""every property of the suite runs on the one profile conftest.py loads: a
file with settings of its own would run other examples, another count or a
clock, and the environment name that asks for more would not reach it."""
import ast
import os
import pathlib

import pytest

import conftest

TESTS = pathlib.Path(__file__).resolve().parent
OF_ITS_OWN = {"settings", "seed", "HealthCheck", "Phase", "Verbosity"}


def taken_from_hypothesis(path):
    """-> the names `path` imports from hypothesis itself."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {a.name for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module == "hypothesis"
            for a in node.names}


PROPERTIES = [p for p in sorted(TESTS.rglob("test_*.py"))
              if "given" in taken_from_hypothesis(p)]


@pytest.mark.parametrize("path", PROPERTIES, ids=lambda p: p.name)
def test_a_property_file_holds_no_settings_of_its_own(path):
    assert taken_from_hypothesis(path) & OF_ITS_OWN == set()


def test_the_property_files_are_found():
    assert len(PROPERTIES) >= 9


def test_the_profile_is_the_same_examples_every_run_and_no_clock():
    now = pytest.importorskip("hypothesis").settings.default
    assert now.derandomize is True
    assert now.database is None and now.deadline is None
    assert now.max_examples == int(
        os.environ.get(conftest.FUZZ_EXAMPLES) or 200)
