"""the files a suite's result stands for: every one of the place that git does
not ignore, but the tests of another suite and the runner's own records."""
import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import (redact, snapshot, suitegates, suites,
                                  testledger)
from agentweft.orchestrate import decisions
from agentweft.runner import stops

from test_commit_modes import git
from test_suite_due import COUNT, REDO, WEB_CODE, Whole
from test_suite_exit import CODE, NEW, STUB, Api, command
from test_suite_gates import NL, STUB as VITEST, put
from test_suite_ledger import Kept
from test_suite_several import SHOP, WEB, entry, held

PYTEST = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
          "tests"]
OLD_PY, NEW_PY = "api/tests/test_old.py", "api/tests/test_new.py"
TOTAL = "from total import total" + NL + NL + NL + "def test_{}():" + NL \
    + "    assert total() {}" + NL


def commit(place):
    git(place, "add", ".")
    git(place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "--allow-empty", "-qm", "more")


# --- which files


@pytest.mark.parametrize("name, out", [
    ("web", ["admin/src/a.test.ts", "tests/top.test.ts"]),
    # guards: of e2e name all of web/, and that says nothing of who reads it
    ("admin", ["web/src/a.test.ts", "tests/top.test.ts"]),
    ("top", ["web/src/a.test.ts", "admin/src/a.test.ts"]),
    # its own guards: name the tests of web
    ("e2e", ["admin/src/a.test.ts", "tests/top.test.ts"])])
def test_the_state_is_every_file_but_the_tests_of_another_suite(name, out):
    found = suites.declared(held(
        entry("web", "web", guards=["contract/**"]), entry("admin", "admin"),
        entry("top", None, files=["tests/*.test.ts"]),
        entry("e2e", "e2e", when="end", guards=["web/**"])))
    suite, = [s for s in found if s.name == name]
    there = ["web/src/a.test.ts", "web/src/util.ts", "web/conftest.py",
             "admin/src/a.test.ts", "tests/top.test.ts", "contract/a.json",
             "docs/spec.md", "shared/tests/Builder.cs", SHOP + "/pytest.ini",
             "web/src/__snapshots__/a.test.ts.snap"]
    assert set(there) - set(testledger.guarded(
        found, suite, dict.fromkeys(there, "1"))) == set(out)


BOTH = ["web/**", "api/**"]
ALL = ["web", "api", "e2e"]


@pytest.mark.parametrize("guards", [BOTH, BOTH + ["shared/**"], ["**/*"]])
@pytest.mark.parametrize("file, want", [
    # who reads a file is not known, in whose folder it lies and whoever
    # guards it
    ("web/src/util.ts", ALL), ("web/package.json", ALL),
    ("api/src/Total.cs", ALL), ("api/Api.csproj", ALL),
    ("e2e/src/page.ts", ALL),
    ("shared/rates.json", ALL), ("package.json", ALL),
    ("package-lock.json", ALL), ("Directory.Build.props", ALL),
    ("docs/notes.md", ALL),
    # a test is of one suite, and of one that guards it by its own word
    ("web/src/a.test.ts", ["web", "e2e"]), ("e2e/src/a.test.ts", ["e2e"]),
    # files: of e2e name both, and one of them is a helper
    ("shared/tests/build.ts", ALL), ("shared/tests/a.test.ts", ["e2e"])])
def test_which_suites_are_due_by_the_file_that_moved(file, want, guards):
    """web and api changed and every suite is green; then `file` moves."""
    found = suites.declared(held(
        entry("web", "web"),
        command(name="api", files=["api/tests/**/*Tests.cs"]),
        entry("e2e", "e2e", when="end", guards=guards,
              files=["e2e/src/**/*.test.ts", "shared/tests/**/*.ts"])))
    was = {file: "1", WEB_CODE: "2", "api/src/Sum.cs": "2"}

    def states(files):
        return {s.name: testledger.state_of(testledger.guarded(
            found, s, files), {})[0] for s in found}

    ledger = [{"suite": name, "whole": True, "state": suites.GREEN, "id": state}
              for name, state in states(was).items()]
    changed = [WEB_CODE, "api/src/Sum.cs", file]
    assert [d.suite.name for moment in (suites.STEP, suites.END)
            for d in suites.due(found, moment, changed, [], ledger, states(
                dict(was, **{file: "3"})))] == want


