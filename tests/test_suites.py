"""`tests:` in a project file: the project says which runner its tests are on.

the gates of a flow written for pytest then start that runner, through a
command that carries its suite; every step is told which runner it is; and
with no `tests:` block nothing of a flow, a prompt or a command changes.
"""
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.flow import spec as flowspec
from agentweft.guardrails import promises, redorder, starttests, suites
from agentweft.orchestrate import project
from agentweft.runner import (acceptance, doctor, engine, once, prompts,
                              report, resume, state, stops)
from agentweft.runner.config import config

from test_commit_modes import git, read

NL = chr(10)
SHIPPED = sorted(p.parent.name for p in Path("flows").glob("*/flow.yaml"))
ONE = {"name": "unit", "runner": "vitest",
       "files": ["src/**/*.test.ts", "src/**/*.test.tsx"],
       "start": ["node", "node_modules/vitest/vitest.mjs"]}


def raw(**more):
    return {"project": {"name": "web"}, "tests": [dict(ONE, **more)]}


def held(**more):
    return project.Held("web.yml", json.dumps(raw(**more)))


def commands(fm):
    return [(g["gate"], g["command"]) for s in fm.steps
            for g in s.get("gates") or [] if g.get("command")]


@pytest.fixture(autouse=True)
def shipped(monkeypatch):
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(Path("flows").resolve())])


def test_a_flow_on_a_declared_suite_starts_that_runner():
    fm = suites.apply(config("fix-with-test"), held())
    cmd = redorder.test_command(fm)
    assert cmd == ["node", "node_modules/vitest/vitest.mjs", "run", "{test}",
                   "--allowOnly=false", "--coverage.enabled=false"]
    assert cmd.suite.name == "unit"
    assert isinstance(cmd, list)


def test_every_pytest_gate_of_a_flow_moves_and_carries_its_suite():
    was = commands(config("build-feature"))
    now = commands(suites.apply(config("build-feature"), held()))
    assert [g for g, _ in now] == [g for g, _ in was]
    assert all(c.suite.runner == "vitest" for _, c in now)
    assert not any("pytest" in w for _, c in now for w in c)
    assert dict(now)["command"] == ["node", "node_modules/vitest/vitest.mjs",
                                    "run", "--allowOnly=false",
                                    "--coverage.enabled=false"]


def test_the_results_words_go_where_the_flow_named_a_results_file():
    """only a gate that asks for one fills `{results}` in: anywhere else a
    file of that name would be written in the place."""
    now = dict(commands(suites.apply(config("build-feature"), held())))
    assert now["red-first"] == [
        "node", "node_modules/vitest/vitest.mjs", "run", "{test}",
        "--reporter=junit", "--outputFile={results}", "--allowOnly=false",
        "--coverage.enabled=false"]
    assert not any("{results}" in w for w in now["red-test"] + now["command"])


def test_the_projects_own_words_and_times_reach_the_gates():
    fm = suites.apply(config("build-feature"), held(
        args=["--pool=forks"], suite_args=["--bail=0"], timeout=90,
        suite_timeout=900))
    by = {g["gate"]: g for s in fm.steps for g in s.get("gates") or []}
    assert by["red-test"]["command"][-1] == "--pool=forks"
    assert by["command"]["command"][-2:] == ["--pool=forks", "--bail=0"]
    assert (by["red-test"]["timeout"], by["red-first"]["timeout"],
            by["command"]["timeout"]) == (90, 90, 900)


def test_with_no_times_the_flows_own_stand():
    by = {g["gate"]: g for s in suites.apply(config("build-feature"),
                                             held()).steps
          for g in s.get("gates") or []}
    assert by["command"]["timeout"] == 300
    assert "timeout" not in by["red-test"]


@pytest.mark.parametrize("flow", SHIPPED)
@pytest.mark.parametrize("text", [None, "project: {name: web}",
                                  "project: {name: web}\ncommits: never"])
def test_a_flow_with_no_declared_suite_is_not_touched(flow, text):
    fm = config(flow)
    was = copy.deepcopy(fm.raw)
    assert suites.apply(fm, project.Held("p", text)) is fm
    assert fm.raw == was
    assert suites.apply(fm, None) is fm


def test_the_flow_handed_in_is_left_as_it_was():
    fm = config("build-feature")
    was = copy.deepcopy(fm.raw)
    now = suites.apply(fm, held())
    assert fm.raw == was and now.raw != was
    assert now.off == fm.off and now.name == fm.name
    again = suites.apply(now, held())
    assert again.raw == now.raw


