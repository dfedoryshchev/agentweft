"""what a run found beside the request and left as it is.

a run changes what the request needs and nothing else, so a defect a step
finds off the request's own path (`ownpath`) is never routed, asked or fixed:
it is said on the head, once, with its line and the spec line it breaks. here
two steps' words on one defect are joined by the line they were placed on,
none of them lost, and each is read for
whether it lies on the request's own user flow: in a file the request names
or the change touches, or one a changed file calls. that is a program's
reading of names in files, and the head says so. a product file the run
changed that neither the request nor the plan names is said with the step's
own reason for it. all of it is said only: nothing here stops a run.
"""
import re
from pathlib import Path

from agentweft.flow.spec import step_id
from agentweft.guardrails.snapshot import is_runners, is_test

BEYOND = ("changed beyond what the request and the plan name (it stops"
          " nothing):")
NO_REASON = "no step gives a reason for it"
SAME = "same user flow, as a program reads it: "
ELSEWHERE = "elsewhere: no file of the change names it"
UNPLACED = "whether it is on the same user flow is not read: no code line cited"


CITED = re.compile(r"(?<![\w./-])([\w./-]+\.\w+):(\d+)")
OWN = "found late on the request's own path, and sent back to be put right:"


def flat(text):
    return " ".join((text or "").lower().split()).rstrip(".")


WORD = re.compile(r"[a-z][a-z0-9_]{3,}")
CITE = re.compile(r"[^\s,;()]+:\d+(?:-\d+)?")
FILLER = frozenset("against with that this when from which where into through"
                   " does have there their".split())


def words(text):
    return set(WORD.findall(CITE.sub(" ", flat(text)))) - FILLER


def alike(one, other):
    """whether two sentences read as one defect: the same words, or two of
    them and half of the shorter one's, its cites left out."""
    a, b = words(one), words(other)
    both = len(a & b)
    return flat(one) == flat(other) or (
        both > 1 and both * 2 >= min(len(a), len(b)))


def ruled_on(beside, passes):
    """-> `beside`, [(defect, roles)], each one left not fixed carrying how
    the lead ruled on it (`asking.rule_found`, by its id, the newest word):
    `ruled` and `why`, and for one sent back `sent`, the shared lines it
    cites. one a later step names again after it was sent back is not taken
    as put right."""
    from .asking import SENT

    by = {}
    for n, p in enumerate(passes):
        for r in (p.get("facts") or {}).get("found_ruled") or ():
            if isinstance(r, dict) and isinstance(r.get("id"), str):
                by[r["id"]] = (n, r)
    out = []
    for f, roles in beside:
        had = [by[i] for i in f.get("ids") or () if i in by]
        if had and not f["fixed"]:
            n, r = max(had, key=lambda x: x[0])
            f = dict(f, ruled=r.get("how"), why=str(r.get("why") or ""))
            if r.get("how") == SENT and f.get("last", n) <= n:
                f["sent"] = [s for s in r.get("shared") or ()
                             if isinstance(s, str)]
        out.append((f, roles))
    return out


STILL = "it was sent back to be put right, and a later step still names it"
NO_STEP = ("the lead calls for a fix, and no step of this run is held to a red"
           " test, so none was sent out for it")
LEFT = "the lead leaves it to the operator: "
NOT_RULED = "; nobody ruled on it"


def on_path(found, roles, read=None):
    """-> `found`, a defect the run leaves, with `own`, why it lies on the
    request's own path ("" for one beside it), and `ruling`, what else is to
    be said of that. the lead's word stands; with none, `read` gives
    `ownpath.reading` of it on the tree the run leaves, and with no reader
    the finder's own mark is all there is."""
    from . import asking, ownpath

    how, own, said = found.get("ruled"), "", ""
    if how == asking.SENT:
        own = STILL
    elif how == asking.NOWHERE:
        own = NO_STEP
    elif how == asking.LEFT_TO:
        said = LEFT + found.get("why", "")
    elif how != asking.BESIDE_IT:
        at, why = read(found, roles) if read else (
            ownpath.OWN if found.get("path") == "yes" else ownpath.FAR,
            "its finder marks it so")
        own = why if at == ownpath.OWN else ""
        said = why + NOT_RULED if at == ownpath.ASK else ""
    return dict(found, own=own, ruling=said)


