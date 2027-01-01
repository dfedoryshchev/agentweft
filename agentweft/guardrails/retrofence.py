"""what the retro changed in the tree, read off its bytes and held to a fence.

the cli can take a tool away but cannot hold an edit to a path, so the
runner reads every path of the place before the retro's go (`keep`) and,
after it, every path whose entry moved, that is new or that is gone
(`hold`). a path is read by lstat, never through a link, and is in one of
three states: held (a regular file it could read, at or under `HOLD_MAX`,
kept by its bytes and exec bits, or a link kept by its target), unheld (a
folder git lists as one path, a file it could not read or over the size,
anything that is not a regular file, a path git ignores), or absent. the
fence acts only on what it holds: a change at an unheld path is a `left`
line, never kept, never touched. what may stay as the retro left it is a
regular file that was absent or a held regular file, with its exec bits
as they were, in one class below:

- a doc (`retroedits.is_doc`, not a spec, a test, the runner's, a file that
  ships inside a package, nor a place `retroedits.place_refusal` refuses):
  kept. a doc under `rules/` is a process note, kept and listed first.
- an instruction file (`briefing.watched`: CLAUDE.md, AGENTS.md, `.claude/`):
  put back; what the retro wrote is kept as proposed, never applied.
- a spec file: put back, the changed line a question for the operator.
- a test file, product code, a manifest, a packaged file, facts/, the
  runner's folder, git's own, a secret-shaped path: put back.
- a file already changed before the run: put back, since git cannot tell the
  run's part of it from the operator's.
- in a place with no start commit, or outside git: every change put back,
  the operator's copy being the only one.

a kept doc whose added lines hold a secret is put back, and so is a kept
file over `PER_RUN` of them, notes first then by path. a file the retro
removed is put back, and so is a link, a file become a folder or a link,
and a held file that can no longer be read. git's own hooks, config and
exclude files are held and always put back. putting back writes the held
bytes and exec bits, or a link's target, or removes a file or link that
was not there; a new folder is left, and an unheld path is never written
or removed. a fault inside the fence, or the place failing to list after
the go, puts back every change it had not yet put back. a place whose held
bytes come to more than `HOLD_TOTAL` is not held at all, and says so. a put
back never writes or removes through a folder on the way that is a link or
a junction.

when the retro's call keeps a journal (`guardrails/shellwrite.py`: the edit
tools' hook keeps each file's bytes, or its absence, before the call writes
it), the fence holds the journaled paths only, each from its journaled copy,
whatever git or the tree says of it later. any other path that moved is
another writer's: said, as `left`, and never touched. a journal that cannot
be read puts back every change the fence held. the journal costs by the
retro's edits, so a place over `HOLD_TOTAL` still has the retro's writes
held (its test edits put back, with no read of the tree to run them
against), and since it is on disk, a journal with no closing line is a
retro cut off before its fence ran, which `undo` puts back.
"""
import ast
import copy
import difflib
import hashlib
import json
import os
import shutil
import stat
import time
from pathlib import Path

from agentweft.guardrails import briefing, factsguard, redact, retroedits
from agentweft.guardrails.shellwrite import JOURNAL_FILE, PRE
from agentweft.guardrails.snapshot import (SKIP_DIRS, TEST_MODULE,
                                           TOOLING_DIRS, WHOLE_FILE, _git,
                                           is_runners, is_spec, is_test,
                                           may_hold_secret, secret_throughout,
                                           secrets_in)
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
    NO_START: "the place has no start commit, so the operator's copy is the"
              " only one",
}
GONE = "the retro removed it"
UNREAD = "its bytes could not be read back after the retro's go"
NOT_GREEN = "the tests the retro left did not pass on the tree as left: "
NO_COMMAND = "the flow has no test command to run the tests the retro left"
NO_START_SHOT = ("there is no start snapshot to tell a test the run wrote"
                 " from one it started with")
UNPARSED = "its tests could not be read"
NOT_PYTHON = "its tests are not read here, so whether it only adds is not known"
NO_NEW_TEST = "it adds no test"
START_TEST = ("it changes a test the run started with ({}): a start test is"
              " the operator's")
START_FILE = "a test file the run started with, whose tests are not read here"
START_STATEMENT = ("it changes what a test module the run started with held"
                   " ({}): only new tests may be added to it")
SUPPORT = ("test support code: every test beside it reads it, so it is not"
           " the retro's to change")
WOULD_SUPPORT = "; would allow: no test the run started with sits beside it"
BROKE_START = ("the flow's whole test run went red on a test the retro did"
               " not change: ")
PROVEN = "it changes a test the red proof stands on ({})"
WOULD = "; would allow: red on the start commit's product code and green on" \
    " the tree"
WOULD_NOT = "; would not allow: "
DEFECT = ("it adds a test while the run left a defect in place ({}): a test"
          " that passes on the tree as left holds the defect, not its fix")
DEFECT_UNREAD = ("its tests are not read here, so whether it adds one is not"
                 " known, and the run left a defect in place ({})")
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
NOT_READ = ("the tree could not be listed after the retro's go, so nothing"
            " it changed is kept: ")
# the bytes one file and the whole place may hold before the go; the edit
# tools' hook refuses a write to a file over the same size
try:
    from agentweft.guardrails.shellwrite import HOLD_MAX
except ImportError:
    HOLD_MAX = 1 << 20
HOLD_TOTAL = 256 << 20
HELD = "held"
UNHELD = "unheld"
ABSENT = "absent"
FILE = "file"
LINK = "link"
FOLDER = "folder"
OTHER = "other"
# windows reports a junction as a folder; its reparse tag says it is a link
JUNCTION = 0xA0000003
A_FOLDER = "a folder, which the fence does not read into"
UNREADABLE = "its bytes could not be read"
TOO_LARGE = "over the size the fence holds"
NOT_A_FILE = "not a regular file"
IGNORED = "git ignores it, so nobody can put it back"
NOT_HELD = ("the fence held no copy of it before the retro's go ({}), so it"
            " stays as the go left it")
GIT_OWN = "git's own: it runs or steers git as the operator"
A_LINK = "a link, which a retro may not leave"
NOT_REGULAR = "it is no longer the regular file it was"
MODE = "its exec bits moved"
MODE_BACK = "its exec bits put back"
NEW_FOLDER = "a new folder is left as it is"
INSIDE = ("it was inside {}, which was put back as what it was, so it went"
          " with the folder")
