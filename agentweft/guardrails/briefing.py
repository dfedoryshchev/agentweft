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
import json
import os
import posixpath
import re
import stat
import unicodedata
from pathlib import Path

from agentweft.guardrails import shellwrite

NAMES = ("claude.md", "claude.local.md", "agents.md", ".mcp.json")

FIRST = ("claude.md", ".claude/claude.md")
RULES = ".claude/rules/"
FOLDER = "brief"
FILE = "place.md"
HEAD = "the place's instruction files, as they read when the run started."
UNREAD = "unreadable: "

IMPORT = re.compile(r"^ {0,3}([-*+] +)?@(\S+)\s*$")
# a fence may sit in a list item, on its bullet or indented under it
FENCE = re.compile(r"^\s*(?:(?:[-*+]|\d{1,9}[.)])\s+)*(`{3,}(?!.*`)|~{3,})")
CODE = re.compile(r"(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)")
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
# the characters every import together may add, about 10k tokens: the longest
# AGENTS.md of a public repo read for this is just under it, and past it the
# text rides on every step
CAP = 40000
FULL = "imports may add " + str(CAP) + " characters in all"
CUT = "past its first {} characters, since " + FULL
SINCE = " changed in the place since, and below as they read then: {}."


def watched(rel):
    parts = rel.split("/")
    # lower() because the place may be on a filesystem that does not care
    # about case, and the cli finds claude.md there as readily as CLAUDE.md
    return ".claude" in [p.lower() for p in parts[:-1]] \
        or parts[-1].lower() in NAMES


def import_lines(text):
    """-> [(the path an import line names, as written, whether it is an item
    of a list)], in order: `@<path>` on a line of its own, a list bullet
    before it allowed. a line in a code fence, an indented block or an html
    comment is none, and neither is a `@` in backticks or inside a sentence.
    a `<!--` in a fence or in backticks opens no comment."""
    out, fence, comment = [], "", False
    for line in text.lstrip("\ufeff").split("\n"):
        if comment:
            comment = "-->" not in line
            continue
        if fence:
            said = line.strip()
            if said.startswith(fence) and not said.strip(fence[0]):
                fence = ""
            continue
        m = FENCE.match(line)
        if m:
            fence = m.group(1)
            continue
        plain = CODE.sub("", line)
        if "<!--" in plain:
            comment = "-->" not in plain.split("<!--")[-1]
            continue
        m = IMPORT.match(line)
        if m:
            out.append((m.group(2), bool(m.group(1))))
    return out