def own_said(found, roles):
    """-> the head's line for a defect on the request's own path that was
    sent back: which of its lines changed after it was written, and a line
    the run had not written (`sent`, the shared ones) by itself, since every
    other path that goes through it changed with it. that a line changed is
    all the runner saw; the tests say whether it is right."""
    later = found.get("later") or []
    said = [at + " changed by " + step + " after it" for at, step in later]
    said += ["the shared line " + at + " was changed for it, so every other"
             " path through it changed too" for at, _ in later
             if at in found["sent"]]
    return "; ".join([found["defect"]] + (said or [
        "the run's own tests say how it stands now"])) \
        + " (" + ", ".join(roles) + ")"


def starts(found):
    return frozenset(s for _, s in found.get("placed") or ())


def same(one, other):
    """whether two defects are taken as one: placed on the same lines of the
    start commit, and breaking the same spec line, or, when one of them names
    none, said in words that read alike (`alike`). two spec lines, or one line
    with two faults the words tell apart, are two."""
    if not starts(one) or starts(one) != starts(other):
        return False
    a, b = (set(f.get("rules") or ()) for f in (one, other))
    return a == b if a and b else alike(one["defect"], other["defect"])


def merged(left):
    """-> [(defect, roles)] of `left`, the defects not fixed, each defect
    once (`same`): the first that names a spec line keeps its place, and
    every other wording is kept with it (`also`, [(the words, the roles)])."""
    out = []
    for f, roles in left:
        home = next((n for n, (g, _) in enumerate(out) if same(f, g)), None)
        if home is None:
            out.append((dict(f), list(roles)))
            continue
        kept, said = out[home]
        first, rest = (f, kept) if f.get("rules") and not kept.get("rules") \
            else (kept, f)
        by = roles if rest is f else said
        out[home] = (joined(first, rest, by),
                     said + [r for r in roles if r not in said])
    return out


def joined(first, rest, roles):
    """-> `first` with the words of `rest`, which `roles` said, and its ids;
    on the request's own path when one of the two is, unless the lead ruled
    one of them beside it."""
    from .asking import BESIDE_IT

    both = [first, rest]
    beside = any(f.get("ruled") == BESIDE_IT for f in both)
    said = dict((key, next((f[key] for f in both if f.get(key)), ""))
                for key in ("own", "ruling") if any(key in f for f in both))
    also = list(first.get("also") or ())
    for words_, by in [(rest["defect"], list(roles))] + list(
            rest.get("also") or ()):
        if flat(words_) not in [flat(first["defect"])] + [
                flat(a) for a, _ in also]:
            also.append((words_, by))
    return dict(first, also=also, ids=list(first.get("ids") or ()) + list(
        rest.get("ids") or ()), **(dict.fromkeys(said, "") if beside
                                   else said))


def put_right(left, fixed):
    """-> (`left` without the defects a step says it fixed, `fixed`, each
    with the words of the ones it takes): only when both name the same spec
    line on the same lines and the runner saw that line change after the
    defect was written (`later`)."""
    out, fixed = [], [(dict(f), list(r)) for f, r in fixed]
    for f, roles in left:
        n = next((n for n, (g, _) in enumerate(fixed)
                  if f.get("later") and f.get("rules") and same(f, g)
                  and g.get("rules")), None)
        if n is None:
            out.append((f, roles))
            continue
        kept, said = fixed[n]
        fixed[n] = (joined(kept, f, roles),
                    said + [r for r in roles if r not in said])
    return out, fixed


MOST_SAID = 5
IN_TICKET = "a step says it in other words too, kept in the ticket"


def first_few(lines):
    """-> the head's lines of `lines`, [(defect, its line)]: the first
    MOST_SAID in full, and one line with the numbers of the tickets that hold
    the rest. one with no ticket, or that nobody ruled on, is always said in
    full."""
    out, rest = [], []
    for n, (f, line) in enumerate(lines):
        if n < MOST_SAID or not f.get("ticket") or f.get("ruling"):
            out.append(line)
        else:
            rest.append(f["ticket"])
    if rest:
        out.append(str(len(rest)) + " more, each in its ticket: "
                   + ", ".join(rest))
    return out


