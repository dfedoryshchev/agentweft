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
