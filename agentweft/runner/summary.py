"""what a run hands to a person: runs/<run id>/handoff.md, on every end.

finished, parked, a failed gate, the budget, an outage, a crash: each leaves
the same file, and it is the last thing the run prints. it answers what the
person asks, in the order they ask it: what came of it, what they have to do,
what the steps assumed and doubt, what changed, what was tested and how, what
a ruling is owed on, what was not verified, what the next session must keep,
and what the run was.

two kinds of line go into it and they are kept apart. what the steps said
comes from their HANDOFF blocks and their labelled lines, under the step's
own name. what the runner knows - the files that changed, the commits, the
gate results and their commands, the red-first proof, the rulings on record,
the spend - comes from git, the gate record and the budget, and never from a
step's text. a claim a step made about a command is marked with whether its
transcript shows it.

this is the one writer of an ended run's handoff.md; while the run works,
`underway` keeps a short head of its own there. `orchestrate/park.py` contributes the
"needs the operator" section when the run is waiting for someone.
"""
import codecs
import hashlib
import json
import os
import re
import shlex
import subprocess
from pathlib import Path

from agentweft.flow.spec import lead_of, step_id
from agentweft.guardrails.redact import redact
from agentweft.guardrails.snapshot import TEST_PATH, is_test  # noqa: F401
from agentweft.guardrails import suitegates
from agentweft.guardrails.suitegates import NOT_SHOWN, READ
from agentweft.guardrails.snapshot import is_runners
from agentweft.guardrails.snapshot import is_spec as spec_path
from agentweft.guardrails.snapshot import test_ids
from agentweft.guardrails import (budget, skips, snapshot, specfiles,
                                  starttests, testedits)
from agentweft.guardrails.gates import base
from agentweft.providers.route import FELL, OWN_MODEL

from . import (besides, fate, front, handoff, investigate, lead, leftred, manifest, prompts,
               ruling, stops, trace, undone, verbs, wouldpass)

FILE = "handoff.md"
NEEDS = "## needs the operator"
WAS_NEEDS = "## needs you"

JUDGING = ("reviewer", "verify", "judge")

AUTHORITY = re.compile(r"\b(user-directed|user-approved|session-settled"
                       r"|as agreed|as discussed|per the user|the user wants"
                       r"|the (?:user|lead|owner|maintainer|reviewer|team)"
                       r" (?:has |had )?(?:approved|ruled|agreed|decided))\b",
                       re.I)
NEGATED = re.compile(r"\b(not|never|no|nobody|without)\W+(\w+\W+){0,2}$",
                     re.I)


def _git(place, *args):
    from agentweft.guardrails import owngit

    try:
        r = subprocess.run(owngit.argv("-C", str(place), *args),
                           capture_output=True, encoding="utf-8",
                           errors="replace", env=owngit.env())
    except (FileNotFoundError, OSError):
        return None
    return r.stdout if r.returncode == 0 else None


def _diff(place, *args):
    """-> what `git diff` prints for `args`, None when git fails: paths under
    `a/` and `b/`, from the top of the repo and never quoted, whatever the
    person's own git config says of a diff. git has no one switch for that,
    so each setting that changes the reading is given its default here."""
    return _git(place, "-c", "core.quotepath=false", "-c",
                "diff.relative=false", "-c", "diff.autoRefreshIndex=true",
                "-c", "diff.ignoreSubmodules=untracked", "diff", "--no-color",
                "--no-ext-diff", "--no-textconv", "--src-prefix=a/",
                "--dst-prefix=b/", "--inter-hunk-context=0",
                "--diff-algorithm=default", "--indent-heuristic",
                "--find-renames", "-l1000", "--submodule=short", *args)


def cause(line):
    """`CAUSE: <where> - <why>` as a sentence that starts in lower case."""
    return "cause" + line[5:] if line.upper().startswith("CAUSE") else line


def did_of(passes, role):
    """every DID line the role handed over, first pass first, no repeats:
    a step sent back and run again did its work in two accounts."""
    out = []
    for p in passes:
        if p["role"] == role and _present(p["block"]):
            out.extend(i for i in p["block"]["did"] if i not in out)
    return out


def is_spec(path, root=None, place=None):
    """whether a path from the top of the repo is a spec file, read from the
    top of the place (`snapshot.is_spec`)."""
    if root is not None and place is not None:
        try:
            path = (Path(root) / path).resolve().relative_to(
                Path(place).resolve()).as_posix()
        except ValueError:
            return False
    return spec_path(path)


def is_test_file(path, root=None, place=None):
    """whether a path from the top of the repo is a test file
    (`snapshot.is_test`) and not one the runner itself writes in the place
    (`snapshot.is_runners`), read from the top of the place."""
    if not is_test(path):
        return False
    if root is not None and place is not None:
        try:
            path = (Path(root) / path).resolve().relative_to(
                Path(place).resolve()).as_posix()
        except ValueError:
            return True
    return not is_runners(path)


def _numstat(text):
    out = []
    for line in (text or "").split("\n"):
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        a = int(parts[0]) if parts[0].isdigit() else 0
        d = int(parts[1]) if parts[1].isdigit() else 0
        out.append((parts[-1], a, d))
    return out


HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def hunk_of(line):
    """-> (how many lines the hunk takes out, the first it adds, how many it
    adds) of a hunk's header."""
    return tuple(int(n or 1) for n in HUNK.match(line).groups())


def diff_lines(text):
    """-> (path, line) for each file of a `git diff --unified=0`, the line ""
    where it begins, then each hunk's header and each line it adds or takes
    out, with its mark. a deleted file is under the path it had."""
    path, old, left = None, None, 0
    for line in (text or "").split("\n"):
        # inside a hunk no line is a header: a comment taken out of sql is
        # `--- ...` there
        if left and line[:1] in ("+", "-"):
            left -= 1
            if path is not None:
                yield path, line
        elif line.startswith("--- "):
            old = _side(line[4:], "a/")
        elif line.startswith("+++ "):
            path = _side(line[4:], "b/") or old
            if path is not None:
                yield path, ""
        elif HUNK.match(line):
            took, _, gave = hunk_of(line)
            left = took + gave
            if path is not None:
                yield path, line


def _side(said, side):
    """-> the path on a `---` or `+++` line of `side`, None for another."""
    # git ends the header with a tab when the path holds a space
    path = _unquote(said) if said[:1] == '"' else said.rstrip("\t")
    return path[len(side):] if path.startswith(side) else None


def _unquote(path):
    """-> a path as git printed it on a diff's header, unquoted: a name git
    quotes holds its `"`, `\\`, tab and other such letters escaped, each
    byte not printable as `\\<octal>`."""
    path = path.strip()
    if len(path) > 1 and path[0] == path[-1] == '"':
        path = codecs.escape_decode(path[1:-1].encode("utf-8"))[0].decode(
            "utf-8", "replace")
    return path


def _ranges(text):
    """-> {path: "2, 5-7"} for a `git diff --unified=0`: the lines each file
    holds now that the diff added or changed, and where lines were only
    taken out."""
    out = {}
    for path, line in diff_lines(text):
        out.setdefault(path, [])
        if line[:1] == "@":
            _, first, many = hunk_of(line)
            if many == 0:
                out[path].append("removed after " + str(first))
            elif many == 1:
                out[path].append(str(first))
            else:
                out[path].append(str(first) + "-" + str(first + many - 1))
    return dict((p, ", ".join(r)) for p, r in out.items())


NAME = re.compile(r"[A-Za-z_]\w*")


def _touched(text):
    """-> {path: [name]} for a `git diff --unified=0`: the names on the lines
    each file's change adds or takes out, and in the function git prints on
    each hunk's header."""
    out = {}
    for path, line in diff_lines(text):
        out.setdefault(path, set()).update(NAME.findall(
            line.split("@@", 2)[-1] if line[:1] == "@" else line[1:]))
    return out


def _lines(text):
    return [l.rstrip() for l in (text or "").split("\n") if l.strip()]


def _porcelain(place):
    """-> [(the two status letters, the path now)], each path as it is on
    disk: `-z` leaves a name with a space or a non-ASCII letter unquoted."""
    out = []
    entries = iter((_git(place, "status", "--porcelain", "-z",
                         "--untracked-files=all", "--", ".") or "").split("\0"))
    for entry in entries:
        if len(entry) < 4:
            continue
        out.append((entry[:2], entry[3:]))
        if entry[0] in "RC":
            next(entries, None)
    return out


NOT_DIRTY = "clean when the run started"


class Tree(object):
    """the state of the place when the run started, kept to tell what the
    run changed from what was already there."""

    __slots__ = ("place", "git", "root", "start", "dirty", "was")

    def __init__(self, place):
        self.place = Path(place)
        self.git = False
        self.root = None
        self.start = None
        self.dirty = set()
        self.was = {}
        top = _git(place, "rev-parse", "--show-toplevel")
        if top is None:
            return
        self.git = True
        self.root = Path(top.strip())
        head = _git(place, "rev-parse", "--verify", "--quiet", "HEAD")
        self.start = head.strip() if head else None
        self.dirty = set(p for _, p in _porcelain(place))
        self.was = dict((p, self.bytes_of(p)) for p in self.dirty)

    def bytes_of(self, path):
        """-> the hash of the file's bytes now, None when it cannot be read
        (gone, a folder)."""
        try:
            return hashlib.sha256((self.root / path).read_bytes()).hexdigest()
        except OSError:
            return None

    def seed(self, shot):
        """take a picked-up run's start from its first leg's snapshot `shot`:
        a file dirty now that the run started with clean is the run's
        change, one dirty then is the run's when its bytes moved since, and
        one the runner wrote for an earlier leg's retro (`shot.runner`) is
        the run's when it holds other bytes than those. a snapshot that kept
        no start state (`why`) leaves this leg's own."""
        loose = getattr(shot, "loose", None)
        if not self.git or shot is None or getattr(shot, "why", "") or \
                not isinstance(loose, dict):
            return
        runner = getattr(shot, "runner", None) or {}
        for path in self.dirty:
            self.was[path] = (
                runner[path] if path in runner else NOT_DIRTY
                if path not in loose else shot.sha_at_start(path))

    def edited(self, path):
        """-> True when a file dirty at the run's start holds other bytes
        now: the run's own change on top of what was there."""
        return path in self.was and self.bytes_of(path) != self.was[path]

    def changes(self):
        """-> what is different now, from git: commits since the start, each
        file with its line counts and whether it is committed, uncommitted or
        untracked, and the test and spec files among them. `ranges` holds
        the lines each file's change covers, by (path, how), and `names` the
        names the change touches in each file (`_touched`; every name in an
        untracked one); `status` and `log` are what `git status --short` and
        `git log --oneline <start>..HEAD` print, line for line.
        `test_ids` holds the ids of the tests the run added or changed, by
        file (`written`), and `tests_new` the test files of those the start
        commit did not hold; whether a start test changed is the test-edits
        check's to say (`testedits.verdicts`), never read here.
        `tests_changed` holds only test files the start commit held: one the
        run wrote and committed is none the run started with. an untracked
        file a test run writes on its own (`snapshot.is_litter`) is no change
        of the run's; `status` still prints it as git does."""
        out = {"git": self.git, "start": self.start, "commits": [],
               "files": [], "tests_changed": [], "spec_changed": [],
               "test_ids": {}, "tests_new": [], "ranges": {}, "names": {},
               "status": [], "log": []}
        names = {}
        if not self.git:
            return out
        out["status"] = _lines(_git(self.place, "-c", "core.quotepath=false",
                                    "status", "--short",
                                    "--untracked-files=all", "--", "."))
        if self.start:
            out["log"] = _lines(_git(self.place, "log", "--oneline",
                                     "--no-decorate", self.start + "..HEAD"))
            for line in (_git(self.place, "log", "--format=%h%x09%s",
                              self.start + "..HEAD") or "").split("\n"):
                if "\t" in line:
                    sha, subject = line.split("\t", 1)
                    out["commits"].append((sha, subject))
            for kind, args in (("committed", (self.start, "HEAD")),
                               ("uncommitted", ("HEAD",))):
                diff = _diff(self.place, "--unified=0", *args, "--", ".")
                for path, span in _ranges(diff).items():
                    out["ranges"][(path, kind)] = span
                for path, found in _touched(diff).items():
                    names.setdefault(path, set()).update(found)
        committed = _numstat(_diff(self.place, "--numstat", self.start,
                                   "HEAD", "--", ".") if self.start else "")
        uncommitted = _numstat(_diff(self.place, "--numstat", "HEAD", "--",
                                     ".") if self.start else "")
        listed = _git(self.place, "-c", "core.quotepath=false", "ls-tree",
                      "-r", "--name-only", "--full-tree", self.start) \
            if self.start else None
        # a listing git could not give counts every test file as one the
        # run started with, so a changed one still owes its ruling
        held = set(_lines(listed)) if listed is not None else None
        untracked = []
        for code, path in _porcelain(self.place):
            if code != "??" or snapshot.is_litter(path):
                continue
            try:
                body = (self.root / path).read_bytes()
            except OSError:
                body = b""
            lines = body.count(b"\n")
            names.setdefault(path, set()).update(
                NAME.findall(body.decode("utf-8", "replace")))
            untracked.append((path, lines, 0))
            if lines:
                out["ranges"][(path, "untracked")] = (
                    "1" if lines == 1 else "1-" + str(lines))
        for kind, found in (("committed", committed),
                            ("uncommitted", uncommitted),
                            ("untracked", untracked)):
            for path, a, d in found:
                how = kind
                if kind != "committed" and path in self.dirty:
                    how = kind + ", " + (BY_RUN + ", " if self.edited(path)
                                         else "") + BEFORE_RUN
                out["files"].append((path, a, d, how))
                if kind == "untracked":
                    continue
                if is_test_file(path, self.root, self.place) and (
                        held is None or path in held):
                    out["tests_changed"].append((path, a, d))
                if is_spec(path, self.root, self.place):
                    out["spec_changed"].append((path, a, d))
        for path in sorted(set(f[0] for f in out["files"])):
            read = self.test_read(path)
            if read is None:
                continue
            was, now = read
            ids = written(path, was, now)
            if ids:
                out["test_ids"][path] = ids
                if was is None:
                    out["tests_new"].append(path)
        out["names"] = dict((p, sorted(n)) for p, n in names.items())
        return out

    def test_read(self, path):
        """-> (what a python test file held at the start commit, None when
        it was not there; what it holds now), None for a file not read: not
        a python test, gone, or already modified before the run, which the
        run found as it was on disk, not as committed."""
        if not path.endswith(".py") or path in self.dirty or \
                not is_test_file(path, self.root, self.place):
            return None
        try:
            now = (self.root / path).read_bytes().decode("utf-8", "replace")
        except OSError:
            return None
        return (_git(self.place, "show", self.start + ":" + path)
                if self.start else None), now


def written(path, was, now):
    """-> the ids of the tests in python test source `now` that `was` did not
    hold or held with other code, as pytest names them (`<path>::<test>`);
    every test when `was` is None, the file new; none when either does not
    parse."""
    new = test_ids(now, path)
    old = {} if was is None else test_ids(was, path)
    if new is None or old is None:
        return []
    return [i for i, code in new.items() if old.get(i) != code]


def tests_line(changes, edits=None):
    """-> the handoff's line on the python tests the run wrote: how many it
    added to test files the start commit held, how many went into files the
    run made, how many tests the run started with it changed (the test ids
    the test-edits check's verdicts name, each listed under the rulings),
    and the files; "" when it wrote none. with `edits` None the check's
    verdicts were not read, so the count of changed ones is not said."""
    ids = changes.get("test_ids") or {}
    if not ids:
        return ""
    new = set(changes.get("tests_new") or [])
    old = [i for p, v in ids.items() if p not in new for i in v]
    made = str(sum(len(v) for p, v in ids.items() if p in new))
    files = " / in files " + ", ".join(sorted(ids)) + "."
    if edits is None:
        return ("tests: wrote " + str(len(old)) + " in files the run started"
                " with, whether any it started with changed not read / added "
                + made + " in new files" + files)
    named = set(((r.rel or r.path) + "::" + r.item.partition("::")[2])
                .replace("\\", "/") for r in edits if "::" in r.item)
    ruled = sum(1 for i in old if i in named)
    return ("tests: added " + str(len(old) - ruled) + " to files the run"
            " started with / added " + made + " in new files / changed "
            + str(ruled) + " the run started with" + files)


def tooling_line(changes):
    """-> the handoff's line on the test runner's own files the run changed
    (`snapshot.is_runner_config`: a conftest, a pytest ini or toml file,
    pyproject.toml, setup.cfg, tox.ini or a site hook), which can change
    what every gate ran without a test or the product changing; "" when it
    changed none, or the place is no git checkout (the changed line says
    nothing is recorded there)."""
    files = [f for f in run_files(changes)[0] if snapshot.is_runner_config(f)]
    if not files:
        return ""
    return ("tooling: the run changed " + ", ".join(files) + ", the test"
            " runner's own file" + ("" if len(files) == 1 else "s")
            + ": what the gates ran may differ from the tests as written.")


def off_line(off):
    """-> the handoff's line on the steps the flow declares and its
    `verify: off` took out, so a reader of the passes does not take a
    missing verify step for one that was skipped or cut; "" for none."""
    if not off:
        return ""
    return ("off by the flow: " + ", ".join(off) + " (verify: off), so "
            + ("it" if len(off) == 1 else "they") + " did not run.")


def tree(place):
    return Tree(place)


def _names(decision):
    return (decision.decided + "\n" + decision.why).lower()


def _ruling_for(path, decided):
    """-> the decision that names this path, by its path or its file name.
    a `request:` answer rules nothing, so it is never the one."""
    name = path.rsplit("/", 1)[-1].lower()
    for d in decided:
        if ruling.kind_of(ruling.answered(d)) == ruling.REQUEST:
            continue
        if path.lower() in _names(d) or name in _names(d):
            return d
    return None


def spec_held_by(gates, decided):
    """-> {spec file: [the decisions, in the order the line names them]}
    that a passing spec-files check tied the file's removed or changed lines
    to, read from its line; the last check's say counts."""
    out = {}
    for g in gates or ():
        if not isinstance(g, dict) or g.get("gate") != specfiles.NAME \
                or not g.get("ok"):
            continue
        detail = g.get("detail") or ""
        found = []
        for d in decided:
            at = r":\d+ \(ruling " + re.escape(stamp(d)) + r"[;)]"
            for m in re.finditer(r"(?:^|[\s,:])(\S+?)" + at, detail):
                found.append((m.start(), m.group(1), d))
        if found:
            out = {}
            for _, path, d in sorted(found, key=lambda f: f[0]):
                if d not in out.setdefault(path, []):
                    out[path].append(d)
    return out


def spread_lines(gates):
    """-> [(the ruling's stamp, a, b, ["path:line"])] for the spec lines the
    last passing spec-files check let change by the replacement the ruled
    lines made (`specfiles.replaced_lines`), [] for none."""
    out = []
    for g in gates or ():
        if isinstance(g, dict) and g.get("gate") == specfiles.NAME \
                and g.get("ok"):
            out = specfiles.replaced_lines(g.get("detail") or "")
    return out


def stamp(d):
    return d.at.strftime(stops.STAMP) + " " + d.decided


QUESTION_SAID = 160


def stamp_and_question(d):
    """-> `stamp` of a ruling with the question it was asked, on one line and
    cut to QUESTION_SAID, or the run it was asked in when that says no
    question; the stamp alone for an entry that answers none."""
    found = ruling.settled(d)
    if not found:
        return stamp(d)
    said = stops.flat(front.asked_point(found[1])["text"])
    if len(said) > QUESTION_SAID:
        said = said[:QUESTION_SAID].rstrip() + "..."
    return stamp(d) + (" (asked: " + said + ")" if said
                       else " (asked in " + found[0] + ")")


def ruled_by(edits, decided):
    """-> [(test id or file, the entry of `decided`)] for each start test
    change the test-edits check's verdicts say a ruling covers, the entry
    found by its stamp."""
    by = dict((stamp(d), d) for d in decided or ())
    return [(r.item, by[stamp(r.by)]) for r in edits or ()
            if r.verdict == testedits.RULED and r.by is not None
            and stamp(r.by) in by]


def _joined(row, counted):
    """-> the `(a, d)` git counted for the file of `row` (a row of
    `testedits.verdicts`), or None: joined on the row's path from the top
    of the repo, as git names it, whole."""
    path = (row.rel or row.path).replace("\\", "/")
    for p, a, d in counted:
        if p.replace("\\", "/") == path:
            return a, d
    return None


def edits_owed(edits):
    """-> the rows of `testedits.verdicts` no ruling covers."""
    return [r for r in edits or () if r.verdict == testedits.OWED]


def edit_line(row, counted=(), loose=()):
    """-> the head's rulings line for one row of `testedits.verdicts`.
    `loose` holds the files already modified before the run, by git's path:
    git's count for one is not the run's alone, so it is not printed."""
    row = row._replace(path=row.path.replace("\\", "/"),
                       item=row.item.replace("\\", "/"))
    n = _joined(row, counted)
    plus = " +" + str(n[0]) + " -" + str(n[1]) if n else ""
    if _joined(row, [(p, 0, 0) for p in loose]):
        plus = " (" + BEFORE_RUN + ")"
    if row.verdict == testedits.GAINED:
        python = row.path.endswith(".py")
        word = "test" if python else "line"
        added = (str(row.n) + " " + word + ("" if row.n == 1 else "s")
                 if row.n else "no " + word) + " added"
        return ("- start test " + row.path + plus + ": " + added + "; every "
                + word + " it started with "
                + ("and the code they share read as they were" if python
                   else "read as it was")
                + " (" + testedits.NAME + "), no ruling needed")
    if row.verdict == testedits.CARRIED:
        return ("- start test " + row.path + ": " + testedits.PASSED + " ("
                + testedits.NAME + ")" + (
                    testedits.let_said(row.let) if row.let
                    else ", no ruling needed" if row.let is not None
                    else "; whether a ruling let it change is not kept"))
    if row.verdict == testedits.EXTENDED:
        return ("- start test " + row.item + ": extended by " + str(row.n)
                + " case" + ("" if row.n == 1 else "s") + ", every case it"
                " had kept with its id (" + testedits.NAME + "), no ruling"
                " needed")
    if row.verdict == testedits.RULED:
        return ("- start test " + row.item + " <- ruling " + stamp(row.by)
                + (" (" + testedits.said_on(row.cite) + ")" if row.cite
                   else ""))
    return ("- start test " + row.item + " (" + row.how + ") <- UNRULED: no"
            " ruling covers it")


def rulings(changes, decided, spec_files=None, gates=(), edits=None):
    """the lines a person owes a ruling on, or that one already covers.

    the start tests print the test-edits check's own verdicts, `edits`
    (`testedits.verdicts`, read on the tree the run leaves): a change a
    ruling covers names it, one none covers says UNRULED, a file that only
    gained tests and a start test that only gained parametrize cases need
    none and say so. with `edits` None (no start snapshot, the read raised,
    a rebuild from the record) a changed start test file is said not read,
    never as needing no ruling; a file git counts under a test folder that
    no verdict names (data, a file the snapshot did not hold) is said not
    read by the check. a spec file (`TASK.md`, `SPEC*.md` or under
    `docs/spec*`, from the top of the place) changed at all names the
    ruling a passing spec-files check tied its lines to (`spec_held_by`),
    else the entry that names it, never a `request:` one, or says UNRULED,
    and needs none with lines added and none removed when `spec_files` is
    `additions`, the flow's rule that allows exactly that.
    """
    out = []
    tied = spec_held_by(gates, decided)
    counted = list(changes.get("tests_changed") or [])
    if edits is None:
        if counted:
            out.append("- test files the run started with changed ("
                       + ", ".join(p for p, _, _ in counted) + "): the "
                       + testedits.NAME + " check did not read them at the"
                       " end, so whether a ruling is owed is not said")
    else:
        loose = [f[0] for f in changes.get("files") or ()
                 if len(f) > 3 and BEFORE_RUN in (f[3] or "")]
        out.extend(edit_line(r, counted, loose) for r in edits)
        for p, a, d in counted:
            if any(_joined(r, [(p, 0, 0)]) for r in edits):
                continue
            if p in loose and testedits.reads(p):
                out.append("- start test " + p + " (" + BEFORE_RUN + "):"
                           " as the run found it (" + testedits.NAME
                           + "), no ruling needed")
                continue
            out.append("- " + p + " +" + str(a) + " -" + str(d) + ": under"
                       " a test folder, not read by the " + testedits.NAME
                       + " check")
    for path, a, d in changes.get("spec_changed", []):
        line = "- spec " + path + " +" + str(a) + " -" + str(d)
        if d == 0 and spec_files == specfiles.ADDITIONS:
            out.append(line + ", lines added only, which spec_files: "
                       + specfiles.ADDITIONS + " allows, no ruling needed")
            continue
        if tied.get(path):
            out.extend(line + " <- ruling " + stamp(by) for by in tied[path])
            continue
        found = _ruling_for(path, decided)
        out.append(line
                   + (" <- ruling " + stamp(found) if found else
                      " <- UNRULED: the spec text changed, and no entry in"
                      " decisions.md names it"))
    return out