def names_a_person(place, rel, said):
    """whether a list item's `@alice` that leads to nothing is a name, not a
    path: no slash and no dot in it, and nothing there by that name."""
    return not any(c in said for c in "/\\.") and not os.path.lexists(
        os.path.join(place, os.path.dirname(rel), said))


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
    none of those is the name to judge it by. macos opens one by another
    case or accent form too, and `realpath` leaves it as it was typed there,
    so each part is read off its folder (`listed_as`)."""
    whole = os.path.realpath(os.path.join(place, rel))
    rel = shellwrite.within(whole.replace("\\", "/"), [place])[1] or rel
    at, out = place, []
    for part in rel.split("/"):
        out.append(listed_as(at, part))
        at = os.path.join(at, out[-1])
    return "/".join(out)


def listed_as(folder, name):
    """-> the name `folder` lists for the file that `name` opens there,
    `name` itself when it is listed or nothing listed is that file."""
    def plain(said):
        return unicodedata.normalize("NFC", said).casefold()

    try:
        names = os.listdir(folder)
        if name in names:
            return name
        for other in names:
            if plain(other) == plain(name) and os.path.samestat(
                    os.lstat(os.path.join(folder, other)),
                    os.lstat(os.path.join(folder, name))):
                return other
    except (OSError, ValueError):
        pass
    return name


def held_back(place, rel, loose):
    """-> why the file `rel`, a path from the place that no link is left on,
    is not handed, "" when it is: it may hold a secret by its name, or git
    does not track it. `loose` holds what git does not track there
    (`brief.untracked`), read the first time it is asked."""
    from agentweft.runner import brief

    file, _, stream = rel.partition(":") if os.name == "nt" else (rel, "", "")
    if brief.names_secret(file):
        return SECRET
    if stream:
        return MISSING
    if not loose:
        loose.append(brief.untracked(place))
    return "" if brief.tracked(Path(place, rel).resolve(), loose[0]) \
        else UNTRACKED


def leads_to_secret(place, rel):
    """whether the file `rel` is a link to one that may hold a secret by its
    name, in the place or out of it: such an instruction file counts as not
    read."""
    from agentweft.runner import brief

    at = os.path.join(place, rel)
    if not os.path.islink(at):
        return False
    whole = os.path.realpath(at).replace("\\", "/")
    return brief.names_secret(
        shellwrite.within(whole, [os.path.realpath(place)])[1] or whole)


def holds_token(said):
    """whether text holds a token of a known shape (`factsguard.TOKEN`), not
    a word that only ends like the start of one."""
    from agentweft.guardrails import factsguard

    return any(not said[max(0, m.start() - 1):m.start()].isalnum()
               for m in factsguard.TOKEN.finditer(said))


# a login in a connection string: `Server=db;Password=...` on one line, or the
# user part of a database's or a queue's URL
LOGIN = re.compile(r"(?<![\w.$@-])(?:password|pwd|accountkey|sharedaccesskey)"
                   r"([ \t]{0,3})=(?!=)([ \t]{0,3})", re.I)
LOGIN_URL = re.compile(
    r"(?<![a-z0-9])(?:postgres(?:ql)?|mysql|mariadb|mongodb|rediss?|amqps?|mssql"
    r"|sqlserver)(?:\+\w{1,20})?://[^\s:@/\"'`<>]{0,100}:([^\s@/\"'`]{1,200})@",
    re.I)
VALUE = re.compile(r"(?:(['\"])(?![\s+])([^'\"\n]{1,200})\1|([^;\"'\r\n]{0,200}))"
                   r"(;\s{0,3}[a-z][\w .]{0,40}=(?!=))?", re.I)
# what a template writes where the password goes
FILLED_IN = re.compile(r"(?:\{.*|\$[({].*|\$[A-Z_][A-Z0-9_]*|%[A-Za-z_]+%|%[sdr]"
                       r"|#\{.*|<.*|&lt.*|\[.*\]|\*+|x{3,}|\.{3,})\\?")
NEAR = 300


def holds_connection(said):
    """whether text holds a connection string with its password written out,
    and not a name or a gap where the password goes. a statement of code that
    sets a variable called password is none: where spaces stand around the
    `=`, the pair has to be inside a quoted string."""
    # a file of many megabytes is read here too, and the patterns are slow
    low = said.lower()
    if "://" in low and any(not FILLED_IN.fullmatch(m.group(1))
                            for m in LOGIN_URL.finditer(said)):
        return True
    if not any(w in low for w in ("password", "pwd", "accountkey",
                                  "sharedaccesskey")):
        return False
    for m in LOGIN.finditer(said):
        before = said[max(0, m.start() - NEAR):m.start()].rsplit("\n", 1)[-1]
        if (m.group(1) or m.group(2)) and not (
                before.count('"') % 2 or before.count("'") % 2):
            continue
        v = VALUE.match(said, m.end(), m.end() + NEAR)
        value = (v.group(2) or v.group(3) or "").strip()
        if not value or FILLED_IN.fullmatch(value):
            continue
        pair = before.rstrip()
        if v.group(4) or "jdbc:" in before.lower() or (
                pair.endswith(";") and "=" in pair[:-1].rsplit(";", 1)[-1]):
            return True
    return False


def read_of(path, most=None):
    """-> (sha256 of the file, its text or its first `most` characters,
    whether that is all of it), (None, "", True) for one not read. a device
    a link leads to may have no end, so it is not opened."""
    h = hashlib.sha256()
    if not os.path.isfile(path):
        return None, "", True
    try:
        with open(path, "rb") as f:
            # no character takes more than 4 bytes
            head = f.read(-1 if most is None else 4 * most + 4)
            h.update(head)
            for more in iter(lambda: f.read(1 << 20), b""):
                h.update(more)
    except OSError:
        return None, "", True
    said = head.decode("utf-8", "replace")
    if most is None or len(said) <= most:
        return h.hexdigest(), said, True
    return h.hexdigest(), said[:most], False


def reached(where, briefed):
    """-> [(path from the place, its sha256 or None, its text, [the line's
    path as written, why it is not imported])] for the instruction files of
    `briefed` a `claude` step is handed, then the files their import lines
    name, the nearest hop first and each file once, until they add CAP
    characters: the one that goes past it is cut at a line's end. a link to
    a secret is not read (`leads_to_secret`)."""
    place = os.path.abspath(str(where))
    first = [r for name in FIRST for r in sorted(briefed)
             if r.lower() == name]
    rules = sorted(r for r in briefed
                   if r.startswith(RULES) and r.lower().endswith(".md"))
    spelt = dict((os.path.normcase(r), r) for r in briefed)
    queue = [(r, 0, "", None) for r in first + rules]
    seen = set(os.path.normcase(r) for r, _, _, _ in queue)
    loose = []
    room = CAP
    out = []
    for rel, hop, by, whose in queue:
        if hop and not room:
            whose.append([by, FULL])
            continue
        sha, text, whole = (None, "", True) if leads_to_secret(place, rel) \
            else read_of(Path(place) / rel, room if hop else None)
        if hop:
            if holds_token(text):
                whose.append([by, SECRET])
                continue
            if not whole:
                text = text[:text.rfind("\n") + 1] or text
                whose.append([by, CUT.format(len(text))])
            room = room - len(text) if whole else 0
        left = []
        out.append((rel, sha, text, left))
        for said, item in import_lines(text):
            to, why = target_of(place, rel, said)
            if to is not None:
                to = on_disk(place, to)
                if os.path.normcase(to) in seen:
                    continue
                why = held_back(place, to, loose) or (
                    FAR if hop == HOPS else "")
                to = None if why else to
            if to is None:
                if [said, why] not in left and not (
                        item and why == MISSING
                        and names_a_person(place, rel, said)):
                    left.append([said, why])
                continue
            seen.add(os.path.normcase(to))
            queue.append((spelt.get(os.path.normcase(to), to), hop + 1, said,
                          left))
    return out


# the file the client writes the person's "don't ask again" to
CLIENTS = ".claude/settings.local.json"


def is_clients(rel):
    return ("/" + rel.lower()).endswith("/" + CLIENTS)


def once(pairs):
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("a key stands twice")
    return out


def other_half(raw):
    """-> sha256 of what the client's settings `raw` say beside the leave to
    use agentweft's own tools, each named whole in `permissions.allow`; None
    for text that does not read as settings, a key given twice included. a
    file that says nothing else reads as no file does."""
    from agentweft.clients.claude_code import guard

    own = [name + tool for name in guard.OWN for tool in guard.TOOLS]
    try:
        said = json.loads(raw.decode("utf-8"), object_pairs_hook=once)
    except (ValueError, RecursionError):
        return None
    if not isinstance(said, dict):
        return None
    leave = said.get("permissions")
    if isinstance(leave, dict) and isinstance(leave.get("allow"), list):
        leave["allow"] = [a for a in leave["allow"] if a not in own]
        if not leave["allow"]:
            del leave["allow"]
        if not leave:
            del said["permissions"]
    return hashlib.sha256(json.dumps(said, sort_keys=True).encode(
        "utf-8")).hexdigest()


def leave_only(rel, before, after):
    """whether the file `rel`, not the same in the two digests, is the
    client's own and differs by the leave to use agentweft's tools alone."""
    halves = [d[rel].partition(" ")[2] if rel in d else other_half(b"{}")
              for d in (before, after)]
    return is_clients(rel) and all(halves) and halves[0] == halves[1]


def sha_in(digested, rel):
    """-> the sha256 of the whole of `rel` in a digest, None for a file that
    is not in it."""
    return digested[rel].partition(" ")[0] if rel in digested else None


def let_pass(before, after):
    """-> a line for the handoff on each file `leave_only` let pass."""
    return ["- " + rel + " changed while the run was going, by the leave to"
            " use agentweft's own tools alone, so the run went on: a client"
            " writes that when its operator picks \"don't ask again\". no"
            " `claude` step loads that file; who wrote it is not known"
            for rel in sorted(set(before) | set(after))
            if sha_in(before, rel) != sha_in(after, rel)
            and leave_only(rel, before, after)]


def digest(where):
    """-> {path relative to the place: sha256 of what is in it}, the files
    the handed ones import (`reached`) included. the client's settings file
    has a space and its `other_half` after its own sha, when it reads as
    settings and is no link, whose file can change with no change here. a link
    to a folder is held by where it points, under its path and a `/`."""
    root = Path(where)
    out = {}
    for top, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in dirs:
            p = Path(top) / name
            rel = p.relative_to(root).as_posix() + "/"
            # `os.walk` goes into no link, so nothing in it is hashed below
            if watched(rel) and os.path.islink(p):
                try:
                    out[rel] = hashlib.sha256(os.fsencode(
                        os.readlink(p))).hexdigest()
                except OSError:
                    out[rel] = "unreadable"
        for name in files:
            p = Path(top) / name
            rel = p.relative_to(root).as_posix()
            if not watched(rel):
                continue
            out[rel] = "unreadable"
            try:
                if p.is_file():
                    raw = p.read_bytes()
                    out[rel] = hashlib.sha256(raw).hexdigest()
                    if is_clients(rel) and not os.path.islink(p):
                        out[rel] = " ".join(filter(None, (
                            out[rel], other_half(raw))))
            except OSError:
                pass
    for rel, sha, _, _ in reached(root, out):
        if rel not in out:
            out[rel] = sha or "unreadable"
    return out


def changed(before, after):
    """-> the instruction files (`watched`) written, edited or removed
    between the two, sorted. a file that is in the digest only because one
    of them imports it may be a step's to edit, a README for one, and what
    every step is handed of it is the start's either way. the client's own
    settings file counts for anything but the leave to use agentweft's tools
    (`leave_only`)."""
    return sorted(p for p in set(before) | set(after)
                  if watched(p) and sha_in(before, p) != sha_in(after, p)
                  and not leave_only(p, before, after))


def handed(where, briefed):
    """-> [(path relative to the place, its text, None when it could not be
    read)] for the instruction files `digest` found that a `claude` step is
    handed: CLAUDE.md, then `.claude/CLAUDE.md`, then the rules by path, then
    what their import lines name (`reached`), each import left as written
    said on one line under its file. a file whose bytes are no longer the
    ones the digest hashed counts as not read: what is handed is what the run
    started on."""
    out = []
    for rel, sha, said, left in reached(where, briefed):
        if sha is None or sha != sha_in(briefed, rel):
            out.append((rel, None))
            continue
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


def text(files, moved=()):
    """-> the brief a `claude` step is passed, each file under its path, the
    ones in `moved` named in its first line."""
    out = [HEAD + (SINCE.format(", ".join(moved)) if moved else "")]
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


def since(folder, where, briefed, files):
    """-> the files handed that are not in the place as the run started on
    them, once the brief under `folder` names them: a step may edit an
    imported README, and the next one is handed the start's text of it. a
    step is refused on a `watched` one, so those are not read here."""
    from agentweft.runner.manifest import written_whole

    path = Path(folder) / FOLDER / FILE
    moved = [rel for rel, said in files or () if said is not None
             and not watched(rel)
             and read_of(Path(where) / rel, 0)[0] != briefed.get(rel)]
    now = text(files or (), moved).encode("utf-8")
    if path.is_file() and path.read_bytes() != now:
        written_whole(path, now)
    return moved
