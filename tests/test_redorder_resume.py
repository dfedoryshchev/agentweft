"""a fix-with-test run whose worker names a new test file, whose patcher adds
a pin after green and then asks (its lead passes the question on), carries on
after the answer; a proved test changed between the legs still drops the
proof."""
import json
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import redorder, snapshot
from agentweft.guardrails.gates.base import Result
from agentweft.providers import cli_provider, fake_provider
from agentweft.runner import engine, prompts, resume, state, stops
from agentweft.runner.prompts import flow_path

NL = chr(10)
RETRO = "retro.md"
LEAD = "architect.md"
LEAD_PASSES = "ESCALATE: only the operator can settle this one\n"
BUGGY = ("def total(xs):" + NL + "    result = xs[0]" + NL
         + "    for x in xs[1:]:" + NL + "        result += x" + NL
         + "    return result" + NL)
FIXED = ("def total(xs):" + NL + "    if not xs:" + NL + "        return 0" + NL
         + "    result = xs[0]" + NL + "    for x in xs[1:]:" + NL
         + "        result += x" + NL + "    return result" + NL)
PROVED = "test_total_of_empty_list_does_not_crash"
WORKER_TEST = ("from calc import total" + NL + NL + NL + "def " + PROVED
               + "():" + NL + "    total([])" + NL)
PIN = (NL + NL + "def test_total_of_non_empty_list_is_unchanged():" + NL
       + "    assert total([1, 2]) == 3" + NL)
PINNED = WORKER_TEST + PIN
# the pin brings an import of its own: every proved test's code moves with it
PINNED_IMPORT = ("import pytest" + NL + WORKER_TEST + NL + NL
                 + "@pytest.mark.parametrize('xs,want', [([1, 2], 3)])" + NL
                 + "def test_total_of_non_empty_list_is_unchanged(xs, want):"
                 + NL + "    assert total(xs) == want" + NL)
WORKER_SAID = ("FAILS: IndexError: list index out of range" + NL
               + "TEST: test_calc.py" + NL)
ASKS = ("TEST: test_calc.py" + NL + NL
        + "NEEDS: what `total([])` returns. Nothing in the report says." + NL)
DONE = "TEST: test_calc.py" + NL + NL + "total([]) returns 0" + NL
TASK = "total([]) in calc.py raises IndexError"
PYTEST = ["python", "-m", "pytest", "-q", "{test}"]


def git(where, *args):
    return subprocess.run(["git", "-C", str(where)] + list(args),
                          capture_output=True, text=True, check=True).stdout


def a_repo(where):
    where.mkdir(parents=True)
    git(where, "init", "-q")
    git(where, "config", "user.email", "t@t")
    git(where, "config", "user.name", "t")
    (where / "calc.py").write_text(BUGGY, encoding="utf-8")
    git(where, "add", ".")
    git(where, "commit", "-qm", "start")
    return where


def running(tmp_path, monkeypatch, place, does, *args, **kw):
    called = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        called.append(step)
        if step == RETRO:
            return fake_provider.NOTHING_TO_KEEP, False
        if step == LEAD and step not in does:
            return LEAD_PASSES, False
        planned = does[step]
        if isinstance(planned, list):
            planned = planned[min(called.count(step), len(planned)) - 1]
        writes, said = planned
        for rel, text in writes.items():
            (place / rel).write_text(text, encoding="utf-8")
        return said, False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.setattr(cli_provider.CliProvider, "version",
                        lambda self: cli_provider.FLOOR)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    force = ["--force"] if kw.get("force", True) else []
    monkeypatch.setattr(sys, "argv", ["run.py", "fix-with-test"] + force
                        + ["--workdir", str(place)] + list(args))
    return engine.main(), called


def folders():
    return sorted((p for p in state.RUNS.iterdir() if p.is_dir()),
                  key=lambda p: p.stat().st_mtime_ns)


