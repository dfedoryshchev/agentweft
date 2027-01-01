"""no product code is written before a red test exists.

a step says what it writes: `writes: tests`, `writes: product`, `writes:
spec` or `writes: none`. the run holds a red proof once a red-test gate has
seen a test fail by running it, or a red-first gate has shown a new test red
without the fix, on a test file whose content is not what it was when the
run started (the start snapshot). a red-test gate's test may also be one the
run started with and left as it was, a bug report that ships its own failing
test, once it also fails on an assertion in a checkout of the start commit
(`red_at_start`): then the proof says `supplied` rather than `written`. the
proof keeps the new test ids there were when it was shown (none for a
supplied one, which was red at the start), so a test added after that is
known as one (the red-first gate replays it). a `writes: product` step does
not start until there is one, and a step that changes what its `writes:`
does not name fails (`writes.py`). it is fail-closed: no start snapshot, no
proof record or a gate that ran nothing is no proof.

two ways round it, both said in the record. `--skip tests "<reason>"`
(`--skip-tests "<reason>"` for short, `guardrails/skips.py`) is a person
deciding the run has no tests, and then none of the test checks apply.
`--continue <run>` carries the proof an earlier run of the same place holds,
and `--continue <commit>` carries tests the start commit added since that
commit plus the test files changed but not committed when the run started
(`--continue HEAD` for those alone), once each of them is seen failing in the
place as it starts. neither is assumed: a carried test whose content moved
since, or one that does not fail, carries nothing. a resumed run re-reads the
proved tests too: a python test the gate named by its code and the code of
its file it reads, any other proved file whole, and each conftest.py from a
proved file's folder up to the place by its code (comments and formatting
out; a file that does not parse by its bytes). a gate that named only a
file the run wrote tests into proves the tests the run added or changed
there, each by its code. a later red-first gate that passes with a test
added after green adds the code a proved test has then to what the proof
holds it by, when the gate shows it red without the fix and green with it
under its own id and it moved only by new imports that an added test reads
(`kept`, `explained`). a moved test drops the
proof; a conftest whose code moved is observed first (CONFTESTS): the proof
stands, and the line on the order says it would be dropped.

the proof is kept as runs/<id>/red-proof.json beside the start snapshot, so
a run picked up later has both. it keeps the text of a proved file that may
hold a secret no more than the snapshot does: a later leg reads that text from
the place while the file is as it was proved, and by its tests' code alone once
it is not.

while a run goes on, a proof on tests the run wrote is only read again
(`Order.stands`): how each proved test that is not as it was moved, and the
step that moved it (`saw`). a step that writes tests and shows its new test
red moves the proof read to that test (`shown_again`), and a proof a resume
dropped is still read. nothing here refuses a step: `runner/undone.py` says
it, observed only.

a declared suite has no replay, so a red a later go shows before any product
code is written joins the proof there and then (`joins`): `joined` in the
record is {its file: the step that showed it}, and what the proof held before
stands without it. a test there that a step calls wrong once product code is
written can never be shown red again: with the ruling that called it wrong
kept beside the proof (`rewritten`), the run goes on without its red
(`called_wrong`), and the head says so first (`unseen`).
"""
import ast
import base64
import copy
import fnmatch
import importlib.util
import json
import os
import posixpath
import re
import time
from pathlib import Path, PurePosixPath

from agentweft.guardrails import suitegates, testedits, testread, worktree
from agentweft.guardrails import writes as bounds
from agentweft.guardrails.snapshot import (_git, _sha, collected, is_test,
                                           may_hold_secret)

from .gates.redfirst_gate import RedFirstGate, red_on
from .gates.redtest_gate import named_test

FILE = "red-proof.json"
TEST_GATES = ("red-test", "red-first")
OBSERVE, ENFORCE = testread.OBSERVE, testread.ENFORCE
# a conftest is tooling any step may touch: until a run reads its drops true,
# one whose code moved keeps the proof and is said
CONFTESTS = OBSERVE


CODE, BYTES = "code:", "bytes:"

# how a proved test is not as it was proved: gone with its file or from it
# (or there and no longer run by pytest),
# its own code changed (SHOWN once a red-first gate showed that code red
# on an assertion without the fix and green with it), only code it reads in its file changed, only code
# there that nothing shows it reads or not, one of those in a record that
# does not say which, or a file whose tests are not read one by one holding
# other content
FILE_GONE, GONE, CHANGED, SHOWN = "file-gone", "gone", "changed", "shown"
BESIDE, LOADED, MOVED, UNREAD = "beside", "loaded", "moved", "unread"
# whole tests put into a proved file and no line changed, which moves no proof;
# or any other line put in, which may have changed what a proved test asks; or
# any line put into a file whose red was read by an exit, which names no test
ADDED, PUT_IN, UNNAMED = "added", "put in", "unnamed"
NOT_COUNTED = (CHANGED, PUT_IN, UNREAD, UNNAMED)


NAMES = re.compile(r"^\s*import\s*\{([^{}]*)\}\s*from\s*(\S.*)$")
QUOTED = re.compile(r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\""
                    r"|`(?:\\.|[^`\\])*`|//.*$")
OPENS_TEST = re.compile(r"\s*(?:it|test|describe)(?:\.\w+)*\s*[(`]")
# vitest moves these above every test of the file, wherever they are written
HOISTED = re.compile(r"\.(?:mock|doMock|hoisted)\(")


def whole_tests(lines):
    """whether `lines`, put into a test file side by side, are whole tests and
    comments: each that opens a statement opens a test, and every bracket
    they open they close. one this cannot read is not."""
    depth = 0
    for line in lines:
        bare = QUOTED.sub("", line)
        if HOISTED.search(bare) or not depth and bare.strip() \
                and not OPENS_TEST.match(line):
            return False
        for c in bare:
            depth += (c in "([{") - (c in ")]}")
            if depth < 0:
                return False
    return not depth


def lines_since(was, now):
    """-> how the test file `now` (bytes) stands beside `was`, blank lines
    and line ends aside: "" for the same lines, ADDED for whole tests put in
    (`whole_tests`), PUT_IN for any other line put in, CHANGED for a line
    changed or taken out. an import line that takes more names is ADDED."""
    old, new = ([line.rstrip() for line in data.decode(
        "utf-8", "surrogateescape").splitlines() if line.strip()]
        for data in (was, now))

    def same(a, b):
        a, b = NAMES.match(a), NAMES.match(b)
        return bool(a and b) and a.group(2) == b.group(2) and \
            {n.strip() for n in a.group(1).split(",")} <= {
                n.strip() for n in b.group(1).split(",")}

    if old == new:
        return ""
    at, put = 0, [[]]
    for line in new:
        if at < len(old) and (line == old[at] or same(old[at], line)):
            at += 1
            put.append([])
        else:
            put[-1].append(line)
    if at < len(old):
        return CHANGED
    return ADDED if all(map(whole_tests, put)) else PUT_IN


def source_of(data):
    """-> the python source in `data` (bytes), read in the encoding its byte
    order mark or its coding line names, as python reads it. a ValueError when
    it cannot be."""
    try:
        return importlib.util.decode_source(data)
    except SyntaxError as e:
        raise ValueError(str(e)) from None


def code_sha(data):
    """-> a hash of the python code in `data` (bytes) with comments and
    formatting out, marked CODE, of the bytes when it does not parse,
    marked BYTES, None for no file."""
    if data is None:
        return None
    try:
        tree = ast.parse(source_of(data))
    except (SyntaxError, ValueError):
        return BYTES + _sha(data)
    return CODE + _sha(ast.dump(tree).encode("utf-8"))


def ordered(fm):
    """whether any step of the flow says it writes tests or product code."""
    return any(s.get("writes") in ("tests", "product") for s in fm.steps)


def test_command(fm):
    """-> the first command of a red-test or red-first gate in the flow that
    runs one test, or None. one that carries a suite keeps it
    (`suites.Command`)."""
    for s in fm.steps:
        for g in s.get("gates") or []:
            cmd = g.get("command")
            if g.get("gate") in TEST_GATES and isinstance(cmd, (list, tuple)) \
                    and ("{test}" in cmd or getattr(cmd, "one", False)):
                return copy.copy(cmd) if isinstance(cmd, list) else list(cmd)
    return None


