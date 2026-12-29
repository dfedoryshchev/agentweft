import os
import re
import subprocess
from pathlib import Path, PurePosixPath

from agentweft.guardrails import suitegates, testread, worktree
from agentweft.guardrails.snapshot import changed

from .base import Gate, captured, fresh_python, not_found, register
from .command_gate import no_test_ran, tail

TEST = "TEST:"
PINS = "pins current behaviour: "


@register
class RedTestGate(Gate):
    """red before green, checked rather than asked for.

    fix-with-test says the test must fail before the patch. with a `command` the claim is not enough. the worker names the test on a
    `TEST:` line, as a file or as `file::name` (whatever the command takes to
    run one test), or in prose as "file - name", "file, name" or "name in
    file", which is run as `file::name` once the file defines that name, or
    several files or ids apart by spaces or commas, each of which has to be
    red run alone. a line that reads as none of these fails quoting it and
    naming the forms. the file has to be
    there in the run's place, and the command
    is run there with `{test}` replaced by the whole of it. red is the exit a
    failing test gives (`expect`, default 1, which is pytest's), not any
    non-zero one: a runner that collected nothing or was called wrong has not
    shown a test failing. `red: false` wants exit 0, and is how the patcher is
    held to the test it was given: with no `TEST:` line of its own it runs the
    one the newest earlier step of the run named. red never borrows one, since
    the step that says a test fails is the one that has to name it.

    red is shown on the code as the run found it. while every product file
    is as the start snapshot hashed it, the test runs in the place. once one
    is not (a step wrote code, then the test went back to be fixed), the
    files the place held uncommitted when the run started and the test
    changes are laid onto a temporary checkout of the start commit and it
    runs there, so code written since cannot turn it green; the pass names
    those uncommitted files (`start_said`).

    a test that is green there fails, but for one: on the go a review routed
    a case to, once the run holds a red proof, a test added since that proof
    is a pin (`pinned`), as the red-first gate lists it. the pass opens with
    PINS and never with red.

    without a command it is still only the marker, and the pass says so. an
    empty answer fails as one, not as a test that never failed.
    """

    name = "red-test"
    options = ("marker", "red", "command", "timeout", "expect")
    truths = ("red",)

    def run(self, text):
        marker = self.opts.get("marker", "FAILS:")
        want_red = truth(self.opts.get("red", True))
        if want_red is None:
            return self.broke("red: " + repr(self.opts.get("red"))
                             + " is not true or false")
        if not (text or "").strip():
            return self.fail("the step answered nothing")
        has = marker in text
        cmd = self.opts.get("command")
        if want_red and not has and not (
                suitegates.of(cmd) and suitegates.rewrites(
                    self.order, text, suitegates.place_of(self))):
            return self.fail("no " + marker + " line, so the test never failed")
        if not want_red and has:
            return self.fail(marker + " still there after the patch")
        said = "red" if want_red else "green"
        if suitegates.of(cmd):
            r = suitegates.red_test(self, cmd.suite, text, want_red)
            r.ids = list(r.named or ())
            return r
        if not cmd:
            r = self.ok(said + ", as claimed - nothing was run")
            r.ran = False
            return r
        r = self.ran(cmd, text, want_red, said)
        if "{test}" in list(cmd):
            r.reads = both_reads(text)
        return r

    def ran(self, cmd, text, want_red, said):
        place = Path(self.where) if self.where else Path.cwd()
        argv = list(cmd)
        if "{test}" in argv:
            named, name, why = read_test(text)
            if want_red and (named or why) and says_no_test(text):
                return self.fail("the " + TEST + " line says no test was"
                                 " written, so there is no test to run red")
            if not named and not why and not want_red:
                for answer in reversed(self.earlier):
                    named, name, why = read_test(answer or "")
                    if named or why:
                        break
            if why:
                return self.fail(why)
            if not named:
                return self.could_not(False, "no " + TEST + " line, so there"
                                      " is no test to run", "could not run a"
                                      " test: no " + TEST + " line names one")
            for one in named.split():
                if other_share(one, place):
                    return self.fail(one + " is outside " + str(place))
                there = False
                try:
                    path = (place / one.split("::")[0]).resolve()
                    there = path.is_file()
                except (OSError, ValueError):
                    # a name too long, or with a NUL in it
                    path = place.resolve()
                try:
                    path.relative_to(place.resolve())
                except ValueError:
                    return self.fail(one + " is outside " + str(place))
                if not there:
                    return self.fail(one.split("::")[0] + " is not in "
                                     + str(place)
                                     + ", so the test was never written")
            if name and not defines(path, name):
                return self.fail(name + " is not a test in "
                                 + named.split("::")[0])
            if want_red and len(named.split()) > 1:
                return self.each_red(argv, named.split(), place, said)
            given = named
            named = self.added_in(named, place) if want_red \
                else self.as_given(named)
            ids = named.split()
            argv = [w for a in argv for w in (ids if a == "{test}" else [a])]
            if named != given:
                r = self.checked(argv, place, want_red, said, ids)
                r.named = ids
                r.detail = r.detail + " (" + named + ": the tests the step" \
                    " added to " + given + ", which also holds tests the" \
                    " run started with)"
                return r
            return self.checked(argv, place, want_red, said, ids)
        return self.checked(argv, place, want_red, said)

    def each_red(self, cmd, items, place, said):
        """-> red only when each test the line named is red run alone
        through the flow's command: one run of them all is red when any one
        fails. a whole file that also holds tests the run started with is
        run as the tests the step added there, as one named alone is."""
        ids, narrowed, last, pins, reds = [], False, None, [], []
        for one in items:
            run = self.added_in(one, place)
            narrowed = narrowed or run != one
            argv = [w for a in cmd for w in (run.split() if a == "{test}"
                                             else [a])]
            r = self.checked(argv, place, True, said, run.split())
            ids.extend(run.split())
            if not r.ok:
                r.detail = one + ": " + r.detail
                r.ids = ids
                return r
            if r.tests:
                pins.append(r)
            else:
                last = r
                reds.extend(run.split())
        if last is None:
            last = pins.pop()
        last.detail = last.detail + ", each of the " + str(len(items)) \
            + " tests named run alone: " + " ".join(items)
        if pins:
            # said first: the readers of a red proof key on a detail that
            # opens with red, and a pin beside it is none
            last.detail = "; ".join([r.detail for r in pins] + [last.detail])
            last.tests = [t for r in pins for t in r.tests] + (
                last.tests or [{"test": i, "before": "red", "kind": "",
                                "after": "not run"} for i in reds])
        last.ids = ids
        if narrowed:
            last.named = ids
            last.detail = last.detail + " (" + " ".join(ids) + ": the tests" \
                " the step added to the files named, which also hold tests" \
                " the run started with)"
        return last

    def checked(self, argv, place, want_red, said, ids=()):
        r = self.on_start(argv, said, ids) \
            if want_red and self.product_moved() \
            else self.judged(argv, place, want_red, said, {}, ids=ids)
        r.ids = list(ids)
        return r

    def added_in(self, named, place):
        """-> the ids of the tests the run added to, or changed in, a whole
        file named red that also holds tests the run started with; `named`
        as it was when it is not such a file, or the start cannot be read."""
        s = self.start
        if "::" in named or " " in named or s is None or not s.hashed \
                or not s.root or other_share(named, place):
            return named
        try:
            rel = (place / named).resolve().relative_to(
                Path(s.root).resolve()).as_posix()
        except ValueError:
            return named
        if not s.ids_before(rel):
            return named
        try:
            ids = s.new_test_ids([(rel, (place / named).read_bytes())])
        except (OSError, ValueError):
            return named
        ids = [i for i in ids if "::" in i]
        return " ".join(ids) if ids else named

    def as_given(self, named):
        """-> the ids an earlier step's red test was held to, when `named`
        is the whole file they are in: green is shown on the tests handed
        on, not on the start tests beside them."""
        if "::" in named or " " in named:
            return named
        for answer in reversed(self.earlier):
            then = read_test(answer or "")[0]
            ids = then.split()
            if ids and all(i.split("::")[0] == named and "::" in i
                           for i in ids):
                return then
        return named

    def product_moved(self):
        """whether a product file is not as the start snapshot hashed it."""
        s = self.start
        if s is None or not s.hashed or not s.start:
            return False
        return bool(changed(s.product, s.product_now()))

    def on_start(self, argv, said, ids=()):
        """run the test on a checkout of the start commit holding the place
        as it started and the run's test changes, and no other change. a
        test file of `ids` that does not load there is read as the red-first
        gate reads it (`unloaded`)."""
        s = self.start
        try:
            with worktree.temporary(s.root, s.start) as tree:
                changes = s.test_changes()
                s.lay_out(tree, changes)
                there = s.place_in(tree)
                from agentweft.guardrails.starttests import split_path

                split = split_path(there)
                if split:
                    return self.broke("could not run the test on the start: "
                                      + split)
                # an editable install puts the person's own tree on sys.path,
                # and the checkout would import the changed code from there
                path = [str(there), str(there / "src")]
                if os.environ.get("PYTHONPATH"):
                    path.append(os.environ["PYTHONPATH"])
                r = self.judged(argv, there, True, said,
                                {"PYTHONPATH": os.pathsep.join(path)},
                                lambda output: self.unloaded(
                                    output, ids, there, changes), ids)
        except ValueError as e:
            return self.broke("could not set out the start to run it on: "
                              + str(e))
        r.detail = r.detail + " (" + start_said(s) + ")"
        return r

    def unloaded(self, output, ids, there, changes):
        """-> (what the test failed on, "") when the start commit at `there`
        could not load a test file of `ids` for a name the change adds, as
        the red-first gate's classifier reads the same output
        (`RedFirstGate.could_not_run`); ("", why, said so a step can act on
        it) when a file did not load for another cause, or is not a test
        file the run added or changed (`changes`); ("", "") when no file
        failed to load."""
        from .redfirst_gate import (ERROR_NAME, MISSES, E_LINE, RedFirstGate,
                                    fix_adds, kind_of, raised_in)

        kind = kind_of(output)
        if not kind:
            return "", ""
        s = self.start
        mine = set(PurePosixPath(s.from_place(rel)).as_posix()
                   for rel, _ in changes)
        files = sorted(set(PurePosixPath(i.split("::")[0].replace(
            "\\", "/")).as_posix() for i in ids))
        state, kind = RedFirstGate().could_not_run(
            output, lambda out: fix_adds(out, there, s.place), True, there)
        lines = [e.strip() for e in E_LINE.findall(output)]
        first = ([e for e in lines if ERROR_NAME.match(e)][:1] or lines[:1]
                 or [kind])[0]
        loaded = raised_in(output, there) or ", ".join(files) or "the test"
        if state == "red" and files and all(f in mine for f in files):
            return "by a missing name the change adds (" + kind + ")", ""
        why = loaded + " did not load on the start commit, so no test in it" \
            " ran: " + first
        if state == "red":
            return "", why + "; " + ", ".join(
                f for f in files if f not in mine) + " is not a test file" \
                " this run added or changed, so it shows nothing the run wrote"
        if kind in MISSES:
            return "", why + "; a missing name is red only when the start" \
                " tree lacks it and the code now has it, the name the change" \
                " adds"
        return "", why

    def unran(self, r, read, there, on_start):
        """-> `r`, a red pass, for tests none of which never ran for a
        fixture pytest could not find (`read` is [(id, the fixture or "")]).
        in the place, before the change is written, the pass says so: red
        only if the change adds it. on the start commit a fixture a product
        file adds is a missing name; any other, enforced, fails, and
        observed is `would`."""
        from .redfirst_gate import COULD_NOT, FIXTURE_HOME, fixture_added

        missing = [(i, f) for i, f in read if f]
        if not missing:
            return r
        if not on_start:
            r.detail = r.detail + " (its fixture " + ", ".join(
                "'" + f + "'" for _, f in missing) + " is not found: red only" \
                " if the change adds it)"
            return r
        missing = [(i, f) for i, f in missing
                   if not fixture_added(f, there, self.start)]
        if not missing:
            return r
        if testread.enforced():
            return self.fail("; ".join(testread.never_ran(i, f)
                                       for i, f in missing)
                             + ", so it showed nothing of the code. "
                             + FIXTURE_HOME)
        r.would = [testread.never_ran(i, f) + COULD_NOT for i, f in missing]
        return r

    def routed(self):
        """-> the wrong version the newest review names in the line the runner
        routes to the test writer (`wouldpass.read`), "" when it names none or
        asks for a redo, and in a run that holds no red proof yet."""
        from agentweft.runner import wouldpass
        from agentweft.runner.config import verdict

        if not getattr(self.order, "proof", None):
            return ""
        said = next((t for role, t in reversed(self.said_by)
                     if role == "reviewer" and wouldpass.read(t or "")), "")
        if not said or verdict(said, asked=True) == "redo":
            return ""
        return wouldpass.read(said)[0]

    def pinned(self, ids):
        """-> the pass for tests of a routed case that are green on the code
        as the run found it, None for any other: the reviewer's version may be
        wrong about a default the change leaves alone, and then every right
        version passes the case, the start too. each has to be a test the run
        added since its red was first shown, which the red-first gate lists as
        a pin (`labelled`)."""
        from agentweft.guardrails.redorder import norm

        from .redfirst_gate import labelled

        wrong = self.routed() if ids else ""
        if not wrong or self.start is None or not self.start.start:
            return None

        def key(i):
            path, _, name = i.partition("::")
            return norm(path), name.split("[", 1)[0]

        new = self.start.new_test_ids()
        record, cases = [], {}
        for i in ids:
            found = [n for n in new if key(n) == key(i) or "::" not in i
                     and key(n)[0] == key(i)[0]]
            if not found:
                return None
            record.extend({"test": n, "before": "green", "kind": "",
                           "after": "not run"} for n in found)
            if "[" in i:
                cases[found[0]] = i[i.index("["):]
        labelled(record, self.order.first_ids() or (), self.said_by)
        if any(t.get("counts") != "pin" for t in record):
            return None
        for t in record:
            t["test"] += cases.get(t["test"], "")
        r = self.ok(PINS + ", ".join(t["test"] for t in record) + ", green on"
                    " the code as the run found it, not run against the version"
                    " the reviewer named: " + wrong)
        r.tests = record
        return r

    def judged(self, argv, place, want_red, said, extra, unloaded=None,
               ids=()):
        try:
            with fresh_python(dict(os.environ, **extra), where=place) as env:
                r = captured(argv, subprocess.run, cwd=str(place), env=env,
                             timeout=int(self.opts.get("timeout", 120)))
        except FileNotFoundError as e:
            out = self.broke(not_found(argv[0], e))
            out.needs = argv[0]
            return out
        except subprocess.TimeoutExpired:
            return self.could_not(False, "timed out",
                                  "could not finish: timed out after "
                                  + str(int(self.opts.get("timeout", 120)))
                                  + "s")
        if self.kept is not None:
            self.kept.keep(self.name, "start" if unloaded else "place",
                           r.stdout + "\n" + r.stderr)
        code = r.returncode
        want = int(self.opts.get("expect", 1)) if want_red else 0
        if code == want:
            out = self.ok(said + ", exit " + str(code))
            if want_red:
                return self.unran(out, [(i, testread.fixture_missing(
                    testread.read_exit(code, r.stdout, i, want, r.stderr)))
                    for i in ids], place, unloaded is not None)
            # a red test that skips is the red-first gate's to observe. the
            # tally is on stdout, and only the end is read for it
            why = no_test_ran(argv, r.stderr + "\n" + r.stdout, skips=False)
            return self.observed("exit 0, but " + why) if why else out
        if want_red and code == 0:
            why = no_test_ran(argv, r.stderr + "\n" + r.stdout)
            if why:
                return self.fail("exit 0, but " + why)
            return self.pinned(ids) or self.fail(
                "the test passed before the patch")
        label, why = unloaded(r.stdout + "\n" + r.stderr) if unloaded \
            else ("", "")
        if label:
            return self.ok(said + " " + label + ", exit " + str(code))
        return self.fail("exit " + str(code) + ", wanted " + str(want) + ": "
                         + (why or tail(r.stderr or r.stdout)))