def authority(blocks, decided_in_run):
    """a step that claims an agreement, an approval or a ruling with none on
    record in this run. `blocks` is [(role, block)]."""
    if decided_in_run:
        return []
    out = []
    for role, block in blocks:
        if block.get("state") not in (handoff.PRESENT, handoff.PARTIAL):
            continue
        for _, key in handoff.SECTIONS:
            for item in block.get(key) or []:
                text = item["claim"] if isinstance(item, dict) else item
                m = AUTHORITY.search(text)
                if m and not NEGATED.search(text[:m.start()]):
                    out.append(role + ': "' + m.group(1) + '" - ' + text)
    return out


def ids_of(results, gate, nth):
    """-> the tests the `nth` result of `gate` in `results` ran
    (`Result.ids`), [] for none and for a record kept before it held them."""
    mine = [r for r in results or () if (
        r.get("gate") if isinstance(r, dict) else r.gate) == gate]
    if nth >= len(mine):
        return []
    r = mine[nth]
    return list((r.get("ids") if isinstance(r, dict) else r.ids) or [])


def gate_commands(fm, step, output, results=()):
    """-> the command behind each gate the flow declares on `step`, in
    declaration order, "" for a gate that runs nothing. `results` is what
    those gates gave: a red-test gate's names the tests that ran, and one
    kept with none is read off the answer `output`."""
    from agentweft.guardrails import suitegates
    from agentweft.guardrails.gates.redtest_gate import named_test

    for s in fm.steps:
        if step_id(s) != step:
            continue
        out, nth = [], {}
        for g in (s.get("gates") or []):
            cmd = g.get("command")
            at = nth[g.get("gate")] = nth.get(g.get("gate"), -1) + 1
            if any(s.folder for s in suitegates.every_of(cmd)) \
                    or len(suitegates.every_of(cmd)) > 1:
                cmd = suitegates.shown(cmd, [] if g.get("gate") == "red-first"
                                       else ids_of(results, g.get("gate"), at))
            elif isinstance(cmd, (list, tuple)) and g.get("gate") == "red-first":
                # it runs every new test, so no one name stands for it
                cmd = " ".join(str(a) for a in cmd)
            elif isinstance(cmd, (list, tuple)):
                named = " ".join(ids_of(results, g.get("gate"), at)) or (
                    suitegates.on_line(output) if suitegates.of(cmd)
                    else named_test(output or ""))
                cmd = " ".join(named if a == "{test}" and named else str(a)
                               for a in cmd)
            out.append(cmd if isinstance(cmd, str) else "")
        return out
    return []


def gate_names(fm, step):
    """-> the name of each gate the flow declares on `step`, in declaration
    order, the order gate_commands keeps."""
    for s in fm.steps:
        if step_id(s) == step:
            return [g.get("gate") for g in (s.get("gates") or [])]
    return []


def _gates(results, commands, names):
    """-> each result kept with the command of the gate it came from: the
    nth result of a gate name gets the nth declared gate of that name's
    command, and a check the runner made itself gets none."""
    out = []
    taken = {}
    for g in results or []:
        if isinstance(g, dict):
            gate, ok, detail = g.get("gate"), g.get("ok"), g.get("detail")
            unsure = g.get("unproven") or []
            tests = g.get("tests")
            skipped = g.get("skipped")
            issue = g.get("issue")
            would = g.get("would")
        else:
            gate, ok, detail = g.gate, g.ok, g.detail
            unsure = g.unproven
            tests = getattr(g, "tests", None)
            skipped = getattr(g, "skipped", False)
            issue = trace.issue_of(g)
            would = getattr(g, "would", ())
        nth = taken.get(gate, 0)
        taken[gate] = nth + 1
        at = [i for i, name in enumerate(names) if name == gate]
        kept = {"gate": gate, "ok": bool(ok), "detail": detail or "",
                "command": commands[at[nth]] if nth < len(at)
                and at[nth] < len(commands) else "",
                "tests": tests, "skipped": bool(skipped)}
        if unsure:
            kept["unproven"] = list(unsure)
        if issue:
            kept["issue"] = issue
        if would:
            kept["would"] = list(would)
        out.append(kept)
    return out


def unproven(passes):
    """-> (step, line) for every check a passing gate recorded as unproven,
    once each when a step sent back ran again and said the same."""
    out = []
    for p in passes:
        for g in p["gates"]:
            for line in (g.get("unproven", []) if g["ok"] else []):
                if (at(p), line) not in out:
                    out.append((at(p), line))
    return out


def outcome(stopped, unsure=(), part=()):
    """-> the run's one outcome (`stops.OUTCOMES`, or `done` / `done in
    part` with the count of checks nobody could decide). `part` is the work
    the run left undone (`undone.items`)."""
    if stopped:
        return stops.outcome(stopped["cause"])
    return stops.done(len(unsure), bool(part))


def redo_why(said):
    for line in handoff.without(said or "").split("\n"):
        if line.strip() and not line.strip().upper().startswith("VERDICT:"):
            return line.strip()
    return ""


def a_pass(step, role, seconds, block, gates, ungated, outcome, said,
           facts=None, writes="", case=None, went_on="", leads=False,
           struck=None):
    """one pass of one step, the shape `build` reads. `facts` is what its
    steps.jsonl line holds for the retro and the files its transcript shows
    it read (`facts_of`); `writes` is what the flow says the step writes
    (`writes_of`); `case` is the case a reviewer routed to it, as its line
    keeps it (`wouldpass.held`), None for a pass that added none. `ruled` is
    the DECIDED line of a lead's pass whose decision the runner put on
    record (outcome `decided`), "" for any other pass, `answers` a lead's
    numbered answers to findings on a pass the runner did not hold (outcome
    `overruled` or `escalated`, `lead.finding_answers`), and `would` its
    WOULD PASS and CATCH lines (`wouldpass.read`). `went_on` is the question
    the run went on past, the pass's work green, "" when there was none.
    `leads` says the pass is the flow's lead's, whose work is the plan.
    `struck` is what of a reviewer's redo the runner struck as fixes it
    handed in (`gating.struck_of`), kept only when there is some."""
    ruled = lead.read(said)[0] or lead.all_decided(said) \
        if outcome == "decided" else None
    out = {"step": step, "role": role, "seconds": seconds, "writes": writes,
            "block": block if isinstance(block, dict) else handoff.empty(),
            "gates": gates, "ungated": ungated, "outcome": outcome,
            "verbs": verbs.parse(said), "asks": verbs.every_needs(said),
            "ruled": ruled or "",
            "answers": lead.finding_answers(said)
            if outcome in ("overruled", "escalated") else {},
            "would": wouldpass.read(said),
            "redo_why": redo_why(said) if outcome == "redo" else "",
            "facts": facts or {}, "case": case, "went_on": went_on or "",
            "lead": bool(leads)}
    if struck:
        out["struck"] = struck
    return out


def struck_lines(passes):
    """-> a line for each fix the runner had handed in that a reviewer's
    redo names, and struck."""
    from .gating import names_said

    out = []
    for p in passes:
        for s in p.get("struck") or ():
            if not isinstance(s, dict):
                continue
            out.append(names_said(p["step"], str(s.get("fact")),
                                  s.get("at") or "", str(s.get("to"))))
    return out


RETRO = ("cost", "cost_from", "cached", "retries", "background_killed",
         "shell_writes_denied", "shell_trap_recoveries", "won", "fallback",
         "thinking", "effort", "calls", "written_again")


def fallen(passes):
    """-> a line for each pass another model answered after the provider's
    fallback, and what the runner held back of it, if anything."""
    out = []
    for p in passes:
        facts = p.get("facts") or {}
        fell = facts.get("fallback")
        if isinstance(fell, dict) and fell.get("answered_by"):
            out.append("- " + trace.switched_said(at(p), fell)
                       + ("; " + fell["held"] if fell.get("held") else ""))
        for e in facts.get("served") or ():
            if isinstance(e, dict) and e.get("answered_by") and (
                    e.get("kind") != "provider-fallback" or not fell):
                out.append("- " + trace.served_said(at(p), e))
    return out


def read_of(sessions, root=None, earlier=None):
    """-> [(path, range)] the sessions' transcripts show read, None when not
    one of them has a transcript. `earlier` is the session a carried-on pass
    went on from, whose reads are not this pass's."""
    out = None
    for session in sessions:
        found = handoff.reads(session, root, earlier)
        if found is not None:
            out = (out or []) + found
    return out


def searched_of(sessions, root=None, earlier=None):
    """-> the files the sessions' searches covered or whose patch they printed
    (`handoff.searches`), None when not one of them has a transcript."""
    out = None
    for session in sessions:
        found = handoff.searches(session, root, earlier)
        if found is not None:
            out = (out or []) + [p for p in found if p not in (out or [])]
    return out


def shell_of(sessions, folder):
    """-> the files of the place the sessions' shell commands name to a
    reader, as the shell-read hook kept them in the run folder `folder`, each
    once; a command it refused read nothing, and a whole folder is no file."""
    from agentweft.guardrails import shellwrite

    out = []
    for kept in shellwrite.read_refusals(folder, sessions) if folder else ():
        for path in kept.get("paths") or () if kept.get("observed") else ():
            if isinstance(path, str) and path != "." and path not in out:
                out.append(path)
    return out


def facts_of(line, root=None, folder=None):
    """-> a pass's facts from its steps.jsonl line: the retro's fields, and
    what its sessions read and searched, from `root` when the path is under
    it, and, from the run folder `folder`, what their shell commands name."""
    out = dict((k, line.get(k)) for k in RETRO)
    if out["won"] is None:
        out["won"] = trace.won(line.get("outcome"), line.get("cause"),
                               line.get("gates"), line.get("to"))
    sessions = [line["session"]] if line.get("session") else []
    sessions.extend(t["session"] for t in (line.get("tasks") or [])
                    if isinstance(t, dict) and t.get("session"))
    out["read"] = read_of(sessions, root, line.get("continued"))
    out["searched"] = searched_of(sessions, root, line.get("continued"))
    out["shell"] = shell_of(sessions, folder)
    out["conformance"] = line.get("conformance") or []
    out["past_end"] = line.get("past_end") or []
    if isinstance(line.get("found"), list):
        out["found"] = line["found"]
    if isinstance(line.get("touched"), list):
        out["touched"] = line["touched"]
    if isinstance(line.get("found_ruled"), list):
        out["found_ruled"] = line["found_ruled"]
    if isinstance(line.get("changed"), bool):
        out["changed"] = line["changed"]
    if isinstance(line.get("folded"), list):
        out["folded"] = line["folded"]
    if line.get("served"):
        out["served"] = line["served"]
    out["checked"] = line.get("checked")
    out["checked_said"] = line.get("checked_said")
    if line.get("cap_pass"):
        out["cap_pass"] = True
    held = stops.park_of(line)
    if held:
        out["held_by"] = held[0]
    out["prevented"] = [g.get("gate") or "a gate" for g in line.get("gates")
                        or [] if isinstance(g, dict) and g.get("prevented")]
    if line.get("prevented"):
        out["prevented"].append("police")
    kept = line.get("facts")
    out["kept_facts"] = kept if isinstance(kept, dict) else None
    where = line.get("where_from")
    if isinstance(where, dict) and FELL in str(where.get("tier") or ""):
        out["fell"] = (line.get("tier"), where["tier"])
    return out


def checked(passes):
    """-> (pass, line) for every fact check a pass's change set off, in
    the order they ran."""
    return [(p, c) for p in passes
            for c in (p.get("facts") or {}).get("conformance") or []]


def check_left(passes):
    """-> the view's lines for each fact whose last check in the run did
    not hold: broken, or could not run."""
    last = {}
    for p, c in checked(passes):
        last[c.get("fact")] = (p, c)
    out = []
    for p, c in last.values():
        where = c.get("fact", "") + " on " + ", ".join(c.get("scope") or [])
        if c.get("result") == "broken":
            out.append(where + ", broken by " + at(p) + ": "
                       + c.get("claim", ""))
        elif c.get("result") == "could not run":
            out.append(where + ", its check could not run after " + at(p)
                       + ": " + c.get("said", ""))
    return out


def conventions_broken(passes):
    """-> the head's items for each fact whose last check in the run read
    broken (`front.broken_lines`): the line it matched, or its scope when it
    matched none, and the steps of the run that write that file."""
    from .gating import breach_at, breach_writes

    last = {}
    for p, c in checked(passes):
        last[c.get("fact")] = c
    out = []
    for fact, c in last.items():
        if c.get("result") != "broken":
            continue
        at = breach_at(c)
        kind = breach_writes(c)
        owners = []
        for p in passes:
            if p.get("writes") == kind and p["step"] not in owners:
                owners.append(p["step"])
        out.append({"fact": fact, "scope": ", ".join(c.get("scope") or []),
                    "claim": c.get("claim", ""), "check": c.get("check", ""),
                    "at": at[0] + ":" + str(at[1]) if at else ", ".join(
                        c.get("scope") or []),
                    "file": at[0] if at else "", "owners": owners})
    return out


def passes_of(folder, roles, fm):
    """-> the passes of every leg up to a run folder, first leg first, for a
    run that picks it up. with more than one leg, each pass carries the
    number of its leg; a leg whose folder is gone is one pass that says so."""
    folders, gone = manifest.legs(folder)
    out = []
    if gone:
        out.append(dict(a_pass(gone, gone, 0, handoff.empty(
            handoff.UNREADABLE, why="its run folder is gone, so that leg and"
            " any before it are not read"), [], None, "", ""), leg=1))
    for n, leg in enumerate(folders, len(out) + 1):
        for p in _passes_in(leg, roles, fm):
            if gone or len(folders) > 1:
                p["leg"] = n
            p["run"] = leg.name
            out.append(p)
    return out


def at(p):
    """-> where a pass ran: its step, and its leg when it came from one."""
    return p["step"] + (" in leg " + str(p["leg"]) if p.get("leg") else "")


def _passes_in(folder, roles, fm):
    out = []
    path = folder / "steps.jsonl"
    if not path.exists():
        return out
    root = None
    if (folder / "workdir").is_file():
        from .resume import text_of

        root = text_of(folder / "workdir").strip() or None
    seqs = []
    for raw in path.read_bytes().decode("utf-8", "replace").split("\n"):
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(line, dict) or line.get("outcome") == trace.WARM:
            continue
        out.append(line_pass(line, folder, roles, fm, root))
        seqs.append(line.get("seq"))
    return routes(out, seqs)


def routes(passes, seqs):
    """-> `passes`, each reviewer's pass a test writer's case was routed from
    marked with what that case won (`trace.routed`, kept on the test
    writer's line as the case's `won`, read off its gates for a line
    written before it was kept). `seqs` is the seq of each pass, in order."""
    for p in passes:
        case = p.get("case")
        if not isinstance(case, dict) or case.get("seq") not in seqs:
            continue
        got = case.get("won") or trace.routed(case, p.get("gates"))
        if got:
            passes[seqs.index(case["seq"])]["facts"]["won"] = got
    return passes


def line_pass(line, folder, roles, fm, root=None):
    """-> the pass one steps.jsonl line of the run folder `folder` stands
    for, its step's answer read from the file the line names."""
    step = line.get("step")
    said = ""
    kept = line.get("file")
    if kept and (folder / kept).is_file():
        from .resume import text_of

        said = text_of(folder / kept)
    return a_pass(step, roles.get(step, step), line.get("seconds") or 0,
                  line.get("handoff"),
                  _gates(line.get("gates"),
                         gate_commands(fm, step, said, [
                             g for g in line.get("gates") or []
                             if isinstance(g, dict)]),
                         gate_names(fm, step)),
                  line.get("ungated"), line.get("outcome") or "", said,
                  facts=facts_of(line, root, folder), writes=writes_of(fm, step),
                  case=line.get("case")
                  if isinstance(line.get("case"), dict) else None,
                  went_on=line.get("went_on") or "",
                  leads=step is not None and step == lead_of(fm),
                  struck=line.get("struck")
                  if isinstance(line.get("struck"), list) else None)


def cases(path, every=False):
    """-> the `case` of every line in steps.jsonl at `path`: what a test writer
    added for a reviewer's routed line, as held to the code. `every` keeps
    one entry per line `_passes_in` reads, None for a line with no case."""
    out = []
    for raw in path.read_bytes().decode("utf-8", "replace").split("\n"):
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(line, dict):
            continue
        if every and line.get("outcome") != trace.WARM:
            out.append(line["case"] if isinstance(line.get("case"), dict)
                       else None)
        elif not every and isinstance(line.get("case"), dict):
            out.append(line["case"])
    return out


def _present(block):
    return block.get("state") in (handoff.PRESENT, handoff.PARTIAL)


TITLE_MOST = 3


BEFORE_RUN = "already modified before the run"
BY_RUN = "changed by the run"


def run_files(changes):
    """-> (the files git shows the run changed, by name, first seen first,
    how many of git's files were changed before the run and not since). the
    runner's own records in the place (`decisions.md`, the facts) are not
    the run's change, nor a file dirty or untracked before the run whose
    bytes the run left as they were."""
    ours, before = [], set()
    for f in changes.get("files") or []:
        path = f[0].replace("\\", "/")
        if is_runners(path):
            continue
        how = (f[3] or "") if len(f) > 3 else ""
        if BEFORE_RUN in how and BY_RUN not in how:
            before.add(path)
        elif path not in ours:
            ours.append(path)
    return ours, len(before - set(ours))


COUNTED_HERE = " (from git, below)"
OWN_FILES = "; beside them agentweft wrote its own records in the project: "
OWN_SAID = re.compile(re.escape(OWN_FILES) + r"[^;]*?(?=;|\.?$)")


def own_files(changes):
    """-> what the head adds to its count of files for the runner's own
    records in the place, which that count leaves out: `decisions.md` and
    `facts/`, each where git shows this run wrote it; "" for neither."""
    from agentweft.orchestrate import decisions, facts

    names = []
    for f in changes.get("files") or []:
        path = f[0].replace("\\", "/")
        name = path if path == decisions.FILE else facts.FOLDER + "/"
        how = (f[3] or "") if len(f) > 3 else ""
        if is_runners(path) and name not in names and not (
                BEFORE_RUN in how and BY_RUN not in how):
            names.append(name)
    return OWN_FILES + ", ".join(sorted(names)) if names else ""


BY_RETRO = ", by the retro"
LISTED = re.compile(r"- (.+) \+\S+ -\S+ \([^()]*\)(?:, lines .*?)?"
                    r"( \(by the retro\))?$")
COMMITS = re.compile(r"(\d+) commits?" + re.escape(COUNTED_HERE))


def written_since(lines, changes):
    """say in the handoff's `lines`, in place, what git shows now, once the
    retro has written its facts and edits: the runner's own files and how
    many commits more on the head, and the changed section, with what git
    status and git log print and each file the head did not count marked as
    the retro's."""
    head = next((n for n, l in enumerate(lines) if l.startswith("## ")), 0)
    for n in range(head):
        if lines[n].startswith("changed: ") and COUNTED_HERE in lines[n]:
            line = re.sub(r"; \d+ commits? more" + BY_RETRO, "",
                          OWN_SAID.sub("", lines[n]))
            more = len(changes.get("commits") or ()) - int(
                COMMITS.search(line).group(1))
            lines[n] = line.replace(COUNTED_HERE, COUNTED_HERE + own_files(
                changes) + ("; " + budget.plural(more, "commit") + " more"
                            + BY_RETRO if more > 0 else ""), 1)
    found = section(lines, "changed")
    if not found or not changes.get("git"):
        return
    end = next((n + 1 for n in range(*found)
                if lines[n].startswith("- git log")), None)
    while end and end < found[1] and lines[end].startswith("    "):
        end += 1
    if end:
        was = [m.group(1) for m in map(LISTED.match, lines[found[0]:end])
               if m and not m.group(2)]
        now = [(l, LISTED.match(l)) for l in changed_lines(changes)]
        lines[found[0]:end] = [l + (" (by the retro)" if m and m.group(
            1) not in was and not is_runners(m.group(1)) else "")
            for l, m in now]


MINUTE = 60


def took(seconds):
    """-> how long, as the head says it: seconds under a minute, else whole
    minutes."""
    return str(round(seconds)) + "s" if round(seconds) < MINUTE \
        else str(round(seconds / MINUTE)) + " min"


# the money as `Budget.spent` says it
PRICED = re.compile(r"(~?)(<?)\$(\d+(?:\.\d+)?) priced(?: \([^()]*\))?"
                    r"( \+ unpriced: )?")
SOME_UNPRICED = ", some calls unpriced"
NO_COST = "cost not known"
THIS_LEG, EVERY_LEG = " in this leg", " over every leg"
# what `cost` says, where `figures` puts it: on a finished run's title, or on
# a stopped run's line before the request
COST = re.compile(
    r"(?:\d+s|\d+ min)(?:" + THIS_LEG + r")?(?:, (?:" + NO_COST
    + r"|(?:at least )?(?:about |under )?\$\d+\.\d\d(?:(?: priced)?" + SOME_UNPRICED
    + r")?)(?:" + EVERY_LEG + r")?)?(?=(?:, (?:nothing|\d+ files?) staged"
    r"(?: \(\d+ changed before the run\))?, \d+ commits?)?(?:\.?$| on: ))")


def wall_of(data):
    """-> the seconds a leg's record says it took, its retro in them, None
    where it says none."""
    held = data.get("runner") or {}
    secs = held.get("wall_with_retro", held.get("wall"))
    return secs if isinstance(secs, (int, float)) else None


def wall_before(legs):
    """-> the seconds the records of `legs` (`manifest.legs`) hold of the legs
    before this one, None when a leg is gone or its record holds none."""
    folders, gone = legs
    out = 0.0
    for folder in folders:
        kept = manifest.load(folder)
        secs = wall_of(kept.data) if kept else None
        if gone or secs is None:
            return None
        out += secs
    return out


def dollars(spend):
    """-> what the run cost as far as `spend` (`Budget.spent`) knows it: a
    part that could be priced is never said as the whole."""
    m = PRICED.search(spend or "")
    if not m:
        return NO_COST if "unpriced: " in (spend or "") else ""
    rough, under, usd, more = m.groups()
    small = under or 0 < float(usd) < 0.005
    if small:
        return "under $0.01" + (" priced" + SOME_UNPRICED if more else "")
    return ("at least " if more else "") + ("about " if rough else "") + "$" \
        + format(float(usd), ".2f") + (SOME_UNPRICED if more else "")


def cost(clock, spend):
    """-> the wall and the dollars of the whole run, each where it is known.
    the dollars are of every leg; `before` of `clock` is the wall of the legs
    before (`wall_before`), and where it is None each says what it is of."""
    clock = clock or {}
    before = clock.get("before", 0)
    usd = dollars(spend)
    return ", ".join(filter(None, [
        took(clock["wall"] + (before or 0)) + (
            THIS_LEG if before is None else "")
        if clock.get("wall") is not None else "",
        usd + (EVERY_LEG if usd and before is None else "")]))


def figures(clock, spend, changes):
    """-> the title's figures, none of them a step's word: the wall, the
    dollars, and from git what is staged, how many of those the run found
    changed, which it may not have staged, and how many commits."""
    out = [cost(clock, spend)]
    if changes.get("git"):
        staged = [line[3:].split(" -> ")[-1].strip('"')
                  for line in changes.get("status") or ()
                  if line[:1] not in ("", " ", "?")]
        # git prints a status path from the place, the files from the repo
        there = {f[0].replace("\\", "/"): len(f) > 3 and BEFORE_RUN in (
            f[3] or "") for f in changes.get("files") or ()}
        before = sum(1 for s in staged if there.get(s, any(
            held and f.endswith("/" + s) for f, held in there.items())))
        out += [(budget.plural(len(staged), "file") if staged else "nothing")
                + " staged" + (" (" + str(before) + " changed before the run)"
                               if before else ""),
                budget.plural(len(changes["commits"]), "commit")]
    return ", ".join(filter(None, out))


RULE_LINE = re.compile(r"[-=*_~`#\s]*")
MARKS = re.compile(r"^(?:(?:#{1,6}|[-*+>])\s+)+")


