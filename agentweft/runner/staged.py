"""the index of a place as a leg of a run found it, for a project that takes no
commit from a run (`runner/commits.py`): some people keep what they have
reviewed in it. its entries are compared, never the file's bytes, which git
writes again whenever it notes a file's times. nothing here writes one."""
import re
import sys
from pathlib import Path

ENTRY = re.compile(r"(\S) (\d+) ([0-9a-f]+) (\d)\t([^\0]*)\0"
                   r"((?:  [^\n]*\n)*)")
FLAGS = re.compile(r"\bflags: ([0-9a-f]+)")
# an empty file staged has the blob an intent to add has, and only this flag
# of git's tells them apart
INTENT = 0x20000000


def plain(name):
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in name)


class Index(object):
    def __init__(self, git, place):
        self.git = git
        self.place = place
        self.was = self.now()
        if self.was is None:
            print("commits: the index of " + str(place) + " could not be read"
                  " as the run started, so what a step stages before it can"
                  " be is not seen", file=sys.stderr)

    def now(self):
        """-> {path from the top of the repo: its entries}, {} outside a
        repo, None when git cannot say, asked twice."""
        found = self.read()
        return self.read() if found is None else found

    def read(self):
        code, out, _ = self.git(self.place, "ls-files", "-z", "--stage", "-v",
                                "--debug", "--full-name", "--", ":/")
        if code != 0:
            here = Path(self.place).absolute()
            return None if any((p / ".git").exists()
                               for p in (here, *here.parents)) else {}
        found = {}
        for tag, mode, sha, stage, name, told in ENTRY.findall(out):
            flags = FLAGS.search(told)
            intent = bool(flags and int(flags.group(1), 16) & INTENT)
            found.setdefault(name, []).append((mode, sha, stage, tag, intent))
        return found

    def changed(self, now):
        """-> [the words] for each file whose entries are not what the leg
        found, by name."""
        out = []
        for name in sorted(set(self.was) | set(now)):
            old, new = self.was.get(name), now.get(name)
            if old == new:
                continue
            if old is None:
                out.append(plain(name) + " is new in it")
                continue
            same = new is not None and [e[:3] for e in old] == [
                e[:3] for e in new]
            out.append(plain(name) + (
                " is out of it" if new is None else " has other flags in it"
                if same else " holds something else") + (
                "" if same else ", was " + old[0][0] + "," + old[0][1]))
        return out

    def said(self, step, few, file="project.yml"):
        """-> why `step` fails, naming the files, "" while the index is what
        the leg found. `few` cuts a list and counts the rest; `file` is what
        the message calls the project file that says so."""
        now = self.now()
        if self.was is None:
            self.was = now
            return ""
        rule = (". this project takes no staging from a run either (commits:"
                " never in " + file + "). the runner undid nothing")
        if now is None:
            return ("the index could be read as the run started and cannot be"
                    " by the time " + step + " finished" + rule)
        found = self.changed(now)
        if not found:
            return ""
        return ("the index changed by the time " + step + " finished: "
                + few(found) + rule + ": if it was the operator's, leave it as"
                " it is; if it was the step's, `git restore --staged <file>`"
                " takes a new entry out"
                + (" and `git update-index --add --cacheinfo <was>,<file>`"
                   " puts an old one back"
                   if any(", was " in f for f in found) else "")
                + ". then carry the run on: it goes on from the index as it"
                " finds it")
