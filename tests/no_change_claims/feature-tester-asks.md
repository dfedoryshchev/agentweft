FAILS: nothing. The plan names no behaviour, and the state the request asks for (`qty` only, in the API, docs/api.md and docs/consumers.md) is already true. Any test of it passes on the code as it stands.
TEST: none written. No file was added and there is nothing to commit.

The gate wants a test file that does not exist yet. I can't give it one honestly. A test that checks "no `quantity` key, `qty` only" passes now, because tests/test_stock.py:93 and tests/test_item_category.py:64 already pin that exact shape, and they pass. Writing one would break the rule that every test fails on the code as it stands. Writing a test that fails for some other reason would mean inventing a behaviour nobody planned. This step can't fix that. It goes back to the operator, who can either close the request as already done or let the flow run without a red test.

HANDOFF
DID:
- No test written: the plan has no behaviour, and the request's end state (`qty` only) already holds in the code, tests and docs
- tests/: unchanged; no file added, no commit made
BECAUSE:
- the plan lists "behaviour: none planned" and "file: none"
  from: own read
  led to: nothing
- every test must fail on the code as it stands, and a `qty`-only check passes now
  from: tests/test_stock.py:93
  led to: TRIED Writing a pin test asserting
- no `quantity` key exists anywhere in pantry, frontend, tests, docs or rules
  from: own read
  led to: nothing
- the gate wants a red test file, which needs a behaviour that does not hold yet, and none exists
  from: a red-test gate
  led to: QUESTION
VERIFIED:
- No `quantity` key in code, tests, docs or rules. The one match is a test name
  cmd: git grep -n "quantity\"\|'quantity'\|quantity_text\|\.quantity" -- pantry frontend tests docs rules; echo "rc=$?"; git status --short; echo "status rc=$?"
  saw: frontend/tests/stock.test.js:30:test("the item page shows every location with its own quantity", () => {
  saw: status rc=0
- The tests that pin the `{"location_id", "qty"}` entry shape pass as the tree stands
  cmd: python -m pytest -q tests/test_stock.py tests/test_item_category.py 2>&1 | tail -3
  saw: 32 passed in 1.05s
NOT VERIFIED:
- suite not run: I ran only tests/test_stock.py and tests/test_item_category.py, because nothing changed. The planner reports 556 passed on the whole suite
- red without the change not shown: no test was written, because no behaviour is planned
- green with the change not shown: no test and no change
ASSUMED:
- none
DOUBTS:
- decisions.md:871-980 still holds the rulings that approve `quantity` (09:43, 09:45, 09:53). They were never built. A later run may read them and try the rename again. Options: leave them as history, or have the operator record that the rename is withdrawn
ADJACENT:
- none
QUESTION: The request is already satisfied and the plan has no behaviour, so no red test can exist. Should the run close as nothing to do, or does the red-test gate get waived for this run? It turns on docs/api.md:39 already saying `qty`
SETTLED BY: none
RECOMMEND: close the request as already done. docs/api.md:39 and docs/consumers.md:7 already say `qty`, and tests/test_stock.py:93 pins it. A forced test would either pass now or invent a behaviour
SIZE: no code; one operator ruling
MUST NOT MISS:
- docs/api.md:39 - entries are `{"location_id", "qty"}`; leave it, and :42, :44, as they are
- docs/consumers.md:7 - pantry-labels reads `locations` (`location_id`, `qty`); leave it as it is
- tests/test_stock.py:93 - the exact entry shape with `qty` is pinned; do not add `quantity` to it
TRIED:
- Writing a pin test asserting no `quantity` key on `GET /items/{id}` - dropped: it passes on the code as it stands, and the exact-match tests already cover it
READ:
- none beyond the brief; the brief's quotes of docs/api.md, docs/consumers.md and the two test files were enough
END HANDOFF
