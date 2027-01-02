"""requested work a step says it left undone (its LEFT UNDONE line) ends the
run `done in part`, exit 3, the left items first on the head. a red test a
step that writes tests wrote and the tree no longer holds, still red on the
code as the run leaves it, is observed: listed under not done as what would
end the run done in part, the outcome and exit unchanged. a test merged into
another whose behaviour the run delivered, one a WRONG TEST line or a ruling
names, and a run that drops nothing are not touched."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft import runner
from agentweft.guardrails import snapshot
from agentweft.orchestrate.decisions import Decision
from agentweft.providers import cli_provider, fake_provider
from agentweft.runner import (asking, engine, front, prompts, resume, state,
                              stops, summary)


class Lazy(object):
    """the module read on each use, so a run without it fails the tests that
    need it, each on its own, and not the whole file at collection."""

    def __getattr__(self, name):
        from agentweft.runner import undone as found
        return getattr(found, name)


undone = Lazy()
NL = chr(10)
LEFT = "## left undone"
PART = "done in part"
EXIT_PART = 3
FLOWS = Path(__file__).resolve().parents[1] / "flows"
RETRO = "retro.md"
ACCEPT = "acceptance.md"
START_TEST = "def test_start():" + NL + "    assert True" + NL
ADD_BROKEN = "def add(a, b):" + NL + "    return a - b" + NL
ADD_FIXED = "def add(a, b):" + NL + "    return sum((a, b))" + NL
NEG_BROKEN = "def neg(a):" + NL + "    return a" + NL
NEG_FIXED = "def neg(a):" + NL + "    return 0 - a" + NL
ADD_TEST = (NL + NL + "def test_add():" + NL + "    from calc import add" + NL
            + "    assert add(1, 2) == 3" + NL)
NEG_TEST = (NL + NL + "def test_neg():" + NL + "    from sign import neg" + NL
            + "    assert neg(2) == -2" + NL)
REQUEST = "1. add(1, 2) returns -1" + NL + "2. neg(2) returns 2"
ADD_ID = "tests/test_calc.py::test_add"
NEG_ID = "tests/test_sign.py::test_neg"


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


def a_place(where, sign="test_sign.py"):
    (where / "tests").mkdir(parents=True)
    (where / "conftest.py").write_text("", encoding="utf-8")
    (where / "calc.py").write_text(ADD_BROKEN, encoding="utf-8")
    (where / "sign.py").write_text(NEG_BROKEN, encoding="utf-8")
    for name in ("test_calc.py", sign):
        (where / "tests" / name).write_text(START_TEST, encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")
    return snapshot.take(where)


def write(where, name, extra=""):
    f = where / "tests" / name
    f.write_text(START_TEST + extra, encoding="utf-8")


class Run(object):
    def __init__(self, start, produced=None, decided=()):
        self.start = start
        self.produced = produced or {}
        self.task_text = REQUEST
        self._decided = list(decided)

    def writes_for(self, step):
        return "tests" if step == "worker.md" else "product"

    def decided(self):
        return self._decided


def lost_after(tmp_path, sign="test_sign.py", produced=None, decided=(),
               fix_neg=False):
    start = a_place(tmp_path, sign)
    run = Run(start, produced, decided)
    write(tmp_path, "test_calc.py", ADD_TEST)
    write(tmp_path, sign, NEG_TEST)
    assert undone.written(run, "worker.md")
    write(tmp_path, sign)
    (tmp_path / "calc.py").write_text(ADD_FIXED, encoding="utf-8")
    if fix_neg:
        (tmp_path / "sign.py").write_text(NEG_FIXED, encoding="utf-8")
    return undone.lost(run, runner.config("fix-with-test"))


def test_a_red_test_a_step_wrote_and_the_tree_lost_is_left_undone(tmp_path):
    found = lost_after(tmp_path)
    assert [(i, step) for i, step, _ in found] == [(NEG_ID, "worker.md")]
    assert found[0][2].startswith("red")


def test_a_lost_test_whose_behaviour_the_run_delivered_is_not_left_undone(
        tmp_path):
    assert lost_after(tmp_path, fix_neg=True) == []


def test_a_lost_test_a_wrong_test_line_names_is_not_left_undone(tmp_path):
    said = ("WRONG TEST: " + NEG_ID + NL + "why: the spec says otherwise" + NL
            + 'spec: TASK.md:1 "neg keeps the sign"' + NL)
    assert lost_after(tmp_path, produced={"patcher.md": said}) == []


def test_a_lost_test_a_ruling_names_is_not_left_undone(tmp_path):
    ruled = Decision("drop test_neg: issue 2 goes to its own run",
                     "the operator's answer", None)
    assert lost_after(tmp_path, decided=[ruled]) == []


def test_a_lost_test_in_a_non_ascii_file_is_named(tmp_path):
    found = lost_after(tmp_path, sign="test_sign_" + chr(0xE4) + ".py")
    assert [i for i, _, _ in found] == ["tests/test_sign_" + chr(0xE4)
                                        + ".py::test_neg"]


RENAMED_NEG = NEG_TEST.replace("def test_neg(", "def test_neg_keeps_sign(")


@pytest.mark.parametrize("where", ["test_sign.py", "test_calc.py"],
                         ids=["renamed in its own file",
                              "moved and renamed into another file"])
def test_a_test_renamed_or_moved_with_its_body_on_a_stopped_run_is_not_lost(
        tmp_path, where):
    start = a_place(tmp_path)
    run = Run(start)
    write(tmp_path, "test_sign.py", NEG_TEST)
    assert undone.written(run, "worker.md")
    write(tmp_path, "test_sign.py")
    write(tmp_path, where, RENAMED_NEG)
    assert undone.lost(run, runner.config("fix-with-test"),
                       stopped=True) == []


def test_a_test_whose_body_changed_where_it_went_is_still_read(tmp_path):
    start = a_place(tmp_path)
    run = Run(start)
    write(tmp_path, "test_sign.py", NEG_TEST)
    assert undone.written(run, "worker.md")
    write(tmp_path, "test_sign.py", RENAMED_NEG.replace("== -2", "is not None"))
    found = undone.lost(run, runner.config("fix-with-test"))
    assert [i for i, _, _ in found] == [NEG_ID]


def test_a_test_still_in_the_tree_is_not_lost(tmp_path):
    start = a_place(tmp_path)
    run = Run(start)
    write(tmp_path, "test_sign.py", NEG_TEST)
    undone.written(run, "worker.md")
    assert undone.lost(run, runner.config("fix-with-test")) == []


def test_a_step_that_writes_no_tests_keeps_none(tmp_path):
    start = a_place(tmp_path)
    run = Run(start)
    write(tmp_path, "test_sign.py", NEG_TEST)
    assert not undone.written(run, "patcher.md")
    assert not getattr(run, "written_red", None)


def test_with_no_start_snapshot_nothing_is_kept_and_nothing_lost():
    run = Run(None)
    assert not undone.written(run, "worker.md")
    assert undone.lost(run, runner.config("fix-with-test")) == []


@pytest.mark.parametrize("said, want", [
    ('LEFT UNDONE: "neg(2) returns 2" - it needs a run of its own',
     [("neg(2) returns 2", "patcher.md", "it needs a run of its own", True)]),
    ('- LEFT UNDONE: "neg(2) returns 2"',
     [("neg(2) returns 2", "patcher.md", "", True)]),
    ('LEFT UNDONE: "issue 7" - not in this request',
     [("issue 7", "patcher.md", "not in this request", False)]),
    ("LEFT UNDONE: the second issue", [("the second issue", "patcher.md",
                                        "", False)]),
    ("LEFT UNDONE: none", []),
    ("LEFT UNDONE:", []),
    ("nothing left", []),
    ('LEFT UNDONE: "<the report\'s words>" - <why>', []),
    ('- LEFT UNDONE: "<the words of the request>" - <why it waits>', []),
    ('LEFT UNDONE: "<caf' + chr(0xE9) + '> and neg(2)" - why',
     [("<caf" + chr(0xE9) + "> and neg(2)", "patcher.md", "why", False)]),
    ('LEFT UNDONE: "<the request\'s words>" - the --until flag is not added',
     [("<the request's words>", "patcher.md", "the --until flag is not added",
       False)]),
    ('LEFT UNDONE: "<the report\'s words>"', []),
], ids=["quoted, with why", "bulleted", "a quote not in the request",
        "no quote", "none", "empty", "no line", "the template echoed",
        "a template of placeholders only", "a placeholder beside words",
        "a placeholder quote with a why in words", "a placeholder quote alone"])
def test_a_left_undone_line_is_read(said, want):
    assert undone.typed({"patcher.md": said}, REQUEST) == want


def test_the_outcome_of_a_run_that_left_work_undone():
    assert stops.done(0, True) == "done in part"
    assert stops.done(2, True) == "done in part, 2 checks unproven"
    assert summary.outcome(None, (), ["x"]) == PART
    assert summary.outcome(None, ()) == stops.DONE
    assert PART in stops.OUTCOMES
    assert getattr(stops, "EXIT_PART", None) == EXIT_PART
    from agentweft.runner import front
    assert getattr(front, "LEFT", None) == LEFT


def test_the_bench_reads_done_in_part_off_a_head():
    from agentweft.bench import ladder

    word, rest = ladder.outcome_of(["# fix-with-test r-1: done in part - x"])
    assert (word, rest) == ("done in part", " - x")
    assert ladder.path_of(word) == ladder.DONE


def test_the_written_tests_carry_over_a_resume():
    class Kept(object):
        state = None

        def save(self):
            pass

    class Leg(object):
        pass

    held = {NEG_ID: {"file": "tests/test_sign.py", "step": "worker.md",
                     "bytes": "eA=="}}
    first, second = Leg(), Leg()
    first.kept = second.kept = Kept()
    first.written_red = held
    asking.keep_state(first)
    asking.carry_state(second)
    assert second.written_red == held


def test_written_tests_in_another_form_leave_the_state_unread():
    class Kept(object):
        state = {"written_red": {NEG_ID: {"file": 1}}}

    class Leg(object):
        pass

    leg = Leg()
    leg.kept = Kept()
    asking.carry_state(leg)
    assert "could not be read" in leg.state_unread
    assert not getattr(leg, "written_red", None)


@pytest.mark.parametrize("name", ["assumed_led", "found"])
def test_kept_pairs_holding_a_list_leave_the_state_unread(name):
    class Kept(object):
        state = {name: [[["a.py", "3"]]]}

    class Leg(object):
        pass

    leg = Leg()
    leg.kept = Kept()
    asking.carry_state(leg)
    assert "could not be read" in leg.state_unread
    assert not getattr(leg, name, None)


def run_shipped(tmp_path, monkeypatch, worker, again, patcher, fix_neg=False):
    project = tmp_path / "project"
    a_place(project)
    asked = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        asked.append(step)
        goes = asked.count(step)
        if step == "worker.md" and goes == 1:
            write(project, "test_calc.py", ADD_TEST)
            if "test_sign" in worker:
                write(project, "test_sign.py", NEG_TEST)
        if step == "worker.md" and goes == 2:
            write(project, "test_sign.py")
        if step == "patcher.md":
            (project / "calc.py").write_text(ADD_FIXED, encoding="utf-8")
            if fix_neg:
                (project / "sign.py").write_text(NEG_FIXED, encoding="utf-8")
        if step == RETRO:
            return fake_provider.NOTHING_TO_KEEP, False
        if step == "worker.md":
            return (worker if goes == 1 else again), False
        return {"patcher.md": patcher}.get(step, ""), False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.setattr(cli_provider.CliProvider, "version",
                        lambda self: cli_provider.FLOOR)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(FLOWS)])
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(state, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.setattr(sys, "argv", [
        "run.py", "fix-with-test", "--force", "--flows", str(FLOWS),
        "--workdir", "project", "--task", REQUEST])
    code = engine.main()
    folder = next(p for p in (tmp_path / "runs").iterdir()
                  if (p / "steps.jsonl").exists())
    head = (folder / "handoff.md").read_text(encoding="utf-8").split(NL)
    journal = (tmp_path / "runs" / "journal.md").read_text(encoding="utf-8")
    return asked, code, head, journal


# the first go names its two test files in prose the gate refuses; the
# second keeps the first test and puts the other file back, as the record of
# a five-issue request did after the same refusal
PROSE = "FAILS: assert -1 == 3" + NL + ("TEST: tests/test_calc.py and"
                                        " tests/test_sign.py") + NL
ONE = "FAILS: assert -1 == 3" + NL + "TEST: " + ADD_ID + NL
PATCHED = "TEST: " + ADD_ID + NL + "fixed add"


def test_a_red_test_dropped_after_a_refusal_is_observed_and_the_run_ends_done(
        tmp_path, monkeypatch):
    asked, code, head, journal = run_shipped(tmp_path, monkeypatch, PROSE,
                                             ONE, PATCHED)
    assert asked == ["worker.md", "worker.md", "patcher.md", ACCEPT, RETRO]
    assert code == stops.EXIT_OK
    assert head[0].partition(": ")[2].partition(" - ")[0] == "done", head[0]
    assert LEFT not in head
    seen = head.index(front.LOST_SEEN)
    assert head.index("## not done") < seen
    assert head[seen + 1].startswith("- " + NEG_ID + " - a test worker.md"
                                     " wrote is gone from the tree and is"
                                     " red")
    assert "  ok  " in journal


# a first go pytest cannot collect is sent back by the red-test gate; the
# second puts its test under another name or in the file its siblings are in;
# the run delivers all it was asked, and the lost first test, laid back, still
# cannot be collected: observed, never the outcome
BAD_ID = "tests/test_bug.py::test_add_bug"
BAD_FILE = ("from calc import add_numbers" + NL + NL + NL
            + "def test_add_bug():" + NL + "    assert add_numbers(1, 2) == 3"
            + NL)


def first_uncollected(project):
    (project / "tests" / "test_bug.py").write_text(BAD_FILE, encoding="utf-8")
    return "FAILS: assert -1 == 3" + NL + "TEST: " + BAD_ID + NL


def moved_beside_its_siblings(project):
    (project / "tests" / "test_bug.py").unlink()
    write(project, "test_calc.py", ADD_TEST)
    return ONE, ADD_ID


def renamed_in_its_file(project):
    (project / "tests" / "test_bug.py").write_text(
        "from calc import add" + NL + NL + NL + "def test_add_returns_sum():"
        + NL + "    assert add(1, 2) == 3" + NL, encoding="utf-8")
    named = "tests/test_bug.py::test_add_returns_sum"
    return "FAILS: assert -1 == 3" + NL + "TEST: " + named + NL, named


@pytest.mark.parametrize("second", [moved_beside_its_siblings,
                                    renamed_in_its_file],
                         ids=["moved beside its siblings",
                              "renamed in its own file"])
def test_a_first_go_replaced_under_another_name_leaves_a_delivering_run_done(
        tmp_path, monkeypatch, second):
    project = tmp_path / "project"
    a_place(project)
    asked, named = [], []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        asked.append(step)
        goes = asked.count(step)
        if step == "worker.md" and goes == 1:
            return first_uncollected(project), False
        if step == "worker.md":
            said, test = second(project)
            named.append(test)
            return said, False
        if step == "patcher.md":
            (project / "calc.py").write_text(ADD_FIXED, encoding="utf-8")
            return "TEST: " + named[-1] + NL + "fixed add", False
        if step == RETRO:
            return fake_provider.NOTHING_TO_KEEP, False
        return "", False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.setattr(cli_provider.CliProvider, "version",
                        lambda self: cli_provider.FLOOR)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(FLOWS)])
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(state, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.setattr(sys, "argv", [
        "run.py", "fix-with-test", "--force", "--flows", str(FLOWS),
        "--workdir", "project", "--task", "add(1, 2) returns -1"])
    code = engine.main()
    folder = next(p for p in (tmp_path / "runs").iterdir()
                  if (p / "steps.jsonl").exists())
    head = (folder / "handoff.md").read_text(encoding="utf-8").split(NL)
    assert asked == ["worker.md", "worker.md", "patcher.md", ACCEPT, RETRO]
    assert code == stops.EXIT_OK, head[:12]
    assert head[0].partition(": ")[2].partition(" - ")[0] == "done", head[0]
    assert LEFT not in head
    seen = head.index(front.LOST_SEEN)
    assert head[seen + 1].startswith("- " + BAD_ID + " - a test worker.md"
                                     " wrote is gone from the tree and is"
                                     " error")


def test_a_dropped_test_whose_behaviour_was_delivered_ends_the_run_done(
        tmp_path, monkeypatch):
    asked, code, head, journal = run_shipped(tmp_path, monkeypatch, PROSE,
                                             ONE, PATCHED, fix_neg=True)
    assert code == stops.EXIT_OK
    assert head[0].partition(": ")[2].partition(" - ")[0] == "done", head[0]
    assert any(line.startswith("changed: ") for line in head[:6]), head[:6]
    assert LEFT not in head


def test_a_step_that_says_it_left_requested_work_ends_the_run_done_in_part(
        tmp_path, monkeypatch):
    said = PATCHED + NL + 'LEFT UNDONE: "neg(2) returns 2" - its own run'
    asked, code, head, journal = run_shipped(tmp_path, monkeypatch, ONE, ONE,
                                             said)
    assert code == EXIT_PART
    assert ": done in part" in head[0]
    assert head[head.index(LEFT) + 1] == (
        '- "neg(2) returns 2" - patcher.md left it undone: its own run')


TO_PATCHER = ONE + ('LEFT UNDONE: "add(1, 2) returns -1" - you told me "do not'
                    ' fix it"')


def test_a_part_a_later_step_did_with_the_gates_green_leaves_the_run_done(
        tmp_path, monkeypatch):
    asked, code, head, journal = run_shipped(tmp_path, monkeypatch,
                                             TO_PATCHER, ONE, PATCHED)
    assert asked == ["worker.md", "patcher.md", ACCEPT, RETRO]
    assert code == stops.EXIT_OK, head[:12]
    assert head[0].partition(": ")[2].partition(" - ")[0] == "done", head[0]
    assert LEFT not in head
    seen = head.index(front.TAKEN_ON)
    assert head[seen + 1].startswith(
        '- "add(1, 2) returns -1" - worker.md left it undone'), head[seen + 1]
    assert "patcher.md changed the product code after it" in head[seen + 1]


def left_line(what, why):
    return 'LEFT UNDONE: "' + what + '"' + (" - " + why if why else "")


def told(what):
    return ('- "' + what + '" - worker.md left it undone; patcher.md changed'
            " the product code after it")


def under(head, label):
    """the items of `head` printed under the group `label`."""
    out = []
    for line in head[head.index(label) + 1:] if label in head else ():
        if not line.startswith("- "):
            break
        out.append(line)
    return out


def ends_with(head):
    """the lines the end view shows of a completed run's `head`."""
    from agentweft.clients.claude_code import render

    return [l for block in render.view(NL.join(head), "completed")
            for l in block]