def request_line(task, spans):
    """-> the request's first line of words, its markdown marks off: past the
    front matter, a rule, a comment and a line of a prompt's own template
    (`front.templated`, against `spans`); "" for none."""
    lines = [line.strip() for line in (task or "").strip().split("\n")]
    if lines[0] == "---" and "---" in lines[1:]:
        lines = lines[lines.index("---", 1) + 1:]
    return next((MARKS.sub("", line, count=1) for line in lines
                 if not RULE_LINE.fullmatch(line)
                 and not line.startswith("<!--")
                 and not front.templated(line, spans)), "")


def built_by(passes):
    """-> the pass that built what the run changed, None for none: its step
    is the last of those the flow lets write product code that changed the
    tree, and the pass its first one that got through, not a later one that
    only answers a review; its newest where none got through. a pass its
    gates passed got through though the run went on from it to another step
    (`routed`), for what was found beside the change, say. a pass its line
    says changed nothing (a re-check) is passed over; a line written before
    the field says nothing either way and is taken."""
    wrote = [p for p in passes if p.get("writes") == "product"
             and _present(p["block"])
             and (p.get("facts") or {}).get("changed") is not False]
    if not wrote:
        return None
    wrote = [p for p in wrote if p["step"] == wrote[-1]["step"]]
    return next((p for p in wrote if p.get("outcome") in (
        "ok", trace.ROUTED)), wrote[-1])


def files_said(changes):
    """-> the files the run changed as the head's second line counts them:
    how many, the first TITLE_MOST by name and how many more, and those
    changed before the run counted apart."""
    files, before = run_files(changes)
    more = len(files) - TITLE_MOST
    out = (str(len(files)) + " file" + ("" if len(files) == 1 else "s")
           + " (" + ", ".join(files[:TITLE_MOST])
           + (" and " + str(more) + " more" if more > 0 else "") + ")"
           if files else "nothing in the tree")
    return out + (" (and " + str(before) + " changed before the run)"
                  if before else "")


def working(passes):
    """-> the last pass of a working role that handed over a block, else the
    last pass with one, else None."""
    for p in reversed(passes):
        if p["role"] not in JUDGING and _present(p["block"]):
            return p
    for p in reversed(passes):
        if _present(p["block"]):
            return p
    return None


def replay(passes):
    """-> (the step, the newest red-first result that replayed something),
    or (None, None) when no red-first gate did."""
    for p in reversed(passes):
        for g in p["gates"]:
            if g["gate"] == "red-first" and not g.get("skipped") and \
                    not g["detail"].startswith("not replayed"):
                return p["step"], g
    return None, None


CHANGED_RED = "changed since red"


def uncounted(passes, files):
    """-> `passes` with each test file of `files` read as not shown red by
    the red-first gates that ran before it changed too, so every reader of
    their records says the same of it."""
    def read(t):
        return dict(t, before=NOT_SHOWN, kind="", red_on="", since=CHANGED_RED) \
            if isinstance(t, dict) and t.get("test") in files else t

    return [dict(p, gates=[dict(g, tests=[read(t) for t in g["tests"]])
                           if g.get("gate") == "red-first" and g.get("tests")
                           else g for g in p["gates"]])
            for p in passes] if files else list(passes)


def red_counts(g, proof, passes=None):
    """-> the tests red-first gate `g` replayed, counted apart from the run's
    red proof: written first and red, written first and green, added after
    green and red without the fix (coverage), added after green and green
    without it (pins), and, given `passes`, the cases a review added after
    the gate's pass and proved red on the start commit. "" when the run holds
    no red proof shown by a gate or `g` kept no tests."""
    tests = [t for t in g.get("tests") or []
             if isinstance(t, dict) and t.get("test")]
    if not proof and tests and all(t["before"] == NOT_SHOWN for t in tests):
        return "0 written first and red; " + str(len(tests)) + " more, " \
            + NOT_SHOWN + " (no coverage)"
    if not proof or proof.get("how") != "gate" or not tests:
        return ""
    ids = set(i for i in proof.get("ids") or [] if isinstance(i, str))
    files = sorted(proof.get("tests") or {})
    whole = [f for f in files if not any(_tail(i.split("::")[0], f)
                                         for i in ids)]
    written = proof.get("source") != "supplied"

    def first(t):
        return t["test"] in ids or CASE.sub(r"\1", t["test"]) in ids or (
            written and any(_tail(t["test"].split("::")[0], f)
                            for f in whole))

    moved = [t for t in tests if t.get("since") == CHANGED_RED]
    unshown = sum(1 for t in tests if t["before"] == NOT_SHOWN) - len(moved)
    by_exit = [t["test"] + " changed since the command of " + t["by_exit"]
               + " was red with it there, so not counted"
               for t in moved if t.get("by_exit")]
    since = len(moved) - len(by_exit)
    out = suitegates.red_with(tests)
    tests = [t for t in tests if t["before"] != NOT_SHOWN
             and not t.get("by_exit")]
    early = [t for t in tests if first(t)]
    late = [t for t in tests if not first(t)]
    if early or written and not out:
        out.append(str(sum(1 for t in early if t["before"] == "red"))
                   + " written first and red")
        green = sum(1 for t in early if t["before"] != "red")
        if green:
            out.append(str(green) + " written first that "
                       + ("passes" if green == 1 else "pass")
                       + " without the fix")
    elif not out:
        out.append("0 written first (the " + (proof.get("source") or "given")
                   + " test" + (" is" if len(files) == 1 else "s are")
                   + " the proof: " + ", ".join(files) + ")")
    if since:
        out.append(str(since) + " red before the code and changed since, so"
                   " not counted")
    out += by_exit
    cover = sum(1 for t in late if t["before"] == "red")
    pins = len(late) - cover
    if cover:
        out.append(str(cover) + " added after green (coverage)")
    if pins:
        out.append(str(pins) + " added after green that "
                   + ("passes" if pins == 1 else "pass") + " without the fix ("
                   + ("a pin" if pins == 1 else "pins") + ")")
    if unshown:
        out.append(str(unshown) + " more, " + NOT_SHOWN + " (no coverage)")
    review = on_review(passes, g) if passes is not None else 0
    if review:
        out.append(str(review) + " added on review, red on the start commit")
    return "; ".join(out)


def on_review(passes, g):
    """-> how many tests the cases a review routed added after the pass that
    ran gate `g`, each proved red on the start commit by a red-test gate: the
    test ids its command names, or one for a command that names none."""
    after = next((n for n, p in enumerate(passes)
                  if any(x is g for x in p["gates"])), None)
    if after is None:
        return 0
    count = 0
    for p in passes[after + 1:]:
        if not p.get("case"):
            continue
        for x in p["gates"]:
            if x["gate"] == "red-test" and x["ok"] and not x.get("skipped") \
                    and ON_START in x["detail"]:
                count += sum(1 for t in x["tests"] if t["before"] == "red") \
                    if x.get("tests") else max(1, len(set(
                        w for w in (x["command"] or "").split()
                        if "::" in w)))
    return count


def routed_pins(passes):
    """-> the tests a red-test gate listed as pins for a case a review routed
    (`RedTestGate.pinned`), in the passes after the newest red-first replay,
    which lists the ones before it itself."""
    out = []
    for p in passes:
        for g in p["gates"]:
            if g["gate"] == "red-first" and not g.get("skipped"):
                out = []
            elif g["gate"] == "red-test" and g["ok"]:
                out.extend(t["test"] for t in g.get("tests") or ()
                           if t.get("counts") == "pin"
                           and t["test"] not in out)
    return out


def pins_said(passes):
    """-> the red-first line's words on `routed_pins`, "" for none."""
    pins = routed_pins(passes)
    if not pins:
        return ""
    one = len(pins) == 1
    return ("; " + str(len(pins)) + (" case" if one else " cases")
            + " a review routed " + ("pins" if one else "pin") + " current"
            " behaviour, green on the code as the run found it, not run"
            " against the version the reviewer named: " + ", ".join(pins))


ON_START = "on the start commit"
NAMED_FROM = 80


def verified_lines(blocks):
    """-> a line per VERIFIED claim of every block, with how it stood up. a
    command of NAMED_FROM characters or more behind more than one claim is
    printed in full once, named `[c<n>]`, and each later claim it backs
    names it instead; a shorter one is no longer than its name."""
    items = [(role, i) for role, b in blocks if _present(b)
             for i in b["verified"]]
    many = [c for c in set(i["cmd"] for _, i in items if i["cmd"])
            if len(c) >= NAMED_FROM
            and sum(1 for _, i in items if i["cmd"] == c) > 1]
    named, out = {}, []
    for role, i in items:
        if i["cmd"] in many and i["cmd"] in named:
            line = handoff.said(dict(i, cmd=named[i["cmd"]]
                                     + ", printed above"))
        elif i["cmd"] in many:
            named[i["cmd"]] = "c" + str(len(named) + 1)
            line = handoff.said(i, named[i["cmd"]])
        else:
            line = handoff.said(i)
        out.append("- " + role + " verified: " + line)
    return out


# what holds a park on a question. BY_ESCALATED may also be of a step that
# passed, when the lead hands on its finding
ASKED_BY = (stops.BY_MARK, stops.BY_UNREAD, stops.BY_SPLIT,
            stops.BY_START_TEST, stops.BY_NO_RECOMMENDATION,
            stops.BY_ESCALATED, stops.BY_REFUSED, stops.BY_UNASKED,
            stops.BY_NO_LEAD, stops.BY_LEAD_OWN, stops.BY_CONSULT,
            stops.BY_CONSULT_UNPAID, stops.BY_WRONG_TEST, stops.BY_SPEC_EDIT,
            stops.BY_TEST_EDIT)


def asked_there(p):
    """whether a question came up in the pass `p`: one the lead answered, or
    one the run waits on, by what its line says held it. a park whose line
    says nothing of that claims no question."""
    return p.get("outcome") == "asked" or p.get("outcome") == "parked" and \
        (p.get("facts") or {}).get("held_by") in ASKED_BY


def red_first(passes, held=True, proof=None):
    """-> the red-first line. `held` False says the run's red-proof record
    holds no proof, so a red-test gate that went red proved nothing: the
    proof is taken as a step passes, so a red seen only by a pass a question
    came up in says that, and any other is `not held`. `proof`
    is the run's red proof: given one shown by a gate, the tests the red-first
    replay ran are counted apart (`red_counts`)."""
    step, g = replay(passes)
    if g is not None:
        if not g["ok"]:
            return "the red-first gate failed on " + step + ": " + g["detail"]
        counted = red_counts(g, proof, passes)
        if counted:
            return "shown on " + step + ": " + counted
        return "shown on " + step + ", " + g["detail"]
    asked = ""
    for p in passes:
        for g in p["gates"]:
            if g["gate"] != "red-test" or g.get("skipped") or \
                    not g["detail"].startswith("red"):
                continue
            if not g["ok"]:
                return "the red-test gate failed on " + at(p) + ": " \
                    + g["detail"]
            if "nothing was run" in g["detail"]:
                return "claimed by " + at(p) + ", nothing was run"
            ran = (" (" + g["detail"]
                   + (", " + g["command"] if g["command"] else "") + ")")
            if held:
                return "gate-proven on " + at(p) + ran
            if not asked_there(p):
                return ("not held: the red-test gate on " + at(p)
                        + " went red" + ran
                        + ", but the run holds no red proof")
            asked = ("red on " + at(p) + ran + "; a question came up there, and"
                     " the run holds no red proof")
    return asked or "not proven by a gate"


def shown(command, test, nt=os.name == "nt"):
    """the red-first gate's command with `test` for {test}, as a person runs
    it in their own shell: the results file the gate reads is the gate's,
    so its placeholder goes, with the flag before it when it stands alone,
    and the id is quoted the way cmd.exe (`nt`) or a POSIX shell reads."""
    words = command.split(" ")
    out = []
    for w in words:
        if "{results}" in w:
            if w == "{results}" and out and out[-1].startswith("-"):
                out.pop()
            continue
        out.append(w)
    quoted = subprocess.list2cmdline([test]) if nt else shlex.quote(test)
    if nt and quoted == test and re.search(r"['\\]", test):
        # cmd.exe needs no quotes there, and bash does
        quoted = '"' + test + '"'
    return " ".join(quoted if w == "{test}" else w for w in out)


def by_hand(passes, proof, start="", gone=(), idle=()):
    """-> the lines that say how to see the fix by hand, read from the run's
    red proof and the gates that ran its tests: each test the red-first
    replay showed red without the fix, with the exact command, or else the
    red-test gate's own command. [] when the run holds no red proof shown by
    a gate in it, or no gate kept a command that names its test. a file or
    test of `gone` (`Order.gone`) is said to be gone, and a test of `idle`
    (`Order.idle`) no longer to run, neither to fail as it is now."""
    if not proof or proof.get("how") != "gate":
        return []
    out = []
    step, g = replay(passes)
    red = [t["test"] for t in (g or {}).get("tests") or []
           if t.get("before") == "red"] if g and g["ok"] else []
    red = [t for t in red if t.split("::")[0].replace("\\", "/") not in gone]
    ran = dict((t["test"], t.get("run")) for t in (g or {}).get("tests") or [])
    replayed = red and ("{test}" in g["command"] or all(map(ran.get, red)))
    if replayed and proof.get("seen"):
        cmd = g["command"].replace(" --reporter=junit", "")
        return ["- red before the code, as the run saw it, and green now, as"
                " the red-first gate on " + step + " ran them:"] \
            + ["    " + c for c in dict.fromkeys(
                ran[t] or shown(cmd, t) for t in red)] \
            + ["- a checkout of the start needs the project's packages put in"
               " it before the same command shows them red there"]
    if replayed:
        out.append("- red without the fix and green with it, as the red-first"
                   " gate on " + step + " ran them:")
        out.extend("    " + shown(g["command"], t) for t in red)
    else:
        for p in passes:
            if p["step"] != proof.get("step"):
                continue
            for g in p["gates"]:
                if g["gate"] == "red-test" and g["ok"] and g["command"] \
                        and g["detail"].startswith("red") \
                        and "{test}" not in g["command"]:
                    out = ["- red before the fix, as the red-test gate on "
                           + at(p) + " ran it:", "    " + g["command"]]
                    break
            if out:
                break
    if out and start:
        files = sorted(proof.get("tests") or {})
        lost = [f for f in files if f in gone]
        line = "- without the fix: the run started at " + start[:7] + "; "
        named = [] if replayed else [
            g for g in gone if g in out[1].replace("\\", "/")] \
            or (lost if lost == files else [])
        if named:
            out.append(line + ", ".join(named) + ", which the command names, "
                       + be(named) + " gone from the place, so the command"
                       " has no test to run there")
            return out
        if idle and not replayed:
            one = len(idle) == 1
            out.append(line + ", ".join(idle) + " no longer "
                       + ("runs, though its code is in its file"
                          if one else "run, though their code is in their file")
                       + ", so the command there does not show "
                       + ("it" if one else "them") + " red")
            return out
        if lost:
            files = sorted(set(f for f in files if f not in gone) | set(
                t.split("::")[0].replace("\\", "/") for t in red))
        out.append(line + "the same command there, with " + ", ".join(files)
                   + (" as it is" if len(files) == 1 else " as they are")
                   + " now, fails" + ("; " + ", ".join(lost) + ", which the"
                                      " red proof was shown on, " + be(lost)
                                      + " gone from the place" if lost
                                      else ""))
    return out


def be(names):
    return "is" if len(names) == 1 else "are"


def assumed(item):
    """an ASSUMED item -> one line with its labels: the choice, `why:` and
    `if wrong:`, read from the lines under the choice or, in the older
    one-line form, from between its `|` separators."""
    choice, why, cost = item, "", ""
    parts = [p.strip() for p in item.split("\n")]
    if len(parts) == 1:
        parts = [p.strip() for p in item.split("|")]
    if len(parts) > 1:
        choice = parts[0]
        for p in parts[1:]:
            low = p.lower()
            if low.startswith("why:"):
                why = p[4:].strip()
            elif low.startswith("if wrong:"):
                cost = p[9:].strip()
            else:
                choice = choice + " | " + p
    out = choice.rstrip("?.") + "?"
    if why:
        out = out + " why: " + sentence(why)
    if cost:
        out = out + " if wrong: " + sentence(cost)
    return out


ENDED = re.compile(r"[.!?][\"'`)\]*_]*$")


def sentence(text):
    """-> `text` with the full stop it ends on, added where the step that
    wrote it left it out."""
    return text if ENDED.search(text) else text + "."


YES = ("yes", "y", "true", "fixed")
NO = ("no", "n", "false", "not fixed", "not yet")


def beside(item):
    """an ADJACENT item -> {"defect", "fixed", "test"}: `fixed` True, False
    or None when the step did not say, `test` "" when it named none. read
    from the lines under the defect or, in a one-line form, from between its
    `|` separators. `path` is there when it carries an `on the request's
    path:` line, as `handoff.on_path` reads it."""
    parts = [p.strip() for p in item.split("\n")]
    if len(parts) == 1:
        parts = [p.strip() for p in item.split("|")]
    out = {"defect": parts[0], "fixed": None, "test": ""}
    for p in parts[1:]:
        low = p.lower()
        if handoff.on_path(p) is not None:
            out["path"] = handoff.on_path(p)
        elif low.startswith("fixed:"):
            said = p[6:].strip().lower().rstrip(".")
            out["fixed"] = True if said in YES else False if said in NO \
                else None
        elif low.startswith("test:"):
            said = p[5:].strip().strip("`")
            out["test"] = "" if said.lower() in handoff.NONE_WORDS else said
        else:
            out["defect"] = out["defect"] + " | " + p
    return out


def fixed_at_end(found, end):
    """-> `found` as the head may print it: a fix, a step's own `fixed: yes`
    or the runner's mark (`at`), stays fixed only while `settle` proves it
    on `end`; else it is not fixed, carrying the test (`red_end`) and the
    state read (`end_state`) for `red_said`."""
    if not found["fixed"]:
        return found
    _, state, _ = settle(fix_kind(found), found["test"], end)
    if state == front.PROVED:
        return found
    out = dict(found, fixed=None, red_end=found["test"], end_state=state)
    if fix_kind(found) == FIX_MARK:
        out["defect"] = GREEN_SAID.sub("", found["defect"], count=1)
    return out


# the runner's check words for a mark's test on the code: the head quotes
# them only while `settle` proves the mark, never beside its under-claim
GREEN_SAID = re.compile(r", green (?:on the code as the run leaves it|now, red"
                        r" again with `[^`]+` put back as found)(?=;|$)")


def fix_kind(found):
    """-> the kind of claim a fix is: the runner's mark (`at`) or a step's
    own `fixed: yes`."""
    return FIX_MARK if found.get("at") else FIX_SAID


FIX_MARK, FIX_SAID = "fix, the runner's", "fix, said by a step"


def red_said(found):
    """-> what a fix comes to when `settle` did not prove it at the end of
    the run (`red_end` and `end_state`, set by `fixed_at_end`): the table's
    under-claim for a step's own `fixed: yes` or the runner's mark, "" for
    any other."""
    if found.get("end_state") == front.UNTIED and not found["red_end"]:
        return front.claim("fix, said with no test", front.UNTIED)
    if not found.get("red_end"):
        return ""
    return front.claim(fix_kind(found), found.get("end_state")
                       or front.DENIED).format(test=found["red_end"])


def beside_said(found, files=None):
    """-> how a found defect stands: fixed and by which test, or not. a
    test named for a fix whose file is not among `files`, the paths the run
    changed (None outside git), says so."""
    if red_said(found):
        return red_said(found)
    if later_said(found):
        return beside_said(dict(found, later=()), files) + "; " + later_said(
            found)
    if marked(found):
        return beside_said(dict(found, marked=()), files) + "; " + marked(
            found)
    if in_part(found):
        return in_part(found)
    if found["fixed"] is None:
        return "fixed or not, not said"
    if not found["fixed"]:
        return "not fixed"
    if not found["test"]:
        return front.claim("fix, said with no test")
    out = front.claim(FIX_SAID) + found["test"]
    path = found["test"].split("::")[0].replace("\\", "/")
    if files is not None and path not in files:
        out = out + "; its file did not change in this run"
    return out


# the second form is what an older record's check wrote
BROKEN_AT = re.compile(r"^(\S+) red on the start commit \(([^)]*)\), green"
                       r" (on the code as the run leaves it|now, red again"
                       r" with `[^`]+` put back as found): (\S+) already"
                       r" broken at (\S+)$")
LEAD_FIX = "  the lead's fix for what was found at"
LED_IDS = re.compile(r" \(finding ([^()]*)\)$")
REACH_SAID = re.compile(r"^  its test on the start commit reaches: (.*);"
                        r" does not reach: (.*)$")
NOT_SHOWN_SAID = re.compile(r"^(.*) is taken off as not shown broken: (.*)"
                            r" \(finding ([^()]*)\)$")
UNPLACED_SAID = re.compile(r"^the runner could not take \S+'s answer to what"
                           r" \S+ found: \d+ is marked (.*) \(finding"
                           r" ([^()]*)\)$")


def runner_checks(passes):
    """-> [(n, gate)] for every passing `already-broken` record of the
    runner in `passes`, oldest first."""
    return [(n, g) for n, p in enumerate(passes) for g in p.get("gates") or ()
            if g.get("gate") == "already-broken" and g.get("ok")]


UNSHOWN_SAID = re.compile(r"^would stop the run, observed only: the runner"
                          r" could not show (\S+) already broken at (\S+)"
                          r" fixed: ")


def unshown_tests(checks):
    """-> the tests of the marks the newest of `checks` (`runner_checks`)
    could not show fixed, each read off the newest older record that held
    that mark (its spec line and code line)."""
    def lines(g):
        return (g.get("detail") or "").split("\n")

    out = []
    for m in map(UNSHOWN_SAID.match, lines(checks[-1][1])):
        if not m:
            continue
        for _, g in reversed(checks[:-1]):
            held = [b.group(1) for b in map(BROKEN_AT.match, lines(g))
                    if b and (b.group(4), b.group(5)) == m.groups()]
            if held:
                out.append(held[0])
                break
    return out


def already_broken(passes):
    """-> each spec line the code already broke for a sibling path that the
    run fixed test-first, as `found_beside` gives a defect: read off the
    runner's own `already-broken` check at the end of the run, its test red
    on the start commit and green on the change, and the test's assert
    lines after it, for the person to hold beside the spec line. it never
    says the test asserts what the spec line says. only the newest such
    check is read (`runner_checks`): a mark it could not show fixed is not
    one the run fixed, whatever an older check said."""
    out = []
    newest = runner_checks(passes)[-1:]
    for p in passes:
        for g in p.get("gates") or ():
            if not any(g is c for _, c in newest):
                continue
            found = None
            for part in (g.get("detail") or "").split("\n"):
                m = BROKEN_AT.match(part)
                if m:
                    found = {"defect": m.group(4) + " already broken at "
                             + m.group(5) + ", red on the start commit ("
                             + m.group(2) + "), green " + m.group(3),
                             "fixed": True, "test": m.group(1), "asserts": 0,
                             "at": code_line(m.group(5)),
                             "spec": m.group(4)}
                    out.append((found, ["runner"]))
                elif found is not None and part.startswith(LEAD_FIX):
                    said = part[len(LEAD_FIX):]
                    ids = LED_IDS.search(said)
                    if ids:
                        found["ids"] = [i.strip() for i in
                                        ids.group(1).split(",") if i.strip()]
                        said = said[:ids.start()]
                    found["led"] = code_lines(said)
                elif found is not None and REACH_SAID.match(part):
                    m = REACH_SAID.match(part)
                    found["reached"] = code_lines(m.group(1))
                    found["missed"] = code_lines(m.group(2))
                elif found is not None and part.startswith("    "):
                    found["defect"] += ("; the test asserts: "
                                        if not found["asserts"] else "; ") \
                        + part.strip()
                    found["asserts"] += 1
    for found, _ in out:
        found.pop("asserts", None)
    return out


def placement(entry, k):
    """-> the placement the step line keeps for the `k`th (from 1) ADJACENT
    item of its pass (`asking.placed_findings`), None when it keeps none or
    one not in that shape: {"id", "placed": [(as cited, the start line)],
    "unplaced": [(as cited, why)]}."""
    if not isinstance(entry, list) or not 0 < k <= len(entry):
        return None
    e = entry[k - 1]
    if not isinstance(e, dict) or not isinstance(e.get("id"), str) \
            or not e["id"].endswith("." + str(k)) \
            or not isinstance(e.get("cites"), list):
        return None
    placed, unplaced = [], []
    for c in e["cites"]:
        if not isinstance(c, dict) or not isinstance(c.get("as"), str):
            return None
        if isinstance(c.get("start"), str) and c["start"]:
            placed.append((c["as"], c["start"]))
        else:
            unplaced.append((c["as"], str(c.get("why") or "not placed")))
    return {"id": e["id"], "placed": placed, "unplaced": unplaced,
            "rules": [s for s in e.get("spec") or () if isinstance(s, str)]}