# under the run folder: what a put-back found before it overwrote or removed
SAVED = "retro-put-back"
NOT_COPIED = "(not copied: it may hold a secret)"
NOT_SAVED = "what was there could not be saved first, so it was not put back: "
TESTS_CHANGED = "running the tests the retro left changed {}"
TOO_BIG = ("the place is too big for the fence to hold ({} MiB), so nothing"
           " the retro changed is held")
LINKED_WAY = ("{} on its way is a link, so a put back would land where it"
              " points")
# under the run folder: the journal the retro's call keeps
JOURNAL = "retro-journal"
NOT_JOURNALED = ("no tool of the retro's wrote it, so another writer did: it"
                 " stays as found")
UNSEEN = ("a Write or Edit call of the retro's wrote it and its hook kept no"
          " copy (the hook did not run, or timed out), so it is put back as"
          " the fence first read it")
UNSEEN_HEAD = ("the hook did not see {} of the retro's writes, so each is put"
               " back as the fence first read it: {}")
UNSEEN_NOT_LISTED = ("{} of the retro's write calls match no journal line and"
                     " no refusal, and the fence lists no change at them to"
                     " put back: {}")
UNSEEN_NO_COPY = ("the hook did not see {} of the retro's writes, and the"
                  " fence read no copy of the place to put them back from: {}")
CALLS_UNREAD = ("the retro's tool calls could not be read, so a write its hook"
                " never saw would read as another writer's")
JOURNAL_UNREAD = ("the journal of what the retro's tools wrote could not be"
                  " read, so nothing it changed is kept: ")
JOURNAL_ONLY = ("the place is too big for the fence to read whole ({} MiB), so"
                " only what the retro's tools wrote is held")
NOT_SAID = ("the tree could not be listed after the retro's go, so what"
            " else moved is not said: ")
CUT_OFF = ("the retro was cut off before its fence ran, so each file it"
           " wrote is put back")
LATER_WORK = ("it changed after the cut-off retro's last write, so the"
              " change may be the operator's: it stays as found")
HEAD_MOVED = ("HEAD moved since the cut-off retro's run ended, so the change"
              " may be the operator's: it stays as found")
LEFT_LATER = "left as found, since the operator may have changed them: {}"
# the hook writes its journal line just before the tool writes the file, so
# the retro's own last write lands a moment after the journal's own time
LAST_WRITE_SLACK = 5.0


class Unlisted(Exception):
    """git did not list the place."""


def _sha(data):
    return None if data is None else hashlib.sha256(data).hexdigest()


def _read(path):
    try:
        return Path(path).read_bytes()
    except OSError:
        return None


class Before(object):
    """the place as the retro found it: what every path of it is (`seen`,
    by path from the place); whether git knows the place and its start
    commit; the paths already changed before the run, the ones git ignores
    and git's own files; the runner's own folder, left out. `over` is the
    held bytes when they came to more than HOLD_TOTAL, and then nothing is
    held. `journaled` is the paths whose copy came from the retro's
    journal; `listed` false reads no path of the place."""

    def __init__(self, place, own=None, start=None, listed=True):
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
        self.ignored = set()
        self.control = set()
        self.seen = {}
        self.journaled = set()
        self.over = 0
        total = 0
        for rel in sorted(self.listing() if listed else ()):
            seen = self.look(rel)
            self.seen[rel] = seen
            total += len(seen.data or b"")
            if total > HOLD_TOTAL:
                self.over = total
                self.seen = {}
                break

    def mine(self, rel):
        parts = rel.split("/")
        if ".git" in parts:
            return True
        return bool(self.own) and (rel == self.own
                                   or rel.startswith(self.own + "/"))

    def counted(self, rel):
        parts = rel.split("/")
        return not (self.mine(rel) or rel.endswith(".pyc")
                    or "__pycache__" in parts
                    or any(d in parts for d in TOOLING_DIRS))

    def listing(self):
        """-> every path the fence reads: in git, what it tracks and what it
        does not (a folder it does not look into is one path), the paths it
        ignores at its own granularity (an ignored folder is one path, never
        walked), and its own hooks, config and exclude files; outside git
        every name under the place but those in a folder whose name starts
        with a dot or is one of SKIP_DIRS. raises Unlisted when git does not
        answer."""
        if not self.git:
            found = []
            for top, dirs, names in os.walk(str(self.place)):
                dirs[:] = [d for d in dirs
                           if not d.startswith(".") and d not in SKIP_DIRS]
                found.extend(Path(top, n).relative_to(self.place).as_posix()
                             for n in names)
            return set(f for f in found if self.counted(f))
        out = _git(self.place, "ls-files", "-z", "--cached", "--others",
                   "--exclude-standard", "--", ".")
        loose = _git(self.place, "status", "--porcelain", "-z", "--ignored",
                     "--", ".")
        # owngit sets hooksPath to nothing on its command line, so the
        # folder that runs as the operator is read off the common dir
        paths = _git(self.place, "rev-parse", "--git-common-dir",
                     "--git-path", "config", "--git-path", "info/exclude",
                     "--git-path", "info/attributes")
        if out is None or loose is None or paths is None:
            raise Unlisted("git did not list " + str(self.place))
        found = set(f.rstrip("/") for f in out.split("\0") if f)
        fields = iter(loose.split("\0"))
        for entry in fields:
            code, rel = entry[:2], entry[3:].rstrip("/")
            if "R" in code or "C" in code:
                next(fields, None)
            if code != "!!" or not rel:
                continue
            try:
                rel = (self.root / rel).relative_to(self.place).as_posix()
            except ValueError:
                continue
            self.ignored.add(rel)
            found.add(rel)
        found = set(f for f in found if self.counted(f))
        common, *own = [self.place / p for p in paths.splitlines()
                        if p.strip()]
        hooks = common / "hooks"
        try:
            own = own + [hooks / n for n in os.listdir(str(hooks))]
        except OSError:
            pass
        for path in own:
            try:
                rel = os.path.relpath(str(path), str(self.place))
            except ValueError:
                continue
            self.control.add(rel.replace(os.sep, "/"))
        return found | self.control

    def look(self, rel, was=None, names=()):
        """-> what `rel` is now. a file held as `was` with the same size,
        time and exec bits is not read again, unless `names` names it."""
        path = self.place / rel
        if was is not None and was.state == HELD and was.kind == FILE \
                and rel not in names:
            now = look(path, hold=False)
            if now.kind == FILE and (now.size, now.mtime, now.mode) == (
                    was.size, was.mtime, was.mode):
                return was
        if rel in self.ignored:
            seen = look(path, hold=False)
            if seen.state != ABSENT:
                seen.state, seen.why = UNHELD, IGNORED
            return seen
        return look(path)

    def moved(self, names=()):
        """-> (path, what it was, what it is now) for every path whose entry
        is not what it was, sorted. raises Unlisted when the place cannot
        be listed again."""
        return self.compare(self.listing(), names)

    def compare(self, listed=(), names=()):
        """-> moved() over the paths held before the go and `listed`."""
        out = []
        for rel in sorted(set(self.seen) | set(listed)):
            was = self.seen.get(rel) or Seen()
            now = self.look(rel, was, names)
            if not same(was, now):
                out.append((rel, was, now))
        return out


