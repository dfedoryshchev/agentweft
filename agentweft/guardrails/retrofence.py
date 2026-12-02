"""what the retro changed in the tree, read off its bytes and held to a fence.

the cli can take a tool away but cannot hold an edit to a path, so the
runner keeps the bytes of every file of the place before the retro's go
(`keep`) and, after it, reads every path whose bytes moved, that is new or
that is gone (`hold`). each is put in one class:

- a doc (`retroedits.is_doc`, not a spec, a test, the runner's, a file that
  ships inside a package, nor a place `retroedits.place_refusal` refuses):
  kept. a doc under `rules/` is a process note, kept and listed first.
- an instruction file (`briefing.watched`: CLAUDE.md, AGENTS.md, `.claude/`):
  put back; what the retro wrote is kept as proposed, never applied.
- a spec file: put back, the changed line a question for the operator.
- a test file, product code, a manifest, a packaged file, facts/, the
  runner's folder, git's own, a secret-shaped path: put back.
- a file already changed before the run: put back, since git cannot tell the
  run's part of it from the person's.
- in a place with no start commit, or outside git: every change put back,
  the person's copy being the only one.

a kept doc whose added lines hold a secret is put back, and so is a kept
file over `PER_RUN` of them, notes first then by path. a file the retro
removed is put back. a file whose bytes cannot be read back after the go
is put back. putting back writes the bytes kept before the go, or removes a
file that was not there.
"""
import difflib
import hashlib
import os
from pathlib import Path

from agentweft.guardrails import briefing, factsguard, retroedits
from agentweft.guardrails.snapshot import (SKIP_DIRS, _git, is_runners,
                                           is_spec, is_test)
from agentweft.mcp import preflight

KEPT = "kept"
RESTORED = "restored"
# a file that could not be put back stays as the retro left it, and says so
LEFT = "left"
DOC = "doc"
NOTE = "process note"
INSTRUCTION = "instruction file"
TEST = "test"
SPEC = "spec"
MANIFEST = "manifest"
PACKAGED = "packaged file"
PRODUCT = "product"
REFUSED = "refused place"
DIRTY = "dirty before the run"
NO_START = "no start commit"
# the files a run's retro may keep changed
PER_RUN = 6
WHY = {
    INSTRUCTION: "an instruction file: proposed, not applied",
    TEST: "a test file, which is not a doc or a process note",
    SPEC: "a spec file is the operator's to change",
    MANIFEST: "a dependency or build manifest",
    PRODUCT: "product code is a nice-to-do for a later run",
    DIRTY: "it was already changed before the run, and git cannot tell the"
           " run's part of it",
    NO_START: "the place has no start commit, so the person's copy is the"
              " only one",
}
GONE = "the retro removed it"
UNREAD = "its bytes could not be read back after the retro's go"
NOT_KEPT = ("the tree could not be read before the retro's go, so what it"
            " changed is not held")


def _sha(data):
    return None if data is None else hashlib.sha256(data).hexdigest()


def _read(path):
    try:
        return Path(path).read_bytes()
    except OSError:
        return None


