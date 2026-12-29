"""a run's error paths: a spec glob that is no glob from the top of the
place, a path not under the place, and a facts store or a project.yml that
cannot be read or written, each said and passed over, never a traceback
and never a pass."""
import errno
import sys
import threading

import pytest

sys.path.insert(0, ".")
from agentweft import runner
from agentweft.orchestrate import facts
from agentweft.providers.base import Provider, Reply
from agentweft.runner import engine, run
from test_fact_check import (CHECK, CODE, PRINTS, a_place, entry, fake_flow,
                             put)
from test_stops import steps_of, the_folder

NL = chr(10)


def a_run(tmp_path, monkeypatch, head=""):
    """-> a Run of a two-step flow on the fake provider, in tmp_path."""
    fake_flow(tmp_path, monkeypatch, PRINTS, head=head)
    return engine.Run("facts", runner.config("facts"),
                      {"worker": "", "notes": ""})


def test_a_spec_glob_that_cannot_be_read_as_one_is_passed_over(
        tmp_path, monkeypatch):
    put(tmp_path, "TASK.md", "do it" + NL)
    monkeypatch.setenv("AGENTWEFT_SPEC_GLOBS", ",a/**b,TASK.md")
    assert run.spec_paths(tmp_path) == ["TASK.md"]


def test_a_spec_glob_from_the_top_of_the_machine_names_no_file_and_is_no_traceback(
        tmp_path, monkeypatch):
    place = tmp_path / "place"
    put(place, "TASK.md", "do it" + NL)
    put(tmp_path, "secret.md", "not the place's" + NL)
    monkeypatch.setenv("AGENTWEFT_SPEC_GLOBS",
                       str(tmp_path / "*.md") + ",TASK.md")
    assert run.spec_paths(place) == ["TASK.md"]


def test_a_spec_glob_that_climbs_out_of_the_place_names_no_file_outside_it(
        tmp_path, monkeypatch):
    place = tmp_path / "place"
    put(place, "TASK.md", "do it" + NL)
    put(tmp_path, "secret.md", "not the place's" + NL)
    monkeypatch.setenv("AGENTWEFT_SPEC_GLOBS", "../*.md,..,TASK.md")
    assert run.spec_paths(place) == ["TASK.md"]


