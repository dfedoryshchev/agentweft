"""a path on a share the place is not on, in a step's answer, a session's tool
call or a project file, is outside the place as it is written: windows asks
the host for it as soon as anything resolves it, so nothing here may."""
import os
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.clients import guard
from agentweft.runner import brief, door, ruling, taskstate
from agentweft.runner.run import Run

SHARES = ["//host.example/s/a.md", "\\\\host.example\\s\\a.md",
          "//?/UNC/host.example/s/a.md", "\\\\?\\UNC\\host.example\\s\\a.md"]


@pytest.fixture
def resolved(monkeypatch):
    """every path given to the resolver; one on the host is never opened."""
    seen, real = [], os.path.realpath

    def realpath(path, **how):
        seen.append(str(path))
        return str(path) if "host.example" in str(path) \
            else real(path, **how)

    monkeypatch.setattr(os.path, "realpath", realpath)
    monkeypatch.setattr(Path, "resolve", lambda self, strict=False: Path(
        realpath(self)))
    return seen


def asked_host(seen):
    return [p for p in seen if "host.example" in p]


@pytest.mark.parametrize("path", SHARES)
def test_a_cite_on_a_share_is_outside_and_never_resolved(tmp_path, resolved,
                                                         path):
    place = str(tmp_path)
    assert ruling.cited(path + ":1", ["- " + path + ":1"], place) is None
    assert ruling.as_found(place, path) is None
    assert ruling.now_of(place, path) is None
    assert ruling.lines_of(place, path, 1, 1) == (
        None, path + " is outside the place")
    assert ruling.misquote(path + ':1 "a line"', place) == (
        'the answer quotes "a line" from ' + path + ":1, and " + path
        + " is outside the place")
    assert asked_host(resolved) == []


@pytest.mark.parametrize("path", SHARES)
def test_a_must_not_miss_line_on_a_share_quotes_nothing_unresolved(
        tmp_path, resolved, path):
    assert brief.Brief(tmp_path).quote(path, 1, 2) == []
    assert asked_host(resolved) == []


def test_a_file_on_the_place_s_own_share_is_still_resolved(resolved):
    ruling.now_of("\\\\host.example\\s\\repo", "\\\\HOST.example\\s\\repo\\a")
    brief.Brief(Path("//host.example/s/repo")).quote(
        "//HOST.example/s/repo/a", 1, 2)
    assert len([p for p in resolved if "HOST.example" in p]) == 2


def test_a_read_first_entry_on_a_share_is_counted_and_never_resolved(
        tmp_path, resolved):
    (tmp_path / "a.md").write_text("x\n", encoding="utf-8")
    held = types.SimpleNamespace(read_first=lambda role: ["a.md"] + SHARES)
    run = types.SimpleNamespace(
        project=types.SimpleNamespace(text="x", read=lambda: held),
        role_for=lambda step: "worker", workdir=str(tmp_path))
    line, there = Run.read_first(run, "worker.md")
    assert there == ["a.md"]
    assert line.endswith("a.md; 4 entries outside the place left out")
    assert asked_host(resolved) == []


def a_held(tmp_path, monkeypatch, place):
    monkeypatch.setattr(door.state, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(door, "holds", lambda: {
        Path(place): ("f-1", taskstate.WORKING)})


@pytest.mark.parametrize("path", SHARES)
def test_the_guard_never_resolves_a_share_no_held_place_is_on(
        tmp_path, monkeypatch, resolved, path):
    place = tmp_path.resolve() / "place"
    place.mkdir()
    a_held(tmp_path, monkeypatch, place)
    call = {"class": "other", "tool": "Edit", "cwd": str(tmp_path),
            "paths": [path]}
    assert guard.judged(call, "Read") == ""
    assert asked_host(resolved) == []
    call["paths"] = [path, str(place / "a.md")]
    assert "Edit may change files under it" in guard.judged(call, "Read")


@pytest.mark.skipif(os.name != "nt", reason="a share is a windows path")
def test_the_guard_still_holds_a_place_that_is_on_the_share(
        tmp_path, monkeypatch, resolved):
    a_held(tmp_path, monkeypatch, "\\\\host.example\\s\\repo")
    call = {"class": "other", "tool": "Edit", "cwd": str(tmp_path),
            "paths": ["\\\\host.example\\s\\repo\\a.md"]}
    assert "Edit may change files under it" in guard.judged(call, "Read")
