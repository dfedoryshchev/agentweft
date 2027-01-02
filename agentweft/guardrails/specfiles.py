"""the spec files a run started with, held to the flow's rule for them.

`spec_files:` in flow.yaml says what a step may do to the spec (`TASK.md`,
`SPEC*.md` and `docs/spec*` from the top of the place, or the globs the
`spec_globs` setting names, `snapshot.is_spec`):

- `read-only`: nothing. a step that changes a spec file fails like a gate,
  goes back once with the file named, and the run stops if it is still
  changed after that. a fix has no business moving the line it is fixed
  against. the lines an answer of the operator's in this run rules
  (`Run.spec_opened`) may change, and no other.
- `additions`: a step may add lines. a line the run started with that is
  removed or rewritten stops the run for a ruling, each line quoted as it
  was and as it is now, unless a ruling in decisions.md quotes that line,
  or the line changed by exactly the one-word replacement the lines an
  `override:` answer named were rewritten by (`Run.ruled_replacement`).

the files are read by content: the start snapshot's hashes say which spec
files changed, and the text they had is read from the start commit (or from
the snapshot, for a file already loose or a place with no commit). a step
that commits its edit is read the same as one that leaves it in the work
tree, and a commit cannot make an edit look like the start.
"""
import difflib
import re

from agentweft.guardrails.gates.base import Result
from agentweft.guardrails.snapshot import NOT_KEPT, _read, changed

NAME = "spec-files"
READ_ONLY = "read-only"
ADDITIONS = "additions"
MODES = (READ_ONLY, ADDITIONS)


def _text(data):
    return "" if data is None else data.decode("utf-8", "replace")


def _was(start, rel):
    """-> the text spec file `rel` had at the start. one that was not kept
    is a line saying so, which no change leaves standing: read as "", a line
    taken out of it would pass as lines added."""
    return "(" + NOT_KEPT + ")" if start.unkept(rel) \
        else _text(start.before(rel))


def changes(start):
    """-> [(path from the place, its text at the start, its text now)] for
    each spec file that is not as the run found it. a file that was not
    there, or is gone, has "" for that side."""
    if start is None or not start.hashed:
        return []
    now = start.hashes()[1]
    out = []
    for rel in changed(start.specs, now):
        was = _was(start, rel) if rel in start.specs else ""
        out.append((start.from_place(rel), was,
                    _text(_read(start.root / rel)) if rel in now else ""))
    return out


def lost(was, now):
    """-> [(its line number at the start, the line, what is there now or
    None when it is gone)] for each line of `was` that `now` removed or
    rewrote. blank lines and trailing spaces do not count."""
    old = [l.rstrip() for l in was.split("\n")]
    new = [l.rstrip() for l in now.split("\n")]
    out = []
    match = difflib.SequenceMatcher(None, old, new, autojunk=False)
    for op, i1, i2, j1, j2 in match.get_opcodes():
        if op not in ("replace", "delete"):
            continue
        took = [l for l in new[j1:j2] if l.strip()] if op == "replace" else []
        for k in range(i1, i2):
            if not old[k].strip():
                continue
            out.append((k + 1, old[k], took.pop(0) if took else None))
    return out


def added(was, now):
    """-> how many lines `now` has that `was` did not, blank ones left out."""
    return len(new_lines(was, now))


# what an editor or a page shows as the end of a line and git and `split("\n")`
# do not
BREAK = re.compile("[\r\v\f\x1c-\x1e\x85\u2028\u2029]")


def new_lines(was, now):
    """-> [(its line number now, the line)] for each line of `now` that
    `was` did not have and that does not stand in for one `lost` names, or
    that has a BREAK more inside it than the one it stands in for, so another
    line. blank lines and trailing spaces do not count."""
    old = [l.rstrip() for l in was.split("\n")]
    new = [l.rstrip() for l in now.split("\n")]
    out = []
    match = difflib.SequenceMatcher(None, old, new, autojunk=False)
    for op, i1, i2, j1, j2 in match.get_opcodes():
        if op not in ("insert", "replace"):
            continue
        took = [l for l in old[i1:i2] if l.strip()] if op == "replace" else []
        for k in range(j1, j2):
            if not new[k].strip():
                continue
            if took and len(BREAK.findall(took.pop(0))) \
                    >= len(BREAK.findall(new[k])):
                continue
            out.append((k + 1, new[k]))
    return out


