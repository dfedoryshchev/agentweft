what the steps before you found. the lines are quoted from the place as it is now.

rules the work is held to:
- test_calc.py:4 - `total([1, 2, 3]) == 6` must stay green after the fix. A likely fix is to start from 0 (or use `sum(xs)`) instead of `xs[0]`. That would change behaviour for non-numeric lists such as strings, which `xs[0]` seeding currently supports. Unsure whether any caller relies on this, since there are no other callers in the repo. (from worker)
    4:     assert total([1, 2, 3]) == 6
- test_calc.py:4 - `total([1, 2, 3]) == 6` must stay green. (from patcher)
    4:     assert total([1, 2, 3]) == 6
- test_calc.py:7 - `total([]) == 0` is the behaviour this run adds. (from patcher)
    7:     assert total([]) == 0

facts already established:
- worker did: The new test test_calc.py::test_total_empty_list_is_zero fails on the current code. The cause is that `total` seeds `result` with `xs[0]`, which raises IndexError when the list is empty. Not fixed, as the request asked. (from worker)
- The new test fails on the unpatched code with IndexError at calc.py:2, and the existing test still passes., checked with: python -m pytest -q test_calc.py 2>&1 | tail -15 (from worker)
- The repo has no spec files., checked with: Glob "**/{TASK.md,SPEC*.md,spec*}" @PLACE@ (from worker)
- The repo tracks only calc.py and test_calc.py., checked with: git ls-files && ls -a (from worker)
- patcher did: `total([])` now returns 0 instead of raising IndexError. The cause was `result = xs[0]` on an empty list. The fix is an empty-input guard that returns 0 before that line. (from patcher)
- The whole suite passes with the patch, including the new test and the existing one., checked with: cd @PLACE.p@ && python -m pytest -q -v 2>&1 | tail -6 (from patcher)
- The given test turned green with the guard alone, before the extra test was added., checked with: cd @PLACE.p@ && python -m pytest -q 2>&1 | tail -5 (from patcher)
- The diff is the guard in calc.py and one new test in test_calc.py., checked with: cd @PLACE.p@ && git diff (from patcher)

lines already read:
- calc.py:1-5 - `result = xs[0]` at line 2 is the crash point (from worker)
    1: def total(xs):
    2:     if not xs:
    3:         return 0
    4:     result = xs[0]
    5:     for x in xs[1:]:
- test_calc.py:1-4 - the only existing test covers `[1, 2, 3]` (from worker)
    1: from calc import total
    2: 
    3: def test_total():
    4:     assert total([1, 2, 3]) == 6
- calc.py:1-5 - `result = xs[0]` was the crash point; the loop over `xs[1:]` is the only other branch. (from patcher)
    1: def total(xs):
    2:     if not xs:
    3:         return 0
    4:     result = xs[0]
    5:     for x in xs[1:]:
- test_calc.py:1-7 - `test_total` plus the worker's new empty-list test. (from patcher)
    1: from calc import total
    2: 
    3: def test_total():
    4:     assert total([1, 2, 3]) == 6
    5: 
    6: def test_total_empty_list_is_zero():
    7:     assert total([]) == 0
