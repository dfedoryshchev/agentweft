import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft import runner
from agentweft.guardrails.gates import redfirst_gate
from agentweft.providers import fake_provider
from agentweft.roles import resolver
from agentweft.runner import engine, prompts, resume, state

from conftest import link_folder

NL = chr(10)
FLOWS = Path(__file__).resolve().parent.parent / "flows"
# the shipped flow looks back after every leg that ends, once, last
RETRO = "retro.md"

BUGGY = "def add(a, b):" + NL + "    return a - b" + NL
FIXED = "def add(a, b):" + NL + "    return a + b" + NL
WITH_ADD_ALL = FIXED + NL + NL + "def add_all(xs):" + NL + "    return sum(xs)" + NL
RED_TEST = ("from calc import add" + NL + NL + NL + "def test_add():" + NL
            + "    assert add(1, 2) == 3" + NL)
GUARD = ("from calc import add" + NL + NL + NL + "def test_zero():" + NL
         + "    assert add(0, 0) == 0" + NL)
NEEDS_ADD_ALL = ("def test_add_all():" + NL + "    from calc import add_all"
                 + NL + NL + "    assert add_all([1, 2]) == 3" + NL)
WORKER_SAID = "FAILS: assert -1 == 3" + NL + "TEST: tests/test_calc.py" + NL
MODES = ["no commits", "steps commit"]


def git(where, *args):
    return subprocess.run(["git", "-C", str(where)] + list(args),
                          capture_output=True, text=True, check=True).stdout


def a_repo(where, old="def test_old():" + NL + "    assert True" + NL):
    where.mkdir(parents=True)
    git(where, "init", "-q")
    git(where, "config", "user.email", "t@t")
    git(where, "config", "user.name", "t")
    (where / "calc.py").write_text(BUGGY, encoding="utf-8")
    (where / "tests").mkdir()
    (where / "tests" / "test_old.py").write_text(old, encoding="utf-8")
    git(where, "add", ".")
    git(where, "commit", "-qm", "start")
    return where


def write(place, rel, text, mode, message):
    (place / rel).write_text(text, encoding="utf-8")
    if mode == "steps commit":
        git(place, "add", rel)
        git(place, "commit", "-qm", message)


def started(place):
    fm = runner.config("fix-with-test")
    by_role = resolver.resolve(fm.raw, runner.flow_path("fix-with-test"))
    run = runner.Run("fix-with-test", fm, by_role, workdir=str(place))
    assert getattr(run, "start", None) is not None, \
        "the run took no snapshot of the place it started in"
    return run


def replayed(run, worker_said=WORKER_SAID, answer="patched it"):
    run.produced["worker.md"] = worker_said
    found = [g for g in run.gates_for("patcher.md") if g.name == "red-first"]
    assert found, "fix-with-test's patcher has no red-first gate"
    return found[0].run(answer)


def replays_left(place):
    return [l for l in git(place, "worktree", "list", "--porcelain").split(NL)
            if l.startswith("worktree ") and "agentweft-replay-" in l]


@pytest.mark.parametrize("mode", MODES)
def test_a_new_test_red_without_the_fix_and_green_with_it_passes(tmp_path,
                                                                 mode):
    place = a_repo(tmp_path / "repo")
    run = started(place)
    write(place, "tests/test_calc.py", RED_TEST, mode, "a failing test")
    write(place, "calc.py", FIXED, mode, "the fix")
    r = replayed(run)
    assert r, r.detail
    assert r.tests == [{"test": "tests/test_calc.py::test_add",
                        "before": "red", "kind": "assertion", "red_on": "assertion",
                        "after": "green"}]
    assert "red without the fix" in r.detail


@pytest.mark.parametrize("mode", MODES)
def test_a_new_test_that_passes_without_the_fix_fails_the_gate(tmp_path,
                                                               mode):
    place = a_repo(tmp_path / "repo")
    run = started(place)
    write(place, "tests/test_calc.py", GUARD, mode, "a test")
    write(place, "calc.py", FIXED, mode, "the fix")
    r = replayed(run)
    assert not r
    assert "passes without the fix" in r.detail
    assert [t["before"] for t in r.tests] == ["green"]


def test_a_test_importing_a_name_the_fix_adds_is_red(tmp_path):
    """add_all is not in calc.py at the start and is there now: the
    ImportError without the fix is the missing feature, whatever the red
    step's FAILS: line says."""
    place = a_repo(tmp_path / "repo")
    run = started(place)
    write(place, "tests/test_calc.py", NEEDS_ADD_ALL, "no commits", "")
    write(place, "calc.py", WITH_ADD_ALL, "no commits", "")
    r = replayed(run)
    assert r, r.detail
    assert r.tests[0]["before"] == "red"
    assert r.tests[0]["kind"] == "ImportError"
    assert r.tests[0]["red_on"] == "missing name"
    assert redfirst_gate.said_of(r.tests[0]).startswith(
        "tests/test_calc.py::test_add_all: red without the fix on a missing"
        " name (ImportError), green with it")


