"""a non-lead step's DOUBTS item that cites a single spec line is counted on
its step line with what would happen if it went to the lead as a finding,
and nothing else: no question, no stop, no prompt byte. the shape is the
reviewer page whose doubt names a breach of a spec line on the new path,
proven by a run, with no product line beside it."""
import subprocess
import sys
import types

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import snapshot
from agentweft.runner import asking, handoff, trace

NL = chr(10)
TASK = ["# logsift", "", "errors go to stderr as exactly one line.",
        "--since takes a date.", "", "a", "b", "c", "d",
        "every error message is exactly one line, whatever the input."]
SPEC = ["# spec", "the window is half open."]
ACCENT = "caf" + chr(0xE9) + ".md"


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false",
                    "-c", "core.quotepath=false"] + list(args),
                   check=True, capture_output=True)


@pytest.fixture
def place(tmp_path):
    where = tmp_path / "place"
    (where / "docs" / "specs").mkdir(parents=True)
    (where / "TASK.md").write_text(NL.join(TASK) + NL, encoding="utf-8")
    (where / "docs" / "specs" / "rules.md").write_text(NL.join(SPEC) + NL,
                                                       encoding="utf-8")
    (where / "docs" / "specs" / ACCENT).write_text(NL.join(SPEC) + NL,
                                                   encoding="utf-8")
    (where / "docs" / "notes.md").write_text(NL.join(SPEC) + NL,
                                             encoding="utf-8")
    (where / "cli.py").write_text("import sys" + NL + "x = 1" + NL,
                                  encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")
    return where, snapshot.take(where)


class Out(object):
    def __init__(self, output):
        self.output = output
        self.block = handoff.parse(output)
        self.meta = {}


def page(*doubts):
    return ("ran it" + NL + "HANDOFF" + NL + "DID:" + NL + "- ran the cli" + NL
            + "DOUBTS:" + NL + "".join("- " + d + NL for d in doubts)
            + "END HANDOFF" + NL)


def run_of(place, lead="planner.md", start=True):
    where, snap = place
    return types.SimpleNamespace(lead=lead, workdir=str(where),
                                 start=snap if start else None)


BREACH = ("`--since 2026-13-01` prints a two-line error (a raw line break"
          " echoed), against TASK.md:10; ran `python cli.py --since $'a\\nb'`")


def test_a_doubt_naming_a_broken_spec_line_is_counted_with_its_line(place):
    said = asking.spec_doubts(run_of(place), "reviewer-runs.md",
                              Out(page(BREACH)))
    assert said == [{"cites": ["TASK.md:10"],
                     "would": asking.SPEC_DOUBT.format("TASK.md:10")}]
    assert "TASK.md:10" in said[0]["would"]
    assert "nothing stops" in said[0]["would"]


@pytest.mark.parametrize("doubt, cites", [
    ("against TASK.md:3 and TASK.md:10, the same echo", ["TASK.md:3",
                                                         "TASK.md:10"]),
    ("TASK.md:10 twice: TASK.md:10", ["TASK.md:10"]),
    ("docs/specs/rules.md:2 says half open", ["docs/specs/rules.md:2"]),
    ("docs\\specs\\rules.md:2 says half open", ["docs/specs/rules.md:2"]),
    ("docs/specs/" + ACCENT + ":2 says half open",
     ["docs/specs/" + ACCENT + ":2"]),
    ("docs/notes.md:2 is a doc, not a spec", []),
    ("TASK.md:9-10 together", []),
    ("TASK.md:99 is past the end", []),
    ("cli.py:2 looks odd", []),
    ("no cite at all", []),
    ("NOTES.md:1 is not a file", []),
])
def test_which_cites_count(place, doubt, cites):
    said = asking.spec_doubts(run_of(place), "tester.md", Out(page(doubt)))
    assert [c for s in said for c in s["cites"]] == cites


def test_each_doubt_is_read_never_the_first_only(place):
    said = asking.spec_doubts(run_of(place), "reviewer.md", Out(page(
        "cli.py:2 looks odd", BREACH, "docs/specs/rules.md:2 says half open")))
    assert [s["cites"] for s in said] == [["TASK.md:10"],
                                          ["docs/specs/rules.md:2"]]


@pytest.mark.parametrize("given", [
    lambda p: (run_of(p), "planner.md", Out(page(BREACH))),
    lambda p: (run_of(p, lead=None), "reviewer.md", Out(page(BREACH))),
    lambda p: (run_of(p), "retro.md", Out(page(BREACH))),
    lambda p: (run_of(p, start=False), "reviewer.md", Out(page(BREACH))),
    lambda p: (run_of(p), "reviewer.md", Out("no handoff at all")),
    lambda p: (run_of(p), "reviewer.md", Out("")),
    lambda p: (run_of(p), "reviewer.md", types.SimpleNamespace(block=None)),
    lambda p: (run_of(p), "reviewer.md", Out(page())),
])
def test_nothing_is_counted_where_there_is_no_finding_route(place, given):
    assert asking.spec_doubts(*given(place)) == []


def test_the_line_carries_it_and_a_line_without_one_does_not(tmp_path):
    class Said(object):
        name, command = "cli", "claude"

        def asks_for(self):
            return None

        def granted(self):
            return None

    t = trace.Trail(tmp_path)
    a = trace.Attempt()
    a.seconds = 1.0
    a.replies = []
    a.retries = {}
    entry = t.open("reviewer-runs.md", [a], Said(), None)
    entry.spec_doubts = [{"cites": ["TASK.md:10"], "would": "w"}]
    t.close(entry, "ok")
    other = t.open("tester.md", [a], Said(), None)
    t.close(other, "ok")
    lines = [l for l in (tmp_path / trace.FILE).read_text(
        encoding="utf-8").split(NL) if l]
    import json
    first, second = (json.loads(l) for l in lines)
    assert first["spec_doubts"] == [{"cites": ["TASK.md:10"], "would": "w"}]
    assert "spec_doubts" not in second
    assert first["outcome"] == "ok"
