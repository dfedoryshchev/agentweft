"""unless told not to (AGENTWEFT_KEEP_RESULTS=0), each run of tests a gate
or the runner reads keeps its results file and
its plain console with the run, under `runs/<id>/results/`, named by its
order, the reader and the side, so a later read of the run reads what the
tool wrote and does not run it again. the console's first line says which
shell it ran in (the colour variables, `PYTEST_ADDOPTS` and the code page),
as the suite baseline does. a kept file is capped in size and passes the
redaction every line of the record passes; a keep that cannot write changes
no reading. the shipped fix-with-test on canned answers and a real pytest in
a git repo."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import baseline, snapshot
from agentweft.providers import cli_provider, fake_provider
from agentweft.runner import engine, prompts, resume, state, stops

from test_path_safety import Full

NL = chr(10)
FLOWS = Path(__file__).resolve().parents[1] / "flows"
ADD_ID = "tests/test_calc.py::test_add"
START_TEST = "def test_start():" + NL + "    assert True" + NL
ADD_TEST = (NL + NL + "def test_add():" + NL + "    from calc import add" + NL
            + "    assert add(1, 2) == 3" + NL)
KEY = "sk-ant-" + "a" * 24


def keeper():
    from agentweft.guardrails import testlog

    return testlog


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


def run_flow(tmp_path, monkeypatch):
    flows = tmp_path / "flows"
    shutil.copytree(FLOWS / "fix-with-test", flows / "fix-with-test")
    project = tmp_path / "project"
    (project / "tests").mkdir(parents=True)
    (project / "calc.py").write_text("def add(a, b):" + NL + "    return a - b"
                                     + NL, encoding="utf-8")
    (project / "tests" / "test_calc.py").write_text(START_TEST,
                                                    encoding="utf-8")
    git(project, "init", "-q")
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "start")

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        if step == "worker.md":
            (project / "tests" / "test_calc.py").write_text(
                START_TEST + ADD_TEST, encoding="utf-8")
            return "FAILS: assert -1 == 3" + NL + "TEST: " + ADD_ID + NL, False
        if step == "patcher.md":
            (project / "calc.py").write_text(
                "def add(a, b):" + NL + "    return sum((a, b))" + NL,
                encoding="utf-8")
            return "TEST: " + ADD_ID + NL + "fixed add", False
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
    return code, folder


def test_a_run_told_not_to_keeps_none(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTWEFT_KEEP_RESULTS", "0")
    code, folder = run_flow(tmp_path, monkeypatch)
    assert code == stops.EXIT_OK
    assert not (folder / "results").exists()


def test_a_run_keeps_its_test_runs_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTWEFT_KEEP_RESULTS", raising=False)
    code, folder = run_flow(tmp_path, monkeypatch)
    assert code == stops.EXIT_OK
    assert "001-red-test-place.txt" in [
        p.name for p in (folder / "results").iterdir()]


def test_only_a_zero_turns_the_keeping_off(monkeypatch):
    for value, kept in (("0", False), (" 0 ", False), ("1", True),
                        ("", True), ("no", True)):
        monkeypatch.setenv("AGENTWEFT_KEEP_RESULTS", value)
        assert keeper().asked() is kept, value


def test_a_run_keeps_each_test_run_it_read(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTWEFT_KEEP_RESULTS", "1")
    code, folder = run_flow(tmp_path, monkeypatch)
    assert code == stops.EXIT_OK
    kept = sorted(p.name for p in (folder / "results").iterdir())
    assert "001-red-test-place.txt" in kept, kept
    sides = [n for n in kept if "-red-first-" in n]
    assert any(n.endswith("-red-first-without.xml") for n in sides), kept
    assert any(n.endswith("-red-first-without.txt") for n in sides), kept
    assert any(n.endswith("-red-first-with.xml") for n in sides), kept
    seqs = [n.split("-")[0] for n in kept]
    assert seqs == sorted(seqs)
    without = next(n for n in sides if n.endswith("-without.xml"))
    assert "<testcase" in (folder / "results" / without).read_text(
        encoding="utf-8")
    console = (folder / "results" / "001-red-test-place.txt").read_text(
        encoding="utf-8").split(NL)
    assert console[0].startswith(keeper().SHELL)
    assert "1 failed" in NL.join(console)


def test_a_kept_file_is_capped_and_redacted(tmp_path, monkeypatch):
    testlog = keeper()
    monkeypatch.setattr(testlog, "CAP", 2000)
    k = testlog.Kept(tmp_path / "run")
    k.keep("red-first", "without", "x" * 5000 + KEY)
    text = (tmp_path / "run" / "results" / "001-red-first-without.txt") \
        .read_text(encoding="utf-8")
    assert KEY not in text
    assert len(text.encode("utf-8")) <= 2000 + 200
    assert testlog.CUT in text


def test_a_kept_console_hides_a_url_password_and_a_bearer_token(tmp_path):
    testlog = keeper()
    k = testlog.Kept(tmp_path / "run")
    k.keep("red-first", "without", "E  connect postgres://app:hunter2pw@db/x"
           + NL + "E  Authorization: Bearer abcdefgh12345678" + NL)
    text = (tmp_path / "run" / "results" / "001-red-first-without.txt") \
        .read_text(encoding="utf-8")
    assert "hunter2pw" not in text and "abcdefgh12345678" not in text
    assert "postgres://app:<hidden>@db/x" in text
    assert "Bearer <hidden 2>" in text


def test_a_keep_that_cannot_write_changes_nothing(tmp_path):
    blocked = tmp_path / "file"
    blocked.write_text("", encoding="utf-8")
    testlog = keeper()
    k = testlog.Kept(blocked)
    assert k.keep("red-first", "with", "said") is None
    assert testlog.Kept(None).keep("red-first", "with", "said") is None


def test_the_shell_line_names_the_colour_and_option_variables(monkeypatch):
    monkeypatch.setenv("PY_COLORS", "1")
    monkeypatch.setenv("PYTEST_ADDOPTS", "-x")
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    said = keeper().shell()
    assert said["PY_COLORS"] == "1" and said["PYTEST_ADDOPTS"] == "-x"
    assert said["FORCE_COLOR"] is None
    assert said["code page"]


SECRET = "s3cret" + "v4lue"
SECRET_OPTS = ("-x -p no:junitxml -rs --db-password " + SECRET
               + " --api-token=" + SECRET + " -o db_password=" + SECRET
               + " --dsn=https://u:" + SECRET + "@h/db -k key_cases")


def test_the_shell_line_never_holds_a_secret_an_option_carries(monkeypatch):
    monkeypatch.setenv("PYTEST_ADDOPTS", SECRET_OPTS)
    said = keeper().shell()["PYTEST_ADDOPTS"]
    assert SECRET not in said
    assert said.startswith("-x -p no:junitxml -rs --db-password ")
    assert "https://u:" in said and said.endswith("-k key_cases")


def test_the_suite_baseline_holds_no_secret_an_option_carries(tmp_path,
                                                              monkeypatch):
    monkeypatch.setenv("PYTEST_ADDOPTS", "-o db_password=" + SECRET)
    place = tmp_path / "place"
    (place / "tests").mkdir(parents=True)
    (place / "tests" / "test_a.py").write_text(START_TEST, encoding="utf-8")
    git(place, "init", "-q")
    git(place, "add", "-A")
    git(place, "commit", "-q", "-m", "start")
    found, why = baseline.ensure(snapshot.take(place), None, tmp_path / "root")
    assert why == ""
    assert "db_password=" in found["shell"]["PYTEST_ADDOPTS"]
    cached = next((tmp_path / "root").glob("baseline-*.json"))
    assert SECRET not in cached.read_text(encoding="utf-8")


def test_the_suite_baseline_says_which_shell_wrote_it(tmp_path, monkeypatch):
    monkeypatch.setenv("PY_COLORS", "1")
    place = tmp_path / "place"
    (place / "tests").mkdir(parents=True)
    (place / "tests" / "test_a.py").write_text(START_TEST, encoding="utf-8")
    git(place, "init", "-q")
    git(place, "add", "-A")
    git(place, "commit", "-q", "-m", "start")
    found, why = baseline.ensure(snapshot.take(place), None, tmp_path / "root")
    assert why == ""
    assert found["shell"]["PY_COLORS"] == "1"
    cached = json.loads(next((tmp_path / "root").glob("baseline-*.json"))
                        .read_text(encoding="utf-8"))
    assert cached["shell"]["PY_COLORS"] == "1"


def test_the_baseline_a_run_keeps_is_kept_whole_when_the_disk_fills(
        tmp_path, monkeypatch):
    folder = tmp_path / "run"
    was = {"tests": {ADD_ID: "PASSED"}, "flaky": [], "red": {}}
    baseline.save(was, folder)
    with monkeypatch.context() as m:
        Full(m)
        with pytest.raises(OSError):
            baseline.save({"tests": {ADD_ID: "FAILED"}}, folder)
    assert json.loads((folder / baseline.FILE).read_text(
        encoding="utf-8")) == was
    assert sorted(p.name for p in folder.iterdir()) == [baseline.FILE]


class Start(object):
    hashed = True
    start = "0" * 40
    loose = {}
    product = {}
    tests = ["tests/test_calc.py"]

    def from_place(self, rel):
        return rel

    def stood_in(self):
        return []


def test_no_cut_baseline_is_cached_when_the_disk_fills(tmp_path,
                                                       monkeypatch):
    monkeypatch.setattr(baseline, "run", lambda start, files, base, timeout:
                        ({ADD_ID: "PASSED"}, {}, [], ""))
    root = tmp_path / "root"
    with monkeypatch.context() as m:
        Full(m)
        with pytest.raises(OSError):
            baseline.ensure(Start(), None, root)
    assert list(root.iterdir()) == []