CALLS_ADD_ALL = ("import calc" + NL + NL + NL + "def test_add_all():" + NL
                 + "    assert calc.add_all([1, 2]) == 3" + NL)


@pytest.mark.parametrize("test, kind, on", [
    (RED_TEST, "assertion", "assertion"),
    (CALLS_ADD_ALL, "AttributeError", "missing name")])
def test_the_red_proof_says_what_each_red_test_failed_on(tmp_path, test, kind,
                                                         on):
    place = a_repo(tmp_path / "repo")
    run = started(place)
    write(place, "tests/test_calc.py", test, "no commits", "")
    write(place, "calc.py", WITH_ADD_ALL, "no commits", "")
    r = replayed(run)
    assert r, r.detail
    assert (r.tests[0]["kind"], r.tests[0]["red_on"]) == (kind, on)


FINDS = ("def find(xs, x):" + NL + "    return None" + NL + NL + NL
         + "class Box(object):" + NL + "    def get(self):" + NL
         + "        return 1" + NL)
FOUND = ("def find(xs, x):" + NL + "    return Box() if x in xs else None"
         + NL + NL + NL + "class Box(object):" + NL + "    def get(self):"
         + NL + "        return 1" + NL + NL + "    def size(self):" + NL
         + "        return 2" + NL)
ON_NONE = ("from calc import find" + NL + NL + NL + "def test_find():" + NL
           + "    assert find([1], 1).get() == 1" + NL)
ON_A_METHOD_ADDED = ("from calc import Box" + NL + NL + NL
                     + "def test_size():" + NL
                     + "    assert Box().size() == 2" + NL)


@pytest.mark.parametrize("test, on", [
    (ON_NONE, "error"), (ON_A_METHOD_ADDED, "missing name")])
def test_an_attribute_error_is_a_missing_name_only_for_one_the_fix_adds(
        tmp_path, test, on):
    place = a_repo(tmp_path / "repo")
    (place / "calc.py").write_text(FINDS, encoding="utf-8")
    git(place, "commit", "-qam", "finds")
    run = started(place)
    write(place, "tests/test_calc.py", test, "no commits", "")
    write(place, "calc.py", FOUND, "no commits", "")
    r = replayed(run)
    assert r, r.detail
    assert (r.tests[0]["kind"], r.tests[0]["red_on"]) == ("AttributeError",
                                                         on)


def test_an_attribute_on_none_is_never_a_missing_name(tmp_path):
    for where in ("start", "now"):
        (tmp_path / where).mkdir()
    (tmp_path / "now" / "calc.py").write_text(
        "def get():" + NL + "    return 1" + NL, encoding="utf-8")
    said = "E   AttributeError: 'NoneType' object has no attribute 'get'"
    assert redfirst_gate.attribute_added(said, tmp_path / "start",
                                         tmp_path / "now") is False
    assert redfirst_gate.attribute_added(said.replace("NoneType", "Box"),
                                         tmp_path / "start",
                                         tmp_path / "now") is True
    assert redfirst_gate.red_on("AttributeError", False) == "error"
    assert redfirst_gate.red_on("AttributeError", True) == "missing name"


MISSPELT = ("def test_add():" + NL + "    from calc import ad" + NL + NL
            + "    assert ad(1, 2) == 3" + NL)


@pytest.mark.parametrize("worker_said,answer", [
    ("FAILS: ImportError: cannot import name 'ad'" + NL
     + "TEST: tests/test_calc.py" + NL, "patched it"),
    (WORKER_SAID, "FAILS: ImportError" + NL + "patched it" + NL)])
def test_a_misspelt_import_of_a_name_there_at_start_stays_error(
        tmp_path, worker_said, answer):
    """add was there at the start and ad is in neither tree: a broken test,
    and no step's FAILS: line makes it red."""
    place = a_repo(tmp_path / "repo")
    run = started(place)
    write(place, "tests/test_calc.py", MISSPELT, "no commits", "")
    write(place, "calc.py", FIXED, "no commits", "")
    r = replayed(run, worker_said=worker_said, answer=answer)
    assert not r
    assert r.tests[0]["before"] == "error"
    assert r.tests[0]["kind"] == "ImportError"


def test_a_missing_module_the_fix_adds_as_a_new_file_is_red(tmp_path):
    place = a_repo(tmp_path / "repo")
    run = started(place)
    write(place, "tests/test_calc.py", "def test_double():" + NL
          + "    from mathx import double" + NL + NL
          + "    assert double(2) == 4" + NL, "no commits", "")
    write(place, "mathx.py", "def double(x):" + NL + "    return x * 2" + NL,
          "no commits", "")
    r = replayed(run)
    assert r, r.detail
    assert r.tests[0]["before"] == "red"
    assert r.tests[0]["kind"] == "ModuleNotFoundError"


