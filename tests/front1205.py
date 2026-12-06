"""the records of one operator's window of 2026-12-05 (a launcher window, the
build-feature run it started and cancelled, and the fix-with-test run it
started, which stopped on a question and, answered, went on as a second
leg), kept as they were written, with the machine's paths, ids and names
put to placeholders.

`load(folder)` writes them into `folder` with each placeholder turned into
a path under it, so a reader takes them as a runs root of its own.
"""
import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixtures" / "front-1205"
RECORDS = FIXTURE / "records"
MAP = FIXTURE / "substituted.json"
REPO = HERE.parent

WINDOW = ".windows/w-20261205-125623"
BUILD = "build-feature-2026-12-05-125748"
FIX = "fix-with-test-2026-12-05-130902"
FIX_LEG = "fix-with-test-2026-12-05-132222"
RUNS = (BUILD, FIX, FIX_LEG)
REPORT = "fix-with-test-2026-12-05-1.md"


def substituted():
    return json.loads(MAP.read_text(encoding="utf-8"))


class Loaded(object):
    """where `load` put each thing the placeholders stood for."""

    def __init__(self, folder):
        folder = Path(folder)
        self.root = folder
        self.runs = folder / "runs"
        self.place = folder / "place"
        self.venv = folder / "venv"
        self.claude = folder / "bin" / "claude.exe"
        self.window = self.runs / WINDOW

    def run(self, run_id):
        return self.runs / run_id

    def values(self):
        return {"CLAUDE": self.claude, "PACKAGE": REPO / "agentweft",
                "RUNS": self.runs, "FLOWS": REPO / "flows", "REPO": REPO,
                "VENV": self.venv, "PLACE": self.place}


def forms(path):
    """-> {suffix: text} of `path` in each form a placeholder names."""
    native = str(path)
    return {"": native, ".j": json.dumps(native)[1:-1],
            ".p": Path(path).as_posix()}


def load(folder):
    """-> Loaded: the records written under `folder`, placeholders resolved."""
    at = Loaded(folder)
    at.place.mkdir(parents=True, exist_ok=True)
    pairs = []
    for name, value in at.values().items():
        for suffix, text in forms(value).items():
            pairs.append(("@" + name + suffix + "@", text))
    for source in sorted(p for p in RECORDS.rglob("*") if p.is_file()):
        target = at.runs / source.relative_to(RECORDS)
        target.parent.mkdir(parents=True, exist_ok=True)
        data = source.read_bytes()
        if b"@" not in data:
            shutil.copyfile(source, target)
            continue
        text = data.decode("utf-8")
        for token, value in pairs:
            text = text.replace(token, value)
        target.write_bytes(text.encode("utf-8"))
    return at


def lines(path):
    """-> the json lines of a .jsonl file, in file order."""
    return [json.loads(l) for l in
            Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]