def norm(path):
    """a test path as one key, however a step wrote it: `/` for `\\`, no
    `./`, and case-folded where the file system ignores case."""
    out = posixpath.normpath((path or "").replace("\\", "/"))
    return out.casefold() if os.name == "nt" else out


def over(files):
    """-> the conftest.py paths, from the place, in the folder of each file
    in `files` (paths from the place) and in every folder above it up to
    the place, sorted."""
    out = set()
    for f in files:
        for folder in PurePosixPath((f or "").replace("\\", "/")).parents:
            out.add((folder / "conftest.py").as_posix())
    return sorted(out)


class Order(object):
    """what the run holds: the start snapshot, a red proof or a skip.
    `began` is the clock time it was made at, as this leg of the run starts
    and before any step."""

    def __init__(self, start, skip="", proof=None, cmd=None,
                 additions=False, own=()):
        self.began = time.time()
        self.start = start
        self.own = set(own)
        self.skip = skip
        self.proof = proof
        self.cmd = cmd
        self.additions = additions
        self.lost = ""
        self.dropped = None
        self.would_drop = []
        self.left = []
        self.rewritten = {}
        self.watching = {}
        self.red_bytes = {}
        self.wrote = {}

    def before(self, step, writes):
        """why `step` may not start, or "" when it may. a step of `own`
        (`spec.own_steps`) starts with no proof held: its own red-first gate
        shows the red after it, and that result is the proof."""
        if self.skip or writes != "product":
            return ""
        if self.start is None or not self.start.hashed:
            return (step + " writes product code, and the run has no start"
                    " snapshot to tell a test it wrote from one that was"
                    " there: no start snapshot, so no red test can be shown")
        if self.lost:
            return step + " writes product code, and " + self.lost
        if not self.proof and (step in self.own or self.rewritten):
            return ""
        if not self.proof:
            return (step + " writes product code, and the run holds no red"
                    " test yet: no red-test gate with red: true and a command"
                    " on a tests step has seen a test it wrote, or one the"
                    " run started with, fail."
                    " --skip-tests \"<reason>\" runs without tests,"
                    " --continue <run or commit> carries them")
        return ""

    def watch(self, step, writes):
        """note what the place holds before a step that says what it writes
        (`writes.py`). a step sent back keeps the hashes from before its
        first go, so it is held to undoing what it changed then."""
        if not self.holds(writes) or self.start is None \
                or not self.start.hashed:
            return
        if step not in self.watching:
            self.watching[step] = self.start.hashes()

    def after(self, step, writes, ruled=None, opened=None):
        """why a step fails for what it changed against its `writes:`, or
        "". `ruled` says whether a ruling quotes every spec line that moved
        since the run started, asked only of a product step. `opened` says
        whether an answer opened a line of a read-only spec
        (`Run.spec_opened`): the spec-files check then holds a tests or a
        product step to those lines."""
        if not self.holds(writes):
            return ""
        if step not in self.watching:
            return bounds.unseen(step, writes)
        spec_ok = writes == "product" and (
            self.additions or (ruled is not None and ruled())) \
            or writes in ("tests", "product") and opened is not None \
            and bool(opened())
        return bounds.held(step, writes, self.watching[step],
                           self.start.hashes(), self.start.from_place,
                           spec_ok)

    def holds(self, writes):
        """whether a step that says `writes` is checked after it: a tests
        step is a test check, which `--skip tests` turns off."""
        return writes in bounds.MAY and \
            not (self.skip and writes == "tests")

    def runner_wrote(self, path, data):
        """the runner itself wrote `data` to `path` in the place: a step
        watched since is held to those bytes there, not to what the file
        held before its first go. any other change to it is still the
        step's."""
        if not self.watching or self.start is None or not self.start.hashed:
            return
        try:
            rel = Path(path).resolve().relative_to(
                Path(self.start.root).resolve()).as_posix()
        except ValueError:
            return
        product = data is not None and rel in self.start.product_now()
        at = bounds.KINDS.index("product code")
        for held in self.watching.values():
            if product:
                held[at][rel] = _sha(data)
            else:
                held[at].pop(rel, None)

    def passed(self, step):
        self.watching.pop(step, None)

    def proven(self, step, results, output):
        """record the run's red proof from what `step`'s gates ran, the first
        time there is one, and add to it what a later go shows on a declared
        suite (`joins`). -> whether the record changed now."""
        if self.proof:
            joined = self.joins(step, results)
            self._keep_bytes()
            return joined
        proof = self.shown_red(step, results, output)
        if proof is None:
            return False
        self.proof = proof
        self._keep_bytes()
        self.lost, self.dropped = "", None
        for f in proof["tests"]:
            self.rewritten.pop(f, None)
        return True

    def joins(self, step, results):
        """add to the proof each test file of a declared suite the run wrote
        or changed that a red-test gate of `step` saw red and the proof does
        not hold. the gate keeps what it saw (`Result.files`) only while no
        product file has moved, and with no replay nothing shows that red
        again. a file the proof holds at the same bytes keeps its red, read
        again beside the helpers as they are now, unless it named the tests
        that failed and no longer does. a proof on tests the run was given
        takes no other file: its readers take each one for given. -> whether
        the proof changed."""
        seen = {}
        for r in results:
            if r.ok and r.gate == "red-test":
                seen.update(getattr(r, "files", None) or {})
        if not seen or self.skip or self.start is None \
                or not self.start.hashed:
            return False
        base = self.proof
        again = base.get("again") or {}
        held = suitegates.held(self)
        wrote = dict((norm(self.start.from_place(rel)),
                      (self.start.from_place(rel), _sha(now)))
                     for rel, now in self.start.test_changes())
        changed = False
        for name, saw in sorted(seen.items()):
            saw = list(saw)
            if name in held:
                at = again if name in (again.get("tests") or {}) else base
                was = (at.get("seen") or {}).get(name) or []
                if self._sha_now(name) != held[name] or saw == was or (
                        was and was[2] and not saw[2]):
                    continue
                at.setdefault("seen", {})[name] = saw
                changed = True
                continue
            f, sha = wrote.get(norm(name), (None, None))
            if f is None or f in held or base.get("source") == "supplied":
                continue
            for at in [base] + ([again] if again else []):
                at.setdefault("tests", {})[f] = sha
                at.setdefault("seen", {})[f] = saw
            base.setdefault("joined", {})[f] = step
            self.left = [g for g in self.left if g != f]
            self.rewritten.pop(f, None)
            changed = True
        return changed

    def past_red(self):
        """whether no red can be shown again: product code is written, and a
        declared suite has no replay."""
        return bool(suitegates.of(self.cmd) and self.start is not None
                    and self.start.hashed and suitegates.moved(self.start))

    def called_wrong(self, paths, ruled=None):
        """the tests in the files `paths` (as `norm` keys) are to be written
        again and shown red again: a file that joined the proof leaves it
        alone, one the proof began with takes a proof of this run's own with
        it. a declared suite cannot show that red once product code is
        written, so there each file `ruled` ({its path: the ruling that calls
        its test wrong}) names is put in `rewritten`, one whose red was never
        in the proof too, and leaves alone: the run goes on, and the file is
        never counted as red."""
        proof = self.proof or {}
        hit = [f for f in proof.get("tests") or {} if norm(f) in paths]
        joined = proof.get("joined") or {}
        own = proof.get("how") == "gate"
        if ruled and self.past_red():
            held = suitegates.held(self)
            by = dict((norm(f), said) for f, said in ruled.items())
            beside = [f for f in ruled if self._sha_now(f) and norm(f) not in
                      {norm(t) for t in [*held, *self.rewritten]}]
            hit = [f for f in hit if own or f in joined]
            for f in hit + [f for f in self.rewritten if norm(f) in paths] \
                    + beside:
                if norm(f) in by:
                    was = held.get(f) or (self.rewritten.get(f) or {}).get(
                        "was") or self._sha_now(f)
                    self.rewritten[f] = {"ruling": by[norm(f)], "was": was}
            self._leave(hit)
            if own and not proof["tests"]:
                self.proof = None
            elif own and all(f in joined for f in proof["tests"]):
                proof["step"] = sorted(joined.values())[0]
                proof["named"] = sorted(proof["tests"])
                del proof["joined"]
        elif own and any(f not in joined for f in hit):
            self.proof = None
        else:
            self._leave([f for f in hit if f in joined])

    def unseen(self):
        """-> a line for each test file of `rewritten`, with the ruling."""
        out = []
        for f, held in sorted(self.rewritten.items()):
            now = self._sha_now(f)
            if now is not None:
                out.append(f + (
                    " was called wrong after the code was there and is as it"
                    " was, so its red is not counted: " if now == held["was"]
                    else " was rewritten after the code was there and never"
                    " seen red: ") + held["ruling"])
        return out

    def _leave(self, files):
        """take `files`, which joined the proof, out of it again."""
        for at in (self.proof, (self.proof or {}).get("again")):
            for key in ("tests", "seen", "joined"):
                for f in files:
                    ((at or {}).get(key) or {}).pop(f, None)

    def shown_red(self, step, results, output):
        """-> the red proof what `step`'s gates ran shows, None for none."""
        if self.skip or self.start is None or not self.start.hashed:
            return None
        moved = dict((norm(self.start.from_place(rel)),
                      (self.start.from_place(rel), _sha(now)))
                     for rel, now in self.start.test_changes())
        for r in results:
            if not r.ok:
                continue
            files, named = [], []
            suite = getattr(r, "files", None) if r.gate == "red-test" else None
            if suite:
                files = named = list(suite)
            elif r.gate == "red-test" and r.detail.startswith("red, exit"):
                # the answer's words only for a command that takes no test: a
                # second line of them may name one the gate did not run
                named = list(r.ids) or named_test(output or "").split()
                files = [n.split("::")[0] for n in named]
            elif r.gate == "red-first" and r.tests:
                files = [t["test"].split("::")[0] for t in r.tests
                         if t["before"] == "red"]
            keys = sorted(set(norm(f) for f in files))
            found = [moved[k] for k in keys if k in moved]
            source = "written"
            if not found and named:
                there = self.supplied()
                found = [there[k] for k in keys if k in there]
                source = "supplied"
                if found and not self.red_at_start(suite or named):
                    found = []
            if found:
                # a supplied red was there at the start, so every test the
                # run writes comes after it, even one this step wrote
                ids = [] if source == "supplied" else (
                    self.start.new_test_ids() if self.start.start else None)
                proved = list(named) if named else [
                    t["test"] for t in r.tests if t["before"] == "red"]
                if source == "written":
                    proved = self.by_id(proved)
                nodes = self.nodes(dict(found), proved)
                return {"how": "gate", "step": step, "gate": r.gate,
                        "source": source, "tests": dict(found),
                        "named": list(named), "ids": ids, "nodes": nodes,
                        "text": self.texts(nodes),
                        "shapes": self.shapes(nodes),
                        "conftests": self.conftests(dict(found)),
                        **suitegates.proof_of(r)}
        return None

    def shown_again(self, step, writes, results, output):
        """once a proved test is not as it was, move what `stands` reads to
        the test `step` shows red now, when the step writes tests: its own
        rewrite, red again, is the run's test. the proof a resume reads
        (`recheck`) is left as it was. -> whether it moved."""
        base = self.proof
        if not base or writes != "tests" and step not in self.own:
            return False
        gone = set(t for t, _ in self.stands())
        if suitegates.of(self.cmd):
            # `stands` says nothing of whole tests put in, and the text a
            # later line compare reads has to be the one shown red last
            gone |= {f for f, sha in suitegates.held(self).items()
                     if self._sha_now(f) not in (None, sha)}
        shown = self.shown_red(step, results, output) if gone else None
        if shown is None or shown["source"] != "written":
            return False
        held = base.get("again") or base
        for f, sha in (held.get("tests") or {}).items():
            ids = (held.get("nodes") or {}).get(f) or {}
            left = dict((t, s) for t, s in ids.items() if t not in gone)
            if f in gone or ids and not left:
                continue
            new = f in shown["tests"]
            if not new:
                shown["tests"][f] = sha
            if left and (not new or f in shown["nodes"]):
                shown["nodes"][f] = dict(left, **shown["nodes"].get(f, {}))
                if not new and f in (held.get("text") or {}):
                    shown["text"][f] = held["text"][f]
            if not new and f in (held.get("seen") or {}):
                shown.setdefault("seen", {})[f] = held["seen"][f]
        base["again"] = dict((k, shown[k]) for k in (
            "step", "gate", "tests", "nodes", "text", "seen") if k in shown)
        base.pop("since", None)
        self._keep_bytes()
        return True

    def _keep_bytes(self):
        """hold, in memory alone, the bytes of each proved file of a declared
        suite that is as it was shown red."""
        if suitegates.of(self.cmd):
            for f, sha in suitegates.held(self).items():
                if self._sha_now(f) == sha:
                    self.red_bytes[f] = (self.start.place / f).read_bytes()

    def lines_moved(self, f):
        """-> how the proved file `f` of a declared suite, whose tests are
        not read one by one, stands beside its bytes as it was shown red: ""
        as it was, else as `lines_since` says, with any line put in UNNAMED
        for a suite that is only a command, UNREAD when those bytes are
        not kept (`wrote` has them for a run picked up, `undone.written`)."""
        sha, now = suitegates.held(self).get(f), self._sha_now(f)
        if now == sha or now is None:
            return ""
        was = self.red_bytes.get(f)
        if was is None:
            try:
                was = base64.b64decode((self.wrote.get(f) or {})["bytes"])
            except (KeyError, ValueError):
                return UNREAD
        if _sha(was) != sha:
            return UNREAD
        how = lines_since(was, (self.start.place / f).read_bytes())
        suite = suitegates.of_file(self.cmd, f)[0]
        return UNNAMED if how in (ADDED, PUT_IN) and suite and suite.by_exit \
            else how

    def not_counted(self):
        """-> the proved files of a declared suite that hold other lines than
        the ones shown red, or may, so whose red is not counted."""
        if not suitegates.of(self.cmd):
            return []
        return sorted(t for t, how in self.stands()
                      if how in NOT_COUNTED)

    def stands(self):
        """-> [(proved test id, or its file, how it moved)] for each test of
        the proof that is not as it was proved, [] while the proof stands. a
        proof a resume dropped is read too. one on tests the run was given
        (`given`) is not: the test-edits check holds those."""
        base = self.proof or self.dropped
        if self.skip or not base or base.get("how") != "gate" or \
                base.get("source") != "written" or self.start is None or \
                not self.start.hashed:
            return []
        held = base.get("again") or base
        out = []
        for f, sha in sorted((held.get("tests") or {}).items()):
            now = self._sha_now(f)
            if now is not None and self._kept_out(f):
                out.extend((t, GONE) for t in sorted(
                    (held.get("nodes") or {}).get(f) or [f]))
            elif now != sha:
                out.extend(self._moved_in(base, held, f))
        return out

    def _kept_out(self, f):
        """whether a conftest.py keeps the test file `f` out of a run of its
        folder (`keeps_out`) that did not as the run started."""
        if not f.endswith(".py"):
            return False
        now = {}
        for c in over([f]):
            try:
                now[c] = (self.start.place / c).read_bytes()
            except OSError:
                continue
        if not keeps_out(now, f):
            return False
        then = {}
        for c, data in now.items():
            if not self._moved_since_start(c):
                then[c] = data
            elif self.start.root is not None:
                then[c] = self.start.before((self.start.place / c).relative_to(
                    self.start.root).as_posix())
        return not keeps_out(then, f)

    def _moved_in(self, base, held, f):
        ids = (held.get("nodes") or {}).get(f)
        ids = ids if isinstance(ids, dict) else {}
        path = self.start.place / f
        if not os.path.lexists(path):
            return [(t, FILE_GONE) for t in sorted(ids or [f])]
        if suitegates.of(self.cmd):
            how = self.lines_moved(f)
            return [(f, how)] if how in NOT_COUNTED else []
        try:
            source = source_of(path.read_bytes())
            ast.parse(source)
        except (OSError, SyntaxError, ValueError):
            return [(f, UNREAD)]
        if not ids:
            return [(f, UNREAD)]
        grown = base.get("kept")
        grown = (grown.get(f) if isinstance(grown, dict) else None) or {}
        was = (held.get("text") or {}).get(f)
        out = []
        for t, sha in sorted(ids.items()):
            code = testedits.code_of(source, f, t)
            if not code:
                out.append((t, GONE if was is None
                            else on_condition(was, source, f, t)))
                continue
            now = _sha(code.encode("utf-8"))
            if now == sha or now in (grown.get(t) or ()):
                # `code_of` leaves every other class pytest collects out, a
                # base of the test's own class or a second one of its name too
                how = "" if was is None else how_moved(was, source, f, t)
                if how:
                    out.append((t, how))
                continue
            how = MOVED if was is None else how_moved(was, source, f, t)
            if how == CHANGED and (base.get("shown") or {}).get(t) == now:
                how = SHOWN
            if how:
                out.append((t, how))
        return out

    def shown_after(self, step, results):
        """note the code each proved test whose own code changed has now, when
        the red-first gate of `step`'s pass has it on its record as red
        without the fix, on an assertion as that gate reads it (`red_on`),
        and green with it. a red on a name the change adds shows that the
        name was not there, and an error is no wrong answer the test asks
        about, so neither is noted. -> whether what is noted changed."""
        record = [t for r in results if r.gate == "red-first"
                  for t in r.tests or ()]
        base = self.proof or self.dropped
        if not record or not base:
            return False
        held = dict(base.get("shown") or {})
        for test, how in self.stands():
            if how != CHANGED:
                continue
            f = test.partition("::")[0]
            said = [t for t in record if _plain(t.get("test")) == _plain(test)]
            red = [t.get("red_on") for t in said if t.get("before") == "red"]
            if red and all(on == red_on("assertion") for on in red) and all(
                    t.get("after") == "green" for t in said):
                source = source_of((self.start.place / f).read_bytes())
                held[test] = _sha(testedits.code_of(source, f, test).encode(
                    "utf-8"))
        if held == (base.get("shown") or {}):
            return False
        base["shown"] = held
        return True

    def gone(self):
        """-> the files of the proof, supplied and carried ones too, that are
        not in the place, then each proved test gone from a file that is. one
        whose code is still in its file is not gone, though pytest no longer
        runs it."""
        files = sorted((self.proof or {}).get("tests") or {})
        return [f for f in files if self.start is not None
                and not os.path.lexists(self.start.place / f)] \
            + [t for t, how in self.stands()
               if how == GONE and not self._in_its_file(t)]

    def idle(self):
        """-> each proved test pytest no longer runs for what its own file
        says, its code still there. one a conftest.py keeps out is not here:
        a command that names its file still runs it."""
        return [t for t, how in self.stands()
                if how == GONE and self._in_its_file(t)
                and not self._kept_out(t.partition("::")[0])]

    def _in_its_file(self, test):
        f, _, name = test.partition("::")
        try:
            source = source_of((self.start.place / f).read_bytes())
        except (OSError, ValueError):
            return False
        return not name or bool(testedits.code_of(source, f, test))

    def saw(self, step):
        """note `step` ("" for no step of this leg) as the one that moved
        each proved test it left other than it found it. -> whether what is
        noted changed."""
        base = self.proof or self.dropped
        if not base:
            return False
        was = base.get("since") or {}
        now = dict((t, was.get(t, step)) for t, _ in self.stands())
        if now == was:
            return False
        base["since"] = now
        return True

    def by(self, test):
        """-> the step noted as having moved `test`, "" for a move between
        two legs, None for none noted."""
        return ((self.proof or self.dropped or {}).get("since") or {}).get(
            test)

    def carried_on(self, folder):
        """take the proof the leg kept in `folder` had dropped, when this one
        holds none, and note what moved since that leg. -> whether what is
        noted changed."""
        if not self.proof and not self.dropped:
            self.dropped = _kept_in(folder).get("dropped") or None
        return self.saw("")

    def texts(self, nodes):
        """-> {proved file: its text} for the files whose tests `nodes`
        holds by their code, as the place holds them now: what a later read
        of one is compared with (`how_moved`)."""
        out = {}
        for f in nodes or {}:
            try:
                out[f] = source_of((self.start.place / f).read_bytes())
            except (OSError, ValueError):
                continue
        return out

    def supplied(self):
        """-> {key: (path from the place, sha256 at the start)} for the test
        files the run started with."""
        out = {}
        for rel, sha in self.start.tests.items():
            f = self.start.from_place(rel)
            out[norm(f)] = (f, sha)
        return out

    def red_at_start(self, test):
        """whether `test` fails on an assertion in a checkout of the start
        commit holding the place as it started: no conftest, helper or
        tooling a step wrote since. a setup or collection error, no start
        commit, or no command to run it with is no. a declared suite has no
        such checkout: there `test` is what its gate saw (`Result.files`)."""
        if suitegates.of(self.cmd):
            return suitegates.as_started(self.cmd, self.start, test)
        if not self.cmd or not self.start.start:
            return False
        gate = RedFirstGate(command=self.cmd)
        try:
            with worktree.temporary(self.start.root, self.start.start) as tree:
                self.start.lay_out(tree, [])
                r, _ = gate.ran(self.cmd, test, self.start.place_in(tree))
        except ValueError:
            return False
        if r is None:
            return False
        tests = list(test) if isinstance(test, (list, tuple)) else [test]
        cases = [testread.read_exit(r.returncode, r.stdout, t,
                                    stderr=r.stderr) for t in tests]
        return any(testread.failed_in_call(r.returncode, r.stdout, t, r.stderr)
                   for t in tests) and not any(
                       c is not None and c.state == testread.ERROR
                       for c in cases)

    def given(self):
        """-> ({path from the place: sha256}, where they came from) for the
        tests the proof holds that the run did not write, ({}, "") when
        it wrote them."""
        if not self.proof:
            return {}, ""
        if self.proof.get("how") == "carried":
            joined = self.proof.get("joined") or {}
            return dict((f, sha) for f, sha in (
                self.proof.get("tests") or {}).items() if f not in joined), \
                "carried from " + self.proof["from"]
        if self.proof.get("source") == "supplied":
            return dict(self.proof.get("tests") or {}), \
                "supplied, red at the start"
        return {}, ""

    def nodes(self, files, proved):
        """-> {proved test file: {test id: sha256 of its code}} for each
        python file in `files` whose every proved test in `proved` is read
        by `testedits.code_of`. a file left out is held by its whole
        content, as is every file of a proof with no tests named."""
        by_key = dict((norm(f), f) for f in files)
        wanted = {}
        for test in proved:
            path, sep, rest = (test or "").partition("::")
            f = by_key.get(norm(path))
            if f is not None:
                wanted.setdefault(f, []).append(
                    f + "::" + rest if sep else "")
        out = {}
        for f, tests in sorted(wanted.items()):
            if not f.endswith(".py") or "" in tests:
                continue
            try:
                source = source_of((self.start.place / f).read_bytes())
            except (OSError, ValueError):
                continue
            codes = dict((t, testedits.code_of(source, f, t)) for t in tests)
            if all(codes.values()):
                out[f] = dict((t, _sha(c.encode("utf-8")))
                              for t, c in sorted(codes.items()))
        return out

    def by_id(self, proved):
        """-> `proved` with each bare file name the run wrote tests into
        turned into the ids of the tests it added or changed there, so each
        is held by its code. a file whose tests are not read one by one
        (`Snapshot.new_test_ids` names it whole) stays whole."""
        new = self.start.new_test_ids()
        out = []
        for test in proved:
            key = norm(test)
            if "::" in (test or "") or any(norm(i) == key for i in new):
                out.append(test)
                continue
            ids = [i for i in new if "::" in i
                   and norm(i.split("::")[0]) == key]
            out.extend(ids or [test])
        return out

    def shapes(self, nodes):
        """-> {proved file: {test id: `shape_of` it}} for the tests `nodes`
        holds by their code, as the place holds them now."""
        out = {}
        for f, held in sorted((nodes or {}).items()):
            try:
                source = source_of((self.start.place / f).read_bytes())
            except (OSError, ValueError):
                continue
            got = dict((t, shape_of(source, f, t)) for t in held)
            if all(got.values()):
                out[f] = dict((t, {"code": s["code"], "imports": s["imports"]})
                              for t, s in got.items())
        return out

    def kept(self, step, results):
        """add the code each proved test has now to the code the proof
        holds it by (`kept` in the record), once `step`'s red-first gate
        passed with a test added after the red was first shown, when every
        proved test whose code moved is in that gate's record under its own
        id (case kept) as red without the fix and green with it, and moved
        by new imports alone (`explained`). -> whether the proof grew."""
        if not self.proof or self.proof.get("how") != "gate" \
                or self.start is None:
            return False
        record = next((r.tests for r in results if r.gate == "red-first"
                       and r.ok and r.tests), None)
        late = [t for t in record or () if t.get("added") == "after green"]
        if not late:
            return False
        by = dict((_slashed(t.get("test")), t) for t in record)
        nodes = self.proof.get("nodes") or {}
        shapes = self.proof.get("shapes") or {}
        grown = self.proof.get("kept")
        grown = grown if isinstance(grown, dict) else {}
        adds = []
        for f, held in sorted(nodes.items()):
            try:
                source = source_of((self.start.place / f).read_bytes())
            except (OSError, ValueError):
                return False
            reads = late_reads(source, f, late)
            for test, sha in held.items():
                code = testedits.code_of(source, f, test)
                now_sha = _sha(code.encode("utf-8")) if code else None
                if now_sha is not None and (now_sha == sha or now_sha in (
                        grown.get(f) or {}).get(test, ())):
                    continue
                t = by.get(_slashed(test)) or by.get(
                    _slashed(test).split("[", 1)[0]) or {}
                was = (shapes.get(f) or {}).get(test)
                now = shape_of(source, f, test)
                if now_sha is None or t.get("before") != "red" \
                        or t.get("after") != "green" or not was or not now \
                        or reads is None or not explained(was, now, reads):
                    return False
                adds.append((f, test, now_sha))
        if not adds:
            return False
        for f, test, sha in adds:
            grown.setdefault(f, {}).setdefault(test, []).append(sha)
        self.proof["kept"] = grown
        return True

    def held_by_tests(self, f):
        """whether proved test file `f` still holds every proved test of it
        as it was proved, or as `kept` added it, read by the proof's `nodes`.
        False when the proof named none in `f`, the file cannot be read or a
        test is gone."""
        held = (self.proof.get("nodes") or {}).get(f)
        if not isinstance(held, dict) or not held:
            return False
        grown = self.proof.get("kept")
        grown = (grown.get(f) if isinstance(grown, dict) else None) or {}
        try:
            source = source_of((self.start.place / f).read_bytes())
        except (OSError, ValueError):
            return False
        for test, sha in held.items():
            code = testedits.code_of(source, f, test)
            if not code:
                return False
            now = _sha(code.encode("utf-8"))
            if now != sha and now not in (grown.get(test) or ()):
                return False
        return True

    def _sha_now(self, f):
        try:
            return _sha((self.start.place / f).read_bytes())
        except OSError:
            return None

    def _code_now(self, c):
        try:
            return code_sha((self.start.place / c).read_bytes())
        except OSError:
            return None

    def _kept_moved(self, c, was):
        """whether conftest.py `c` is not as the proof kept it: by its code
        for a kept value in `code_sha`'s marked form, by its bytes for an
        unmarked one, which a proof kept before conftests were read by
        their code holds, and for one marked as bytes."""
        if isinstance(was, str) and not was.startswith(CODE):
            return self._sha_now(c) != was.removeprefix(BYTES)
        return self._code_now(c) != was

    def conftests(self, files):
        """-> {conftest.py path from the place: `code_sha` of it, None when
        there is none} for the folder of each file in `files` and each
        folder above it up to the place: what pytest loads before those
        tests run."""
        return dict((c, self._code_now(c)) for c in over(files))

    def _moved_since_start(self, c):
        """whether the code of conftest.py `c` (from the place) is not as
        the run started, read from the start commit or the files loose at
        the start; by the start snapshot's hash when neither keeps it, and
        True when nothing can be read."""
        now = self._code_now(c)
        try:
            rel = (self.start.place / c).relative_to(
                self.start.root).as_posix()
        except (TypeError, ValueError):
            return now is not None
        was = self.start.before(rel)
        if was is not None:
            return now != code_sha(was)
        for hashed in (self.start.tests, self.start.specs, self.start.product):
            if rel in hashed:
                return now is None or self._sha_now(c) != hashed[rel]
        return now is not None

    def recheck(self):
        """drop a proof whose proved tests are not what it proved, saying why
        in `lost`: each proved python test read by its code and the code of
        its file it reads, any other proved file by its whole content (one
        that joined the proof on a later go is taken out alone, `left`), and
        each conftest.py over a proved file by its code as the proof found
        it (as the run started, for a proof that did not keep them), whose
        move is `would_drop` while CONFTESTS observes. -> the why, "" when
        it holds."""
        if not self.proof or self.start is None:
            return ""
        self._text_again(self.proof)
        moved, stays = [], []
        tests = self.proof.get("tests") or {}
        for f in sorted(tests):
            if self._sha_now(f) not in _shown_at(self.proof, f) \
                    and not self.held_by_tests(f):
                (stays if suitegates.stands(self, f) else moved).append(f)
        joined = self.proof.get("joined") or {}
        self.left = []
        if all(f in joined for f in moved):
            self._leave(moved)
            self.left, moved = moved, []
        kept = self.proof.get("conftests")
        kept = kept if isinstance(kept, dict) else {}
        self.would_drop = stays
        for c in over(tests):
            if self._kept_moved(c, kept[c]) if c in kept \
                    else self._moved_since_start(c):
                (moved if CONFTESTS == ENFORCE else self.would_drop).append(c)
        if moved:
            self.lost = ("the tests its red proof was shown on are not as"
                         " they were: " + ", ".join(moved))
            self.dropped, self.proof = self.proof, None
        return self.lost

    def first_ids(self):
        """-> the new test ids there were when the red was first shown by a
        gate in this run, or None when the proof was carried, came from no
        gate or is older than this record."""
        if not self.proof or self.proof.get("how") != "gate":
            return None
        ids = self.proof.get("ids")
        return list(ids) if isinstance(ids, list) else None

    def said(self):
        """-> the handoff's line on the order, "" when nothing is held."""
        if self.skip:
            return ("tests skipped: " + self.skip + " (--skip tests), so no"
                    " test check applied")
        if not self.proof:
            return ""
        joined = self.proof.get("joined") or {}
        files = ", ".join(f for f in sorted(self.proof.get("tests") or {})
                          if f not in joined)
        more = "".join(
            ", then red-test on " + step + " (" + ", ".join(
                f for f in sorted(joined) if joined[f] == step) + ", written)"
            for step in sorted(set(joined.values())))
        if self.left:
            more += "; taken off it, not as it was shown red: " + ", ".join(
                self.left)
        if self.proof.get("how") == "carried":
            return "tests carried from " + self.proof["from"] + " (" + files \
                + ")" + more
        source = self.proof.get("source")
        line = ("red before any product code: " + self.proof["gate"] + " on "
                + self.proof["step"] + " (" + files
                + (", " + source if source else "") + ")" + more)
        if self.would_drop:
            line = line + "; would drop it, observed only: " + ", ".join(
                c + " is not as the proof found it" for c in self.would_drop)
        return line

    def _on_disk(self, proof):
        """-> `proof` as the run's folder keeps it: without the text of a
        file that may hold a secret, whose tests its `nodes` still hold by
        their code."""
        if not proof or self.start is None:
            return proof
        out = dict(proof)
        if isinstance(out.get("again"), dict):
            out["again"] = self._on_disk(out["again"])
        if isinstance(out.get("text"), dict):
            out["text"] = dict(
                (f, text) for f, text in out["text"].items()
                if not may_hold_secret(self.start.place, f,
                                       text.encode("utf-8", "replace")))
        return out

    def _text_again(self, proof):
        """take back, from the place, the text `_on_disk` left out of `proof`
        for each file that is still as it was proved."""
        for held in (proof, proof.get("again")):
            if not isinstance(held, dict) or \
                    not isinstance(held.get("text"), dict):
                continue
            tests = held.get("tests") or {}
            left = [f for f in held.get("nodes") or {}
                    if f not in held["text"] and f in tests
                    and self._sha_now(f) == tests[f]]
            held["text"].update(self.texts(left))

    def save(self, folder):
        from agentweft.runner.manifest import written_whole

        Path(folder).mkdir(parents=True, exist_ok=True)
        held = {"skip": self.skip, "proof": self._on_disk(self.proof)}
        if self.dropped and not self.proof:
            held["dropped"] = self._on_disk(self.dropped)
        if self.rewritten:
            held["rewritten"] = self.rewritten
        written_whole(Path(folder) / FILE, json.dumps(
            held, indent=1, sort_keys=True).encode("utf-8"))


