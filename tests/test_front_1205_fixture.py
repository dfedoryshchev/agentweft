"""the 12-05 window's records are kept whole and hold nothing of the machine
they were written on: no absolute path, no user or host name, no session id
of its own, no key, nothing but ascii. a record whose chain covers a
substituted path reads as broken to `verify`, never as a silent pass."""
import base64
import binascii
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, ".")
import front1205
from agentweft.runner import chain

EXPECTED = [
    front1205.WINDOW + "/" + name for name in (
        "window.json", "handshake.json", "utterances.jsonl", "runs.jsonl",
        "settings.json", "mcp.json", "launch.json", "taken/u-0002",
        "taken/u-0005")
] + [
    front1205.BUILD + "/events.jsonl", front1205.BUILD + "/manifest.json",
    front1205.FIX + "/events.jsonl", front1205.FIX + "/commits.json",
    front1205.FIX + "/handoff.md", front1205.FIX_LEG + "/events.jsonl",
    front1205.FIX_LEG + "/handoff.md", front1205.FIX_LEG + "/selection.json",
    front1205.FIX_LEG + "/steps.jsonl", front1205.REPORT,
] + [".legs/" + run + ext for run, ext in (
    (front1205.BUILD, ".json"), (front1205.BUILD, ".out"),
    (front1205.BUILD, ".end"), (front1205.BUILD, ".stop"),
    (front1205.BUILD, ".task.md"), (front1205.BUILD, ".tree.json"),
    (front1205.FIX, ".json"), (front1205.FIX, ".out"),
    (front1205.FIX, ".end"), (front1205.FIX, ".task.md"),
    (front1205.FIX, ".tree.json"), (front1205.FIX_LEG, ".json"),
    (front1205.FIX_LEG, ".out"), (front1205.FIX_LEG, ".end"),
    (front1205.FIX_LEG, ".answer"), (front1205.FIX_LEG, ".tree.json"))]

DRIVE = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]+[A-Za-z0-9._@-]")
HOMES = re.compile(r"[\\/](Users|home)[\\/]", re.I)
POSIX = re.compile(r"(?<![\w.])/(?:tmp|var|opt|mnt|srv|Users|home|[a-z])/")
BASE64 = re.compile(r"[A-Za-z0-9+/]{40,}={0,2}")
PRINTABLE = re.compile(rb"[\x20-\x7e]{4,}")
KEY = re.compile(r"sk-ant-[A-Za-z0-9_-]{8,}|\bAKIA[0-9A-Z]{16}\b|"
                 r"\bgh[pousr]_[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]*PRIVATE")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-"
                  r"[0-9a-f]{12}")
TOKEN = re.compile(r"@[A-Z]+(?:\.[jp])?@")
PLACEHOLDER_SESSION = re.compile(r"00000000-0000-4000-8000-\d{12}")


def records():
    return sorted(p for p in front1205.RECORDS.rglob("*") if p.is_file())


def strings(path):
    """-> every text a reader of `path` sees: the json strings of a json
    file, decoded, so an escaped newline is no path separator; else the
    file's text."""
    text = path.read_text(encoding="utf-8")
    if path.suffix not in (".json", ".jsonl"):
        return [text]
    out = []

    def walk(value):
        if isinstance(value, str):
            out.append(value)
        elif isinstance(value, dict):
            for k, v in value.items():
                out.append(k)
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)

    docs = [l for l in text.splitlines() if l.strip()] \
        if path.suffix == ".jsonl" else [text]
    for doc in docs:
        walk(json.loads(doc))
    return out


def decoded(text):
    """-> the printable runs of every base64-shaped string in `text`: a
    path inside encoded bytes is still a path."""
    out = []
    for m in BASE64.finditer(text):
        raw = m.group(0)
        try:
            data = base64.b64decode(raw + "=" * (-len(raw) % 4))
        except (binascii.Error, ValueError):
            continue
        out.extend(r.decode("ascii") for r in PRINTABLE.findall(data))
    return out