def said_beside(entry, k):
    """-> [(a defect as `beside` gives one, its placement)] for the lines of
    a step line's placement list past its `k` ADJACENT items: the breaches a
    plan marks as there before the run (`asking.planned_breaches`), each in
    the runner's own words."""
    out = []
    for n, e in enumerate(entry if isinstance(entry, list) else (), 1):
        if n <= k or not isinstance(e, dict) \
                or not isinstance(e.get("said"), str) \
                or not isinstance(e.get("id"), str):
            continue
        at = placement([dict(e, id="." + str(1))], 1)
        if at is not None:
            out.append(({"defect": e["said"], "fixed": False, "test": "",
                         "path": "no"},
                        dict(at, id=e["id"])))
    return out


def found_beside(blocks, found=None):
    """-> each defect the steps found beside the change, once: [(found, the
    roles that named it)], as the last step that named it left it. `found`
    is each block's placement list off its step line, in order: a defect
    then carries the ids of the items that named it (`ids`) and, from the
    last that named it, where its code lines were on the start commit
    (`placed`, `unplaced`). two items are one defect only when their words
    and the start lines their cites were placed on are the same (both with
    no placement: by the words alone): a sentence two steps wrote of lines
    in two tree states is two defects."""
    out = []
    for n, (role, b) in enumerate(blocks):
        entry = found[n] if found and n < len(found) else None
        items = (b.get("adjacent") or []) if _present(b) else []
        for found_now, at in [(beside(item), placement(entry, k)) for k, item
                              in enumerate(items, 1)] \
                + said_beside(entry, len(items)):
            key = front.norm(found_now["defect"])
            starts = sorted(set(s for _, s in at["placed"])) \
                if at is not None else None
            home = next((h for h in out if front.norm(h[0]["defect"]) == key
                         and h[2] == starts), None)
            if home is None:
                home = (found_now, [role], starts)
                out.append(home)
            else:
                home[0].update(dict((key, found_now[key]) for key in (
                    "fixed", "test", "path") if key in found_now))
                if role not in home[1]:
                    home[1].append(role)
            if at is not None:
                ids = home[0].setdefault("ids", [])
                if at["id"] not in ids:
                    ids.append(at["id"])
                home[0].update(placed=at["placed"], unplaced=at["unplaced"])
                if at["rules"]:
                    home[0]["rules"] = at["rules"]
                home[0]["last"] = n
            else:
                for key in ("placed", "unplaced", "rules"):
                    home[0].pop(key, None)
    return [(found_now, roles) for found_now, roles, _ in out]


CODE_AT = re.compile(r"(?<![\w./\\-])([\w./\\-]+\.(\w+)):(\d+)(?![\w.:-])")


def code_line(text):
    """-> `path:line` with `/` for `\\` and no leading `./`."""
    path, _, n = (text or "").rpartition(":")
    path = path.replace("\\", "/")
    return (path[2:] if path.startswith("./") else path) + ":" + n


def code_lines(text):
    """-> the `path:line` of each code line `text` cites, first seen first;
    a spec file's line (`.md`) is none."""
    out = []
    for m in CODE_AT.finditer(text or ""):
        if m.group(2).lower() == "md":
            continue
        at = code_line(m.group(1) + ":" + m.group(3))
        if at not in out:
            out.append(at)
    return out


def reconciled(beside, end=None):
    """-> `beside` (`already_broken` then `found_beside`), each defect a
    step found and left unfixed held to the runner's own check: one whose
    every cited code line the runner showed fixed (its sibling test red on
    the start commit, green at the end) is that fix, and the step joins the
    roles beside it; one with some of its lines shown keeps its place,
    carrying the lines shown (`shown`, [(line, test)]) and the ones not
    (`unshown`). a mark held after a finding (its `the lead's fix for what
    was found at` line) shows no line of any finding fixed: it is held at its
    line as the run found the file, a finder cites the tree it saw, and the
    runner places neither on the other. a finding such a fixed mark was the
    lead's fix for keeps its place, carrying the mark (`marked`, [(spec line,
    line, test)]). a defect that cites no code line, or a spec line the
    runner's check is not for, stays as the step left it.

    the two meet only in one numbering, the start commit's: a defect's code
    lines are read where its step line placed them (`placed`, from
    `found_beside`), never from the numbers in its sentence, and a defect
    with no placement on record is joined to nothing. a mark held after a
    finding is beside the findings whose ids it carries (`ids`), never one
    whose cite reads the same. with `end` (`End`), a mark joins or is
    beside a finding only while `settle` proves it fixed on the tree the
    run leaves; one not proved is a mark the head says nothing fixed by.
    None: every mark as the runner's check left it."""
    def proved(e):
        return end is None or settle(FIX_MARK, e["test"], end)[1] \
            == front.PROVED

    fixed = dict((f["at"], (f, roles)) for f, roles in beside
                 if f.get("at") and "led" not in f and proved(f))
    out = []
    for f, roles in beside:
        if f.get("at"):
            out.append((f, roles))
            continue
        spec = front.refs(f["defect"])
        ids = set(f.get("ids") or ())
        held = [(e, r) for e, r in beside
                if e.get("at") and ids & set(e.get("ids") or ())
                and proved(e)]
        led = [(e["spec"], e["at"], e["test"]) for e, _ in held]
        if led:
            f = dict(f, marked=led)
        reach = [(e, r) for e, r in held if isinstance(e.get("reached"), list)]
        if reach and f.get("placed"):
            got = set(s for e, _ in reach for s in e["reached"])
            if not f.get("unplaced") and all(s in got for _, s in f["placed"]):
                home = reach[0][1]
                home.extend(r for r in roles if r not in home)
                continue
            f = dict(f, fates=[
                a + (" (" + s + " as the run found it)" if s != a else "")
                + (" reached" if s in got else " not reached")
                for a, s in f["placed"]] + [
                a + " not placed: " + why for a, why in f.get("unplaced")
                or ()])
        if "placed" not in f:
            out.append((f, roles))
            continue
        placed, unplaced = f["placed"], f.get("unplaced") or []
        shown = [(a, s) for a, s in placed if s in fixed and (
            not spec or front.shares(spec, [fixed[s][0]["spec"]]))]
        if not shown:
            out.append((f, roles))
            continue
        if len(shown) == len(placed) and not unplaced:
            for _, s in shown:
                home = fixed[s][1]
                home.extend(r for r in roles if r not in home)
            continue
        out.append((dict(f, shown=[(a, s, fixed[s][0]["test"])
                                   for a, s in shown],
                         unshown=[a for a, s in placed if (a, s) not in shown]
                         + [a + " (not placed: " + why + ")"
                            for a, why in unplaced]), roles))
    return out


def changed_after(beside, passes, still=None):
    """-> `beside` (`reconciled`), each defect left not fixed carrying the
    cited lines a later step changed after it was written (`later`, [(as
    cited, the step)]), read off each step line's `touched` (the runner
    followed the cited line from the start commit to the tree that step
    left and it no longer read as the finding saw it), joined by the
    finding's id. it says the line changed, never that the defect is
    fixed: only the runner's own check (`reconciled`) says that. `still`
    is the (id, as cited) the runner found changed on the tree the run
    leaves (`asking.touched_cites` at the end); a line put back or
    written back since reads as the finding saw it and is not said. None:
    not read at the end, each step line's reading stands; an `End` gives
    its own (`End.changed`)."""
    if isinstance(still, End):
        still = still.changed
    by = {}
    for p in passes:
        for t in (p.get("facts") or {}).get("touched") or ():
            if isinstance(t, dict) and isinstance(t.get("id"), str) \
                    and isinstance(t.get("as"), str) \
                    and (still is None or (t["id"], t["as"]) in still):
                by.setdefault((t["id"], t["as"]), p["step"])
    if not by:
        return beside
    out = []
    for f, roles in beside:
        shown = set(a for a, _, _ in f.get("shown") or ())
        later = []
        for i in f.get("ids") or () if not f.get("at") else ():
            for (j, a), step in sorted(by.items()):
                if j == i and a not in shown and a not in [x for x, _ in later]:
                    later.append((a, step))
        out.append((dict(f, later=later) if later else f, roles))
    return out


def later_said(found):
    """-> what `changed_after` holds of a defect, "" for none; one that is
    fixed changed no less, and is not said to be not shown fixed."""
    return "; ".join(a + " changed by " + step + " after this was written"
                     + ("" if found.get("fixed") else ", not shown fixed")
                     for a, step in found.get("later") or ())


def in_part(found):
    """-> what the runner's check showed of a defect fixed at some of its
    lines (`reconciled`), "" for any other: each line as its step cited
    it, with the line it was on the start commit where that differs."""
    if not found.get("shown"):
        return ""
    return (front.claim("fix, in part") + ", ".join(
        a + (" (" + s + " as the run found it)" if s != a else "")
        + front.claim("fix, its test") + t + ")"
        for a, s, t in found["shown"])
            + " by the runner's check; not shown fixed at "
            + ", ".join(found["unshown"]))


def marked(found):
    """-> what the runner's check shows of the marks held after a finding
    that were the lead's fix for it (`reconciled`), "" for any other: two
    facts it holds, never that the finding is fixed."""
    if not found.get("marked"):
        return ""
    shows = ("the runner's check shows " + ", and ".join(
        spec + front.claim("fix, a mark") + at + " as the run found the"
        " file (" + test + ")"
        for spec, at, test in found["marked"]))
    if found.get("fates"):
        return (shows + "; the lines cited here, by its test on the start"
                " commit: " + ", ".join(found["fates"]) + ", so it does not"
                " say this is fixed")
    return (shows + "; it does not place the lines cited here on that file,"
            " so it does not say this is fixed")


def mark_fates(beside, seen, end=None):
    """-> [(the finding and its roles, [each mark's fate])] for each finding
    of `beside` (`already_broken` then `found_beside`, before `reconciled`)
    that a mark held after it carries the id of: held and fixed (the
    runner's `already-broken` line, while `settle` proves it on `end`;
    else held with the table's under-claim), held and not shown broken, not
    placed (the runner's observed lines of `seen`, each ending with the
    finding's ids). a finding the lead decided takes no mark and gets
    none."""
    named = {}
    for f, roles in beside:
        if not f.get("at"):
            for i in f.get("ids") or ():
                named.setdefault(i, f["defect"] + " (" + ", ".join(roles)
                                 + ")")
    fates = {}
    for f, _ in beside:
        if f.get("at") and "led" in f:
            state = settle(FIX_MARK, f["test"], end)[1] if end is not None \
                else front.PROVED
            mark = f["spec"] + " already broken at " + f["at"]
            for i in f.get("ids") or ():
                fates.setdefault(i, []).append(
                    front.HELD_FIXED + mark + front.claim("fix, its test")
                    + f["test"] + ")" if state == front.PROVED else
                    "  " + front.claim(FIX_MARK, state).format(test=f["test"])
                    + ": " + mark)
    for line in seen:
        m = NOT_SHOWN_SAID.match(line)
        said = front.HELD_UNSHOWN + m.group(1) + ": " + m.group(2) if m \
            else None
        if not m:
            m = UNPLACED_SAID.match(line)
            said = front.UNPLACED + m.group(1) if m else None
        if m:
            for i in m.groups()[-1].split(","):
                fates.setdefault(i.strip(), []).append(said)
    order = {front.HELD_FIXED: 0, "  held, ": 0, front.HELD_UNSHOWN: 1,
             front.UNPLACED: 2}
    return [(named[i], sorted(fates[i], key=lambda l: order[
        next(k for k in order if l.startswith(k))]))
            for i in named if i in fates]


WRITING = ("tests", "product", "spec")
NOTHING = ("nothing", "none", "no change", "nothing changed")
LED = re.compile(r"^(TRIED|ASSUMED|QUESTION|DECIDED)\b\W*(.*)$", re.I)
SPOT = re.compile(r"^(\S+?):(\d+)(?:\s*-\s*(\d+))?$")
SPAN = re.compile(r"(\d+)(?:-(\d+))?")
UNHELD = "(not in the record)"
UNBACKED = "why_unbacked"


def writes_of(fm, step):
    """-> what the flow says `step` writes (`tests`, `product`, `spec`,
    `none`), "" when it does not say."""
    for s in getattr(fm, "steps", None) or []:
        if step_id(s) == step:
            return s.get("writes") or ""
    return ""


def _path(text):
    text = text.strip().strip("`'\"<>").replace("\\", "/")
    return text[2:] if text.startswith("./") else text


def _tail(a, b):
    """whether two paths or test ids name the same thing, one perhaps by its
    tail: `test_calc.py::t` is `tests/test_calc.py::t`, `t` is either."""
    a, b = _path(a).lower(), _path(b).lower()
    if not a or not b:
        return False
    return a == b or a.endswith("/" + b) or b.endswith("/" + a) \
        or a.endswith("::" + b) or b.endswith("::" + a)


def _spans(text):
    """-> [(first, last)] for a `git diff` range line, "2, 5-7"; a range
    where lines were only taken out is the line it was taken out after."""
    return [(int(a), int(b or a)) for a, b in SPAN.findall(text or "")]


def record_of(passes, changes, decided, proof):
    """-> what a reason's `led to:` is held to: the test ids the red proof and
    the gates hold, the test files the red proof holds with no id listed, the
    files the run changed with the lines each change covers and the names it
    touches in each, the tests it added or changed in each (`written`), and
    the rulings on record."""
    ids, commands = [], []
    for p in passes:
        for g in p["gates"]:
            ids.extend(t["test"] for t in g.get("tests") or []
                       if isinstance(t, dict) and t.get("test"))
            if g.get("command"):
                commands.append(g["command"])
    proved = []
    if proof:
        listed = [i for i in proof.get("ids") or [] if isinstance(i, str)]
        ids.extend(listed)
        proved = [f for f in proof.get("tests") or {}
                  if not any(_tail(i.split("::")[0], f) for i in listed)]
    files, names, tests = {}, {}, {}
    if changes.get("git"):
        spans = changes.get("ranges") or {}
        for path, _, _, how in changes.get("files") or []:
            files.setdefault(path, []).extend(
                _spans(spans.get((path, how.split(",")[0]), "")))
        names = dict((p, set(n)) for p, n in
                     (changes.get("names") or {}).items())
        tests = dict((p, list(i)) for p, i in
                     (changes.get("test_ids") or {}).items())
    return {"ids": ids, "proved": proved, "commands": commands,
            "files": files, "names": names, "tests": tests,
            "decided": list(decided)}


CODE = re.compile(r"`([^`]+)`")


def _which(said, items):
    """-> the index of the one of `items` that `said` names, by its words, or
    by the names it quotes in backticks when every one is in the item: bare,
    it names the first there is; None for none. an item read inside `said`,
    or the names it quotes, count only when they say enough to name one."""
    want = handoff.norm(said).strip(" .:;<>")
    if not want:
        return 0 if items else None
    quoted = CODE.findall(said)
    for n, i in enumerate(items):
        head = handoff.norm(i.split("\n")[0]).split(" - ")[0].strip()
        if want in handoff.norm(i) or (_names_one(head) and head in want):
            return n
        if _names_one(" ".join(quoted)) and all(q in i for q in quoted):
            return n
    return None


def _among(said, items):
    return _which(said, items) is not None


def _names_one(text):
    """whether `text` says enough to name one item: three words or twelve
    letters. a bare label names none, however many items there are."""
    words = handoff.norm(text).strip(" .:;<>")
    return len(words.split()) >= 3 or len(words) >= 12


OWN = re.compile(r"\b(WOULD PASS|CATCH)\b")
NOTE = re.compile(r"\s+\(|\s*[;,]\s+")
LINES = re.compile(r"^(?:(?:new|changed|added)\s+)?lines?\s+(\d+)"
                   r"(?:\s*-\s*(\d+))?$", re.I)
CALLED = re.compile(r"^`([A-Za-z_][\w.]*)(?:\(\))?`$"
                    r"|^([A-Za-z_]*_[\w.]*|[A-Za-z_][\w.]*\(\))$")


def led(said, block, record, step=None):
    """whether the record holds what one `led to:` names (`held_at`)."""
    return bool(held_at(said, block, record, step))


# what `held_at` says of a `led to:` that led to nothing
LED_NOWHERE = "nothing"


def held_at(said, block, record, step=None):
    """-> where the record holds what one `led to:` names, "" when it does
    not: `nothing` always (LED_NOWHERE); a TRIED or ASSUMED item among the
    block's own, by its words; a QUESTION the block asks, bare or by its
    words; a DECIDED one among the rulings on record or the `DECIDED:` line
    a lead answered with when its decision went on record (`ruled`), by its
    words, never another step's `DECIDED:` line, nor a DECIDED
    section a step wrote into its own block, which is its own choice; the
    step's own WOULD PASS and CATCH lines, by name; a `<file>:<lines>` in
    the diff, its lines among the lines the change covers; a test id the red
    proof or a gate holds, one in a test file the red proof holds with no id
    listed, or one the run added or changed in a test file. a line that
    leads with a file or a test id and goes on with a note is held to what
    it leads with: a function the change touches in that file, its lines,
    each further file or test id it lists."""
    said = _unquoted(said or "")
    step = step or {}
    if not said:
        return ""
    if said.lower().rstrip(".") in NOTHING:
        return LED_NOWHERE
    m = LED.match(said)
    if m:
        kind, rest = m.group(1).upper(), m.group(2)
        if kind != "QUESTION" and not _names_one(rest):
            return ""
        if kind in ("TRIED", "ASSUMED"):
            n = _which(rest, block.get(kind.lower()) or [])
            return "" if n is None else (kind + " item " + str(n + 1)
                                         + " of its handoff")
        if kind == "QUESTION":
            return "a QUESTION of its handoff" if _among(
                rest, [q["question"] for q in block.get("questions") or []]
                + (block.get("other") or {}).get("NEEDS", [])) else ""
        own = [step["ruled"]] if step.get("ruled") else []
        n = _which(rest, [d.decided + " - " + d.why for d in record["decided"]]
                   + own)
        if n is None:
            return ""
        if n < len(record["decided"]):
            return "decisions.md " + stamp(record["decided"][n])
        return "its DECIDED line"
    named = OWN.findall(said)
    if named:
        would = step.get("would")
        if not would or ("CATCH" in named and not would[1]):
            return ""
        return "its " + " and ".join(sorted(set(named), reverse=True)) \
            + " lines"
    held = _held(said, record)
    if held:
        return held
    pieces = []
    for p in NOTE.split(said):
        p = p.rstrip(")") if p.count(")") > p.count("(") else p
        if _unquoted(p):
            pieces.append(_unquoted(p))
    if not pieces:
        return ""
    if pieces[0].lower().rstrip(".") in NOTHING:
        return LED_NOWHERE
    if not _shaped(pieces[0]):
        return ""
    out = []
    for p in pieces:
        if not _shaped(p):
            continue
        held = _noted(p, record)
        if not held:
            return ""
        if held not in out:
            out.append(held)
    return "; ".join(out)


def _unquoted(text):
    """-> `text` stripped, and the backticks round it taken off when no other
    is inside."""
    text = text.strip()
    inner = text.strip("`")
    return text if "`" in inner else inner.strip()


def _shaped(piece):
    """whether a piece of a `led to:` leads with a file or a test id rather
    than prose."""
    word = _path(piece.split()[0])
    return "::" in word or "/" in word or bool(SPOT.match(word)) \
        or bool(re.search(r"\w\.\w+$", word))


def _noted(piece, record):
    """-> where the record holds a file or a test id with what follows it:
    its lines (`new lines 4-6`), a function quoted after it, or a note; ""
    when it does not."""
    head, _, rest = piece.partition(" ")
    rest = rest.strip()
    if not rest:
        return _held(head, record)
    lines = LINES.match(rest)
    if lines:
        return _held(head + ":" + lines.group(1)
                     + ("-" + lines.group(2) if lines.group(2) else ""),
                     record)
    called = CALLED.match(rest)
    if not called:
        return "" if rest.startswith("`") else _held(head, record)
    name = (called.group(1) or called.group(2)).rstrip("()").split(".")
    for have, names in record.get("names", {}).items():
        if _tail(head, have) and all(n in names for n in name):
            return ("the diff of " + have + ", in `" + ".".join(name)
                    + "`")
    return ""


def _span(a, b):
    return str(a) if a == b else str(a) + "-" + str(b)


CASE = re.compile(r"(::[^\[\]]+)\[[^\[\]]*\]$")


def _held(said, record):
    """-> where the record holds one file, `<file>:<lines>` or test id, ""
    when it does not. a test id with a case (`::test_x[1]`) is held as it
    is, or else as its plain id: a record that holds `test_x` holds every
    case of it, one that holds only `test_x[1]` holds no other."""
    held = _held_one(said, record)
    plain = CASE.sub(r"\1", said)
    if held or plain == said:
        return held
    return _held_one(plain, record)


def _held_one(said, record):
    if "::" not in said:
        spot = SPOT.match(said)
        path = spot.group(1) if spot else said
        for have, spans in record["files"].items():
            if not _tail(path, have):
                continue
            if not spot or not spans:
                return "the diff of " + have
            first = int(spot.group(2))
            last = int(spot.group(3) or first)
            hit = [(a, b) for a, b in spans if a <= last and first <= b]
            if hit:
                return ("the diff of " + have + ", lines "
                        + ", ".join(_span(a, b) for a, b in hit))
    for i in record["ids"]:
        if _tail(said, i):
            return "test " + i
    if "::" in said:
        for f in record.get("proved", ()):
            if _tail(said.split("::")[0], f):
                return "the red proof's test file " + f
        for have, written_ids in (record.get("tests") or {}).items():
            for i in written_ids:
                if _tail(said, i):
                    return ("the diff of " + have + ", in `"
                            + i.split("::", 1)[1] + "`")
        for c in record["commands"]:
            if said in c:
                return "a gate's command: " + c
    return ""


def reasons(passes, record):
    """-> [(role, [line]), ...] for every role that gave a reason and every
    step that writes a file, the role's reasons once each in the order given:
    `because <reason> (<from>) -> <what it led to>`, or `-> (not in the
    record)`. a writing step that gave none says `none given`; one that
    handed over no block is under not verified as missing already. and the
    count the record does not hold."""
    out, unheld = [], []
    for p in passes:
        b = p["block"]
        if not _present(b):
            continue
        mine = next((r for r in out if r[0] == p["role"]), None)
        if mine is None:
            mine = (p["role"], [])
            out.append(mine)
        for item in b.get("because") or []:
            r = handoff.reason(item)
            held = led(r["led_to"], b, record, p)
            line = ("because " + r["reason"] + " (" + (r["from"] or "own read")
                    + ") -> " + (r["led_to"] if held else UNHELD))
            if line not in mine[1]:
                mine[1].append(line)
                if not held:
                    unheld.append((p["role"], r))
    writing = set(p["role"] for p in passes if p.get("writes") in WRITING)
    out = [(role, lines or [front.NO_REASON]) for role, lines in out
           if lines or role in writing]
    return out, unheld


def evidence(p, record):
    """-> where the record holds what each reason `p` gave led to, once each,
    for every reason that led to something the record holds: the runner's
    words for it, never the reason's own."""
    out = []
    b = p["block"]
    if not _present(b):
        return out
    for item in b.get("because") or []:
        cite = held_at(handoff.reason(item)["led_to"], b, record, p)
        if cite and cite != LED_NOWHERE and cite not in out:
            out.append(cite)
    return out


# the label of a role's reasons in the why section, after the role
REASONS_OF = front.REASONS
UNSHOWN = "- reasons the record does not show: "


def without_reasons(text):
    """-> handoff.md's text with the steps' own reasons taken out: the why
    section's reasons under each role, the reasons section, and the reasons
    not verified lists. what is left is the record as it was."""
    out = []
    section = labelled = False
    for line in text.split("\n"):
        if line.startswith("## "):
            section, labelled = line == "## reasons", False
        if section:
            continue
        if line.endswith(REASONS_OF):
            labelled = True
            continue
        if labelled and line.startswith("- "):
            continue
        labelled = False
        if not line.startswith(UNSHOWN):
            out.append(line)
    return "\n".join(out)


# what `_money` says was written again, inside the brackets of a pass's cost
AGAIN_BESIDE = re.compile(r"^(- [^(]*s \([^()]*), " + trace.AGAIN
                          + r"[^,()]*\)")


