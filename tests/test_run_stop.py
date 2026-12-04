"""the ask names the run: `.legs/<run>.stop` stops every leg of the run,
whichever leg id it runs under, and keeps any leg of it from starting, so
a leg that was about to start when the ask was made never takes a step. a
leg that does not stop by itself kills its own tree at the deadline, with
no canceller running."""
import json
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.runner import begin, engine, prompts, stopping, stops, tree

import leg_stub


@pytest.fixture
def legs(tmp_path):
    started = []

    def start(what, **kw):
        leg = leg_stub.Leg(tmp_path, what, **kw)
        started.append(leg)
        return leg

    yield start
    for leg in started:
        leg.end()
    for leg in started:
        assert leg.lies == [], leg.lies


def test_a_second_ask_keeps_the_first_stamp(tmp_path):
    first = stopping.stop_run("f-1", "operator:cli")
    time.sleep(0.05)
    again = stopping.stop_run("f-1", "operator:dialog")
    assert again == first and first["by"] == "operator:cli"
    assert stopping.held("f-2") is None


def test_an_ask_that_cannot_be_read_still_stands(tmp_path):
    stopping.run_path("f-1").parent.mkdir(parents=True)
    stopping.run_path("f-1").write_text("{half", encoding="utf-8")
    found = stopping.held("f-1")
    assert found is not None and found["by"] == "?"
    assert found["at"] == pytest.approx(
        stopping.run_path("f-1").stat().st_mtime)


def test_a_leg_hears_its_run_s_ask_under_its_own_id(legs):
    leg = legs("listen gate", leg="f-2026-12-03-120000-2",
               env={"STUB_RUN": "f-2026-12-03-120000"})
    leg.wait("ready")
    stopping.stop_run("f-2026-12-03-120000", "operator:cli")
    assert leg.proc.wait(10) == 130, leg.said()
    assert leg.all_gone(5)


def test_a_leg_that_ignores_the_ask_kills_its_own_tree_at_the_deadline(legs):
    leg = legs("listen plain-orphan deaf",
               env={"STUB_RUN": "f-2026-12-03-120000",
                    "AGENTWEFT_ASKED_WAIT": "1"})
    leg.wait("ready")
    [orphan] = leg.pids("orphan")
    asked_at = time.monotonic()
    stopping.stop_run("f-2026-12-03-120000", "operator:cli")
    leg.proc.wait(15)
    took = time.monotonic() - asked_at
    assert leg.all_gone(5), "the tree outlived its deadline"
    assert not leg_stub.up(orphan)
    assert 0.8 < took < 12
    assert tree.empty(leg.leg) is True


def test_the_deadline_ends_the_tree_this_leg_owns_not_what_the_file_says(
        tmp_path, monkeypatch):
    leg = "f-2026-12-03-120000"
    mine = {"pid": 1000, "born": "b1000", "kind": tree.JOB, "run": leg,
            "name": "agentweft-mine"}
    monkeypatch.setattr(tree, "OWNED", {"leg": leg, "kind": tree.JOB,
                                        "job": None, "run": leg,
                                        "said": mine})
    tree.folder().mkdir(parents=True, exist_ok=True)
    tree.registration(leg).write_text(json.dumps(
        {"pid": 5000, "born": "b5000", "kind": tree.JOB, "run": leg,
         "name": "agentweft-other"}), encoding="utf-8")
    ended = []

    class Exited(Exception):
        pass

    def exit_(code):
        raise Exited(code)

    monkeypatch.setattr(tree, "kill",
                        lambda leg, tries=50, said=None: ended.append(said))
    monkeypatch.setattr(stopping.os, "_exit", exit_)
    with pytest.raises(Exited):
        stopping.escalate()
    assert ended == [mine]


def interrupted_until(cond, secs):
    """-> whether the main thread was nudged (the listener's interrupt)
    while waiting for `cond`."""
    nudged = False
    end = time.monotonic() + secs
    while time.monotonic() < end:
        try:
            if cond() and nudged:
                break
            time.sleep(0.02)
        except KeyboardInterrupt:
            nudged = True
    return nudged


