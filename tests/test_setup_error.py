"""a test whose fixture pytest cannot find never ran: nothing of the test
and nothing of the product did. that is read by its phase (an error in
setup) and pytest's `fixture '<name>' not found` line together, never by
the line alone, and every gate reads it the same way. it lands observing:
the red-first gate and the red-test gate's replay on the start commit keep
their verdict and say, on `would`, that the test never ran; with the
reading enforced, both refuse it naming the fixture. a fixture that raised
is read as a failure in the call; a fixture a product file adds is a
missing name, as an import the change adds is. an observing gate's host
fault is observed and said as the machine's, and a start test skipped now
buys no run of the start
state when the run reads no baseline. the shipped fix-with-test on canned
answers, and the gates on real pytest runs in git repos."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import snapshot, starttests, testread
from agentweft.guardrails.gates import base
from agentweft.guardrails.gates.redfirst_gate import MISSING_NAME, \
    RedFirstGate
from agentweft.guardrails.gates.redtest_gate import RedTestGate
from agentweft.providers import cli_provider, fake_provider
from agentweft.runner import engine, front, prompts, resume, state, stops

NL = chr(10)
FLOWS = Path(__file__).resolve().parents[1] / "flows"
ID = "tests/test_new.py::test_x"
SAID = "FAILS: it never ran" + NL + "TEST: " + ID + NL
JUNIT = ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider",
         "--junitxml={results}", "{test}"]
ALONE = ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "{test}"]
WOULD = ID + " never ran: fixture 'helper_fx' not found (would read: could" \
    " not run)"
FIXTURE = ("import pytest" + NL + NL + NL + "@pytest.fixture" + NL
           + "def helper_fx():" + NL + "    return 1" + NL)
VACUOUS = "def test_x(helper_fx):" + NL + "    assert True" + NL
START = "def f():" + NL + "    return 2" + NL
FIXED = "def f():" + NL + "    return 1" + NL


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


def write(place, files):
    for rel, text in files.items():
        (place / rel).parent.mkdir(parents=True, exist_ok=True)
        (place / rel).write_text(text, encoding="utf-8")


def a_place(tmp_path, files):
    place = tmp_path / "place"
    place.mkdir()
    write(place, files)
    git(place, "init", "-q")
    git(place, "add", "-A")
    git(place, "commit", "-qm", "start")
    return place


# each case: the files at the start, the files the run leaves
CASES = {
    "assertion": (
        {"a.py": START},
        {"a.py": FIXED, "tests/test_new.py": "import a" + NL + NL + NL
         + "def test_x():" + NL + "    assert a.f() == 1" + NL}),
    "fixture not found": (
        {"a.py": START, "conftest.py": ""},
        {"a.py": FIXED, "conftest.py": FIXTURE, "tests/test_new.py": VACUOUS}),
    "fixture raised": (
        {"a.py": "def make():" + NL + "    return {}['k']" + NL},
        {"a.py": "def make():" + NL + "    return 1" + NL,
         "tests/test_new.py": "import pytest" + NL + NL + "import a" + NL + NL
         + NL + "@pytest.fixture" + NL + "def made():" + NL
         + "    return a.make()" + NL + NL + NL + "def test_x(made):" + NL
         + "    assert made == 1" + NL}),
    "assertion saying fixture not found": (
        {"a.py": START},
        {"a.py": FIXED, "tests/test_new.py": "import a" + NL + NL + NL
         + "def test_x():" + NL
         + "    assert a.f() == 1, \"fixture 'x' not found\"" + NL}),
    "fixture in tests/conftest.py": (
        {"a.py": START},
        {"a.py": FIXED, "tests/conftest.py": FIXTURE,
         "tests/test_new.py": VACUOUS}),
    "fixture the product adds": (
        {"a.py": START, "plug.py": "X = 1" + NL},
        {"a.py": FIXED, "plug.py": "import pytest" + NL + NL + "X = 1" + NL
         + NL + NL + "@pytest.fixture" + NL + "def made():" + NL
         + "    return 1" + NL,
         "tests/test_new.py": "pytest_plugins = ['plug']" + NL + NL + NL
         + "def test_x(made):" + NL + "    assert made == 1" + NL}),
}

# per case: (red-first ok, the test's record before the fix, its red_on,
# red-first would), (red-test on the start commit ok, its would), whether
# the one-test reader reads the start side as a failure in the call
TABLE = {
    "assertion": ((True, "red", "assertion", []), (True, []), True),
    "fixture not found": ((True, "red", "assertion", [WOULD]), (True, [WOULD]),
                          False),
    "fixture raised": ((True, "red", "error", []), (True, []), False),
    "assertion saying fixture not found": ((True, "red", "assertion", []),
                                           (True, []), True),
    "fixture in tests/conftest.py": ((False, "green", None, []), (False, []),
                                     False),
    "fixture the product adds": ((True, "red", MISSING_NAME, []), (True, []),
                                 False),
}


def the_run(tmp_path, case):
    start_files, end_files = CASES[case]
    place = a_place(tmp_path, start_files)
    start = snapshot.take(place)
    write(place, end_files)
    return place, start


def red_first(place, start, cmd):
    g = RedFirstGate(command=cmd, **({"results": "junit"} if cmd is JUNIT
                                    else {}))
    g.start, g.order, g.earlier, g.said_by, g.where = start, None, [], [], \
        str(place)
    return g.run(SAID)


def red_test(place, start):
    g = RedTestGate(command=ALONE, red=True)
    g.start, g.order, g.earlier, g.said_by, g.where = start, None, [], [], \
        str(place)
    return g.run(SAID)


def started_alone(tmp_path, case):
    """-> whether the one-test reader reads the test, run alone on the start
    product with the run's test files, as failing in its call."""
    start_files, end_files = CASES[case]
    there = tmp_path / "alone"
    write(there, start_files)
    write(there, {k: v for k, v in end_files.items()
                  if snapshot.is_test(k)})
    r = base.captured(ALONE[:-1] + [ID], subprocess.run, cwd=str(there))
    return testread.failed_in_call(r.returncode, r.stdout + r.stderr, ID)


