"""a run's own tests on the declared suites: the ones it wrote or changed, the
ones its red proof is on and each that failed in it, kept in
`runs/<id>/own-tests.json` after every step, and run again by hand from any
later session: `agentweft tests <run> --own`.
"""
import json
import sys
from pathlib import Path

from agentweft.guardrails import suitegates, suites, testlog
from agentweft.guardrails.shellwrite import other_share
from agentweft.orchestrate import project

from . import events, state
from .typed import quoted

FILE = "own-tests.json"
USAGE = "usage: agentweft tests <run-id> --own [--print]"


def keep(run):
    """write the run's own tests as they are now into its folder."""
    from .manifest import written_whole

    cmd = getattr(getattr(run, "order", None), "cmd", None)
    if getattr(run, "folder", None) is None or not suitegates.of(cmd) \
            or run.start is None or not run.start.hashed:
        return
    run.own_tests = suitegates.own_tests(cmd, run.start, run.order)
    written_whole(Path(run.folder) / FILE, json.dumps(
        run.own_tests, indent=1).encode("utf-8"))


def said(run, run_id):
    """-> the head's line on them, [] for none."""
    n = len(getattr(run, "own_tests", None) or ())
    return ["- this run's own tests (" + str(n) + " file" + (
        "" if n == 1 else "s") + "), to run again: agentweft tests " + run_id
        + " --own"] if n else []


def read(folder):
    """-> the tests kept in `folder`, None when none reads."""
    try:
        found = json.loads((Path(folder) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    good = isinstance(found, list) and all(
        isinstance(t, dict) and isinstance(t.get("suite"), str)
        and isinstance(t.get("file"), str) for t in found)
    return found if good else None


def starts(found, kept):
    """-> [(Suite, a test file or None for the whole)] for the tests `kept`,
    a suite that is only a command once."""
    by, out = {s.name: s for s in found}, []
    for t in kept:
        suite = by.get(t["suite"])
        if suite is not None:
            one = (suite, None if suite.by_exit else t["file"])
            out += [one] if one not in out else []
    return out


def command(suite, file):
    """-> the command a person types at the top of the place."""
    return ("cd " + quoted(suite.folder) + " && " if suite.folder else "") \
        + suitegates.typed(suite, file)


def cmd():
    """agentweft tests <run id> --own [--print] -> the exit code: 0 when each
    of the run's own tests is green now, 1 for any other end. they are the
    ones its newest leg kept."""
    words = sys.argv[2:]
    if "--own" not in words or not words or words[0].startswith("-") \
            or set(words[1:]) - {"--own", "--print"}:
        print(USAGE)
        return 1
    legs = events.legs_of(words[0]) or [Path(state.RUNS) / words[0]]
    folder = next((f for f in reversed(legs) if (f / FILE).is_file()),
                  legs[-1])
    kept = read(folder)
    if not kept:
        print(words[0] + " kept no tests of its own" + (
            "" if kept is not None else " that read, in " + str(folder)))
        return 1
    try:
        place = Path((folder / "workdir").read_text(encoding="utf-8").strip())
        found = suites.declared(project.kept(folder, place))
    except (OSError, ValueError) as e:
        print("could not read what " + words[0] + " ran on: " + str(e))
        return 1
    todo = starts(found, kept)
    if not todo:
        print(words[0] + " kept no project file that names their suites")
        return 1
    if "--print" in words:
        for suite, file in todo:
            print(command(suite, file))
        return 0
    if not place.is_dir():
        print("the place it ran in is gone: " + str(place))
        return 1
    red = 0
    for suite, file in todo:
        if file and (other_share(file, place)
                     or not (place / file).is_file()):
            print("gone   " + file)
            red += 1
            continue
        o = suitegates.one(suite, file, place).outcome
        red += o.state != suites.GREEN
        print(("green  " if o.state == suites.GREEN else "red    "
               if o.state != suites.BROKE else "broke  ")
              + testlog.hidden(suitegates.named_in(file or suite.name, o)),
              flush=True)
    return 1 if red else 0
