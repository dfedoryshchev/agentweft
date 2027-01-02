"""what each start of a declared suite's runner ran, on which files and what it
showed, `runs/<id>/tests.json`, and how each suite stands by it.

the one function every start goes through (`suitegates.started`) writes a line,
so no start is missing from it. a line holds the state of every file the suite
may read as one hash (`state_of`), so a result stands for exactly those files
and no clock is asked. the runner holds the lines and writes the file whole each
time, so what a step writes to it is put back, and a leg that carries a run on
goes on from the file its last leg left.

a file that is not there, empty or cut reads as None, and nothing stands as
green by that (`standing`).
"""
import hashlib
import json
from collections import namedtuple
from pathlib import Path

from . import suites
from .snapshot import changed, take

FILE = "tests.json"
START, STEP, RETRO = "start", "step", "retro"
LEFT = "not started"
# every line has these, each of its kind, or the file does not read
KINDS = {"suite": str, "whole": bool, "moment": str, "state": str,
         "said": str, "id": str, "moved": dict}
GREEN, BEFORE, NOT_RUN, RED = "green", "before", "not run", "red"
FINAL = "green on the final state"
Standing = namedtuple("Standing", "kind words")
UNREAD = "not run: the record of what ran does not read, so nothing is known" \
    " of it"


class Ledger(object):
    """the lines of one run. `run` is whose start snapshot the files that
    moved are told by, None before there is one."""

    def __init__(self, run=None):
        self.run = run
        self.folder = None
        # every suite of the project, one of which each line is of
        self.found = []
        self.lines = []
        # how many of them earlier legs left: no green of one saves a start,
        # since what a runner starts (an sdk, a database) is no file of the
        # place
        self.earlier = 0
        self.moment, self.step = START, ""
        # why the next start is made (`suites.due`), on its line alone
        self.why = []
        # whether an earlier leg's file did not read
        self.unread = False

    def __deepcopy__(self, memo):
        # a flow is copied with the suites its commands carry, and every copy
        # writes to the one record
        return self

    def on(self, fm):
        """have each suite the gates of `fm` run write here. -> `fm`"""
        for step in fm.steps:
            for gate in step.get("gates") or []:
                cold = gate.get("cold")
                for cmd in (gate.get("command"), cold.get("command")
                            if isinstance(cold, dict) else None):
                    for suite in getattr(cmd, "suites", ()):
                        suite.ledger, self.found = self, cmd.suites
        return fm

    def at(self, moment, step=""):
        self.moment, self.step = moment, step

    def keep_in(self, folder, earlier=None):
        """write to `folder` from now on, after the lines of the leg in the
        folder `earlier` when this one carries it on."""
        self.folder = Path(folder)
        if earlier is not None:
            was = read(earlier)
            self.unread = was is None
            self.earlier = len(was or [])
            self.lines = (was or []) + self.lines
        self.save()

    def this_leg(self):
        return self.lines[self.earlier:]

    def wrote(self, **line):
        self.lines.append(dict(line, moment=self.moment, step=self.step,
                               why=self.why))
        self.why = []
        self.save()

    def left(self, suite, why):
        """a line for `suite`, which was due and not started, for `why`."""
        self.wrote(suite=suite.name, whole=True, state=LEFT, said=why, id="",
                   moved={})

    def known(self, suite):
        """-> the lines, None when an earlier leg's do not read and this one
        has not run the whole of `suite`."""
        ran = any(l["suite"] == suite.name and l["whole"]
                  and l["moment"] != START for l in self.lines)
        return None if self.unread and not ran else self.lines

    def no_test(self, suite):
        """whether no start of the whole of `suite` showed anything but that
        no test ran, never when that is not known: its `files:` may miss the
        tests that its runner finds."""
        lines = self.known(suite)
        return lines is not None and all(
            l["state"] in (suites.NONE, LEFT) for l in lines
            if l["suite"] == suite.name and l["whole"])

    def save(self):
        from agentweft.runner.manifest import written_whole

        if self.folder is not None:
            written_whole(self.folder / FILE, json.dumps(
                {"starts": self.lines}, indent=1).encode("utf-8"))

    def start(self):
        """-> the start snapshot of the run, None for none hashed."""
        shot = getattr(self.run, "start", None)
        return shot if shot is not None and shot.hashed else None

    def shot(self, place):
        start = self.start()
        return start if start is not None and \
            start.place == Path(place).resolve() else take(place)

    def now(self, suite, place):
        """-> the files of `place` a result of `suite` stands for (`guarded`),
        as they are now."""
        return guarded(self.found or [suite], suite, self.shot(place).every())

    def green(self, suite, place):
        """-> the line of the newest whole run of `suite` in this leg when it
        is green on the files of `place` as they are now, None for any
        other."""
        now, lines = state_of(self.now(suite, place), {})[0], self.this_leg()
        return [l for l in lines if l["suite"] == suite.name
                and l["whole"]][-1] \
            if suites.green_on(lines, suite.name, now) else None

    def state(self, suite, place, before):
        """-> `state_of` the files `before` a start of `suite`, with the
        stored snapshots as they are after it: a runner writes one for a test
        that had none."""
        shot, found = self.shot(place), self.found or [suite]
        snaps = {shot.from_place(rel): shot.sha_now(rel)
                 for rel in shot.files() if rel.endswith(".snap")}
        return state_of(
            {**{f: s for f, s in before.items() if not f.endswith(".snap")},
             **guarded(found, suite, snaps)},
            guarded(found, suite, (self.start() or shot).at_start()))


