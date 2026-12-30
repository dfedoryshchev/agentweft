"""a secret written as a plain line: a name that says secret, set to a literal.

`DB_PASSWORD=...` has no shape of its own, as a token or a connection string
has, so the name is what tells it. `found` is the one reading of it, a name
that says secret and then the first value written out before its statement
ends: the start snapshot keeps a file with such a line without the value, the
brief does not quote the line, and the run's record hides the value.

a value that is no literal is none: empty, a gap to fill in, another
variable, a call, a type, a word on or off, a path, a sentence.
"""
import re

CODE = tuple("py pyi js jsx mjs cjs ts tsx mts cts cs vb fs java kt kts scala"
             " groovy go rs rb php swift c h cc cpp hpp m dart lua ex exs vue"
             " svelte css scss sql tf tfvars hcl toml json jsonc".split())
CONFIG = tuple("env yaml yml ini cfg cnf conf properties sh bash zsh fish ps1"
               " psm1 bat cmd xml config props targets".split())
# the settings files whose value runs on to the end of its line
LINED = tuple("env ini cfg cnf conf properties yaml yml".split())
# how much of a line is read around a name, so a file of one long line costs
# no more than its length
NEAR = 80
BACK = 300

START = re.compile(r"passw(?:or)?d|pwd|passphrase|secret|token|credential"
                   r"|(?-i:(?<![A-Za-z])pass|Pass|PASS)(?![a-z])"
                   r"|(?:api|private|access|signing|encryption|account|licen[sc]e"
                   r"|subscription|storage)[_-]?key", re.I)
WORDS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
KEYS = ("api", "private", "access", "secret", "signing", "encryption",
        "account", "license", "licence", "subscription", "storage")
SAYS = ("password", "passwd", "pwd", "passphrase", "secret", "secrets",
        "token", "credential", "credentials") + tuple(k + "key" for k in KEYS)
# a name that ends in one of these speaks of a secret and holds none
ABOUT = frozenset(
    "algorithm arn attempts chars class count description endpoint env error"
    " expiration expires expiry field file format header help helper hint host"
    " id index input kind label len length limit line lines max message method"
    " min mode name names param path pattern placeholder policy port prefix"
    " provider range re ref regex required rule rules size store suffix text"
    " timeout title ttl type uri url usage used user var variable version"
    .split())

AFTER = re.compile(r"[\w\-]*")
QUOTE = r"""\\{0,3}["'`]"""
CLOSE = "(?:" + QUOTE + r")?\]?"
SET = re.compile(
    CLOSE + r"""(?:[ \t]*\{[^{}\n]{0,40}\}|[ \t]+As[ \t]+\w{1,40})?"""
    r"""(?:[ \t]*[?!]?:[ \t]*[A-Za-z][\w.\[\]<>| ?]{0,40}?(?=[ \t]*=))?"""
    r"""[ \t]*(?P<sep>=>|:=|=(?![=~>])|:(?![:=]))"""
    r"""[ \t]*(?:\r?\n[ \t]*(?=["'`@]))?""")
# what a value falls back on: `given.password || '...'`, `x["Password"] ?? "..."`
FALLS = r"""(?:\|\||\?\?=?|\bor\b)\s{0,40}(?=["'`])"""
FALLS_NOW = re.compile("(?:" + QUOTE + r")?[)\]]{0,3}[ \t]*" + FALLS)
FALLS_ON = re.compile(r"""(?:[^;,\n()"'`]|"[^"\n]{0,80}"|'[^'\n]{0,80}'"""
                      r"""|\([^()\n]{0,80}\)){0,200}?""" + FALLS)
# `getenv("DB_PASSWORD", "...")`
HANDED = re.compile(r"""["'],[ \t]{0,3}(?=["'`])""")
QUOTED = re.compile(r'(?P<pre>[A-Za-z@$]{0,2})(?P<q>"""|' + "'''|" + QUOTE
                    + r")(?P<v>[^\n]{0,500}?)(?<!\\)(?P=q)")