def without_again(text):
    """-> handoff.md's text with what was paid to write context again taken
    out of its retro section: the retro is handed the same words whether a
    session's cache lapsed or not."""
    lines = text.split("\n")
    first, end = section(lines, "retro") or (0, 0)
    return "\n".join(lines[:first] + [
        AGAIN_BESIDE.sub(r"\1)", l) for l in lines[first:end]
        if not l.startswith("- " + trace.AGAIN)] + lines[end:])


def ended(stopped, unsure=(), part=()):
    """-> the words after the run id: the outcome first, then for a stop
    where and why."""
    out = outcome(stopped, unsure, part)
    if not stopped:
        return out
    why = stopped.get("why") or ""
    out = out + " at " + stopped["at"]
    return out + (" - " + stops.flat(why) if why else "")


RUNS_AGAIN = ", which runs again when carried on"
CARRIED_UNDER = "; what carries it on is under needs the operator"


def left_undone(stopped, needs, changes):
    """-> the plain line a stopped run's "not done" leads with: where it
    stopped, the steps its needs section says are left to run, and what
    git says the run changed, counted as the changed line counts it
    (`run_files`). None on a run that did not stop."""
    if not stopped:
        return None
    from agentweft.orchestrate import park

    at = stopped["at"]
    if stopped["cause"] == stops.DECLINED:
        return ("not done: the work the task asked for; " + at
                + " declined it, and the run ends on that")
    if stopped["cause"] == stops.NO_CHANGE:
        return ("not done: nothing, by decision; " + at + " found nothing to"
                " change, and the run ends on that")
    if stopped["cause"] == stops.NONE_AGAIN:
        return ("not done: the work the operator's answer asked for; " + at
                + " found nothing to change after it, and the run stops for"
                " the operator")
    left = park.left_of(needs)
    out = "not done: the run stopped at " + at
    if left is not None and at not in left \
            and "stopped after  " + at not in (needs or ()):
        out = out + RUNS_AGAIN
        if left == []:
            out = out + ","
    if left:
        out = out + "; left to run" + (" after it" if at not in left
                                       else "") + ": " + ", ".join(left)
    elif left == []:
        return out + " with no step left to run after it" + CARRIED_UNDER
    else:
        out = out + "; the steps after it have not run"
    if not changes.get("git"):
        return out
    files = run_files(changes)[0]
    if not files:
        return out + "; nothing in the tree changed"
    return (out + "; the " + (str(len(files)) + " files" if len(files) > 1
                              else "file") + " it changed "
            + ("are" if len(files) > 1 else "is") + " not taken as done")


def asks(passes):
    """-> the lines a step wrote that only a person can answer: a NEEDS or
    REFUSED line with its cites and options, read by the verb parser."""
    out = []
    for p in passes:
        v = p["verbs"]
        every = p.get("asks") or []
        if len(every) > 1:
            for n, each in enumerate(every, 1):
                out.append("- " + p["role"] + " asks " + str(n) + ": "
                           + each.needs)
                out.extend("  cites: " + c for c in each.cites)
                out.extend("  option: " + o for o in each.options)
            if v.refused:
                out.append("- " + p["role"] + " refused: " + v.refused)
            continue
        if v.needs:
            out.append("- " + p["role"] + " asks: " + v.needs)
        if v.refused:
            out.append("- " + p["role"] + " refused: " + v.refused)
        if v.needs or v.refused:
            out.extend("  cites: " + c for c in v.cites)
            out.extend("  option: " + o for o in v.options)
    return out


def _grouped(found):
    """[(path, range)] -> "a.py:1-2, 9-12; b.py (whole file)", in the order
    first read."""
    order, spans = [], {}
    for path, span in found:
        if path not in spans:
            order.append(path)
            spans[path] = []
        if span not in spans[path]:
            spans[path].append(span)
    return "; ".join(path + " (whole file)" if "" in spans[path]
                     else path + ":" + ", ".join(spans[path])
                     for path in order)


ITEM_PATH = re.compile(r"[`\"']?([^\s:,;`\"'()]+)[`\"']?(?::\d+(?:[,\-]\d+)*)?")
ITEM_JOIN = re.compile(r"\s*(?:,|\band\b)\s*")


COMMAND_WORDS = frozenset((
    "git", "grep", "egrep", "fgrep", "rg", "cat", "head", "tail", "sed", "awk",
    "nl", "less", "more", "bat", "find", "ls", "wc", "diff", "python",
    "python3", "py", "pytest"))


def _led_by_command(item):
    words = item.strip().split()
    return bool(words) and words[0].strip("`\"'") in COMMAND_WORDS


def item_paths(item):
    """-> the files a READ line names at its head: the first word, and each
    word after a comma or an `and` that looks like a path, without the
    lines, quotes or the punctuation that closes it. a line that starts
    with a command (`git diff <sha> -- <file>`) names the path-like words
    before its ` - `, never the command word."""
    if _led_by_command(item):
        out = []
        for word in item.strip().split(" - ")[0].split()[1:]:
            m = ITEM_PATH.match(word.strip("()[]"))
            path = m.group(1).rstrip(".").replace("\\", "/") if m else ""
            if path and not path.startswith("-") and (
                    "/" in path or "." in path) and path not in out:
                out.append(path)
        return out
    out, text = [], item.strip()
    while True:
        m = ITEM_PATH.match(text)
        if not m:
            break
        path = m.group(1).rstrip(".").replace("\\", "/")
        if not path or out and "/" not in path and "." not in path:
            break
        out.append(path)
        text = text[m.end():]
        join = ITEM_JOIN.match(text)
        if not join:
            break
        text = text[join.end():]
    return out


def _named(item, paths):
    """whether every file a READ line a step wrote names is one of `paths`;
    a folder the command of a line led by one named, `<folder>/`, is named
    by a file of `paths` inside it."""
    said = item_paths(item)
    led = _led_by_command(item)
    return bool(said) and all(
        any(s == p or p.endswith("/" + s) or s.endswith("/" + p)
            or led and s.endswith("/") and (p.startswith(s)
                                            or ("/" + s) in p)
            for p in paths) for s in said)


def line_count(data):
    """-> how many lines `data`, a file's bytes, holds: a last line with no
    line break after it is one."""
    return data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)


def past_end(block, place, changed=None):
    """-> {"cite", "lines", "changed"} for each `<file>:<lines>` the block
    names (`handoff.cites`) whose last line is past the end of that file as
    the place holds it now: the cite from the top of the place, the file's
    line count, and what `changed(path, bytes)` says of whether the step
    changed the file (True, False, None for not known; None with no
    `changed`). a file not in the place, or not there, is not read, and a
    share the place is not on is never asked for one."""
    from agentweft.guardrails.gates.redtest_gate import other_share

    if place is None:
        return []
    root = Path(place).resolve()
    out = []
    for path, first, last in handoff.cites(block):
        if other_share(path, place):
            continue
        try:
            target = (root / path).resolve()
            rel = target.relative_to(root).as_posix()
        except (ValueError, OSError):
            continue
        try:
            data = target.read_bytes() if target.is_file() else None
        except OSError:
            data = None
        if data is None or last <= line_count(data):
            continue
        cite = rel + ":" + _span(first, last)
        if any(f["cite"] == cite for f in out):
            continue
        out.append({"cite": cite, "lines": line_count(data),
                    "changed": changed(rel, data) if callable(changed)
                    else None})
    return out


def _past_said(found):
    how = {False: "", True: " after this step, which changed the file",
           None: " after this step, which may have changed the file"}
    return "; ".join(f.get("cite", "") + " (" + str(f.get("lines")) + " lines"
                     + how.get(f.get("changed"), how[None]) + ")"
                     for f in found if isinstance(f, dict))


def past_counts(passes, changes=None):
    """-> {file: its line count} for each file the run's own past-end check
    found a cite past the end of (`past_end`), the newest pass's count. with
    `changes`, a file the run changed is left out, since the count may not be
    the file as the run leaves it, and in a place git cannot speak for no
    file has a count."""
    if changes is not None and not changes.get("git"):
        return {}
    touched = set(f[0].replace("\\", "/") for f in
                  (changes or {}).get("files") or ())
    out = {}
    for p in passes:
        for f in (p.get("facts") or {}).get("past_end") or []:
            if isinstance(f, dict) and isinstance(f.get("lines"), int):
                out[f.get("cite", "").rpartition(":")[0]] = f["lines"]
    return dict((k, n) for k, n in out.items()
                if k.replace("\\", "/") not in touched)


A_CITE = re.compile(r"(?<![\w./\\-])((?:\.[/\\])?[\w./\\-]+):(\d+)(?:-(\d+))?"
                    r"(?![\w-])")
PAST_SAID = " (past the file's end: it has {n} lines)"


def past_marked(text, counts):
    """-> `text` with each `<file>:<line>` or `<file>:<a>-<b>` whose last
    line is past the line count the run's past-end check read for that file
    (`past_counts`) marked so beside it; a file that check never read is
    left as it is."""
    if not counts or not text:
        return text

    def mark(m):
        path = m.group(1).replace("\\", "/")
        path = path[2:] if path.startswith("./") else path
        n = counts.get(path)
        last = int(m.group(3) or m.group(2))
        if n is None or last <= n:
            return m.group(0)
        return m.group(0) + PAST_SAID.format(n=n)
    return A_CITE.sub(mark, text)


def read_lines(passes):
    """the files and ranges each pass read, from its transcript, and the
    READ lines the step wrote beside them; a file only a shell command names
    is said as that, since what the command printed is not read here. a READ
    line naming a file no call of its transcript printed or searched is
    marked so, or as named in a shell command, and so is every
    `<file>:<lines>` its block named past the end of the file as the step
    left it (`past_end`)."""
    out = []
    for p in passes:
        found = p.get("facts", {}).get("read")
        said = p["block"]["read"] if _present(p["block"]) else []
        past = p.get("facts", {}).get("past_end") or []
        if found is None and not said and not past:
            continue
        paths = [path for path, _ in found or []]
        paths.extend(p.get("facts", {}).get("searched") or [])
        shell = [path for path in p.get("facts", {}).get("shell") or []
                 if path not in paths]
        if found is None:
            out.append("- " + at(p) + ": no transcript to read it from")
        elif found or shell:
            out.append("- " + at(p) + " read: " + "; ".join(filter(None, [
                _grouped(found) if found else "",
                IN_SHELL + ", ".join(shell) if shell else ""])))
        else:
            out.append("- " + at(p) + " read no file, by its transcript")
        for item in said:
            out.append(("  said: " if found is None or _named(item, paths) else
                        "  said, only named in a shell command: "
                        if _named(item, shell) else
                        "  said, not in its transcript: ") + item)
        if past:
            out.append("  cites past a file's last line: " + _past_said(past))
    return out or [NO_READ]


IN_SHELL = "in shell commands, by the files they name: "
NO_READ = "- no pass has a transcript or a READ line"


SPEC_REF = re.compile(r"[\w./-]+\.md:\d+(?:-\d+)?")


def spec_for(test, blocks):
    """-> " - encodes <spec line> (<role>)" from the first line a step wrote
    naming the test and a spec line, "" when none did."""
    name = (test or "").split("::")[-1]
    if not name:
        return ""
    for role, b in blocks:
        if not _present(b):
            continue
        items = [i for key in ("did", "must_not_miss", "assumed", "doubts")
                 for i in b[key]] + [i["claim"] for i in b["verified"]]
        for item in items:
            ref = SPEC_REF.search(item)
            if name in item and ref:
                return " - encodes " + ref.group(0) + " (" + role + ")"
    return ""


def _money(facts):
    if facts.get("cached"):
        return "cached"
    if trace.no_call(facts):
        return "no call"
    cost = facts.get("cost")
    if not isinstance(cost, (int, float)) or isinstance(cost, bool):
        return "cost not stated"
    out = "$%.4f" % cost
    came = facts.get("cost_from") or {}
    if came:
        out = out + ", " + ", ".join(k + " x" + str(n)
                                     for k, n in sorted(came.items()))
    again = trace.again_said([facts])
    return out + (", " + again if again else "")


def retro(passes):
    """one line per pass: its seconds and cost, its outcome when not ok, the
    gates it failed, what each gate could not do, its retries, the limit and
    refusals it met, the shell trouble it recovered from; then one line per
    send-back with why."""
    out = []
    for p in passes:
        f = p.get("facts") or {}
        said = []
        if p["outcome"] == "redo":
            said.append("sent back")
        elif p["outcome"] not in ("ok", ""):
            said.append(p["outcome"])
        said.extend("failed " + g["gate"] + (" - " + stops.flat(g["detail"])
                                             if g["detail"] else "")
                    for g in p["gates"] if not g["ok"])
        said.extend("issue: " + stops.flat(g["issue"]) for g in p["gates"]
                    if g.get("issue"))
        for cause, n in sorted((f.get("retries") or {}).items()):
            if not n:
                continue
            if cause == "outage":
                said.append("limit events " + str(n))
            elif cause == "fatal":
                said.append("refused calls " + str(n))
            else:
                said.append("retried after " + cause + " " + str(n))
        for key, words in (("shell_writes_denied", "shell writes refused"),
                           ("shell_trap_recoveries", "shell-trap recoveries"),
                           ("background_killed", "leftover processes ended")):
            if f.get(key):
                said.append(words + " " + str(f[key]))
        took = p["seconds"] if p["seconds"] is not None else 0
        out.append("- " + at(p) + " " + str(took) + "s (" + _money(f) + ")"
                   + won_words(p) + ": " + ("; ".join(said) or "no events"))
    out.extend("- " + p["step"] + " sent the work back: " + p["redo_why"]
               for p in passes if p["outcome"] == "redo" and p["redo_why"])
    if not out:
        return ["- no step ran"]
    return out + bought(passes)


def _tally(passes):
    seconds = round(sum(p["seconds"] or 0 for p in passes), 1)
    costs = [(p.get("facts") or {}).get("cost") for p in passes
             if not trace.no_call(p.get("facts"))]
    stated = [c for c in costs if isinstance(c, (int, float))
              and not isinstance(c, bool)]
    out = (str(len(passes)) + (" pass" if len(passes) == 1 else " passes")
           + ", " + str(seconds) + "s, $%.4f" % sum(stated))
    if len(stated) < len(costs):
        out = out + ", cost not stated on " + str(len(costs) - len(stated))
    return out


def won_words(p):
    """-> what a pass won, in words: `won` as the line keeps it, one of
    `trace.WON`; the retro's own product, the facts and the nice-to-do
    tickets it wrote and the items refused, in place of a `none` that would
    read as nothing bought; and the checks a pass that won nothing still
    made."""
    f = p.get("facts") or {}
    if not f.get("won"):
        return ""
    kept = f.get("kept_facts")
    if p["step"] == retro_step() and kept is not None:
        tickets = kept.get("tickets") or []
        written = [i for i in kept.get("written") or [] if i not in tickets]
        return (", won facts " + str(len(written))
                + ", tickets " + str(len(tickets))
                + " (" + str(len(kept.get("refused") or [])) + " refused)")
    if f["won"] == "none" and f.get("checked") is not None:
        return ", won none, checked " + str(f["checked"])
    if f["won"] in ("checked", "gate-checked", trace.SAID) \
            and f.get("checked"):
        return ", won " + f["won"] + " " + str(f["checked"])
    return ", won " + f["won"]


def retro_step():
    from .retro import STEP

    return STEP


def _cost(p):
    c = (p.get("facts") or {}).get("cost")
    return c if isinstance(c, (int, float)) and not isinstance(c, bool) else 0


def _unstated(passes):
    """-> ", cost not stated on n" for the passes whose cost is not known,
    so a sum of the rest never reads as their price."""
    n = sum(1 for p in passes if not trace.no_call(p.get("facts")) and (
        not isinstance((p.get("facts") or {}).get("cost"), (int, float))
        or isinstance(p["facts"]["cost"], bool)))
    return ", cost not stated on " + str(n) if n else ""


def bought(passes):
    """the spend and seconds of every pass summed by what it won, `none`
    always among them; what the gates and police refused; the spend on
    passes that won nothing and checked nothing, on passes only their own
    word checked that found nothing, and on the lead's plan checked by its
    own word alone, each apart, then what bought clarity, with the retro's
    upkeep beside them and never in them; then the total, which is the sum
    of the steps."""
    groups = {}
    for p in passes:
        groups.setdefault((p.get("facts") or {}).get("won") or "not recorded",
                          []).append(p)
    groups.setdefault("none", [])
    order = list(trace.WON) + ["not recorded"]
    out = ["- won " + k + ": " + _tally(groups[k]) for k in order
           if k in groups]
    refused = {}
    for p in passes:
        for gate in (p.get("facts") or {}).get("prevented") or ():
            refused[gate] = refused.get(gate, 0) + 1
    if refused:
        out.append("- prevented: " + str(sum(refused.values())) + " refusal"
                   + ("" if sum(refused.values()) == 1 else "s") + " ("
                   + ", ".join(g + ": " + str(n)
                               for g, n in sorted(refused.items())) + ")")
    upkeep = [p for p in passes if p["step"] == retro_step()]
    idle = [p for p in passes if p not in upkeep
            and (p.get("facts") or {}).get("won") == "none"
            and (p.get("facts") or {}).get("checked") is not None]
    waste = [p for p in idle if not p["facts"]["checked"]]
    # a line written before `checked` and `held` were labels says none with
    # the checks it made: that is the same clarity bought
    price = [p for p in idle if p["facts"]["checked"]] + [
        p for p in passes if p not in upkeep
        and (p.get("facts") or {}).get("won") in trace.CLARITY]
    out.append("- USD on steps that won nothing and checked nothing: $%.4f of"
               " $%.4f" % (sum(_cost(p) for p in waste),
                          sum(_cost(p) for p in passes)) + _unstated(waste))
    said = [p for p in passes if p not in upkeep
            and (p.get("facts") or {}).get("won") == trace.SAID]
    word = [p for p in said if not p.get("lead")]
    plan = [p for p in said if p.get("lead")]
    out.append("- USD on steps checked only by their own word that found"
               " nothing: $%.4f" % sum(_cost(p) for p in word)
               + _unstated(word))
    out.append("- USD on the lead's plan, checked only by its own word: $%.4f"
               % sum(_cost(p) for p in plan) + _unstated(plan))
    out.append("- USD on steps that bought clarity, checked "
               + str(sum((p["facts"].get("checked") or 0)
                         - (p["facts"].get("checked_said") or 0)
                         for p in price))
               + " and held " + str(sum(1 for p in price
                                        if p["facts"]["won"] == "held"))
               + ": $%.4f" % sum(_cost(p) for p in price) + _unstated(price))
    if upkeep:
        out.append("- upkeep, not waste: the retro $%.4f"
                   % sum(_cost(p) for p in upkeep))
    again = trace.again_said([p.get("facts") or {} for p in passes])
    if again:
        out.append("- " + again + ", context the same session had read"
                   " before")
    return out + thought(passes) + ["- total: " + _tally(passes)]


def thought(passes):
    """-> the thinking tokens summed by role, each with the effort its
    transcripts ran at, and the passes whose provider did not say; nothing
    when no pass said."""
    by, at, unsaid = {}, {}, 0
    for p in passes:
        f = p.get("facts") or {}
        n = f.get("thinking")
        if not isinstance(n, int) or isinstance(n, bool):
            unsaid += 1
            continue
        role = p.get("role") or p["step"]
        by[role] = by.get(role, 0) + n
        used = (f.get("effort") or {}).get("used") \
            if isinstance(f.get("effort"), dict) else None
        if used:
            at.setdefault(role, set()).add(used)
    if not by:
        return []
    said = [role + " " + str(n) + (" at " + ", ".join(sorted(at[role]))
                                   if role in at else "")
            for role, n in by.items()]
    if unsaid:
        said.append("not said on " + str(unsaid) + " pass"
                    + ("" if unsaid == 1 else "es"))
    return ["- thinking tokens by role: " + ", ".join(said)]


AFTER = " (after this handoff was written)"


def section(lines, heading):
    """-> (first, end) of `## heading`'s lines below its heading, end the
    index past the last; None when the handoff has no such section."""
    if "## " + heading not in lines:
        return None
    first = lines.index("## " + heading) + 1
    end = next((n for n in range(first, len(lines))
                if lines[n].startswith("## ")), len(lines))
    while end > first and not lines[end - 1].strip():
        end -= 1
    return first, end


def under(lines, heading, more):
    """add the lines `more` at the end of `## heading` in the handoff's
    `lines`, in place."""
    found = section(lines, heading)
    if found:
        lines[found[1]:found[1]] = more


def _lead_kept(passes):
    """-> the head's line for each edit of the retro that stays on a confirm
    of the lead's with words under it, those words whole."""
    from agentweft.guardrails.retrofence import KEPT

    return ["retro: changed " + e["path"] + "; " + lead.kept_saying(e)
            for p in passes for e in ((p.get("facts") or {}).get(
                "kept_facts") or {}).get("edits") or []
            if e.get("gate") == KEPT and lead.kept_saying(e)]


def _before_edits(lines, passes):
    """say of each suite the head holds to be green on the final state, in
    place, that it was before the retro's edits, when one of them is kept."""
    from agentweft.guardrails.retrofence import KEPT
    from agentweft.guardrails.testledger import FINAL, files_said

    files = {e["path"] for p in passes for e in ((p.get("facts") or {}).get(
        "kept_facts") or {}).get("edits") or [] if e.get("gate") == KEPT}
    head = next((n for n, l in enumerate(lines) if l.startswith("## ")), 0)
    for n in range(head if files else 0):
        said, on, _ = lines[n].partition(", " + FINAL)
        if on and said.startswith("- "):
            lines[n] = said + ", green, before the retro's edit of " \
                + files_said(files)


def after_retro(path, every, spend, police=None, added=1, ticketed=(),
                clock=None, changes=None):
    """the handoff the retro read, once the retro has run: the retro's pass
    in the retro section with the sums taken again over every pass, the
    cites past a file's end of the `added` passes the retro added at the end
    of `every` (its own, a lead's at what it escalated) in the read section,
    and the run's spend as it stands. `every` is every pass, the retro's
    last. `police` is the police section with what police saw of the retro,
    None when police did not read it. each spec line the retro found out of
    date goes on the head, under the one decision, as a question the run did
    not wait on (`front.stale_lines`); what the run took and cost is said
    again, on the title or on a stopped run's line, `clock` with the retro's
    seconds in its wall. a
    broken fact check on the head whose matched file the retro kept a
    nice-to-do on (`ticketed`, the files of its tickets) leaves the head: it
    is carried by the ticket. `changes` is `Tree.changes()` read after the
    retro (`written_since`), None when it was not. a handoff that cannot be
    read is said and left."""
    try:
        lines = manifest.newest_handoff(Path(path).parent).read_text(
            encoding="utf-8").split("\n")
    except OSError as e:
        manifest.unwritten(path, e)
        return
    done = lines[0].partition(": ")[2].startswith(stops.DONE)
    n = 0 if done else next((n for n, l in enumerate(lines)
                             if n and " ran " in l and COST.search(l)), 0)
    said = list(COST.finditer(lines[n])) if clock and (done or n) else []
    if said:
        old = said[-1 if done else 0]
        lines[n] = lines[n][:old.start()] + cost(clock, spend) \
            + lines[n][old.end():]
    if changes:
        written_since(lines, changes)
    found = section(lines, "the one decision")
    if found and ticketed:
        first, end = found
        kept = []
        n = first
        while n < end:
            held = front.BROKEN_AT.match(lines[n + 1]) if n + 1 < end else None
            if lines[n].startswith(front.BROKEN_LINE) and held and \
                    held.group(1) in ticketed:
                n += 2
                continue
            kept.append(lines[n])
            n += 1
        if not any(l.startswith("- ") for l in kept):
            kept.insert(0, front.nothing(front.yours_in(lines)))
        lines[first:end] = kept
    stale = front.stale_lines([s for p in every for s in (
        (p.get("facts") or {}).get("kept_facts") or {}).get("stale") or []])
    found = section(lines, "the one decision")
    if found and stale:
        first, end = found
        if lines[first:end] == [front.NOTHING_WAITS]:
            lines[first:end] = stale
        else:
            lines[end:end] = stale
    past = ["- " + at(p) + " cites past a file's last line: "
            + _past_said(p["facts"]["past_end"])
            for p in every[len(every) - added:] if added > 0
            and (p.get("facts") or {}).get("past_end")]
    found = section(lines, "read")
    if found and past:
        first, end = found
        if lines[first:end] == [NO_READ]:
            lines[first:end] = past
        else:
            lines[end:end] = past
    found = section(lines, "retro")
    if found:
        first, end = found
        sums = [n for n in range(first, end) if lines[n].startswith("- won ")
                or lines[n].startswith("- total: ")]
        if sums:
            lines[sums[0]:sums[-1] + 1] = ([retro(every[-1:])[0] + AFTER]
                                           + bought(every))
    fell = (every[-1].get("facts") or {}).get("fell") if every else None
    heads = [n for n, l in enumerate(lines) if l.startswith("## ")]
    if fell and heads:
        put = heads[0]
        while put > 1 and not lines[put - 1].strip():
            put -= 1
        lines.insert(put, "retro: " + at(every[-1]) + " ran on "
                     + ("tier " + fell[0] if fell[0] else OWN_MODEL) + ", "
                     + fell[1] + ".")
    new = every[len(every) - added:] if added > 0 else []
    _before_edits(lines, new)
    said = _lead_kept(new)
    heads = [n for n, l in enumerate(lines) if l.startswith("## ")]
    if said and heads:
        put = heads[0]
        while put > 1 and not lines[put - 1].strip():
            put -= 1
        lines[put:put] = said
    found = section(lines, "run")
    if found:
        top = found[0]
        while top < found[1] and trace.SWITCHED in lines[top]:
            top += 1
        lines[top:top] = fallen(every[-1:])
        for n in range(*section(lines, "run")):
            if lines[n].startswith("- spend: "):
                lines[n] = "- spend: " + spend + ", the retro's call included"
                break
    found = section(lines, "police")
    if found and police:
        lines[found[0]:found[1]] = police
    elif police and not found and "## carry forward" in lines:
        put = lines.index("## carry forward")
        lines[put:put] = ["## police"] + police + [""]
    manifest.written_whole(path, redact("\n".join(lines)).encode("utf-8"))