def became(was, now):
    """-> {its line number now: the line of `was` it stands in for, or None
    for a line added} for each line of `now` that `was` did not have. blank
    lines and trailing spaces do not count."""
    old = [l.rstrip() for l in was.split("\n")]
    new = [l.rstrip() for l in now.split("\n")]
    out = {}
    match = difflib.SequenceMatcher(None, old, new, autojunk=False)
    for op, i1, i2, j1, j2 in match.get_opcodes():
        if op not in ("insert", "replace"):
            continue
        took = [l for l in old[i1:i2] if l.strip()] if op == "replace" else []
        for k in range(j1, j2):
            if new[k].strip():
                out[k + 1] = took.pop(0) if took else None
    return out


def stayed(was, now):
    """-> {its line number now: its line number as the run found it} for
    each line of `now` that is a line of `was` left as it was, where lines
    added or rewritten around it may have moved it. trailing spaces do not
    count."""
    old = [l.rstrip() for l in was.split("\n")]
    new = [l.rstrip() for l in now.split("\n")]
    out = {}
    match = difflib.SequenceMatcher(None, old, new, autojunk=False)
    for op, i1, i2, j1, j2 in match.get_opcodes():
        if op == "equal":
            for k in range(j2 - j1):
                out[j1 + k + 1] = i1 + k + 1
    return out


def moved(was, now, mode=None):
    """-> [(line number, the line)] for every line a ruling has to quote for
    the change from `was` to `now` to stand: each line removed or rewritten,
    numbered as the run found it, and each line added, numbered as it is.
    an `additions` flow allows added lines, so under it they need none."""
    gone = [(n, line) for n, line, _ in lost(was, now)]
    return gone if mode == ADDITIONS else gone + new_lines(was, now)


NO_START = "(no start snapshot was taken, so the spec as the run found it" \
    " is not known)"


def texts_at_start(start):
    """-> [(path from the place, its text)] of every spec file as the run
    found it."""
    return [(start.from_place(rel), _was(start, rel))
            for rel in sorted(start.specs)] \
        if start is not None and start.hashed else []


def at_start(start, said=None):
    """-> every spec file as the run found it, each under its path from the
    place, read from the start commit or the snapshot and never from the
    work tree. `said` is {(path, line number): what stands there instead}."""
    if start is None or not start.hashed:
        return NO_START
    said = said or {}
    out = ["--- " + rel + "\n" + "\n".join(
        said.get((rel, n), line) for n, line in enumerate(
            text.rstrip("\n").split("\n"), 1))
           for rel, text in texts_at_start(start)]
    if not out:
        return "(the place had no spec file when the run started)"
    return "\n\n".join(out)


def diff(start):
    """-> the spec files' change since the run started, as a unified diff,
    or a line saying there is no change."""
    if start is None or not start.hashed:
        return NO_START
    found = changes(start)
    if not found:
        return "(no change: the spec files are as the run found them)"
    out = []
    for rel, was, now in found:
        # the start commit is read back through git, which with autocrlf
        # hands back LF for a file the work tree holds as CRLF
        out.extend(difflib.unified_diff(
            [l.rstrip() for l in was.split("\n")],
            [l.rstrip() for l in now.split("\n")],
            rel + " (as the run found it)", rel + " (now)", lineterm=""))
    if not out:
        return "(no change: the spec files are as the run found them)"
    return "\n".join(out)


def unruled_redo(left):
    """-> what a reviewer's ok turned into a redo carries back: the spec
    lines that moved with no ruling quoting them, `left` as ["path:line"]."""
    return ("the spec changed since the run started and no ruling in"
            " decisions.md quotes " + ("this line" if len(left) == 1
                                       else "these lines") + ": "
            + ", ".join(left) + ". put the spec back as the run found it, or"
            " ask for a ruling quoting each line")


