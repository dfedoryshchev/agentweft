"""the project's facts, written by the runner and by no step.

facts/ sits in the place beside decisions.md (`orchestrate/facts.py`), and
a fact tells the next step what this file's way is. a step with file tools
could write the fact that lets its own change through, the way it could
write a ruling, so facts get the same walls rulings have
(`guardrails/rulings.py`):

- the runner keeps its own account, runs/<id>/facts.json, outside the place:
  a sha256 of every entry there when the run started and of every entry it
  writes. a leg that carries the run on takes the store files as it finds
  them as the runner's (`store_files`), and so the files an older run's
  account lists as changed for its retro (`applied_in`). between runs the
  store is the person's, and an entry written by hand counts.
- after each step the store is compared with what the runner last wrote; a
  step that added, edited or removed anything under facts/ fails like a gate
  and the store is put back. `rulings.Kept.check` runs this check with its
  own, so every place that checks decisions.md checks facts/ too.
- a `claude` step's Write and Edit tools are refused under facts/
  (`guardrails/shellwrite.py`).
- two runs on one place share a Ledger of what each wrote, so neither
  takes the other's writes for a step's.

and a fact the runner is asked to write is held to the record before
anything is written (`Store.add`): no secret in any field, a one-line claim
and a why, no `|`, a known kind and label, no `gate-issue` that names an OS
error code (`WinError n`, `Errno n`: what the machine raised as the run went,
which a later run on a sound machine would be handed as the project's), no
convention or gate-issue that names the run's own shell or host, every
scope in the place, evidence
the runner can check (a quoted line that is at that line, its escapes read
(`quote_of`), a command a gate
of this run ran with that exit code, a ruling on record), an anchor whose
hash the runner takes itself, a check that reads only its scope and holds
on the place now (a fact refused for its check's form alone is written
without it, `unchecked:` saying why), a convention that says every or
never only with a check a line against it breaks (`exits 1`), at most `cap`
new facts a run, and
the same claim on the same scope counted on the fact already there instead.
a `nice-to-do` is a ticket for a later run: one file of the place, a change
of a few lines in it (`tidy_refusal`), at most `tickets` of them a run
beside the facts; its check says whether the tidy is still to do and is
never run as the project's rule (`held_as_rule`).

a fact's check runs again after every step that changed a file in its scope
(`Store.conform`), and the end of the leg counts each step whose change held
it or broke it (`Store.held_to`).
"""
import base64
import contextlib
import datetime
import errno
import hashlib
import json
import math
import os
import re
import stat
import threading
import time
from pathlib import Path

from agentweft.guardrails import snapshot
from agentweft.guardrails.redact import redact
from agentweft.guardrails.shellwrite import other_share
from agentweft.orchestrate import facts

FILE = "facts.json"
# windows reports a junction as a folder; its reparse tag says it is a link
JUNCTION = 0xA0000003
# what the store's account holds for a link or a junction under facts/,
# never read through, with where it points after it
LINKED = b"\0link\0"
# the retro's own edits, one entry per path its go changed
EDITS_FILE = "retro-edits.json"
# new facts one run may write; more is a trail nobody reads
CAP = 3
EVIDENCE = re.compile(r"\bevidence:\s*(.*)$", re.S)
STAMPED = re.compile(r"^decisions\.md\s+(\d{4}-\d{2}-\d{2} \d{2}:\d{2})\s*$")
RULED_AT = re.compile(r"\bdecisions\.md\s+(\d{4}-\d{2}-\d{2} \d{2}:\d{2})\b")
BY_RUNNER = re.compile(r"\bby runner\b")
# a source is written by a model, so a step is found however it is spelled;
# a run's name has a digit, which "run the tests" has not
MADE_BY = re.compile(r"\bseq\b\W*\d+|\brun\s+(?=[\w.-]*\d)\w", re.I)
RAN = re.compile(r"^`?(?P<cmd>.+?)`?\s+exit\s+(?P<code>-?\d+)\s*$")
CITE = re.compile(r'''^[`'"]?([^\s:`'"]+):(\d+)(?:-(\d+))?[`'"]?\s+"''')
ESCAPED = re.compile(r'\\(["\\])')
SEEN = re.compile(r"(proposed|attached|honoured|contradicted) (\d+)")
COUNTERS = ("proposed", "attached", "honoured", "contradicted")
GATE_ISSUE = "gate-issue"
OS_ERROR = re.compile(r"\[?\b(?:WinError|Errno) \d+\b")
# the kinds a later run takes as the project's rule
CONVENTION = "convention"
HOSTED = (CONVENTION, GATE_ISSUE)
# what a fact kept without its refused check says of it
UNCHECKED = "unchecked"
# the kinds an anchor holds: an account of one place, which the heal marks
# stale when its lines move
ANCHOR_HELD = ("why", "decision")
HELD_KINDS = ANCHOR_HELD + ("convention",)
TAUTOLOGY = "tautology"
NO_WORKING_CHECK = ("no check that holds on the tree and finds more than its"
                    " own line stands behind this convention")
NOTHING_HOLDS = ("nothing a program can re-read holds it: no anchor, no check"
                 " that holds, and no ruling stamp or gate exit for a"
                 " decision")
REFUSED_CHECK = "its check was refused: "
PIPED = "the check holds a pipe character, which no taught format carries"
# a refused check's reason as stored when it names a path on the machine: the
# path itself would go into the repo with it
ON_MACHINE = "it names a path on the machine it ran on"
# a claim about every place in its scope, which one matching line never shows
UNIVERSAL = ("every", "each", "all", "always", "never", "none", "nowhere",
             "only", "single", "sole", "any", "no")
# `None` is python's value and `--no-x` a flag, not the word; "no longer" and
# its kin say when, not where
EVERY = re.compile(r"\b(?:every|each|all|always|never|nowhere|only|single"
                   r"|sole|any)\b"
                   r"|(?<![-\w])no\b(?![-_])(?!\s+(?:longer|more|less"
                   r"|matter|sooner|later)\b)", re.I)
NONE = re.compile(r"\bnone\b|\bNone\s+of\b")
CODE_SPAN = re.compile(r"`[^`]*`")
# the run's own shell and host, never the product's: a bare OS name or
# "shell" is left alone, since a product may support Windows or never start
# a shell
HOST = re.compile(
    r"\b(?:this|the run's|the runner's|the step's|the step) (?:machine|host"
    r"|box|computer|shell|terminal|windows|macos|mac|linux|os)\b"
    r"|\b(?:antivirus|WinError \d+|Errno \d+)\b", re.I)
# shells and toolchains a product may use or ship as well: a gate-issue that
# names one is the run's host, a convention only with HOST beside it, a
# second one, its quoting or a word that it failed
SHELLS = re.compile(r"\b(?:git bash|powershell|cmd\.exe|msys2?|mingw(?:64)?"
                    r"|cygwin|python -c|here-?docs?)\b", re.I)
FAILED = re.compile(r"\b(?:quot(?:e|es|ed|ing)|escap(?:e|es|ed|ing)"
                    r"|br(?:oke|oken|eaks?)|fail(?:s|ed|ing)?|refus(?:es|ed)"
                    r"|error(?:s|ed)|crash(?:es|ed)|mangl(?:es|ed)"
                    r"|chok(?:es|ed)|h(?:ung|angs)|lost|loses|drop(?:s|ped)"
                    r"|strip(?:s|ped)|ate|eats)\b", re.I)
TOKEN = re.compile(
    r"(?:sk-[A-Za-z0-9_-]{16,}|sk_(?:live|test)_[A-Za-z0-9]{16,}"
    r"|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|xox[abprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}"
    r"|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\."
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----)")
RANDOM = re.compile(r"[A-Za-z0-9+=_-]{32,}")
# a path on the machine a run ran on: a drive (or Git Bash's `/c/` for one),
# a share by name or address, a home folder or one of the roots a file
# system has and a URL or a request path does not start at
MACHINE_PATH = re.compile(
    r"(?<![A-Za-z0-9_])[A-Za-z]:[\\/][^\s`'\"()]*"
    r"|(?<![\w.~/-])/(?:home|Users|tmp|var|etc|opt|usr|root|mnt|srv|private"
    r"|Volumes|media|run)/[^\s`'\"()]*"
    r"|(?<![\w.~/:-])/[A-Za-z]/[^\s`'\"()/][^\s`'\"()]*"
    r"|(?<![\w])~[\\/][^\s`'\"()]*"
    r"|(?<![\w\\])\\\\[A-Za-z0-9][\w.$-]*\\[\w.$-]+[^\s`'\"()]*"
    r"|(?<![\w.~/:-])//[A-Za-z0-9][\w.$-]*/[\w.$-]+[^\s`'\"()]*")
