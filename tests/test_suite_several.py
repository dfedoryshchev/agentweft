"""several suites in one project file: each test file is run by the one whose
`files:` name it, from the folder that one lives in.

`stub_vitest.py` stands in for every runner.
"""
import json
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, ".")
from agentweft.flow import spec as flowspec
from agentweft.guardrails import (redorder, retrofence, snapshot, suitegates,
                                  suites)
from agentweft.guardrails.gates import build
from agentweft.guardrails.gates.redfirst_gate import RedFirstGate
from agentweft.mcp import projectfile
from agentweft.orchestrate import project
from agentweft.runner import acceptance, doctor, retro, stops, summary

from test_commit_modes import git, read
from test_suite_flows import CODE, CONTROL, OK, TESTER, WORKER, Web
from test_suite_gates import A, B, NL, STUB, put, said
from test_wrong_test import PLAN

RECORDED = Path(__file__).resolve().parent / "fixtures" / "one-suite-runs.txt"
# a folder whose name is not ascii
SHOP = "\u043a\u0440\u0430\u043c\u043d\u0438\u0446\u044f"
WEB, ADMIN = "web/src/a.test.ts", "admin/src/a.test.ts"


@pytest.fixture
def web(tmp_path, monkeypatch):
    return Web(tmp_path, monkeypatch)


# --- a project with one suite


class Seen(object):
    """what a person sees of the tests of a run and each start of the runner,
    in the order they came, with what is of one run or one machine out."""

    def __init__(self, web, capsys, monkeypatch):
        self.web, self.capsys, self.lines = web, capsys, []
        real = suitegates.captured

        def captured(argv, *args, **how):
            self.printed()
            self.lines.append("START in " + how["cwd"] + ": " + " | ".join(
                argv))
            return real(argv, *args, **how)

        monkeypatch.setattr(suitegates, "captured", captured)

    def printed(self):
        self.lines += self.capsys.readouterr().out.splitlines()

    def run(self, title, flow, answers, writes, *args):
        self.lines, before = [], self.lines
        code, asked = self.web.run(flow, answers, writes, *args)
        self.printed()
        # the models a machine is set to are listed between these two
        table = [i for i, l in enumerate(self.lines) if l.startswith(
            ("selection (", "project file: "))]
        if len(table) > 1:
            del self.lines[table[0]:table[1]]
        saved = [i for i, l in enumerate(self.lines) if l.startswith("saved ")]
        self.lines = before + ["=== " + title] + self.lines[
            :saved[0] if saved else None] + [
            "exit " + str(code) + ", asked " + (", ".join(asked) or "none")]
        if code not in (stops.EXIT_OK, stops.EXIT_STOP):
            return
        told = self.web.sent[0]
        self.lines += ["--- told"] + told[told.index(
            "THIS PROJECT'S TESTS"):].splitlines()[:2]
        page = read(self.web.folder() / "handoff.md")
        self.lines += ["--- gates.md"] + read(
            self.web.folder() / "gates.md").splitlines()
        self.lines += ["--- handoff.md"] + [
            l for l in page.split("## ")[0].splitlines() if "tests:" in l]
        for name in ("## tests and checks", "## see the fix by hand"):
            # the sign-off names the branch a machine's git starts a repo on
            self.lines += [name] + [
                l for l in page.split(name + NL)[1].split("## ")[0]
                .splitlines() if l and not l.startswith("- sign-off: ")]

    def text(self):
        out = NL.join(self.lines)
        for path, word in ((STUB, "<stub>"), (sys.executable, "<python>"),
                           (str(self.web.tmp), "<tmp>")):
            for form in (path.replace("\\", "\\\\"), path,
                         Path(path).as_posix()):
                out = out.replace(form, word)
        return re.sub(r"[^\s|=]*agentweft-results-\w+", "<results>",
                      out).replace("\\", "/") + NL


def test_one_declared_suite_starts_what_it_started_before(
        web, capsys, monkeypatch):
    """every start of the runner, in order, and every line printed between
    them, against what was recorded before a project could name several."""
    seen = Seen(web, capsys, monkeypatch)
    put(web.place, CONTROL, "!fail")
    seen.run("a control that is not green", "fix-with-test", {}, {})
    put(web.place, CONTROL, "!pass")
    put(web.place, "src/broken.test.ts", "!fail")
    seen.run("a suite that is not green", "fix-with-test", {}, {})
    (web.place / "src/broken.test.ts").unlink()
    seen.run("a run", "build-feature", {
        "planner.md": [PLAN], "tester.md": [TESTER], "worker.md": [WORKER],
        "reviewer.md": [OK], "reviewer-runs.md": [OK]},
        {"tester.md": [[(A, "!load count")]],
         "worker.md": [[(CODE[0], "export const other = 2")],
                       [CODE, (B, "other")]]})
    assert seen.text() == RECORDED.read_text(encoding="utf-8")
    # and the two lines its head has since
    head = read(web.folder() / "handoff.md").split("## ")[0].splitlines()
    assert [l for l in head if l.startswith(("- unit ", "- this run's"))] == [
        "- unit on vitest, green on the final state: 6 tests ran in 3 files,"
        " none failed",
        "- this run's own tests (2 files), to run again: agentweft tests "
        + web.folder().name + " --own"]