# a type that lists its words, `'omit' | 'include'`
ONE_OF = re.compile(r"[ \t]*\|(?!\|)")
ELEMENT = re.compile(r"(?:\s[^<>\n]{0,100})?>(?P<v>[^<>\n]{1,300})</")
CHILD = re.compile(r"""["'][^<>\n]{0,100}>\s{0,40}<value>(?P<v>[^<>\n]{1,300})</""",
                   re.I)
# a pair written as two: `key="..." value="..."`, `- name: ...` over `value: ...`
PAIR = re.compile(CLOSE + r"""[ \t]*(?:,\s{0,40}|\s{1,40})["']?value["']?"""
                  r"""[ \t]*[:=][ \t]*""", re.I)
PAIR_LEAD = re.compile(r"""(?:\bkey|\bname)["']?[ \t]*[:=][ \t]*["']?\Z""", re.I)
TURNED = re.compile(r"""\bvalue="(?P<v>[^"<>\n]{1,300})"\s+(?:key|name)="\Z""",
                    re.I)
BARE = re.compile(r"""[^\s"'`]\S{0,500}""")
# a yaml anchor or tag before the value
MARKED = re.compile(r"[&!][\w!./-]*[ \t]+")
# a yaml value under its name
UNDER = re.compile(CLOSE + r""":[ \t]*(?P<block>[|>][+-]?\d?)?[ \t]*\r?\n"""
                   r"""(?P<pad>[ \t]+)(?P<v>[^\s#"'][^\n]{0,500})""")
# what may stand before the name on a line that sets it
LEAD = re.compile(r"""\s*(?:(?:export|set|env|ENV|ARG|E|-|>|\#|;|//)\s+"""
                  r"""|\$env:)*["']?\Z""")
IN_LINE = re.compile(r"""(?:^|[\s"'`;(,{])-{0,2}\Z""")
IN_MAP = re.compile(r"\{(?:[^{}]*,)?\s*\Z")
TO_END = re.compile(r"""[ \t]*(?:[,;][ \t]*)?(?:(?:\#|//)[^\n]*)?\r?(?:\n|\Z)""")
STOPS = re.compile(r"""[;,&)\]}"'`<]""")
# in a text of code a line break is two letters
ESCAPED = re.compile(STOPS.pattern + r"""|\\+[nrt"']""")

# `${NAME:-the value}`
DEFAULT = re.compile(r"""\$\{\w+:?[-=]["']?(?P<v>[^}"'\n]*)["']?\}""")
GAP = re.compile(r"""<[a-z][^<>]*>|\{.*\}|\*[a-z_]+|%\w+%|(?:%[sdr]|\W)*%[sdr]\W*"""
                 r"""|\$(?:[({].*|\w|(?-i:[a-z_]+|[A-Z_][A-Z0-9_]*))|#\{.*"""
                 r"""|&lt.*|\[.*\]|(.)\1*|\.\.\..*|.*(?:\$\{|\{\{|\\[wdsbS]).*""",
                 re.I | re.S)
FILL_IN = re.compile(r"(?:change|replace|fill|insert|put|enter|set)[-_ ]?(?:me|it"
                     r"|this|in|here|your)\b.*|your[-_].*"
                     r"|x{3,}.*|.*(?:redacted|placeholder|example|dummy).*"
                     r"|to-?do|tbd|n/?a|not[-_]?set|unset", re.I)
SWITCH = frozenset(
    "true false null none nil undefined yes no on off string str text number"
    " int bytes bool boolean object any required optional default write read"
    " self this secretstr empty missing invalid valid unknown"
    " same-origin include omit".split())
