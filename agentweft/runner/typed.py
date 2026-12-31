"""what a person or a session is told to type at a shell: a path as every
shell takes it, and agentweft's own program by its full path, for a shell that
does not find the name."""
import os
import re
import sysconfig
from pathlib import Path

PLAIN = re.compile(r"^[A-Za-z0-9_./:@+-]+$")
WINDOWS = re.compile(r"[A-Za-z]:\\|\\\\")
NAME = "agentweft"
# what a shell still reads inside double quotes
READ = re.compile("[\"$`!%\r\n]")
# what bash or PowerShell still reads between double quotes, and what ends a
# single quoted word in one of them: PowerShell takes the curly quotes as quotes
READ_IN_DOUBLE = set('"$`\\!\u201c\u201d\u201e')
ENDS_SINGLE = set("'\u2018\u2019\u201a\u201b")


def quoted(path):
    """-> `path` as one word of bash and of PowerShell alike: a path of
    windows with forward slashes, bare when it is plain, else in double
    quotes, or in single ones when it holds what a shell reads inside double
    ones. one that no one pair of quotes carries in both stands in `<>` with
    the words `quoted by hand`."""
    if os.name == "nt" or WINDOWS.match(path):
        path = path.replace("\\", "/")
    if PLAIN.match(path) and not path.startswith("/") and ":" not in path:
        return path
    if not READ_IN_DOUBLE & set(path):
        return '"' + path + '"'
    return "<" + path + ", quoted by hand>" if ENDS_SINGLE & set(path) \
        else "'" + path + "'"


def program(scripts=None):
    """-> this install's `agentweft` by its full path as a shell line opens
    with it, "" when it is not where this python keeps its commands, or its
    path holds what a shell reads inside quotes."""
    folder = Path(scripts or sysconfig.get_path("scripts"))
    found = next((p for p in (folder / (NAME + ".exe"), folder / NAME)
                  if p.is_file()), None)
    if found is None or READ.search(str(found)):
        return ""
    own = quoted(str(found.absolute()))
    return "" if own.startswith("<") else own


def by_name(command):
    """-> a shell line that opens with this install's `program` (after `& `
    too, as powershell starts a quoted one) with the name in its place, any
    other line as it is."""
    own = program()
    for form in (own, "& " + own) if own else ():
        if command.startswith(form + " "):
            return NAME + command[len(form):]
    return command
