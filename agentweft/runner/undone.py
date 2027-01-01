"""requested work a run leaves undone, so a run that got through every gate
does not end `done` on part of what it was asked.

two things say it. a step's own line, `LEFT UNDONE: "<the request's words>"
- <why>`, read from the newest answer of every step: the step says it will
not do that part, whether or not its quote is found in the request (the quote
found or not is said beside it). and, with no step having to say anything, a
red test the run wrote and then lost: every test a step that writes tests
added (`snapshot.new_test_ids`) is kept with its file's bytes as that step
left it (`written`), on disk a file that may hold a secret by its sha256 alone
(`on_disk`); at the end each one the tree no longer holds is run once,
its file as written laid over a checkout of the start commit holding the
place as the run leaves it (`lost`), or said as not run when a later leg has
the hash alone. one that passes there tested something
the run delivered (a duplicate merged into another test, a rename); one that
does not, or cannot be run, is work the run dropped. a test a WRONG TEST
line or a ruling on record names is not dropped: it went by a route. on a
run that stopped, one whose function a test module of the tree holds word
for word, as a test pytest collects, under another name or file is not
dropped either, and is not run: it was renamed or moved, which a stopped
run, its code unfinished, could not tell by running it. a run that got
through runs it.

a step's own line makes the outcome `done in part` (`stops.PART`), the left
items listed first on the head, and the exit `stops.EXIT_PART`, unless a
later step held to the product code changed the place after that step, on a
run whose gates all passed: then the outcome stays, and the part is observed
only (`taken_on`), saying who left it and what the run holds of the product
code after it (`since`), a step named only when its own pass changed that
code: nothing here reads whether the part was done. a run carried on after
a stop reads the parts of the legs before it the same way; what the operator
changed while it waited is said on the part's line and changes no outcome.
a lost test is observed only: it is listed on the head as what would end the
run `done in part`, and the outcome and the exit stay as they are, because a
test an earlier go wrote that the gates refused (one that could not be
collected) and a later go replaced under another name or file is lost too on
a run that delivered all it was asked. it is read on a run that stopped too,
and listed there as what would have ended it so had it got through.

the run's red proof is read too, when a step that writes product passes and
at the end (`unproved`): a proved test gone, rewritten, or run with other
code it reads is said in words of its own, observed only. a worker that
swaps the test it was given for one of its own passes every gate, and the
steps between may put the test back, so the head says what the end holds.
"""
import ast
import base64
import copy
import hashlib
import json
import re
from pathlib import Path

from agentweft.guardrails import redorder, snapshot, suitegates, worktree
from agentweft.guardrails.gates.redfirst_gate import RedFirstGate

from . import ruling, wrongtest

GATE = "red-proof"
SHOWS_NOTHING = "nothing now shows the change is tested as it was proved"
# a test gone from what pytest runs, not from its file
NOT_RUN = "no longer runs, though its code is in its file,"
HOW = {
    redorder.FILE_GONE: ("is gone with its file", SHOWS_NOTHING),
    redorder.GONE: ("is gone", SHOWS_NOTHING),
    redorder.CHANGED: ("has other code of its own", SHOWS_NOTHING),
    redorder.PUT_IN: ("took lines that are no whole new test", "whether the"
                      " proved one still asks what it asked is not known"),
    redorder.UNNAMED: ("took lines since", "its red was read by an exit, which"
                       " does not say which test failed"),
    redorder.SHOWN: (
        "has other code of its own", "the red-first gate showed that code red"
        " on an assertion without the change and green with it, and the proof"
        " is of the test as it ran before"),
    redorder.BESIDE: (
        "has its own code as it was, but code in its file that it runs with"
        " changed", "the proof is of the test as it ran before"),
    redorder.LOADED: (
        "has its own code as it was, but code that may reach it changed in its"
        " file", "whether it runs as it was proved is not known"),
    redorder.MOVED: (
        "is not as it was proved, in its own code or in code it runs with",
        "the proof is of the test as it ran before"),
    redorder.UNREAD: (
        "holds other content", "its tests are not read one by one, so whether"
        " the proved one changed is not known"),
}
LOST_BY = " - a test "
NO_TEXT = "its file's text was not kept: it may hold a secret"
KEY = "LEFT UNDONE:"
LINE = re.compile(r"^\W*LEFT UNDONE:\s*(.*)$", re.M)
QUOTE = re.compile(r'^"([^"]+)"\s*(?:[-,;:]\s*)?(.*)$')
NOTHING = ("none", "nothing", "-", "n/a")


