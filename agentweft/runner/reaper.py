"""`python -m agentweft.runner.reaper <leg> <runs folder> <owned>`: end a
leg's tree once the leg is gone, whatever ended it.

on Windows the kernel does this (the leg's job ends with its last handle);
elsewhere a leg killed alone would leave its calls running. so a leg that
owns a session or a ledger starts this in a session of its own, reading a
pipe whose only writing end the leg holds: when the leg ends, for any
reason, the read sees the end of the pipe, and the leg's tree is ended by
what the leg said it owned when it started this (<owned>, its registration
as json), never by the registration on disk: once the leg is gone a later
leg of the same id may hold it. that the tree is empty then goes on the
registration of its own leg (`emptied`). it keeps no state and opens no
port, and it lives exactly as long as its leg.
"""
import json
import os
import shutil
import sys
from pathlib import Path


def main(argv):
    if len(argv) != 3:
        sys.stderr.write("usage: python -m agentweft.runner.reaper <leg>"
                         " <runs folder> <owned>\n")
        return 2
    leg, runs, owned = argv
    from agentweft.runner import state, tree

    state.RUNS = Path(runs)
    try:
        said = json.loads(owned)
    except ValueError:
        said = None
    try:
        while os.read(0, 4096):
            pass
    except OSError:
        pass
    if not isinstance(said, dict) or not isinstance(said.get("pid"), int) \
            or said.get("kind") not in (tree.SESSION, tree.LEDGER):
        return 0
    if tree.kill(leg, said=said) is True:
        if said["kind"] == tree.LEDGER:
            try:
                tree.groups_path(leg, said).unlink()
            except OSError:
                pass
        shutil.rmtree(str(tree.scratch_path(leg)), ignore_errors=True)
        emptied(tree, leg, said)
    return 0


def emptied(tree, leg, said):
    """say on the killed leg's registration that its tree is empty: a later
    cancel or resume then reads none of it by its number, which another
    session may have by then. one a later leg of the id wrote is left."""
    now = tree.registered(leg)
    if now is None or (now["pid"], now.get("born")) != (said["pid"],
                                                        said.get("born")):
        return
    try:
        tree.written_whole(tree.registration(leg), json.dumps(
            dict(now, emptied=True)).encode("utf-8"))
    except OSError:
        pass


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
