import sys
import time

from agentweft.bench import history
from agentweft.bench.__main__ import valued
from agentweft.runner.config import config
from agentweft.runner.engine import console

from . import harness, recording


def main():
    console()
    if len(sys.argv) < 2:
        print("usage: python -m agentweft.evals <flow> [--case <name>]"
              " [--record] [--no-save] [--accept] [--scores <file>]")
        return 1
    flow = sys.argv[1]
    try:
        scores = history.place(valued(sys.argv, "--scores"))
        harness.previous(flow)
    except ValueError as e:
        print(str(e))
        return 1
    spec = config(flow)
    cases = harness.cases_for(flow)
    left = harness.cases_for(flow, left_out=True)
    if "--case" in sys.argv:
        # one asked for by its name runs, whatever it holds
        cases, left = sorted(cases + left), []
    if not cases:
        print("no cases under evals/" + flow + "/cases")
        return 1
    for path in left:
        print(path.name + " holds no case.yaml, inbox, task.md or "
              + recording.FILE + ", so it is no case and is left out")
    if "--case" in sys.argv:
        i = sys.argv.index("--case")
        name = sys.argv[i + 1] if len(sys.argv) > i + 1 else ""
        picked = [p for p in cases if p.name == name]
        if not picked:
            print("no case called " + name + " under evals/" + flow
                  + "/cases. there is: " + ", ".join(p.name for p in cases))
            return 1
        cases = picked

    record = "--record" in sys.argv
    named = "--case" in sys.argv
    problems = [p for p in (harness.unready(path, record) for path in cases)
                if p]
    if problems:
        print("nothing ran:")
        for p in problems:
            print("  " + p)
        return 1
    results = []
    unmatched = []
    unrecorded = []
    failed = []
    for path in cases:
        case = harness.load_case(path)
        mine = record and (named or case["recording"] is not None)
        if record and not mine:
            unrecorded.append(case["name"])
        started = time.time()
        ran = harness.run_flow_for(flow, case, record=mine)
        out, budget, stopped = ran
        if stopped.startswith(recording.PREFIX):
            unmatched.append(case["name"])
        scored = harness.score(spec, out, budget, stopped,
                               time.time() - started, steps=ran.steps,
                               expect=case["expect"])
        scored["replayed"] = bool(case["recording"]) and not mine
        if ran.failed:
            failed.append((case["name"], ran.failed))
        scored["key"] = harness.produced_by(flow, spec, case, ran.steps)
        results.append((case["name"], scored))
    print(harness.table(flow, results))
    for name in unrecorded:
        print(name + " has no recording, so none was made: --case " + name
              + " --record makes one")
    if unmatched:
        print("")
        print(", ".join(unmatched) + ": the recording does not match this run,"
              " so these scores are not saved. python -m agentweft.evals "
              + flow + " --record makes a new one")
        return 1
    if failed:
        print("")
        for name, at in failed:
            print(name + ": the provider failed"
                  + (" at " + ", ".join(at) if any(at) else "")
                  + (", so nothing was recorded" if record else ""))
        print("so these scores are not saved")
        return 1
    if "--no-save" not in sys.argv:
        print(history.keep(scores, lambda sha, dirty: history.from_evals(
            sha, dirty, flow, results)))
    dropped = harness.worse(flow, results)
    accept = "--accept" in sys.argv
    if dropped and not accept:
        print("")
        print(", ".join(dropped) + ": scored worse than the last run by the"
              " same model, prompts and settings, so the command fails and"
              " these scores are not saved. --accept keeps them as the new"
              " baseline")
        return 1
    if "--no-save" not in sys.argv:
        harness.save_scores(flow, results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
