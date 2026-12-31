"""what a run made of the lines of a read-only spec an answer of the
operator's opened (`Run.spec_opened`), said on its handoff's head."""
import re

from agentweft.guardrails import specfiles

from . import ruling, stops

# an `override:` to a step's own question opens nothing (`ruling.opened`), so
# the kind of question is said
OPENS = (' an answer that opens with "override:" to a spec conflict that cites'
         " it lets it change, or edit it by hand. it says: ")
PUT_BACK = ": {} changed it and it was put back." + OPENS
ASKED = ": a question of {} names it, and it was not changed." + OPENS


def named_by(run, passes, removed):
    """-> [(the step, its words, PUT_BACK or ASKED)]: each change the
    spec-files check refused, then each question of a step the operator answered. a
    question's numbers are not the start's once a line is `removed`."""
    out = [(p["step"], g.get("detail") or "", PUT_BACK) for p in passes
           for g in p.get("gates") or ()
           if g.get("gate") == specfiles.NAME and not g.get("ok")]
    legs = set(p.get("run") for p in passes)
    return out + [(d.why.split()[2], ruling.settled(d)[1], ASKED)
                  for d in run.decided() if ruling.answered(d) and not removed
                  and (ruling.settled(d) or ("",))[0] in legs]


def on_head(run, passes, stopped):
    """-> a line for each opened line the run changed and, for a run that got
    through, for each it left and each other line a step changed and was
    refused, or asked about: no answer opens those."""
    opened = run.spec_opened()
    now = dict(((rel, n), new) for rel, was, has in specfiles.changes(
        run.start) for n, _, new in specfiles.lost(was, has)) if opened else {}
    out, said = [], named_by(run, passes, None in now.values()) \
        if opened and not stopped else ()
    for rel, text in specfiles.texts_at_start(run.start) if opened else ():
        for n, line in enumerate(text.split("\n"), 1):
            d, cited = opened.get((rel, n), (None, False))
            at, line = rel + ":" + str(n), '"' + line.rstrip() + '"'
            by = d and "the operator's answer of " + d.at.strftime(stops.STAMP)
            if d and (rel, n) in now:
                new = now[(rel, n)]
                out.append(at + " changed by " + by + ": was " + line + ", now "
                           + ("removed" if new is None else '"' + new + '"'))
            elif cited and not stopped:
                out.append(at + " was not changed, though " + by + " lets it"
                           " change. it still says " + line)
            elif not d and (rel, n) not in now:
                named = re.compile(r"(?<![\w./-])" + re.escape(at)
                                   + r"(?!\d|-\d| \(added\))")
                out.extend([at + how.format(step) + line for step, words, how
                            in said if named.search(
                                words.replace("\\", "/"))][:1])
    return out
