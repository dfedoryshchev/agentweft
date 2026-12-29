import json
import sys

import pytest

sys.path.insert(0, ".")
from agentweft import runner
from agentweft.guardrails import gates
from agentweft.guardrails.gates.base import OBSERVED
from agentweft.roles import resolver
from agentweft.runner import engine, prompts, resume, state

NL = chr(10)


def test_red_is_the_default_and_passes_on_a_fails_line():
    g = gates.build({"gate": "red-test"})
    r = g.run("wrote the test\nFAILS: KeyError: 'id'")
    assert r
    assert r.detail.startswith("red")


def test_red_fails_when_the_output_has_no_marker():
    g = gates.build({"gate": "red-test", "red": True})
    r = g.run("wrote the test, it fails on the old code")
    assert not r
    assert "no FAILS: line" in r.detail


def test_green_fails_when_the_marker_is_still_there():
    g = gates.build({"gate": "red-test", "red": False})
    r = g.run("patched it\nFAILS: KeyError: 'id'")
    assert not r
    assert "still there after the patch" in r.detail


def test_green_passes_once_the_marker_is_gone():
    g = gates.build({"gate": "red-test", "red": False})
    r = g.run("patched it, 1 passed")
    assert r
    assert r.detail.startswith("green")


def test_the_marker_can_be_changed():
    g = gates.build({"gate": "red-test", "marker": "RED:"})
    assert g.run("RED: AssertionError")
    assert not g.run("FAILS: AssertionError")


def test_it_is_a_substring_match_anywhere_in_the_text():
    g = gates.build({"gate": "red-test"})
    assert g.run("the old code said FAILS: before i looked")
    assert g.run("NOTFAILS: at all")
    assert not g.run("fails: lowercase")


def test_without_a_command_the_pass_says_nothing_was_run():
    g = gates.build({"gate": "red-test"})
    r = g.run("FAILS: this test was never written or run")
    assert r
    assert "nothing was run" in r.detail


RUN = [sys.executable, "{test}"]
CLAIM = "FAILS: KeyError: 'id'" + NL + "TEST: test_bug.py" + NL


def a_test(where, body, name="test_bug.py"):
    (where / name).write_text(body + NL, encoding="utf-8")


def red(where, **opts):
    return gates.build(dict({"gate": "red-test", "command": RUN}, **opts),
                       where=where)


def test_a_test_that_fails_is_red(tmp_path):
    a_test(tmp_path, "raise SystemExit(1)")
    r = red(tmp_path).run(CLAIM)
    assert r
    assert "exit 1" in r.detail


def test_a_red_test_gate_quotes_the_output_from_a_line_start(tmp_path):
    a_test(tmp_path, "for n in range(30):\n    print('line %02d of what the"
                     " runner printed' % n)\nraise SystemExit(1)")
    r = red(tmp_path, expect=2).run(CLAIM)
    assert not r
    quoted = r.detail.split("wanted 2: ", 1)[1]
    assert quoted.startswith("line "), quoted
    assert quoted.endswith("line 29 of what the runner printed")
    assert len(quoted) <= 160


def test_a_test_that_passes_on_the_unpatched_code_is_not_red(tmp_path):
    a_test(tmp_path, "pass")
    r = red(tmp_path).run(CLAIM)
    assert not r
    assert "passed" in r.detail


def test_a_test_that_was_never_written_is_not_red(tmp_path):
    r = red(tmp_path).run(CLAIM)
    assert not r
    assert "never written" in r.detail


def test_a_claim_with_no_test_named_is_not_red(tmp_path):
    a_test(tmp_path, "raise SystemExit(1)")
    r = red(tmp_path).run("FAILS: KeyError: 'id'")
    assert not r
    assert "no TEST: line" in r.detail


def test_a_test_named_outside_the_place_is_refused(tmp_path):
    (tmp_path / "work").mkdir()
    a_test(tmp_path, "raise SystemExit(1)", "outside.py")
    r = red(tmp_path / "work").run("FAILS: x" + NL + "TEST: ../outside.py")
    assert not r
    assert "outside" in r.detail


def test_an_exit_that_is_not_a_failing_test_is_not_red(tmp_path):
    """pytest says 5 when it collected nothing and 4 when it was called
    wrong. neither is a test that ran and failed."""
    a_test(tmp_path, "raise SystemExit(5)")
    r = red(tmp_path).run(CLAIM)
    assert not r
    assert "exit 5" in r.detail


