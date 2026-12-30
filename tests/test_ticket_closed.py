"""a ticket is closed only by a run whose request names it and that changed the
product where the ticket is; any other named one stays live, and the head says
so with the files the run did change, since a fix may rightly sit elsewhere.
"""
import subprocess
import sys
import types

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import snapshot
from agentweft.orchestrate import facts
from agentweft.runner import front, stops, tickets

import test_already_broken as ab
import test_beside_request as br
import test_lead as tl
import test_tickets as tt

NL = chr(10)
TEST = ("def test_add():" + NL + "    from calc import add" + NL + NL
        + "    assert add(2, 1) == 3" + NL)
MENDED = ab.BROKEN.replace("a - b", "a + b")
HELPER = "def less(a, b):" + NL + "    return a - b" + NL
CALLS = ("from helper import less" + NL + NL + NL + "def add(a, b):" + NL
         + "    return less(a, b)" + NL)


def seeded(tmp_path, code=ab.BROKEN, at="calc.py:2"):
    """-> the facts files of a place with one ticket on `at`."""
    seed = tmp_path / "seed"
    (seed / "tests").mkdir(parents=True)
    (seed / "calc.py").write_text(code, encoding="utf-8")
    (seed / "TASK.md").write_text(tl.SPEC, encoding="utf-8")
    tt.write(tt.store_of(seed), seed, tt.defect("add takes away", at))
    (tmp_path / "project" / "facts").mkdir(parents=True)
    return [(p.relative_to(seed).as_posix(), p.read_text(encoding="utf-8"))
            for p in (seed / "facts").rglob("*.md")]


def fix(tmp_path, monkeypatch, task, writes=("calc.py", MENDED),
        code=ab.BROKEN, start=()):
    held = seeded(tmp_path, code)
    monkeypatch.setattr(tl, "BEFORE", code)
    return tl.run_it(
        tmp_path, monkeypatch, "fix-with-test",
        {"worker.md": [br.page(tl.TESTER.replace("test_mul", "test_add"))],
         "patcher.md": [br.page(tl.WORKER)]},
        {"worker.md": [("tests/test_add.py", TEST)], "patcher.md": [writes]},
        task=task, start=held + list(start))


def ticket_of(place):
    [t] = [f for f in facts.read(place) if f.id == "F-0001"]
    return t


def under(folder, label):
    head = br.head_of(folder)
    return head.split(label + NL)[1].split(NL)[0] if label in head else ""


@pytest.mark.parametrize("task", ["F-0001", "do F-0001", "fix F-0001 please"])
def test_a_fix_run_that_names_it_and_changes_its_line_closes_it(
        tmp_path, monkeypatch, task):
    _, prompts, code, folder, place = fix(tmp_path, monkeypatch, task)
    assert code == stops.EXIT_OK and "add takes away" in prompts[0]
    t = ticket_of(place)
    assert t.status == facts.RETIRED
    assert t.get("retired").endswith(": calc.py:2 was changed")
    assert under(folder, front.CLOSED) == "- F-0001: calc.py:2 was changed"
    head = br.head_of(folder)
    assert front.STAY not in head and "gives a reason" not in head


def test_a_guard_put_before_its_line_closes_it_in_a_run_with_a_red_proof(
        tmp_path, monkeypatch):
    guard = ab.BROKEN.replace("    return", "    b = -b" + NL + "    return")
    _, _, code, folder, place = fix(tmp_path, monkeypatch, "F-0001",
                                    ("calc.py", guard))
    assert code == stops.EXIT_OK
    assert ticket_of(place).status == facts.RETIRED
    assert under(folder, front.CLOSED) == (
        "- F-0001: `add`, which holds calc.py:2, was changed, and a test red"
        " before is green")


def test_a_fix_that_sits_in_another_file_leaves_it_live_and_says_where(
        tmp_path, monkeypatch):
    held = seeded(tmp_path, CALLS, "calc.py:5")
    monkeypatch.setattr(tl, "BEFORE", CALLS)
    _, _, code, folder, place = tl.run_it(
        tmp_path, monkeypatch, "fix-with-test",
        {"worker.md": [br.page(tl.TESTER.replace("test_mul", "test_add"))],
         "patcher.md": [br.page(tl.WORKER)]},
        {"worker.md": [("tests/test_add.py", TEST)],
         "patcher.md": [("helper.py", HELPER.replace("a - b", "a + b"))]},
        task="F-0001", start=held + [("helper.py", HELPER)])
    assert code == stops.EXIT_OK
    assert ticket_of(place).status == facts.LIVE
    assert under(folder, front.STAY) == (
        "- F-0001: this run changed helper.py and not calc.py:5, where it is;"
        " it is in facts/calc.py.md")
    assert front.CLOSED not in br.head_of(folder)