# --- what the project file may say


def entry(name, folder, **more):
    out = dict({"name": name, "runner": "vitest", "in": folder,
                "files": [(folder or "all") + "/src/**/*.test.ts"],
                "start": ["node", "node_modules/vitest/vitest.mjs"]}, **more)
    return {k: v for k, v in out.items() if v is not None}


def held(*entries):
    return project.Held("shop.yml", json.dumps(
        {"project": {"name": "shop"}, "tests": list(entries)}))


def bad(*entries):
    return project.check({"project": {"name": "shop"},
                          "tests": list(entries)})


def test_two_entries_are_read_and_a_test_file_goes_to_the_one_that_names_it():
    first, second = found = suites.declared(held(
        entry("web-unit", "web", label="unit"),
        entry("admin-unit", "admin", when="end", guards=["shared/**"])))
    assert (first.folder, first.when, first.label, first.guards) == \
        ("web", "step", "unit", [])
    assert (second.folder, second.when, second.label, second.guards) == \
        ("admin", "end", "", ["shared/**"])
    cmd = first.command(True)
    cmd.suites = found
    assert suitegates.of_file(cmd, WEB) == (first, "")
    assert suitegates.of_file(cmd, ADMIN) == (second, "")
    none, why = suitegates.of_file(cmd, "lib/a.test.ts")
    assert none is None and why == (
        "lib/a.test.ts is a test file of no suite: files: of web-unit"
        " (web/src/**/*.test.ts) and admin-unit (admin/src/**/*.test.ts) do"
        " not name it")


def test_with_one_entry_every_test_file_is_its_own():
    """as it was: a file its globs miss is still handed to the runner."""
    suite, = suites.declared(held(entry("web-unit", "web")))
    assert suitegates.of_file(suite.command(True), "lib/a.test.ts") == (
        suite, "")


@pytest.mark.parametrize("first, second, file", [
    ("web/src/**/*.test.ts", "web/src/**/*.test.ts", "web/src/a/a.test.ts"),
    ("web/src/**/*.test.ts", "web/src/admin/*.test.ts",
     "web/src/admin/a.test.ts"),
    ("web/src/admin/*.test.ts", "web\\src\\**\\*.test.ts",
     "web/src/admin/a.test.ts"),
    (SHOP + "/**/*.test.ts", SHOP + "/src/*.test.ts",
     SHOP + "/src/a.test.ts")])
def test_a_test_file_two_entries_name_is_refused_with_both_names(first, second,
                                                                 file):
    assert bad(entry("web-unit", "web", files=[first]),
               entry("web-admin", "web", files=[second])) == [
        "tests: web-unit and web-admin both name " + file + " under files:,"
        " and a test file is of one suite. narrow the files: of one of them"]


def test_two_entries_of_one_name_are_refused():
    assert bad(entry("unit", "web"), entry("unit", "admin")) == [
        "tests: 2 suites are named unit. give each a name: of its own"]


@pytest.mark.parametrize("more, wants", [
    ({"in": "../web"}, "in: ../web should be a folder by its path from the top"
     " of the place, or left out for the top itself"),
    ({"in": "."}, "in: . should be a folder"),
    ({"in": "/web"}, "in: /web should be a folder"),
    ({"in": 3}, "in: 3 should be a folder"),
    ({"guards": "shared/**"}, "guards should be a list"),
    ({"guards": []}, "guards names no file"),
    ({"guards": ["../shared/**"]}, "guards: ../shared/** should be a glob from"
     " the top of the place"),
    ({"guards": ["shared/!(old)/**"]}, "guards: shared/!(old)/** is not read"
     " here. write it with *, **, ?, [ab] and {a,b}"),
    ({"when": "big"}, "when: should be step (after each step that changes code,"
     " as when it is left out) or end (once, before the run ends), not big"),
    ({"when": True}, "when: should be step"),
    ({"label": "a" + NL + "b"}, "label should be one line of text"),
    ({"layer": "unit"}, "unknown key layer"),
])
def test_a_bad_new_key_is_refused_in_plain_words(more, wants):
    found = bad(entry("web-unit", "web", **more))
    assert len(found) == 1 and found[0].startswith("tests: web-unit: " + wants)


