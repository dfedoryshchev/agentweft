"""`agentweft patch <run>`: what a run changed and added in its place, as one
patch, and the git command that takes it into another tree.

the start is the run's own `start-snapshot.json`, so a file that was loose
before the run is in it by the run's lines alone, and what the run committed is
in it too. git writes the patch from two trees in an index and an object
folder of a temporary directory, so nothing is written in the place, and it is
as git holds the files: a CRLF checkout gives an LF patch that lands as CRLF in
another CRLF checkout.
"""
import os
import re
import subprocess
import sys
import tempfile
from collections import namedtuple
from pathlib import Path

from agentweft.guardrails import factsguard, owngit, snapshot

from . import door, doorcli, events, manifest, state, taskstate

FILE = "change.patch"
USAGE = "patch <run> [--out <file>] [--with-notes]"
GITLINK = "160000"
# one file of the change: `part` is its own section of the patch, `added` and
# `gone` its lines, None for a binary one, `was` and `now` its mode at the
# start and the end, None where there was no file
Change = namedtuple("Change", "how path part added gone was now")


class No(ValueError):
    """the patch is not made, and why."""


def git(at, *args, env=None, feed=(), ok=(0,)):
    """-> what git printed in the folder `at`, handed the names `feed`. raises
    No with git's words when it exits with a code not in `ok`."""
    try:
        r = subprocess.run(owngit.argv(
            "-C", str(at), "-c", "core.safecrlf=false", "-c",
            "core.longpaths=true", *args), capture_output=True, input=b"".join(
                n.encode("utf-8", "surrogateescape") + b"\0" for n in feed),
            env=dict(owngit.env(), **(env or {})))
    except OSError as e:
        raise No("git did not start: " + str(e))
    if r.returncode not in ok:
        raise No("git failed: " + r.stderr.decode("utf-8", "replace").strip())
    return r.stdout


def text(raw):
    return raw.decode("utf-8", "surrogateescape")


def split(raw):
    return [text(n) for n in raw.split(b"\0") if n]


def is_set(top, key):
    """whether the yes-or-no setting `key` of git is on in the repo at
    `top`."""
    return git(top, "config", "--type=bool", "--get", key,
               ok=(0, 1)).strip() == b"true"


def entries(raw):
    """-> {path: (mode, object)} of what `git ls-files -s -z` printed."""
    return {name: tuple(said.split()[:2]) for said, name in (
        e.split("\t", 1) for e in split(raw))}


def opened(path):
    """-> `path` as windows opens it whatever its length."""
    path = os.path.abspath(str(path))
    return "\\\\?\\" + path if os.name == "nt" and len(path) > 200 \
        and not path.startswith("\\\\") else path


# --- what the run changed


def moved_since(shot, record):
    """-> {path from the top of the repo: whether the run had changed the file
    when it ended} of the files that are not as the run left them. a write of
    the run's own retro, which comes after its last step, is the run's."""
    last, _ = record.last_tree()
    if not last:
        return {}
    retro = factsguard.applied_in(manifest.legs(record.folder)[0])
    dirty, head = last.get("dirty") or {}, last.get("head")
    by_run = set(dirty) - set(shot.loose)
    if head and head != shot.start:
        by_run.update(split(git(shot.root, "diff", "--name-only",
                                "--no-renames", "-z", shot.start, head)))
    out = {}
    for rel in manifest.files_moved(shot.place, last, manifest.tree(
            shot.place, state.RUNS)):
        path = shot.place / rel
        if rel in retro and retro[rel] == manifest.of_file(path):
            continue
        name = path.relative_to(shot.root).as_posix()
        out[name] = dirty[name] != shot.sha_at_start(name) \
            if name in dirty and name in shot.loose \
            else name in by_run or name in shot.loose
    return out


def committed(shot):
    """-> {path: its mode and kind} of the start commit under the place."""
    return entries(git(shot.place, "ls-tree", "-r", "-z", "--full-name",
                       shot.start))


def names_of(shot, was=None):
    """-> the files of the place that may differ from the start, from the top
    of the repo: what git calls changed since the start commit, what it does
    not track, and what was loose at the start. on a disk blind to letter case
    a file the start holds goes by its name there. `was` is `committed(shot)`
    where it is known."""
    tracked = split(git(shot.place, "diff", "--no-relative", "--name-only",
                        "--no-renames", "-z", shot.start, "--", "."))
    new = [n for n in split(git(shot.place, "ls-files", "-z", "--full-name",
                                "--others", "--exclude-standard", "--", "."))
           if n not in shot.loose and not snapshot.is_litter(n)]
    known = {n.casefold(): n for n in (
        *shot.loose, *(committed(shot) if was is None else was))} \
        if is_set(shot.root, "core.ignorecase") else {}
    found = {known.get(n.casefold(), n) for n in (*tracked, *new, *shot.loose)}
    return sorted(n for n in found
                  if not shot._mine(n) and not shot.as_loose(n))