def test_the_runners_own_records_and_what_a_test_run_leaves_are_in_no_state(
        shop):
    first = shop.start.every()
    assert first == shop.start.at_start()
    put(shop.place, decisions.FILE, "# decisions")
    put(shop.place, ".coverage", "x")
    put(shop.place, ".hypothesis/a", "x")
    assert shop.start.every() == first
    for file in ("conftest.py", "pytest.ini", ".coveragerc", "docs/spec.md"):
        put(shop.place, file, "x")
        assert file in shop.start.every()


def test_a_start_kept_before_the_tooling_was_hashed_still_reads(shop):
    put(shop.place, "conftest.py", "")
    shop.start = snapshot.take(shop.place)
    said = shop.start.to_json()
    del said["rest"]
    (shop.folder / snapshot.FILE).write_text(json.dumps(said),
                                             encoding="utf-8")
    was = snapshot.load(shop.folder)
    assert was.at_start() == shop.start.at_start()


@pytest.mark.parametrize("then", ["product", "specs"])
def test_a_start_whose_test_files_had_another_side_then_holds_no_move(shop,
                                                                      then):
    """a run an earlier version started, which read the files of a .NET test
    project as product code: nobody wrote them since."""
    fixture = "api/Shop.UnitTests/Fixture.cs"
    put(shop.place, fixture, "x")
    said = snapshot.take(shop.place).to_json()
    said[then][fixture] = said["tests"].pop(fixture)
    (shop.folder / snapshot.FILE).write_text(json.dumps(said),
                                             encoding="utf-8")
    was = snapshot.load(shop.folder)
    assert (was.product_changed(), was.test_changes()) == ([], [])
    put(shop.place, fixture, "y")
    assert was.product_changed() == []
    assert [rel for rel, _ in was.test_changes()] == [fixture]


def test_a_secret_that_is_in_the_path_of_a_config_is_not_hidden(shop):
    """the start's record names the file, and a later leg reads it by that."""
    put(shop.place, "web/Shop4all99/conftest.py", "")
    put(shop.place, ".env", "DB_PASSWORD=Shop4all99" + NL + "KEY_PASSWORD="
        "Till7more88" + NL)
    snapshot.take(shop.place)
    assert set(redact.WRITTEN) == {"Till7more88"}


@pytest.mark.parametrize("key", ["tests", "specs", "product", "rest"])
@pytest.mark.parametrize("held_", ["x", 5, ["conftest.py"]])
def test_a_start_whose_files_are_of_another_shape_does_not_read(shop, key,
                                                                held_):
    said = dict(shop.start.to_json(), **{key: held_})
    (shop.folder / snapshot.FILE).write_text(json.dumps(said),
                                             encoding="utf-8")
    assert snapshot.load(shop.folder) is None


@pytest.fixture
def shop(tmp_path, monkeypatch):
    return Kept(tmp_path, monkeypatch)


# --- a green stands for those files alone


class Py(Kept):
    """api is a python folder whose pytest is known by its exit."""

    def begin(self):
        put(self.place, "api/total.py", "def total():" + NL + "    return 1")
        put(self.place, "api/conftest.py", "")
        put(self.place, OLD_PY, TOTAL.format("old", ""))
        put(self.place, "docs/specs/api.json", "{}")
        put(self.place, "web/src/__snapshots__/old.test.ts.snap", "as it was")
        commit(self.place)
        self.entries[:] = [
            command(run=PYTEST, files=["api/tests/test_*.py"]),
            dict(self.entries[0], guards=["docs/specs/**"])]
        super().begin()
        suitegates.keep_start(self.start, self.ready())


@pytest.fixture
def api(tmp_path, monkeypatch):
    return Py(tmp_path, monkeypatch)


@pytest.mark.parametrize("file, text, suite", [
    ("api/conftest.py", "raise RuntimeError('broken')", "api-unit"),
    ("api/pytest.ini", "[pytest]" + NL + "addopts = --no-such", "api-unit"),
    ("docs/specs/api.json", '{"new": 1}', "web-unit"),
    ("web/src/__snapshots__/old.test.ts.snap", "broken", "web-unit")])
def test_a_green_is_asked_again_once_any_such_file_moved(api, file, text,
                                                         suite):
    put(api.place, "api/total.py", "def total():" + NL + "    return 2")
    put(api.place, WEB_CODE, COUNT)
    assert api.gate("command").ok
    r = api.gate("command")
    assert r.skipped and all("green on the final state" in l
                             for l in api.head())
    ran = len(api.lines())
    put(api.place, file, text)
    said, = [l for l in api.head() if l.startswith("- " + suite)]
    assert ", green, before " + file + " moved" in said
    r = api.gate("command")
    assert suite in [l["suite"] for l in api.lines()[ran:]]
    assert r.ok is not (suite == "api-unit")