def found(pattern, allowed=None):
    hits = []
    for path in records():
        texts = strings(path)
        for text in texts + [d for t in texts for d in decoded(t)]:
            for m in pattern.finditer(text):
                if allowed is None or not allowed(m.group(0)):
                    hits.append(path.relative_to(front1205.RECORDS).as_posix()
                                + ": " + m.group(0))
    return hits


def test_the_window_and_its_runs_are_kept():
    assert front1205.RECORDS.is_dir()
    missing = [rel for rel in EXPECTED
               if not (front1205.RECORDS / rel).is_file()]
    assert missing == []


def test_no_record_holds_an_absolute_path():
    assert found(DRIVE) == []
    assert found(HOMES) == []
    assert found(POSIX) == []


def test_the_path_checks_see_each_form_a_record_writes():
    # built from parts so the repo's own path scan does not read a synthetic probe as a real path
    home, users = "/" + "home" + "/x", "/" + "Users" + "/x"
    for text in ('"C:\\\\x\\\\y"', "C:\\x\\y", "C:/x", "/tmp/x",
                 "at " + home, "/var/log", users):
        assert DRIVE.search(text) or POSIX.search(text), text
    hidden = base64.b64encode(b"\x00\x01" + b"C:\\x\\y\\calc.py" * 3)
    assert any(DRIVE.search(d) for d in decoded(hidden.decode("ascii")))


def test_no_record_holds_a_key_or_an_email():
    assert found(KEY) == []
    assert found(EMAIL) == []


def test_every_record_is_ascii():
    assert [p.name for p in records()
            if not p.read_bytes().isascii()] == []


def test_every_session_id_is_a_placeholder():
    assert found(UUID, PLACEHOLDER_SESSION.fullmatch) == []


def test_the_owner_and_the_test_host_are_placeholders():
    for run in front1205.RUNS:
        owner = json.loads((front1205.RECORDS / run / "manifest.json")
                           .read_text(encoding="utf-8"))["owner"]
        assert (owner["host"], owner["user"]) == ("host", "operator")
    for xml in front1205.RECORDS.rglob("*.xml"):
        assert set(re.findall(r'hostname="([^"]*)"',
                              xml.read_text(encoding="utf-8"))) <= {"host"}


def test_every_placeholder_is_named_in_the_map():
    named = set(front1205.substituted()["placeholders"])
    used = set()
    for path in records():
        used |= set(TOKEN.findall(path.read_text(encoding="utf-8")))
    assert used and used <= named


def test_the_map_lists_every_file_it_changed():
    listed = set(front1205.substituted()["files"])
    holding = {p.relative_to(front1205.RECORDS).as_posix() for p in records()
               if TOKEN.search(p.read_text(encoding="utf-8"))
               or PLACEHOLDER_SESSION.search(p.read_text(encoding="utf-8"))}
    assert holding <= listed


def test_loading_resolves_every_placeholder(tmp_path):
    at = front1205.load(tmp_path)
    left = [p.name for p in at.runs.rglob("*") if p.is_file()
            and TOKEN.search(p.read_text(encoding="utf-8"))]
    assert left == []
    record = json.loads((at.run(front1205.FIX_LEG) / "manifest.json")
                        .read_text(encoding="utf-8"))
    assert Path(record["workdir"]) == at.place
    window = json.loads((at.window / "window.json")
                        .read_text(encoding="utf-8"))
    assert Path(window["place"]) == at.place
    for p in at.runs.rglob("*.json*"):
        if p.suffix == ".jsonl":
            front1205.lines(p)
        else:
            json.loads(p.read_text(encoding="utf-8"))


def test_verify_reads_a_substituted_chain_as_broken(tmp_path):
    at = front1205.load(tmp_path)
    changed = front1205.substituted()["files"]
    for run in front1205.RUNS:
        covered = [run + "/" + name for name in ("steps.jsonl",) + chain.FILES]
        read = chain.verify(at.run(run))
        assert read.lines > 0
        if any(name in changed for name in covered):
            assert read.broken, run
        else:
            assert read.broken is None, run