def test_expect_says_which_exit_is_a_failing_test(tmp_path):
    a_test(tmp_path, "raise SystemExit(2)")
    assert red(tmp_path, expect=2).run(CLAIM)


def test_the_claim_is_still_required_when_the_test_is_run(tmp_path):
    a_test(tmp_path, "raise SystemExit(1)")
    r = red(tmp_path).run("TEST: test_bug.py")
    assert not r
    assert "no FAILS: line" in r.detail


def test_a_node_id_is_run_as_named_once_its_file_is_there(tmp_path):
    (tmp_path / "tests").mkdir()
    a_test(tmp_path / "tests", "raise SystemExit(1)")
    seen = tmp_path / "argv.txt"
    g = gates.build({"gate": "red-test", "command": [
        sys.executable, "-c",
        "import sys; open(sys.argv[2], 'w').write(sys.argv[1]);"
        " raise SystemExit(1)", "{test}", str(seen)]}, where=tmp_path)
    r = g.run("FAILS: x" + NL + "TEST: tests/test_bug.py::test_it")
    assert r, r.detail
    assert seen.read_text() == "tests/test_bug.py::test_it"


NODE_RUN = [sys.executable, "-c", "raise SystemExit(1)", "{test}"]

EM_DASH = chr(0x2014)
EN_DASH = chr(0x2013)


def ran_as(tmp_path, line, body="def test_y():" + NL + "    assert False"):
    (tmp_path / "tests").mkdir(exist_ok=True)
    a_test(tmp_path / "tests", body, "test_x.py")
    seen = tmp_path / "argv.txt"
    if seen.exists():
        seen.unlink()
    g = gates.build({"gate": "red-test", "command": [
        sys.executable, "-c",
        "import sys; open(sys.argv[2], 'w').write(sys.argv[1]);"
        " raise SystemExit(1)", "{test}", str(seen)]}, where=tmp_path)
    r = g.run("FAILS: x" + NL + "TEST: " + line)
    return r, (seen.read_text() if seen.exists() else None)


@pytest.mark.parametrize("line", [
    "tests/test_x.py - test_y",
    "tests/test_x.py " + EM_DASH + " test_y",
    "tests/test_x.py " + EN_DASH + " test_y",
    "tests/test_x.py, test_y",
    "tests/test_x.py :: test_y",
    "test_y in tests/test_x.py",
    "`tests/test_x.py` - `test_y`",
    "tests/test_x.py::test_y",
])
def test_a_test_line_written_as_prose_runs_its_node_id(tmp_path, line):
    r, argv = ran_as(tmp_path, line)
    assert r, line + ": " + r.detail
    assert argv == "tests/test_x.py::test_y"


def test_named_test_reads_a_dash_between_the_file_and_the_name():
    assert gates.redtest_gate.named_test(
        "TEST: tests/test_x.py - test_y") == "tests/test_x.py::test_y"


def test_a_prose_name_missing_from_its_file_is_not_red(tmp_path):
    r, argv = ran_as(tmp_path, "tests/test_x.py - test_z")
    assert not r
    assert argv is None
    assert "test_z is not a test in tests/test_x.py" in r.detail


def test_a_test_line_that_reads_as_no_test_fails_quoting_it(tmp_path):
    r, argv = ran_as(tmp_path, "the one that checks the id")
    assert not r
    assert argv is None
    assert "cannot read 'the one that checks the id'" in r.detail


def test_a_node_id_with_a_class_and_parameters_is_red(tmp_path):
    a_test(tmp_path, "")
    for named in ("test_bug.py::TestIt::test_it",
                  "test_bug.py::test_it[a-b]",
                  "test_bug.py::test_it[x::y]",
                  "`test_bug.py::test_it`"):
        r = red(tmp_path, command=NODE_RUN).run(
            "FAILS: x" + NL + "TEST: " + named)
        assert r, named + ": " + r.detail


def test_a_node_id_whose_file_was_never_written_is_not_red(tmp_path):
    r = red(tmp_path).run("FAILS: x" + NL + "TEST: test_bug.py::test_it")
    assert not r
    assert "test_bug.py is not in" in r.detail
    assert "never written" in r.detail


