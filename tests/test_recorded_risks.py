"""every recorded page that asks a question of the lead, and every lead
decision of one, goes through the reader that holds a question from the lead
(`asking.risk_of`, by `needs_risk` and `decided_risk`) and comes out as
intended: held for the operator where it names a test the run started with,
sent to the lead where it does not.

the pages are the recorded ones, cut to the typed lines the readers take
(the NEEDS line with its cites and options, or a step's FAILS and TEST lines
with the question of its HANDOFF, or a lead's DECIDED line with its why) and
to the names in them, each mapped onto the one small place this file builds
as a file of the same kind (a start test module, a conftest, a test the run
added, a product file, the spec) and each cited line onto a line of the same
kind (inside a test, on a decorator, on a fixture, on a constant, past the
end). the prose between the names is cut. a page that cuts to the same bytes
as another stands once, with the count of the records it stands for; each
is in `recorded_risks.md` under its `@@` line.
"""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import snapshot
from agentweft.runner import asking, lead, ruling

NL = chr(10)
PAGES = Path(__file__).resolve().parent / "recorded_risks.md"
TEST_FILE = NL.join([
    "import pytest",
    "",
    "LIMIT = 3",
    "",
    "@pytest.fixture",
    "def value():",
    "    return LIMIT",
    "",
    '@pytest.mark.parametrize("v", [1, 2])',
    "def test_one(v):",
    "    assert v < LIMIT",
    "",
    "class TestGroup:",
    "    def test_two(self):",
    "        assert LIMIT",
    "        assert LIMIT == 3",
]) + NL
CONFTEST = NL.join([
    "import pytest",
    "",
    "",
    "@pytest.fixture",
    "def limit():",
    "    return 3",
    "",
    "",
]) + NL
START = {
    "TASK.md": NL.join(["# calc"] + ["- rule " + str(n) + " of the calc"
                                     for n in range(2, 21)]) + NL,
    "a.py": NL.join(["def a" + str(n) + "():" if n % 2 else "    return 0"
                     for n in range(1, 13)]) + NL,
    "b.py": NL.join(["def b" + str(n) + "():" if n % 2 else "    return 0"
                     for n in range(1, 13)]) + NL,
    "docs/a.md": NL.join(["# a"] + ["- a line"] * 5) + NL,
    "docs/b.md": NL.join(["# b"] + ["- b line"] * 5) + NL,
    "tests/conftest.py": CONFTEST,
    "tests/helpers.py": "def made():" + NL + "    return 3" + NL,
    "tests/test_a.py": TEST_FILE,
    "tests/test_b.py": TEST_FILE,
    "tests/test_c.py": TEST_FILE,
}
ADDED = {"tests/test_new.py": "def test_new():" + NL + "    assert True" + NL}
LEADS = {"build-feature": "planner.md", "fix-with-test": "architect.md"}
WANTS_RED = {("fix-with-test", "worker.md"), ("build-feature", "tester.md")}


class Run(object):
    def __init__(self, **kw):
        self.led = {}
        self.kept = None
        self.__dict__.update(kw)


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


@pytest.fixture(scope="module")
def place(tmp_path_factory):
    where = tmp_path_factory.mktemp("place")
    for rel, text in START.items():
        (where / rel).parent.mkdir(parents=True, exist_ok=True)
        (where / rel).write_text(text, encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")
    start = snapshot.take(where)
    for rel, text in ADDED.items():
        (where / rel).write_text(text, encoding="utf-8")
    return where, start


OPERATOR, LEAD = "held for the operator", "sent to the lead"


def recorded():
    """-> (number, kind, flow, step, intended, [the tests a held question
    names], how many records it stands for, the page) of each page of
    PAGES, each under its `@@` line."""
    out = []
    pages = PAGES.read_text(encoding="utf-8").replace("\r" + NL, NL)
    for block in pages.split("@@ ")[1:]:
        head, _, text = block.partition(NL)
        n, kind, flow, step, intended, named, count = head.split(" | ")
        out.append((n, kind, flow, step, intended,
                    [] if named == "-" else named.split(", "), int(count),
                    text))
    return out


NEEDS = [p for p in recorded() if p[1] == "needs"]
DECISIONS = [p for p in recorded() if p[1] == "decision"]


def asked(text, where, start, flow, step):
    said = ruling.asked_of(text, str(where), None, None, start)
    if said is None and (flow, step) in WANTS_RED:
        q = ruling.no_red(step, text, str(where))
        said = (ruling.ASKED, q) if q else None
    return said


FIELDS = "n, kind, flow, step, intended, named, records, text"


@pytest.mark.parametrize(FIELDS, NEEDS, ids=[p[0] for p in NEEDS])
def test_a_recorded_question_to_the_lead_is_read_as_intended(
        place, n, kind, flow, step, intended, named, records, text):
    where, start = place
    said = asked(text, where, start, flow, step)
    assert said is not None and said[0] == ruling.ASKED, text
    run = Run(lead=LEADS[flow], start=start, workdir=str(where),
              task_text=None)
    got, kept = asking.needs_risk(run, step, said[1], text)
    assert (OPERATOR if got else LEAD) == intended, said[1]
    if got:
        assert kept["tests"] == named


@pytest.mark.parametrize(FIELDS, DECISIONS, ids=[p[0] for p in DECISIONS])
def test_a_recorded_lead_decision_is_read_as_intended(
        place, n, kind, flow, step, intended, named, records, text):
    where, start = place
    run = Run(lead=LEADS[flow], start=start, workdir=str(where),
              task_text=None)
    found = []
    decided, why, _ = lead.read(text)
    if decided is not None:
        found.append((decided, why))
    nums = sorted(set(int(m.group(2)) for m in (
        lead.EACH.match(line) for line in text.split(NL)) if m))
    if nums:
        each, _, _ = lead.each(text, nums)
        found.extend(each[n] for n in sorted(each))
    assert found, text
    for decided, why in found:
        got, kept = asking.decided_risk(run, step, "", decided, why)
        assert (OPERATOR if got else LEAD) == intended, decided
        if got:
            assert kept["tests"] == named


def count(pages, intended=None):
    return sum(p[6] for p in pages if intended in (None, p[4]))


def test_every_record_is_walked_once_with_its_intended_outcome():
    """65 questions to the lead (33 held), 5 lead decisions (1 held)."""
    assert [p[0] for p in NEEDS + DECISIONS] == [
        "%02d" % i for i in range(1, len(NEEDS + DECISIONS) + 1)]
    assert (count(NEEDS), count(NEEDS, OPERATOR)) == (65, 33)
    assert (count(DECISIONS), count(DECISIONS, OPERATOR)) == (5, 1)
    assert all(p[4] in (OPERATOR, LEAD) and (p[5] == []) == (p[4] == LEAD)
               for p in NEEDS + DECISIONS)
    assert len(set(p[1:4] + (p[7],) for p in NEEDS + DECISIONS)) \
        == len(NEEDS + DECISIONS)