WORD = re.compile(r"[^\s`'\"(),;<>]+")
# the tickets for a later run one run may write, beside its facts
TICKETS = 3
# the runs a nice-to-do is handed to and not taken in before it goes stale
DECAY = 5
# a DID item that names a ticket to say it was not done: one of these words
# before the id or opening what follows it, or a doing negated anywhere; read
# anywhere else in the item they are a done's plain words ("no longer")
UNDONE = re.compile(r"\b(?:not|no|never|none|nothing|cannot|undone|skip\w*"
                    r"|left|leav\w*|defer\w*|postpon\w*|untouched|unchanged"
                    r"|later|instead|unable|without|open|pending|dropped)\b"
                    r"|\w*n't\b", re.I)
OPENS = re.compile(r"[\s:;,.-]*(?:(?:was|is|were|are|has|have|had|been|being"
                   r"|it|i|we|stays?|stayed|remains?|remained|kept|got|still"
                   r"|so)\s+)*", re.I)
NOT_DONE = re.compile(r"\b(?:did|could|can|would|will)\s+not\b"
                      r"|\b(?:didn't|couldn't|can't|cannot|won't|unable)\b"
                      r"|\bnot\s+(?:done|taken|added|fixed|made|applied"
                      r"|attempted|addressed|possible|needed|started)\b", re.I)
# a nice-to-do's claim: the change, a few lines of one file
TIDY = 200
WIDE = re.compile(r"\b(?:refactor\w*|rewrit\w*|restructur\w*|redesign\w*"
                  r"|mov(?:e|es|ed|ing)|extract\w*|renam\w*)\b",
                  re.I)
# split as a change to the code; "splits", "is split on", `.split(` and
# splitlines are the behaviour a test checks
SPLIT = re.compile(r"(?<![\w.])split(?:ting)?\b(?!\s*\(|\s+(?:on|by|at)\b)",
                   re.I)
SPLIT_SAID = re.compile(r"\b(?:is|are|was|were|be|been|being|gets?|got)\s+$",
                        re.I)


def splits_code(said):
    return any(not SPLIT_SAID.search(said[:m.start()])
               for m in SPLIT.finditer(said))
# words that carry a nice-to-do's claim past its one file by naming a scope;
# "the same for", "also in" or "across the line" alone are plain English
WIDER = (r"(?:callers?|call\s+sites?|uses?|usages?|modules?|files?|folders?"
         r"|places?|packages?|functions?|codebase|repo(?:sitory)?|project)")
SPREAD = re.compile(r"\b(?:(?:every|each|all)\s+(?:the\s+|other\s+)?" + WIDER
                    + r"|across\s+(?:(?:the|all|every|each|its|other)\s+)*"
                    + WIDER + r"|(?:do|does|did|doing|make|makes|apply"
                    r"|applies)\s+(?:the\s+)?same(?:\s+(?:thing|change|fix))?"
                    r"\s+(?:in|at|for|to|across|with)\s+(?:the\s+)?(?:other"
                    r"|every|each|all)|same\s+change)\b", re.I)
# the same carried to a path, read in the claim and the why: the word after
SPREAD_TO = re.compile(r"\b(?:same(?:\s+(?:thing|change|fix))?\s+(?:in|at|for"
                       r"|to|across|with)|across|as\s+well\s+as\s+in)\s+"
                       r"(?:the\s+)?([^\s,;]+)", re.I)
FILE_NAME = re.compile(r"^[\w.-]+\.(?:pyi?|[cm]?js|tsx?|jsx|md|rst|txt|go|rs"
                       r"|java|kt|cs|rb|php|json|ya?ml|toml|cfg|ini|sh|html"
                       r"|css|c|h|cc|cpp|hpp|sql)$")
QUOTED = re.compile(r'"[^"\n]*"')
DOC_EDIT = re.compile(r'^replace "[^\n]*" with "[^\n]*"$')
# the fields a proposal may carry, in the order an entry is written
FIELDS = ("scope", "kind", "label", "claim", "why", "source", "anchor",
          "check", "supersedes")
# not past a newline: from each of many blank lines it would walk to the last one
BREACH = re.compile(r"^[^\w\n]*CONVENTION:\s*(F-\d+)\b", re.M)
REDO = re.compile(r"^[^\w\n]*VERDICT:\s*redo\b", re.M | re.I)


def breaches(line, folder):
    """-> the ids of the facts a pass sent back on its own `VERDICT: redo`
    names on its `CONVENTION:` lines, each once, read from its answer under
    `folder`; [] for any other pass or an answer that cannot be read."""
    if folder is None or (line or {}).get("outcome") != "redo" \
            or not line.get("file"):
        return []
    try:
        said = (Path(folder) / line["file"]).read_bytes().decode(
            "utf-8", "replace")
    except OSError:
        return []
    if not REDO.search(said):
        return []
    out = []
    for id in BREACH.findall(said):
        if id not in out:
            out.append(id)
    return out


class Proposal(object):
    """a fact the runner is asked to write: `fields` by name, `scope` a list.
    `exempt` says why its check is not read at all (a merge ticket's, which
    one grep cannot hold), "" for one whose check is."""

    def __init__(self, fields, exempt=""):
        self.fields = dict(fields)
        scope = self.fields.get("scope") or []
        self.fields["scope"] = [scope] if isinstance(scope, str) else \
            list(scope)
        self.exempt = exempt

    def get(self, key):
        value = self.fields.get(key)
        return "" if value is None else value

    def texts(self):
        """-> (field, text) for every field, one per scope."""
        for key in FIELDS:
            value = self.fields.get(key)
            for one in (value if isinstance(value, list) else [value]):
                if one:
                    yield key, str(one)


class Record(object):
    """what the run holds that evidence is checked against: the place, its
    start snapshot, the (command, exit code) of every gate it ran, and the
    stamps of the rulings on record."""

    def __init__(self, workdir, start=None, ran=(), stamps=()):
        self.workdir = Path(workdir)
        self.start = start
        self.ran = set((squash(c), int(n)) for c, n in ran)
        self.stamps = set(stamps)

    def holds(self, source):
        """-> "" when the source's evidence is on record, else why not."""
        m = EVIDENCE.search(source or "")
        said = m.group(1).strip() if m else ""
        if not said:
            return "it names no evidence"
        stamp = STAMPED.match(said)
        if stamp:
            if stamp.group(1) in self.stamps:
                return ""
            return "no ruling on record in decisions.md at " + stamp.group(1)
        from agentweft.runner import ruling

        quoted = quote_of(said)
        if quoted:
            rel, first, last, cite, body = quoted
            if body is None:
                return ("the quote of " + cite + " stops at a \" inside it,"
                        " so it is cut short")
            quote = ruling.flat(body)
            if not quote:
                return cite + " quotes nothing"
            seen = [ruling.at_line(self.workdir, rel, first, last, at)[0]
                    for at in ([self.start, None] if self.start else [None])]
            seen = [s for s in seen if s is not None]
            if not seen:
                return cite + " is not lines of a file in the place"
            if any(ruling.flat(q) in s for q in read_as(body) for s in seen):
                return ""
            return '"' + quote + '" is not at ' + cite
        ran = RAN.match(said)
        if ran:
            cmd, code = squash(ran.group("cmd")), int(ran.group("code"))
            if (cmd, code) in self.ran:
                return ""
            return ("no gate in this run ran `" + cmd + "` to exit "
                    + str(code))
        return ("it names no quote, command or decisions.md stamp the runner"
                " can check")


def quote_of(said):
    """-> None when evidence `said` is not `<file>:<line> "<quote>"`, else
    (file, first line, last line, the cite, the quote as written). the quote
    runs to the last `"` of the evidence, inner quotes and all; one followed
    by more words ends at its first `"` not written `\\"`, and is None when
    another `"` comes after that one: it was cut at a quote of its own."""
    m = CITE.match(said)
    if not m:
        return None
    rel, first = m.group(1), int(m.group(2))
    last = int(m.group(3) or first)
    cite = rel + ":" + str(first) + ("-" + str(last) if last != first else "")
    rest = said[m.end():].rstrip()
    if rest.endswith('"'):
        return rel, first, last, cite, rest[:-1]
    shut = closing(rest)
    if shut < 0:
        return None
    if closing(rest, shut + 1) >= 0:
        return rel, first, last, cite, None
    return rel, first, last, cite, rest[:shut]


def quoted_pipe(source, record):
    """-> True when every `|` of `source` sits inside its evidence's quote
    and `record` holds that quote at its line."""
    m = EVIDENCE.search(source or "")
    said = m.group(1).strip() if m else ""
    quoted = quote_of(said)
    if quoted is None or quoted[4] is None:
        return False
    start = CITE.match(said).end()
    outside = source[:m.start(1)] + said[:start] + \
        said[start + len(quoted[4]):]
    return "|" not in outside and not record.holds(source)


def evidence_lines(source):
    """-> `<file>:<first>-<last>` of the lines a source's evidence quotes,
    "" when it quotes none."""
    m = EVIDENCE.search(source or "")
    quoted = quote_of(m.group(1).strip()) if m else None
    if quoted is None:
        return ""
    return quoted[0] + ":" + str(quoted[1]) + "-" + str(quoted[2])