ADDED = " (added)"


def closed(rel, was, now, opened):
    """-> each place of the change of the spec file `rel` from `was` to `now`
    that is not a line of `opened`, {(file, its line number at the start)}:
    the file itself when no line of it moved."""
    gone, new = lost(was, now), new_lines(was, now)
    return [rel + ":" + str(n) for n, _, _ in gone if (rel, n) not in opened] \
        + [rel + ":" + str(n) + ADDED for n, _ in new] \
        + ([] if gone or new else [rel])


def read_only(step, found, left=()):
    """-> the failed gate for a step that changed a read-only spec file.
    `left` names what it may not change (`closed`) in a run where an answer
    lets some lines change."""
    if left:
        return Result(NAME, False, step + " changed " + ", ".join(left)
                      + ", and this flow keeps the spec files read-only but"
                      " for the lines the operator's answer lets change. put"
                      " back what is named here and nothing else")
    return Result(NAME, False, step + " changed " + ", ".join(
        rel for rel, _, _ in found) + ", and this flow keeps the spec files"
        " read-only. put each back as the run found it")


def lines(n):
    return str(n) + " line" + ("" if n == 1 else "s")


SAME = "the same replacement "
SAME_AS = " as the ruled lines"


def same_replacement(a, b):
    """-> how the spec-files line says a line changed by the replacement the
    ruled lines made, `a` to `b`."""
    return SAME + "`" + a + "` to `" + b + "`" + SAME_AS


SAME_LINE = re.compile("; " + re.escape(SAME) + r"`(\w+)` to `(\w+)`"
                       + re.escape(SAME_AS) + r"\)")
RULED_AT = " (ruling "
COVERED = "each covered by a ruling: "
CITE_AT = re.compile(r":\d+" + re.escape(RULED_AT)
                     + r"(?=\d{4}-\d\d-\d\d \d\d:\d\d )")


def replaced_lines(detail):
    """-> [(the ruling's stamp, a, b, ["path:line"])] read from a passing
    spec-files line (`passed`): the lines it let change by the replacement
    the ruled lines made, grouped by ruling and replacement, in order. the
    stamp is read back from the last `(ruling ` before its marker that a
    date follows, since a ruling's heading may hold any text."""
    detail = detail or ""
    out = []
    lo = 0
    for m in SAME_LINE.finditer(detail):
        heads = list(CITE_AT.finditer(detail, lo, m.start()))
        lo = m.end()
        if not heads:
            continue
        at = heads[-1].end() - len(RULED_AT)
        top = detail.rfind(COVERED, 0, at)
        # each entry ends on its own `)`, so the one before it ends on `), `
        begin = max(top + len(COVERED) if top != -1 else 0,
                    detail.rfind("), ", 0, at) + 3)
        cite = detail[begin:at]
        key = (detail[heads[-1].end():m.start()], m.group(1), m.group(2))
        for got in out:
            if got[:3] == key:
                got[3].append(cite)
                break
        else:
            out.append(key + ([cite],))
    return out


def passed(found, ruled):
    """-> the passing line for spec files that only gained lines, or whose
    removed and rewritten lines a ruling covers. `ruled` is [(path, line
    number, the ruling's stamp)]."""
    said = []
    for rel, was, now in found:
        said.append(rel + ": " + lines(added(was, now)) + " added")
    line = "; ".join(said) + ", no line the run started with removed or" \
        " changed"
    if ruled:
        line = "; ".join(said) + ". removed or changed, " + COVERED \
            + ", ".join(rel + ":" + str(n) + " (ruling " + by
                                    + ")" for rel, n, by in ruled)
    return Result(NAME, True, line)


def held(left):
    """-> the line for the record when lines the run started with are gone
    or rewritten and no ruling covers them. `left` is [(path, line number,
    the line, what is there now or None)]."""
    return Result(NAME, False, lines(len(left)) + " of the spec the run"
                  " started with removed or rewritten, and no ruling quotes "
                  + ("it" if len(left) == 1 else "them") + ": " + ", ".join(
                      rel + ":" + str(n) for rel, n, _, _ in left))