# what a line on a part may never say, or have a reader take from it
CLAIMS = ["was done", "not done", "nothing shows", "no test", "names it",
          "red, then green", "says it did", "green:", "the record", "gate",
          "for a later step"]
# a part the patcher did, one it says it left alone, ones nobody did that
# name what the test names, one with no code in it
LEFT_PARTS = [
    ("add(1, 2) returns -1", "a later step makes the fix"),
    ("neg(2) returns 2", "the patcher makes both"),
    ("calc.py has no subtract function", "no later step will do it"),
    ("add should also reject strings", "not a job for the patcher"),
    ("rename add to plus", "left for the patcher, my test is on add"),
    ("the second item", "neither i nor the patcher can do this"),
    ("document add", ""),
    ("the command line prints add twice", "patcher.md already did it")]


def test_every_part_left_before_a_product_change_is_shown_and_no_more_said(
        tmp_path, monkeypatch):
    said = ONE + NL.join(left_line(*p) for p in LEFT_PARTS) + NL + left_line(
        "<the request's words>", "the --until flag")
    patched = PATCHED + NL + "DID: neg(2) still returns 2, left alone"
    asked, code, head, journal = run_shipped(tmp_path, monkeypatch, said, ONE,
                                             patched)
    assert asked == ["worker.md", "patcher.md", ACCEPT, RETRO]
    assert code == stops.EXIT_OK, head[:12]
    assert head[0].partition(": ")[2].partition(" - ")[0] == "done", head[0]
    lines = [told(what) for what, _ in LEFT_PARTS] + [told("the --until flag")]
    assert head.index(front.TAKEN_ON) > head.index("## not done")
    assert under(head, front.TAKEN_ON) == lines
    *shown, last = ends_with(head)
    assert shown[shown.index("to know:"):] == ["to know:"] + lines[:3] + [
        "- and 6 more of the parts a step left, in the handoff"]
    assert last.startswith("take it home: agentweft patch ")
    assert not [c for c in CLAIMS for l in lines + [front.TAKEN_ON]
                if c in l]


