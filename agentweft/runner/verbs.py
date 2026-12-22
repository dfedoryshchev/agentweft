"""the labelled lines a step's answer can carry, read one way everywhere.

a step talks to the runner in lines that start with a word in capitals and a
colon: `NEEDS:`, `ASSUMED:`, `REFUSED:`, `CONFLICT:`, the HANDOFF block's own
headings.
each reader used to find them its own way, and the ways disagreed on the
cases that matter: a key in lower case, a key behind a bullet or in bold, a
key inside a fenced code block (a test that asserts on the string "NEEDS:"),
a key inside a `>` quote of the task. this is the one reader.

a line counts when it is outside a fence and not quoted; its key is read
whatever its case, and a bullet or bold around it is ignored. the first
`NEEDS:`, `REFUSED:` or `CONFLICT:` wins in `parse`; the list verbs gather
every line. an answer that asks more than one question, each on a `NEEDS:`
line of its own, has each read apart by `every_needs`, with the lines under
it.
a question can carry `RECOMMEND:`, the answer the step would pick, and
`SIZE:`, what that answer costs to do. they belong to the NEEDS, CONFLICT or
REFUSED line they follow; under a HANDOFF block's `QUESTION:` they and its
`OPTIONS:` are that question's, and not read here.
"""
import re

FENCE = re.compile(r"^\s*(```|~~~)")
QUOTE = re.compile(r"^\s*>")
BULLET = re.compile(r"^\s*[-*+]\s+(.*?)\s*$")
KEY = re.compile(r"^[\s#*`_\-+]*([A-Za-z][A-Za-z \-_]*?)[\s*`_]*:\s*(.*?)\s*$")

ASKS = ("NEEDS", "CONFLICT", "REFUSED")
ANSWERS = ("RECOMMEND", "SIZE")
SINGLE = ("NEEDS", "REFUSED", "CONFLICT", "INTENT", "INTENT QUOTE",
          "RECOMMEND", "SIZE")
LISTED = ("CITES", "OPTIONS", "ASSUMED", "INTENT SCOPE", "CHANGED UNDER")


def visible(text):
    """-> [(index, line)] for every line outside a fence and not quoted."""
    out = []
    fenced = None
    for i, line in enumerate((text or "").split("\n")):
        m = FENCE.match(line)
        if m:
            if fenced is None:
                fenced = m.group(1)
            elif m.group(1) == fenced:
                fenced = None
            continue
        if fenced is not None or QUOTE.match(line):
            continue
        out.append((i, line))
    return out


def key_of(line):
    """-> (NAME, rest, bulleted, in capitals) for a `NAME: rest` line, or
    None. NAME is upper case with `-` and `_` read as spaces, so `must-not-miss`
    and `MUST NOT MISS` are one key; `rest` has its bold and quotes taken off."""
    m = KEY.match(line)
    if not m:
        return None
    raw = m.group(1)
    name = " ".join(raw.upper().replace("-", " ").replace("_", " ").split())
    return name, words(line, m.start(2)), BULLET.match(line) is not None, \
        raw == raw.upper()


WRAP = re.compile(r"^([*`_]+)(.*?)\1$", re.S)
OPENS = re.compile(r"^\s*(?:(?:[-*+]|#+)\s+)*([*`_\s]*)")
RUN = re.compile(r"[*`_]+")
MARKS = "*`_"


def common(a, b):
    """-> how many characters `a` and `b` open with alike."""
    n = 0
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n = n + 1
    return n


def opened(text):
    """-> the marks `text` opens with."""
    return text[:len(text) - len(text.lstrip(MARKS))]


def paired(text):
    return len(RUN.findall(text)) % 2 == 0


def words(line, at):
    """-> what `line`, a taught line whose words start at `at`, says after
    its colon, without the bold or code marks around it. each mark that opens
    before the key closes once, the last opened first: before the colon,
    right after it, or at the line's end. a close is taken off the words only
    where they still pair up without it, or hold no mark where they start, so
    a mark of their own stays."""
    lead = OPENS.match(line)
    raw = line[at:].strip()
    key = line[lead.end():at].rstrip()
    glued = key.endswith(":") and line[at - 1:at] == ":"
    owed = "".join(lead.group(1).split())[::-1]
    key = key.rstrip(":")
    shut = key[len(key.rstrip(MARKS + " \t")):]
    left = owed[common(owed, "".join(shut.split())):]
    after = common(left, opened(raw)) if glued else 0
    for n in ((after, 0) if after else (0,)):
        said, tail = raw[n:], left[n:]
        if not said.endswith(tail):
            continue
        said = said[:len(said) - len(tail)]
        if n and not tail and said[:1].isspace() or paired(said) or (
                tail and not opened(said.strip())):
            return unwrapped(said)
    inner = raw[:len(raw) - len(owed)]
    if owed and not left and not paired(raw) and raw.endswith(owed) and \
            re.search(r"[\w.?!]$", inner):
        return unwrapped(inner)
    return unwrapped(raw)


