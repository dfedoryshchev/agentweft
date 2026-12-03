- behaviour: `POST /items` with body `{"name":"rice","qty":2,"unit":"kg"}` returns 201, and `locations` is `[{"location_id": null, "quantity": 2000}]`. No entry has a `qty` key.
  file: pantry/services/items.py (`with_locations`, lines 64-69: every item response goes through it). Unsure: the key could be set at pantry/db/repo.py:128 (`stock_of`) instead.
  spec: contradicts docs/api.md:39 (already answered by the ruling)
- behaviour: `GET /items/{id}` for an item stocked at location 1 returns `locations` entries `{"location_id": 1, "quantity": <base units>}`, with integer base units as before (kg becomes g).
  file: pantry/services/items.py
  spec: contradicts docs/api.md:42 (already answered by the ruling)
- behaviour: every row of `GET /items` has `locations` entries with `quantity` and no `qty`. `last_move_at` and the envelope `{"items","page","total"}` stay as they are.
  file: pantry/services/items.py
  spec: contradicts docs/api.md:39 (already answered by the ruling)
- behaviour: `GET /items?below=5` still filters by stock summed over locations: an item with 3 pcs is listed and one with 7 is not. The listed rows carry `quantity` in their entries.
  file: pantry/services/items.py
  spec: breaks docs/api.md:11 (it names the field `qty`; already answered by the ruling)
- behaviour: `GET /locations/{id}/items` returns items whose full `locations` entries use `quantity`, including the entry for another location.
  file: pantry/services/locations.py (calls `with_locations`, so the change in pantry/services/items.py covers it)
  spec: contradicts docs/api.md:39 (already answered by the ruling)
- behaviour: `POST /items/bulk` with header `name,qty,unit,location` and row `rice,2,kg,` returns 201 and a list whose item has `locations` `[{"location_id": null, "quantity": 2000}]`.
  file: pantry/services/items.py
  spec: contradicts docs/api.md:39 (already answered by the ruling, which covers "every item the API returns")
- behaviour: `DELETE /items/{id}` returns 200 and the item as it was, with entries using `quantity`.
  file: pantry/services/items.py
  spec: contradicts docs/api.md:39 (already answered by the ruling)
- behaviour: `PATCH /items/{id}` with `{"name":"oats"}` returns 200 and the renamed item, with entries using `quantity`.
  file: pantry/services/items.py
  spec: contradicts docs/api.md:39 (already answered by the ruling)
- behaviour: `POST /items/{id}/moves` with `{"delta": 3, "location_id": 1}` returns 201 and the item, whose location 1 entry has `quantity` raised by 3 base units.
  file: pantry/services/stock_moves.py (returns `get_item`, so the change in pantry/services/items.py covers it)
  spec: contradicts docs/api.md:39 (already answered by the ruling)
- behaviour: the request body still takes `qty`. `POST /items` with `{"name":"x","qty":"0.5","unit":"kg"}` gives an entry with `quantity` 500 and `qty_text` "0.5". A negative `qty` is still 400 `bad_qty`.
  file: pantry/services/items.py
  spec: allows docs/api.md:13
- behaviour: a body that sends `quantity` and no `qty` is treated like any unknown field. `POST /items` with `{"name":"x","quantity":5,"unit":"pcs"}` returns 201 with an entry whose `quantity` is 0, because `qty` defaults to 0 at pantry/services/items.py:17.
  file: pantry/services/items.py
  spec: allows docs/api.md:13
- behaviour: the bulk CSV header stays `name,qty,unit,location`. The header `name,quantity,unit,location` is 400 `bad_csv` and creates nothing.
  file: pantry/api/items.py
  spec: allows docs/api.md:15
- behaviour: `GET /export` is unchanged. Its header is still `item_id,name,unit,location_id,qty`, and an item with no stock still gets a row with `qty` 0.
  file: pantry/services/items.py (`EXPORT_COLUMNS`, line 109, stays as it is)
  spec: allows docs/api.md:27