@pytest.mark.parametrize("cmd", [JUNIT, ALONE], ids=["results", "alone"])
@pytest.mark.parametrize("case", sorted(CASES))
def test_every_gate_reads_one_outcome_one_way(tmp_path, case, cmd):
    place, start = the_run(tmp_path, case)
    (ok, before, red_on, would), (rt_ok, rt_would), in_call = TABLE[case]
    r = red_first(place, start, cmd)
    assert (r.ok, r.tests[0]["before"], r.tests[0].get("red_on"),
            list(r.would)) == (ok, before, red_on, would), r.detail
    if cmd is ALONE:
        t = red_test(place, start)
        assert (t.ok, list(t.would)) == (rt_ok, rt_would), t.detail
        assert started_alone(tmp_path, case) is in_call


@pytest.mark.parametrize("cmd", [JUNIT, ALONE], ids=["results", "alone"])
def test_enforced_the_red_first_gate_refuses_a_test_that_never_ran(
        tmp_path, monkeypatch, cmd):
    monkeypatch.setattr(testread, "SETUP_ERRORS", testread.ENFORCE)
    place, start = the_run(tmp_path, "fixture not found")
    r = red_first(place, start, cmd)
    assert not r.ok
    assert ID + " never ran without the fix: fixture 'helper_fx' not found" \
        in r.detail
    assert "a fixture the run adds goes in a test file or a conftest.py" \
        " under the tests" in r.detail
    assert list(r.would) == []


def test_enforced_the_red_test_replay_refuses_it_too(tmp_path, monkeypatch):
    monkeypatch.setattr(testread, "SETUP_ERRORS", testread.ENFORCE)
    place, start = the_run(tmp_path, "fixture not found")
    t = red_test(place, start)
    assert not t.ok
    assert "fixture 'helper_fx' not found" in t.detail


@pytest.mark.parametrize("case", ["fixture raised", "fixture the product adds",
                                 "assertion saying fixture not found"])
def test_enforced_a_test_that_ran_is_read_as_before(tmp_path, monkeypatch,
                                                     case):
    monkeypatch.setattr(testread, "SETUP_ERRORS", testread.ENFORCE)
    place, start = the_run(tmp_path, case)
    assert red_first(place, start, JUNIT).ok
    assert red_test(place, start).ok


def test_in_the_place_the_red_test_pass_says_its_fixture_is_not_found(
        tmp_path):
    place = a_place(tmp_path, {"a.py": START, "conftest.py": ""})
    start = snapshot.take(place)
    write(place, {"tests/test_new.py": VACUOUS})
    t = red_test(place, start)
    assert t.ok
    assert t.detail == ("red, exit 1 (its fixture 'helper_fx' is not found:"
                        " red only if the change adds it)")
    assert list(t.would) == []


def test_the_reading_needs_the_setup_phase_not_the_words_alone():
    said = "fixture 'helper_fx' not found"
    assert testread.fixture_missing(testread.Case(
        testread.ERROR, testread.SETUP, said, "E   " + said)) == "helper_fx"
    assert testread.fixture_missing(testread.Case(
        testread.FAILED, testread.CALL, said, "E   " + said)) == ""
    assert testread.fixture_missing(testread.Case(
        testread.ERROR, testread.TEARDOWN, said, "E   " + said)) == ""
    assert testread.fixture_missing(None) == ""