def wall(passes, clock):
    """-> the line that puts this run's wall beside the seconds of its
    steps and its gates, and the runner's own, which is the rest: the three
    add up to the wall, unless fanned tasks ran at once."""
    steps = round(sum(p["seconds"] or 0 for p in passes), 1)
    gates = round(clock["gates"], 1)
    whole = round(clock["wall"], 1)
    # 0.3 - 0.1 - 0.2 rounds to -0.0, which prints as "-0.0"
    rest = round(whole - steps - gates, 1) + 0.0
    if rest < 0:
        return ("- wall " + str(whole) + "s: steps " + str(steps)
                + "s summed, past the wall because fanned tasks ran side by"
                " side, gates " + str(gates) + "s")
    return ("- wall " + str(whole) + "s: steps " + str(steps) + "s, gates "
            + str(gates) + "s, runner " + str(rest) + "s")


def changed_lines(changes):
    """the changed section: each file with its line counts, how it stands
    and the lines it covers, then what git status and git log print."""
    if not changes.get("git"):
        return ["- not a git checkout, so what changed is not recorded"]
    out = []
    spans = changes.get("ranges") or {}
    for path, a, d, how in changes["files"]:
        span = spans.get((path, how.split(",")[0]))
        out.append("- " + path + " +" + str(a) + " -" + str(d) + " (" + how
                   + ")" + (", lines " + span if span else ""))
    if not changes["files"]:
        out.append("- nothing changed in the tree")
    status = changes.get("status") or []
    out.append("- git status --short:" + ("" if status else " prints nothing"))
    out.extend("    " + l for l in status)
    start = changes.get("start")
    if not start:
        out.append("- git log: no commit to start from")
        return out
    log = changes.get("log") or []
    out.append("- git log --oneline " + start[:7] + "..HEAD:"
               + ("" if log else " prints nothing"))
    out.extend("    " + l for l in log)
    return out


def would_stop(passes):
    """-> what the newest red-first gate of `passes` that ran observed would
    stop the run (`Result.would`), then what each gate that runs observing,
    and each red-test and command gate, said at its step's newest pass, [] for
    nothing. what a step's pass said of the red proof is not one: the end
    reads the proof again (`gating.proof_at_end`)."""
    red, newest = [], {}
    for p in passes:
        nth = {}
        for g in p.get("gates") or []:
            if g.get("gate") == "red-first":
                if not g.get("skipped"):
                    red = list(g.get("would") or [])
                continue
            if g.get("gate") == undone.GATE:
                continue
            nth[g.get("gate")] = nth.get(g.get("gate"), 0) + 1
            observed = (g.get("detail") or "").startswith(base.OBSERVED) \
                or g.get("gate") in ("red-test", "command")
            newest[(p.get("step"), g.get("gate"), nth[g.get("gate")])] = \
                [w for w in g.get("would") or []
                 if not w.startswith(starttests.LEANS)] if observed else []
    seen = list(red)
    for said in newest.values():
        seen += [s for s in said if s not in seen]
    return seen


LEANS_MOST = 3


def leans(passes, moved=0):
    """-> what the newest start-tests line of `passes` says of a test the run
    was given that passed for the test side alone (`starttests.leaning`), as
    its step left the place, [] when a newer pass of that step has no such
    line. the place has changed since the first `moved` of them."""
    newer = set()
    for n, p in reversed(list(enumerate(passes))):
        for g in p.get("gates") or []:
            if g.get("gate") == starttests.NAME:
                return [] if p["step"] in newer else [
                    "as " + p["step"] + " left the place, "
                    + w[len(starttests.LEANS):]
                    + ("; the place has changed since" if n < moved else "")
                    for w in g.get("would") or []
                    if w.startswith(starttests.LEANS)]
        newer.add(p["step"])
    return []


APART_SAID = re.compile(r"^\d+ calls? \((\d+) on " + re.escape(budget.FOUND)
                        + r"[ ,]")
CAP_SAID = re.compile(r"^\d+ calls? \([^)]*?(\d+) on "
                      + re.escape(budget.CAP) + r",")


def build(run_id, flow_name, task, passes, changes, decided, spend,
          stopped=None, needs=None, command=None, before=(), started=None,
          found="", order="", left=None, suite=(), chained=None,
          skipped=(), kept="", worktree=(), headline="", signed=(),
          spec_files=None, clock=None, held=True, proof=None, shadowed=(),
          told=(), police=(), sized=(), unwired=(), goal=None, stale=(),
          part=(), lost=(), off=(), changed_at_end=None, edits=None,
          origin=None, unproved=(), proof_gone=(), proof_idle=(),
          project_file="", unseen=(), beside_lines=None, beyond=(),
          suites_said=(),
          found_ends=None, own_defect=False, named=((), ()), changed_red=(),
          empty="", home=False, spec_ruled=(), place_moved=False,
          stands=None):
    """-> the lines of handoff.md, titled with the run's id: `origin`, the
    id its first leg took, for a leg that carries a run on, else `run_id`.

    `beside_lines` takes the defects left beside the request, each once
    ([(defect, roles)]), and gives them back in the order the head says them,
    each with the words that follow it (`besides.lines`), and the command that
    starts a run on a ticket, "" for none; `beyond` is a line
    for each product file changed that nothing asked for (`besides.beyond`).
    `found_ends` gives what each defect a step found ends as (`ends_of`), read
    on the tree the run leaves; None reads it off the passes alone.
    `own_defect` says that one of them is left on the request's own path, so
    a run that got through ends done in part. `named` is a line for each ticket the request
    names that the run closed, and one for each that stays live with why
    (`tickets.close`). `changed_red` is each proved file whose red is not
    counted (`Order.not_counted`). `empty` is the acceptance checks and why
    they counted nothing (`acceptance.counted_nothing`), "" when they did.
    `home` says that the change of a run that got through is to be taken home
    with `agentweft patch`, which the head then ends on (`front.TAKE_HOME`).
    `stands` gives a constraint a step handed on as it stands at the end
    (`Run.stands`), None for each as written.

    `passes` is this run's passes in order and `before` the ones of the run
    it picked up, if any; `changes` is `Tree.changes()`; `decided` is every
    decisions.md entry in the place; `stopped` is {"cause", "why", "at"} for
    a run that stopped short, with the "question" it waits on when it asked
    one; `needs` is the park section's lines when the
    run waits for someone; `command` is the line that carries on; `found` is
    the investigator's answer when the flow ran one; `order` is the line on
    the red test the run holds before product code, "" for none; `left` is
    what a stop found of the tests the run added or changed (`leftred.check`);
    `suite` is the lines on the suite as the run found it (`baseline.lines`);
    `chained` is the head of steps.jsonl it was written from (`chain.head`).
    `skipped` is a line per reason the run skipped gates or cut steps by
    name for.
    `kept` is the line on the run's own commits, "" when it makes none.
    `worktree` is the section on the run's own worktree and `headline` its
    line at the top, both empty for a run in the tree it was started from.
    `project_file` is the line on a project file named with --project
    (`project.Held.said`), "" for the place's own.
    `suites_said` is a line on how each declared suite stands
    (`testledger.head`).
    `signed` is what the sign-off said of the change (`signoff.Signed`).
    `spec_files` is the flow's rule for the spec files, and `spec_ruled` what
    became of the lines an answer opened under `read-only`, under the product
    gaps (`ruledspec.on_head`).
    `clock` is {"wall", "gates"}, the seconds of this run and of its gates,
    None for no wall line.
    `held` is False when the flow orders tests before product code and the
    run's red-proof record holds no proof (`redorder.Order`).
    `proof` is the run's red proof (`redorder.Order.proof`), None for none.
    `unproved` is a line for each test of it that is not as it was proved as
    the run ends (`undone.unproved`), first of what would stop the run, and
    `proof_gone` its files and tests no longer in the place (`Order.gone`),
    `proof_idle` its tests switched off inside their file (`Order.idle`).
    `unseen` is a line for each test written again once the code was there and
    never seen red (`Order.unseen`), the first of the head, with `leans`
    under them. `place_moved` is whether the place had changed since the
    passes of `before` when this leg took them up.
    `shadowed` is every tripwire hit of a run with `police: shadow`, a line
    each, and `police` that run's police section (`police.handoff_lines`),
    empty in any other mode. `told` is a line per passage addressed to an
    agent that a step read and took no action from (`police.read_lines`),
    empty with police off.
    `sized` is a line on the size of the change and one per reviewer it left
    out, empty for a flow with no `small_reviewers`. `unwired` is a line per
    def or class the run added that nothing in the product calls
    (`gating.unwired_lines`), printed under "changed". `stale` is each spec
    line the lead found out of date (`asking.finding_pass`), a question on
    the head the run did not wait on. `part` is the requested work a run
    that got through left undone (`undone.items`), listed first. `lost` is
    each test the run wrote and lost (`undone.observed`), under not done,
    and each part a step left that is observed only (`undone.taken_on`),
    every one of which is in a section of its own of the full record too.
    `off` is the steps the flow declares and `verify: off` took out
    (`FlowSpec.off`), a line on the head when there is one.
    `changed_at_end` is each found cite whose line still reads changed on the tree the run
    leaves (`changed_after`), None when that was not read.
    `edits` is the test-edits check's verdicts on the start tests, read on
    the tree the run leaves (`testedits.verdicts`), None when not read.
    """
    before, passes = uncounted(before, changed_red), uncounted(
        passes, changed_red)
    every = before + passes
    blocks = [(p["role"], p["block"]) for p in every]
    last = working(every)
    dug = investigate.sections(found)
    spans = front.taught([prompts.flow_path(flow_name)])
    first_line = request_line(task, spans)
    unsure = unproven(every)
    headed = "# " + flow_name + " " + (origin or run_id) + ": " + ended(
        stopped, unsure, part or own_defect)
    out = [headed, ""]
    leant = leans(every, len(before) if place_moved else 0)
    out.extend(list(unseen) + leant[:LEANS_MOST])
    if leant[LEANS_MOST:]:
        out.append("and " + str(len(leant) - LEANS_MOST) + " more, in the"
                   " full record below under tests and checks")
    unseen = list(unseen) + leant

    ran = " -> ".join(p["step"] + (" (sent back)" if p["outcome"] == "redo"
                                    else "") for p in passes)
    line = flow_name + " ran " + (ran or "nothing")
    if before:
        line = (flow_name + " picked up " + str(len(before)) + " earlier pass"
                + ("" if len(before) == 1 else "es") + " and ran "
                + (ran or "nothing"))
    if stopped:
        line = line + " in " + figures(clock or {"wall": sum(
            p["seconds"] or 0 for p in passes)}, spend, changes) + (
                " on: " + first_line if first_line else "")
    out.append(line + ("" if line.endswith((".", "!", "?")) else "."))
    if dug.get("CAUSE"):
        out.append(cause(dug["CAUSE"][0]))
    from agentweft.guardrails.gates.base import OBSERVED

    gates = [g for p in every for g in p["gates"]]
    seen = sum(1 for g in gates if g.get("skipped")
               and (g.get("detail") or "").startswith(OBSERVED))
    unrun = sum(1 for g in gates if g.get("skipped")) - seen
    passed = sum(1 for g in gates if g["ok"] and not g.get("skipped"))
    checks = (str(passed) + " of " + str(len(gates) + bool(empty))
              + " gates passed"
              + (", " + str(seen) + " observed" if seen else "")
              + (", " + str(unrun) + " skipped" if unrun else "")
              + (", 1 counted nothing (" + empty + ")" if empty else "")
              if gates or empty else "")
    made = (stopped or {}).get("checked") or []
    checks = "; ".join([c for c in [checks] if c] + [
        "1 check " + ("passed" if ok else "failed") + " (" + found + ")"
        for _, ok, found in made]) or "no gates ran"
    now = leftred.red_now(left) if stopped else ""
    out.append("suite: " + checks + ("; " + now if now else "")
               + "; red first: " + red_first(every, held, proof)
               + pins_said(every)
               + ("; " + order if order.startswith("tests skipped") else "")
               + "".join("; " + s for s in skipped) + ".")
    if changes.get("git"):
        out.append("changed: " + files_said(changes)
                   + ", " + str(len(changes["commits"])) + " commit"
                   + ("" if len(changes["commits"]) == 1 else "s")
                   + COUNTED_HERE + own_files(changes)
                   + ("; " + leftred.count(left) if leftred.count(left)
                      else "") + ".")
    else:
        out.append("changed: not a git checkout, so what changed is not"
                   " recorded here.")
    if tests_line(changes, edits):
        out.append(tests_line(changes, edits))
    if tooling_line(changes):
        out.append(tooling_line(changes))
    if off_line(off):
        out.append(off_line(off))
    if headline:
        out.append(headline)
    if project_file:
        out.append(project_file)
    out.extend(suites_said)
    creep = APART_SAID.search(spend or "")
    if creep:
        out.append("scope creep: " + budget.plural(int(creep.group(1)), "call")
                   + " on " + budget.APART + ".")
    capped = CAP_SAID.search(spend or "")
    if capped:
        out.append("redo cap: " + budget.plural(int(capped.group(1)), "call")
                   + " on " + budget.CAP + ", counted apart from the call"
                   " cap.")

    still = still_open(every, stopped)
    owed = rulings(changes, decided, spec_files, gates, edits)
    extra = [front.point(investigate.STEP, l[2:]) for l in
             investigate.listed(dug, "DECISIONS")]
    waits_on = ruling.asked_edits(stopped)
    extra.extend(front.point("runner", "rule on start test "
                             + r.item.replace("\\", "/") + " (" + r.how + ")")
                 for r in edits_owed(edits) if r.item not in waits_on)
    extra.extend(front.point("runner", "rule on " + l[2:]) for l in owed
                 if l.startswith("- spec ") and "UNRULED" in l)
    went = [p for p in still if p.get("went_on")]
    asking = stopped_at(every, stopped)
    waits = front.stopped_on(stopped, asking, every)
    if waits and asking:
        waits["at"] = next(n for n, p in enumerate(every) if p is asking[-1])
    points, taken = front.questions(every, extra,
                                    asking=went if waits else still,
                                    settled=settled(decided, every, run_id))
    on_record = record_of(every, changes, decided, proof)
    asks_decided = decided_asks(decided, every, run_id, gates, edits)
    by_lead, earlier = ruled_points(asks_decided, every)
    superseded = [p for p in points if p.get("at") in earlier
                  and not repeated(p, points, earlier[p["at"]])]
    points = [p for p in points if p.get("at") not in earlier]
    closed = answered_parks(decided, every, run_id)
    points = [p for p in points if p.get("at") not in closed]
    end = End(every, left, changed_at_end, decided, stopped=stopped)
    later = []
    for p in points:
        led = by_lead.get((p.get("at"), p.get("kind"), front.norm(p["text"])))
        if led:
            _, state, _ = settle(DECISION, led[1], end)
            later.append((p, led[0] if state == front.PROVED else ""))
            continue
        by = answered_by(p["text"], p.get("at"), every, on_record)
        _, state, _ = settle(ANSWER, by, end)
        later.append((p, by if state == front.PROVED else ""))
    found = front.clusters(([waits] if waits else [])
                           + front.stopped_also(stopped, waits, asking)
                           + [p for p, by in later if not by])
    front.argued(found, every)
    later = [(p, by) for p, by in later if by]
    teller = last and ((None if stopped else built_by(every)) or last)["role"]
    if last:
        why = [(teller + (" handed over this before the stop, not taken as"
                          " done:" if stopped else " did:"),
                did_of(every, teller))]
    else:
        why = [(None, ["no step handed over a block, so what was done is"
                       " only what git and the gates show in the full"
                       " record."])]
    gave, unheld = reasons(every, on_record)
    why.extend((role + REASONS_OF, lines) for role, lines in gave)
    dropped = []
    for line in ([role + ": " + i for role, b in blocks if _present(b)
                  for i in b["tried"]]
                 + [investigate.STEP + " ruled out: " + l[2:]
                    for l in investigate.listed(dug, "RULED OUT")]):
        if line not in dropped:
            dropped.append(line)
    why.append(("tried and dropped, and why:", dropped))
    why.append((front.STRUCK, struck_lines(every)))
    why.append((front.ASSUMED,
                [role + ": " + assumed(i) for role, b in blocks
                 if _present(b) for i in b["assumed"]]))
    files = [f[0].replace("\\", "/") for f in changes.get("files") or []] \
        if changes.get("git") else None
    beside_it, left_beside, put_right = (found_ends or ends_of)(every, end)
    why.append((front.ALSO_FIXED,
                [f["defect"] + (front.claim("fix, beside, its test")
                                + f["test"] if f["test"]
                                else ", no test names it")
                 + ("; " + besides.also_said(f) if f.get("also") else "")
                 + " (" + ", ".join(roles) + ")"
                 for f, roles in put_right if not f.get("why")]))
    why.append((front.CLOSED, list(named[0])))
    why.append((besides.BEYOND, list(beyond)))
    why.append((front.PUT_RIGHT, [besides.round_said(f, r)
                                  for f, r in put_right if f.get("why")]))
    placed_beside, take_up = beside_lines(left_beside) if beside_lines \
        else ([(f, r, "") for f, r in left_beside], "")

    def left_line(f, roles, words):
        return (f["defect"] + ("" if f["fixed"] is False
                               else ", " + red_said(f) if red_said(f)
                               else ", fixed or not, not said")
                + "".join("; " + said for said in (
                    f.get("why"), in_part(f), marked(f), later_said(f),
                    besides.also_said(f)
                    if not f.get("ticket") else besides.IN_TICKET
                    if f.get("also") else "", words) if said)
                + " (" + ", ".join(roles) + ")")

    def left_in(state):
        return [(x[0], left_line(*x)) for x in placed_beside
                if x[0]["state"] == state]

    own_left = [line for _, line in left_in(fate.OWN)]
    unsettled = [line for _, line in left_in(fate.UNSETTLED)]
    beside_left = besides.first_few(left_in(fate.BESIDE))
    only_found = besides.first_few(left_in(fate.FOUND))
    owned, open_still = len(own_left), len(unsettled)
    if take_up:
        (only_found or beside_left or unsettled or own_left).append(
            front.TAKE_UP + take_up)
    if not stopped:
        out[0] = " - ".join(filter(None, [
            headed + left_said(owned, open_still), " ".join(filter(None, [
                sentence(front._held(first_line, front.TASK_MOST))
                if first_line else "",
                figures(clock, spend, changes)]))]))
    settled_later, opened, overtaken = {}, [], []
    typed, untaken = typed_answers(every, end)
    for n, (role, b) in enumerate(blocks):
        if _present(b):
            for k, i in enumerate(b["not_verified"]):
                by = typed.get((n, "n", k)) or gate_answered(
                    i, n, every, end) or answered_by(i, n, every, on_record)
                if settle(ANSWER, by, end)[1] == front.PROVED:
                    settled_later[(n, i)] = by
                elif not by and said_again(every, n, "not_verified", i,
                                           run_id, closed) is False:
                    overtaken.append(role + ": " + i)
                else:
                    opened.append((n, i))
    doubted = []
    for n, (role, b) in enumerate(blocks):
        if not _present(b):
            continue
        for k, d in enumerate(front.parts(item) for item in b["doubts"]):
            if (id(b), k) in taken:
                continue
            if not typed.get((n, "d", k)) and said_again(
                    every, n, "doubts", d[0], run_id, closed) is False:
                taken.add((id(b), k))
                overtaken.append(role + ": " + d[0])
                continue
            doubted.append((n, k, d))
    pool = opened + [(n, d[0]) for n, _, d in doubted]
    pointers = {}
    for n, i in opened:
        by = reason_answered(i, n, every, on_record, pool)
        if by:
            pointers[front.norm(i)] = by
    for n, k, d in doubted:
        by = typed.get((n, "d", k))
        if settle(ANSWER, by, end)[1] == front.PROVED:
            taken.add((id(blocks[n][1]), k))
            later.append(({"role": blocks[n][0], "text": d[0]}, by))
            continue
        by = reason_answered(d[0], n, every, on_record, pool)
        if by:
            pointers[front.norm(d[0])] = by
    left_out = []
    for n, i in opened:
        if (n, i) in settled_later:
            continue
        line = blocks[n][0] + ": " + i
        if all(front.norm(i) != front.norm(l.split(": ", 1)[1])
               for l in left_out):
            left_out.append(line)
    left_out = [l + pointed(pointers, l.split(": ", 1)[1]) for l in left_out]
    plain = left_undone(stopped, needs, changes)
    seen = would_stop(every)
    not_done = [(None, [plain] if plain else []),
                (front.OWN_LEFT, own_left),
                (front.UNSETTLED, unsettled),
                (front.WOULD_STOP, list(unproved) + [
                    w for w in seen if not w.startswith(READ)]),
                (front.TO_READ, [w[len(READ):] for w in seen
                                 if w.startswith(READ)]),
                (NOT_TAKEN, untaken),
                (front.LOST_SEEN, list(lost)),
                ("not verified:", left_out),
                (front.UNDECIDED, [step + " unproven: " + line
                                   for step, line in unsure]),
                (front.DOUBTS_LEFT,
                 [text + " (" + who + ")" + pointed(pointers, text)
                  for text, who in front.doubts(every, taken)]
                 + [investigate.STEP + " saw and did not fix: " + l[2:]
                    for l in investigate.listed(dug, "RELATED")]),
                (front.STAY, list(named[1])),
                (front.BESIDE_LEFT, beside_left),
                (front.ONLY_FOUND, only_found),
                (front.CHECK_LEFT, check_left(every)),
                (front.CUT_STEPS, cut_lines(skipped)),
                (front.SHADOWED, list(shadowed)),
                (front.ADDRESSED, list(told))]
    stop = None
    if stopped and not (found and found[0]["kind"] in front.WAITS):
        carry = carry_on(needs, command)
        stop = (ended(stopped), front.DECLINED
                if stopped["cause"] in (stops.DECLINED, stops.NO_CHANGE)
                else front.CARRY,
                front.advice(stopped, carry[1].strip()
                             if carry[0] == CARRY_ON else ""))
    counts = past_counts(every, changes)
    led = [(past_marked(e[0], counts), past_marked(e[1], counts)) + tuple(e[2:])
           for e in lead_own_decisions(decided, every, run_id, gates, edits)
           + [entry[:6] for entry in asks_decided]]
    view = front.view(out, found, why, not_done,
                      front.gaps(found, changes.get("spec_changed", []),
                                 lead=not stop) + list(spec_ruled), stop=stop,
                      led=led,
                      fates=mark_fates(already_broken(every) + found_beside(
                          blocks, [(p.get("facts") or {}).get("found")
                                   for p in every]), [str(s) for s in lost],
                          end),
                      spread=spread_lines(gates), stale=stale,
                      broken=conventions_broken(every), part=part,
                      yours=owned + open_still,
                      answers=[(past_marked(q, counts), past_marked(a, counts),
                                when) for q, a, when in answers_given(
                                    decided, every, run_id)],
                      spans=spans, home=front.TAKE_HOME.format(
                          run=origin or run_id) if home and not stopped
                      else "")
    out[:] = view
    out.append("")
    out.extend(front.pointer(run_id))
    let_lines = lead_let_lines(decided, every, run_id)
    if let_lines:
        first_head = next((i for i, line in enumerate(out)
                           if line.startswith("## ")), len(out))
        out[first_head:first_head] = [LET_HEAD] + let_lines + [""]

    asked = asks(still)
    asked.extend("- " + investigate.STEP + " leaves to you: " + l[2:]
                 for l in investigate.listed(dug, "DECISIONS"))
    if stopped or asked:
        out.append("")
        out.append(NEEDS)
        out.extend(asked)
        red = leftred.lines(left) if stopped else []
        if red:
            if asked:
                out.append("")
            out.extend(red)
        if (asked or red) and stopped:
            out.append("")
        if needs:
            out.extend(needs)
        elif stopped:
            out.append(sentence(ended(stopped)))
            out.append("what " + stopped["at"] + " answered is in runs/"
                       + run_id + "/" + stopped["at"] + ".")
            if command:
                out.append("")
                out.append("to run again from there")
                out.append("  " + command)
    out.extend(worktree)

    short = [i for i in did_of(every, teller) if "- " + i not in view
             and not front.templated(i, spans)] if teller else []
    if short:
        out.append("")
        out.append(DID_MORE)
        out.extend("- " + teller + ": " + i for i in short)

    out.append("")
    out.append("## assumed - tell me if wrong")
    said = ["- " + role + ": " + assumed(i) for role, b in blocks
            if _present(b) for i in b["assumed"]]
    out.extend(said or ["- nothing assumed, or no step said"])

    asked_too = front.unprinted(found, front.shown(found, view))
    if asked_too:
        out.append("")
        out.append("## open questions")
        out.extend(asked_too)

    if later:
        out.append("")
        out.append(ANSWERED)
        out.extend("- " + p["role"] + ": " + p["text"]
                   + front.claim(ANSWER) + by for p, by in later)

    if superseded or overtaken:
        out.append("")
        out.append(SUPERSEDED)
        out.extend("- " + p["role"] + ": " + p["text"] for p in superseded)
        out.extend("- " + line for line in overtaken)

    out.append("")
    out.append("## doubts")
    said = ["- " + who + ": " + text for text, who in
            front.doubts(every, taken, by_line=False)]
    said.extend("- " + investigate.STEP + " saw and did not fix: " + l[2:]
                for l in investigate.listed(dug, "RELATED"))
    out.extend(said or ["- none raised"])

    if beside_it:
        out.append("")
        out.append("## found beside the change")
        out.extend("- " + ", ".join(roles) + ": " + f["defect"] + " - "
                   + beside_said(f, files) for f, roles in beside_it)

    parts_left = [s for s in lost
                  if getattr(s, "label", None) in front.AS_LEFT]
    if parts_left:
        out.append("")
        out.append(front.PARTS_LEFT)
        out.extend("- " + s for s in parts_left)

    if gave:
        out.append("")
        out.append("## reasons")
        out.extend("- " + role + ": " + line for role, lines in gave
                   for line in lines)
        out.append("- " + UNBACKED + ": " + str(len(unheld)))

    ran_checks = checked(every)
    if ran_checks:
        out.append("")
        out.append("## conformance")
        out.extend("- " + at(p) + ": " + c.get("fact", "") + " ("
                   + ", ".join(c.get("scope") or []) + ") "
                   + c.get("result", "") + ": " + c.get("check", "")
                   + (" - " + stops.flat(c["said"]) if c.get("said") else "")
                   for p, c in ran_checks)

    out.append("")
    out.append("## changed")
    out.extend(changed_lines(changes))
    out.extend(unwired)

    out.append("")
    out.append("## read")
    out.extend(read_lines(every))

    out.append("")
    out.append("## tests and checks")
    _, shown = replay(every)
    for p in every:
        if p["gates"]:
            for g in p["gates"]:
                detail = g["detail"]
                counted = red_counts(g, proof) if g is shown and g["ok"] \
                    else ""
                if counted:
                    detail = counted + "; each test is listed below"
                out.append("- " + at(p) + ": " + ("PASS " if g["ok"]
                                                       else "FAIL ")
                           + g["gate"] + (" - " + stops.flat(detail)
                                          if detail else "")
                           + (" (" + g["command"] + ")" if g["command"]
                              else ""))
        elif p.get("ungated"):
            out.append("- " + at(p) + ": no gates")
    out.extend("- " + stopped["at"] + ": " + ("PASS " if ok else "FAIL ")
               + name + " - " + found
               for name, ok, found in (stopped or {}).get("checked") or [])
    out.append("- red first: " + red_first(every, held, proof)
               + pins_said(every))
    out.extend("- " + s for s in sized)
    if order:
        out.append("- test order: " + order)
    out.extend("- " + line for line in unseen)
    if kept:
        out.append("- commits: " + kept)
    out.extend(suite)
    out.extend(signed)
    out.extend("- " + s + " (" + skips.source(s) + ")" for s in skipped)
    if shown is not None:
        from agentweft.guardrails.gates.redfirst_gate import (MISSING_NAME,
                                                              said_of)

        out.extend("- " + said_of(t) + spec_for(t.get("test"), blocks)
                   for t in shown.get("tests") or [])
        red = [t for t in shown.get("tests") or [] if t.get("before") == "red"]
        named = [t for t in red if t.get("red_on") == MISSING_NAME]
        if named:
            out.append("- red on a missing name, not on an assertion: "
                       + str(len(named)) + " of " + str(len(red))
                       + " red without the fix")
    touched = [(path, a, d) for path, a, d, how in changes.get("files", [])
               if is_test_file(path)]
    if touched:
        out.append("- test files touched: " + "; ".join(
            path + " +" + str(a) + " -" + str(d) for path, a, d in touched))
    if dug.get("REPRO"):
        out.append("- " + investigate.STEP + " repro: "
                   + dug["REPRO"][0].split(":", 1)[1].strip())
    out.extend(verified_lines(blocks))

    hand = [] if stopped else by_hand(every, proof, changes.get("start"),
                                      proof_gone, proof_idle)
    if hand:
        out.append("")
        out.append("## see the fix by hand")
        out.extend(hand)

    out.append("")
    out.append("## rulings")
    owed = rulings(changes, decided, spec_files, gates, edits)
    out.extend(owed or ["- no pre-existing test or spec file changed"])
    here = set([run_id] + [p["run"] for p in every if p.get("run")])
    out.extend("- on record: " + (past_marked(stamp(d), counts)
                                  if (ruling.settled(d) or ("",))[0] in here
                                  else stamp(d)) for d in decided)
    if not decided:
        out.append("- none on record in decisions.md")
    in_run = [d for d in decided if started and d.at >= started]
    out.extend("- authority claimed, no ruling on record: " + l
               for l in authority(blocks, in_run))

    out.append("")
    out.append("## not verified")
    said = ["- " + role + ": " + i + (front.claim(ANSWER)
                                      + settled_later[(n, i)]
                                      if (n, i) in settled_later else "")
            for n, (role, b) in enumerate(blocks) if _present(b)
            for i in b["not_verified"]]
    said.extend("- " + step + " unproven: " + line for step, line in unsure)
    said.extend("- " + NOT_TAKEN + " " + line for line in untaken)
    said.extend("- claims the record does not show: " + role + ": "
                + i["claim"] + " (" + i["why"] + ")"
                for role, b in blocks if _present(b) for i in b["verified"]
                if i["backed"] == "unbacked")
    said.extend(UNSHOWN + role + ": " + r["reason"] + " (led to: "
                + (r["led_to"] or "none named") + ")" for role, r in unheld)
    said.extend("- shortened, so not held to the record: " + role + ": "
                + i["claim"] + " (" + i["cmd"] + ")"
                for role, b in blocks if _present(b) for i in b["verified"]
                if i["backed"] == handoff.SHORTENED)
    from .acceptance import STEP as ACCEPTANCE
    from .consult import ROLES, step_of
    from .retro import STEP as RETRO

    unblocked = (RETRO, ACCEPTANCE, trace.RUNNER) + tuple(
        step_of(r) for r in ROLES)
    for p in every:
        state = p["block"].get("state")
        if state == handoff.MISSING and p["step"] not in unblocked and \
                not (p.get("facts") or {}).get("cap_pass"):
            said.append("- handoff missing: " + at(p))
        elif state in (handoff.UNREADABLE, handoff.PARTIAL):
            said.append("- handoff " + state + ": " + at(p) + " ("
                        + p["block"].get("why", "") + ")")
    out.extend(said or ["- nothing left unverified, or no step said"])

    if police:
        out.append("")
        out.append("## police")
        out.extend(police)

    out.append("")
    out.append("## carry forward")
    if first_line:
        out.append("- task: " + first_line + " (all of it in runs/" + run_id
                   + "/task.md)")
    if goal:
        out.append("- goal: " + goal.strip().split("\n")[0] + " (all of it in"
                   " runs/" + run_id + "/goal.md)")
    keep = handoff.keeps((role, i) for role, b in blocks if _present(b)
                         for i in b["must_not_miss"])
    out.extend("- keep: " + line + " (" + ", ".join(roles) + ")"
               for line, roles in (stands(keep) if stands else keep))
    for label in ("CAUSE", "SITES", "FEEDS", "RULED OUT"):
        lines = dug.get(label, [])
        if not lines:
            continue
        if label == "CAUSE":
            out.append("- " + investigate.STEP + " " + cause(lines[0]))
        else:
            out.extend("- " + investigate.STEP + " " + label.lower() + ": "
                       + l[2:] for l in investigate.listed(dug, label))
    out.extend("- tried and dropped: " + role + ": " + i for role, b in blocks
               if _present(b) for i in b["tried"])
    if out[-1] == "## carry forward":
        out.append("- nothing beyond the record")

    out.append("")
    out.append("## retro")
    out.extend(retro(every))
    if clock:
        out.append(wall(passes, clock))
        if clock.get("runner"):
            from .laps import said

            out.append(said(clock["runner"]))

    out.append("")
    out.append("## run")
    out.extend(fallen(every))
    if before:
        out.append("- picked up: " + " -> ".join(at(p) for p in before))
    out.append("- steps: " + " -> ".join(
        p["step"] + " " + str(p["seconds"]) + "s"
        + (" (sent back)" if p["outcome"] == "redo" else "")
        for p in passes) if passes else "- steps: none ran")
    out.append("- spend: " + (spend or "0 calls, 0 tokens"))
    out.append("- " + ("cause: " + stopped["cause"] + " at " + stopped["at"]
                       if stopped else outcome(None, unsure)))
    held_by = stops.park_said(stopped) if stopped else ""
    if held_by:
        out.append("- held by: " + held_by)
    out.append("- record: runs/" + run_id + "/steps.jsonl, gates.jsonl,"
               " gates.md, steps/")
    if chained and chained.get("head"):
        out.append("- chain: " + str(chained["lines"]) + " lines, head "
                   + chained["head"][:16] + " (agentweft verify " + run_id
                   + ")")
    if stopped:
        out.append("")
        out.extend(carry_on(needs, command))
    return out


