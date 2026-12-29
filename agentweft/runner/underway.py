"""handoff.md while a run is still at work: where its last finished step left
it, written over after every step.

a run cut off from outside (a closed terminal, a reboot, a kill) writes no
end, so what it had done by its last finished step is on disk already: the
step, the last gates, the steps not run and the command that carries it on.
every line is true while the run works and after it was cut off. a run that
reaches its end writes its whole handoff (`summary.write`) over it, and a
reader that wants a finished run's handoff tells the two apart by `is_one`.
"""
from pathlib import Path

from agentweft.guardrails.redact import redact

from . import manifest, stops, trace

MARK = "under way when last written, after "
SAID = ("written after each step that finishes; a run that ends writes its"
        " whole handoff over this one, so if nothing works on the run now it"
        " was cut off, and what ran after this is not told here.")
# a detail is a tool's output, which can run to pages
DETAIL_MOST = 300


def is_one(lines):
    """whether `lines`, a handoff.md's, are what a step left there and not
    the handoff of a run that ended. its title may say cancelled since."""
    return SAID in lines[:12]


def cut_after(lines):
    """-> the step the title of a head under way names, "" for none."""
    return (lines[0] if lines else "").partition(MARK)[2].strip()


def finished(trail):
    """-> each step's pass the trail holds an outcome for, in the order they
    ran."""
    return [e for e in trail.opened() if e.written is not None
            and e.written.get("outcome") != trace.WARM
            and e.step != trace.RUNNER]


def gate_said(g):
    if g.get("skipped"):
        return str(g.get("gate")) + " skipped"
    if g.get("ok"):
        return str(g.get("gate")) + " passed"
    detail = stops.flat(str(g.get("detail") or ""))
    if len(detail) > DETAIL_MOST:
        detail = detail[:DETAIL_MOST].rstrip() + "..."
    return str(g.get("gate")) + " failed" + (" (" + detail + ")" if detail
                                             else "")


def lines(flow, run, passes, steps, ahead, spend, command):
    """-> the head of the run `run` of `flow` once `passes` (`finished`, at
    least one) are done. `steps` is the record's, `ahead` the step the run
    goes on to, None when only its end is left."""
    last = passes[-1]
    gated = next((e for e in reversed(passes) if e.written.get("gates")),
                 None)
    left = [s["step"] for s in steps if s.get("state") not in manifest.DONE]
    return ["# " + flow + " " + run + ": " + MARK + last.step, "",
            SAID,
            "last finished step: " + last.step + " ("
            + str(last.written.get("outcome")) + ")",
            "last gates: " + (
                "on " + gated.step + ": " + "; ".join(
                    gate_said(g) for g in gated.written["gates"])
                if gated is not None else "none ran in this leg"),
            "the step after it: " + (ahead or "none; what is left is the run's"
                                     " end, its end checks and its handoff"),
            "not run, or to run again: " + (", ".join(left) or "no step"),
            "spent: " + spend,
            "each finished step's answer is in " + trace.FOLDER + "/ beside"
            " this file, its line in " + trace.FILE + ".", "",
            "to carry on", "  " + command]


def write(folder, said):
    """-> whether the head was written: another program can hold the file."""
    folder = Path(folder)
    return manifest.written_whole(folder / manifest.HANDOFF, redact(
        "\n".join(said) + "\n").encode("utf-8"))