def cited_lines(root, source, rel):
    """-> the lines of the file `rel` a source's evidence cites, as they are
    now: a tuple, None when it cites none of that file that are there."""
    m = EVIDENCE.search(source or "")
    quoted = quote_of(m.group(1).strip()) if m else None
    if quoted is None or facts.norm(quoted[0]) != rel:
        return None
    path = Path(root) / rel
    try:
        lines = facts.text_lines(path) if path.is_file() else []
    except (OSError, ValueError):
        return None
    if not 1 <= quoted[1] <= quoted[2] <= len(lines):
        return None
    return tuple(lines[quoted[1] - 1:quoted[2]])


def still_there(root, rel, block):
    """whether the lines `block` stand together, as they were, anywhere in
    the file `rel` of the place."""
    path = Path(root) / rel
    try:
        lines = facts.text_lines(path) if path.is_file() else []
    except (OSError, ValueError):
        return True
    n = len(block)
    return any(tuple(lines[i:i + n]) == block
               for i in range(len(lines) - n + 1))


def undone(item, id):
    """whether DID item `item` says ticket `id` was not done."""
    text = str(item)
    if NOT_DONE.search(text):
        return True
    for m in re.finditer(r"\bF-(\d+)\b", text):
        if "F-%04d" % int(m.group(1)) != id:
            continue
        rest = text[m.end():]
        rest = rest[OPENS.match(rest).end():]
        if UNDONE.search(text[:m.start()]) or UNDONE.match(rest):
            return True
    return False


def test_code(rel):
    name = rel.rsplit("/", 1)[-1]
    return (rel.endswith(".py") and snapshot.is_test(rel)) or \
        snapshot.WHOLE_FILE.search(name) is not None


def file_text(root, rel):
    """-> the text of the file `rel` of the place, None when it is not
    there or cannot be read."""
    path = Path(root) / rel
    try:
        return "\n".join(facts.text_lines(path)) if path.is_file() else None
    except (OSError, ValueError):
        return None


def tests_grew(rel, was, now):
    """-> (whether test file text `now` holds a test `was` did not, or held
    with other code, a line it did not have for a file in another language;
    whether it still holds every test `was` held). (False, False) when
    either is missing or does not parse."""
    if was is None or now is None:
        return False, False
    if rel.endswith(".py"):
        old, new = snapshot.test_ids(was, rel), snapshot.test_ids(now, rel)
        if old is None or new is None:
            return False, False
        return (any(old.get(i) != code for i, code in new.items()),
                set(old) <= set(new))
    then, later = was.split("\n"), now.split("\n")
    return (any(line.strip() and line not in then for line in later),
            all(line in later for line in then if line.strip()))


def closing(text, at=0):
    """-> where the first `"` from `at` on that is not written `\\"` is in
    `text`, or -1."""
    while at < len(text):
        if text[at] == "\\":
            at += 2
            continue
        if text[at] == '"':
            return at
        at += 1
    return -1


def read_as(body):
    """-> the ways a quote can be read: as written, with `\\"` read as `"`,
    and with `\\\\` read as `\\` too. each is held to the file, so reading
    one that is not there admits nothing."""
    quotes = body.replace('\\"', '"')
    out = [body, quotes, ESCAPED.sub(lambda m: m.group(1), body)]
    return [q for n, q in enumerate(out) if q not in out[:n]]


def squash(text):
    return " ".join(str(text).split())


def entropy(text):
    counts = {}
    for c in text:
        counts[c] = counts.get(c, 0) + 1
    n = float(len(text))
    return -sum(k / n * math.log(k / n, 2) for k in counts.values())


def secret_in(text):
    """-> what in `text` looks like a secret, "" for nothing: a token of a
    known shape, a file that holds one by its name, a long random string."""
    from agentweft.guardrails import police
    from agentweft.runner.brief import CREDENTIAL

    if TOKEN.search(text):
        return "a token"
    for word in WORD.findall(text):
        word = word.rstrip(".:,!?")
        name = word.replace("\\", "/").rsplit("/", 1)[-1]
        if name and (CREDENTIAL.match(name) or police.secret(word)):
            return "a credential file"
    for run in RANDOM.findall(text):
        if re.search(r"[A-Z]", run) and re.search(r"[a-z]", run) \
                and re.search(r"\d", run) and entropy(run) >= 4.0:
            return "a long random string"
    return ""


def left_out(text):
    """-> `text` with each word no fact may hold (`secret_in`,
    `machine_path`) said by its kind instead."""
    def word(m):
        said = m.group(0)
        bare = said.rstrip(".:,!?")
        held = secret_in(bare)
        return "(" + held + ", left out)" + said[len(bare):] if held else said

    text = MACHINE_PATH.sub("(a path on the machine, left out)", text or "")
    return WORD.sub(word, TOKEN.sub("(a token, left out)", text))


def machine_path(text):
    """-> the first path in `text` that is on the machine a run ran on, ""
    for none: what a fact, a doc edit or a guard would carry into the repo
    from one machine to every other."""
    m = MACHINE_PATH.search(text or "")
    return m.group(0) if m else ""


def on_machine(text, key):
    """-> why a field `key` holding `text` is refused for a path on the
    machine, "" when it holds none."""
    path = machine_path(text)
    return ("it names a path on the machine it ran on (" + path + ") in "
            + key) if path else ""


def norm_claim(text):
    return " ".join(text.casefold().split()).rstrip(".")


def digest(fact):
    # a byte that is no UTF-8 counts as `facts.read` shows it, however the
    # fact was read
    text = "\n".join(fact.lines()).encode("utf-8", "surrogateescape").decode(
        "utf-8", "replace")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def stored(path):
    """-> (the head, the facts, the line end) of the store file `path`, read
    so that `facts.write` gives back the bytes a person saved it with."""
    raw = path.read_bytes()
    crlf = raw.count(b"\r\n")
    head, found = facts.parse(raw.decode("utf-8", "surrogateescape"), path)
    return head, found, "\r\n" if crlf and crlf == raw.count(b"\n") else "\n"


def in_place(root, scope):
    """whether `scope` names something in the place."""
    if scope == facts.PROJECT:
        return True
    base = Path(root)
    if facts.is_glob(scope):
        cut = min(scope.find(c) for c in "*?[" if c in scope)
        top = scope[:cut].rsplit("/", 1)[0] if "/" in scope[:cut] else ""
        under = base / top if top else base
        if not under.is_dir():
            return False
        pattern = facts.glob_re(scope)
        return any(pattern.match(p.relative_to(base).as_posix())
                   for p in under.rglob("*") if p.is_file()
                   and not facts.is_store(p.relative_to(base).as_posix()))
    if scope.endswith("/"):
        return (base / scope).is_dir()
    return (base / scope).is_file()


LEDGERS = "facts-ledger"
# how long a write or a check waits for another run's to end before it goes
# on alone
WAIT = 30.0
_HELD = {}
_HELD_LOCK = threading.Lock()


class Ledger(object):
    """what every run on one place last wrote to each store file, kept in the
    runner's own folder: a second run on the place reads it, so its check
    takes the first run's writes for the runner's and not a step's, and
    neither puts back the other's facts. writes and checks on the place take
    turns under one lock, so two runs never pick the same id."""

    def __init__(self, own, root):
        key = hashlib.sha256(os.path.normcase(os.path.realpath(str(root)))
                             .encode("utf-8")).hexdigest()[:16]
        self.path = Path(own) / (LEDGERS + "-" + key + ".json")
        self.gate = self.path.with_suffix(".lock")

    @contextlib.contextmanager
    def held(self):
        """one writer or checker on the place at a time, across runs."""
        with _HELD_LOCK:
            entry = _HELD.setdefault(str(self.gate),
                                     [threading.RLock(), 0, None])
        with entry[0]:
            if entry[1] == 0:
                entry[2] = take(self.gate)
            entry[1] = entry[1] + 1
            try:
                yield
            finally:
                entry[1] = entry[1] - 1
                if entry[1] == 0 and entry[2] is not None:
                    give(entry[2])
                    entry[2] = None

    def read(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def record(self, root, rels):
        """note the bytes of each of `rels` as they are now as the runner's
        latest write of it."""
        data = self.read()
        at = time.time()
        for rel in rels:
            try:
                raw = (Path(root) / rel).read_bytes()
            except OSError:
                raw = None
            data[rel] = {"at": at, "bytes": None if raw is None
                         else base64.b64encode(raw).decode("ascii")}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        part = self.path.with_suffix(".part")
        part.write_text(json.dumps(data), encoding="utf-8")
        os.replace(str(part), str(self.path))


# what a system says of a lock another process has
ELSEWHERE = (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK,
             errno.EDEADLK)


def take(gate, wait=None):
    """-> the open file `gate` once this process holds its lock, None when
    it could not within `wait` seconds (WAIT when not given), or at once
    where the file system knows no lock. the lock is the operating system's,
    so it goes with its process."""
    gate.parent.mkdir(parents=True, exist_ok=True)
    try:
        fh = open(str(gate), "a+b")
    except OSError:
        return None
    until = time.time() + (WAIT if wait is None else wait)
    while True:
        try:
            fh.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fh
        except OSError as e:
            if e.errno not in ELSEWHERE or time.time() > until:
                fh.close()
                return None
            time.sleep(0.05)


def give(fh):
    try:
        fh.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    fh.close()


def is_link(path):
    """whether `path` is a symbolic link or a junction, never following
    it."""
    try:
        st = os.lstat(str(path))
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag",
                                               0) == JUNCTION