CARRY_ON = "to carry on"


def carry_on(needs, command):
    """-> the lines a stopped run's handoff ends on: the "to carry on" block
    of its needs section, word for word, so the end of a long handoff is the
    same answer as the top of it. a section with no such block is a run that
    ended on its answer, and nothing carries it on."""
    if needs and CARRY_ON in needs:
        at = len(needs) - 1 - needs[::-1].index(CARRY_ON)
        return [l for l in needs[at:] if l.strip()]
    if needs or not command:
        return ["the run ended here; there is nothing to carry on."]
    return [CARRY_ON, "  " + command]


def settled(decided, passes, run_id):
    """-> the questions a ruling on record answered in this run or a leg
    before it, as points. a ruling another run was given settles nothing
    here. an answer that hands the question back (`ruling.handed_back`)
    settles it for the passes up to the end of the leg that asked, the place
    of the last under `until`: a later pass that asks again opens it, and
    what the lead then decides has its own entry."""
    runs = set([run_id] + [p["run"] for p in passes if p.get("run")])
    out = []
    for d in decided or []:
        found = ruling.settled(d)
        if not found or found[0] not in runs:
            continue
        p = front.asked_point(found[1])
        if ruling.handed_back(ruling.answered(d)):
            asked = [n for n, q in enumerate(passes)
                     if q.get("run") == found[0]]
            if not asked:
                continue
            p["until"] = asked[-1]
        out.append(p)
    return out


TEST_NAME = re.compile(r"(?<![\w./-])(test_\w+)(?!\w|\.\w)")
ANSWERED = front.claim("answer, section")


def named_tests(text):
    """-> the test function names `text` names by their exact id, bare
    (`test_x`) or in a full id (`tests/a.py::test_x`); a test file's name is
    not one."""
    return set(TEST_NAME.findall(text or ""))


TEST_ID = re.compile(r"""([^\s:`'"(),]+\.py)::([A-Za-z_]\w*(?:::[A-Za-z_]\w*)*"""
                     r"""(?:\[[^\]\s]*\])?)""")


def test_id(test):
    """-> a test id with its file as a path from the place: `\\` read as
    `/`, a leading `./` taken off."""
    path, sep, node = (test or "").partition("::")
    path = path.replace("\\", "/")
    return (path[2:] if path.startswith("./") else path) + sep + node


TEST_FILE = re.compile(r"""[^\s:`'"(),]+\.py(?![\w.])""")


def named_ids(text):
    """-> (the whole test ids `text` names, `test_id` of each, with each
    python test file it names outside an id as a whole-file id, a product
    file being none; the test function names it names bare, outside any
    id)."""
    text = text or ""
    ids, bare, last = set(), [], 0
    for m in TEST_ID.finditer(text):
        ids.add(test_id(m.group(0)))
        bare.append(text[last:m.start()])
        last = m.end()
    bare.append(text[last:])
    outside = " ".join(bare)
    ids |= set(f for f in map(test_id, TEST_FILE.findall(outside))
               if is_test(f))
    return ids, named_tests(outside)


def ran_whole(test, want):
    """whether a run of the test id `test` ran the test id `want`: the same
    id, or the plain id of the case `want` names. a whole file `want` is run
    by a test id in it, never by a test of the same name elsewhere."""
    have = test_id(test)
    if "::" not in want:
        return have == want or have.startswith(want + "::")
    return have == want or have == want.split("[", 1)[0]


def pass_label(passes, n):
    """-> where the `n`th of `passes` ran, with its place among the passes of
    its own run: `tester.md, pass 4 of the run`."""
    p = passes[n]
    count = sum(1 for q in passes[:n + 1] if q.get("leg") == p.get("leg"))
    return at(p) + ", pass " + str(count) + " of the run"


FILE_LINE = re.compile(r"^([^\s:`'\"(),]+):(\d+)$")
NOT_TAKEN = front.NOT_TAKEN


def first_held(test, passes):
    """-> the index of the first pass whose red-first record holds `test`,
    None when none does."""
    for n, p in enumerate(passes):
        for g in p["gates"]:
            if g["gate"] == "red-first" and not g.get("skipped") and any(
                    isinstance(t, dict) and t.get("test")
                    and ran_whole(t["test"], test_id(test))
                    for t in g.get("tests") or []):
                return n
    return None


def names_whole(text, word):
    """whether `text` holds `word` (a `<file>:<line>`, a path, a test id)
    as a whole: never inside a longer path ending in it, nor followed by
    more of a name or a line number it begins."""
    return re.search(r"(?<![\w./\\-])" + re.escape(word) + r"(?![\w-])",
                     text or "") is not None


def tied(item, test, passes, n):
    """whether the open `item` of the `n`th pass and `test` belong
    together: the item names the test's file or the test itself, or the
    test was first held by a red-first record at or after that pass."""
    whole = test_id(test)
    named = [whole, whole.split("::")[0], whole.split("::")[-1].split("[")[0]]
    if any(names_whole(str(item), w) for w in named if w):
        return True
    first = first_held(test, passes)
    return first is not None and first >= n


def typed_answers(passes, end=None):
    """-> ({(n, kind, k): what answered it} for the open items an
    `ANSWERS:` line of a later pass answers by a typed link, [a line for
    each such line the runner did not take]). the `k`th (from 0) doubt
    (`d`) or NOT VERIFIED line (`n`) of the `n`th pass is the item the id
    names: the newest pass of that role before the answering one. a test
    id answers only while `end` (`End`, read off `passes` when None) holds
    it green, and only an item it is tied to (`tied`); a
    `<file>:<line>` only by a VERIFIED item of the answering pass, its
    transcript backing it, that cites it as a whole. an id no pass
    handed on, a test not held green, and a line in no such form are
    printed, never taken."""
    got, refused = {}, []
    end = end if end is not None else End(passes)
    for m, p in enumerate(passes):
        b = p["block"]
        if not _present(b):
            continue
        found, unread = handoff.answers(b)
        for line in unread:
            refused.append(p["role"] + ": ANSWERS: " + line + " - not in the"
                           " form `ANSWERS: <id> by <test id or file:line>`")
        for role, kind, k, by, line in found:
            said = p["role"] + ": ANSWERS: " + line + " - "
            n = next((i for i in range(m - 1, -1, -1)
                      if passes[i]["role"] == role), None)
            key = "doubts" if kind == "d" else "not_verified"
            items = passes[n]["block"].get(key) or [] \
                if n is not None and _present(passes[n]["block"]) else []
            if k >= len(items):
                refused.append(said + "no open item by that id was handed on")
                continue
            if "::" in by:
                _, state, where = settle(ANSWER_TYPED, by, end)
                proof = "green with the change on the " + where \
                    if state == front.PROVED else ""
                if not proof:
                    refused.append(said + by + " is not held green at the end"
                                   " by a red-first record or the runner's"
                                   " already-broken check")
                    continue
                if not tied(items[k], by, passes, n):
                    refused.append(said + by + " is not tied to that item: the"
                                   " item names neither it nor its file, and"
                                   " a red-first record held it before the"
                                   " pass that handed the item on")
                    continue
            elif FILE_LINE.match(by):
                claim = next((v["claim"] for v in b.get("verified") or []
                              if v.get("backed") == "backed"
                              and names_whole(v.get("claim", ""), by)), None)
                if claim is None:
                    refused.append(said + "no backed VERIFIED item of its own"
                                   " cites " + by)
                    continue
                proof = "verified: " + claim
            else:
                refused.append(said + by + " is neither a test id nor a"
                               " <file>:<line>")
                continue
            got[(n, kind, k)] = (pass_label(passes, m) + ": ANSWERS "
                                 + handoff.item_id(role, key, k) + " by " + by
                                 + ", " + proof)
    return got, refused


def answered_by(text, asked, passes, record):
    """-> what answered an item a pass raised, "" when nothing did. `asked`
    is the place of that pass in `passes`, None for an item no pass raised.
    only a typed link answers: a later pass's `led to:` the record holds, or
    a later pass's VERIFIED claim its transcript backs, naming a test the
    item names by its exact id. words never do, so an item that names no
    test stays open."""
    names = named_tests(text)
    if asked is None or not names:
        return ""
    for n in range(asked + 1, len(passes)):
        p = passes[n]
        b = p["block"]
        if not _present(b):
            continue
        for item in b.get("because") or []:
            r = handoff.reason(item)
            if not r["led_to"] or LED.match(r["led_to"]) \
                    or not names & named_tests(r["led_to"]):
                continue
            if held_at(r["led_to"], b, record, p) not in ("", LED_NOWHERE):
                return pass_label(passes, n) + ": led to " + r["led_to"]
        for item in b.get("verified") or []:
            if item.get("backed") == "backed" \
                    and names & named_tests(item["claim"]):
                return pass_label(passes, n) + ": verified: " + item["claim"]
    return ""


def names_role(text, role):
    """whether `text` names `role` as a word (`worker`, `the worker's`)."""
    return bool(role) and re.search(r"(?<![\w-])" + re.escape(role)
                                    + r"(?:'s)?(?![\w-])", text or "",
                                    re.I) is not None


PLAIN_WORDS = frozenset(
    "planner worker tester patcher reviewer architect lead runner because"
    " from read left test tests step steps this that with have will case"
    " item none only into than then what when which while would could"
    " should there their them they were been does done".split())


def topic_words(text):
    """-> the words of four letters or more in `text` that are not the plain
    words of every reason (`PLAIN_WORDS`)."""
    return set(w for w in re.split(r"[^a-z0-9]+", (text or "").lower())
               if len(w) >= 4 and w not in PLAIN_WORDS)


def reason_answered(text, asked, passes, record, still):
    """-> the pass and test a later reason may speak to an item the
    `asked`th of `passes` left open with (a NOT VERIFIED line or a doubt), ""
    for none. a word match, so it is only a pointer printed under the open
    item, never an answer (`POINTER`): a later pass of another
    role whose reason names the asking role and whose `led to:` is a test
    the record holds, with the suite green after that pass (`suite_after`).
    the reason must point at this item: it shares a backquoted name with it
    and no other item of the asking role open in `still`, [(n, text)] of
    every item still open, does; or the item is the role's only one open and
    the reason or its test's own name (never the test's file) shares a word
    of the item's matter with it (`topic_words`), so a reason that names the
    role about something else answers nothing."""
    role = passes[asked]["role"]
    mine = [i for n, i in still if passes[n]["role"] == role]
    if text not in mine:
        return ""
    for n in range(asked + 1, len(passes)):
        p = passes[n]
        b = p["block"]
        if p["role"] == role or not _present(b):
            continue
        for item in b.get("because") or []:
            r = handoff.reason(item)
            said = r["reason"] + " " + r["from"]
            if not r["led_to"] or LED.match(r["led_to"]) \
                    or not named_tests(r["led_to"]) \
                    or not names_role(said, role):
                continue
            names = set(CODE.findall(said))
            sharing = [i for i in mine if names & set(CODE.findall(i))]
            if len(mine) > 1 and sharing != [text]:
                continue
            if len(mine) == 1 and not sharing and not (
                    topic_words(text) & topic_words(" ".join(
                        [said] + sorted(named_tests(r["led_to"]))))):
                continue
            if held_at(r["led_to"], b, record, p) in ("", LED_NOWHERE):
                continue
            if suite_after(passes, n):
                return pass_label(passes, n) + ", led to " + r["led_to"]
    return ""


def suite_after(passes, asked, end=None):
    """-> the run of the suite that answers a `suite not run` said on the
    `asked`th of `passes`, "" when the newest at or after it did not pass:
    the newest command gate, or the suite of the step that wrote the code
    run again once a reviewer's case was in, which ran after the gates of
    the pass whose case it was (`wouldpass.held`). with `end`, only a pass
    whose records are fresh (`End.fresh`) answers."""
    for n in range(len(passes) - 1, asked - 1, -1):
        if end is not None and not end.fresh(n):
            return ""
        p = passes[n]
        ran = (p.get("case") or {}).get("suite") \
            if isinstance(p.get("case"), dict) else None
        if isinstance(ran, dict):
            return ("the suite run again once the case was in, on "
                    + pass_label(passes, n) + ": " + str(ran.get("said") or "")
                    if ran.get("ok") is True else "")
        for g in reversed(p["gates"]):
            if g["gate"] != "command":
                continue
            if (g.get("detail") or "").startswith(base.OBSERVED):
                return ""
            if not g.get("skipped"):
                return ("the command gate on " + pass_label(passes, n) + ": "
                        + g["detail"] + (" (" + g["command"] + ")"
                                         if g.get("command") else "")
                        if g["ok"] else "")
    return ""


def red_on_start(passes, asked, rest):
    """-> the passing red-test gate on the `asked`th of `passes` or a later
    one that ran on the start commit every test a `red ... not shown` item
    names by its id or bare name, "" when none did or the item names no
    test."""
    ids, bare = named_ids(rest)
    ids = set(i for i in ids if "::" in i)
    if not ids and not bare:
        return ""
    for n in range(len(passes) - 1, asked - 1, -1):
        for g in reversed(passes[n]["gates"]):
            if g["gate"] != "red-test" or not g["ok"] or g.get("skipped") \
                    or not g["detail"].startswith("red") \
                    or ON_START not in g["detail"] or not g.get("command"):
                continue
            ran = named_ids(g["command"])[0]
            if all(any(ran_whole(t, i) for t in ran) for i in ids) \
                    and bare <= named_tests(" ".join(ran)):
                return ("the red-test gate on " + pass_label(passes, n)
                        + ": " + g["detail"] + " (" + g["command"] + ")")
    return ""


