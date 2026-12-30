"""names, links and cut-short files that steer where a run writes: a run
writes into its own folder under runs/ and into the place, and nowhere a
name, a link or a half-written file leads it."""
import datetime
import errno
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from conftest import link_folder
from agentweft.guardrails import factsguard, rulings, snapshot
from agentweft.orchestrate import decisions
from agentweft.runner import begin, engine, manifest, prompts, state, worktrees

NL = chr(10)
FACT = {"scope": "pkg/a.py", "kind": "why", "claim": "parse raises",
        "why": "the caller counts on it",
        "source": 'seq 1 worker.md; evidence: pkg/a.py:5 "raise ValueError"'}


def a_flow(tmp_path, monkeypatch, name="ok", steps=(("a", []), ("b", []))):
    d = tmp_path / "flows" / name
    d.mkdir(parents=True)
    body = "name: " + name + NL + "steps:" + NL
    for role, extra in steps:
        body = body + "  - role: " + role + NL + "    prompt: " + role \
            + ".md" + NL
        for line in extra:
            body = body + "    " + line + NL
        (d / (role + ".md")).write_text("you are the " + role + "." + NL,
                                        encoding="utf-8")
    (d / "flow.yaml").write_text(body, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(engine, "call", lambda prompt, timeout=None, cap=3,
                        step="?", provider=None: ("done by " + step + NL,
                                                  False))
    return d


def ran(monkeypatch, *argv):
    monkeypatch.setattr(sys, "argv", ["run.py"] + list(argv))
    return engine.main()


def linked(link, to, folder=False):
    """-> `link`, made a symbolic link to `to`, a folder's a junction where
    this system or user cannot make one (`link_folder`); for a file the test
    is skipped there."""
    if folder and not os.path.exists(str(to)):
        # a junction is made only to a folder that is there; taken away
        # after, it is left dangling as a symbolic link would be
        os.mkdir(str(to))
        link_folder(link, to)
        os.rmdir(str(to))
        return Path(link)
    if folder:
        return link_folder(link, to)
    try:
        os.symlink(str(to), str(link), target_is_directory=folder)
    except (OSError, NotImplementedError) as e:
        pytest.skip("needs a symbolic link: " + str(e))
    return Path(link)


def everything(folder):
    return sorted(p.relative_to(folder).as_posix()
                  for p in Path(folder).rglob("*"))


def a_parked_run(tmp_path, monkeypatch):
    """-> the id of a run of `ok` that paused for the operator after a."""
    a_flow(tmp_path, monkeypatch,
           steps=(("a", ["pause: user"]), ("b", [])))
    assert ran(monkeypatch, "ok", "--force") != 0
    [run] = [p.name for p in (tmp_path / "runs").iterdir()
             if (p / manifest.FILE).is_file()]
    return run


@pytest.mark.parametrize("how", ["absolute", "up", "backslash", "non-ascii"])
def test_a_flow_named_by_a_path_is_refused_and_writes_nothing_outside_runs(
        tmp_path, monkeypatch, capsys, how):
    name = chr(0xf6) + "k" if how == "non-ascii" else "ok"
    d = a_flow(tmp_path, monkeypatch, name=name)
    if how == "absolute":
        args = [str(d), "--force"]
    else:
        (tmp_path / "other").mkdir()
        sep = "\\" if how == "backslash" else "/"
        args = [sep.join(["..", "flows", name]), "--force", "--flows",
                "other"]
    before = everything(tmp_path / "flows")
    assert ran(monkeypatch, *args) != 0
    assert "is not a flow name" in capsys.readouterr().out
    assert everything(tmp_path / "flows") == before
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        p for p in ["flows", "runs", "other"] if (tmp_path / p).exists())


@pytest.mark.parametrize("how", ["absolute", "dot", "dotdot", "backslash",
                                 "long", "long-in-bytes"])
def test_a_resume_of_a_run_id_that_is_no_folder_name_is_refused(
        tmp_path, monkeypatch, capsys, how):
    run = a_parked_run(tmp_path, monkeypatch)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    os.replace(str(tmp_path / "runs" / run), str(elsewhere / run))
    named = {"absolute": str(elsewhere / run), "dot": ".", "dotdot": "..",
             "backslash": "..\\elsewhere\\" + run,
             "long": "ok-" + "x" * 4000,
             "long-in-bytes": "ok-" + chr(0xe9) * 120}[how]
    before = everything(elsewhere)
    capsys.readouterr()
    assert ran(monkeypatch, "ok", "--resume", named) != 0
    assert "is not a run id" in capsys.readouterr().out
    assert everything(elsewhere) == before