class Seen(object):
    """what one path is, read by lstat: its kind (None when absent), exec
    bits, size, time, a link's target, its bytes when held, its state, and
    why it is not held; for a journal's copy, how many calls its hook let
    through for the path."""

    __slots__ = ("kind", "mode", "size", "mtime", "target", "data", "state",
                 "why", "calls")

    def __init__(self, kind=None, mode=0, size=0, mtime=0, target=None,
                 data=None, state=ABSENT, why=""):
        self.kind, self.mode, self.size, self.mtime = kind, mode, size, mtime
        self.target, self.data, self.state, self.why = target, data, state, \
            why
        self.calls = 1


def look(path, hold=True):
    """-> the Seen of `path`, never following a link; bytes are read only
    from a regular file at or under HOLD_MAX, so a pipe is never opened."""
    try:
        st = os.lstat(str(path))
    except (FileNotFoundError, NotADirectoryError):
        return Seen()
    except OSError:
        return Seen(OTHER, state=UNHELD, why=UNREADABLE)
    mode = st.st_mode & 0o111 if os.name != "nt" else 0
    size, mtime = st.st_size, st.st_mtime_ns
    if stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag",
                                           0) == JUNCTION:
        try:
            target = os.readlink(str(path))
        except OSError:
            return Seen(LINK, mode, size, mtime, state=UNHELD,
                        why=UNREADABLE)
        return Seen(LINK, mode, target=target, state=HELD)
    if stat.S_ISDIR(st.st_mode):
        return Seen(FOLDER, mode, state=UNHELD, why=A_FOLDER)
    if not stat.S_ISREG(st.st_mode):
        return Seen(OTHER, mode, size, mtime, state=UNHELD, why=NOT_A_FILE)
    if size > HOLD_MAX:
        return Seen(FILE, mode, size, mtime, state=UNHELD, why=TOO_LARGE)
    data = _read(path) if hold else None
    if data is None:
        return Seen(FILE, mode, size, mtime, state=UNHELD,
                    why=UNREADABLE if hold else "")
    return Seen(FILE, mode, size, mtime, data=data, state=HELD)


def same(was, now):
    if (was.state, was.kind, was.mode) != (now.state, now.kind, now.mode):
        return False
    if was.kind == LINK:
        return was.target == now.target
    if was.kind in (None, FOLDER):
        return True
    if was.state == HELD:
        return was.data == now.data
    return (was.size, was.mtime) == (now.size, now.mtime)


def data_of(seen):
    return seen.data if seen.kind == FILE and seen.state == HELD else None


def keep(place, own=None, start=None):
    """-> the Before of `place` now, None when it cannot be read or
    listed."""
    try:
        return Before(place, own=own, start=start)
    except (OSError, ValueError, Unlisted):
        return None


def class_of(before, rel):
    """-> (the class of a changed path, why it is put back or "")."""
    if not before.git or not before.start:
        return NO_START, WHY[NO_START]
    if rel in before.control:
        return REFUSED, GIT_OWN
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
    for line in body_of(was, has):
        if line.startswith("+"):
            added += 1
        elif line.startswith("-"):
            removed += 1
    return added, removed


def body_of(was, has):
    """-> the lines of the diff from `was` to `has` past its two file
    headers: a line of the file that starts with `++` or `--` is still one
    of its lines."""
    return list(difflib.unified_diff(text_of(was), text_of(has), lineterm="",
                                     n=0))[2:]


def added_lines(was, has):
    return [l[1:] for l in body_of(was, has) if l.startswith("+")]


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
    bytes before and after each, what an instruction file was given, the
    spec lines put to the operator, and the paths kept when the test gate
    last ran the flow's tests (`ran`)."""

    def __init__(self):
        self.entries = []
        self.ran = set()
        self.was = {}
        self.has = {}
        self.proposed = {}
        self.stale = []
        self.note = ""
        self.dropped = []
        # the run folder a put-back saves what it found in, None for none
        self.folder = None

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
            for key in ("would", "because", "gap", "saved", "lead",
                        "lead_said"):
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
                              if e.get("because") else "")
                           + ("; " + e["mode"] if e.get("mode") else ""))
            elif e["gate"] == LEFT:
                out.append("- left " + e["path"] + size + ": " + e["why"])
            else:
                out.append("- put back " + e["path"] + size + ": "
                           + e["why"] + ("; what was there is saved in "
                                         + e["saved"] if e.get("saved")
                                         else ""))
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
                           ("evidence", "evidence"), ("would", "would"),
                           ("saved", "saved"), ("lead", "lead")):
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
            json.dumps(redact.redacted(entries_of(fenced)), indent=1) + "\n",
            encoding="utf-8")
    text = patch_of(fenced, before) if before is not None else ""
    if not text:
        return None
    (folder / PATCH).write_bytes(redact.kept(text.encode("utf-8"), PATCH))
    return folder / PATCH


def unlink(path):
    if os.name == "nt" and os.path.isdir(str(path)):
        os.rmdir(str(path))
    else:
        os.unlink(str(path))


def put_back(before, rel):
    """put `rel` back as the fence held it before the go: its bytes and
    exec bits, or a link's target; a file or link that was not there is
    removed and a new folder left; a path the fence held no copy of is
    never written or removed. -> "" or why it could not be done."""
    was = before.seen.get(rel) or Seen()
    path = before.place / rel
    if was.state == UNHELD:
        return NOTHING_KEPT
    way = linked_way(before.place, rel)
    if way:
        return LINKED_WAY.format(way)
    try:
        now = look(path, hold=False)
        if was.state == ABSENT:
            if now.kind == FOLDER:
                return NEW_FOLDER
            if now.kind is not None:
                unlink(path)
            return ""
        if now.kind == FOLDER:
            shutil.rmtree(str(path))
        elif now.kind in (LINK, OTHER):
            unlink(path)
        elif now.kind is None:
            path.parent.mkdir(parents=True, exist_ok=True)
        if was.kind == LINK:
            os.symlink(was.target, str(path))
            return ""
        path.write_bytes(was.data)
        if os.name != "nt":
            mode_back(path, was.mode)
        return ""
    except OSError as e:
        return type(e).__name__ + ": " + str(e)


