"""a writing step with `mutants: <n>` has its green change broken in small
ways, and the breaks no test fails on go to the step that wrote the tests.

typed lines a program wrote (`SURVIVES:`, `SAME KILLS:`), read off the
mutants' own test runs; a run that judged nothing says so on the step's line
and sends nothing. canned answers, a real pytest in a git repo, on a copy of
the shipped build-feature flow with the key set (the shipped flows leave it
off), as `test_wrong_test.py` runs them.
"""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, ".")
from agentweft.flow import reader
from agentweft.flow import spec as flowspec
from agentweft.runner import router, stops

import test_wrong_test
from test_wrong_test import BEFORE, NL, OK, PLAN, RIGHT, TESTER, WORKER, \
    run_it

try:
    from agentweft.runner import mutation
except ImportError:
    mutation = None

FLOWS = Path(__file__).resolve().parents[1] / "flows"
RETRO = "retro.md"
# `return 0` deleted still returns 0 for b == 0, and `b == 1` never meets
# the one test's b: two breaks mul(2, 3) == 6 does not fail on
GUARDED = (BEFORE + NL + NL + "def mul(a, b):" + NL + "    if b == 0:" + NL
           + "        return 0" + NL + "    return a * b" + NL)
ZERO = RIGHT + NL + NL + ("def test_mul_by_zero():" + NL
                          + "    from calc import mul" + NL + NL
                          + "    assert mul(2, 0) == 0" + NL)


def flow_of(name):
    return flowspec.load(reader.read((FLOWS / name / "flow.yaml").read_text(
        encoding="utf-8")))


def with_mutants(tmp_path, monkeypatch, n=20):
    flows = tmp_path / "flows"
    shutil.copytree(str(FLOWS), str(flows))
    path = flows / "build-feature" / "flow.yaml"
    text = path.read_text(encoding="utf-8")
    at = "    writes: product" + NL
    assert at in text
    path.write_text(text.replace(at, at + "    mutants: " + str(n) + NL, 1),
                    encoding="utf-8")
    monkeypatch.setattr(test_wrong_test, "FLOWS", flows)


def refusals(step_extra, writes="product"):
    raw = reader.read((FLOWS / "build-feature" / "flow.yaml").read_text(
        encoding="utf-8"))
    for s in raw["steps"]:
        if s.get("writes") == writes:
            s.update(step_extra)
            break
    return flowspec.check(raw)


def test_the_typed_lines_name_each_survivor_and_each_group():
    assert mutation is not None, "no agentweft.runner.mutation"
    got = {"mutants": ["unpatch", "hunk a.py:3", "a.py:5:4 flip 1",
                       "a.py:6:8 delete"],
           "tests": {"t1": ["unpatch", "hunk a.py:3"],
                     "t2": ["unpatch", "hunk a.py:3"]},
           "suite_kills": ["a.py:6:8 delete"],
           "duplicates": [["t1", "t2"]]}
    assert mutation.lines(got) == ["SURVIVES: a.py:5 flip 1",
                                   "SAME KILLS: t1, t2"]
    got["tests"]["t1"].append("a.py:5:4 flip 1")
    assert mutation.lines(got) == ["SURVIVES: none", "SAME KILLS: t1, t2"]
    assert mutation.where("unpatch") == "the whole change taken out"
    assert mutation.where("hunk pkg/a.py:12") == "pkg/a.py:12 hunk taken out"


def test_a_run_that_judged_nothing_says_why_and_is_never_survives_none():
    assert mutation is not None, "no agentweft.runner.mutation"
    assert mutation.why_not({"mutants": []}).startswith("no source line")
    assert mutation.why_not({"mutants": ["unpatch"], "tests": {},
                             "red_with_fix": ["t"]}) \
        == "no new test is green with the change"
    assert mutation.why_not({"mutants": ["unpatch"], "tests": {},
                             "red_with_fix": []}) \
        == "no new test to run against the breaks"
    said = mutation.not_run("x")
    assert said.skipped and said.issue and "SURVIVES" not in said.detail