# a name read through one of these is not in the code as a name
DYNAMIC = frozenset(("globals", "locals", "vars", "eval", "exec"))


def own_code(tree, name, test):
    """-> [every definition of the test `test` (an id under `name`) in
    `tree`]: pytest runs the last one."""
    plain = test.split("[", 1)[0]
    return [n for t, n in testedits._named_tests(tree, name) if t == plain]


def how_moved(was, now, name, test):
    """-> how the test `test` of the python source `was` is moved in `now`,
    "" when it runs as it did: GONE for one pytest no longer runs (`stopped`),
    CHANGED for its own code (a parametrize case
    added, read as `testedits.extended_by` reads a start test's, and its
    docstring are no change), BESIDE for code of
    its file it reads (`reach`), LOADED for code there that nothing shows it
    reads or not. code beside it that it does not read, a helper or an import
    a new test brought, says nothing."""
    off = stopped(was, now, name, test)
    if off == GONE:
        return GONE
    then, later = ast.parse(was), ast.parse(now)
    old, new = own_code(then, name, test), own_code(later, name, test)
    if len(old) != len(new) or not all(
            ast.dump(a) == ast.dump(b) or testedits.extended_by(a, b)
            for a, b in zip(map(undocumented, old), map(undocumented, new))):
        return CHANGED
    runs, loads = reach(then, old, old)
    # what a case added to it reads is the case's, not the proof's
    runs_now, loads_now = reach(later, new, old)
    return BESIDE if runs != runs_now else \
        LOADED if loads != loads_now else off