def linked_way(place, rel):
    """-> the first folder on the way to `rel` below the place that is a
    link or a junction, "" for none."""
    parts = rel.split("/")[:-1]
    for n in range(1, len(parts) + 1):
        if look(Path(place).joinpath(*parts[:n]), hold=False).kind == LINK:
            return "/".join(parts[:n])
    return ""


def mode_back(path, mode):
    os.chmod(str(path), (os.stat(str(path)).st_mode & ~0o111) | mode)


def save(fenced, before, rel):
    """keep what is at `rel` now under the run folder's SAVED folder, before
    a put-back overwrites or removes it: a file's bytes, a link's target as
    `<name>.link`, a folder whole, each secret a file sets a name to hidden
    in its copy, and a line in place of a file that may hold one anywhere.
    -> (the saved path from the run folder or "", why it could not be saved
    or "")."""

    def copied(source, to, **_):
        data = Path(source).read_bytes()
        inside = Path(source).relative_to(before.place).as_posix()
        if secret_throughout(before.place, inside, data):
            data = (NOT_COPIED + "\n").encode("utf-8")
        else:
            for value in sorted(secrets_in(inside, data).values(), key=len,
                                reverse=True):
                data = data.replace(value.encode("utf-8"),
                                    redact.HIDDEN.encode("utf-8"))
        Path(to).write_bytes(data)
        return to

    was = before.seen.get(rel) or Seen()
    path = before.place / rel
    now = look(path, hold=False)
    if fenced.folder is None or was.state == UNHELD \
            or now.kind in (None, OTHER):
        return "", ""
    name = "/".join([SAVED] + ["_" if p == ".." else p
                               for p in rel.split("/")])
    dest = Path(fenced.folder) / name
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if now.kind == LINK:
            name += ".link"
            dest = Path(fenced.folder) / name
            dest.write_text(os.readlink(str(path)), encoding="utf-8")
        elif now.kind == FOLDER:
            if dest.exists():
                shutil.rmtree(str(dest))
            shutil.copytree(str(path), str(dest), symlinks=True,
                            copy_function=copied)
        else:
            copied(path, dest)
    except OSError as e:
        return "", NOT_SAVED + type(e).__name__ + ": " + str(e)
    return name, ""


def restore(fenced, before, entry, why):
    """put the path of `entry` back, said with `why`, once what is there is
    saved; a put-back that cannot be made, or whose finding cannot be
    saved first, leaves the path as it is, and says why."""
    saved, cannot = save(fenced, before, entry["path"])
    if cannot:
        leave(entry, why + "; " + cannot)
        return
    try:
        failed = put_back(before, entry["path"])
    except Exception as e:
        failed = type(e).__name__ + ": " + str(e)
    entry["why"] = why if not failed else (
        why + "; it could not be put back (" + failed + ")")
    entry["gate"] = RESTORED if not failed else LEFT
    if saved and not failed:
        entry["saved"] = saved


def leave(entry, why):
    """say why the path of `entry` stays as the go left it."""
    entry["why"], entry["gate"] = why, LEFT


class Tests(object):
    """what the test gate reads: the run's start snapshot, the flow's own
    test command, the test ids the red proof stands on, and why a test the
    retro adds would hold a defect the run left in place ("" for none).
    `seconds` is what running the flow's tests took, for the gate clock."""

    def __init__(self, start=None, cmd=None, proven=(), defect="",
                 timeout=None):
        self.start = start
        self.cmd = copy.copy(cmd) if cmd else None
        self.proven = set(proven or ())
        self.defect = defect
        self.timeout = timeout
        self.seconds = 0.0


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
    if found and start.unkept(found):
        return START_FILE
    if then is None:
        return ""
    if not rel.endswith(".py"):
        return START_FILE
    return only_added(then if was is None else was, has, rel)


def only_added(was, has, rel):
    """-> "" when `has` holds every statement of the test module `was`, at
    its top level and inside each collected class, with the same code and
    in the same order, and each new one is an import, a test or a collected
    class that binds no name `was` bound and is no fixture; else why,
    naming the first statement that moved."""
    try:
        old = ast.parse((was or b"").decode("utf-8", "replace"))
        new = ast.parse((has or b"").decode("utf-8", "replace"))
    except (SyntaxError, ValueError):
        return UNPARSED
    return moved_in(old.body, new.body, rel + "::")


def moved_in(old, new, where):
    dumps = [ast.dump(n) for n in new]
    classes = dict((n.name, i) for i, n in enumerate(new)
                   if isinstance(n, ast.ClassDef) and collected(n.name))
    at, used = -1, set()
    for node in old:
        if isinstance(node, ast.ClassDef) and collected(node.name) \
                and node.name in classes:
            i = classes[node.name]
            other = new[i]
            if i <= at or [ast.dump(d) for d in node.decorator_list] != [
                    ast.dump(d) for d in other.decorator_list] or [
                    ast.dump(b) for b in node.bases] != [
                    ast.dump(b) for b in other.bases]:
                return said_of(node, where)
            why = moved_in(node.body, other.body, where + node.name + "::")
            if why:
                return why
            at = i
            used.add(i)
            continue
        dump = ast.dump(node)
        i = next((j for j in range(at + 1, len(new))
                  if j not in used and dumps[j] == dump), None)
        if i is None:
            return said_of(node, where)
        at = i
        used.add(i)
    bound = set()
    for node in old:
        bound |= bound_by(node)
    for i, node in enumerate(new):
        if i not in used and not may_add(node, bound):
            return said_of(node, where)
    return ""


def collected(name):
    return name.startswith("Test")