@pytest.mark.parametrize("how", ["long", "long-in-bytes"])
def test_a_run_id_given_that_is_no_folder_name_is_refused(
        tmp_path, monkeypatch, capsys, how):
    a_flow(tmp_path, monkeypatch)
    given = {"long": "ok-" + "x" * 4093,
             "long-in-bytes": "ok-" + chr(0xe9) * 120}[how]
    monkeypatch.setenv(begin.RUN_ID, given)
    assert ran(monkeypatch, "ok", "--force") == 1
    assert begin.RUN_ID + " is not a run id" in capsys.readouterr().out
    assert not (tmp_path / "runs").exists() or not [
        p for p in (tmp_path / "runs").iterdir() if p.name.startswith("ok-")]


@pytest.mark.parametrize("how", ["long", "long-in-bytes"])
def test_a_run_id_given_that_is_no_folder_name_is_refused_on_the_json_face(
        tmp_path, monkeypatch, capsys, how):
    from agentweft.runner import output

    a_flow(tmp_path, monkeypatch)
    given = {"long": "ok-" + "x" * 4093,
             "long-in-bytes": "ok-" + chr(0xe9) * 120}[how]
    monkeypatch.setenv(begin.RUN_ID, given)
    monkeypatch.setattr(sys, "argv", ["run.py", "ok", "--force"])
    assert output.run("json", engine.main) == 1
    said = json.loads(capsys.readouterr().out.strip().split(NL)[-1])
    assert said["exit"] == 1
    assert said["head"].startswith(begin.RUN_ID + " is not a run id")


@pytest.mark.parametrize("cut", [NL, chr(13)])
def test_a_run_id_given_that_holds_a_line_break_is_refused(
        tmp_path, monkeypatch, capsys, cut):
    a_flow(tmp_path, monkeypatch)
    monkeypatch.setenv(begin.RUN_ID, "ok-a" + cut + "b")
    assert ran(monkeypatch, "ok", "--force") == 1
    assert begin.RUN_ID + " is not a run id" in capsys.readouterr().out
    assert not (tmp_path / "runs").exists() or not [
        p for p in (tmp_path / "runs").iterdir() if p.name.startswith("ok-")]


RUNS_ONE = "    command: [python, -m, pytest, -q, \"{test}\"]"
RED_TEST = ["gates:", "  - gate: red-test", RUNS_ONE]
# what the second step says, and the first where one that says what it writes
# has every other say it too
NONE = ["writes: none"]
ON_THE_PATH = {
    "a red-test gate": (RED_TEST, []),
    "a red-test gate on one file": ([
        "gates:", "  - gate: red-test", "    command: [python, t.py]"], []),
    "a red-first gate": (["gates:", "  - gate: red-first", RUNS_ONE], []),
    "a step that writes product code": (["writes: product"], NONE),
    "a step that writes tests": (["writes: tests"] + RED_TEST, NONE),
}
OFF_THE_PATH = {
    "no gate": ([], []),
    "steps that write nothing": (NONE, NONE),
    "a step that writes the spec": (["writes: spec"], NONE),
    "a length gate": (["gates:", "  - gate: length", "    max_lines: 9"], []),
    "a command gate": (["gates:", "  - gate: command",
                        "    command: [python, -c, pass]"], []),
    "a red-test gate on the claim alone": (
        ["gates:", "  - gate: red-test", "    marker: done"], []),
}


def two_steps(second, first, paused=()):
    return ("a", list(paused) + first), ("b", second)


def split_place(tmp_path, monkeypatch):
    """-> (a place whose path holds the path separator, the calls made from
    now on)."""
    calls = []
    monkeypatch.setattr(engine, "call", lambda *a, **kw: calls.append(a) or (
        "done" + NL, False))
    place = tmp_path / ("a" + os.pathsep + "b") / "repo"
    place.mkdir(parents=True)
    return place, calls


