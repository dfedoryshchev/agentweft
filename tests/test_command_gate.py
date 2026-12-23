import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import gates
from agentweft.guardrails.gates import base
from agentweft.runner import engine, prompts, resume, state, summary, trace

REPO = Path(__file__).resolve().parent.parent


def test_a_zero_exit_passes():
    g = gates.build({"gate": "command", "command": [sys.executable, "-c", "pass"]})
    assert g.run("anything")


def test_a_nonzero_exit_fails_and_says_why():
    g = gates.build({"gate": "command",
                     "command": [sys.executable, "-c",
                                 "import sys; sys.stderr.write('nope'); sys.exit(3)"]})
    r = g.run("anything")
    assert not r
    assert "exit 3" in r.detail
    assert "nope" in r.detail


def quoted(said):
    g = gates.build({"gate": "command", "command": [
        sys.executable, "-c", "import sys; sys.stderr.write(" + said
        + "); sys.exit(1)"]})
    r = g.run("anything")
    assert not r
    assert r.detail.startswith("exit 1: ")
    return r.detail[len("exit 1: "):]


def test_a_failed_command_is_quoted_from_a_line_start():
    out = quoted("'alpha ' * 30 + '\\nE   assert -1 == 3\\n"
                 "1 failed in 0.01s\\n'")
    assert out == "E   assert -1 == 3\n1 failed in 0.01s"


def test_the_quote_keeps_the_most_recent_lines_that_fit():
    lines = ["line " + str(n) + " " + "x" * 30 for n in range(10)]
    out = quoted(repr("\n".join(lines) + "\n"))
    assert len(out) <= 160
    kept = out.split("\n")
    assert kept == lines[-len(kept):]
    assert len("\n".join(lines[-len(kept) - 1:])) > 160


def test_a_last_line_longer_than_the_quote_is_cut_at_a_word():
    out = quoted("'head\\n' + 'word ' * 50 + 'end'")
    assert len(out) <= 160
    assert out.startswith("word ")
    assert out.endswith("word end")


def test_expect_lets_you_want_a_failure():
    g = gates.build({"gate": "command", "expect": 1,
                     "command": [sys.executable, "-c", "raise SystemExit(1)"]})
    assert g.run("anything")


def test_the_output_reaches_the_command():
    g = gates.build({"gate": "command", "command": [
        sys.executable, "-c",
        "import sys; sys.exit(0 if 'needle' in open(sys.argv[1]).read() else 1)",
        "{file}"]})
    assert g.run("a needle in here")
    assert not g.run("nothing of interest")


def test_a_missing_binary_fails_rather_than_raising():
    g = gates.build({"gate": "command", "command": ["definitely-not-a-real-binary"]})
    r = g.run("x")
    assert not r
    assert "not on PATH" in r.detail


THERE = [sys.executable, "-c",
         "import os, sys; sys.exit(0 if os.path.exists('here.txt') else 1)"]


def test_a_command_runs_in_the_place_it_was_given(tmp_path):
    (tmp_path / "here.txt").write_text("x", encoding="utf-8")
    g = gates.build({"gate": "command", "command": THERE}, where=tmp_path)
    assert g.run("anything")


def test_the_output_still_reaches_a_command_that_runs_somewhere(tmp_path):
    g = gates.build({"gate": "command", "command": [
        sys.executable, "-c",
        "import sys; sys.exit(0 if 'needle' in open(sys.argv[1]).read() else 1)",
        "{file}"]}, where=tmp_path)
    assert g.run("a needle in here")
    assert not g.run("nothing of interest")


