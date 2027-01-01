"""what each start of a suite's runner leaves in `tests.json`, and the words
the head says of each suite by it."""
import copy
import json
import shutil
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import (redorder, retrofence, snapshot, suites,
                                  testledger)
from agentweft.runner import prompts, retro, stops

from test_commit_modes import git, read
from test_retro_edits_block import said as edits_said
from test_suite_exit import CODE as API_CODE
from test_suite_exit import NEW, STUB, command
from test_suite_flows import CODE, FLOWS, OK, TESTER, WORKER, Web
from test_suite_gates import A, B, NL, STUB as VITEST, put, said
from test_suite_several import ADMIN, SHOP, WEB, Shop, entry, held
from test_wrong_test import PLAN


@pytest.fixture
def web(tmp_path, monkeypatch):
    return Web(tmp_path, monkeypatch)


@pytest.fixture
def shop(tmp_path, monkeypatch):
    return Kept(tmp_path, monkeypatch)


class Kept(Shop):
    """a Shop whose suites write to a ledger in its folder `run`."""

    def begin(self):
        super().begin()
        self.folder = self.tmp / "run"
        self.folder.mkdir(exist_ok=True)
        self.ledger = testledger.Ledger(self)
        self.ledger.on(self.fm)
        self.ledger.at(testledger.STEP, "worker.md")
        self.ledger.keep_in(self.folder)

    def lines(self):
        return testledger.read(self.folder)

    def head(self):
        return testledger.head(suites.declared(held(*self.entries)),
                               self.ledger, self.start)


# --- a line for every start


def test_every_start_of_a_runner_is_on_the_ledger(shop):
    put(shop.place, WEB, "!load count")
    shop.proves(WEB)
    put(shop.place, "web/src/util.ts", "export const count = 1")
    shop.gate("command")
    shop.gate("red-first")
    # the carry and the readers after a stop start it with no gate
    redorder.carry_commit(snapshot.take(shop.place), "HEAD",
                          redorder.test_command(shop.fm))
    lines = shop.lines()
    assert len(lines) == len(shop.starts) > 5
    assert [l["suite"] for l in lines] == [s[0] + "-unit" for s in shop.starts]
    red, control = lines[:2]
    assert (red["file"], red["state"], red["whole"], red["failed"]) == (
        WEB, suites.LOAD, False, [WEB])
    assert (red["level"], red["moment"], red["step"]) == (
        "test", "step", "worker.md")
    assert red["moved"] == {WEB: shop.start.sha_now(WEB)}
    # the control test run beside a file that did not load
    assert control["file"] == "web/src/old.test.ts"
    assert [(l["whole"], l["file"]) for l in lines[2:4]] == [
        (False, WEB), (True, None)]
    assert all(isinstance(l["seconds"], int) for l in lines)
    # paths from the top of the place, and none to it
    assert str(shop.tmp) not in read(shop.folder / "tests.json")


def test_a_whole_run_keeps_the_files_that_failed(shop):
    put(shop.place, "web/src/b.test.ts", "count")
    put(shop.place, "web/src/c.test.ts", "!load count")
    shop.begin()
    shop.gate("command")
    assert shop.lines()[0]["failed"] == ["web/src/b.test.ts",
                                         "web/src/c.test.ts"]


def test_a_copy_of_the_flow_writes_to_the_same_ledger(shop):
    shop.fm = copy.deepcopy(shop.fm)
    shop.gate("command")
    assert len(shop.lines()) == 2


def test_a_state_moves_with_each_file_but_the_tests_of_another(shop):
    def now():
        found, files = suites.declared(held(*shop.entries)), shop.start.every()
        return [testledger.state_of(testledger.guarded(found, s, files), {})[0]
                for s in found]

    first = now()
    assert now() == first
    put(shop.place, "web/src/util.ts", "export const other = 1")
    second = now()
    assert second[0] != first[0] and second[1] != first[1]
    put(shop.place, "web/src/util.ts", "export const a = 1")
    assert now() == first
    put(shop.place, "web/src/" + SHOP + ".test.ts", "!pass")
    assert now()[0] != first[0] and now()[1] == first[1]


def test_what_a_runner_printed_is_hidden_on_the_ledger(shop):
    word = "sk-ant-api03-" + "Ab9" * 20
    shop.entries[:] = [command(run=[sys.executable, STUB, str(
        shop.tmp / "api.txt")])]
    shop.begin()
    put(shop.place, API_CODE, "old")
    put(shop.place, NEW, word)
    assert not shop.gate("command").ok
    line, = shop.lines()
    assert line["state"] == suites.RED and line["level"] == suites.EXIT
    assert word not in read(shop.folder / "tests.json")
    assert word not in shop.head()[0]


