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


def a_blocking_gate(root, marker):
    script = root / "blocks.py"
    script.write_text("import time" + NL + "open(" + json.dumps(str(marker))
                      + ", 'w').close()" + NL + "time.sleep(60)" + NL,
                      encoding="utf-8")
    return ["gates:", "  - gate: command",
            "    command: [" + json.dumps(sys.executable).replace("\\\\", "/")
            + ", " + json.dumps(str(script)).replace("\\\\", "/") + "]"]


def journal_lines(runs, run):
    path = runs / "journal.md"
    out = []
    for text in path.read_text(encoding="utf-8").splitlines():
        said = stops.read(text)
        if said is not None and said.run == run and said.cause:
            out.append(said)
    return out


@pytest.fixture
def door_legs(tmp_path, monkeypatch):
    """legs started by a verb, each a process of this repo's agentweft on the
    test's runs folder (as in test_door)."""
    import test_door
    from agentweft.runner import door, events

    boot = tmp_path / "boot.py"
    boot.write_text(test_door.BOOT, encoding="utf-8")
    monkeypatch.setattr(door, "LAUNCH", [sys.executable, str(boot),
                                         str(tmp_path / "runs")])
    monkeypatch.setenv("PYTHONPATH", str(test_door.REPO))
    monkeypatch.delenv(events.ON, raising=False)
    events._KNOWN.clear()
    return tmp_path


@pytest.mark.usefixtures("operator_home_for_legs")
def test_a_cancel_mid_step_writes_the_run_s_end(door_legs, monkeypatch):
    from agentweft.runner import door, summary
    from test_budget_pause import a_flow
    from test_door import fake, until

    legs = door_legs
    place = legs / "place"
    place.mkdir()
    marker = legs / "gate-up"
    a_flow(legs, monkeypatch, "f",
           [("tester", a_blocking_gate(legs, marker)), ("worker", [])],
           tail=fake({"tester.md": ["done tester"],
                      "worker.md": ["done worker"]}))
    got = door.start("f", place=place, detached=True)
    assert until(lambda: marker.exists(), 60), "the gate never started"
    time.sleep(1.2)
    found = door.cancel(got["run"])
    assert found["status"] == "cancelled"
    assert until(lambda: door.alive(got["pid"]) is False, 30)
    folder = door.newest(got["run"])
    head = (folder / summary.FILE).read_text(encoding="utf-8")
    assert "interrupted" in head or "cancelled" in head
    lines = journal_lines(legs / "runs", got["run"])
    assert lines, "no journal line for the cancelled run"
    seen = [(s.secs, s.spend, s.handoff) for s in lines]
    assert all(said.cause == stops.INTERRUPT for said in lines), seen
    [paid] = [s for s in lines if not s.spend.startswith("0 calls")]
    assert int(paid.secs.rstrip("s")) >= 1, seen
    assert paid.handoff, seen


def a_leg_begun_an_hour_ago(tmp_path, monkeypatch, waits):
    import datetime

    from agentweft.guardrails.budget import Budget
    from agentweft.runner import manifest, state

    runs = tmp_path / "runs"
    monkeypatch.setattr(state, "RUNS", runs)
    rec = manifest.Manifest.new(runs / "f-1", "f-1", "f", "f", ["a.md"],
                                ("d", {}), workdir=str(tmp_path / "place"))
    spent = Budget()
    spent.calls = 3
    rec.save(spent)
    if waits:
        rec.data["state"] = manifest.STOPPED
        rec.data["stopped"] = {"step": "a.md", "cause": stops.PARKED,
                               "why": "asks"}
        rec.save()
    began = (datetime.datetime.now(datetime.timezone.utc)
             - datetime.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    (runs / "f-1" / "events.jsonl").write_text(json.dumps(
        {"v": 1, "seq": 1, "ts": began, "run": "f-1", "leg": "f-1",
         "type": "run.started", "step": None, "data": {}}) + NL,
        encoding="utf-8")
    return runs


def test_a_run_cancelled_while_it_waits_is_not_charged_the_wait(
        tmp_path, monkeypatch):
    """the leg stopped to wait and wrote its own line with its spend; the
    cancel an hour later says cancelled, with neither the hour nor the spend
    again."""
    from agentweft.runner import door

    runs = a_leg_begun_an_hour_ago(tmp_path, monkeypatch, waits=True)
    door.closed_on(runs / "f-1", {"by": "operator:cli", "proof": "job"})
    [line] = journal_lines(runs, "f-1")
    assert line.cause == stops.INTERRUPT
    assert int(line.secs.rstrip("s")) < 60, line.secs
    assert line.spend.startswith("0 calls"), line.spend


def test_a_leg_that_died_before_its_end_is_closed_with_its_time_and_spend(
        tmp_path, monkeypatch):
    from agentweft.runner import door

    runs = a_leg_begun_an_hour_ago(tmp_path, monkeypatch, waits=False)
    door.closed_on(runs / "f-1", {"by": "operator:cli", "proof": "job"})
    [line] = journal_lines(runs, "f-1")
    assert int(line.secs.rstrip("s")) >= 3500, line.secs
    assert line.spend.startswith("3 calls"), line.spend


def test_the_nudge_landing_while_the_stop_is_written_loses_no_end(
        three, monkeypatch):
    """a step's call took the ask (Asked) before the listener's nudge to the
    main thread landed; the nudge then lands while the run writes its stop.
    the handoff and the leg's journal line are still written."""
    import _thread

    from agentweft.runner import summary

    runs, asked, run = three

    def taken(prompt, timeout=None, cap=3, step="?", provider=None):
        asked.append(step)
        stopping.halt()
        raise stopping.Asked()

    monkeypatch.setattr(engine, "call", taken)
    build = summary.build
    nudged = []

    def build_nudged(*a, **k):
        if not nudged:
            nudged.append(1)
            _thread.interrupt_main()
            for _ in range(100000):
                pass
        return build(*a, **k)

    monkeypatch.setattr(summary, "build", build_nudged)
    try:
        run("--force")
    except KeyboardInterrupt:
        pass
    assert nudged
    [first] = folders(runs)
    assert (runs / first / summary.FILE).is_file(), "the stop wrote no end"
    lines = journal_lines(runs, first)
    assert [s.cause for s in lines] == [stops.INTERRUPT]
    assert lines[0].handoff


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
