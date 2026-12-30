"""a secret written as a plain line: a name that says secret, set to a literal.

`DB_PASSWORD=...` has no shape of its own, as a token or a connection string
has, so the name is what tells it. `found` is the one reading of it: the start
snapshot keeps a file with such a line without the value, the brief does not
quote the line, and the record of what a tool printed hides the value.

a value that is no literal is none: empty, a gap to fill in, another
variable, a call, a type, a word on or off, a path, a text with spaces.
"""
import re

CODE = tuple("py pyi js jsx mjs cjs ts tsx mts cts cs vb fs java kt kts scala"
             " groovy go rs rb php swift c h cc cpp hpp m dart lua ex exs vue"
             " svelte css scss sql tf tfvars hcl toml json jsonc".split())
CONFIG = tuple("env yaml yml ini cfg cnf conf properties sh bash zsh fish ps1"
               " psm1 bat cmd xml config props targets".split())
# how much of a line is read around a name, so a file of one long line costs
# no more than its length
NEAR = 80

START = re.compile(r"passw(?:or)?d|_pass(?![a-z])|pwd|passphrase|secret|token|credential"
                   r"|(?:api|private|access|signing|encryption)[_-]?key", re.I)
WORDS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
SAYS = ("password", "passwd", "pwd", "passphrase", "secret", "secrets",
        "token", "credential", "credentials", "apikey", "privatekey",
        "accesskey")
KEYS = ("api", "private", "access", "secret", "signing", "encryption")
# a name that ends in one of these speaks of a secret and holds none
ABOUT = frozenset(
    "algorithm arn attempts chars class count description endpoint env error"
    " expiration expires expiry field file format header help helper hint host id"
    " index input kind label len length limit line lines max message method min"
    " mode"
    " name names param path pattern placeholder policy port prefix provider range"
    " re ref regex required rule rules size store suffix text timeout title ttl"
    " type uri url usage used user var variable version"
    .split())

BEFORE = re.compile(r"[\w.\-]*\Z")
AFTER = re.compile(r"[\w\-]*")
CLOSE = r"""(?:\\{0,3}["'`])?\]?"""
SET = re.compile(
    CLOSE + r"""(?:[ \t]*\{[^{}\n]{0,40}\})?"""
    r"""(?:[ \t]*[?!]?:[ \t]*[A-Za-z][\w.\[\]<>| ?]{0,40}?(?=[ \t]*=))?"""
    r"""(?P<sep>[ \t]*(?:=>|:=|=(?![=~>])|:(?![:=]))[ \t]*)""")
QUOTED = re.compile(r"""(?P<pre>[A-Za-z@$]{0,2})(?P<q>\\{0,3}["'`])"""
                    r"""(?P<v>[^\n]{0,500}?)(?<!\\)(?P=q)""")
# a type that lists its words, `'omit' | 'include'`
ONE_OF = re.compile(r"[ \t]*\|(?!\|)")
ELEMENT = re.compile(r"(?:\s[^<>\n]{0,100})?>(?P<v>[^<>\n]{1,300})</")
# a pair written as two: `key="..." value="..."`, `- name: ...` over `value: ...`
PAIR = re.compile(CLOSE + r"""[ \t]*(?:,\s{0,40}|\s{1,40})["']?value["']?"""
                  r"""[ \t]*[:=][ \t]*""", re.I)
PAIR_LEAD = re.compile(r"""(?:\bkey|\bname)["']?[ \t]*[:=][ \t]*["']?\Z""", re.I)
BARE = re.compile(r"""[^\s"'`]\S{0,500}""")
# what may stand before the name on a line that sets it
LEAD = re.compile(r"""\s*(?:(?:export|set|env|ENV|ARG|E|-|>|\#|;|//)\s+"""
                  r"""|\$env:)*["']?\Z""")
TO_END = re.compile(r"""[ \t]*(?:[,;][ \t]*)?(?:(?:\#|//)[^\n]*)?\r?(?:\n|\Z)""")

GAP = re.compile(r"""<[a-z].*|\{.*\}|\{\{.*|\*[a-z_]+|%\w+%|%[sdr]"""
                 r"""|\$(?:[({].*|\w|[a-z_]+|[a-z][a-z_]*_\w*)|#\{.*|&lt.*|\[.*\]"""
                 r"""|(.)\1*|\.\.\..*|.*(?:\$\{|\{\{|%s|%\(|<[a-z][\w -]*>|\\[wdsbS]).*""",
                 re.I | re.S)
FILL_IN = re.compile(r"(?:change|replace|fill|insert|put|enter|set)[-_ ]?(?:me|it"
                     r"|this|in|here|your)\b.*|your[-_].*"
                     r"|x{3,}.*|.*(?:redacted|placeholder|example|dummy).*"
                     r"|to-?do|tbd|n/?a|not[-_]?set|unset", re.I)
SWITCH = frozenset(
    "true false null none nil undefined yes no on off string str text number"
    " int bytes bool boolean object any required optional default write read"
    " self this secretstr empty missing invalid valid unknown".split())
