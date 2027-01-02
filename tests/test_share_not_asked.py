"""a path on a share is judged on its words: windows asks the host for it as
soon as anything resolves it, so one a step's answer, a task, a transcript or a
file of the project names, on a share the place is not on, is answered as any
path outside the place is, with no call that names the host."""
import builtins
import glob
import io
import json
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import factsguard, suitegates, suites
from agentweft.guardrails.gates import redfirst_gate
from agentweft.guardrails.gates.redtest_gate import RedTestGate
from agentweft.orchestrate import facts
from agentweft.runner import (asking, brief, commits, doctor, engine, handoff,
                              leftred, owntests, state, summary, testmap,
                              tickets, wrongtest)
from agentweft.runner.run import Run

from test_docs_handed import a_place
from test_facts_attached import a_run
from test_facts_attached import asked as prompts_of
from test_stops import answer

NL = chr(10)
SHARES = ["//badhost/s/test_a.py", "\\\\badhost\\s\\test_a.py",
          "//?/UNC/badhost/s/test_a.py",
          "//badhost/s/caf" + chr(0xE9) + "/test_a.py"]
ON_WINDOWS = pytest.mark.skipif(os.name != "nt", reason="a share is a windows"
                                " path")


@pytest.fixture
def asked(monkeypatch):
    """-> each path naming the host an os call was handed, none let out."""
    seen = []

    def names(p):
        said = os.fspath(p) if isinstance(p, (str, bytes, os.PathLike)) else ""
        said = said.decode("utf-8") if isinstance(said, bytes) else said
        return "badhost" in said or "host.invalid" in said.lower()

    def watch(owner, name, answer):
        real = getattr(owner, name)

        def call(p, *a, **k):
            if not names(p):
                return real(p, *a, **k)
            seen.append(name + " " + str(p))
            return answer(p)
        monkeypatch.setattr(owner, name, call)

    def missing(p):
        raise FileNotFoundError(str(p))

    watch(os.path, "realpath", lambda p: os.path.abspath(os.fspath(p)))
    for name in ("isfile", "isdir", "exists", "lexists"):
        watch(os.path, name, lambda p: False)
    for owner, name in ((os, "stat"), (os, "lstat"), (os, "open"),
                        (os, "scandir"), (io, "open"), (builtins, "open")):
        watch(owner, name, missing)
    watch(glob, "glob", lambda p: [])
    return seen


@ON_WINDOWS
@pytest.mark.parametrize("share", SHARES)
@pytest.mark.parametrize("red", [True, False])
def test_a_test_line_on_a_share_is_outside_the_place_and_asks_no_host(
        tmp_path, asked, share, red):
    gate = RedTestGate(command=["python", "{test}"], red=red)
    gate.where = str(tmp_path)
    r = gate.run(("FAILS: x" + NL if red else "") + "TEST: " + share + NL)
    assert not r.ok
    assert r.detail == share + " is outside " + str(tmp_path)
    assert asked == []


@ON_WINDOWS
@pytest.mark.parametrize("share", SHARES)
def test_a_share_named_whole_is_never_narrowed_by_asking_its_host(
        tmp_path, asked, share):
    class Start(object):
        hashed, root = True, tmp_path

    gate = RedTestGate(command=["python", "{test}"])
    gate.start = Start()
    assert gate.added_in(share, tmp_path) == share
    assert asked == []


@ON_WINDOWS
@pytest.mark.parametrize("share", SHARES[:2])
def test_a_cite_on_a_share_is_not_read_and_asks_no_host(tmp_path, asked,
                                                       share):
    block = handoff.parse(NL.join([
        "done", "", "HANDOFF", "DID:", "- fixed it, " + share + ":3",
        "END HANDOFF", ""]))
    assert handoff.cites(block)
    assert summary.past_end(block, str(tmp_path)) == []
    assert asked == []


