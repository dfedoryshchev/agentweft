"""which command the command gate picks and why, what it takes for pytest,
and when an exit 0 of pytest shows no test ran, held exactly: each case here
kills a mutant the gate's own tests let through."""
import errno
import os
import subprocess
import sys

import pytest

from agentweft.guardrails import gates
from agentweft.guardrails.gates.command_gate import no_test_ran, runs_pytest

RANKING = "src/core.py 0.92\nsrc/pay.py 0.8\nsrc/util.py 0.15\n"
LONG = ["long"]
SHORT = ["short"]


def gate(cold, ranking=RANKING):
    return gates.build({"gate": "command", "command": LONG, "cold": cold},
                       ranking=ranking)


@pytest.mark.parametrize("cold, ranking, text, picked", [
    ({"threshold": 0.5}, RANKING, "src/util.py",
     (None, "cold needs a command of its own")),
    ({"command": SHORT}, "", "src/util.py",
     (LONG, "no risk map, so the long command")),
    ({"command": SHORT}, RANKING, "all done",
     (LONG, "names no file, so the long command")),
    ({"command": SHORT}, RANKING, "i changed src/core.py and src/pay.py",
     (LONG, "src/core.py at 0.92, src/pay.py at 0.8, so the long command")),
    ({"command": SHORT, "threshold": 0.5}, RANKING, "i changed src/util.py",
     (SHORT, "nothing it touches is at 0.5, so the short command"))],
    ids=["a cold block with no command", "no risk map", "no file named",
         "two hot files", "nothing hot"])
def test_the_command_picked_and_the_reason_given(cold, ranking, text, picked):
    assert gate(cold, ranking).pick(text) == picked


@pytest.mark.parametrize("argv, pytest_", [
    (["pytest", "-q"], True),
    (["/usr/bin/py.test"], True),
    (["pytest.exe"], True),
    (["python", "-m", "pytest"], True),
    (["python", "-X", "dev", "-m", "pytest"], True),
    (["python", "-m", "pip"], False),
    (["python", "pytest"], False),
    (["python", "-m"], False),
    (["mypy", "pytest"], False),
    ([], False),
    (None, False)],
    ids=["pytest", "py.test by its path", "pytest.exe", "-m pytest",
         "-m pytest after other options", "-m another module",
         "a file named pytest", "-m with nothing after it",
         "pytest as an argument", "nothing", "none"])
def test_what_runs_pytest(argv, pytest_):
    assert runs_pytest(argv) is pytest_


COLLECTED = "only collected or planned the tests"
SKIPPED = "skipped every test it ran"


@pytest.mark.parametrize("argv, output, why", [
    (["pytest"], "== 3 tests collected in 0.01s ==", COLLECTED),
    (["pytest"], "== no tests ran in 0.01s ==", COLLECTED),
    (["pytest"], "\x1b[33m== no tests ran in 0.01s ==\x1b[0m", COLLECTED),
    (["pytest"], "== 2 skipped in 0.01s ==", SKIPPED),
    (["pytest"], "== 1 skipped, 2 deselected, 1 warning in 0.01s ==",
     SKIPPED),
    (["pytest"], "== 1 passed, 1 skipped in 0.01s ==", ""),
    (["pytest"], "== 1 passed in 0.01s ==", ""),
    (["pytest"], "== 1 skipped in 0.01s ==\n== 1 passed in 0.02s ==", ""),
    (["pytest"], "all good", ""),
    (["pytest"], "", ""),
    (["pytest"], None, ""),
    (["make"], "== no tests ran in 0.01s ==", "")],
    ids=["collected only", "none ran", "none ran in colour", "skips alone",
         "skips deselects and a warning", "a pass beside a skip", "a pass",
         "the last tally counts", "no tally", "nothing printed", "none",
         "not pytest"])
def test_an_exit_0_that_ran_no_test(argv, output, why):
    assert no_test_ran(argv, output) == ("no test ran: pytest " + why
                                         if why else "")


def test_skips_alone_count_as_a_run_when_skips_are_left_out():
    assert no_test_ran(["pytest"], "== 2 skipped in 0.01s ==",
                       skips=False) == ""


def write(path, text, mode=0o755):
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return str(path)


def run(command, text="", ranking="", **opts):
    return gates.build(dict({"gate": "command", "command": command}, **opts),
                       ranking=ranking).run(text)


def says(code, out="", err=""):
    return [sys.executable, "-c", "import sys; sys.stdout.write("
            + repr(out) + "); sys.stderr.write(" + repr(err)
            + "); sys.exit(" + str(code) + ")"]


def test_an_exit_as_expected_says_its_code():
    r = run(says(0))
    assert (r.ok, r.detail) == (True, "exit 0")
    r = run(says(3), expect=3)
    assert (r.ok, r.detail) == (True, "exit 3")


def test_the_reason_for_the_command_picked_follows_the_exit():
    r = run(says(1), "i changed src/util.py", ranking=RANKING,
            cold={"command": says(0), "threshold": 0.5})
    assert r.detail == "exit 0 (nothing it touches is at 0.5, so the short"\
        " command)"