NAMED_MOST = 3


def start_said(s):
    """-> what a red shown off the place ran on, as the pass says it: the
    start commit, with the files the place held uncommitted when the run
    started (the snapshot's `loose`) laid over it when there were any."""
    loose = sorted(s.loose)
    if not loose:
        return "on the start commit, without the product code written since"
    more = len(loose) - NAMED_MOST
    return ("on the start commit with the " + str(len(loose)) + " file"
            + ("" if len(loose) == 1 else "s") + " the place held uncommitted"
            " when the run started laid over it: "
            + ", ".join(loose[:NAMED_MOST])
            + (" and " + str(more) + " more" if more > 0 else "")
            + "; without the product code written since" + s.stood_in_said())


def other_share(path, place):
    """whether `path` names a share `place`, as it is written or as it
    resolves (a mapped drive), is not on. judged before the path is resolved,
    since windows asks the host it names as soon as it is
    (`shellwrite.share_of`)."""
    from agentweft.guardrails.shellwrite import share_of

    share = share_of(path)
    return bool(share) and share not in (
        share_of(str(place)), share_of(str(Path(place).resolve())))


def truth(value):
    """True, False, or None for a value that is neither.

    `bool("false")` is True, and a flow written as json or with the yaml
    quoted hands the gate a string.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        said = value.strip().lower()
        if said in ("true", "yes", "on", "1"):
            return True
        if said in ("false", "no", "off", "0"):
            return False
    return None


NAME = r"[A-Za-z_]\w*"
FILE = r"[^\s,]+\.\w+"
DASHES = "-" + "".join(chr(c) for c in range(0x2010, 0x2016)) + chr(0x2212)
FILE_THEN_NAME = re.compile(
    r"^(?P<file>" + FILE + r")(?:\s+[" + re.escape(DASHES) + r"]\s+|\s*,\s*"
    r"|\s*::\s*)(?P<name>" + NAME + r")$")
NAME_IN_FILE = re.compile(
    r"^(?P<name>" + NAME + r")\s+in\s+(?P<file>" + FILE + r")$")
ID = re.compile(r"^" + FILE + r"(?:::" + NAME + r")+$")
ONE = re.compile(r"^" + FILE + r"(?:::[^\s,]+)?$")
FORMS = ("write the " + TEST + " line as file or file::name, or name several"
         " of those, one per test, apart by spaces or commas")


def read_test(text):
    """-> (named, name, why) for the first `TEST:` line.

    `named` is what `{test}` becomes: the line as written when it is one
    token (a file or a node id), or `file::name` when the file and the name
    were written apart ("file - name", "file, name", "file :: name", "name
    in file"), or several files or node ids apart by spaces or commas,
    joined by one space. `name` is set only for a name written apart, for
    the caller to look for in the file. a line that reads as none of these
    is `why`, never a guessed id.
    """
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith(TEST):
            continue
        said = line[len(TEST):].strip()
        bare = said.replace("`", "").strip().rstrip(".")
        if not bare:
            return "", "", ""
        if any(w.startswith("-") and w != "-"
               for w in re.split(r"[\s,]+", bare)):
            return "", "", ("cannot read " + repr(said) + " as a test: a word"
                            " of it starts with - and would reach the command"
                            " as an option. " + FORMS)
        if not any(c.isspace() for c in bare):
            parts = bare.split(",")
            # a parameter id may hold a comma: split only when every part
            # is a file or a node id of its own
            if len(parts) > 1 and all(ONE.match(p) for p in parts):
                return " ".join(parts), "", ""
            return said.strip("`"), "", ""
        if all(ID.match(w) for w in bare.split()):
            return " ".join(bare.split()), "", ""
        m = FILE_THEN_NAME.match(bare) or NAME_IN_FILE.match(bare)
        if m:
            return m["file"] + "::" + m["name"], m["name"], ""
        several = [w for w in re.split(r"[\s,]+", bare) if w]
        if len(several) > 1 and all(ONE.match(w) for w in several):
            return " ".join(several), "", ""
        return "", "", ("cannot read " + repr(said) + " as a test: " + FORMS)
    return "", "", ""


def named_test(text):
    return read_test(text)[0]


def says_no_test(text):
    """whether the step's `TEST:` line says it wrote none, read as the
    runner reads the claim (`ruling.unnamed`), so a gate and the route that
    takes the claim before it never read one line two ways."""
    from agentweft.runner import ruling

    return ruling.unnamed(text, TEST.rstrip(":"), missing=False)


def both_reads(text):
    """-> what the gate read off `text` and what `testline.read` does, None
    when they agree. a reader that raises is kept as `not read`: observing
    never ends a step."""
    from agentweft.runner import testline

    named, _, why = read_test(text)
    try:
        return testline.differs(testline.read(text), named, why,
                                says_no_test(text))
    except Exception:
        return {"now": named.split(), "one": "not read"}


def as_ids(text, ids):
    """-> text with its first `TEST:` line naming `ids`, and a line under it
    saying what the step had named, so every step after it is handed the
    tests it added and not the start tests in the same file."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if line.strip().startswith(TEST):
            was = line.strip()[len(TEST):].strip()
            lines[i:i + 1] = [TEST + " " + " ".join(ids),
                              "(named " + was + ", which also holds tests"
                              " the run started with: held to the tests it"
                              " added there)"]
            return "\n".join(lines)
    return text


def defines(path, name):
    try:
        source = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return re.search(r"^\s*(?:async\s+)?(?:def|class)\s+" + re.escape(name)
                     + r"\b", source, re.M) is not None
