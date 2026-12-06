what the steps before you found. the lines are quoted from the place as it is now.

rules the work is held to:
- test_calc.py:4 - `total([1, 2, 3]) == 6` must still pass after any edit (from planner)
    4:     assert total([1, 2, 3]) == 6

facts already established:
- planner did: No plan: the request names `calc.py` but asks for no behaviour a test can check, and the project has no spec file. The run stops for the operator. (from planner)
- There is no spec file; the only tracked files are calc.py and test_calc.py, checked with: ls -la && git ls-files && cat -n TASK.md; for f in SPEC*.md docs/spec*; do [ -e "$f" ] && echo "== $f" && cat -n "$f"; done; echo "== calc.py"; cat -n calc.py (from planner)
- `total` reads `xs[0]` without checking for an empty list, checked with: ls -la && git ls-files && cat -n TASK.md; for f in SPEC*.md docs/spec*; do [ -e "$f" ] && echo "== $f" && cat -n "$f"; done; echo "== calc.py"; cat -n calc.py (from planner)
- The current suite passes, checked with: cat -n test_calc.py; echo "---"; python -m pytest -q 2>&1 | tail -5 (from planner)

lines already read:
- calc.py:1-5 - `total` starts from `xs[0]`, so an empty list is not handled (from planner)
    1: def total(xs):
    2:     result = xs[0]
    3:     for x in xs[1:]:
    4:         result += x
    5:     return result
- test_calc.py:1-4 - the only test covers just one list of numbers (from planner)
    1: from calc import total
    2: 
    3: def test_total():
    4:     assert total([1, 2, 3]) == 6