def on_condition(was, now, name, test):
    """-> how the test `test` of the python source `was` that is not where it
    was in `now` is moved: LOADED when it is there as it was but under an
    `if`, a `try` or the like, CHANGED when it is there with other code, GONE
    when it is not there or only under what is never true as it runs."""
    old = own_code(ast.parse(was), name, test)
    tree = ast.parse(now)
    tree.body = _flat(tree.body)
    new = own_code(tree, name, test)
    if not new:
        return GONE
    return LOADED if list(map(ast.dump, map(undocumented, old))) == list(
        map(ast.dump, map(undocumented, new))) else CHANGED


def _flat(body):
    """-> the statements of `body` with those under each compound one put in
    its place, in a test class too, the body of an `if` that never holds as
    the file runs left out."""
    out = []
    for st in body:
        if isinstance(st, testedits.COMPOUND):
            under = _under(st)
            asks = getattr(st, "test", None)
            if isinstance(asks, ast.Constant) and not asks.value or \
                    "TYPE_CHECKING" in (getattr(asks, "id", ""),
                                        getattr(asks, "attr", "")):
                under = st.orelse
            out.extend(_flat(under))
            continue
        if isinstance(st, ast.ClassDef) and collected(st):
            st.body = _flat(st.body)
        out.append(st)
    return out


