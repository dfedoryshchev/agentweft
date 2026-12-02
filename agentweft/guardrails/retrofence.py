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
file that was not there; a path whose bytes could not be read before the go
is never removed. a fault inside the fence puts back every change it had
not yet put back.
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
NOT_GREEN = "the tests the retro left did not pass on the tree as left: "
NO_COMMAND = "the flow has no test command to run the tests the retro left"
NO_START_SHOT = ("there is no start snapshot to tell a test the run wrote"
                 " from one it started with")
UNPARSED = "its tests could not be read"
START_TEST = ("it changes a test the run started with ({}): a start test is"
              " the person's")
START_FILE = "a test file the run started with, whose tests are not read here"
PROVEN = "it changes a test the red proof stands on ({})"
WOULD = "; would allow: red on the start commit's product code and green on" \
    " the tree"
WOULD_NOT = "; would not allow: "
DEFECT = ("it adds a test while the run left a defect in place ({}): a test"
          " that passes on the tree as left holds the defect, not its fix")
UNEXPLAINED = "edited, not explained: no EDITS entry names it"
NOT_CHANGED = "the retro did not change it"
NO_EVIDENCE = "its evidence does not hold: "
UNPARSED_BLOCK = "the EDITS block did not parse: "
NO_GAP = "not said"
UNDONE = ("the run did not finish, so the tree is not the retro's to edit:"
          " a later leg rewrites what a doc or test would describe")
PATCH = "retro.patch"
SECRET = "it adds what looks like a secret: "
NOT_KEPT = ("the tree could not be read before the retro's go, so what it"
            " changed is not held")
UNKEPT = "its bytes could not be read before the retro's go, and it is gone"
NOTHING_KEPT = "nothing was kept to write back"
FAULT = "the fence failed, so nothing it read is kept: "
NOT_READ = ("the tree could not be read after the retro's go, so what it"
            " changed is not held: ")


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
        top = _git(self.place, "rev-parse", "--show-toplevel")
        self.git = top is not None
        self.root = Path(top.strip()).resolve() if top else self.place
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
        # a folder git lists as one path, or a file it may not read: no
        # bytes to tell a change by or to write back
        self.unread = set(rel for rel, data in self.bytes.items()
                          if data is None
                          and os.path.lexists(str(self.place / rel)))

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
            if rel in self.unread:
                if not os.path.lexists(str(path)):
                    out.append((rel, None, None, False))
                continue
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
        self.dropped = []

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
            for key in ("would", "because", "gap"):
                if e.get(key):
                    line[key] = e[key]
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
                out.append("- kept " + e["path"] + size + ", a " + e["class"]
                           + (": " + e["because"] + "; gap: "
                              + (e.get("gap") or NO_GAP)
                              if e.get("because") else ""))
            elif e["gate"] == LEFT:
                out.append("- left " + e["path"] + size + ": " + e["why"])
            else:
                out.append("- put back " + e["path"] + size + ": "
                           + e["why"])
        return out + list(self.dropped)


def ticket_fields(fenced, rel, because):
    """-> the `edit:` fields (now, after, because) of the nice-to-do an edit
    put back would have been: its first changed line as it was and as the
    retro left it; for lines only added, the line before them and that line
    with the first of them. no now when there is no such line."""
    out = {"because": because}
    was, has = fenced.was.get(rel), fenced.has.get(rel)
    moved = first_change(was, has) if was is not None else None
    if moved is None:
        return out
    n, old, new = moved
    if old.strip():
        out.update(now=old.strip(), after=new.strip())
        return out
    then = text_of(was)
    prev = then[n - 2].strip() if n >= 2 else ""
    if prev:
        out.update(now=prev, after=(prev + " " + new.strip()).strip())
    return out


def hunks(name, was, has):
    """-> the lines of a unified diff of one file, `git apply` can read
    forward and back, None when either side is not text."""
    try:
        then = was.decode("utf-8").splitlines(True) if was is not None \
            else []
        now = has.decode("utf-8").splitlines(True) if has is not None \
            else []
    except UnicodeDecodeError:
        return None
    out = ["diff --git a/" + name + " b/" + name + "\n"]
    if was is None:
        out.append("new file mode 100644\n")
    elif has is None:
        out.append("deleted file mode 100644\n")
    out.append(("--- /dev/null" if was is None else "--- a/" + name) + "\n")
    out.append(("+++ /dev/null" if has is None else "+++ b/" + name) + "\n")
    for line in list(difflib.unified_diff(then, now, n=3))[2:]:
        if line.endswith("\n"):
            out.append(line)
        else:
            out.append(line + "\n\\ No newline at end of file\n")
    return out