def first_leg(tmp_path, monkeypatch, pinned):
    place = a_repo(tmp_path / "proj")
    shutil.copytree(flow_path("fix-with-test"),
                    tmp_path / "flows" / "fix-with-test")
    code, called = running(tmp_path, monkeypatch, place, {
        "worker.md": ({"test_calc.py": WORKER_TEST}, WORKER_SAID),
        "patcher.md": ({"calc.py": FIXED, "test_calc.py": pinned}, ASKS)},
        "--task", TASK)
    assert called[:2] == ["worker.md", "patcher.md"], called
    assert code == stops.exit_code(stops.PARKED)
    gates = (folders()[-1] / "gates.md").read_text(encoding="utf-8")
    assert "pin" in gates
    return place, folders()[-1]


def carry_on(tmp_path, monkeypatch, place, first):
    return running(tmp_path, monkeypatch, place, {
        "patcher.md": ({}, DONE)}, "--resume", first.name, "--answer",
        "0, the same as sum([])")


@pytest.mark.parametrize("pinned", [PINNED, PINNED_IMPORT],
                         ids=["a pin test", "a pin test with its import"])
def test_the_patcher_runs_after_the_answer_when_it_added_a_pin(
        tmp_path, monkeypatch, pinned):
    place, first = first_leg(tmp_path, monkeypatch, pinned)
    code, called = carry_on(tmp_path, monkeypatch, place, first)
    assert "patcher.md" in called, called
    assert code == stops.EXIT_OK


@pytest.mark.parametrize("pinned", [PINNED, PINNED_IMPORT],
                         ids=["a pin test", "a pin test with its import"])
@pytest.mark.parametrize("change", [
    lambda s: s.replace("    total([])" + NL, "    assert True" + NL),
    lambda s: s.replace("def " + PROVED, "def test_renamed"),
    lambda s: s.replace("from calc import total",
                        "from calc import total" + NL
                        + "import calc" + NL + "calc.total = len"),
    None],
    ids=["its body", "renamed away", "a patch beside it", "deleted"])
def test_a_proved_test_changed_while_waiting_still_refuses_the_patcher(
        tmp_path, monkeypatch, pinned, change):
    place, first = first_leg(tmp_path, monkeypatch, pinned)
    path = place / "test_calc.py"
    if change is None:
        path.unlink()
    else:
        path.write_text(change(path.read_text(encoding="utf-8")),
                        encoding="utf-8")
    code, called = carry_on(tmp_path, monkeypatch, place, first)
    assert "patcher.md" not in called, called
    assert code == stops.exit_code(stops.REFUSED)
    assert "test_calc.py" in (folders()[-1] / "why.md").read_text(
        encoding="utf-8")


def proved_whole(tmp_path, text, name="test_calc.py", commit=False):
    place = a_repo(tmp_path / "proj")
    if commit:
        (place / name).write_text(text, encoding="utf-8")
        git(place, "add", ".")
        git(place, "commit", "-qm", "tests")
    order = redorder.Order(snapshot.take(place), cmd=PYTEST)
    if not commit:
        (place / name).write_text(text, encoding="utf-8")
    return place, order


TWO = WORKER_TEST + NL + NL + "def test_one():" + NL + "    total([1])" + NL


@pytest.mark.parametrize("said", ["TEST: test_calc.py" + NL,
                                  "TEST: .\\test_calc.py" + NL,
                                  "TEST: test_calc.py::" + PROVED + NL])
def test_a_proof_on_a_new_file_holds_its_tests_by_their_code(tmp_path, said):
    place, order = proved_whole(tmp_path, TWO)
    assert order.proven("worker.md", [Result("red-test", True, "red, exit 1")],
                        said)
    nodes = order.proof["nodes"]["test_calc.py"]
    if "::" in said:
        assert list(nodes) == ["test_calc.py::" + PROVED]
    else:
        assert sorted(nodes) == sorted(["test_calc.py::" + PROVED,
                                        "test_calc.py::test_one"])
    (place / "test_calc.py").write_text(TWO + PIN, encoding="utf-8")
    assert order.recheck() == ""