def bound_by(node):
    """-> the names a top-level statement binds."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                         ast.ClassDef)):
        return {node.name}
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return set((a.asname or a.name).split(".")[0] for a in node.names)
    targets = node.targets if isinstance(node, ast.Assign) else [
        getattr(node, "target", None)]
    return set(n.id for t in targets if t is not None
               for n in ast.walk(t) if isinstance(n, ast.Name))


def may_add(node, bound):
    """whether a new statement in a start test module is one a retro may
    add: an import, a test or a collected class, binding no name the
    module bound, no fixture and no pytest hook or setting."""
    if bound_by(node) & bound:
        return False
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return True
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return node.name.startswith("test") and not any(
            "fixture" in ast.dump(d) for d in node.decorator_list)
    return isinstance(node, ast.ClassDef) and collected(node.name)


def said_of(node, where):
    """-> why a moved statement puts its module back: a test by its id,
    anything else by its line and what it is."""
    name = getattr(node, "name", "")
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
            and name.startswith("test"):
        return START_TEST.format(where + name)
    if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
        what = "the assignment to " + ", ".join(sorted(bound_by(node)))
    elif isinstance(node, (ast.Import, ast.ImportFrom)):
        what = "the import of " + ", ".join(sorted(bound_by(node)))
    elif name:
        what = name
    else:
        what = type(node).__name__.lower()
    return START_STATEMENT.format("line " + str(node.lineno) + ", " + what)


def is_module(rel):
    name = rel.rsplit("/", 1)[-1]
    return bool(TEST_MODULE.search(name) or WHOLE_FILE.search(name))


def support_why(tests, before, rel):
    """-> why a test support file goes back; for one the run wrote, in a
    folder that holds no test the run started with, what rule 1 would
    allow, said and recorded only."""
    start = tests.start
    found = repo_rel(start, before, rel) if start is not None else None
    if found is None or not getattr(start, "hashed", False) \
            or start.unkept(found) or start.before(found) is not None:
        return SUPPORT, ""
    top = found.rsplit("/", 1)[0] + "/" if "/" in found else ""
    if any(t.startswith(top) for t in getattr(start, "tests", None) or ()):
        return SUPPORT, ""
    return SUPPORT + WOULD_SUPPORT, "allow"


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
    the file back; a proven one says whether a re-proof would allow it. a
    file whose tests are not read here goes back whole for each of these."""
    proven = []
    for entry in [e for e in fenced.entries
                  if e["class"] == TEST and e["gate"] == KEPT]:
        rel = entry["path"]
        was, has = fenced.was.get(rel), fenced.has.get(rel)
        if not is_module(rel):
            why, would = support_why(tests, before, rel)
            if would:
                entry["would"] = would
            restore(fenced, before, entry, why)
            continue
        why = started_with(tests, before, rel, was, has)
        if why:
            restore(fenced, before, entry, why)
            continue
        if not rel.endswith(".py"):
            why = PROVEN.format(rel) if rel in tests.proven else (
                DEFECT if was is None else DEFECT_UNREAD).format(
                    tests.defect) if tests.defect else ""
            if why:
                restore(fenced, before, entry, why)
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
    run_left(fenced, before, tests, proven)


def adds_only(was, has, rel):
    """-> "" when a test file's change only adds tests: a new python module
    that holds one, or one more in a module whose own statements all stand
    (`only_added`); else why not."""
    if not rel.endswith(".py"):
        return NOT_PYTHON
    pre, post = ids_of(was, rel), ids_of(has, rel)
    if pre is None or post is None:
        return UNPARSED
    if all(i in pre for i in post):
        return NO_NEW_TEST
    return "" if was is None else only_added(was, has, rel)


def run_again(fenced, before, tests):
    """run the flow's tests once more when an edit that stood while the test
    gate ran them (`Fenced.ran`) has gone back since: a test still kept was
    green beside it, and is held to the tree without it."""
    left = set(e["path"] for e in fenced.kept())
    if left == fenced.ran or not any(e["class"] == TEST
                                     for e in fenced.kept()):
        return
    moved = before.moved()
    run_left(fenced, before, tests)
    again(fenced, before, moved)


def run_left(fenced, before, tests, proven=()):
    """run the flow's whole test command on the tree as left, and put back
    each test file still kept when a test of one is red or did not run, or
    a test elsewhere went red; `proven` is [(entry, the tests of it the red
    proof stands on)], each put back whatever the run says."""
    from agentweft.guardrails import starttests, suitegates

    kept = [e for e in fenced.entries if e["class"] == TEST
            and e["gate"] == KEPT]
    if not kept:
        return
    if suitegates.of(tests.cmd):
        suite_left(fenced, before, tests, kept)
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
    fenced.ran = set(e["path"] for e in fenced.kept())
    began = time.monotonic()
    out, why = starttests.run_tests(starttests.base_of(tests.cmd), [],
                                    before.place,
                                    tests.timeout or starttests.TIMEOUT)
    tests.seconds += time.monotonic() - began
    if out is not None:
        out = named(out, set(files) | set(
            rel for rel in before.seen if rel.endswith(".py")
            and is_test(rel)))
    red = sorted(k for k, (state, _) in (out or {}).items()
                 if state != "PASSED" and k.split("::")[0] in files)
    unrun = [f for f in files if not any(k.split("::")[0] == f
                                         for k in out or {})]
    broke = sorted(k for k, (state, _) in (out or {}).items()
                   if state in starttests.RED
                   and k.split("::")[0] not in files)
    if out is None:
        said = why
    elif not out:
        said = "no test ran"
    else:
        red = red + ["not run: " + f for f in unrun]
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
    elif broke:
        for entry in [e for e in kept if e["gate"] == KEPT]:
            restore(fenced, before, entry, BROKE_START + broke[0])


def suite_left(fenced, before, tests, kept):
    """run each test file of `kept` by the one of the project's declared
    suites it is of and put back each it does not show green, then every file
    of each of those suites, as its command gate does, and put back the rest
    of one that is not green. a suite of the end is not run whole for it: no
    one read it before the code, so its red would say nothing of the test."""
    from agentweft.guardrails import suitegates, suites, testledger, testlog

    cmd, start = tests.cmd, tests.start
    for suite in suitegates.every_of(cmd):
        if suite.ledger is not None:
            suite.ledger.at(testledger.RETRO)
    several = len(suitegates.every_of(cmd)) > 1
    fenced.ran = set(e["path"] for e in fenced.kept())
    began = time.monotonic()
    of_it = {}
    for entry in kept:
        rel = entry["path"]
        suite, why = suitegates.of_file(cmd, rel)
        if suite is None or not suitegates.runs(suite, rel):
            restore(fenced, before, entry, NOT_GREEN + (
                why or "the suite " + suite.name + " does not run it"))
            continue
        if suites.waits(suite):
            restore(fenced, before, entry,
                    NOT_GREEN + suitegates.at_the_end(cmd, [rel]))
            continue
        # one that is only a command is all of it at each start
        got = None if suite.by_exit else suitegates.one(
            suite, rel, before.place, suitegates.given_to(
                cmd, suite, tests.timeout, False)).outcome
        if got is not None and got.state != suites.GREEN:
            restore(fenced, before, entry,
                    NOT_GREEN + testlog.hidden(suitegates.named_in(rel, got)))
            continue
        if suite.when != suites.END:
            of_it.setdefault(suite.name, (suite, []))[1].append(entry)
    for suite, left in of_it.values():
        got = suitegates.suite_run(
            suite, before.place, suitegates.given_to(
                cmd, suite, tests.timeout, True),
            suitegates.files_of(suite, start), start.left_out or (),
            idle=start.idle).outcome
        if got.state != suites.GREEN:
            for entry in left:
                restore(fenced, before, entry,
                        NOT_GREEN + "the whole suite" + (
                            " " + suite.name if several else "") + ": "
                        + testlog.hidden(got.said))
    tests.seconds += time.monotonic() - began


