"""a go that failed after it changed the place: its outcome is unknown.

a step stopped by its timeout mid-edit leaves a half-done tree, and the retry
is handed the same prompt on it with nothing said. so before each go the
place is read, and after a go that failed it is read again: when it moved,
the reply carries what moved, the step line keeps it as `outcome_unknown`,
and the console says it. the retry still goes as before: this records what
a park would have stopped (`WOULD`) until a regression reads how often it
fires.

the place is the provider's `where`, read as `manifest.tree` reads it: a
provider with none, and a place git does not know, are not read, so nothing
is recorded for them.
"""
from . import manifest, state

WOULD = ("would park: the go failed after it changed the place, so whether"
         " its work happened is unknown; going again works on the tree it"
         " left")


def before(p):
    """-> the place's `tree` before a go, None when there is no place to
    read."""
    where = getattr(p, "where", None)
    if not where:
        return None
    try:
        return manifest.tree(where, state.RUNS)
    except (OSError, ValueError):
        return None


class Cut(Exception):
    """a failed go of a step that is not gone again once it moved the place
    (`not_again`)."""


CUT = ("not gone again: it was cut off after it changed the place, and its"
       " own edits were not put back")


def not_again(step):
    """whether a failed go of `step` that moved the place is never retried:
    the retro's, whose doc and test edits a second go would build on half
    made. every other step is retried as before (observed only, `WOULD`)."""
    from . import retro

    return step == retro.STEP


def after(p, reply, was, step):
    """-> what moved in the place since `was`, [] when nothing did or it
    could not be read; what moved is put on `reply` as `unknown` and said."""
    if was is None:
        return []
    now = before(p)
    if now is None:
        return []
    moved = manifest.moved(was, now)
    if not moved:
        return []
    try:
        reply.unknown = {"changed": moved,
                         "would": CUT if not_again(step) else WOULD}
    except AttributeError:
        return moved
    print("step " + step + ": the failed go had changed " + ", ".join(moved)
          + "; " + reply.unknown["would"])
    return moved


def of(attempts):
    """-> every `unknown` the replies of a step's goes carry, in order, None
    when none does."""
    said = [getattr(r, "unknown", None) for a in attempts for r in a.replies]
    said = [u for u in said if u]
    return said or None
