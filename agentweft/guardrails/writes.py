"""a step that says what it writes is held to it.

`writes:` on a step names what it may change, of the three things the start
snapshot hashes (`snapshot.py`): the tests, the spec files and the product
code (every other file, the test runner's own left out of all three).

- `tests`: test files only.
- `product`: product code and tests. the spec files too when the flow's
  `spec_files: additions` lets a step add to them, which that check holds,
  or when a ruling in decisions.md quotes every spec line that moved.
- `spec`: the spec files only, created or changed.
- `none`: nothing.

the three are hashed before the step's first go and again after each go, so
it is read by content and never by time, and a step that commits its edit is
read the same as one that leaves it in the work tree. a step that changed
what it may not fails like a gate, with the files named.
"""
import os
from pathlib import Path

from agentweft.guardrails.snapshot import changed

NAME = "writes"
# in the order `Snapshot.hashes()` hands them back
KINDS = ("tests", "spec files", "product code")
MAY = {"tests": ("tests",),
       "product": ("tests", "product code"),
       "spec": ("spec files",),
       "none": ()}
SAYS = {"tests": "tests only", "product": "product code",
        "spec": "the spec only", "none": "nothing"}


def declared(fm):
    """whether any step of the flow says what it writes."""
    return any(s.get("writes") in MAY for s in fm.steps)


def may(writes, spec_ok=False):
    """-> what a `writes:` value may change, of KINDS. `spec_ok` is a
    product step let into the spec files by the flow or a ruling."""
    out = MAY[writes]
    if writes == "product" and spec_ok:
        out = out + ("spec files",)
    return out


def held(step, writes, before, now, place, spec_ok=False):
    """-> why `step` fails for what changed between `before` and `now`,
    each `Snapshot.hashes()`, or "" when it kept to what it said. `place`
    turns a path from the top of the repo into one from the place
    (`Snapshot.from_place`). a file every run of the project's tests writes
    again is no change of the step's (`by_the_tests`)."""
    allowed = may(writes, spec_ok)
    out = []
    found = [(kind, changed(was, has)) for kind, was, has in zip(
        KINDS, before, now) if kind not in allowed]
    ours = by_the_tests(getattr(place, "__self__", None),
                        [rel for _, moved in found for rel in moved])
    for kind, moved in found:
        moved = [rel for rel in moved if rel not in ours]
        if moved:
            out.append(kind + ": " + ", ".join(place(rel) for rel in moved))
    if not out:
        return ""
    return (step + " writes " + SAYS[writes] + " and changed "
            + "; ".join(out) + ". put each back as the run found it")


WRITTEN = {}


def by_the_tests(start, rels):
    """-> those of `rels`, paths from the top of the repo, that a run of the
    project's suite writes as they are now, in a checkout of the start commit
    with what the run changed: a report or a snapshot the tests leave behind,
    which changes when a gate runs them, whatever the step did. one that comes
    out another way each time (a date in it) counts too. python code is never
    one. the suite runs once or twice for the same files, and only when a step
    would fail for them."""
    from agentweft.guardrails import starttests, worktree

    now = {rel: (Path(start.root) / rel).read_bytes() for rel in rels
           if not rel.endswith(".py") and (Path(start.root) / rel).is_file()
           } if getattr(start, "start", None) else {}
    if not now:
        return set()
    key = (str(start.root), start.start, tuple(sorted(now.items())))
    if key in WRITTEN:
        return WRITTEN[key]
    found = []
    try:
        with worktree.temporary(start.root, start.start) as tree:
            starttests.lay_out_now(start, tree)
            for rel, data in start.test_changes():
                (tree / rel).parent.mkdir(parents=True, exist_ok=True)
                (tree / rel).write_bytes(data)
            for _ in range(2):
                found.append(_written(start, tree, now))
                if all(found[0].get(rel) in (None, now[rel]) for rel in now):
                    break
    except (OSError, ValueError):
        pass
    first, again = (found + [{}, {}])[:2]
    WRITTEN[key] = set(rel for rel in first if first[rel] == now[rel]
                       or rel in again and again[rel] != first[rel])
    return WRITTEN[key]


def _written(start, tree, rels):
    """-> {path: its bytes} for each of `rels` that one run of the suite in
    the checkout `tree` writes, each put back as the run found it first."""
    from agentweft.guardrails import starttests

    for rel in rels:
        was = start.before(rel)
        if was is None:
            (tree / rel).unlink(missing_ok=True)
        else:
            (tree / rel).write_bytes(was)
            # a file written again with the bytes it had counts too
            os.utime(tree / rel, (1, 1))
    starttests.pytest_ran(starttests.PYTEST, [], [], start.place_in(tree),
                          starttests.TIMEOUT)
    return {rel: (tree / rel).read_bytes() for rel in rels
            if (tree / rel).is_file() and (tree / rel).stat().st_mtime != 1}


def unseen(step, writes):
    """-> why a step fails when there is no start snapshot to read it by."""
    return (step + " writes " + SAYS[writes] + ", and with no start snapshot"
            " nothing shows it kept to that")


def as_prompt(globs):
    """-> what a `writes: spec` step is told: the spec files, one glob a
    line. the cli can take a tool away but not hold an edit to a path, so
    the path is asked here and checked after the step."""
    return ("\n\nyou write the spec and nothing else. the spec files, from"
            " the top of the place:\n"
            + "".join("- " + g + "\n" for g in globs)
            + "you may create or change these only. changing any other file"
            " fails this step.\n")