def test_the_step_s_text_is_handed_over_in_a_markdown_file():
    r = run([sys.executable, "-c", "import pathlib, sys; p = pathlib.Path("
             "sys.argv[1]); sys.exit(0 if p.name == 'output.md' and "
             "p.read_text(encoding='utf-8') == 'caf\\u00e9' else 1)",
             "{file}"], "caf\u00e9")
    assert r


@pytest.mark.parametrize("where", ["out", "err"])
def test_an_exit_0_of_pytest_that_ran_nothing_fails_wherever_it_says_so(
        tmp_path, where):
    tally = "== no tests ran in 0.01s =="
    line = ("print(" + repr(tally) + ")" if where == "out"
            else "import sys; sys.stderr.write(" + repr(tally) + ")")
    pytest_ = write(tmp_path / "pytest", "#!" + sys.executable + "\n" + line
                    + "\n")
    r = run([pytest_])
    assert (r.ok, r.detail) == (False, "exit 0, but no test ran: pytest only"
                                " collected or planned the tests")


def test_an_exit_other_than_0_that_was_expected_is_not_read_for_tests(
        tmp_path):
    pytest_ = write(tmp_path / "pytest", "#!" + sys.executable + "\nimport sys"
                    "\nprint('== no tests ran in 0.01s ==')\nsys.exit(1)\n")
    r = run([pytest_], expect=1)
    assert (r.ok, r.detail) == (True, "exit 1")


def test_a_program_this_user_may_not_start_is_said_so(tmp_path):
    path = write(tmp_path / "tool", "#!/bin/sh\nexit 0\n", mode=0o644)
    r = run([path, "a"])
    assert (r.ok, r.broke) == (False, True)
    assert r.detail == "cannot start " + path + ": " + os.strerror(
        errno.EACCES)
    assert (r.needs, r.host) == (path, "")


def test_a_program_the_host_cannot_start_twice_is_held_as_the_host_s(
        tmp_path):
    path = write(tmp_path / "tool", "not a program\n")
    r = run([path, "a"])
    fault = ("OSError: [Errno 8] Exec format error: '" + path + "' (in"
             " subprocess._execute_child)")
    assert (r.ok, r.broke) == (False, True)
    assert r.detail == "cannot start " + path + ": Exec format error"
    assert (r.needs, r.host) == (path, fault)
    assert r.issue == "could not run " + path + ": " + fault


FAULT = "OSError: [Errno 8] Exec format error: 'x'"
SUMMARY = ("=== short test summary info ===\nFAILED t.py::a - " + FAULT
           + "\n")


def flaky(tmp_path, fails):
    """a run that fails on the host's fault its first `fails` times."""
    count = tmp_path / "count"
    return [sys.executable, "-c", "import pathlib, sys\n"
            "p = pathlib.Path(" + repr(str(count)) + ")\n"
            "n = int(p.read_text()) if p.exists() else 0\n"
            "p.write_text(str(n + 1))\n"
            "if n < " + str(fails) + ":\n"
            "    sys.stdout.write(" + repr(SUMMARY) + ")\n"
            "    sys.exit(1)\n"]


def test_a_pass_after_a_host_fault_says_the_first_run_failed(tmp_path):
    r = run(flaky(tmp_path, 1))
    assert (r.ok, r.host) == (True, "")
    assert r.detail == "exit 0 (run again: the first run failed on " + FAULT\
        + ")"


def test_a_host_fault_twice_is_held_as_the_host_s(tmp_path):
    r = run(flaky(tmp_path, 2))
    assert (r.ok, r.broke, r.host) == (False, True, FAULT)
    assert r.issue == "could not run " + sys.executable + ": " + FAULT
    assert r.detail.startswith("exit 1: ")


def test_a_host_fault_said_on_stderr_alone_is_still_one(tmp_path):
    r = run(says(1, err=SUMMARY))
    assert r.host == FAULT


def test_a_run_that_outlasts_its_timeout_says_how_long_it_had():
    r = run([sys.executable, "-c", "import time; time.sleep(5)"], timeout=1)
    assert (r.ok, r.detail) == (False, "timed out")
    assert r.issue == "could not finish: timed out after 1s"
    assert not r


def test_a_gate_with_no_workdir_reads_the_pytest_config_where_it_runs(
        tmp_path, monkeypatch):
    (tmp_path / "pytest.ini").write_text("[pytest]\naddopts = --co -q\n",
                                         encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    r = run([sys.executable, "-c", "import os, sys; sys.exit(0 if os.environ"
             ".get('PYTEST_ADDOPTS') == '-o addopts=-q' else 1)"])
    assert r


def test_a_stand_in_for_subprocess_run_sees_the_gate_s_command(monkeypatch):
    seen = []

    def stand_in(argv, **how):
        seen.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", stand_in)
    assert run(["anything", "a"])
    assert seen == [["anything", "a"]]
