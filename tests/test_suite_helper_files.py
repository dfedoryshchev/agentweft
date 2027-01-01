"""a helper that `files:` names, among several suites: it holds no test, so it is
none that failed."""
import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import suitegates, suites
from agentweft.runner import stops

from test_suite_due import COUNT, WEB_CODE, Whole
from test_suite_gates import STUB as VITEST, put
from test_suite_ledger import Kept
from test_suite_several import entry
from test_suite_state import commit

GLOB = ["web/tests/**/*.ts"]
NEW, HELPER = "web/tests/a.test.ts", "web/tests/helper.ts"


@pytest.fixture
def shop(tmp_path, monkeypatch):
    shop = Kept(tmp_path, monkeypatch)
    put(shop.place, "web/tests/old.test.ts", "!pass")
    commit(shop.place)
    shop.entries[0].update(files=GLOB, control="web/tests/old.test.ts")
    shop.begin()
    return shop


@pytest.mark.parametrize("text, state, failed", [
    ("export const x = 1", suites.NONE, False), ("count", suites.RED, True),
    ("!load count", suites.LOAD, True), ("!stray", suites.STRAY, True),
    ("!only", suites.REFUSED, True), ("!pass", suites.GREEN, False)])
def test_only_what_ran_red_failed(shop, text, state, failed):
    file = NEW if state != suites.NONE else HELPER
    put(shop.place, file, text)
    suite = suitegates.of_file(shop.order.cmd, file)[0]
    suitegates.one(suite, file, shop.place)
    line = shop.lines()[-1]
    assert (line["state"], line["failed"]) == (state, [file] * failed)


def test_a_helper_files_names_ends_no_right_run(tmp_path, monkeypatch):
    run = Whole(tmp_path, monkeypatch)
    put(run.place, "web/tests/old.test.ts", "!pass")
    (run.tmp / "web.yml").write_text(json.dumps({
        "project": {"name": "shop"}, "tests": [
            entry("web-unit", "web", files=GLOB, control="web/tests/old.test"
                  ".ts", start=[sys.executable, VITEST, str(
                      run.tmp / "web.txt")]),
            entry("admin-unit", "admin", start=[
                sys.executable, VITEST, str(run.tmp / "admin.txt")])]}),
        encoding="utf-8")
    commit(run.place)
    code, asked = run.goes([(WEB_CODE, COUNT)], test=NEW, beside=[
        (HELPER, "export const x = 1")])
    assert code == stops.EXIT_OK, run.page()
    assert asked.count("worker.md") == 1
    assert "web/tests/helper.ts" not in run.page("own-tests.json")
