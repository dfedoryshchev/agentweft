"""what the steps so far found, kept by the run for the steps after it.

each step starts in a fresh session. the handoff told the next step which
files were read and not what they said, so it opened them again: the spec,
the code, the tests, every step, paid for each time. the brief carries the
lines themselves. every READ and MUST NOT MISS line naming `path:lines` is
quoted from the place, and every claim its step's transcript backs is kept
with its command; a claim nothing checked is not handed on as a fact.

a step gets the brief of the steps before it in the flow's order, not the
whole run: a step asked again with nothing new above it gets the same prompt,
and the same prompt inside one run is still the same answer.

the brief is capped. what does not fit is named, so a step knows to open it.
the run keeps the whole of it as `brief.md` in its folder.

a step is also handed the project's facts (`orchestrate/facts.py`) for the
files it is handed, first in its brief and under a cap of their own: each as
one line with its claim whole, the operator's rulings first, the live ones
before the stale, which say so. the whys of the rules take the room that
leaves, and one the request or the plan names by its number comes whole, with
its source and its anchored lines as the place has them now. after them come the
project's docs that name those files and the files project.yml says the
step's role reads first, under a cap of their own (`retroedits.named`).
"""
import os
import re
import subprocess
import threading
from pathlib import Path

from agentweft.guardrails.police import SAFE_ENV

FILE = "brief.md"
# about 2k tokens: past that a brief is an overview, and overviews were
# measured to add cost without adding fixes
CAP = 8000
QUOTE_LINES = 12
LINE_WIDTH = 200
SHORT = 60
RESERVE = 400
# about 500 tokens of the brief's cap: a fact is the non-obvious way of one
# place, and more of them than this reads as an overview
FACTS_CAP = 2000
PROJECT_HANDED = 2
# the tickets a step is handed by name, with a cap of their own: they come
# after the facts for its files and never take a rule's room
TICKETS_BY_NAME = 3
TICKETS_CAP = 2000
# the characters the names of the facts left out may take, the rest counted
LEFT_NAMED = 300
# said once under facts handed as claims, inside their cap
WHOLE_SAID = ("claims, some with a why. in full, by number: facts/<file>.md,"
              " facts/<folder>/_folder.md.")
FACTS_HEAD = ("facts for the files you are handed, kept by the runner across"
              " runs: what this project decided about them and why. hold to"
              " them; a change that departs from one says so and why on a"
              " DECIDED or DOUBTS line.")
UNRULED_HEAD = ("claims nobody ruled on these files, kept by the runner across"
                " runs: each is written as a decision, and no ruling in"
                " decisions.md and no run on record stands behind it. not a"
                " rule to hold to: the spec, the rulings and the code go"
                " before one, and a step whose work turns on one names it on a"
                " DOUBTS line.")
OPEN_HEAD = ("open on these files, kept by the runner across runs: questions no"
             " ruling has settled and tests that pass without the change they"
             " came with. not a rule to hold to: do not settle one quietly; an"
             " answer to one is a DOUBTS line that names it.")
TROUBLE_HEAD = ("known trouble on these files, kept by the runner across runs:"
                " defects found beside a change and left as they were, and"
                " gates that could not do their job here. not a rule to hold"
                " to.")
TICKETS_HEAD = ("tickets standing beside the request on these files, kept by"
                " the runner across runs. none of them is this run's work"
                " unless the request names its number: the operator decides on"
                " each. do not plan, do or fold in one the request does not"
                " name; where one bears on the work, say so in the handoff."
                " for one the request names, the planner ends its plan with"
                " the line `fold: <ids>`, a step after it does it with its"
                " change, keeps the task's tests green and names its id on a"
                " DID line, and the run's review holds it like any planned"
                " behaviour: one not done is a redo.")
DOCS_HEAD = ("the project's docs for the files you are handed, quoted from the"
             " place as it is now:")