def test_a_cite_in_the_long_share_form_is_cut_before_it_names_a_share():
    block = handoff.parse(NL.join([
        "done", "", "HANDOFF", "DID:", "- fixed it, " + SHARES[2] + ":3",
        "END HANDOFF", ""]))
    assert [path for path, _, _ in handoff.cites(block)] == [
        "/UNC/badhost/s/test_a.py"]


def test_a_path_outside_the_place_and_one_in_it_read_as_before(tmp_path):
    (tmp_path / "a.py").write_text("x = 1" + NL, encoding="utf-8")
    gate = RedTestGate(command=["python", "{test}"])
    gate.where = str(tmp_path)
    out = gate.run("FAILS: x" + NL + "TEST: ../b.py" + NL)
    assert out.detail == "../b.py is outside " + str(tmp_path)
    block = handoff.parse(NL.join([
        "done", "", "HANDOFF", "DID:", "- fixed it, a.py:3", "- see ../b.py:3",
        "END HANDOFF", ""]))
    assert [f["cite"] for f in summary.past_end(block, str(tmp_path))] == [
        "a.py:3"]


ROOTS = ["//host.invalid/s", "\\\\host.invalid\\s", "//?/UNC/host.invalid/s",
         "//HOST.invalid/s"]
on_a_share = pytest.mark.parametrize("root", ROOTS)


def backed(cited, workdir):
    block = handoff.parse(NL.join([
        "done", "", "HANDOFF", "VERIFIED:", "- it holds", "  cmd: " + cited,
        "  saw: 5 passed", "END HANDOFF", ""]))
    [item] = handoff.back(block, [("python -m pytest -q", "5 passed in 0.1s")],
                          workdir)["verified"]
    return item["backed"]


@ON_WINDOWS
@on_a_share
def test_a_cited_cd_to_a_share_is_not_the_place_and_asks_no_host(
        tmp_path, asked, root):
    assert backed("cd " + root + " && python -m pytest -q",
                  tmp_path) == "unbacked"
    assert asked == []


@ON_WINDOWS
@pytest.mark.parametrize("place", ["//host.invalid/s/repo", None])
def test_a_cited_cd_to_a_place_that_is_on_the_share_is_backed(
        tmp_path, monkeypatch, asked, place):
    share = "//host.invalid/s/repo"
    if place is None:
        place, real = str(tmp_path), os.path.realpath
        monkeypatch.setattr(os.path, "realpath", lambda p, **how: real(
            share if str(p) == str(tmp_path) else p, **how))
    assert backed("cd //HOST.invalid/s/repo && python -m pytest -q",
                  place) == "backed"


def modules(place, *paths):
    place.mkdir(exist_ok=True)
    (place / ".gitmodules").write_text("".join(
        '[submodule "x"]' + NL + "\tpath = " + p + NL for p in paths),
        encoding="utf-8")


def a_repo(where, ref="refs/heads/main"):
    (where / ".git").mkdir(parents=True)
    (where / ".git" / "HEAD").write_text("ref: " + ref + NL, encoding="utf-8")
    return where


@ON_WINDOWS
@on_a_share
def test_a_submodule_named_on_a_share_is_none_and_asks_no_host(
        tmp_path, asked, root):
    modules(tmp_path, root + "/x", "a/b/c/x")
    kept = a_repo(tmp_path / "a" / "b" / "c" / "x")
    assert commits.repos_in(tmp_path) == [kept]
    assert asked == []


def test_a_submodule_named_by_the_path_of_a_repo_elsewhere_is_left_out(
        tmp_path):
    there = a_repo(tmp_path / "elsewhere")
    place = tmp_path / "place"
    modules(place, there.as_posix(), there.as_posix()[2:])
    held = commits.Unmoved(place)
    assert held.inside == []