def recased(shot, was):
    """-> ["<name at the start> -> <name now>"] of the files and folders
    whose name differs by letter case alone, on a disk blind to it, where git
    sees no change."""
    if not is_set(shot.root, "core.ignorecase"):
        return []
    out, listed = [], {}
    for name in sorted({p.as_posix() for n in was for p in (
            Path(n), *Path(n).parents)} - {"."}):
        top, _, leaf = name.rpartition("/")
        if top not in listed:
            try:
                listed[top] = set(os.listdir(opened(shot.root / top)))
            except OSError:
                listed[top] = set()
        if leaf not in listed[top]:
            out += [name + " -> " + (top + "/" if top else "") + n
                    for n in listed[top] if n.casefold() == leaf.casefold()]
    return out


def ignored(shot, began):
    """-> the files git ignores that were written after `began`, a folder it
    ignores whole by its own name. folders of packages, builds and caches are
    not looked into."""
    out = []
    for name in split(git(shot.place, "ls-files", "-z", "--full-name",
                          "--others", "--ignored", "--exclude-standard",
                          "--directory", "--", ".")):
        if shot._mine(name) or snapshot.is_litter(name) or {
                *name.split("/")} & {*snapshot.SKIP_DIRS,
                                     *snapshot.TOOLING_DIRS}:
            continue
        here = shot.root / name
        found = (Path(top, f) for top, _, fs in os.walk(str(here))
                 for f in fs) if name.endswith("/") else [here]
        try:
            if any(f.lstat().st_mtime > began for f in found):
                out.append(name)
        except OSError:
            continue
    return out


def unlooked(shot, began):
    """-> the files git is told not to look at (`git update-index
    --skip-worktree` or `--assume-unchanged`) that were written after
    `began`: git shows no change of theirs."""
    out = []
    for said in split(git(shot.place, "ls-files", "-v", "-z", "--full-name",
                          "--", ".")):
        tag, name = said.split(" ", 1)
        if tag == "S" or tag.islower():
            try:
                if (shot.root / name).lstat().st_mtime > began:
                    out.append(name)
            except OSError:
                continue
    return out


def needs_loose(shot, made):
    """-> the paths of `made` that git takes only into a tree that has them as
    they were before the run, uncommitted: one the start commit does not
    hold, and one that is not in the patch by its lines around the run's."""
    found = [c for c in made if c.path in shot.loose]
    was = committed(shot) if found else {}
    return [c.path for c in found
            if c.path not in was or c.how != "M" or c.added is None]


def sorted_out(shot, record, notes, began):
    """-> ([the files the patch takes], [(why, [path])], [those of the first
    that moved since the run])."""
    since, was = moved_since(shot, record), committed(shot)
    take, own, hand, secret, nested, late = [], [], [], [], [], []
    for name in names_of(shot, was):
        if name.endswith("/") or was.get(name, ("",))[0] == GITLINK:
            nested.append(name)
        elif shot.runners(name):
            (take if notes else own).append(name)
        elif since.get(name) is False:
            hand.append(name)
        elif shot.unkept(name):
            secret.append(name)
        else:
            take.append(name)
            late += [name] if name in since else []
    return take, [(why, names) for why, names in (
        ("agentweft's own, --with-notes takes " + (
            "it" if len(own) == 1 else "them") + " in", own),
        ("changed after the run ended, and not by it", hand),
        ("it may hold a secret, so its text at the start was not kept to"
         " compare with", secret),
        ("a repo inside the place", nested),
        ("renamed by letter case alone, which git does not see on this disk,"
         " so rename it by hand", recased(shot, was)),
        ("git ignores it, and it was written since the run started",
         ignored(shot, began)),
        ("git is told not to look at it, and it was written since the run"
         " started", unlooked(shot, began))) if names], late


