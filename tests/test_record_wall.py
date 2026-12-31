"""the run's record covers the retro, which runs after the handoff is
written: `wall_with_retro` beside `wall`; and the retro is held to a timeout
of its own, shorter than a working step's."""
import json
import sys
import time
import types

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.providers import cli_provider, fake_provider
from agentweft.runner import (ending, engine, loop, prompts, resume, retro,
                              run, settings, state, stops, summary)

from test_host_fault import ADD, FIXED, NL, TESTER, a_place, worker

NAP = 1.5


def flow(tmp_path, said_retro):
    folder = tmp_path / "flows" / "build"
    folder.mkdir(parents=True)
    (folder / "flow.yaml").write_text(
        "name: build" + NL + said_retro + "steps:" + NL + TESTER + worker()
        + "provider:" + NL + "  provider: fake" + NL, encoding="utf-8")
    for role in ("tester", "worker"):
        (folder / (role + ".md")).write_text("# " + role + NL + NL + "go."
                                             + NL, encoding="utf-8")


def ran(tmp_path, monkeypatch, said_retro="retro: true" + NL):
    place = a_place(tmp_path / "repo")
    flow(tmp_path, said_retro)
    called = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        called.append((step, timeout))
        if step == retro.STEP:
            time.sleep(NAP)
            return fake_provider.NOTHING_TO_KEEP, False
        if step == "tester.md":
            (place / "tests" / "test_add.py").write_text(ADD,
                                                         encoding="utf-8")
            return ("FAILS: assert -1 == 3" + NL + "TEST: tests/test_add.py"
                    + NL), False
        (place / "calc.py").write_text(FIXED, encoding="utf-8")
        return "- calc.py: add sums" + NL, False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.setattr(cli_provider.CliProvider, "version",
                        lambda self: cli_provider.FLOOR)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.setattr(sys, "argv", ["run.py", "build", "--force",
                                      "--workdir", str(place)])
    engine.main()
    folder = sorted((p for p in state.RUNS.iterdir() if p.is_dir()),
                    key=lambda p: p.stat().st_mtime_ns)[-1]
    record = json.loads((folder / "manifest.json").read_text(
        encoding="utf-8"))
    return called, record


def test_the_record_s_wall_with_the_retro_covers_it(tmp_path, monkeypatch):
    called, record = ran(tmp_path, monkeypatch)
    assert [s for s, _ in called] == ["tester.md", "worker.md", retro.STEP]
    clock = record["runner"]
    assert clock["wall_with_retro"] >= clock["wall"] + NAP - 0.2, clock


def test_the_console_ends_on_the_head_the_handoff_holds(tmp_path, monkeypatch,
                                                        capsys):
    monkeypatch.setattr(summary, "took",
                        lambda seconds: str(round(seconds * 10)) + "s")
    _, record = ran(tmp_path, monkeypatch)
    held = (state.RUNS / record["run"] / "handoff.md").read_text(
        encoding="utf-8")
    [title] = [l for l in capsys.readouterr().out.split(NL)
               if l.startswith("# build ")]
    assert title == held.split(NL)[0]


@pytest.mark.parametrize("wall, said", [(22.6, 23), (22.4, 22)])
def test_the_journal_says_the_seconds_the_head_says(tmp_path, monkeypatch,
                                                    wall, said):
    """both round the record's figure; the journal line is written later,
    under a clock that has gone on."""
    late = types.SimpleNamespace(**dict(
        vars(time), monotonic=lambda: time.monotonic() + 500))
    monkeypatch.setattr(ending, "time", late)
    monkeypatch.setattr(loop, "round", lambda n, d=None: wall
                        if d == 1 else round(n), raising=False)
    _, record = ran(tmp_path, monkeypatch)
    title = (state.RUNS / record["run"] / "handoff.md").read_text(
        encoding="utf-8").split(NL)[0]
    line = (tmp_path / "runs" / "journal.md").read_text(
        encoding="utf-8").strip().split(NL)[-1]
    assert stops.read(line).secs == str(said) + "s"
    assert " " + str(said) + "s, " in title


def test_a_flow_with_no_retro_writes_no_wall_with_retro(tmp_path,
                                                        monkeypatch):
    called, record = ran(tmp_path, monkeypatch, said_retro="")
    assert [s for s, _ in called] == ["tester.md", "worker.md"]
    assert "wall_with_retro" not in record["runner"]


def asked_with(monkeypatch, step, timeout, flow_said=None):
    seen = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        seen.append(timeout)
        return engine.Answer("ok", False)

    monkeypatch.setattr(engine, "call", fake_call)
    me = types.SimpleNamespace(answers={}, timeout=timeout, retries=1,
                               fm=flow_said or {})
    me.timeout_for = lambda s: run.Run.timeout_for(me, s)
    class Used(object):
        going = None
        carry = None

    used = Used()
    run.Run.ask(me, "p", step, used)
    return seen[0]


@pytest.mark.parametrize("timeout", [600, settings.DEFAULTS["timeout"], 60])
def test_the_retro_gets_the_step_timeout_unless_the_flow_lowers_it(
        monkeypatch, timeout):
    """no cut by default: a retro that answers at 250 s on a flow that sets
    nothing is kept."""
    assert asked_with(monkeypatch, "worker.md", timeout) == timeout
    assert asked_with(monkeypatch, retro.STEP, timeout) == timeout


def test_the_retro_s_timeout_is_never_past_a_step_s(monkeypatch):
    assert asked_with(monkeypatch, retro.STEP, 60,
                      {"retro_timeout": 90}) == 60


def test_a_flow_sets_the_retro_s_timeout(monkeypatch):
    assert asked_with(monkeypatch, retro.STEP, 600,
                      {"retro_timeout": 90}) == 90
    for odd in ("90", None, True, 0, -5, 9.5):
        assert asked_with(monkeypatch, retro.STEP, 600,
                          {"retro_timeout": odd}) == 600, odd


def test_the_flow_key_is_known_and_typed():
    from agentweft.flow import spec

    assert "retro_timeout" in spec.KNOWN
    assert spec.TYPES["retro_timeout"] is int
