"""a provider key never reaches a file the run writes.

an answer, a gate's output or a provider's error can quote one: a model that
printed its environment, a test that echoed it, a cli that named the key it
was refused with. whatever writes a recording or the run's record passes its
text through here first.
"""
import re
import threading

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
lock = threading.Lock()


def handed(value):
    """remembers `value`, a key just handed to a step, so it is redacted
    wherever it shows up later."""
    if isinstance(value, str) and len(value) >= SHORTEST:
        with lock:
            HANDED.add(value)


def redact(text, said=lambda key: SAID):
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


def redacted(value):
    """-> value with every string inside it, at any depth, redacted."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: redacted(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(redacted(v) for v in value)
    return value
