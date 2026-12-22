"""bad bytes thrown at every reader of the run's kept state and of the
operator's record and yaml files. a reader of a file the runner writes reads
past what it cannot read; a reader of a file the operator writes refuses with
one line naming the file. neither ends in a traceback.

each property starts from a file as the runner or the operator writes it
and damages it: cut at any byte, a stretch overwritten, a letter cut in
half, cp1252 bytes, NUL, CRLF and lone CR, or bytes from nowhere.
"""
import datetime
import importlib
import json
import sys
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

sys.path.insert(0, ".")
from agentweft import tiers
from agentweft.flow import reader, spec
from agentweft.guardrails import factsguard, rulings
from agentweft.orchestrate import decisions
from agentweft.providers import connectors
from agentweft.runner import (manifest, result, resume, retro, spend, state,
                              stops, summary, trace)

STEP = {"seq": 1, "step": "worker.md", "outcome": "ok", "file": "worker.md",
        "seconds": 1.5, "provider": "claude-cli",
        "usage": {"input": 100, "output": 10}, "cost": 0.01}
STEPS = (json.dumps(STEP) + "\n" + json.dumps(dict(STEP, seq=2,
                                                   step="reviewer.md"))
         + "\n").encode("utf-8")
MANIFEST = json.dumps({"run": "f-2026-01-01-1", "flow": "f",
                       "steps": [{"step": "a.md", "state": "done"},
                                 {"step": "b.md", "state": "failed"}]},
                      indent=2).encode("utf-8")
TASKS = (json.dumps({"step": "worker.md", "task": 1, "line": "one",
                     "output": "caf\u00e9"}) + "\n").encode("utf-8")
DECISIONS = ("# decisions\n\n## 2026-01-01 10:00  keep three retries\n\n"
             "the limit resets\n\n## 2026-01-02 11:30  caf\u00e9 stays\n\n"
             "said so\n").encode("utf-8")
WHEN = datetime.datetime(2026, 1, 1, 10, 0)
JOURNAL = "\n".join([
    stops.line(WHEN, "f", "failed at worker.md", 12, run="f-2026-01-01-1"),
    stops.line(WHEN, "f", "running", 0, run="f-2026-01-01-2"),
    stops.line(WHEN, "f", "ok", 30, run="f-2026-01-01-3",
               saved="f-2026-01-01-3.md")]).encode("utf-8") + b"\n"
CONNECTORS = (b"version: 1\nconnectors:\n  mine:\n    adapter: claude-cli\n"
              b"    endpoint: {kind: anthropic}\n    auth: {kind: login}\n"
              b"select: {default: mine}\n")
FLOW = b"name: f\nsteps:\n  - role: worker\n    step: worker.md\n"
TIERS = tiers.SHIPPED.read_bytes()


@st.composite
def damaged(draw, good):
    """-> `good` as a stop, a hand or a disk could leave it."""
    how = draw(st.sampled_from(["cut", "overwrite", "half-letter", "cp1252",
                                "nul", "crlf", "lone-cr", "noise", "empty",
                                "twice"]))
    at = draw(st.integers(0, len(good)))
    if how == "cut":
        return good[:at]
    if how == "overwrite":
        junk = draw(st.binary(min_size=1, max_size=12))
        return good[:at] + junk + good[at + len(junk):]
    if how == "half-letter":
        return good[:at] + draw(st.sampled_from([b"\xc3", b"\xe2\x82",
                                                 b"\xf0\x9f\x98"]))
    if how == "cp1252":
        return good[:at] + b"\x93caf\xe9\x94" + good[at:]
    if how == "nul":
        return good[:at] + b"\x00" + good[at:]
    if how == "crlf":
        return good.replace(b"\n", b"\r\n")[:at * 2]
    if how == "lone-cr":
        return good.replace(b"\n", b"\r")
    if how == "noise":
        return draw(st.binary(max_size=300))
    if how == "empty":
        return b""
    return good + good[:at]


def folder_of(tmp_path, name, data):
    folder = tmp_path / "runs" / "f-2026-01-01-1"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data)
    return folder


@given(data=damaged(STEPS))
def test_the_steps_record_is_read_past_whatever_it_holds(tmp_path, data):
    folder = folder_of(tmp_path, trace.FILE, data)
    assert all(isinstance(l, dict) for l in spend.read_steps(folder))
    assert len(summary.cases(folder / trace.FILE, every=True)) <= len(
        data.split(b"\n"))
    assert trace.last_seq(folder) >= 0
    retro.view(folder, into=tmp_path / "view")


@st.composite
def misshapen(draw):
    """-> a manifest that is whole json with one place in it left out or
    holding what no run writes there."""
    data = json.loads(MANIFEST)
    holder, key = draw(st.sampled_from(
        [(data, "run"), (data, "steps"), (data["steps"], 0),
         (data["steps"][1], "step"), (data["steps"][1], "state")]))
    if draw(st.booleans()):
        del holder[key]
    else:
        holder[key] = draw(st.sampled_from([None, 1, [], ["a.md"], {}, "x"]))
    return json.dumps(data).encode("utf-8")


@given(data=st.one_of(damaged(MANIFEST), misshapen()))
def test_a_manifest_reads_as_it_was_written_or_as_none(tmp_path, data):
    folder = folder_of(tmp_path, manifest.FILE, data)
    found = manifest.load(folder)
    try:
        held = json.loads(data.decode("utf-8"))
    except ValueError:
        held = None
    if held == json.loads(MANIFEST):
        assert found is not None
    if found is not None:
        assert found.data == held
        assert isinstance(found.run, str)
        assert all({"step", "state"} <= set(s) for s in held["steps"])
        assert manifest.legs(folder)[0][-1] == folder


