"""a run that commits as it goes, or never commits at all.

`commits:` in flow.yaml says which. `none`, the default, never commits: some
repos must never get a commit nobody typed, and every gate works from the
start snapshot's content hashes without one. `wip` commits after each step
on a branch of the run's own, agentweft/<run id>, with a message naming the
step. `squash` does the same and, once every step has passed, folds the step
commits into one for the task.

the commits are evidence on top, never instead. the order of the commits is
the order the work was done in, and a commit's files are what its step
changed, so the handoff says which commit first held tests and which first
held product code. no verdict reads them, which is what keeps a run's verdict
the same with commits and without.

a commit holds what the run changed and nothing else: a file that was
already loose when the run started (a `.env`, a note nobody committed, a
change already staged) stays out while its bytes are what they were, and so
does a file the runner changed for an earlier leg's retro. the retro's own
changes are one commit of their own, `retro: ...`, after the task's, once
every step has passed (`runner/retro.py`). the run
never commits on the branch it was started on and never pushes. a cancelled
run gives the place back to that branch when nothing tracked has changed
and the run committed nothing that branch lacks (`back`). the author
and the committer are whoever git config names in the place, and with no
user.name or user.email there the run refuses before its first step.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from agentweft.guardrails.shellwrite import other_share
from agentweft.guardrails.snapshot import is_spec, is_test, is_tooling

from . import settings, staged
from .manifest import written_whole

NONE, WIP, SQUASH = "none", "wip", "squash"
MODES = (NONE, WIP, SQUASH)
FILE = "commits.json"
BRANCH = "agentweft/"
SHOWN = 8
BUSY = (("MERGE_HEAD", "a merge"), ("CHERRY_PICK_HEAD", "a cherry-pick"),
        ("REVERT_HEAD", "a revert"), ("rebase-merge", "a rebase"),
        ("rebase-apply", "a rebase or am"))


def mode(fm):
    """-> the flow's commit mode, `none` when it names none."""
    how = settings.get("commits", flow=fm) or NONE
    if how not in MODES:
        raise ValueError(settings.env_name("commits") + " should be one of "
                         + ", ".join(MODES) + ", not " + repr(how))
    return how


def _git(where, *args, given=None):
    # the hooks path is off (`owngit`) because --no-verify alone still runs
    # post-checkout, prepare-commit-msg, post-commit and reference-transaction
    from agentweft.guardrails import owngit

    try:
        r = subprocess.run(owngit.argv("-C", str(where), *args),
                           input=given, capture_output=True,
                           encoding="utf-8", errors="replace",
                           env=owngit.env())
    except owngit.Refused as e:
        return 127, "", "agentweft's own git refused: " + str(e)
    except FileNotFoundError:
        return 127, "", "git is not on PATH"
    except OSError as e:
        return 127, "", "git did not start: " + str(e)
    return r.returncode, r.stdout, r.stderr


# how long the run's own git waits for another one in the place, an editor's
# or a person's: git ends at once where the index is locked. `back` waits
# inside a settle's lock, which another close takes over after
# `door.SETTLE_STALE`
INDEX_WAIT = 5.0
# how long a lock is seen with nobody to hold it before its git is taken to
# be gone: one program can let it go a moment before it takes it away
GONE_FOR = 0.5


def _git_locking(where, *args, given=None):
    """`_git` for a command that takes the index's lock. where that is still
    locked at the end, what git said comes after whose lock it is
    (`lock_said`)."""
    end = time.monotonic() + INDEX_WAIT
    lock = since = None
    while True:
        code, out, err = _git(where, *args, given=given)
        if code == 0 or "index.lock" not in err:
            return code, out, err
        if lock is None:
            lock = Path(where) / (_git(where, "rev-parse", "--git-path",
                                       "index.lock")[1].strip()
                                  or ".git/index.lock")
        left, said = lock_said(lock)
        now = time.monotonic()
        since = (now if since is None else since) if left else None
        if now >= end or since is not None and now - since >= GONE_FOR:
            return code, out, said + err
        time.sleep(0.1)


