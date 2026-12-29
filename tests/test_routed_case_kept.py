"""a case a reviewer sent for is in the tree at the end, or the head names the
step that removed it; a test the run wrote and lost is read on a stopped run
too.

a reviewer's WOULD PASS line sends a case to the test writer. each go of the
writer for it is kept with the test ids it added since the route, and whether
its red-test gate held them red. at the end of the run, whether it got
through or stopped, a test the writer wrote for the case that the tree no
longer holds is listed under not done, observed only, as `<writer> removed
the case <reviewer> sent for: <id>`; one a later go replaced (a go held red on
ids the tree still holds: the case moved into another test, or written again
under another name) is not. the lost-test reader (`undone.observed`) runs on
a stopped run too. on a run that got through each is listed as what would end
it done in part; on a stopped run as what would have, had it got through.
the outcome, the journal word and the exit stay as they are.
"""
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.providers import cli_provider, fake_provider
from agentweft.runner import engine, front, prompts, resume, state, stops

import test_lead as tl
import test_left_undone as lu

NL = chr(10)
ROUTED = ("VERDICT: ok" + NL + NL + tl.WORKER + "WOULD PASS: mul that drops"
          " the sign" + NL + "CATCH: mul(-2, 3) is -6" + NL)
CASE_ID = "tests/test_mul.py::test_mul_keeps_the_sign"
SKIPPED_CASE = (NL + NL + "def test_mul_keeps_the_sign():" + NL
                + "    import pytest" + NL + NL
                + "    pytest.skip('later')" + NL)
RED_CASE = (NL + NL + "def test_mul_signed():" + NL
            + "    from calc import mul" + NL + NL
            + "    assert mul(-2, 3) == -6" + NL)
CASE_SAID = "FAILS: assert" + NL + "TEST: " + CASE_ID + NL
REMOVED = ("tester.md removed the case reviewer.md sent for: " + CASE_ID)


def routed(tmp_path, monkeypatch, second, said):
    """the reviewer routes a case; the tester's first go for it writes one
    that only skips, which its red-test gate refuses; the second
    leaves tests/test_mul.py as `second` and answers `said`."""
    sibling = tl.TEST
    answers = {"planner.md": [tl.PLAN], "tester.md": [tl.TESTER, CASE_SAID,
                                                      said],
               "worker.md": [tl.WORKER], "reviewer.md": [ROUTED, tl.OK],
               "reviewer-runs.md": [tl.OK]}
    writes = {"tester.md": [("tests/test_mul.py", sibling),
                            ("tests/test_mul.py", sibling + SKIPPED_CASE),
                            ("tests/test_mul.py", second)],
              "worker.md": [("calc.py", tl.AFTER)]}
    asked, _, code, folder, _ = tl.run_it(tmp_path, monkeypatch,
                                          "build-feature", answers, writes)
    head = (folder / "handoff.md").read_text(encoding="utf-8").split(NL)
    journal = (tmp_path / "runs" / "journal.md").read_text(encoding="utf-8")
    return asked, code, head, journal


def test_a_routed_case_the_writer_removed_on_a_stopped_run_is_named(
        tmp_path, monkeypatch):
    asked, code, head, journal = routed(tmp_path, monkeypatch, tl.TEST,
                                        CASE_SAID)
    assert code == stops.exit_code(stops.GATE), head[:3]
    assert asked[:5] == ["planner.md", "tester.md", "worker.md",
                         "reviewer.md", "tester.md"]
    seen = head.index(front.STOPPED_SEEN)
    assert head.index("## not done") < seen
    assert "- " + REMOVED in head[seen + 1:seen + 4]
    assert "stopped: gate failed" in head[0]


def test_a_routed_case_removed_on_a_run_that_got_through_is_named(
        tmp_path, monkeypatch):
    asked, code, head, journal = routed(
        tmp_path, monkeypatch, tl.TEST,
        "FAILS: ImportError" + NL + "TEST: tests/test_mul.py::test_mul" + NL)
    assert code == stops.EXIT_OK, head[:3]
    assert head[0].partition(": ")[2].startswith("done"), head[0]
    seen = head.index(front.LOST_SEEN)
    assert head[seen + 1] == "- " + REMOVED
    assert "  build-feature  ok" in journal


def test_a_case_written_again_under_another_name_and_held_red_is_not_named(
        tmp_path, monkeypatch):
    asked, code, head, _ = routed(
        tmp_path, monkeypatch, tl.TEST + RED_CASE,
        "FAILS: ImportError" + NL + "TEST: tests/test_mul.py::test_mul_signed"
        + NL)
    assert code == stops.EXIT_OK, head[:3]
    assert not [line for line in head if "removed the case" in line]


