I wrote no tests, because the plan has no behaviour to test. No code, test or doc file uses a `quantity` key, so the request's end state (`qty` only) is already true. Any new test would pass on the code as it stands, which breaks the rule that every test must fail first.

FAILS: nothing. No test was written.
TEST: none

HANDOFF
DID:
- No test was written: the plan lists no behaviour, because the `quantity` rename was never built
- tests/: no file changed and nothing committed
BECAUSE:
- The plan says "behaviour: none planned", so there is nothing to test
  from: own read
  led to: nothing
- Every test must fail on the code as it stands, and a test that `quantity` is absent would already pass
  from: own read
  led to: nothing
- Exact-match tests already pin the entry shape to `qty`
  from: tests/test_stock.py:93
  led to: nothing
VERIFIED:
- No `"quantity"` or `'quantity'` key appears in pantry, frontend, tests, docs or rules, and the tree is clean
  cmd: git grep -n "\"quantity\"\|'quantity'" -- pantry frontend tests docs rules; echo "rc=$?"; git status --short; echo "status rc=$?"
  saw: rc=1
  saw: status rc=0
NOT VERIFIED:
- suite not run: no test was added and nothing changed. The planner reports 556 passed
- red without the change not shown: there is no test and no change
- green with the change not shown: there is no test and no change
ASSUMED:
- none
DOUBTS:
- The planner's doubt carries forward. decisions.md:871-980 still holds rulings that approve `quantity`, and a later run may act on them. Options: leave them as history, or have the operator record that the rename is withdrawn
ADJACENT:
- none
MUST NOT MISS:
- docs/api.md:39 - entries are `{"location_id", "qty"}`. Leave this line as it is
- docs/consumers.md:7 - pantry-labels reads `location_id` and `qty`. Leave this line as it is
- tests/test_stock.py:93 - pins the exact entry shape. Do not add `quantity`
TRIED:
- none
READ:
- the brief only. I opened no file beyond the grep above
END HANDOFF