def test_a_sigterm_while_a_start_holds_birth_still_stops_the_leg(tmp_path):
    stopping.listen("f-2026-12-03-120000")
    try:
        with stopping.BIRTH:
            marker = threading.Thread(target=stopping.terminated,
                                      args=(15, None))
            marker.start()
            marker.join(2)
            assert not marker.is_alive(), "the handler waited on BIRTH"
            assert not stopping.STOP.is_set()
        assert interrupted_until(stopping.STOP.is_set, 5)
        assert stopping.STOP.is_set()
    finally:
        stopping.quiet()
    assert not stopping.SIGNALLED


NL = chr(10)
SIGNALLED_CHILD = NL.join([
    "import os, signal, sys, time",
    "from agentweft.runner import state, stopping",
    "state.RUNS = sys.argv[1]",
    "stopping.listen('f-2026-12-03-120000')",
    "try:",
    "    with stopping.BIRTH:",
    "        os.kill(os.getpid(), signal.SIGTERM)",
    "        time.sleep(0.3)",
    "    end = time.monotonic() + 5",
    "    while not stopping.STOP.is_set() and time.monotonic() < end:",
    "        time.sleep(0.02)",
    "    time.sleep(0.5)",
    "except KeyboardInterrupt:",
    "    pass",
    "print('stopped' if stopping.STOP.is_set() else 'not stopped')",
    "stopping.quiet()",
    ""])


@pytest.mark.skipif(sys.platform == "win32", reason="SIGTERM is a POSIX ask")
def test_a_real_sigterm_inside_a_start_does_not_hang_the_leg(tmp_path):
    import os
    import subprocess

    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path(stopping.__file__).resolve().parents[2])
    done = subprocess.run([sys.executable, "-c", SIGNALLED_CHILD,
                           str(tmp_path / "runs")], env=env,
                          capture_output=True, encoding="utf-8", timeout=30)
    assert done.stdout.strip() == "stopped", done.stderr


@pytest.fixture
def three(tmp_path, monkeypatch):
    d = tmp_path / "flows" / "three"
    d.mkdir(parents=True)
    body = "name: three" + NL + "steps:" + NL
    for role in ("a", "b", "c"):
        body = body + "  - role: " + role + NL + "    prompt: " + role \
            + ".md" + NL
        (d / (role + ".md")).write_text("you are " + role + "." + NL,
                                        encoding="utf-8")
    (d / "flow.yaml").write_text(body, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    asked = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        asked.append(step)
        return "done by " + str(step) + NL, False

    monkeypatch.setattr(engine, "call", fake_call)

    def run(*argv):
        monkeypatch.setattr(sys, "argv", ["run.py", "three"] + list(argv))
        return engine.main()

    return tmp_path / "runs", asked, run


def folders(runs):
    return sorted(p.name for p in runs.iterdir()
                  if p.is_dir() and not p.name.startswith("."))


def test_a_leg_of_a_run_being_cancelled_never_starts(three, monkeypatch,
                                                     capsys):
    runs, asked, run = three
    monkeypatch.setenv(begin.RUN_ID, "three-2026-12-03-120000")
    stopping.stop_run("three-2026-12-03-120000", "operator:cli")
    assert run("--force") == 1
    assert asked == []
    assert folders(runs) == []
    assert "being cancelled" in capsys.readouterr().out


def test_a_parked_run_being_cancelled_is_not_carried_on(three, capsys):
    runs, asked, run = three
    assert run("--force", "--max-calls", "1") == stops.EXIT_STOP
    [first] = folders(runs)
    asked[:] = []
    stopping.stop_run(first, "operator:cli")
    capsys.readouterr()
    assert run("--force", "--resume", first, "--max-calls", "5") == 1
    assert asked == []
    assert folders(runs) == [first]
    assert "being cancelled" in capsys.readouterr().out
    assert json.loads(stopping.run_path(first).read_text(
        encoding="utf-8"))["by"] == "operator:cli"
