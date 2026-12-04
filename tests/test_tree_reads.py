"""what a leg's tree reads say when they cannot see the tree: the end a leg
writes proves only what its close showed, and a host lists its processes
from /proc when it has it, `ps` where it has not, and reads nothing as
empty when it has neither. no process is started."""
import json
import sys

sys.path.insert(0, ".")
from agentweft.runner import state as runs_state
from agentweft.runner import tree

LEG = "f-2026-12-04-100001"


def owning(tmp_path, monkeypatch, kind, leg=LEG):
    monkeypatch.setattr(runs_state, "RUNS", tmp_path / "runs")
    (tmp_path / "runs" / ".legs").mkdir(parents=True, exist_ok=True)
    said = {"pid": 1, "born": "1", "kind": kind, "run": leg}
    if kind == tree.SESSION:
        said["sid"] = 1
    monkeypatch.setattr(tree, "OWNED", {"leg": leg, "kind": kind,
                                        "said": said, "run": leg})
    monkeypatch.setattr(tree.time, "sleep", lambda s: None)
    return said


def registered(said, leg=LEG):
    tree.registration(leg).write_text(json.dumps(said), encoding="utf-8")


def ended(leg=LEG, **end):
    tree.end_path(leg).write_text(json.dumps(dict({"pid": 1, "at": 0},
                                                  **end)), encoding="utf-8")


def test_a_close_that_cannot_read_its_tree_writes_no_proof(tmp_path,
                                                           monkeypatch):
    said = owning(tmp_path, monkeypatch, tree.SESSION)
    registered(said)
    monkeypatch.setattr(tree, "members", lambda l, said=None: None)
    end = tree.close(LEG)
    assert (end["kind"], end["proof"]) == (tree.SESSION, None)
    assert json.loads(tree.end_path(LEG).read_text())["proof"] is None
    assert tree.proved(LEG) is None


def test_a_close_whose_member_outlives_every_try_writes_no_proof(
        tmp_path, monkeypatch):
    said = owning(tmp_path, monkeypatch, tree.JOB)
    registered(said)
    monkeypatch.setattr(tree, "members", lambda l, said=None: [777])
    monkeypatch.setattr(tree, "end_pid", lambda pid: None)
    end = tree.close(LEG)
    assert (end["kind"], end["proof"]) == (tree.JOB, None)
    assert tree.proved(LEG) is None


def test_a_close_that_shows_its_tree_empty_proves_it_by_its_kind(
        tmp_path, monkeypatch):
    said = owning(tmp_path, monkeypatch, tree.LEDGER)
    registered(said)
    monkeypatch.setattr(tree, "members", lambda l, said=None: [])
    assert tree.close(LEG)["proof"] == tree.LEDGER
    assert tree.proved(LEG) == tree.LEDGER


def test_an_end_proves_only_the_kind_the_leg_registered(tmp_path,
                                                        monkeypatch):
    monkeypatch.setattr(runs_state, "RUNS", tmp_path / "runs")
    (tmp_path / "runs" / ".legs").mkdir(parents=True)
    job = {"pid": 4242, "born": "1", "kind": tree.JOB, "name": "x",
           "run": LEG}
    registered(job)
    # an end an older close wrote when it could not show the tree empty
    ended(kind=tree.JOB, proof=tree.LEG_EXIT)
    assert tree.proved(LEG) is None
    ended(kind=tree.SESSION, proof=tree.SESSION)
    assert tree.proved(LEG) is None
    ended(kind=tree.JOB, proof=tree.JOB)
    assert tree.proved(LEG) == tree.JOB
    registered(dict(job, kind=tree.NONE))
    ended(kind=tree.NONE, proof=tree.LEG_EXIT)
    assert tree.proved(LEG) == tree.LEG_EXIT


def proc_of(tmp_path, listed):
    proc = tmp_path / "proc"
    for pid, pgid in listed:
        (proc / str(pid)).mkdir(parents=True)
        # the command, in brackets, may hold spaces and brackets
        (proc / str(pid) / "stat").write_text(
            "%d (a (b) c) S 1 %d 7 0 0" % (pid, pgid), encoding="utf-8")
    (proc / "self").mkdir()
    (proc / "self" / "stat").write_text("9 (py) R 1 9 9 0", encoding="utf-8")
    (proc / "sys").mkdir()
    return proc


def no_ps(monkeypatch):
    def refused(*a, **k):
        raise FileNotFoundError("ps")
    monkeypatch.setattr(tree.subprocess, "run", refused)


def test_a_host_with_proc_and_no_ps_lists_its_processes(tmp_path,
                                                        monkeypatch):
    monkeypatch.setattr(tree, "PROC", proc_of(tmp_path, [(1, 1), (42, 40)]))
    no_ps(monkeypatch)
    assert sorted(tree.table()) == [(1, 1), (42, 40)]


def test_a_host_with_neither_proc_nor_ps_reads_its_tree_as_unknown(
        tmp_path, monkeypatch):
    monkeypatch.setattr(runs_state, "RUNS", tmp_path / "runs")
    (tmp_path / "runs" / ".legs").mkdir(parents=True)
    monkeypatch.setattr(tree, "PROC", tmp_path / "no-proc")
    no_ps(monkeypatch)
    assert tree.table() is None
    registered({"pid": 4242, "born": "1", "kind": tree.SESSION, "sid": 4242,
                "run": LEG})
    assert tree.members(LEG) is None
    assert tree.empty(LEG) is None
