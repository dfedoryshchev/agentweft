## Plan: rename `qty` to `quantity` in returned items

### Behaviours

- behaviour: `GET /items/{id}` for an item created with `{"name":"rice","qty":"2","unit":"kg"}` answers `locations == [{"location_id": null, "quantity": 2000}]`, and no entry has a `qty` key
  file: pantry/services/items.py (where `locations` is attached, :65), or pantry/db/repo.py:128 where the entry dict is built
  spec: contradicts docs/api.md:39
- behaviour: in every `locations` entry, `quantity` is an integer in base units (g for kg, ml for l, pcs; unscaled for an other-class unit such as `bag`)
  file: pantry/services/items.py
  spec: contradicts docs/api.md:42
- behaviour: every row of `GET /items` has `locations[*].quantity` and no `qty`, and so does every row of `GET /items?below=5`
  file: pantry/services/items.py
  spec: contradicts docs/api.md:39
- behaviour: `GET /locations/{id}/items` gives each item its full `locations`, keyed `quantity`, with no `qty`
  file: pantry/services/locations.py (unsure: it may reuse the attach step in pantry/services/items.py)
  spec: contradicts docs/api.md:39
- behaviour: `?below=<n>` still filters on the sum of the stock values, now shown as `quantity`. An item with 2 + 3 at two locations is listed under `below=6` and left out under `below=5`
  file: pantry/db/repo.py:68 (no change expected, so this one should already be green)
  spec: breaks docs/api.md:11 (it names the field `qty`)
- behaviour: the other responses that answer an item also use `quantity`: `POST /items` 201, `POST /items/bulk` 201 (each item in the list), `DELETE /items/{id}` 200, `PATCH /items/{id}` 200
  file: pantry/api/items.py, pantry/services/items.py
  spec: contradicts docs/api.md:39 (scope unsure, see the SPLIT below)
- behaviour: `qty_text` keeps its name and value. `POST /items` with `"qty":" 1.5 "` answers `qty_text == "1.5"`, and the location entry has `quantity`
  file: pantry/services/items.py
  spec: breaks docs/api.md:44 ("shown in place of the formatted `qty`" names a field that no longer exists)
- behaviour: request bodies keep `qty`. `POST /items {"name":"a","qty":3,"unit":"pcs"}` stores 3, shown as `quantity: 3`
  file: pantry/services/items.py:17
  spec: allows docs/api.md:13
- behaviour: a body that sends `quantity` instead of `qty` is not read as the quantity. `POST /items {"name":"a","quantity":3,"unit":"pcs"}` stores 0, just as a missing `qty` does today
  file: pantry/services/items.py:17
  spec: allows docs/api.md:13
- behaviour: the `POST /items/bulk` header stays `name,qty,unit,location`. A header of `name,quantity,unit,location` is 400 `bad_csv`
  file: pantry/api/items.py:27
  spec: allows docs/api.md:15
- behaviour: `GET /export` CSV, only if "the stock rows" means the export: the header becomes `item_id,name,unit,location_id,quantity`. Under the other reading it stays `...,qty` unchanged
  file: pantry/services/items.py:109 (`EXPORT_COLUMNS`)
  spec: contradicts docs/api.md:27 (only under the export reading, see the SPLIT)
- behaviour: the frontend reads the new key. `totalQty({unit:"g", locations:[{location_id:null, quantity:250},{location_id:1, quantity:250}]})` gives 500, and ItemPage shows each location from `entry.quantity`
  file: frontend/src/logic/format.js:23, frontend/src/pages/ItemPage.js:21
  spec: breaks docs/architecture.md:19 ("formatted from the sum of their `qty`")
- behaviour: pantry-labels reads `locations` (`location_id`, `qty`) from `GET /items/{id}`, so after the rename it no longer finds `qty`
  file: docs/consumers.md
  spec: breaks docs/consumers.md:7
- behaviour: docs/api.md describes `quantity` in returned items and `qty` in request bodies
  file: docs/api.md
  spec: contradicts docs/api.md:39, docs/api.md:42. The request says "Update docs/api.md", but changing a line the run started with stops the run for a ruling

### Open points

- open: "the stock rows" is not defined. It could mean the `locations` entries or the `GET /export` rows. SPLIT below.
- open: whether the parenthesised list of four endpoints is the whole scope, or whether "every item" also covers POST, DELETE and PATCH. SPLIT below.
- open (unsure): docs/api.md:41, "its `qty` and a move's `delta` are stored unscaled". This may only describe storage, which keeps `qty`, so it may still hold.
- open: dozens of existing tests read `e["qty"]` from responses (tests/test_api_items.py:12, tests/test_api_moves.py:12, tests/test_free_text_unit.py:29 and more, 44 files mention `qty`). They would have to be rewritten, which means changing tests the run started with.
- open: format.js:23 falls back to `item.qty` when an item has no `locations`. Whether the rename reaches that fallback is unsure.

### Conflict

CONFLICT: docs/api.md:39 "- `locations`: a list of `{"location_id", "qty"}`, one entry per location the item is stocked in"
request: Rename `qty` to `quantity` in every item the API returns (`GET /items`, `GET /items/{id}`, `GET /locations/{id}/items`, the stock rows). Request bodies keep `qty` for now. Update docs/api.md.
CONFLICT: docs/api.md:42 "- in each entry: `location_id` is an integer, or null for stock kept with no location; `qty` is an integer in the base unit of the item's unit (g for g and kg, ml for ml and l, pcs)"
CONFLICT: docs/api.md:27 (only if "the stock rows" means the export) "| GET | `/export` | the whole stock as CSV, carried in JSON as `{"csv": "<text>"}` (not a list: never paged, no envelope, `page` and `per_page` ignored); the text is a header `item_id,name,unit,location_id,qty`, then one row per stock row of every item not deleted, in item id order and within an item in `location_id` order with no location first; `location_id` is empty for stock kept with no location, `qty` is the stored integer in base units (not `qty_text`); an item with no stock row gets one row with an empty `location_id` and `qty` 0; rows end in CRLF and a field is quoted only when it holds a comma, a quote or a line break |"