def written(run, step):
    """keep each test `step` added that the run has not kept yet, with its
    file's bytes as the step left it, when the step writes tests. -> whether
    one was kept. nothing for a run with no start to compare with."""
    start = getattr(run, "start", None)
    writes = getattr(run, "writes_for", None)
    if start is None or not getattr(start, "hashed", False) \
            or not callable(writes) or writes(step) != "tests":
        return False
    held = run.__dict__.setdefault("written_red", {})
    changes = start.test_changes()
    files = dict((start.from_place(rel), now) for rel, now in changes)
    added = False
    order = getattr(run, "order", None)
    # with no code yet, a suite's file written again is the one shown red
    again = order is not None and suitegates.of(order.cmd) \
        and not order.past_red()
    if order is not None:
        order.wrote = held
    for i in start.new_test_ids(changes):
        path = i.partition("::")[0]
        if (i not in held or again) and path in files:
            held[i] = {"file": path, "step": step,
                       "bytes": base64.b64encode(files[path]).decode("ascii")}
            added = True
    return added


def on_disk(place, kept):
    """-> an entry of `written` as the run's folder keeps it: with its file's
    sha256 and not its bytes when the file may hold a secret."""
    try:
        data = base64.b64decode(kept["bytes"])
    except (KeyError, ValueError):
        return dict(kept)
    if not snapshot.may_hold_secret(place, kept["file"], data):
        return dict(kept)
    out = dict((k, v) for k, v in kept.items() if k != "bytes")
    return dict(out, sha256=hashlib.sha256(data).hexdigest())


def from_disk(place, kept):
    """-> an entry `on_disk` wrote, with the bytes it left out while the
    file in the place still holds them."""
    if "bytes" in kept:
        return dict(kept)
    try:
        data = (Path(place) / kept["file"]).read_bytes()
    except OSError:
        return dict(kept)
    if hashlib.sha256(data).hexdigest() != kept["sha256"]:
        return dict(kept)
    out = dict((k, v) for k, v in kept.items() if k != "sha256")
    return dict(out, bytes=base64.b64encode(data).decode("ascii"))


def in_form(kept):
    """whether `kept` is an entry as `on_disk` writes one."""
    return isinstance(kept, dict) and all(
        isinstance(kept.get(k), str) for k in ("file", "step")) and any(
            isinstance(kept.get(k), str) for k in ("bytes", "sha256"))


def typed(produced, request):
    """-> [(what, step, why, found)] for each LEFT UNDONE line of the newest
    answer of every step: `found` is whether its quote is in the request. a
    line that echoes the taught template, its quote a placeholder
    (`front.templated`) and its why empty or a placeholder too, says nothing
    was left; a placeholder quote with a why in words is listed."""
    from . import front

    taught = front.taught()
    out = []
    for step, said in (produced or {}).items():
        for m in LINE.finditer(said or ""):
            rest = m.group(1).strip()
            if not rest or rest.lower().rstrip(".") in NOTHING:
                continue
            q = QUOTE.match(rest)
            if q and front.templated(q.group(1), taught) and (
                    not q.group(2).strip()
                    or front.templated(q.group(2), taught)):
                continue
            what, why = (q.group(1), q.group(2).strip()) if q else (rest, "")
            found = bool(q) and _flat(what) in _flat(request)
            out.append((what, step, why, found))
    return out


