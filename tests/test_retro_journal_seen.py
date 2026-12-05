"""the retro's edit hook writes one line per call it lets through, a copy
on the first and a `seen` line after, so the fence tells two seen writes
of one file (the journal's copy is right) from a write its hook never saw
before the first seen one (the copy holds the retro's own bytes)."""
import sys

sys.path.insert(0, ".")
from agentweft.guardrails import retrofence, shellwrite, snapshot
from agentweft.providers import cli_provider, fake_provider

from test_retro_fence_shapes import (START, by_tools, gates, place, put_all)

NL = chr(10)


def again(where, run, opened, writes):
    fake_provider.write_into(where, writes, cli_provider.retro_hook(
        where, run / shellwrite.FILE, journal=opened))


def test_two_seen_writes_after_another_writer_put_back_the_other_writer_s_bytes(
        tmp_path):
    where = place(tmp_path)
    before = retrofence.keep(where, own=where / "runs",
                             start=snapshot.take(where))
    put_all(where, {"app.py": "x = 54" + NL})
    run, opened = by_tools(where, {"app.py": "x = 2" + NL})
    again(where, run, opened, {"app.py": "x = 3" + NL})
    out = retrofence.hold(before, folder=run, journal=opened,
                          called=["app.py", "app.py"], denied=[])
    assert gates(out)["app.py"] == ("product", "restored")
    assert (where / "app.py").read_text(encoding="utf-8") == "x = 54" + NL


def test_the_journal_counts_each_call_its_hook_let_through(tmp_path):
    where = place(tmp_path)
    run, opened = by_tools(where, {"app.py": "x = 2" + NL})
    again(where, run, opened, {"app.py": "x = 3" + NL})
    again(where, run, opened, {"app.py": "x = 4" + NL})
    _, pre, closed = retrofence.journal_of(opened)
    assert pre["app.py"].calls == 3
    assert pre["app.py"].data == START["app.py"].encode("utf-8")
    assert not closed


def test_an_unseen_write_that_created_a_file_then_a_seen_one_removes_it(
        tmp_path):
    where = place(tmp_path)
    before = retrofence.keep(where, own=where / "runs",
                             start=snapshot.take(where))
    put_all(where, {"docs/new.py": "x = 2" + NL})
    run, opened = by_tools(where, {"docs/new.py": "x = 3" + NL})
    out = retrofence.hold(before, folder=run, journal=opened,
                          called=["docs/new.py", "docs/new.py"], denied=[])
    assert gates(out)["docs/new.py"][1] == "restored"
    assert not (where / "docs" / "new.py").exists()
