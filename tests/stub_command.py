"""stands in for a project's own test command, known by its exit alone:
`python stub_command.py <log> [deaf | <the folder of its tests>]`.

each test of tests/ under the folder it is started in is a word that a file of
src/ has to hold, or a helper beside it where that folder is named, or it ends
in exit 1, or a `!hang`. `deaf` takes in no test at all and ends in exit 0.
each start adds the folder to the log.
"""
import os
import sys
import time
from pathlib import Path


def main(argv):
    with open(argv[0], "a", encoding="utf-8") as f:
        f.write(ascii(os.getcwd().replace("\\", "/")) + "\n")
    if "deaf" in argv:
        print("nothing to run")
        return 0
    tests = Path((argv[1:] or ["tests"])[0])
    code = "".join(p.read_text(encoding="utf-8")
                   for folder in ["src", *argv[1:]]
                   for p in sorted(Path(folder).rglob("*.cs"))
                   if not p.name.endswith("Tests.cs"))
    for path in sorted(tests.rglob("*Tests.cs")):
        word = path.read_text(encoding="utf-8").strip()
        if word == "!hang":
            time.sleep(60)
        if word not in code:
            print("Error: " + path.name + " asks for " + word)
            return 1
    print("all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