def lost(run, fm, timeout=120, stopped=False):
    """-> [(test id, the step that wrote it, what it did now)] for each test
    a step that writes tests added, that the tree no longer holds, that no
    WRONG TEST line or ruling names, and that does not pass on the code as
    the run leaves it. a rename or a move (`moved`) is read only on a run
    that `stopped`: on one that got through, running the test answers."""
    start = getattr(run, "start", None)
    held = getattr(run, "written_red", None) or {}
    if not held or start is None or not start.hashed:
        return []
    gone = [i for i in held if not there_now(start, i)
            and not routed(run, i)
            and not (stopped and moved(start, i, held[i]))]
    if not gone:
        return []
    cmd = redorder.test_command(fm)
    if not cmd or not start.start or suitegates.of(cmd):
        why = "not run: " + ("the flow names no command that runs one test"
                             if not cmd else suitegates.NO_REPLAY
                             if suitegates.of(cmd)
                             else "no start commit to set the end out on")
        return [(i, held[i]["step"], why) for i in gone]
    out = [(i, held[i]["step"], "not run: " + NO_TEXT) for i in gone
           if "bytes" not in held[i]]
    gone = [i for i in gone if "bytes" in held[i]]
    if not gone:
        return out
    runner = RedFirstGate(command=cmd, timeout=timeout)
    run.lost_ran = True
    try:
        with worktree.temporary(start.root, start.start) as tree:
            start.lay_out(tree, as_left(start))
            there = start.place_in(tree)
            for i in gone:
                f = there / held[i]["file"]
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(base64.b64decode(held[i]["bytes"]))
                did, kind = runner.one(cmd, i, there)
                if did != "green":
                    out.append((i, held[i]["step"],
                                did + (" (" + kind + ")" if kind else "")))
    except ValueError as e:
        said = dict((i, did) for i, _, did in out)
        return [(i, w["step"], said.get(i, "not run: " + str(e)))
                for i, w in held.items() if i in said or i in gone]
    return out


def there_now(start, test):
    """whether the place still holds `test`, an id or a file run whole."""
    path, _, name = test.partition("::")
    f = start.place / path
    if not f.is_file():
        return False
    if not name:
        return True
    data = f.read_bytes()
    return test in (snapshot.test_ids(data, path) or {}) \
        or test in snapshot.inherited(data, path)[0]


def bodies(data, name=None):
    """-> the ast dump of each test function in python source `data`, or of
    the one called `name`, without its name: what it asks for, runs and is
    marked with. [] when it does not parse."""
    try:
        tree = ast.parse(data)
    except (SyntaxError, ValueError):
        return []
    out = []
    members = [m for c in ast.walk(tree) if isinstance(c, ast.ClassDef)
               for m in c.body]
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and \
                node.name.startswith("test") and name in (None, node.name):
            out.append(asks(node, node in members))
    return out


def asks(node, member):
    """-> the ast dump of the test function `node` without its name, and for
    a `member` of a class without the `self` it is handed: a test moved word
    for word into a class, or out of one, asks for the same."""
    args = node.args
    if member and args.args and not args.posonlyargs and not any(
            getattr(d, "id", "") == "staticmethod"
            for d in node.decorator_list):
        args = copy.copy(args)
        args.args = args.args[1:]
    return ast.dump(ast.Module(body=[args] + node.body + node.decorator_list,
                               type_ignores=[]))


def skips(node):
    """whether a module's or a class's own marks skip it: a `pytestmark`
    or a decorator that names a skip."""
    marks = list(getattr(node, "decorator_list", []))
    marks += [st.value for st in getattr(node, "body", [])
              if isinstance(st, ast.Assign) and any(
                  getattr(t, "id", "") == "pytestmark" for t in st.targets)]
    return any("skip" in ast.dump(m) for m in marks)