# --- the retro's own starts


@pytest.mark.parametrize("text, gate", [("!fail", "restored"),
                                        ("!pass", "kept")])
def test_a_start_of_the_retro_stands_only_for_what_it_left(shop, text, gate):
    """a test it adds and that is put back was never part of the change."""
    put(shop.place, "web/src/util.ts", "export const b = 1")
    assert shop.gate("command").ok
    before = retrofence.keep(shop.place, start=shop.start)
    put(shop.place, WEB, text)
    out = retrofence.hold(before, tests=retro.test_gate(SimpleNamespace(
        start=shop.start, fm=shop.fm, order=shop.order), ""))
    assert [e["gate"] for e in out.entries if e["path"] == WEB] == [gate]
    assert shop.lines()[-1]["moment"] == testledger.RETRO
    ran = "4 tests ran in 2 files" if gate == "kept" \
        else "2 tests ran in 1 file"
    assert shop.head()[0] == "- web-unit on vitest in web, green on the final" \
        " state: " + ran + ", none failed"


# --- what is read back


BAD = [None, "", "{", '{"starts": [{"suite"', '{"starts": {}}', "[]",
       '{"starts": [{"suite": "web-unit", "whole": true}]}']


@pytest.mark.parametrize("text", BAD)
def test_an_unreadable_ledger_is_never_a_green_standing(shop, text):
    """not there, empty, cut, or of another shape."""
    put(shop.place, "web/src/util.ts", "export const b = 1")
    assert shop.gate("command").ok
    assert "green on the final state" in shop.head()[0]
    file = shop.folder / "tests.json"
    file.unlink()
    if text is not None:
        file.write_text(text, encoding="utf-8")
    assert testledger.read(shop.folder) is None
    assert testledger.standing("web-unit", None, ("", {}), []).kind == \
        testledger.NOT_RUN
    # a leg that carries the run on has nothing else to go by
    shop.ledger = testledger.Ledger(shop)
    (shop.tmp / "next").mkdir()
    shop.ledger.keep_in(shop.tmp / "next", shop.folder)
    assert shop.head()[0] == "- web-unit on vitest in web, not run: the record" \
        " of what ran does not read, so nothing is known of it"


@pytest.mark.parametrize("more, reads", [
    ({}, True), ({"file": None}, False), ({"file": 5}, False),
    ({"failed": 5}, False), ({"failed": [5]}, False),
    ({"whole": True, "file": None}, True), ({"whole": True, "file": 5}, False)])
def test_a_line_of_another_shape_makes_the_record_unread(tmp_path, more, reads):
    """what reads the lines takes a file's name for one."""
    held = line("red", **dict({"whole": False, "file": WEB, "failed": [WEB]},
                              **more))
    (tmp_path / testledger.FILE).write_text(json.dumps({"starts": [held]}),
                                            encoding="utf-8")
    assert testledger.read(tmp_path) == ([held] if reads else None)
    del held["file"]
    (tmp_path / testledger.FILE).write_text(json.dumps({"starts": [held]}),
                                            encoding="utf-8")
    # only a start of the whole is of no file
    assert testledger.read(tmp_path) == ([held] if held["whole"] else None)


def test_what_a_step_writes_to_the_ledger_is_put_back(shop):
    put(shop.place, "web/src/util.ts", "export const b = 1")
    put(shop.place, WEB, "count")
    assert not shop.gate("command").ok
    file = shop.folder / "tests.json"
    was = file.read_bytes()
    file.write_bytes(was.replace(b'"red"', b'"green"'))
    assert "red: " + WEB + ": 1 of 2 tests failed" in shop.head()[0]
    assert file.read_bytes() == was


# --- how a suite stands


def line(state, **more):
    return dict({"suite": "unit", "whole": True, "moment": "step",
                 "state": state, "said": "exit 0: 4 tests ran", "id": "b",
                 "moved": {"src/a.ts": "1"}, "level": "test"}, **more)


NOW = ("b", {"src/a.ts": "1"})
LATER = ("c", {"src/a.ts": "2", SHOP + "/b.ts": None})