def trees(shot, names, tmp):
    """-> (git over an index and an object folder of its own in `tmp`, the
    start tree, the end tree): the start commit with what was loose laid over
    it, and the same with each of `names` as it is now."""
    def path_of(*what):
        return text(git(shot.root, "rev-parse", *what)).strip()

    def aside(*args, feed=()):
        return git(shot.root, *args, env=env, feed=feed)

    def held():
        return entries(aside("ls-files", "-s", "-z", "--full-name"))

    def put(found):
        aside("update-index", "-z", "--replace", "--index-info", feed=(
            mode + " " + sha + "\t" + n for n, (mode, sha) in found.items()))

    # as `git add` does, this looks at the index before it changes the line
    # ends of a file
    add = "update-index", "-z", "--add", "--remove", "--replace", "--stdin"
    loose, laid = tmp / "loose", [n for n in names if n in shot.loose]
    loose.mkdir()
    (tmp / "objects").mkdir()
    env = {"GIT_INDEX_FILE": str(tmp / "index"),
           "GIT_OBJECT_DIRECTORY": str(tmp / "objects"),
           "GIT_ALTERNATE_OBJECT_DIRECTORIES": path_of(
               "--path-format=absolute", "--git-path", "objects")}
    aside("read-tree", shot.start)
    was = held()
    folders = [n for n in names if (shot.root / n).is_dir()
               and not (shot.root / n).is_symlink()]
    aside("update-index", "-z", "--force-remove", "--stdin", feed=folders)
    aside(*add, feed=(n for n in names if n not in folders))
    now = held()
    if not is_set(shot.root, "core.filemode"):
        # the place's own index alone holds the mode there
        own = entries(git(shot.root, "ls-files", "-s", "-z"))
        put({n: (own[n][0], now[n][1]) for n in names
             if n in now and n in own})
    now, end = held(), text(aside("write-tree")).strip()
    aside("read-tree", shot.start)
    for n in laid:
        data = shot.before(n)
        if data is not None:
            path = opened(loose / n)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
    aside("--git-dir=" + path_of("--absolute-git-dir"),
          "--work-tree=" + str(loose), *add, feed=laid)
    # the copy says nothing of the mode the file had
    put({n: ((was.get(n) or now.get(n) or e)[0], e[1])
         for n, e in held().items() if n in shot.loose})
    return aside, text(aside("write-tree")).strip(), end


HEAD = re.compile(rb"^diff --git ", re.M)


def changes(shot, names):
    """-> [Change] for each of `names` that is not as it was."""
    if not names:
        return []
    with tempfile.TemporaryDirectory(prefix="agentweft-patch-",
                                     ignore_cleanup_errors=True) as tmp:
        aside, start, end = trees(shot, names, Path(tmp))

        def diff(*how):
            return aside("diff-tree", "-r", "--no-renames", "--no-ext-diff",
                         "--no-textconv", *how, start, end)

        raw = split(diff("--raw", "-z", "--no-abbrev"))
        lines = {path: (added, gone) for added, gone, path in (
            e.split("\t", 2) for e in split(diff("--numstat", "-z")))}
        whole = diff("-p", "-U3", "--binary", "--full-index", "--no-color",
                     "--src-prefix=a/", "--dst-prefix=b/")
    at = [m.start() for m in HEAD.finditer(whole)] + [len(whole)]
    parts = [whole[a:b] for a, b in zip(at, at[1:])]
    out = []
    for said, path in zip(raw[::2], raw[1::2]):
        old, new, _, _, how = said.lstrip(":").split()
        # git writes a file that became a link, or the other way, as two
        taken = 2 if how == "T" else 1
        part, parts = b"".join(parts[:taken]), parts[taken:]
        added, gone = (None if n == "-" else int(n) for n in lines[path])
        out.append(Change(how, path, part, added, gone, *(
            m if m.strip("0") else None for m in (old, new))))
    return out


def says_secret(shot, c):
    """whether the change `c` takes along what may be a secret
    (`snapshot.may_hold_secret`): by its lines, or, for a binary file, by its
    name alone."""
    lines = [] if c.added is None else c.part[c.part.find(b"\n@@ ") + 1:][
        :snapshot.SETTINGS_MOST].split(b"\n")
    return snapshot.may_hold_secret(shot.root, c.path, b"\n".join(
        l[1:] for l in lines if l[:1] in (b"+", b"-", b" ")))


def the_start(run):
    """-> (the Snapshot the run began with, its newest leg's record, when it
    began). raises No where no patch can be made from them."""
    folders = events.legs_of(run)
    record = manifest.load(folders[-1])
    shot = next((s for s in map(snapshot.load, reversed(folders))
                 if s is not None), None)
    if shot is None:
        raise No(run + " kept no start to compare its place with: a flow"
                 " keeps one when its steps say what they write (writes:)")
    if not shot.place.is_dir():
        made = [p for p in (f / FILE for f in reversed(folders))
                if p.is_file()]
        raise No("the place " + shot.place.as_posix() + " is gone" + (
            ". the patch made of it before is " + made[0].resolve().as_posix()
            if made else ", and no patch was made of it before"))
    if shot.start is None:
        raise No("no patch of " + shot.place.as_posix() + ": "
                 + (shot.why or "the run kept no start commit"))
    return shot, record, min(p.stat().st_mtime for p in (
        f / snapshot.FILE for f in folders) if p.is_file())


# --- the command


def valued(argv, flag):
    """take `flag` and its value out of `argv`. -> the value, None without
    the flag, "" where no value follows it."""
    if flag not in argv:
        return None
    at = argv.index(flag)
    value = [w for w in argv[at + 1:at + 2] if not w.startswith("-")]
    del argv[at:at + 1 + len(value)]
    return "".join(value)