def named(out, rels):
    """-> `out` with each id read off a run given no files (junit's
    classname, then the name; a case with no class its module alone) placed
    by `testread.place` on the test files `rels`."""
    from agentweft.guardrails import testread

    rels = sorted(rels)
    found = {}
    for key, value in out.items():
        head, sep, tail = key.partition("::")
        found[testread.place(head, tail, rels) if sep
              else testread.place("", key, rels)] = value
    return found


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
         record=None, folder=None, journal=None, called=None, denied=None):
    """-> Fenced for what the retro changed since `before`. `refuse` says
    why none of it may stay (the retro failed, the run did not finish): each
    change is put back with it. `tests` is what the test gate reads
    (`Tests`); with none, every test file is put back. `explained` is the
    answer's EDITS block (`upkeep.edits_of`), held against `record`
    (`factsguard.Record`); with none, nothing is asked of it. `folder` is
    the run folder each put-back saves what it found in; with none,
    nothing is saved. `journal` is the journal folder the retro's call
    kept: then the fence holds what it journaled, and says the rest.
    `called` is the paths below the place the retro's own edit-tool calls
    named, read off its provider's tool calls, and `denied` the ones its
    hook refused; a call neither the journal nor a refusal accounts for is
    a write the hook never saw, put back from `before`."""
    fenced = Fenced()
    fenced.folder = folder
    if journal is not None:
        journaled(fenced, before, journal, cap, refuse, tests, explained,
                  record, called, denied)
        return fenced
    if before is None:
        fenced.note = NOT_KEPT
        return fenced
    if before.over:
        fenced.note = TOO_BIG.format(max(1, before.over >> 20))
        return fenced
    names = [i["path"] for i in (explained or (None, ""))[0] or ()]
    try:
        moved = before.moved(names)
    except Exception as e:
        try:
            moved = before.compare(names=names)
        except Exception:
            moved = []
        failed(fenced, before, moved, NOT_READ + type(e).__name__ + ": "
               + str(e))
        return fenced
    try:
        held(fenced, before, moved, cap, refuse, tests, explained, record)
    except Exception as e:
        seen = set(rel for rel, _, _ in moved)
        try:
            moved = before.moved(names)
        except Exception:
            try:
                moved = before.compare(seen, names)
            except Exception:
                pass
        failed(fenced, before, moved, FAULT + type(e).__name__ + ": "
               + str(e))
    return fenced


class JournalUnread(Exception):
    """the retro's journal, a line of it or the bytes it kept, could not be
    read."""


def open_journal(folder, place, head=None):
    """-> the journal folder under the run folder `folder` for the retro's
    call in `place`, opened with a line naming the place and `head`, the
    commit the place was on when the retro started; None when it cannot be
    made."""
    where = Path(folder) / JOURNAL
    opening = {"opened": str(Path(place).resolve())}
    if head:
        opening["head"] = head
    try:
        where.mkdir(parents=True, exist_ok=True)
        (where / JOURNAL_FILE).write_text(json.dumps(opening) + "\n",
                                          encoding="utf-8")
    except OSError:
        return None
    return where


def journal_head(where):
    """-> the commit the journal `where` says the retro started on, None
    when its opening line names none or cannot be read."""
    try:
        with open(str(Path(where) / JOURNAL_FILE), encoding="utf-8") as f:
            first = json.loads(f.readline())
    except (OSError, ValueError):
        return None
    head = first.get("head") if isinstance(first, dict) else None
    return head if isinstance(head, str) and head else None


def close_journal(where, fenced=None):
    """end the journal `where` with its closing line: its fence ran. the
    copy of a file that may hold a secret goes then, when `fenced` kept or
    put back what the retro made of it or the place holds the same: any
    other copy is the one there is."""
    try:
        with open(str(Path(where) / JOURNAL_FILE), "a",
                  encoding="utf-8") as f:
            f.write(json.dumps({"closed": True}) + "\n")
        place, pre, _ = journal_of(where)
    except (OSError, JournalUnread):
        return
    settled = set(e["path"] for e in getattr(fenced, "entries", ())
                  if e["gate"] in (KEPT, RESTORED))
    held = [(rel, seen.data) for rel, seen in pre.items()
            if seen.data is not None]
    stay = set(_sha(data) for rel, data in held
               if rel not in settled and _read(place / rel) != data)
    for rel, data in held:
        if _sha(data) in stay or not may_hold_secret(place, rel, data):
            continue
        try:
            (Path(where) / PRE / _sha(data)).unlink()
        except OSError:
            pass


def journal_of(where):
    """-> (the place, {path: what it was before the retro's tools first
    wrote it}, whether the journal was closed) of the journal folder
    `where`. raises JournalUnread when the journal, its opening line, a
    line or the bytes one names cannot be read; a copy gone from a closed
    one is none (`close_journal`), and its path is left out."""
    try:
        raw = (Path(where) / JOURNAL_FILE).read_text(encoding="utf-8")
        lines = [json.loads(l) for l in raw.splitlines() if l.strip()]
    except (OSError, ValueError) as e:
        raise JournalUnread(type(e).__name__ + ": " + str(e))
    if not lines or not isinstance(lines[0], dict) \
            or not isinstance(lines[0].get("opened"), str):
        raise JournalUnread("it has no opening line")
    pre, closed = {}, False
    ended = any(isinstance(i, dict) and i.get("closed") is True
                for i in lines[1:])
    for item in lines[1:]:
        if isinstance(item, dict) and item.get("closed") is True:
            closed = True
            continue
        rel = item.get("path") if isinstance(item, dict) else None
        if not isinstance(rel, str) or not rel:
            raise JournalUnread("a line names no path")
        if rel in pre:
            pre[rel].calls += 1
            continue
        if item.get("kind") == "absent":
            pre[rel] = Seen()
            continue
        sha = item.get("sha256")
        data = _read(Path(where) / PRE / str(sha)) \
            if item.get("kind") == FILE else None
        if ended and data is None and item.get("kind") == FILE:
            continue
        if data is None or _sha(data) != sha \
                or not isinstance(item.get("mode"), int):
            raise JournalUnread("no copy of " + rel + " can be read")
        pre[rel] = Seen(FILE, item["mode"], len(data), data=data, state=HELD)
    return Path(lines[0]["opened"]), pre, closed