def lock_said(lock):
    """-> (whether nobody is left to hold the index's lock file `lock`, a
    line on its age and who may hold it, "" for one that is gone by now). a
    git holds one in its name alone, with no word of which git it is, and
    only windows says here which programs run and what they have open."""
    from . import tree

    try:
        written = lock.stat().st_mtime
    except OSError:
        return False, ""
    said = (str(lock) + " is " + str(max(0, int(time.time() - written)))
            + " s old, ")
    gits = tree.pids_of("git.exe")
    if gits:
        gits = [p for p in gits if not tree.born_after(p, written)]
    if gits is None:
        return False, (said + "held by another git or left by one that was"
                       " killed; when no git runs there, delete it. git said: ")
    if gits:
        return False, (said + "and git runs here (process "
                       + ", ".join(str(p) for p in gits[:3])
                       + (" and more" if len(gits) > 3 else "")
                       + "), which may hold it. git said: ")
    if tree.held_open(lock):
        return False, said + "and another program has it open. git said: "
    return True, (said + "and nothing here holds it: a git that was killed left"
                  " it, so delete it. git said: ")


def load(folder):
    """-> what a run kept of its commits in `folder`, or None."""
    try:
        return json.loads((Path(folder) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None


def unopened(start):
    """-> why git will not open the repo the start's place is in, "" when
    no repo holds the place or git gives no reason."""
    place = getattr(start, "place", None)
    if place is None:
        return ""
    here = Path(place).resolve()
    if not any((p / ".git").exists() for p in [here] + list(here.parents)):
        return ""
    code, _, err = _git(here, "rev-parse", "--show-toplevel")
    lines = err.strip().splitlines()
    if code == 0 or not lines:
        return ""
    return "git will not open the repo the place is in: " + lines[0].strip()


def also_in(folder, place):
    """-> another run than the one of `folder` that is in `place` now, None
    when none is: a switch would change the files and the HEAD under it."""
    from . import door, manifest

    record = manifest.load(folder)
    mine = record.origin if record is not None else Path(folder).name
    held = door.holder_run(place)
    if held is not None and held[0] != mine:
        return held[0] or "a run that starts"
    by = door.in_progress(place)
    return by if by != mine else None


def back(folder, place):
    """the end of a cancelled run whose newest leg is `folder`, once nothing
    of it runs: a place still on the run's own branch, with no tracked file
    changed and no commit on the branch that the branch the run started from
    lacks, is switched back to that branch, unless another run is in the
    place by then. a run's commits can hold a person's files whole (one
    edited or added beside the run, one loose at its start), and a switch
    would take them out of the place, so a branch holding any is left,
    naming what its commits hold. -> what became of
    the place, "" for a run that made no branch of its own or a place no
    longer on it."""
    kept = load(folder)
    if not kept or not place or not kept.get("branch") or \
            not kept.get("was") or kept["was"] == kept["branch"]:
        return ""
    code, out, _ = _git(place, "symbolic-ref", "--quiet", "--short", "HEAD")
    if code != 0 or out.strip() != kept["branch"]:
        return ""
    left = "left on " + kept["branch"] + ", not switched back to " + kept["was"]
    by = also_in(folder, place)
    if by:
        return left + ": " + by + " works there now"
    code, out, err = _git(place, "status", "--porcelain",
                          "--untracked-files=no")
    if code != 0:
        return left + ": git status failed: " + err.strip()
    if out.strip():
        return left + ": tracked files there have changes"
    span = kept["was"] + ".." + kept["branch"]
    code, out, err = _git(place, "rev-list", "--count", span)
    if code != 0:
        return left + ": git rev-list failed: " + err.strip()
    if out.strip() != "0":
        _, names, _ = _git(place, "-c", "diff.relative=false", "diff",
                           "--name-only", "-z",
                           kept["was"] + "..." + kept["branch"])
        held = sorted(n for n in names.split("\0") if n)
        shown = ", ".join(held[:SHOWN]) + (
            ", and " + str(len(held) - SHOWN) + " more"
            if len(held) > SHOWN else "")
        return (left + ": its commits are not on " + kept["was"]
                + (" and hold " + shown if shown else "")
                + ", where a file the operator edited or added beside the"
                " run may ride; take what is needed before switching off"
                " or deleting the branch")
    code, _, err = _git_locking(place, "checkout", "-q", kept["was"])
    if code != 0:
        return left + ": " + err.strip()
    return "back on " + kept["was"]


GATE = "commits"
TOLD = ("\n\nTHIS PROJECT TAKES NO COMMIT: never run `git add`, `git commit`,"
        " `git stash`, or any other git command that changes the index, moves"
        " HEAD, or makes, moves or deletes a branch or a tag, whatever the"
        " words above say about committing. leave every change in the work"
        " tree, unstaged. the runner reads HEAD, the branches, the tags and"
        " the index after each step and stops the run when a step changed"
        " one.\n")
HEADS, TAGS = "refs/heads/", "refs/tags/"
FETCHED_TAG = re.compile(r"^([0-9a-f]+)\t[^\t]*\ttag '(.+)' of ", re.M)


class Refs(object):
    """what a repo's names point at: `on`, the branch HEAD is on ("" for
    none), `head`, its commit ("" for none), and `refs`, the branches and the
    tags as {name: (its object, the commit under it)}."""

    __slots__ = ("on", "head", "refs")

    def __init__(self, on="", head="", refs=None):
        self.on = on
        self.head = head
        self.refs = refs or {}


def called(name):
    """-> the words for a ref's full name, or for HEAD on none."""
    if name.startswith(TAGS):
        return "tag " + name[len(TAGS):]
    return "branch " + name[len(HEADS):] if name.startswith(HEADS) \
        else name or "no branch"


def few(said):
    return ", ".join(said[:SHOWN]) + (
        ", and " + str(len(said) - SHOWN) + " more"
        if len(said) > SHOWN else "")


# how far the repos under a place are looked for, so a place of many folders
# costs a leg's start a bounded time
DEEP, LOOKED_IN, REPOS = 2, 2000, 20
SUBMODULE = re.compile(r"^\s*path\s*=\s*(.+?)\s*$", re.M)


def git_folder(where, away=None):
    """-> the folder git keeps the repo at `where` in, None when there is
    none or `where` is a work tree of another repo, whose branches are that
    repo's. one on a share the place is not on is None too, with `where` put
    in the list `away`."""
    at = Path(where) / ".git"
    try:
        if at.is_file():
            said = at.read_text(encoding="utf-8")[len("gitdir:"):].strip()
            if other_share(said, where):
                if away is not None and where not in away:
                    away.append(where)
                return None
            at = Path(where) / said
        return at if (at / "HEAD").is_file() and \
            not (at / "commondir").exists() else None
    except (OSError, ValueError):
        return None


def repos_in(place):
    """-> the repos under `place`: DEEP folders down, in none that opens on a
    dot nor in node_modules, and wherever its .gitmodules names one."""
    found, away, looked, level = [], [], 0, [Path(place)]
    for _ in range(DEEP):
        below = []
        for folder in level:
            looked += 1
            if looked > LOOKED_IN:
                break
            try:
                with os.scandir(folder) as entries:
                    names = sorted(e.name for e in entries
                                   if not e.name.startswith(".")
                                   and e.name != "node_modules"
                                   and e.is_dir(follow_symlinks=False))
            except OSError:
                continue
            for name in names:
                (found if git_folder(folder / name, away) else below).append(
                    folder / name)
        level = below
    try:
        said = (Path(place) / ".gitmodules").read_text(encoding="utf-8")
    except (OSError, ValueError):
        said = ""
    for rel in SUBMODULE.findall(said):
        at = Path(place) / rel
        # git writes a path from the top; a whole one names another place,
        # and on a share windows asks the host for it at the first look
        if at.is_relative_to(place) and at not in found \
                and git_folder(at, away):
            found.append(at)
    if away:
        print("commits: not watched, since the git folder of each is on a"
              " network share: " + few([str(p) for p in away])
              + ". a commit in one is not seen", file=sys.stderr)
    if len(found) > REPOS:
        print("commits: more than " + str(REPOS) + " repo"
              + ("" if REPOS == 1 else "s") + " under " + str(place)
              + ": a commit in one past those is not seen", file=sys.stderr)
    return found[:REPOS]


def glance(where):
    """-> what HEAD of the repo at `where` says, what its branch holds and
    the hash of its index, read with no git: the same twice when no commit, no
    switch and no staging was made between."""
    at = git_folder(where)
    if at is None:
        return None
    try:
        head = (at / "HEAD").read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return None
    try:
        index = hashlib.sha256((at / "index").read_bytes()).hexdigest()
    except OSError:
        index = None
    if not head.startswith("ref: "):
        return head, "", index
    if other_share(head[len("ref: "):], where):
        return head, None, index
    try:
        return head, (at / head[len("ref: "):]).read_text(
            encoding="utf-8"), index
    except (OSError, ValueError):
        return head, None, index


class Inside(object):
    """a repo under the place, asked of git again only once its HEAD, the
    branch it is on or its index reads otherwise than as the leg started."""

    def __init__(self, place, where, file):
        self.name = where.relative_to(place).as_posix()
        self.where = where
        self.glanced = glance(where)
        self.held = Unmoved(where, inside=False, file=file)

    def said(self, step):
        if glance(self.where) == self.glanced:
            return ""
        said = self.held.said(step)
        return "in the repo " + self.name + ": " + said if said else ""


class Unmoved(object):
    """HEAD, the branches, the tags and the index of the place as a leg of the
    run found them, for a project whose project.yml says `commits: never`, and those of
    the repos under it that were there then. what the operator does to them
    before the leg starts is never held against a step. `file` is what a
    message calls the project file that says so (`project.Held.called`)."""

    def __init__(self, place, inside=True, file="project.yml"):
        self.place = place
        self.file = file
        self.inside = [Inside(Path(place), where, file)
                       for where in repos_in(place)] if inside else []
        self.index = staged.Index(_git, place)
        self.was = self.now()
        if self.was is None:
            print("commits: HEAD, the branches and the tags of "
                  + str(self.place) + " could not be read as the run started,"
                  " so what moves one before they can be is not seen",
                  file=sys.stderr)

    def now(self):
        """-> the Refs of the place, None when git cannot say, asked twice:
        one git that did not start is no reason to stop a run."""
        return self.read() or self.read()

    def read(self):
        code, on, _ = _git(self.place, "symbolic-ref", "-q", "HEAD")
        if code not in (0, 1):
            here = Path(self.place).absolute()
            return None if any((p / ".git").exists()
                               for p in (here, *here.parents)) else Refs()
        on = on.strip()
        code, out, _ = _git(self.place, "for-each-ref", "--format=%(objectname)"
                            " %(*objectname) %(refname)", HEADS, TAGS)
        if code != 0:
            return None
        refs = {}
        for line in out.splitlines():
            sha, under, name = line.split(" ", 2)
            refs[name] = (sha, under or sha)
        if on in refs:
            return Refs(on, refs[on][0], refs)
        code, out, _ = _git(self.place, "rev-parse", "--verify", "-q", "HEAD")
        return Refs(on, out.strip(), refs) if code in (0, 1) else None

    def fetched(self, name, sha, under):
        """whether a fetch brought the tag `name`: the last fetch of this
        work tree or of the repo's first one lists it, or a remote's branch
        holds its commit and no branch here does."""
        code, out, _ = _git(self.place, "rev-parse", "--git-path",
                            "FETCH_HEAD", "--git-common-dir")
        asked = out.splitlines() if code == 0 else []
        for file in asked[:1] + [p + "/FETCH_HEAD" for p in asked[1:]]:
            try:
                text = (Path(self.place) / file).read_text(
                    encoding="utf-8", errors="replace")
            except OSError:
                continue
            if (sha, name[len(TAGS):]) in FETCHED_TAG.findall(text):
                return True

        def holds(where):
            code, out, _ = _git(self.place, "for-each-ref", "--count=1",
                                "--contains", under, where)
            return code == 0 and bool(out.strip())

        return holds("refs/remotes/") and not holds(HEADS)

    def elsewhere(self):
        """-> {branch: the work tree it is checked out in}, this one's too."""
        out, at = {}, ""
        for line in _git(self.place, "worktree", "list",
                         "--porcelain")[1].splitlines():
            word, _, said = line.partition(" ")
            if word == "worktree":
                at = said
            elif word == "branch":
                out[said] = at
        return out

    def moved(self, now, step):
        """-> [(the words, the ref)] for each branch and tag that is not what
        the leg found, but HEAD's own branch, which HEAD says. a tag a fetch
        brought and a branch checked out in another work tree of the repo,
        which is its own to commit on, are taken as found from here on."""
        out = []
        trees = None
        for name in sorted(set(self.was.refs) | set(now.refs)):
            old, new = self.was.refs.get(name), now.refs.get(name)
            if old == new or name == now.on == self.was.on:
                continue
            said = called(name) + (
                " is gone (it was at " + old[1][:12] + ")" if new is None
                else " is new at " + new[1][:12] if old is None
                else " moved from " + old[1][:12] + " to " + new[1][:12])
            if new and name.startswith(TAGS) and self.fetched(name, *new):
                self.was.refs[name] = new
                continue
            if new and name.startswith(HEADS) and name != now.on:
                trees = self.elsewhere() if trees is None else trees
                if name in trees:
                    self.was.refs[name] = new
                    print("commits: " + said + " in the work tree at "
                          + trees[name] + ", so it is not held against "
                          + step, file=sys.stderr)
                    continue
            out.append((said, name))
        return out

    def added(self, tips):
        """-> the commits under `tips` that no ref held as the leg started,
        oldest first; None when git cannot list them."""
        held = [self.was.head] + [under for _, under in self.was.refs.values()]
        code, out, _ = _git(
            self.place, "rev-list", "--reverse", "--ignore-missing", "--stdin",
            given="".join(sha + "\n" for sha in tips if sha)
            + "".join("^" + sha + "\n" for sha in sorted(set(held)) if sha))
        return [sha[:12] for sha in out.split()] if code == 0 else None

    def said(self, step):
        """-> why `step` fails, naming what moved, the commits and the files
        staged, in the place's repo and in each under it, "" while HEAD, the
        branches, the tags and the index are what the leg found. nothing here
        changes a repo."""
        return "; ".join(s for s in [
            self.own(step), self.index.said(step, few, self.file)] + [
            repo.said(step) for repo in self.inside] if s)

    def own(self, step):
        """-> `said` of the place's own repo."""
        now = self.now()
        if self.was is None:
            self.was = now
            return ""
        was = self.was
        rule = (". this project takes no commit from a run, nor a branch or a"
                " tag (commits: never in " + self.file + ")")
        if now is None or (was.head and not now.head and not now.on):
            return ("HEAD was at " + (was.head[:12] or "no commit")
                    + " and cannot be read by the time " + step + " finished"
                    + rule)
        moved = self.moved(now, step)
        said = [words for words, _ in moved]
        tips = [now.refs[name][1] for _, name in moved if name in now.refs]
        if now.head != was.head:
            said.insert(0, "HEAD moved from " + (was.head[:12] or "no commit")
                        + " to " + (now.head[:12] or "no commit"))
            tips.append(now.head)
        if was.head and now.on != was.on:
            said.insert(0, "HEAD was on " + called(was.on) + " and is on "
                        + called(now.on))
        if not said:
            return ""
        new = self.added(tips) if any(tips) else []
        ahead = bool(new and was.head and now.head != was.head
                     and now.on == was.on) and _git(
            self.place, "merge-base", "--is-ancestor", was.head,
            now.head)[0] == 0
        one = new is not None and len(new) == 1
        return (said[0] + " by the time " + step + " finished, "
                + (few(said[1:]) + ", " if said[1:] else "")
                + ("with commits git could not list" if new is None
                   else "with " + str(len(new)) + " commit"
                   + ("" if one else "s") + " under "
                   + ("them" if said[1:] else "it") + " that "
                   + ("was" if one else "were") + " not there: "
                   + few(new) if new else "with no commit added") + rule
                + ". the runner undid nothing"
                + (": if " + ("it is" if one else "they are") + " the step's,"
                   " `git reset --soft " + was.head[:12] + "` takes "
                   + ("it" if one else "them") + " back and keeps every file"
                   if ahead else ""))


class Committer(object):
    """the commits of one run. with `none` every method does nothing."""

    def __init__(self, how, start, prior=None):
        self.how = how
        self.start = start
        self.branch = None
        self.base = None
        self.was = None
        self.made = []
        self.squashed = None
        self.order = None
        self.folder = None
        self.unsquashed = None
        self.retro_sha = None
        self.unasked = []
        self.seen = None
        if prior and prior.get("mode") and prior["mode"] != how:
            raise ValueError("the run committed as commits: " + prior["mode"]
                             + ", and this one would as commits: " + how
                             + ". a run carries on with the commit mode it"
                             " started with")
        if how == NONE:
            if start is not None and getattr(start, "ingit", False):
                self.seen = self.head()
            return
        said = "commits: " + how
        if start is None or not start.ingit:
            raise ValueError(said + " needs a git work tree to commit in, and "
                             + (unopened(start) or "the place is not in one"))
        if not start.start:
            raise ValueError(said + " needs a commit to branch from, and the"
                             " repo has none")
        missing = [key for key in ("user.name", "user.email")
                   if not self._config(key)]
        if missing:
            raise ValueError(said + " authors the run's commits as the git"
                             " config's user.name and user.email, and the"
                             " place has no " + " and no ".join(missing)
                             + ". set it with git config, or run with"
                             " commits: none")
        unsigned = self._signs()
        if unsigned:
            raise ValueError(said + " signs its commits, as commit.gpgsign"
                             " asks, and git could not sign: " + unsigned
                             + ". fix the signer, or run with commits: none")
        busy = self.busy()
        if busy:
            raise ValueError(said + " would switch or commit in the middle of "
                             + busy + " in progress in the place. finish or"
                             " abort it first, or run with commits: none")
        if prior and prior.get("branch"):
            self.branch = prior["branch"]
            self.base = prior.get("base")
            self.was = prior.get("was")
            self.made = list(prior.get("made") or [])
            on = self.current()
            if on != self.branch:
                raise ValueError("the run's commits are on " + self.branch
                                 + " and the place is on "
                                 + (on or "no branch")
                                 + ". switch back to " + self.branch
                                 + " to carry the run on")

    def _config(self, key, kind=None):
        typed = ["--type=" + kind] if kind else []
        code, out, _ = _git(self.start.root, "config", *typed, "--get", key)
        return out.strip() if code == 0 else ""

    def _sign(self):
        return ["-S"] if self._config("commit.gpgsign", "bool") == "true" \
            else []

    def _signs(self):
        """-> why git cannot sign a commit here, "" when it can or need not.
        the probe is a commit no branch points at."""
        if not self._sign():
            return ""
        code, _, err = _git(self.start.root, "commit-tree", "-S",
                            "HEAD^{tree}", given="agentweft: can it sign\n")
        return err.strip() or "git exited " + str(code) if code else ""

    def busy(self):
        """-> what git has in progress in the place, "" when nothing."""
        for name, what in BUSY:
            code, out, _ = _git(self.start.root, "rev-parse", "--git-path",
                                name)
            if code == 0 and (self.start.root / out.strip()).exists():
                return what
        return ""

    def current(self):
        code, out, _ = _git(self.start.root, "symbolic-ref", "--quiet",
                            "--short", "HEAD")
        return out.strip() if code == 0 else None

    def head(self):
        code, out, _ = _git(self.start.root, "rev-parse", "HEAD")
        return out.strip() if code == 0 else None

    def begin(self, run_id):
        """put the place on the run's own branch, before the first step. a
        run carried on stays on the branch it started."""
        if self.how == NONE or self.branch:
            return
        self.was = self.current()
        self.base = self.head()
        name = BRANCH + run_id
        code, _, err = _git_locking(self.start.root, "checkout", "-q", "-b",
                                    name)
        if code != 0:
            raise ValueError("commits: " + self.how + " could not start the"
                             " run's branch " + name + ": " + err.strip())
        self.branch = name

    def keep_in(self, folder):
        self.folder = Path(folder)
        self.save()

    def save(self):
        if self.how == NONE or self.folder is None:
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        kept = {"mode": self.how, "branch": self.branch, "base": self.base,
                "was": self.was, "made": self.made, "squashed": self.squashed}
        if self.retro_sha:
            kept["retro"] = self.retro_sha
        written_whole(self.folder / FILE, json.dumps(
            kept, indent=1, sort_keys=True).encode("utf-8"))

    def pending(self):
        """-> the paths from the top of the repo the run has changed and not
        committed: what git sees as changed, less what was loose at the start
        and still has the bytes it had."""
        out = []
        for rel in self.start._dirty():
            if self.start.as_loose(rel):
                continue
            if self.start.runners_write(rel):
                continue
            if rel not in out:
                out.append(rel)
        return out

    def _commit(self, paths, message):
        listed = "\0".join(paths) + "\0"
        code, _, err = _git_locking(self.start.root, "add", "-A",
                                    "--pathspec-from-file=-",
                                    "--pathspec-file-nul", given=listed)
        if code != 0:
            raise ValueError("commits: git add failed: " + err.strip())
        code, out, _ = _git(self.start.root, "diff", "--cached",
                            "--name-only", "-z", "HEAD")
        if not set(out.split("\0")) & set(paths):
            return None
        # --only, so a change the person had staged before the run stays
        # staged and out of the run's commit; --no-verify, so a hook of the
        # repo's cannot fail a step whose gates passed
        code, _, err = _git_locking(self.start.root, "commit", "-q",
                                    "--no-verify", "--only",
                                    "--pathspec-from-file=-",
                                    "--pathspec-file-nul", "-m", message,
                                    given=listed)
        if code != 0:
            raise ValueError("commits: git commit failed: " + err.strip())
        return self.head()

    def step(self, name, flow):
        """commit what `name` changed. -> the sha, or None when nothing.
        under `none` the run commits nothing, so a HEAD that moved during
        `name` is a commit of the step's own: it is noted for the record,
        and nothing else changes."""
        if self.how == NONE:
            if self.seen:
                now = self.head()
                if now and now != self.seen:
                    self.unasked.append((name, now))
                    self.seen = now
            return None
        paths = self.pending()
        if not paths:
            return None
        on = self.current()
        if on != self.branch:
            raise ValueError("commits: the place left the run's branch "
                             + self.branch + " for " + (on or "no branch")
                             + ", and the run commits only on its own. switch"
                             " back to " + self.branch + " to carry it on")
        sha = self._commit(paths, "wip(" + flow + "): " + name)
        if sha:
            self.made.append({"step": name, "sha": sha, "files": paths})
            self.save()
        return sha

    def retro(self, paths, message):
        """commit the files the retro had the runner change, `paths`, as one
        commit of their own on the run's branch. -> the sha, or None when
        nothing in them differs from the commit before."""
        if self.how == NONE:
            return None
        on = self.current()
        if on != self.branch:
            raise ValueError("the place left the run's branch " + str(
                self.branch) + " for " + (on or "no branch"))
        rels = []
        for p in paths:
            try:
                rels.append(Path(p).resolve().relative_to(
                    Path(self.start.root).resolve()).as_posix())
            except ValueError:
                continue
        sha = self._commit(rels, message) if rels else None
        if sha:
            self.retro_sha = sha
            self.save()
        return sha

    def finish(self, flow, task, proved=()):
        """the end of a run every step of which passed: read the order off the
        commits, then, under `squash`, fold them into one for the task.
        `proved` is the red proof's test files, as paths from the place."""
        if self.how == NONE:
            return
        self.order = self.evidence([
            (self.start.place / f).relative_to(self.start.root).as_posix()
            for f in proved])
        if self.how != SQUASH or not self.base:
            return
        on = self.current()
        if on != self.branch:
            self.unsquashed = ("the place was on " + (on or "no branch")
                         + " at the end, not " + self.branch)
            return
        try:
            self._squash(flow, task)
        except ValueError as e:
            self.unsquashed = str(e)

    def _squash(self, flow, task):
        tip = self.head()
        code, tree, _ = _git(self.start.root, "rev-parse", "HEAD^{tree}")
        code_base, was, _ = _git(self.start.root, "rev-parse",
                                 self.base + "^{tree}")
        if code or code_base or tree.strip() == was.strip():
            return
        first = (task or "").strip().split("\n")[0][:60]
        message = flow + (": " + first if first else ": " + self.branch)
        body = "from the step commits:\n" + "\n".join(
            "- " + m["sha"][:12] + " " + m["step"] for m in self.made)
        # the tip's tree as it is, so a rename keeps no trace of the old
        # path, and the person's index and files are not touched
        code, sha, err = _git(self.start.root, "commit-tree", *self._sign(),
                              tree.strip(), "-p", self.base,
                              given=message + "\n\n" + body + "\n")
        if code != 0:
            raise ValueError(err.strip())
        code, _, err = _git(self.start.root, "update-ref", "-m",
                            "agentweft: squash", "refs/heads/" + self.branch,
                            sha.strip(), tip)
        if code != 0:
            raise ValueError(err.strip())
        self.squashed = sha.strip()
        self.save()

    def evidence(self, tests=()):
        """-> what the commits since the base say about the order: the first
        commit holding a test file (one of `tests` when there are any) and the
        first holding product code, "" when there is nothing to say."""
        if not self.branch:
            return ""
        code, out, _ = _git(self.start.root, "rev-list", "--reverse",
                            self.base + ".." + self.branch)
        if code != 0:
            return ""
        wanted = set(tests)
        first_test = first_product = None
        for sha in out.split():
            code, files, _ = _git(self.start.root, "diff-tree",
                                  "--no-commit-id", "--name-only", "-r", "-z",
                                  sha)
            for rel in (f for f in files.split("\0") if f):
                if is_test(rel):
                    if first_test is None and (not wanted or rel in wanted):
                        first_test = sha
                elif first_product is None and not is_tooling(rel) \
                        and not self._spec(rel):
                    first_product = sha
        if not first_product:
            return ""
        if not first_test:
            return ("product code first in " + first_product[:12]
                    + ", no tests committed")
        if first_test == first_product:
            return ("tests and the first product code in the same commit, "
                    + first_test[:12])
        if out.split().index(first_test) < out.split().index(first_product):
            return ("tests in " + first_test[:12] + " before the first product"
                    " code in " + first_product[:12])
        return ("product code in " + first_product[:12] + " before the tests"
                " in " + first_test[:12])

    def _spec(self, rel):
        try:
            return is_spec(self.start.from_place(rel))
        except ValueError:
            return False

    def said(self):
        """-> the handoff's line on the commits, "" under `none` unless a
        step committed on its own."""
        if self.how == NONE and self.unasked:
            return ("none asked, yet a step committed on its own: "
                    + ", ".join(step + " " + sha[:12]
                                for step, sha in self.unasked)
                    + "; the run itself made no commit")
        if self.how == NONE or not self.branch:
            return ""
        order = self.order if self.order is not None else self.evidence()
        steps = ", ".join(m["step"] + " " + m["sha"][:12] for m in self.made)
        if self.squashed:
            line = ("squashed into " + self.squashed[:12] + " on "
                    + self.branch + " from " + str(len(self.made))
                    + " step commit" + ("" if len(self.made) == 1 else "s"))
        else:
            line = (self.how + " on " + self.branch + ": "
                    + (steps or "nothing committed"))
        if self.unsquashed:
            line = line + ", not squashed: " + self.unsquashed
        if self.was:
            line = line + ", started from " + self.was
        return line + ("; " + order if order else "")
