"""the copies the retro's journal keeps of the files its tools write are there
to put them back. once the fence ran over them, the copy of a file that may
hold a secret goes, but for one the fence could not put back."""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import retrofence
from agentweft.runner import door, retro, state
from test_record_secrets import LOGIN, holders
from test_retro_fence_shapes import by_tools, gates, place

NL = chr(10)


@pytest.fixture
def cut(tmp_path, monkeypatch):
    """-> (the place, the run folder, the journal) of a retro cut off after
    its tools wrote over a file with a login and one without."""
    where = place(tmp_path, {"db.py": LOGIN, "app.py": "x = 1" + NL})
    run, opened = by_tools(where, {"db.py": "DSN = ''" + NL,
                                   "app.py": "x = 2" + NL})
    monkeypatch.setattr(state, "RUNS", run.parent)
    monkeypatch.setattr(door, "up", lambda leg: False)
    return where, run, opened


def test_a_cut_off_retro_is_put_back_and_its_copy_of_a_login_goes(cut):
    where, run, opened = cut
    assert holders(run)
    said = retro.cut_off(where)
    assert (where / "db.py").read_text(encoding="utf-8") == LOGIN
    assert [line for line in said if "db.py" in line]
    assert holders(run) == []
    # the copy of the other file stays, and the closed journal still reads
    assert len(list((opened / retrofence.PRE).iterdir())) == 1
    assert not retrofence.interrupted(opened)
    assert retro.cut_off(where) == []


def test_the_copy_of_a_file_the_fence_left_changed_stays(cut):
    where, run, opened = cut
    out = retrofence.undo(opened, folder=run, head_moved=True)
    assert gates(out)["db.py"][1] == retrofence.LEFT
    retrofence.close_journal(opened, out)
    assert holders(run)
    assert not retrofence.interrupted(opened)


def test_an_open_journal_with_a_copy_gone_cannot_be_read(cut):
    where, _, opened = cut
    for blob in (opened / retrofence.PRE).iterdir():
        blob.unlink()
    assert retrofence.interrupted(opened)
    [line] = retro.cut_off(where)
    assert retro.CUT_OFF_UNREAD in line


def test_a_journal_that_cannot_be_read_is_closed_all_the_same(cut):
    where, _, opened = cut
    log = opened / retrofence.JOURNAL_FILE
    log.write_text(log.read_text(encoding="utf-8") + "{}" + NL,
                   encoding="utf-8")
    retrofence.close_journal(opened, retrofence.Fenced())
    assert '"closed": true' in log.read_text(encoding="utf-8")
