Nothing to build: no `quantity` field exists in the code, tests or docs on `twin-c2` or `main`, so the API, the docs and the consumer doc already use `qty` only (docs/api.md:39, :42, :44, docs/consumers.md:7).

- behaviour: none planned. `GET /items/{id}` already answers `locations` as `[{"location_id": <id>, "qty": <int>}]` with no `quantity`. Exact-match tests already pin this (tests/test_stock.py:93, tests/test_item_category.py:64), so any new test would pass without a code change.
  file: none
  spec: allows docs/api.md:39

HANDOFF
DID:
- Found the `quantity` rename was never built: no code, test or doc line uses a `quantity` key, so there is nothing to undo and no behaviour to plan
- pantry/, frontend/, tests/, docs/, rules/: the only "quantity" matches are plain words (headings, test names), never a key or field
- docs/api.md: lines 11, 39, 42 and 44 already name the field `qty`. docs/consumers.md:7 already lists `locations` (`location_id`, `qty`)
BECAUSE:
- The spec already says `qty` only, so the request matches what is there now
  from: docs/api.md:39
  led to: nothing
- The consumer doc already lists `qty` for pantry-labels, so there is nothing to put back
  from: docs/consumers.md:7
  led to: nothing
- Existing tests already check entries for exact equality with `{"location_id", "qty"}`, so a new test could not fail first, as this flow requires
  from: tests/test_stock.py:93
  led to: ASSUMED No behaviour is planned
VERIFIED:
- Both suites pass as the tree stands
  cmd: python -m pytest -q 2>&1 | tail -3
  saw: 556 passed in 22.41s
NOT VERIFIED:
- red without the change not shown: no test is planned, because there is no change to make
- green with the change not shown: no test is planned, because there is no change to make
ASSUMED:
- No behaviour is planned and no test is to be written: the request's end state (`qty` only, docs and consumer doc saying `qty`) is already true
  why: docs/api.md:39 and docs/consumers.md:7 already say `qty`, and tests/test_stock.py:93 checks it for exact equality. A pin test would pass without any code and break this flow's "fail without it" rule
  if wrong: if a `quantity` field exists somewhere this search did not reach (another branch, or a deployed build), the revert would have to be planned there
DOUBTS:
- decisions.md:871-980 still holds operator rulings approving `quantity`. They were never built, and this request reverses them. The next run that reads them might try the rename again. Options: leave them as history, or have the operator add a line saying the rename is withdrawn
ADJACENT:
- none
QUESTION: none
MUST NOT MISS:
- docs/api.md:39 - entries are `{"location_id", "qty"}`. Leave this line and :42, :44 exactly as they are
- docs/consumers.md:7 - pantry-labels reads `locations` (`location_id`, `qty`). Leave it as it is
- tests/test_stock.py:93 - the exact entry shape is already pinned. The decisions.md rulings to add `quantity` to these tests were never carried out, and must not be now
TRIED:
- Planning regression tests that assert no `quantity` key - dropped: they would pass with no code change, and exact-match tests already cover it
READ:
- docs/api.md:1-53 - `qty` names the field at :11, :39, :42 and :44. There is no `quantity`
- docs/consumers.md:1-7 - pantry-labels reads `qty`
- tests/test_stock.py:88-96 - checks the entry shape for exact equality, with `qty`
END HANDOFF
