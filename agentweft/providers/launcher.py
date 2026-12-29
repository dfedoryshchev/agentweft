"""how a cli adapter starts its program: one resolved file for every start
(the model call, `--version`, `auth status`), so the file the credential
rules judge is the file that runs.

the one rule: every argument the adapter built reaches the started program
byte for byte, and so does stdin. an executable is started directly with an
argument list, which holds the rule for any argument. Windows runs a `.cmd` or
`.bat` shim through cmd, which expands `%VAR%` and splits on `&`, `|`, `<`,
`>` and line breaks, so a shim is started only for a call whose every
argument passes `cmd_safe`; any other call through it is refused with the
argument's class and the fix. `cmd_safe` admits the classes a round trip
through a shim brought back equal (`tests/test_launcher.py`).

the file is, in order: the connector's `binary:`; a command written as a path
(relative to the place); else the first PATH folder that holds an executable
of the name, where on Windows a shim counts only when no folder holds an
executable, and a PowerShell script is never started.
"""
import ntpath
import os
import re
from collections import namedtuple
from pathlib import Path

DIRECT = "direct"
CMD = "cmd"
# the file to start, resolved, and how it is started
Plan = namedtuple("Plan", "path how")

SHIMS = (".cmd", ".bat")
NEVER = (".ps1",)
EXECUTABLES = (".exe", ".com")

# a double quote also came back from the round trip, but it turns cmd's
# quoting over for every argument after it; `!` is expanded on a machine
# where delayed expansion is on
SAFE = re.compile(r"^[A-Za-z0-9 _.,:;/\\=+@*()\[\]{}#$~'`?-]*$")
CLASSES = (("%", "a percent sign, which cmd expands"),
           ("&", "an ampersand, which cmd reads as a second command"),
           ("|", "a pipe, which cmd reads as a pipe"),
           ("<", "a less-than sign, which cmd reads as a redirect"),
           (">", "a greater-than sign, which cmd reads as a redirect"),
           ("^", "a caret, which cmd reads as an escape"),
           ('"', "a double quote, which turns cmd's quoting over"),
           ("!", "an exclamation mark, which cmd may expand"),
           ("\n", "a line break, where cmd ends the command"),
           ("\r", "a line break, where cmd ends the command"),
           ("\t", "a tab"))

FIX = ("set `binary:` on the connector to the program's own executable (a"
       " native install's .exe), or install one")


class Unlaunchable(Exception):
    """the program cannot be started for this call; the text says why and
    how to fix it."""


def cmd_safe(arg):
    """-> whether `arg` reaches a program started through a shim as it
    is."""
    # a `match` lets a last line break through at `$`, and cmd ends the
    # command there and drops every argument after it
    return isinstance(arg, str) and SAFE.fullmatch(arg) is not None


def unsafe(arg):
    """-> what in `arg` would not survive a shim, said for a person."""
    for ch, said in CLASSES:
        if ch in arg:
            return said
    if any(ord(c) > 127 for c in arg):
        return "a character outside ASCII, which cmd reads in its code page"
    return "the character " + repr(next(c for c in arg if not SAFE.match(c)))


def full_folder(folder, windows):
    """whether the PATH entry `folder` is a full path on that platform: on
    Windows a drive with its root or a UNC share, so neither `\\tools` nor
    `C:tools`."""
    if not windows:
        return folder.startswith("/")
    drive, rest = ntpath.splitdrive(folder)
    if drive[:2] in ("\\\\", "//"):
        return True
    return bool(drive) and rest[:1] in ("\\", "/")


def on_path(name, path=None, windows=None):
    """-> the file a bare `name` starts, None when PATH holds none: the first
    executable in PATH order, read in its full folders only (an empty, `.` or
    other relative entry names a folder by the current one, and the program
    starts in the place); on Windows a shim only when no folder holds an
    executable, and a PowerShell script only when nothing else is there."""
    windows = os.name == "nt" if windows is None else windows
    folders = os.environ.get("PATH", "") if path is None else path
    ext = os.path.splitext(name)[1].lower()
    shim = script = None
    for folder in folders.split(os.pathsep):
        folder = folder.strip().strip('"')
        if not full_folder(folder, os.name == "nt"):
            continue
        here = Path(folder)
        if not windows:
            found = here / name
            if os.path.isfile(found) and os.access(str(found), os.X_OK):
                return str(found)
            continue
        names = [name] if ext in EXECUTABLES + SHIMS + NEVER \
            else [name + e for e in EXECUTABLES + SHIMS + NEVER]
        for candidate in names:
            found = here / candidate
            if not os.path.isfile(found):
                continue
            kind = os.path.splitext(candidate)[1].lower()
            if kind in EXECUTABLES:
                return str(found)
            if kind in SHIMS and shim is None:
                shim = str(found)
            if kind in NEVER and script is None:
                script = str(found)
    return shim or script


# the PATH search a bare name goes through; the suite stands a fake in
search = on_path


def located(command, where=None, binary=None):
    """-> the file `command` starts, as written or found, None when it is
    nowhere."""
    if binary:
        return str(Path(binary).expanduser())
    if "/" in command or "\\" in command:
        path = Path(command).expanduser()
        if not path.is_absolute() and where is not None:
            path = Path(where) / path
        return str(path)
    return search(command)


def plan(command, where=None, binary=None):
    """-> the Plan that starts `command`, None when there is no such file.
    raises Unlaunchable for a file no plan may start."""
    found = located(command, where, binary)
    if found is None:
        return None
    path = Path(found)
    if path.is_absolute():
        try:
            path = path.resolve()
        except OSError:
            pass
    kind = path.suffix.lower()
    if kind in NEVER:
        raise Unlaunchable(command + " is a PowerShell script (" + str(path)
                           + "), which is never started here: " + FIX)
    if kind in SHIMS and os.name == "nt":
        return Plan(str(path), CMD)
    return Plan(str(path), DIRECT)


def argv_of(p, args):
    """-> the argument list that starts `p` with `args`. raises Unlaunchable
    when an argument would not reach it as it is."""
    if p.how == CMD:
        for arg in args:
            if not cmd_safe(arg):
                raise Unlaunchable(
                    p.path + " is a shim the system runs through cmd, and an"
                    " argument holds " + unsafe(arg) + ": " + FIX)
    return [p.path] + list(args)
