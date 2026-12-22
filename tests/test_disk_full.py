"""a run on a disk that fills stops with one line that says so and an exit
code that is not 0, never with a traceback."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import engine

from test_path_safety import Full, a_flow, ran

NL = chr(10)


@pytest.mark.parametrize("when", ["at the start", "after a step"])
def test_a_run_whose_disk_fills_says_so_in_a_line_and_exits_not_0(
        tmp_path, monkeypatch, capsys, when):
    a_flow(tmp_path, monkeypatch)
    if when == "at the start":
        Full(monkeypatch)
    else:
        def call(prompt, timeout=None, cap=3, step="?", provider=None):
            Full(monkeypatch)
            return "done by " + step + NL, False
        monkeypatch.setattr(engine, "call", call)
    code = ran(monkeypatch, "ok", "--force")
    said = capsys.readouterr()
    assert code not in (0, None)
    assert "Traceback" not in said.out + said.err
    assert "the disk is full" in said.out
