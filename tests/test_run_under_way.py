"""a run cut off from outside leaves its last state: handoff.md and the
console are written after every step, and nobody reads that head as the
handoff of a run that ended."""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

sys.path.insert(0, ".")
from agentweft.bench import ladder
from agentweft.mcp import server
from agentweft.runner import door, manifest, stops, taskstate, underway
from test_fix_with_test_flow import (BROKEN, FIXED, FLOWS, NL, PATCHER, TEST,
                                     WORKER)
from test_run_end_order import a_run

ROOT = Path(__file__).resolve().parents[1]
TASK = "add(1, 2) returns -1"

# the run in a process of its own, ended by os._exit as a kill ends it: no
# handler runs and no buffer is flushed
KILLED = textwrap.dedent('''
    import os, sys
    from pathlib import Path
    sys.path[:0] = [{root!r}]
    from agentweft.providers import cli_provider, fake_provider, launcher
    from agentweft.runner import acceptance, engine, state
    here = Path({here!r})
    os.chdir(here)
    place = here / "project"

    def call(prompt, timeout=None, cap=3, step="?", provider=None):
        if step == "worker.md":
            (place / "tests" / "test_calc.py").write_text({test!r},
                                                          encoding="utf-8")
            return {worker!r}, False
        if step == "patcher.md":
            (place / "calc.py").write_text({fixed!r}, encoding="utf-8")
            return {patcher!r}, False
        if {dies!r}:
            os._exit(9)
        (here / "retro-prompt.md").write_text(prompt, encoding="utf-8")
        return fake_provider.NOTHING_TO_KEEP, False

    engine.call = call
    acceptance.asked = lambda run, trail, fm: os._exit(9) if {dies!r} else None
    launcher.search = lambda name: str(here / "no-bin" / name)
    cli_provider.CliProvider.version = lambda self: cli_provider.FLOOR
    cli_provider.CliProvider.auth_status = lambda self: (0, "claude.ai", "")
    state.RUNS = here / "runs"
    state.STATE_DIR = here / "state"
    state.STATE = here / "state.json"
    if {at!r}:
        from agentweft.runner import loop
        real = loop.check_step

        def dies(run, route, step, *args, **kw):
            if step == {at!r}:
                os._exit(9)
            return real(run, route, step, *args, **kw)
        loop.check_step = dies
    sys.argv = ["run.py", "fix-with-test", "--force", "--flows", {flows!r}] \\
        + {more!r}
    sys.exit(engine.main())
''')


def ran(tmp_path, more, at="", dies=True):
    script = tmp_path / "killed.py"
    script.write_text(KILLED.format(
        root=str(ROOT), here=str(tmp_path), test=TEST, fixed=FIXED,
        worker=WORKER, patcher=PATCHER, flows=str(FLOWS), more=more, at=at,
        dies=dies), encoding="utf-8")
    with open(tmp_path / "console.txt", "wb") as console:
        return subprocess.run([sys.executable, str(script)], stdout=console,
                              stderr=subprocess.PIPE, cwd=str(tmp_path))


def killed(tmp_path, at=""):
    """-> (the folder of a run killed as it judges the step `at`, or once
    every step has passed; what its redirected console holds)."""
    project = tmp_path / "project"
    (project / "tests").mkdir(parents=True)
    (project / "conftest.py").write_text("", encoding="utf-8")
    (project / "calc.py").write_text(BROKEN, encoding="utf-8")
    r = ran(tmp_path, ["--workdir", "project", "--task", TASK], at)
    said = (tmp_path / "console.txt").read_text(encoding="utf-8")
    assert r.returncode == 9, said + r.stderr.decode("utf-8", "replace")
    [folder] = [p for p in (tmp_path / "runs").iterdir()
                if (p / manifest.FILE).is_file()]
    return folder, said


def seen_from(folder, monkeypatch, living):
    """the run's record as another process reads it, its leg up or gone."""
    monkeypatch.setattr("agentweft.runner.state.RUNS", folder.parent)
    with monkeypatch.context() as m:
        if living:
            m.setattr(door, "up", lambda leg: True)
        return door.status(folder.name)