FOLDED = "(folded into this run's plan)"
# the marks the runner puts on a fact it hands. no line of an entry opens a
# field that starts with a `+`, so none written there is taken for one
CHANGED = "+changed"
UNRULED = "+unruled"
NOBODY = "nobody ruled it"
RULING = "+ruling"
WHOSE = "+whose"
BY_NAME = "+by-name"
FOLD = re.compile(r"^\s*fold\s*:\s*(.*?)\s*$", re.I)
TICKET_ID = re.compile(r"\bF-(\d{1,9})\b", re.I)
COVERAGE = re.compile(r"^\s*coverage\s*:\s*(\S+?)\s*(?:\s-\s|:\s)\s*(.+?)\s*$",
                      re.I)
STEER_HEAD = ("test coverage the planner names as missing, to steer your"
              " cases. your own cases stand: write one for a line below only"
              " where the spec asks for that behaviour, never in place of a"
              " case you would write; the planner writes no test.")
NONE_YET = "(the brief is empty: no step before you handed one over in this run)"

# the names of a file that may hold a credential, one list in two parts: a
# word of a fact or a doc is held to the first part alone (`factsguard`),
# since code and prose spell `process.env`, a file's name to both
# (`names_secret`)
SAFE = "|".join(re.escape(s[1:]) for s in SAFE_ENV)
SSH_KEY = r"id_(?:rsa|dsa|ecdsa|ed25519)(?:_sk)?(?:[_-][^.]*)?"
CREDENTIAL = re.compile(r"^(?:\.env(?!(?:\..*)?\.(?:" + SAFE + r")$)(?:\..*)?"
                        r"|\.netrc|\.pypirc|\.npmrc|" + SSH_KEY
                        + r"|.*\.(?:pem|key))$", re.IGNORECASE)
FILE_NAMED = re.compile(r"^(?:\.envrc|(?!(?:.*\.)?(?:" + SAFE + r")\.env$).*\.env"
                        r"|\.pgpass|_netrc|\.git-credentials"
                        r"|\.htpasswd|\.dockercfg|\.my\.cnf|\.s3cfg|\.boto"
                        r"|\.vault-token|\.vault_pass(?:word)?"
                        r"|\.?credentials(?:\.(?:json|toml|ya?ml))?"
                        r"|.*\.(?:p12|pfx|ppk|jks|keystore|kdbx|tfstate)"
                        r"|appsettings(?!(?:[.-].*)?\.(?:" + SAFE + r")\.json$)"
                        r"(?:[.-].*)?\.json|launchsettings\.json"
                        r"|(?:local\.settings|secrets|auth|api-token)\.json"
                        r"|(?:web|app)(?!(?:\..*)?\.(?:" + SAFE + r")\.config$)"
                        r"(?:\..*)?\.config|(?:nuget|connectionstrings)\.config"
                        r"|.*\.pubxml)$",
                        re.IGNORECASE)
# a copy kept of a file under its name, or a person's own settings beside it
BACKUP = re.compile(r"(?:~|\.(?:old|bak|backup|orig|save|copy|txt|user"
                    r"|disabled|\d+))+$", re.IGNORECASE)
# names shaped like one of the list that are not on it: the text decides
LIKE_ONE = re.compile(r"^(?:\.env\..*|.*\.env(?:\..*)?|id_.*|.*\.key)$",
                      re.IGNORECASE)
LANGUAGE_KEY = re.compile(r"^[a-z]{2,3}(?:[-_][a-z0-9]{2,8})*\.key$",
                          re.IGNORECASE)
# the names of the list that a folder of translations gives its texts too
SCREEN_TEXT = ("auth.json", "secrets.json")
NOT_QUOTED = "(not quoted: it may hold a secret)"

WHERE = re.compile(r"^`?(?P<path>[^`\s]+?):(?P<a>\d{1,9})"
                   r"(?:\s*-\s*(?P<b>\d{1,9}))?`?"
                   r"(?:\s+-+\s+|\s*:\s+|\s+|$)(?P<note>.*)$")


def where_of(item):
    """-> (path, first, last, note) for a `path:lines - note` line, or None
    when it names no lines."""
    m = WHERE.match(item.strip())
    if not m:
        return None
    first = int(m.group("a"))
    last = int(m.group("b")) if m.group("b") else first
    if last < first:
        first, last = last, first
    return m.group("path"), first, last, m.group("note").strip()