def stopped(was, now, name, test):
    """-> GONE for a test of the python source `was` that pytest runs and no
    longer runs in `now`, though its code is there, LOADED for one that may
    not run there, "" for one that does (`_off`)."""
    before = _off(ast.parse(was), name, test)
    after = _off(ast.parse(now), name, test)
    return "" if before in (after, GONE) else after


def _off(tree, name, test):
    """-> GONE when pytest does not run the test `test` that `tree` holds:
    its name, or its class's, is bound to something else below it, one of
    them or the file is marked `__test__ = False`, or its class has an
    `__init__` or a `__new__`. LOADED when one of those holds only on a
    condition, reads the test first, or is a class whose bases the file does
    not hold: a unittest case runs with an `__init__`. "" for none."""
    nodes = own_code(tree, name, test)
    if not nodes:
        return ""
    node = nodes[-1]
    home = next((c for c in tree.body if isinstance(c, ast.ClassDef)
                 and node in c.body), None)
    said = [_rebound(tree.body, home or node), _switched(tree.body)]
    if home:
        said.append(_rebound(home.body, node))
        kin, whole = _kin(tree, home)
        said.append(next((s for s in (_switched(c.body) for c in kin)
                          if s is not None), None))
        if any(b in ("__init__", "__new__") for c in kin
               for bound, _, _ in _parts(c.body, False) for b in bound):
            said.append(GONE if whole else LOADED)
    return GONE if GONE in said else LOADED if LOADED in said else ""


