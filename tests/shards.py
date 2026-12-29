"""the test files of one shard of the suite, one path a line.

    python -m pytest -q -n auto --dist worksteal $(python tests/shards.py 1/3)

every file goes, the slowest first, to the shard with the least time so far,
by the seconds in tests/times.json. a file with no time there, a new one,
counts as an average file, so it is in a shard from its first push. each
shard's job reads the same files and works out the same split, so together
they hold every file once.

    python tests/shards.py --record results.xml ...

writes tests/times.json anew from the junit files of a whole run, or of
every shard of one (`--junitxml`). old times cost balance, never a test.
"""
import json
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path

TESTS = Path(__file__).resolve().parent
TIMES = TESTS / "times.json"


def test_files(tests=TESTS):
    """-> the files pytest collects tests from, by their path in `tests`."""
    return sorted(p.relative_to(tests).as_posix()
                  for p in tests.rglob("test_*.py"))


def split(files, times, count):
    """-> `count` sorted lists that hold each of `files` once."""
    known = [times[f] for f in files if f in times]
    average = sum(known) / len(known) if known else 1.0
    shards = [[0.0, []] for _ in range(count)]
    for f in sorted(files, key=lambda f: (-times.get(f, average), f)):
        least = min(shards, key=lambda s: s[0])
        least[0] += times.get(f, average)
        least[1].append(f)
    return [sorted(s[1]) for s in shards]


def recorded(results):
    """-> {test file: seconds} from junit files, each case's class name
    being the file's dotted path, and a class in it."""
    times = {}
    for path in results:
        for case in ElementTree.parse(path).iter("testcase"):
            words = (case.get("classname") or "").split(".")
            at = next((i for i, w in enumerate(words)
                       if w.startswith("test_")), None)
            if at is None:
                continue
            name = "/".join(words[words[0] == TESTS.name:at + 1]) + ".py"
            times[name] = times.get(name, 0.0) + float(case.get("time") or 0)
    return {name: round(times[name], 1) for name in sorted(times)}


def main(argv):
    if argv[:1] == ["--record"] and argv[1:]:
        TIMES.write_text(json.dumps(recorded(argv[1:]), indent=0) + "\n",
                         encoding="utf-8")
        return 0
    try:
        [given] = argv
        which, count = (int(n) for n in given.split("/"))
    except ValueError:
        which, count = 0, 0
    if not 1 <= which <= count:
        print("usage: shards.py <which>/<count> | --record <junit file> ...",
              file=sys.stderr)
        return 2
    times = json.loads(TIMES.read_text(encoding="utf-8"))
    for name in split(test_files(), times, count)[which - 1]:
        print(TESTS.name + "/" + name)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