def also_said(found):
    """-> each other wording joined under a defect, one after the other, ""
    for none."""
    return "; ".join("also said by " + ", ".join(by) + ": " + said
                     for said, by in found.get("also") or ())


def named(rel, text, stem=True):
    """whether `text` names the file `rel`: its file name as a word of its
    own, with any path before it, or with `stem` that name with no ending,
    as an import or a request writes it."""
    base = (rel or "").replace("\\", "/").rsplit("/", 1)[-1]
    words = [base] + ([base.split(".")[0]] if stem and len(
        base.split(".")[0]) > 2 else [])
    return any(w and re.search(r"(?<![\w-])" + re.escape(w) + r"(?![\w-])",
                               text or "") is not None for w in words)


def product(rel, start):
    from .asking import in_specs

    return not (is_test(rel) or in_specs(rel, start) or is_runners(rel)
                or rel.lower().endswith((".md", ".rst", ".txt")))


def flow_of(found, request, files, workdir):
    """-> (whether the defect lies on the request's user flow, the words that
    say so), None and why when it cites no code line."""
    at = sorted(set(s.rpartition(":")[0] for s in starts(found))) or sorted(
        set(a.rpartition(":")[0] for a, _ in found.get("unplaced") or ()))
    if not at:
        return None, UNPLACED
    for rel in at:
        if rel in files:
            return True, SAME + "the run changed " + rel
        if named(rel, request):
            return True, SAME + "the request names " + rel
    for changed in files:
        try:
            text = (Path(workdir) / changed).read_text(encoding="utf-8")
        except (OSError, ValueError):
            continue
        for rel in at:
            if named(rel, text):
                return True, SAME + changed + ", which the run changed, names "\
                    + rel
    return False, ELSEWHERE


def changed_files(changes, start):
    """-> the product files the run changed, as git shows them."""
    if not isinstance(changes, dict) or not changes.get("git"):
        return []
    out = []
    for f in changes.get("files") or ():
        rel = f[0].replace("\\", "/")
        if product(rel, start) and rel not in out:
            out.append(rel)
    return out


def run_files(start):
    """-> the product files the run changed, as paths from the place, read by
    their content, so outside git too."""
    return [f for f in start.product_changed() if product(f, start)] \
        if hasattr(start, "product_changed") else []


def lines(found, request, files, workdir):
    """-> [(the defect, its roles, the words on its flow)], the ones on the
    request's own user flow first."""
    out = []
    for f, roles in found:
        same, said = flow_of(f, request, files, workdir)
        out.append((0 if same else 1, f, roles, said))
    return [(f, roles, said) for _, f, roles, said in
            sorted(out, key=lambda x: x[0])]


def plan_of(run):
    """-> what the run planned to change, without the handoff blocks, which
    name what was found beside it too: the planner's page, or in a flow with
    none the pages of the steps before the first that writes the product."""
    from .handoff import without

    pages = getattr(run, "produced", None) or {}
    if pages.get("planner.md"):
        return without(pages["planner.md"])
    before = []
    for s in getattr(getattr(run, "fm", None), "steps", None) or ():
        if isinstance(s, dict) and s.get("writes") == "product":
            return "\n".join(without(pages.get(b) or "") for b in before)
        before.append(step_id(s))
    return ""


def beyond(request, plan, changes, blocks, start):
    """-> a line for each product file the run changed that neither the
    request nor the plan names, with the reason its step gave: the BECAUSE
    item whose `led to:` names the file, else the DID item that does.
    `blocks` is [(role, handoff block)] in order; the last step that names
    the file speaks for it. [] with no plan to read or outside git."""
    if not (plan or "").strip():
        return []
    out = []
    for rel in changed_files(changes, start):
        if not named(rel, request) and not named(rel, plan, stem=False):
            out.append(rel + ": " + reason(rel, blocks))
    return out


def reason(rel, blocks):
    for role, b in reversed(list(blocks)):
        if not isinstance(b, dict):
            continue
        for item in b.get("because") or ():
            said = str(item).split("\n")
            led = " ".join(l for l in said[1:]
                           if l.strip().lower().startswith("led to:"))
            if named(rel, led, stem=False):
                return role + " says: " + said[0].strip()
        for item in b.get("did") or ():
            if named(rel, str(item), stem=False):
                return role + " says: " + str(item).split("\n")[0].strip()
    return NO_REASON