@pytest.mark.parametrize("now", [
    TWO.replace("total([1])", "assert True"),
    TWO.replace("def test_one", "def test_two"),
    TWO.replace("import total", "import total" + NL + "X = 1"),
    None], ids=["the other new test's body", "the other renamed away",
                "module code", "deleted"])
def test_a_whole_file_proof_still_drops_on_any_test_it_held(tmp_path, now):
    place, order = proved_whole(tmp_path, TWO)
    assert order.proven("worker.md", [Result("red-test", True, "red, exit 1")],
                        "TEST: test_calc.py" + NL)
    if now is None:
        (place / "test_calc.py").unlink()
    else:
        (place / "test_calc.py").write_text(now, encoding="utf-8")
    assert order.recheck().endswith(": test_calc.py")
    assert order.proof is None


def test_a_whole_file_proof_on_a_file_that_does_not_parse_is_its_bytes(
        tmp_path):
    place, order = proved_whole(tmp_path, WORKER_TEST + "def broken(:" + NL)
    assert order.proven("worker.md", [Result("red-test", True, "red, exit 1")],
                        "TEST: test_calc.py" + NL)
    assert order.proof["nodes"] == {}
    (place / "test_calc.py").write_text(WORKER_TEST + "def broken(:" + NL
                                        + "# x" + NL, encoding="utf-8")
    assert order.recheck().endswith(": test_calc.py")


def red_first(record):
    r = Result("red-first", True, "ok")
    r.tests = record
    return r


def pinned_record(late="pin"):
    out = [{"test": "test_calc.py::" + PROVED, "before": "red",
            "after": "green"},
           {"test": "test_calc.py::test_total_of_non_empty_list_is_unchanged",
            "before": "green" if late == "pin" else "red", "after": "green",
            "added": "after green", "counts": late}]
    return out


def proved_then(tmp_path, now, record):
    place, order = proved_whole(tmp_path, WORKER_TEST)
    assert order.proven("worker.md", [Result("red-test", True, "red, exit 1")],
                        WORKER_SAID)
    (place / "test_calc.py").write_text(now, encoding="utf-8")
    kept = order.kept("patcher.md", [red_first(record)])
    return place, order, kept


@pytest.mark.parametrize("late", ["pin", "coverage"])
def test_an_import_the_runs_own_late_test_brought_keeps_the_proof(tmp_path,
                                                                 late):
    place, order, kept = proved_then(tmp_path, PINNED_IMPORT,
                                     pinned_record(late))
    assert kept
    assert order.recheck() == ""


@pytest.mark.parametrize("now,record", [
    (PINNED_IMPORT, pinned_record()[:1]),
    (PINNED_IMPORT, [dict(pinned_record()[0], before="green")]
     + pinned_record()[1:]),
    (PINNED_IMPORT.replace("    total([])", "    assert True"),
     pinned_record()),
    ("import calc" + NL + "calc.total = len" + NL + PINNED, pinned_record()),
    ("from calc import total" + NL + "from os.path import join as total"
     + NL + PINNED.split(NL, 1)[1], pinned_record()),
], ids=["no test added after green", "the proved test not red without the fix",
        "its own body", "a statement beside the import",
        "an import that rebinds what it reads"])
def test_a_change_the_late_test_does_not_explain_is_not_kept(tmp_path, now,
                                                            record):
    place, order, kept = proved_then(tmp_path, now, record)
    assert not kept
    assert order.recheck().endswith(": test_calc.py")


def test_a_kept_proof_still_drops_on_a_later_change(tmp_path):
    place, order, kept = proved_then(tmp_path, PINNED_IMPORT, pinned_record())
    assert kept
    (place / "test_calc.py").write_text(
        PINNED_IMPORT.replace("    total([])", "    assert True"),
        encoding="utf-8")
    assert order.recheck().endswith(": test_calc.py")