def test_a_submodule_of_a_place_named_by_its_whole_path_is_still_read(
        tmp_path):
    inside = a_repo(tmp_path / "a" / "b" / "c" / "x")
    modules(tmp_path, inside.as_posix())
    assert commits.repos_in(tmp_path) == [inside]


@ON_WINDOWS
@on_a_share
def test_a_repo_whose_git_file_or_head_names_a_share_asks_no_host(
        tmp_path, asked, root):
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / ".git").write_text("gitdir: " + root + "/web" + NL,
                                           encoding="utf-8")
    api = a_repo(tmp_path / "api", root + "/main")
    assert commits.repos_in(tmp_path) == [api]
    assert commits.glance(api) == ("ref: " + root + "/main", None, None)
    assert asked == []


@ON_WINDOWS
@on_a_share
def test_a_repo_whose_git_folder_is_on_a_share_is_said_once_not_to_be_watched(
        tmp_path, asked, capsys, root):
    modules(tmp_path, "web", "a/b/c/x")
    for name in ("web", "a/b/c/x"):
        (tmp_path / name).mkdir(parents=True)
        (tmp_path / name / ".git").write_text("gitdir: " + root + "/web" + NL,
                                              encoding="utf-8")
    a_repo(tmp_path / "api")
    held = commits.Unmoved(tmp_path)
    assert [r.name for r in held.inside] == ["api"]
    [line] = [l for l in capsys.readouterr().err.splitlines()
              if "network share" in l]
    assert line == "commits: not watched, since the git folder of each is on" \
        " a network share: " + str(tmp_path / "web") + ", " \
        + str(tmp_path / "a" / "b" / "c" / "x") + ". a commit in one is not seen"
    assert held.said("worker.md") == "" and capsys.readouterr().err == ""
    assert asked == []


def test_a_place_with_no_repo_on_a_share_says_nothing_of_one(tmp_path, capsys):
    a_repo(tmp_path / "api")
    commits.repos_in(tmp_path)
    assert capsys.readouterr().err == ""


@ON_WINDOWS
@on_a_share
def test_a_transcript_s_read_or_search_on_a_share_asks_no_host(
        tmp_path, asked, root):
    said = root.replace("\\", "/") + "/a.py"
    assert handoff._relative(root + "/a.py", str(tmp_path)) == said
    # the long form's `?` reads as a glob, which is no one file
    assert handoff._a_file(said, False, str(tmp_path)) is ("?" not in said)
    assert asked == []


@ON_WINDOWS
@on_a_share
def test_a_cite_or_a_test_s_name_on_a_share_asks_no_host(tmp_path, asked,
                                                        root):
    start = SimpleNamespace(place=tmp_path, root=tmp_path, hashed=True,
                            specs={"a.md": ""}, tests={"test_a.py": ""})
    assert asking.in_specs(root + "/a.md", start) is False
    assert wrongtest.born(start, root + "/test_a.py::test_x") is False
    assert tickets.line_at(tmp_path, root + "/a.md:3") == ""
    said = root.replace("\\", "/").replace("//?/UNC", "/")
    assert leftred.named_in(start, "red: " + said + "/test_a.py::test_x") == []
    assert asked == []


@ON_WINDOWS
@on_a_share
def test_a_frame_a_test_printed_on_a_share_asks_no_host(tmp_path, asked, root):
    printed = "".join('File "' + f + '", line 1, in f' + NL for f in (
        str(tmp_path / "a.py"), root + "/b.py"))
    assert redfirst_gate.raised_at(printed, tmp_path) == ("a.py", 1)
    assert asked == []


@ON_WINDOWS
@pytest.mark.parametrize("task", [
    "see https://host.invalid/docs/a.js", "fix //host.invalid/s/a.py",
    "fix ..///host.invalid/s/a.py", "fix \\\\host.invalid\\s\\a.py"])