def walked(base):
    """-> (the files, the links and junctions, the folders) at or under
    `base`, each list sorted, never read through a link or a junction:
    `base` itself is the one link when it is one."""
    base = Path(base)
    if is_link(base):
        return [], [base], []
    files, links, folders, todo = [], [], [], [base]
    while todo:
        folder = todo.pop()
        try:
            names = os.listdir(str(folder))
        except OSError:
            continue
        for name in names:
            p = folder / name
            if is_link(p):
                links.append(p)
            elif p.is_dir():
                folders.append(p)
                todo.append(p)
            elif p.is_file():
                files.append(p)
    return sorted(files), sorted(links), sorted(folders)


def link_mark(path):
    """-> the bytes the store's account keeps for the link at `path`."""
    try:
        return LINKED + os.fsencode(os.readlink(str(path)))
    except (OSError, ValueError):
        return LINKED


def drop_link(path):
    """take away the link or junction at `path`, never what it points at."""
    try:
        os.unlink(str(path))
    except OSError:
        os.rmdir(str(path))


class Store(object):
    """the runner's own record of the facts in one place, and the only way a
    fact is written there. `off` is a flow's `lane: off`: the run reads,
    heals and writes none of them, and a step is still held to leaving the
    store as it found it. with `own`, the runner's folder, it keeps a Ledger
    there that other runs on the same place share."""

    def __init__(self, workdir, cap=CAP, off=False, own=None,
                 tickets=TICKETS):
        self.root = Path(workdir)
        self.cap = cap
        self.tickets = tickets
        self.tickets_new = 0
        self.off = off
        # the runner's own folder, which no check reads
        self.own = own
        self.ledger = Ledger(own, self.root) if own is not None else None
        self.lock = threading.Lock()
        self.folder = None
        self.written = []
        self.refused = []
        self.new = 0
        # the entries another run on the place wrote, taken from the ledger
        self.adopted = set()
        # the facts this run has counted a proposal on: a run counts once
        self.counted = set()
        # every store file the runner wrote, in order
        self.touched = []
        self.pinned = None
        # each live nice-to-do's file as the run found it
        self.tidies = {}
        # and the text of each one's test file, a ticket a test does
        self.tests_then = {}
        self.taken()
        self.watch()

    def shared(self, force=False):
        """the place's turn, when another run may share it: taken once the
        place has a store, or with `force` for a write that may start one.
        a place with no facts leaves nothing in the runner's folder."""
        if self.ledger is None or not (force or self.data
                                       or facts.folder(self.root).is_dir()):
            return contextlib.nullcontext()
        return self.ledger.held()

    def taken(self):
        """note the store as it is now as the runner's own."""
        self.data = self.now()
        self.at = time.time()
        self.found = [digest(f) for f in facts.read(self.root)]

    def wrote(self, rels):
        """note `rels`, store files the runner has just written, as its own
        and in the ledger."""
        rels = sorted(set(rels))
        self.touched.extend(r for r in rels if r not in self.touched)
        for rel in rels:
            try:
                self.data[rel] = (self.root / rel).read_bytes()
            except OSError:
                self.data.pop(rel, None)
        if self.ledger is not None and rels:
            self.ledger.record(self.root, rels)
        self.save()

    def expected(self):
        """-> the store as the runner left it: this run's writes, and every
        file another run on the place wrote since this one took it."""
        out = dict(self.data)
        if self.ledger is None:
            return out
        for rel, was in self.ledger.read().items():
            at = was.get("at") if isinstance(was, dict) else None
            if not isinstance(at, (int, float)) or at <= self.at:
                continue
            if was.get("bytes") is None:
                out.pop(rel, None)
                continue
            try:
                out[rel] = base64.b64decode(was["bytes"], validate=True)
            except (TypeError, ValueError):
                continue
        return out

    def rel(self, path):
        return Path(path).relative_to(self.root).as_posix()

    def now(self):
        """-> {path under the place: bytes} for every one of the store's
        files (`facts.is_store`), and for every link or junction there that
        is not a link to one of the project's own files (`link_mark`): one
        is never read through."""
        files, links, _ = walked(facts.folder(self.root))
        out = {}
        for p in links:
            if facts.is_store(self.rel(p)) or not p.is_file():
                out[self.rel(p)] = link_mark(p)
        for p in files:
            if facts.is_store(self.rel(p)):
                try:
                    out[self.rel(p)] = p.read_bytes()
                except OSError:
                    continue
        return out

    def known(self):
        return set(self.found) | set(w["sha256"] for w in self.written) \
            | self.adopted

    def read(self):
        """-> the entries the runner has on record, every status; none when
        the lane is off."""
        if self.off:
            return []
        known = self.known()
        return [f for f in facts.read(self.root) if digest(f) in known]

    def astray(self):
        """-> why nothing can be written into the store, "" when it can:
        facts/, or a folder or file under it, is a link or a junction, or
        facts/ leads out of the place, and a write would land wherever it
        points."""
        base = facts.folder(self.root)
        links = walked(base)[1]
        if not links and not facts.outside(self.root, facts.FOLDER):
            return ""
        return (str(links[0] if links else base) + " is a link or leads out"
                " of the place, and facts are written only into a folder of"
                " the place itself, so none was written: put a plain facts/"
                " folder there")

    def heal(self, today=None):
        """`facts.heal` as the runner's own write, before any step."""
        if self.off or self.astray():
            return []
        with self.lock, self.shared():
            before = self.now()
            made = facts.heal(self.root, today)
            if made:
                self.index()
            self.taken()
            after = self.data
            if self.ledger is not None:
                rels = [r for r in set(before) | set(after)
                        if before.get(r) != after.get(r)]
                if rels:
                    self.ledger.record(self.root, rels)
            self.save()
            return made

    def index(self):
        """render facts/INDEX.md from the entries as they are now."""
        from agentweft.runner.manifest import written_whole

        if self.astray():
            return
        path = facts.folder(self.root) / facts.INDEX
        path.parent.mkdir(parents=True, exist_ok=True)
        written_whole(path, ("\n".join(facts.index_lines(
            facts.read(self.root), facts.last_number(self.root)))
            + "\n").encode("utf-8"))

    def check(self, step, how=""):
        """-> "" when facts/ is as the runner left it, else why `step` fails,
        with the store put back. what another run on the place wrote since
        is the runner's too, and is taken as this run's own."""
        with self.lock:
            if self.now() == self.data and not self.data:
                return ""
        with self.lock, self.shared():
            now = self.now()
            if now == self.data:
                return ""
            ours = self.expected()
            if now == ours:
                self.adopt(ours)
                return ""
            self.adopt(ours)
            known = self.known()
            changed = sorted(p for p in set(now) | set(self.data)
                             if now.get(p) != self.data.get(p))
            there = facts.read(self.root)
            seen = set(digest(f) for f in there)
            added = [f.id for f in there if digest(f) not in known]
            held = set()
            for rel, data in self.data.items():
                _, was = facts.parse(data.decode("utf-8", "replace"))
                held.update(digest(f) for f in was)
            gone = len(held - seen)
            self.put_back()
        said = []
        if added:
            said.append("added or edited " + ", ".join(added))
        if gone:
            said.append("removed " + str(gone) + (" entry" if gone == 1
                                                  else " entries"))
        return (", ".join(changed) + (" was" if len(changed) == 1
                                      else " were")
                + " changed by " + step + how + "; facts come only from the"
                " runner. " + (", ".join(said) + ". " if said else "")
                + "it was put back, and the change counts for nothing")

    def adopt(self, store):
        """take `store`, {path: bytes}, as this run's own from now on."""
        for raw in store.values():
            _, found = facts.parse(raw.decode("utf-8", "replace"))
            self.adopted.update(digest(f) for f in found)
        self.data = dict(store)
        self.at = time.time()

    def put_back(self):
        from agentweft.runner.manifest import written_whole

        base = facts.folder(self.root)
        # a link a step left in the store is taken away, never what it points
        # at, so the store goes back in folders of the place's own
        for p in walked(base)[1]:
            rel = self.rel(p)
            if self.data.get(rel) != link_mark(p):
                try:
                    drop_link(p)
                except OSError:
                    pass
        if any(self.data.get(self.rel(p)) != link_mark(p)
               for p in walked(base)[1]):
            return
        for rel in self.now():
            if rel not in self.data:
                try:
                    (self.root / rel).unlink()
                except OSError:
                    pass
        for rel, data in self.data.items():
            if data.startswith(LINKED):
                continue
            path = self.root / rel
            # a file a step left where a folder of the store was is taken
            # away, so the store goes back in its own folders
            parts = Path(rel).parts[:-1]
            for n in range(1, len(parts) + 1):
                way = self.root.joinpath(*parts[:n])
                if os.path.lexists(str(way)) and not is_link(way) \
                        and not way.is_dir():
                    way.unlink()
            path.parent.mkdir(parents=True, exist_ok=True)
            written_whole(path, data)
        if base.is_dir() and not is_link(base):
            for d in sorted(walked(base)[2], key=lambda p: -len(p.parts)):
                try:
                    d.rmdir()
                except OSError:
                    pass
            if not self.data:
                try:
                    base.rmdir()
                except OSError:
                    pass

    def refusal(self, p, record):
        """-> why proposal `p` is not written, "" when it may be. a fact
        refused for the form of its check alone is written without it:
        `p.unchecked` says why the check was refused."""
        p.unchecked = ""
        for key, text in p.texts():
            what = secret_in(text)
            if what:
                return "it looks like a secret: " + what + " in " + key
        for key in ("claim", "why", "source", "check"):
            said = on_machine(p.get(key), key)
            if said:
                return said
        claim, why = p.get("claim").strip(), p.get("why").strip()
        if not claim:
            return "it has no claim"
        if "\n" in claim:
            return "the claim is more than one line"
        if not why:
            return "it has no why"
        for key, text in p.texts():
            if "|" in text and key != "check" and not (
                    key == "source" and quoted_pipe(text, record)):
                return key + " holds a |, which no taught format carries"
        kind = p.get("kind").strip()
        if kind not in facts.KINDS:
            return ("kind " + (kind or "(none)") + " is not one of "
                    + ", ".join(facts.KINDS))
        if kind == facts.NICE:
            why = tidy_refusal(self.root, p)
            if why:
                return why
        if kind == GATE_ISSUE and any(OS_ERROR.search(text)
                                      for _, text in p.texts()):
            return ("a gate-issue that names an OS error code is the"
                    " machine's state as the run went, not the project's: a"
                    " later run on a sound machine would be handed it")
        if kind in HOSTED:
            words = (HOST, SHELLS) if kind == GATE_ISSUE else (HOST,)
            host = next((m.group(0) for m in (w.search(p.get(key))
                                              for w in words
                                              for key in ("claim", "why"))
                         if m), "")
            said = p.get("claim") + "\n" + p.get("why")
            shells = SHELLS.findall(said)
            if not host and shells and (
                    len(set(s.lower() for s in shells)) > 1
                    or FAILED.search(said)):
                host = shells[0]
            if host:
                return ("a " + kind + " that names the run's own machine or"
                        " shell (" + host + ") is how this host behaved, not"
                        " the project's way: a later run on another machine"
                        " would be handed it as a rule of the project")
        label = p.get("label").strip()
        if label not in facts.LABELS + ("", "none"):
            return ("label " + label + " is not one of "
                    + ", ".join(facts.LABELS + ("none",)))
        if label == facts.CRITICAL and kind != facts.NICE:
            return ("critical marks a nice-to-do for the flow's lead, never a"
                    " fact of kind " + kind)
        scopes = [facts.norm(s) for s in p.get("scope")]
        if not scopes:
            return "it names no scope"
        for s in scopes:
            if facts.escapes(self.root, s):
                return "the scope " + s + " is outside the place"
            if not in_place(self.root, s):
                return "the scope " + s + " is not in the place"
        held = record.holds(p.get("source"))
        if held:
            return "the evidence does not hold: " + held
        said = p.get("anchor").strip()
        if said and self.anchor_out(said):
            return "the anchor " + self.anchor_out(said) + " is outside the" \
                " place"
        if said and self.anchor_for(said) is None:
            return "the anchor " + said.split()[0] + " is not lines of the file"
        said = "" if getattr(p, "exempt", "") else p.get("check").strip()
        anchor = p.get("anchor").strip()
        p.dropped = ""
        if said:
            why, form = self.check_refusal(said, scopes)
            if not why and "|" in said:
                why, form = "check holds a |, which no taught format carries", \
                    PIPED
            hit = "" if why else facts.anchored_hit(
                self.root, said, anchor or evidence_lines(p.get("source")))
            if hit:
                why = form = ("the check only finds the fact's own "
                              + ("anchored" if anchor else "evidence")
                              + " line, " + hit + ", so it holds the code's"
                              " text, not the claim")
            if why and (not form or every_of(p)):
                return why
            if why and (kind in ANCHOR_HELD and anchor or kind == "decision"
                        and held_by_record(p)):
                p.dropped, said = TAUTOLOGY if hit else (
                    ON_MACHINE if machine_path(form) else form), ""
            elif why:
                p.unchecked, said = ON_MACHINE if machine_path(form) \
                    else form, ""
        why = every_refusal(p, said)
        if why:
            return why
        p.unheld_by = unheld(p, said, anchor)
        old = p.get("supersedes").strip()
        if old and not [f for f in self.read() if f.id == old
                        and f.status in (facts.LIVE, facts.STALE)]:
            return ("it supersedes " + old + ", which is not a live or stale"
                    " fact")
        return self.the_operators(old)

    def the_operators(self, id):
        """-> why no step may retire or replace fact `id`, a found defect's
        ticket, "" for any other fact."""
        return (id + " is a ticket: the operator decides on it, and only a run"
                " that names it and does it closes it") if any(
                    f.id == id and f.kind == facts.TICKET
                    for f in self.read()) else ""

    def check_refusal(self, said, scopes):
        """-> (why a fact with check `said` is not written, "" when it may
        be; the same why when it is the check's form alone, "" when it is the
        tree): the check cannot run or reads a file outside the fact's
        scopes, or it does not hold on the place as it is now, which says
        the claim may not be true. one that reads outside the scopes is run
        all the same wherever it reads inside the place, and refuses the
        fact when it does not hold. one that reads no file shows nothing of
        the claim, whatever exit code it names, and refuses the fact too."""
        check, why = facts.parse_check(said)
        if check is None:
            why = "the check cannot run: " + why
            return why, why
        wide = beyond(check, scopes)
        held, why = facts.run_check(self.root, said, self.own)
        if held is False:
            return "the check does not hold on the tree as it is: " + why, ""
        if held is None and why.startswith("could not run: " + facts.NO_FILE):
            return ("the check reads no file, so it shows nothing of the"
                    " claim: " + why[len("could not run: "):]), ""
        if wide:
            return wide, wide
        if held is None:
            why = "the check cannot run: " + why[len("could not run: "):]
            return why, why
        return "", ""

    def conform(self, again=False):
        """-> a line per live fact with a check whose scope changed since it
        was last looked at, with what the check said: held, broken or could
        not run. `again` keeps a broken one's scope as it was, so the next
        step is held to it too until it holds."""
        if self.off:
            return []
        out = []
        with self.lock, self.shared():
            for f in self.read():
                said = f.get("check").strip()
                if not held_as_rule(f):
                    continue
                now = facts.scope_digest(self.root, f.scopes, self.own)
                was = self.watched.setdefault(f.id, now)
                if was == now and f.id not in self.pending:
                    continue
                held, why = self.run(f)
                result = facts.HELD if held else facts.UNRUN \
                    if held is None else facts.BROKEN
                if result == facts.BROKEN and again:
                    self.pending.add(f.id)
                else:
                    self.pending.discard(f.id)
                    self.watched[f.id] = now
                out.append({"fact": f.id, "scope": f.scopes,
                            "claim": f.claim, "check": said,
                            "result": result, "said": why})
        return out

    def run(self, f):
        """-> what fact `f`'s check says on the place now, as `run_check`
        does; a check that reads outside the fact's scope cannot run, here
        as when the fact is written."""
        check, _ = facts.parse_check(f.get("check"))
        why = beyond(check, f.scopes) if check is not None else ""
        if why:
            return None, "could not run: " + why
        return facts.run_check(self.root, f.get("check").strip(), self.own)

    def hold_broken(self):
        """hold every live fact whose check is broken on the place now as
        broken until a step makes it hold: a leg that picks up a run with
        `conformance: fail` carries on the break the leg before it left."""
        if self.off:
            return
        with self.lock, self.shared():
            for f in self.read():
                if held_as_rule(f) and self.run(f)[0] is False:
                    self.pending.add(f.id)

    def watch(self):
        """note the scope of every live fact with a check as it is now, and
        of every live nice-to-do the first time it is seen."""
        self.watched, self.pending = {}, set()
        if self.off:
            return
        for f in self.read():
            if held_as_rule(f):
                self.watched[f.id] = facts.scope_digest(self.root, f.scopes,
                                                        self.own)
            elif f.kind == facts.NICE and f.status == facts.LIVE \
                    and f.id not in self.tidies:
                cited = cited_lines(self.root, f.get("source"), f.scopes[0])
                self.tidies[f.id] = cited if cited is not None else \
                    facts.scope_digest(self.root, f.scopes, self.own)
                if test_code(f.scopes[0]):
                    self.tests_then[f.id] = file_text(self.root, f.scopes[0])

    def runway(self, lines, run_id, today=None):
        """retire each live nice-to-do handed in the run's steps.jsonl
        `lines` once it is done: a step's DID item names its id and does not
        say it was not done (`undone`), and the lines its evidence cites in
        its file are no longer there as the run found them (its file changed,
        for evidence cited elsewhere); on a test file, it gained a test, or
        those lines moved with every test it held still there; or its check
        no longer holds. count on each other one the request named and the
        plan folded that the run did not do (`untaken`), and at DECAY mark it
        stale; one that only stood beside the request had no turn, so it is
        not counted. a found defect's ticket is none of these: only a run
        whose request names it closes it (`tickets.close`).
        -> (the ids retired, the ids gone stale)."""
        handed, met, did = set(), set(), set()
        for line in lines if not self.off else ():
            given = set((line or {}).get("facts_attached") or [])
            handed |= given
            met |= set((line or {}).get("folded") or [])
            for item in ((line or {}).get("handoff") or {}).get("did") or []:
                for n in re.findall(r"\bF-(\d+)\b", str(item)):
                    if not undone(item, "F-%04d" % int(n)):
                        did.add("F-%04d" % int(n))
        if not handed:
            return [], []
        stamp = today or datetime.date.today().isoformat()
        retired, decayed = [], []
        with self.lock, self.shared():
            for f in self.read():
                if f.id not in handed or f.kind != facts.NICE \
                        or f.status != facts.LIVE:
                    continue
                was = self.tidies.get(f.id)
                moved = not still_there(self.root, f.scopes[0], was) \
                    if isinstance(was, tuple) else was is not None \
                    and was != facts.scope_digest(self.root, f.scopes,
                                                  self.own)
                if f.id in self.tests_then:
                    grew, kept = tests_grew(
                        f.scopes[0], self.tests_then[f.id],
                        file_text(self.root, f.scopes[0]))
                    moved = grew or (moved and kept)
                flipped = bool(f.get("check").strip()) \
                    and self.run(f)[0] is False
                if f.id in did and moved or flipped:
                    self.status(f.id, facts.RETIRED, "retired",
                                stamp + " done in run " + run_id)
                    retired.append(f.id)
                    continue
                if f.id not in met:
                    continue
                n = int(f.get("untaken") or 0) + 1
                self.change(f.id, lambda g, n=n: g.put("untaken", str(n)))
                if n >= DECAY:
                    self.status(f.id, facts.STALE, "stale", stamp
                                + " not taken in " + str(n) + " runs it was"
                                " handed to")
                    decayed.append(f.id)
        return retired, decayed

    def held_to(self, lines, folder=None):
        """add one to a fact's `honoured` for each check it held after a
        step of `lines`, the run's steps.jsonl lines, and to `contradicted`
        for each it was broken, and for each pass sent back with a
        `CONVENTION:` line naming it, read from the pass's answer under
        `folder`; -> the ids counted. a check that could not run counts for
        neither."""
        tally = {}
        for line in lines:
            for c in (line or {}).get("conformance") or []:
                key = {facts.HELD: "honoured",
                       facts.BROKEN: "contradicted"}.get(c.get("result"))
                if key:
                    tally.setdefault(c.get("fact"), {}).setdefault(key, 0)
                    tally[c.get("fact")][key] += 1
            for id in breaches(line, folder):
                tally.setdefault(id, {}).setdefault("contradicted", 0)
                tally[id]["contradicted"] += 1
        out = []
        with self.shared():
            for fact in self.read() if tally else []:
                for key, n in sorted((tally.get(fact.id) or {}).items()):
                    self.count(fact, key, n)
                    if fact.id not in out:
                        out.append(fact.id)
        return out

    def anchor_out(self, said):
        """-> the path of anchor `said` when it leaves the place, else ""."""
        m = re.match(r"^(.+):(\d+)-(\d+)\b", said.strip())
        if m and facts.escapes(self.root, m.group(1)):
            return m.group(1)
        return ""

    def anchor_for(self, said):
        m = re.match(r"^(.+):(\d+)-(\d+)\b", said.strip())
        if not m:
            return None
        return facts.anchored(self.root, m.group(1), int(m.group(2)),
                              int(m.group(3)))

    def add(self, p, record, today=None, origin=None, capped=True):
        """-> (the fact written or counted, "") or (None, why it was
        refused). a refusal is kept on `refused` with its reason. a fact
        the runner writes from its own record, `capped` False, is held to
        every check but the per-run cap and does not count toward it."""
        with self.lock, self.shared(force=True):
            why = self.astray() or self.refusal(p, record)
            if not why and redact(p.get("check")) != p.get("check"):
                why = "its check says a secret, and hidden it would not run"
            if not why:
                fact, why = self.written_from(p, today, origin, capped)
                if fact is not None:
                    return fact, ""
            self.refused.append((p, why))
            return None, why

    def written_from(self, p, today, origin, capped=True):
        scopes = [facts.norm(s) for s in p.get("scope")]
        claim = norm_claim(redact(p.get("claim")))
        for f in self.read():
            if f.status == facts.LIVE and sorted(f.scopes) == sorted(scopes) \
                    and norm_claim(redact(f.claim)) == claim:
                if f.id not in self.counted:
                    self.counted.add(f.id)
                    self.count(f, "proposed")
                return f, ""
        tidy = p.get("kind").strip() == facts.NICE
        if capped and tidy and self.tickets_new >= self.tickets:
            return None, ("per-run cap: " + str(self.tickets) + " new"
                          " nice-to-do tickets are already written this run")
        if capped and not tidy and self.new >= self.cap:
            return None, ("per-run cap: " + str(self.cap) + " new facts are"
                          " already written this run")
        if scopes and all(facts.every_file(s) for s in scopes):
            wide = [f.id for f in self.read() if f.status == facts.LIVE
                    and facts.project_wide(f)]
            if len(wide) >= facts.PROJECT_CAP \
                    and p.get("supersedes").strip() not in wide:
                return None, ("the project already has "
                              + str(facts.PROJECT_CAP) + " live project-wide"
                              " facts, handed to every step on every file:"
                              " scope it to the files it is about, or"
                              " supersede or retire one of them")
        fact = facts.Fact("F-%04d" % (facts.last_number(self.root) + 1),
                          facts.LIVE)
        for s in scopes:
            fact.fields.append(("scope", s))
        fact.fields.append(("kind", p.get("kind").strip()))
        label = p.get("label").strip()
        if label and label != "none":
            fact.fields.append(("label", label))
        for key in ("claim", "why", "source"):
            fact.fields.append((key, redact(" ".join(p.get(key).split()))))
        said = p.get("anchor").strip()
        if said:
            fact.fields.append(("anchor", str(self.anchor_for(said))))
        unchecked = getattr(p, "unchecked", "")
        exempt = getattr(p, "exempt", "") if p.get("check").strip() else ""
        dropped = getattr(p, "dropped", "")
        for key in ("check", "supersedes"):
            if p.get(key).strip() and not (key == "check" and (
                    unchecked or exempt or dropped)):
                fact.fields.append((key, p.get(key).strip()))
        if exempt:
            fact.fields.append((UNCHECKED, exempt))
        elif unchecked:
            fact.fields.append((UNCHECKED, REFUSED_CHECK + unchecked))
        stamp = today or datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        fact.fields.append(("written", stamp + " by runner"
                            + (" from " + origin if origin else "")))
        fact.fields.append(("seen", seen_line({"proposed": 1})))
        old = p.get("supersedes").strip()
        if old:
            self.status(old, facts.SUPERSEDED, "superseded",
                        stamp + " by " + fact.id)
        self.put(fact, facts.file_for(scopes[0]))
        if capped and tidy:
            self.tickets_new = self.tickets_new + 1
        elif capped:
            self.new = self.new + 1
        self.counted.add(fact.id)
        return fact, ""

    def ticket(self, fields, today=None):
        """-> (the ticket written from `fields`, [(key, one line)], ""), or
        (None, why not). it is the runner's own word on what a run found
        beside its request (`runner/tickets.py`), so it is held to none of
        what a step's proposal is, but for the words no fact may hold, which
        the caller leaves out first (`left_out`)."""
        with self.lock, self.shared(force=True):
            why = "this flow keeps no facts" if self.off else self.astray()
            for key, said in fields:
                # a cite may name a credential file, a sentence may not
                held = secret_in(said) if key in ("claim", "also") else \
                    "a token" if TOKEN.search(said) else ""
                why = why or (held and "its " + key + " holds " + held) \
                    or on_machine(said, "its " + key)
            if why:
                return None, why
            fact = facts.Fact("F-%04d" % (facts.last_number(self.root) + 1),
                              facts.LIVE, list(fields))
            stamp = today or datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            fact.fields.append(("written", stamp + " by runner"))
            self.put(fact, facts.file_for(fact.scopes[0]))
            return fact, ""

    def say_also(self, id, said):
        """add `said`, other words for the defect of the live ticket `id`, as
        an `also` line of its own. -> whether it is there now."""
        with self.lock, self.shared(force=True):
            if self.off or TOKEN.search(said) or machine_path(said):
                return False
            return self.change(id, lambda f: f.fields.append(
                ("also", said))) is not None

    def put(self, fact, rel):
        """write `fact` into facts/<rel>, as the runner's."""
        path = facts.folder(self.root) / rel
        if facts.escapes(facts.folder(self.root), rel):
            raise ValueError(rel + " is not a file under facts/")
        head, found, eol = (stored(path) if path.is_file()
                            else (["# facts: " + rel[:-3]], [], "\n"))
        found = [f for f in found if f.id != fact.id] + [fact]
        facts.write(path, head, found, eol)
        self.mine(fact, path)

    def mine(self, fact, path):
        """note `fact`, just written into `path`, as the runner's."""
        self.written.append({"id": fact.id, "status": fact.status,
                             "sha256": digest(fact)})
        self.index()
        self.wrote([self.rel(path),
                    facts.FOLDER + "/" + facts.INDEX])

    def status(self, id, status, key, value):
        """set fact `id` to `status`, with `key: value` saying why, in its
        own file."""
        return self.change(id, lambda f: (setattr(f, "status", status),
                                          f.put(key, value)))

    def change(self, id, how):
        """apply `how` to fact `id` in its own file, as the runner's write;
        -> the fact, None when there is none or the store is astray."""
        if self.astray():
            return None
        for path in facts.files(self.root):
            head, found, eol = stored(path)
            for f in found:
                if f.id == id:
                    how(f)
                    facts.write(path, head, found, eol)
                    self.mine(f, path)
                    return f
        return None

    def held(self, id):
        """-> fact `id` when the runner has it on record live or stale."""
        for f in self.read():
            if f.id == id and f.status in (facts.LIVE, facts.STALE):
                return f
        return None

    def reanchor(self, id, said, evidence, record, today=None):
        """-> "" once fact `id` is anchored on `said` again and live, else
        why not: the fact is not live or stale, the evidence that it still
        holds is not on record, or the lines are not there."""
        with self.lock, self.shared():
            for key, text in (("anchor", said), ("evidence", evidence)):
                what = secret_in(text or "")
                if what:
                    return "it looks like a secret: " + what + " in " + key
            if self.held(id) is None:
                return id + " is not a live or stale fact"
            if self.the_operators(id):
                return self.the_operators(id)
            if self.anchor_out(said or ""):
                return ("the anchor " + self.anchor_out(said)
                        + " is outside the place")
            held = record.holds("evidence: " + (evidence or ""))
            if held:
                return "the evidence does not hold: " + held
            at = self.anchor_for(said or "")
            if at is None:
                return ("the anchor " + ((said or "").split() or ["(none)"])[0]
                        + " is not lines of the file")
            stamp = today or datetime.date.today().isoformat()

            def anchored(f):
                f.status = facts.LIVE
                f.put("anchor", str(at))
                f.drop("stale")
                f.put("healed", stamp + " anchored again by the retro")

            self.change(id, anchored)
            return ""

    def retire(self, id, why, today=None):
        """-> "" once fact `id` is retired, else why not."""
        with self.lock, self.shared():
            why = redact(" ".join((why or "").split()))
            if not why:
                return "it has no why"
            what = secret_in(why)
            if what:
                return "it looks like a secret: " + what + " in why"
            if "|" in why:
                return "why holds a |, which no taught format carries"
            if self.held(id) is None:
                return id + " is not a live or stale fact"
            if self.the_operators(id):
                return self.the_operators(id)
            stamp = today or datetime.date.today().isoformat()
            self.status(id, facts.RETIRED, "retired",
                        stamp + " by the retro: " + why)
            return ""

    def propose(self, lines):
        """-> "" once `lines` are at the end of facts/PROPOSED.md, else why
        not. what is there is for a person: the retro's guards and doc
        changes that could not be tickets, and the guards its ladder owes."""
        with self.lock, self.shared(force=True):
            for text in lines:
                what = secret_in(text)
                if what:
                    return "it looks like a secret: " + what
                if machine_path(text):
                    return ("it names a path on the machine it ran on ("
                            + machine_path(text) + ")")
            if self.astray():
                return self.astray()
            path = facts.folder(self.root) / facts.PROPOSED
            path.parent.mkdir(parents=True, exist_ok=True)
            head = [] if path.is_file() else [
                "# proposed", "", "the retro's guards and doc changes that"
                " could not be kept as a nice-to-do ticket, each with why,"
                " and the guards a recurring fact is owed. the runner made"
                " none of them.", ""]
            with open(path, "a", encoding="utf-8", newline="\n") as f:
                f.write(redact("\n".join(head + list(lines) + [""])) + "\n")
            self.wrote([self.rel(path)])
            return ""

    def count(self, fact, counter, n=1):
        """add `n` to one of the fact's `seen` counters, in its file."""
        if self.astray():
            return
        said = dict((k, int(v)) for k, v in SEEN.findall(fact.get("seen")))
        if "proposed" not in said:
            said["proposed"] = 1
        said[counter] = said.get(counter, 0) + n
        fact.put("seen", seen_line(said))
        head, found, eol = stored(fact.file)
        for f in found:
            if f.id == fact.id:
                f.put("seen", fact.get("seen"))
        facts.write(fact.file, head, found, eol)
        self.mine(fact, fact.file)

    def attached(self, lines):
        """add one to a fact's `attached` for each line of `lines`, the
        run's steps.jsonl lines, that says it was handed the fact; -> the
        ids counted."""
        tally = {}
        for line in lines:
            for id in (line or {}).get("facts_attached") or []:
                tally[id] = tally.get(id, 0) + 1
        out = []
        with self.shared():
            for fact in self.read() if tally else []:
                if fact.id in tally and fact.id not in out:
                    self.count(fact, "attached", tally[fact.id])
                    out.append(fact.id)
        return out

    def keep_in(self, folder):
        self.folder = Path(folder)
        self.save()

    def save(self):
        """write the account, once there is a store or a proposal to keep
        one of: a place with no facts/ leaves no file."""
        if self.folder is None or not (self.data or self.found or self.written
                                       or self.refused):
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        # a refusal keeps its scope and reason only: the claim may be the
        # secret it was refused for
        account = {"found": self.found, "written": self.written,
                   "refused": [{"scope": p.get("scope"), "why": why}
                               for p, why in self.refused]}
        from agentweft.runner import manifest

        manifest.put(self.folder / FILE, json.dumps(account, indent=2) + "\n")


