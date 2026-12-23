"""the files in a place that brief a model before the prompt does.

a model cli started in a directory can take what it finds there as
instructions or as its own config: a CLAUDE.md or AGENTS.md at any depth, the `.claude/`
directory, a `.mcp.json`. a step that writes one of those has written the
next step's instructions, and nothing in the prompt says so.

so the run takes a digest of them when it starts and compares before each step
that starts a model there. what is in the place at the start is what the person
pointed the run at; what turns up later came from a step.

a `claude` step loads the person's own settings only (`--setting-sources
user`): a place's settings files, hooks and `.mcp.json` start programs, and a
repo is not the person. so the cli no longer reads the place's instruction
files either, and the run hands the ones it read itself, as text: the root
CLAUDE.md, `.claude/CLAUDE.md` and every `.md` under `.claude/rules/`, as they
read when the run started (`handed`, `text`), in one file under the run's own
folder that every `claude` step is passed. the cli also expanded an import
line there (`@AGENTS.md`), so the run hands the file it names too, when that
is a file of the place that git tracks and that is not one that may hold a
secret (`reached`, `held_back`). the run's record keeps the digest
and that text (`kept`), and a leg that picks the run up takes them from there
(`carried`), never from the place as it is then.
"""
import hashlib
import os
import posixpath
import re
import stat
from pathlib import Path

from agentweft.guardrails import shellwrite

NAMES = ("claude.md", "claude.local.md", "agents.md", ".mcp.json")

FIRST = ("claude.md", ".claude/claude.md")
RULES = ".claude/rules/"
FOLDER = "brief"
FILE = "place.md"
HEAD = "the place's instruction files, as they read when the run started."
UNREAD = "unreadable: "

IMPORT = re.compile(r"^ {0,3}(?:[-*+] +)?@(\S+)\s*$")
FENCE = re.compile(r"^ {0,3}(`{3,}(?!.*`)|~{3,})(.*)$")
# windows gives a link's target with `\\?\` before its drive
DEVICE = re.compile(r"^//[?.]/(?=[A-Za-z]:/)")
HOPS = 4
LINKS = 40
LEFT = "(not imported, left as written: {})\n"
OUTSIDE = "outside the place"
MISSING = "no such file in the place"
FAR = "past " + str(HOPS) + " hops"
SECRET = "it may hold a secret"
UNTRACKED = "git does not track it"


def watched(rel):
    parts = rel.split("/")
    # lower() because the place may be on a filesystem that does not care
    # about case, and the cli finds claude.md there as readily as CLAUDE.md
    return ".claude" in parts[:-1] or parts[-1].lower() in NAMES


def import_lines(text):
    """-> [the path an import line names, as written], in order: `@<path>` on
    a line of its own, a list bullet before it allowed. a line in a code
    fence, an indented block or an html comment is none, and neither is a
    `@` in backticks or inside a sentence."""
    out, fence, comment = [], "", False
    for line in text.lstrip("\ufeff").split("\n"):
        if comment:
            comment = "-->" not in line
            continue
        m = FENCE.match(line)
        if fence:
            if m and m.group(1).startswith(fence) and not m.group(2).strip():
                fence = ""
            continue
        if m:
            fence = m.group(1)
            continue
        if "<!--" in line:
            comment = "-->" not in line.split("<!--")[-1]
            continue
        m = IMPORT.match(line)
        if m:
            out.append(m.group(1))
    return out


def target_of(place, rel, said):
    """-> (the path from the place of the file `said` names in the file
    `rel`, "") or (None, why it is not imported). each link on the way is
    read, never followed by the system, so one that leads out of the place,
    onto a share above all, is refused before anything asks for it."""
    home = shellwrite.share_of(place)
    folder = posixpath.dirname(place.replace("\\", "/") + "/" + rel)
    for _ in range(LINKS):
        said = said.replace("\\", "/")
        if said.startswith("~") or \
                shellwrite.share_of(said) not in ("", home):
            return None, OUTSIDE
        said = shellwrite.as_written(DEVICE.sub("", said), folder)
        root, below = shellwrite.within(said, [place])
        if root is None:
            return None, OUTSIDE
        parts = below.split("/")
        for n in range(1, len(parts) + 1):
            at = posixpath.join(root.replace("\\", "/"), *parts[:n])
            try:
                st = shellwrite.what_is(at)
                if st is None:
                    return None, MISSING
                if shellwrite.is_link(st):
                    said = posixpath.join(os.readlink(at), *parts[n:])
                    folder = posixpath.dirname(at)
                    break
            except (OSError, ValueError):
                return None, MISSING
        else:
            return (below, "") if stat.S_ISREG(st.st_mode) else (None, MISSING)
    return None, MISSING


def on_disk(place, rel):
    """-> the path `rel` as the file system names it. windows opens a file by
    another case, a dot or a space after its name and a short 8.3 name, and
    none of those is the name to judge it by."""
    whole = os.path.realpath(os.path.join(place, rel))
    return shellwrite.within(whole.replace("\\", "/"), [place])[1] or rel