def test_more_parts_than_the_head_holds_are_all_in_the_handoff_s_own_list(
        tmp_path, monkeypatch):
    parts = ["part %02d of the request, %s" % (i, "in words " * 9)
             for i in range(40)]
    asked, code, head, journal = run_shipped(
        tmp_path, monkeypatch, ONE + NL.join(left_line(p, "") for p in parts),
        ONE, PATCHED)
    assert code == stops.EXIT_OK, head[:12]
    lines = [told(p) for p in parts]
    seen = under(head, front.TAKEN_ON)
    assert 3 <= len(seen) - 1 < 40 and seen[:-1] == lines[:len(seen) - 1]
    assert seen[-1] == "- (+%d %s)" % (41 - len(seen), front.MORE)
    assert under(head, "## parts a step left") == lines
    assert head.index("## parts a step left") > head.index("## full record")
    shown = ends_with(head)[:-1]
    assert shown[shown.index("to know:"):] == ["to know:"] + lines[:3] + [
        "- and 37 more of the parts a step left, in the handoff"]


@pytest.mark.parametrize("what, why", LEFT_PARTS)
def test_the_line_on_a_part_is_the_same_whatever_its_why_says(what, why):
    run = left_run(Changed(["calc.py"]))
    run.produced = {"worker.md": left_line(what, why)}
    assert undone.taken_on(run, [a_pass("worker.md", "tests", True),
                                 a_pass("patcher.md", "product", True)]) == [
        told(what)[2:]]