CALL = re.compile(r"[A-Za-z_][\w.]*[(\[].*[)\]][;,]?")
DOTTED = re.compile(r"[A-Za-z_]\w*(?:(?:\?|!)?\.[A-Za-z_]\w*)+[;,)]*")
VARIABLE = re.compile(r"[A-Z]+(?:_[A-Z]+)+(?:_?\d)?")
PATH = re.compile(r"(?:https?://|\.{0,2}/|~/|[A-Za-z]:[\\/])[\w.~\\/:-]*")
PLAIN = re.compile(r"[A-Za-z]+(?:[-_.:/][A-Za-z]+)*(?:[-_]?\d|[-_])?")
# a word of a text with spaces that no sentence has: letters around a digit
MIXED = re.compile(r"(?=\S*[A-Za-z]\S*\d|\S*\d\S*[A-Za-z])\S{6,}")
SHORTEST = 4


def says(name):
    """whether `name` says that what it is set to is a secret."""
    words = [w.lower() for w in WORDS.findall(name)]
    while words and words[-1].isdigit():
        words.pop()
    if not words or words[-1] in ABOUT:
        return False
    return words[-1] == "pass" or any(w.endswith(SAYS) for w in words) or any(
        b == "key" and a in KEYS for a, b in zip(words, words[1:]))


def literal(value, name, whole, plain):
    """whether `value`, what `name` is set to, is a secret written out.
    `whole` says that it can be no reference to one, in quotes as it is or
    in a settings file. with `plain`, a word of letters is none: it is a
    test's or a sentence's."""
    said = value.strip()
    if len(said) < SHORTEST or GAP.fullmatch(said) or FILL_IN.fullmatch(said) \
            or said.lower() in SWITCH:
        return False
    if re.search(r"\s", said):
        words = said.split()
        return len(words) < 7 and any(MIXED.fullmatch(w) for w in words)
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
    # `pass` alone is a result's word as often
    return not (PLAIN.fullmatch(said) and (plain or name == "pass" or all(
        w.endswith(SAYS) or w in KEYS + ("key", "db", "user", "new", "old")
        for w in letters)))


def kind_of(rel):
    """-> how a file sets a name: "code", where a value with no quotes is a
    name; "lined" and "config", where it is the value, to its line's end in
    the first; "" for any other text and for what a tool printed."""
    name = (rel or "").replace("\\", "/").rsplit("/", 1)[-1].lower()
    end = name.rpartition(".")[2]
    if "." in name and end in CODE:
        return "code"
    if end in LINED or name.startswith(".env"):
        return "lined"
    return "config" if end in CONFIG or name.startswith("dockerfile") else ""


def found(text, rel=None, plain=False):
    """-> [(name, start, end)] of each secret `text` writes out, in order,
    `start` and `end` around its value. `rel` is the file it is the text of,
    None for what a tool printed."""
    kind = kind_of(rel)
    out, past = [], 0
    for m in START.finditer(text):
        if m.start() < past:
            continue
        left, least = m.start(), max(0, m.start() - NEAR)
        while left > least and (text[left - 1].isalnum()
                                or text[left - 1] in "_.-"):
            left -= 1
        right = AFTER.match(text, m.end(), m.end() + NEAR).end()
        name = text[left:right].rpartition(".")[2]
        if not says(name):
            continue
        ahead = text[max(past, left - BACK):left].rpartition("\n")[2].lstrip(
            "\ufeff")
        span = value_at(text, left, right, ahead, kind, name, plain)
        if span is not None:
            out.append((name,) + span)
            past = max(right, span[1])
    return out


def open_quote(ahead):
    """-> the quote the end of `ahead` is inside of, "" for none."""
    inside = ""
    for m in re.finditer(r"""\\.|["'`]""", ahead):
        if m.group() == inside:
            inside = ""
        elif not inside and len(m.group()) == 1:
            inside = m.group()
    return inside