def test_a_run_that_only_reads_leaves_the_ticket_it_was_started_on(
        tmp_path, monkeypatch):
    held = seeded(tmp_path)
    monkeypatch.setattr(tl, "BEFORE", ab.BROKEN)
    _, _, code, folder, place = tl.run_it(
        tmp_path, monkeypatch, "code-review", {
            "worker.md": ["- calc.py:2 takes away" + NL],
            "reviewer.md": [tl.OK]}, {}, task="F-0001", start=held)
    assert code == stops.EXIT_OK
    assert ticket_of(place).status == facts.LIVE
    assert under(folder, front.STAY).startswith(
        "- F-0001: this run changed no product file")


@pytest.mark.parametrize("task, fold, built, status, said", [
    ("calc gets mul(a, b)", "", ab.BROKEN + ab.MUL, facts.LIVE, ""),
    ("calc gets mul(a, b)", "", ab.FIXED, facts.LIVE, ""),
    ("calc gets mul(a, b), and do F-0001", "fold: F-0001", ab.FIXED,
     facts.RETIRED, ""),
    ("calc gets mul(a, b), and do F-0001", "", ab.FIXED, facts.RETIRED, ""),
    ("calc gets mul(a, b), and do F-0001", "fold: none - later", ab.FIXED,
     facts.LIVE, "the plan did not take it in"),
    ("calc gets mul(a, b), and do F-0001", "fold: F-0001",
     ab.BROKEN + ab.MUL, facts.LIVE,
     "this run changed calc.py and not calc.py:2, where it is")],
    ids=["not named, reported", "not named, its line changed",
         "named, folded and done", "named and done, no fold line",
         "named, the plan left it out", "named and folded, not done"])
def test_a_feature_run_closes_only_what_was_asked_and_done(
        tmp_path, monkeypatch, task, fold, built, status, said):
    held = seeded(tmp_path)
    monkeypatch.setattr(tl, "BEFORE", ab.BROKEN)
    did = "calc.py: mul added; F-0001 bears on calc.py, for the operator"
    _, _, code, folder, place = tl.run_it(
        tmp_path, monkeypatch, "build-feature", {
            "planner.md": [tl.PLAN + fold + NL], "tester.md": [tl.TESTER],
            "worker.md": [br.page(tl.WORKER, did=did)],
            "reviewer.md": [tl.OK], "reviewer-runs.md": [tl.OK]}, {
            "tester.md": [("tests/test_mul.py", tl.TEST)],
            "worker.md": [("calc.py", built)]}, task=task, start=held)
    assert code == stops.EXIT_OK
    assert ticket_of(place).status == status
    assert said in under(folder, front.STAY)
    assert bool(under(folder, front.STAY)) is bool(said)


def test_a_named_ticket_whose_defect_the_head_says_is_open_stays_live(
        tmp_path, monkeypatch):
    """a comment on its line is a change of it; the reviewer still names the
    defect there."""
    held = seeded(tmp_path)
    monkeypatch.setattr(tl, "BEFORE", ab.BROKEN)
    touched = ab.BROKEN.replace("a - b", "a - b  # end") + ab.MUL
    _, _, _, folder, place = tl.run_it(
        tmp_path, monkeypatch, "build-feature", {
            "planner.md": [tl.PLAN + "fold: F-0001" + NL, "fine" + NL],
            "tester.md": [tl.TESTER], "worker.md": [tl.WORKER],
            "reviewer.md": [br.page(tl.OK, "add takes away, against"
                                    " TASK.md:3, at calc.py:2", mark="yes")],
            "reviewer-runs.md": [tl.OK]}, {
            "tester.md": [("tests/test_mul.py", tl.TEST)],
            "worker.md": [("calc.py", touched)]},
        task="calc gets mul(a, b), and do F-0001", start=held)
    assert "add takes away" in under(folder, front.OWN_LEFT)
    assert ticket_of(place).status == facts.LIVE
    assert "a finding at calc.py:2 is not shown put right" in under(
        folder, front.STAY)


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t"] + list(args), check=True,
                   capture_output=True)