def test_the_key_is_a_count_on_a_step_that_writes_product():
    assert mutation is not None, "no agentweft.runner.mutation"
    assert not [b for b in refusals({"mutants": 20}) if "mutants" in b]
    assert [b for b in refusals({"mutants": -1}) if "mutants should be" in b]
    assert [b for b in refusals({"mutants": True}) if "mutants should be" in b]
    assert [b for b in refusals({"mutants": 5}, writes="tests")
            if "writes: product" in b]
    for name in ("build-feature", "fix-with-test"):
        assert not [s for s in flow_of(name).steps if s.get("mutants")]


def test_the_lines_go_to_the_test_writer_a_reviewer_names_else_back():
    assert mutation is not None, "no agentweft.runner.mutation"
    assert mutation.target(router.Router(flow_of("build-feature")),
                           "worker.md") == "tester.md"
    assert mutation.target(router.Router(flow_of("fix-with-test")),
                           "patcher.md") == "patcher.md"


def test_breaks_the_tests_let_through_go_to_the_tester_once(tmp_path,
                                                             monkeypatch):
    assert mutation is not None, "no agentweft.runner.mutation"
    with_mutants(tmp_path, monkeypatch)
    answers = {"planner.md": [PLAN], "tester.md": [TESTER, TESTER],
               "worker.md": [WORKER], "reviewer.md": [OK],
               "reviewer-runs.md": [OK]}
    writes = {"tester.md": [("tests/test_mul.py", RIGHT),
                            ("tests/test_mul.py", ZERO)],
              "worker.md": [("calc.py", GUARDED)]}
    asked, sent, code, folder, project = run_it(tmp_path, monkeypatch,
                                                answers, writes)
    assert asked == ["planner.md", "tester.md", "worker.md", "tester.md",
                     "worker.md", "reviewer.md", "reviewer-runs.md",
                     "acceptance.md", RETRO]
    assert code == stops.EXIT_OK
    again = sent[3]
    assert "SURVIVES: calc.py:7 delete" in again
    assert "SURVIVES: none" not in again
    assert "add a case for each SURVIVES line" in again
    gates = (folder / "gates.md").read_text(encoding="utf-8")
    assert "## worker.md" + NL + "PASS mutants - " in gates
    assert gates.count("PASS mutants") == 1
    steps = (folder / "steps.jsonl").read_text(encoding="utf-8")
    assert '"outcome": "routed"' in steps and '"to": "tester.md"' in steps


def test_a_mutation_run_that_cannot_run_sends_nothing_and_says_so(
        tmp_path, monkeypatch):
    assert mutation is not None, "no agentweft.runner.mutation"
    from agentweft.bench import mutants

    def broken(*args, **kwargs):
        raise RuntimeError("no python to run the breaks")

    monkeypatch.setattr(mutants, "score", broken)
    with_mutants(tmp_path, monkeypatch)
    answers = {"planner.md": [PLAN], "tester.md": [TESTER],
               "worker.md": [WORKER], "reviewer.md": [OK],
               "reviewer-runs.md": [OK]}
    writes = {"tester.md": [("tests/test_mul.py", RIGHT)],
              "worker.md": [("calc.py", GUARDED)]}
    asked, sent, code, folder, project = run_it(tmp_path, monkeypatch,
                                                answers, writes)
    assert asked == ["planner.md", "tester.md", "worker.md", "reviewer.md",
                     "reviewer-runs.md", "acceptance.md", RETRO]
    gates = (folder / "gates.md").read_text(encoding="utf-8")
    assert ("PASS mutants - did not run: RuntimeError: no python to run the"
            " breaks") in gates
    assert "SURVIVES" not in "".join(sent)


def test_a_step_with_no_key_runs_no_mutants(tmp_path, monkeypatch):
    assert mutation is not None, "no agentweft.runner.mutation"
    from agentweft.bench import mutants

    called = []
    monkeypatch.setattr(mutants, "score",
                        lambda *a, **k: called.append(a) or {})
    answers = {"planner.md": [PLAN], "tester.md": [TESTER],
               "worker.md": [WORKER], "reviewer.md": [OK],
               "reviewer-runs.md": [OK]}
    writes = {"tester.md": [("tests/test_mul.py", RIGHT)],
              "worker.md": [("calc.py", GUARDED)]}
    folder = run_it(tmp_path, monkeypatch, answers, writes)[3]
    assert called == []
    assert "mutants" not in (folder / "gates.md").read_text(encoding="utf-8")
