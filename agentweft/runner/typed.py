"""what a person or a session is told to type at a shell: a path as every
shell takes it, and agentweft's own program by its full path, for a shell that
does not find the name."""
import re
import sysconfig
from pathlib import Path

PLAIN = re.compile(r"^[A-Za-z0-9_./:@+-]+$")
NAME = "agentweft"
# what a shell still reads inside double quotes
READ = re.compile("[\"$`!%\r\n]")


def quoted(path):
    """-> `path` as a command line takes it in bash, cmd and powershell
    alike: forward slashes, in double quotes unless it is plain, in single
    ones when it holds what bash or powershell reads inside double ones. a
    backslash outside quotes is eaten by bash."""
    path = path.replace("\\", "/")
    if any(c in path for c in "$`!") and "'" not in path:
        return "'" + path + "'"
    return path if PLAIN.match(path) and not path.startswith("/") \
        and ":" not in path else '"' + path + '"'


def program(scripts=None):
    """-> this install's `agentweft` by its full path as a shell line opens
    with it, "" when it is not where this python keeps its commands, or its
    path holds what a shell reads inside quotes."""
    folder = Path(scripts or sysconfig.get_path("scripts"))
    found = next((p for p in (folder / (NAME + ".exe"), folder / NAME)
                  if p.is_file()), None)
    if found is None or READ.search(str(found)):
        return ""
    return quoted(str(found.absolute()))


def by_name(command):
    """-> a shell line that opens with this install's `program` (after `& `
    too, as powershell starts a quoted one) with the name in its place, any
    other line as it is."""
    own = program()
    for form in (own, "& " + own) if own else ():
        if command.startswith(form + " "):
            return NAME + command[len(form):]
    return command