def held_back(place, rel, loose):
    """-> why the file `rel`, a path from the place that no link is left on,
    is not handed, "" when it is: it may hold a secret by its name or by a
    token in it, or git does not track it. `loose` holds what git does not
    track there (`brief.untracked`), read the first time it is asked."""
    from agentweft.guardrails import factsguard
    from agentweft.runner import brief

    file, _, stream = rel.partition(":") if os.name == "nt" else (rel, "", "")
    if brief.names_secret(file):
        return SECRET
    if stream:
        return MISSING
    if not loose:
        loose.append(brief.untracked(place))
    target = Path(place, rel).resolve()
    if not brief.tracked(target, loose[0]):
        return UNTRACKED
    try:
        said = target.read_bytes().decode("utf-8", "replace")
    except OSError:
        return ""
    return SECRET if any(
        not said[max(0, m.start() - 1):m.start()].isalnum()
        for m in factsguard.TOKEN.finditer(said)) else ""


def reached(where, briefed):
    """-> [(path from the place, its bytes or None, [the line's path as
    written, why it is not imported])] for the instruction files of `briefed`
    a `claude` step is handed, then the files their import lines name, the
    nearest hop first and each file once."""
    place = os.path.abspath(str(where))
    first = [r for name in FIRST for r in sorted(briefed)
             if r.lower() == name]
    rules = sorted(r for r in briefed
                   if r.startswith(RULES) and r.lower().endswith(".md"))
    spelt = dict((os.path.normcase(r), r) for r in briefed)
    queue = [(r, 0) for r in first + rules]
    seen = set(os.path.normcase(r) for r, _ in queue)
    loose = []
    out = []
    for rel, hop in queue:
        try:
            raw = (Path(place) / rel).read_bytes()
        except OSError:
            raw = None
        left = []
        out.append((rel, raw, left))
        for said in import_lines((raw or b"").decode("utf-8", "replace")):
            to, why = target_of(place, rel, said)
            if to is not None:
                to = on_disk(place, to)
                if os.path.normcase(to) in seen:
                    continue
                why = held_back(place, to, loose) or (
                    FAR if hop == HOPS else "")
                to = None if why else to
            if to is None:
                if [said, why] not in left:
                    left.append([said, why])
                continue
            seen.add(os.path.normcase(to))
            queue.append((spelt.get(os.path.normcase(to), to), hop + 1))
    return out


def digest(where):
    """-> {path relative to the place: sha256 of what is in it}, the files
    the handed ones import (`reached`) included."""
    root = Path(where)
    out = {}
    for top, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in files:
            p = Path(top) / name
            rel = p.relative_to(root).as_posix()
            if not watched(rel):
                continue
            try:
                out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
            except OSError:
                out[rel] = "unreadable"
    for rel, raw, _ in reached(root, out):
        if rel not in out:
            out[rel] = "unreadable" if raw is None else \
                hashlib.sha256(raw).hexdigest()
    return out


def changed(before, after):
    """-> the instruction files (`watched`) written, edited or removed
    between the two, sorted. a file that is in the digest only because one
    of them imports it may be a step's to edit, a README for one, and what
    every step is handed of it is the start's either way."""
    return sorted(p for p in set(before) | set(after)
                  if watched(p) and before.get(p) != after.get(p))


def handed(where, briefed):
    """-> [(path relative to the place, its text, None when it could not be
    read)] for the instruction files `digest` found that a `claude` step is
    handed: CLAUDE.md, then `.claude/CLAUDE.md`, then the rules by path, then
    what their import lines name (`reached`), each import left as written
    said on one line under its file. a file whose bytes are no longer the
    ones the digest hashed counts as not read: what is handed is what the run
    started on."""
    out = []
    for rel, raw, left in reached(where, briefed):
        if raw is None or hashlib.sha256(raw).hexdigest() != briefed.get(rel):
            out.append((rel, None))
            continue
        said = raw.decode("utf-8", "replace")
        if left:
            said = said.rstrip("\r\n") + "\n\n" + LEFT.format(
                "; ".join("@" + path + " - " + why for path, why in left))
        out.append((rel, said))
    return out


def kept(briefed, files):
    """-> what the run's record keeps of its first start: the digest and the
    text handed, so a leg that picks it up hands the same (`carried`)."""
    return {"digest": dict(briefed),
            "files": [[rel, said] for rel, said in files]}


def carried(said):
    """-> (the digest, the files handed, "") a record kept (`kept`); (None,
    None, "") for a record that kept none, written before it was kept; ({},
    [], why) for one that cannot be read: nothing is handed and every
    instruction file in the place counts as changed."""
    if said is None:
        return None, None, ""
    try:
        digest, files = said["digest"], said["files"]
        if not isinstance(digest, dict) or not all(
                isinstance(k, str) and isinstance(v, str)
                for k, v in digest.items()):
            raise ValueError("its digest is not in the form written")
        if not isinstance(files, list) or not all(
                isinstance(f, list) and len(f) == 2 and isinstance(f[0], str)
                and (f[1] is None or isinstance(f[1], str)) for f in files):
            raise ValueError("its files are not in the form written")
    except (KeyError, TypeError, ValueError) as e:
        return {}, [], ("the brief the run started on could not be read ("
                        + str(e) + "), so nothing is handed and every"
                        " instruction file in the place counts as changed")
    return dict(digest), [(rel, text) for rel, text in files], ""


def text(files):
    """-> the brief a `claude` step is passed, each file under its path."""
    out = [HEAD]
    for rel, said in files:
        out.append("## " + rel)
        out.append(UNREAD + rel if said is None else said.rstrip("\n"))
    return "\n\n".join(out) + "\n"


def write(folder, files):
    """-> the brief file written under the run's `folder`, None when there is
    nothing to hand."""
    if not files:
        return None
    path = Path(folder) / FOLDER / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text(files).encode("utf-8"))
    return path