def interrupted(where):
    """whether the journal folder `where` holds writes no fence ran over:
    there are copies in it and no closing line, or it cannot be read."""
    if not (Path(where) / JOURNAL_FILE).exists():
        return False
    try:
        _, pre, closed = journal_of(where)
    except JournalUnread:
        return True
    return bool(pre) and not closed


def moves_of(before, pre):
    """-> (path, what the journal kept, what it is now) for each journaled
    path that is not what the journal kept, sorted."""
    out = []
    for rel in sorted(pre):
        now = look(before.place / rel)
        if not same(pre[rel], now):
            out.append((rel, pre[rel], now))
    return out


def undo(where, folder=None, start=None, why=CUT_OFF, head_moved=False):
    """-> Fenced for the journal folder `where` of a retro whose fence never
    ran: each path its tools wrote put back as the journal kept it, what
    is there saved first under `folder`, said with `why`. a path changed
    after the journal's last line, past the slack of the last write, is
    left as found, and so is every path when `head_moved`, each named in
    one line: the change may be the operator's."""
    fenced = Fenced()
    fenced.folder = folder
    try:
        place, pre, _ = journal_of(where)
        before = Before(place, start=start, listed=False)
        last = os.stat(str(Path(where) / JOURNAL_FILE)).st_mtime_ns \
            + int(LAST_WRITE_SLACK * 1e9)
    except (JournalUnread, OSError, ValueError) as e:
        fenced.note = JOURNAL_UNREAD + str(e)
        return fenced
    before.seen.update(pre)
    before.journaled = set(pre)
    moved, later = [], []
    for rel, was, now in moves_of(before, pre):
        if head_moved or (now.mtime or 0) > last:
            later.append(rel)
            try:
                kind = class_of(before, rel)[0]
            except Exception:
                kind = PRODUCT
            leave(entry_of(fenced, before, rel, was, now, kind),
                  HEAD_MOVED if head_moved else LATER_WORK)
        else:
            moved.append((rel, was, now))
    if later:
        fenced.note = LEFT_LATER.format(", ".join(later))
    failed(fenced, before, moved, why)
    return fenced


def unmatched(called, denied, pre, spelt):
    """-> the paths of the retro's own edit-tool calls that neither its
    journal nor one of its hook's refusals accounts for, each refusal
    standing for one call."""
    def key(rel):
        return spelt.get(os.path.normcase(rel), rel)
    refused = [key(r) for r in denied or ()]
    out = []
    for rel in map(key, called or ()):
        if rel in pre or rel in out:
            continue
        if rel in refused:
            refused.remove(rel)
            continue
        out.append(rel)
    return out


def written_first(before, pre, called, denied, spelt):
    """-> {path: what the fence first read of it} for each journaled path
    the retro's own calls wrote more times (refusals taken away) than its
    hook let a call through, whose journaled copy is not that first read:
    the journal keeps a path's copy at the first call its hook saw, so a
    write before it whose hook did not run left the retro's own bytes
    there. a path the first read did not list, under no folder it listed
    as one path, was absent."""
    def key(rel):
        return spelt.get(os.path.normcase(rel), rel)
    count = {}
    for rel in called or ():
        count[key(rel)] = count.get(key(rel), 0) + 1
    for rel in denied or ():
        count[key(rel)] = count.get(key(rel), 0) - 1
    out = {}
    for rel, kept in pre.items():
        if count.get(rel, 0) <= getattr(kept, "calls", 1):
            continue
        first = before.seen.get(rel)
        if first is None and not any(rel.startswith(p + "/")
                                     for p in before.seen):
            first = Seen()
        if first is not None and first.state in (HELD, ABSENT) \
                and not same(first, kept):
            out[rel] = first
    return out


def said_too(fenced, line):
    fenced.note = "; ".join(n for n in (fenced.note, line) if n)


def journaled(fenced, before, where, cap, refuse, tests, explained, record,
              called=None, denied=None):
    """hold what the journal `where` says the retro's tools wrote, each path
    from its journaled copy; put back from `before` a path the retro's own
    edit-tool call wrote that the journal never saw (`called`, `denied`:
    `hold`), said on the head; say any other path that moved as another
    writer's, never touched. with no whole read of the place (none could be
    made, or it is over the total), the journal alone is held and every
    test edit put back."""
    names = [i["path"] for i in (explained or (None, ""))[0] or ()]
    try:
        place, pre, _ = journal_of(where)
    except JournalUnread as e:
        why = JOURNAL_UNREAD + str(e)
        if before is None or before.over:
            fenced.note = why
            return
        try:
            moved = before.moved(names)
        except Exception:
            moved = before.compare(names=names)
        failed(fenced, before, moved, why)
        return
    whole = before is not None and not before.over
    if before is not None and before.over:
        fenced.note = JOURNAL_ONLY.format(max(1, before.over >> 20))
    elif before is None:
        fenced.note = NOT_KEPT
        try:
            before = Before(place, start=getattr(tests, "start", None),
                            listed=False)
        except (OSError, ValueError) as e:
            fenced.note = JOURNAL_UNREAD + type(e).__name__ + ": " + str(e)
            return
    if not whole:
        tests = None
    spelt = dict((os.path.normcase(r), r) for r in before.seen)
    pre = dict((spelt.get(os.path.normcase(r), r), s) for r, s in pre.items())
    if whole:
        pre.update(written_first(before, pre, called, denied, spelt))
    before.seen.update(pre)
    before.journaled = set(pre)
    others = []
    if whole:
        try:
            others = [m for m in before.moved(names) if m[0] not in pre]
        except Exception as e:
            fenced.note = NOT_SAID + type(e).__name__ + ": " + str(e)
    wrote = moves_of(before, pre)
    unseen = unmatched(called, denied, pre, spelt)
    try:
        back = []
        for rel, was, now in others:
            entry = entry_of(fenced, before, rel, was, now,
                             class_of(before, rel)[0])
            if rel in unseen:
                back.append(rel)
                restore(fenced, before, entry, UNSEEN)
            else:
                leave(entry, NOT_JOURNALED)
        rest = [rel for rel in unseen if rel not in back]
        if back:
            said_too(fenced, UNSEEN_HEAD.format(len(back), ", ".join(back)))
        if rest:
            said_too(fenced, (UNSEEN_NOT_LISTED if whole else UNSEEN_NO_COPY)
                     .format(len(rest), ", ".join(rest)))
        held(fenced, before, wrote, cap, refuse, tests, explained, record,
             first=wrote + others)
    except Exception as e:
        failed(fenced, before, moves_of(before, pre), FAULT + type(e).__name__
               + ": " + str(e))


