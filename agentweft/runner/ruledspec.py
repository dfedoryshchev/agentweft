"""what a run made of the lines of a read-only spec an answer of the
operator's opened (`Run.spec_opened`), said on its handoff's head."""
import re
from collections import Counter

from agentweft.guardrails import specfiles

from . import ruling, stops

# an `override:` to a step's own question opens nothing (`ruling.opened`), so
# the kind of question is said
OPENS = (' an answer that opens with "override:" to a spec conflict that cites'
         " it lets it change, or edit it by hand. it says: ")
PUT_BACK = ": {} changed it and it was put back." + OPENS
ASKED = ": a question of {} names it, and it was not changed." + OPENS


def changed(run):
    """-> {(spec file, line number at the start): (the operator's answer in
    decisions.md that rules the line, the line put in its place, None for
    none)} for each spec line the run started with that such an answer let
    change and that did. never one the file still says, and never under the
    lead's pick or a hand-back: what changed there is the lead's word."""
    opened, out = run.spec_opened(), {}
    for rel, was, has in specfiles.changes(getattr(run, "start", None)):
        before, after = (Counter(l.rstrip() for l in text.split("\n"))
                         for text in (was, has))
        for n, line, new in specfiles.lost(was, has):
            if after[line] and (before[line] == 1 or new is None):
                continue
            d = (opened.get((rel, n)) or (run.spec_line_covered(rel, line),))[0]
            if d is not None and ruling.answered(d) and not (
                    ruling.picked(d)
                    or ruling.handed_back(ruling.answered(d))):
                out[(rel, n)] = (d, new)
    return out


# never that a line's rule is gone, or that the line in its place is the rule:
# the words may have gone into another line
BINDS = "; what binds is what the file says now"


def lets(d, what="it"):
    """-> that the answer `d` lets `what`, a line, change. never that the line
    changed on it, or by a step: a run may stop on the change and the answer
    let it stand, and the operator may edit the file by hand."""
    return "the operator's answer of " + d.at.strftime(stops.STAMP) \
        + " lets " + what + " change"


def as_ruled(run):
    """-> {(spec file, line number at the start): what is sent for the line in
    the spec as the run found it} for each line of `changed`: the line now in
    its place, and the words before."""
    was = dict(((rel, n), '"' + line.rstrip() + '"') for rel, text in
               specfiles.texts_at_start(getattr(run, "start", None))
               for n, line in enumerate(text.split("\n"), 1))
    return dict((at, ("  (the line " + was[at] + " is no line of " + at[0]
                      + " now; " if new is None else new + "\n  (in its place"
                      " before: " + was[at] + ". ") + lets(d) + BINDS + ")")
                for at, (d, new) in changed(run).items())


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