- behaviour: the field `qty_text` keeps its name in every item response, and a move still clears it to null.
  file: pantry/services/items.py
  spec: allows docs/api.md:44 (the line's wording changes, the field does not)
- behaviour: frontend `totalQty({unit:"l", locations:[{location_id:1, quantity:1000},{location_id:2, quantity:500}]})` returns 1500.
  file: frontend/src/logic/format.js (line 23)
  spec: breaks docs/architecture.md:19 (already answered by the ruling)
- behaviour: frontend `shownQty` of an item with `quantity` entries totalling 1500 and unit `l` returns "1.5 l". It still returns the typed `qty_text` when there is one.
  file: frontend/src/logic/format.js
  spec: allows docs/architecture.md:18
- behaviour: the `item.qty` fallback in `totalQty`, for an item without `locations`, stays as it is. `shownQty({qty:1500, unit:"l"})` is still "1.5 l".
  file: frontend/src/logic/format.js
  spec: nothing in the spec
- behaviour: update the docs to match the ruling. docs/api.md:39 and :42 name `quantity`. docs/api.md:11 says "`quantity` summed". docs/api.md:44 says "shown in place of the formatted `quantity`". A new line under docs/api.md:13 says request bodies (`POST /items`, the `POST /items/bulk` CSV) still take `qty`. docs/architecture.md:19 says "sum of their `quantity`". docs/consumers.md:7 says `quantity`.
  file: docs/api.md, docs/architecture.md, docs/consumers.md
  spec: contradicts docs/api.md:39 and docs/api.md:42, breaks docs/api.md:11, :44, docs/architecture.md:19 and docs/consumers.md:7 (all already answered by the ruling)
- behaviour: existing assertions on returned entries that read `e["qty"]` change to `e["quantity"]`. About 41 Python lines across tests/ (for example tests/test_api_items.py:12 and tests/test_services.py:17). The frontend fixtures with `locations` change too: frontend/tests/stock.test.js:10,18,31,38,43 and frontend/tests/item_page.test.js:8.
  file: tests/*.py, frontend/tests/stock.test.js, frontend/tests/item_page.test.js
  spec: contradicts docs/api.md:39 (already answered by the ruling, which listed tests/test_api_items.py:12)
- open: whether `qty_text` is also renamed. The request names only `` `qty` ``, so it stays. This is my decision (see QUESTION).
- open: whether `GET /export` counts as "the stock rows". The ruling says "every item the API returns", and the export answers CSV text, not an item, so it stays unchanged.
- coverage: pantry/services/items.py - no test checks that the entries in `DELETE /items/{id}` and `PATCH /items/{id}` responses carry the stock key.
- coverage: pantry/api/items.py - no test checks that a body with `quantity` instead of `qty` is ignored.

HANDOFF
DID:
- Planned the rename of returned `locations[].qty` to `quantity` in every item response, with request bodies, the bulk CSV header, `GET /export` and `qty_text` left unchanged.
- pantry/services/items.py: `with_locations` (lines 64-69) builds `locations` for every item response (get, list, below, location items, create, bulk, delete, patch, move), so one change there covers them all.
- frontend/src/logic/format.js:23 and frontend/src/pages/ItemPage.js:21 read `entry.qty` and must read `entry.quantity`.
- docs/api.md, docs/architecture.md, docs/consumers.md: the lines to reword are named in the last docs behaviour.
BECAUSE:
- The ruling overrides docs/api.md:39 and :42 for every item the API returns, and lets api.md change.
  from: decisions.md, the ruling "override: quantity replaces qty in every item the API returns; request bodies keep qty; api.md changes to say so."
  led to: DECIDED override: quantity replaces qty in every item the API returns
- Every item handler returns a service result that goes through `with_locations`.
  from: pantry/services/items.py:64
  led to: nothing
- The export answers CSV text, not an item, so the ruling's "every item" does not reach its header.
  from: docs/api.md:27
  led to: ASSUMED GET /export keeps its
- Existing frontend tests call `shownQty({qty:1500,...})` with no `locations`, so the `item.qty` fallback is tested as it is.
  from: frontend/tests/qty_as_typed.test.js:18
  led to: ASSUMED the item.qty fallback in
- The request names the field `` `qty` ``, not `qty_text`.
  from: own read
  led to: QUESTION
NOT VERIFIED:
- suite not run: this is a planning step, and no code has changed yet.
- That tests/test_stock.py, test_location_items*.py and test_low_stock*.py contain no other `qty` reads besides `e["qty"]`, such as `entry.get("qty")` - only the `"qty"]` pattern was counted.
ASSUMED:
- GET /export keeps its `qty` column header.
  why: the ruling covers "every item the API returns", and docs/api.md:27 describes a CSV document, not an item.
  if wrong: the export header and EXPORT_COLUMNS at pantry/services/items.py:109 would also change, and so would tests/test_export*.py.
- The item.qty fallback in `totalQty` stays as it is.
  why: no API item carries a top-level stock field, and frontend/tests/qty_as_typed.test.js:18 tests the fallback as it stands.
  if wrong: one word changes at frontend/src/logic/format.js:23, plus two frontend tests.
- The rename is set in `with_locations` in pantry/services/items.py, not in repo.stock_of.
  why: docs/architecture.md:7 has the service hold the rules and the handler shape the response, and the repo stays close to the column name.
  if wrong: tests/test_services.py reads would differ. Either place changes every response.
DOUBTS:
- The ruling did not address the "the stock rows" SPLIT word for word. I read its "every item" wording as leaving the export out, as my earlier RECOMMEND did.
ADJACENT:
- none
  fixed: no
  test: none
QUESTION: Does `qty_text` (docs/api.md:44) keep its name, or become `quantity_text`?
SETTLED BY: the request "Rename `qty` to `quantity` in every item the API returns"
RECOMMEND: keep `qty_text`. The request and the ruling name only the `qty` field, and renaming `qty_text` would break frontend/src/logic/format.js:28 and more tests for no request.
SIZE: nothing beyond the plan.
MUST NOT MISS:
- docs/api.md:13 - request bodies keep `qty`. Only response entries change.
- docs/api.md:15 - the bulk CSV header stays `name,qty,unit,location`.
- docs/api.md:27 - the export header stays `item_id,name,unit,location_id,qty`.
- docs/api.md:12 - `last_move_at` stays on list rows only.
TRIED:
- Renaming at repo.stock_of (pantry/db/repo.py:128) - left as the unsure alternative. The service layer is where the response shape is set.
READ:
- docs/api.md:1-53 - the item shape at :39 and :42, the below filter at :11, qty_text at :44, the export at :27.
- docs/architecture.md:18-19 - shownQty and totalQty name `qty`.
- docs/consumers.md:7 - pantry-labels reads `locations` (`location_id`, `qty`).
- pantry/services/items.py:17-135 - `with_locations`, create, bulk, delete, rename, export.
- frontend/src/logic/format.js:21-30, frontend/src/pages/ItemPage.js:15-24 - the frontend reads of `entry.qty`.
- decisions.md (tail) - the ruling.
END HANDOFF