@pytest.mark.parametrize("lines, now, touched, want", [
    ([line("green")], NOW, ["src/a.ts"],
     "green on the final state: 4 tests ran"),
    ([line("green", level="exit", said="exit 0 (by exit code)")], NOW, ["a"],
     "green on the final state"),
    ([line("green")], LATER, ["src/a.ts"],
     "green, before " + "src/a.ts, " + SHOP + "/b.ts moved"),
    ([line("green")], None, ["src/a.ts"],
     "green, before files it guards moved"),
    ([line("green"), line("red", said="exit 1: 1 of 4 tests failed")], NOW,
     ["src/a.ts"], "red: exit 1: 1 of 4 tests failed"),
    ([line("load", said="exit 1")], LATER, ["src/a.ts"],
     "red, before src/a.ts, " + SHOP + "/b.ts moved: exit 1"),
    ([line("none", said="exit 0, but no test ran")], NOW, ["src/a.ts"],
     "red: exit 0, but no test ran"),
    ([line("green"), line("broke", said="timed out after 9s")], NOW, ["a"],
     "not run: timed out after 9s"),
    ([line("green"), line("not started", said="no test file of it is there",
                          id="")], NOW, ["a"],
     "not run: no test file of it is there"),
    # as the run started is before the change
    ([line("green", moment="start")], NOW, [],
     "not run: nothing it guards changed"),
    ([line("green", moment="start")], NOW, ["src/a.ts"],
     "not run: no step started it"),
    ([line("green"), line("red", moment="retro", id="z")], NOW, ["src/a.ts"],
     "green on the final state: 4 tests ran"),
    ([line("green"), line("red", moment="retro", id="z")], None, ["src/a.ts"],
     "green, before files it guards moved"),
    ([line("green", suite="other")], NOW, ["src/a.ts"],
     "not run: no step started it"),
    ([line("green", whole=False, file="src/a.test.ts")], NOW, ["src/a.ts"],
     "not run: only 1 of its files, by itself"),
    # a red of one file by itself, one that is green again, and a helper
    ([line("green"), line("red", whole=False, file="src/a.test.ts",
                          said="1 of 2 tests failed")], NOW, ["src/a.ts"],
     "red: src/a.test.ts: 1 of 2 tests failed"),
    ([line("red", whole=False, file="src/a.test.ts"), line("green")], NOW,
     ["src/a.ts"], "green on the final state: 4 tests ran"),
    # two whole runs whose lines read the same, and a red between them
    ([line("green"), line("red", whole=False, file="src/a.test.ts"),
      line("green")], NOW, ["src/a.ts"],
     "green on the final state: 4 tests ran"),
    ([line("green"), line("red", whole=False, file="src/a.test.ts"),
      line("green", whole=False, file="src/a.test.ts")], NOW, ["src/a.ts"],
     "green on the final state: 4 tests ran"),
    ([line("green"), line("none", whole=False, file="src/tool.ts")], NOW,
     ["src/a.ts"], "green on the final state: 4 tests ran"),
    ([], NOW, None, "not run: no step started it"),
    (None, NOW, [], testledger.UNREAD),
])
def test_the_standing_table(lines, now, touched, want):
    assert testledger.standing("unit", lines, now, touched).words == want


@pytest.mark.parametrize("state, earlier, want", [
    ("green", 1, "green in an earlier leg on the files as they are now, not run"
     " in this one"),
    ("green", 0, "green on the final state: 4 tests ran"),
    ("red", 1, "red: exit 0: 4 tests ran")])
def test_a_green_of_an_earlier_leg_is_said_as_that(state, earlier, want):
    assert testledger.standing("unit", [line(state)], NOW, ["src/a.ts"],
                               earlier).words == want


def test_a_green_on_files_that_moved_since_is_said_as_before_they_moved(shop):
    put(shop.place, "web/src/util.ts", "export const b = 1")
    assert shop.gate("command").ok
    assert shop.head() == [
        "- web-unit on vitest in web, green on the final state: 2 tests ran in"
        " 1 file, none failed",
        "- admin-unit on vitest in admin, not run: nothing it guards changed"]
    put(shop.place, "web/src/util.ts", "export const c = 1")
    assert shop.head()[0] == "- web-unit on vitest in web, green, before" \
        " web/src/util.ts moved"


def test_a_changed_file_no_suite_guards_is_said(shop):
    put(shop.place, "shared/" + SHOP + ".json", "{}")
    assert shop.head() == [
        "- web-unit on vitest in web, not run: nothing it guards changed",
        "- admin-unit on vitest in admin, not run: nothing it guards changed",
        "- guarded by no suite of the project: shared/" + SHOP + ".json"]


# --- a run


def test_the_head_of_a_run_on_one_suite_says_how_it_stands(web):
    code, _ = web.run("build-feature", {
        "planner.md": [PLAN], "tester.md": [TESTER], "worker.md": [WORKER],
        "reviewer.md": [OK], "reviewer-runs.md": [OK]},
        {"tester.md": [[(A, "!load count")]],
         "worker.md": [[CODE, (B, "other")]]})
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_OK, page
    assert NL + "- unit on vitest, green on the final state: 6 tests ran in 3" \
        " files, none failed" + NL in page.split("## ")[0]
    lines = testledger.read(web.folder())
    assert [(l["moment"], l["step"], l["file"]) for l in lines] == [
        ("start", "", CONTROL), ("start", "", None), ("step", "tester.md", A),
        ("step", "tester.md", CONTROL), ("step", "worker.md", None),
        ("step", "worker.md", A), ("step", "worker.md", B)]