def test_a_command_that_is_not_pytests_is_left_to_the_flow():
    fm = flowspec.FlowSpec({"name": "f", "steps": [{"role": "worker", "gates": [
        {"gate": "command", "command": ["ruff", "check"]},
        {"gate": "command", "command": ["python", "-m", "pytest", "-q"],
         "cold": {"command": ["pytest", "-q", "tests/unit"]}},
        {"gate": "project", "name": "lint"},
        {"gate": "red-test", "red": True}]}]})
    lint, suite, named, bare = suites.apply(fm, held()).steps[0]["gates"]
    assert lint["command"] == ["ruff", "check"]
    assert suite["command"].suite.name == "unit"
    assert suite["cold"]["command"] == suite["command"]
    assert named == {"gate": "project", "name": "lint"}
    assert bare == {"gate": "red-test", "red": True}


def test_a_command_keeps_its_suite_through_a_copy():
    cmd = redorder.test_command(suites.apply(config("fix-with-test"), held()))
    assert copy.deepcopy(cmd).suite.name == copy.copy(cmd).suite.name == "unit"
    assert starttests.pytest_at(cmd) is None


BAD = [
    ({"tests": None}, "tests: should be a list with one suite in it"),
    ({"tests": {}}, "tests: should be a list with one suite in it"),
    ({"tests": []}, "tests: should be a list with one suite in it"),
    ({"tests": ["vitest"]}, "tests: suite 1 should be a mapping"),
    ({"tests": [ONE, dict(ONE, name="e2e")]},
     "tests: 2 suites are named, and a run reads one: unit, e2e"),
]


@pytest.mark.parametrize("said, wants", BAD)
def test_a_block_of_the_wrong_shape_is_refused(said, wants):
    assert project.check(dict({"project": {"name": "x"}}, **said)) == [wants]


@pytest.mark.parametrize("more, wants", [
    ({"name": None}, "needs a name"),
    ({"name": 3}, "name should be one line of text"),
    ({"name": "a" + NL + "b"}, "name should be one line of text"),
    ({"name": "a\x07"}, "name should be one line of text"),
    ({"start": [""]}, "start holds an empty word"),
    ({"args": [" "]}, "args holds an empty word"),
    ({"args": ["--output-file", "x.xml"]}, "args: --output-file "),
    ({"runner": None}, "needs a runner, one of: vitest"),
    ({"runner": "jest"}, "no runner jest. there is: vitest"),
    ({"files": None}, "needs files"),
    ({"files": []}, "files names no file"),
    ({"files": "src/*.ts"}, "files should be a list"),
    ({"files": ["../x/*.ts"]}, "files: ../x/*.ts should be a glob from the"
                               " top of the place"),
    ({"start": None}, "needs start"),
    ({"start": []}, "start is empty"),
    ({"start": "node x.mjs"}, "start should be a list"),
    ({"start": ["npx", "vitest"]}, "start: npx "),
    ({"start": ["NPX.cmd", "vitest"]}, "start: NPX.cmd "),
    ({"start": ["node", "{test}"]}, "start: {test} "),
    ({"args": ["--outputFile=x.xml"]}, "args: --outputFile=x.xml "),
    ({"suite_args": ["--reporter", "dot"]}, "suite_args: --reporter "),
    ({"args": [3]}, "args: 3 should be str"),
    ({"args": ["--coverage"]}, "args: --coverage is agentweft's to say"),
    ({"suite_args": ["-u"]}, "suite_args: -u makes a green run mean less than"
                             " that every test passed, so leave it out"),
    ({"suite_args": ["--update"]}, "--update makes a green run mean less"),
    ({"args": ["-t"]}, "-t makes a green run mean less"),
    ({"args": ["-ut"]}, "-ut makes a green run mean less"),
    ({"suite_args": ["--shard=1/2"]}, "--shard=1/2 makes a green run mean"),
    ({"suite_args": ["--changed"]}, "--changed makes a green run mean less"),
    ({"suite_args": ["--exclude"]}, "--exclude makes a green run mean less"),
    ({"suite_args": ["--passWithNoTests"]}, "--passWithNoTests makes a"),
    # a tests step that writes such a file fails for writing product code
    ({"files": ["src/**/*.unit.ts"]}, "files: src/**/*.unit.ts also names"
     " files that are product code here, as src/a/a.unit.ts would be"),
    ({"files": ["src/**/*.{test,check}.ts"]}, "as src/a/a.check.ts would be"),
    ({"control": "E" + ":/a.test.ts"}, ":/a.test.ts should be a file by its"
                                       " path from the top of the place"),
    ({"control": 3}, "control: 3 should be"),
    ({"timeout": 0}, "timeout should be a whole number of seconds"),
    ({"timeout": True}, "timeout should be a whole number of seconds"),
    ({"suite_timeout": "1h"}, "suite_timeout should be a whole number"),
    ({"replay": True}, "replay: only off is there"),
    ({"replay": "on"}, "replay: only off is there"),
    ({"reply": "off"}, "unknown key reply"),
])
def test_a_bad_suite_is_refused_in_plain_words(more, wants):
    said = dict(ONE, **more)
    said = {k: v for k, v in said.items() if v is not None}
    bad = project.check({"project": {"name": "x"}, "tests": [said]})
    assert len(bad) == 1, bad
    assert bad[0].startswith("tests: ") and wants in bad[0], bad


