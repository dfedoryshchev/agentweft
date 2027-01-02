"""the words behind a question's cites, for the person who answers it: the
line itself first, its file and number after it, so nobody opens a file to
learn what is asked. the question's record is left as the run wrote it."""
import re
from pathlib import Path

from agentweft.guardrails.redact import redact

from . import brief, handoff, ruling, verbs

# a line and a count that fit a picker without scrolling the answers away
LINE_MOST = 200
LINES_MOST = 4
WHOLE = "cut short above, whole in: agentweft questions {run}"
MORE = "and {n} more, in: agentweft questions {run}"
UNREAD = "{cite} could not be read: {why}"
REF = re.compile(r"(?<![\w./\\-])((?:[A-Za-z]:)?[\w./\\-]*\.\w+):(\d+)"
                 r"(?:-(\d+))?(?![\w-])")
CITE = re.compile(r"^[`'\"]?(?P<ref>[^\s`'\"]+?:\d+(?:-\d+)?)[`'\"]?"
                  r"(?=\s|,|:|$)")
AFTER = re.compile(r"^(?:\s+-\s+|\s*[,:]\s*|\s+)")
CONTRADICTS = re.compile(r"the request contradicts .+?\. which one holds\?")
CONFLICT_ASKS = "the request contradicts the spec. which one holds?"
THE_SPEC, THE_REQUEST = "the spec: ", "the request says: "
ALSO = "also in the spec: {words} ({ref})"
STAYS = '; it stays as it is unless the answer holds the sentence "' \
    + ruling.OPENS_FILE + '"'
TOO = "the step cites too: "


def held(words):
    """-> (a quoted line within LINE_MOST, with no list mark at its start,
    whether it was cut), its quote closed after the cut."""
    words = " ".join(re.sub(r'^"\s*[-*+]\s+', '"', words.strip()).split())
    if len(words) <= LINE_MOST:
        return words, False
    at = words.rfind(" ", 0, LINE_MOST)
    return words[:at if at > 0 else LINE_MOST].rstrip() + "..." + (
        '"' if words.startswith('"') else ""), True


def read(ref, place):
    """-> (the words of the lines `ref` names in `place` as they are now,
    quoted, "") or (None, why they cannot be shown), the why "" where
    `place` holds no such file."""
    m = REF.match(ref)
    if m is None or not place or ruling.under(place, m.group(1)) is None:
        return None, ""
    rel, first = m.group(1), ruling.line_no(m.group(2))
    last = ruling.line_no(m.group(3) or m.group(2))
    if brief.names_secret(rel):
        return None, "that file may hold a secret"
    text, why = ruling.now_read(place, rel)
    if text is None:
        return None, why.partition(": ")[2]
    lines = text.removesuffix("\n").split("\n")
    if not 1 <= first <= last <= len(lines):
        return None, "the file has " + str(len(lines)) + " lines"
    words = " ".join(" ".join(lines[first - 1:last]).split())
    return (redact('"' + words + '"'), "") if words else \
        (None, "the line is empty")


def split(cite):
    """-> (what `cite`, a CITES line, names, the words it says of it)."""
    m = CITE.match(cite)
    if m:
        return m.group("ref"), AFTER.sub("", cite[m.end():], count=1).strip()
    head, dash, words = cite.partition(' - ')
    return (head.strip(), words.strip()) if dash else ("", cite.strip())


def cites(text):
    return [split(c.strip()) for c in verbs.parse(text or "").cites]


def of_text(text, title, place, conflict=False):
    """-> (the lines that say what each line `text` cites or `title` names
    holds, whether one the step quoted was cut): the words the step quoted
    where it quoted them, else as they are in `place`, which the question's
    record does not hold. a cited line that cannot be read is said so; a name
    in the title that is no file there (a host and its port, a time) is none
    of its lines."""
    found, out, cut = cites(text), [], False
    named = [m.group(0) for m in REF.finditer(title)
             if not any(one_line(r, m.group(0)) for r, _ in found)]
    for ref, words in found + [(n, "") for n in dict.fromkeys(named)]:
        line, quoted = CITE.match(ref), re.search(r"\w", words)
        if line and not quoted:
            words, why = read(ref, place)
            if words is None:
                if why or ref not in named:
                    out.append(UNREAD.format(cite=ref, why=why or "there is no"
                                             " such file in the run's folder"))
                continue
        words, short = held(words)
        bare = words.strip('".').lower()
        if bare and bare in title.lower() and ref in title:
            continue
        cut = cut or bool(short and quoted)
        if ref.lower() == "the request":
            out.append(THE_REQUEST + words)
        else:
            out.append((THE_SPEC if conflict and line else "") + words
                       + (" (" + ref + ")" if ref else ""))
    return out, cut


