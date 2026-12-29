import subprocess
import sys
from pathlib import Path

# not sure this belongs in here at all. windows task scheduler already does
# this and better. leaving it while i think about it.
#
# if it stays it wants --force, otherwise the sunday-only flows never run
# from it.


def needs_task(flow):
    """-> whether the flow will not start without --task.

    a flow this cannot read is started anyway, so run.py says what is wrong
    with it in the place it always has.
    """
    from agentweft.runner import task
    from agentweft.runner.config import config
    from agentweft.runner.prompts import flow_path

    try:
        return bool(task.places(flow_path(flow), config(flow)))
    except Exception:
        return False


def main():
    root = Path("flows")
    if not root.is_dir():
        print("no flows folder in " + str(Path(".").resolve()) + ": start"
              " cron.py from the top of a clone of agentweft")
        return 1
    for flow in sorted(p.name for p in root.iterdir()
                       if p.is_dir() and not p.name.startswith("_")):
        # the run prints to the same pipe from a process of its own, past
        # what is still held here
        print("== " + flow, flush=True)
        if needs_task(flow):
            print(flow + " takes a task, so cron does not start it. run it "
                  "with --task when there is one", flush=True)
            continue
        subprocess.run([sys.executable, "run.py", flow])
    return 0


if __name__ == "__main__":
    sys.exit(main())