def value_at(text, left, right, ahead, kind, name, plain):
    """-> (start, end) of the secret the name from `left` to `right` is set
    to, None for none. `ahead` is the line before the name."""
    end = right + 900

    def held(a, b, whole, plain):
        given = DEFAULT.fullmatch(text, a, b)
        if given:
            a, b = given.span("v")
        return (a, b) if literal(text[a:b], name, whole, plain) else None

    if kind != "code" and re.search(r"<(?:[\w.-]+:)?\Z", ahead):
        v = ELEMENT.match(text, right, end)
        return held(*v.span("v"), True, plain) if v else None
    turned = TURNED.search(ahead)
    if turned:
        at = left - len(ahead)
        return held(at + turned.start("v"), at + turned.end("v"), True, plain)
    pair = child = None
    if PAIR_LEAD.search(ahead):
        child = CHILD.match(text, right, end)
        pair = PAIR.match(text, right, end)
    if child:
        return held(*child.span("v"), True, plain)
    sep = pair or SET.match(text, right, end)
    if sep is None:
        sep = FALLS_NOW.match(text, right, end) if kind in ("code", "") \
            else None
        if sep and not kind and re.search(r"\bor\s*\Z", sep.group(), re.I):
            sep = None
        if sep is None and kind == "code" and re.search(r"""\w\(["']\Z""",
                                                        ahead):
            sep, plain = HANDED.match(text, right, end), True
        if sep is None:
            return None
    sign = sep.groupdict().get("sep")
    # a name with no quote closed after it, in a text that is itself quoted
    inside = open_quote(ahead) if text[right:right + 1] not in tuple(
        "\"'`\\") else ""
    at = sep.end()
    if kind in ("code", "") and not inside \
            and text[at:at + 1] not in tuple("\"'`"):
        on = FALLS_ON.match(text, at, min(end, at + BACK))
        at = on.end() if on else at
    v = QUOTED.match(text, at, end)
    if v and v["q"] != inside:
        filled = v["pre"].lower().strip("rbu@") and "{" in v["v"]
        a_type = kind == "code" and ONE_OF.match(text, v.end())
        return None if filled or a_type else held(*v.span("v"), True, plain)
    under = UNDER.match(text, right, end) if kind == "lined" \
        or not kind and LEAD.match(ahead) else None
    if under and len(under["pad"]) > len(ahead) - len(ahead.lstrip()):
        said = under["v"].rstrip()
        if not under["block"] and re.match(r"-\s|[^\s:]+:(?:\s|\Z)", said):
            return None
        return held(under.start("v"), under.start("v") + len(said), True, plain)
    if kind != "code":
        marked = MARKED.match(text, at, end)
        at = marked.end() if marked else at
    v = BARE.match(text, at, end)
    if v is None or kind == "code" and not inside:
        return None
    lead, a, b = pair or LEAD.match(ahead), v.start(), v.end()
    if kind in ("lined", "config") and lead:
        if ahead[-1:] in ("'", '"') and v.group().endswith(ahead[-1]):
            b -= 1
        if TO_END.match(text, v.end()):
            return held(a, b, True, plain)
        if kind == "lined" and not pair:
            line = re.split(r"\s#|\n", text[a:end])[0].rstrip()
            if held(a, a + len(line), True, plain):
                return a, a + len(line)
    given = DEFAULT.match(text, a, end)
    b = given.end() if given else a + len((
        ESCAPED if inside and kind == "code" else STOPS).split(v.group())[0])
    if v.group()[0] == "{":
        return None
    in_map = kind in ("lined", "") and sign == ":" and IN_MAP.search(ahead)
    a_header = sign == ":" and inside and ahead[-1:] == inside \
        and text[b:b + 1] == inside
    tight = sign == "=" and text[at - 1] == "=" and IN_LINE.search(ahead)
    if not (in_map or a_header or tight
            or not inside and lead and TO_END.match(text, b)):
        return None
    in_map = bool(in_map and kind)
    return held(a, b, in_map, plain or not in_map)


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