def test_a_node_id_outside_the_place_is_refused(tmp_path):
    (tmp_path / "work").mkdir()
    a_test(tmp_path, "raise SystemExit(1)", "outside.py")
    r = red(tmp_path / "work").run(
        "FAILS: x" + NL + "TEST: ../outside.py::test_it")
    assert not r
    assert "outside" in r.detail


def test_a_node_id_naming_a_directory_is_not_a_test_file(tmp_path):
    (tmp_path / "tests").mkdir()
    r = red(tmp_path).run("FAILS: x" + NL + "TEST: tests::test_it")
    assert not r
    assert "never written" in r.detail


@pytest.mark.skipif(sys.platform != "win32",
                    reason="a backslash only separates paths on windows")
def test_a_node_id_with_windows_separators_is_red_on_windows(tmp_path):
    (tmp_path / "tests").mkdir()
    a_test(tmp_path / "tests", "")
    r = red(tmp_path, command=NODE_RUN).run(
        "FAILS: x" + NL + "TEST: tests\\test_bug.py::test_it")
    assert r, r.detail


@pytest.mark.parametrize("off", [False, "false", "False", "FALSE", "0", 0,
                                 "no", "off", " false "])
def test_red_false_in_any_spelling_wants_the_marker_gone(off):
    g = gates.build({"gate": "red-test", "red": off})
    assert g.run("patched it, 1 passed")
    r = g.run("patched it" + NL + "FAILS: KeyError: 'id'")
    assert not r
    assert "still there after the patch" in r.detail


@pytest.mark.parametrize("on", [True, "true", "True", "1", 1, "yes", "on"])
def test_red_true_in_any_spelling_wants_the_marker(on):
    g = gates.build({"gate": "red-test", "red": on})
    assert g.run("FAILS: KeyError: 'id'")
    assert not g.run("patched it, 1 passed")


@pytest.mark.parametrize("odd", ["maybe", "", None, 2, "red"])
def test_a_red_that_is_neither_true_nor_false_fails(odd):
    r = gates.build({"gate": "red-test", "red": odd}).run("FAILS: x")
    assert not r
    assert "true or false" in r.detail


def test_red_false_as_a_string_wants_exit_0(tmp_path):
    a_test(tmp_path, "pass")
    r = red(tmp_path, red="false").run("patched" + NL + "TEST: test_bug.py")
    assert r, r.detail
    assert "exit 0" in r.detail


def test_red_false_fails_on_a_test_that_is_still_red(tmp_path):
    a_test(tmp_path, "raise SystemExit(1)")
    r = red(tmp_path, red=False).run("patched" + NL + "TEST: test_bug.py")
    assert not r
    assert "wanted 0" in r.detail


def recorded(where, seen, code):
    return gates.build({"gate": "red-test", "red": False, "command": [
        sys.executable, "-c",
        "import sys; open(sys.argv[2], 'w').write(sys.argv[1]);"
        " raise SystemExit(" + str(code) + ")", "{test}", str(seen)]},
        where=where, earlier=["FAILS: x" + NL + "TEST: test_bug.py::test_it"])


def test_green_with_no_test_named_runs_the_one_an_earlier_step_named(tmp_path):
    a_test(tmp_path, "")
    seen = tmp_path / "argv.txt"
    r = recorded(tmp_path, seen, 0).run("patched it")
    assert r, r.detail
    assert seen.read_text() == "test_bug.py::test_it"


def test_green_runs_the_test_it_names_over_the_earlier_one(tmp_path):
    a_test(tmp_path, "")
    a_test(tmp_path, "", "test_other.py")
    seen = tmp_path / "argv.txt"
    r = recorded(tmp_path, seen, 0).run("patched" + NL + "TEST: test_other.py")
    assert r, r.detail
    assert seen.read_text() == "test_other.py"


def test_the_earlier_test_is_still_held_to_green(tmp_path):
    a_test(tmp_path, "")
    r = recorded(tmp_path, tmp_path / "argv.txt", 1).run("patched it")
    assert not r
    assert "wanted 0" in r.detail