def test_each_bad_entry_is_named_and_one_with_no_name_by_its_place():
    assert bad(entry("web-unit", "web", when="big"),
               entry(None, "admin"), "vitest") == [
        "tests: web-unit: when: should be step (after each step that changes"
        " code, as when it is left out) or end (once, before the run ends), not"
        " big",
        "tests: suite 2: needs a name",
        "tests: suite 3 should be a mapping"]


def test_of_several_a_files_glob_that_is_not_read_is_refused():
    """which suite a file is of could not be told."""
    one = entry("web-unit", "web", files=["web/src/!(old)/*.test.ts"])
    assert bad(one) == []
    assert bad(one, entry("admin-unit", "admin")) == [
        "tests: web-unit: files: web/src/!(old)/*.test.ts is not read here, so"
        " which suite a test file is of could not be told. write it with *, **,"
        " ?, [ab] and {a,b}"]


def test_both_slashes_and_a_name_that_is_not_ascii_are_read():
    one, = suites.declared(held(entry(
        "unit", SHOP + "\\web\\", files=[SHOP + "\\web\\**\\*.test.ts"],
        guards=["shared\\" + SHOP + "\\**"],
        control=SHOP + "\\web\\old.test.ts")))
    assert one.folder == SHOP + "/web"
    assert one.files == [SHOP + "/web/**/*.test.ts"]
    assert one.guards == ["shared/" + SHOP + "/**"]
    assert one.control == SHOP + "/web/old.test.ts"


# --- which suites guard a file


@pytest.mark.parametrize("rel, wants", [
    ("web/src/util.ts", [("web-unit", "in: web"), ("all", "in: the top")]),
    ("shared/rates.json", [("web-unit", "guards: shared/**"),
                           ("all", "in: the top")]),
    (SHOP + "/a.cs", [("shop-unit", "in: " + SHOP), ("all", "in: the top")]),
    ("tests/shop/a.test.ts", [("shop-unit", "files: tests/shop/*.test.ts"),
                              ("all", "in: the top")]),
    # a folder beside it whose name starts the same is another folder
    ("website/a.ts", [("all", "in: the top")]),
])
def test_which_suites_guard_a_file_and_by_which_line(rel, wants):
    found = suites.declared(held(
        entry("web-unit", "web", guards=["shared/**"]),
        entry("shop-unit", SHOP, files=["tests/shop/*.test.ts"]),
        entry("all", None, files=["e2e/*.spec.ts"])))
    wants = [(name, [{"by": "declared", "via": via}]) for name, via in wants]
    assert [(s.name, why) for s, why in suites.guarding(found, rel)] == wants
    assert [(s.name, why) for s, why in suites.guarding(
        found, rel.replace("/", "\\"))] == wants


def test_another_source_only_adds_to_what_the_project_declares():
    found = suites.declared(held(entry("web-unit", "web"),
                                 entry("admin-unit", "admin")))
    sources = suites.SOURCES + (
        lambda suite, rel: [{"by": "changed together", "via": "admin/a.ts"}],)
    assert [(s.name, why) for s, why in suites.guarding(
        found, "web/a.ts", sources)] == [
        ("web-unit", [{"by": "declared", "via": "in: web"}]),
        ("admin-unit", [{"by": "changed together", "via": "admin/a.ts"}])]


# --- the gates on two suites


FLOW = {"name": "f", "steps": [
    {"role": "tester", "writes": "tests", "gates": [
        {"gate": "red-test", "red": True,
         "command": ["pytest", "-q", "{test}"]}]},
    {"role": "worker", "writes": "product", "gates": [
        {"gate": "command", "command": ["pytest", "-q"], "timeout": 300},
        {"gate": "red-first", "command": [
            "pytest", "-q", "{test}", "--junitxml={results}"],
         "results": "junit"}]}]}


