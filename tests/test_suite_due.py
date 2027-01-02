"""what of a project's suites runs after a step and what at the end: the run's
own tests first, then the quick suites of what it touched, and the whole of a
`when: end` suite once the code step has passed."""
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import (redorder, retrofence, snapshot, suitegates,
                                  suites, testledger)
from agentweft.runner import cli, doctor, owntests, retro, stops

from test_commit_modes import git, read
from test_suite_exit import STUB, command
from test_suite_flows import OK, Web
from test_suite_gates import NL, STUB as VITEST, put, said
from test_suite_ledger import Kept
from test_suite_several import ADMIN, SHOP, WEB, entry, held
from test_wrong_test import PLAN

WEB_CODE, ADMIN_CODE = "web/src/util.ts", "admin/src/util.ts"
COUNT = "export const count = 1"
E2E = "e2e/tests/OrderTests.cs"


# --- the one question


def found():
    return suites.declared(held(
        entry("web", "web", guards=["contracts/**"]), entry("api", "api"),
        entry("e2e", "e2e", when="end", guards=["web/**", "api/**"])))


def green(name, state="now", **more):
    return dict({"suite": name, "whole": True, "moment": "step",
                 "state": "green", "said": "", "id": state, "moved": {}},
                **more)


OWN = [{"suite": "web", "file": "web/a.test.ts", "by": "this run wrote it"},
       {"suite": "e2e", "file": "e2e/b.test.ts", "by": "it failed in this"
        " run"}]
OWNS = ["web: web/a.test.ts", "e2e: e2e/b.test.ts"]


@pytest.mark.parametrize("moment, changed, scope, ledger, links, want", [
    ("step", ["web/a.ts"], [], [], (), ["web < in: web"]),
    ("step", ["web\\a.ts", "api/" + SHOP + ".ts"], [], [], (),
     ["web < in: web", "api < in: api"]),
    ("step", ["contracts/a.json"], [], [], (), ["web < guards: contracts/**"]),
    # the run's own first, and of an end suite those alone
    ("step", ["web/a.ts", "e2e/b.test.ts"], OWN, [], (),
     OWNS + ["web < in: web"]),
    # a changed file nothing guards starts nothing
    ("step", ["lib/a.ts"], [], [], (), []),
    # no changed file, and none that can be told, is no reason to leave out
    ("step", [], [], [], (), ["web < no changed file is known",
                              "api < no changed file is known"]),
    ("step", None, [], [], (), ["web < no changed file is known",
                                "api < no changed file is known"]),
    # green on these very files, and on others
    ("step", ["web/a.ts", "api/a.ts"], [], [green("web")], (),
     ["api < in: api"]),
    ("step", ["web/a.ts"], [], [green("web", "then")], (), ["web < in: web"]),
    ("step", ["web/a.ts"], [], [green("web"), green("web", state_="red")], (),
     ["web < in: web"]),
    ("step", ["web/a.ts"], [], [green("web", whole=False)], (),
     ["web < in: web"]),
    ("end", ["web/a.ts", "api/a.ts"], OWN, [], (),
     ["e2e < guards: web/** guards: api/**"]),
    ("end", ["web/a.ts"], [], [green("e2e")], (), []),
    ("end", ["web/a.ts"], [], [green("e2e", "then")], (),
     ["e2e < guards: web/**"]),
    # a ledger that does not read
    ("end", ["web/a.ts"], [], None, (), ["e2e < guards: web/**"]),
    ("step", ["web/a.ts"], [], None, (), ["web < in: web"]),
    ("end", ["lib/a.ts"], [], [], (), []),
    ("end", [], [], [], (), []),
    ("end", None, [], [], (), ["e2e < no changed file is known"]),
    # what another source ties to a file only adds
    ("step", ["lib/a.ts"], [], [], [{"suite": "api", "file": "lib/a.ts",
                                     "by": "changed together", "via": "run 7"}],
     ["api < run 7"]),
])
def test_due_table(moment, changed, scope, ledger, links, want):
    for line in ledger or ():
        line["state"] = line.pop("state_", line["state"])
    got = suites.due(found(), moment, changed, scope, ledger,
                     dict.fromkeys(("web", "api", "e2e"), "now"), links)
    assert [d.suite.name + (": " + ", ".join(d.files) if d.files else " < "
                            + " ".join(r["via"] for r in d.why))
            for d in got] == want
    assert all(r["by"] for d in got for r in d.why)


@pytest.mark.parametrize("when, want", [
    # it is run whole right after, with its own tests in it, and is never
    # held to be done on what an earlier step saw
    ("step", [("unit", ())]), ("end", [("unit", ("a.test.ts",))])])
def test_a_projects_only_suite(when, want):
    one = suites.declared(held(entry("unit", None, when=when)))
    got = suites.due(one, "step", ["a.ts"], [
        {"suite": "unit", "file": "a.test.ts", "by": "this run wrote it"}],
        [green("unit")], {"unit": "now"})
    assert [(d.suite.name, d.files) for d in got] == want
    assert suites.due(one, "step", ["a.ts"], [], [green("unit")],
                      {"unit": "now"}) == [d for d in got if not d.files]


