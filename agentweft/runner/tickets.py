"""a defect found beside the request, kept as a ticket: a small task spec.

the runner writes it itself once a run got through, from what a step found
and what the tree holds, so it is there whether or not a retro runs. it lives
in the project's facts store under a kind of its own: held to no length and
to no one file, counted under a cap of its own, and handed to no step by the
files it names. a run takes one up only when it is started on it: a task that
is a ticket's number alone is that ticket's text.
"""
import hashlib
import re
from pathlib import Path

from agentweft.guardrails.snapshot import is_test
from agentweft.orchestrate import facts

from . import besides

MOST = 5
REACH = 6
BIGGEST = 200000
ALONE = re.compile(r"^\s*(?:ticket\s+)?F-(\d{1,9})\s*\.?\s*$", re.I)
OPENS = re.compile(r"^ticket (F-\d+): ")
STANDS, WROTE = "its ticket already stands", "ticket"
OVER = ("no ticket: a run writes " + str(MOST) + " at most, and this one is"
        " past them")
WHEN_DONE = "its ticket is written when the run gets through"
OFF = "no ticket: this flow keeps no facts"


def flat(text):
    return " ".join((text or "").split())


def line_at(root, cite):
    """-> the text of `cite`, `<file>:<line>`, in the tree as it is, "" when
    there is no such line."""
    rel, _, n = cite.rpartition(":")
    try:
        lines = (Path(root) / rel).read_text(encoding="utf-8").split("\n")
    except (OSError, ValueError):
        return ""
    return flat(lines[int(n) - 1]) if n.isdigit() \
        and 0 < int(n) <= len(lines) else ""


def mark(parts):
    return hashlib.sha1("\n".join(parts).encode(
        "utf-8", "surrogatepass")).hexdigest()[:12]


def key_of(found, root):
    """-> (what the defect's lines are known by, what its spec lines are):
    each file with its line's words, so a line that moved is known again; a
    defect that cites no code line is known by its own words."""
    at = sorted(set(s for _, s in found.get("placed") or ()))
    now = dict((s, a) for a, s in found.get("placed") or ())
    code = [c.rpartition(":")[0] + " " + (line_at(root, now[c]) or c)
            for c in at] or [flat(found["defect"]).lower()]
    rules = [r.rpartition(":")[0] + " " + (line_at(root, r) or r)
             for r in sorted(set(found.get("rules") or ()))]
    return mark(code), mark(rules) if rules else ""


def standing(store, key):
    """-> the live ticket for the same lines and the same spec line, one of
    the two naming no spec line included, else None."""
    for f in store.read():
        if f.kind == facts.TICKET and f.status == facts.LIVE \
                and f.get("lines") == key[0] \
                and (f.get("rules") == key[1] or not f.get("rules")
                     or not key[1]):
            return f
    return None


def reach(root, files, own=None):
    """-> (the files of the place that name one of `files`, the test files
    among them apart): how far a fix may be felt, by the names in them."""
    product, tests = [], []
    for path in facts.walk(root, root, own) if files else ():
        rel = facts.rel_of(root, path)
        if rel in files or rel.lower().endswith((".md", ".lock")):
            continue
        try:
            if path.stat().st_size > BIGGEST:
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, ValueError):
            continue
        if any(besides.named(f, text) for f in files):
            (tests if is_test(rel) else product).append(rel)
    return product, tests


def some(items):
    return ", ".join(items[:REACH]) + (
        " and " + str(len(items) - REACH) + " more" if len(items) > REACH
        else "")


def fields_of(found, roles, root, run_id, own=None):
    """-> the ticket's fields, each one line, in the order it is read."""
    cites = [a for a, _ in found.get("placed") or ()] + [
        a for a, _ in found.get("unplaced") or ()]
    files = []
    for c in cites:
        if c.rpartition(":")[0] not in files:
            files.append(c.rpartition(":")[0])
    rules = list(found.get("rules") or ())
    product, tests = reach(root, files, own)
    where = "; ".join(c + (' "' + line_at(root, c) + '"' if line_at(root, c)
                           else "") for c in cites)
    said = "; ".join(r + ' "' + line_at(root, r) + '"' for r in rules)
    key = key_of(found, root)
    out = [("scope", f) for f in files[:1] or [
        r.rpartition(":")[0] for r in rules[:1]] or [facts.PROJECT]]
    out += [("kind", facts.TICKET),
            ("claim", flat(found["defect"])),
            ("where", where or "no code line was cited: find it by the words"
             " above"),
            ("breaks", said or "no spec line was cited"),
            ("right", ("the spec holds there too: " + said) if rules else
             "as the words above say; ask when they do not"),
            ("red", "a test of " + (cites[0] if cites else "that path")
             + " for that outcome, which fails on the code as it is and"
             " passes once it is right" + (
                 "; tests that name the file: " + some(tests) if tests
                 else "; no test names the file yet")),
            ("reach", some(files + product) if files else "not known"),
            ("found", "in run " + run_id + " by " + ", ".join(roles)),
            ("lines", key[0])]
    if key[1]:
        out.append(("rules", key[1]))
    return out