def test_an_import_error_naming_nothing_in_the_test_stays_error(tmp_path):
    place = a_repo(tmp_path / "repo")
    run = started(place)
    write(place, "tests/test_calc.py", "from calc import add" + NL + NL + NL
          + "def test_add():" + NL + "    raise ImportError('backend gone')"
          + NL, "no commits", "")
    write(place, "calc.py", FIXED, "no commits", "")
    r = replayed(run)
    assert not r
    assert r.tests[0]["before"] == "error"
    assert r.tests[0]["kind"] == "ImportError"


@pytest.mark.parametrize("at_start,more", [
    ("def add(a, b):" + NL + "    return a + bb" + NL, {}),
    ("def add(a, b):" + NL + "    raise ImportError('backend gone')" + NL, {}),
    ("from mathx import doubel" + NL + NL + NL + FIXED,
     {"mathx.py": "def double(x):" + NL + "    return x * 2" + NL}),
    ("def add(a, b):" + NL + "    from mathx import doubel" + NL
     + "    return a + b" + NL,
     {"mathx.py": "def double(x):" + NL + "    return x * 2" + NL})],
    ids=["a name error in a function", "an import error naming nothing",
         "a broken import at the top", "a broken import in a function"])
def test_an_import_or_name_error_the_product_raises_is_red(tmp_path,
                                                           at_start, more):
    """the name is missing from both trees, but the product raised the
    error: the unfixed code fails, which is the bug the fix removes."""
    place = a_repo(tmp_path / "repo")
    (place / "calc.py").write_text(at_start, encoding="utf-8")
    for rel, text in more.items():
        (place / rel).write_text(text, encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-qm", "broken")
    run = started(place)
    write(place, "tests/test_calc.py", RED_TEST, "no commits", "")
    write(place, "calc.py", FIXED, "no commits", "")
    r = replayed(run, worker_said="FAILS: NameError: name 'bb' is not defined"
                 + NL + "TEST: tests/test_calc.py" + NL)
    assert r, r.detail
    assert r.tests[0]["before"] == "red"
    assert r.tests[0]["kind"] in ("NameError", "ImportError")


def test_a_product_error_the_fix_leaves_in_place_still_fails(tmp_path):
    place = a_repo(tmp_path / "repo")
    typo = "def add(a, b):" + NL + "    return a + bb" + NL
    (place / "calc.py").write_text(typo, encoding="utf-8")
    git(place, "commit", "-qam", "typo")
    run = started(place)
    write(place, "tests/test_calc.py", RED_TEST, "no commits", "")
    write(place, "calc.py", typo + NL + "# touched" + NL, "no commits", "")
    r = replayed(run)
    assert not r
    assert r.tests[0]["before"] == "red"
    assert "does not pass with the fix" in r.detail


def two_trees(tmp_path, at_start, now):
    start, place = tmp_path / "start", tmp_path / "now"
    for where, text in ((start, at_start), (place, now)):
        where.mkdir()
        git(where, "init", "-q")
        (where / "calc.py").write_text(text, encoding="utf-8")
    return start, place


@pytest.mark.parametrize("said,at_start,now,adds", [
    ("E   NameError: name 'add_all' is not defined", FIXED, WITH_ADD_ALL,
     True),
    ("E   NameError: name 'add' is not defined", FIXED, WITH_ADD_ALL, False),
    ("E   ImportError: cannot import name 'add' from 'calc' (/x/calc.py)",
     BUGGY, FIXED, False),
    ("E   ModuleNotFoundError: No module named 'calc'", "", "", False),
    ("E   ModuleNotFoundError: No module named 'numpy'", FIXED, FIXED, False),
    ("E   ImportError: backend gone", FIXED, WITH_ADD_ALL, False)])
def test_a_missing_name_is_one_the_fix_adds_only_if_new_since_the_start(
        tmp_path, said, at_start, now, adds):
    from agentweft.guardrails.gates.redfirst_gate import fix_adds
    start, place = two_trees(tmp_path, at_start, now)
    assert fix_adds(said, start, place) is adds


LONG = ("    def test_add():" + NL + ">       assert add(1, 2) == 3" + NL + NL
        + "tests" + "\\" + "test_calc.py:5: " + NL + "_ _ _ _" + NL + NL
        + "    def add(a, b):" + NL + ">       return a + bb" + NL
        + "E       NameError: name 'bb' is not defined" + NL + NL
        + "pkg" + "\\" + chr(0xe9) + "t" + chr(0xe9) + ".py:2: NameError" + NL)
SHORT = ("Traceback:" + NL + "{stdlib}:88: in import_module" + NL
         + "    return _bootstrap._gcd_import(name, package, level)" + NL
         + "tests/test_calc.py:1: in <module>" + NL
         + "    from calc import add" + NL + "{last}:1: in <module>" + NL
         + "    from mathx import doubel" + NL
         + "E   ImportError: cannot import name 'doubel' from 'mathx'" + NL)
NATIVE = ("Traceback (most recent call last):" + NL
          + '  File "{place}/tests/test_calc.py", line 5, in test_add' + NL
          + "    assert add(1, 2) == 3" + NL
          + '  File "<string>", line 1, in <module>' + NL
          + "NameError: name 'bb' is not defined" + NL)


@pytest.mark.parametrize("output,last,raised", [
    (LONG, "", "pkg/" + chr(0xe9) + "t" + chr(0xe9) + ".py"),
    (SHORT, "calc.py", "calc.py"),
    (SHORT, "tests/test_calc.py", "tests/test_calc.py"),
    (SHORT, "{place}/.venv/lib/site-packages/thing.py", "tests/test_calc.py"),
    (SHORT, "{outside}/elsewhere.py", "tests/test_calc.py"),
    (NATIVE, "", "tests/test_calc.py"),
    ("E   NameError: name 'bb' is not defined" + NL, "", None)],
    ids=["long, windows separators, non-ascii", "short, product",
         "short, test", "short, installed package skipped",
         "short, outside the repo skipped", "native, frame outside skipped",
         "no frame"])
def test_an_error_is_placed_at_its_innermost_frame_in_the_repo(
        tmp_path, output, last, raised):
    from agentweft.guardrails.gates.redfirst_gate import raised_in
    place = a_repo(tmp_path / "repo")
    stdlib = str(Path(sys.base_prefix) / "Lib" / "importlib" / "__init__.py")
    said = output.replace("{last}", last).replace("{stdlib}", stdlib) \
        .replace("{place}", str(place)).replace("{outside}", str(tmp_path))
    assert raised_in(said, place) == raised


@pytest.mark.parametrize("output,last,raised", [
    (SHORT, "calc.py", "calc.py"),
    (NATIVE, "", "tests/test_calc.py")],
    ids=["short, relative frame", "native, absolute frame"])
def test_an_error_is_placed_in_a_repo_reached_through_a_link(
        tmp_path, output, last, raised):
    from agentweft.guardrails.gates.redfirst_gate import raised_in
    place = a_repo(tmp_path / "repo")
    linked = link_folder(tmp_path / "linked", place)
    stdlib = str(Path(sys.base_prefix) / "Lib" / "importlib" / "__init__.py")
    said = output.replace("{last}", last).replace("{stdlib}", stdlib) \
        .replace("{place}", str(linked))
    assert raised_in(said, linked) == raised


def test_a_temporary_checkout_is_handed_out_by_its_real_path(tmp_path,
                                                             monkeypatch):
    import tempfile

    from agentweft.guardrails import worktree
    place = a_repo(tmp_path / "repo")
    real = tmp_path / "real-tmp"
    real.mkdir()
    monkeypatch.setattr(tempfile, "tempdir",
                        str(link_folder(tmp_path / "linked-tmp", real)))
    with worktree.temporary(place, git(place, "rev-parse", "HEAD").strip()) \
            as tree:
        assert str(tree) == os.path.realpath(str(tree))
        assert (tree / "calc.py").is_file()
    assert not list(real.iterdir())


def test_a_killed_run_leaves_no_worktree_after_the_next_start(tmp_path):
    place = a_repo(tmp_path / "repo")
    left = tmp_path / "agentweft-replay-killed"
    git(place, "worktree", "add", "--detach", str(left), "HEAD")
    own = tmp_path / "someone-elses"
    git(place, "worktree", "add", "--detach", str(own), "HEAD")
    assert replays_left(place)
    started(place)
    assert replays_left(place) == []
    assert not left.exists()
    assert own.exists(), "a worktree the run did not make was removed"


def test_the_replay_leaves_no_worktree_and_the_place_as_it_was(tmp_path):
    place = a_repo(tmp_path / "repo")
    run = started(place)
    write(place, "tests/test_calc.py", RED_TEST, "no commits", "")
    write(place, "calc.py", FIXED, "no commits", "")
    status = git(place, "status", "--porcelain")
    head = git(place, "rev-parse", "HEAD")
    assert replayed(run)
    assert replays_left(place) == []
    assert git(place, "status", "--porcelain") == status
    assert git(place, "rev-parse", "HEAD") == head
    assert git(place, "stash", "list") == ""
    assert (place / "calc.py").read_text(encoding="utf-8") == FIXED


def test_a_fix_with_no_new_test_fails(tmp_path):
    place = a_repo(tmp_path / "repo")
    run = started(place)
    write(place, "calc.py", FIXED, "no commits", "")
    r = replayed(run)
    assert not r
    assert "no test was added or changed" in r.detail


def test_a_failing_old_test_in_the_same_file_does_not_make_a_new_one_red(
        tmp_path):
    """run as a file, the old test's failure would read as the new one's."""
    old = "def test_old():" + NL + "    assert False" + NL
    place = a_repo(tmp_path / "repo", old=old)
    run = started(place)
    write(place, "tests/test_old.py", GUARD + NL + NL + old, "no commits", "")
    write(place, "calc.py", FIXED, "no commits", "")
    r = replayed(run, worker_said="FAILS: x" + NL + "TEST: tests/test_old.py")
    assert not r
    assert [t["test"] for t in r.tests] == ["tests/test_old.py::test_zero"]
    assert r.tests[0]["before"] == "green"


def test_a_place_outside_git_passes_saying_it_was_not_replayed(tmp_path):
    place = tmp_path / "plain"
    place.mkdir()
    run = started(place)
    r = replayed(run)
    assert r, r.detail
    assert r.detail.startswith("not replayed")


def a_flow_run(tmp_path, monkeypatch, place, mode, verify="off",
               test=RED_TEST, fixed=FIXED):
    """the shipped fix-with-test on the fake provider, each step writing what
    a model would, and committing it when the steps commit."""
    flows = tmp_path / "flows"
    shutil.copytree(FLOWS / "fix-with-test", flows / "fix-with-test")
    yml = flows / "fix-with-test" / "flow.yaml"
    yml.write_text(yml.read_text(encoding="utf-8").replace(
        'verify: "off"', "verify: " + verify) + "provider:" + NL
        + "  provider: fake" + NL, encoding="utf-8")
    prompts_seen = {}
    answers = {
        "worker.md": WORKER_SAID,
        "patcher.md": "TEST: tests/test_calc.py" + NL + "patched it" + NL,
        "verify.md": "PASS the patch is the smallest thing" + NL,
        RETRO: fake_provider.NOTHING_TO_KEEP}

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        prompts_seen[step] = prompt
        if step == "worker.md":
            write(place, "tests/test_calc.py", test, mode, "a test")
        if step == "patcher.md":
            write(place, "calc.py", fixed, mode, "the fix")
        return answers[step], False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(flows)])
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.setattr(sys, "argv", ["run.py", "fix-with-test", "--force",
                                      "--workdir", str(place),
                                      "--task", "add(1, 2) returns -1"])
    return prompts_seen


