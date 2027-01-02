"""what a constraint a step handed on stands as now: a MUST NOT MISS line that
opens on `<file>:<lines>` was true of the lines the step read, and the run may
have changed them since. what the step wrote is never judged: only whether the
lines it cites still read as they did when it was kept (`seen`). a changed
line may still say the same, so a constraint is never said to bind no more:
what binds is what the file says now."""
from . import ruledspec, ruling

LINES_MOST = 12


def seen(workdir, line):
    """-> [the file, its first cited line, [a hash of each cited line]] of the
    constraint `line` as the place is now, None when it cites no line that
    can be read. a hash, since it goes on disk and the line may be private."""
    from .asking import seen_of
    from .brief import where_of

    at = where_of(line)
    if at is None or at[2] - at[1] >= LINES_MOST:
        return None
    try:
        lines = ruling.lines_of(workdir, *at[:3])[0]
    except (OSError, ValueError):
        return None
    return lines and [at[0], at[1],
                      [seen_of(l) for l in lines[at[1] - 1:at[2]]]]


def in_form(at):
    """whether `at`, read back from disk, is what `seen` gives."""
    return isinstance(at, list) and len(at) == 3 and isinstance(at[0], str) \
        and type(at[1]) is int and at[1] > 0 and isinstance(at[2], list) \
        and bool(at[2]) and all(isinstance(h, str) for h in at[2])


def said(run, kept):
    """-> `kept`, [(a constraint, what goes with it)], with each constraint as
    it is handed on now: as written while its lines read as they were seen;
    at the lines' new number where they only moved; with the lines as they
    are now, or that the file has no such line, where a spec line it cites
    changed and the operator's answer lets it; else followed by that they
    changed.
    none is left out: what a line said may have gone into another."""
    page = Page(run)
    return [(page.of(line), more) for line, more in kept]


class Page(object):
    """the constraints handed on at once: each file they cite is read once,
    and the place is looked through for changed spec lines once."""

    def __init__(self, run):
        self.run, self.files, self.words, self.ruled = run, {}, {}, None

    def read(self, rel, start=None):
        """-> (the lines of `rel` now, or as the run found it, a hash of each,
        {a hash: its line numbers}), None for a file that cannot be read."""
        from .asking import seen_of

        key = (rel, start is None)
        if key not in self.files:
            try:
                lines = ruling.lines_of(self.run.workdir, rel, 1, 1, start)[0]
            except (OSError, ValueError):
                lines = None
            hashes = [seen_of(l) for l in lines or ()]
            self.files[key] = None if lines is None else (
                lines, hashes, _numbered(hashes))
        return self.files[key]

    def of(self, line):
        """-> the constraint `line` as it stands now."""
        from .brief import where_of

        kept = self.run.seen_at.get(line)
        if not kept:
            return line
        rel, first, was = kept
        now = self.read(rel)
        if now is None:
            there = ruling.now_read(self.run.workdir, rel)
            return line + (" (the cited file is not there now)"
                           if there == (None, "") else "")
        found = _found(now, was)
        if first in found:
            return line
        start = self.read(rel, getattr(self.run, "start", None)) or ([], [], {})
        before = _found(start, was)
        if len(found) == 1 and len(before) < 2 and any(
                l.strip() for l in now[0][found[0] - 1:][:len(was)]):
            return _cite(rel, found[0], len(was)) + " - " + where_of(line)[
                3] + " (at line " + str(first) + " when it was kept)"
        at = first if first in before else before[0] if len(before) == 1 \
            else None
        lines = [n for n in range(at or 0, (at or 0) + len(was))
                 if at and start[0][n - 1].strip()]
        ruled = self.changed(rel)
        if any(n in ruled for n in lines):
            return self.bound(line, rel, start[0], now[0], lines, ruled)
        return line + _changed(len(was) > 1)

    def changed(self, rel):
        """-> {line number at the start: (the operator's answer, the line put
        in its place)} of `ruledspec.changed` for the spec file `rel`, {} for
        any other file."""
        rel = ruling.path_of(rel)
        if rel not in self.run.spec_paths():
            return {}
        if self.ruled is None:
            self.ruled = ruledspec.changed(self.run)
        return dict((n, at) for (path, n), at in self.ruled.items()
                    if path == rel)

    def bound(self, line, rel, was, now, lines, ruled):
        """-> `line`, a constraint on `lines`, the numbers in `was`, the file
        as the run found it, of the lines with words it cites, one of which
        changed where the operator's answer lets it (`ruled`). their words
        are read in `now` only where each stands at its number in a file as
        long as it was; else what is known is that it has no such line."""
        from .brief import NOT_QUOTED, token_lines, where_of

        if rel not in self.words:
            self.words[rel] = (
                self.run.brief.shown(rel)[0], set(l.rstrip() for l in now),
                token_lines("\n".join(was), rel))
        shown, says, held = self.words[rel]
        path, first, last, note = where_of(line)
        d = [ruled[n][0] for n in lines if n in ruled][-1]
        if shown and len(now) == len(was) \
                and first <= lines[0] <= lines[-1] <= last and all(
                now[n - 1].rstrip() == (ruled[n][1] if n in ruled
                                        else was[n - 1].rstrip())
                for n in lines):
            many = last > first
            return _cite(path, first, last - first + 1) + " - " \
                + ruledspec.lets(d, "a line there" if many else "it") \
                + (". they now read" if many else ". it now reads") \
                + ' "' + " / ".join(shown[n - 1].strip() for n in lines) \
                + '"' + ruledspec.BINDS + (
                    ". a step wrote of " + ("them" if many else "it")
                    + " before the change: " + note if note else "")
        out = [n for n in lines if n in ruled
               and was[n - 1].rstrip() not in says]
        if not out:
            return line + _changed(last > first)
        return line + " (" + ("a" if len(lines) > len(out) == 1 else "the") \
            + " line" + ("s" if len(out) > 1 else "") + " it cites" + (
                ', "' + " / ".join(NOT_QUOTED if n in held else was[
                    n - 1].strip() for n in out) + '",' if shown else "") \
            + (" are no lines of " if len(out) > 1 else " is no line of ") \
            + rel + " now; " + ruledspec.lets(
                ruled[out[-1]][0], "them" if len(out) > 1 else "it") \
            + ruledspec.BINDS + ")"


def _numbered(lines):
    """-> {a line of `lines`: its numbers}."""
    out = {}
    for n, line in enumerate(lines, 1):
        out.setdefault(line, []).append(n)
    return out


def _found(text, was):
    """-> the line numbers at which the lines hashed `was` stand in `text`,
    as `Page.read` gives it."""
    _, hashes, at = text
    return [n for n in at.get(was[0], ())
            if hashes[n - 1:n - 1 + len(was)] == was]


def _changed(many):
    return " (the cited line" + ("s have" if many else " has") \
        + " changed since)"


def _cite(rel, first, many):
    return rel + ":" + str(first) + (
        "-" + str(first + many - 1) if many > 1 else "")