@pytest.mark.parametrize("glob", [
    "src/**/*.{test,spec}.{ts,tsx}", "**/*.{test,spec}.?(c|m)[jt]s?(x)",
    "tests/**", "src/**/*.test.*", "**/__tests__/**/*.ts"])
def test_the_usual_globs_are_taken(glob):
    assert suites.check([dict(ONE, files=[glob])]) == []


@pytest.mark.parametrize("off", ["off", '"off"'])
def test_a_whole_suite_reads_back(off):
    text = """project: {name: web}
tests:
  - name: unit
    runner: vitest
    files: ["src/**/*.test.ts"]
    start: [node, node_modules/vitest/vitest.mjs]
    control: "src/[id]/(group)/format.test.ts"
    timeout: 120
    suite_timeout: 900
    replay: """ + off + NL
    one, = suites.declared(project.Held("p", text))
    assert (one.name, one.runner, one.timeout, one.suite_timeout) == \
        ("unit", "vitest", 120, 900)
    assert one.control == "src/[id]/(group)/format.test.ts"


# a run over the shipped fix-with-test, with a script standing in for the
# runner: a file is red while the product lacks the word it asks for
STUB = Path(__file__).resolve().parent / "stub_vitest.py"
WORKER_SAID = "FAILS: count is not there" + NL + "TEST: src/count.test.ts" + NL


@pytest.fixture
def web(tmp_path):
    place = tmp_path / "web"
    (place / "src").mkdir(parents=True)
    (place / "TASK.md").write_text("count the words" + NL, encoding="utf-8")
    (place / "src" / "util.ts").write_text("export const a = 1" + NL,
                                           encoding="utf-8")
    git(place, "init", "-q")
    git(place, "add", ".")
    git(place, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm",
        "start")
    named = tmp_path / "web.yml"
    named.write_text(json.dumps(raw(start=[
        sys.executable, str(STUB), str(tmp_path / "log.txt")])),
        encoding="utf-8")
    return place


def answers(place):
    def worker():
        (place / "src" / "count.test.ts").write_text("count" + NL,
                                                     encoding="utf-8")
        return WORKER_SAID

    def patcher():
        (place / "src" / "util.ts").write_text(
            "export const a = 1" + NL + "export const count = 2" + NL,
            encoding="utf-8")
        return "- src/util.ts: count" + NL

    return {"worker.md": worker, "patcher.md": patcher}


def run_it(tmp_path, monkeypatch, acts, *args):
    sent = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        sent.append((step, prompt))
        does = acts.get(step)
        return does() if does else "nothing to keep", False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.setattr(sys, "argv", ["run.py", "fix-with-test", "--force"]
                        + [str(a) for a in args])
    code = engine.main()
    folders = sorted(p for p in state.RUNS.iterdir()
                     if (p / "manifest.json").is_file())
    return code, sent, folders[-1]


def test_a_shipped_flow_runs_on_the_declared_runner(web, tmp_path,
                                                    monkeypatch):
    code, sent, folder = run_it(
        tmp_path, monkeypatch, answers(web), "--workdir", web, "--task",
        "count the words", "--project", tmp_path / "web.yml")
    assert code == stops.EXIT_OK, read(folder / "handoff.md")
    ran = read(tmp_path / "log.txt")
    assert "['run', " + ascii((web / "src/count.test.ts").resolve()
                              .as_posix()) + ", '--reporter=junit'," in ran
    assert "['run', '--reporter=junit'," in ran
    steps = [(s, p) for s, p in sent if s in ("worker.md", "patcher.md")]
    assert len(steps) == 2
    assert all("THIS PROJECT'S TESTS: vitest" in p for _, p in steps)
    assert "acceptance.md" not in [s for s, _ in sent]
    line = [json.loads(l) for l in read(folder / "steps.jsonl").splitlines()
            if '"acceptance.md"' in l][0]
    assert "vitest" in json.dumps(line) and "did not run" in json.dumps(line)
    top = read(folder / "handoff.md").split("## ")[0]
    assert "tests: unit on vitest" in top
    assert not (web / "{results}").exists()


