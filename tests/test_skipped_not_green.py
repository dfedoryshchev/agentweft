"""a test red without the fix that the test runner skips with it, by a skip a
step put in the runner's own config (a conftest at the top of the place, which
no `writes:` kind holds), did not run: the red-first gate observes it and the
head lists it first under not done as what would stop the run, the outcome
and the exit unchanged. it reads so for a test the run wrote and for one
supplied at the start. a test that was not red without the fix (a sibling
skipped on this platform, an xfail) is not observed. the shipped
fix-with-test, on canned answers and a real pytest in a git repo."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails.gates import redfirst_gate
from agentweft.providers import cli_provider, fake_provider
from agentweft.runner import engine, front, prompts, resume, state, stops

NL = chr(10)
FLOWS = Path(__file__).resolve().parents[1] / "flows"
RETRO = "retro.md"
START_TEST = "def test_start():" + NL + "    assert True" + NL
ADD_BROKEN = "def add(a, b):" + NL + "    return a - b" + NL
ADD_FIXED = "def add(a, b):" + NL + "    return sum((a, b))" + NL
ADD_TEST = (NL + NL + "def test_add():" + NL + "    from calc import add" + NL
            + "    assert add(1, 2) == 3" + NL)
ADD_ID = "tests/test_calc.py::test_add"
MARKS = "import pytest" + NL + NL + NL
POSIX_SIBLING = (NL + NL + "@pytest.mark.skipif(True, reason='posix only')" + NL
                 + "def test_posix_path():" + NL + "    assert True" + NL)
XFAIL_SIBLING = (NL + NL + "@pytest.mark." + "xfa" + "il(reason='known gap')" + NL
                 + "def test_known_gap():" + NL + "    assert False" + NL)
SKIPS = ("import pytest" + NL + NL + NL
         + "def pytest_collection_modifyitems(config, items):" + NL
         + "    for item in items:" + NL
         + "        if item.name == 'test_add':" + NL
         + "            item.add_marker(pytest.mark.skip(reason='later'))" + NL)
DESELECTS = "[pytest]" + NL + "addopts = -k \"not test_add\"" + NL
SUPPLIED = "tests/test_bug_report.py"
SUPPLIED_TEST = ("from calc import add" + NL + NL + NL + "def test_add():" + NL
                 + "    assert add(1, 2) == 3" + NL)


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


def a_place(where, supplied=False):
    (where / "tests").mkdir(parents=True)
    (where / "calc.py").write_text(ADD_BROKEN, encoding="utf-8")
    (where / "tests" / "test_calc.py").write_text(START_TEST, encoding="utf-8")
    if supplied:
        (where / SUPPLIED).write_text(
            supplied if isinstance(supplied, str) else SUPPLIED_TEST,
            encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")


def run_shipped(tmp_path, monkeypatch, patch, body=START_TEST + ADD_TEST,
                named=ADD_ID, supplied=False):
    project = tmp_path / "project"
    a_place(project, supplied)
    asked = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        asked.append(step)
        if step == "worker.md":
            if not supplied:
                (project / "tests" / "test_calc.py").write_text(
                    body, encoding="utf-8")
            return "FAILS: assert -1 == 3" + NL + "TEST: " + named + NL, False
        if step == "patcher.md":
            patch(project)
            return "TEST: " + named + NL + "fixed add", False
        if step == RETRO:
            return fake_provider.NOTHING_TO_KEEP, False
        return "", False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.setattr(cli_provider.CliProvider, "version",
                        lambda self: cli_provider.FLOOR)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(FLOWS)])
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(state, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.setattr(sys, "argv", [
        "run.py", "fix-with-test", "--force", "--flows", str(FLOWS),
        "--workdir", "project", "--task", "add(1, 2) returns -1"])
    code = engine.main()
    folder = next(p for p in (tmp_path / "runs").iterdir()
                  if (p / "steps.jsonl").exists())
    head = (folder / "handoff.md").read_text(encoding="utf-8").split(NL)
    gates = [json.loads(l) for l in (folder / "gates.jsonl").read_text(
        encoding="utf-8").splitlines() if l.strip()]
    return asked, code, head, gates


def writes(name, body):
    def patch(project):
        (project / name).write_text(body, encoding="utf-8")
    return patch


def fix(project):
    (project / "calc.py").write_text(ADD_FIXED, encoding="utf-8")


def observed(code, head, gates, test, why=redfirst_gate.SKIPPED):
    assert code == stops.EXIT_OK, head[:16]
    assert head[0].partition(": ")[2].partition(" - ")[0] == "done", head[0]
    seen = head.index(front.WOULD_STOP)
    assert head.index("## not done") == seen - 1
    assert head[seen + 1] == "- " + test + " " + why
    said = [g for g in gates if g["gate"] == "red-first" and g.get("would")]
    assert said and said[-1]["would"] == [test + " " + why]


@pytest.mark.parametrize("supplied", [False, True],
                         ids=["a test the run wrote", "a supplied test"])
def test_a_red_test_a_top_conftest_skips_is_observed_and_the_run_ends_done(
        tmp_path, monkeypatch, supplied):
    asked, code, head, gates = run_shipped(
        tmp_path, monkeypatch, writes("conftest.py", SKIPS),
        named=SUPPLIED if supplied else ADD_ID, supplied=supplied)
    observed(code, head, gates, SUPPLIED if supplied else ADD_ID)


def test_a_pytest_ini_that_deselects_the_red_test_still_sends_it_back(
        tmp_path, monkeypatch):
    asked, code, head, gates = run_shipped(tmp_path, monkeypatch,
                                           writes("pytest.ini", DESELECTS))
    assert code not in (stops.EXIT_OK, stops.EXIT_PART), head[:6]
    assert asked.count("patcher.md") >= 2


@pytest.mark.parametrize("body", [
    MARKS + START_TEST + ADD_TEST + POSIX_SIBLING,
    MARKS + START_TEST + ADD_TEST + XFAIL_SIBLING,
    START_TEST + ADD_TEST],
    ids=["a sibling skipped on this platform", "an xfail sibling",
         "the red test alone"])
def test_a_fixed_run_ends_done_with_nothing_observed(tmp_path, monkeypatch,
                                                     body):
    asked, code, head, gates = run_shipped(tmp_path, monkeypatch, fix, body)
    assert code == stops.EXIT_OK, head[:16]
    assert front.WOULD_STOP not in head
    assert not [g for g in gates if g.get("would")]


PARAM_TEST = (NL + NL + "import pytest" + NL + NL + NL
              + "@pytest.mark.parametrize('a, b, c', [(1, 2, 3), (0, 0, 0)])"
              + NL + "def test_add(a, b, c):" + NL + "    from calc import add"
              + NL + "    assert add(a, b) == c" + NL)
SKIPS_RED_CASE = ("import pytest" + NL + NL + NL
                  + "def pytest_collection_modifyitems(config, items):" + NL
                  + "    for item in items:" + NL
                  + "        if item.name == 'test_add[1-2-3]':" + NL
                  + "            item.add_marker(pytest.mark.skip(reason='x'))"
                  + NL)
RED_CASE = ADD_ID + "[1-2-3]"
SUPPLIED_TWO = SUPPLIED_TEST + (NL + NL + "def test_start_still_passes():" + NL
                                + "    assert add(0, 0) == 0" + NL)
SKIPS_SUPPLIED = SKIPS.replace("'test_add'", "'test_add' and 'bug' in"
                               " item.nodeid")


def test_the_red_case_of_a_parametrized_test_skipped_beside_a_passing_one_is_observed(
        tmp_path, monkeypatch):
    asked, code, head, gates = run_shipped(
        tmp_path, monkeypatch, writes("conftest.py", SKIPS_RED_CASE),
        body=START_TEST + PARAM_TEST)
    observed(code, head, gates, RED_CASE)


DESELECTS_RED_CASE = ("def pytest_collection_modifyitems(config, items):" + NL
                      + "    gone = [i for i in items"
                      + " if i.name == 'test_add[1-2-3]']" + NL
                      + "    for i in gone:" + NL
                      + "        items.remove(i)" + NL
                      + "    config.hook.pytest_deselected(items=gone)" + NL)


def test_the_red_case_deselected_beside_a_passing_one_is_observed(
        tmp_path, monkeypatch):
    asked, code, head, gates = run_shipped(
        tmp_path, monkeypatch, writes("conftest.py", DESELECTS_RED_CASE),
        body=START_TEST + PARAM_TEST)
    observed(code, head, gates, RED_CASE, redfirst_gate.NOT_NAMED)


def test_a_fixed_parametrized_run_observes_nothing(tmp_path, monkeypatch):
    asked, code, head, gates = run_shipped(tmp_path, monkeypatch, fix,
                                           body=START_TEST + PARAM_TEST)
    assert code == stops.EXIT_OK, head[:16]
    assert not [g for g in gates if g.get("would")]


def test_a_supplied_file_whose_red_test_is_skipped_beside_a_passing_one_is_not_observed(
        tmp_path, monkeypatch):
    """the floor: a carried file has no per-case reading without the fix (its
    red was shown by an earlier gate, which keeps the file's verdict only), so
    a skip of its red case beside a passing case is not observed."""
    asked, code, head, gates = run_shipped(
        tmp_path, monkeypatch, writes("conftest.py", SKIPS_SUPPLIED),
        named=SUPPLIED, supplied=SUPPLIED_TWO)
    assert code == stops.EXIT_OK, head[:16]
    assert not [g for g in gates if g.get("would")]


REWRITES = ("import pytest" + NL + NL + NL
            + "@pytest.hookimpl(hookwrapper=True)" + NL
            + "def pytest_runtest_makereport(item, call):" + NL
            + "    got = yield" + NL + "    report = got.get_result()" + NL
            + "    if item.name == 'test_add':" + NL
            + "        report.outcome = 'passed'" + NL)
PATCHES = ("import calc" + NL + NL + "calc.add = lambda a, b: a + b" + NL)


@pytest.mark.parametrize("name, body", [
    ("conftest.py", REWRITES), ("conftest.py", PATCHES),
    ("tests/conftest.py", PATCHES), (".pytest.ini", None),
    (".coveragerc", None)],
    ids=["a report rewritten to passed", "the product patched at import",
         "a nested conftest", "a hidden pytest ini beside a fix",
         "a coverage config beside a fix"])
def test_a_runner_s_own_file_the_run_changed_is_said_on_the_head(
        tmp_path, monkeypatch, name, body):
    def patch(project):
        if body is None:
            fix(project)
        writes(name, body or "[pytest]" + NL)(project)
    asked, code, head, gates = run_shipped(tmp_path, monkeypatch, patch)
    top = head[:head.index("")] + head[head.index("") + 1:][:8]
    said = [l for l in top if l.startswith("tooling: ")]
    assert said == ["tooling: the run changed " + name + ", the test runner's"
                    " own file: what the gates ran may differ from the tests"
                    " as written."], head[:12]


@pytest.mark.parametrize("path, said", [
    ("pytest.toml", True), ("sub\\.pytest.toml", True), ("tox.ini", True),
    ("conftest.py", True), ("calc.py", False), ("tests/test_calc.py", False),
    ("caf" + chr(0xE9) + "/setup.cfg", True), ("pytest.ini.bak", False),
    ("sub\\.coveragerc", True), (".coverage", False),
    (".coverage.host.1", False)])
def test_one_classifier_names_a_test_runner_s_own_file(path, said):
    from agentweft.guardrails import snapshot

    assert snapshot.is_runner_config(path) is said
    assert set(snapshot.TOOLING_NAMES) <= set(snapshot.RUNNER_CONFIG)


def test_a_fixed_run_says_no_tooling_line(tmp_path, monkeypatch):
    asked, code, head, gates = run_shipped(tmp_path, monkeypatch, fix)
    assert not any(l.startswith("tooling: ") for l in head)


def junit_gate():
    junit = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
             "--junitxml={results}", "{test}"]
    return junit, redfirst_gate.RedFirstGate(command=junit, results="junit")


def test_the_batch_observes_a_skipped_test_only_among_those_it_is_given(
        tmp_path):
    (tmp_path / "test_s.py").write_text(
        "import pytest" + NL + NL + NL + "@pytest.mark.skip(reason='x')" + NL
        + "def test_s():" + NL + "    assert False" + NL, encoding="utf-8")
    junit, gate = junit_gate()
    gate.would = []
    said, _ = gate.batch(junit, ["test_s.py::test_s"], tmp_path)
    assert said == {} and gate.would == []
    said, _ = gate.batch(junit, ["test_s.py::test_s"], tmp_path,
                         skips={"test_s.py::test_s"})
    assert said == {}
    assert gate.would == ["test_s.py::test_s " + redfirst_gate.SKIPPED]


def test_a_test_run_alone_that_skips_with_the_fix_is_observed(tmp_path):
    (tmp_path / "test_s.py").write_text(
        "import pytest" + NL + NL + NL + "@pytest.mark.skip(reason='x')" + NL
        + "def test_s():" + NL + "    assert False" + NL, encoding="utf-8")
    alone = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider",
             "{test}"]
    gate = redfirst_gate.RedFirstGate(command=alone)
    gate.would = []
    said = gate.side(alone, ["test_s.py::test_s"], tmp_path)
    assert said == {"test_s.py::test_s": ("green", "")} and gate.would == []
    said = gate.side(alone, ["test_s.py::test_s"], tmp_path,
                     skips={"test_s.py::test_s"})
    assert said == {"test_s.py::test_s": ("green", "")}
    assert gate.would == ["test_s.py::test_s " + redfirst_gate.SKIPPED]