class Before(object):
    """the place as the retro found it: the bytes of every file, by path from
    the place; whether git knows the place and its start commit; the paths
    already changed before the run; the runner's own folder, left out."""

    def __init__(self, place, own=None, start=None):
        self.place = Path(place).resolve()
        self.own = None
        if own is not None:
            try:
                self.own = Path(own).resolve().relative_to(self.place) \
                    .as_posix()
            except ValueError:
                self.own = None
        self.git = _git(self.place, "rev-parse", "--show-toplevel") \
            is not None
        self.start = getattr(start, "start", None) if start is not None \
            else None
        self.loose = set()
        root = getattr(start, "root", None)
        for rel in (getattr(start, "loose", None) or {}):
            try:
                self.loose.add((Path(root) / rel).resolve().relative_to(
                    self.place).as_posix())
            except (TypeError, ValueError):
                continue
        self.bytes = dict((rel, _read(self.place / rel))
                          for rel in self.files())

    def mine(self, rel):
        parts = rel.split("/")
        if ".git" in parts:
            return True
        return bool(self.own) and (rel == self.own
                                   or rel.startswith(self.own + "/"))

    def files(self):
        """-> every file under the place, tracked or not, ignored ones left
        out; outside git every file but those in a folder whose name starts
        with a dot or is one of SKIP_DIRS."""
        if self.git:
            out = _git(self.place, "ls-files", "-z", "--cached", "--others",
                       "--exclude-standard", "--", ".") or ""
            found = [f for f in out.split("\0") if f]
        else:
            found = []
            for top, dirs, names in os.walk(str(self.place)):
                dirs[:] = [d for d in dirs
                           if not d.startswith(".") and d not in SKIP_DIRS]
                found.extend(Path(top, n).relative_to(self.place).as_posix()
                             for n in names)
        return sorted(set(f for f in found
                          if not self.mine(f) and "__pycache__" not in f
                          and not f.endswith(".pyc")))

    def moved(self):
        """-> (path, bytes before, bytes now, readable now) for every path
        whose bytes are not what they were, sorted."""
        now = self.files()
        out = []
        for rel in sorted(set(now) | set(self.bytes)):
            was = self.bytes.get(rel)
            path = self.place / rel
            has = _read(path)
            readable = has is not None or not path.exists()
            if has == was and readable:
                continue
            if rel not in self.bytes and has is None and readable:
                continue
            out.append((rel, was, has, readable))
        return out


def keep(place, own=None, start=None):
    """-> the Before of `place` now, None when it cannot be read."""
    try:
        return Before(place, own=own, start=start)
    except (OSError, ValueError):
        return None


def class_of(before, rel):
    """-> (the class of a changed path, why it is put back or "")."""
    if not before.git or not before.start:
        return NO_START, WHY[NO_START]
    if rel in before.loose:
        return DIRTY, WHY[DIRTY]
    why = retroedits.place_refusal(before.place, rel, None)
    if why:
        return REFUSED, why
    if briefing.watched(rel):
        return INSTRUCTION, WHY[INSTRUCTION]
    if is_runners(rel):
        return REFUSED, rel + " is the runner's own"
    if is_test(rel):
        return TEST, WHY[TEST]
    if is_spec(rel):
        return SPEC, WHY[SPEC]
    if retroedits.is_doc(rel):
        folder = retroedits.packaged(before.place, rel)
        if folder:
            return PACKAGED, "it ships with the code in " + folder
        return (NOTE if rel.split("/")[0] == "rules" else DOC), ""
    if preflight.manifest(rel):
        return MANIFEST, WHY[MANIFEST]
    return PRODUCT, WHY[PRODUCT]


def text_of(data):
    if data is None:
        return []
    return data.decode("utf-8", "replace").replace("\r\n", "\n").split("\n")


def counts(was, has):
    """-> (lines added, lines taken out) from `was` to `has`."""
    added = removed = 0
    for line in difflib.unified_diff(text_of(was), text_of(has), lineterm="",
                                     n=0):
        if line.startswith(("+++", "---")):
            continue
        if line.startswith("+"):
            added += 1
        elif line.startswith("-"):
            removed += 1
    return added, removed


def added_lines(was, has):
    return [l[1:] for l in difflib.unified_diff(text_of(was), text_of(has),
                                                lineterm="", n=0)
            if l.startswith("+") and not l.startswith("+++")]


def first_change(was, has):
    """-> (line number, the line before, the line after) of the first line a
    change moved, None for none."""
    then, now = text_of(was), text_of(has)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
            None, then, now, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        return (i1 + 1, then[i1] if i1 < i2 else "",
                now[j1] if j1 < j2 else "")
    return None


