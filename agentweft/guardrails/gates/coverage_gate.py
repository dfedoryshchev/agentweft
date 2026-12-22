import fnmatch
import os
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

from agentweft.orchestrate import project

from .base import Gate, register

KNOWN = ("report", "floor", "paths")
# a file system that keeps whole seconds, or two, rounds a report written
# just after the gate was made to before it
SLACK = 2


@register
class CoverageGate(Gate):
    """a coverage report held to the floor project.yml gives.

    the flow says which report and which floor. the number itself only comes
    from project.yml, which is where test-qa's old number went.

    it reads cobertura xml, which most coverage tools can write, and counts
    lines, not branches. it runs nothing: the command that writes the report
    goes in a command gate before it. `critical` is a floor for some files,
    so it needs `paths` to say which.
    """

    name = "coverage"
    options = KNOWN

    def __init__(self, **opts):
        super().__init__(**opts)
        # a step's gates are all made before the first runs, so the command
        # gate that writes the report runs after this
        self.made = time.time()

    def run(self, text):
        odd = [k for k in self.opts if k not in KNOWN]
        if odd:
            return self.broke("unknown option " + ", ".join(odd)
                             + ". the number comes from project.yml")
        floor = self.opts.get("floor", "overall")
        if floor not in project.COVERAGE_KNOWN:
            return self.broke("no such coverage number " + str(floor)
                             + ". there is: " + ", ".join(project.COVERAGE_KNOWN))
        paths = self.opts.get("paths") or []
        paths = [paths] if isinstance(paths, str) else list(paths)
        if floor == "critical" and not paths:
            return self.broke("critical needs paths, the report does not know "
                             "which files are critical")

        held = self.project or project.hold(self.where)
        if held.text is None:
            return self.broke("no project.yml at " + str(held.path)
                              + ", so there is no floor")
        try:
            want = held.read().coverage(floor)
        except ValueError as e:
            return self.broke(str(e))
        except yaml.YAMLError as e:
            return self.broke("project.yml: " + str(e))
        if want is None:
            return self.broke("project.yml has no coverage: " + floor)

        name = self.opts.get("report", "coverage.xml")
        where = Path(self.where) if self.where else Path(".")
        try:
            tree = ET.parse(str(where / name))
        except FileNotFoundError:
            return self.could_not(False, "no coverage report at "
                                  + str(where / name), "could not read the"
                                  " coverage report: there is none at "
                                  + str(where / name))
        except OSError as e:
            # a folder at the path, or a file this user may not read
            why = e.strerror or str(e)
            return self.could_not(False, "cannot read " + name + ": " + why,
                                  "could not read the coverage report "
                                  + name + ": " + why)
        except ET.ParseError as e:
            return self.could_not(False, "cannot read " + name + ": " + str(e),
                                  "could not read the coverage report "
                                  + name + ": " + str(e))

        try:
            written = os.stat(str(where / name)).st_mtime
        except OSError:
            written = None
        if written is not None and written < self.made - SLACK:
            return self.could_not(False, name + " is older than this gate",
                                  "could not trust the coverage report "
                                  + name + ": it is older than this gate,"
                                  " so this run did not write it")

        # one file can be written once per class in it, so a line is keyed on
        # the file and covered if any of its copies was hit.
        hit = {}
        for cls in tree.iter("class"):
            fname = cls.get("filename", "")
            if paths and not any(fnmatch.fnmatchcase(fname, p) for p in paths):
                continue
            for line in cls.iter("line"):
                number, hits = line.get("number"), line.get("hits", "0")
                if not (number or "").strip().isdigit() \
                        or not hits.strip().lstrip("-").isdigit():
                    return self.could_not(
                        False, "a line in " + name + " has number "
                        + repr(number) + " and hits " + repr(hits),
                        "could not count the coverage report " + name
                        + ": a line with no number or no hit count")
                key = (fname, number)
                hit[key] = hit.get(key, False) or int(hits) > 0

        if not hit:
            return self.fail("no lines in " + name
                             + (" under " + ", ".join(paths) if paths else ""))
        covered = sum(1 for v in hit.values() if v)
        said = (str(covered * 100 // len(hit)) + "% of " + str(len(hit))
                + " lines, " + floor + " floor is " + str(want))
        if covered * 100 >= want * len(hit):
            return self.ok(said)
        return self.fail(said)