@pytest.mark.parametrize("parks", [1, 2])
def test_a_part_left_before_a_park_is_shown_once_the_run_is_carried_on(
        tmp_path, monkeypatch, parks):
    import test_redorder_resume as legs

    monkeypatch.setattr(legs, "WORKER_SAID", legs.WORKER_SAID + left_line(
        "total(None) raises", "the patcher makes the fix") + NL)
    place, last = legs.first_leg(tmp_path, monkeypatch, legs.PINNED)
    for n in range(parks):
        said = legs.DONE if n == parks - 1 else legs.ASKS.replace(
            "returns.", "returns for ().")
        code, called = legs.running(
            tmp_path, monkeypatch, place, {"patcher.md": ({}, said)},
            "--resume", last.name, "--answer", "0, the same as sum([])")
        last = legs.folders()[-1]
        assert "worker.md" not in called
    head = (last / "handoff.md").read_text(encoding="utf-8").split(NL)
    assert code == stops.EXIT_OK, head[:12]
    assert head[0].partition(": ")[2].partition(" - ")[0] == "done", head[0]
    assert under(head, front.TAKEN_ON) == [told("total(None) raises")]
    assert told("total(None) raises") in ends_with(head)


def before_a_park(where, writes, change):
    """a run carried on after `worker.md`, which writes `writes`, left a
    part, the place changed by `change` since. -> (the run, its passes)."""
    run = Run(a_repo_of(where))
    (where / "app" / "calc.py").write_text(ADD_FIXED, encoding="utf-8")
    run.looked = run.start.hashes()
    undone.followed(run, "worker.md", SAID_LEFT["worker.md"])
    run.said_before = dict(SAID_LEFT)
    for rel, text in change.items():
        (where / rel).write_text(text, encoding="utf-8")
    return run, [a_pass("worker.md", writes, True)]