@pytest.mark.parametrize("mode", MODES)
def test_a_correct_fix_gets_its_red_first_proof_from_the_gate_record(
        tmp_path, monkeypatch, mode):
    """a correct fix, with the judge switched on: the runner shows the red
    and hands it on, and the handoff reads it from the gate record."""
    place = a_repo(tmp_path / "repo")
    seen = a_flow_run(tmp_path, monkeypatch, place, mode, verify="judge")
    engine.main()
    folder = [p for p in state.RUNS.iterdir() if p.is_dir()][0]
    gates_md = (folder / "gates.md").read_text(encoding="utf-8")
    assert "PASS red-first" in gates_md
    lines = [json.loads(l) for l in (folder / "steps.jsonl").read_text(
        encoding="utf-8").split(NL) if l.strip()]
    patcher = [l for l in lines if l["step"] == "patcher.md"][0]
    record = [g for g in patcher["gates"] if g["gate"] == "red-first"][0]
    assert record["tests"] == [{"test": "tests/test_calc.py::test_add",
                                "before": "red", "kind": "assertion", "red_on": "assertion",
                                "after": "green"}]
    told = seen["verify.md"]
    assert "tests/test_calc.py::test_add" in told
    assert "without the fix" in told
    handoff = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "red first: shown on patcher.md" in handoff
    assert ("- tests/test_calc.py::test_add: red without the fix (assertion),"
            " green with it") in handoff
    assert replays_left(place) == []