class Shop(object):
    """a place with a suite in each of two folders, and the gates of a flow
    on them run by hand."""

    def __init__(self, tmp, monkeypatch, web="web", **admin):
        self.tmp, self.place, self.web = tmp, tmp / "my [shop] (all)", web
        self.starts = []
        for folder in (web, "admin"):
            put(self.place, folder + "/src/util.ts", "export const a = 1")
            put(self.place, folder + "/src/old.test.ts", "!pass")
        put(self.place, "shared/rates.json", "{}")
        git(self.place, "init", "-q")
        git(self.place, "add", ".")
        git(self.place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
            "-qm", "start")
        self.entries = [
            entry("web-unit", web, start=self.stub("web"),
                  control=web + "/src/old.test.ts"),
            entry("admin-unit", "admin", **dict({
                "start": self.stub("admin"),
                "control": "admin/src/old.test.ts"}, **admin))]
        self.begin()
        real = suitegates.captured

        def captured(argv, *args, **how):
            at = Path(how["cwd"]).resolve()
            self.starts.append((Path(argv[2]).stem, at.relative_to(
                self.place.resolve()).as_posix(), how["timeout"]))
            return real(argv, *args, **how)

        monkeypatch.setattr(suitegates, "captured", captured)

    def stub(self, name):
        return [sys.executable, STUB, str(self.tmp / (name + ".txt"))]

    def begin(self):
        self.fm = suites.apply(flowspec.FlowSpec(FLOW), held(*self.entries))
        self.start = snapshot.take(self.place)
        self.order = redorder.Order(self.start,
                                    cmd=redorder.test_command(self.fm))

    def gate(self, name, answer="done", **opts):
        gate, = [g for s in self.fm.steps for g in s["gates"]
                 if g["gate"] == name]
        return build(dict(gate, **opts), where=str(self.place),
                     start=self.start, order=self.order).run(answer)

    def proves(self, *files):
        r = self.gate("red-test", said(*files))
        assert r.ok, r.detail
        assert self.order.proven("tester.md", [r], said(*files))
        return r

    def ready(self, **how):
        return suitegates.ready(self.fm, lambda s, g: True, self.place, **how)


@pytest.fixture
def shop(tmp_path, monkeypatch):
    return Shop(tmp_path, monkeypatch)


@pytest.mark.parametrize("folder", ["web", "apps/web", SHOP])
def test_an_entry_starts_its_runner_in_its_own_folder(tmp_path, monkeypatch,
                                                      folder):
    """the stub names its files from the folder it runs in, and what is said
    of them names them from the top of the place."""
    shop = Shop(tmp_path, monkeypatch, web=folder)
    file = folder + "/src/a.test.ts"
    put(shop.place, file, "!load count")
    r = shop.proves(file)
    assert r.detail.startswith("red, " + file + " did not load: Error: Failed")
    assert set(shop.starts) == {("web", folder, 120)}
    put(shop.place, folder + "/src/util.ts", "export const count = 1")
    r = shop.gate("red-first")
    assert r.ok and r.detail == "1 test file red before the code and green" \
        " now: " + file
    put(shop.place, file, "!hookall")
    assert "a beforeAll or afterAll of the file threw" in shop.gate(
        "red-first").detail


def test_a_red_test_in_the_second_entry_is_run_by_the_second_entrys_command(
        shop):
    put(shop.place, ADMIN, "count")
    r = shop.proves(ADMIN)
    assert r.detail.startswith("red, admin/src/a.test.ts: 1 of 2 tests failed")
    assert shop.starts == [("admin", "admin", 120)]
    assert list(shop.order.proof["seen"]) == [ADMIN]
    line, = summary.gate_commands(shop.fm, "tester.md", said(ADMIN), [r])
    assert line.endswith("admin.txt run src/a.test.ts --allowOnly=false"
                         " --coverage.enabled=false (in admin)")


def test_a_red_in_each_entry_is_mended_by_the_code_of_each(shop):
    put(shop.place, WEB, "count")
    put(shop.place, ADMIN, "!load count")
    r = shop.proves(WEB)
    # the second is found by its suite's files:, though no line names it
    assert list(r.files) == [WEB, ADMIN]
    assert [s[0] for s in shop.starts] == ["web", "admin", "admin"]
    put(shop.place, "web/src/util.ts", "export const count = 1")
    r = shop.gate("red-first")
    assert not r.ok and "admin/src/a.test.ts does not pass" in r.detail
    put(shop.place, "admin/src/util.ts", "export const count = 1")
    r = shop.gate("red-first")
    assert r.ok and [t["test"] for t in r.tests if t["before"] == "red"] == [
        ADMIN, WEB]
    passes = [{"step": "worker.md", "gates": [
        {"gate": "red-first", "ok": True, "detail": r.detail, "tests": r.tests,
         "command": summary.gate_commands(shop.fm, "worker.md", "", [r])[1]}]}]
    lines = summary.by_hand(passes, shop.order.proof)
    assert lines[1].endswith("admin.txt run src/a.test.ts --allowOnly=false"
                             " --coverage.enabled=false (in admin)")
    assert lines[2].endswith("web.txt run src/a.test.ts --allowOnly=false"
                             " --coverage.enabled=false (in web)")