HEADS = (FACTS_HEAD, UNRULED_HEAD, OPEN_HEAD, TROUBLE_HEAD, TICKETS_HEAD)
# what a fact handed with no header above it says on its own line
ALONE = {OPEN_HEAD: ["not a rule"],
         TICKETS_HEAD: ["to take only if the request names it"]}
NO_CLAIM = "no claim is written on it, its why: "
NO_WORDS = "nothing is claimed on it"


def said_of(fact):
    """-> what `fact` claims, whole and on one line, as its entry has it
    (`facts.whole`): never a part of it, since a claim cut short can lose
    the word that forbids. an entry with no claim says so before its why; a
    claim that holds a token is not quoted."""
    from agentweft.orchestrate import facts

    claim, why = facts.whole(fact, "claim"), facts.whole(fact, "why")
    if token_lines(claim or why):
        return NOT_QUOTED
    return claim or (NO_CLAIM + why if why else NO_WORDS)


# a fact the request or the plan names by its number: it comes whole
WHOLE = "+whole"


def why_of(fact):
    """-> the line of `fact`'s why, "" for none or one its claim's line gives
    already."""
    from agentweft.orchestrate import facts

    why = facts.whole(fact, "why")
    if not why or not facts.whole(fact, "claim"):
        return ""
    return "  why: " + (NOT_QUOTED if token_lines(why) else why)


def marked(fact, own, leads):
    """-> `fact` with whose word it is (WHOSE), and RULING on the operator's,
    or UNRULED on a decision nobody on record made. `own` and `leads` are the
    stamps of the operator's entries of decisions.md and of a lead's; one
    that is in both is not known to be the operator's."""
    from agentweft.guardrails import factsguard
    from agentweft.orchestrate import facts

    if factsguard.unruled(fact, own | leads):
        marks = [(UNRULED, "yes")]
    else:
        said = factsguard.whose(fact, own, leads)
        marks = ([(WHOSE, said)] if said else []) + (
            [(RULING, "yes")]
            if factsguard.operators_own(fact, own - leads) else [])
    return facts.Fact(fact.id, fact.status, fact.fields + marks,
                      fact.file) if marks else fact


def in_order(handed):
    """-> `handed` with the live ones before the stale, and the operator's
    rulings before the rest of each."""
    from agentweft.orchestrate import facts

    return sorted(handed, key=lambda f: (f.status != facts.LIVE,
                                         not f.get(RULING)))


def form_of(fact, piece):
    """-> how `piece` hands `fact`: "" for its claim alone, "why" with its
    why, "whole"."""
    return "" if "\n" not in piece else "whole" if fact.get(WHOLE) else "why"


def shortly(item):
    """-> what names `item` where it is left out: the lines it names, or how
    it starts."""
    if where_of(item):
        return item.split(" ")[0]
    return item if len(item) <= SHORT else item[:SHORT].rsplit(
        " ", 1)[0] + " ..."


def head_of(fact):
    """-> the header a fact is handed under: a nice-to-do is a ticket, an
    open question or a pinning note is open, a defect or a gate issue is
    known trouble, a decision marked UNRULED is a claim, the rest is the
    project's way to hold to."""
    from agentweft.orchestrate import facts

    if fact.kind in (facts.NICE, facts.TICKET):
        return TICKETS_HEAD
    if fact.label in ("investigation", facts.PINS):
        return OPEN_HEAD
    if fact.kind in ("defect", "gate-issue"):
        return TROUBLE_HEAD
    if fact.get(UNRULED):
        return UNRULED_HEAD
    return FACTS_HEAD


def fold_of(text):
    """-> None when `text` has no `fold:` line, else (the ticket ids its
    last one names, the why after a `none`, "" for ids). a line inside a
    code fence or a `>` quote is not read."""
    from . import verbs

    said = None
    for _, line in verbs.visible(text or ""):
        m = FOLD.match(line)
        if m:
            said = m.group(1)
    if said is None:
        return None
    head = said.split()[0].lower().rstrip(":-,.") if said.split() else ""
    if head == "none" or not said:
        return [], said[len(said.split()[0]) if said.split() else 0:].strip(
            " -:,.")
    return ["F-%04d" % int(n) for n in TICKET_ID.findall(said)], ""