def _rebound(body, node):
    """-> GONE when a statement of `body` below the definition `node` binds
    its name to something else or marks it no test, LOADED when one may, or
    does once another has read the name, "" for none."""
    out, read = "", False
    for st in body[body.index(node) + 1:]:
        if _main_guard(st) or isinstance(st, ast.AnnAssign) \
                and st.value is None:
            continue
        marked = isinstance(st, ast.Assign) and any(
            isinstance(t, ast.Attribute) and t.attr == "__test__"
            and getattr(t.value, "id", "") == node.name for t in st.targets)
        if marked:
            if not isinstance(st.value, ast.Constant):
                out = out or LOADED
            elif not st.value.value:
                out = GONE
            continue
        if not isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
            read = read or node.name in testedits._reads(st)
        if any(node.name in bound for bound, _, _ in _parts([st])):
            if not read and not isinstance(st, testedits.COMPOUND):
                return GONE
            out = out or LOADED
    return out


def _switched(body):
    """-> how the last `__test__` bound in `body` leaves what is in it: GONE
    for a false one, "" for a true one, LOADED for one that is not known,
    None for none bound."""
    out = None
    for bound, st, _ in _parts(body, False):
        if "__test__" not in bound:
            continue
        known = isinstance(st, ast.Assign) and isinstance(st.value,
                                                          ast.Constant)
        out = LOADED if not known else "" if st.value.value else GONE
    return out


def _kin(tree, home):
    """-> ([the class `home` and each class it is built on that `tree`
    holds, itself first], whether those are all of them)."""
    held = dict((c.name, c) for c in tree.body if isinstance(c, ast.ClassDef))
    out, whole = [home], True
    for c in out:
        for base in c.bases:
            found = held.get(getattr(base, "id", ""))
            if found is None:
                whole = whole and getattr(base, "id", "") == "object"
            elif found not in out:
                out.append(found)
    return out, whole


def keeps_out(conftests, f):
    """whether `conftests`, {conftest.py path: its bytes}, keep the test file
    `f` out of a run that is not given its name: a `collect_ignore` or
    `collect_ignore_glob` names it or a folder over it as plain strings. the
    nearest conftest.py that binds one is the one pytest reads."""
    path = PurePosixPath(f)
    for at in [path] + list(path.parents)[:-1]:
        for bound in ("collect_ignore", "collect_ignore_glob"):
            for folder in at.parents:
                named = _ignored(conftests.get(
                    (folder / "conftest.py").as_posix()), bound)
                if named is None:
                    continue
                if any(posixpath.normpath(posixpath.join(
                        folder.as_posix(), n)) == at.as_posix()
                        if bound == "collect_ignore" else fnmatch.fnmatch(
                            at.relative_to(folder).as_posix(),
                            posixpath.normpath(n))
                        for n in named):
                    return True
                break
    return False