def test_the_newest_earlier_step_naming_a_test_wins(tmp_path):
    a_test(tmp_path, "pass", "test_old.py")
    a_test(tmp_path, "pass", "test_new.py")
    g = gates.build({"gate": "red-test", "red": False, "command": RUN},
                    where=tmp_path,
                    earlier=["TEST: test_old.py", "TEST: test_new.py",
                             "no test named here"])
    (tmp_path / "test_old.py").unlink()
    assert g.run("patched it"), "ran test_old.py, not test_new.py"


def test_no_test_named_here_or_earlier_is_still_no_test_line(tmp_path):
    a_test(tmp_path, "pass")
    g = gates.build({"gate": "red-test", "red": False, "command": RUN},
                    where=tmp_path, earlier=["patched it", ""])
    r = g.run("patched it")
    assert not r
    assert "no TEST: line" in r.detail


def test_a_red_gate_does_not_borrow_an_earlier_test(tmp_path):
    a_test(tmp_path, "raise SystemExit(1)")
    g = gates.build({"gate": "red-test", "command": RUN}, where=tmp_path,
                    earlier=["FAILS: x" + NL + "TEST: test_bug.py"])
    r = g.run("FAILS: x")
    assert not r
    assert "no TEST: line" in r.detail


def test_a_run_hands_its_gates_what_the_earlier_steps_produced():
    fm = runner.config("fix-with-test")
    by_role = resolver.resolve(fm.raw, runner.flow_path("fix-with-test"))
    run = runner.Run("fix-with-test", fm, by_role)
    run.produced["worker.md"] = "TEST: tests/test_a.py"
    run.produced["patcher.md"] = "patched it"
    built = run.gates_for("patcher.md")
    assert built and all(g.earlier == ["TEST: tests/test_a.py"]
                         for g in built)


@pytest.mark.parametrize("answer", ["", "   ", NL + NL, " " + NL + "\t"])
@pytest.mark.parametrize("want", [True, False])
def test_an_empty_answer_is_an_answer_of_nothing(answer, want):
    r = gates.build({"gate": "red-test", "red": want}).run(answer)
    assert not r
    assert r.detail == "the step answered nothing"


def test_an_empty_answer_runs_nothing(tmp_path):
    a_test(tmp_path, "raise SystemExit(1)")
    r = red(tmp_path).run("")
    assert not r
    assert r.detail == "the step answered nothing"


def test_a_missing_runner_fails_rather_than_raising(tmp_path):
    a_test(tmp_path, "raise SystemExit(1)")
    g = gates.build({"gate": "red-test",
                     "command": ["definitely-not-a-real-binary", "{test}"]},
                    where=tmp_path)
    r = g.run(CLAIM)
    assert not r
    assert "not on PATH" in r.detail


def worker_gate():
    for s in runner.config("fix-with-test").steps:
        if s["role"] == "worker":
            return [g for g in (s.get("gates") or [])
                    if g.get("gate") == "red-test"][0]
    raise AssertionError("fix-with-test has no worker step")


def test_fix_with_test_runs_the_test_it_was_told_about():
    g = worker_gate()
    assert "pytest" in g["command"]
    assert "{test}" in g["command"]


def test_fix_with_test_asks_the_worker_to_name_the_test():
    text = (runner.flow_path("fix-with-test") / "worker.md").read_text(
        encoding="utf-8")
    assert "TEST:" in text