class Fenced(object):
    """what came of the retro's changes: an entry per changed path, the
    bytes before and after each, what an instruction file was given, and
    the spec lines put to the operator."""

    def __init__(self):
        self.entries = []
        self.was = {}
        self.has = {}
        self.proposed = {}
        self.stale = []
        self.note = ""

    def kept(self):
        return [e for e in self.entries if e["gate"] == KEPT]

    def record(self):
        """-> the `edits` field of the retro's steps.jsonl line."""
        out = []
        for e in self.entries:
            line = dict((k, e[k]) for k in ("path", "class", "added",
                                            "removed", "gate"))
            if e["why"]:
                line["why"] = e["why"]
            out.append(line)
        return out

    def lines(self):
        """-> a line per changed path, process notes first: kept, or put back
        with why."""
        order = sorted(self.entries, key=lambda e: (e["class"] != NOTE,
                                                    e["gate"] != KEPT,
                                                    e["path"]))
        out = ["- " + self.note] if self.note else []
        for e in order:
            size = " (+" + str(e["added"]) + " -" + str(e["removed"]) + ")"
            if e["gate"] == KEPT:
                out.append("- kept " + e["path"] + size + ", a " + e["class"])
            elif e["gate"] == LEFT:
                out.append("- left " + e["path"] + size + ": " + e["why"])
            else:
                out.append("- put back " + e["path"] + size + ": "
                           + e["why"])
        return out


def put_back(before, rel, was):
    """write the bytes `rel` had before the go, or remove it when it had
    none. -> "" or why it could not be done."""
    path = before.place / rel
    try:
        if was is None:
            if path.is_file() or path.is_symlink():
                path.unlink()
            folder = path.parent
            while folder != before.place and not any(folder.iterdir()) \
                    and not any(k.startswith(folder.relative_to(
                        before.place).as_posix() + "/")
                        for k in before.bytes):
                folder.rmdir()
                folder = folder.parent
            return ""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(was)
        return ""
    except OSError as e:
        return type(e).__name__ + ": " + str(e)


def restore(fenced, before, entry, why):
    """put the path of `entry` back, said with `why`."""
    failed = put_back(before, entry["path"], fenced.was.get(entry["path"]))
    entry["why"] = why if not failed else (
        why + "; it could not be put back (" + failed + ")")
    entry["gate"] = RESTORED if not failed else LEFT


def hold(before, cap=PER_RUN, refuse=""):
    """-> Fenced for what the retro changed since `before`. `refuse` says
    why none of it may stay (the retro failed, the run did not finish): each
    change is put back with it."""
    fenced = Fenced()
    if before is None:
        fenced.note = NOT_KEPT
        return fenced
    for rel, was, has, readable in before.moved():
        kind, why = class_of(before, rel)
        added, removed = counts(was, has)
        entry = {"path": rel, "class": kind, "added": added,
                 "removed": removed, "before": _sha(was), "after": _sha(has),
                 "gate": KEPT, "why": ""}
        fenced.was[rel], fenced.has[rel] = was, has
        fenced.entries.append(entry)
        if kind == INSTRUCTION:
            fenced.proposed[rel] = has
        if kind == SPEC and was is not None and has is not None:
            moved = first_change(was, has)
            if moved is not None and moved[1].strip():
                fenced.stale.append({
                    "at": rel + ":" + str(moved[0]), "line": moved[1].strip(),
                    "proposed": moved[2].strip(), "quoted": True,
                    "by": "the retro, after the run"})
        if refuse:
            why = refuse
        elif not readable:
            why = UNREAD
        elif has is None and not why:
            why = GONE
        elif not why:
            secret = factsguard.secret_in("\n".join(added_lines(was, has)))
            if secret:
                why = "it adds what looks like a secret: " + secret
        if why:
            restore(fenced, before, entry, why)
    kept = sorted(fenced.kept(), key=lambda e: (e["class"] != NOTE,
                                                e["path"]))
    for entry in kept[cap:]:
        restore(fenced, before, entry, "over the cap of " + str(cap)
                + " files a run's retro may change")
    return fenced