CALL = re.compile(r"[A-Za-z_][\w.]*[(\[].*[)\]][;,]?")
DOTTED = re.compile(r"[A-Za-z_]\w*(?:(?:\?|!)?\.[A-Za-z_]\w*)+[;,)]*")
VARIABLE = re.compile(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+")
PATH = re.compile(r"(?:https?://|\.{0,2}/|~/|[A-Za-z]:[\\/])[\w.~\\/:-]*")
PLAIN = re.compile(r"[A-Za-z]+(?:[-_.:/][A-Za-z]+)*(?:[-_]?\d|[-_])?")
SHORTEST = 4


def says(name):
    """whether `name` says that what it is set to is a secret."""
    words = [w.lower() for w in WORDS.findall(name)]
    while words and words[-1].isdigit():
        words.pop()
    if not words or words[-1] in ABOUT:
        return False
    return words[-1] == "pass" and len(words) > 1 and name.isupper() or any(w.endswith(SAYS) for w in words) or any(
        b == "key" and a in KEYS for a, b in zip(words, words[1:]))


def literal(value, name, whole, plain):
    """whether `value`, what `name` is set to, is a secret written out.
    `whole` says that it can be no reference to one, in quotes as it is or
    in a settings file. with `plain`, a word of letters is none: it is a
    test's or a sentence's."""
    said = value.strip()
    if len(said) < SHORTEST or re.search(r"\s", said) or GAP.fullmatch(said) \
            or FILL_IN.fullmatch(said) or said.lower() in SWITCH:
        return False
    if VARIABLE.fullmatch(said) or PATH.fullmatch(said) \
            and not re.search(r"[A-Z].*\d|\d.*[A-Z]", said):
        return False
    if not whole and (CALL.fullmatch(said) or DOTTED.fullmatch(said)):
        return False
    if said.isdigit() and "token" in name.lower():
        return False
    letters = [w.lower() for w in WORDS.findall(said)]
    if letters == [w.lower() for w in WORDS.findall(name)]:
        return False
    return not (PLAIN.fullmatch(said) and (plain or all(
        w.endswith(SAYS) or w in KEYS + ("key", "db", "user", "new", "old")
        for w in letters)))


def kind_of(rel):
    """-> how a file sets a name: "code", where a value with no quotes is a
    name; "config", where it is the value; "" for any other text and for what
    a tool printed."""
    name = (rel or "").replace("\\", "/").rsplit("/", 1)[-1].lower()
    end = name.rpartition(".")[2]
    if "." in name and end in CODE:
        return "code"
    return "config" if end in CONFIG or name.startswith((".env", "dockerfile")) \
        else ""


def found(text, rel=None, plain=False):
    """-> [(name, start, end)] of each secret `text` writes out, in order,
    `start` and `end` around its value. `rel` is the file it is the text of,
    None for what a tool printed."""
    kind = kind_of(rel)
    out, past = [], 0
    for m in START.finditer(text):
        at = max(0, m.start() - NEAR)
        left = BEFORE.search(text, at, m.start()).start()
        right = AFTER.match(text, m.end(), m.end() + NEAR).end()
        name = text[left:right].rpartition(".")[2]
        if m.start() < past or not says(name):
            continue
        ahead = text[at:left].rpartition("\n")[2]
        span = value_at(text, right, ahead, kind, name, plain)
        if span is not None:
            out.append((name,) + span)
            past = span[1]
    return out


def value_at(text, right, ahead, kind, name, plain):
    """-> (start, end) of the secret the name that ends at `right` is set to,
    None for none. `ahead` is the line before the name."""
    end = right + 700
    if kind != "code" and re.search(r"<(?:[\w.-]+:)?\Z", ahead):
        v = ELEMENT.match(text, right, end)
        return v.span("v") if v and literal(v["v"], name, True, plain) else None
    pair = PAIR.match(text, right, end) if PAIR_LEAD.search(ahead) else None
    sep = pair or SET.match(text, right, end)
    if sep is None:
        return None
    v = QUOTED.match(text, sep.end(), end)
    if v:
        filled = v["pre"].lower().strip("rbu@") and "{" in v["v"]
        a_type = kind == "code" and ONE_OF.match(text, v.end())
        return v.span("v") if not filled and not a_type and literal(
            v["v"], name, True, plain) else None
    v = BARE.match(text, sep.end(), end)
    if v is None or kind == "code":
        return None
    lead, stop = pair or LEAD.match(ahead), v.end()
    if ahead[-1:] in ("'", '"') and v.group().endswith(ahead[-1]):
        stop -= 1
    if kind != "config" or not lead or not TO_END.match(text, v.end()):
        kind, plain = "", True
        stop = v.start() + len(re.split(r"[;,&)\]}\"'`<]", v.group())[0])
        tight = not pair and sep["sep"] == "=" and re.search(
            r"(?:^|[\s\"'`;(,{])-{0,2}\Z", ahead)
        if not tight and not (lead and TO_END.match(text, stop)):
            return None
    return (v.start(), stop) if literal(
        text[v.start():stop], name, bool(kind), plain) else None


def values(text, rel=None, plain=False):
    """-> {(name, which one of that name it is): secret} for those `text`
    writes out (`found`)."""
    out, count = {}, {}
    for name, a, b in found(text, rel, plain):
        count[name] = count.get(name, 0) + 1
        out[name, count[name]] = text[a:b]
    return out


def cut(text, held):
    """-> (the pieces of `text` around each place a secret of `held`
    (`values`) stands, the key in `held` of the secret at each)."""
    keys = {}
    for key, value in held.items():
        keys.setdefault(value, key)
    parts = re.split("(" + "|".join(re.escape(v) for v in sorted(
        keys, key=len, reverse=True)) + ")", text)
    return parts[::2], [keys[v] for v in parts[1::2]]


def filled(pieces, keys, held):
    """-> the text `cut` took apart, with the secrets of `held`, None when
    one is not there."""
    if any(k not in held for k in keys):
        return None
    return "".join(p + v for p, v in zip(
        pieces, [held[k] for k in keys] + [""]))