def a_flow(tmp_path, monkeypatch, answer):
    """a red-gated worker then a merge, on a fake call, started from tmp_path."""
    flow = tmp_path / "flows" / "red-first"
    flow.mkdir(parents=True)
    (flow / "instructions.md").write_text("red first." + NL, encoding="utf-8")
    for role in ("worker", "merge"):
        (flow / (role + ".md")).write_text("you are the " + role + "." + NL,
                                           encoding="utf-8")
    (flow / "flow.yaml").write_text(
        "name: red-first" + NL
        + "steps:" + NL
        + "  - role: worker" + NL
        + "    prompt: worker.md" + NL
        + "    gates:" + NL
        + "      - gate: red-test" + NL
        + "        command: " + json.dumps(RUN) + NL
        + "  - role: merge" + NL
        + "    prompt: merge.md" + NL
        + "journal: false" + NL
        + "provider:" + NL
        + "  provider: fake" + NL,
        encoding="utf-8")
    asked = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        asked.append(step)
        return answer, False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(state, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.setattr(sys, "argv", ["run.py", "red-first", "--force",
                                      "--workdir", "project"])
    return asked


def gates_md(tmp_path):
    return "".join((p / "gates.md").read_text(encoding="utf-8")
                   for p in (tmp_path / "runs").iterdir()
                   if (p / "gates.md").exists())


def test_a_run_goes_on_once_the_test_has_failed_in_its_workdir(tmp_path,
                                                                monkeypatch):
    (tmp_path / "project").mkdir()
    a_test(tmp_path / "project", "raise SystemExit(1)")
    asked = a_flow(tmp_path, monkeypatch, CLAIM)
    engine.main()
    assert "PASS red-test" in gates_md(tmp_path)
    assert asked == ["worker.md", "merge.md"]


def test_a_run_stops_when_the_test_already_passes(tmp_path, monkeypatch):
    (tmp_path / "project").mkdir()
    a_test(tmp_path / "project", "pass")
    asked = a_flow(tmp_path, monkeypatch, CLAIM)
    engine.main()
    assert "FAIL red-test" in gates_md(tmp_path)
    assert asked == ["worker.md", "worker.md"]


BUGGY = "def add(a, b):" + NL + "    return a - b" + NL
FIXED = "def add(a, b):" + NL + "    return a + b" + NL
ADD_TEST = ("from calc import add" + NL + NL + NL + "def test_add():" + NL
            + "    assert add(1, 2) == 3" + NL)
NAMES_IT = "FAILS: assert -1 == 3" + NL + "TEST: tests/test_calc.py" + NL


def a_started_place(tmp_path):
    import subprocess

    from agentweft.guardrails import snapshot
    place = tmp_path / "repo"
    (place / "tests").mkdir(parents=True)
    (place / "calc.py").write_text(BUGGY, encoding="utf-8")
    for args in (["init", "-q"], ["config", "user.email", "t@t"],
                 ["config", "user.name", "t"], ["add", "."],
                 ["commit", "-qm", "start"]):
        subprocess.run(["git", "-C", str(place)] + args, check=True,
                       capture_output=True)
    return place, snapshot.take(place)


def a_command_gate(place, start):
    return gates.build({"gate": "red-test", "command": [
        sys.executable, "-m", "pytest", "-q", "{test}"]}, where=str(place),
        start=start)


def test_a_red_test_is_run_without_the_product_code_written_since_the_start(
        tmp_path):
    place, start = a_started_place(tmp_path)
    (place / "calc.py").write_text(FIXED, encoding="utf-8")
    (place / "tests" / "test_calc.py").write_text(ADD_TEST, encoding="utf-8")
    r = a_command_gate(place, start).run(NAMES_IT)
    assert r, r.detail
    assert r.detail.startswith("red, exit 1")
    assert (place / "calc.py").read_text(encoding="utf-8") == FIXED


def test_a_red_test_with_the_product_as_it_started_runs_in_the_place(
        tmp_path, monkeypatch):
    from agentweft.guardrails import worktree
    place, start = a_started_place(tmp_path)
    (place / "tests" / "test_calc.py").write_text(ADD_TEST, encoding="utf-8")

    def no_checkout(*args):
        raise AssertionError("a checkout was made")

    monkeypatch.setattr(worktree, "temporary", no_checkout)
    r = a_command_gate(place, start).run(NAMES_IT)
    assert r, r.detail
    assert r.detail.startswith("red, exit 1")


@pytest.mark.skipif(sys.platform != "win32", reason="windows locks a file")
def test_a_named_test_file_another_program_holds_ends_in_a_result(tmp_path):
    import msvcrt
    import subprocess

    from agentweft.guardrails import snapshot
    place, _ = a_started_place(tmp_path)
    test = place / "tests" / "test_calc.py"
    test.write_text(ADD_TEST, encoding="utf-8")
    for args in (["add", "."], ["commit", "-qm", "a start test"]):
        subprocess.run(["git", "-C", str(place)] + args, check=True,
                       capture_output=True)
    start = snapshot.take(place)
    test.write_text(ADD_TEST + NL + NL + "def test_two():" + NL
                    + "    assert add(2, 2) == 4" + NL, encoding="utf-8")
    with open(test, "r+b") as f:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 4)
        try:
            r = a_command_gate(place, start).run(NAMES_IT)
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 4)
    assert not r and "exit 2" in r.detail