def test_a_snapshot_the_start_itself_stores_is_of_its_green(shop, monkeypatch):
    """a runner stores one for a test that had none, and nothing moved."""
    real, snap = suitegates.captured, "web/src/__snapshots__/new.test.ts.snap"

    def stores(*args, **how):
        out = real(*args, **how)
        if not (shop.place / snap).exists():
            put(shop.place, snap, "as the code gives it")
        return out

    monkeypatch.setattr(suitegates, "captured", stores)
    put(shop.place, WEB_CODE, COUNT)
    assert shop.gate("command").ok
    assert "green on the final state" in shop.head()[0]
    assert shop.gate("command").skipped


def test_a_command_green_on_these_files_is_not_started_again_for_its_proof(
        tmp_path, monkeypatch):
    """the command gate and red-first ask it on the same files."""
    shop = Kept(tmp_path, monkeypatch)
    put(shop.place, CODE, "old")
    put(shop.place, "api/tests/OldTests.cs", "old")
    commit(shop.place)
    shop.entries[1:] = [command(run=[sys.executable, STUB, str(
        tmp_path / "api.txt")])]
    shop.begin()
    suitegates.keep_start(shop.start, shop.ready())
    put(shop.place, NEW, "discount")
    shop.proves(NEW)
    put(shop.place, CODE, "old discount")
    assert shop.gate("command").ok
    ran = len(shop.lines())
    r = shop.gate("red-first")
    assert r.ok and [t["before"] for t in r.tests] == ["red"]
    assert r.files[NEW] == (suites.GREEN, "exit 0 (by exit code)")
    assert len(shop.lines()) == ran
    put(shop.place, CODE, "old")
    assert not shop.gate("red-first").ok and len(shop.lines()) == ran + 1


# --- a red by an exit stands beside those files alone


def test_a_conftest_that_hides_the_red_test_voids_its_proof(api):
    put(api.place, NEW_PY, TOTAL.format("new", "== 2"))
    api.proves(NEW_PY)
    put(api.place, "api/total.py", "def total():" + NL + "    return 3")
    put(api.place, "api/conftest.py", "collect_ignore = ['tests/test_new.py']")
    r = api.gate("red-first")
    assert [t["before"] for t in r.tests] == ["not shown red"]
    assert "api/conftest.py, which it may use, has moved" in r.would[0]


@pytest.mark.parametrize("file", ["api/tests/snapshots/total.snap",
                                  "shared/tests/Builder.cs"])
def test_a_fixture_moved_with_the_code_voids_a_red_by_exit(
        tmp_path, monkeypatch, file):
    """a stored .snap of the suite, and a helper that no suite guards."""
    put(tmp_path / "my [shop] (all)", file, "wrong")
    api = Api(tmp_path, monkeypatch)
    put(api.place, NEW, "discount")
    api.proves()
    put(api.place, CODE, "old discount")
    assert [t["before"] for t in api.gate("red-first").tests] == ["red"]
    put(api.place, file, "right")
    r = api.gate("red-first")
    assert [t["before"] for t in r.tests] == ["not shown red"]
    assert file + ", which it may use, has moved" in r.would[0]


def test_a_test_of_another_suite_leaves_a_red_by_exit_alone(tmp_path,
                                                            monkeypatch):
    """one with no in: guards the whole place, that test among it."""
    shop = Kept(tmp_path, monkeypatch)
    put(shop.place, "src/Total.cs", "old")
    put(shop.place, "tests/OldTests.cs", "old")
    commit(shop.place)
    shop.entries[1] = command(run=[sys.executable, STUB, str(
        tmp_path / "api.txt")], files=["tests/*Tests.cs"], **{"in": None})
    shop.begin()
    suitegates.keep_start(shop.start, shop.ready())
    new = "tests/NewTests.cs"
    put(shop.place, new, "discount")
    shop.proves(new)
    put(shop.place, "src/Total.cs", "old discount")
    put(shop.place, WEB, "!pass")
    r = shop.gate("red-first")
    assert {t["test"]: t["before"] for t in r.tests} == {
        new: "red", WEB: "not shown red"}