@pytest.mark.parametrize("helper, again", [
    ("web/src/__tests__/data.ts", True),
    ("admin/src/__tests__/data.ts", False),
    ("shared/__tests__/data.ts", True)])
def test_a_red_is_shown_again_for_a_helper_of_its_own_suite(shop, helper,
                                                            again):
    """a helper that only another suite guards is none of its own, and one
    that no suite guards may be."""
    put(shop.place, helper, "export const data = 1")
    put(shop.place, WEB, "count")
    shop.proves(WEB)
    put(shop.place, helper, "export const data = 2")
    put(shop.place, ADMIN, "count")
    del shop.starts[:]
    r = shop.gate("red-test", said(ADMIN))
    assert r.ok and [s[0] for s in shop.starts] == ["admin"] + ["web"] * again
    shop.order.proven("tester.md", [r], said(ADMIN))
    put(shop.place, "web/src/util.ts", "export const count = 1")
    put(shop.place, "admin/src/util.ts", "export const count = 1")
    assert "2 test files red before the code and green now" in shop.gate(
        "red-first").detail


def test_a_helper_of_another_suite_counts_where_the_test_names_it(shop):
    helper = "admin/src/__tests__/data.ts"
    put(shop.place, helper, "export const data = 1")
    put(shop.place, WEB, "'../../admin/src/__tests__/data'")
    shop.proves(WEB)
    put(shop.place, helper, "export const data = 2")
    put(shop.place, "web/src/util.ts",
        "export const count = '../../admin/src/__tests__/data'")
    r = shop.gate("red-first")
    assert helper + ", which it may use, has moved since it was red" \
        in r.detail, r.detail


def test_a_test_the_retro_adds_is_run_by_the_suite_it_is_of(shop):
    before = retrofence.keep(shop.place, start=shop.start)
    put(shop.place, ADMIN, "!pass")
    put(shop.place, WEB, "!fail")
    put(shop.place, "lib/a.test.ts", "!pass")
    out = retrofence.hold(before, tests=retro.test_gate(SimpleNamespace(
        start=shop.start, fm=shop.fm, order=shop.order), ""))
    held = dict((e["path"], (e["gate"], e["why"])) for e in out.entries)
    assert held[ADMIN] == ("kept", "")
    assert held[WEB][0] == held["lib/a.test.ts"][0] == "restored"
    assert "web/src/a.test.ts: 1 of 2 tests failed" in held[WEB][1]
    assert "is a test file of no suite" in held["lib/a.test.ts"][1]
    # the file of each, then the whole of the one a test is kept in
    assert sorted(s[0] for s in shop.starts) == ["admin", "admin", "web"]


def test_a_test_called_wrong_leaves_the_proof_of_its_suite_alone(shop):
    """once the code is there, what the other suite showed red still counts,
    and the one written again is said as never seen red."""
    put(shop.place, WEB, "count")
    put(shop.place, ADMIN, "count")
    shop.proves(WEB, ADMIN)
    put(shop.place, "web/src/util.ts", "export const count = 1")
    put(shop.place, "admin/src/util.ts", "export const count = 1")
    shop.order.called_wrong({redorder.norm(ADMIN)},
                            {ADMIN: 'spec TASK.md:1 "one"'})
    put(shop.place, ADMIN, "count again")
    r = shop.gate("red-test", "done" + NL + "TEST: " + ADMIN)
    assert not r.ok or "not shown red" in r.detail
    put(shop.place, "admin/src/util.ts", "export const count again = 1")
    r = shop.gate("red-first")
    assert r.ok and r.detail.startswith(
        "1 test file red before the code and green now: " + WEB), r.detail
    assert shop.order.unseen() == [
        ADMIN + " was rewritten after the code was there and never seen red:"
        ' spec TASK.md:1 "one"']


def test_a_test_file_no_entry_names_is_sent_back(shop):
    put(shop.place, "lib/a.test.ts", "count")
    r = shop.gate("red-test", said("lib/a.test.ts"))
    assert not r.ok and not r.broke and shop.starts == []
    assert r.detail == (
        "lib/a.test.ts is a test file of no suite: files: of web-unit"
        " (web/src/**/*.test.ts) and admin-unit (admin/src/**/*.test.ts) do"
        " not name it. put the test where one of them does")
    put(shop.place, WEB, "count")
    shop.proves(WEB)
    put(shop.place, "web/src/util.ts", "export const count = 1")
    assert shop.gate("red-first").would == [
        "to read: lib/a.test.ts was added and no suite of the project runs it,"
        " so nothing shows it passes"]