def a_flow(tmp_path, monkeypatch):
    """one gated step on the fake provider, started from tmp_path."""
    flow = tmp_path / "flows" / "placed-gate"
    flow.mkdir(parents=True)
    (flow / "worker.md").write_text("you are the worker.\n", encoding="utf-8")
    (flow / "instructions.md").write_text("one step.\n", encoding="utf-8")
    (flow / "flow.yaml").write_text(
        "name: placed-gate\n"
        "steps:\n"
        "  - role: worker\n"
        "    prompt: worker.md\n"
        "    gates:\n"
        "      - gate: command\n"
        "        command: " + json.dumps(THERE) + "\n"
        "journal: false\n"
        "provider:\n"
        "  provider: fake\n",
        encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(state, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")


def gates_md(tmp_path):
    return "".join((p / "gates.md").read_text(encoding="utf-8")
                   for p in (tmp_path / "runs").iterdir()
                   if (p / "gates.md").exists())


def test_a_run_gates_on_what_is_in_its_workdir(tmp_path, monkeypatch):
    (tmp_path / "project").mkdir()
    (tmp_path / "project" / "here.txt").write_text("x", encoding="utf-8")
    a_flow(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["run.py", "placed-gate", "--force",
                                      "--workdir", "project"])
    engine.main()
    assert "PASS command" in gates_md(tmp_path)


def test_a_run_with_no_workdir_still_gates_where_it_was_started(tmp_path,
                                                                monkeypatch):
    (tmp_path / "project").mkdir()
    (tmp_path / "project" / "here.txt").write_text("x", encoding="utf-8")
    a_flow(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["run.py", "placed-gate", "--force"])
    engine.main()
    assert "FAIL command" in gates_md(tmp_path)


def a_pytest_place(tmp_path, ini="", tests=None):
    place = tmp_path / "project"
    (place / "tests").mkdir(parents=True)
    (place / "tests" / "test_a.py").write_text(tests or (
        "def test_a():\n    assert True\n"), encoding="utf-8")
    if ini:
        # a config above the place: pytest finds it, the place has none
        (tmp_path / "pytest.ini").write_text(ini, encoding="utf-8")
    return gates.build({"gate": "command", "command": [
        sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "tests"]},
        where=place)


def test_a_pytest_run_that_ran_its_tests_passes(tmp_path):
    assert a_pytest_place(tmp_path).run("anything")


COLLECTED = "exit 0, but no test ran: pytest only collected or planned the" \
    " tests"
SKIPPED = "exit 0, but no test ran: pytest skipped every test it ran"


def observed(r, said):
    """the pass changes nothing, proves nothing, and is on the head."""
    line = trace.gate_line(r)
    return (r.ok, r.skipped, r.detail, list(r.would),
            summary.would_stop([{"step": "w", "gates": [line]}])) == (
        True, True, base.OBSERVED + said, ["command: " + said],
        ["command: " + said])


def test_the_docs_name_every_option_and_config_the_gates_read():
    said = (REPO / "docs" / "gates.md").read_text(encoding="utf-8").split(
        "## an exit 0 that ran no test\n", 1)[1].split("\n## ", 1)[0]
    taken, read = said.split("the configs read are", 1)
    for opt in base.RUNS_NOTHING:
        assert "`" + opt + "`" in taken.split("so\nthe tests do run:", 1)[1]
    for name, _ in base.PYTEST_CONFIGS:
        assert "`" + name + "`" in read.split(". any\nother", 1)[0]
    assert "it stops nothing" in " ".join(read.split())


@pytest.mark.parametrize("opt", ["--co", "--setup-plan", "--setup-only"])
def test_a_pytest_config_above_the_place_that_only_collects_is_observed(
        tmp_path, opt):
    r = a_pytest_place(tmp_path, "[pytest]\naddopts = " + opt + "\n").run(
        "anything")
    assert observed(r, COLLECTED), (r, r.would)


@pytest.mark.parametrize("opt", ["--co", "--collect-only", "--setup-plan",
                                 "--fixtures", "--markers", "--version"])
def test_a_command_that_asks_to_run_no_test_passes_with_nothing_observed(
        tmp_path, opt):
    g = a_pytest_place(tmp_path)
    g.opts["command"] = g.opts["command"] + [opt]
    r = g.run("anything")
    assert (r.ok, r.skipped, r.detail, list(r.would)) == (
        True, False, "exit 0", [])


SKIP_ALL = ("import pytest\n\n\ndef pytest_collection_modifyitems(items):\n"
            "    for item in items:\n"
            "        item.add_marker(pytest.mark.skip(reason='later'))\n")


def test_a_run_that_skipped_every_test_passes_and_is_listed_as_would(
        tmp_path):
    g = a_pytest_place(tmp_path)
    (tmp_path / "project" / "conftest.py").write_text(SKIP_ALL,
                                                      encoding="utf-8")
    r = g.run("anything")
    assert observed(r, SKIPPED), (r, r.would)


def test_a_pytest_run_that_skipped_some_tests_passes(tmp_path):
    g = a_pytest_place(tmp_path, tests=(
        "import pytest\n\n\ndef test_a():\n    assert True\n\n\n"
        "@pytest.mark.skip(reason='later')\ndef test_b():\n    pass\n"))
    assert g.run("anything")


NUMBERS = ("import sys\n\n\ndef test_a():\n"
           "    print(*range(1000, 1040), file=sys.stderr)\n    assert ")
GATED = ("import sys\nfrom agentweft.guardrails import gates\n"
         "r = gates.build({'gate': 'command', 'command': [sys.executable,"
         " '-m', 'pytest', '-p', 'no:cacheprovider', '-q', '-s', 'tests']},"
         " where=sys.argv[1]).run('anything')\n"
         "print(r.ok, r.detail[:7], r.failing)\n")


@pytest.mark.parametrize("shown, said", [
    ("True", "True exit 0 None"),
    ("False", "False exit 1: ['tests/test_a.py::test_a']")],
    ids=["a pass", "a fail"])
def test_numbers_on_stderr_do_not_hold_the_gate(tmp_path, shown, said):
    a_pytest_place(tmp_path, tests=NUMBERS + shown + "\n")
    # in a process of its own: a pattern that hangs cannot be stopped here
    done = subprocess.Popen([sys.executable, "-c", GATED,
                             str(tmp_path / "project")], cwd=str(REPO),
                            stdout=subprocess.PIPE, text=True)
    try:
        out = done.communicate(timeout=120)[0]
    except subprocess.TimeoutExpired:
        done.kill()
        out = done.communicate()[0] + "still reading after 120s"
    assert " ".join(out.split()) == said


def test_a_long_stderr_does_not_hide_the_tally(tmp_path):
    g = gates.build({"gate": "command", "command": [
        sys.executable, "-c", "import sys; print('== no tests ran in 0.01s"
        " =='); sys.stderr.write(('x' * 99 + chr(10)) * 12000)", "-m",
        "pytest"]})
    r = g.run("anything")
    assert observed(r, COLLECTED), (r, r.would)


@pytest.mark.parametrize("code", [0, 3])
def test_the_folder_the_output_is_written_to_is_removed(monkeypatch, code):
    made, real = [], tempfile.mkdtemp

    def recorded(*a, **k):
        made.append(real(*a, **k))
        return made[-1]
    monkeypatch.setattr(tempfile, "mkdtemp", recorded)
    g = gates.build({"gate": "command", "command": [
        sys.executable, "-c", "import sys; open(sys.argv[1]).read();"
        " sys.exit(" + str(code) + ")", "{file}"]})
    assert bool(g.run("anything")) is (code == 0)
    assert made and not [m for m in made if os.path.exists(m)]