def test_a_path_not_under_the_place_or_no_path_reads_as_none_from_it(
        tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    assert run._from(tmp_path / "other.py", place) == ""
    assert run._from(None, place) == ""
    assert run._from(place / "a.py", None) == ""
    assert run._from(place / "pkg" / "a.py", place) == "pkg/a.py"


def test_a_facts_store_whose_disk_is_full_is_said_unhealed_and_the_run_goes_on(
        tmp_path, monkeypatch, capsys):
    put(tmp_path, "pkg/a.py", CODE)
    at = str(facts.anchored(tmp_path, "pkg/a.py", 3, 5))
    fact = put(tmp_path, "facts/pkg/a.py.md", NL.join(
        ["## F-0001 live", "scope: pkg/a.py", "kind: convention",
         "claim: empty lines raise", "why: the spec says so",
         "anchor: " + at]) + NL)
    put(tmp_path, "pkg/a.py", CODE.replace("ValueError", "KeyError"))
    before = fact.read_bytes()

    def full(*args, **kw):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(facts, "write", full)
    made = a_run(tmp_path, monkeypatch)
    assert made.healed == []
    said = capsys.readouterr().out
    assert "facts: not healed: OSError: [Errno 28] No space left on device" \
        in said
    assert fact.read_bytes() == before


def test_a_run_with_no_facts_store_checks_hands_and_indexes_nothing(
        tmp_path, monkeypatch):
    made = a_run(tmp_path, monkeypatch)
    made.facts = None
    assert made.conformed("worker.md") == ([], None)
    assert made.facts_handed("worker.md") == []
    assert made.facts_index(tmp_path / "index") is None
    assert not (tmp_path / "index").exists()


def test_a_facts_store_that_cannot_be_read_is_said_and_hands_and_checks_nothing(
        tmp_path, monkeypatch, capsys):
    a_place(tmp_path)
    made = a_run(tmp_path, monkeypatch)
    capsys.readouterr()

    def locked(*args, **kw):
        raise OSError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(facts, "read", locked)
    monkeypatch.setattr(facts, "files", locked)
    assert made.facts_handed("worker.md") == []
    assert made.facts_index(tmp_path / "index") is None
    assert made.conformed("worker.md") == ([], None)
    lines, names = made.docs_handed("worker.md")
    said = capsys.readouterr().out
    assert "facts: not handed to worker.md: PermissionError:" in said
    assert "facts: no index for a read: PermissionError:" in said
    assert "facts: checks not run after worker.md: PermissionError:" in said
    assert not (tmp_path / "index").exists()


def test_with_conformance_fail_a_check_that_could_not_run_is_said_never_held(
        tmp_path, monkeypatch):
    a_place(tmp_path)
    put(tmp_path, "facts/pkg/parse.py.md", entry(
        "F-0001", "pkg/", 'grep -n "print(" pkg/gone.py exits 1'))
    fake_flow(tmp_path, monkeypatch, PRINTS, head="conformance: fail" + NL)
    assert engine.main() == 0
    worker = steps_of(the_folder())[0]
    [line] = worker["conformance"]
    assert line["result"] == "could not run"
    [gate] = [g for g in worker["gates"] if g["gate"] == "conformance"]
    assert gate["ok"] is True
    assert "could not run a fact's check: F-0001 on pkg/" in gate["issue"]


def test_with_conformance_fail_a_broken_check_fails_the_gate_once_more_after_it(
        tmp_path, monkeypatch):
    a_place(tmp_path)
    made = a_run(tmp_path, monkeypatch, head="conformance: fail" + NL)
    put(tmp_path, "pkg/parse.py", PRINTS)
    lines, gate = made.conformed("worker.md")
    assert [c["result"] for c in lines] == ["broken"]
    assert gate is not None and gate.ok is False
    assert "F-0001 on pkg/parse.py" in gate.detail
    assert made.breaches["F-0001"]["result"] == "broken"


def test_a_project_yml_whose_read_first_is_of_the_wrong_shape_names_no_file(
        tmp_path, monkeypatch):
    made = a_run(tmp_path, monkeypatch)
    put(tmp_path, "orchestrate/project.yml", "read_first: 5" + NL)
    from agentweft.orchestrate import project

    made.project = project.hold(tmp_path)
    assert made.read_first("worker.md") == ("", [])


# a width that is no number


def a_fan(tmp_path, monkeypatch):
    from test_stops import a_flow

    a_flow(tmp_path, monkeypatch, "wide",
           ["planner", "worker\nfanout: true", "merge"],
           tail=NL.join(["provider:", "  provider: fake", "  replies:",
                         "    planner.md: |", "      TASK: look at a",
                         "      FILES:", "      - a.py", "",
                         "      TASK: look at b", "      FILES:",
                         "      - b.py", "    worker.md: looked",
                         "    merge.md: joined"]) + NL)


def test_a_width_that_is_no_number_is_named_and_the_tasks_still_run(
        tmp_path, monkeypatch, capsys):
    a_fan(tmp_path, monkeypatch)
    monkeypatch.setenv("AGENTWEFT_WORKERS", "all")
    assert engine.main() == 0
    said = capsys.readouterr().out
    assert "AGENTWEFT_WORKERS" in said and "'all'" in said
    assert steps_of(the_folder())[-1]["step"] == "merge.md"


# a file to read first that no disk can hold


def test_a_read_first_line_too_long_to_be_a_file_name_ends_no_run(
        tmp_path, monkeypatch):
    name = "how-features-are-built-" + "x" * 300 + ".md"
    put(tmp_path, "orchestrate/project.yml", NL.join(
        ["project:", "  name: shop", "read_first:", "  notes:",
         "    - pkg/a.py", "    - " + name]) + NL)
    put(tmp_path, "pkg/a.py", CODE)
    fake_flow(tmp_path, monkeypatch, PRINTS)
    assert engine.main() == 0
    made = engine.Run("facts", runner.config("facts"),
                      {"worker": "", "notes": ""})
    assert made.read_first("notes.md")[1] == ["pkg/a.py"]


# tasks side by side on one provider


def test_a_task_asked_the_same_again_still_comes_from_the_cache(tmp_path,
                                                                monkeypatch):
    a_fan(tmp_path, monkeypatch)
    made = engine.Run("wide", runner.config("wide"),
                      {"planner": "", "worker": "", "merge": ""})
    made.step("worker.md", task=1)
    assert made.step("worker.md", task=1).meta["cached"] is True


class SideBySide(Provider):
    """each worker's call waits until the other's has begun, then says which
    facts it was told its brief handed it already."""

    name = "side"
    facts_handed = None

    def __init__(self):
        Provider.__init__(self)
        self.met = threading.Barrier(2, timeout=60)
        self.now = threading.local()
        self.told = {}

    def at(self, step, task):
        self.now.at = (step, task)

    def ask(self, prompt, timeout=None):
        step, task = self.now.at
        if step == "planner.md":
            return Reply("TASK: look at a" + NL + "FILES:" + NL + "- pkg/a.py"
                         + NL + NL + "TASK: look at b" + NL + "FILES:" + NL
                         + "- pkg/b.py" + NL)
        self.met.wait()
        self.told[task] = self.facts_handed
        self.met.wait()
        return Reply("looked" + NL)


def test_each_task_of_a_fan_is_told_the_facts_its_own_brief_handed(
        tmp_path, monkeypatch):
    from test_stops import a_flow

    place = tmp_path / "place"
    for n, name in enumerate(("a", "b"), 1):
        put(place, "pkg/" + name + ".py", CODE)
        put(place, "facts/pkg/" + name + ".py.md", NL.join(
            ["## F-000" + str(n) + " live", "scope: pkg/" + name + ".py",
             "kind: convention", "claim: empty lines raise",
             "why: the spec says so"]) + NL)
    a_flow(tmp_path, monkeypatch, "wide",
           ["planner", "worker" + NL + "fanout: true" + NL + "workers: 2"],
           tail="provider:" + NL + "  provider: fake" + NL)
    used = SideBySide()
    engine.run_once("wide", provider=used, workdir=place)
    assert used.told == {1: ["F-0001"], 2: ["F-0002"]}