def refused(capsys, place):
    said = [l for l in capsys.readouterr().out.split(NL) if "PYTHONPATH" in l]
    return len(said) == 1 and repr(os.pathsep) in said[0] and \
        str(place) in said[0]


@pytest.mark.parametrize("runs", sorted(ON_THE_PATH) + ["baseline: on"])
def test_a_flow_that_runs_tests_is_refused_where_the_separator_splits_its_path(
        tmp_path, monkeypatch, capsys, runs):
    d = a_flow(tmp_path, monkeypatch,
               steps=two_steps(*ON_THE_PATH.get(runs, ([], []))))
    if runs not in ON_THE_PATH:
        flow = d / "flow.yaml"
        flow.write_text(runs + NL + flow.read_text(encoding="utf-8"),
                        encoding="utf-8")
    place, calls = split_place(tmp_path, monkeypatch)
    assert ran(monkeypatch, "ok", "--force", "--workdir", str(place)) == 1
    assert calls == []
    assert refused(capsys, place)
    assert everything(place) == []


@pytest.mark.parametrize("steps", sorted(OFF_THE_PATH))
def test_a_flow_that_runs_no_tests_runs_where_the_separator_is_in_its_path(
        tmp_path, monkeypatch, capsys, steps):
    a_flow(tmp_path, monkeypatch, steps=two_steps(*OFF_THE_PATH[steps]))
    place, calls = split_place(tmp_path, monkeypatch)
    assert ran(monkeypatch, "ok", "--force", "--workdir", str(place)) == 0
    assert len(calls) == 2
    assert "PYTHONPATH" not in capsys.readouterr().out


@pytest.mark.parametrize("runs", sorted(ON_THE_PATH) + ["nothing more"])
def test_a_resume_is_judged_by_what_its_flow_runs_as_a_start_is(
        tmp_path, monkeypatch, capsys, runs):
    paused = ["pause: user"]
    d = a_flow(tmp_path, monkeypatch, steps=two_steps([], [], paused))
    place, calls = split_place(tmp_path, monkeypatch)
    assert ran(monkeypatch, "ok", "--force", "--workdir", str(place)) != 0
    assert len(calls) == 1
    [run] = [p.name for p in (tmp_path / "runs").iterdir()
             if (p / manifest.FILE).is_file()]
    if runs in ON_THE_PATH:
        shutil.rmtree(str(d))
        a_flow(tmp_path, monkeypatch,
               steps=two_steps(*ON_THE_PATH[runs], paused))
        monkeypatch.setattr(engine, "call", lambda *a, **kw: calls.append(
            a) or ("done" + NL, False))
    capsys.readouterr()
    code = ran(monkeypatch, "ok", "--resume", run, "--force")
    if runs in ON_THE_PATH:
        assert code == 1 and len(calls) == 1
        assert refused(capsys, place)
    else:
        assert code == 0 and len(calls) == 2


def test_a_run_id_given_that_names_a_link_is_not_written_through(
        tmp_path, monkeypatch):
    a_flow(tmp_path, monkeypatch)
    victim = tmp_path / "victim"
    victim.mkdir()
    (tmp_path / "runs").mkdir()
    link_folder(tmp_path / "runs" / "ok-linked", victim)
    monkeypatch.setenv(begin.RUN_ID, "ok-linked")
    assert ran(monkeypatch, "ok", "--force") == 0
    assert list(victim.iterdir()) == []


def test_a_dangling_link_at_a_run_id_is_stepped_past(tmp_path, monkeypatch):
    a_flow(tmp_path, monkeypatch)
    (tmp_path / "runs").mkdir()
    linked(tmp_path / "runs" / "ok-linked", tmp_path / "nothing",
           folder=True)
    monkeypatch.setenv(begin.RUN_ID, "ok-linked")
    assert ran(monkeypatch, "ok", "--force") == 0
    assert not (tmp_path / "nothing").exists()


def test_the_journal_is_not_appended_through_a_link(tmp_path, monkeypatch):
    victim = tmp_path / "victim.txt"
    victim.write_text("theirs" + NL, encoding="utf-8")
    a_flow(tmp_path, monkeypatch)
    (tmp_path / "runs").mkdir()
    journal = linked(tmp_path / "runs" / "journal.md", victim)
    assert ran(monkeypatch, "ok", "--force") == 0
    assert victim.read_text(encoding="utf-8") == "theirs" + NL
    assert not journal.is_symlink()
    assert "  ok  " in journal.read_text(encoding="utf-8")