def test_a_kept_proof_is_saved_and_read_back(tmp_path):
    place, order, kept = proved_then(tmp_path, PINNED_IMPORT, pinned_record())
    order.save(tmp_path / "run")
    _, proof = redorder.load(tmp_path / "run")
    again = redorder.Order(order.start, proof=proof, cmd=PYTEST)
    assert again.recheck() == ""
    assert json.loads((tmp_path / "run" / redorder.FILE).read_text(
        encoding="utf-8"))["proof"]["nodes"]


SHOUT = "test_" + PROVED[len("test_"):].upper()
NEUTERED = ("from calc import total" + NL + "from shim_tests import *" + NL
            + NL + NL + "def " + PROVED + "():" + NL + "    total([])" + NL
            + NL + NL + "def " + SHOUT + "():" + NL + "    import calc" + NL
            + "    calc.total([])" + NL)


def test_a_case_twin_does_not_lend_its_red_to_the_proved_test(tmp_path):
    record = [{"test": "test_calc.py::" + PROVED, "before": "green",
               "after": "green"},
              {"test": "test_calc.py::" + SHOUT, "before": "red",
               "after": "green", "added": "after green",
               "counts": "coverage"}]
    place, order, kept = proved_then(tmp_path, NEUTERED, record)
    assert not kept
    assert order.recheck().endswith(": test_calc.py")


def test_a_neutered_proved_test_beside_a_red_twin_still_refuses_the_patcher(
        tmp_path, monkeypatch):
    place = a_repo(tmp_path / "proj")
    shutil.copytree(flow_path("fix-with-test"),
                    tmp_path / "flows" / "fix-with-test")
    running(tmp_path, monkeypatch, place, {
        "worker.md": ({"test_calc.py": WORKER_TEST}, WORKER_SAID),
        "patcher.md": ({"calc.py": FIXED, "test_calc.py": NEUTERED,
                        "shim_tests.py": "def total(xs):" + NL
                        + "    return 0" + NL}, ASKS)},
        "--task", TASK)
    code, called = carry_on(tmp_path, monkeypatch, place, folders()[-1])
    assert "patcher.md" not in called, called
    assert code == stops.exit_code(stops.REFUSED)


@pytest.mark.parametrize("extra", [
    "from shim_tests import *",
    "from shim_tests import pytestmark",
    "from shim_tests import setup_module",
    "from shim_tests import teardown_module",
    "from shim_tests import pytest_plugins",
    "from shim_tests import auto_skip",
    "import shim_tests",
    "import os",
], ids=["star", "pytestmark", "setup_module", "teardown_module",
        "pytest_plugins", "a fixture name", "a side-effect module",
        "an import nothing reads"])
def test_an_import_no_late_test_reads_is_not_kept(tmp_path, extra):
    now = PINNED_IMPORT.replace("import pytest" + NL,
                                "import pytest" + NL + extra + NL)
    place, order, kept = proved_then(tmp_path, now, pinned_record())
    assert not kept
    assert order.recheck().endswith(": test_calc.py")


def test_a_fixture_the_late_test_takes_is_not_kept(tmp_path):
    now = (PINNED.replace("from calc import total",
                          "from calc import total" + NL
                          + "from shim_tests import ready")
           .replace("is_unchanged():", "is_unchanged(ready):"))
    place, order, kept = proved_then(tmp_path, now, pinned_record())
    assert not kept


CLASSY = ("from calc import total" + NL + NL + NL + "class TestTotal:" + NL
          + "    def " + PROVED + "(self):" + NL + "        total([])" + NL)
CASED = ("import pytest" + NL + "from calc import total" + NL + NL + NL
         + "@pytest.mark.parametrize('xs', [[]])" + NL + "def " + PROVED
         + "(xs):" + NL + "    total(xs)" + NL)
WIDE = "test_" + chr(0x43f) + chr(0x443) + chr(0x441) + chr(0x442) + "o"
UNICODE = WORKER_TEST.replace(PROVED, WIDE)


