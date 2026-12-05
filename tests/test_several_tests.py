"""a step that names several tests on its TEST line: each is run red alone
through the flow's own test command, and the shipped fix-with-test flow takes
a request with two defects in two modules as two red tests and one patch."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import gates, snapshot
from agentweft.guardrails.gates import redtest_gate
from agentweft.providers import cli_provider, fake_provider
from agentweft.runner import engine, prompts, resume, state

NL = chr(10)
FLOWS = Path(__file__).resolve().parents[1] / "flows"
RETRO = "retro.md"
PYTEST = [sys.executable, "-m", "pytest", "-q", "{test}"]
START_TEST = "def test_start():" + NL + "    assert True" + NL
ADD_BROKEN = "def add(a, b):" + NL + "    return a - b" + NL
ADD_FIXED = "def add(a, b):" + NL + "    return sum((a, b))" + NL
NEG_BROKEN = "def neg(a):" + NL + "    return a" + NL
NEG_FIXED = "def neg(a):" + NL + "    return 0 - a" + NL
ADD_TEST = (NL + NL + "def test_add():" + NL + "    from calc import add" + NL
            + "    assert add(1, 2) == 3" + NL)
NEG_TEST = (NL + NL + "def test_neg():" + NL + "    from sign import neg" + NL
            + "    assert neg(2) == -2" + NL)
TWO = "tests/test_calc.py, tests/test_sign.py"
A_UML = chr(0xE4)


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


def a_place(where):
    (where / "tests").mkdir(parents=True)
    (where / "conftest.py").write_text("", encoding="utf-8")
    (where / "calc.py").write_text(ADD_BROKEN, encoding="utf-8")
    (where / "sign.py").write_text(NEG_BROKEN, encoding="utf-8")
    for name in ("test_calc.py", "test_sign.py"):
        (where / "tests" / name).write_text(START_TEST, encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")
    return snapshot.take(where)


def add_tests(where, add=ADD_TEST, neg=NEG_TEST):
    for name, body in (("test_calc.py", add), ("test_sign.py", neg)):
        f = where / "tests" / name
        f.write_text(f.read_text(encoding="utf-8") + body, encoding="utf-8")


@pytest.mark.parametrize("line, named", [
    ("tests/test_a.py, tests/test_b.py", "tests/test_a.py tests/test_b.py"),
    ("tests/test_a.py tests/test_b.py", "tests/test_a.py tests/test_b.py"),
    ("tests/test_a.py,tests/test_b.py", "tests/test_a.py tests/test_b.py"),
    ("`tests/test_a.py`, `tests/test_b.py::test_x`",
     "tests/test_a.py tests/test_b.py::test_x"),
    ("tests/test_a.py, tests/test_b.py, tests/test_c.py, tests/test_d.py,"
     " tests/test_e.py", "tests/test_a.py tests/test_b.py tests/test_c.py"
     " tests/test_d.py tests/test_e.py"),
    ("tests\\test_a.py, tests\\test_b.py", "tests\\test_a.py tests\\test_b.py"),
    ("tests/test_" + A_UML + ".py, tests/test_b.py",
     "tests/test_" + A_UML + ".py tests/test_b.py"),
], ids=["commas", "spaces", "a comma with no space", "backquoted, a file and"
        " an id", "five files", "windows separators", "a non-ascii name"])
def test_a_test_line_naming_several_tests_is_read(line, named):
    assert redtest_gate.read_test("TEST: " + line + NL) == (named, "", "")


@pytest.mark.parametrize("line, named, name", [
    ("tests/test_a.py", "tests/test_a.py", ""),
    ("tests/test_a.py, test_x", "tests/test_a.py::test_x", "test_x"),
    ("tests/test_a.py::test_x[a,b]", "tests/test_a.py::test_x[a,b]", ""),
    ("tests/test_a.py::test_x[1.5,2.5]", "tests/test_a.py::test_x[1.5,2.5]",
     ""),
], ids=["one file", "a file and a name", "a parameter id with a comma",
        "a parameter id with numbers and a comma"])
def test_a_test_line_naming_one_test_reads_as_before(line, named, name):
    assert redtest_gate.read_test("TEST: " + line + NL) == (named, name, "")


@pytest.mark.parametrize("line", [
    "tests/test_a.py and tests/test_b.py",
    "tests/test_a.py, the crlf one",
    "test_x, test_y",
])
def test_a_line_that_names_no_tests_is_refused_naming_the_forms(line):
    named, _, why = redtest_gate.read_test("TEST: " + line + NL)
    assert named == ""
    assert why == ("cannot read " + repr(line) + " as a test: "
                   + redtest_gate.FORMS)
    assert "several" in why and "file::name" in why


def red_gate(where, start):
    return gates.build({"gate": "red-test", "red": True, "command": PYTEST},
                       where=str(where), start=start)


def test_each_test_named_is_run_red_alone(tmp_path):
    start = a_place(tmp_path)
    add_tests(tmp_path)
    r = red_gate(tmp_path, start).run("FAILS: x" + NL + "TEST: " + TWO + NL)
    assert r, r.detail
    assert r.detail.startswith("red, exit 1")
    assert "each of the 2 tests named run alone" in r.detail
    assert r.named == ["tests/test_calc.py::test_add",
                       "tests/test_sign.py::test_neg"]


def test_a_named_test_that_passes_alone_is_not_red_though_the_other_fails(
        tmp_path):
    start = a_place(tmp_path)
    add_tests(tmp_path, neg=NL + NL + "def test_neg():" + NL
              + "    assert True" + NL)
    r = red_gate(tmp_path, start).run("FAILS: x" + NL + "TEST: " + TWO + NL)
    assert not r
    assert r.detail == ("tests/test_sign.py: the test passed before the"
                        " patch")


def test_a_named_file_never_written_is_not_red(tmp_path):
    start = a_place(tmp_path)
    add_tests(tmp_path)
    r = red_gate(tmp_path, start).run(
        "FAILS: x" + NL + "TEST: tests/test_calc.py, tests/test_gone.py" + NL)
    assert not r
    assert "tests/test_gone.py is not in" in r.detail


def test_one_named_test_runs_once_as_before(tmp_path):
    start = a_place(tmp_path)
    add_tests(tmp_path)
    r = red_gate(tmp_path, start).run(
        "FAILS: x" + NL + "TEST: tests/test_calc.py" + NL)
    assert r, r.detail
    assert r.detail == ("red, exit 1 (tests/test_calc.py::test_add: the tests"
                        " the step added to tests/test_calc.py, which also"
                        " holds tests the run started with)")


def run_shipped(tmp_path, monkeypatch, worker, patcher):
    project = tmp_path / "project"
    a_place(project)
    asked = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        asked.append(step)
        if step == "worker.md":
            add_tests(project)
        if step == "patcher.md":
            (project / "calc.py").write_text(ADD_FIXED, encoding="utf-8")
            (project / "sign.py").write_text(NEG_FIXED, encoding="utf-8")
        if step == RETRO:
            return fake_provider.NOTHING_TO_KEEP, False
        return {"worker.md": worker, "patcher.md": patcher}.get(step, ""), \
            False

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
        "--workdir", "project", "--task", "1. add(1, 2) returns -1" + NL
        + "2. neg(2) returns 2"])
    engine.main()
    folder = next(p for p in (tmp_path / "runs").iterdir()
                  if (p / "steps.jsonl").exists())
    return asked, folder


def test_the_shipped_fix_flow_takes_two_red_tests_in_two_files(tmp_path,
                                                              monkeypatch):
    asked, folder = run_shipped(
        tmp_path, monkeypatch,
        "FAILS: assert -1 == 3; assert 2 == -2" + NL + "TEST: " + TWO + NL,
        "TEST: " + TWO + NL + "both fixed")
    written = (folder / "gates.md").read_text(encoding="utf-8")
    assert asked == ["worker.md", "patcher.md", "acceptance.md", RETRO], \
        written
    worker = written.split("## patcher.md")[0]
    assert "PASS red-test - red, exit 1, each of the 2 tests named run" \
        " alone" in worker
    assert "FAIL " not in written
    proof = json.loads((folder / "red-proof.json").read_text(
        encoding="utf-8"))["proof"]
    assert sorted(proof["tests"]) == ["tests/test_calc.py",
                                      "tests/test_sign.py"]
    top = (folder / "handoff.md").read_text(encoding="utf-8").split(NL)
    assert top[0].partition(": ")[2].partition(" - ")[0] == "done", top[0]
    assert any(l.startswith("changed: ") and " file" in l
               for l in top[:6]), top[:6]