CONTROL = "src/old.test.ts"


def test_a_leg_that_carries_a_run_on_holds_the_lines_of_the_one_before(web):
    answers = {"worker.md": [said(A)], "patcher.md": [WORKER],
               "verify.md": ["VERDICT: ok" + NL]}
    code, _ = web.run("fix-with-test", answers, {
        "worker.md": [[(A, "count")]], "patcher.md": [[CODE, (A, "more")]]})
    assert code == stops.EXIT_STOP
    first = testledger.read(web.folder())
    assert "- unit on vitest, red: exit 1: " in read(web.folder()
                                                     / "handoff.md")
    code, _ = web.run("fix-with-test", answers, {
        "patcher.md": [[(CODE[0], CODE[1] + "; const more = 3")]]},
        "--resume", web.folder().name, again=True)
    assert code == stops.EXIT_OK
    assert testledger.read(web.folder())[:len(first)] == first
    assert "- unit on vitest, green on the final state: " in read(
        web.folder() / "handoff.md")


@pytest.mark.parametrize("on, says", [
    ("on", "green, before the retro's edit of docs/limits.md"),
    ("observe", "green on the final state: 4 tests ran in 2 files, none"
     " failed")])
def test_a_green_from_before_a_kept_edit_of_the_retro_says_so(web, on, says):
    put(web.place, "docs/limits.md", "20")
    git(web.place, "add", ".")
    git(web.place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-qm", "docs")
    flows = web.tmp / "flows"
    shutil.copytree(FLOWS, flows)
    file = flows / "build-feature" / "flow.yaml"
    file.write_text(read(file).replace("retro_edits: observe",
                                       "retro_edits: " + on),
                    encoding="utf-8")
    web.patch.setattr(prompts, "FLOW_ROOT", [str(flows)])
    web.run("build-feature", {
        "planner.md": [PLAN], "tester.md": [TESTER], "worker.md": [WORKER],
        "reviewer.md": [OK], "reviewer-runs.md": [OK],
        "retro.md": [edits_said((
            "docs/limits.md", "the run changed " + CODE[0],
            "no step was handed docs/limits.md",
            CODE[0] + ':1 "' + CODE[1] + '"'))]},
        {"tester.md": [[(A, "count")]], "worker.md": [[CODE]],
         "retro.md": [[("docs/limits.md", "30")]]})
    assert ("30" in read(web.place / "docs/limits.md")) is (on == "on")
    head = read(web.folder() / "handoff.md").split("## ")[0]
    assert NL + "- unit on vitest, " + says + NL in head


def test_the_head_holds_one_line_for_each_declared_entry(web, tmp_path):
    put(web.place, API_CODE, "old")
    put(web.place, "api/tests/OldTests.cs", "old")
    put(web.place, "admin/src/old.test.ts", "!pass")
    (web.tmp / "web.yml").write_text(json.dumps({
        "project": {"name": "shop"}, "tests": [
            command(label="unit", run=[sys.executable, STUB,
                                       str(tmp_path / "api.txt")]),
            {"name": "web-unit", "in": "src", "runner": "vitest", "files": [
                "src/**/*.test.ts"], "start": [
                    sys.executable, VITEST, str(web.log)]},
            entry("admin-unit", "admin", start=[
                sys.executable, VITEST, str(tmp_path / "admin.txt")])]}),
        encoding="utf-8")
    code, _ = web.run("build-feature", {
        "planner.md": [PLAN], "tester.md": [said(NEW)],
        "worker.md": ["- " + API_CODE + ": discount" + NL],
        "reviewer.md": [OK], "reviewer-runs.md": [OK]},
        {"tester.md": [[(NEW, "discount")]],
         "worker.md": [[(API_CODE, "old discount")]]})
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_OK, page
    head = page.split("## ")[0]
    assert "- api-unit (unit) by exit code in api, green on the final state" \
        + NL in head
    for name in ("web-unit", "admin-unit"):
        assert head.count("- " + name + " on vitest in ") == 1


def test_a_project_that_declares_no_suite_has_no_line(shop):
    assert testledger.head([], shop.ledger, shop.start) == []
    assert testledger.head(suites.declared(held(entry("unit", None))),
                           shop.ledger, snapshot.Snapshot(
                               shop.place, why="not taken")) == [
        "- unit on vitest, not run: no step started it"]