class Held(object):
    observe = True


def test_an_observing_gates_host_fault_is_observed_and_said_as_the_machines():
    r = base.Result("regex", False, "could not start python: [WinError 87]")
    r.host = "[WinError 87]"
    out = base.observing(Held(), r)
    assert out.ok and out.skipped and out.host == "[WinError 87]"
    assert out.would == ["regex: " + base.HOST + "could not start python:"
                         " [WinError 87]"]
    plain = base.observing(Held(), base.Result("regex", False, "no match"))
    assert plain.ok and not plain.host and plain.would == ["regex: no match"]


def test_a_skip_now_buys_no_start_state_run_when_the_run_reads_no_baseline(
        tmp_path, monkeypatch):
    place = a_place(tmp_path, {
        "a.py": START, "tests/test_a.py": "import pytest" + NL + NL
        + "import a" + NL + NL + NL + "def test_a():" + NL
        + "    if a.f() == 1:" + NL + "        pytest.skip('one')" + NL})
    start = snapshot.take(place)
    write(place, {"a.py": FIXED})
    runs = []
    real = starttests.tests_in

    def counted(*args, **kw):
        runs.append(kw.get("now"))
        return real(*args, **kw)

    monkeypatch.setattr(starttests, "tests_in", counted)
    found = starttests.replay(start, green={}, known=None)
    assert runs == [True]
    assert found.result.ok and not found.red
    assert found.result.detail.endswith(
        "skipped now, not read against the start (the run reads no"
        " baseline): tests/test_a.py::test_a")


def a_flow(tmp_path):
    flows = tmp_path / "flows"
    shutil.copytree(FLOWS / "fix-with-test", flows / "fix-with-test")
    return flows


def run_flow(tmp_path, monkeypatch):
    flows = a_flow(tmp_path)
    project = tmp_path / "project"
    write(project, {"calc.py": "def add(a, b):" + NL + "    return a - b" + NL,
                    "conftest.py": "", "tests/test_calc.py":
                    "def test_start():" + NL + "    assert True" + NL})
    git(project, "init", "-q")
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "start")
    asked = []
    test_id = "tests/test_calc.py::test_add"

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        asked.append(step)
        if step == "worker.md":
            write(project, {"tests/test_calc.py": "def test_start():" + NL
                            + "    assert True" + NL + NL + NL
                            + "def test_add(helper_fx):" + NL
                            + "    assert True" + NL})
            return "FAILS: helper_fx" + NL + "TEST: " + test_id + NL, False
        if step == "patcher.md":
            write(project, {"calc.py": "def add(a, b):" + NL
                            + "    return a + b" + NL, "conftest.py": FIXTURE})
            return "TEST: " + test_id + NL + "fixed add", False
        if step == "retro.md":
            return fake_provider.NOTHING_TO_KEEP, False
        return "", False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.setattr(cli_provider.CliProvider, "version",
                        lambda self: cli_provider.FLOOR)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(flows)])
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(state, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.setattr(sys, "argv", [
        "run.py", "fix-with-test", "--force", "--flows", str(flows),
        "--workdir", "project", "--task", "add(1, 2) returns -1"])
    code = engine.main()
    folder = next(p for p in (tmp_path / "runs").iterdir()
                  if (p / "steps.jsonl").exists())
    head = (folder / "handoff.md").read_text(encoding="utf-8").split(NL)
    lines = [json.loads(l) for l in (folder / "gates.jsonl").read_text(
        encoding="utf-8").splitlines() if l.strip()]
    return asked, code, head, lines


def test_a_fixture_only_the_top_conftest_holds_is_on_the_head_observed(
        tmp_path, monkeypatch):
    asked, code, head, lines = run_flow(tmp_path, monkeypatch)
    assert code == stops.EXIT_OK, head[:16]
    first = [g for g in lines if g["gate"] == "red-first"][-1]
    assert first["ok"]
    want = "tests/test_calc.py::test_add never ran: fixture 'helper_fx' not" \
        " found (would read: could not run)"
    assert first["would"] == [want]
    seen = head.index(front.WOULD_STOP)
    assert head[seen + 1] == "- " + want, head[seen:seen + 3]


def test_the_same_run_enforced_sends_the_fix_back(tmp_path, monkeypatch):
    monkeypatch.setattr(testread, "SETUP_ERRORS", testread.ENFORCE)
    asked, code, head, lines = run_flow(tmp_path, monkeypatch)
    assert code != stops.EXIT_OK
    first = [g for g in lines if g["gate"] == "red-first"]
    assert first and not first[0]["ok"]
    assert any("red-first: tests/test_calc.py::test_add never ran without the"
               " fix: fixture 'helper_fx' not found" in line for line in head)