def test_the_command_gate_runs_every_entry_and_names_the_red_one(shop):
    r = shop.gate("command")
    assert r.ok and r.detail == (
        "web-unit: exit 0: 2 tests ran in 1 file, none failed; admin-unit:"
        " exit 0: 2 tests ran in 1 file, none failed")
    assert shop.starts == [("web", "web", 300), ("admin", "admin", 300)]
    put(shop.place, "admin/src/b.test.ts", "count")
    r = shop.gate("command")
    assert not r.ok and r.detail.startswith(
        "one of this run's own tests: admin/src/b.test.ts: 1 of 2 tests")
    put(shop.place, "admin/src/b.test.ts", "!pass")
    put(shop.place, "admin/src/old.test.ts", "!fail")
    shop.begin()
    r = shop.gate("command")
    assert not r.ok and r.detail.startswith(
        "admin-unit: exit 1: 1 of 4 tests failed. admin/src/old.test.ts: sums")


def test_an_entry_with_no_test_file_yet_fails_nothing_and_is_said(shop):
    (shop.place / "admin/src/old.test.ts").unlink()
    shop.begin()
    r = shop.gate("command")
    assert r.ok and r.detail.endswith(
        "; admin-unit: no test file of it is there, so it was not started")
    assert [s[0] for s in shop.starts] == ["web"]
    (shop.place / "web/src/old.test.ts").unlink()
    # one that was there as the run started is asked after
    assert not shop.gate("command").ok
    shop.begin()
    r = shop.gate("command")
    assert r.ok and r.skipped and r.detail.startswith("nothing was run: ") \
        and r.detail.count("no test file of it is there") == 2


def test_each_entry_has_its_own_times(tmp_path, monkeypatch):
    shop = Shop(tmp_path, monkeypatch, timeout=50, suite_timeout=1)
    put(shop.place, ADMIN, "!hang")
    shop.begin()
    r = shop.gate("command")
    assert r.broke and r.detail.startswith(
        "the whole suite admin-unit timed out after 1s")
    assert r.detail.endswith("or raise suite_timeout: of admin-unit in the"
                             " project file")
    put(shop.place, ADMIN, "count")
    shop.gate("red-test", said(ADMIN))
    assert shop.starts == [("web", "web", 300), ("admin", "admin", 1),
                           ("admin", "admin", 50)]


def test_the_other_readers_of_one_test_run_it_by_its_entry(shop):
    put(shop.place, ADMIN, "count")
    cmd = redorder.test_command(shop.fm)
    assert RedFirstGate(command=cmd).one(cmd, ADMIN, shop.place)[0] == "red"
    proof, why = redorder.carry_commit(snapshot.take(shop.place), "HEAD", cmd)
    assert list(proof["tests"]) == [ADMIN], why
    assert {s[0] for s in shop.starts} == {"admin"}
    put(shop.place, "lib/a.test.ts", "count")
    proof, why = redorder.carry_commit(snapshot.take(shop.place), "HEAD", cmd)
    assert proof is None and "lib/a.test.ts is a test file of no suite" in why


# --- as a run starts


def test_each_control_then_each_suite_is_run_before_any_step(shop, capsys):
    put(shop.place, "admin/src/b.test.ts", "!skip")
    began = shop.ready()
    assert [s[:2] for s in shop.starts] == [("web", "web"), (
        "admin", "admin")] * 2
    assert (began.idle, began.skipped) == (("admin/src/b.test.ts",), 1)
    out = capsys.readouterr().out
    line = out.splitlines()[0]
    assert line.count("` (in web)") == line.count("` (in admin)") == 2
    assert "web.txt run src/old.test.ts --allowOnly=false" in line
    assert "the whole suite web-unit is green as the run starts: exit 0: 2" \
        in out and "the whole suite admin-unit is green as the" in out


def test_a_red_in_one_entry_refuses_the_run_and_names_it(shop):
    put(shop.place, "admin/src/b.test.ts", "!fail")
    with pytest.raises(ValueError) as e:
        shop.ready()
    assert "nothing is spent: the whole suite admin-unit is not green as it" \
        " is: exit 1: 1 of 4 tests failed" in str(e.value)
    assert " pass in " + str(shop.place / "admin") + ", or take out" \
        in str(e.value)


def test_a_folder_that_is_not_there_is_refused(shop):
    shop.entries[1]["in"] = "admn"
    shop.begin()
    for resuming in (False, True):
        with pytest.raises(ValueError) as e:
            shop.ready(resuming=resuming)
        assert str(e.value) == (
            "refused before any step, nothing is spent: tests: admin-unit: in:"
            " admn is no folder of the place. write its path from the top of"
            " the place")
    assert shop.starts == []