def _ignored(data, bound):
    """-> the plain strings the conftest.py bytes `data` bind `bound` to at
    their top, None when they do not bind it or do not parse."""
    try:
        body = ast.parse(source_of(data or b"")).body
    except (SyntaxError, ValueError):
        return None
    out = None
    for st in body:
        told = _called_on(st, bound)
        if told is not None:
            out = None if out is None else told(out)
        elif getattr(st, "value", None) is not None and \
                bound in [n for n, _ in testedits._bound(st)]:
            named = _strings(_part_of(st, bound))
            out = (out or []) + named if isinstance(st, ast.AugAssign) \
                else named
    return out


def _called_on(st, bound):
    """-> what the statement `st` does to the list `bound`, as a function of
    what it held, None when it calls nothing on it that adds to it or empties
    it."""
    call = st.value if isinstance(st, ast.Expr) else None
    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
            and getattr(call.func.value, "id", "") == bound):
        return None
    arg = call.args[0] if call.args else None
    return {"append": lambda had: had + _strings(ast.List([arg])),
            "extend": lambda had: had + _strings(arg),
            "clear": lambda had: []}.get(call.func.attr)


def _part_of(st, bound):
    """-> the value the assignment `st` binds `bound` to, one of several
    names its own part of the value."""
    for t in getattr(st, "targets", []):
        names = getattr(t, "elts", [])
        parts = getattr(st.value, "elts", [])
        if len(names) == len(parts):
            for name, part in zip(names, parts):
                if getattr(name, "id", "") == bound:
                    return part
    return st.value


def _strings(value):
    """-> the plain strings of a list, a tuple or a set written out, and of
    two of them added."""
    if isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add):
        return _strings(value.left) + _strings(value.right)
    return [e.value for e in getattr(value, "elts", [])
            if isinstance(e, ast.Constant) and isinstance(e.value, str)]


def undocumented(node):
    """-> the test function `node` with its docstring out."""
    if not testedits._docstring(node.body[0]):
        return node
    out = copy.copy(node)
    out.body = node.body[1:]
    return out


def untested(node):
    """-> the class `node`, one pytest collects, with its own tests out: a
    class built on it runs them under its own name."""
    if not (isinstance(node, ast.ClassDef) and collected(node)):
        return node
    out = copy.copy(node)
    out.body = [m for m in node.body if not testedits._is_test_func(m)
                or testedits._fixture(m)]
    return out


def _wide(node):
    """-> (the names the code of `node` reads, takes as a fixture or spells
    as a string, the attributes it reads)."""
    names, attrs = testedits._reads(node), set()
    for n in ast.walk(node):
        if isinstance(n, ast.Attribute):
            attrs.add(n.attr)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):
            names.add(n.value)
        elif isinstance(n, ast.Call) and getattr(
                n.func, "attr", "") == "getfixturevalue" and not all(
                    isinstance(a, ast.Constant) for a in n.args):
            names.add("globals")
    return names, attrs


def _parts(body, top=True):
    """-> [(the names it binds, the statement, one binding of an import as
    text or "")] for the code in `body`, a module's or a test class's, an
    import name by name, no docstring."""
    out = []
    for node in body:
        if testedits._docstring(node):
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            out.extend(([bound], node, bound + " = " + to)
                       for bound, to in testedits._bound(node))
            continue
        bound = [n for n, _ in testedits._bound(node, top)]
        if isinstance(node, testedits.COMPOUND):
            bound = [n for found, _, _ in _parts(_under(node), False)
                     for n in found]
        out.append((bound, node, ""))
    return out


def _under(node):
    """-> the statements right in the bodies of a compound one."""
    out = []
    for part in ("body", "orelse", "finalbody"):
        out.extend(getattr(node, part, None) or [])
    for handler in getattr(node, "handlers", None) or []:
        out.extend(handler.body)
    return out


def _main_guard(node):
    test = node.test if isinstance(node, ast.If) else None
    return isinstance(test, ast.Compare) and not node.orelse and \
        getattr(test.left, "id", "") == "__name__" and len(test.ops) == 1 \
        and isinstance(test.ops[0], ast.Eq)


def _quiet(node):
    """whether a statement does nothing as the file loads but bind the names
    it binds: a definition, an import of names, an assignment to plain names,
    an `if` or a `try` of those, a main guard pytest never enters. one that
    may skip the file or patches something does more."""
    if _main_guard(node):
        return True
    if any(_skips(n) or _patches(n) for n in _at_load(node)):
        return False
    if isinstance(node, (ast.If, ast.Try)):
        asks = getattr(node, "test", None) or ast.Pass()
        return not any(isinstance(n, ast.Call) for n in ast.walk(asks)) \
            and all(_quiet(n) for n in _under(node))
    if isinstance(node, ast.ImportFrom):
        return all(a.name != "*" for a in node.names)
    return isinstance(node, (ast.Import, ast.Pass)) or \
        testedits._docstring(node) or not testedits._acts(node)


def _given(node):
    """-> the name a fixture's own `name=` gives it, None for none."""
    return next((k.value.value for d in getattr(node, "decorator_list", [])
                 if isinstance(d, ast.Call) for k in d.keywords
                 if k.arg == "name" and testedits._fixture(node)
                 and isinstance(k.value, ast.Constant)), None)