def collected(data, rel):
    """-> the ast dumps, as `bodies` gives them, of the tests pytest
    collects in the file at `rel` holding `data`: a test module's top-level
    tests and its collected classes' (`snapshot.collected`), none in a
    module or class its own marks skip, none in a file that is no test
    module (a helper, a conftest)."""
    if not snapshot.TEST_MODULE.search(rel.rsplit("/", 1)[-1]):
        return []
    try:
        tree = ast.parse(data)
    except (SyntaxError, ValueError):
        return []
    if skips(tree):
        return []
    out = []

    def walk(body, member):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                    and node.name.startswith("test"):
                out.append(asks(node, member))
            elif isinstance(node, ast.ClassDef) and snapshot.collected(node) \
                    and not skips(node):
                walk(node.body, True)

    walk(tree.body, False)
    return out


def moved(start, test, kept):
    """whether the function of `test`, as its step wrote it (`kept`), is a
    test pytest collects in a test module of the tree now, under another
    name or file, word for word: a rename or a move, not a loss."""
    name = test.partition("::")[2].split("::")[-1].split("[")[0]
    if not name or "bytes" not in kept:
        return False
    was = bodies(base64.b64decode(kept["bytes"]), name)
    if len(was) != 1:
        return False
    return any(was[0] in collected(data, start.from_place(rel))
               for rel, data in start.test_changes())


def as_left(start):
    """-> [(path from the top of the repo, bytes)] of every test and product
    file the run changed, as it is now."""
    out = list(start.test_changes())
    for name in start.product_changed():
        f = start.place / name
        if f.is_file():
            out.append(((start.place / name).relative_to(start.root)
                        .as_posix(), f.read_bytes()))
    return out


def routed(run, test):
    """whether a WRONG TEST line of any answer of the run, or a ruling on
    record, names `test`: it was replaced by a route, not dropped."""
    for said in (getattr(run, "produced", None) or {}).values():
        if any(wrongtest.same_test(name, test)
               for name, _, _ in wrongtest.claims(
                   said or "", getattr(run, "workdir", None))):
            return True
    name = test.partition("::")[2].split("[")[0]
    decided = run.decided() if hasattr(run, "decided") else []
    for d in decided:
        why = d.why if isinstance(d.why, str) else "\n".join(d.why or ())
        said = (d.decided or "") + "\n" + why
        if test in said or (name and re.search(
                r"\b" + re.escape(name) + r"\b", said)):
            return True
    return False


def after_it(step, passes, start):
    """-> the step that changed the product code after the last pass of
    `step`, when `step` writes something other than product code: a step
    the flow holds to writing `product` whose pass changed the place, on a
    run whose product files differ from its start. None otherwise."""
    if not passes:
        return None
    last = max((n for n, p in enumerate(passes) if p.get("step") == step),
               default=None)
    if last is None or passes[last].get("writes") in ("", None, "product"):
        return None
    if start is not None and getattr(start, "hashed", False) \
            and not start.product_changed():
        return None
    for p in passes[last + 1:]:
        if p.get("writes") == "product" and \
                (p.get("facts") or {}).get("changed") is True:
            return p["step"]
    return None


CODE_AFTER = "the product code changed after it"
NO_CODE_AFTER = "no product code changed after it"
CODE_UNKNOWN = "whether the product code changed after it is not known"
WAITED = " changed while the run waited"
FILES_SAID = 3


def code_of(start, product):
    """-> one hash of the product code in `product`, {path: sha256}, that is
    not as the run found it; a doc is none, but one that ships in a python
    package."""
    from agentweft.guardrails import retroedits

    moved = {}
    for rel in snapshot.changed(start.product, product):
        name = start.from_place(rel)
        if not retroedits.is_doc(name) or retroedits.packaged(start.place,
                                                              name):
            moved[name] = product.get(rel, "gone")
    return hashlib.sha256(json.dumps(moved, sort_keys=True).encode(
        "utf-8")).hexdigest()


