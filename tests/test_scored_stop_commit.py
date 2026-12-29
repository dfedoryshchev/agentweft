"""a scored run that stops on something else says a commit made since the
step's answer, as a run started by hand does: its gates run code of the step's
own, and nothing reads the repo after the stop."""
import json
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import engine, once, prompts, resume, trace
from agentweft.runner.errors import Outage
from test_commit_modes import TESTER, WORKER, a_place, head
from test_commits_never import NEVER, SILENT, commit, new_test, project_yml
from test_red_order import a_flow

NL = chr(10)
# red on every go, and a commit on the last one alone: the first sends the
# step back, the second ends the run
LATE = """
import pathlib, subprocess, sys
seen = pathlib.Path(sys.argv[1])
if seen.exists():
    subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "a gate"],
                   check=True)
seen.write_text("x")
sys.exit(1)
"""


@pytest.fixture
def place(tmp_path, monkeypatch):
    where = a_place(tmp_path / "repo")
    project_yml(where, NEVER)
    (where / "gate.py").write_text(LATE, encoding="utf-8")
    seen = json.dumps((tmp_path / "seen").as_posix())
    a_flow(tmp_path, "build", TESTER + "      - gate: command" + NL
           + "        command: [python, gate.py, " + seen + "]" + NL + WORKER)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.chdir(tmp_path)
    return where


def scored(tmp_path, monkeypatch, place, act):
    """-> (why the run stopped, the why of its last line)."""
    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        return act(), False

    monkeypatch.setattr(engine, "call", fake_call)
    trail = tmp_path / "trail"
    _, _, why = once.run_once("build", workdir=str(place), trail=str(trail))
    lines = (trail / trace.FILE).read_text(encoding="utf-8").splitlines()
    return why, json.loads(lines[-1])["why"]


def test_a_gate_that_commits_on_the_last_go_is_said(tmp_path, monkeypatch,
                                                    place):
    was = head(place)
    said = scored(tmp_path, monkeypatch, place, lambda: new_test(place))
    assert head(place) != was
    assert said[0].startswith("gate command failed at tester.md; HEAD moved")
    for why in said:
        assert why.count(head(place)[:12]) == 2 and "tester.md" in why


def test_a_step_that_commits_and_then_raises_is_said(tmp_path, monkeypatch,
                                                     place):
    def act():
        commit(place)
        raise Outage("the provider is down", None)

    said = scored(tmp_path, monkeypatch, place, act)
    assert said[0].startswith(once.LIMITED + "tester.md: ")
    for why in said:
        assert head(place)[:12] in why


def test_a_step_s_own_commit_is_said_once(tmp_path, monkeypatch, place):
    def act():
        said = new_test(place)
        commit(place)
        return said

    for why in scored(tmp_path, monkeypatch, place, act):
        assert why.count("HEAD moved") == 1


@pytest.mark.parametrize("text", [NEVER, SILENT])
def test_a_stop_with_no_commit_or_no_word_on_one_reads_as_before(
        tmp_path, monkeypatch, place, text):
    project_yml(place, text)
    if text == NEVER:
        (place / "gate.py").write_text("raise SystemExit(1)", encoding="utf-8")
    why, _ = scored(tmp_path, monkeypatch, place, lambda: new_test(place))
    assert why == "gate command failed at tester.md"