def read(folder):
    """-> the lines a run left in `folder`, None when they do not read."""
    try:
        said = json.loads((Path(folder) / FILE).read_text(encoding="utf-8"))
        lines = said["starts"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    good = isinstance(lines, list) and all(
        isinstance(l, dict) and all(isinstance(l.get(k), kind)
                                    for k, kind in KINDS.items())
        and isinstance(l.get("file"), (str, type(None)) if l["whole"] else str)
        and isinstance(l.get("failed", []), list)
        and all(isinstance(f, str) for f in l.get("failed", []))
        for l in lines)
    return lines if good else None


def guarded(found, suite, files):
    """-> the ones of `files`, {path from the place: sha256}, that a result of
    `suite`, one of `found`, stands for: every one that is no test of another
    suite (`suites.of_another`)."""
    return {f: sha for f, sha in files.items()
            if not suites.of_another(found, suite, f)}


def state_of(now, was):
    """-> (one hash over the path and the sha256 of each file of `now`, {path:
    sha256, or None for one that is gone} of the ones not as in `was`), both
    as `guarded` gives them."""
    whole = hashlib.sha256()
    for f, sha in sorted(now.items()):
        whole.update((f + "\0" + sha + "\n").encode("utf-8", "surrogatepass"))
    return whole.hexdigest(), {f: now.get(f) for f in changed(was, now)}


def stands_for(line, now):
    """whether `line` says anything of the run's own work, `now` as in
    `standing`: not one of before the change, and one of the retro's only on
    the files as they are, since it puts back what it is not to keep."""
    return line["moment"] != START and (
        line["moment"] != RETRO or now is not None and line["id"] == now[0])


def standing(name, lines, now, touched, earlier=0):
    """-> the Standing of the suite `name` by `lines`, the ledger's, None for
    one that does not read. `now` is `state_of` it as the run ends, None when
    that is not known, and `touched` the changed files it guards. the first
    `earlier` of the lines are of earlier legs. only a run of the whole since
    the run started stands for it, and its newest one, but a file of it that
    was red by itself after that is red."""
    if lines is None:
        return Standing(NOT_RUN, UNREAD)
    mine = [l for l in lines if l["suite"] == name and stands_for(l, now)]
    whole = [l for l in mine if l["whole"]]
    # a red of one of its files stops a step before the whole is started
    after = max((n for n, l in enumerate(mine, 1) if l["whole"]), default=0)
    since = {l.get("file"): l for l in mine[after:]}
    red = [l for l in since.values() if l["state"] in (
        suites.RED, suites.LOAD, suites.STRAY)]
    if red and (not whole or whole[-1]["state"] in (
            suites.GREEN, suites.BROKE, LEFT)):
        whole = red[:1]
    if not whole:
        alone = {l.get("file") for l in mine if l.get("file")}
        return Standing(NOT_RUN, "not run: " + (
            "nothing it guards changed" if touched is not None and not touched
            else "only " + str(len(alone)) + " of its files, by "
            + ("itself" if len(alone) == 1 else "themselves") if alone
            else "no step started it"))
    last = whole[-1]
    if last["state"] in (LEFT, suites.BROKE):
        return Standing(NOT_RUN, "not run: " + last["said"])
    same = now is not None and last["id"] == now[0]
    # a file gone since is None in one of them and in no other
    then, after = last["moved"], {} if now is None else now[1]
    moved = "" if same else ", before " + files_said(
        [] if now is None else [f for f in {**then, **after} if then.get(
            f, "") != after.get(f, "")]) + " moved"
    if last["state"] != suites.GREEN:
        named = "" if last["whole"] or last["said"].startswith(
            last["file"]) else last["file"] + ": "
        return Standing(RED, "red" + moved + ": " + named + last["said"])
    if same and any(l is last for l in lines[:earlier]):
        return Standing(BEFORE, "green in an earlier leg on the files as they"
                                " are now, not run in this one")
    said = "" if last.get("level") == suites.EXIT \
        else ": " + last["said"].removeprefix("exit 0: ")
    return Standing(GREEN, FINAL + said) if same \
        else Standing(BEFORE, "green" + moved)


def stands(found, suite, ledger, was, now):
    """-> the Standing of `suite`, one of `found`, by `ledger`: `was` and `now`
    are every file of the place as the run started and as it is, {path:
    sha256}, `was` None when that is not known."""
    if was is None:
        return standing(suite.name, ledger.known(suite), None, None,
                        ledger.earlier)
    return standing(
        suite.name, ledger.known(suite),
        state_of(guarded(found, suite, now), guarded(found, suite, was)),
        [f for f in changed(was, now) if suites.guarding([suite], f)],
        ledger.earlier)


def files_said(files, most=3):
    files = sorted(files)
    return "files it guards" if not files else ", ".join(files[:most]) + (
        " and " + str(len(files) - most) + " more" if len(files) > most
        else "")


def head(found, ledger, start):
    """-> the head's line for each suite of `found`, then one for each whose
    `files:` miss the tests that ran, a mistake in the project file, and one
    for the changed files no suite guards; [] for a project that declares
    none."""
    if not found:
        return []
    known = start is not None and start.hashed
    was, now = (start.at_start(), start.every()) if known else ({}, {})
    moved = changed(was, now) if known else None
    ledger.save()
    out = ["- " + suites.line(suite, stands(
        found, suite, ledger, was if known else None, now).words)
        for suite in found]
    out += ["- " + s.name + ": its files: (" + ", ".join(s.files) + ") name no"
            " file of the place, though tests of it ran: a glob is from the"
            " top of the place" for s in found if known and not s.by_exit
            and suites.unmatched([s], [*was, *now]) and any(
                l["suite"] == s.name and l["whole"] and l["state"] not in (
                    suites.NONE, suites.BROKE, LEFT) for l in ledger.lines)]
    bare = [f for f in moved or () if not suites.guarding(found, f)]
    return out + (["- guarded by no suite of the project: "
                   + files_said(bare, 5)] if bare else [])