SPACED = re.compile(r"^[*`_]+(?=\s)|(?<=\s)[*`_]+$")


def unwrapped(rest):
    """-> `rest` with each run of `*`, `_` or backticks taken off that wraps
    it whole, and each that a space parts from the words (the close of a
    bold key, `**NEEDS:** which?`); a run on one end only, or one the words
    hold again inside (`a` became `b`), is part of the words."""
    rest = SPACED.sub("", rest.strip()).strip()
    m = WRAP.match(rest)
    while m and m.group(2).strip() and m.group(1) not in m.group(2):
        rest = m.group(2).strip()
        m = WRAP.match(rest)
    return rest.strip("*`_").strip() if not rest.strip("*`_ ") else rest


def unquoted(text):
    return text.strip().strip('"').strip("'").strip()


class Verbs(object):
    """what the answer asked for or declared, None or [] when it did not."""

    __slots__ = ("needs", "cites", "options", "refused", "conflict", "assumed",
                 "intent", "intent_quote", "intent_scope", "changed_under",
                 "recommend", "size")

    def __init__(self):
        self.needs = None
        self.refused = None
        self.conflict = None
        self.intent = None
        self.intent_quote = None
        self.recommend = None
        self.size = None
        self.cites = []
        self.options = []
        self.assumed = []
        self.intent_scope = []
        self.changed_under = []

    def __bool__(self):
        return any(getattr(self, k) for k in self.__slots__)


FIELD = {"NEEDS": "needs", "REFUSED": "refused", "CONFLICT": "conflict",
         "INTENT": "intent",
         "INTENT QUOTE": "intent_quote", "CITES": "cites", "OPTIONS": "options",
         "ASSUMED": "assumed", "INTENT SCOPE": "intent_scope",
         "CHANGED UNDER": "changed_under", "RECOMMEND": "recommend",
         "SIZE": "size"}


def said_none(field, item):
    """whether `item`, an OPTIONS key line's own words or a list's only
    item, says it offers none; `None` among answers is an answer."""
    return field == "options" and item.strip().strip(".`*").lower() in (
        "none", "n/a")


def parse(text, where=None):
    """-> Verbs read off `text`.

    a list verb takes what is on its own line and the `- ` lines under it,
    up to the next key line or a line that is neither; a single verb takes
    its line, and only the first one found. `where`, a dict, is filled with
    the index of every line each field was read from.
    """
    out = Verbs()
    gathering = None
    asking = False
    questioned = False
    field = None
    seen = {} if where is None else where
    for i, line in visible(text):
        head = key_of(line)
        if head is not None and head[0] == "QUESTION":
            asking = False
            questioned = True
        if head is not None and head[0] in FIELD:
            name, rest, _, _ = head
            if name in ASKS:
                asking = True
                questioned = False
            if name == "OPTIONS" and questioned:
                gathering = None
                continue
            field = FIELD[name]
            if name in SINGLE:
                gathering = None
                if name in ANSWERS and not asking:
                    continue
                if getattr(out, field) is None:
                    setattr(out, field,
                            unquoted(rest) if name == "INTENT QUOTE" else rest)
                    seen.setdefault(field, []).append(i)
                continue
            gathering = getattr(out, field)
            seen.setdefault(field, []).append(i)
            if rest and not said_none(field, rest):
                gathering.append(rest)
            continue
        if gathering is None:
            continue
        m = BULLET.match(line)
        if m:
            seen[field].append(i)
            if m.group(1):
                gathering.append(m.group(1))
        elif line.strip():
            gathering = None
    if len(out.options) == 1 and said_none("options", out.options[0]):
        out.options = []
    return out


def every_needs(text):
    """-> [Verbs] of each `NEEDS:` line of `text`, read with the lines under
    it up to the next one, so its CITES, OPTIONS, RECOMMEND and SIZE are its
    own; [] when there is none. the lines before the first go with the
    first."""
    lines = (text or "").split("\n")
    at = [i for i, line in visible(text)
          if (key_of(line) or ("",))[0] == "NEEDS"]
    if not at:
        return []
    ends = at[1:] + [len(lines)]
    return [parse("\n".join(lines[0 if n == 0 else a:b]))
            for n, (a, b) in enumerate(zip(at, ends))]