NAMED = re.compile(r"\bF(?:-(\d{1,9})|(\d{4,9}))\b", re.I)
IS_TICKET = re.compile(r"^ticket (F-\d+): ")
NOT_THIS = re.compile(r"(?:\b(?:leave|leaving|not|never|skip|except|without"
                      r"|ignore)|n't)\b(?:\s+\S+){0,3}\s*$", re.I)


def named_tickets(request):
    """-> the ids of the tickets a request names by their number (`F-0007`,
    `f-7`, `F0007`), the only ones a run takes up: a request that is a
    ticket's own text names that one alone, and one a request says to leave
    (`leave F-0007 alone`, `not F-0007`) is not named. a `#7` is another
    tracker's."""
    text = request or ""
    own = IS_TICKET.match(text)
    if own:
        return [own.group(1)]
    out = []
    for m in NAMED.finditer(text):
        before = re.split(r"[.,;:!?\n]", text[:m.start()])[-1]
        if not NOT_THIS.search(before):
            out.append("F-%04d" % int(m.group(1) or m.group(2)))
    return list(dict.fromkeys(out))


def coverage_of(text):
    """-> [{"file", "what"}] for each visible `coverage: <file> - <what>`
    line of `text`, each once, in order."""
    from . import verbs

    out = []
    for _, line in verbs.visible(text or ""):
        m = COVERAGE.match(line)
        if m:
            item = {"file": m.group(1).strip("`").replace("\\", "/"),
                    "what": " ".join(m.group(2).split())}
            if item not in out:
                out.append(item)
    return out


def steer(named):
    """-> the end of a test-writing step's prompt for the coverage named."""
    return ("\n\n" + STEER_HEAD + "\n" + "\n".join(
        "- " + n["file"] + ": " + n["what"] for n in named) + "\n")


def named_in(items):
    """-> the paths `items` name, in the order first named."""
    from agentweft.mcp.preflight import files_mentioned

    out = []
    for item in items:
        text = item if isinstance(item, str) else str(item)
        found = where_of(text)
        names = [found[0].replace("\\", "/")] if found else []
        names.extend(sorted(files_mentioned(text)))
        out.extend(n for n in names if n not in out)
    return out


def untracked(where):
    """-> (the top of the repo, the paths under it git does not track in
    `where` now, ignored ones included, a folder ending in `/`), or None
    when `where` is not in a git work tree."""
    if where is None:
        return None
    from agentweft.guardrails import fence

    try:
        return fence.untracked(where)
    except (ValueError, OSError):
        return None


def ignored(top, rel):
    """whether git ignores `rel` under `top` now. an answer git could not
    give counts as ignored."""
    from agentweft.guardrails import owngit

    try:
        done = subprocess.run(owngit.argv("-C", str(top), "check-ignore",
                                          "-q", "--", rel),
                              capture_output=True, timeout=30,
                              env=owngit.env())
    except (OSError, subprocess.SubprocessError):
        return True
    return done.returncode != 1


def names_secret(path):
    """whether `path`, from the place, names a file that may hold a
    credential, in any case: CREDENTIAL or FILE_NAMED by its last name or by
    the one it is a backup of, what the police call a secret
    (`police.secret`), or a file of git's own, whose config may hold a
    remote's login. in a folder of translations a `.key` named for a
    language and a SCREEN_TEXT name are none."""
    from agentweft.guardrails import police
    from agentweft.mcp.preflight import LOCALE_DIRS

    said = path.replace("\\", "/").lower()
    parts = said.split("/")
    if ".git" in parts or police.secret(said) or (
            parts[-1] == "config" and any(p.endswith(".git") for p in parts)):
        return True
    if (LANGUAGE_KEY.match(parts[-1]) or parts[-1] in SCREEN_TEXT) \
            and any(p in LOCALE_DIRS for p in parts[:-1]):
        return False
    return any(names.match(name) for names in (CREDENTIAL, FILE_NAMED)
               for name in (parts[-1], BACKUP.sub("", parts[-1])))