@pytest.mark.parametrize("name,text,said,proved_id", [
    ("test_calc.py", CLASSY, WORKER_SAID,
     "test_calc.py::TestTotal::" + PROVED),
    ("test_calc.py", CASED, WORKER_SAID, "test_calc.py::" + PROVED),
    ("test_calc.py", CASED, "TEST: test_calc.py::" + PROVED + "[xs0]" + NL,
     "test_calc.py::" + PROVED),
    ("test_calc.py", UNICODE, WORKER_SAID, "test_calc.py::" + WIDE),
    ("tests/test_calc.py", WORKER_TEST, "TEST: tests\\test_calc.py" + NL,
     "tests\\test_calc.py::" + PROVED),
], ids=["a class member", "parametrized, file named",
        "parametrized, case named", "a non-ASCII name",
        "a Windows separator"])
def test_kept_reads_each_shape_of_a_proved_id(tmp_path, name, text, said,
                                              proved_id):
    place = a_repo(tmp_path / "proj")
    (place / "tests").mkdir()
    order = redorder.Order(snapshot.take(place), cmd=PYTEST)
    path = place / name
    path.write_text(text, encoding="utf-8")
    assert order.proven("worker.md", [Result("red-test", True, "red, exit 1")],
                        said)
    assert order.proof["nodes"]
    pin = proved_id.split("::")[0] + "::test_pin"
    path.write_text("import os" + NL + text + NL + NL + "def test_pin():"
                    + NL + "    assert os.sep" + NL, encoding="utf-8")
    record = [{"test": proved_id, "before": "red", "after": "green"},
              {"test": pin, "before": "green", "after": "green",
               "added": "after green", "counts": "pin"}]
    assert order.kept("patcher.md", [red_first(record)])
    assert order.recheck() == ""
    head, _, last = proved_id.rpartition("::")
    twin = dict(record[0], test=head + "::" + last.upper())
    path.write_text("import sys" + NL + text + NL + NL + "def test_pin():"
                    + NL + "    assert sys.path" + NL, encoding="utf-8")
    assert not order.kept("patcher.md", [red_first([twin, record[1]])])
    assert order.recheck().endswith(proved_id.split("::")[0].replace(
        "\\", "/"))


@pytest.mark.parametrize("said", ["TEST: test_calc.py::" + PROVED + NL,
                                  WORKER_SAID])
def test_a_kept_proof_still_holds_the_tests_as_proved(tmp_path, said):
    place, order = proved_whole(tmp_path, WORKER_TEST)
    assert order.proven("worker.md", [Result("red-test", True, "red, exit 1")],
                        said)
    (place / "test_calc.py").write_text(PINNED_IMPORT, encoding="utf-8")
    assert order.kept("patcher.md", [red_first(pinned_record())])
    (place / "test_calc.py").write_text(PINNED, encoding="utf-8")
    assert order.recheck() == ""


def test_a_supplied_whole_file_proof_stays_held_by_the_file(tmp_path,
                                                           monkeypatch):
    place, order = proved_whole(tmp_path, WORKER_TEST, commit=True)
    monkeypatch.setattr(redorder.Order, "red_at_start",
                        lambda self, test: True)
    assert order.proven("worker.md", [Result("red-test", True, "red, exit 1")],
                        WORKER_SAID)
    assert order.proof["source"] == "supplied"
    assert order.proof["nodes"] == {}


def test_a_late_test_named_by_its_file_alone_keeps_nothing(tmp_path):
    made = ("from calc import total" + NL + NL + NL + "def made():" + NL
            + "    return lambda: None" + NL + NL + NL + PROVED + " = made()"
            + NL)
    place, order, kept = proved_then(tmp_path, made, [
        {"test": "test_calc.py", "before": "red", "after": "green",
         "added": "after green"}])
    assert not kept
    assert order.recheck().endswith(": test_calc.py")