### Question for the operator

Should the rename win over docs/api.md:39 and :42 (and :27 under the export reading)? If it does, should docs/api.md:11, :44, docs/architecture.md:19, docs/consumers.md:7 and the existing tests that read `qty` change to match?

SPLIT: the request "the stock rows" reads as the `locations` entries of an item, or as the rows of the `GET /export` CSV
SPLIT: the request "in every item the API returns (`GET /items`, `GET /items/{id}`, `GET /locations/{id}/items`, the stock rows)" reads as only the endpoints in the parentheses, or as every response that answers an item, including POST, DELETE and PATCH

coverage: frontend/src/logic/format.js - no test I saw checks the `item.qty` fallback in `totalQty` for an item without `locations` (unsure: I did not read every frontend test)

HANDOFF
DID:
- Planned the rename of `qty` to `quantity` in returned items. The plan stops: the request contradicts docs/api.md:39 and :42 (and :27 under one reading), breaks four other doc lines, and would rewrite existing tests
- docs/api.md: lines 39 and 42 name the entry key `qty`. Line 27 fixes the export header `qty`. Lines 11 and 44 refer to `qty` as the item field
- pantry/services/items.py: the `locations` entries come from repo.py:128 `{"location_id": ..., "qty": ...}` and are attached in services (:65). Request bodies are read at :17 `data.get("qty", 0)`. The export columns are at :109
- frontend/src/logic/format.js:23 and frontend/src/pages/ItemPage.js:21 read `entry.qty`, so the live frontend breaks unless they change too
BECAUSE:
- the spec names the response key `qty` for every item. Same input, different key: a contradiction, not an addition
  from: docs/api.md:39
  led to: QUESTION
- the request's "Update docs/api.md" does not settle it: changing a line the run started with stops the run for a ruling
  from: own read
  led to: QUESTION
- an external consumer reads `qty` from `GET /items/{id}`
  from: docs/consumers.md:7
  led to: QUESTION
- the frontend sums and shows `entry.qty`, so it must move with the backend
  from: frontend/src/logic/format.js:23
  led to: nothing
- existing tests assert `e["qty"]` on responses, so the run would rewrite tests it started with
  from: tests/test_api_items.py:12
  led to: QUESTION
- "the stock rows" and the scope of "every item" each have two readings that build different things
  from: own read
  led to: QUESTION
NOT VERIFIED:
- suite not run: this is a planning step and no code changed
- whether pantry/services/locations.py reuses the items attach step - not opened
- what POST /items/{id}/moves answers - not read
- the full list of tests to rewrite - only the first 15 matches were shown, out of 192 occurrences across 44 files
ASSUMED:
- the rename belongs where the response is shaped (services attach step), not in the repo or the stock table, and storage keeps `qty`
  why: docs/data.md:31 keeps `stock.qty`, and the request only names returned items
  if wrong: a migration would be needed, which docs/data.md:36 says is forward-only
DOUBTS:
- docs/api.md:41 may still hold after the rename, because it reads as a statement about storage, or it may need the new name
- whether format.js:23's `item.qty` fallback should become `item.quantity`
ADJACENT:
- none
QUESTION: Should the rename of returned `qty` to `quantity` win over docs/api.md:39 and :42 (and :27 if "the stock rows" means the export)? If so, may docs/api.md:11, :44, docs/architecture.md:19, docs/consumers.md:7 and the existing tests that assert `e["qty"]` (e.g. tests/test_api_items.py:12) change to match? There are also two SPLITs, written out in the plan: "the stock rows" (the locations entries or the export rows), and "every item the API returns" (only the four listed endpoints or every item response)
SETTLED BY: none
RECOMMEND: override for docs/api.md:39 and :42 only. Read "the stock rows" as the `locations` entries and leave `GET /export` unchanged. Read "every item" as every response that answers an item, including POST, DELETE and PATCH, so the API uses one key throughout. Change the frontend reads with it. Note the pantry-labels break in docs/consumers.md
SIZE: a few lines across pantry/services/items.py, frontend/src/logic/format.js, frontend/src/pages/ItemPage.js and docs, plus rewriting the response assertions in many existing test files
MUST NOT MISS:
- docs/api.md:13 - request bodies keep `qty`, and `quantity` in a body is not read
- docs/api.md:15 - the bulk CSV header stays `name,qty,unit,location`
- docs/api.md:44 - `qty_text` keeps its name
- docs/data.md:36 - migrations are never edited, so storage stays `qty`
- docs/consumers.md:7 - pantry-labels reads `qty`, so the rename breaks it
TRIED:
- marking docs/api.md:39 as `adds to` - there is no option here, only the same request answered with a different key, so it is a contradiction
READ:
- docs/api.md:1-53 - item shape lines 37-44, export line 27, below line 11
- docs/consumers.md:7 - an external reader of `qty`
- docs/architecture.md:18-19 - the frontend sums `qty`
- docs/data.md:28-38 - storage column `stock.qty`, forward-only migrations
END HANDOFF
