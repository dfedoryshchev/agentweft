"""a sibling's red-first record is read off only when no test-tree file moved.

the fingerprint of what decides how a sibling test runs is every file of the
test tree as bytes, the sibling's own file and every other test module
included, each conftest.py and pytest.ini over it, and the product. so a
helper in another test module, or a test module a conftest loads as a plugin,
that changed after the record sends the mark to the check that runs.
"""
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from test_sibling_record import SIBLING_WITH, judged_after

NL = chr(10)
UTIL = "def shows(v):" + NL + "    return v" + NL
USES_UTIL = SIBLING_WITH.replace("from helpers import shows",
                                 "from test_util import shows")


def test_a_helper_in_another_test_module_is_part_of_the_fingerprint(
        tmp_path):
    before, after = judged_after(
        tmp_path, {"tests/test_mul.py": USES_UTIL, "tests/test_util.py": UTIL},
        {"tests/test_util.py": "def shows(v):" + NL + "    return True" + NL})
    assert before and after and before != after


def test_a_test_module_a_conftest_loads_as_a_plugin_is_part_of_it(tmp_path):
    before, after = judged_after(
        tmp_path, {"tests/test_mul.py": SIBLING_WITH,
                   "tests/helpers.py": UTIL,
                   "conftest.py": "pytest_plugins = ['tests.test_fixtures']"
                   + NL,
                   "tests/__init__.py": "",
                   "tests/test_fixtures.py": "x = 1" + NL},
        {"tests/test_fixtures.py": "x = 2" + NL})
    assert before and after and before != after


def test_nothing_moved_reads_the_same_fingerprint(tmp_path):
    before, after = judged_after(
        tmp_path, {"tests/test_mul.py": SIBLING_WITH, "tests/helpers.py": UTIL},
        {"tests/test_mul.py": SIBLING_WITH})
    assert before and before == after


def test_a_sibling_file_that_is_not_there_has_no_fingerprint(tmp_path):
    before, after = judged_after(
        tmp_path, {"tests/helpers.py": UTIL}, {"tests/helpers.py": UTIL})
    assert before is None and after is None