def task_of(fact):
    """-> the ticket as a task: what a run started on it works from."""
    return "\n".join([
        "ticket " + fact.id + ": " + fact.claim, "",
        "a small change of its own: put this right and nothing else.",
        "where: " + fact.get("where"),
        "the spec line it breaks: " + fact.get("breaks"),
        "what right looks like: " + fact.get("right"),
        "how to show it red: " + fact.get("red"),
        "files a fix may reach, by their names in each other: "
        + fact.get("reach"),
        "found " + fact.get("found"), ""])


def taken(text, root):
    """-> the task `text` stands for: a live ticket's text when it is that
    ticket's number alone, else `text` as it is. `root` gives the place, and
    is asked only then. ValueError, with the sentence to print, for a number
    no live ticket of the place has."""
    m = ALONE.match(text or "")
    if not m:
        return text
    fid = "F-%04d" % int(m.group(1))
    had = [f for f in facts.read(root()) if f.id == fid]
    for f in had:
        if f.kind == facts.TICKET and f.status == facts.LIVE:
            return task_of(f)
    if had and had[0].kind != facts.TICKET:
        raise ValueError(fid + " is a " + had[0].kind + ", not a ticket: say"
                         " the task in words")
    raise ValueError(fid + (" is " + had[0].status + ": " + flat(
        had[0].get(had[0].status)) if had else " is no ticket of this place"
        " (facts/INDEX.md lists them)"))


def command(fid, argv, flows=()):
    """-> the line that starts a run on ticket `fid`: the flow that fixes a
    bug when the flows folder of the run has one, else the run's own."""
    flow = "fix-with-test" if "fix-with-test" in flows else argv[1]
    out = ["agentweft", flow, "--task", fid]
    for flag in ("--flows", "--workdir", "--project"):
        if flag in argv[:-1]:
            value = argv[argv.index(flag) + 1]
            out += [flag, '"' + value + '"' if " " in value else value]
    return " ".join(out)


def write(store, found, root, run_id, start_on, own=None):
    """write a ticket for each of `found`, [(defect, roles)], in order: none
    for one whose ticket stands, none past MOST. -> [the words the head's
    line ends on], one for each; `start_on` gives the command for an id."""
    out, wrote = [], 0
    for f, roles in found:
        stands = standing(store, key_of(f, root))
        if stands is not None:
            out.append(STANDS + ", " + stands.id + ": " + start_on(stands.id))
            continue
        if wrote >= MOST:
            out.append(OVER)
            continue
        fact, why = store.ticket(fields_of(f, roles, root, run_id, own))
        if fact is None:
            out.append("no ticket: " + why)
            continue
        wrote += 1
        out.append(WROTE + " " + fact.id + ": " + start_on(fact.id))
    return out


def carried(store, cite):
    """-> the live ticket on the file and one of the lines of `cite`, (file,
    first, last), else None: what a retro must not write a second time."""
    if cite is None:
        return None
    for f in store.read():
        if f.kind != facts.TICKET or f.status != facts.LIVE:
            continue
        for m in besides.CITED.finditer(f.get("where")):
            if m.group(1) == cite[0] and cite[1] <= int(m.group(2)) <= cite[2]:
                return f
    return None


def done(store, task, run_id, today):
    """retire the ticket a run that got through was started on. -> its id,
    "" for a run started on none."""
    m = OPENS.match(task or "")
    if m and any(f.id == m.group(1) and f.kind == facts.TICKET
                 and f.status == facts.LIVE for f in store.read()):
        store.status(m.group(1), facts.RETIRED, "retired",
                     today + " done in run " + run_id)
        return m.group(1)
    return ""