def run_of(root, git_=True, proof=None, task="F-0001: x"):
    if git_:
        git(root, "init", "-q")
        git(root, "add", ".")
        git(root, "commit", "-q", "-m", "start")
    return types.SimpleNamespace(
        workdir=str(root), start=snapshot.take(root), task_text=task,
        facts=tt.store_of(root), order=types.SimpleNamespace(proof=proof))


TWO = "def add(a, b):" + NL + "    c = 1" + NL + "    return a - b" + NL


@pytest.mark.parametrize("now, proof, whole, how", [
    ("# top" + NL + TWO, None, False, "not calc.py:3"),
    (TWO.replace("a - b", "a + b"), None, True, "calc.py:3 was changed"),
    (TWO.replace("c = 1", "c = 2"), None, False, "not calc.py:3"),
    (TWO.replace("c = 1", "c = 2"), {"x": 1}, True, "`add`, which holds"),
    (TWO + ab.MUL, {"x": 1}, False, "not calc.py:3"),
    (None, None, True, "calc.py is gone")],
    ids=["the line only moved", "the line changed", "its function, no proof",
         "its function, a red proof", "another function", "the file gone"])
def test_whether_a_run_changed_the_product_where_a_ticket_is(
        tmp_path, now, proof, whole, how):
    (tmp_path / "calc.py").write_text(TWO, encoding="utf-8")
    tt.write(tt.store_of(tmp_path), tmp_path, tt.defect(at="calc.py:3"))
    run = run_of(tmp_path, proof=proof)
    if now is None:
        (tmp_path / "calc.py").unlink()
    else:
        (tmp_path / "calc.py").write_text(now, encoding="utf-8")
    got = tickets.changed_at(run, ticket_of(tmp_path))
    assert got[0] is whole and how in got[1]


def test_a_ticket_on_two_lines_is_closed_only_when_both_changed(tmp_path):
    (tmp_path / "calc.py").write_text(TWO, encoding="utf-8")
    two = dict(tt.defect(at="calc.py:2"), placed=[
        ("calc.py:2", "calc.py:2"), ("calc.py:3", "calc.py:3")])
    tt.write(tt.store_of(tmp_path), tmp_path, two)
    run = run_of(tmp_path)
    (tmp_path / "calc.py").write_text(TWO.replace("c = 1", "c = 2"),
                                      encoding="utf-8")
    assert tickets.changed_at(run, ticket_of(tmp_path))[0] is False


def test_what_cannot_be_told_leaves_it_live(tmp_path):
    """outside git the runner keeps no copy of a file it changed; a ticket
    with no line, and one whose line read otherwise when the run started, say
    nothing of where the fix goes."""
    (tmp_path / "calc.py").write_text(TWO, encoding="utf-8")
    store = tt.store_of(tmp_path)
    tt.write(store, tmp_path, tt.defect(at="calc.py:3"),
             tt.defect("it is slow", None, ()))
    run = run_of(tmp_path, git_=False)
    one, none = sorted(facts.read(tmp_path), key=lambda f: f.id)
    (tmp_path / "calc.py").write_text(MENDED, encoding="utf-8")
    assert tickets.changed_at(run, one) == (
        None, "the runner holds no copy of calc.py as the run found it")
    assert tickets.changed_at(run, none)[0] is None
    later = run_of(tmp_path)
    assert tickets.changed_at(later, one)[0] is None
    run.task_text = "do F-0001 and F-0002"
    closed, stay = tickets.close(run, [], "r", "d")
    assert closed == [] and [s.split(":")[0] for s in stay] == ["F-0001",
                                                                "F-0002"]


def test_a_part_left_undone_leaves_it_live(tmp_path):
    (tmp_path / "calc.py").write_text(TWO, encoding="utf-8")
    tt.write(tt.store_of(tmp_path), tmp_path, tt.defect(at="calc.py:3"))
    run = run_of(tmp_path, task="do F-0001")
    (tmp_path / "calc.py").write_text(MENDED, encoding="utf-8")
    assert "left part of the request undone" in tickets.close(
        run, [], "r", "d", ["a part"])[1][0]
    assert ticket_of(tmp_path).status == facts.LIVE