@pytest.mark.skipif(os.name != "nt", reason="two names there are two folders")
def test_a_folder_in_another_case_is_refused_with_its_name(shop):
    shop.entries[1]["in"] = "Admin"
    shop.begin()
    with pytest.raises(ValueError, match="in: Admin is admin in the place."
                                         " write it so"):
        shop.ready()


def test_a_guards_glob_that_matches_no_file_is_refused(shop):
    shop.entries[1]["guards"] = ["shared\\*.json", "contracts/**"]
    shop.begin()
    with pytest.raises(ValueError) as e:
        shop.ready()
    assert str(e.value) == (
        "refused before any step, nothing is spent: tests: admin-unit: guards:"
        " contracts/** matches no file of the place. write a glob from the top"
        " of the place that does, or take it out")
    assert shop.starts == []
    # a step may have taken the file away, and that ends no run
    shop.ready(resuming=True)
    put(shop.place, "contracts/" + SHOP + ".json", "{}")
    shop.ready()


def test_a_file_there_that_two_entries_name_is_refused_as_the_run_starts(shop):
    """globs that overlap only on a name no reading of the globs guesses."""
    shop.entries[0]["files"] = ["web/src/**/*.test.ts", "**/b*.test.ts"]
    shop.begin()
    put(shop.place, "admin/src/basket.test.ts", "!pass")
    with pytest.raises(ValueError) as e:
        shop.ready()
    assert str(e.value) == (
        "refused before any step, nothing is spent: tests: web-unit and"
        " admin-unit both name admin/src/basket.test.ts under files:, and a"
        " test file is of one suite. narrow the files: of one of them")
    # one a step wrote is the step's to put elsewhere
    r = shop.gate("red-test", said("admin/src/basket.test.ts"))
    assert not r.ok and not r.broke and r.detail == (
        "admin/src/basket.test.ts is named by files: of both web-unit and"
        " admin-unit, and a test file is of one suite. put the test where one"
        " of them alone names it")


# --- what is said of them


def test_the_head_and_every_step_name_each_suite():
    found = suites.declared(held(
        entry("web-unit", "web", label="unit", control="web/src/a.test.ts"),
        entry("admin-unit", "admin")))
    assert suites.said(found) == "tests: web-unit (unit) on vitest in web;" \
        " admin-unit on vitest in admin."
    assert suites.line(found[1], "not run: nothing relates it to this change"
                       ) == "admin-unit on vitest in admin, not run: nothing" \
        " relates it to this change"
    told = suites.told(found)
    assert told.startswith(
        NL * 2 + "THIS PROJECT'S TESTS: 2 suites, and a test file is of the"
        " one whose files it matches." + NL
        + "- web-unit (unit), on vitest: a test file matches"
        " web/src/**/*.test.ts. one file runs in the folder web with `node"
        " node_modules/vitest/vitest.mjs run <file>`. a file that imports a"
        " module not written yet does not load, and here that is red when")
    assert "- admin-unit, on vitest: a test file matches admin/src/" in told
    assert told.count("is no proof of anything: import the module") == 1
    assert "on the TEST line name the file alone, by its path from the top of" \
        " the project" in told
    assert told.count("do not test new behaviour by a snapshot") == 1


def test_a_yes_to_a_project_file_is_asked_over_every_command_it_names():
    found = projectfile.listed(held(entry("web-unit", "web"),
                                    entry("admin-unit", "admin")))
    assert found[0] == "it names 4 commands the run can start as you:"
    assert found[3].startswith("- tests admin-unit (one file, in admin): node")


def test_every_interpreter_an_entry_starts_is_looked_for(shop):
    shop.entries[1]["start"] = ["python", "tools/run.py"]
    shop.begin()
    assert "python" in dict(doctor.pythons_of(shop.fm))


def test_the_setup_check_looks_in_each_entrys_own_folder(shop):
    """`start:` is read from the folder, so a runner that is there only from
    the top is not there."""
    put(shop.place, "admin/tools/run.py", "import runpy" + NL
        + "runpy.run_path(" + repr(STUB) + ", run_name='__main__')")
    start = [sys.executable, "tools/run.py", str(shop.tmp / "admin.txt")]
    shop.entries[1]["start"] = start
    _, web, admin = doctor.suite_lines(held(*shop.entries), shop.place)
    assert (web.level, admin.level) == ("ok", "ok"), admin.detail
    assert "the control test admin/src/old.test.ts is green" in admin.detail
    assert admin.detail.endswith(" (in admin)")
    put(shop.place, "admin/src/old.test.ts", "!fail")
    admin = doctor.suite_lines(held(*shop.entries), shop.place)[2]
    assert admin.level == "FAIL" and "` pass in " + str(
        shop.place / "admin") in admin.detail
    shop.entries[1]["in"] = "web"
    admin = doctor.suite_lines(held(*shop.entries), shop.place)[2]
    assert admin.level == "FAIL" and admin.detail.startswith(
        "tools/run.py is not in " + str(shop.place / "web"))