def test_a_run_killed_in_its_second_step_leaves_its_head_and_its_console(
        tmp_path, monkeypatch):
    folder, console = killed(tmp_path, at="patcher.md")
    assert "started worker.md" in console
    head = (folder / "handoff.md").read_text(encoding="utf-8").split(NL)
    assert head[0] == ("# fix-with-test " + folder.name + ": under way when"
                       " last written, after worker.md")
    assert "last finished step: worker.md (ok)" in head
    [gates] = [l for l in head if l.startswith("last gates: ")]
    assert gates.startswith("last gates: on worker.md: ")
    assert "red-test passed" in gates
    assert "the step after it: patcher.md" in head
    assert "not run, or to run again: patcher.md" in head
    at = head.index("to carry on")
    assert "--resume " + folder.name in head[at + 1]
    assert underway.is_one(head)

    # while its process is up nobody is handed a head
    found = seen_from(folder, monkeypatch, True)
    assert found["status"] == taskstate.WORKING
    assert found["head"] is None and found["handoff"]["md"] is None
    told = server.result_of(found)
    assert told["kind"] == "working" and told["head"] is None

    # once it is gone the run reads as cut off, never as ended
    found = seen_from(folder, monkeypatch, False)
    assert (found["status"], found["reason"]) == (taskstate.FAILED,
                                                  taskstate.FAULT)
    assert found["exit"] == stops.EXIT_STOP
    assert found["head"].startswith(head[0])
    assert "--resume " + folder.name in found["head"]
    assert os.path.isfile(found["handoff"]["md"])
    assert "cut off after worker.md" in found["outcome"]
    assert "cut off after worker.md" in server.line_of(found)
    assert "handoff_late" not in found

    # the bench scores ended runs only
    assert ladder.runs_in([str(folder.parent)]) == []
    assert ladder.score_run(folder) is None

    # a cancel says so on the title, and nothing carries the run on
    found = door.cancel(folder.name)
    assert found["status"] == taskstate.CANCELLED
    head = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "under way" not in head
    assert head.split(NL)[0].startswith("# fix-with-test " + folder.name
                                        + ": cancelled")
    assert "--resume" not in head
    assert "# fix-with-test" not in server.line_of(found)
    assert ladder.runs_in([str(folder)]) == []


def test_a_run_killed_after_its_last_step_says_what_is_left_is_its_end(
        tmp_path, monkeypatch):
    folder, console = killed(tmp_path)
    assert "started patcher.md" in console
    head = (folder / "handoff.md").read_text(encoding="utf-8")
    assert "after patcher.md" in head.split(NL)[0]
    assert "the step after it: none; what is left is the run's end" in head
    found = seen_from(folder, monkeypatch, False)
    assert found["outcome"] == door.CUT_END


def test_a_run_killed_in_its_second_step_is_carried_on_to_its_end(
        tmp_path, monkeypatch):
    folder, _ = killed(tmp_path, at="patcher.md")
    r = ran(tmp_path, ["--resume", folder.name], dies=False)
    said = (tmp_path / "console.txt").read_text(encoding="utf-8")
    assert r.returncode == 0, said + r.stderr.decode("utf-8", "replace")
    assert "started worker.md" not in said
    assert "started patcher.md" in said
    found = seen_from(folder, monkeypatch, False)
    assert found["status"] == taskstate.COMPLETED
    assert found["leg"] != folder.name
    assert ": done" in found["head"].split(NL)[0]
    # the retro is handed the whole handoff of the end, never this head
    prompt = (tmp_path / "retro-prompt.md").read_text(encoding="utf-8")
    assert "handoff.md:" in prompt
    assert underway.SAID not in prompt
    # of the two legs, the bench scores the one that ended
    assert [f.name for f in ladder.runs_in([str(folder.parent)])] == [
        found["leg"]]


class Entry(object):
    def __init__(self, step, outcome, gates=()):
        self.step = step
        self.written = {"outcome": outcome, "gates": list(gates)}


def test_a_failed_gate_is_one_line_and_a_step_sent_back_runs_again():
    head = underway.lines("f", "r-1", [
        Entry("a.md", "ok", [{"gate": "suite", "ok": True}]),
        Entry("b.md", "gate failed", [
            {"gate": "suite", "ok": False, "detail": "1 failed" + NL + "x" * 999},
            {"gate": "lint", "ok": True, "skipped": True}]),
        Entry("lead.md", "decided")],
        [{"step": "a.md", "state": manifest.PASSED},
         {"step": "b.md", "state": manifest.REDO},
         {"step": "c.md", "state": manifest.NOT_RUN}],
        "b.md", "3 calls", "agentweft f --resume r-1")
    [gates] = [l for l in head if l.startswith("last gates: ")]
    assert gates.startswith("last gates: on b.md: suite failed (1 failed x")
    assert gates.endswith("...); lint skipped")
    assert "last finished step: lead.md (decided)" in head
    assert "not run, or to run again: b.md, c.md" in head
    assert not any(NL in l for l in head)


def test_a_head_that_cannot_be_written_never_ends_the_run(
        tmp_path, monkeypatch, capsys):
    tried = []

    def full(folder, said):
        tried.append(said[0])
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(underway, "write", full)
    folder, _ = a_run(tmp_path, monkeypatch, PATCHER)
    assert len(tried) == 2
    assert manifest.load(folder).data["state"] == manifest.FINISHED
    assert "No space left on device" in capsys.readouterr().out
    head = (folder / "handoff.md").read_text(encoding="utf-8").split(NL)
    assert ": done" in head[0]
    assert not underway.is_one(head)
    assert ladder.runs_in([str(folder)]) == [folder]


def test_no_lines_are_no_head_under_way():
    assert not underway.is_one([])
    assert underway.cut_after([]) == ""