@given(data=damaged(TASKS))
def test_the_tasks_record_gives_only_finished_tasks(tmp_path, data):
    folder = folder_of(tmp_path, manifest.TASKS, data)
    done = manifest.tasks_done(folder, "worker.md")
    assert all(row.get("step") == "worker.md" for row in done.values())


@given(data=damaged(JOURNAL))
def test_the_journal_is_read_past_whatever_it_holds(tmp_path, monkeypatch,
                                                    data):
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    state.RUNS.mkdir(exist_ok=True)
    (state.RUNS / "journal.md").write_bytes(data)
    resume.last_stop("f")
    resume.stop_of("f-2026-01-01-1")
    assert all(isinstance(l, str) for l in spend.report(state.RUNS))


@given(data=damaged(b'{"run": "f-1", "ended": "ok", "workdir": "HERE",'
                    b' "last_run": "a.md"}'))
def test_a_kept_last_run_names_a_saved_output_or_none(tmp_path, monkeypatch,
                                                      data):
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    state.RUNS.mkdir(exist_ok=True)
    (state.RUNS / "a.md").write_text("a\n", encoding="utf-8")
    path = state._path("f", tmp_path, None)
    path.write_bytes(data.replace(b"HERE", json.dumps(str(tmp_path))[1:-1]
                                  .encode("utf-8")))
    assert isinstance(state.load_state("f", tmp_path), dict)
    out = state.last_output("f", tmp_path)
    assert out is None or state.RUNS.resolve() in out.parents


@given(data=damaged(b"done, caf\xc3\xa9\nsecond line\n"))
def test_a_run_file_reads_as_text_whatever_it_holds(tmp_path, monkeypatch,
                                                    data):
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    folder = folder_of(tmp_path, "worker.md", data)
    (folder / "workdir").write_bytes(data)
    (folder / summary.FILE).write_bytes(data)
    assert isinstance(resume.step_output(folder.name, "worker.md"), str)
    assert isinstance(resume.workdir(folder.name), str)
    assert isinstance(result.head_of(folder), str)


@given(data=damaged(DECISIONS))
def test_decisions_md_reads_or_is_refused_naming_it(tmp_path, data):
    (tmp_path / decisions.FILE).write_bytes(data)
    try:
        found = decisions.read(tmp_path)
    except ValueError as e:
        assert str(e).startswith(str(tmp_path / decisions.FILE) + ": ")
        assert "\n" not in str(e)
    else:
        assert all(isinstance(d.decided, str) for d in found)


@given(data=damaged(DECISIONS))
def test_a_step_that_leaves_any_decisions_md_has_it_put_back(tmp_path, data):
    (tmp_path / decisions.FILE).write_bytes(DECISIONS)
    kept = rulings.Kept(tmp_path)
    (tmp_path / decisions.FILE).write_bytes(data)
    said = kept.check("worker.md")
    assert (tmp_path / decisions.FILE).read_bytes() == DECISIONS
    assert said == "" or said.startswith(decisions.FILE + " was changed")


@given(data=damaged(b'{"facts/pkg/a.py.md": {"at": 1.5, "bytes": "eA=="}}'))
def test_the_facts_ledger_reads_as_a_table_whatever_it_holds(tmp_path, data):
    ledger = factsguard.Ledger(tmp_path / "runs", tmp_path)
    ledger.path.parent.mkdir(parents=True, exist_ok=True)
    ledger.path.write_bytes(data)
    assert isinstance(ledger.read(), dict)


@given(data=damaged(CONNECTORS))
def test_a_connectors_file_reads_or_is_refused_naming_it(tmp_path,
                                                         monkeypatch, data):
    path = tmp_path / "connectors.yml"
    path.write_bytes(data)
    monkeypatch.setenv(connectors.ENV, str(path))
    try:
        assert isinstance(connectors.operator(), dict)
    except ValueError as e:
        assert str(e).startswith(str(path) + ": ")


@given(data=damaged(TIERS))
def test_a_tier_table_reads_or_is_refused_naming_it(tmp_path, data):
    path = tmp_path / "tiers.yaml"
    path.write_bytes(data)
    try:
        assert isinstance(tiers.load(path), dict)
    except ValueError as e:
        assert str(e).startswith(str(path) + " ")


@given(data=damaged(FLOW))
def test_a_flow_file_reads_or_is_a_value_error_in_one_line(tmp_path,
                                                           monkeypatch, data):
    from agentweft.runner import prompts

    config = importlib.import_module("agentweft.runner.config")
    (tmp_path / "f").mkdir(exist_ok=True)
    (tmp_path / "f" / "flow.yaml").write_bytes(data)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path)])
    try:
        config.config("f")
    except ValueError as e:
        assert "\n" not in str(e)


@pytest.mark.parametrize("name, good", [
    (trace.FILE, STEPS), (manifest.FILE, MANIFEST), (manifest.TASKS, TASKS),
    ("journal.md", JOURNAL)], ids=["steps", "manifest", "tasks", "journal"])
def test_a_runner_file_cut_at_every_byte_reads_without_a_traceback(
        tmp_path, monkeypatch, name, good):
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    for at in range(len(good) + 1):
        folder = folder_of(tmp_path, name, good[:at])
        (state.RUNS / "journal.md").write_bytes(
            good[:at] if name == "journal.md" else JOURNAL)
        spend.read_steps(folder)
        manifest.load(folder)
        manifest.tasks_done(folder, "worker.md")
        trace.last_seq(folder)
        resume.last_stop("f")
        resume.stop_of("f-2026-01-01-1")
