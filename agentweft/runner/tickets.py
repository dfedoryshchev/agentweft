"""a defect found beside the request, kept as a ticket: a small task spec.

the runner writes it itself once a run got through, from what a step found
and what the tree holds, so it is there whether or not a retro runs. it lives
in the project's facts store under a kind of its own: held to no length and
to no one file, counted under a cap of its own, and handed to no step by the
files it names. a run takes one up only when the request names it: a task that
is a ticket's number alone is that ticket's text. it is closed only by such a
run, and only when that run changed the product where the ticket is.
"""
import hashlib
import re
from pathlib import Path

from agentweft.guardrails.snapshot import is_test
from agentweft.orchestrate import facts

from . import besides

REACH = 6
BIGGEST = 200000
ALONE = re.compile(r"^\s*(?:ticket\s+)?F(?:-(?=\d{1,9}\b)|(?=\d{4,9}\b))(\d+)"
                   r"\s*\.?\s*$", re.I)
STANDS, WROTE = "its ticket already stands", "ticket"
WHEN_DONE = "its ticket is written when the run gets through"
OFF = "no ticket: this flow keeps no facts"
NO_FLOW = ("no flow of this run's flows folder takes a task; start one that"
           " does with --task ")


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


def standing(store, key, found):
    """-> the live ticket for the same lines and the same spec line, or, when
    one of the two names no spec line, in words that read alike; else None:
    another fault on the line is another ticket."""
    for f in store.read():
        if f.kind != facts.TICKET or f.status != facts.LIVE \
                or f.get("lines") != key[0]:
            continue
        if f.get("rules") and key[1]:
            if f.get("rules") == key[1]:
                return f
        elif any(besides.alike(said, found["defect"])
                 for said in [f.claim] + f.all("also")):
            return f
    return None


def reach(root, files, own=None):
    """-> {one of `files`: [the files of the place that name it]}: how far a
    fix may be felt, by the names in them. the place is walked and each file
    read once, however many are asked about."""
    out = dict((f, []) for f in files)
    for path in facts.walk(root, root, own) if out else ():
        rel = facts.rel_of(root, path)
        if rel.lower().endswith((".md", ".lock")):
            continue
        try:
            if path.stat().st_size > BIGGEST:
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, ValueError):
            continue
        for f in out:
            if besides.named(f, text):
                out[f].append(rel)
    return out


def files_of(found):
    """-> the files a defect's code lines are in, in the order cited."""
    return list(dict.fromkeys(a.rpartition(":")[0] for part in (
        "placed", "unplaced") for a, _ in found.get(part) or ()))


def some(items):
    return ", ".join(items[:REACH]) + (
        " and " + str(len(items) - REACH) + " more" if len(items) > REACH
        else "")


def quoted_line(root, cite):
    """-> `cite` with its line quoted, or with why it is not: a line that
    holds what no fact may hold is named and never copied."""
    from agentweft.guardrails import briefing, factsguard, redact, secretline

    from . import brief

    said = line_at(root, cite)
    if not said:
        return cite
    rel = cite.rpartition(":")[0]
    held = factsguard.secret_in(said) or (
        "a path on the machine" if factsguard.machine_path(said) else "") or (
        "a token" if briefing.holds_token(said)
        or briefing.holds_connection(said) else "") or (
        "what looks like a secret"
        if secretline.found(said, rel, is_test(rel))
        or redact.redact(said) != said else "") or (
        "what its file may keep secret" if brief.withheld(root, rel) else "")
    return cite + (" (the line is not quoted: it holds " + held + ")" if held
                   else ' "' + said + '"')


def clean(text):
    from agentweft.guardrails import factsguard, redact

    return factsguard.left_out(redact.redact(flat(text)))


def fresh(found, had):
    """-> the wordings of a defect that read as none of `had`, one line each:
    what a ticket must take in so that nothing a step said of it is lost."""
    out = []
    for said in [found["defect"]] + [w for w, _ in found.get("also") or ()]:
        said = clean(said)
        if not any(besides.alike(said, h) for h in list(had) + out):
            out.append(said)
    return out