# --- a run


@pytest.mark.parametrize("later, starts", [
    # as the run starts, for its red, and once with the change
    ((), 3),
    # a file the first go adds is a test beside a red that is counted
    ((("api/tests/MoreTests.cs", "old"),), 3)])
def test_a_shipped_run_starts_a_command_once_on_the_same_files(
        tmp_path, monkeypatch, later, starts):
    run = Whole(tmp_path, monkeypatch)
    put(run.place, CODE, "old")
    put(run.place, "api/tests/OldTests.cs", "old")
    log = tmp_path / "api.txt"
    (run.tmp / "web.yml").write_text(json.dumps({
        "project": {"name": "shop"}, "tests": [
            entry("web-unit", "web", control="web/src/old.test.ts", start=[
                sys.executable, VITEST, str(run.tmp / "web.txt")]),
            command(run=[sys.executable, STUB, str(log)])]}),
        encoding="utf-8")
    commit(run.place)
    code, _ = run.goes([(CODE, "old discount"), *later], test=NEW,
                       text="discount")
    assert code == stops.EXIT_OK, run.page()
    assert "the command of api-unit was red with " + NEW + " there before the" \
        " code, and ends in exit 0 now" in run.page("gates.md")
    assert len(log.read_text(encoding="utf-8").splitlines()) == starts


def test_a_go_that_breaks_the_conftest_of_a_green_suite_is_stopped(
        tmp_path, monkeypatch):
    run = Whole(tmp_path, monkeypatch)
    put(run.place, "api/total.py", "def total():" + NL + "    return 1")
    put(run.place, "api/conftest.py", "")
    put(run.place, OLD_PY, TOTAL.format("old", ""))
    (run.tmp / "web.yml").write_text(json.dumps({
        "project": {"name": "shop"}, "tests": [
            command(run=PYTEST, files=["api/tests/test_*.py"]),
            entry("web-unit", "web", control="web/src/old.test.ts", start=[
                sys.executable, VITEST, str(run.tmp / "web.txt")])]}),
        encoding="utf-8")
    commit(run.place)
    code, _ = run.goes(
        [(WEB_CODE, COUNT), ("api/total.py", "def total():" + NL
                             + "    return 2")],
        [("api/conftest.py", "raise RuntimeError('broken')")], reviewer=REDO)
    assert code == stops.EXIT_STOP, run.page()
    assert "- api-unit by exit code in api, red: exit " in run.page()
    assert "FAIL command - api-unit: exit " in run.page("gates.md")


@pytest.mark.parametrize("file, web, e2e", [
    ("shared/rates.json", None, BOTH + ["shared/**"]),
    ("package.json", None, ["**/*"]),
    # in the folder of another, which a suite at the end guards too, or which
    # that other names as its own once more
    ("web/rates.json", None, BOTH), ("web/rates.json", ["web/**"], None)])
def test_a_go_that_breaks_a_file_a_suite_reads_is_stopped(
        tmp_path, monkeypatch, file, web, e2e):
    """another suite guards it, and the api suite reads it and does not say
    so."""
    run = Whole(tmp_path, monkeypatch)
    put(run.place, file, "20")
    put(run.place, "api/total.py", "TOTAL = 1")
    put(run.place, OLD_PY, NL.join((
        "from pathlib import Path", "", "", "def test_rate():",
        "    assert (Path(__file__).parents[2] / '" + file
        + "').read_text().strip() == '20'")))
    (run.tmp / "web.yml").write_text(json.dumps({
        "project": {"name": "shop"}, "tests": [
            command(run=PYTEST, files=["api/tests/test_*.py"]),
            entry("web-unit", "web", control="web/src/old.test.ts", start=[
                sys.executable, VITEST, str(run.tmp / "web.txt")],
                guards=web)] + ([entry(
                    "e2e", "e2e", when="end", guards=e2e, start=[
                        sys.executable, VITEST, str(run.tmp / "e2e.txt")])]
                    if e2e else [])}),
        encoding="utf-8")
    commit(run.place)
    code, _ = run.goes([(WEB_CODE, COUNT), ("api/total.py", "TOTAL = 2")],
                       [(file, "0")], reviewer=REDO)
    assert code == stops.EXIT_STOP, run.page()
    assert "- api-unit by exit code in api, red: exit " in run.page()
    assert "FAIL command - api-unit: exit " in run.page("gates.md")