def followed(run, step, said):
    """note, as a pass of `step` answers `said`, the product code as it is
    when the answer leaves a part undone, and `step` on each part another
    step left before when this pass is the first that changed that code
    itself since (`run.look` saw it before the pass). kept on `run.left_at`,
    {the step that left a part: {"code", "by"}}. what the operator changed
    after an answer of `step` this one takes the place of is let go
    (`run.waited`). -> whether either changed; no code is read on a run with
    no part left."""
    let_go = (getattr(run, "waited", None) or {}).pop(step, None) is not None
    held = getattr(run, "left_at", None) or {}
    leaves = bool(LINE.search(said or "")) and bool(typed({step: said}, ""))
    start = getattr(run, "start", None)
    looked = getattr(run, "looked", None)
    if not (held or leaves) or start is None or not start.hashed \
            or looked is None:
        return let_go
    was, now = code_of(start, looked[2]), code_of(start, start.product_now())
    kept = dict((s, dict(at, by=at["by"] or (step if was != now else "")))
                for s, at in held.items() if s != step)
    if leaves:
        kept[step] = {"code": now, "by": ""}
    run.left_at = kept
    return let_go or kept != held


def waited(run, names):
    """note, as a leg picks up a run that stopped, the files the operator
    changed while it waited (`names`, `manifest.files_moved`) on each step of
    a leg before whose answer left a part undone. kept on `run.waited`, {the
    step: [the files, of every wait since its answer]}. -> whether one was
    noted."""
    steps = [s for s, said in (getattr(run, "said_before", None) or {}).items()
             if names and typed({s: said}, "")]
    if not steps:
        return False
    held = dict(getattr(run, "waited", None) or {})
    for s in steps:
        held[s] = list(dict.fromkeys(held.get(s, []) + list(names)))
    run.waited = held
    return True


def by_hand(run, step):
    """-> the files the operator changed while the run waited, after `step`
    left a part undone (`waited`), in words, "" for none."""
    files = (getattr(run, "waited", None) or {}).get(step)
    if not files:
        return ""
    more = len(files) - FILES_SAID
    return ", ".join(files[:FILES_SAID]) + (
        " and " + str(more) + " more" if more > 0 else "") + WAITED


def since(run, step):
    """-> what the run holds of the product code after the newest answer of
    `step`, in words: the first step whose own pass changed it, that it
    changed (the operator's hand while the run waited is no step's),
    that it did not, or that it is not known."""
    at = (getattr(run, "left_at", None) or {}).get(step)
    start = getattr(run, "start", None)
    if at and at["by"]:
        return at["by"] + " changed the product code after it"
    if not at or start is None or not start.hashed:
        return CODE_UNKNOWN
    return NO_CODE_AFTER if at["code"] == code_of(
        start, start.product_now()) else CODE_AFTER


def left(run, passes=None):
    """-> [(head line, its label, whether the line is of a leg before)] for
    each LEFT UNDONE line (`typed`) of the run, a step's answer in this leg
    in place of its answer in a leg before (`run.said_before`). the label is
    `front.TAKEN_ON` when a later step held to the product code ran after it
    and changed the place (`after_it`), in whichever leg, None for work left
    undone. a line with a label says only what changed (`since`) and holds
    the part, not the why, which may say of the later step what it did not
    do; the why is the part when the quote is only a placeholder. the line of
    a leg before says what the operator changed while the run waited
    (`by_hand`), which never labels it."""
    from . import front

    out = []
    start = getattr(run, "start", None)
    here = getattr(run, "produced", None) or {}
    said = dict(getattr(run, "said_before", None) or {}, **here)
    for what, step, why, found in typed(said, getattr(run, "task_text", "")
                                        or ""):
        before = step not in here
        label = front.TAKEN_ON if after_it(step, passes, start) else None
        if label and why and front.templated(what, front.taught()):
            what = why
        line = '"' + what + '" - ' + step + " left it undone"
        if label:
            line += "; " + since(run, step)
        else:
            line += (": " + why if why else "") + (
                "" if found else " (its quote is not in the request)")
        if before and by_hand(run, step):
            line += "; " + by_hand(run, step)
        elif before and not label and since(run, step) == CODE_AFTER:
            line += "; " + CODE_AFTER
        out.append((line, label, before))
    return out


