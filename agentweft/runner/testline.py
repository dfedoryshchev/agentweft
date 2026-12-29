"""the one reader of an answer's `TEST:` line.

a name comes only from a plain line of the body, every HANDOFF block out: the
first that is not empty decides, whatever it says. a fenced one counts when no
visible line speaks. none may be said on any visible line in capitals, marked or
in the block, when no plain body line says otherwise. a marked line, or one in
the block, never names a test: it is `unread`, so what is said of it can say so.

it decides nothing yet: the red-test gate reads as it did, and keeps both
readings where the two differ (`Result.reads`).
"""
import re
from collections import namedtuple

from . import verbs

ABSENT, UNREAD, NONE = "absent", "unread", "none"
NAMED, UNREADABLE = "named", "unreadable"
KEY = "TEST:"
# `name` is one written apart from its file, `at` the index of the line read
# among the lines of the answer, None for none
Line = namedtuple("Line", "kind ids name why at")
PYTHON = re.compile(r"[^\s()`,:]+\.py\b")


def read(text):
    """-> the Line the answer `text` names its test on."""
    # the line ends an answer is written with, and no other: python's own
    # splitlines also cuts at a form feed or a U+2028 inside a line
    text = re.sub(r"\r\n?", "\n", text or "")
    lines = _bare(text).split("\n")
    shown = [i for i, _ in verbs.visible("\n".join(lines))]
    plain = dict((i, line.strip()[len(KEY):].strip())
                 for i, line in enumerate(lines)
                 if line.strip().startswith(KEY))
    for i in shown:
        if plain.get(i):
            return _words(plain[i], i)
    marked = [(i, head[1]) for i, head in (
        (i, verbs.key_of(line)) for i, line in verbs.visible(text))
        if head and head[0] == KEY[:-1] and not head[2] and head[3]]
    said = [(i, words) for i, words in marked if words.strip(" .`*_")]
    if said and _none(said[0][1]):
        return Line(NONE, [], "", "", said[0][0])
    for i in sorted(plain):
        if i not in shown and plain[i]:
            return _words(plain[i], i)
    if said:
        return Line(UNREAD, [], "", "", said[0][0])
    if marked:
        return Line(NONE, [], "", "", marked[0][0])
    return Line(ABSENT, [], "", "", None)


def _bare(text):
    """-> `text` with every HANDOFF block's lines empty, so a line keeps its
    place."""
    from .handoff import bounds

    lines = text.split("\n")
    while True:
        shown = verbs.visible("\n".join(lines))
        found, _ = bounds(shown)
        if found is None:
            return "\n".join(lines)
        for i in range(shown[found[0]][0], shown[found[1]][0] + 1):
            lines[i] = ""


def _none(said):
    from agentweft.guardrails.gates.redtest_gate import ONE

    from .ruling import says_none

    return says_none(said) and not ONE.match(_clean(said))


def _clean(said):
    return said.replace("`", "").strip().rstrip(".")


def _words(said, at):
    from agentweft.guardrails.gates.redtest_gate import FILE, NAME, read_test

    if _none(said):
        return Line(NONE, [], "", "", at)
    named, name, why = read_test(KEY + " " + " ".join(said.splitlines()))
    if not why:
        return Line(NAMED, named.split(), name, "", at)
    spaced = r"(?:::" + NAME + r")+\[[^\[\]]*\]"
    one = re.match(r"(" + FILE + spaced + r"|" + FILE + r"(?:::[^\s,]+)?)"
                   r"(?:\s+(\(.*\)))?$", _clean(said))
    if one and not one.group(1).startswith("-") \
            and _beside(one.group(2) or "", one.group(1)):
        return Line(NAMED, [one.group(1)], "", "", at)
    return Line(UNREADABLE, [], "", why, at)


def _beside(remark, test):
    """whether `remark`, "" or one in brackets after `test`, is only about it:
    one bracket from end to end that names no other test file."""
    depth = 0
    for n, c in enumerate(remark):
        depth += (c == "(") - (c == ")")
        if depth <= 0 and n < len(remark) - 1:
            return False
    own = test.split("::")[0].replace("\\", "/")
    return depth == 0 and all(
        own == f or own.endswith("/" + f)
        for f in (f.replace("\\", "/") for f in PYTHON.findall(remark)))


def differs(line, named, why, none):
    """-> {"now", "one"} when the reading the gate goes by (`named` as it runs
    it, `why` it cannot, `none` for a line it takes to say none was written)
    is not `line`'s, None when both read one thing. a line `unread` here is
    one the gate has never seen, so both read no test."""
    now = NONE if none else named.split() if named \
        else UNREADABLE if why else ABSENT
    one = line.ids if line.kind == NAMED else line.kind
    same = now == one or now == ABSENT and one == UNREAD
    return None if same else {"now": now, "one": one}