def run_stopped(tmp_path, monkeypatch):
    """fix-with-test: the worker's first go writes a test in each of two
    files under a TEST line the gate refuses, the second keeps one, and the
    patcher changes nothing, so its gate fails twice and the run stops."""
    project = tmp_path / "project"
    lu.a_place(project)
    asked = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        asked.append(step)
        goes = asked.count(step)
        if step == "worker.md" and goes == 1:
            lu.write(project, "test_calc.py", lu.ADD_TEST)
            lu.write(project, "test_sign.py", lu.NEG_TEST)
            return lu.PROSE, False
        if step == "worker.md":
            lu.write(project, "test_sign.py")
            return lu.ONE, False
        if step == tl.RETRO:
            return fake_provider.NOTHING_TO_KEEP, False
        return {"patcher.md": lu.PATCHED}.get(step, ""), False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.setattr(cli_provider.CliProvider, "version",
                        lambda self: cli_provider.FLOOR)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(lu.FLOWS)])
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(state, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.setattr(sys, "argv", [
        "run.py", "fix-with-test", "--force", "--flows", str(lu.FLOWS),
        "--workdir", "project", "--task", lu.REQUEST])
    code = engine.main()
    folder = next(p for p in (tmp_path / "runs").iterdir()
                  if (p / "steps.jsonl").exists())
    return asked, code, (folder / "handoff.md").read_text(
        encoding="utf-8").split(NL)


def broken(*args, **kwargs):
    raise RuntimeError("no checkout")


def journal_of(tmp_path):
    return (tmp_path / "runs" / "journal.md").read_text(encoding="utf-8")


def test_a_lost_test_reader_that_fails_leaves_the_stop_its_handoff(
        tmp_path, monkeypatch):
    from agentweft.runner import undone

    monkeypatch.setattr(undone, "lost", broken)
    asked, code, head = run_stopped(tmp_path, monkeypatch)
    assert code == stops.exit_code(stops.GATE), head[:3]
    assert "stopped: gate failed" in head[0]
    seen = head.index(front.NOT_READ)
    assert head[seen + 1] == ("- could not compute the tests the run wrote"
                              " and lost: RuntimeError: no checkout")
    assert front.STOPPED_SEEN not in head
    assert "  fix-with-test  failed at " in journal_of(tmp_path)


def test_a_routed_case_reader_that_fails_leaves_the_stop_its_handoff(
        tmp_path, monkeypatch):
    from agentweft.runner import wouldpass

    monkeypatch.setattr(wouldpass, "removed", broken)
    asked, code, head, journal = routed(tmp_path, monkeypatch, tl.TEST,
                                        CASE_SAID)
    assert code == stops.exit_code(stops.GATE), head[:3]
    assert "stopped: gate failed" in head[0]
    seen = head.index(front.NOT_READ)
    assert head[seen + 1] == ("- could not compute the routed cases removed:"
                              " RuntimeError: no checkout")
    assert not [line for line in head if REMOVED in line]
    assert "  build-feature  failed at " in journal


def test_a_reader_that_fails_on_a_run_that_got_through_leaves_it_done(
        tmp_path, monkeypatch):
    from agentweft.runner import wouldpass

    monkeypatch.setattr(wouldpass, "removed", broken)
    asked, code, head, journal = routed(
        tmp_path, monkeypatch, tl.TEST,
        "FAILS: ImportError" + NL + "TEST: tests/test_mul.py::test_mul" + NL)
    assert code == stops.EXIT_OK, head[:3]
    assert head[0].partition(": ")[2].startswith("done"), head[0]
    seen = head.index(front.NOT_READ)
    assert head[seen + 1] == ("- could not compute the routed cases removed:"
                              " RuntimeError: no checkout")
    assert "  build-feature  ok" in journal


def test_a_test_the_run_wrote_and_lost_is_read_on_a_stopped_run(
        tmp_path, monkeypatch):
    asked, code, head = run_stopped(tmp_path, monkeypatch)
    assert code == stops.exit_code(stops.GATE), head[:3]
    assert "stopped: gate failed" in head[0]
    seen = head.index(front.STOPPED_SEEN)
    assert head[seen + 1].startswith("- " + lu.NEG_ID + " - a test worker.md"
                                     " wrote is gone from the tree and is"
                                     " red")