def test_the_docs_block_of_three_suites_is_one_a_place_bears_out(tmp_path):
    docs = read(Path(__file__).resolve().parents[1] / "docs/orchestrate.md")
    at = docs.index("    project:" + NL + "      name: shop" + NL)
    block = docs[at:docs.index(NL * 2, at)]
    for file in ("web/src/util/format.test.ts", "api/src/Total.cs",
                 "api/tests/Shop.UnitTests/TotalTests.cs",
                 "e2e/tests/order.spec.ts"):
        put(tmp_path, file, "x")
    found = suites.declared(project.Held("shop.yml", block))
    assert [s.name for s in found] == ["web-unit", "api-unit", "e2e"]
    assert suitegates.unplaced(found, tmp_path) == ""
    assert suites.unnamed(found, snapshot.take(tmp_path)) == ""


def test_the_setup_check_says_what_would_refuse_the_run(shop):
    shop.entries[1]["in"] = "admn"
    line, = doctor.suite_lines(held(*shop.entries), shop.place)
    assert (line.level, line.what) == ("FAIL", "project")
    assert "admin-unit: in: admn is no folder of the place" in line.detail
    assert shop.starts == []


@pytest.mark.parametrize("only", [False, True])
@pytest.mark.parametrize("folder", ["admin", None])
def test_the_setup_check_says_a_glob_that_names_no_file(shop, only, folder):
    """in the words the start of a run has for it."""
    shop.entries[1].update({"files": ["src/**/*.test.ts"], "in": folder})
    found = [shop.entries[1]] if only else shop.entries
    lines = doctor.suite_lines(held(*found), shop.place)
    admin = [l for l in lines if l.what == "suite admin-unit"]
    assert [l.level for l in admin] == ["ok", "warn"], admin
    assert admin[1].detail == "no test file of the place is named by files:" \
        " src/**/*.test.ts" + (". a glob is from the top of the place, not from"
                               " in:" if folder else "")
    assert len(lines) == len(found) + 2


def test_the_acceptance_checks_name_each_runner_once():
    class Place(object):
        suites = suites.declared(held(entry("web-unit", "web"),
                                      entry("admin-unit", "admin")))

    assert acceptance.unready(Place(), None).endswith("tests run on vitest")


def test_a_setup_a_config_of_an_entrys_folder_names_is_the_runners(shop):
    put(shop.place, "admin/vitest.config.ts", "setupFiles: ['./init/dom.ts']")
    found = suites.declared(held(*shop.entries))
    assert suites.configs(found, shop.place)("admin/init/dom.ts")


def test_a_run_over_two_suites_ends_done(web, capsys):
    for folder in ("web", "admin"):
        put(web.place, folder + "/src/util.ts", "export const other = 1")
        put(web.place, folder + "/src/old.test.ts", "!pass")
    (web.tmp / "web.yml").write_text(json.dumps({
        "project": {"name": "shop"}, "tests": [
            entry(f + "-unit", f, control=f + "/src/old.test.ts", start=[
                sys.executable, STUB, str(web.tmp / (f + ".txt"))])
            for f in ("web", "admin")]}), encoding="utf-8")
    text = CODE[1]
    code, _ = web.run("build-feature", {
        "planner.md": [PLAN], "tester.md": [said(WEB, ADMIN)],
        "worker.md": [WORKER], "reviewer.md": [OK],
        "reviewer-runs.md": [OK]},
        {"tester.md": [[(WEB, "count"), (ADMIN, "count")]],
         "worker.md": [[("web/src/util.ts", text)],
                       [("admin/src/util.ts", text)]]})
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_OK, page
    assert "tests: web-unit on vitest in web; admin-unit on vitest in admin." \
        in page.split("## ")[0]
    gates = read(web.folder() / "gates.md")
    assert "FAIL command - one of this run's own tests: " + ADMIN \
        + ": 1 of 2 tests failed" in gates
    assert "PASS command - this run's own tests are green: " + WEB + ", " \
        + ADMIN + "; web-unit: exit 0: 4 tests ran in 2 files, none" \
        " failed; admin-unit: exit 0: 4 tests ran" in gates
    assert "2 test files red before the code and green now" in gates
    assert " (in admin)" in page.split("## see the fix by hand")[1]