@pytest.mark.parametrize("writes", ["tests", "product", ""])
@pytest.mark.parametrize("change", [{}, {"app/README.md": "more"}],
                         ids=["nothing", "a doc"])
def test_a_part_left_before_a_park_with_no_code_changed_after_it_is_undone(
        tmp_path, writes, change):
    run, passes = before_a_park(tmp_path, writes, change)
    assert undone.items(run, None, passes) == [
        '"neg(2) returns 2" - worker.md left it undone: not mine']
    assert undone.taken_on(run, passes) == []


@pytest.mark.parametrize("held", [{}, None])
def test_a_part_left_before_a_park_with_no_record_of_the_code_is_undone(held):
    run = left_run(Changed(["calc.py"]))
    run.produced = {}
    run.said_before = dict(SAID_LEFT)
    run.left_at = held
    assert len(undone.items(run, None, [a_pass("worker.md", "tests",
                                               True)])) == 1


@pytest.mark.parametrize("writes", ["tests", "product"])
@pytest.mark.parametrize("change", ["app/sign.py", "app/kit/words.txt"])
def test_a_part_the_code_changed_after_while_the_run_waited_is_undone(
        tmp_path, writes, change):
    run, passes = before_a_park(tmp_path, writes, {change: NEG_FIXED})
    assert undone.taken_on(run, passes) == []
    assert undone.items(run, None, passes) == [
        '"neg(2) returns 2" - worker.md left it undone: not mine; '
        + undone.CODE_AFTER]


