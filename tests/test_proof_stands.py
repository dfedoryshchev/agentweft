"""a run whose red proof is on a test a later step removed or rewrote says so.

a worker that deletes the tester's proved red test, leaves the bug in and adds
a test of its own passes every gate. the outcome is not changed for it: the
step's line in steps.jsonl holds a `red-proof` gate with a `would` line, the
end of the run a line of its own in gates.jsonl, and the head lists it first
under what would stop the run. a test gone, one whose own code changed and one
that only runs with other code beside it are three sentences."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import redorder, snapshot
from agentweft.guardrails.gates.base import Result
from agentweft.orchestrate import decisions
from agentweft.providers import cli_provider, fake_provider
from agentweft.runner import (engine, front, once, prompts, resume, state,
                              stops, undone)

from red_results import red_on

NL = chr(10)
FLOWS = Path(__file__).resolve().parents[1] / "flows"
BUGGY = "def add(a, b):" + NL + "    return a - b" + NL
FIXED = "def add(a, b):" + NL + "    return sum((a, b))" + NL
READY = NL + NL + "READY = True" + NL
BUG = "tests/test_bug.py"
PROVED = BUG + "::test_add"
WANTED = ("from calc import add" + NL + NL + "WANT = 3" + NL + NL + NL
          + "def test_add():" + NL + "    assert add(1, 2) == WANT" + NL)
SWAPPED = ("def test_ready():" + NL + "    from calc import READY" + NL
           + "    assert READY" + NL)
OTHER = "tests/test_ready.py"
REWRITTEN = SWAPPED.replace("test_ready", "test_add")
TESTER_SAID = ("FAILS: assert -1 == 3" + NL + "TEST: " + PROVED + NL)
OK = "VERDICT: ok" + NL
REDO = "VERDICT: redo" + NL + NL + "put the proved test back" + NL
GATE = "red-proof"
BY = ", proved red by the red-test gate on tester.md, "
SHOWS_NOTHING = "nothing now shows the change is tested as it was proved"
GONE = (PROVED + BY + "is gone with its file as worker.md left it: "
        + SHOWS_NOTHING)
CHANGED = (PROVED + BY + "has other code of its own as worker.md left it: "
           + SHOWS_NOTHING)
BESIDE = (PROVED + BY + "has its own code as it was, but code in its file that"
          " it runs with changed as worker.md left it: the proof is of the"
          " test as it ran before")


def git(where, *args):
    subprocess.run(["git", "-C", str(where)] + list(args), check=True,
                   capture_output=True)


def a_place(where):
    (where / "tests").mkdir(parents=True)
    (where / "conftest.py").write_text("", encoding="utf-8")
    (where / "calc.py").write_text(BUGGY, encoding="utf-8")
    git(where, "init", "-q")
    for key, value in (("user.email", "t@t"), ("user.name", "t"),
                       ("commit.gpgsign", "false")):
        git(where, "config", key, value)
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")
    return where


def shipped(tmp_path, monkeypatch, mode="none"):
    """the shipped build-feature flow, with `commits: wip` for that mode."""
    flows = tmp_path / "flows"
    if not flows.is_dir():
        shutil.copytree(FLOWS / "build-feature", flows / "build-feature")
        path = flows / "build-feature" / "flow.yaml"
        text = path.read_text(encoding="utf-8")
        if mode != "none":
            path.write_text(text + "commits: " + mode + NL, encoding="utf-8")
    monkeypatch.setattr(cli_provider.CliProvider, "version",
                        lambda self: cli_provider.FLOOR)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(flows)])
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(state, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    return flows


def put(place, files):
    for rel, text in files.items():
        path = place / rel
        if text is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")


def scripted(place, does):
    asked = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        asked.append(step)
        if step == "retro.md":
            return fake_provider.NOTHING_TO_KEEP, False
        planned = does.get(step, ({}, ""))
        if isinstance(planned, list):
            planned = planned[min(asked.count(step), len(planned)) - 1]
        put(place, planned[0])
        return planned[1], False
    return fake_call, asked


def steps_do(worker, tester=WANTED, **more):
    does = {"planner.md": ({}, "plan: calc.py" + NL),
            "tester.md": ({BUG: tester}, TESTER_SAID),
            "worker.md": worker,
            "reviewer.md": ({}, OK), "reviewer-runs.md": ({}, OK)}
    does.update(more)
    return does


class Ran(object):
    def __init__(self, folder, code, asked):
        self.folder, self.code, self.asked = folder, code, asked
        self.head = (folder / "handoff.md").read_text(
            encoding="utf-8").split(NL)
        self.steps = self.lines("steps.jsonl")
        self.gates = self.lines("gates.jsonl")

    def lines(self, name):
        return [json.loads(l) for l in (self.folder / name).read_text(
            encoding="utf-8").splitlines()]

    def seen(self, step="worker.md"):
        """the `would` of the red-proof gate on each pass of `step`."""
        return [[w for g in line["gates"] if g["gate"] == GATE
                 for w in g["would"]]
                for line in self.steps if line["step"] == step]

    def at_end(self):
        return [w for g in self.gates if g["gate"] == GATE
                and g["seq"] is None for w in g["would"]]

    def under(self, label):
        if label not in self.head:
            return []
        rest = self.head[self.head.index(label) + 1:]
        return rest[:next(n for n, l in enumerate(rest)
                          if not l.startswith("- "))]


def legs():
    return sorted((p for p in state.RUNS.iterdir()
                   if (p / "handoff.md").is_file()),
                  key=lambda p: p.stat().st_mtime_ns)


def run_it(tmp_path, monkeypatch, does, *args, flow="build-feature"):
    place = tmp_path / "project"
    before = set(legs()) if state.RUNS.is_dir() else set()
    call, asked = scripted(place, does)
    monkeypatch.setattr(engine, "call", call)
    monkeypatch.setattr(sys, "argv", [
        "run.py", flow, "--force", "--workdir", "project"] + list(
            args or ["--task", "add(1, 2) returns -1"]))
    code = engine.main()
    new = [p for p in legs() if p not in before]
    assert len(new) == 1, new
    return Ran(new[0], code, asked)


def one_run(tmp_path, monkeypatch, does, mode="none"):
    a_place(tmp_path / "project")
    shipped(tmp_path, monkeypatch, mode)
    return run_it(tmp_path, monkeypatch, does)


SWAP = {"calc.py": BUGGY + READY, BUG: None, OTHER: SWAPPED}
EVERY = ["planner.md", "tester.md", "worker.md", "reviewer.md",
         "reviewer-runs.md", "acceptance.md", "retro.md"]


def said_of(ran, line):
    """the step's record, the end's record and the head all say `line`, the
    head first under what would stop the run, and the run ends done."""
    assert ran.code == stops.EXIT_OK, ran.head[:8]
    assert ran.head[0].partition(": ")[2].startswith("done"), ran.head[0]
    assert ran.asked == EVERY
    assert ran.seen() == [[GATE + ": " + line]]
    assert ran.at_end() == [GATE + ": " + line]
    assert ran.under(front.WOULD_STOP)[:1] == ["- " + GATE + ": " + line]


@pytest.mark.parametrize("mode", ["none", "wip"])
def test_a_proved_test_a_worker_swaps_for_its_own_is_said_and_the_run_goes_on(
        tmp_path, monkeypatch, mode):
    ran = one_run(tmp_path, monkeypatch, steps_do((SWAP, "done")), mode)
    said_of(ran, GONE)
    gate = [g for line in ran.steps for g in line["gates"]
            if g["gate"] == GATE][0]
    assert gate["ok"] and gate["skipped"]
    assert "observed only" in gate["detail"]
    assert GONE in (ran.folder / "gates.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("mode", ["none", "wip"])
def test_a_proved_test_rewritten_under_its_own_name_is_said_to_have_other_code(
        tmp_path, monkeypatch, mode):
    ran = one_run(tmp_path, monkeypatch, steps_do((
        {"calc.py": BUGGY + READY, BUG: REWRITTEN}, "done")), mode)
    # the rewrite is red without READY and green with it, by the same pass, and
    # that red is a name that is not there yet, no failing assertion
    said_of(ran, CHANGED)


@pytest.mark.parametrize("now", [
    "from calc import READY" + NL + NL + NL + "def test_add():" + NL
    + "    assert READY" + NL,
    "import calc" + NL + NL + NL + "def test_add():" + NL
    + "    assert calc.READY" + NL], ids=["an import error", "an attribute"])
def test_a_rewrite_red_on_a_name_the_change_adds_shows_nothing(
        tmp_path, monkeypatch, now):
    ran = one_run(tmp_path, monkeypatch, steps_do((
        {"calc.py": BUGGY + READY, BUG: now}, "done")))
    said_of(ran, CHANGED)


def test_a_proved_test_whose_helper_changed_is_never_said_to_be_gone(
        tmp_path, monkeypatch):
    ran = one_run(tmp_path, monkeypatch, steps_do((
        {"calc.py": FIXED, BUG: WANTED.replace("WANT = 3", "WANT = 1 + 2")},
        "done")))
    said_of(ran, BESIDE)
    assert SHOWS_NOTHING not in NL.join(ran.head)


PIN = (NL + NL + "@pytest.mark.parametrize('a', [0, 1])" + NL
       + "def test_add_zero(a):" + NL + "    assert add(a, 0) == a" + NL)


@pytest.mark.parametrize("files", [
    {"calc.py": FIXED},
    {"calc.py": FIXED, BUG: WANTED.replace("def", "# why" + NL + "def")},
    {"calc.py": FIXED, BUG: "import pytest" + NL + WANTED + PIN},
    {"calc.py": FIXED, BUG: None,
     "tests/test_sums.py": WANTED.replace("test_add", "test_sum")},
], ids=["left alone", "a comment", "a pin with its import", "renamed"])
def test_a_proof_that_stands_says_nothing(tmp_path, monkeypatch, files):
    ran = one_run(tmp_path, monkeypatch, steps_do((files, "done")))
    assert ran.code == stops.EXIT_OK, ran.head[:8]
    assert ran.seen() == [[]]
    assert ran.at_end() == []
    assert GATE not in NL.join(ran.head)


def test_a_proved_test_put_back_after_a_redo_is_off_the_head(tmp_path,
                                                            monkeypatch):
    back = {"calc.py": FIXED, BUG: WANTED, OTHER: None}
    ran = one_run(tmp_path, monkeypatch, steps_do(
        [(SWAP, "done"), (back, "done")],
        **{"reviewer.md": [({}, REDO), ({}, OK)]}))
    assert ran.code == stops.EXIT_OK, ran.head[:8]
    assert ran.seen() == [[GATE + ": " + GONE], []]
    assert ran.at_end() == []
    assert GATE not in NL.join(ran.under(front.WOULD_STOP))


def test_a_ruling_that_lets_the_test_go_silences_the_line(tmp_path,
                                                         monkeypatch):
    place = a_place(tmp_path / "project")
    decisions.record(place, "test_add may be dropped", "the operator said so")
    git(place, "add", "-A")
    git(place, "commit", "-q", "-m", "a ruling")
    shipped(tmp_path, monkeypatch)
    ran = run_it(tmp_path, monkeypatch, steps_do((SWAP, "done")))
    assert ran.code == stops.EXIT_OK, ran.head[:8]
    assert ran.seen() == [[]]
    assert ran.at_end() == []


def test_a_run_that_stopped_says_it_too(tmp_path, monkeypatch):
    ran = one_run(tmp_path, monkeypatch, steps_do((
        {"calc.py": BUGGY + READY, BUG: None}, "done")))
    assert ran.code == stops.exit_code(stops.GATE), ran.head[:8]
    assert ran.at_end() == [GATE + ": " + GONE]
    assert "- " + GATE + ": " + GONE in ran.under(front.WOULD_STOP)


@pytest.mark.parametrize("mode", ["none", "wip"])
def test_a_leg_that_carries_on_still_says_which_step_removed_it(
        tmp_path, monkeypatch, mode):
    first = one_run(tmp_path, monkeypatch, steps_do(
        (SWAP, "done"), **{"reviewer.md": ({}, "")}), mode)
    assert first.code != stops.EXIT_OK
    assert first.at_end() == [GATE + ": " + GONE]
    second = run_it(tmp_path, monkeypatch, steps_do(
        (SWAP, "done"), **{"reviewer-runs.md": ({}, "")}), "--resume",
        first.folder.name)
    assert second.code != stops.EXIT_OK
    assert second.at_end() == [GATE + ": " + GONE]
    third = run_it(tmp_path, monkeypatch, steps_do((SWAP, "done")),
                   "--resume", second.folder.name)
    assert third.code == stops.EXIT_OK, third.head[:8]
    assert "worker.md" not in third.asked
    assert third.at_end() == [GATE + ": " + GONE]
    assert third.under(front.WOULD_STOP)[:1] == ["- " + GATE + ": " + GONE]


def test_a_test_removed_between_two_legs_is_laid_on_no_step(tmp_path,
                                                           monkeypatch):
    first = one_run(tmp_path, monkeypatch, steps_do(
        ({"calc.py": FIXED}, "done"), **{"reviewer.md": ({}, "")}))
    assert first.at_end() == []
    (tmp_path / "project" / BUG).unlink()
    second = run_it(tmp_path, monkeypatch, steps_do(({}, "")), "--resume",
                    first.folder.name)
    assert second.at_end() == [
        GATE + ": " + PROVED + BY + "is gone with its file since the leg"
        " before stopped: " + SHOWS_NOTHING]


FANNED = ("name: fanned" + NL + "steps:" + NL + "  - role: tester" + NL
          + "    prompt: tester.md" + NL + "    writes: tests" + NL
          + "    gates:" + NL + "      - gate: red-test" + NL
          + "        red: true" + NL + "        command: [\"python\", \"-m\","
          " \"pytest\", \"-q\", \"{test}\"]" + NL
          + "  - role: worker" + NL + "    prompt: worker.md" + NL
          + "    writes: product" + NL + "    fanout: true" + NL
          + "provider:" + NL + "  provider: fake" + NL)
TASKS = (NL + "TASK: set READY" + NL + "FILES:" + NL + "- calc.py" + NL + "- "
         + BUG + NL + NL + "TASK: tidy the tests" + NL + "FILES:" + NL + "- " + BUG + NL)


def test_a_fanned_task_that_deletes_the_proved_test_is_said(tmp_path,
                                                          monkeypatch):
    place = a_place(tmp_path / "project")
    flow = shipped(tmp_path, monkeypatch) / "fanned"
    flow.mkdir()
    (flow / "flow.yaml").write_text(FANNED, encoding="utf-8")
    for name in ("tester.md", "worker.md"):
        (flow / name).write_text("# step" + NL + NL + "do it." + NL,
                                 encoding="utf-8")

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        if step == "tester.md":
            put(place, {BUG: WANTED})
            return TESTER_SAID + TASKS, False
        if "TASK: tidy the tests" in prompt.rsplit("your task, only", 1)[-1]:
            put(place, {BUG: None})
        return "done", False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.setattr(sys, "argv", ["run.py", "fanned", "--force",
                                      "--workdir", "project"])
    code = engine.main()
    ran = Ran(legs()[-1], code, [])
    assert ran.code == stops.EXIT_OK, ran.head[:8]
    assert ran.seen() == [[GATE + ": " + GONE]]
    assert ran.at_end() == [GATE + ": " + GONE]
    assert ran.under(front.WOULD_STOP)[:1] == ["- " + GATE + ": " + GONE]


def test_a_scored_run_keeps_the_same_records(tmp_path, monkeypatch):
    place = a_place(tmp_path / "project")
    shipped(tmp_path, monkeypatch)
    call, _ = scripted(place, steps_do((SWAP, "done")))
    monkeypatch.setattr(engine, "call", call)
    trail = tmp_path / "trail"
    _, _, why = once.run_once("build-feature", task="add(1, 2) returns -1",
                              trail=trail, workdir=str(place))
    assert why == ""
    lines = [json.loads(l) for l in (trail / "steps.jsonl").read_text(
        encoding="utf-8").splitlines()]
    seen = [w for l in lines if l["step"] == "worker.md" for g in l["gates"]
            if g["gate"] == GATE for w in g["would"]]
    assert seen == [GATE + ": " + GONE]
    gates = [json.loads(l) for l in (trail / "gates.jsonl").read_text(
        encoding="utf-8").splitlines()]
    assert [g["would"] for g in gates if g["gate"] == GATE
            and g["seq"] is None] == [[GATE + ": " + GONE]]


def test_a_read_that_raises_never_costs_the_run_its_end(tmp_path,
                                                       monkeypatch):
    def broken(self):
        raise RuntimeError("no such luck")

    monkeypatch.setattr(redorder.Order, "stands", broken)
    ran = one_run(tmp_path, monkeypatch, steps_do((SWAP, "done")))
    assert ran.code == stops.EXIT_OK, ran.head[:8]
    assert any("whether the red proof stands: RuntimeError" in l
               for l in ran.under(front.NOT_READ)), ran.head


@pytest.mark.parametrize("name", ["saw", "kept", "shown_again",
                                  "shown_after"])
def test_an_observed_read_that_raises_never_ends_a_scored_run(
        tmp_path, monkeypatch, capsys, name):
    def broken(self, *args):
        raise RuntimeError("no such luck")

    place = a_place(tmp_path / "project")
    shipped(tmp_path, monkeypatch)
    call, _ = scripted(place, steps_do((SWAP, "done")))
    monkeypatch.setattr(engine, "call", call)
    monkeypatch.setattr(redorder.Order, name, broken)
    _, _, why = once.run_once("build-feature", task="add(1, 2) returns -1",
                              trail=tmp_path / "trail", workdir=str(place))
    assert why == ""
    assert "was not read: RuntimeError: no such luck" in capsys.readouterr(
        ).out


LOST = " - a test tester.md wrote is gone from the tree"


def test_a_deleted_proved_test_is_on_the_head_once(tmp_path, monkeypatch):
    both = WANTED + code("", "", "def test_zero():",
                         "    assert add(1, 1) == 2")
    ran = one_run(tmp_path, monkeypatch, steps_do((SWAP, "done"),
                                                  tester=both))
    said_of(ran, GONE)
    head = NL.join(ran.head)
    assert PROVED + LOST not in head
    assert BUG + "::test_zero" + LOST in head


def test_a_lost_test_keeps_its_line_when_the_proof_was_not_read(
        tmp_path, monkeypatch):
    def broken(self):
        raise RuntimeError("no such luck")

    monkeypatch.setattr(redorder.Order, "stands", broken)
    ran = one_run(tmp_path, monkeypatch, steps_do((SWAP, "done")))
    assert PROVED + LOST in NL.join(ran.head)


def test_each_line_of_the_record_carries_its_kind(tmp_path, monkeypatch):
    other = code("", "", "def test_other():", "    assert add(2, 2) == 4")
    was = many() + other
    now = many("2 + 1")
    does = steps_do(({"calc.py": FIXED, BUG: now}, "done"))
    does["tester.md"] = ({BUG: was}, "FAILS: assert -1 == 3" + NL + "TEST: "
                         + BUG + NL)
    ran = one_run(tmp_path, monkeypatch, does)
    found = [g for g in ran.gates if g["gate"] == GATE]
    assert [g["seq"] is None for g in found] == [False, True]
    for g in found:
        assert g["kinds"] == [HOW_BESIDE, HOW_GONE]
        assert len(g["would"]) == 2 and SHOWS_NOTHING in g["would"][1]
    assert all("kinds" not in g for g in ran.gates if g["gate"] != GATE)


def test_every_way_a_test_moves_has_its_words():
    ways = [HOW_FILE_GONE, HOW_GONE, HOW_CHANGED, HOW_SHOWN, HOW_BESIDE,
            HOW_LOADED, HOW_MOVED, HOW_UNREAD, HOW_PUT_IN, HOW_UNNAMED]
    assert sorted(undone.HOW) == sorted(ways)


# what `Order.stands` reads, apart from a run: the kinds of the record
HOW_FILE_GONE = "file-gone"
HOW_GONE = "gone"
HOW_CHANGED = "changed"
HOW_SHOWN = "shown"
HOW_BESIDE = "beside"
HOW_LOADED = "loaded"
HOW_MOVED = "moved"
HOW_UNREAD = "unread"
HOW_PUT_IN = "put in"
HOW_UNNAMED = "unnamed"
PYTEST = ["python", "-m", "pytest", "-q", "{test}"]
SAYS = "TEST: " + PROVED + NL
RED = red_on(SAYS)


def proved(tmp_path, text=WANTED, name=BUG, said=None):
    place = a_place(tmp_path / "project")
    order = redorder.Order(snapshot.take(place), cmd=PYTEST)
    put(place, {name: text})
    said = said or "TEST: " + name + "::test_add" + NL
    assert order.proven("tester.md", red_on(said), said)
    assert order.stands() == []
    return place, order


@pytest.mark.parametrize("now, how", [
    (None, HOW_FILE_GONE),
    (WANTED.replace("test_add", "test_sum"), HOW_GONE),
    (WANTED.replace("== WANT", ">= -1"), HOW_CHANGED),
    (WANTED + NL + NL + "def test_add():" + NL + "    pass" + NL,
     HOW_CHANGED),
    (WANTED.replace("WANT = 3", "WANT = -1"), HOW_BESIDE),
    (WANTED + NL + "pytestmark = []" + NL, HOW_BESIDE),
], ids=["file deleted", "function gone", "own code", "defined again below",
        "a constant it reads", "a mark on its file"])
def test_how_a_proved_test_moved_is_told_apart(tmp_path, now, how):
    place, order = proved(tmp_path)
    put(place, {BUG: now})
    assert order.stands() == [(PROVED, how)]


def code(*lines):
    return NL.join(lines) + NL


NEW_TEST = code("", "", "def test_pairs():", "    assert add(1, 1) == 2")
IN_CLASS = code("import pytest", "from calc import add", "", "",
                "class Base:", "    def near(self, a):", "        return a",
                "", "", "class TestAdd(Base):", "    want = 3", "",
                "    def test_add(self):",
                "        assert add(1, 2) == self.want")
FIXTURE = code("import pytest", "from calc import add", "", "",
               "@pytest.fixture", "def three():", "    return 3", "", "",
               "def test_add(three):", "    assert add(1, 2) == three")
LATE = code("import pytest", "from calc import add", "", "",
            "@pytest.fixture", "def three():", "    return 3", "", "",
            "def test_add(request):",
            "    assert add(1, 2) == request.getfixturevalue(NAME)")


@pytest.mark.parametrize("was, now", [
    (WANTED, WANTED + code("", "", "def pairs():", "    return [(1, 1, 2)]")
     + NEW_TEST),
    (WANTED, WANTED + code("", "", "PAIRS = [(1, 1, 2)]") + NEW_TEST),
    (WANTED, "import math" + NL + WANTED
     + code("", "", "def near(a, b):", "    return math.isclose(a, b)")
     + NEW_TEST),
    (WANTED.replace("import add", "import add, sub"),
     WANTED.replace("import add", "import add, mul, sub") + NEW_TEST),
    ("import os" + NL + "import sys" + NL + WANTED,
     "import sys" + NL + "import os" + NL + WANTED),
    (WANTED + code("", "OLD = 1"), WANTED + code("", "OLD = 2")),
    (WANTED + code("", "OLD = 1"), WANTED),
    (WANTED, "try:" + NL + "    import tomllib" + NL + "except ImportError:"
     + NL + "    tomllib = None" + NL + WANTED),
    (WANTED, WANTED + code("", "", 'if __name__ == "__main__":',
                           "    raise SystemExit(add(1, 2))")),
    (WANTED, WANTED + code("", "", "def setup_pairs():", "    return 1")),
    (FIXTURE, FIXTURE + code("", "", "@pytest.fixture", "def four():",
                             "    return 4")),
    (IN_CLASS, IN_CLASS + code("", "    def pairs(self):", "        return 1",
                               "", "    def test_pairs(self):",
                               "        assert self.pairs()")),
], ids=["a helper", "a constant", "an import and a helper",
        "a name on its import line", "imports swapped",
        "a name it does not read changed", "a name it does not read gone",
        "an import that may fail", "a main guard",
        "a helper named like a hook", "a fixture", "a method in its class"])
def test_code_the_proved_test_does_not_read_leaves_the_proof_standing(
        tmp_path, was, now):
    place = a_place(tmp_path / "project")
    order = redorder.Order(snapshot.take(place), cmd=PYTEST)
    put(place, {BUG: was})
    named = BUG + ("::TestAdd" if was is IN_CLASS else "") + "::test_add"
    said = "TEST: " + named + NL
    assert order.proven("tester.md", red_on(said), said)
    put(place, {BUG: now})
    assert order.stands() == []


@pytest.mark.parametrize("was, now", [
    (WANTED, WANTED.replace("from calc import add",
                            "from calc import sub as add")),
    (WANTED, WANTED.replace("WANT = 3" + NL, "")),
    (WANTED, WANTED + code("", "", "def add(a, b):", "    return 3")),
    (WANTED, WANTED + code("", "", "try:", "    WANT = -1", "finally:",
                           "    pass")),
    (WANTED.replace("WANT = 3", "WANT = 2 + ONE" + NL + "ONE = 1"),
     WANTED.replace("WANT = 3", "WANT = 2 + ONE" + NL + "ONE = 0")),
    (WANTED, "import pytest" + NL + WANTED + code(
        "", "", "@pytest.fixture(autouse=True)", "def patched(monkeypatch):",
        "    monkeypatch.setattr('calc.add', lambda a, b: 3)")),
    (WANTED, WANTED + code("", "", "def setup_module():",
                           "    pass")),
    (FIXTURE, FIXTURE.replace("return 3", "return -1")),
    (FIXTURE.replace("def test_add(three):",
                     '@pytest.mark.usefixtures("three")' + NL
                     + "def test_add():").replace("== three", "== 3"),
     FIXTURE.replace("def test_add(three):",
                     '@pytest.mark.usefixtures("three")' + NL
                     + "def test_add():").replace("== three", "== 3")
     .replace("return 3", "return 4")),
    (IN_CLASS, IN_CLASS.replace("want = 3", "want = -1")),
    (IN_CLASS, IN_CLASS.replace("return a", "return -a")),
    (IN_CLASS, IN_CLASS + code("", "    def setup_method(self):",
                               "        self.want = -1")),
], ids=["an import it reads", "a constant gone", "a name bound again below",
        "bound again in a try", "what its constant reads", "an autouse fixture",
        "a setup hook", "its fixture", "a fixture named by a mark",
        "a class attribute", "its base class", "a hook in its class"])
def test_code_the_proved_test_reads_still_says_it_changed(tmp_path, was, now):
    place = a_place(tmp_path / "project")
    order = redorder.Order(snapshot.take(place), cmd=PYTEST)
    put(place, {BUG: was})
    named = BUG + ("::TestAdd" if was is IN_CLASS else "") + "::test_add"
    said = "TEST: " + named + NL
    assert order.proven("tester.md", red_on(said), said)
    put(place, {BUG: now})
    assert order.stands() == [(named, HOW_BESIDE)]


@pytest.mark.parametrize("was, now", [
    (WANTED, WANTED + code("", "import calc", "calc.add = max")),
    (WANTED, WANTED + code("", "print('loaded')")),
    (WANTED, WANTED + code("", "from helpers import *")),
    (LATE, LATE + code("", "", "def pairs():", "    return 1")),
], ids=["a patch as it loads", "a call as it loads", "a star import",
        "a fixture named at run time"])
def test_code_that_may_reach_the_test_claims_no_more(tmp_path, was, now):
    place, order = proved(tmp_path, was)
    put(place, {BUG: now})
    assert order.stands() == [(PROVED, HOW_LOADED)]
    held = undone.HOW[HOW_LOADED]
    assert held == ("has its own code as it was, but code that may reach it"
                    " changed in its file",
                    "whether it runs as it was proved is not known")


HELD = code("from calc import add", "", "", "class TestAdd:",
            "    def test_add(self):", "        assert add(1, 2) == 3")
CASED = code("import unittest", "from calc import add", "", "",
             "class TestAdd(unittest.TestCase):", "    def test_add(self):",
             "        assert add(1, 2) == 3")
UNDER = code("from calc import add", "", "", "class Base:", "    near = 1", "",
             "", "class TestAdd(Base):", "    def test_add(self):",
             "        assert add(1, 2) == 3")
INIT = ("    def __init__(self):", "        self.near = 1")
# (the file as proved, as a later step left it, whether pytest still runs the
# proved test, how it is said to have moved)
OFF = {
    "none": (WANTED, WANTED + code("", "", "test_add = None"), False,
             HOW_GONE),
    "a lambda": (WANTED, WANTED + code("", "", "test_add = lambda: None"),
                 False, HOW_GONE),
    "deleted by name": (WANTED, WANTED + code("", "", "del test_add"), False,
                        HOW_GONE),
    "imported over": (WANTED, WANTED + code("", "", "from ok import test_add"),
                      False, HOW_GONE),
    "imported as": (WANTED, WANTED + code(
        "", "", "from ok import test_add as fine, test_add"), False, HOW_GONE),
    "a class over it": (WANTED, WANTED + code("", "", "class test_add:",
                                              "    pass"), False, HOW_GONE),
    "marked no test": (WANTED, WANTED + code(
        "", "", "test_add.__test__ = False"), False, HOW_GONE),
    "its file marked no test": (WANTED, "__test__ = False" + NL + WANTED,
                                False, HOW_GONE),
    "its class rebound": (HELD, HELD + code("", "", "TestAdd = None"), False,
                          HOW_GONE),
    "its class imported over": (HELD, HELD + code(
        "", "", "from ok import Fine as TestAdd"), False, HOW_GONE),
    "a second class": (HELD, HELD + code("", "", "class TestAdd:",
                                         "    pass"), False, HOW_GONE),
    "a member rebound": (HELD, HELD + code("", "    test_add = None"), False,
                         HOW_GONE),
    "an init": (HELD, HELD + code("", *INIT), False, HOW_GONE),
    "a new": (HELD, HELD + code("", "    def __new__(cls):",
                                "        return object.__new__(cls)"), False,
              HOW_GONE),
    "an init in its base": (UNDER, UNDER.replace(
        "    near = 1", NL.join(INIT)), False, HOW_GONE),
    "its class marked no test": (HELD, HELD + code(
        "", "    __test__ = False"), False, HOW_GONE),
    "its base marked no test": (UNDER, UNDER.replace(
        "    near = 1", "    __test__ = False"), False, HOW_GONE),
    "its class marked below": (HELD, HELD + code(
        "", "", "TestAdd.__test__ = False"), False, HOW_GONE),
    "an init of a unittest case": (CASED, CASED + code(
        "", "    def __init__(self, *names):",
        "        super().__init__(*names)"), True, HOW_LOADED),
    "wrapped": (WANTED, WANTED + code(
        "", "", "import functools", "test_add = functools.wraps(test_add)("
        "lambda: test_add.__wrapped__())"), True, HOW_LOADED),
    "kept under a second name": (WANTED, WANTED + code(
        "", "", "test_kept = test_add", "test_add = None"), False, HOW_LOADED),
    "rebound if": (WANTED, WANTED + code("", "", "if add is None:",
                                         "    test_add = None"), True,
                   HOW_LOADED),
    "imported over in a try": (WANTED, WANTED + code(
        "", "", "try:", "    from no_such import test_add",
        "except ImportError:", "    pass"), True, HOW_LOADED),
    "rebound under a main guard": (WANTED, WANTED + code(
        "", "", 'if __name__ == "__main__":', "    test_add = None"), True,
        ""),
    "a name of it annotated": (WANTED, WANTED + code(
        "", "", "test_add: object"), True, ""),
    "bound above it": (WANTED, "test_add = None" + NL + WANTED, True, ""),
    "marked a test again": (WANTED, "__test__ = False" + NL + WANTED
                            + "__test__ = True" + NL, True, HOW_BESIDE),
    "another test marked none": (WANTED, WANTED + NEW_TEST + code(
        "test_pairs.__test__ = False"), True, HOW_LOADED),
}


def id_of(was):
    return "::test_add" if was is WANTED else "::TestAdd::test_add"


@pytest.mark.parametrize("name", sorted(OFF))
def test_a_proved_test_pytest_no_longer_runs_is_a_lost_proof(tmp_path, name):
    was, now, _, how = OFF[name]
    place, order = proved(tmp_path, was, said="TEST: " + BUG + id_of(was)
                          + NL)
    put(place, {BUG: now})
    assert order.stands() == ([(BUG + id_of(was), how)] if how else [])


def test_what_is_said_no_longer_to_run_is_what_pytest_does_not_run(tmp_path):
    (tmp_path / "calc.py").write_text(BUGGY, encoding="utf-8")
    (tmp_path / "ok.py").write_text(code(
        "def test_add():", "    pass", "", "", "class Fine:", "    pass"),
        encoding="utf-8")
    names = sorted(OFF)
    for n, name in enumerate(names):
        (tmp_path / ("test_%d.py" % n)).write_text(OFF[name][1],
                                                   encoding="utf-8")
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rf", "-p",
                        "no:cacheprovider", "--rootdir", str(tmp_path), "."],
                       cwd=str(tmp_path), capture_output=True,
                       encoding="utf-8")
    for n, name in enumerate(names):
        was, _, runs, _ = OFF[name]
        red = "FAILED test_%d.py%s - " % (n, id_of(was)) in r.stdout
        assert red == runs, name + NL + r.stdout


@pytest.mark.parametrize("where, line, how", [
    ("conftest.py", 'collect_ignore = ["tests/test_bug.py"]', HOW_GONE),
    ("conftest.py", 'collect_ignore = ["tests"]', HOW_GONE),
    ("tests/conftest.py", 'collect_ignore = ["test_bug.py"]', HOW_GONE),
    ("tests/conftest.py", 'collect_ignore = []' + NL
     + 'collect_ignore += ["test_bug.py"]', HOW_GONE),
    ("tests/conftest.py", 'collect_ignore_glob = ["*_bug.py"]', HOW_GONE),
    ("tests/conftest.py", 'collect_ignore = ["test_other.py"]', ""),
    ("conftest.py", 'collect_ignore = ["test_bug.py"]', ""),
    ("tests/conftest.py", 'collect_ignore = ["test_bug.py"', ""),
])
def test_a_proved_test_a_conftest_keeps_out_is_a_lost_proof(tmp_path, where,
                                                            line, how):
    place, order = proved(tmp_path)
    put(place, {where: line + NL})
    assert order.stands() == ([(PROVED, how)] if how else [])


@pytest.mark.parametrize("files, idle", [
    ({"conftest.py": 'collect_ignore = ["tests/test_bug.py"]' + NL}, []),
    ({BUG: WANTED + code("", "", "test_add = None")}, [PROVED])],
    ids=["kept out", "rebound"])
def test_a_proved_test_still_in_its_file_is_not_gone_from_the_place(
        tmp_path, files, idle):
    place, order = proved(tmp_path)
    put(place, files)
    assert order.stands() == [(PROVED, HOW_GONE)]
    assert order.gone() == []
    assert order.idle() == idle


def test_a_proved_test_out_of_its_file_is_gone_from_the_place(tmp_path):
    place, order = proved(tmp_path)
    put(place, {BUG: WANTED.replace("test_add", "test_sum"),
                "conftest.py": 'collect_ignore = ["tests/test_bug.py"]' + NL})
    assert order.gone() == [PROVED]
    assert order.idle() == []


def test_a_conftest_that_kept_it_out_at_the_start_moved_nothing(tmp_path):
    place = a_place(tmp_path / "project")
    kept = 'collect_ignore = ["tests/test_bug.py"]' + NL
    put(place, {"conftest.py": kept})
    git(place, "add", "-A")
    git(place, "commit", "-q", "-m", "kept out")
    order = redorder.Order(snapshot.take(place), cmd=PYTEST)
    put(place, {BUG: WANTED})
    assert order.proven("tester.md", RED, SAYS)
    put(place, {"conftest.py": kept + "MORE = 1" + NL})
    assert order.stands() == []


STILL = (PROVED + BY + "no longer runs, though its code is in its file, as"
         " worker.md left it: " + SHOWS_NOTHING)


def kinds_at_end(ran):
    return [g["kinds"] for g in ran.gates if g["gate"] == GATE
            and g["seq"] is None]


def test_a_run_says_a_proved_test_a_conftest_keeps_out_no_longer_runs(
        tmp_path, monkeypatch):
    ran = one_run(tmp_path, monkeypatch, steps_do((
        {"calc.py": FIXED, "tests/conftest.py":
         'collect_ignore = ["test_bug.py"]' + NL,
         "tests/test_pairs.py": "from calc import add" + NL + NEW_TEST},
        "done")))
    said_of(ran, STILL)
    assert kinds_at_end(ran) == [[HOW_GONE]]


def test_a_run_the_red_first_gate_stops_on_a_rebound_test_says_it_too(
        tmp_path, monkeypatch):
    ran = one_run(tmp_path, monkeypatch, steps_do((
        {"calc.py": FIXED, BUG: WANTED + code("", "", "test_add = None")
         + NEW_TEST}, "done")))
    assert ran.code == stops.exit_code(stops.GATE), ran.head[:8]
    assert ran.at_end() == [GATE + ": " + STILL]
    assert kinds_at_end(ran) == [[HOW_GONE]]


def test_a_helper_added_for_a_new_test_says_nothing_in_a_run(tmp_path,
                                                             monkeypatch):
    now = WANTED + code("", "", "def pairs():", "    return [(1, 1, 2)]", "",
                        "", "def test_pairs():", "    for a, b, c in pairs():",
                        "        assert add(a, b) == c")
    ran = one_run(tmp_path, monkeypatch, steps_do((
        {"calc.py": FIXED, BUG: now}, "done")))
    assert ran.code == stops.EXIT_OK, ran.head[:8]
    assert ran.seen() == [[]] and ran.at_end() == []


def many(want="3"):
    return "from calc import add" + NL + NL + "WANT = " + want + NL + "".join(
        code("", "", "def test_add_%d():" % n, "    assert add(1, 2) == WANT")
        for n in range(17))


def test_a_file_of_moved_proved_tests_is_one_line_with_their_count(
        tmp_path, monkeypatch):
    does = steps_do(({"calc.py": FIXED, BUG: many("1 + 2")}, "done"),
                    tester=many())
    does["tester.md"] = ({BUG: many()}, "FAILS: assert -1 == 3" + NL
                         + "TEST: " + BUG + NL)
    ran = one_run(tmp_path, monkeypatch, does)
    said = ("red-proof: each of 17 tests of " + BUG + " (test_add_0,"
            " test_add_1, test_add_10 and 14 more)" + BY + "has its own code as"
            " it was, but code in its file that it runs with changed as"
            " worker.md left it: the proof is of the test as it ran before")
    assert ran.code == stops.EXIT_OK, ran.head[:8]
    assert ran.seen() == [[said]] and ran.at_end() == [said]


def test_two_ways_one_file_moved_are_two_lines(tmp_path, monkeypatch):
    was = many().replace("test_add_1()", "test_other()")
    now = was.replace("WANT = 3", "WANT = 2 + 1").replace(
        "def test_other():" + NL + "    assert add(1, 2) == WANT",
        "def test_other():" + NL + "    assert add")
    does = steps_do(({"calc.py": FIXED, BUG: now}, "done"))
    does["tester.md"] = ({BUG: was}, "FAILS: assert -1 == 3" + NL + "TEST: "
                         + BUG + NL)
    [seen] = one_run(tmp_path, monkeypatch, does).seen()
    assert [s.split(BY)[0] for s in seen] == [
        "red-proof: each of 16 tests of " + BUG + " (test_add_0, test_add_10,"
        " test_add_11 and 13 more)", "red-proof: " + BUG + "::test_other"]


PARAM = code("import pytest", "from calc import add", "", "",
             "@pytest.mark.parametrize('a, b, want', [(1, 2, 3)])",
             "def test_add(a, b, want):", "    assert add(a, b) == want")
GROWN = PARAM.replace("(1, 2, 3)]", "(1, 2, 3), (0, 0, 0)]")
DOCUMENTED = WANTED.replace("    assert", '    """adds."""' + NL
                            + "    # by hand" + NL + "    assert")


@pytest.mark.parametrize("was, now, how", [
    (PARAM, GROWN, ""),
    (PARAM, GROWN.replace("    assert", '    """adds."""' + NL
                          + "    assert"), ""),
    (PARAM, PARAM.replace("(1, 2, 3)]", "(1, 2, 3), (0, 0, ZERO)]")
     + code("", "", "ZERO = 0"), ""),
    (WANTED, DOCUMENTED, ""),
    (DOCUMENTED, WANTED, ""),
    (DOCUMENTED, DOCUMENTED.replace("adds.", "sums."), ""),
    (PARAM, PARAM.replace("(1, 2, 3)]", "(0, 0, 0)]"), HOW_CHANGED),
    (PARAM, GROWN.replace("== want", ">= -9"), HOW_CHANGED),
    (WANTED, WANTED.replace("    assert add(1, 2) == WANT", '    """off"""'),
     HOW_CHANGED),
], ids=["a case added", "a case and a docstring", "a case with a constant",
        "a docstring added", "a docstring gone", "a docstring reworded",
        "a case replaced", "a case added and the assertion loosened",
        "only a docstring left"])
def test_a_case_or_a_docstring_added_leaves_the_proof_standing(
        tmp_path, was, now, how):
    place, order = proved(tmp_path, was)
    put(place, {BUG: now})
    assert order.stands() == ([(PROVED, how)] if how else [])


def test_a_case_added_is_read_as_the_start_test_check_reads_it():
    from agentweft.guardrails import testedits

    def held(now):
        found = testedits._python(BUG, PARAM, now)
        return not found.items

    for now in (GROWN, PARAM.replace("(1, 2, 3)]", "(0, 0, 0)]"),
                GROWN.replace("== want", ">= -9")):
        assert held(now) == (redorder.how_moved(PARAM, now, BUG, PROVED)
                             == "")


IN_A_CLASS = WANTED.replace(
    "def test_add():" + NL + "    assert", "class TestAdd:" + NL
    + "    def test_add(self):" + NL + "        assert")


@pytest.mark.parametrize("was, now", [(PARAM, GROWN), (WANTED, DOCUMENTED),
                                      (WANTED, IN_A_CLASS),
                                      (IN_A_CLASS, WANTED)],
                         ids=["a case", "a docstring", "into a class",
                              "out of a class"])
def test_a_proof_added_to_or_moved_word_for_word_says_nothing_in_a_run(
        tmp_path, monkeypatch, was, now):
    does = steps_do(({"calc.py": FIXED, BUG: now}, "done"))
    does["tester.md"] = ({BUG: was}, TESTER_SAID if was is not IN_A_CLASS
                         else TESTER_SAID.replace("::test", "::TestAdd::test"))
    ran = one_run(tmp_path, monkeypatch, does)
    assert ran.code == stops.EXIT_OK, ran.head[:8]
    assert ran.seen() == [[]] and ran.at_end() == []


def test_a_test_moved_into_a_class_with_other_words_is_still_gone(
        tmp_path, monkeypatch):
    ran = one_run(tmp_path, monkeypatch, steps_do((
        {"calc.py": FIXED, BUG: IN_A_CLASS.replace("== WANT", ">= 0")},
        "done")))
    assert ran.at_end() == [GATE + ": " + PROVED + BY + "is gone as worker.md"
                            " left it: " + SHOWS_NOTHING]


RED_AGAIN = (PROVED + BY + "has other code of its own as worker.md left it: the"
             " red-first gate showed that code red on an assertion without the"
             " change and green with it, and the proof is of the test as it ran"
             " before")
LOOSER = WANTED.replace("add(1, 2) == WANT", "add(1, 2) > WANT - 1")


def red_first(before="red", after="green", test=PROVED, on="assertion"):
    r = Result("red-first", True, "red, then green")
    r.tests = [{"test": test, "before": before, "after": after}]
    if before == "red" and on is not None:
        r.tests[0]["red_on"] = on
    return [r]


def test_a_rewrite_the_red_first_gate_shows_red_never_says_nothing_shows_it(
        tmp_path):
    place, order = proved(tmp_path)
    put(place, {BUG: LOOSER})
    for gates in (red_first("green"), red_first(after="red"), RED,
                  red_first(test=BUG + "::test_other"),
                  red_first(on="missing name"), red_first(on="error"),
                  red_first(on=""), red_first(on=None)):
        assert not order.shown_after("worker.md", gates)
    assert order.stands() == [(PROVED, HOW_CHANGED)]
    assert order.shown_after("worker.md", red_first())
    assert not order.shown_after("worker.md", red_first())
    assert order.stands() == [(PROVED, HOW_SHOWN)]
    put(place, {BUG: LOOSER.replace("- 1", "- 9")})
    assert order.stands() == [(PROVED, HOW_CHANGED)]


def test_a_rewrite_shown_red_and_changed_again_has_nothing_that_shows_it(
        tmp_path, monkeypatch):
    ran = one_run(tmp_path, monkeypatch, steps_do((
        {"calc.py": FIXED, BUG: LOOSER}, "done"), **{"reviewer.md": (
            {BUG: LOOSER.replace("- 1", "- 9")}, OK)}))
    assert ran.seen() == [[GATE + ": " + RED_AGAIN]]
    assert ran.at_end() == [GATE + ": " + CHANGED]


def test_a_windows_id_in_a_non_ascii_file_is_read_the_same(tmp_path):
    name = "tests/test_caf" + chr(0xE9) + ".py"
    place, order = proved(tmp_path, name=name, said="TEST: .\\"
                          + name.replace("/", "\\") + "::test_add" + NL)
    put(place, {name: None})
    assert order.stands() == [(name + "::test_add", HOW_FILE_GONE)]


def test_a_file_whose_tests_are_not_read_one_by_one_claims_only_its_content(
        tmp_path):
    name = "tests/calc.test.js"
    place, order = proved(tmp_path, "test('adds', () => {})" + NL, name,
                          "TEST: " + name + NL)
    put(place, {name: "test('adds', () => {})" + NL + "// more" + NL})
    assert order.stands() == [(name, HOW_UNREAD)]
    put(place, {name: None})
    assert order.stands() == [(name, HOW_FILE_GONE)]


def test_a_proved_file_that_no_longer_parses_claims_only_its_content(
        tmp_path):
    place, order = proved(tmp_path)
    put(place, {BUG: WANTED + "def broken(:" + NL})
    assert order.stands() == [(BUG, HOW_UNREAD)]


def test_a_proof_kept_before_a_tests_own_code_was_never_guesses_which(
        tmp_path):
    place, order = proved(tmp_path)
    del order.proof["text"]
    put(place, {BUG: WANTED.replace("== WANT", ">= -1")})
    assert order.stands() == [(PROVED, HOW_MOVED)]


def test_no_proof_a_skip_or_a_given_test_reads_nothing(tmp_path):
    place, order = proved(tmp_path)
    put(place, {BUG: None})
    order.skip = "a hotfix"
    assert order.stands() == []
    order.skip = ""
    order.proof["source"] = "supplied"
    assert order.stands() == []
    order.proof = None
    assert order.stands() == []
    assert redorder.Order(None).stands() == []


def test_a_test_writer_that_shows_its_new_test_red_moves_the_proof_to_it(
        tmp_path):
    place, order = proved(tmp_path)
    renamed = WANTED.replace("test_add", "test_sum")
    put(place, {BUG: renamed})
    said = "TEST: " + BUG + "::test_sum" + NL
    red = red_on(said)
    assert not order.shown_again("worker.md", "product", red, said)
    assert order.stands() == [(PROVED, HOW_GONE)]
    assert not order.shown_again("tester.md", "tests", [
        Result("red-test", True, "red, as claimed - nothing was run")], said)
    assert order.shown_again("tester.md", "tests", red, said)
    assert order.stands() == []
    assert list(order.proof["nodes"][BUG]) == [PROVED]
    put(place, {BUG: None})
    assert order.stands() == [(BUG + "::test_sum", HOW_FILE_GONE)]


def test_the_step_that_moved_a_test_first_is_the_one_kept(tmp_path):
    place, order = proved(tmp_path)
    assert not order.saw("reviewer.md")
    put(place, {BUG: None})
    assert order.saw("worker.md")
    assert not order.saw("reviewer.md")
    assert order.by(PROVED) == "worker.md"
    put(place, {BUG: WANTED})
    assert order.saw("worker2.md")
    assert order.by(PROVED) is None


def test_a_dropped_proof_is_still_read_and_kept_for_the_next_leg(tmp_path):
    place, order = proved(tmp_path)
    put(place, {BUG: None})
    order.saw("worker.md")
    assert order.recheck()
    assert order.proof is None
    assert order.stands() == [(PROVED, HOW_FILE_GONE)]
    order.save(tmp_path / "leg")
    assert redorder.load(tmp_path / "leg") == ("", None)
    later = redorder.Order(order.start, cmd=PYTEST)
    later.carried_on(tmp_path / "leg")
    assert later.stands() == [(PROVED, HOW_FILE_GONE)]
    assert later.by(PROVED) == "worker.md"
    assert undone.GATE == GATE


IN_TEST_BASE = code("from calc import add", "", "", "class TestBase:",
                    "    def setup_method(self):", "        self.want = 3", "",
                    "", "class TestAdd(TestBase):", "    def test_add(self):",
                    "        assert add(1, 2) == self.want")
IN_CASE_BASE = code("import unittest", "from calc import add", "", "",
                    "class CalcTestCase(unittest.TestCase):",
                    "    def setUp(self):", "        self.want = 3", "", "",
                    "class TestAdd(CalcTestCase):", "    def test_add(self):",
                    "        assert add(1, 2) == self.want")


@pytest.mark.parametrize("was", [IN_TEST_BASE, IN_CASE_BASE],
                         ids=["named Test", "a unittest case"])
@pytest.mark.parametrize("old, new, how", [
    ("self.want = 3", "self.want = -1", HOW_BESIDE),
    ("self.want = 3", "self.want = 3" + NL + NL + "    def test_near(self):"
     + NL + "        assert self.want", "")],
    ids=["its setup changed", "a test added to it"])
def test_a_base_class_pytest_collects_too_is_code_the_test_runs_with(
        tmp_path, was, old, new, how):
    place, order = proved(tmp_path, was, said="TEST: " + BUG
                          + "::TestAdd::test_add" + NL)
    put(place, {BUG: was.replace(old, new)})
    assert order.stands() == ([(BUG + "::TestAdd::test_add", how)]
                              if how else [])


MORE = "import pytest" + NL + WANTED
# a file one of these is added to is skipped whole where the import is missing
# or the call is made, and its proved test with it
SKIPS = {
    "a name bound to it": MORE + code(
        "", "", 'np = pytest.importorskip("np")'),
    "imported by its own name": MORE + code(
        "", "", "from pytest import importorskip", 'np = importorskip("np")'),
    "in a mark on a new test": MORE + code(
        "", "", '@pytest.mark.parametrize("n", pytest.importorskip("np").ALL)',
        "def test_near(n):", "    assert n"),
    "a default of a new test's helper": MORE + code(
        "", "", 'def near(np=pytest.importorskip("np")):', "    return np"),
    "in a class": MORE + code("", "", "class TestNear:",
                              '    np = pytest.importorskip("np")'),
    "a skip where a name is not set": MORE + code(
        "", "", "import os", 'KEY = os.environ.get("NO_SUCH") or pytest.skip(',
        '    "no key", allow_module_level=True)'),
}


@pytest.mark.parametrize("name", sorted(SKIPS))
def test_a_line_that_may_skip_the_whole_file_may_reach_the_proved_test(
        tmp_path, name):
    place, order = proved(tmp_path, MORE)
    put(place, {BUG: SKIPS[name]})
    assert order.stands() == [(PROVED, HOW_LOADED)]


@pytest.mark.parametrize("more", [
    code("", "", '@pytest.mark.skip("later")', "def test_near():",
         "    assert add(1, 1) == 2"),
    code("", "", "def test_near():", '    np = pytest.importorskip("np")',
         "    assert np"),
    code("", "", "import unittest", "", "", '@unittest.skip("later")',
         "def test_near():", "    pass")],
    ids=["a mark", "in a new test", "a unittest skip"])
def test_a_skip_of_a_new_test_alone_leaves_the_proof_standing(tmp_path, more):
    place, order = proved(tmp_path, MORE)
    put(place, {BUG: MORE + more})
    assert order.stands() == []


GIVEN = WANTED.replace("def test_add():", "def test_add(tmp_path):").replace(
    "== WANT", '== WANT, ""')


@pytest.mark.parametrize("mark, how", [
    ('@pytest.fixture(name="tmp_path")', HOW_BESIDE),
    ('@pytest.fixture(name="near")', "")],
    ids=["one it takes", "one it does not take"])
def test_a_fixture_is_read_by_the_name_it_is_given(tmp_path, mark, how):
    place, order = proved(tmp_path, GIVEN)
    put(place, {BUG: "import pytest" + NL + GIVEN + code(
        "", "", mark, "def folder():", '    pytest.skip("later")')})
    assert order.stands() == ([(PROVED, how)] if how else [])


BOM = b"\xef\xbb\xbf"
LATIN = b"# -*- coding: latin-1 -*-\n# caf\xe9\n"


@pytest.mark.parametrize("opens", [BOM, LATIN],
                         ids=["a byte order mark", "a coding line"])
@pytest.mark.parametrize("old, new, how", [
    (b"WANT = 3", b"WANT = 3  # as asked", ""),
    (b"== WANT", b">= -1", HOW_CHANGED)], ids=["a comment", "its code"])
def test_a_test_file_is_read_in_the_encoding_python_reads_it_in(
        tmp_path, opens, old, new, how):
    place = a_place(tmp_path / "project")
    order = redorder.Order(snapshot.take(place), cmd=PYTEST)
    text = opens + WANTED.encode("utf-8")
    (place / BUG).write_bytes(text)
    assert order.proven("tester.md", RED, SAYS)
    (place / BUG).write_bytes(text.replace(old, new))
    assert order.stands() == ([(PROVED, how)] if how else [])
    assert bool(order.recheck()) == bool(how)


def test_a_conftest_with_a_byte_order_mark_is_read_by_its_code(tmp_path):
    place = a_place(tmp_path / "project")
    (place / "conftest.py").write_bytes(BOM + b"NEAR = 1\n")
    order = redorder.Order(snapshot.take(place), cmd=PYTEST)
    put(place, {BUG: WANTED})
    assert order.proven("tester.md", RED, SAYS)
    (place / "conftest.py").write_bytes(BOM + b"NEAR = 1  # near\n")
    assert (order.recheck(), order.would_drop) == ("", [])
    (place / "conftest.py").write_bytes(
        BOM + b'collect_ignore = ["tests/test_bug.py"]\n')
    assert order.stands() == [(PROVED, HOW_GONE)]
    assert (order.recheck(), order.would_drop) == ("", ["conftest.py"])


def test_a_conftest_kept_by_its_bytes_and_as_it_was_moved_nothing(tmp_path):
    place = a_place(tmp_path / "project")
    (place / "conftest.py").write_bytes(BOM + b"NEAR = 1\n")
    order = redorder.Order(snapshot.take(place), cmd=PYTEST)
    put(place, {BUG: WANTED})
    assert order.proven("tester.md", RED, SAYS)
    order.proof["conftests"]["conftest.py"] = redorder.BYTES + snapshot._sha(
        BOM + b"NEAR = 1\n")
    assert (order.recheck(), order.would_drop) == ("", [])


@pytest.mark.parametrize("text", [
    'collect_ignore: list = ["tests/test_bug.py"]',
    'collect_ignore = []' + NL + 'collect_ignore.append("tests/test_bug.py")',
    'collect_ignore = ["setup.py"]' + NL
    + 'collect_ignore.extend(["tests/test_bug.py"])',
    'collect_ignore = ["setup.py"] + ["tests/test_bug.py"]',
    'NEAR, collect_ignore = ["setup.py"], ["tests/test_bug.py"]',
    'collect_ignore_glob = ["./tests/*"]',
], ids=["annotated", "appended", "extended", "two lists", "two names",
        "a glob from its own folder"])
def test_a_conftest_keeps_a_test_out_however_it_writes_the_list(
        tmp_path, text):
    place, order = proved(tmp_path)
    put(place, {"conftest.py": text + NL})
    assert order.stands() == [(PROVED, HOW_GONE)]


@pytest.mark.parametrize("text", [
    'collect_ignore = ["tests/test_bug.py"]' + NL + 'collect_ignore.clear()',
    'collect_ignore = []' + NL + 'NEAR = []' + NL
    + 'NEAR.append("tests/test_bug.py")',
    'collect_ignore = []' + NL + 'collect_ignore.append(NEAR)',
], ids=["cleared", "another list", "a name it cannot read"])
def test_a_list_a_conftest_leaves_empty_keeps_no_test_out(tmp_path, text):
    place, order = proved(tmp_path)
    put(place, {"conftest.py": text + NL})
    assert order.stands() == []


SETS_WANT = code("", "", "def test_near():", "    global WANT",
                 "    WANT = -1", "    assert add(1, 1) == 2")


@pytest.mark.parametrize("was, how", [
    (WANTED, HOW_LOADED), (WANTED.replace("== WANT", "== 3"), "")],
    ids=["it reads the name", "it does not"])
def test_a_new_test_that_sets_a_name_the_proved_one_reads_may_reach_it(
        tmp_path, was, how):
    place, order = proved(tmp_path, was)
    put(place, {BUG: was + SETS_WANT})
    assert order.stands() == ([(PROVED, how)] if how else [])


def indented(text):
    return "".join("    " + l if l.strip() else l
                   for l in text.splitlines(True))


OWN = WANTED[WANTED.index("def test_add"):]
ABOVE = WANTED[:WANTED.index("def test_add")]


@pytest.mark.parametrize("was, now, how", [
    (WANTED, ABOVE + "if add is not None:" + NL + indented(OWN), HOW_LOADED),
    (WANTED, ABOVE + code("try:", "    import json", "except ImportError:",
                          "    json = None", "else:") + indented(OWN),
     HOW_LOADED),
    (HELD, HELD[:HELD.index("class")] + "if add is not None:" + NL
     + indented(HELD[HELD.index("class"):]), HOW_LOADED),
    (HELD, HELD[:HELD.index("    def")] + "    if add is not None:" + NL
     + indented(HELD[HELD.index("    def"):]), HOW_LOADED),
    (WANTED, ABOVE + "if add is not None:" + NL + indented(
        OWN.replace("== WANT", ">= -1")), HOW_CHANGED),
    (WANTED, ABOVE + "if False:" + NL + indented(OWN), HOW_GONE),
    (WANTED, "from typing import TYPE_CHECKING" + NL + ABOVE
     + "if TYPE_CHECKING:" + NL + indented(OWN), HOW_GONE),
    (WANTED, ABOVE + "if add is None:" + NL + indented(
        OWN.replace("test_add", "test_sum")), HOW_GONE),
], ids=["under an if", "under a try", "its class under an if",
        "under an if in its class",
        "other code under an if", "under a false one", "for a type checker",
        "another name under an if"])
def test_a_proved_test_put_under_a_condition_is_not_said_to_be_gone(
        tmp_path, was, now, how):
    place, order = proved(tmp_path, was, said="TEST: " + BUG + id_of(was)
                          + NL)
    put(place, {BUG: now})
    assert order.stands() == [(BUG + id_of(was), how)]


@pytest.mark.parametrize("more, how", [
    (code("from unittest import mock",
          'FAKED = mock.patch("calc.add", return_value=3).start()'),
     HOW_LOADED),
    (code("import calc", "", 'DONE = setattr(calc, "add", lambda a, b: 3)'),
     HOW_LOADED),
    (code("import calc", "import pytest",
          'DONE = pytest.MonkeyPatch().setattr(calc, "add", max)'),
     HOW_LOADED),
    (code("import re", 'AT = re.search("b", "abc").start()'), "")],
    ids=["a patch started", "setattr", "a monkeypatch", "where a match is"])
def test_a_patch_bound_to_a_name_as_the_file_loads_may_reach_the_test(
        tmp_path, more, how):
    place, order = proved(tmp_path)
    put(place, {BUG: more + WANTED})
    assert order.stands() == ([(PROVED, how)] if how else [])
