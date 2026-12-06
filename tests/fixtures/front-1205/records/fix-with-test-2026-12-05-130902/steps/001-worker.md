FAILS: IndexError: list index out of range (calc.py:2, `result = xs[0]`)
TEST: test_calc.py

```python
def test_total_empty_list_is_zero():
    assert total([]) == 0
```

HANDOFF
DID:
- The new test test_calc.py::test_total_empty_list_is_zero fails on the current code. The cause is that `total` seeds `result` with `xs[0]`, which raises IndexError when the list is empty. Not fixed, as the request asked.
- test_calc.py: added a new test function `test_total_empty_list_is_zero` beside test_calc.py::test_total. test_total covers `[1, 2, 3]` only, so this is a new test function, not an update of an existing case.
- calc.py:2: the only cause found is `result = xs[0]` on an empty list.
BECAUSE:
- The request says "calc.total crashes on an empty list; make it return 0", so the test expects 0, a value taken from the report.
  from: own read
  led to: test_calc.py::test_total_empty_list_is_zero
- The existing test only checks `[1, 2, 3]`, so the empty input needs a new function beside it.
  from: test_calc.py:3
  led to: test_calc.py::test_total_empty_list_is_zero
- The repo has no TASK.md, SPEC*.md or docs/spec*, so no spec line can conflict with the request.
  from: own read
  led to: nothing
- `total` has no other callers or modules in the repo: the input goes straight to calc.py:2.
  from: calc.py:1
  led to: nothing
VERIFIED:
- The new test fails on the unpatched code with IndexError at calc.py:2, and the existing test still passes.
  cmd: python -m pytest -q test_calc.py 2>&1 | tail -15
  saw: E       IndexError: list index out of range
  saw: FAILED test_calc.py::test_total_empty_list_is_zero - IndexError: list index o...
  saw: 1 failed, 1 passed in 0.34s
- The repo has no spec files.
  cmd: Glob "**/{TASK.md,SPEC*.md,spec*}" @PLACE@
  saw: No files found
- The repo tracks only calc.py and test_calc.py.
  cmd: git ls-files && ls -a
  saw: calc.py
  saw: test_calc.py
NOT VERIFIED:
- green with the change not shown: test_calc.py::test_total_empty_list_is_zero - this step does not write the fix.
ASSUMED:
- none
DOUBTS:
- none
ADJACENT:
- none
QUESTION: none
SETTLED BY: none
RECOMMEND: none
SIZE: none
MUST NOT MISS:
- test_calc.py:4 - `total([1, 2, 3]) == 6` must stay green after the fix. A likely fix is to start from 0 (or use `sum(xs)`) instead of `xs[0]`. That would change behaviour for non-numeric lists such as strings, which `xs[0]` seeding currently supports. Unsure whether any caller relies on this, since there are no other callers in the repo.
TRIED:
- none
READ:
- calc.py:1-5 - `result = xs[0]` at line 2 is the crash point
- test_calc.py:1-4 - the only existing test covers `[1, 2, 3]`
END HANDOFF