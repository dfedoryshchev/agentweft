"""each run of tests a gate or the runner reads, kept with the run.

a reading is a claim about what a tool printed. so the results file the
tool wrote and its plain console are kept in the run's folder under
`results/`, one pair per run of the tool, named by order, the reader and
the side (`003-red-first-without.xml`), so a later read of the run reads
them instead of running the tool again. the console's first line says which
shell it ran in: the colour variables and `PYTEST_ADDOPTS` change what
pytest prints and skips, and the code page what a pipe holds (a secret an
option there carries is hidden: `masked`). a kept file is
cut at CAP bytes and passes the redaction every line of the record passes. a
keep that cannot write is dropped: it never changes a reading. a run keeps
them unless the operator says not to (ASKED set to 0 in its environment).
"""
import json
import locale
import os
import re
import shlex
from pathlib import Path

from agentweft.guardrails import redact, secretline

FOLDER = "results"
CAP = 1000000
CUT = "\n[cut: the rest is not kept]\n"
SHELL = "shell: "
NAMED = ("PY_COLORS", "FORCE_COLOR", "NO_COLOR", "PYTEST_ADDOPTS")
ASKED = "AGENTWEFT_KEEP_RESULTS"
SECRET = re.compile(r"pass|pwd|secret|token|key|auth|cred", re.I)
USERINFO = re.compile(r"\b(\w+://[^/\s:@]*:)[^/\s@]*@")
QUOTED_USERINFO = re.compile(r"\b(\w+://[^/\s:@]*:)[^/@]*@")
HIDDEN = redact.HIDDEN
# one piece of a shell word: a character, an escaped one, a quoted part
PIECE = r"""[^ \t\r\n"'\\]|\\.|"(?:\\.|[^"\\])*"|'[^']*'"""
WORD = re.compile("(?:" + PIECE + ")+", re.S)
SPLITS = re.compile(r"(?:[ \t\r\n]|" + PIECE + ")*", re.S)
# a word after an option that is an option of its own, never its value
OPTION = re.compile(r"-[xvqslhV]+|-r[fEsxXpPwaAN]+|-[kmpcoWn].*"
                    r"|--[a-z][a-z_-]*(?:=.*)?", re.S)
URL_PASSWORD = re.compile(r"\b(\w+://[^/\s:@]*:)([^/\s@]*)(?=@)")
# a provider key hidden in it already may carry its number
BEARER = re.compile(r"(\bbearer\s+)([A-Za-z0-9._~+/=-]{8,}(?:<\d+>)?)", re.I)


def asked():
    """whether the test runs are kept: always, but with ASKED set to 0 in
    the runner's environment."""
    return os.environ.get(ASKED, "").strip() != "0"


def masked(opts):
    """-> pytest options `opts` with the value of each one a secret can ride
    in hidden: an option or `name=` whose name says it holds one (SECRET),
    and the password of a url (`scheme://user:<it>@`). a value is the whole
    shell word, its blanks in quotes among it, and one that opens with a
    dash is hidden too, unless it is an option pytest takes (OPTION). the
    options that change what pytest reads (`-x`, `-p no:junitxml`, `-rs`)
    stay, as they were written. options a shell cannot split, and options
    inside a value, are read by their blanks alone (`by_blanks`)."""
    if opts is None:
        return None
    if not SPLITS.fullmatch(opts):
        return by_blanks(opts)
    out, hide = [], False
    for raw in WORD.findall(opts):
        word = "".join(shlex.split(raw))
        if hide and not OPTION.fullmatch(word):
            out.append(HIDDEN)
            hide = False
            continue
        name, eq, value = word.partition("=")
        hide = word.startswith("-") and not eq and bool(SECRET.search(name))
        if eq and SECRET.search(name):
            out.append(name + "=" + HIDDEN)
            continue
        inner = value if eq else word
        if re.search(r"\s", inner) or eq and inner.startswith("-"):
            shown = by_blanks(inner)
            if shown != " ".join(inner.split()):
                raw = shlex.quote(name + eq + shown if eq else shown)
        out.append(QUOTED_USERINFO.sub(r"\1" + HIDDEN + "@", raw))
    return " ".join(out)


