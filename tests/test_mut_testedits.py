"""when a test edit only adds parametrize cases, held exactly: each case here
kills a mutant the test-edit gate's own tests let through."""
import ast

import pytest

from agentweft.guardrails import testedits

BASE = '''
@pytest.mark.parametrize("x", [1, 2])
def test_a(x):
    assert x
'''


def fn(source):
    return ast.parse(source).body[0]


@pytest.mark.parametrize("now, grew", [
    (BASE.replace("[1, 2]", "[1, 2, 3]"), 1),
    (BASE, 0),
    (BASE.replace("assert x", "assert True"), 0),
    (BASE.replace("[1, 2]", "[1, 2, 3]").replace("(x)", "(x, y=0)"), 0),
    ("@pytest.mark.slow\n" + BASE.replace("[1, 2]", "[1, 2, 3]"), 0),
    (BASE.replace("[1, 2]", "[1, 3, 4]"), 0),
    (BASE.replace('"x", [1, 2]', '"y", [1, 2, 3]'), 0),
    (BASE.replace("[1, 2])", "[1, 2, 3], indirect=True)"), 0)],
    ids=["a case added", "nothing changed", "the body changed",
         "the arguments changed", "a decorator added", "a case taken out",
         "the argument names changed", "another keyword added"])
def test_an_edit_that_only_adds_cases(now, grew):
    assert testedits.extended_by(fn(BASE), fn(now)) == grew


def test_a_case_added_with_its_id_keeps_every_id():
    was = BASE.replace("[1, 2])", '[1, 2], ids=["a", "b"])')
    now = BASE.replace("[1, 2])", '[1, 2, 3], ids=["a", "b", "c"])')
    assert testedits.extended_by(fn(was), fn(now)) == 1
    moved = BASE.replace("[1, 2])", '[1, 2, 3], ids=["b", "a", "c"])')
    assert testedits.extended_by(fn(was), fn(moved)) == 0


def test_cases_added_under_the_second_of_two_parametrizes_are_counted():
    was = '@pytest.mark.parametrize("y", [5])\n' + BASE
    now = '@pytest.mark.parametrize("y", [5])\n' + \
        BASE.replace("[1, 2]", "[1, 2, 3, 4]")
    assert testedits.extended_by(fn(was), fn(now)) == 2


def test_a_third_argument_that_changed_is_no_extension():
    was = BASE.replace("[1, 2])", "[1, 2], False)")
    now = BASE.replace("[1, 2])", "[1, 2, 3], True)")
    assert testedits.extended_by(fn(was), fn(now)) == 0


def test_cases_added_under_two_parametrizes_are_all_counted():
    was = '@pytest.mark.parametrize("y", [5])\n' + BASE
    now = '@pytest.mark.parametrize("y", [5, 6])\n' + \
        BASE.replace("[1, 2]", "[1, 2, 3]")
    assert testedits.extended_by(fn(was), fn(now)) == 2


def test_a_third_argument_kept_as_it_was_is_an_extension():
    was = BASE.replace("[1, 2])", "[1, 2], False)")
    now = BASE.replace("[1, 2])", "[1, 2, 3], False)")
    assert testedits.extended_by(fn(was), fn(now)) == 1


def test_another_decorator_turned_into_a_parametrize_is_no_extension():
    was = BASE.replace('@pytest.mark.parametrize("x", [1, 2])',
                       "@pytest.mark.slow")
    assert testedits.extended_by(fn(was), fn(BASE)) == 0


def test_ids_that_did_not_name_every_case_are_no_extension():
    was = BASE.replace("[1, 2])", '[1, 2], ids=["a"])')
    now = BASE.replace("[1, 2])", '[1, 2, 3], ids=["a", "b", "c"])')
    assert testedits.extended_by(fn(was), fn(now)) == 0


START = '''import mymod


def test_dump():
    import json
    assert json.loads(json.dumps(mymod.f())) == 1


def test_local():
    expected = 1
    assert mymod.f() == expected
'''


@pytest.mark.parametrize("added", [
    "import json\n",
    "\n\ndef expected():\n    return 1\n"],
    ids=["an import a start test makes in its own body",
         "a helper named like a start test's own local"])
def test_a_name_a_start_test_binds_itself_is_not_code_it_shares(added):
    now = START.replace("import mymod\n", "import mymod\n" + added, 1)
    assert not testedits.added_code(START, now)


def test_a_name_a_start_test_reads_from_the_module_is_still_shared():
    was = "def test_a():\n    assert helper() == 1\n"
    now = "def helper():\n    return 1\n\n\n" + was
    assert testedits.added_code(was, now)


@pytest.mark.parametrize("was", [
    "from lib import *\n\n\n@needs(3)\ndef test_a():\n    needs = 1\n"
    "    assert needs == 1\n",
    "from lib import *\n\n\ndef test_a(n=needs()):\n    needs = 1\n"
    "    assert needs == 1\n",
    "from lib import *\n\n\ndef test_a():\n    global needs\n"
    "    needs = needs(3)\n",
    "from lib import *\n\n\ndef test_a():\n"
    "    assert [1 for needs in (1,)] and needs(3)\n"],
    ids=["its decorator", "its default", "global", "a comprehension's own"])
def test_a_name_a_start_test_reads_past_its_own_binding_is_still_shared(was):
    now = was.replace("import *\n", "import *\n\n\ndef needs(*n):\n"
                      "    return print\n", 1)
    assert testedits.added_code(was, now)