def one_line(a, b):
    """whether two cites share a line, whichever separator each has."""
    from .front import overlaps

    a, b = a.replace("\\", "/"), b.replace("\\", "/")
    return a == b or overlaps(a, b)


def spec_lines(q):
    """-> [(`file:line`, the words quoted of it)] of each spec line the
    conflict `q`, a question or its Asking, cites; [] for any other."""
    said = [split((c.get("text") or "").strip()) if "file" not in c
            else (c["file"] + ":" + str(c["line"]), c.get("quote") or "")
            for c in q.get("cites") or []] if q.get("kind") == "conflict" \
        else []
    return [(ref, words) for ref, words in said if REF.fullmatch(ref)]


def shut(leg):
    """-> the spec files of which an `override:` to the conflict that stopped
    the run in folder `leg` lets only the cited lines change, unless the
    answer itself names the file (`ruling.files_to_change`): not one the
    request names to change. [] where that is not known: no record, an
    earlier leg, whose answers may have opened more, and a flow that is not
    `read-only`, where a ruled line's replacement goes on to other lines."""
    from agentweft.guardrails import snapshot, specfiles

    from . import manifest, task
    from .config import config_of

    record, start = manifest.load(leg), snapshot.load(leg)
    if record is None or start is None or not start.hashed or \
            manifest.legs(leg) != ([Path(leg)], None):
        return []
    try:
        if config_of(record.data).get("spec_files") != specfiles.READ_ONLY:
            return []
        specs = [start.from_place(rel) for rel in sorted(start.specs)]
        request = task.saved(Path(leg)) or ""
    except Exception:
        return []
    named = ruling.files_to_change("", request, specs)
    return [rel for rel in specs if rel not in named]


def also(q, page, place, kept=(), room=LINES_MOST):
    """-> a line for each other line of a spec file the conflict `q` cites
    that the step's own reasons or its lines not to miss name in `page`, its
    answer, one of a file in `kept` (`shut`) said to stay, `room` of them,
    then one that names the rest by file and line, as the question's record
    does not hold them; none once a quoted line no longer reads so at its
    number: the numbers are then those of another text."""
    cited = spec_lines(q)
    for ref, words in cited:
        now = " ".join((read(ref, place)[0] or "").split())
        if " ".join(words.strip('"').split()) not in now:
            return []
    shown, out = [ref for ref, _ in cited], []
    files = set(REF.match(ref).group(1) for ref in shown)
    block = handoff.parse(page or "")
    for item in list(block["because"]) + list(block["must_not_miss"]):
        for m in REF.finditer(str(item)):
            words = read(m.group(0), place)[0] if m.group(1) in files and not \
                any(one_line(r, m.group(0)) for r in shown) else None
            if words is not None:
                shown.append(m.group(0))
                out.append((ALSO + STAYS if m.group(1) in kept else ALSO)
                           .format(words=held(words)[0], ref=m.group(0),
                                   file=m.group(1)))
    rest = shown[len(cited) + room:]
    return out[:room] + ([TOO + ", ".join(rest)] if rest else [])


def lines(q, title, text=None, place=None, page="", kept=()):
    """-> what stands under the question `q`'s `title`: a line for each line
    it cites, LINES_MOST of them, the step's other ones (`also`) where there
    is room, then where the rest of what the question holds is read. `text`
    is the part of a question of several parts, all of `q`'s when None;
    `page` is the asking step's answer and `kept` its run's `shut`."""
    conflict = q.get("kind") == "conflict"
    out, cut = of_text(q.get("text") if text is None else text, title, place,
                       conflict)
    more, room = len(out) - LINES_MOST, max(0, LINES_MOST - len(out))
    out = out[:LINES_MOST] + (also(q, page, place, kept, room)
                              if conflict and page else [])
    return out + ([MORE.format(n=more, run=q.get("id"))] if more > 0 else
                  [WHOLE.format(run=q.get("id"))] if cut else [])


def retitled(title, said):
    """-> `title` with a conflict's spec lines named as the spec, `said`
    the lines under it, which hold their words."""
    return CONTRADICTS.sub(CONFLICT_ASKS, title) if any(
        l.startswith(THE_SPEC) for l in said) else title


def headline(q, first):
    """-> `first`, the one line the question `q` is named by where nothing
    stands under it, a conflict's with its first spec line's own words."""
    said = [held(words)[0] + " (" + ref + ")" for ref, words in spec_lines(q)
            if words]
    if not said:
        return first
    more = " and " + str(len(said) - 1) + " more" if said[1:] else ""
    return CONTRADICTS.sub(lambda m: "the request contradicts the spec: "
                           + said[0] + more + ". which one holds?", first)