def withheld(root, path):
    """-> the words said in place of a line of the file `path`, from `root`,
    names when that file may hold a credential (`names_secret`), or is named
    like one (LIKE_ONE) and holds a token of a known shape, "" when it
    does not. it is judged by the name it is given and by the one the file
    system has for it, so a link, another case or a data stream's name of
    windows leads to the same answer."""
    from agentweft.guardrails import briefing

    said = path.replace("\\", "/")
    real = briefing.on_disk(str(root), said)
    if os.name == "nt":
        real = real.partition(":")[0]
    if names_secret(real) or not os.path.isabs(said) and names_secret(said) \
            or LIKE_ONE.match(real.replace("\\", "/").rsplit("/", 1)[-1]) \
            and briefing.holds_token(briefing.read_of(
                os.path.join(str(root), real))[1]):
        return NOT_QUOTED
    return ""


# a line of a private key's text, quoted or indented in a file or not
KEY_LINE = re.compile(r"[^\w+/=]*(?:[A-Za-z0-9+/=]+(?:\\[nr])*|END [A-Z ]*KEY)"
                      r"[^\w+/=]*")


def token_lines(text, rel=None):
    """-> the numbers of the lines of `text`, the file `rel`, that hold a
    token of a known shape (`factsguard.TOKEN`), each line of a private key
    among them, a connection string with its password
    (`briefing.holds_connection`) or a secret a name is set to
    (`secretline`)."""
    from agentweft.guardrails import briefing, factsguard, secretline, snapshot

    out, in_key = set(text.count("\n", 0, a) + 1 for _, a, _ in
                      secretline.found(text, rel, snapshot.is_test(
                          rel or ""))), False
    for n, line in enumerate(text.split("\n"), 1):
        found = [m.group() for m in factsguard.TOKEN.finditer(line)
                 if not line[max(0, m.start() - 1):m.start()].isalnum()]
        # code that looks for a key goes on after its first line, a key ends
        if found and found[-1].startswith("-----BEGIN"):
            rest = line.rpartition(found[-1])[2]
            in_key = not re.search(r"\w", rest) \
                or bool(KEY_LINE.fullmatch(rest))
        else:
            in_key = in_key and bool(KEY_LINE.fullmatch(line))
        if found or in_key or briefing.holds_connection(line):
            out.add(n)
        in_key = in_key and "END " not in line
    return out


def line_withheld(root, rel, lines, n):
    """-> `withheld` for the file `rel`, or the same words where only its
    line `n` of `lines` holds a secret (`token_lines`), "" for neither."""
    return withheld(root, rel) or (
        NOT_QUOTED if n in token_lines("\n".join(lines), rel) else "")


def listed(target, loose):
    """whether `target` is one of the paths git did not track when `loose`
    was taken (`untracked`), is in a folder of them, or is outside the
    repo."""
    top, found = loose
    try:
        rel = target.relative_to(top).as_posix()
    except ValueError:
        return True
    return any(rel == p or (p.endswith("/") and rel.startswith(p))
               for p in found)


def tracked(target, loose):
    """whether git tracks `target`, resolved, by the list just taken of what
    it does not (`untracked`), None for a place with no repo over it: then
    nothing says, and it is taken as if it did. a list git could not give
    where there is a repo, and a file of a repo inside this one, which the
    list does not look into, are no."""
    if loose is None:
        return not any((p / ".git").exists() for p in target.parents)
    if listed(target, loose):
        return False
    inner = list(target.parents)
    return not any((p / ".git").exists()
                   for p in inner[:inner.index(loose[0])])