@pytest.mark.parametrize("module", ["suites", "testledger", "suitegates"])
def test_each_module_of_the_suites_loads_first(module):
    """they read each other, so which one a caller names first is no matter."""
    r = subprocess.run([sys.executable, "-c", "import agentweft.guardrails."
                        + module], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stderr


# --- after a step


@pytest.fixture
def shop(tmp_path, monkeypatch):
    return Kept(tmp_path, monkeypatch)


def names(shop):
    return [(s[0], testledger.read(shop.folder)[n]["file"])
            for n, s in enumerate(shop.starts)]


def test_the_runs_own_tests_run_first_and_a_red_there_starts_nothing_longer(
        shop):
    put(shop.place, WEB, "count")
    put(shop.place, WEB_CODE, "export const other = 1")
    r = shop.gate("command")
    assert not r.ok and r.detail.startswith(
        "one of this run's own tests: " + WEB + ": 1 of 2 tests failed")
    assert names(shop) == [("web", WEB)]
    put(shop.place, WEB_CODE, COUNT)
    del shop.starts[:]
    r = shop.gate("command")
    assert r.ok and r.detail == (
        "this run's own tests are green: " + WEB + "; web-unit: exit 0: 4 tests"
        " ran in 2 files, none failed; admin-unit: not started, nothing it"
        " guards changed")
    lines = shop.lines()
    assert [(l["suite"], l["file"]) for l in lines] == [
        ("web-unit", WEB), ("web-unit", WEB), ("web-unit", None)]
    assert lines[1]["why"] == [{"by": "this run wrote it", "via": WEB,
                                "file": WEB}]
    assert lines[2]["why"][0] == {"by": "declared", "via": "in: web",
                                  "file": WEB}


def test_an_entry_that_guards_nothing_changed_is_not_started(shop):
    put(shop.place, WEB_CODE, COUNT)
    assert shop.gate("command").ok
    assert not (shop.tmp / "admin.txt").exists()
    # and one that ran green on these files is not started for the next step
    r = shop.gate("command")
    assert r.ok and r.skipped and r.detail == (
        "nothing was run: web-unit: green on these files already; admin-unit:"
        " not started, nothing it guards changed")
    assert len(shop.starts) == 1
    put(shop.place, WEB_CODE, "export const a = 1; export const b = 1")
    put(shop.place, "shared/rates.json", "[]")
    assert "web-unit: exit 0" in shop.gate("command").detail


def test_a_suite_with_no_test_yet_beside_a_green_one_stops_nothing(shop):
    """nothing is due but that one, and no code can give it a test."""
    (shop.place / "admin/src/old.test.ts").unlink()
    shop.entries[1]["guards"] = ["admin/**"]
    shop.begin()
    put(shop.place, WEB_CODE, COUNT)
    put(shop.place, ADMIN_CODE, COUNT)
    left = "admin-unit: no test file of it is there, so it was not started"
    r = shop.gate("command")
    assert r.ok and not r.skipped and r.detail.endswith("; " + left)
    put(shop.place, ADMIN_CODE, COUNT + "1")
    # web is due since the run started, and may read a file of admin
    r = shop.gate("command")
    assert r.ok and r.detail.startswith("web-unit: exit 0: ") \
        and r.detail.endswith("; " + left)
    r = shop.gate("command")
    assert r.ok and r.skipped and r.detail == (
        "nothing was run: " + left + "; web-unit: green on these files already")
    assert shop.head()[1] == "- admin-unit on vitest in admin, not run: no" \
        " test file of it is there"


MISSED = "- admin-unit: its files: (src/**/*.test.ts) name no file of the" \
    " place, though tests of it ran: a glob is from the top of the place"


def test_a_suite_whose_files_name_nothing_and_whose_tests_ran_is_started(shop):
    """a glob written from in: and not from the top."""
    shop.entries[1]["files"] = ["src/**/*.test.ts"]
    del shop.entries[1]["control"]
    shop.begin()
    assert MISSED not in shop.head()
    suitegates.keep_start(shop.start, shop.ready())
    assert MISSED in shop.head()
    put(shop.place, "admin/src/more.test.ts", "!fail")
    put(shop.place, ADMIN_CODE, COUNT)
    r = shop.gate("command")
    assert not r.ok and r.detail.startswith("admin-unit: exit 1: 1 of 4 tests")
    put(shop.place, "admin/src/more.test.ts", "!pass")
    assert shop.gate("command").ok and MISSED in shop.head()


@pytest.mark.parametrize("state, started", [
    (None, False), (suites.NONE, False), (testledger.LEFT, False),
    (suites.GREEN, True), (suites.RED, True), (suites.LOAD, True),
    (suites.STRAY, True), (suites.REFUSED, True), (suites.BROKE, True)])
def test_no_test_file_is_there_only_when_no_whole_start_showed_one(
        shop, state, started):
    (shop.place / "admin/src/old.test.ts").unlink()
    shop.begin()
    if state:
        shop.ledger.wrote(suite="admin-unit", whole=True, file=None,
                          state=state, said="", id="", moved={})
    put(shop.place, ADMIN_CODE, COUNT)
    shop.gate("command")
    assert bool(shop.starts) is started


def test_a_record_that_does_not_read_leaves_no_suite_out(shop):
    (shop.place / "admin/src/old.test.ts").unlink()
    shop.begin()
    shop.ledger.unread = True
    put(shop.place, ADMIN_CODE, COUNT)
    shop.gate("command")
    assert [s[0] for s in shop.starts] == ["admin"]


def test_tests_that_were_taken_away_are_no_mistake_of_the_glob(shop):
    suitegates.keep_start(shop.start, shop.ready())
    (shop.place / "admin/src/old.test.ts").unlink()
    assert not shop.gate("command").ok
    assert not [l for l in shop.head() if "name no file" in l]


def test_a_changed_file_nothing_guards_stops_nothing_and_shows_nothing(shop):
    put(shop.place, "shared/rates.json", "[]")
    r = shop.gate("command")
    assert r.ok and r.skipped and shop.starts == []
    assert r.detail.startswith("nothing was run: ")
    assert shop.head()[-1] == "- guarded by no suite of the project:" \
        " shared/rates.json"


def test_a_test_that_is_gone_is_a_change_of_its_suite(shop):
    (shop.place / "admin/src/old.test.ts").unlink()
    assert not shop.gate("command").ok
    assert [s[0] for s in shop.starts] == ["admin"]


def test_a_test_that_failed_joins_the_runs_own(shop):
    """an old test the change broke: the next go starts with it."""
    put(shop.place, WEB_CODE, "export const other = 1")
    put(shop.place, "web/src/old.test.ts", "!fail")
    shop.begin()
    put(shop.place, WEB_CODE, "export const more = 1")
    assert "1 of 2 tests failed" in shop.gate("command").detail
    del shop.starts[:]
    r = shop.gate("command")
    assert r.detail.startswith("one of this run's own tests: web/src/old.test")
    assert len(shop.starts) == 1
    assert suitegates.own_tests(shop.order.cmd, shop.start, shop.order) == [
        {"suite": "web-unit", "file": "web/src/old.test.ts",
         "by": "it failed in this run"}]
    # what the retro saw fail it puts back, so that is none of the run's
    for line in shop.ledger.lines:
        line["moment"] = testledger.RETRO
    assert suitegates.own_tests(shop.order.cmd, shop.start, shop.order) == []


def test_a_changed_file_that_was_skipped_whole_at_the_start_fails_nothing(
        shop):
    """the whole suite takes it as it was, so it is not failed alone first."""
    idle = "web/src/idle.test.ts"
    put(shop.place, idle, "!skip")
    shop.begin()
    suitegates.keep_start(shop.start, shop.ready())
    assert shop.start.idle == [idle]
    put(shop.place, idle, "!skip" + NL)
    r = shop.gate("command")
    assert r.ok and r.detail.startswith("web-unit: exit 0: 2 tests ran")


def test_a_step_never_runs_an_end_entry_whole(tmp_path, monkeypatch):
    shop = Kept(tmp_path, monkeypatch, when="end", guards=["web/**"])
    assert shop.ready().left_out == []
    # its control, and no whole of it, as the run starts
    assert [s[0] for s in shop.starts] == ["web", "admin", "web"]
    del shop.starts[:]
    put(shop.place, WEB_CODE, COUNT)
    r = shop.gate("command")
    assert r.ok and r.detail.endswith("; admin-unit: runs whole at the end")
    put(shop.place, ADMIN, "!pass")
    put(shop.place, WEB_CODE, COUNT + "1")
    shop.gate("command")
    assert [(l["suite"], l["file"]) for l in shop.lines()[-2:]] == [
        ("admin-unit", ADMIN), ("web-unit", None)]
    assert not [l for l in shop.lines() if l["suite"] == "admin-unit"
                and l["whole"]]


# --- a command that writes a file another suite was run on


WRITES = NL.join([
    "import pathlib, sys", "log, *files = sys.argv[1:]",
    "with open(log, 'a') as f: f.write('x')",
    "n = len(open(log).read())",
    "for at in files:", "    at, _, text = at.partition('=')",
    "    if text[:1] == '<': text = pathlib.Path(text[1:]).read_text()",
    "    pathlib.Path(at).write_text(text or str(n))"])


def writing(shop, name, *files):
    """the entry of a command that writes each of `files`: `at=text`,
    `at=<a file with it>`, or the number of its start to `at`."""
    put(shop.tmp, "writes.py", WRITES)
    put(shop.place, name + "/tests/OldTests.cs", "old")
    return command(name=name, files=[name + "/tests/*Tests.cs"], run=[
        sys.executable, str(shop.tmp / "writes.py"),
        str(shop.tmp / (name + "-ran.txt")), *files], **{"in": name})


def commit(place):
    git(place, "add", ".")
    git(place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "--allow-empty", "-qm", "suites")


def wholes(shop, moment="step"):
    return [l["suite"] for l in shop.lines()
            if l["whole"] and l["moment"] == moment]


def test_a_suite_whose_file_another_command_moved_is_started_once_more(shop):
    shop.entries[1:] = [writing(shop, "api", "../" + WEB_CODE + "="
                                + COUNT + "2")]
    shop.begin()
    put(shop.place, WEB_CODE, COUNT)
    put(shop.place, "api/total.cs", "2")
    r = shop.gate("command")
    assert wholes(shop) == ["web-unit", "api", "web-unit"]
    assert r.ok and "web-unit: exit 0: 2 tests ran" in r.detail \
        and r.detail.count("web-unit") == 1
    assert "web-unit on vitest in web, green on the final state" \
        in shop.head()[0]
    # and red there is red
    put(shop.place, "web/src/more.test.ts", "other")
    put(shop.place, WEB_CODE, COUNT + "; export const other = 1")
    r = shop.gate("command")
    assert not r.ok and r.detail.startswith("web-unit: exit 1: ")


def test_a_command_that_writes_beside_its_own_code_starts_nothing_again(shop):
    """a report it leaves on each start is no other suite's doing."""
    shop.entries[1:] = [writing(shop, "api", "report.txt")]
    shop.begin()
    put(shop.place, "api/total.cs", "2")
    r = shop.gate("command")
    assert r.ok and wholes(shop) == ["api"]
    assert "api: exit 0 (by exit code)" in r.detail and not r.would


def test_two_commands_that_never_leave_the_files_alone_are_not_said_green(
        shop):
    shop.entries[:] = [writing(shop, "one", "../two/n.txt"),
                       writing(shop, "two", "../one/n.txt")]
    shop.begin()
    put(shop.place, "one/total.cs", "2")
    put(shop.place, "two/total.cs", "2")
    r = shop.gate("command")
    # `one` once more, and that is the last start
    assert wholes(shop) == ["one", "two", "one"]
    left = "two: green, before two/n.txt moved, which a start of another" \
        " suite wrote"
    assert r.ok and r.detail == "one: exit 0 (by exit code); " + left
    assert r.would == ["to read: " + left]
    assert shop.head()[1] == "- two by exit code in two, green, before" \
        " one/n.txt, two/n.txt moved"


@pytest.mark.parametrize("web, starts", [
    # web may read the schema too, so it is asked after that moved as well
    (True, ["web-unit", "gen", "api", "web-unit", "gen", "web-unit"]),
    # nothing web guards has changed until a command writes it
    (False, ["api", "gen", "web-unit"])])
def test_a_chain_of_commands_is_followed_to_the_suite_at_its_end(shop, web,
                                                                 starts):
    """api writes a schema, gen writes the client of it, web is tested on
    that."""
    other = "export const other = 1"
    shop.entries[1:] = [
        writing(shop, "gen", "../" + WEB_CODE + "=<schema.txt"),
        writing(shop, "api", "../gen/schema.txt=<total.txt")]
    put(shop.place, "web/src/more.test.ts", "other")
    for at in (WEB_CODE, "gen/schema.txt", "api/total.txt"):
        put(shop.place, at, other)
    commit(shop.place)
    shop.begin()
    put(shop.place, "api/total.txt", COUNT)
    if web:
        put(shop.place, WEB_CODE, other + "; " + COUNT)
        put(shop.place, "gen/schema.txt", other + "; " + COUNT)
    r = shop.gate("command")
    assert not r.ok and r.detail.startswith("web-unit: exit 1: ")
    assert wholes(shop) == starts


@pytest.mark.parametrize("file, words", [
    ("web/n.txt", "web-unit: not run: no step started it"),
    ("admin/n.txt", "admin-unit: no test file of it is there, so it was not"
     " started")])
def test_a_suite_that_was_never_started_is_not_said_green(shop, file, words):
    """the last start of all writes a file of it, and none is left for it."""
    if file.startswith("web"):
        shop.entries[1:] = []
    else:
        (shop.place / "admin/src/old.test.ts").unlink()
        shop.entries[:1] = []
    shop.entries += [writing(shop, "one", "../two/n.txt"),
                     writing(shop, "two", "../one/n.txt", "../" + file)]
    (shop.place / file).write_text("1")
    commit(shop.place)
    shop.begin()
    put(shop.place, "one/total.cs", "2")
    put(shop.place, "two/total.cs", "2")
    if file.startswith("admin"):
        put(shop.place, ADMIN_CODE, COUNT)
    r = shop.gate("command")
    assert [s for s in wholes(shop) if s in ("one", "two")] == [
        "one", "two", "one", "two"]
    assert r.ok and "; " + words in "; " + r.detail, r.detail
    name = words.partition(":")[0]
    assert r.detail.count(name) == 1
    assert not [w for w in r.would if name + ": green" in w]
    head, = [l for l in shop.head() if l.startswith("- " + name)]
    assert ", not run: no " in head


def test_a_suite_green_before_is_due_once_another_command_moved_its_file(shop):
    shop.entries[1:] = [writing(shop, "api", "../web/n.txt")]
    shop.begin()
    put(shop.place, WEB_CODE, COUNT)
    assert shop.gate("command").ok
    ran = len(wholes(shop))
    r = shop.gate("command")
    assert r.skipped and "web-unit: green on these files already" in r.detail
    put(shop.place, "api/tests/NewTests.cs", "new")
    r = shop.gate("command")
    assert r.ok and wholes(shop)[ran:] == ["api", "web-unit"]
    assert "green on these files already" not in r.detail


def test_at_the_end_a_suite_is_started_once_more_too(shop):
    shop.entries[1:] = [
        dict(writing(shop, "one"), when="end", guards=["web/**"]),
        dict(writing(shop, "two", "../one/client.txt=new"), when="end",
             guards=["web/**"])]
    shop.begin()
    put(shop.place, WEB_CODE, COUNT)
    out = suitegates.at_end(SimpleNamespace(
        fm=shop.fm, start=shop.start, order=shop.order,
        tests_kept=lambda: None), "worker.md")
    assert wholes(shop, "end") == ["one", "two", "one"]
    assert out.ok and out.detail == "two: exit 0 (by exit code); one: exit 0" \
        " (by exit code)"


# --- a green of an earlier leg


def test_a_green_counts_in_the_leg_that_made_it_alone(shop):
    put(shop.place, WEB_CODE, COUNT)
    assert shop.gate("command").ok and shop.gate("command").skipped
    (shop.tmp / "next").mkdir()
    shop.ledger = testledger.Ledger(shop)
    shop.ledger.on(shop.fm)
    shop.ledger.at(testledger.STEP, "worker.md")
    shop.ledger.keep_in(shop.tmp / "next", shop.folder)
    assert shop.head()[0] == "- web-unit on vitest in web, green in an" \
        " earlier leg on the files as they are now, not run in this one"
    ran = len(shop.starts)
    assert not shop.gate("command").skipped and len(shop.starts) == ran + 1
    assert "green on the final state" in shop.head()[0]


# --- a suite that is only a command and runs at the end


class Late(Kept):
    """web, and a command over the whole that runs at the end."""

    def begin(self):
        put(self.place, E2E, "export")
        put(self.place, "e2e/src/Total.cs", "export")
        self.entries[1:] = [command(
            name="e2e", when="end", guards=["web/**"], run=[
                sys.executable, STUB, str(self.tmp / "e2e.txt")],
            **{"in": "e2e", "files": ["e2e/tests/**/*Tests.cs"]})]
        super().begin()

    def stub(self, name):
        return [sys.executable, VITEST, str(self.tmp / (name + ".txt"))]


@pytest.fixture
def late(tmp_path, monkeypatch):
    return Late(tmp_path, monkeypatch)


NEW = "e2e/tests/NewTests.cs"
LATER = NEW + " is of e2e, which only runs whole and only at the end"


def test_a_command_of_the_end_shows_no_red_and_is_started_by_no_step(late):
    late.ready()
    put(late.place, NEW, "discount")
    r = late.gate("red-test", said(NEW))
    assert not r.ok and not r.broke and r.detail == (
        "not shown red: " + LATER + ". put the test that is red before the"
        " code in a suite that runs after each step: web-unit")
    put(late.place, WEB, "count")
    r = late.proves(WEB)
    assert list(r.files) == [WEB] and "to read: not shown red: " + LATER \
        in r.would
    put(late.place, WEB_CODE, COUNT)
    r = late.gate("red-first")
    assert r.ok and "to read: not shown red: " + LATER in r.would
    r = late.gate("red-test", "TEST: " + NEW, red=False)
    assert r.ok and r.skipped and r.detail == "nothing was run: " + LATER
    r = late.gate("red-test", "TEST: " + WEB + " " + NEW, red=False)
    assert r.ok and not r.skipped and LATER in r.detail
    assert late.gate("command").ok
    assert not (late.tmp / "e2e.txt").exists()


def test_a_test_of_the_end_written_again_once_the_code_is_there_goes_on(late):
    """no red of it can be shown any more, so the step is not asked for one."""
    late.ready()
    put(late.place, NEW, "export")
    put(late.place, WEB, "count")
    late.proves(WEB)
    put(late.place, WEB_CODE, COUNT)
    late.order.called_wrong({redorder.norm(NEW)},
                            {NEW: 'spec TASK.md:1 "one"'})
    put(late.place, NEW, "const")
    r = late.gate("red-test", said(NEW))
    assert r.ok and "not shown red: " + LATER in r.detail
    assert not (late.tmp / "e2e.txt").exists()


def test_a_given_failing_test_of_the_end_is_run_for_its_own_red(late):
    """the operator names it, so its command is started for it alone."""
    put(late.place, NEW, "discount")
    late.start = snapshot.take(late.place)
    suitegates.keep_start(late.start, late.ready(carrying=True))
    late.order = redorder.Order(late.start, cmd=late.order.cmd)
    late.order.proof, why = redorder.carry_commit(late.start, "HEAD",
                                                  late.order.cmd)
    assert late.order.proof and NEW in late.order.proof["tests"], why
    r = late.gate("red-test", said(NEW))
    assert r.ok and r.detail.startswith(NEW + " is still red as given: ")
    put(late.place, "e2e/src/Total.cs", "export discount")
    r = late.gate("red-first")
    assert r.ok and "red as given, by exit code: " in r.detail


@pytest.mark.parametrize("by_exit", [True, False])
def test_a_test_the_retro_adds_starts_no_whole_of_the_end(
        tmp_path, monkeypatch, by_exit):
    """nothing ran it before the code, so a red there would say nothing of
    the test: one that runs alone is judged alone, and a command that takes no
    file shows nothing."""
    shop = Late(tmp_path, monkeypatch) if by_exit else Kept(
        tmp_path, monkeypatch, when="end", guards=["web/**"])
    file = NEW if by_exit else ADMIN
    before = retrofence.keep(shop.place, start=shop.start)
    put(shop.place, file, "export" if by_exit else "!pass")
    out = retrofence.hold(before, tests=retro.test_gate(SimpleNamespace(
        start=shop.start, fm=shop.fm, order=shop.order), ""))
    entry, = [e for e in out.entries if e["path"] == file]
    if by_exit:
        assert entry["gate"] == "restored" and LATER in entry["why"]
        assert not (shop.tmp / "e2e.txt").exists()
    else:
        assert entry["gate"] == "kept"
        assert [(l["whole"], l["file"]) for l in shop.lines()] == [
            (False, file)]


def test_a_project_with_no_suite_before_the_end_is_refused(late):
    del late.entries[0]
    late.__class__ = Kept
    late.begin()
    with pytest.raises(ValueError, match="tests: e2e is only a command and"
                                         " when: end, so nothing reads it"):
        late.ready()


@pytest.mark.parametrize("by_exit", [True, False])
def test_the_setup_check_does_not_say_an_end_entry_has_to_be_green_first(
        tmp_path, monkeypatch, by_exit):
    shop = Late(tmp_path, monkeypatch) if by_exit else Kept(
        tmp_path, monkeypatch, when="end")
    _, web, end = doctor.suite_lines(held(*shop.entries), shop.place)
    assert "a run starts only once the whole suite is green" in web.detail
    assert end.level == "ok" and "a run starts" not in end.detail
    assert "runs once a step's code has passed" in end.detail


def test_every_step_is_told_that_no_red_is_shown_at_the_end(late):
    told = suites.told(suites.declared(held(*late.entries)))
    assert "it runs once, at the end, so no red is shown by it" in told


# --- the end


class Whole(Web):
    """a run over web, after each step, and e2e, at the end."""

    def __init__(self, tmp_path, monkeypatch):
        super().__init__(tmp_path, monkeypatch)
        put(self.place, WEB_CODE, "export const other = 1")
        put(self.place, "web/src/old.test.ts", "!pass")
        put(self.place, "admin/src/util.ts", "export const other = 1")
        put(self.place, "admin/src/old.test.ts", "!pass")
        put(self.place, "e2e/src/old.test.ts", "!pass")
        self.whole()

    def whole(self, admin=None, **end):
        def runs(name):
            return [sys.executable, VITEST, str(self.tmp / (name + ".txt"))]

        (self.tmp / "web.yml").write_text(json.dumps({
            "project": {"name": "shop"}, "tests": [
                entry("web-unit", "web", start=runs("web"),
                      control="web/src/old.test.ts"),
                entry("admin-unit", "admin", start=runs("admin"),
                      guards=admin),
                entry("e2e", "e2e", **dict({
                    "when": "end", "label": "browser", "start": runs("e2e"),
                    "guards": ["web/**"]}, **end))]}), encoding="utf-8")
        git(self.place, "add", ".")
        git(self.place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
            "--allow-empty", "-qm", "suites")

    def goes(self, *writes, reviewer=OK, test=WEB, text="count", beside=()):
        return self.run("build-feature", {
            "planner.md": [PLAN], "tester.md": [said(test)],
            # an answer it gave before is not asked for again
            "worker.md": ["- " + WEB_CODE + ": count " + str(n) + NL
                          for n in range(9)],
            "reviewer.md": [reviewer, OK], "reviewer-runs.md": [OK]},
            {"tester.md": [[(test, text)] + list(beside)],
             "worker.md": list(writes)})

    def lines(self, name):
        return [(l["moment"], l["file"], l["state"]) for l in
                testledger.read(self.folder()) if l["suite"] == name]

    def page(self, name="handoff.md"):
        return read(self.folder() / name)


@pytest.fixture
def run(tmp_path, monkeypatch):
    return Whole(tmp_path, monkeypatch)


def test_the_full_suite_of_an_end_entry_runs_once_the_code_step_has_passed(
        run):
    code, asked = run.goes([(WEB_CODE, "export const other = 2")],
                           [(WEB_CODE, COUNT)])
    assert code == stops.EXIT_OK, run.page()
    assert asked.count("worker.md") == 2
    # not at the go that failed, and once
    assert run.lines("e2e") == [("end", None, "green")]
    assert "PASS end-suites - e2e: exit 0: 2 tests ran" in run.page("gates.md")
    head = run.page().split("## ")[0].splitlines()
    assert [l for l in head if l.startswith("- ")] == [
        "- web-unit on vitest in web, green on the final state: 4 tests ran in"
        " 2 files, none failed",
        "- admin-unit on vitest in admin, not run: nothing it guards changed",
        "- e2e (browser) on vitest in e2e, green on the final state: 2 tests"
        " ran in 1 file, none failed",
        "- this run's own tests (1 file), to run again: agentweft tests "
        + run.folder().name + " --own"]


REDO = "VERDICT: redo" + NL + "- " + WEB_CODE + ": name it" + NL


@pytest.mark.parametrize("second, times", [
    # that admin names its folder as its own does not say who else reads it
    ((ADMIN_CODE, COUNT), 2), ((WEB_CODE, COUNT + "1"), 2),
    (("admin/src/more.test.ts", "!pass"), 1)])
def test_the_end_run_is_repeated_but_for_a_test_of_another_suite(
        run, second, times):
    run.whole(admin=["admin/**"])
    code, asked = run.goes([(WEB_CODE, COUNT)], [second], reviewer=REDO)
    assert code == stops.EXIT_OK and asked.count("worker.md") == 2, run.page()
    assert run.lines("e2e") == [("end", None, "green")] * times
    assert run.page("gates.md").count("PASS end-suites - e2e: green on these"
                                      " files already") == 2 - times


def broken(run, monkeypatch, observes):
    """the end suite asks for a word the first go of the code lacks."""
    monkeypatch.setattr(suitegates, "END_OBSERVES", observes)
    put(run.place, "e2e/src/util.ts", "export const other = 1")
    put(run.place, "e2e/src/order.test.ts", "!fail")
    run.whole(guards=["web/**", "e2e/**"])


def test_a_red_at_the_end_is_sent_back_and_runs_first_at_the_next_go(
        run, monkeypatch):
    broken(run, monkeypatch, False)
    fixed = [(WEB_CODE, COUNT + "1"), ("e2e/src/util.ts", "export const b = 1")]
    code, asked = run.goes([(WEB_CODE, COUNT)], fixed)
    assert asked.count("worker.md") == 2 and code == stops.EXIT_STOP
    told = run.sent[3]
    assert "end-suites: e2e: exit 1: 1 of 4 tests failed. e2e/src/order" in told
    assert "run `" in told and "not run before the code, so whether this" \
        " change made that red is not known" in told
    assert run.lines("e2e")[:2] == [
        ("end", None, "red"), ("step", "e2e/src/order.test.ts", "red")]
    # the red there started nothing longer
    files = [l["file"] for l in testledger.read(run.folder())]
    second = files[len(files) - files[::-1].index(None):]
    assert second[:2] == [WEB, "e2e/src/order.test.ts"]
    assert "- e2e (browser) on vitest in e2e, red, before " in run.page()


def test_a_red_at_the_end_is_written_down_and_stops_nothing_yet(run,
                                                                monkeypatch):
    broken(run, monkeypatch, suitegates.END_OBSERVES)
    code, asked = run.goes([(WEB_CODE, COUNT)])
    page = run.page()
    assert code == stops.EXIT_OK and asked.count("worker.md") == 1, page
    assert "PASS end-suites - observed only, the outcome is not changed for" \
        " it: e2e: exit 1: 1 of 4 tests failed" in run.page("gates.md")
    head = page.split("## full")[0]
    assert "- e2e (browser) on vitest in e2e, red: exit 1: 1 of 4" in head
    assert "end-suites: e2e: exit 1" in head.split("## not done")[1]


def test_what_the_end_observed_does_not_stop_the_next_go(run, monkeypatch):
    """it may have been red before the run, which nothing read."""
    broken(run, monkeypatch, suitegates.END_OBSERVES)
    code, asked = run.goes([(WEB_CODE, COUNT)], [(WEB_CODE, COUNT + "1")],
                           reviewer=REDO)
    assert code == stops.EXIT_OK and asked.count("worker.md") == 2, run.page()
    assert run.lines("e2e") == [("end", None, "red")] * 2
    kept = json.loads(run.page("own-tests.json"))
    assert kept[1] == {"suite": "e2e", "file": "e2e/src/order.test.ts",
                       "by": "it failed at the end of this run"}


def beside_web(run, *entries, after=()):
    """declare `entries`, web and `after`, and commit the place."""
    (run.tmp / "web.yml").write_text(json.dumps({
        "project": {"name": "shop"}, "tests": [*entries, entry(
            "web-unit", "web", control="web/src/old.test.ts", start=[
                sys.executable, VITEST, str(run.tmp / "web.txt")]), *after]}),
        encoding="utf-8")
    git(run.place, "add", ".")
    git(run.place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "--allow-empty", "-qm", "suites")


def test_a_go_whose_code_a_command_writes_over_is_sent_back(run):
    """a build of the backend writes the client the frontend is tested on."""
    other = "export const other = 1"
    both = other + "; " + COUNT
    put(run.place, "web/src/more.test.ts", "other")
    put(run.place, "api/client.ts", other)
    beside_web(run, after=[writing(run, "api", "../" + WEB_CODE
                                   + "=<client.ts")])
    code, asked = run.goes([(WEB_CODE, both), ("api/client.ts", COUNT)],
                           [(WEB_CODE, both), ("api/client.ts", both)])
    assert code == stops.EXIT_OK and asked.count("worker.md") == 2, run.page()
    assert "FAIL command - web-unit: exit 1: 1 of 6 tests failed." \
        " web/src/more.test.ts" in run.page("gates.md")
    assert run.page().count("green on the final state") == 2


def test_a_leg_that_carries_a_run_on_starts_what_was_green_again(run):
    """what a command starts, an sdk or a database, is no file of the place."""
    put(run.tmp, "tool.txt", "8")
    put(run.tmp, "cmd.py", "import pathlib, sys" + NL + "sys.exit(pathlib."
        "Path(sys.argv[1]).read_text().strip() != '8')")
    put(run.place, "api/total.py", "1")
    put(run.place, "api/tests/OldTests.cs", "old")
    beside_web(run, command(run=[sys.executable, str(run.tmp / "cmd.py"),
                                 str(run.tmp / "tool.txt")]))
    code, _ = run.run("build-feature", {
        "planner.md": [PLAN], "tester.md": [said(WEB)],
        "worker.md": ["- " + WEB_CODE + ": count " + str(n) + NL
                      for n in range(9)], "reviewer.md": [REDO]},
        {"tester.md": [[(WEB, "count")]],
         "worker.md": [[(WEB_CODE, COUNT), ("api/total.py", "2")],
                       [("web/src/more.test.ts", "!fail")]]})
    assert code == stops.EXIT_STOP and run.lines("api-unit")[-1] == (
        "step", None, "green"), run.page()
    put(run.tmp, "tool.txt", "9")
    code, asked = run.run("build-feature", {
        "worker.md": ["- web/src/more.test.ts: one more" + NL],
        "reviewer.md": [OK], "reviewer-runs.md": [OK]},
        {"worker.md": [[("web/src/more.test.ts", "!pass")]]},
        "--resume", run.folder().name, again=True)
    assert code == stops.EXIT_STOP and "reviewer.md" not in asked, run.page()
    assert "FAIL command - api-unit: exit 1" in run.page("gates.md")


def test_a_test_that_files_misses_and_the_change_breaks_stops_the_run(run):
    """the suite was green on it as the run started."""
    (run.place / "src/old.test.ts").unlink()
    put(run.place, "admin/src/more.test.ts", "other")
    held_ = json.loads(read(run.tmp / "web.yml"))
    held_["tests"][1]["files"] = ["src/**/*.test.ts"]
    (run.tmp / "web.yml").write_text(json.dumps(held_), encoding="utf-8")
    git(run.place, "add", ".")
    git(run.place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-qm", "globs")
    code, _ = run.goes([(WEB_CODE, COUNT), (ADMIN_CODE, "broken")])
    assert code == stops.EXIT_STOP, run.page()
    assert "FAIL command - admin-unit: exit 1: 1 of 4 tests failed." \
        " admin/src/more.test.ts" in run.page("gates.md")
    assert MISSED in run.page()


def test_a_test_file_the_end_leaves_out_is_named(run):
    """nothing ran it as the run started, so nothing said so before."""
    put(run.place, "e2e/src/order.test.ts", "!fail")
    put(run.place, "e2e/vitest.config.ts", "exclude src/order.test.ts")
    run.whole()
    code, _ = run.goes([(WEB_CODE, COUNT)])
    left = ". not run, with no test of it in the results: e2e/src/order.test.ts"
    assert code == stops.EXIT_OK, run.page()
    assert "2 tests ran in 1 file, none failed" + left in run.page("gates.md")
    assert "- e2e (browser) on vitest in e2e, green on the final state: 2 tests" \
        " ran in 1 file, none failed" + left + NL in run.page()


def test_a_run_whose_end_entry_could_not_start_does_not_say_it_passed(run):
    run.whole(run=["no-such-program"], runner=None, start=None,
              files=["e2e/tests/*Tests.cs"], guards=["web/**"])
    code, _ = run.goes([(WEB_CODE, COUNT)])
    page = run.page()
    assert "- e2e (browser) by exit code in e2e, not run: not on PATH:" in page
    assert "end-suites: e2e: not on PATH" in page.split("## not done")[1]
    assert "PASS end-suites - e2e" not in run.page("gates.md")


@pytest.mark.parametrize("folder, typed", [
    ("web", "cd web && "), ("web[1]", 'cd "web[1]" && '),
    ("$web", "cd '$web' && "), ("my web", 'cd "my web" && ')])
def test_a_printed_command_quotes_its_folder_for_every_shell(folder, typed):
    suite, = suites.declared(held(entry("web-unit", folder)))
    assert owntests.command(suite, folder + "/src/a.test.ts").startswith(
        typed + "node ")


def test_the_own_tests_of_a_run_in_two_legs_are_the_newest_legs(
        run, monkeypatch, capsys):
    """the head names a run by its first leg, and so does each command."""
    other = "export const other = 2"
    code, _ = run.goes([(WEB_CODE, other)], [(WEB_CODE, other + "1")])
    first = run.folder()
    assert code == stops.EXIT_STOP, run.page()
    more = "web/src/more.test.ts"
    run.run("build-feature", {
        "worker.md": ["- " + WEB_CODE + ": count again" + NL],
        "reviewer.md": [OK], "reviewer-runs.md": [OK]},
        {"worker.md": [[(WEB_CODE, COUNT), (more, "count")]]},
        "--resume", first.name, again=True)
    assert run.folder() != first
    assert "agentweft tests " + first.name + " --own" in run.page()
    monkeypatch.setattr(sys, "argv", ["agentweft", "tests", first.name,
                                      "--own", "--print"])
    capsys.readouterr()
    assert cli.command("tests") == 0 and " run src/more.test.ts " \
        in capsys.readouterr().out


def test_own_runs_the_kept_list_again_and_print_writes_its_commands(
        run, monkeypatch, capsys):
    run.goes([(WEB_CODE, COUNT)])
    name = run.folder().name

    def tests(*words):
        monkeypatch.setattr(sys, "argv", ["agentweft", "tests"] + list(words))
        capsys.readouterr()
        return cli.command("tests"), capsys.readouterr().out.splitlines()

    code, out = tests(name, "--own", "--print")
    assert code == 0 and len(out) == 1
    assert out[0].startswith("cd web && ") and " run src/a.test.ts " in out[0]
    code, out = tests(name, "--own")
    assert (code, out) == (0, ["green  " + WEB + ": 2 tests ran, none failed"])
    put(run.place, WEB_CODE, "export const other = 1")
    code, out = tests(name, "--own")
    assert code == 1 and out[0].startswith("red    " + WEB + ": 1 of 2 tests")
    word = "sk-ant-api03-" + "Ab9" * 20
    put(run.place, WEB, "!fail " + word)
    code, out = tests(name, "--own")
    assert code == 1 and "REDACTED" in out[0] and word not in out[0]
    (run.place / WEB).unlink()
    assert tests(name, "--own") == (1, ["gone   " + WEB])
    for words in ([], ["--own"], [name], [name, "--own", "--all"]):
        code, out = tests(*words)
        assert code == 1 and out[0].startswith("usage: ")
    for text in ("", "{", "[]", None):
        file = run.folder() / "own-tests.json"
        file.unlink()
        if text is None:
            break
        file.write_text(text, encoding="utf-8")
        code, out = tests(name, "--own")
        assert code == 1 and " kept no tests of its own" in out[0]
    assert tests(name, "--own")[0] == 1