def by_blanks(opts):
    """-> `opts` masked one blank-separated word at a time, for text whose
    quotes say nothing of where a secret ends: what follows the start of one
    is hidden to the end."""
    out, hide = [], False
    for word in opts.split():
        if hide and not OPTION.fullmatch(word):
            out.append(HIDDEN)
            break
        name, eq, _ = word.partition("=")
        if eq and SECRET.search(name):
            out.append(name + "=" + HIDDEN)
            break
        hide = name.lstrip("\"'").startswith("-") and not eq \
            and bool(SECRET.search(name))
        out.append(USERINFO.sub(r"\1" + HIDDEN + "@", word))
    return " ".join(out)


def shell():
    """-> what of this shell changes a test run's output: each variable of
    NAMED (None when unset; `PYTEST_ADDOPTS` `masked`) and the code page a
    pipe is read in."""
    out = dict((name, os.environ.get(name)) for name in NAMED)
    out["PYTEST_ADDOPTS"] = masked(out["PYTEST_ADDOPTS"])
    out["code page"] = locale.getpreferredencoding(False) or ""
    return out


class Marks(object):
    """what stands for the hidden values of one text: `first` for the first
    of them, and `numbered` with its number for each other, so two that
    differ never read as one. a number is a place in the order of the text and
    says nothing else of a value. one that `text` holds already stays, and no
    value hidden now takes it."""

    def __init__(self, text, first, numbered):
        self.first, self.numbered = first, numbered
        self.pattern = re.compile(re.escape(numbered).replace(
            "%d", r"(\d{1,6})") + "|" + re.escape(first))
        self.top = max((self.number(m) for m in self.pattern.finditer(text)),
                       default=0)
        self.seen = {}

    @staticmethod
    def number(m):
        return int(m.group(1) or 1)

    def of(self, value, seen=None):
        """-> the mark for `value`, itself when it is one."""
        if isinstance(value, str) and self.pattern.fullmatch(value):
            return value
        seen = self.seen if seen is None else seen
        n = seen.setdefault(value, self.top + len(seen) + 1)
        return self.first if n == 1 else self.numbered % n

    def in_order(self, text):
        """-> `text` with the marks put in it numbered as they are read."""
        seen = {}
        return self.pattern.sub(
            lambda m: m.group() if self.number(m) <= self.top
            else self.of(self.number(m), seen), text)


def hidden(text):
    """-> `text`, something a tool printed, as a record keeps it: each
    provider key, the password of a url, a bearer token and a secret a name
    is set to (`secretline`, `redact.written`) hidden, and two that differ
    told apart by a number (`Marks`). anything that is not text, or holds
    none of them, is handed back as it came."""
    if not isinstance(text, str):
        return text
    keys = Marks(text, redact.SAID, redact.SAID + "<%d>")
    values = Marks(text, HIDDEN, "<hidden %d>")
    out = redact.keys(redact.unwritten(text, values.of), keys.of)
    for pattern in (URL_PASSWORD, BEARER):
        out = pattern.sub(lambda m: m.group(1) + values.of(m.group(2)), out)
    for _, a, b in sorted(secretline.found(out, plain=True), reverse=True,
                          key=lambda f: f[1]):
        out = out[:a] + values.of(out[a:b]) + out[b:]
    out = values.in_order(keys.in_order(out))
    return text if out == text else out


def capped(text):
    data = hidden((text or "")[:2 * CAP]).encode("utf-8")
    if len(data) <= CAP:
        return data
    return data[:CAP].decode("utf-8", errors="ignore").encode("utf-8") \
        + CUT.encode("utf-8")


class Kept(object):
    """the keeper of one run's test outputs, in `folder` (the run's), None
    for a run with no folder yet."""

    def __init__(self, folder):
        self.folder = Path(folder) if folder is not None else None
        self.seq = 0

    def keep(self, reader, side, console, results=None):
        """keeps one run of a tool: its console as text, and its results
        file when `results` is a path to one. -> None, whatever happened."""
        if self.folder is None:
            return None
        self.seq += 1
        stem = "%03d-%s-%s" % (self.seq, reader, side)
        try:
            where = self.folder / FOLDER
            where.mkdir(parents=True, exist_ok=True)
            (where / (stem + ".txt")).write_bytes(capped(
                SHELL + json.dumps(shell(), sort_keys=True) + "\n"
                + (console or "")))
            if results is not None and Path(results).is_file():
                (where / (stem + ".xml")).write_bytes(capped(
                    Path(results).read_text(encoding="utf-8",
                                            errors="replace")))
        except OSError:
            pass
        return None

    def to(self, reader, side):
        """-> a function of (console, results path) that keeps one run."""
        return lambda console, results=None: self.keep(reader, side, console,
                                                       results)