def test_no_python_with_pytest_is_asked_for(web, tmp_path, monkeypatch):
    """the probe before the first step is of the interpreters the gates
    start, and none of these start python -m pytest."""
    asked = []
    monkeypatch.setattr(doctor, "pytest_said",
                        lambda *a: asked.append(a) or (False, "no pytest"))
    code, _, folder = run_it(
        tmp_path, monkeypatch, answers(web), "--workdir", web, "--task",
        "count the words", "--project", tmp_path / "web.yml")
    assert code == stops.EXIT_OK and asked == []


def test_a_resume_starts_the_same_runner(web, tmp_path, monkeypatch):
    named = tmp_path / "web.yml"
    _, _, first = run_it(
        tmp_path, monkeypatch, {"worker.md": lambda: ""}, "--workdir", web,
        "--task", "count the words", "--project", named)
    named.unlink()
    code, sent, folder = run_it(tmp_path, monkeypatch, answers(web),
                                "--resume", first.name)
    assert code == stops.EXIT_OK, read(folder / "handoff.md")
    assert "THIS PROJECT'S TESTS: vitest" in sent[0][1]
    assert "/src/count.test.ts'" in read(tmp_path / "log.txt")


def test_a_scored_run_reads_the_places_own_suites(web, tmp_path, monkeypatch):
    own = web / "orchestrate" / "project.yml"
    own.parent.mkdir()
    own.write_bytes((tmp_path / "web.yml").read_bytes())
    sent = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        sent.append(step)
        does = answers(web).get(step)
        return does() if does else "nothing to keep", False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.chdir(tmp_path)
    _, _, why = once.run_once("fix-with-test", workdir=str(web),
                              task="count the words")
    assert why == ""
    assert "acceptance.md" not in sent
    assert "/src/count.test.ts'" in read(tmp_path / "log.txt")


def test_the_note_says_what_the_adapter_runs():
    said = suites.told(suites.declared(held(args=["--pool=forks"])))
    assert "src/**/*.test.ts, src/**/*.test.tsx" in said
    assert "`node node_modules/vitest/vitest.mjs run <file> --pool=forks`" \
        in said
    assert "never commit" not in said
    assert "is no proof of anything: import the module inside the test" in said
    assert "do not test new behaviour by a snapshot" in said
    held_by = suites.told(suites.declared(held(control="src/a.test.ts")))
    assert "red when the change adds the module and leaves the test file as" \
        in held_by
    assert suites.told([]) == ""


def test_a_start_with_a_space_in_it_is_shown_as_one_word():
    said = suites.told(suites.declared(held(
        start=["node", "../my tools/vitest.mjs"])))
    assert '`node "../my tools/vitest.mjs" run <file>`' in said


def test_a_pytest_suite_declared_by_hand_is_told_it_needs_none():
    bad = project.check({"project": {"name": "x"},
                         "tests": [dict(ONE, runner="pytest",
                                        start=["python", "-m", "pytest"])]})
    assert bad == ["tests: unit: pytest is what a flow's gates start already."
                   " leave `tests:` out"]


@pytest.mark.parametrize("glob, path, there", [
    ("src/**/*.test.ts", "src/a.test.ts", True),
    ("src/**/*.test.ts", "src/[id]/(group)/a.test.ts", True),
    ("src/**/*.test.ts", "lib/a.test.ts", False),
    ("src/*.test.ts", "src/deep/a.test.ts", False),
    ("**/*.{test,spec}.ts", "a.spec.ts", True),
    ("**/*.{test,spec}.ts", "a.check.ts", False),
    ("src", "src/a.test.ts", False),
    ("**/*.test.[jt]s", "lib/a.check.ts", False),
    ("**/*.{test,spec}.?(c|m)[jt]s?(x)", "lib/a.spec.mtsx", True),
    ("**/*.{test,spec}.?(c|m)[jt]s?(x)", "lib/a.testx.ts", False),
    ("src/@(a|b)/*.test.ts", "src/b/x.test.ts", True),
    # not read here, so nothing is said of it
    ("src/!(old)/*.test.ts", "lib/a.check.ts", True),
])
def test_globs_that_match_no_file_are_named(glob, path, there):
    found = [suites.Suite(dict(ONE, files=[glob]))]
    assert suites.unmatched(found, [path]) == ([] if there else [glob])