def out_of(said, shot, folder):
    """-> the path the patch is written to."""
    if said is None:
        return (folder / FILE).resolve()
    path = Path(said).resolve()
    if shot.place in path.parents:
        raise No("--out " + said + " is inside the place, where the next patch"
                 " would hold it")
    if path.is_file():
        with open(path, "rb") as f:
            if not HEAD.match(f.read(16)):
                raise No("--out " + said + " is there already and is no patch,"
                         " so it is not written over: name another file")
    return path


# what bash or PowerShell still reads between double quotes, and what ends a
# single quoted word in one of them: PowerShell takes the curly quotes as quotes
READ_IN_DOUBLE = set('"$`\\!\u201c\u201d\u201e')
ENDS_SINGLE = set("'\u2018\u2019\u201a\u201b")
BY_HAND = "<file>"


def quoted(name):
    """-> the path `name` as one word of bash and of PowerShell alike,
    BY_HAND for one that no one pair of quotes carries in both."""
    if not READ_IN_DOUBLE & set(name):
        return '"' + name + '"'
    return BY_HAND if ENDS_SINGLE & set(name) else "'" + name + "'"


def way_in(file):
    """-> the git command that takes the patch `file` into another tree."""
    return "  git -C <tree> apply " + quoted(file.as_posix())


def patched(run, said, notes):
    """-> (the lines of the command on `run`, the patch's file, None when
    there is nothing to hold)."""
    found = door.status(run)
    if found is None:
        raise No("no run called " + run)
    if found["status"] == taskstate.WORKING and \
            found.get("alive") is not False:
        raise No(run + " is still working, so its change is not whole:"
                 " agentweft status " + run + " says when it has ended")
    so_far = " so far, while it waits on an answer," \
        if found["status"] == taskstate.INPUT else ""
    shot, record, began = the_start(run)
    place = shot.place.resolve()
    for at, (other, doing) in door.holds().items():
        if doing == taskstate.WORKING and (
                at == place or at in place.parents or place in at.parents):
            raise No(other + " works in " + place.as_posix() + " now")
    names, left, late = sorted_out(shot, record, notes, began)
    file, made = out_of(said, shot, record.folder), changes(shot, names)
    many, secret = len(made), [c.path for c in made if says_secret(shot, c)]
    beside = [name + " has changed since the run ended, and is in the patch as"
              " it is now" for name in late] + [
        "left out (" + why + "): " + ", ".join(names) for why, names in left
        ] + ["in the patch as it stands, since hidden it would not apply, is"
             " what may be a secret: " + ", ".join(secret)] * bool(secret)
    loose = needs_loose(shot, made)
    beside += ["uncommitted when the run started, so a tree without them as"
               " they were then refuses the whole patch: "
               + ", ".join(loose)] * bool(loose)
    if not made:
        return [run + so_far + " changed nothing in " + place.as_posix()
                + " that a patch can hold"] + beside, None
    try:
        file.write_bytes(b"".join(c.part for c in made))
    except OSError as e:
        raise No("cannot write " + file.as_posix() + ": "
                 + (e.strerror or str(e)))
    return [run + so_far + " changed " + str(many) + " file"
            + "s" * (many != 1) + ", as one patch: " + file.as_posix()] + [
        "  " + c.how + " " + c.path + (
            "  binary" if c.added is None
            else "  +%d -%d" % (c.added, c.gone)) + (
                "  mode " + c.now if c.was and c.now and c.was != c.now
                else "") for c in made] + beside + [
        "to take it into another tree, the top folder of that tree, the one"
        " that holds .git, put for <tree>:",
        way_in(file)] + [
        "with the patch's path above, quoted by hand for the shell, put for "
        + BY_HAND + "."] * way_in(file).endswith(BY_HAND) + [
        "it stages nothing, and changes nothing when a hunk does not fit.",
        "close what holds these files open first: git on windows stops half"
        " way at one, with files deleted.",
        "--check in front of the file tries it without writing, but sees no"
        " file held open."], file


def cmd_patch():
    """agentweft patch <run> [--out <file>] [--with-notes]"""
    run, argv = doorcli.the_run(USAGE), sys.argv[3:]
    if run is None:
        return 1
    out, old = valued(argv, "--out"), valued(argv, "--apply")
    stray = [w for w in argv if w != "--with-notes"]
    try:
        if stray:
            raise No(stray[0] + " is not read here. usage: agentweft " + USAGE)
        if out == "":
            raise No("--out needs a file")
        lines, file = patched(run, out, "--with-notes" in argv)
    except No as e:
        print(str(e))
        return 1
    print("\n".join(lines) if old is None or not file else way_in(file))
    return 0 if old is None else 1
