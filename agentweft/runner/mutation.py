"""small breaks of the change the new tests do not catch, handed to the step
that writes the tests.

a step with `mutants: <n>` (a `writes: product` step; off when the key is
absent or 0) is followed, once its gates pass, by a mutation run over the
source lines the run changed: up to n small breaks of the change
(`bench/mutants.score`, the same seed every time), each run against the new
tests and the suite the run started with. a break no test fails on survives.
each survivor is one typed line, and tests that fail on exactly the same
breaks are one group:

    SURVIVES: <file>:<line> <the break>
    SAME KILLS: <test>, <test>

the lines go once a run to the step that wrote the tests (the step a later
reviewer's `on_missed` names, before this one), else back to this step, at
the end of its prompt, with the rule: a case for each survivor, and one test
of each group merged into the others as an update. the steps after it go
again in the flow's order, as a reviewer's WOULD PASS case does.

the run decides on the mutants' own test runs, never on words. a run that
could not break the change (nothing to mutate, no new test green with it, no
start state to read, an error) is said on the step's line as not run, never
as `SURVIVES: none`; it sends nothing.
"""
import os
import tempfile
from pathlib import Path

from agentweft.guardrails.gates.base import Result
from agentweft.guardrails.snapshot import _read

KEY = "mutants"
GATE = "mutants"
SURVIVES = "SURVIVES"
SAME = "SAME KILLS"
NOT_RUN = "did not run: "


def asked(spec):
    """-> the number of breaks a step asks for, 0 when it asks none."""
    n = (spec or {}).get(KEY) or 0
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 \
        else 0


def where(name):
    """-> a mutant's name as `<file>:<line> <the break>`."""
    from agentweft.bench import mutants

    if name == mutants.UNPATCH:
        return "the whole change taken out"
    if name.startswith("hunk "):
        return name[len("hunk "):] + " hunk taken out"
    at, _, kind = name.partition(" ")
    parts = at.rsplit(":", 2)
    if len(parts) == 3:
        return parts[0] + ":" + parts[1] + " " + kind
    return name


def survivors(got):
    """-> the mutants of `got` (`mutants.score`) that no new test green with
    the change and no test of the suite it joined fails on."""
    killed = set(got.get("suite_kills") or ())
    for found in (got.get("tests") or {}).values():
        killed.update(found)
    return [m for m in got.get("mutants") or () if m not in killed]


def lines(got):
    """-> the typed lines of one mutation run: a SURVIVES line per survivor,
    or `SURVIVES: none`, and a SAME KILLS line per group of tests that fail
    on the same breaks, when there were enough breaks to judge."""
    out = []
    for m in survivors(got):
        line = SURVIVES + ": " + where(m)
        if line not in out:
            out.append(line)
    if not out:
        out.append(SURVIVES + ": none")
    for group in got.get("duplicates") or ():
        out.append(SAME + ": " + ", ".join(group))
    return out


def why_not(got):
    """-> why a mutation run judged nothing, "" when it judged."""
    if not got.get("mutants"):
        return "no source line changed, nothing to break"
    if not got.get("tests") and got.get("red_with_fix"):
        return "no new test is green with the change"
    if not got.get("tests"):
        return "no new test to run against the breaks"
    return ""


def start_copy(start, place, folder):
    """write into `folder` the python files under `place` as the run found
    them, so `mutants.score` reads the change. -> False when the run kept no
    start state to read them from."""
    from agentweft.bench import mutants

    if start is None or not getattr(start, "hashed", False) \
            or start.root is None:
        return False
    place = Path(place).resolve()
    names = set(mutants.files(place))
    for rel in list(start.tests) + list(start.product):
        try:
            names.add(start.from_place(rel))
        except ValueError:
            continue
    for rel in sorted(names):
        if not rel.endswith(".py") or rel.startswith("../"):
            continue
        try:
            whole = (place / rel).resolve().relative_to(start.root)
        except ValueError:
            continue
        whole = whole.as_posix()
        data = start.before(whole)
        if start.unkept(whole) and not start.proves(whole):
            # left out, each line of the person's file would read as the
            # run's change, and be broken
            data = _read(start.root / whole)
        if data is None:
            continue
        target = Path(folder) / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return True


def check(run, spec, score=None):
    """-> (the gate's Result, the typed lines to hand on or None) for the
    step `spec` names, after its gates passed; (None, None) when the step
    asks for no breaks."""
    n = asked(spec)
    if not n:
        return None, None
    if score is None:
        from agentweft.bench.mutants import score
    try:
        with tempfile.TemporaryDirectory(
                prefix="agentweft-start-", ignore_cleanup_errors=True) as tmp:
            if not start_copy(getattr(run, "start", None), run.workdir, tmp):
                return not_run("the run kept no start state to break the"
                               " change against"), None
            got = score(tmp, str(run.workdir), most=n)
    except Exception as e:
        return not_run(type(e).__name__ + ": " + str(e).split(os.linesep)[0]
                       .split("\n")[0]), None
    why = why_not(got)
    if why:
        return not_run(why), None
    said = lines(got)
    kept = len(survivors(got))
    out = Result(GATE, True, str(kept) + " of " + str(len(got["mutants"]))
                 + " breaks survive the tests; " + "; ".join(said))
    handed = [l for l in said if l != SURVIVES + ": none"]
    return out, handed or None


def not_run(why):
    return Result(GATE, True, NOT_RUN + why, skipped=True,
                  issue="could not break the change: " + why)


def target(route, step):
    """-> the step the lines go to: the nearest step before `step` that a
    reviewer's `on_missed` sends cases to, else `step` itself."""
    order = route.order
    if step not in order:
        return step
    here = order.index(step)
    found = [t for t in set(route.on_missed.values())
             if t in order and order.index(t) < here]
    return max(found, key=order.index) if found else step


def told(step, said):
    """-> the end of the prompt of the step the lines go to."""
    return ("\n\nthe runner broke the code " + step + " wrote in small ways,"
            " over the lines the run changed, and ran the tests against each"
            " break. add a case for each SURVIVES line that fails on that"
            " break; for each SAME KILLS group, the tests fail on the same"
            " breaks: merge one of them into the others as an update, beside"
            " the tests the run wrote. what the runner found:\n\n"
            + "\n".join(said) + "\n")