def items(run, fm, passes=None):
    """-> the head's lines for the work a step said it left undone, [] for
    none, of this leg and the legs before it; a part a later step ran after
    (`taken_on`) is not one."""
    return [line for line, label, _ in left(run, passes) if not label]


def taken_on(run, passes=None, here=False):
    """-> the head's observed lines for each part a step left undone that a
    later step, held to the product code, changed the place after: the run
    got through its gates, so the outcome is not changed for it. `here` keeps
    the parts this leg's own steps left only."""
    from . import front

    return [front.Observed(line, label)
            for line, label, before in left(run, passes)
            if label and not (here and before)]


def observed(run, fm, stopped=False):
    """-> the head's lines for each lost test (`lost`), which would end the
    run `done in part` and do not."""
    return [i + LOST_BY + step + " wrote is gone from the tree and is "
            + did + " on the code as the run leaves it"
            for i, step, did in lost(run, fm, stopped=stopped)]


def unproved(run, at=""):
    """-> a line for the tests of one file in the run's red proof that are
    not as they were proved in one way (`Order.stands`), with their count and
    the step that moved them, `at` when none is noted. a test renamed or
    moved word for word, and one a ruling the test-edits check would take
    lets change, are in none."""
    order = getattr(run, "order", None)
    if order is None:
        return []
    base = order.proof or order.dropped or {}
    held = base.get("again") or base
    groups = {}
    for test, how in order.stands():
        idle = how == redorder.GONE and there_now(order.start,
                                                  test.split("[", 1)[0])
        if how in (redorder.FILE_GONE, redorder.GONE) and not idle \
                and renamed(run, test) or let_go(run, test):
            continue
        by = order.by(test)
        groups.setdefault((test.partition("::")[0], how, idle,
                           at if by is None else by), []).append(test)
    out = []
    for (path, how, idle, by), tests in groups.items():
        what, so = HOW[how]
        what = NOT_RUN if idle else what
        out.append(Moved(GATE + ": " + counted(path, tests)
                         + ", proved red by the " + held.get("gate", "")
                         + " gate on " + held.get("step", "") + ", " + what
                         + (" as " + by + " left it" if by
                            else " since the leg before stopped")
                         + ": " + so, how, tests))
    return out


class Moved(str):
    """a line on proved tests that are not as they were proved, with the
    `kind` of the move (a key of HOW), kept beside it in gates.jsonl, and the
    `tests` it is on."""

    def __new__(cls, text, kind, tests):
        out = str.__new__(cls, text)
        out.kind, out.tests = kind, list(tests)
        return out


def once(lost_lines, unproved_lines):
    """-> the lines of `observed` but the ones on a test that a line of
    `unproved` says is gone: the head says it once."""
    gone = [t.split("[", 1)[0] + LOST_BY for line in unproved_lines
            if line.kind in (redorder.FILE_GONE, redorder.GONE)
            for t in line.tests]
    return [line for line in lost_lines if not line.startswith(tuple(gone))]


NAMED = 3


def counted(path, tests):
    """-> one test by its id, more by their count and the first NAMED."""
    if len(tests) == 1:
        return tests[0]
    more = len(tests) - NAMED
    return ("each of " + str(len(tests)) + " tests of " + path + " ("
            + ", ".join(t.partition("::")[2] for t in tests[:NAMED])
            + (" and " + str(more) + " more" if more > 0 else "") + ")")


def renamed(run, test):
    kept = (getattr(run, "written_red", None) or {}).get(test.split("[")[0])
    return bool(kept) and moved(run.start, test, kept)


def let_go(run, test):
    """whether a ruling on record lets `test` change, read as the test-edits
    check reads one for a start test (`ruling.edit_ruled`)."""
    if not hasattr(run, "spec_rulings"):
        return False
    return ruling.edit_ruled(
        run.spec_rulings(), test, run.workdir, run.start,
        run.runner_asked(ruling.asked_edits), run.handed_over()) is not None


def _flat(text):
    return " ".join((text or "").replace("`", "").lower().split())
