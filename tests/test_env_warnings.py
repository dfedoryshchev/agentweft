"""the suite under `python -X dev -W error::ResourceWarning`: a call leaves
no file, pipe or process for the garbage collector to close or wait for."""
import sys
import threading
import time

import pytest

from agentweft.runner import stopping, tree

from conftest import started_as


def kept_procs():
    made = []
    real = started_as(lambda argv: argv)

    def start(argv, **kw):
        proc = real(argv, **kw)
        made.append(proc)
        return proc
    return made, start


def pipes(proc):
    return [p for p in (proc.stdin, proc.stdout, proc.stderr) if p is not None]


@pytest.mark.parametrize("stdin", [None, "in\n"])
def test_a_call_under_dev_mode_closes_every_pipe_it_opened(stdin):
    made, start = kept_procs()
    ran = tree.run([sys.executable, "-c", "import sys; sys.stdin.read(); "
                    "print('out'); print('err', file=sys.stderr)"], stdin=stdin, timeout=60, start=start)
    assert ran.returncode == 0 and ran.stdout == "out\n"
    assert [p.closed for p in pipes(made[0])] == [True] * len(pipes(made[0]))


@pytest.mark.parametrize("keyword", sorted({tree.GROUP_KW, False}))
def test_a_call_ended_by_a_stop_under_dev_mode_waits_for_its_process_and_closes_its_pipes(
        monkeypatch, keyword):
    monkeypatch.setattr(tree, "GROUP_KW", keyword)
    made, start = kept_procs()
    got = []

    def call():
        try:
            tree.run([sys.executable, "-c", "import time; print('up', "
                      "flush=True); time.sleep(60)"], timeout=60,
                     done=lambda said: False, start=start)
        except stopping.Asked:
            got.append("asked")

    t = threading.Thread(target=call)
    t.start()
    end = time.monotonic() + 20
    while not made and time.monotonic() < end:
        time.sleep(0.05)
    time.sleep(0.3)
    stopping.halt()
    t.join(10)
    assert got == ["asked"]
    assert made[0].returncode is not None
    assert [p.closed for p in pipes(made[0])] == [True] * len(pipes(made[0]))