def test_the_handoff_counts_the_tests_red_on_a_missing_name(tmp_path,
                                                            monkeypatch):
    place = a_repo(tmp_path / "repo")
    a_flow_run(tmp_path, monkeypatch, place, "no commits",
               test=NEEDS_ADD_ALL, fixed=WITH_ADD_ALL)
    engine.main()
    folder = [p for p in state.RUNS.iterdir() if p.is_dir()][0]
    handoff = (folder / "handoff.md").read_text(encoding="utf-8")
    assert ("- tests/test_calc.py::test_add_all: red without the fix on a"
            " missing name (ImportError), green with it") in handoff
    assert ("- red on a missing name, not on an assertion: 1 of 1 red"
            " without the fix") in handoff


LOOKUP_BUGGY ="def get(d, k):" + NL + "    return d[k]" + NL
LOOKUP_FIXED = "def get(d, k):" + NL + "    return d.get(k)" + NL
LOOKUP_TEST = ("from calc import get" + NL + NL + NL + "def test_get_missing():"
               + NL + "    assert get({}, 'x') is None" + NL)


def test_a_crash_the_fix_removes_is_red(tmp_path):
    """the bug is the crash: the unfixed code raises KeyError."""
    place = a_repo(tmp_path / "repo")
    (place / "calc.py").write_text(LOOKUP_BUGGY, encoding="utf-8")
    git(place, "commit", "-qam", "lookup")
    run = started(place)
    write(place, "tests/test_calc.py", LOOKUP_TEST, "no commits", "")
    write(place, "calc.py", LOOKUP_FIXED, "no commits", "")
    r = replayed(run, worker_said="FAILS: assert" + NL
                 + "TEST: tests/test_calc.py" + NL)
    assert r, r.detail
    assert r.tests[0]["before"] == "red"
    assert r.tests[0]["kind"] == "KeyError"