def patch_of(fenced, before):
    """-> the text of retro.patch: what an instruction file was given, each
    line marked `# ` so no patch reader takes it, then the kept edits as one
    diff from the bytes before the retro's go to the bytes it left, paths
    from the top of the repo; "" when there is neither."""
    out = []
    for rel in sorted(fenced.proposed):
        out.append("# proposed, not applied: " + rel + "\n")
        lines = hunks(rel, fenced.was.get(rel), fenced.proposed[rel]) or [
            "(not text)\n"]
        out.extend("# " + l.rstrip("\n") + "\n" for l in lines[1:])
    left = []
    for entry in fenced.kept():
        rel = entry["path"]
        try:
            name = (before.place / rel).relative_to(before.root).as_posix()
        except ValueError:
            name = rel
        lines = hunks(name, fenced.was.get(rel), fenced.has.get(rel))
        if lines is None:
            left.append("# not in the patch, not text: " + rel + "\n")
            continue
        out.extend(lines)
    return "".join(left + out)


def entries_of(fenced):
    """-> what retro-edits.json holds: one entry per changed path."""
    out = []
    for e in fenced.entries:
        item = {"path": e["path"], "class": e["class"], "before": e["before"],
                "sha256": e["after"], "added": e["added"],
                "removed": e["removed"], "gate": e["gate"]}
        for key, field in (("because", "why"), ("gap", "gap"),
                           ("evidence", "evidence"), ("would", "would")):
            if e.get(key):
                item[field] = e[key]
        if e["gate"] != KEPT:
            item["restored"] = e["why"]
        out.append(item)
    return out


def write_out(fenced, before, folder):
    """write retro.patch and retro-edits.json in the run folder `folder`,
    each only when it has something to hold. -> the patch's path or None."""
    import json

    folder = Path(folder)
    if fenced.entries:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / factsguard.EDITS_FILE).write_text(
            json.dumps(entries_of(fenced), indent=1) + "\n",
            encoding="utf-8")
    text = patch_of(fenced, before) if before is not None else ""
    if not text:
        return None
    (folder / PATCH).write_bytes(text.encode("utf-8"))
    return folder / PATCH


def put_back(before, rel, was):
    """write the bytes `rel` had before the go, or remove it when it had
    none. -> "" or why it could not be done."""
    path = before.place / rel
    if was is None and rel in before.unread:
        return NOTHING_KEPT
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


class Tests(object):
    """what the test gate reads: the run's start snapshot, the flow's own
    test command, the test ids the red proof stands on, and why a test the
    retro adds would hold a defect the run left in place ("" for none)."""

    def __init__(self, start=None, cmd=None, proven=(), defect="",
                 timeout=None):
        self.start = start
        self.cmd = list(cmd) if cmd else None
        self.proven = set(proven or ())
        self.defect = defect
        self.timeout = timeout


def ids_of(data, rel):
    """-> {test id: its code} of a python test file's bytes, {} for none,
    None when they do not parse."""
    from agentweft.guardrails.snapshot import test_ids

    if data is None:
        return {}
    return test_ids(data.decode("utf-8", "replace"), rel)


def repo_rel(start, before, rel):
    try:
        return (before.place / rel).resolve().relative_to(
            Path(start.root).resolve()).as_posix()
    except (TypeError, ValueError, AttributeError):
        return None


def started_with(tests, before, rel, was, has):
    """-> why a test file the retro changed is one the run started with and
    the change touches what it started with, "" when the run wrote it or the
    change only adds to it."""
    start = tests.start
    if start is None or not getattr(start, "hashed", False):
        return NO_START_SHOT
    found = repo_rel(start, before, rel)
    then = start.before(found) if found else None
    if then is None:
        return ""
    if not rel.endswith(".py"):
        return START_FILE
    held, pre, post = ids_of(then, rel), ids_of(was, rel), ids_of(has, rel)
    if held is None or pre is None or post is None:
        return UNPARSED
    hit = [i for i in held if pre.get(i) != post.get(i)]
    return START_TEST.format(hit[0]) if hit else ""


def of_id(outcomes, test):
    """-> the states pytest gave `test`, its parametrized cases too."""
    return [state for key, (state, _) in outcomes.items()
            if key == test or key.startswith(test + "[")]


