"""a step that says what it writes is held to it, from content hashes after
the step: tests touch no product code and no spec, product touches no spec,
spec touches nothing but the spec files, none touches nothing."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft import runner
from agentweft.flow import spec
from agentweft.orchestrate import decisions
from agentweft.runner import engine, prompts, resume, stops

from test_red_order import (BUGGY, FIXED, NL, RED_TEST, TESTER, TESTER_SAID,
                            WORKER, a_flow, a_repo, folders, git, read,
                            running)

ANALYST = ("  - role: analyst" + NL + "    prompt: analyst.md" + NL
           + "    writes: spec" + NL)
REVIEWER = ("  - role: reviewer" + NL + "    prompt: reviewer.md" + NL
            + "    writes: none" + NL)
TASK = "# calc" + NL + NL + "- add adds." + NL
MORE = TASK + "- add takes two numbers." + NL


def a_spec_repo(where):
    place = a_repo(where)
    (place / "TASK.md").write_text(TASK, encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-qm", "spec")
    return place


def flow_with(tmp_path, name, steps, top=""):
    a_flow(tmp_path, name, steps)
    folder = tmp_path / "flows" / name
    for role in ("analyst", "reviewer"):
        (folder / (role + ".md")).write_text("# " + role + NL + NL + "go."
                                             + NL, encoding="utf-8")
    if top:
        with open(folder / "flow.yaml", "a", encoding="utf-8") as f:
            f.write(top)


def why_of_last_run():
    return read(folders()[-1] / "why.md")


# a breach fails the step, which goes back once and then stops the run


def test_a_tests_step_that_changes_the_spec_fails(tmp_path, monkeypatch):
    place = a_spec_repo(tmp_path / "repo")
    flow_with(tmp_path, "build", TESTER + WORKER)
    code, called = running(tmp_path, monkeypatch, place, "build", {
        "tester.md": ({"tests/test_calc.py": RED_TEST, "TASK.md": MORE},
                      TESTER_SAID),
        "worker.md": ({"calc.py": FIXED}, "done")})
    assert called == ["tester.md", "tester.md"]
    assert code == stops.exit_code(stops.GATE)
    why = why_of_last_run()
    assert "tester.md writes tests only and changed spec files: TASK.md" \
        in why


def test_a_product_step_that_changes_the_spec_fails(tmp_path, monkeypatch):
    place = a_spec_repo(tmp_path / "repo")
    flow_with(tmp_path, "build", TESTER + WORKER)
    code, called = running(tmp_path, monkeypatch, place, "build", {
        "tester.md": ({"tests/test_calc.py": RED_TEST}, TESTER_SAID),
        "worker.md": ({"calc.py": FIXED, "TASK.md": MORE}, "done")})
    assert called == ["tester.md", "worker.md", "worker.md"]
    assert code == stops.exit_code(stops.GATE)
    assert "worker.md writes product code and changed spec files: TASK.md" \
        in why_of_last_run()


def test_a_product_step_may_change_the_spec_a_ruling_quotes(tmp_path,
                                                            monkeypatch):
    place = a_spec_repo(tmp_path / "repo")
    decisions.record(place, "add takes two", '"add takes two numbers." is'
                     " asked for")
    flow_with(tmp_path, "build", TESTER + WORKER)
    code, called = running(tmp_path, monkeypatch, place, "build", {
        "tester.md": ({"tests/test_calc.py": RED_TEST}, TESTER_SAID),
        "worker.md": ({"calc.py": FIXED, "TASK.md": MORE}, "done")})
    assert called == ["tester.md", "worker.md"]
    assert code == stops.EXIT_OK


def test_a_spec_step_that_changes_product_code_fails(tmp_path, monkeypatch):
    place = a_spec_repo(tmp_path / "repo")
    flow_with(tmp_path, "plan", ANALYST)
    code, called = running(tmp_path, monkeypatch, place, "plan", {
        "analyst.md": ({"TASK.md": MORE, "calc.py": FIXED}, "done")})
    assert called == ["analyst.md", "analyst.md"]
    assert code == stops.exit_code(stops.GATE)
    assert "analyst.md writes the spec only and changed product code:" \
        " calc.py" in why_of_last_run()


def test_a_spec_step_that_changes_a_test_fails(tmp_path, monkeypatch):
    place = a_spec_repo(tmp_path / "repo")
    flow_with(tmp_path, "plan", ANALYST)
    code, called = running(tmp_path, monkeypatch, place, "plan", {
        "analyst.md": ({"tests/test_calc.py": RED_TEST}, "done")})
    assert code == stops.exit_code(stops.GATE)
    assert "analyst.md writes the spec only and changed tests:" \
        " tests/test_calc.py" in why_of_last_run()


def test_a_spec_step_that_commits_product_code_still_fails(tmp_path,
                                                           monkeypatch):
    place = a_spec_repo(tmp_path / "repo")
    flow_with(tmp_path, "plan", ANALYST)

    def committing(prompt, timeout=None, cap=3, step="?", provider=None):
        (place / "calc.py").write_text(FIXED, encoding="utf-8")
        subprocess.run(["git", "-C", str(place), "commit", "-qam", "fix"],
                       capture_output=True)
        return "done", False

    code = in_place(tmp_path, monkeypatch, place, "plan", committing)
    assert git(place, "log", "-1", "--format=%s").strip() == "fix"
    assert code == stops.exit_code(stops.GATE)
    assert "changed product code: calc.py" in why_of_last_run()


def test_a_step_that_writes_nothing_and_changes_a_file_fails(tmp_path,
                                                             monkeypatch):
    place = a_spec_repo(tmp_path / "repo")
    flow_with(tmp_path, "look", REVIEWER)
    code, called = running(tmp_path, monkeypatch, place, "look", {
        "reviewer.md": ({"calc.py": FIXED}, "VERDICT: ok" + NL)})
    assert called == ["reviewer.md", "reviewer.md"]
    assert code == stops.exit_code(stops.GATE)
    assert "reviewer.md writes nothing and changed product code: calc.py" \
        in why_of_last_run()


def in_place(tmp_path, monkeypatch, place, flow, call):
    monkeypatch.setattr(engine, "call", call)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    monkeypatch.setattr(resume, "JOURNAL", tmp_path / "runs" / "journal.md")
    monkeypatch.setattr(sys, "argv", ["run.py", flow, "--force", "--workdir",
                                      str(place)])
    return engine.main()


# a clean step of each kind passes


def test_a_spec_step_may_change_and_create_spec_files(tmp_path, monkeypatch):
    place = a_spec_repo(tmp_path / "repo")
    flow_with(tmp_path, "plan", ANALYST)
    code, called = running(tmp_path, monkeypatch, place, "plan", {
        "analyst.md": ({"TASK.md": MORE, "SPEC-api.md": "# api" + NL,
                        "docs/spec-limits.md": "# limits" + NL}, "done")})
    assert called == ["analyst.md"]
    assert code == stops.EXIT_OK


def test_a_spec_step_sent_back_can_undo_what_it_should_not_have_changed(
        tmp_path, monkeypatch):
    place = a_spec_repo(tmp_path / "repo")
    flow_with(tmp_path, "plan", ANALYST)
    code, called = running(tmp_path, monkeypatch, place, "plan", {
        "analyst.md": [({"TASK.md": MORE, "calc.py": FIXED}, "done"),
                       ({"calc.py": BUGGY}, "done")]})
    assert called == ["analyst.md", "analyst.md"]
    assert code == stops.EXIT_OK


def test_clean_spec_tests_product_and_review_steps_end_done(tmp_path,
                                                           monkeypatch):
    place = a_spec_repo(tmp_path / "repo")
    flow_with(tmp_path, "build", ANALYST + TESTER + WORKER + REVIEWER)
    code, called = running(tmp_path, monkeypatch, place, "build", {
        "analyst.md": ({"TASK.md": MORE}, "done"),
        "tester.md": ({"tests/test_calc.py": RED_TEST}, TESTER_SAID),
        "worker.md": ({"calc.py": FIXED}, "done"),
        "reviewer.md": ({}, "VERDICT: ok" + NL + NL + "- calc.py: fine" + NL)})
    assert called == ["analyst.md", "tester.md", "worker.md", "reviewer.md"]
    assert code == stops.EXIT_OK


def test_a_product_step_may_add_to_the_spec_when_the_flow_allows_additions(
        tmp_path, monkeypatch):
    place = a_spec_repo(tmp_path / "repo")
    flow_with(tmp_path, "build", TESTER + WORKER,
              top="spec_files: additions" + NL)
    code, called = running(tmp_path, monkeypatch, place, "build", {
        "tester.md": ({"tests/test_calc.py": RED_TEST}, TESTER_SAID),
        "worker.md": ({"calc.py": FIXED, "TASK.md": MORE}, "done")})
    assert called == ["tester.md", "worker.md"]
    assert code == stops.EXIT_OK


def test_skip_tests_still_holds_a_spec_step(tmp_path, monkeypatch):
    place = a_spec_repo(tmp_path / "repo")
    flow_with(tmp_path, "plan", ANALYST)
    code, _ = running(tmp_path, monkeypatch, place, "plan", {
        "analyst.md": ({"calc.py": FIXED}, "done")}, "--skip-tests", "docs")
    assert code == stops.exit_code(stops.GATE)


# the checker


def a_raw(*steps, **top):
    return dict({"name": "x", "steps": list(steps)}, **top)


def test_the_checker_takes_writes_spec():
    assert spec.check(a_raw({"role": "analyst", "writes": "spec"})) == []


def test_the_checker_lists_what_a_step_may_write_without_a_bar():
    bad = spec.check(a_raw({"role": "analyst", "writes": "spec"},
                           {"role": "reviewer"}))
    assert any("tests, product, spec, none" in b for b in bad), bad
    assert not any("|" in b for b in bad), bad


def test_a_spec_step_in_a_flow_whose_spec_is_read_only_is_refused():
    bad = spec.check(a_raw({"role": "analyst", "writes": "spec"},
                           spec_files="read-only"))
    assert any("writes: spec" in b and "read-only" in b for b in bad), bad


# the tools and the prompt


def test_a_spec_step_is_granted_only_the_read_and_edit_tools():
    assert spec.grant_of({"role": "analyst", "writes": "spec"}) == \
        ["read", "grep", "write", "edit"]
    assert spec.grant_of({"role": "analyst", "writes": "spec",
                          "tools": ["read"]}) == ["read"]
    assert spec.grant_of({"role": "worker"}) is None


@pytest.mark.parametrize("writes", ["tests", "product"])
def test_a_step_that_writes_tests_or_product_is_granted_the_working_tools(
        writes):
    assert spec.grant_of({"role": "worker", "writes": writes}) == \
        ["read", "grep", "write", "edit", "shell"]
    assert spec.grant_of({"role": "worker", "writes": writes,
                          "tools": ["read", "edit"]}) == ["read", "edit"]
    assert spec.grant_of({"role": "worker", "writes": writes,
                          "tools": []}) == []


def test_the_working_grant_is_a_copy_a_step_cannot_change_for_the_next():
    first = spec.grant_of({"role": "worker", "writes": "tests"})
    first.append("browser")
    assert spec.grant_of({"role": "patcher", "writes": "product"}) == \
        ["read", "grep", "write", "edit", "shell"]


@pytest.mark.parametrize("step", [{"role": "verify", "writes": "none"},
                                  {"role": "worker"},
                                  {"role": "worker", "writes": None},
                                  {"role": "worker", "writes": ["tests"]}])
def test_a_step_that_writes_nothing_or_says_nothing_is_left_to_the_host(step):
    assert spec.grant_of(step) is None


def test_a_shipped_working_step_s_claude_is_fenced_and_never_left_to_the_host():
    fm = runner.config("fix-with-test")
    run = engine.Run("fix-with-test", fm, {},
                     provider={"provider": "cli", "command": "claude"})
    for step in ("worker.md", "patcher.md"):
        p = run.by_step[step]
        assert p.grant == ["read", "grep", "write", "edit", "shell"], step
        argv = p.argv("go")[0]
        tools = argv[argv.index("--tools") + 1].split(",")
        assert {"Read", "Grep", "Write", "Edit", "Bash"} <= set(tools), step
        assert argv[argv.index("--allowedTools") + 1].split(",") == tools
        assert argv[argv.index("--permission-mode") + 1] == "dontAsk", step
        assert argv[argv.index("--setting-sources") + 1] == "user", step
        assert "--restricted" not in argv, step
    assert "verify.md" not in run.by_step


def test_build_feature_s_planner_keeps_the_shell_its_runs_use():
    fm = runner.config("build-feature")
    [planner] = [s for s in fm.steps if s["role"] == "planner"]
    assert planner.get("writes") == "none"
    assert spec.grant_of(planner) == ["read", "grep", "shell"]


def test_every_shipped_step_that_writes_tests_or_product_has_a_grant_that_writes():
    import yaml

    seen = 0
    for path in sorted(Path("flows").glob("*/flow.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        for step in raw.get("steps") or []:
            if not isinstance(step, dict) or step.get("writes") not in (
                    "tests", "product"):
                continue
            seen += 1
            grant = spec.grant_of(step)
            assert isinstance(grant, list), (path, step.get("role"))
            assert {"write", "edit"} & set(grant), (path, step.get("role"))
            assert "shell" in grant, (path, step.get("role"))
    assert seen >= 4


def test_a_spec_steps_claude_is_fenced_to_those_tools(tmp_path, monkeypatch):
    flow_with(tmp_path, "plan", ANALYST)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    fm = runner.config("plan")
    run = engine.Run("plan", fm, {"analyst": ""},
                     provider={"provider": "cli", "command": "claude"})
    assert run.by_step["analyst.md"].grant == ["read", "grep", "write",
                                               "edit"]
    assert run.grant_for("analyst.md") == ["read", "grep", "write", "edit"]


def test_a_spec_step_is_told_the_spec_files_one_per_line(tmp_path,
                                                        monkeypatch):
    place = a_spec_repo(tmp_path / "repo")
    flow_with(tmp_path, "plan", ANALYST)
    seen = []

    def call(prompt, timeout=None, cap=3, step="?", provider=None):
        seen.append(prompt)
        return "done", False

    in_place(tmp_path, monkeypatch, place, "plan", call)
    said = seen[0]
    assert NL + "- TASK.md" + NL + "- SPEC*.md" + NL + "- docs/spec*" + NL \
        in said
    assert "changing any other file fails this step" in said


def test_a_reviewer_that_asks_and_is_ruled_by_the_lead_is_not_charged_with_the_ruling(
        tmp_path, monkeypatch):
    import test_lead as ld

    answers = {"planner.md": [ld.PLAN, ld.DECIDED], "tester.md": [ld.TESTER],
               "worker.md": [ld.WORKER], "reviewer.md": [ld.NEEDS, ld.OK],
               "reviewer-runs.md": [ld.OK]}
    writes = {"tester.md": [("tests/test_mul.py", ld.TEST)],
              "worker.md": [("calc.py", ld.AFTER)]}
    asked, _, code, folder, _ = ld.run_it(tmp_path, monkeypatch,
                                          "build-feature", answers, writes)
    why = folder / "why.md"
    assert code == 0, why.read_text(encoding="utf-8") if why.exists() else ""
    assert asked == ["planner.md", "tester.md", "worker.md", "reviewer.md",
                     "planner.md", "reviewer.md", "reviewer-runs.md",
                     ld.ACCEPT, ld.RETRO]


def test_decisions_md_has_no_name_that_lets_a_step_change_it():
    from agentweft.guardrails import writes

    before = ({}, {}, {decisions.FILE: "a" * 64})
    after = ({}, {}, {decisions.FILE: "b" * 64})
    said = writes.held("tester.md", "tests", before, after, lambda rel: rel)
    assert said.startswith("tester.md writes tests only and changed product"
                           " code: " + decisions.FILE)


def held_after(place, change, writes="tests"):
    """-> why a tester that did `change` to the committed `place` fails."""
    from agentweft.guardrails import snapshot
    from agentweft.guardrails import writes as bounds

    git(place, "add", ".")
    git(place, "commit", "-qm", "the place as it starts")
    start = snapshot.take(place)
    before = start.hashes()
    change()
    return bounds.held("tester.md", writes, before, start.hashes(),
                       start.from_place)


def test_a_product_file_a_test_of_the_step_writes_is_the_step_s_change(
        tmp_path):
    place = a_repo(tmp_path / "repo")
    (place / "limits.json").write_text('{"most": 1}', encoding="utf-8")

    def change():
        (place / "limits.json").write_text('{"most": 9}', encoding="utf-8")
        (place / "tests").mkdir(exist_ok=True)
        (place / "tests" / "test_limits.py").write_text(
            "import pathlib" + NL + NL + NL + "def test_most():" + NL
            + "    at = pathlib.Path(__file__).parents[1] / 'limits.json'" + NL
            + "    at.write_text('{\"most\": 9}', encoding='utf-8')" + NL,
            encoding="utf-8")

    assert held_after(place, change) == (
        "tester.md writes tests only and changed product code: limits.json."
        " put each back as the run found it")


@pytest.mark.skipif(sys.platform != "win32", reason="windows locks a file")
def test_a_changed_file_another_program_holds_is_named(tmp_path):
    import msvcrt

    place = a_repo(tmp_path / "repo")
    (place / "data.txt").write_text("one one", encoding="utf-8")
    held = []

    def change():
        (place / "data.txt").write_text("two two", encoding="utf-8")
        held.append(open(place / "data.txt", "r+b"))
        msvcrt.locking(held[0].fileno(), msvcrt.LK_NBLCK, 4)

    try:
        assert "changed product code: data.txt." in held_after(
            place, change, "none")
    finally:
        held[0].seek(0)
        msvcrt.locking(held[0].fileno(), msvcrt.LK_UNLCK, 4)
        held[0].close()


REPORTS = ("import pathlib" + NL + NL + "HERE = pathlib.Path(__file__).parent"
           + NL + NL + NL + "def pytest_sessionfinish(session):" + NL
           + "    n = str(session.testscollected)" + NL
           + "    (HERE / 'report.txt').write_text('ran ' + n, 'utf-8')" + NL
           + "    (HERE / 'junit.xml').write_text(n, 'utf-8')" + NL)


@pytest.mark.parametrize("ignored", [False, True])
@pytest.mark.parametrize("writes", ["tests", "none"])
def test_a_report_a_test_run_writes_is_named_until_git_ignores_it(
        tmp_path, writes, ignored):
    place = a_repo(tmp_path / "repo")
    (place / "conftest.py").write_text(REPORTS, encoding="utf-8")
    (place / "tests").mkdir(exist_ok=True)
    (place / "tests" / "test_ok.py").write_text(
        "def test_ok():" + NL + "    pass" + NL, encoding="utf-8")
    (place / ("report.txt" if not ignored else ".gitignore")).write_text(
        "report.txt" + NL + "junit.xml" + NL + "__pycache__/" + NL,
        encoding="utf-8")

    def change():
        subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=str(place),
                       capture_output=True, check=True)

    why = held_after(place, change, writes)
    if ignored:
        assert why == ""
        return
    assert "changed product code: junit.xml, report.txt. put each" in why
    assert "found it. junit.xml, report.txt: named like what a test run" \
        " writes" in why
    assert ".gitignore" in why and "git rm --cached" in why


@pytest.mark.parametrize("name, like", [
    ("coverage.xml", True), ("coverage/lcov.info", True),
    ("htmlcov/index.html", True), ("TEST-calc.xml", True),
    ("build/test-results/test/out.xml", True), ("report.html", True),
    ("limits.json", False), ("report.py", False), ("reports.ts", False),
    ("web/coverage.js", False), ("api/client.json", False)])
def test_only_a_file_named_like_a_report_is_said_to_be_one(name, like):
    from agentweft.guardrails import writes

    said = writes.held("tester.md", "tests", ({}, {}, {}),
                       ({}, {}, {name: "a" * 64}), lambda rel: rel)
    assert "changed product code: " + name + ". put" in said
    assert (".gitignore" in said) is like
