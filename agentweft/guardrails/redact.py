"""a provider key or a secret of the place never reaches a file the run writes.

an answer, a gate's output or a provider's error can quote one: a model that
printed its environment, a test that echoed it, a cli that named the key it
was refused with. whatever writes a recording or the run's record passes its
text through here as it writes it, and what the runner itself reads and
compares stays as it was said: `keys` alone goes over an answer as it is taken.
"""
import json
import re
import threading
from xml.sax.saxutils import escape

# the key prefix and at least a few of its characters, so the bare prefix in
# prose is left alone
KEY = re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}")
SAID = "sk-ant-REDACTED"
# a key of another shape (a gateway's bearer token, a proxy's key) is
# redacted by its value: each value a key file handed, this process
HANDED = set()
# shorter than this, a value is ordinary text more often than a key, and
# redacting it would blank a word out of every later line of the process: a
# key file holding less is refused (`connectors.key_refused`)
SHORTEST = 20
# a line break an error or a wrapped line puts inside a key, with the indent
# after it: as it is, or as the two letters a json text spells it with
BREAK = r"(?:(?:\r?\n|(?:\\r)?\\n)[ \t]*)?"
# {secret: (the file of the place that sets a name to it, the name, which one
# of that name)} for the files git does not have as the run started
# (`secretline`)
WRITTEN = {}
HIDDEN = "<hidden>"
# with a digit or a sign in it, a value this long is no word of the language
ODD = re.compile(r"(?=.*[A-Za-z])(?=.*[^A-Za-z_\-]).{8,}", re.S)
# the files of a run's folder that hold its task and its goal
ASKED = ("task.md", "goal.md")
# the start of a test's id, which a later leg finds the test by: a space stands
# in it only inside the brackets of its values
IN_ID = re.compile(r"\.\w+::[^\s\"]*\Z|\.\w+::[^\s\"\[]*\[[^\]\n\"]*\Z")
# after a page's or a socket's host, digits before a query or a fragment that
# holds an `@` are a port; a database's url has its password there
URL_PASSWORD = re.compile(
    r"\b((?i:https?|wss?)://[^/\s:@]*:(?!\d{1,5}[?#])"
    r"|(?!(?i:https?|wss?)://)\w+://[^/\s:@]*:)([^/\s@]*)(?=@)")
# fewer than 20 letters alone, with the dots that may end a sentence, are a word
# (`bearer authentication`). a provider key hidden in it already may carry its
# number
BEARER = re.compile(r"(\bbearer\s+)(?![A-Za-z]{1,19}\.*(?![A-Za-z0-9._~+/=-]))"
                    r"([A-Za-z0-9._~+/=-]{8,}(?:<\d+>)?)", re.I)
lock = threading.Lock()


def written(value, where=("", "", 1)):
    """remembers `value`, a secret a file of the place writes out (`where`,
    as WRITTEN has it), so it is hidden wherever it shows up later. one that
    may be a word is left: it would be blanked out of every line that says
    it."""
    if ODD.fullmatch(value):
        with lock:
            WRITTEN.setdefault(value, tuple(where))


def spelt(value):
    """-> every way a file of the run spells `value`: as it is, in json, in
    json inside json, and in xml."""
    out = [value]
    for ascii_only in (True, False):
        once = json.dumps(value, ensure_ascii=ascii_only)[1:-1]
        out += [once, json.dumps(once, ensure_ascii=ascii_only)[1:-1]]
    marks = {'"': "&quot;"}
    out += [escape(value), escape(value, marks),
            escape(value, dict(marks, **{"'": "&#x27;"})),
            escape(value, dict(marks, **{"'": "&apos;"}))]
    return list(dict.fromkeys(out))


def unwritten(text, said=lambda value: HIDDEN):
    """-> `text` with each value `written` remembers, in every spelling of it,
    replaced by what `said` gives for it, but for one inside a test's id."""
    with lock:
        values = sorted(((s, v) for v in WRITTEN for s in spelt(v)),
                        key=lambda p: len(p[0]), reverse=True)
    for spelling, value in values:
        if spelling in text:
            parts = text.split(spelling)
            text = parts[0]
            for part in parts[1:]:
                text += (spelling if IN_ID.search(text[-300:])
                         else said(value)) + part
    return text


def handed(value):
    """remembers `value`, a key just handed to a step, so it is redacted
    wherever it shows up later."""
    if isinstance(value, str) and len(value) >= SHORTEST:
        with lock:
            HANDED.add(value)


def keys(text, said=lambda key: SAID):
    """-> text with every provider key in it replaced by what `said` gives
    for it, a handed one also where line breaks cut it; anything that is not
    text, or text with no key in it, is handed back as it came."""
    if not isinstance(text, str):
        return text
    with lock:
        values = sorted(HANDED, key=len, reverse=True)
    out = text
    # before KEY, which would take the piece of a cut key up to its break and
    # leave the rest of it unknown
    if "\n" in out or "\\n" in out:
        for value in values:
            out = re.sub(BREAK.join(re.escape(c) for c in value),
                         lambda m: value if m.group() == value
                         else said(value), out)
    out = KEY.sub(lambda m: said(m.group()), out) if "sk-ant-" in out else out
    for value in values:
        if value in out:
            out = out.replace(value, said(value))
    return text if out == text else out


def carried(text, said):
    """-> `text` with the password of each url and each bearer token in it
    replaced by what `said` gives for it and the text just before it."""
    for pattern in (URL_PASSWORD, BEARER):
        text = pattern.sub(lambda m: m.group(1) + said(
            m.group(2), m.string[max(0, m.start(2) - 300):m.start(2)]), text)
    return text


def redact(text):
    """-> text as a record keeps it: no provider key (`keys`), no secret a
    file of the place writes out (`written`), none a url or the word bearer
    carries (`carried`), but for one inside a test's id, and none a name in it
    is set to (`secretline`); handed back as it came when it holds none."""
    from agentweft.guardrails import secretline

    if not isinstance(text, str):
        return text
    # line by line: after a line that ends on the word bearer, the path the
    # next one opens with would be taken for the token
    out = "\n".join(carried(
        line, lambda value, ahead: value if IN_ID.search(ahead) else HIDDEN)
        for line in unwritten(keys(text)).split("\n"))
    for _, a, b in sorted(secretline.found(out, plain=True), reverse=True,
                          key=lambda f: f[1]):
        out = out[:a] + HIDDEN + out[b:]
    return text if out == text else out


def redacted(value, by=redact):
    """-> value with every string inside it, at any depth, redacted."""
    if isinstance(value, str):
        return by(value)
    if isinstance(value, dict):
        return {k: redacted(v, by) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(redacted(v, by) for v in value)
    return value


def kept_text(text, name):
    """-> `text` as the file `name` of a run's folder takes it: a page for a
    person with all of `redact`, a file a program reads back with its text as
    it is but for the keys and the secrets the place writes out, whose marks
    break no json. what the person asked for stays as it was typed (ASKED):
    a later leg works on it."""
    if name in ASKED:
        return text
    return redact(text) if name.endswith((".md", ".txt", ".patch")) \
        else unwritten(keys(text))


def kept(data, name):
    """-> `kept_text` of bytes; those that are no text as they came."""
    try:
        return kept_text(data.decode("utf-8"), name).encode("utf-8")
    except ValueError:
        return data
