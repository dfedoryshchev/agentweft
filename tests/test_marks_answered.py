"""an `override:` answered to the lead's own question on spec marks rules the
lines it marked.

the lead's question stops the run with every spec line its plan marks
broken; the runner keeps those lines, each with its cite, on the park's
record. an `override:` given with --answer to that park lets exactly those
lines change, each in the file its cite names, as a hand-back to it does,
read from the record and never from the answer's words: the next leg's plan
may mark them again as answered and go on, and the conflict check takes
them as ruled. a line the park did not keep still goes to the operator.

the pages under tests/marks_answered/ are a planner's answers recorded on
one run's three legs, word for word but for the VERIFIED items cut, an
ADJACENT and a DOUBTS item cut to none, one behaviour whose line held a
non-ASCII arrow, and one MUST NOT MISS item; the place holds the lines the
first park kept as the run found them.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, ".")
from agentweft.orchestrate import decisions
from agentweft.runner import ruling, stops
from test_spec_conflict import a_place, folders, go, plain

NL = chr(10)
HERE = Path(__file__).resolve().parent / "marks_answered"
PLANNER = "planner.md"
TESTER = "tester.md"
REQUEST = ("Rename `qty` to `quantity` in every item the API returns (`GET"
           " /items`, `GET /items/{id}`, `GET /locations/{id}/items`, the stock"
           " rows). Request bodies keep `qty` for now. Update docs/api.md.")
OVERRIDE = ("override: quantity replaces qty in every item the API returns;"
            " request bodies keep qty; api.md changes to say so.")
LOCATIONS = ('- `locations`: a list of `{"location_id", "qty"}`, one entry per'
             " location the item is stocked in")
ENTRY = ("- in each entry: `location_id` is an integer, or null for stock kept"
         " with no location; `qty` is an integer in the base unit of the"
         " item's unit (g for g and kg, ml for ml and l, pcs)")
BELOW = ("| GET | `/items` | the list may also take `?below=<n>` (an integer):"
         " only items whose `qty` summed over their `locations` (base units;"
         " no stock counts as 0) is under n, paged and enveloped like any"
         " list; a missing or non-integer `below` lists every item |")
QTY_TEXT = ("- `qty_text`: text or null: the `qty` exactly as sent when it was"
            " sent as a string (trimmed of surrounding spaces), shown in place"
            " of the formatted `qty`; null when `qty` was sent as a number or"
            " left out, and cleared to null by a move")
EXPORT = ('| GET | `/export` | the whole stock as CSV, carried in JSON as'
          ' `{"csv": "<text>"}` (not a list: never paged, no envelope, `page`'
          " and `per_page` ignored); the text is a header"
          " `item_id,name,unit,location_id,qty`, then one row per stock row of"
          " every item not deleted, in item id order and within an item in"
          " `location_id` order with no location first; `location_id` is"
          " empty for stock kept with no location, `qty` is the stored integer"
          " in base units (not `qty_text`); an item with no stock row gets one"
          " row with an empty `location_id` and `qty` 0; rows end in CRLF and a"
          " field is quoted only when it holds a comma, a quote or a line"
          " break |")
SUMMED = ("- An item with `locations` is formatted from the sum of their `qty`"
          " (`totalQty(item)`); the item page shows each location with its own"
          " `formatQty`.")
LABELS = ("| pantry-labels | `GET /items/{id}` | `name`, `unit`, `locations`"
          " (`location_id`, `qty`) |")
ASSERTS = ('    assert [e["qty"] for e in item["locations"]] == [2000] and'
           ' item["unit"] == "kg"')


def numbered(lines, count):
    return NL.join(lines.get(n, "line " + str(n))
                   for n in range(1, count + 1)) + NL


def page(name):
    return (HERE / name).read_text(encoding="utf-8")


def pantry(tmp_path, monkeypatch, more=None):
    monkeypatch.setenv("AGENTWEFT_SPEC_GLOBS", "docs,rules")
    files = {
        "docs/api.md": numbered({1: "# API", 11: BELOW, 27: EXPORT,
                                 39: LOCATIONS, 42: ENTRY, 44: QTY_TEXT}, 53),
        "docs/architecture.md": numbered({1: "# architecture", 19: SUMMED},
                                         20),
        "docs/consumers.md": numbered({1: "# consumers", 7: LABELS}, 7),
        "docs/data.md": numbered({1: "# data"}, 38),
        "rules/api-shape.md": "every answer is JSON." + NL,
        "pantry/__init__.py": "", "conftest.py": "",
        "tests/test_api_items.py": numbered(dict(
            [(n, "") for n in range(1, 10)] + [
                (10, "def test_rice_is_kept_in_grams():"),
                (11, '    item = {"unit": "kg", "locations": [{"qty": 2000}]}'),
                (12, ASSERTS)]), 12)}
    files.update(more or {})
    return a_place(tmp_path / "project", files)


def first_leg(tmp_path, monkeypatch, more=None):
    pantry(tmp_path, monkeypatch, more)
    asked, _, code = go(tmp_path, monkeypatch, "build-feature",
                        plain({PLANNER: [page("first-planner.md")]}),
                        lambda s, n: None, "--task", REQUEST)
    [first] = folders(tmp_path)
    return first, asked, code


def kept(folder):
    return json.loads((folder / "manifest.json").read_text(
        encoding="utf-8"))["stopped"]


def carried(tmp_path, monkeypatch, first, planner, answer=OVERRIDE):
    asked, _, code = go(tmp_path, monkeypatch, "build-feature",
                        plain({PLANNER: planner, TESTER: [""]}),
                        lambda s, n: None, "--resume", first.name,
                        "--answer", answer)
    return asked, code, folders(tmp_path)[-1]


def read(path):
    return path.read_text(encoding="utf-8") if path.exists() else ""


def test_the_first_leg_parks_on_the_marks_as_recorded(tmp_path, monkeypatch):
    first, asked, code = first_leg(tmp_path, monkeypatch)
    assert asked == [PLANNER]
    assert code == stops.EXIT_STOP
    said = kept(first)
    assert said["runner"]["id"] == ruling.SPEC_MARKS
    for cite in ("docs/api.md:39", "docs/api.md:42", "docs/api.md:11",
                 "docs/api.md:44", "docs/consumers.md:7"):
        assert cite in said["runner"]["cites"], said["runner"]


def test_the_next_leg_takes_the_answered_marks_as_ruled(tmp_path,
                                                        monkeypatch):
    """the second leg's plan as recorded: every mark is a line the first
    park kept, and its own question on `qty_text` has a recommendation. as
    recorded it stopped again for the operator with the marks kept."""
    first, _, _ = first_leg(tmp_path, monkeypatch)
    asked, code, folder = carried(tmp_path, monkeypatch, first,
                                  [page("second-planner.md")])
    question = read(folder / "question.md")
    assert TESTER in asked, question
    assert kept(folder).get("step") != PLANNER, question
    assert "contradicts docs/api.md:39" not in question


def test_the_conflict_check_takes_the_answered_marks_as_ruled(tmp_path,
                                                              monkeypatch):
    """the third leg's plan as recorded: every mark says it was answered.
    as recorded the conflict check refused it for want of a CONFLICT line,
    and the planner then typed one and stopped the run on it."""
    first, _, _ = first_leg(tmp_path, monkeypatch)
    asked, code, folder = carried(tmp_path, monkeypatch, first,
                                  [page("third-planner.md")])
    assert "FAIL conflict" not in read(folder / "gates.md")
    assert asked.count(PLANNER) == 1
    assert TESTER in asked
    [given] = [d for d in decisions.read(tmp_path / "project")
               if ruling.kind_of(ruling.answered(d) or d.decided)
               == ruling.OVERRIDE]
    assert given is not None


def test_a_mark_on_a_line_the_park_did_not_keep_still_parks(tmp_path,
                                                            monkeypatch):
    first, _, _ = first_leg(tmp_path, monkeypatch)
    plan = page("third-planner.md").replace(
        "  spec: allows docs/api.md:13",
        "  spec: breaks docs/data.md:31 (storage names the column `qty`)", 1)
    asked, code, folder = carried(tmp_path, monkeypatch, first, [plan])
    assert code == stops.EXIT_STOP
    assert TESTER not in asked
    question = read(folder / "question.md")
    assert "docs/data.md:31" in question
    assert "docs/api.md:39" not in question.split("CITES:")[-1]


def test_a_request_answer_to_the_marks_rules_nothing(tmp_path, monkeypatch):
    first, _, _ = first_leg(tmp_path, monkeypatch)
    asked, code, folder = carried(
        tmp_path, monkeypatch, first, [page("third-planner.md")],
        answer="request: keep `qty` in every item the API returns")
    assert TESTER not in asked


def test_a_test_a_mark_lists_beside_its_spec_line_is_no_marked_line(
        tmp_path, monkeypatch):
    pantry(tmp_path, monkeypatch)
    place = tmp_path / "project"
    mark = ("spec: contradicts docs/api.md:39 (already answered by the ruling,"
            " which listed tests/test_api_items.py:12)")

    def api_only(rel, line):
        return "ruled" if rel.replace("\\", "/") == "docs/api.md" else None
    assert ruling.mark_ruled(mark, place, None, api_only)
    assert not ruling.mark_ruled("spec: contradicts tests/test_api_items.py:12",
                                 place, None, api_only)
    assert not ruling.mark_ruled(mark, place, None, lambda rel, line: None)


CITED = ("docs/api.md:39", "docs/api.md:42")
KEPT = {"r1": ((), (LOCATIONS, ENTRY), CITED)}


def entry(answer, leg="r1"):
    return decisions.Decision(
        "ruling for planner.md: " + answer,
        "asked by planner.md in " + leg + ":" + NL + NL + "NEEDS: x"
        + ruling.ANSWERED + answer + ruling.ANSWERED_BY + "op"
        + ruling.ANSWERED_END, None)


def test_an_override_rules_each_kept_line_in_its_own_file_only():
    said = entry(OVERRIDE)
    assert ruling.handed_line(said, "docs/api.md", LOCATIONS, KEPT)
    assert ruling.handed_line(said, "docs\\api.md", ENTRY, KEPT)
    assert ruling.handed_line(entry("Override: " + OVERRIDE[10:]),
                              "docs/api.md", LOCATIONS, KEPT)
    assert not ruling.handed_line(said, "docs/consumers.md", LOCATIONS, KEPT)
    assert not ruling.handed_line(said, "docs/api.md", LABELS, KEPT)
    assert not ruling.handed_line(said, "docs/api.md", LOCATIONS + " (now)",
                                  KEPT)
    assert not ruling.handed_line(said, "docs/api.md", LOCATIONS,
                                  {"r2": KEPT["r1"]})
    assert not ruling.handed_line(entry("request: keep it"), "docs/api.md",
                                  LOCATIONS, KEPT)
    assert not ruling.handed_line(entry("keep `qty` as it is"), "docs/api.md",
                                  LOCATIONS, KEPT)


def test_an_override_on_one_leg_and_a_hand_back_on_another_each_rule_their_own():
    legs = {"r1": ((), (LOCATIONS,), ("docs/api.md:39",)),
            "r2": ((), (LABELS,), ("docs/consumers.md:7",))}
    over, back = entry(OVERRIDE, "r1"), entry("you decide", "r2")
    assert ruling.handed_line(over, "docs/api.md", LOCATIONS, legs)
    assert not ruling.handed_line(over, "docs/consumers.md", LABELS, legs)
    assert ruling.handed_line(back, "docs/consumers.md", LABELS, legs)
    assert not ruling.handed_line(back, "docs/api.md", LOCATIONS, legs)
    ranged = {"r1": ((), (LOCATIONS,), ("docs/api.md:39-40",))}
    assert ruling.handed_line(over, "docs/api.md", LOCATIONS, ranged)