def a_patched_pytest_place(where, ini=""):
    place = where / "project"
    place.mkdir()
    a_test(place, "def test_it():" + NL + "    assert True")
    if ini:
        # a config above the place: pytest finds it, the place has none
        (where / "pytest.ini").write_text(ini, encoding="utf-8")
    return gates.build({"gate": "red-test", "red": False, "command": [
        sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "{test}"]},
        where=place)


def test_red_false_passes_a_pytest_run_of_the_test(tmp_path):
    r = a_patched_pytest_place(tmp_path).run("patched" + NL
                                             + "TEST: test_bug.py::test_it")
    assert r, r.detail


@pytest.mark.parametrize("opt", ["--co", "--setup-plan", "--setup-only"])
def test_red_false_observes_a_config_above_the_place_that_only_collects(
        tmp_path, opt):
    r = a_patched_pytest_place(tmp_path, "[pytest]" + NL + "addopts = " + opt
                               + NL).run("patched" + NL
                                         + "TEST: test_bug.py::test_it")
    said = ("exit 0, but no test ran: pytest only collected or planned the"
            " tests")
    assert (r.ok, r.skipped, r.detail) == (True, True, OBSERVED + said)
    assert r.would == ["red-test: " + said]


def test_red_false_reads_the_end_of_stdout_past_a_long_stderr(tmp_path):
    a_test(tmp_path, "def test_it():" + NL + "    assert True")
    g = gates.build({"gate": "red-test", "red": False, "command": [
        sys.executable, "-c", "import sys; print('== no tests ran in 0.01s"
        " =='); sys.stderr.write(('x' * 99 + chr(10)) * 12000)", "-m",
        "pytest", "{test}"]}, where=tmp_path)
    r = g.run("patched" + NL + "TEST: test_bug.py::test_it")
    said = ("exit 0, but no test ran: pytest only collected or planned the"
            " tests")
    assert (r.ok, r.skipped, r.detail) == (True, True, OBSERVED + said)


def test_red_false_with_a_command_that_only_collects_has_nothing_observed(
        tmp_path):
    g = a_patched_pytest_place(tmp_path)
    g.opts["command"] = g.opts["command"] + ["--co"]
    r = g.run("patched" + NL + "TEST: test_bug.py::test_it")
    assert (r.ok, r.skipped, r.detail, list(r.would)) == (
        True, False, "green, exit 0", [])


def test_red_false_keeps_a_pytest_run_whose_test_skipped_observed(tmp_path):
    # tests/test_skipped_not_green.py: a red test that skips is observed and
    # the run ends done; the all-skipped check is the command gate's alone
    g = a_patched_pytest_place(tmp_path)
    (tmp_path / "project" / "conftest.py").write_text(
        "import pytest" + NL + NL + NL
        + "def pytest_collection_modifyitems(items):" + NL
        + "    for item in items:" + NL
        + "        item.add_marker(pytest.mark.skip(reason='later'))" + NL,
        encoding="utf-8")
    assert g.run("patched" + NL + "TEST: test_bug.py::test_it")


def asked(tmp_path, source, line="test_near.py::test_near"):
    if source:
        (tmp_path / "test_near.py").write_text(source, encoding="utf-8")
    g = gates.build({"gate": "red-test", "command": [
        sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
        "{test}"]})
    g.where = str(tmp_path)
    return g.run("FAILS: it is wrong" + NL + "TEST: " + line + NL)


def test_a_test_that_only_skipped_is_not_said_to_have_passed(tmp_path):
    r = asked(tmp_path, "import pytest" + NL + NL + NL + "def test_near():"
              + NL + '    pytest.skip("later")' + NL)
    assert not r
    assert "skipped" in r.detail
    assert "passed" not in r.detail


def test_a_test_that_passed_is_still_said_to_have_passed(tmp_path):
    r = asked(tmp_path, "def test_near():" + NL + "    pass" + NL)
    assert not r and "passed before" in r.detail


@pytest.mark.parametrize("line", ["a" * 300 + ".py::test_near",
                                  "a" + chr(0) + ".py::test_near"],
                         ids=["too long", "a NUL"])
def test_a_named_file_no_system_can_hold_is_not_in_the_place(tmp_path, line):
    r = asked(tmp_path, "", line)
    assert not r
    assert "was never written" in r.detail