def test_a_part_a_product_step_left_ends_the_same_with_a_park_or_none(
        tmp_path):
    run, passes = before_a_park(tmp_path, "product", {"app/sign.py": NEG_FIXED})
    passes.append(a_pass("polisher.md", "product", True))
    run.left_at["worker.md"]["by"] = "polisher.md"
    after_a_wait = undone.items(run, None, passes)
    run.produced, run.said_before = dict(SAID_LEFT), {}
    assert after_a_wait
    assert after_a_wait == undone.items(run, None, passes)


def test_a_step_s_answer_after_a_park_takes_the_place_of_the_one_before():
    run = left_run(Changed(["calc.py"]))
    run.said_before = {"worker.md": left_line("add(1, 2) returns -1", "")}
    assert undone.items(run, None, [a_pass("worker.md", "tests", True)]) == [
        '"neg(2) returns 2" - worker.md left it undone: not mine']
    assert undone.taken_on(run, [a_pass("worker.md", "tests", True)]) == []


@pytest.mark.parametrize("part, waits, ok", [
    (False, 0, True), (False, 1, True), (True, 1, True), (True, 0, False)],
    ids=["no part", "no part, carried on", "a part left in the leg before",
         "a part of the leg itself"])
def test_a_part_of_a_leg_before_is_not_in_the_gate_s_ok(tmp_path, monkeypatch,
                                                        part, waits, ok):
    """the worker writes a second red test and takes it away, so the end runs
    it, green on the code the patcher leaves."""
    import json
    import shutil

    import test_redorder_resume as legs

    both = legs.WORKER_TEST + (NL + NL + "def test_lost():" + NL
                               + "    assert total([]) == 0" + NL)
    said = legs.WORKER_SAID + (left_line("total(None) raises", "not mine")
                               + NL if part else "")
    place = legs.a_repo(tmp_path / "proj")
    shutil.copytree(legs.flow_path("fix-with-test"),
                    tmp_path / "flows" / "fix-with-test")
    code, _ = legs.running(tmp_path, monkeypatch, place, {
        "worker.md": [({"test_calc.py": both}, "no test named"),
                      ({"test_calc.py": legs.WORKER_TEST}, said)],
        "patcher.md": ({"calc.py": legs.FIXED},
                       legs.ASKS if waits else legs.DONE),
        ACCEPT: ({}, "")}, "--task", legs.TASK)
    if waits:
        code, _ = legs.running(tmp_path, monkeypatch, place, {
            "patcher.md": ({}, legs.DONE), ACCEPT: ({}, "")}, "--resume",
            legs.folders()[-1].name, "--answer", "0, the same as sum([])")
    last = legs.folders()[-1]
    gates = [json.loads(l) for l in (last / "gates.jsonl").read_text(
        encoding="utf-8").splitlines()]
    assert code == stops.EXIT_OK
    assert [g["ok"] for g in gates if g["gate"] == "left-undone"] == [ok]
    head = (last / "handoff.md").read_text(encoding="utf-8").split(NL)
    assert under(head, front.TAKEN_ON) == (
        [told("total(None) raises")] if part else [])


def a_pass(step, writes, changed):
    return {"step": step, "writes": writes, "facts": {"changed": changed}}


SAID_LEFT = {"worker.md": 'LEFT UNDONE: "neg(2) returns 2" - not mine'}


class Changed(object):
    hashed = True

    def __init__(self, files):
        self.files = files

    def product_changed(self):
        return self.files


