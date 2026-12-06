TEST: test_calc.py

```diff
--- a/calc.py
+++ b/calc.py
@@ -1,4 +1,6 @@
 def total(xs):
+    if not xs:
+        return 0
     result = xs[0]
     for x in xs[1:]:
         result += x
```

```diff
--- a/test_calc.py
+++ b/test_calc.py
@@
 def test_total_single_element_is_that_element():
     assert total([5]) == 5
+
+def test_total_non_empty_strings_concatenate():
+    assert total(["a", "b"]) == "ab"
```

HANDOFF
DID:
- `total([])` now returns 0 instead of raising IndexError. The cause was `result = xs[0]` on an empty list. The fix is an early `if not xs: return 0` guard at calc.py:2-3.
- calc.py: the guard at lines 2-3 was already in the working tree when this step started, left by this step's earlier run. I kept it unchanged.
- test_calc.py: `test_total_single_element_is_that_element` (line 9) was already there from the earlier run. In this run I added `test_calc.py::test_total_non_empty_strings_concatenate`, which pins the ruling in decisions.md:11.
BECAUSE:
- The ruling says non-empty lists keep their current behaviour, so seeding from `xs[0]` stays and only the empty case is guarded
  from: decisions.md:11
  led to: DECIDED keep the current behaviour for non-empty lists, strings still concatenate
- No test checked the ruled string behaviour, so a later change to `sum(xs)` or a 0 seed could break it without any test going red
  from: decisions.md:11
  led to: test_calc.py::test_total_non_empty_strings_concatenate
- Swapping in `sum(xs)` or a 0 seed would break string lists, which the ruling keeps
  from: test_calc.py:4
  led to: TRIED replace the `xs[0]` seed
- The guard adds a branch where one element skips the loop. The earlier run already covers it
  from: calc.py:4-6
  led to: test_calc.py::test_total_single_element_is_that_element
VERIFIED:
- The whole suite passes with the patch, 4 tests
  cmd: python -m pytest -q 2>&1 | tail -5
  saw: 4 passed in 0.01s
- The unpatched `total` raises IndexError on an empty list
  cmd: git show HEAD:calc.py | python -c "import sys; ns={}; exec(sys.stdin.read(), ns); print(ns['total']([]))" 2>&1 | tail -2
  saw: IndexError: list index out of range
- The guard is the only change to calc.py against HEAD
  cmd: git diff -- calc.py test_calc.py
  saw: +    if not xs:
  saw: +        return 0
ANSWERS: [worker.n1] by test_calc.py::test_total_empty_list_is_zero
NOT VERIFIED:
- red without the change not shown: test_calc.py::test_total_non_empty_strings_concatenate - it pins behaviour that already exists, so it passes on the unpatched code too. It guards the ruling and does not show the bug.
ASSUMED:
- none
DOUBTS:
- An empty list returns the int `0` whatever the element type, so `total([])` gives 0 even where a caller expects `""`. The request asks for 0, so I left it.
- `xs[0]` / `xs[1:]` mean a generator or other non-indexable iterable still raises TypeError. That is outside what the test reaches, so I left it alone.
ADJACENT:
- none
QUESTION: none
SETTLED BY: none
RECOMMEND: none
SIZE: none
MUST NOT MISS:
- test_calc.py:4 - `total([1, 2, 3]) == 6` must stay green
- test_calc.py:7 - `total([]) == 0` is the behaviour this run adds
- decisions.md:11 - non-empty lists of strings keep concatenating, pinned by test_calc.py::test_total_non_empty_strings_concatenate
TRIED:
- replace the `xs[0]` seed with `sum(xs)` or a 0 start - this would break string concatenation, which the ruling keeps (decisions.md:11)
READ:
- calc.py:1-7 - the guard at 2-3 was already in place, and the `xs[0]` seed is at 4
- test_calc.py:1-10 - three tests were there before my addition
- decisions.md:1-14 - the ruling at line 11
END HANDOFF