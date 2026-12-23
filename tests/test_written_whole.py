"""the records a run leaves for a person or another process are swapped in
whole, so a reader never sees half of one: a second name for the file as it
was still holds the old text after the write."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

from agentweft.runner import (door, engine, manifest, once, retro, state,
                              stopping, stops, summary)
from test_budget_pause import a_flow

NL = chr(10)
HANDOFF = ["# f f-1: stopped", "", "text", ""]


CASES = {
    "the handoff": (summary.FILE, lambda folder: summary.write(
        folder, ["# f f-1: completed"])),
    "its cancel": (summary.FILE, lambda folder: door.head_told(
        manifest.Manifest.new(folder, "f-1", "f", "f", ["a.md"], ("d", {})),
        {"by": "operator:cli"}, "a.md")),
    "a ruling after the stop": (summary.FILE, lambda folder: (
        retro.first_on_head(folder, ["later"]))),
    "why it stopped": ("why.md", lambda folder: once.stopped_why(
        folder, {"at": "a.md", "cause": "gate", "why": "red"})),
}


@pytest.mark.parametrize("name, write", CASES.values(), ids=CASES.keys())
def test_a_record_is_swapped_in_whole(tmp_path, name, write):
    path = tmp_path / name
    path.write_text(NL.join(HANDOFF), encoding="utf-8")
    before = path.read_bytes()
    os.link(path, tmp_path / "as-it-was")
    write(tmp_path)
    assert path.read_bytes() != before
    assert (tmp_path / "as-it-was").read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        ["as-it-was", name])


def test_a_leg_s_line_is_swapped_in_whole(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "RUNS", tmp_path)
    path = Path(str(door.kept("f-1")) + ".json")
    path.parent.mkdir()
    door.write_leg("f-1", {"pid": 1})
    os.link(path, tmp_path / "as-it-was")
    door.write_leg("f-1", {"pid": 2})
    assert json.loads(path.read_text(encoding="utf-8")) == {"pid": 2}
    assert json.loads((tmp_path / "as-it-was").read_text(
        encoding="utf-8")) == {"pid": 1}


def test_a_run_that_asks_writes_no_record_of_the_stop_in_place(
        tmp_path, monkeypatch):
    a_flow(tmp_path, monkeypatch, "f", [("a", [])], tail=(
        "provider:" + NL + "  provider: fake" + NL + "  replies:" + NL
        + "    a.md:" + NL + '      - "NEEDS: which colour?"' + NL))
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    real, in_place = Path.write_text, []

    def spied(self, *args, **kw):
        in_place.append(self.name)
        return real(self, *args, **kw)

    monkeypatch.setattr(Path, "write_text", spied)
    monkeypatch.setattr(sys, "argv", ["run.py", "f", "--force"])
    engine.main()
    asked = [p for p in (tmp_path / "runs").rglob("question.md")]
    assert len(asked) == 1
    assert asked[0].read_text(encoding="utf-8").strip()
    assert (asked[0].parent / summary.FILE).is_file()
    assert not {"question.md", summary.FILE, "why.md", "workdir"} & set(
        in_place)


HELD = ["a handle", "a swap refused"]


@pytest.fixture(params=HELD)
def hold(request, monkeypatch):
    """-> hold(path): another program has `path` open. Windows refuses the
    swap under a handle opened without delete sharing; the refusal is stood
    in for in the second case, which every system runs."""
    handles, names = [], []
    real = manifest.replaced

    def refused(tmp, path, *a, **k):
        if Path(path) in names:
            raise PermissionError(13, "held", str(path))
        return real(tmp, path, *a, **k)

    def held(path):
        if request.param == HELD[0]:
            handles.append(open(path, encoding="utf-8"))
        else:
            names.append(Path(path))

    monkeypatch.setattr(manifest, "replaced", refused)
    yield held
    for f in handles:
        f.close()


def test_a_reader_of_the_handoff_during_the_retro(tmp_path, monkeypatch,
                                                  hold):
    import test_record_wall as wall

    real = summary.write

    def write(folder, lines):
        path = real(folder, lines)
        hold(path)
        return path

    monkeypatch.setattr(summary, "write", write)
    called, record = wall.ran(tmp_path, monkeypatch)
    assert (record["state"], record["outcome"]) == (manifest.FINISHED,
                                                    stops.DONE)
    text = (state.RUNS / record["run"] / summary.FILE).read_text(
        encoding="utf-8")
    assert "the retro's call included" in text


def a_waiting_run(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "RUNS", tmp_path)
    m = manifest.Manifest.new(tmp_path / "f-1", "f-1", "f", "f", ["a.md"],
                              ("d", {}))
    m.data["state"] = manifest.STOPPED
    m.data["stopped"] = {"step": "a.md", "cause": stops.PARKED, "why": "w"}
    m.save()
    (m.folder / summary.FILE).write_text(NL.join(
        ["# f f-1: waiting for the operator", "", "x", ""]),
        encoding="utf-8")
    return m.folder


CLOSED = {"by": "operator:cli", "at": "x", "proof": None}


def told(folder):
    """-> (how often the head says the cancel, the journal's lines of it)."""
    text = (folder / summary.FILE).read_text(encoding="utf-8")
    path = folder.parent / "journal.md"
    lines = path.read_text(encoding="utf-8").splitlines() \
        if path.is_file() else []
    assert not text.startswith("# f f-1: cancelled") or \
        text.count("# f f-1") == 1
    return (text.count(door.NO_NEXT_LEG)
            if text.startswith("# f f-1: cancelled") else 0), len(lines)


def test_a_reader_of_the_handoff_during_a_cancel(tmp_path, monkeypatch,
                                                 hold):
    folder = a_waiting_run(tmp_path, monkeypatch)
    hold(folder / summary.FILE)
    began = time.monotonic()
    door.closed_on(folder, dict(CLOSED))
    assert time.monotonic() - began < 4
    assert told(folder) == (1, 1)
    assert "untold" not in manifest.load(folder).data["cancelled"]


def refusing(monkeypatch, *names):
    """neither a swap nor a write in place goes through for a file named one
    of `names`. -> a list to empty once they do again."""
    held = list(names)
    for name in ("replaced", "in_place"):
        real = getattr(manifest, name, None)

        def refused(a, b, *rest, _real=real, **k):
            if {Path(str(a)).name, os.path.basename(str(b)[:200])} & set(
                    held):
                raise PermissionError(13, "held")
            return _real(a, b, *rest, **k)

        monkeypatch.setattr(manifest, name, refused, raising=False)
    return held


def test_a_handoff_nothing_can_write_ends_no_run_and_is_said(
        tmp_path, monkeypatch, capsys):
    import test_record_wall as wall

    refusing(monkeypatch, summary.FILE)
    called, record = wall.ran(tmp_path, monkeypatch)
    assert (record["state"], record["outcome"]) == (manifest.FINISHED,
                                                    stops.DONE)
    said = capsys.readouterr()
    assert "Traceback" not in said.out + said.err
    assert summary.FILE + " not written: " in said.err


def test_a_file_a_program_trusts_is_never_written_in_place(tmp_path,
                                                           monkeypatch):
    for name in ("task.md", "commits.json", manifest.FILE):
        held = refusing(monkeypatch, name)
        (tmp_path / name).write_bytes(b"was")
        monkeypatch.setattr(manifest, "in_place", lambda *a: pytest.fail(
            "written in place"), raising=False)
        with pytest.raises(PermissionError):
            manifest.written_whole(tmp_path / name, b"now")
        assert (tmp_path / name).read_bytes() == b"was"
        del held[:]
        monkeypatch.undo()


def test_a_write_in_place_never_goes_through_a_second_name(tmp_path,
                                                           monkeypatch,
                                                           capsys):
    path = tmp_path / summary.FILE
    path.write_bytes(b"was")
    os.link(path, tmp_path / "elsewhere")

    def refused(*a, **k):
        raise PermissionError(13, "held")

    monkeypatch.setattr(manifest, "replaced", refused)
    assert manifest.written_whole(path, b"now") is False
    assert (tmp_path / "elsewhere").read_bytes() == b"was"
    assert "not written" in capsys.readouterr().err


TITLE = b"# f f-1: cancelled at a.md by operator:cli"


@pytest.mark.parametrize("left, kept", [
    (b"# f f-1: waiting for the operator\n\ncaf\xe9\n", b"caf\xe9\n"),
    (b"# f f-1: waiting for the operator\n\ncaf\xc3", b"caf\xc3"),
    (b"", b""), (b"# f f", b""), (b"# f f-1:", b""),
    (b"# f f-1: wai", b""), (b"\nleft\n", b"left\n"),
    (b"\xef\xbb\xbf# f f-1: waiting for the operator\r\n\r\nx\r\n", b"\nx\n"),
    (b"\n \n# f f-1: waiting for the operator\n\nx\n", b"\nx\n"),
    (b"\xef\xbb\xbf\n# f f", b""), (b"\xef\xbb\xbfleft\n", b"left\n")],
    ids=["not utf-8", "cut in a letter", "empty", "cut in its title",
         "cut before the outcome", "cut in the outcome", "no title",
         "a byte order mark", "blank lines first",
         "a mark and a blank before a cut title", "a mark and no title"])
def test_a_cancel_is_told_once_on_a_handoff_of_any_bytes(
        tmp_path, monkeypatch, left, kept):
    folder = a_waiting_run(tmp_path, monkeypatch)
    (folder / summary.FILE).write_bytes(left)
    stopping.stop_run("f-1", "operator:cli")
    assert [door.status("f-1")["status"] for _ in range(3)] == [
        "cancelled"] * 3
    now = (folder / summary.FILE).read_bytes()
    assert now.split(b"\n")[0] == TITLE and now.count(b"# f f") == 1
    assert now.count(door.NO_NEXT_LEG.encode("utf-8")) == 1
    assert now.endswith(kept)
    assert "untold" not in manifest.load(folder).data["cancelled"]


def test_a_handoff_nothing_can_write_is_said_once_and_not_tried_each_poll(
        tmp_path, monkeypatch, capsys):
    folder = a_waiting_run(tmp_path, monkeypatch)
    held = refusing(monkeypatch, summary.FILE)
    tried, real = [], manifest.replaced

    def counted(tmp, path, *a, **k):
        if Path(path).name == summary.FILE:
            tried.append(path)
        return real(tmp, path, *a, **k)

    monkeypatch.setattr(manifest, "replaced", counted)
    stopping.stop_run("f-1", "operator:cli")
    for _ in range(6):
        assert door.status("f-1")["status"] == "cancelled"
    assert capsys.readouterr().err.count(summary.FILE + " not written: ") == 1
    assert len(tried) == 2
    assert told(folder) == (0, 1)
    del held[:]
    monkeypatch.setattr(door, "RETOLD_S", 0)
    door.status("f-1")
    assert told(folder) == (1, 1)
    assert "untold" not in manifest.load(folder).data["cancelled"]


@pytest.mark.parametrize("again", ["status", "cancel"])
@pytest.mark.parametrize("cut", ["before the head", "before the journal",
                                 "the head held"])
def test_a_cancel_cut_off_after_its_record_is_told_by_the_next_verb(
        tmp_path, monkeypatch, again, cut):
    from agentweft.runner import ending

    folder = a_waiting_run(tmp_path, monkeypatch)
    stopping.stop_run("f-1", "operator:cli")
    if cut == "the head held":
        held = refusing(monkeypatch, summary.FILE)
        door.status("f-1")
        assert told(folder) == (0, 1)
        del held[:]
    else:
        def killed(*a, **k):
            raise SystemExit("killed")

        with monkeypatch.context() as m:
            if cut == "before the head":
                m.setattr(door, "uncarried", killed)
            else:
                m.setattr(ending, "journal", killed)
            with pytest.raises(SystemExit):
                door.status("f-1")
        assert manifest.load(folder).data["cancelled"]["by"] == "operator:cli"
        assert told(folder)[1] == 0
    if again == "status":
        assert door.status("f-1")["status"] == "cancelled"
    else:
        with pytest.raises(door.Ended):
            door.cancel("f-1")
    assert told(folder) == (1, 1)
    door.status("f-1")
    assert told(folder) == (1, 1)
