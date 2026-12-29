"""what a run found beside the request and left as it is.

a run changes what the request needs and nothing else, so a defect a step
finds on the way is never routed, asked or fixed: it is said on the head,
once, with its line and the spec line it breaks. here two steps' words on
one defect are joined by the line they were placed on, and each is read for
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
OWN ="found late on the request's own path, and sent back to be put right:"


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
        "the run's own tests say how it stands now"]))+ " (" + ", ".join(roles) + ")"


def starts(found):
    return frozenset(s for _, s in found.get("placed") or ())


def merged(left, fixed):
    """-> [(defect, roles)] of `left`, the defects not fixed, each defect
    once: two placed on the same lines of the start commit are one when
    they break the same spec line or one of them names none, and the one
    that names it keeps its words. one a step of `fixed` says it fixed, on
    those same lines, is left out only when the runner also saw its line
    changed after it was written (`later`)."""
    out = []
    for f, roles in left:
        at, rules = starts(f), set(f.get("rules") or ())
        if at and f.get("later") and any(
                starts(g) == at and _alike(rules, g) for g, _ in fixed):
            continue
        home = next((n for n, (g, _) in enumerate(out)
                     if at and starts(g) == at and _alike(rules, g)), None)
        if home is None:
            out.append((f, list(roles)))
            continue
        kept, named = out[home]
        if rules and not kept.get("rules"):
            kept = dict(f, ids=list(kept.get("ids") or ())
                        + list(f.get("ids") or ()))
        out[home] = (kept, named + [r for r in roles if r not in named])
    return out


def _alike(rules, other):
    had = set(other.get("rules") or ())
    return not rules or not had or rules == had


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