def test_a_worktree_path_already_there_is_refused(tmp_path, monkeypatch):
    victim = tmp_path / "victim"
    victim.mkdir()
    (tmp_path / "runs" / worktrees.FOLDER).mkdir(parents=True)
    linked(tmp_path / "runs" / worktrees.FOLDER / "ok-1", victim,
           folder=True)
    project = tmp_path / "project"
    project.mkdir()
    (project / "app.py").write_text("x = 1" + NL, encoding="utf-8")
    for args in (["init", "-q"], ["add", "app.py"],
                 ["commit", "-q", "-m", "start"]):
        subprocess.run(["git", "-C", str(project), "-c", "user.name=t",
                        "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
                       + args, check=True, capture_output=True)
    monkeypatch.setattr(worktrees, "where", lambda fm, named: project)
    with pytest.raises(ValueError) as e:
        worktrees.make({}, None, "ok-1", "HEAD")
    assert "already there" in str(e.value)
    assert list(victim.iterdir()) == []


def test_a_ruling_is_not_appended_through_a_linked_decisions_md(tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("theirs" + NL, encoding="utf-8")
    place = tmp_path / "place"
    place.mkdir()
    linked(place / decisions.FILE, victim)
    with pytest.raises(ValueError) as e:
        rulings.Kept(place).record("keep red", "the button", by="answer")
    assert "link" in str(e.value)
    assert victim.read_text(encoding="utf-8") == "theirs" + NL


def test_putting_decisions_md_back_replaces_a_link_a_step_left(tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("theirs" + NL, encoding="utf-8")
    place = tmp_path / "place"
    place.mkdir()
    kept = rulings.Kept(place)
    kept.record("keep red", "the button", by="answer")
    mine = (place / decisions.FILE).read_bytes()
    os.unlink(str(place / decisions.FILE))
    linked(place / decisions.FILE, victim)
    assert "was changed by worker.md" in kept.check("worker.md")
    assert victim.read_text(encoding="utf-8") == "theirs" + NL
    assert not (place / decisions.FILE).is_symlink()
    assert (place / decisions.FILE).read_bytes() == mine


def test_the_index_is_neither_read_nor_written_through_a_link(tmp_path,
                                                             monkeypatch):
    victim = tmp_path / "victim.txt"
    victim.write_text("theirs" + NL, encoding="utf-8")
    a_flow(tmp_path, monkeypatch)
    (tmp_path / "runs").mkdir()
    index = linked(tmp_path / "runs" / "index.md", victim)
    assert ran(monkeypatch, "ok", "--force") == 0
    assert victim.read_text(encoding="utf-8") == "theirs" + NL
    assert not index.is_symlink()
    said = index.read_text(encoding="utf-8")
    assert "  ok  " in said and "theirs" not in said


def a_place(tmp_path):
    place = tmp_path / "place"
    (place / "pkg").mkdir(parents=True)
    (place / "pkg" / "a.py").write_text(
        "def f():" + NL + "    pass" + NL + NL + NL
        + '    raise ValueError("x")' + NL, encoding="utf-8")
    return place


def test_facts_are_not_written_through_a_linked_facts_folder(tmp_path):
    place = a_place(tmp_path)
    victim = tmp_path / "victim"
    victim.mkdir()
    linked(place / "facts", victim, folder=True)
    fact, why = factsguard.Store(place).add(factsguard.Proposal(dict(FACT)),
                                            factsguard.Record(place))
    assert fact is None and "link" in why, why
    assert list(victim.iterdir()) == []


def test_putting_facts_back_replaces_a_link_a_step_left(tmp_path):
    place = a_place(tmp_path)
    victim = tmp_path / "victim.txt"
    victim.write_text("theirs" + NL, encoding="utf-8")
    store = factsguard.Store(place)
    fact, why = store.add(factsguard.Proposal(dict(FACT)),
                          factsguard.Record(place))
    assert fact is not None, why
    index = place / "facts" / "INDEX.md"
    mine = index.read_bytes()
    os.unlink(str(index))
    linked(index, victim)
    assert "was changed by worker.md" in store.check("worker.md")
    assert victim.read_text(encoding="utf-8") == "theirs" + NL
    assert not index.is_symlink() and index.read_bytes() == mine


@pytest.mark.parametrize("at", ["facts", "facts/pkg"])
def test_putting_facts_back_never_writes_or_deletes_through_a_link(
        tmp_path, at):
    place = a_place(tmp_path)
    store = factsguard.Store(place)
    fact, why = store.add(factsguard.Proposal(dict(FACT)),
                          factsguard.Record(place))
    assert fact is not None, why
    mine = dict(store.data)
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "theirs.md").write_text("theirs" + NL, encoding="utf-8")
    shutil.rmtree(str(place / at))
    link_folder(place / at, victim)
    assert "changed by worker.md" in store.check("worker.md")
    assert everything(victim) == ["theirs.md"]
    assert (victim / "theirs.md").read_text(encoding="utf-8") == "theirs" + NL
    assert not factsguard.is_link(place / at)
    assert dict((rel, (place / rel).read_bytes()) for rel in mine) == mine


def test_a_fact_is_not_added_through_a_linked_folder_inside_facts(tmp_path):
    place = a_place(tmp_path)
    (place / "facts").mkdir()
    victim = tmp_path / "victim"
    victim.mkdir()
    link_folder(place / "facts" / "pkg", victim)
    store = factsguard.Store(place)
    fact, why = store.add(factsguard.Proposal(dict(FACT)),
                          factsguard.Record(place))
    assert fact is None and "link" in why, why
    assert list(victim.iterdir()) == []
    assert store.check("worker.md") == ""
    assert factsguard.is_link(place / "facts" / "pkg")


@pytest.mark.parametrize("cut", ["half", "empty"])
def test_a_resume_of_a_run_whose_manifest_is_cut_short_is_refused(
        tmp_path, monkeypatch, capsys, cut):
    run = a_parked_run(tmp_path, monkeypatch)
    path = tmp_path / "runs" / run / manifest.FILE
    data = path.read_bytes()
    path.write_bytes(data[:len(data) // 2] if cut == "half" else b"")
    capsys.readouterr()
    assert ran(monkeypatch, "ok", "--resume", run) != 0
    said = capsys.readouterr().out
    assert "can't be read" in said and "nothing left to run" not in said


class Full(object):
    """io.open for the length of one save: a file opened to write takes
    the first few bytes it is given and then the disk is full."""

    def __init__(self, monkeypatch):
        self.real = io.open
        monkeypatch.setattr(io, "open", self.open)
        # python 3.10's pathlib took io.open into its accessor as it loaded,
        # so a Path's own writes never see the patch above
        accessor = getattr(pathlib, "_NormalAccessor", None)
        if accessor is not None:
            monkeypatch.setattr(accessor, "open", staticmethod(self.open))

    def open(self, file, mode="r", *a, **kw):
        f = self.real(file, mode, *a, **kw)
        if not any(c in mode for c in "wax+"):
            return f
        real_write = f.write

        def write(data):
            real_write(data[:8])
            f.flush()
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        f.write = write
        return f


def test_the_rulings_record_is_kept_whole_when_the_disk_fills(
        tmp_path, monkeypatch):
    place = tmp_path / "place"
    place.mkdir()
    folder = tmp_path / "run"
    kept = rulings.Kept(place)
    kept.keep_in(folder)
    kept.record("keep red", "the button", by="answer")
    was = json.loads((folder / rulings.FILE).read_text(encoding="utf-8"))
    kept.written.append({"by": "lead", "sha256": "0" * 64})
    with monkeypatch.context() as m:
        Full(m)
        with pytest.raises(OSError):
            kept.save()
    assert json.loads((folder / rulings.FILE).read_text(
        encoding="utf-8")) == was
    assert sorted(p.name for p in folder.iterdir()) == [rulings.FILE]


def test_the_start_snapshot_is_kept_whole_when_the_disk_fills(
        tmp_path, monkeypatch):
    place = tmp_path / "place"
    place.mkdir()
    (place / "app.py").write_text("x = 1" + NL, encoding="utf-8")
    folder = tmp_path / "run"
    shot = snapshot.Snapshot(place)
    shot.save(folder)
    was = (folder / snapshot.FILE).read_bytes()
    with monkeypatch.context() as m:
        Full(m)
        with pytest.raises(OSError):
            shot.save(folder)
    assert (folder / snapshot.FILE).read_bytes() == was
    assert snapshot.load(folder) is not None
    assert sorted(p.name for p in folder.iterdir()) == [snapshot.FILE]


class FullFor(Full):
    """Full, for the files whose name starts with `name` alone."""

    def __init__(self, monkeypatch, name):
        self.name = name
        Full.__init__(self, monkeypatch)

    def open(self, file, mode="r", *a, **kw):
        if not os.path.basename(str(file)).startswith(self.name):
            return self.real(file, mode, *a, **kw)
        return Full.open(self, file, mode, *a, **kw)


def test_a_stop_whose_disk_fills_leaves_no_cut_why_md(tmp_path, monkeypatch):
    a_flow(tmp_path, monkeypatch, steps=(("a", ["pause: user"]), ("b", [])))
    FullFor(monkeypatch, "why.md")
    try:
        ran(monkeypatch, "ok", "--force")
    except OSError:
        pass
    [run] = [p for p in (tmp_path / "runs").iterdir()
             if (p / manifest.FILE).is_file()]
    assert not (run / "why.md").exists()
    assert not [p for p in run.iterdir() if p.name.startswith("why.md")]


def test_a_line_written_after_one_the_disk_cut_short_is_read(tmp_path,
                                                             monkeypatch):
    from agentweft.runner import ending, events, stops

    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    folder = tmp_path / "runs" / "f-1"
    manifest.Manifest.new(folder, "f-1", "f", "f", ["a.md"], ("d", {})).save()
    at = datetime.datetime(2026, 12, 3, 13, 58, 26)
    task = types.SimpleNamespace(output="done", verdict="ok", meta={})

    def written(n):
        events.emit(folder, events.LEG_ENDED, data={"n": n})
        ending.journal("f", "ok", at, run="f-" + str(n))
        manifest.task_done(folder, "a.md", n, "- f.py", task)

    written(1)
    for path in (folder / events.FILE, tmp_path / "runs" / "journal.md",
                 folder / manifest.TASKS):
        with open(path, "ab") as f:
            f.write(b'{"v": 1, "se')
    written(2)
    assert [e["data"]["n"] for e in events.read(folder)] == [1, 2]
    lines = (tmp_path / "runs" / "journal.md").read_text(encoding="utf-8")
    assert [(l.when[:10], l.run) for l in map(stops.read, lines.splitlines())
            if l] == [("2026-12-03", "f-1"), ("2026-12-03", "f-2")]
    assert sorted(manifest.tasks_done(folder, "a.md")) == [(1, "- f.py"),
                                                           (2, "- f.py")]


def a_run_asking(tmp_path, monkeypatch, run="f-1"):
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    record = manifest.Manifest.new(tmp_path / "runs" / run, run, "f", "f",
                                   ["a.md"], ("d", {}), workdir=str(tmp_path))
    record.data["state"] = manifest.STOPPED
    record.data["stopped"] = {"step": "a.md", "cause": "parked", "why": "?"}
    record.save()
    (tmp_path / "runs" / ".legs").mkdir()


def test_a_cancel_the_disk_has_no_room_for_asks_nothing(tmp_path,
                                                        monkeypatch):
    from agentweft.runner import door, stopping

    a_run_asking(tmp_path, monkeypatch)
    with monkeypatch.context() as m:
        FullFor(m, "f-1.stop")
        m.setattr(stopping, "open", io.open, raising=False)
        with pytest.raises(ValueError, match="cannot write"):
            door.cancel("f-1")
    assert stopping.held("f-1") is None
    assert door.status("f-1")["status"] == "input_required"


@pytest.mark.parametrize("name", ["f-1.settling", "manifest.json"])
def test_a_run_that_cannot_be_closed_for_now_is_still_read(
        tmp_path, monkeypatch, name):
    from agentweft.runner import door, stopping

    a_run_asking(tmp_path, monkeypatch)
    stopping.stop_run("f-1", "operator:cli")
    with monkeypatch.context() as m:
        FullFor(m, name)
        m.setattr(door, "open", io.open, raising=False)
        found = door.status("f-1")
        assert found["status"] == "input_required" and found["stopping"]
        with pytest.raises(ValueError, match="cannot write"):
            door.cancel("f-1")
    assert door.status("f-1")["status"] == "cancelled"


@pytest.mark.parametrize("verb", ["start", "answer"])
def test_a_leg_whose_words_do_not_fit_the_disk_holds_no_place(
        tmp_path, monkeypatch, verb):
    from agentweft.runner import door

    a_run_asking(tmp_path, monkeypatch)
    monkeypatch.setattr(door, "spawn", lambda *a: pytest.fail("it started"))
    monkeypatch.setattr(door, "flow_args", lambda: [])
    place = tmp_path / "place"
    place.mkdir()
    was = manifest.load(tmp_path / "runs" / "f-1")
    was.data["workdir"] = str(place)
    was.save()
    with monkeypatch.context() as m:
        FullFor(m, "f-20")
        with pytest.raises(ValueError, match="cannot write"):
            if verb == "start":
                door.start("f", task="paint it", place=place, detached=True)
            else:
                door.next_leg("f-1", {"run": "f-1", "flow": "f"},
                              ["--answer", "red"], {}, True)
    assert door.holder(place) is None
    legs = tmp_path / "runs" / ".legs"
    assert [p.name for p in legs.iterdir() if p.suffix != ".door"] == []


@pytest.mark.parametrize("detached", [True, False])
def test_a_start_whose_disk_fills_once_its_leg_runs_still_names_the_leg(
        tmp_path, monkeypatch, detached):
    from agentweft.runner import door

    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(door, "LAUNCH", [sys.executable, "-S", "-c", "pass"])
    monkeypatch.setattr(door, "flow_args", lambda: [])
    place = tmp_path / "place"
    place.mkdir()
    real, started = subprocess.Popen, []
    with monkeypatch.context() as m:

        def popen(argv, *a, **kw):
            p = real(argv, *a, **kw)
            # `ps` is started here too where there is no /proc
            if argv[:len(door.LAUNCH)] == door.LAUNCH:
                started.append(p)
                FullFor(m, "")
            return p

        m.setattr(door.subprocess, "Popen", popen)
        try:
            said = door.start("f", place=place, detached=detached)
        finally:
            started[0].wait()
    assert said == {"run": said["run"],
                    **({"pid": started[0].pid} if detached else {"exit": 0})}
    assert door.holder(place) == (said["run"] if detached else None)


class FullFrom(Full):
    """no room on the disk from the `n`th file on that is opened to write."""

    def __init__(self, monkeypatch, n):
        self.left = n
        Full.__init__(self, monkeypatch)

    def open(self, file, mode="r", *a, **kw):
        if any(c in mode for c in "wax+"):
            self.left = self.left - 1
            if self.left < 1:
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC),
                              str(file))
        return self.real(file, mode, *a, **kw)


@pytest.mark.parametrize("verb", ["start", "answer"])
def test_a_disk_full_at_any_write_before_a_leg_starts_is_one_line(
        tmp_path, monkeypatch, verb):
    from agentweft.runner import door

    class Started(Exception):
        pass

    def popen(*a, **kw):
        raise Started()

    a_run_asking(tmp_path, monkeypatch)
    monkeypatch.setattr(door, "flow_args", lambda: [])
    monkeypatch.setattr(door.subprocess, "Popen", popen)
    place = tmp_path / "place"
    place.mkdir()
    was = manifest.load(tmp_path / "runs" / "f-1")
    was.data["workdir"] = str(place)
    was.save()
    for n in range(1, 20):
        with monkeypatch.context() as m:
            m.setattr(door, "open", FullFrom(m, n).open, raising=False)
            try:
                if verb == "start":
                    door.start("f", task="paint it", place=place,
                               detached=True)
                else:
                    door.next_leg("f-1", {"run": "f-1", "flow": "f"},
                                  ["--answer", "red"], {}, True)
            except ValueError as e:
                assert "cannot write in" in str(e)
            except Started:
                break
        assert door.holder(place) is None
        assert [p.name for p in (tmp_path / "runs" / ".legs").iterdir()
                if p.suffix != ".door"] == []
    assert 2 < n < 19
