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
out; a file that does not parse by its bytes). a moved test drops the
proof; a conftest whose code moved is observed first (CONFTESTS): the proof
stands, and the line on the order says it would be dropped.

the proof is kept as runs/<id>/red-proof.json beside the start snapshot, so
a run picked up later has both.
"""
import ast
import json
import os
import posixpath
from pathlib import Path, PurePosixPath

from agentweft.guardrails import testedits, testread, worktree
from agentweft.guardrails import writes as bounds
from agentweft.guardrails.snapshot import _git, _sha, is_test

from .gates.redfirst_gate import RedFirstGate
from .gates.redtest_gate import named_test

FILE = "red-proof.json"
TEST_GATES = ("red-test", "red-first")
OBSERVE, ENFORCE = testread.OBSERVE, testread.ENFORCE
# a conftest is tooling any step may touch: until a run reads its drops true,
# one whose code moved keeps the proof and is said
CONFTESTS = OBSERVE


CODE, BYTES = "code:", "bytes:"


def code_sha(data):
    """-> a hash of the python code in `data` (bytes) with comments and
    formatting out, marked CODE, of the bytes when it does not parse,
    marked BYTES, None for no file."""
    if data is None:
        return None
    try:
        tree = ast.parse(data.decode("utf-8"))
    except (SyntaxError, ValueError, UnicodeDecodeError):
        return BYTES + _sha(data)
    return CODE + _sha(ast.dump(tree).encode("utf-8"))


def ordered(fm):
    """whether any step of the flow says it writes tests or product code."""
    return any(s.get("writes") in ("tests", "product") for s in fm.steps)


def test_command(fm):
    """-> the first command of a red-test or red-first gate in the flow that
    runs one test, or None."""
    for s in fm.steps:
        for g in s.get("gates") or []:
            cmd = g.get("command")
            if g.get("gate") in TEST_GATES and isinstance(cmd, (list, tuple)) \
                    and "{test}" in cmd:
                return list(cmd)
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
    """what the run holds: the start snapshot, a red proof or a skip."""

    def __init__(self, start, skip="", proof=None, cmd=None,
                 additions=False, own=()):
        self.start = start
        self.own = set(own)
        self.skip = skip
        self.proof = proof
        self.cmd = cmd
        self.additions = additions
        self.lost = ""
        self.would_drop = []
        self.watching = {}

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
        if not self.proof and step in self.own:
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

    def after(self, step, writes, ruled=None):
        """why a step fails for what it changed against its `writes:`, or
        "". `ruled` says whether a ruling quotes every spec line that moved
        since the run started, asked only of a product step."""
        if not self.holds(writes):
            return ""
        if step not in self.watching:
            return bounds.unseen(step, writes)
        spec_ok = writes == "product" and (
            self.additions or (ruled is not None and ruled()))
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
        time there is one. -> whether one was recorded now."""
        if self.proof or self.skip or self.start is None \
                or not self.start.hashed:
            return False
        moved = dict((norm(self.start.from_place(rel)),
                      (self.start.from_place(rel), _sha(now)))
                     for rel, now in self.start.test_changes())
        for r in results:
            if not r.ok:
                continue
            files, named = [], ""
            if r.gate == "red-test" and r.detail.startswith("red, exit"):
                named = named_test(output or "")
                files = [n.split("::")[0] for n in named.split()]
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
                if found and not self.red_at_start(named.split()):
                    found = []
            if found:
                # a supplied red was there at the start, so every test the
                # run writes comes after it, even one this step wrote
                ids = [] if source == "supplied" else (
                    self.start.new_test_ids() if self.start.start else None)
                proved = named.split() if named else [
                    t["test"] for t in r.tests if t["before"] == "red"]
                self.proof = {"how": "gate", "step": step, "gate": r.gate,
                              "source": source, "tests": dict(found),
                              "ids": ids,
                              "nodes": self.nodes(dict(found), proved),
                              "conftests": self.conftests(dict(found))}
                self.lost = ""
                return True
        return False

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
        commit, or no command to run it with is no."""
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
        output = r.stdout + "\n" + r.stderr
        tests = list(test) if isinstance(test, (list, tuple)) else [test]
        cases = [testread.read_exit(r.returncode, output, t) for t in tests]
        return any(testread.failed_in_call(r.returncode, output, t)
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
            return dict(self.proof.get("tests") or {}), \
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
                source = (self.start.place / f).read_bytes().decode("utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            codes = dict((t, testedits.code_of(source, f, t)) for t in tests)
            if all(codes.values()):
                out[f] = dict((t, _sha(c.encode("utf-8")))
                              for t, c in sorted(codes.items()))
        return out

    def held_by_tests(self, f):
        """whether proved test file `f` still holds every proved test of it
        as it was proved, read by the proof's `nodes`. False when the proof
        named none in `f`, the file cannot be read or a test is gone."""
        held = (self.proof.get("nodes") or {}).get(f)
        if not isinstance(held, dict) or not held:
            return False
        try:
            source = (self.start.place / f).read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return False
        for test, sha in held.items():
            code = testedits.code_of(source, f, test)
            if not code or _sha(code.encode("utf-8")) != sha:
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
        their code holds."""
        if isinstance(was, str) and not was.startswith((CODE, BYTES)):
            return self._sha_now(c) != was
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
        its file it reads, any other proved file by its whole content, and
        each conftest.py over a proved file by its code as the proof found
        it (as the run started, for a proof that did not keep them), whose
        move is `would_drop` while CONFTESTS observes. -> the why, "" when
        it holds."""
        if not self.proof or self.start is None:
            return ""
        moved = []
        tests = self.proof.get("tests") or {}
        for f, sha in sorted(tests.items()):
            if self._sha_now(f) != sha and not self.held_by_tests(f):
                moved.append(f)
        kept = self.proof.get("conftests")
        kept = kept if isinstance(kept, dict) else {}
        self.would_drop = []
        for c in over(tests):
            if self._kept_moved(c, kept[c]) if c in kept \
                    else self._moved_since_start(c):
                (moved if CONFTESTS == ENFORCE else self.would_drop).append(c)
        if moved:
            self.lost = ("the tests its red proof was shown on are not as"
                         " they were: " + ", ".join(moved))
            self.proof = None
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
        files = ", ".join(sorted(self.proof.get("tests") or {}))
        if self.proof.get("how") == "carried":
            return "tests carried from " + self.proof["from"] + " (" + files \
                + ")"
        source = self.proof.get("source")
        line = ("red before any product code: " + self.proof["gate"] + " on "
                + self.proof["step"] + " (" + files
                + (", " + source if source else "") + ")")
        if self.would_drop:
            line = line + "; would drop it, observed only: " + ", ".join(
                c + " is not as the proof found it" for c in self.would_drop)
        return line

    def save(self, folder):
        Path(folder).mkdir(parents=True, exist_ok=True)
        (Path(folder) / FILE).write_text(
            json.dumps({"skip": self.skip, "proof": self.proof}, indent=1,
                       sort_keys=True), encoding="utf-8")


def load(folder):
    """-> (skip, proof) a run saved in `folder`; ("", None) for none."""
    try:
        data = json.loads((Path(folder) / FILE).read_text(encoding="utf-8"))
        return data.get("skip") or "", data.get("proof") or None
    except (OSError, ValueError, AttributeError):
        return "", None


def carry_run(folder, run_id, start):
    """-> (proof, "") carried from an earlier run's record, or (None, why)."""
    _, proof = load(folder)
    if not proof:
        return None, run_id + " holds no red proof to carry"
    if start is None or not start.hashed:
        return None, "the run has no start snapshot to check " + run_id \
            + "'s tests against"
    now = dict((start.from_place(rel), sha)
               for rel, sha in start.tests.items())
    moved = [f for f, sha in sorted(proof["tests"].items())
             if now.get(f) != sha]
    if moved:
        return None, ("the tests " + run_id + " proved red are not as they"
                      " were: " + ", ".join(moved))
    return {"how": "carried", "from": "run " + run_id,
            "tests": dict(proof["tests"])}, ""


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
    rels = sorted(rel for rel in rels if is_test(rel) and rel in start.tests)
    if not rels:
        return None, ("no test file changed between " + rev + " and the place"
                      " as it starts")
    gate = RedFirstGate(command=cmd)
    carried, kinds = {}, {}
    for rel in rels:
        f = start.from_place(rel)
        said, kind = gate.one(cmd, f, start.place)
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
            "kinds": kinds}, ""