def left_run(start=None):
    run = Run(start)
    run.produced = dict(SAID_LEFT)
    run.left_at = {"worker.md": {"code": "", "by": "patcher.md"}}
    return run


def a_repo_of(where):
    """a repo whose place is a folder of it, with docs beside its code."""
    place = where / "app"
    for rel, text in (("app/calc.py", ADD_BROKEN), ("app/README.md", "calc"),
                      ("app/docs/use.md", "use"), ("other/lib.py", "x = 1"),
                      ("app/kit/__init__.py", ""), ("app/kit/words.txt", "a"),
                      ("app/tests/test_calc.py", START_TEST)):
        (where / rel).parent.mkdir(parents=True, exist_ok=True)
        (where / rel).write_text(text, encoding="utf-8")
    git(where, "init", "-q")
    git(where, "add", "-A")
    git(where, "commit", "-q", "-m", "start")
    return snapshot.take(place)


def after(tmp_path, *goes):
    """the line on the part the worker left, once each (step, the files it
    writes, from the repo's top) of `goes` ran; a step None is the
    operator's hand."""
    run = Run(a_repo_of(tmp_path))
    passes = []
    for step, files in goes:
        run.looked = run.start.hashes()
        for rel in files:
            (tmp_path / rel).write_text("y = 2", encoding="utf-8")
        if step is None:
            continue
        said = SAID_LEFT["worker.md"] if step == "worker.md" else "done"
        run.produced[step] = said
        getattr(undone, "followed", lambda *a: None)(run, step, said)
        passes.append(a_pass(step, run.writes_for(step), True))
    assert undone.items(run, None, passes) == []
    [line] = undone.taken_on(run, passes)
    head = '"neg(2) returns 2" - worker.md left it undone; '
    assert line.startswith(head) and line.label == front.TAKEN_ON
    return line[len(head):]


CODE, A_TEST = ["app/calc.py"], ["app/tests/test_calc.py"]
LEFT_IT = ("worker.md", A_TEST)
NAMED = "patcher.md changed the product code after it"
NO_NAME = "the product code changed after it"
NONE_CHANGED = "no product code changed after it"


@pytest.mark.parametrize("goes, said", [
    ([LEFT_IT, ("patcher.md", CODE)], NAMED),
    ([LEFT_IT, ("tidy.md", A_TEST), ("patcher.md", CODE)], NAMED),
    ([LEFT_IT, ("tidy.md", ["app/README.md"]), ("patcher.md", CODE)], NAMED),
    ([LEFT_IT, ("patcher.md", CODE), ("tidy.md", ["app/new.py"])], NAMED),
    ([LEFT_IT, (None, CODE), ("patcher.md", A_TEST)], NO_NAME),
    ([LEFT_IT, (None, CODE), ("patcher.md", ["app/new.py"])], NAMED),
    ([("patcher.md", CODE), LEFT_IT, ("patcher.md", A_TEST)], NONE_CHANGED),
    ([LEFT_IT, ("patcher.md", CODE), LEFT_IT, ("tidy.md", A_TEST)],
     NONE_CHANGED),
    ([(None, CODE), LEFT_IT, ("patcher.md", A_TEST)], NONE_CHANGED),
    ([(None, CODE), LEFT_IT, ("patcher.md", ["app/README.md",
                                             "app/docs/use.md"])],
     NONE_CHANGED),
    ([(None, CODE), LEFT_IT, ("patcher.md", ["other/lib.py"])], NONE_CHANGED),
    ([(None, CODE), LEFT_IT, ("patcher.md", ["app/kit/words.txt"])], NAMED),
], ids=["the step that changed the code", "a first product step that changed a"
        " test", "a first one that changed a doc", "the first of two that"
        " changed code", "the operator while it waited", "the operator,"
        " then the step", "code changed before the part was left",
        "left again after the code changed", "a test", "docs",
        "a file outside the place", "a text that ships in a package"])
def test_the_line_names_a_step_only_when_it_changed_the_code_after_the_part(
        tmp_path, goes, said):
    assert after(tmp_path, *goes) == said


def test_a_run_with_no_part_left_keeps_nothing_of_the_code(tmp_path):
    run = Run(a_repo_of(tmp_path))
    run.looked = run.start.hashes()
    (tmp_path / "app" / "calc.py").write_text(ADD_FIXED, encoding="utf-8")
    assert not undone.followed(run, "patcher.md", "LEFT UNDONE: none")
    assert not getattr(run, "left_at", None)


@pytest.mark.parametrize("held, start", [
    ({}, Changed(["calc.py"])),
    ({"worker.md": {"code": "a", "by": ""}}, None),
    ({"worker.md": {"code": "a", "by": ""}},
     snapshot.Snapshot(".", why="start state not kept"))],
    ids=["nothing kept", "no start", "a start not kept"])
def test_a_part_with_no_record_of_the_code_says_it_is_not_known(held, start):
    run = left_run(start)
    run.left_at = held
    [line] = undone.taken_on(run, [a_pass("worker.md", "tests", True),
                                   a_pass("patcher.md", "product", True)])
    assert line == ('"neg(2) returns 2" - worker.md left it undone; whether'
                    " the product code changed after it is not known")