def would_allow(tests, before, rel, has, ids):
    """-> "" when the proven tests `ids`, as the retro left their file, are
    red on the start commit's product code, else why not."""
    from agentweft.guardrails import starttests, worktree

    start = tests.start
    if start is None or not getattr(start, "start", None):
        return "there is no start commit to run it on"
    found = repo_rel(start, before, rel)
    try:
        with worktree.temporary(start.root, start.start) as tree:
            start.lay_out(tree, [(found, has)])
            out, why = starttests.run_tests(
                starttests.base_of(tests.cmd), [rel], start.place_in(tree),
                tests.timeout or starttests.TIMEOUT)
    except ValueError as e:
        return "could not check out the start commit: " + str(e)
    if out is None:
        return why
    green = [i for i in ids if of_id(out, i)
             and not set(of_id(out, i)) & set(starttests.RED)]
    if green:
        return "green on the start commit's product code: " + green[0]
    if not all(of_id(out, i) for i in ids):
        return "not run on the start commit"
    return ""


def hold_tests(fenced, before, tests):
    """the test gate over the test files still kept: a start test touched,
    a test the red proof stands on, a test added beside a defect the run
    left in place, or any test red, none run or no way to run them, puts
    the file back; a proven one says whether a re-proof would allow it."""
    from agentweft.guardrails import starttests

    proven = []
    for entry in [e for e in fenced.entries
                  if e["class"] == TEST and e["gate"] == KEPT]:
        rel = entry["path"]
        was, has = fenced.was.get(rel), fenced.has.get(rel)
        why = started_with(tests, before, rel, was, has)
        if why:
            restore(fenced, before, entry, why)
            continue
        if not rel.endswith(".py"):
            continue
        pre, post = ids_of(was, rel), ids_of(has, rel)
        if pre is None or post is None:
            restore(fenced, before, entry, UNPARSED)
            continue
        hit = sorted(i for i in pre if i in tests.proven
                     and pre.get(i) != post.get(i))
        if hit:
            entry["proven"] = [i for i in hit if i in post]
            proven.append((entry, hit))
            continue
        if tests.defect and any(i not in pre for i in post):
            restore(fenced, before, entry, DEFECT.format(tests.defect))
    kept = [e for e in fenced.entries if e["class"] == TEST
            and e["gate"] == KEPT]
    if not kept:
        return
    if not tests.cmd:
        for entry, hit in proven:
            entry["would"] = "refuse"
            restore(fenced, before, entry, PROVEN.format(", ".join(hit))
                    + WOULD_NOT + NO_COMMAND)
        for entry in [e for e in kept if e["gate"] == KEPT]:
            restore(fenced, before, entry, NO_COMMAND)
        return
    files = [e["path"] for e in kept]
    out, why = starttests.run_tests(starttests.base_of(tests.cmd), files,
                                    before.place,
                                    tests.timeout or starttests.TIMEOUT)
    red = sorted(k for k, (state, _) in (out or {}).items()
                 if state != "PASSED")
    if out is None:
        said = why
    elif not out:
        said = "no test ran"
    else:
        said = ", ".join(red[:3]) + (" and " + str(len(red) - 3) + " more"
                                     if len(red) > 3 else "")
    for entry, hit in proven:
        mine = [k for k in (out or {}) if k.split("::")[0] == entry["path"]]
        left_red = [k for k in mine if out[k][0] != "PASSED"]
        if out is None or not mine or left_red:
            not_yet = why if out is None else (
                "red on the tree: " + left_red[0] if left_red
                else "not run on the tree")
        else:
            not_yet = would_allow(tests, before, entry["path"],
                                  fenced.has.get(entry["path"]),
                                  entry["proven"])
        entry["would"] = "refuse" if not_yet else "allow"
        restore(fenced, before, entry, PROVEN.format(", ".join(hit))
                + (WOULD_NOT + not_yet if not_yet else WOULD))
    if out is None or not out or red:
        for entry in [e for e in kept if e["gate"] == KEPT]:
            restore(fenced, before, entry, NOT_GREEN + said)


