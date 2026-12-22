"""the records a run leaves for a person or another process are swapped in
whole, so a reader never sees half of one: a second name for the file as it
was still holds the old text after the write."""
import json
import os
import sys
from pathlib import Path

import pytest

from agentweft.runner import door, engine, once, retro, state, summary
from test_budget_pause import a_flow

NL = chr(10)
HANDOFF = ["# f f-1: stopped", "", "text", ""]


CASES = {
    "the handoff": (summary.FILE, lambda folder: summary.write(
        folder, ["# f f-1: completed"])),
    "its title": (summary.FILE, lambda folder: door.retitled(
        folder, "cancelled")),
    "its head": (summary.FILE, lambda folder: door.on_head(folder, "said")),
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