def store_files(root):
    """-> {path from the place: sha256} of every store file under `root`
    now. on a leg that carries a run on, what an earlier leg's retro wrote
    there is the runner's, never a change a step commit takes."""
    out = {}
    base = facts.folder(root)
    for path in sorted(base.rglob("*.md")) if base.is_dir() else []:
        rel = facts.rel_of(Path(root), path)
        if facts.is_store(rel):
            try:
                out[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                continue
    return out


def applied_in(folders):
    """-> {path from the place: sha256} of every file outside facts/ the
    runner changed for a retro in the run folders `folders`, and of every
    edit the retro made there that the fence kept (`EDITS_FILE`), the last
    write of each: a step after it that leaves those bytes changed
    nothing."""
    out = {}
    for folder in folders:
        try:
            data = json.loads((Path(folder) / FILE).read_text(
                encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        for w in (data.get("applied") or []) if isinstance(data, dict) \
                else []:
            if isinstance(w, dict) and w.get("path") and w.get("sha256"):
                out[w["path"]] = w["sha256"]
        try:
            edits = json.loads((Path(folder) / EDITS_FILE).read_text(
                encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for w in edits if isinstance(edits, list) else []:
            if isinstance(w, dict) and w.get("gate") == "kept" \
                    and w.get("path") and w.get("sha256"):
                out[w["path"]] = w["sha256"]
    return out


def every_of(p):
    """-> the word a convention's claim says every or never with, read
    outside its code spans, "" for any other fact. a why, decision or
    defect is an account of one place, kept by its evidence, and is not
    taken as the project's rule."""
    if p.get("kind").strip() != CONVENTION:
        return ""
    claim = CODE_SPAN.sub(" ", p.get("claim"))
    found = [m for m in (EVERY.search(claim), NONE.search(claim)) if m]
    if not found:
        return ""
    return min(found, key=lambda m: m.start()).group(0).split()[0].lower()


def anchor_held(fact):
    """whether a stored fact is a why or decision its anchor holds, with
    the line of a check refused for its form: the anchor is its holder."""
    return fact.kind in ANCHOR_HELD and bool(fact.get("anchor")) \
        and fact.get(UNCHECKED).startswith(REFUSED_CHECK)


def held_by_record(p):
    """whether a fact's evidence is a ruling stamp or a gate's exit code:
    something the run's record holds, not a line of the tree."""
    m = EVIDENCE.search(p.get("source") or "")
    said = m.group(1).strip() if m else ""
    return bool(STAMPED.match(said) or RAN.match(said))


def unruled(fact, stamps):
    """whether a stored decision has nobody on record who made it: its
    source names a ruling of decisions.md that `stamps`, the ones the log
    holds, does not have, or the runner wrote it (its `written` line) with
    neither a ruling nor a step or run named before the evidence. an entry
    the runner did not write is the operator's own, whatever its source
    says of who decided."""
    if fact.kind != "decision":
        return False
    source = fact.get("source")
    stamped = RULED_AT.findall(source)
    if stamped:
        return not any(s in stamps for s in stamped)
    return bool(BY_RUNNER.search(fact.get("written"))) \
        and not MADE_BY.search(EVIDENCE.sub("", source))


def operators_own(fact, stamps):
    """whether a stored fact is the operator's word: a decision whose source
    names a ruling of decisions.md that `stamps`, the ones no lead can have
    made, has, or that the runner did not write; a convention or a why whose `written`
    line names another than the runner. an open question and a pinning note
    are no ruling whoever wrote them."""
    if fact.kind not in HELD_KINDS or fact.label in ("investigation",
                                                     facts.PINS):
        return False
    written = fact.get("written")
    if fact.kind != "decision":
        return bool(written) and not BY_RUNNER.search(written)
    stamped = RULED_AT.findall(fact.get("source"))
    if stamped:
        return any(s in stamps for s in stamped)
    return not BY_RUNNER.search(written)


def whose(fact, own, leads):
    """-> whose word a decision, a convention or a why is, for its line, ""
    for any other fact and for an open one. `own` and `leads` are the stamps
    of the operator's rulings and of a lead's: a stamp ends on its minute, so
    one that both have does not say which is meant. a fact the runner wrote
    on a ruling of the operator's is a step's reading of it, so it is `per`
    the operator, never the operator's."""
    if fact.kind not in HELD_KINDS or fact.label in ("investigation",
                                                     facts.PINS):
        return ""
    ran = BY_RUNNER.search(fact.get("written"))
    source = fact.get("source")
    if operators_own(fact, own - leads):
        return "per the operator" if ran else "the operator's"
    stamped = RULED_AT.findall(source) if fact.kind == "decision" else []
    if stamped:
        return "the operator's or a lead's" if any(
            s in own for s in stamped) else "a lead's"
    return "a step's" if ran or MADE_BY.search(
        EVIDENCE.sub("", source)) else "unsigned"


def unheld(p, said, anchor):
    """-> why nothing a program can re-read holds a fact about to be
    written, "" when something does: a convention with no check that holds
    (NO_WORKING_CHECK); a why or decision with no anchor, no check that
    holds and, for a decision, no ruling stamp or gate exit as evidence
    (NOTHING_HOLDS). observed: such a fact is still written."""
    kind = p.get("kind").strip()
    if kind == CONVENTION and not said:
        return NO_WORKING_CHECK
    if kind in ANCHOR_HELD and not said and not anchor and not (
            kind == "decision" and held_by_record(p)):
        return NOTHING_HOLDS
    return ""


def every_refusal(p, said):
    """-> why a convention that says every or never is not written with
    check `said`, "" when it may be: it needs a check, and one that a line
    against the claim breaks."""
    word = every_of(p)
    if not word:
        return ""
    head = ("a convention that says " + word + " is kept only with a check"
            " that holds on the tree")
    if not said:
        return head + ", and it has none"
    check, _ = facts.parse_check(said)
    if check is not None and check.want != 1:
        return (head + ": an exits " + str(check.want) + " grep holds by one"
                " line, never by every one; it needs a pattern no line may"
                " match, exits 1")
    return ""


def beyond(check, scopes):
    """-> why a parsed `check` reads a path outside `scopes`, "" when it
    reads only inside them."""
    for path in check.paths:
        inside = [s for s in scopes if s == facts.PROJECT
                  or facts.rank(s, path) is not None
                  or s.endswith("/") and path.rstrip("/") + "/" == s]
        if not inside:
            return ("the check reads " + path + ", which is not in the"
                    " fact's scope")
    return ""


def spread_to(text, scope):
    """whether `text` carries the same change to a path that is not
    `scope`: "the same in pkg/b.py", "across pkg/cli"."""
    for m in SPREAD_TO.finditer(text or ""):
        w = m.group(1).strip("`'\"().:")
        path = w.replace("\\", "/")
        if not ("/" in path[1:] and "://" not in path
                or FILE_NAME.match(path.rsplit("/", 1)[-1])):
            continue
        if facts.norm(path) != scope and path != scope.rsplit("/", 1)[-1]:
            return True
    return False


def held_as_rule(f):
    """whether a fact's check is run after a step as the project's rule: a
    live fact with one that is not a nice-to-do, whose check says only
    whether the tidy is still to do."""
    return f.status == facts.LIVE and bool(f.get("check").strip()) \
        and f.kind != facts.NICE


def tidy_refusal(root, p):
    """-> why a nice-to-do is not written, "" when it may be: it names one
    file of the place and nothing wider, not decisions.md, the store or a
    spec, and
    its claim is a change of a few lines in it, no refactor, rename or split
    of the code (a test of how a line splits is not one), that
    names no other file or folder (a path with or without a suffix, or a
    bare name that is a file of the place), it carries the change past it
    by no scope (every caller, across the modules, `SPREAD`) and neither
    it nor its why by a path (the same in pkg/b.py, `spread_to`). only a
    doc edit's `replace "<now>" with "<after>"` claim keeps what it quotes
    out of that, the text the doc is to hold. the why may name other files:
    it says what the run did that makes the ticket worth it."""
    scopes = [facts.norm(s) for s in p.get("scope")]
    if len(scopes) != 1 or scopes[0] == facts.PROJECT \
            or scopes[0].endswith("/") or facts.is_glob(scopes[0]) \
            or not (Path(root) / scopes[0]).is_file():
        return "a nice-to-do names the one file it is done in"
    if snapshot.is_runners(scopes[0]):
        return scopes[0] + " is the runner's to write, never a nice-to-do's"
    if snapshot.is_spec(scopes[0]):
        return (scopes[0] + " is a spec file, the operator's word: a change to"
                " it is theirs to make")
    claim = p.get("claim")
    said = QUOTED.sub(" ", claim) if DOC_EDIT.match(claim) else claim
    why = p.get("why")
    words = [w.rstrip(".:,;!?") for w in WORD.findall(said)]
    named = [w for w in words if len(w) > 1 and w.endswith("/")
             or FILE_NAME.match(w.rsplit("/", 1)[-1])
             and ("/" in w or (Path(root) / w).is_file())
             or "/" in w.strip("/") and "://" not in w
             and not other_share(w, root) and (Path(root) / w).exists()]
    others = [w for w in named if facts.norm(w) != scopes[0]
              and w != scopes[0].rsplit("/", 1)[-1]]
    if len(claim) > TIDY or WIDE.search(said) or splits_code(said) \
            or SPREAD.search(said) or spread_to(said, scopes[0]) \
            or spread_to(why, scopes[0]) or others:
        return ("a nice-to-do is a change of a few lines in " + scopes[0]
                + " (at most " + str(TIDY) + " characters, no other file or"
                " folder, no refactor, rewrite, move or rename, and nothing"
                " across its callers or the same elsewhere, in it or its"
                " why): that is a task, not a tidy")
    return ""


def seen_line(said):
    return ", ".join(k + " " + str(said.get(k, 0)) for k in COUNTERS)


def seen_of(fact):
    """-> {counter: n} from the fact's `seen` line, proposed 1 when unsaid."""
    said = dict((k, int(v)) for k, v in SEEN.findall(fact.get("seen")))
    said.setdefault("proposed", 1)
    return said


def cap_of(fm):
    """-> the flow's `facts_per_run`, CAP when it names none."""
    said = fm.get("facts_per_run") if hasattr(fm, "get") else None
    return CAP if said is None else int(said)


def tickets_of(fm):
    """-> the flow's `tickets_per_run`, TICKETS when it names none."""
    said = fm.get("tickets_per_run") if hasattr(fm, "get") else None
    return TICKETS if said is None else int(said)


def lane_off(fm):
    """whether the flow says `lane: off`, which yaml may read as false."""
    said = fm.get("lane") if hasattr(fm, "get") else None
    return said is False or said == "off"