def test_a_url_or_a_share_in_a_task_names_no_file_and_asks_no_host(
        tmp_path, asked, task):
    (tmp_path / "b.py").write_text("x = 1" + NL, encoding="utf-8")
    assert testmap.named(tmp_path, [task + " and b.py"]) == ["b.py"]
    assert asked == []


def docs_for(place, task="", **lines):
    (place / "b.py").write_text("x = 1" + NL, encoding="utf-8")
    (place / "README.md").write_text("b.py holds x." + NL, encoding="utf-8")
    notes = brief.Brief(place, ["planner.md", "worker.md"])
    notes.add("planner.md", None, "planner", dict(lines, state="present"))
    run = SimpleNamespace(
        task_text=task, workdir=str(place), brief=notes,
        facts=SimpleNamespace(off=False, root=place, own=None),
        read_first=lambda step: ("", []))
    for name in ("files_named", "files_handed"):
        setattr(run, name, getattr(Run, name).__get__(run))
    return Run.docs_handed(run, "worker.md")[1]


@ON_WINDOWS
@pytest.mark.parametrize("named", [
    "https://host.invalid/docs/setup.html", "//host.invalid/s/a.py",
    "\\\\host.invalid\\s\\a.py"])
@pytest.mark.parametrize("line", ["task", "must_not_miss", "did", "read"])
def test_a_link_or_a_share_a_step_is_handed_is_no_file_and_asks_no_host(
        tmp_path, asked, named, line):
    said = "b.py, as " + named + " says"
    assert docs_for(tmp_path, **{
        line: said if line == "task" else [said]}) == ["README.md"]
    assert asked == []


@ON_WINDOWS
def test_a_run_whose_task_holds_a_link_asks_its_host_nothing(
        tmp_path, monkeypatch, fake_cli, asked):
    a_place(tmp_path)
    fake = a_run(tmp_path, monkeypatch, fake_cli, ["planner"],
                 answer("done" + NL), task="make pkg/parse.py do as"
                 " https://host.invalid/docs/setup.html says")
    assert engine.main() == 0
    assert "docs/arch.md:3: pkg/parse.py splits" in prompts_of(fake)[0]
    assert asked == []


@ON_WINDOWS
@on_a_share
def test_a_nice_to_do_whose_claim_names_a_share_asks_no_host(tmp_path, asked,
                                                            root):
    (tmp_path / "b.py").write_text("x = 1" + NL, encoding="utf-8")
    for named in (root + "/docs", root + "/docs/b.py", root):
        factsguard.tidy_refusal(tmp_path, factsguard.Proposal({
            "scope": ["b.py"], "kind": facts.NICE, "why": "it is unclear",
            "claim": "say it as " + named + " has it"}))
    assert asked == []


def a_suite(start):
    return suites.Suite({"name": "unit", "runner": "vitest", "files": ["*"],
                         "start": start, "control": "a.test.ts"})


@ON_WINDOWS
@on_a_share
def test_doctor_only_asked_to_look_asks_no_host_a_suite_starts_from(
        tmp_path, asked, root):
    for start in ([root + "/node.exe", "x.mjs"],
                  [sys.executable, root + "/x.mjs"]):
        line = doctor.suite_line(a_suite(start), tmp_path, False)
        assert (line.level, line.detail) == (doctor.WARN, (
            start[0] if root in start[0] else start[1])
            + " is on a network share: a run starts it, doctor does not look"
            " for it")
    assert asked == []


@ON_WINDOWS
@on_a_share
@pytest.mark.parametrize("folder, there", [
    ("web", [("ok", "project"), ("warn", "suite unit"),
             ("warn", "suite unit")]),
    ("wb", [("FAIL", "project"), ("warn", "suite unit")])])
