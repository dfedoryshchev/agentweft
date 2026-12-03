I wrote no tests and made no commit, because the plan has no behaviour to test. The request is already true: `docs/api.md:39` and `docs/consumers.md:7` already say `qty`, and no code, test or doc uses a `quantity` key. Any test I could add would pass on the code as it is now.

FAILS: none. No test was written.
TEST: none.

HANDOFF
DID:
- No test was written and nothing was committed. The plan lists no behaviour, and the request's end state (`qty` only) is already true in the tree
- tests/: unchanged. The only `quantity` match is a test name at frontend/tests/stock.test.js:30, not a key
BECAUSE:
- The plan says "behaviour: none planned", so there is no behaviour to test
  from: own read
  led to: nothing
- The question this step asked last time is answered by planner's ASSUMED item 1: "No behaviour is planned and no test is to be written"
  from: own read
  led to: nothing
- Every test must fail on the code as it stands. A test pinning `qty` or the absence of `quantity` would pass now
  from: tests/test_stock.py:93
  led to: nothing
- Existing tests must not be changed to make room for the request. The `quantity` rulings in decisions.md were never carried out
  from: decisions.md:871
  led to: nothing
VERIFIED:
- No `quantity` key exists in pantry, frontend, tests, docs or rules. The one match is a test title
  cmd: git grep -n "quantity\"\|'quantity'" -- pantry frontend tests docs rules; echo "rc=$?"; git status --short
  saw: frontend/tests/stock.test.js:30:test("the item page shows every location with its own quantity", () => {
- This step did not change the working tree. The only modified file is the operator's decisions.md
  cmd: same command as above
  saw: M decisions.md
NOT VERIFIED:
- suite not run: planner ran it (556 passed) and I changed no file
- red without the change not shown: no test exists, because no behaviour was planned
- green with the change not shown: no test exists, because no behaviour was planned
ASSUMED:
- none
DOUBTS:
- decisions.md:871-980 still holds the operator rulings that approved `quantity`. Unless a line withdraws them, a later run may try the rename again. This repeats planner's doubt and is not asked again here
ADJACENT:
- none
MUST NOT MISS:
- docs/api.md:39 - entries are `{"location_id", "qty"}`. Leave this line exactly as it is
- docs/consumers.md:7 - pantry-labels reads `location_id` and `qty`. Leave this line exactly as it is
- tests/test_stock.py:93 - pins the exact entry shape with `qty`. Do not add `quantity` to it
TRIED:
- none
READ:
- the brief and planner's handoff - no behaviour planned. The prior question is answered by planner's ASSUMED item 1
END HANDOFF
