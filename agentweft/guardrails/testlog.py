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
from pathlib import Path

from agentweft.guardrails import redact

FOLDER = "results"
CAP = 1000000
CUT = "\n[cut: the rest is not kept]\n"
SHELL = "shell: "
NAMED = ("PY_COLORS", "FORCE_COLOR", "NO_COLOR", "PYTEST_ADDOPTS")
ASKED = "AGENTWEFT_KEEP_RESULTS"
SECRET = re.compile(r"pass|pwd|secret|token|key|auth|cred", re.I)
USERINFO = re.compile(r"(\w+://[^/\s:@]*:)[^/\s@]*@")
HIDDEN = "<hidden>"
BEARER = re.compile(r"(\bbearer\s+)[A-Za-z0-9._~+/=-]{8,}", re.I)


def asked():
    """whether the test runs are kept: always, but with ASKED set to 0 in
    the runner's environment."""
    return os.environ.get(ASKED, "").strip() != "0"


def masked(opts):
    """-> pytest options `opts` with the value of each one a secret can ride
    in hidden: an option or `name=` whose name says it holds one (SECRET),
    and the password of a url (`scheme://user:<it>@`). the options that
    change what pytest reads (`-x`, `-p no:junitxml`, `-rs`) stay."""
    if opts is None:
        return None
    out, hide = [], False
    for word in opts.split():
        if hide and not word.startswith("-"):
            out.append(HIDDEN)
            hide = False
            continue
        name, eq, _ = word.partition("=")
        hide = word.startswith("-") and not eq and bool(SECRET.search(name))
        if eq and SECRET.search(name):
            word = name + "=" + HIDDEN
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


def capped(text):
    text = USERINFO.sub(r"\1" + HIDDEN + "@", redact.redact(text or ""))
    data = BEARER.sub(r"\1" + HIDDEN, text).encode("utf-8")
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