def test_doctor_judges_the_share_before_it_looks_for_the_folder_or_the_globs(
        tmp_path, monkeypatch, asked, root, folder, there):
    a_project(tmp_path, monkeypatch, [root + "/node.exe", "x.mjs"], folder)
    lines = doctor.suite_lines(None, None)
    assert [(l.level, l.what) for l in lines] == there
    assert lines[1].detail == root + "/node.exe is on a network share: a run" \
        " starts it, doctor does not look for it"
    assert "no test file of the place is named by files: web/*.test.ts" \
        in lines[-1].detail or folder == "wb"
    assert asked == []


@ON_WINDOWS
@on_a_share
def test_doctor_only_asked_to_look_starts_no_python_a_suite_has_on_a_share(
        tmp_path, monkeypatch, asked, root):
    a_project(tmp_path, monkeypatch, [root + "/python.exe", "-m", "pytest"])
    monkeypatch.setattr(doctor, "pytest_version", lambda exe, *a: pytest.fail(
        "started " + exe))
    lines, _ = doctor.checked(["agentweft", "doctor"])
    assert [l.what for l in lines if root in l.detail] == ["suite unit"]
    assert asked == []


@ON_WINDOWS
@on_a_share
@pytest.mark.parametrize("words", [
    ["/run.exe"], ["/python.exe", "-m", "pytest"]])
def test_doctor_only_asked_to_look_asks_no_host_the_program_of_a_command_is_on(
        tmp_path, monkeypatch, asked, root, words):
    program = root + words[0]
    a_project(tmp_path, monkeypatch, [program, *words[1:]], key="run")
    monkeypatch.setattr(doctor, "pytest_version", lambda exe, *a: pytest.fail(
        "started " + exe))
    lines, _ = doctor.checked(["agentweft", "doctor"])
    assert [(l.what, l.detail) for l in lines if root in l.detail] == [
        ("suite unit", program + " is on a network share: a run starts it,"
         " doctor does not look for it")]
    assert asked == []


@ON_WINDOWS
@on_a_share
def test_a_file_the_results_name_on_a_share_is_none_of_the_runs_own_tests(
        tmp_path, asked, root):
    (tmp_path / "a.test.ts").write_text("", encoding="utf-8")
    suite = a_suite(["node", "x.mjs"])
    suite.ledger = SimpleNamespace(lines=[{
        "moment": "step", "failed": [root + "/a.test.ts", "a.test.ts"]}])
    start = SimpleNamespace(place=tmp_path, test_changes=lambda: [])
    assert [t["file"] for t in suitegates.own_tests(
        suite.command(True), start, SimpleNamespace(proof=None))] == [
        "a.test.ts"]
    assert asked == []


@ON_WINDOWS
@on_a_share
def test_a_kept_test_on_a_share_is_gone_and_is_not_started(
        tmp_path, monkeypatch, capsys, asked, root):
    kept = tmp_path / "runs" / "r1"
    kept.mkdir(parents=True)
    (kept / "workdir").write_text(str(tmp_path), encoding="utf-8")
    (kept / "own-tests.json").write_text(json.dumps([
        {"suite": "unit", "file": root + "/a.test.ts"}]), encoding="utf-8")
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(suites, "declared", lambda held: [a_suite(["node"])])
    monkeypatch.setattr(suitegates, "one", lambda *a, **k: pytest.fail(
        "started"))
    monkeypatch.setattr(sys, "argv", ["agentweft", "tests", "r1", "--own"])
    assert owntests.cmd() == 1
    assert capsys.readouterr().out == "gone   " + root + "/a.test.ts" + NL
    assert asked == []


def a_project(place, monkeypatch, start, folder="web", key="start"):
    """the place doctor is started in, which declares a suite in `folder`."""
    (place / "web").mkdir()
    (place / "orchestrate").mkdir()
    (place / "orchestrate" / "project.yml").write_text(json.dumps({
        "project": {"name": "shop"}, "tests": [{
            "name": "unit", "in": folder, "files": ["web/*.test.ts"],
            key: start, **({"runner": "vitest"} if key == "start" else {})}]}),
        encoding="utf-8")
    monkeypatch.chdir(place)
