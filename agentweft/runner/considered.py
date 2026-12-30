"""which of the project's facts a go of a step considered, kept for a person.

a step's line in `steps.jsonl` names the facts its brief showed. a line of
`FILE` says the rest: the files the go was handed and what named each, and
every fact those files reached, in the order the brief took them, with how
near it holds and what became of it. it is a record only: no step is handed
it, no gate and no later run reads it, and it holds ids, paths, numbers and
the words below, never what a fact says.
"""
import json
import re

from agentweft.guardrails import redact
from agentweft.orchestrate import facts

from . import brief

FILE = "facts-considered.jsonl"
# the files, and the docs, of one line, and its facts: the rest are counted
FILES = 64
FACTS = 200
# what named a file a step is handed: the task's text, a spec file there is,
# an earlier step, a fanned task's own FILES
TASK, SPEC, STEPS, OWN = "task", "spec", "steps", "own"
# what became of a fact: shown in the brief, cut at its size cap, or a
# project-wide one past the ones a brief shows
HANDED, CUT, PROJECT = "handed", "cut", "project"
# beside it, where it holds
CHANGED, STALE, BY_NAME = "changed", "stale", "by-name"
WRITTEN = re.compile(r"[0-9]{4}(?:-[0-9]{2}){2}(?: [0-9]{2}:[0-9]{2})?")


class Seen(object):
    """what a go's lookup went through, noted as it was made, so the place is
    not listed again for the record. `unread` until the facts were looked
    up."""

    __slots__ = ("files", "docs_cut", "unread")

    def __init__(self):
        self.files = []
        self.docs_cut = []
        self.unread = True


def near(fact, rels):
    """-> the nearest `facts.rank` of `fact` over the paths `rels`, None when
    none reaches it, as for a ticket handed by name."""
    best = None
    for scope in fact.scopes:
        for rel in rels:
            rank = facts.rank(scope, rel)
            if rank is not None and (best is None or rank < best):
                best = rank
                if best == 0:
                    return 0
    return best


def marks(fact):
    if fact.get(brief.CHANGED):
        return [CHANGED]
    return ([STALE] if fact.status == facts.STALE else []) \
        + ([BY_NAME] if fact.get(brief.BY_NAME) else [])


def shown_size(shown):
    """-> the characters of the facts a brief shows, headers and the line on
    the whole of one in, as its cap counts them (`Brief.fit`)."""
    heads = set(brief.head_of(fact) for fact, _ in shown)
    return sum(len(piece) + 1 for _, piece in shown) \
        + sum(len(head) + 2 for head in heads) \
        + (len(brief.WHOLE_SAID) + 1 if any(
            brief.form_of(*one) != "whole" for one in shown) else 0)


def of(run, seen, handed, fitted, briefed, continued, sent):
    """-> what a go considered, for its line; None in a place that had no
    facts as the run began; the fault, said, when it could not be told: a
    record ends no run."""
    try:
        store = getattr(run, "indexed", 0)
        if not store:
            return None
        shown, left, project = fitted
        # by the entry, not its id: two can share one
        became = dict((id(f), HANDED) for f, _ in shown)
        became.update((id(f), CUT) for f in left)
        became.update((id(f), PROJECT) for f in project)
        forms = dict((id(f), brief.form_of(f, piece)) for f, piece in shown)
        root = run.workdir
        rels = [facts.relative(root, path) for path, _ in seen.files]
        out = {"store": store, "brief": bool(briefed), "sent": not continued,
               "prompt": len(sent), "chars": shown_size(shown),
               "files": [[path, by] for path, by in seen.files[:FILES]],
               "files_more": max(0, len(seen.files) - FILES),
               "facts": [[f.id, near(f, rels), became[id(f)]] + marks(f)
                         + [form for form in [forms.get(id(f))] if form]
                         for f in handed[:FACTS]],
               "facts_more": max(0, len(handed) - FACTS),
               "docs_cut": seen.docs_cut[:FILES],
               "docs_more": max(0, len(seen.docs_cut) - FILES)}
        if briefed and seen.unread:
            out["unread"] = True
        return out
    except Exception as e:
        return type(e).__name__ + ": " + str(e)


def told_of(root, fact):
    """-> what the run's index of the facts keeps of `fact` beside what the
    on-read hook hands. its `seen` and `written` lines are a person's to edit
    too, so the counts and the day are read out of them."""
    from agentweft.guardrails import factsguard

    at = facts.anchor_of(fact)
    wrote = WRITTEN.match(fact.get("written"))
    return {"kind": fact.kind, "label": fact.label,
            "anchor": str(at) if at is not None else "",
            "file": facts.relative(root, fact.file) if fact.file else "",
            "seen": factsguard.seen_of(fact),
            "written": wrote.group() if wrote else "",
            "stale": fact.get("stale")}


def text(seq, step, task, sessions, found):
    """-> the line of one go."""
    line = {"seq": seq, "step": step, "task": task,
            "sessions": sorted(sessions)}
    line.update(found)
    return json.dumps(redact.redacted(line), ensure_ascii=False) + "\n"
