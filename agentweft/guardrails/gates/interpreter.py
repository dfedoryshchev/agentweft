"""which interpreter a gate's bare `python` starts.

a gate command whose first word is a bare python, python3 or python3.N
(with or without `.exe` on Windows, where case does not count) means the
interpreter of the operator's project environment, as the operator's own
environment names it, by a full path. first hit wins:

1. AGENTWEFT_PYTHON, the operator's setting: a full path to an existing
   file (on Windows an `.exe`, on POSIX one that is executable). a value
   that is not one refuses; it never falls through to a guess.
2. VIRTUAL_ENV, the active environment: `<it>\\Scripts\\python.exe` on
   Windows (a venv there holds no python3.exe), `<it>/bin/<name>` on POSIX.
   one that holds no interpreter is noted and passed over.
3. PATH: the first folder given as a full path that holds `<name>.exe` on
   Windows, an executable `<name>` on POSIX. a folder given relative is
   passed over and counted.

none of them = `NoInterpreter`, naming each source and why it gave
nothing. never read: the current folder, the place, PATHEXT, the folder
agentweft runs from, agentweft's own interpreter. the operating system's
own search reaches the current folder and agentweft's folder first on
Windows, and agentweft's interpreter is the wrong environment whenever
agentweft is installed apart from the project. the environment read is the
leg's own, never the one handed to a gate's child, which a place can add
names to.
"""
import ntpath
import os
import posixpath
import re
import sys

SETTING = "AGENTWEFT_PYTHON"
VENV = "VIRTUAL_ENV"
BY_PATH = "PATH"
SAID = {SETTING: SETTING, VENV: "the active " + VENV, BY_PATH: "first on PATH"}
NAME = re.compile(r"^python(3(\.[0-9]+)?)?$")
FIX = ("activate the project's environment, or set " + SETTING + " to the"
       " interpreter's full path")
GONE = "was there when the leg started and is gone"


class NoInterpreter(FileNotFoundError):
    """no interpreter to start for a bare python; `cause` says why."""

    def __init__(self, cause):
        super().__init__(2, cause)
        self.cause = cause

    def __str__(self):
        return self.cause


class Found(object):
    __slots__ = ("name", "path", "by", "notes")

    def __init__(self, name, path, by, notes=()):
        self.name, self.path, self.by = name, path, by
        self.notes = list(notes)

    def said(self):
        """-> "<path>, <how it was found>"."""
        return self.path + ", " + SAID[self.by]

    def data(self):
        return {"name": self.name, "path": self.path, "by": self.by,
                "notes": list(self.notes)}


class Files(object):
    """what the resolver asks of the file system; a test hands its own."""

    def isfile(self, path):
        return os.path.isfile(path)

    def runnable(self, path):
        return os.path.isfile(path) and os.access(path, os.X_OK)


def on_windows():
    return os.name == "nt"


def taken(word, windows=None):
    """-> the bare python name `word` is ("python", "python3",
    "python3.12"), None for any other first word: a path is the flow
    author's and is started as written."""
    windows = on_windows() if windows is None else windows
    if not isinstance(word, str) or any(c in word for c in "/\\:"):
        return None
    if windows:
        word = word.lower()
        if word.endswith(".exe"):
            word = word[:-4]
    return word if NAME.match(word) else None


def absolute(path, windows):
    """whether `path` is a full path on that platform: on Windows a drive
    with its root or a UNC share, so neither `\\tools` nor `C:tools`."""
    if not windows:
        return path.startswith("/")
    drive, rest = ntpath.splitdrive(path)
    if drive[:2] in ("\\\\", "//"):
        return True
    return bool(drive) and rest[:1] in ("\\", "/")


def unquoted(text):
    text = (text or "").strip()
    if len(text) >= 2 and text[0] == text[-1] == '"':
        text = text[1:-1].strip()
    return text


def value(environ, name, windows):
    if name in environ:
        return environ[name]
    if windows:
        for k, v in environ.items():
            if k.upper() == name:
                return v
    return None


def same(a, b, windows):
    if windows:
        return ntpath.normcase(a) == ntpath.normcase(b)
    return a == b


def setting_wrong(named, windows, files):
    """-> what is wrong with AGENTWEFT_PYTHON's value, "" for nothing."""
    if not absolute(named, windows):
        return "which is not a full path"
    if windows:
        suffix = ntpath.splitext(named)[1].lower()
        if suffix in (".bat", ".cmd"):
            return ("a .bat or .cmd wrapper, which parses the arguments"
                    " again")
        if suffix != ".exe":
            return "which does not end in .exe"
        return "" if files.isfile(named) else "which is no file"
    if not files.isfile(named):
        return "which is no file"
    return "" if files.runnable(named) else "which is not executable"


def in_venv(venv, word, windows):
    if windows:
        return ntpath.join(venv, "Scripts", (
            "python" if word in ("python", "python3") else word) + ".exe")
    return posixpath.join(venv, "bin", word)


def usable(path, windows, files):
    return files.isfile(path) if windows else files.runnable(path)


