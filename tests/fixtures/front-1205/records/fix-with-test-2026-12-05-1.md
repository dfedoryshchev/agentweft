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
