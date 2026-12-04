"""`python -m agentweft.runner.reaper <leg> <runs folder>`: end a leg's
tree once the leg is gone, whatever ended it.

on Windows the kernel does this (the leg's job ends with its last handle);
elsewhere a leg killed alone would leave its calls running. so a leg that
owns a session or a ledger starts this in a session of its own, reading a
pipe whose only writing end the leg holds: when the leg ends, for any
reason, the read sees the end of the pipe, and the leg's tree is ended by
its registration. it keeps no state and opens no port, and it lives
exactly as long as its leg.
"""
import os
import sys
from pathlib import Path


def main(argv):
    if len(argv) != 2:
        sys.stderr.write("usage: python -m agentweft.runner.reaper <leg>"
                         " <runs folder>\n")
        return 2
    leg, runs = argv
    from agentweft.runner import state, tree

    state.RUNS = Path(runs)
    try:
        while os.read(0, 4096):
            pass
    except OSError:
        pass
    tree.kill(leg)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
