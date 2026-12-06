"""the line a run prints for the answer it saved names the run beside the
file, whose name is the flow, the day and a count."""
import re
import sys

sys.path.insert(0, ".")
import front1205
from test_fix_with_test_flow import PATCHER, WORKER, run_it


def test_the_windows_saved_line_named_no_run(tmp_path):
    at = front1205.load(tmp_path)
    out = (at.runs / ".legs" / (front1205.FIX_LEG + ".out")).read_text(
        encoding="utf-8")
    [line] = [l for l in out.splitlines() if l.startswith("saved ")]
    assert line.endswith(front1205.REPORT)
    assert front1205.FIX not in line


def test_the_saved_line_names_the_run(tmp_path, monkeypatch, capsys):
    run_it(tmp_path, monkeypatch, {"worker.md": WORKER,
                                   "patcher.md": PATCHER})
    [line] = [l for l in capsys.readouterr().out.splitlines()
              if l.startswith("saved ")]
    [folder] = [p.name for p in (tmp_path / "runs").iterdir() if p.is_dir()
                and re.search(r"-\d{6}$", p.name)]
    assert line.endswith(" (run " + folder + ")"), line