def unheld(before):
    """-> (the paths, absolute, of the files the fence holds no copy of,
    the ones git ignores and git's own left to the hook's own checks; the
    paths of the folders git lists as
    one path and of the links to a folder) for the edit tools' hook to
    refuse before the retro's call; ((), ()) for no Before."""
    if before is None:
        return (), ()
    keep, whole = [], []
    for rel, seen in sorted(before.seen.items()):
        if rel in before.ignored or rel in before.control:
            continue
        path = str(before.place / rel)
        if seen.kind == FOLDER or (seen.kind == LINK
                                   and os.path.isdir(path)):
            whole.append(path)
        elif seen.state == UNHELD:
            keep.append(path)
    return tuple(keep), tuple(whole)


def again(fenced, before, moved):
    """read the place again after the test gate ran the tests the retro
    left: a path that moved since the first read is put back as it was
    before the go, and so is every test edit still kept."""
    first = dict((rel, now) for rel, _, now in moved)
    entries = dict((e["path"], e) for e in fenced.entries)

    def moved_since(rel, was, now):
        if rel not in first:
            return True
        if entries.get(rel, {}).get("mode") and now.mode == was.mode \
                and data_of(now) == data_of(first[rel]):
            return False
        return not same(first[rel], now)
    later = [(rel, was, now) for rel, was, now in before.moved()
             if moved_since(rel, was, now)]
    if not later:
        return
    why = TESTS_CHANGED.format(later[0][0])
    for rel, was, now in later:
        entry = entries.get(rel)
        if entry is None:
            entry = entry_of(fenced, before, rel, was, now,
                             class_of(before, rel)[0])
        left = left_as_is(before, rel, was, now)
        if left:
            leave(entry, left)
        elif entry["gate"] != LEFT:
            restore(fenced, before, entry, why)
    for entry in fenced.entries:
        if entry["class"] == TEST and entry["gate"] == KEPT:
            restore(fenced, before, entry, why)


def entry_of(fenced, before, rel, was, now, kind):
    old, new = data_of(was), data_of(now)
    added, removed = counts(old, new)
    entry = {"path": rel, "class": kind, "added": added, "removed": removed,
             "before": _sha(old), "after": _sha(new), "gate": KEPT,
             "why": ""}
    fenced.was[rel], fenced.has[rel] = old, new
    fenced.entries.append(entry)
    return entry


def left_as_is(before, rel, was, now):
    """-> why a change at `rel` is left as the go left it, "" when the
    fence held what was there."""
    if rel in before.journaled:
        return ""
    if rel in before.ignored:
        return IGNORED
    if was.state != UNHELD:
        return ""
    if now.kind is None:
        return UNKEPT
    return NOT_HELD.format(was.why)


def failed(fenced, before, moved, why):
    """put back every change the fence had not yet put back."""
    entries = dict((e["path"], e) for e in fenced.entries)
    for rel, was, now in moved:
        entry = entries.get(rel)
        if entry is None:
            try:
                kind = class_of(before, rel)[0]
            except Exception:
                kind = PRODUCT
            entry = entry_of(fenced, before, rel, was, now, kind)
            left = left_as_is(before, rel, was, now)
            if left:
                leave(entry, left)
        if entry["gate"] == KEPT:
            restore(fenced, before, entry, why)


def put_back_above(fenced, rel):
    """-> the path above `rel` whose entry was put back, "" for none: what
    the retro wrote under it went with the folder it was put back over."""
    done = set(e["path"] for e in fenced.entries if e["gate"] == RESTORED)
    parts = rel.split("/")[:-1]
    for n in range(1, len(parts) + 1):
        if "/".join(parts[:n]) in done:
            return "/".join(parts[:n])
    return ""


def held(fenced, before, moved, cap, refuse, tests, explained, record,
         first=None):
    for rel, was, now in moved:
        kind, why = class_of(before, rel)
        if kind == TEST and tests is not None:
            why = ""
        entry = entry_of(fenced, before, rel, was, now, kind)
        old, new = fenced.was[rel], fenced.has[rel]
        left = left_as_is(before, rel, was, now)
        if left:
            leave(entry, left)
            continue
        above = put_back_above(fenced, rel)
        if above:
            restore(fenced, before, entry, INSIDE.format(above))
            continue
        if was.kind is None and now.kind == FOLDER:
            leave(entry, NEW_FOLDER)
            continue
        if kind == INSTRUCTION and new is not None and not \
                factsguard.secret_in("\n".join(added_lines(old, new))):
            fenced.proposed[rel] = new
        if kind == SPEC and old is not None and new is not None:
            line = first_change(old, new)
            if line is not None and line[1].strip():
                fenced.stale.append({
                    "at": rel + ":" + str(line[0]), "line": line[1].strip(),
                    "proposed": line[2].strip(), "quoted": True,
                    "by": "the retro, after the run"})
        if refuse:
            why = refuse
        elif LINK in (was.kind, now.kind):
            why = why or A_LINK
        elif now.kind in (FOLDER, OTHER):
            why = why or NOT_REGULAR
        elif now.kind is None:
            why = why or GONE
        elif now.state == UNHELD:
            why = TOO_LARGE if now.why == TOO_LARGE else UNREAD
        elif not why and was.kind == FILE and was.mode != now.mode \
                and old == new:
            why = MODE
        elif not why:
            secret = factsguard.secret_in("\n".join(added_lines(old, new)))
            if secret:
                why = SECRET + secret
            elif was.kind == FILE and was.mode != now.mode:
                try:
                    mode_back(before.place / rel, was.mode)
                    entry["mode"] = MODE_BACK
                except OSError as e:
                    why = MODE + "; " + type(e).__name__ + ": " + str(e)
        if why:
            restore(fenced, before, entry, why)
    if explained is not None:
        join(fenced, before, explained, record)
    if tests is not None:
        hold_tests(fenced, before, tests)
        again(fenced, before, moved if first is None else first)
    kept = sorted(fenced.kept(), key=lambda e: (e["class"] != NOTE,
                                                e["path"]))
    for entry in kept[cap:]:
        restore(fenced, before, entry, "over the cap of " + str(cap)
                + " files a run's retro may change")