def _at_load(node):
    """-> each node of `node` python runs as it loads the file: no body of a
    function or a lambda."""
    todo = [node]
    while todo:
        n = todo.pop()
        yield n
        body = getattr(n, "body", None) if isinstance(n, (
            ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) else None
        out = body if isinstance(body, list) else [body]
        todo.extend(c for c in ast.iter_child_nodes(n)
                    if not any(c is b for b in out))


def _skips(node):
    """whether `node` is a call that may skip the file it is made in as it
    loads: an importorskip, or `pytest.skip`, not the mark of that name."""
    if not isinstance(node, ast.Call):
        return False
    called = getattr(node.func, "attr", "") or getattr(node.func, "id", "")
    return called == "importorskip" or called == "skip" and getattr(
        getattr(node.func, "value", None), "id", "") == "pytest"


def _patches(node):
    """whether `node` is a call that may put something else in place of what a
    test calls: a `setattr`, or the `start` of a patch, not of a match."""
    if not isinstance(node, ast.Call):
        return False
    called = getattr(node.func, "attr", "") or getattr(node.func, "id", "")
    return called in ("setattr", "delattr") or called == "start" and \
        "patch" in ast.dump(node.func)


def reach(tree, tests, reads):
    """-> (the code of `tree` the test runs with, the code there that may
    reach it and nothing shows whether), each as text, the test's own code
    out. `tests` is its definitions there (`own_code`) and `reads` the ones
    whose names are looked up, as it was proved. it runs with each statement
    that binds a name it reads, takes as a fixture or spells as a string,
    itself or through what those read, with what pytest reads by its name
    (`testedits.by_pytest`), an autouse fixture, and its class's bases,
    decorators and the members it reads. a statement that acts as the file
    loads (`_quiet`) may reach it, and so may code that sets a global it
    reads, and all of the file once it looks a name up as it runs
    (DYNAMIC)."""
    names, attrs = set(), set()

    def read(node):
        found = _wide(node)
        names.update(found[0])
        attrs.update(found[1])

    for node in reads:
        read(node)
    home = next((c for c in tree.body if isinstance(c, ast.ClassDef)
                 and any(t in c.body for t in tests)), None)
    head = home.decorator_list + home.bases + home.keywords if home else []
    for node in head:
        read(node)
    parts = [(bound, untested(node), said, False) for bound, node, said
             in _parts(tree.body) if node is not home and node not in tests]
    if home:
        parts += [(bound, node, said, True) for bound, node, said
                  in _parts(home.body, False) if node not in tests]
    taken = set()
    grew = True
    while grew:
        grew = False
        for n, (bound, node, said, member) in enumerate(parts):
            if n in taken or not (
                    any(b in names or member and b in attrs for b in bound)
                    or _given(node) in names
                    or not testedits._is_test_func(node)
                    and any(testedits.by_pytest(b) for b in bound)
                    or any(testedits._autouse(d) for d in getattr(
                        node, "decorator_list", []))):
                continue
            taken.add(n)
            grew = True
            if not said:
                read(node)
    runs, imports, loads = [ast.dump(n) for n in head], [], []
    for n, (bound, node, said, _) in enumerate(parts):
        if n in taken and said:
            imports.append((bound[0], said))
        elif n in taken:
            runs.append(ast.dump(node))
        elif not _quiet(node) or names & DYNAMIC and not (
                testedits._is_test_func(node)
                or isinstance(node, ast.ClassDef) and collected(node)) \
                or any(isinstance(g, ast.Global) and names & set(g.names)
                       for g in ast.walk(node)):
            loads.append(said or ast.dump(node))
    # two imports of one name keep their order, the last one being read
    runs += [said for _, said in sorted(imports, key=lambda i: i[0])]
    return "\n".join(runs), "\n".join(loads)


def _bound(alias, module):
    """-> (the name an import alias binds, what it binds it to)."""
    if module is None:
        name = alias.asname or alias.name.split(".")[0]
        return name, "import " + alias.name
    return alias.asname or alias.name, "from " + module + " import " \
        + alias.name


def shape_of(source, name, test):
    """-> {"code": a hash of what `testedits.code_of` reads of `test` with
    the import statements out, "imports": {name: [what each import binds it
    to, in order]}, "used": every name that code binds or reads}, None when
    the test is not there or the source does not parse."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    parts = testedits._code_parts(tree, name, test)
    if not parts:
        return None
    imports, code, used = {}, [], set()
    for part in parts:
        if isinstance(part, ast.Import):
            module = None
        elif isinstance(part, ast.ImportFrom):
            module = "." * (part.level or 0) + (part.module or "")
        else:
            code.append(ast.dump(part))
            for n in ast.walk(part):
                for field in ("id", "name", "arg"):
                    if isinstance(getattr(n, field, None), str):
                        used.add(getattr(n, field))
            continue
        for alias in part.names:
            bound, to = _bound(alias, module)
            imports.setdefault(bound, []).append(to)
    return {"code": _sha("\n".join(code).encode("utf-8")),
            "imports": imports, "used": sorted(used)}


def _slashed(test):
    """a test id with `/` for `\\`, its case kept: two ids that differ in
    case are two tests to pytest."""
    return (test or "").replace("\\", "/")


def _plain(test):
    """a test id with its path as one key and a case's `[...]` left off."""
    path, sep, rest = (test or "").partition("::")
    return norm(path) + sep + rest.split("[", 1)[0]


def late_reads(source, name, late):
    """-> every name the tests in `late` (red-first record entries) read
    in their own code, decorators included, their parameters (a fixture
    each) and their locals out; None when one of them is not in `source`
    or it does not parse."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    out = set()
    for t in late:
        test = _slashed(t.get("test"))
        if norm(test.split("::")[0]) != norm(name):
            continue
        parts = testedits._read_parts(tree, name, name + "::"
                                      + test.partition("::")[2].split("[")[0])
        if not parts:
            return None
        node = parts[0]
        local = set(a.arg for a in ast.walk(node.args)
                    if isinstance(a, ast.arg))
        for n in ast.walk(node):
            if isinstance(n, ast.Name):
                (local.add if isinstance(n.ctx, ast.Store) else out.add)(
                    n.id)
        out -= local
    return out


def pytest_reads(bound):
    """whether pytest reads a name bound at the top of a test module by its
    name: a mark, a plugin list, a setup or teardown hook, a pytest hook."""
    return bound == "*" or bound == "pytestmark" or bound.startswith(
        ("pytest_", "setup", "teardown"))


def explained(was, now, reads):
    """whether a test's shape went from `was` to `now` by new imports
    alone: its code without imports the same, every name an import bound
    before bound as it was, and each name an import binds only now a plain
    name (no `*`, nothing pytest reads by its name) that a test added after
    green reads in its own code (`late_reads` -> `reads`) and the proved
    test's code neither binds nor reads."""
    if was.get("code") != now.get("code"):
        return False
    before = was.get("imports") or {}
    if any((now.get("imports") or {}).get(n) != to
           for n, to in before.items()):
        return False
    used = set(now.get("used") or ())
    return all(n in reads and n not in used and not pytest_reads(n)
               for n in now.get("imports") or {} if n not in before)


def load(folder):
    """-> (skip, proof) a run saved in `folder`; ("", None) for none."""
    data = _kept_in(folder)
    return data.get("skip") or "", data.get("proof") or None


def rewritten(folder):
    """-> `Order.rewritten` as a run saved it in `folder`, {} for none."""
    return _kept_in(folder).get("rewritten") or {}


def _kept_in(folder):
    try:
        data = json.loads((Path(folder) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _shown_at(proof, f):
    """-> the sha256s the proved file `f` was seen red at: the one the proof
    holds and, on a declared suite, the one a later go showed red again."""
    again = (proof.get("again") or {}).get("tests") or {}
    return [proof["tests"][f]] + (
        [again[f]] if proof.get("seen") and f in again else [])


def carry_run(folder, run_id, start):
    """-> (proof, "") carried from an earlier run's record, or (None, why). a
    file that joined that proof on a later go and moved since is left out
    alone."""
    _, proof = load(folder)
    if not proof:
        return None, run_id + " holds no red proof to carry"
    if start is None or not start.hashed:
        return None, "the run has no start snapshot to check " + run_id \
            + "'s tests against"
    now = dict((start.from_place(rel), sha)
               for rel, sha in start.tests.items())
    moved = [f for f in sorted(proof["tests"])
             if now.get(f) not in _shown_at(proof, f)]
    joined = proof.get("joined") or {}
    if any(f not in joined for f in moved):
        return None, ("the tests " + run_id + " proved red are not as they"
                      " were: " + ", ".join(moved))
    return {"how": "carried", "from": "run " + run_id,
            "tests": dict((f, now[f]) for f in proof["tests"]
                          if f not in moved), **suitegates.seen_in(proof)}, ""


def carry_commit(start, rev, cmd):
    """-> (proof, "") for the tests the start commit added or changed since
    `rev`, and those changed but not committed when the run started, each
    seen failing in the place as it starts, or (None, why). a test file new
    since `rev` that cannot even be collected (an ImportError, exit 2) counts
    as red, with its kind kept in the proof."""
    if start is None or not start.start:
        return None, "the place has no start commit to carry tests from"
    if not cmd:
        return None, ("the flow has no red-test or red-first gate command to"
                      " run the carried tests with")
    if not _git(start.root, "rev-parse", "--verify", "--quiet",
                rev + "^{commit}"):
        return None, rev + " is not a commit or a run of this place"
    diff = _git(start.root, "diff", "--name-only", "-z", rev, start.start,
                "--")
    if diff is None:
        return None, "git could not tell what changed since " + rev
    rels = set(rel for rel in diff.split("\0") if rel)
    rels.update(rel for rel, data in start.loose.items() if data is not None)
    rels = sorted(rel for rel in rels if is_test(rel) and rel in start.tests
                  and not testedits.SNAPS.search(rel))
    if not rels:
        return None, ("no test file changed between " + rev + " and the place"
                      " as it starts")
    gate = RedFirstGate(command=cmd)
    carried, kinds, seen = {}, {}, {}
    for rel in rels:
        f = start.from_place(rel)
        said, kind = suitegates.carried(cmd, f, start, seen) \
            if suitegates.of(cmd) else gate.one(cmd, f, start.place)
        new = _git(start.root, "cat-file", "-e", rev + ":" + rel) is None
        # a test file that did not exist at `rev` failing to import is the
        # usual red of a feature not written yet: the name it imports is
        # what the product step adds
        if said == "error" and new:
            said = "red"
        if said != "red":
            return None, (f + " is not red in the place as it starts (" + said
                          + (", " + kind if kind else "") + ")")
        carried[f] = start.tests[rel]
        kinds[f] = kind or "assertion"
    return {"how": "carried", "from": rev[:12], "tests": carried,
            "kinds": kinds, **suitegates.seen_in({"seen": seen})}, ""