def test_a_suite_whose_files_match_nothing_yet_is_said_and_runs(
        web, tmp_path, monkeypatch, capsys):
    code, _, folder = run_it(
        tmp_path, monkeypatch, answers(web), "--workdir", web, "--task",
        "count the words", "--project", tmp_path / "web.yml")
    assert code == stops.EXIT_OK, read(folder / "handoff.md")
    assert "no test file of the place is named by files: src/**/*.test.ts," \
        " src/**/*.test.tsx" in capsys.readouterr().out


@pytest.mark.parametrize("rel", ["src/[id]/count.test.ts",
                                 "src/(group)/\u0437\u043c\u0456\u043d\u0430"
                                 ".test.ts"])
@pytest.mark.parametrize("ingit", [True, False])
def test_an_odd_path_reaches_the_runner_whole(web, tmp_path, monkeypatch,
                                              rel, ingit):
    place = web.rename(tmp_path / "my [web] \u0430pp")
    if not ingit:
        (place / ".git").rename(tmp_path / "git-taken-away")

    def worker():
        (place / rel).parent.mkdir(exist_ok=True)
        (place / rel).write_text("count" + NL, encoding="utf-8")
        return WORKER_SAID.replace("src/count.test.ts", rel)

    code, _, folder = run_it(
        tmp_path, monkeypatch, dict(answers(place), **{"worker.md": worker}),
        "--workdir", place, "--task", "count the words", "--project",
        tmp_path / "web.yml")
    assert code == stops.EXIT_OK, read(folder / "handoff.md")
    assert ascii("/" + rel)[1:] in read(tmp_path / "log.txt")


def test_the_suites_gate_shows_the_promise_and_a_lint_beside_it_does_not():
    steps = suites.apply(flowspec.FlowSpec({"name": "f", "steps": [
        {"role": "worker", "gates": [
            {"gate": "command", "command": ["ruff", "check"]},
            {"gate": "command", "command": ["pytest", "-q"]}]}]}),
        held()).steps
    ran = [("command", "worker.md", 0)]
    said = ["the suite passes with the patch"]
    assert promises.shown_by(steps, said, ran)[0][1] == []


def test_the_report_names_the_command_that_ran(web, tmp_path, monkeypatch):
    code, _, folder = run_it(
        tmp_path, monkeypatch, answers(web), "--workdir", web, "--task",
        "count the words", "--project", tmp_path / "web.yml")
    assert code == stops.EXIT_OK
    ran = [g["command"] for g in report.of_run(folder.name)["gates"]
           if g["command"]]
    assert ran and all("stub_vitest.py" in c for c in ran), ran
    assert any("run src/count.test.ts " in c for c in ran), ran
    # a kept file this version no longer takes costs the report nothing
    (folder / project.KEPT).write_text("project: {name: x}\nwas: 1\n",
                                       encoding="utf-8")
    assert report.of_run(folder.name)["passes"]


def test_a_run_in_its_own_worktree_reads_the_committed_suite(
        web, tmp_path, monkeypatch):
    own = web / "orchestrate" / "project.yml"
    own.parent.mkdir()
    own.write_bytes((tmp_path / "web.yml").read_bytes())
    git(web, "add", ".")
    git(web, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm",
        "suites")
    code, sent, folder = run_it(
        tmp_path, monkeypatch, {"worker.md": lambda: ""}, "--workdir", web,
        "--worktree", "--task", "count the words")
    assert "THIS PROJECT'S TESTS: vitest" in sent[0][1]


def test_a_project_file_that_does_not_load_is_said_once(web, tmp_path,
                                                        monkeypatch, capsys):
    (tmp_path / "web.yml").write_text(
        json.dumps(raw(runner="jest")), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", [
        "run.py", "fix-with-test", "--force", "--workdir", str(web), "--task",
        "count", "--project", str(tmp_path / "web.yml")])
    assert engine.main() == 1
    assert capsys.readouterr().out.count("no runner jest. there is:"
                                         " vitest") == 1


def test_acceptance_says_why_it_makes_no_call():
    class Place(object):
        suites = suites.declared(held())

    why = acceptance.unready(Place(), config("fix-with-test"))
    assert "vitest" in why and "pytest" in why