def join(fenced, before, explained, record):
    """hold each change still kept to the answer's EDITS block,
    `explained` as `upkeep.edits_of` gives it: a block that does not parse
    puts every one back; a change no entry names is put back; an entry
    with no why or evidence, or evidence `record` does not hold, puts its
    change back; an entry naming no change is one dropped line."""
    entries, why = explained
    kept = [e for e in fenced.entries if e["gate"] == KEPT]
    if entries is None and why:
        for entry in kept:
            restore(fenced, before, entry, UNPARSED_BLOCK + why)
        return
    named = {}
    for item in entries or ():
        named.setdefault(item["path"], item)
    changed = set(e["path"] for e in fenced.entries)
    for path in named:
        if path not in changed:
            fenced.dropped.append("- dropped the EDITS entry for " + path
                                  + ": " + NOT_CHANGED)
    for entry in kept:
        item = named.get(entry["path"])
        if item is None:
            restore(fenced, before, entry, UNEXPLAINED)
            continue
        for key in ("why", "evidence"):
            if not item.get(key, "").strip():
                restore(fenced, before, entry, "its EDITS entry has no "
                        + key)
                break
        else:
            held = record.holds("evidence: " + item["evidence"]) \
                if record is not None else "there is no record to check it"
            if held:
                restore(fenced, before, entry, NO_EVIDENCE + held)
                continue
            entry["because"] = item["why"].strip()
            entry["gap"] = item.get("gap", "").strip()
            entry["evidence"] = item["evidence"].strip()


def hold(before, cap=PER_RUN, refuse="", tests=None, explained=None,
         record=None):
    """-> Fenced for what the retro changed since `before`. `refuse` says
    why none of it may stay (the retro failed, the run did not finish): each
    change is put back with it. `tests` is what the test gate reads
    (`Tests`); with none, every test file is put back. `explained` is the
    answer's EDITS block (`upkeep.edits_of`), held against `record`
    (`factsguard.Record`); with none, nothing is asked of it."""
    fenced = Fenced()
    if before is None:
        fenced.note = NOT_KEPT
        return fenced
    try:
        moved = before.moved()
    except Exception as e:
        fenced.note = NOT_READ + type(e).__name__ + ": " + str(e)
        return fenced
    try:
        held(fenced, before, moved, cap, refuse, tests, explained, record)
    except Exception as e:
        failed(fenced, before, moved, FAULT + type(e).__name__ + ": "
               + str(e))
    return fenced


def failed(fenced, before, moved, why):
    """put back every change the fence had not yet put back."""
    entries = dict((e["path"], e) for e in fenced.entries)
    for rel, was, has, _ in moved:
        entry = entries.get(rel)
        if entry is None:
            try:
                kind = class_of(before, rel)[0]
            except Exception:
                kind = PRODUCT
            entry = {"path": rel, "class": kind, "added": 0, "removed": 0,
                     "before": _sha(was), "after": _sha(has), "gate": KEPT,
                     "why": ""}
            fenced.was[rel], fenced.has[rel] = was, has
            fenced.entries.append(entry)
        if entry["gate"] == KEPT:
            restore(fenced, before, entry, why)


def held(fenced, before, moved, cap, refuse, tests, explained, record):
    for rel, was, has, readable in moved:
        kind, why = class_of(before, rel)
        if kind == TEST and tests is not None:
            why = ""
        added, removed = counts(was, has)
        entry = {"path": rel, "class": kind, "added": added,
                 "removed": removed, "before": _sha(was), "after": _sha(has),
                 "gate": KEPT, "why": ""}
        fenced.was[rel], fenced.has[rel] = was, has
        fenced.entries.append(entry)
        if kind == INSTRUCTION and not factsguard.secret_in(
                "\n".join(added_lines(was, has))):
            fenced.proposed[rel] = has
        if kind == SPEC and was is not None and has is not None:
            line = first_change(was, has)
            if line is not None and line[1].strip():
                fenced.stale.append({
                    "at": rel + ":" + str(line[0]), "line": line[1].strip(),
                    "proposed": line[2].strip(), "quoted": True,
                    "by": "the retro, after the run"})
        if refuse:
            why = refuse
        elif rel in before.unread:
            why = UNKEPT
        elif not readable:
            why = UNREAD
        elif has is None and not why:
            why = GONE
        elif not why:
            secret = factsguard.secret_in("\n".join(added_lines(was, has)))
            if secret:
                why = SECRET + secret
        if why:
            restore(fenced, before, entry, why)
    if explained is not None:
        join(fenced, before, explained, record)
    if tests is not None:
        hold_tests(fenced, before, tests)
    kept = sorted(fenced.kept(), key=lambda e: (e["class"] != NOTE,
                                                e["path"]))
    for entry in kept[cap:]:
        restore(fenced, before, entry, "over the cap of " + str(cap)
                + " files a run's retro may change")