@pytest.mark.parametrize("held, kept", [
    ({"worker.md": {"code": "a", "by": ""}},
     {"worker.md": {"code": "a", "by": ""}}),
    ({"worker.md": {"code": 1, "by": ""}}, None), (["worker.md"], None),
    ({"worker.md": "a"}, None)])
def test_what_is_kept_of_the_code_is_carried_over_a_resume_or_not_known(
        held, kept):
    class Kept(object):
        state = {"left_at": held}

        def save(self):
            pass

    leg = left_run()
    del leg.left_at
    leg.kept = Kept()
    asking.carry_state(leg)
    assert getattr(leg, "left_at", None) == kept
    assert not getattr(leg, "state_unread", None)
    asking.keep_state(leg)
    assert leg.kept.state.get("left_at") == kept


def test_code_changed_by_hand_while_the_run_waited_is_put_on_no_step(
        tmp_path, monkeypatch):
    import shutil

    import test_redorder_resume as legs

    place = legs.a_repo(tmp_path / "proj")
    shutil.copytree(legs.flow_path("fix-with-test"),
                    tmp_path / "flows" / "fix-with-test")
    legs.running(tmp_path, monkeypatch, place, {
        "worker.md": ({"test_calc.py": legs.WORKER_TEST}, legs.WORKER_SAID
                      + left_line("total(None) raises", "not mine") + NL),
        "patcher.md": ({}, legs.ASKS)}, "--task", legs.TASK)
    (place / "calc.py").write_text(legs.FIXED, encoding="utf-8")
    code, called = legs.running(tmp_path, monkeypatch, place, {
        "patcher.md": ({"test_calc.py": legs.PINNED}, legs.DONE),
        ACCEPT: ({}, "")}, "--resume", legs.folders()[-1].name, "--answer",
        "0, the same as sum([])")
    head = (legs.folders()[-1] / "handoff.md").read_text(
        encoding="utf-8").split(NL)
    line = ('- "total(None) raises" - worker.md left it undone; the product'
            " code changed after it; calc.py changed while the run waited")
    assert code == stops.EXIT_OK, head[:12]
    assert under(head, front.TAKEN_ON) == [line]
    assert line in ends_with(head)


@pytest.mark.parametrize("passes, start, part", [
    ([a_pass("worker.md", "tests", True), a_pass("patcher.md", "product",
                                                 True)],
     Changed(["calc.py"]), False),
    ([a_pass("worker.md", "tests", True), a_pass("patcher.md", "product",
                                                 False)],
     Changed(["calc.py"]), True),
    ([a_pass("patcher.md", "product", True), a_pass("worker.md", "tests",
                                                    True)],
     Changed(["calc.py"]), True),
    ([a_pass("worker.md", "tests", True), a_pass("patcher.md", "product",
                                                 True)],
     Changed([]), True),
    ([a_pass("worker.md", "product", True), a_pass("patcher.md", "product",
                                                   True)],
     Changed(["calc.py"]), True),
    ([a_pass("worker.md", "", True), a_pass("patcher.md", "product", True)],
     Changed(["calc.py"]), True),
    (None, Changed(["calc.py"]), True),
], ids=["a later product step changed the code", "the later step changed"
        " nothing", "the product step ran before it", "no product file"
        " changed", "the step writes product itself", "the step names no"
        " kind", "no passes read"])
def test_a_part_left_to_a_later_step_is_read_by_its_effect(passes, start,
                                                           part):
    run = left_run(start)
    fm = runner.config("fix-with-test")
    marked = undone.items(run, fm, passes)
    seen = undone.taken_on(run, passes)
    assert bool(marked) == part
    assert bool(seen) != part
    assert all(getattr(s, "label", None) == front.TAKEN_ON for s in seen)


def test_a_run_that_left_nothing_undone_ends_done(tmp_path, monkeypatch):
    asked, code, head, journal = run_shipped(tmp_path, monkeypatch, ONE, ONE,
                                             PATCHED)
    assert asked == ["worker.md", "patcher.md", ACCEPT, RETRO]
    assert code == stops.EXIT_OK
    assert LEFT not in head
    assert "  ok  " in journal


def test_the_fix_flow_says_it_fixes_what_the_request_names():
    said = (FLOWS / "fix-with-test" / "instructions.md").read_text(
        encoding="utf-8")
    assert "one bug" not in said
    assert "what the request names" in said
    for role in ("worker.md", "patcher.md"):
        assert "LEFT UNDONE:" in (FLOWS / "fix-with-test" / role).read_text(
            encoding="utf-8")


def test_the_retro_files_requested_work_left_undone_as_critical():
    said = (Path(__file__).resolve().parents[1] / "agentweft" / "skills"
            / "retro" / "SKILL.md").read_text(encoding="utf-8")
    assert "left undone" in said and "`critical`" in said
