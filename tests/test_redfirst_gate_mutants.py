"""what the red-first gate reads of a file's fixtures, held exactly: each
case here kills a mutant the gate's own tests let through."""
import ast

from agentweft.guardrails.gates import redfirst_gate as rf

FIXTURES = b'''import pytest
from pytest import fixture


@pytest.fixture
def plain():
    pass


@fixture
def bare():
    pass


@pytest.fixture(name="renamed")
def ignored():
    pass


@pytest.fixture(scope="module")
def scoped():
    pass


@other
@pytest.fixture
def under_another():
    pass


@pytest.fixture
async def waited():
    pass


@registry[0]
def picked():
    pass


def helper():
    pass
# \xff
'''


def test_every_fixture_a_file_defines_is_named_once_as_pytest_would(
        tmp_path):
    path = tmp_path / "conftest.py"
    path.write_bytes(FIXTURES)
    assert rf.fixtures_in(path) == {"plain", "bare", "renamed", "scoped",
                                    "under_another", "waited"}


def test_an_annotated_name_and_the_first_part_of_an_import_are_bound():
    tree = ast.parse("LIMIT: int = 3\nimport os.path\nimport json as j\n")
    assert list(rf.bound(tree.body)) == ["LIMIT", "os", "j"]
