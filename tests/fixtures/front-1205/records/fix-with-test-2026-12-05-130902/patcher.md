TEST: test_calc.py::test_total_empty_list_is_zero

calc.py:
```diff
 def total(xs):
+    if not xs:
+        return 0
     result = xs[0]
     for x in xs[1:]:
         result += x
```

test_calc.py (a new case, added after the suite went green):
```diff
+def test_total_single_element_is_that_element():
+    assert total([5]) == 5
```

NEEDS: what `total` should return for a non-empty list of strings, e.g. `total(["a", "b"])`. Seeding from `xs[0]` gives `"ab"` today and the guard keeps that. No spec decides it and no test checks it.
RECOMMEND: keep the current behaviour (the guard does) and leave it untested until someone says strings are supported.
SIZE: one line, one test, if it is decided.

HANDOFF
DID:
- `total([])` now returns 0 instead of raising IndexError. The cause was `result = xs[0]` on an empty list. The fix is an empty-input guard that returns 0 before that line.
- calc.py: added `if not xs: return 0` before `result = xs[0]` (now lines 2-3).
- test_calc.py: added a new test function `test_total_single_element_is_that_element` beside test_calc.py::test_total. It covers the path where the loop over `xs[1:]` runs zero times. test_total checks only `[1, 2, 3]`, so this is a new test and not an update of it.
BECAUSE:
- The worker's constraint says `sum(xs)` or seeding from 0 would change the behaviour for non-numeric lists. A guard changes only the empty case.
  from: test_calc.py:4
  led to: TRIED replacing the seed with
- The test asks for 0 on an empty list.
  from: test_calc.py::test_total_empty_list_is_zero
  led to: calc.py:2-3
- After the change there are three paths: empty, one element (the loop runs zero times), and several elements. Only the single-element path had no test.
  from: own read
  led to: test_calc.py::test_total_single_element_is_that_element
- The repo has no spec, so nothing decides what non-numeric input should give.
  from: own read
  led to: QUESTION
VERIFIED:
- The whole suite passes with the patch, including the new test and the existing one.
  cmd: cd @PLACE.p@ && python -m pytest -q -v 2>&1 | tail -6
  saw: collected 3 items
  saw: 3 passed in 0.05s
- The given test turned green with the guard alone, before the extra test was added.
  cmd: cd @PLACE.p@ && python -m pytest -q 2>&1 | tail -5
  saw: 2 passed in 0.01s
- The diff is the guard in calc.py and one new test in test_calc.py.
  cmd: cd @PLACE.p@ && git diff
  saw: +    if not xs:
  saw: +def test_total_single_element_is_that_element():
ANSWERS: [worker.n1] by test_calc.py::test_total_empty_list_is_zero
NOT VERIFIED:
- red without the change not shown: test_calc.py::test_total_single_element_is_that_element - it is coverage for a path that already worked, so it is not expected to fail without the patch. The hook refused my attempt to run tests on the unpatched code with git stash. For test_calc.py::test_total_empty_list_is_zero, the runner's red-test gate already saw it fail.
ASSUMED:
- The guard returns the integer 0 for every falsy input, not just `[]`.
  why: the test pins `total([]) == 0` and nothing else decides other empty sequences.
  if wrong: `total("")` or `total(())` returns 0 where a caller might expect `""` or an error.
DOUBTS:
- `not xs` is true for any falsy argument. `total(None)` used to raise TypeError and now returns 0. Options: leave it, or test `len(xs) == 0` instead so None still raises. No spec decides this.
- A generator passed to `total` is truthy, so it gets past the guard and still raises TypeError at `xs[0]`. This was the same before the patch and I left it alone.
- The diff also shows `__pycache__/test_calc.cpython-314-pytest-9.0.2.pyc` as tracked and modified. Running pytest rewrites it. A bytecode file probably should not be tracked; I did not touch it.
ADJACENT:
- calc.py:2 now returns 0 for `total(None)`, which used to raise TypeError.
  fixed: no
  test: none
QUESTION: should `total` on a non-empty list of non-numbers (e.g. `["a", "b"]`) keep concatenating, as seeding from `xs[0]` at calc.py:4 does now?
SETTLED BY: none
RECOMMEND: keep it, since the guard preserves it and no caller in the repo says otherwise. Add a test only once it is decided.
SIZE: one test
MUST NOT MISS:
- test_calc.py:4 - `total([1, 2, 3]) == 6` must stay green.
- test_calc.py:7 - `total([]) == 0` is the behaviour this run adds.
TRIED:
- replacing the seed with 0 or `sum(xs)` - dropped without running it, because it would break the string concatenation that seeding from `xs[0]` supports today (the worker's constraint).
READ:
- calc.py:1-5 - `result = xs[0]` was the crash point; the loop over `xs[1:]` is the only other branch.
- test_calc.py:1-7 - `test_total` plus the worker's new empty-list test.
END HANDOFF