def gate_answered(text, asked, passes, end=None):
    """-> the gate of the run that answered a NOT VERIFIED item keyed on one
    of `handoff.NOT_SHOWN`, "" when none did. `asked` is the place of the
    pass that said it in `passes`; only that pass's gates and later ones
    count. the suite line is the last command gate's, which must have
    passed; a red or green line is the newest red-first replay's, which must
    have passed and run every test the item names by its whole id, file and
    node (`ran_whole`), showing each test it replayed in a test file the
    item names whole, and every test it names by a bare function name (any
    test when it names no test and no file: a line naming only a product
    file, `the None branch in stats.py`, is answered by no replay); a green
    line is also the last command gate's when it passed. with `end`, the
    suite and green lines are read only off fresh passes (`End.fresh`); a
    red line speaks of the start commit, so any pass may answer it."""
    found = handoff.not_shown(text)
    if found is None or asked is None:
        return ""
    key, rest = found
    later = list(enumerate(passes))[asked:]
    by_suite = suite_after(passes, asked, end)
    if key == handoff.SUITE_NOT_RUN:
        return by_suite
    if key == handoff.RED_NOT_SHOWN:
        on_start = red_on_start(passes, asked, rest)
        if on_start:
            return on_start
    elif end is not None:
        later = [(n, p) for n, p in later if end.fresh(n)]
    replayed = next(((n, g) for n, p in reversed(later)
                     for g in reversed(p["gates"])
                     if g["gate"] == "red-first" and not g.get("skipped")
                     and not g["detail"].startswith("not replayed")), None)
    tests = [t for t in (replayed[1].get("tests") or [])
             if isinstance(t, dict) and t.get("test")] \
        if replayed and replayed[1]["ok"] else []
    red = key == handoff.RED_NOT_SHOWN
    ids, bare = named_ids(rest)
    if not ids and not bare and TEST_FILE.search(rest):
        return "" if red else by_suite
    shown = [t["test"] for t in tests
             if (t.get("before") == "red" if red else t.get("after") == "green")]
    held = [t for t in shown if not (ids or bare)
            or any(ran_whole(t, i) for i in ids)
            or bare & named_tests(t)]

    def covered(i):
        if "::" in i:
            return any(ran_whole(t, i) for t in held)
        ran = [t["test"] for t in tests if ran_whole(t["test"], i)]
        return bool(ran) and all(t in held for t in ran)

    if held and all(covered(i) for i in ids) \
            and bare <= named_tests(" ".join(held)):
        return ("the red-first gate on " + pass_label(passes, replayed[0])
                + ": " + ", ".join(held) + (" red without the change" if red
                                            else " green with the change"))
    return "" if red else by_suite


LET_HEAD = "## start tests the lead let change"


def lead_let_lines(decided, passes, run_id):
    """-> the head's lines for each start test the flow's lead let stand
    under the operator's `you decide` in this run or a leg before it
    (`ruling.lead_let`): the test, the entry's stamp, its diff under it."""
    runs = set([run_id] + [p["run"] for p in passes if p.get("run")])
    out = []
    for d in decided or ():
        tests = ruling.let_tests(d)
        found = ruling.settled(d) if tests else None
        if not found or found[0] not in runs:
            continue
        for test, diff in tests.items():
            out.append("- " + test + " (ruling " + stamp(d) + ")")
            out.extend("    " + line for line in diff.split("\n") if line)
    return out


def lead_own_decisions(decided, passes, run_id, gates=(), edits=None):
    """-> [(the question, the decision, the line that settled it or "",
    whether it departs from the recommendation it stopped on, its rung, the
    tests and spec files the run started with that changed under it)] the
    lead decided of its own handoff in this run or a leg before it
    (`lead.own`). what changed under it is read off the test-edits check's
    verdicts (`ruled_by`) and the passing spec-files check
    (`spec_held_by`): a test or spec file tied to the decision's own entry,
    and, for a decision taken under the operator's hand-back, a test tied
    to the hand-back's entry that the decision's question or answer names
    by its function name."""
    runs = set([run_id] + [p["run"] for p in passes if p.get("run")])
    decided = list(decided or [])
    held, tied = ruled_by(edits, decided), spec_held_by(gates, decided)
    handed = [d for d in decided if ruling.handed_back(ruling.answered(d))
              and (ruling.settled(d) or ("",))[0] in runs]
    out = []
    for d in decided:
        found = lead.own(d)
        if not found or found[0] not in runs:
            continue
        named = named_tests(found[1] + " " + found[2])
        ruled = []
        for test, by in held:
            if (by is d or found[3] and front.handed(found[3])
                    and by in handed and named & named_tests(test)) \
                    and test not in ruled:
                ruled.append(test)
        ruled.extend(path for path, by in tied.items() if d in by
                     and path not in ruled)
        out.append(tuple(found[1:]) + (ruled,))
    return out


DECIDED_FOR = re.compile(r"^(\S+) decided for (\S+): ")
NUMBERED = re.compile(r"^\d+\.\s+")
# what the runner writes after a finding of a step before the one it asks at
# (`ownpath.to_ask`)
FOUND_BEFORE = re.compile(r" \(found by (\S+) before (\S+) ran\)$")
# the lines of the step the head opens "why" with that it had no room for
DID_MORE = "## did, beside what the head says"
SUPERSEDED = ("## said by an earlier pass of its step and not repeated by its"
              " last pass")


def _needs_of(text):
    return front.norm(NUMBERED.sub("", verbs.parse(text or "").needs or ""))


def ruled_points(asks_decided, passes):
    """-> ({(the asking pass's place, "needs", the point's words): (what
    answered it, its decisions.md entry)}, {the place of each earlier pass
    of the asking step: the
    asking pass's place}). a lead's decision answers only the NEEDS whose
    words its entry records, on the pass that asked it; any other question
    of that pass stays open, and the same step's passes straight before it
    are said earlier, never answered by it."""
    by_lead, earlier = {}, {}
    for entry in asks_decided:
        if not entry[6]:
            continue
        asking = entry[6][-1]
        p = passes[asking]
        said = ("the lead's decision for " + DECIDED_FOR.match(
            entry[7].decided).group(2) + " of " + stamp(entry[7]))
        for a in [p["verbs"]] + list(p.get("asks") or []):
            if a.needs and front.norm(NUMBERED.sub("", a.needs)) == entry[8]:
                text = front.parts(a.needs)[0]
                by_lead.setdefault((asking, "needs", front.norm(text)),
                                   (said, entry[7]))
        for n in entry[6][:-1]:
            earlier.setdefault(n, asking)
    return by_lead, earlier


def said_again(passes, at, key, text, run_id, answered=()):
    """-> None when the `at`th of `passes` is its step's last pass in its
    run, or that last pass handed over no block; else whether its block says
    `text` again under `key` (`not_verified` or `doubts`). a line a later
    pass of the same step does not say again is said earlier, never
    answered (`SUPERSEDED`). a pass a leg parked on whose question the
    operator `answered` (`answered_parks`) is not its step's last: the step
    runs again on the answer in the leg after it. a leg that ended any other
    way leaves what it said standing."""
    p = passes[at]
    mine = [n for n, q in enumerate(passes) if q["step"] == p["step"]]

    def last_of(n):
        run = passes[n].get("run") or run_id
        return max(m for m in mine
                   if (passes[m].get("run") or run_id) == run)
    last = last_of(at)
    while last in answered and last != mine[-1]:
        last = last_of(next(m for m in mine if m > last))
    b = passes[last]["block"]
    if last == at or not _present(b):
        return None
    want = front.norm(text)
    return any(front.norm(front.parts(i)[0] if key == "doubts" else i) == want
               for i in b.get(key) or [])


POINTER = " - a later step's reason may speak to this, not checked: "


def pointed(pointers, text):
    """-> the pointer said under an open item a later reason may speak to
    (`reason_answered`), "" for none."""
    by = pointers.get(front.norm(text))
    return POINTER + by if by else ""


def red_in(by, red):
    """whether `by`, the words of a claim's proof, names by function name a
    test of `red`: a name is enough to deny a claim, never to prove one."""
    return bool(by) and bool(red) and bool(
        named_tests(by) & named_tests(" ".join(sorted(red))))


class End:
    """the one reading of the tree the run leaves, built once in `build`;
    every positive claim on the head is settled against it (`settle`).

    `state(test)` -> (GREEN, RED or UNHELD, where it was read). RED when the
    stop leaves the test red (`left`, `leftred.check`), when the newest
    red-first replay of the run does not see it green, or when the newest
    record holding it (a red-first replay, or the runner's `already-broken`
    line for a sibling test) holds it not green; GREEN when that newest
    record holds it green and nothing reads it red; UNHELD otherwise. a
    function-name match is enough to read RED, only a whole id
    (`ran_whole`) reads GREEN. the runner checks every mark it carries again
    at each finish, so only its newest `already-broken` record is read
    (`runner_checks`), and a mark it could not show fixed there holds its
    test, read off an older record of that mark, not green. a reading is an
    entry whose `after` is not None: a could-not-show entry is none, so it
    hides no older reading. per test the newest reading decides. on a
    stopped run whose `left` was not read, a record older than the last pass
    writing product or tests code is not `fresh` and holds nothing, green or
    red; a test such a reading saw not green goes into `withheld`, which
    proves no answer or step's fix and never reads red at the end either.
    `changed` is the (id, as cited) the runner
    found changed on the tree the run leaves (`asking.touched_cites`), None
    when that was not read. `on_record(entry)`: the decisions.md entry is in
    `decided`."""

    GREEN, RED, UNHELD = "green", "red", "not held"

    def __init__(self, passes=(), left=None, changed=None, decided=(),
                 stopped=None):
        self.changed = changed
        self.decided = [self._key(d) for d in decided or ()]
        self.left = set()
        if isinstance(left, dict):
            for key in ("red", "named"):
                self.left.update(i[0] for i in left.get(key) or ()
                                 if isinstance(i, (list, tuple)) and i)
        checks = runner_checks(passes)
        last = checks[-1] if checks else None
        unshown = [] if last is None else unshown_tests(checks)
        self.last_write = max([n for n, p in enumerate(passes)
                               if p.get("writes") in ("product", "tests")]
                              or [-1])
        self.unread_end = bool(stopped) and left is None
        self.was_red = set(
            t["test"] for p in passes for g in p.get("gates") or ()
            for t in g.get("tests") or ()
            if isinstance(t, dict) and t.get("test")
            and t.get("before") == "red")
        self.records, newest, self.withheld, has = [], None, set(), set()
        for n in range(len(passes) - 1, -1, -1):
            for g in reversed(passes[n].get("gates") or ()):
                if g.get("gate") == "red-first" and not g.get("skipped") \
                        and not (g.get("detail") or "").startswith(
                            "not replayed"):
                    held = [(t["test"], t.get("after"))
                            for t in g.get("tests") or ()
                            if isinstance(t, dict) and t.get("test")]
                    replay = True
                elif last is not None and g is last[1]:
                    held = [(m.group(1), "green") for m in map(
                        BROKEN_AT.match, (g.get("detail") or "").split("\n"))
                        if m] + [(t, None) for t in unshown]
                    replay = False
                else:
                    continue
                if not self.fresh(n):
                    self.withheld.update(t for t, after in held
                                         if after not in (None, "green")
                                         and test_id(t) not in has)
                has.update(test_id(t) for t, after in held
                           if after is not None)
                if not self.fresh(n):
                    held = [(t, None) for t, _ in held]
                if replay and newest is None:
                    newest = held
                self.records.append((g["gate"] + " gate on " + pass_label(
                    passes, n) if passes[n].get("step") else g["gate"],
                    held))
        self.red = set(self.left) | set(
            t for t, after in newest or () if after not in (None, "green"))
        read = set()
        for _, held in self.records:
            self.red.update(t for t, after in held if test_id(t) not in read
                            and after not in (None, "green"))
            read.update(test_id(t) for t, after in held if after is not None)

    def fresh(self, n):
        """whether a record of the `n`th pass may prove or deny a test: its
        own gates ran after its own write, so it is fresh unless the run
        stopped with its end unread and a later pass wrote product or tests
        code."""
        return not self.unread_end or n >= self.last_write

    @staticmethod
    def _key(entry):
        return (getattr(entry, "at", None), getattr(entry, "decided", None),
                getattr(entry, "why", None)) if not isinstance(entry, str) \
            else entry

    def state(self, test):
        want = test_id(test)
        name = named_tests(want)
        if want in self.left or name & named_tests(" ".join(self.left)):
            return self.RED, "left red by the stop"
        for where, held in self.records:
            whole = [after for t, after in held if ran_whole(t, want)]
            if whole:
                if any(after not in (None, "green") for after in whole):
                    return self.RED, where
                return (self.GREEN if all(after == "green" for after in whole)
                        and not red_in(want, self.red) else self.UNHELD,
                        where)
            if any(after not in (None, "green") for t, after in held
                   if name & named_tests(t)):
                return self.RED, where
        return (self.RED if red_in(want, self.red) else self.UNHELD), ""

    @staticmethod
    def whole_or_case(ran, want):
        """whether a run of `ran` ran the test id `want`, one case of it, or a
        test of `want`, a file run whole; a record of a whole file holds each
        test in it."""
        have, want = test_id(ran), test_id(want)
        return ran_whole(ran, want) or have.split("[", 1)[0] == want \
            or "::" not in want and have.split(" ", 1)[0] == want \
            or "::" not in have and want.split("::", 1)[0] == have

    def seen_red(self, test):
        """whether a gate of the run saw the test, or its file run whole, red
        without the change."""
        return any(self.whole_or_case(t, test) for t in self.was_red)

    def held_green(self, test):
        """whether the newest record that holds the test, or a case of it,
        holds each green, and nothing reads it red at the end."""
        for _, held in self.records:
            mine = [after for t, after in held if self.whole_or_case(t, test)]
            if mine:
                return all(after == "green" for after in mine) \
                    and not red_in(test, self.red)
        return False

    def red_in(self, by):
        """whether the words of a proof name a test red at the end."""
        return red_in(by, self.red)

    def withheld_in(self, by):
        """whether the words of a proof name a test whose newest reading was
        not green on a record that is not fresh (`withheld`)."""
        return red_in(by, self.withheld)

    def on_record(self, entry):
        return self._key(entry) in self.decided


DECISION, ANSWER, ANSWER_TYPED = "decision", "answer", "answer, typed"


def settle(kind, by, end):
    """-> (kind, state, proof): whether the head may print the positive
    claim of `kind` (`front.CLAIMS`) on the proof `by`, read off `end`.
    DECISION (the lead's, on a question it settled): its decisions.md entry
    `by` on record, and nothing else; a test its words name denies nothing.
    ANSWER: no test the answering words `by` name is red at the end, nor
    withheld (`End.withheld`, UNREAD). ANSWER_TYPED: the test id `by` is
    held green at the end. FIX_MARK: the runner's mark's test `by` is held
    green at the end. FIX_SAID: a step's own `fixed: yes`, its test `by` not
    red at the end; one not held keeps the step's own word unless the test
    is withheld (UNREAD). only a fresh reading (`End.fresh`) proves or
    denies; a step's own word stands until one contradicts it. PROVED
    prints the claim; DENIED or UNREAD prints the table's under-claim and
    the item stays open."""
    if kind == DECISION:
        return kind, front.PROVED if end.on_record(by) else front.UNREAD, by
    if kind == ANSWER:
        if not by:
            return kind, front.UNREAD, by
        return kind, (front.DENIED if end.red_in(by) else front.UNREAD
                      if end.withheld_in(by) else front.PROVED), by
    state, where = end.state(by) if by else (End.UNHELD, "")
    if kind == FIX_SAID:
        if state == End.RED or end.red_in(by):
            return kind, front.DENIED, by
        return kind, (front.UNREAD if state == End.UNHELD
                      and end.withheld_in(by) else front.PROVED), by
    if state == End.RED or end.red_in(by):
        return kind, front.DENIED, by
    return kind, front.PROVED if state == End.GREEN else front.UNREAD, where


def ends_of(every, end, ends=None):
    """-> (each defect a step found with the state it ends in
    (`besides.ended`), the ones not fixed, each once, the fixed ones), all
    [(defect, roles)]. `ends` is {the id of an item: what `fate` read of
    it}. one a step says it fixed is said so, with the test it names, which
    nothing of the runner's ties to it."""
    found = []
    for f, roles in changed_after(reconciled(
            already_broken(every) + found_beside(
                [(p["role"], p["block"]) for p in every],
                [(p.get("facts") or {}).get("found") for p in every]), end),
            every, end):
        f = besides.ended(fixed_at_end(f, end), ends)
        if f["fixed"] and f["state"] != fate.FIXED:
            f.update(fixed=None, red_end=f["test"], end_state=front.UNTIED)
        elif f["state"] == fate.FIXED and not f["fixed"]:
            f.update(fixed=True, test=f["by"])
        found.append((f, roles))
    return (found, besides.merged([
        x for x in found if x[0]["state"] != fate.FIXED]),
        besides.merged([x for x in found if x[0]["state"] == fate.FIXED]))


def left_said(own, unsettled):
    """-> what the head's first line adds to the outcome: how many defects are
    left on the request's own path and how many findings are not settled, ""
    for none of either."""
    if own:
        return ", with " + str(own) + " defect" + ("" if own == 1 else "s") \
            + " left on the request's own path" + (
                " and " + str(unsettled) + " not settled" if unsettled else "")
    return ", with " + str(unsettled) + " finding" + (
        "" if unsettled == 1 else "s") + " not settled" if unsettled else ""


def repeated(point, points, asking):
    """-> whether the asking pass at `asking` says `point` again."""
    key = front.norm(NUMBERED.sub("", point["text"]))
    return any(q.get("at") == asking
               and front.norm(NUMBERED.sub("", q["text"])) == key
               for q in points)


def decided_asks(decided, passes, run_id, gates=(), edits=None):
    """-> [(the question, the decision, "", False, its rung, the tests and
    spec files the run started with that changed under it, the places in
    `passes` of the asking pass and of the same step's passes straight
    before it, the entry, the NEEDS's words)] for each question of another
    step the flow's lead decided in this run or a leg before it. the asking
    pass is the one whose NEEDS the entry records, found by its step, its
    run and its NEEDS, the last place; only that NEEDS is answered
    (`ruled_points`). an entry whose asking pass is not on record answers
    no pass, and is printed all the same; one no pass of its step asked at
    all is a finding the runner put to the lead, and its rung says the step
    found it. the runner's numbering of an ask is not printed."""
    runs = set([run_id] + [p["run"] for p in passes if p.get("run")])
    decided = list(decided or [])
    held, tied = ruled_by(edits, decided), spec_held_by(gates, decided)
    out = []
    for d in decided:
        m = DECIDED_FOR.match(d.decided or "")
        found = ruling.settled(d)
        if not m or m.group(1) == m.group(2) or not found \
                or found[0] not in runs or lead.decided_of(d.why) is None \
                or not d.why.endswith(lead.LEAD_BY + m.group(1)
                                      + lead.LEAD_BY_END):
            continue
        lead_step, asker = m.group(1), m.group(2)
        question = found[1].split("\n")[0]
        option, why, _ = lead.read(lead.decided_of(d.why))
        want = _needs_of(question)
        at = []
        for n, p in enumerate(passes):
            asks = [p["verbs"]] + list(p.get("asks") or [])
            if p["step"] != asker or (p.get("run") or run_id) != found[0] \
                    or not want or want not in [
                        front.norm(NUMBERED.sub("", a.needs or ""))
                        for a in asks]:
                continue
            at = [n]
            k = n - 1
            while k >= 0 and passes[k]["step"] == asker \
                    and (passes[k].get("run") or run_id) == found[0]:
                at.insert(0, k)
                k -= 1
        consulted = lead.CONSULTED.search(why or "")
        # a finding the runner put to the lead: no pass of the step asked it
        found_it = not at and not any(
            p["step"] == asker and (p.get("run") or run_id) == found[0]
            and any(a.needs for a in [p["verbs"]] + list(p.get("asks") or []))
            for p in passes)
        first = FOUND_BEFORE.search(question)
        rung = ((first.group(1) if first and first.group(2) == asker
                 else asker) + " found it" if found_it else asker + " asked")
        rung = (rung
                + ", then the lead, " + lead_step
                + (", after asking the " + consulted.group(1)
                   if consulted else "") + ", decided it")
        ruled = [test for test, by in held if by is d]
        ruled.extend(path for path, by in tied.items() if d in by
                     and path not in ruled)
        shown = NUMBERED.sub("", verbs.parse(question).needs or question)
        out.append((shown, option or "", "", False, rung,
                    list(dict.fromkeys(ruled)), at, d, want))
    return out


LEAD_GOES = ("decided", "overruled", "escalated")


def answered_parks(decided, passes, run_id):
    """-> the places in `passes` of the pass each earlier leg parked on whose
    question the operator answered with --answer: what it raised beside its
    question was shown with it, the answer closed that park, and the step run
    again with the answer asks once more whatever it still asks. the lead's
    go at that question is kept after the pass that asked it, so it is never
    taken for that pass."""
    out = set()
    for leg in answered_legs(decided, run_id):
        mine = [n for n, p in enumerate(passes) if p.get("run") == leg
                and p.get("outcome") not in LEAD_GOES]
        if mine:
            out.add(mine[-1])
    return out


def answered_legs(decided, run_id):
    """-> the earlier legs whose park the operator answered with --answer."""
    legs = []
    for d in decided or []:
        found = ruling.settled(d)
        if found and ruling.answered(d) and found[0] != run_id \
                and found[0] not in legs:
            legs.append(found[0])
    return legs


def answered_asks(passes, legs):
    """-> [(role, question)] of the HANDOFF questions the operator answered
    by answering each of `legs`' park: those of the pass the leg stopped on
    and of the lead's go at it, kept after that pass."""
    out = []
    for leg in legs:
        mine = [n for n, p in enumerate(passes) if p.get("run") == leg]
        asking = [n for n in mine
                  if passes[n].get("outcome") not in LEAD_GOES]
        if not asking:
            continue
        for n in mine:
            if n < asking[-1]:
                continue
            p = passes[n]
            for q in (p.get("block") or {}).get("questions") or []:
                said = (p.get("role"), q.get("question"))
                if said[1] and said not in out:
                    out.append(said)
    return out


def answers_given(decided, passes, run_id):
    """-> [(the question, the answer, its stamp)] for each answer the
    operator gave with --answer in this run or a leg before it, oldest
    first: the question's first line, both flat, the answer without the
    runner's sentence of what it lets change."""
    runs = set([run_id] + [p["run"] for p in passes if p.get("run")])
    out = []
    for d in decided or []:
        answer = ruling.answered(d)
        found = ruling.settled(d)
        if not answer or not found or found[0] not in runs:
            continue
        asked = next((l for l in found[1].split("\n") if l.strip()), "")
        said = answer.rstrip().split("\n")
        if len(said) > 1 and (said[-1].startswith(ruling.LETS)
                              or said[-1] == ruling.scope("", ruling.REQUEST)):
            said = said[:-1]
        out.append((stops.flat(asked), stops.flat("\n".join(said)),
                    d.at.strftime(stops.STAMP)))
    return out


def still_open(passes, stopped):
    """-> the passes whose questions nobody has answered yet: on a stopped
    run, the last pass of the step it stopped at, and on any run each pass
    whose question the run went on past, its work green (`went_on`). any
    other question an earlier pass asked was answered before the run went
    past it, by the lead or with --answer."""
    out = [p for p in passes if p.get("went_on")]
    return out + [p for p in stopped_at(passes, stopped) if p not in out]


def stopped_at(passes, stopped):
    """-> the last pass of the step a stopped run stopped at, [] for a run
    that did not stop: the only pass whose words the stop's question is
    shown with."""
    if not stopped:
        return []
    return [p for p in passes if p["step"] == stopped["at"]][-1:]


def top(lines):
    """-> the lines the console prints last: the default view, everything
    above the full record, and the "needs the operator" section when there
    is one (an older handoff's "needs you" too)."""
    heads = (NEEDS, WAS_NEEDS)
    if front.pointer("")[0] in lines:
        cut = lines.index(front.pointer("")[0])
        out = list(lines[:cut])
        at = next((n for n, l in enumerate(lines) if l in heads), None)
        if at is not None:
            end = next((n for n in range(at + 1, len(lines))
                        if lines[n].startswith("## ")), len(lines))
            out.extend(lines[at:end])
        while out and not out[-1].strip():
            out.pop()
        return out
    out = []
    for line in lines:
        if line.startswith("## ") and line not in heads:
            break
        out.append(line)
    while out and not out[-1].strip():
        out.pop()
    return out


def cut_lines(skipped):
    """-> `name: why` for each step the sacrifice list cut."""
    out = []
    for line in skipped:
        if skips.source(line) == "sacrifice":
            names, why = line.split(" skipped: " + skips.BUDGET, 1)
            out.append(names + ": " + why)
    return out


def write(folder, lines):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / FILE
    # a step can have put a file there: only what a write of this leg's could
    # not put in the handoff is kept under that name
    manifest.drop_late(folder)
    manifest.written_whole(path, redact("\n".join(lines) + "\n").encode(
        "utf-8"))
    return path