def fields_of(found, roles, root, run_id, named):
    """-> the ticket's fields, each one line, in the order it is read.
    `named` is what `reach` gives for its files."""
    cites = [a for a, _ in found.get("placed") or ()] + [
        a for a, _ in found.get("unplaced") or ()]
    files = files_of(found)
    rules = list(found.get("rules") or ())
    near = [rel for rel in dict.fromkeys(
        rel for f in files for rel in named.get(f, ())) if rel not in files]
    tests = [rel for rel in near if is_test(rel)]
    product = [rel for rel in near if rel not in tests]
    where = "; ".join(quoted_line(root, c) for c in cites)
    said = "; ".join(quoted_line(root, r) for r in rules)
    key = key_of(found, root)
    out = [("scope", f) for f in files[:1] or [
        r.rpartition(":")[0] for r in rules[:1]] or [facts.PROJECT]]
    claim = clean(found["defect"])
    out += [("kind", facts.TICKET), ("claim", claim)]
    out += [("also", words) for words in fresh(found, [claim])]
    out += [("where", where or "no code line was cited: find it by the words"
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
    out += [("line", said) for said in (line_mark(root, c) for c in cites)
            if said]
    return out


def task_of(fact):
    """-> the ticket as a task: what a run started on it works from."""
    return "\n".join([
        "ticket " + fact.id + ": " + fact.claim] + [
        "also said of it: " + said for said in fact.all("also")] + ["",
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


def quoted(value):
    """-> the path `value` as a shell takes it: as `init.quoted` writes it, in
    single quotes when it holds what bash or powershell reads inside double
    ones."""
    from .init import quoted as in_double

    value = value.replace("\\", "/")
    if any(c in value for c in "$`!"):
        return "'" + value + "'"
    return in_double(value)


def command(fid, flow, flags):
    """-> the line that starts a run of `flow` on ticket `fid`; `flags` is
    [(flag, its value or "")]: the run's own workdir, flows folder and
    project file."""
    return " ".join(["agentweft", flow, "--task", fid] + [
        word for flag, value in flags if value
        for word in (flag, quoted(str(value)))])


def write(store, found, root, run_id, own=None):
    """write a ticket for each of `found`, [(defect, roles)], in order: none
    for one whose ticket stands, whose own words are added to it when it does
    not hold them. -> [(its number, "" for none; the words the head's line
    ends on; whether every wording is in the ticket)], one for each."""
    out, named = [], None
    for f, roles in found:
        stands = standing(store, key_of(f, root), f)
        if stands is not None:
            more = fresh(f, [stands.claim] + stands.all("also"))
            kept = all([store.say_also(stands.id, said) for said in more])
            out.append((stands.id, STANDS + ", " + stands.id + (
                ", and these words are added to it" if more and kept
                else ""), kept))
            continue
        if named is None:
            named = reach(root, [rel for g, _ in found for rel in files_of(g)],
                          own)
        fact, why = store.ticket(fields_of(f, roles, root, run_id, named))
        out.append((fact.id, WROTE + " " + fact.id, True)
                   if fact is not None else ("", "no ticket: " + why, False))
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


def line_mark(root, cite):
    """-> the ticket's own record of the line `cite`, `<file>:<line> <what it
    reads by>`, "" when there is no such line."""
    said = line_at(root, cite)
    return cite + " " + mark([said]) if said else ""


def lines_of(found):
    """-> the lines each of `found` cites, as the run found them, and the
    whole file of a cite that could be put on no one line of it."""
    from .asking import NOT_SURE

    out = set()
    for f in found:
        out.update(besides.starts(f))
        out.update(a.rpartition(":")[0] for a, why in f.get("unplaced") or ()
                   if why == NOT_SURE)
    return out


def changed_at(run, ticket, left=()):
    """-> (whether this run changed every code line the ticket is at, how):
    the line itself, found in the file as the run found it by what it reads,
    or, in a run that holds a red proof, a line of the one function it sits
    in, where a guard before it goes. None when that cannot be told, and for
    a line of `left`, where a finding is not shown put right."""
    from . import asking, ownpath, ruling

    start, said = getattr(run, "start", None), []
    for one in ticket.all("line"):
        cite, _, sha = one.rpartition(" ")
        rel, _, n = cite.rpartition(":")
        was = ruling.as_found(run.workdir, rel, start)
        now = ruling.as_found(run.workdir, rel, None)
        if was is None:
            return None, "the runner holds no copy of " + rel \
                + " as the run found it"
        if now is None:
            said.append(rel + " is gone")
            continue
        was, now = was.split("\n"), now.split("\n")
        at = [i for i, line in enumerate(was, 1) if mark([flat(line)]) == sha]
        if not at or not n.isdigit():
            return None, cite + " no longer read as the ticket has it when" \
                " the run started"
        s = min(at, key=lambda i: abs(i - int(n)))
        if rel + ":" + str(s) in left or rel in left:
            return None, "a finding at " + cite + " is not shown put right"
        to = asking.changed_to(was, now, s)
        seen = asking.seen_of(was[s - 1])
        if to is None and asking.moved_whole(was, now, seen):
            to = next(i for i, line in enumerate(now, 1)
                      if asking.seen_of(line) == seen)
        if to is None or mark([flat(now[to - 1])]) != sha:
            said.append(cite + " was changed")
            continue
        held = ownpath.inner(now, to) \
            if getattr(getattr(run, "order", None), "proof", None) else None
        if held is None or not any(
                now[k - 1].strip() and ownpath.inner(now, k) == held
                for k in ownpath.fresh(was, now)):
            return False, "not " + cite + ", where it is"
        said.append("`" + held[1][0] + "`, which holds " + cite
                    + ", was changed, and a test red before is green")
    return (True, "; ".join(said)) if said else (
        None, "it cites no code line, so the runner cannot tell whether it is"
        " done")


def folds(passes, planner="planner.md"):
    """-> the ids the plan's own `fold:` line took in, None for a run whose
    planner wrote none."""
    held = [(p.get("facts") or {}).get("folded") for p in passes
            if p.get("step") == planner]
    held = [f for f in held if isinstance(f, list)]
    return held[-1] if held else None


def request_of(run):
    """-> the request with the words of each ticket it names, which say what
    it asks for and where."""
    from .brief import named_tickets

    text = run.task_text or ""
    named = named_tickets(text) if not run.facts.off else []
    return "\n".join([text] + ([
        f.claim + " " + f.get("where") for f in run.facts.read()
        if f.id in named and f.kind == facts.TICKET] if named else []))


def close(run, passes, run_id, today, part=(), left=()):
    """close each live ticket the request names that this run did, once it
    got through: the plan did not leave it out, the run changed the product
    where the ticket is (`changed_at`), and no finding there is one the head
    says is left or not settled (`left`, their lines as the run found them).
    any other named one stays
    live and is said, with the files that did change, since a fix may
    rightly sit elsewhere and only the operator can tell. a ticket the
    request does not name is never closed, whatever a step says of it.
    -> ([a line for each closed], [a line for each that stays])."""
    from .brief import IS_TICKET, named_tickets

    closed, stay = [], []
    named = named_tickets(run.task_text)
    if not named or run.facts.off:
        return closed, stay
    took = None if IS_TICKET.match(run.task_text) else folds(passes)
    files = besides.run_files(getattr(run, "start", None))
    for f in sorted((f for f in run.facts.read() if f.id in named
                     and f.kind == facts.TICKET and f.status == facts.LIVE),
                    key=lambda f: f.id):
        if part:
            why = "the run left part of the request undone"
        elif took is not None and f.id not in took:
            why = "the plan did not take it in"
        elif not files:
            why = "this run changed no product file"
        else:
            whole, how = changed_at(run, f, left)
            if whole:
                run.facts.status(f.id, facts.RETIRED, "retired", today
                                 + " done in run " + run_id + ": " + how)
                closed.append(f.id + ": " + how)
                continue
            why = "this run changed " + some(files) + (
                " and " if whole is False else "; ") + how
        stay.append(f.id + ": " + why + "; it is in " + facts.FOLDER + "/"
                    + facts.file_for(f.scopes[0]))
    return closed, stay