def test_a_name_error_in_the_test_is_still_not_red(tmp_path):
    place = a_repo(tmp_path / "repo")
    run = started(place)
    write(place, "tests/test_calc.py", "def test_add():" + NL
          + "    assert ad(1, 2) == 3" + NL, "no commits", "")
    write(place, "calc.py", FIXED, "no commits", "")
    r = replayed(run)
    assert not r
    assert r.tests[0]["before"] == "error"
    assert r.tests[0]["kind"] == "NameError"


def test_the_replay_imports_its_own_tree_not_an_installed_one(tmp_path,
                                                              monkeypatch):
    """an editable install puts the person's src/ on sys.path, so the
    unfixed checkout would import the fixed package."""
    place = tmp_path / "repo"
    place.mkdir()
    git(place, "init", "-q")
    git(place, "config", "user.email", "t@t")
    git(place, "config", "user.name", "t")
    (place / "src" / "calcpkg").mkdir(parents=True)
    (place / "src" / "calcpkg" / "__init__.py").write_text(BUGGY,
                                                           encoding="utf-8")
    (place / "tests").mkdir()
    (place / "tests" / "test_old.py").write_text(
        "def test_old():" + NL + "    assert True" + NL, encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-qm", "start")
    monkeypatch.setenv("PYTHONPATH", str(place / "src"))
    run = started(place)
    write(place, "tests/test_calc.py", RED_TEST.replace("from calc",
                                                        "from calcpkg"),
          "no commits", "")
    write(place, "src/calcpkg/__init__.py", FIXED, "no commits", "")
    r = replayed(run)
    assert r, r.detail
    assert r.tests[0]["before"] == "red"


ADDS = ("class AddCase(BaseCase):" + NL + "    def test_add(self):" + NL
        + "        assert calc.add({0}) == self.want" + NL)
PLAIN = ("import calc" + NL + NL + NL + "class BaseCase:" + NL
         + "    want = None" + NL + NL + NL)
RUNS = NL + NL + "class TestAdd(AddCase):" + NL + "    want = {0}" + NL


def test_tests_a_class_inherits_prove_the_fix_and_are_named(tmp_path):
    """one red without the fix, one green without it, which shows nothing."""
    place = a_repo(tmp_path / "repo")
    run = started(place)
    write(place, "tests/test_calc.py", PLAIN + ADDS.format("1, 2")
          + RUNS.format(3), "no commits", "")
    write(place, "tests/test_zero.py", PLAIN + ADDS.format("0, 0")
          + RUNS.format(0), "no commits", "")
    write(place, "calc.py", FIXED, "no commits", "")
    r = replayed(run)
    assert r, r.detail
    assert "1 of 2" in r.detail
    assert "tests/test_zero.py::TestAdd::test_add" in r.detail


def test_a_shared_class_in_a_support_file_is_not_replayed_as_a_test(tmp_path):
    place = a_repo(tmp_path / "repo")
    run = started(place)
    write(place, "tests/shared.py", PLAIN, "no commits", "")
    write(place, "tests/contract.py", "import calc" + NL
          + "from shared import BaseCase" + NL + NL + NL + ADDS.format("1, 2"),
          "no commits", "")
    write(place, "tests/test_calc.py", "from contract import AddCase" + NL
          + RUNS.format(3), "no commits", "")
    write(place, "calc.py", FIXED, "no commits", "")
    r = replayed(run)
    assert r, r.detail


def test_a_unittest_case_and_a_nested_class_are_new_tests(tmp_path):
    place = a_repo(tmp_path / "repo")
    run = started(place)
    write(place, "tests/test_calc.py",
          "import unittest" + NL + NL + "from calc import add" + NL + NL + NL
          + "class AddCase(unittest.TestCase):" + NL
          + "    def test_add(self):" + NL
          + "        self.assertEqual(add(1, 2), 3)" + NL + NL + NL
          + "class TestOuter:" + NL
          + "    class TestInner:" + NL
          + "        def test_two(self):" + NL
          + "            assert add(2, 2) == 4" + NL, "no commits", "")
    write(place, "calc.py", FIXED, "no commits", "")
    r = replayed(run)
    assert r, r.detail
    assert [t["test"] for t in r.tests] == [
        "tests/test_calc.py::AddCase::test_add",
        "tests/test_calc.py::TestOuter::TestInner::test_two"]


def test_a_test_file_whose_tests_are_not_read_is_one_test(tmp_path):
    place = a_repo(tmp_path / "repo")
    run = started(place)
    write(place, "tests/test_calc.py",
          "from calc import add" + NL + NL + NL + "def _made():" + NL
          + "    def check():" + NL + "        assert add(1, 2) == 3" + NL
          + "    return check" + NL + NL + NL + "test_add = _made()" + NL,
          "no commits", "")
    write(place, "calc.py", FIXED, "no commits", "")
    r = replayed(run)
    assert r, r.detail
    assert [t["test"] for t in r.tests] == ["tests/test_calc.py"]


def test_a_post_checkout_hook_in_the_repo_never_runs(tmp_path):
    place = a_repo(tmp_path / "repo")
    marker = tmp_path / "hook-ran"
    hook = place / ".git" / "hooks" / "post-checkout"
    hook.write_text("#!/bin/sh" + NL + "echo ran > '" + marker.as_posix()
                    + "'" + NL, encoding="utf-8")
    hook.chmod(0o755)
    run = started(place)
    write(place, "tests/test_calc.py", RED_TEST, "no commits", "")
    write(place, "calc.py", FIXED, "no commits", "")
    assert replayed(run)
    assert not marker.exists()


def test_the_replay_worktree_is_locked_while_it_runs(tmp_path, monkeypatch):
    from agentweft.guardrails.gates import redfirst_gate

    place = a_repo(tmp_path / "repo")
    run = started(place)
    write(place, "tests/test_calc.py", RED_TEST, "no commits", "")
    write(place, "calc.py", FIXED, "no commits", "")
    seen = []
    real = redfirst_gate.RedFirstGate.ran

    def ran(self, *args):
        seen.append(git(place, "worktree", "list", "--porcelain"))
        return real(self, *args)

    monkeypatch.setattr(redfirst_gate.RedFirstGate, "ran", ran)
    assert replayed(run)
    assert "locked" in seen[0]


def test_a_replay_locked_by_a_live_run_survives_another_start(tmp_path):
    import os

    place = a_repo(tmp_path / "repo")
    live = tmp_path / "agentweft-replay-live"
    git(place, "worktree", "add", "--detach", str(live), "HEAD")
    git(place, "worktree", "lock", "--reason",
        "agentweft pid " + str(os.getpid()), str(live))
    started(place)
    assert live.exists()
    assert len(replays_left(place)) == 1


def test_a_replay_locked_by_a_dead_run_is_removed_at_the_next_start(tmp_path):
    place = a_repo(tmp_path / "repo")
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    dead = tmp_path / "agentweft-replay-dead"
    git(place, "worktree", "add", "--detach", str(dead), "HEAD")
    git(place, "worktree", "lock", "--reason",
        "agentweft pid " + str(gone.pid), str(dead))
    started(place)
    assert replays_left(place) == []
    assert not dead.exists()


def test_a_replay_whose_folder_went_away_fails_rather_than_crashing(
        tmp_path, monkeypatch):
    import types

    from agentweft.guardrails.gates import redfirst_gate

    place = a_repo(tmp_path / "repo")
    run = started(place)
    write(place, "tests/test_calc.py", RED_TEST, "no commits", "")
    write(place, "calc.py", FIXED, "no commits", "")

    def gone(*a, **kw):
        raise NotADirectoryError("the folder is gone")

    monkeypatch.setattr(redfirst_gate, "subprocess", types.SimpleNamespace(
        run=gone, TimeoutExpired=subprocess.TimeoutExpired))
    r = replayed(run)
    assert not r
    assert "the folder is gone" in r.detail


def test_a_resumed_run_replays_from_the_snapshot_it_started_with(
        tmp_path, monkeypatch):
    place = a_repo(tmp_path / "repo")
    a_flow_run(tmp_path, monkeypatch, place, "no commits")
    goes = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        goes.append(step)
        if step == RETRO:
            return fake_provider.NOTHING_TO_KEEP, False
        if step == "worker.md":
            write(place, "tests/test_calc.py", RED_TEST, "no commits", "")
            return WORKER_SAID, False
        if step == "patcher.md" and goes.count("patcher.md") == 1:
            return "", False
        if step == "patcher.md":
            write(place, "calc.py", FIXED, "no commits", "")
            return "TEST: tests/test_calc.py" + NL + "patched it" + NL, False
        return ("PASS a" + NL + "PASS b" + NL + "PASS c" + NL), False

    monkeypatch.setattr(engine, "call", fake_call)
    engine.main()
    [first] = [p for p in state.RUNS.iterdir() if p.is_dir()]
    monkeypatch.setattr(sys, "argv", ["run.py", "fix-with-test", "--force",
                                      "--resume", first.name])
    engine.main()
    assert goes == ["worker.md", "patcher.md", RETRO, "patcher.md",
                    "acceptance.md", RETRO]
    second = [p for p in state.RUNS.iterdir() if p.is_dir() and p != first][0]
    handoff = (second / "handoff.md").read_text(encoding="utf-8")
    assert "red first: shown on patcher.md" in handoff
    assert ("- tests/test_calc.py::test_add: red without the fix (assertion),"
            " green with it") in handoff


def test_a_resumed_run_with_no_kept_snapshot_does_not_replay(tmp_path,
                                                             monkeypatch):
    place = a_repo(tmp_path / "repo")
    a_flow_run(tmp_path, monkeypatch, place, "no commits")
    goes = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        goes.append(step)
        if step == RETRO:
            return fake_provider.NOTHING_TO_KEEP, False
        if step == "worker.md":
            write(place, "tests/test_calc.py", RED_TEST, "no commits", "")
            return WORKER_SAID, False
        return "", False

    monkeypatch.setattr(engine, "call", fake_call)
    engine.main()
    [first] = [p for p in state.RUNS.iterdir() if p.is_dir()]
    (first / "start-snapshot.json").unlink()
    monkeypatch.setattr(sys, "argv", ["run.py", "fix-with-test", "--force",
                                      "--resume", first.name])
    engine.main()
    assert goes == ["worker.md", "patcher.md", RETRO, RETRO]
    second =[p for p in state.RUNS.iterdir() if p.is_dir() and p != first][0]
    assert "no start snapshot" in (second / "why.md").read_text(
        encoding="utf-8")


@pytest.mark.parametrize("seen_by", ["an editable install", "PYTHONPATH"])
def test_code_the_place_is_installed_from_is_replayed_as_it_started(
        tmp_path, monkeypatch, seen_by):
    """a package in a folder of its own, imported from there by the
    interpreter: without the fix the checkout's copy has to be the one run."""
    place = a_repo(tmp_path / "repo")
    lib = place / "packages" / "calc" / "src"
    lib.mkdir(parents=True)
    git(place, "mv", "calc.py", "packages/calc/src/calc.py")
    git(place, "commit", "-qm", "a folder of its own")
    if seen_by == "PYTHONPATH":
        monkeypatch.setenv("PYTHONPATH", str(lib))
    else:
        site = tmp_path / "site"
        site.mkdir()
        (site / "calc_editable.pth").write_text(str(lib) + NL,
                                                encoding="utf-8")
        (site / "sitecustomize.py").write_text(
            "import site" + NL + "site.addsitedir(" + repr(str(site)) + ")"
            + NL, encoding="utf-8")
        monkeypatch.setenv("PYTHONPATH", str(site))
    run = started(place)
    (place / "tests" / "test_calc.py").write_text(RED_TEST, encoding="utf-8")
    (lib / "calc.py").write_text(FIXED, encoding="utf-8")
    r = replayed(run)
    assert r, r.detail
    assert [t["before"] for t in r.tests] == ["red"]


NEEDS_DOUBLE = ("def test_double():" + NL + "    from doubles import double"
                + NL + NL + "    assert double(2) == 4" + NL)
DOUBLE = "def double(n):" + NL + "    return n * 2" + NL


@pytest.mark.parametrize("test, adds, kind, passes", [
    (NEEDS_ADD_ALL, {"calc.py": WITH_ADD_ALL}, "ImportError", True),
    (NEEDS_DOUBLE, {"doubles.py": DOUBLE}, "ModuleNotFoundError", True),
    (MISSPELT, {"calc.py": FIXED}, "ImportError", False)],
    ids=["a name", "a module", "misspelt"])
def test_a_name_the_fix_adds_to_code_in_a_folder_of_its_own_is_red(
        tmp_path, test, adds, kind, passes):
    place = a_repo(tmp_path / "repo")
    (place / "backend").mkdir()
    git(place, "mv", "calc.py", "backend/calc.py")
    (place / "pytest.ini").write_text("[pytest]" + NL + "pythonpath = backend"
                                      + NL, encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-qm", "a folder of its own")
    run = started(place)
    (place / "tests" / "test_calc.py").write_text(test, encoding="utf-8")
    for name, text in adds.items():
        (place / "backend" / name).write_text(text, encoding="utf-8")
    r = replayed(run)
    assert bool(r) is passes, r.detail
    assert [(t["before"], t["kind"]) for t in r.tests] == [
        ("red" if passes else "error", kind)]