def on_path(word, environ, windows, files):
    """-> (the first file PATH's full folders hold, None for none; the
    folders read; the entries passed over before it as not full paths;
    why PATH gave nothing, "" when it was read)."""
    raw = value(environ, "PATH", windows)
    if raw is None:
        return None, 0, [], "PATH is not set"
    entries = [unquoted(e) for e in raw.split(";" if windows else ":")]
    if not any(entries):
        return None, 0, [], "PATH is empty"
    read, skipped = 0, []
    join = ntpath.join if windows else posixpath.join
    for entry in entries:
        if not entry:
            continue
        if not absolute(entry, windows):
            skipped.append(entry)
            continue
        read += 1
        path = join(entry, word + (".exe" if windows else ""))
        if usable(path, windows, files):
            return norm(path, windows), read, skipped, ""
    return None, read, skipped, ""


def norm(path, windows):
    return (ntpath if windows else posixpath).normpath(path)


def skipped_said(skipped):
    return ", ".join('"' + s + '"' for s in skipped)


def own_hint(path, word, environ, windows, own):
    """-> the line for agentweft running in an environment of its own that
    is not the one the gates run on, "" when that is not so. it only words a
    hint: agentweft's own interpreter is never picked."""
    prefix, base = own
    if not prefix or same(prefix, base or "", windows) or \
            unquoted(value(environ, VENV, windows)):
        return ""
    paths = ntpath if windows else posixpath
    top = paths.normcase(paths.normpath(prefix))
    if path and paths.normcase(path).startswith(top.rstrip("\\/")
                                                + paths.sep):
        return ""
    return (("the gates run on " + path + " (first on PATH); " if path
             else "") + "agentweft runs in " + prefix + ", which is not active"
            " here: activate it or set " + SETTING + "="
            + in_venv(prefix, word, windows))


def found(name, environ=None, windows=None, files=None, own=None):
    """-> the Found for the bare python `name` in `environ` (the leg's own
    os.environ when None), None for a word that is not one (`taken`).
    raises NoInterpreter when nothing names one, or AGENTWEFT_PYTHON names
    one that is wrong. `own` is (sys.prefix, sys.base_prefix), read only to
    word a hint."""
    windows = on_windows() if windows is None else windows
    environ = os.environ if environ is None else environ
    files = files or Files()
    own = (sys.prefix, sys.base_prefix) if own is None else own
    word = taken(name, windows)
    if word is None:
        return None
    exe = word + (".exe" if windows else "")
    named = unquoted(value(environ, SETTING, windows))
    if named:
        wrong = setting_wrong(named, windows, files)
        if wrong:
            raise NoInterpreter(SETTING + " is " + named + ", " + wrong
                                + ": set it to the full path of the"
                                " interpreter the gates start")
        return Found(word, norm(named, windows), SETTING)
    hit, read, skipped, why = on_path(word, environ, windows, files)
    notes = []
    venv = unquoted(value(environ, VENV, windows))
    if venv:
        if not absolute(venv, windows):
            notes.append(VENV + " is " + venv + ", which is not a full path"
                         " here")
        else:
            path = in_venv(venv, word, windows)
            if usable(path, windows, files):
                path = norm(path, windows)
                if hit and not same(hit, path, windows):
                    notes.append("first on PATH is " + hit + ", another"
                                 " file")
                return Found(word, path, VENV, notes)
            notes.append(VENV + " is " + venv + ", which holds no " + path)
    if skipped:
        notes.append("PATH entries passed over as not full paths: "
                     + skipped_said(skipped))
    hint = own_hint(hit, word, environ, windows, own)
    if hit:
        return Found(word, hit, BY_PATH, notes + ([hint] if hint else []))
    parts = [SETTING + " is not set",
             VENV + " is not set" if not venv else notes[0]]
    if why:
        parts.append(why)
    else:
        parts.append("no full PATH folder holds " + exe + " (" + str(read)
                     + " read" + (", " + str(len(skipped)) + " relative"
                                  " entries skipped: "
                                  + skipped_said(skipped) if skipped else "")
                     + ")")
    raise NoInterpreter("no " + word + " to run the gates on: "
                        + "; ".join(parts) + ". " + FIX
                        + ("; " + hint if hint else ""))


# one leg is one process, so one answer per name for the whole leg
KEPT = {}


def kept(name, environ=None):
    """-> the Found this leg keeps for the bare python `name`, resolved the
    first time it is asked; None for a word that is not one. raises
    NoInterpreter as `found` does, or when the file kept is gone."""
    word = taken(name)
    if word is None:
        return None
    was = KEPT.get(word)
    if was is None:
        was = KEPT[word] = found(name, environ)
    elif not os.path.isfile(was.path):
        raise NoInterpreter(was.path + " " + GONE)
    return was


def started(argv):
    """-> `argv` with a bare python first word replaced by the full path of
    the interpreter this leg keeps for it (`kept`); any other `argv` as it
    is. raises NoInterpreter."""
    argv = list(argv)
    if argv and taken(argv[0]) is not None:
        argv[0] = kept(argv[0]).path
    return argv