class Brief(object):

    def __init__(self, where, order=()):
        self.where = Path(where) if where else None
        self.order = list(order)
        self.goes = {}
        self.lock = threading.RLock()
        self.loose = untracked(self.where)
        # the tickets a step's `fold:` line took into this run's plan
        self.folded = set()
        # gives the rules as they stand now (`Run.stands`)
        self.stands = lambda rules: rules

    def fold(self, ids):
        with self.lock:
            self.folded.update(ids)

    def quotable(self, target):
        """whether the brief may quote `target`: a file git tracks or one
        the run made outside a folder git did not track. one that was there
        untracked when the run started, one git ignores when it is quoted,
        an ignored `.env` above all, or one inside an ignored folder, is
        named and never quoted: the brief goes into every later prompt and
        onto disk. outside git nothing says which is which: every file is
        quoted but one named like a credential."""
        if self.loose is None:
            try:
                said = target.relative_to(self.where.resolve()).as_posix()
            except (AttributeError, ValueError):
                said = target.name
            return not names_secret(said)
        if listed(target, self.loose):
            return False
        top = self.loose[0]
        return not ignored(top, target.relative_to(top).as_posix())

    def add(self, step, task, role, block):
        """what one go of `step` handed over. a later go of the same step and
        task replaces it: what a step said before it was sent back may be
        what it was sent back for."""
        if not block or block.get("state") not in ("present", "partial"):
            return
        found = {"rules": [], "facts": [], "read": []}
        for item in block.get("must_not_miss", []):
            found["rules"].append((role, item))
        did = block.get("did") or []
        if did:
            found["facts"].append((role, role + " did: " + did[0]))
        for v in block.get("verified", []):
            if v.get("backed") != "backed" or not v.get("claim"):
                continue
            line = v["claim"]
            if v.get("cmd"):
                line = line + ", checked with: " + v["cmd"]
            found["facts"].append((role, line))
        for item in block.get("read", []):
            found["read"].append((role, item))
        found["paths"] = named_in(list(block.get("must_not_miss", []))
                                  + list(did) + list(block.get("read", [])))
        with self.lock:
            self.goes[(step, task)] = found

    def entries(self, before=None):
        """-> (rules, facts, read) of every step before `before` in the
        flow's order, or of every step when `before` is None."""
        with self.lock:
            goes = list(self.goes.items())
        rank = dict((s, n) for n, s in enumerate(self.order))
        limit = rank.get(before, len(self.order)) if before else None
        goes.sort(key=lambda kv: (rank.get(kv[0][0], len(self.order)),
                                  kv[0][1] or 0))
        out = {"rules": [], "facts": [], "read": []}
        for (step, _), found in goes:
            if limit is not None and rank.get(step, len(self.order)) >= limit:
                continue
            for key in out:
                for entry in found[key]:
                    if entry[1] not in [e[1] for e in out[key]]:
                        out[key].append(entry)
        return out["rules"], out["facts"], out["read"]

    def paths(self, before=None):
        """-> every path the MUST NOT MISS, DID and READ lines of the steps
        before `before` name, in the order first named."""
        with self.lock:
            goes = list(self.goes.items())
        rank = dict((s, n) for n, s in enumerate(self.order))
        limit = rank.get(before, len(self.order)) if before else None
        out = []
        for (step, _), found in goes:
            if limit is not None and rank.get(step, len(self.order)) >= limit:
                continue
            out.extend(p for p in found.get("paths", []) if p not in out)
        return out

    def key(self, before=None, handed=(), docs=()):
        """-> what the brief for `before` holds, without the lines it quotes
        from the place: the facts handed are keyed by id and status, the
        docs by path."""
        said = [(f.id, f.status) + ((FOLDED,) if f.id in self.folded else ())
                + ((UNRULED,) if f.get(UNRULED) else ()) for f in handed]
        return repr(self.entries(before)) + (repr(said) if said else "") \
            + (repr(list(docs)) if docs else "")

    def shown(self, path):
        """-> (each line of `path` as the place has it now, NOT_QUOTED for
        one that holds a token (`token_lines`), ""), or (None, the words
        said in place of its lines for a file that may hold a credential,
        tracked by git or not (`withheld`), "" for one outside the place,
        not there or not `quotable`)."""
        from agentweft.guardrails.shellwrite import share_of

        if self.where is None:
            return None, ""
        root = self.where.resolve()
        if share_of(path) not in ("", share_of(str(root))):
            return None, ""
        try:
            target = (root / path.replace("\\", "/")).resolve()
            target.relative_to(root)
            if not target.is_file():
                return None, ""
        except (ValueError, OSError):
            return None, ""
        kept_back = withheld(root, path)
        if kept_back or not self.quotable(target):
            return None, kept_back
        try:
            text = target.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None, ""
        held = token_lines(text, path.replace("\\", "/"))
        return [NOT_QUOTED if n in held else line for n, line in enumerate(
            text.removesuffix("\n").split("\n"), 1)], ""

    def quote(self, path, first, last):
        """-> the lines as `shown` gives them, numbered and cut at
        LINE_WIDTH, or the one line said in their place, [] for neither."""
        lines, kept_back = self.shown(path)
        if lines is None:
            return ["    " + kept_back] if kept_back else []
        first = max(first, 1)
        last = min(max(first, last), len(lines))
        stop = min(last, first + QUOTE_LINES - 1)
        out = ["    " + str(n) + ": " + lines[n - 1][:LINE_WIDTH]
               for n in range(first, stop + 1)]
        if out and stop < last:
            out.append("    (" + str(last - stop) + " more lines not quoted)")
        return out

    def chunk(self, role, item):
        out = ["- " + item + " (from " + role + ")"]
        found = where_of(item)
        if found:
            out.extend(self.quote(*found[:3]))
        return "\n".join(out)

    def kept_facts(self, handed):
        """-> the lines of the facts section for `handed`, under FACTS_CAP,
        [] for none: the facts to hold to under FACTS_HEAD, the decisions
        nobody ruled under UNRULED_HEAD, the open questions and pinning notes
        under OPEN_HEAD, the defects and gate issues under TROUBLE_HEAD, each
        in the order handed, then where the whole of one is, unless each came
        whole. what does not fit is named with the file it is in, LEFT_NAMED
        characters of them and the rest counted, and so is each project-wide
        fact past PROJECT_HANDED."""
        shown, left, project = self.fit(handed)
        if not shown and not left and not project:
            return []
        out = []
        for head in HEADS:
            pieces = [piece for fact, piece in shown if head_of(fact) == head]
            if pieces:
                out.extend(([""] if out else []) + [head] + pieces)
        if any(form_of(*one) != "whole" for one in shown):
            out.append(WHOLE_SAID)
        for said, kept in (("project-wide facts left out", project),
                           ("left out at the size cap", left)):
            if kept:
                out.append(str(len(kept)) + " more " + said + "; open them"
                           " yourself if you need them: " + self.names(kept))
        return out

    def names(self, left):
        out, size = [], 0
        for fact in left:
            name = fact.id + " (" + self.facts_file(fact) + ")"
            size = size + len(name) + 2
            if out and size > LEFT_NAMED:
                return ", ".join(out) + " and " + str(
                    len(left) - len(out)) + " more"
            out.append(name)
        return ", ".join(out)

    def fit(self, handed):
        """-> ([(fact, its text)] that fit under FACTS_CAP, [the facts that
        do not], [the project-wide facts past PROJECT_HANDED]), each header
        and WHOLE_SAID counted. every fact is taken as its one line first,
        whole when it is marked WHOLE and fits so; the whys of the facts to
        hold to then take the room left, in the same order. a ticket handed
        BY_NAME is held to TICKETS_CAP instead."""
        from agentweft.orchestrate import facts

        shown, left, project, heads, wide = [], [], [], set(), 0
        room = {False: FACTS_CAP - len(WHOLE_SAID) - 1, True: TICKETS_CAP}
        for fact in handed or ():
            if facts.project_wide(fact):
                wide = wide + 1
                if wide > PROJECT_HANDED:
                    project.append(fact)
                    continue
            head, by_name = head_of(fact), bool(fact.get(BY_NAME))
            over = 1 + (0 if head in heads else len(head) + 2)
            pieces = ([self.fact_chunk(fact)] if fact.get(WHOLE) else []) \
                + [": ".join(self.line(fact))]
            piece = next((p for p in pieces
                          if len(p) + over <= room[by_name]), None)
            if piece is None:
                left.append(fact)
                continue
            shown.append((fact, piece))
            heads.add(head)
            room[by_name] = room[by_name] - len(piece) - over
        for n, (fact, piece) in enumerate(shown):
            why = why_of(fact)
            if why and "\n" not in piece and head_of(fact) == FACTS_HEAD \
                    and len(why) + 1 <= room[False]:
                shown[n] = (fact, piece + "\n" + why)
                room[False] = room[False] - len(why) - 1
        return shown, left, project

    def facts_file(self, fact):
        if fact.file is None or self.where is None:
            return "facts/"
        try:
            return Path(fact.file).resolve().relative_to(
                self.where.resolve()).as_posix()
        except ValueError:
            return "facts/"

    def line(self, fact, alone=False):
        """-> (what `fact` is, its claim) of the one line it is handed as:
        id, scope, kind and label, whose word it is, that it is stale and
        why, that this run changed its lines. `alone`, for a line no header
        stands over, says too that it is no rule or a ticket (ALONE)."""
        from agentweft.orchestrate import facts

        what = ", ".join([fact.kind or "fact"] + ([fact.label]
                         if fact.label and fact.label != "none" else [])
                         + ([NOBODY] if fact.get(UNRULED) else
                            [fact.get(WHOSE)] if fact.get(WHOSE) else [])
                         + (ALONE.get(head_of(fact), []) if alone else []))
        head = "- " + fact.id + (" " + FOLDED if fact.id in self.folded
                                 else "") + " " + ", ".join(fact.scopes) \
            + " (" + what + ")"
        if fact.status == facts.STALE and not fact.get(CHANGED):
            said = fact.get("stale").split(" ", 1)
            head = (head + ", possibly stale" + (", " + said[1] if len(said) > 1
                                                  else "")
                    + (" (" + said[0] + ")" if said[0] else ""))
        return " ".join((head + fact.get(CHANGED)).split()), said_of(fact)

    def fact_chunk(self, fact):
        """-> the whole of one fact: its line, its why and source, and its
        anchored lines when it is live.
        an anchored why or decision is held by its anchor, so the line on a
        check refused for its form is not handed with it."""
        from agentweft.guardrails import factsguard
        from agentweft.orchestrate import facts

        out = [": ".join(self.line(fact))] + [
            w for w in [why_of(fact)] if w]
        if fact.get("source"):
            out.append("  source: " + fact.get("source"))
        if fact.get("unchecked") and not factsguard.anchor_held(fact):
            out.append("  unchecked: " + fact.get("unchecked"))
        at = facts.anchor_of(fact)
        if at is not None and fact.status == facts.LIVE:
            out.extend(self.quote(at.path, at.first, at.last))
        return "\n".join(out)

    def text(self, before=None, handed=(), docs=()):
        """-> the brief for the step `before`, or the whole of it, under
        CAP characters; "" when there is nothing in it. `handed` is the
        project's facts for the files the step is handed, nearest first, and
        `docs` the lines on the project's docs for them, already capped."""
        rules, facts, read = self.entries(before)
        rules = [(role, item) for item, role in self.stands(
            [(item, role) for role, item in rules])]
        kept = self.kept_facts(handed)
        if docs:
            kept = kept + ([""] if kept else []) + [DOCS_HEAD] + list(docs)
        if not (rules or facts or read):
            return "\n".join(kept)[:CAP]
        out = ["what the steps before you found. the lines are quoted from"
               " the place as it is now."]
        size = len(out[0])
        if kept:
            size = size + len("\n".join(kept)) + 2
            out = kept + [""] + out
        left = []
        for title, entries in (("rules the work is held to:", rules),
                               ("facts already established:", facts),
                               ("lines already read:", read)):
            shown = []
            for role, item in entries:
                piece = self.chunk(role, item)
                extra = len(piece) + 1 + (len(title) + 2 if not shown else 0)
                if size + extra > CAP - RESERVE:
                    left.append(shortly(item))
                    continue
                shown.append(piece)
                size = size + extra
            if shown:
                out.append("")
                out.append(title)
                out.extend(shown)
        if left:
            tail = (str(len(left)) + " more left out at the size cap; open"
                    " them yourself if you need them: " + ", ".join(left))
            room = CAP - size - 3
            if len(tail) > room:
                tail = tail[:max(0, room - 4)].rstrip(", ") + " ..."
            out.append("")
            out.append(tail)
        return "\n".join(out)[:CAP]

    def save(self, folder):
        from . import manifest

        with self.lock:
            text = self.text()
            if not text:
                return None
            path = Path(folder) / FILE
            manifest.put(path, text + "\n")
        return path
