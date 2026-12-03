The plan follows. The earlier ruling settles every spec mark below, so this plan raises no new stop.

- behaviour: `POST /items` with `{"name":"rice","qty":2,"unit":"kg"}` returns 201 and `locations == [{"location_id": null, "quantity": 2000}]`. The entry has no `qty` key.
  file: pantry/db/repo.py
  spec: contradicts docs/api.md:39 (already answered by the 2026-12-02 09:43 ruling)
- behaviour: `GET /items/{id}` for that item returns the same entries, keyed `location_id` and `quantity`. A stock row at location 2 holding 1500 ml comes back as `{"location_id": 2, "quantity": 1500}`.
  file: pantry/db/repo.py
  spec: contradicts docs/api.md:42 (already answered by the ruling)
- behaviour: each row of `GET /items` (paged, in the envelope) has `locations` entries with `quantity` and no `qty`.
  file: pantry/db/repo.py
  spec: contradicts docs/api.md:39 (already answered by the ruling)
- behaviour: `GET /items?below=1000` still filters on the summed stock (an item with 500 g is listed, one with 2000 g is not). The listed rows carry `quantity` in their entries. The query parameter keeps the name `below`.
  file: pantry/db/repo.py
  spec: breaks docs/api.md:11 ("only items whose `qty` summed over their `locations`"; already answered by the ruling)
- behaviour: each item in `GET /locations/{id}/items` has its full `locations`, and every entry is `{"location_id", "quantity"}`.
  file: pantry/db/repo.py
  spec: contradicts docs/api.md:39 (already answered by the ruling)
- behaviour: `POST /items/bulk` with the body `name,qty,unit,location\r\nrice,0.5,kg,\r\n` returns 201 and a list whose item has `locations == [{"location_id": null, "quantity": 500}]`. The CSV header still reads `name,qty,unit,location`.
  file: pantry/db/repo.py
  spec: adds to docs/api.md:15 (the request body keeps `qty`; only the answer changes)
- behaviour: `DELETE /items/{id}` returns 200 with the item as it was, its entries keyed `quantity`. `PATCH /items/{id}` with `{"name":"oats"}` returns 200 with entries keyed `quantity`.
  file: pantry/db/repo.py
  spec: contradicts docs/api.md:39 (already answered by the ruling: "every item the API returns")
- behaviour: `POST /items/{id}/moves` with `{"delta": 1, "location_id": 2}` returns the item (pantry/services/stock_moves.py:29 `return get_item(conn, item_id)`), and its entries are keyed `quantity`.
  file: pantry/db/repo.py
  spec: contradicts docs/api.md:39 (already answered by the ruling)
- behaviour: request bodies still read `qty`. `POST /items` with `{"name":"x","qty":"0.50","unit":"kg"}` stores 500, and `qty_text` comes back as `"0.50"`. `POST /items` with `{"name":"x","quantity":2,"unit":"kg"}` ignores `quantity` and stores 0, the same as an empty `qty`.
  file: pantry/services/items.py
  spec: allows docs/api.md:13
- behaviour: a returned item keeps the key `qty_text` (not `quantity_text`), with the same values as before.
  file: pantry/services/items.py
  spec: breaks docs/api.md:44 ("shown in place of the formatted `qty`"; already answered by the ruling)
- behaviour: `GET /export` does not change. The header is still `item_id,name,unit,location_id,qty`, and an item with no stock still gets a row with `qty` 0.
  file: pantry/services/items.py
  spec: allows docs/api.md:27
- behaviour: in the frontend, `totalQty({unit:"l", locations:[{location_id:1, quantity:1000},{location_id:2, quantity:500}]})` returns 1500, and `shownQty` of that item returns `"1.5 l"`.
  file: frontend/src/logic/format.js
  spec: breaks docs/architecture.md:19 ("formatted from the sum of their `qty`"; already answered by the ruling)
- behaviour: the item page given `locations:[{location_id:2, quantity:1500}]` with unit `l` renders `class="location-qty">1.5 l<` and `class="qty">1.5 l<`.
  file: frontend/src/pages/ItemPage.js
  spec: breaks docs/architecture.md:19 (already answered by the ruling)
- behaviour: the existing tests that assert `e["qty"]` on response entries are rewritten to `e["quantity"]`, and the frontend fixtures that use `locations:[{..., qty}]` become `quantity`. Python examples: tests/test_api_items.py:12, tests/test_stock.py. Frontend examples: frontend/tests/stock.test.js, frontend/tests/item_page.test.js:8, frontend/tests/free_text_unit.test.js:7.
  file: tests/test_api_items.py
  spec: contradicts docs/api.md:39 (already answered by the ruling, which listed tests/test_api_items.py:12)
- behaviour: docs/api.md describes `quantity` as the returned entry field and `qty` as the request field. New lines go under :39, :42 and :11. Changing those lines as they read now is covered by the ruling ("api.md changes to say so").
  file: docs/api.md
  spec: contradicts docs/api.md:39 and docs/api.md:42 (already answered by the ruling)
- behaviour: docs/architecture.md:19 and docs/consumers.md:7 say `quantity` for the `locations` entries.
  file: docs/consumers.md
  spec: breaks docs/consumers.md:7 (already answered by the ruling; this is a breaking change for pantry-labels)
- open: the request does not say whether a `quantity` key sent in a request body is ignored or rejected. Ignoring it is planned above, following docs/api.md:19 ("other body fields are ignored").
- open: the database column stays `stock.qty` (docs/data.md:31). The rename happens in the shape the API returns, not in storage.
- coverage: pantry/db/repo.py - no test checks the keys of a `locations` entry exactly (only `e["qty"]` values are read), so an extra leftover `qty` key would pass unnoticed.

HANDOFF
DID:
- Planned the rename from `qty` to `quantity` in the `locations` entries of every item the API returns, including create, bulk, delete, rename and move answers. Request bodies, `qty_text`, the export CSV and the database column stay as they are.
- frontend/src/logic/format.js:23 and frontend/src/pages/ItemPage.js:21 read `entry.qty` and must read `entry.quantity`.
- docs/api.md, docs/architecture.md, docs/consumers.md: need the new wording.
BECAUSE:
- The ruling overrides docs/api.md:39 and :42 and permits the doc changes.
  from: decisions.md 2026-12-02 09:43
  led to: DECIDED override: quantity replaces qty in every item the API returns; request bodies keep qty; api.md changes to say so.
- An export row is CSV text, not an item the API returns, so the export stays `qty`.
  from: docs/api.md:27
  led to: ASSUMED `GET /export` keeps `qty`
NOT VERIFIED:
- suite not run: this is a planning step and nothing was changed
ASSUMED:
- `GET /export` keeps the header `qty` and its rows.
  why: docs/api.md:27 describes CSV rows, not items, and the ruling says "every item the API returns"
  if wrong: the export header and tests/test_export*.py would need `quantity`
DOUBTS:
- none
ADJACENT:
- none
QUESTION: none
SETTLED BY: none
RECOMMEND: none
SIZE: one line in pantry/db/repo.py, two in the frontend, the doc lines, and rewritten response assertions in about 20 existing test files
MUST NOT MISS:
- docs/api.md:13 - request bodies keep `qty`; only the answers change
- docs/api.md:27 - the export stays `qty` under this plan
TRIED:
- none
READ:
- docs/api.md:1-53 - item shape at :39, :42, :44; export at :27; bulk at :15
END HANDOFF
