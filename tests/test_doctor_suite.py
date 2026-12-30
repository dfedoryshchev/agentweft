"""the setup check reads each flow as a run in the folder would: on the suite
its project file declares, so a project on another runner is not failed for
having no pytest."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import doctor
from test_doctor import agentweft, bare  # noqa: F401

NL = chr(10)
STUB = str(Path(__file__).resolve().parent / "stub_vitest.py")
VITEST = {"project": {"name": "web"}, "tests": [{
    "name": "unit", "runner": "vitest", "files": ["src/**/*.test.ts"],
    "start": ["node", "node_modules/vitest/vitest.mjs"]}]}
OWN = """name: own
provider: {provider: fake}
steps:
  - role: worker
    prompt: worker.md
    gates:
      - gate: command
        command: [python, tool.py]
"""


def gates_said(folder, monkeypatch, capsys, project, *args):
    """-> the `gates` checks doctor prints in `folder`, whose project file
    says `project` (none for None), where no python has pytest."""
    if project is not None:
        (folder / "orchestrate").mkdir()
        (folder / "orchestrate" / "project.yml").write_text(
            project, encoding="utf-8")
    monkeypatch.setattr(doctor, "pytest_said", lambda *a, **k: (
        False, "x cannot start pytest"))
    agentweft(monkeypatch, "doctor", "--json", *args)
    return [c for c in json.loads(capsys.readouterr().out)["checks"]
            if c["what"] == "gates"]


def test_a_project_on_another_runner_is_not_failed_for_no_pytest(
        bare, monkeypatch, capsys):  # noqa: F811
    assert [c for c in gates_said(bare, monkeypatch, capsys, json.dumps(
        VITEST)) if "pytest" in c["detail"]] == []


@pytest.mark.parametrize("project", [
    None, "project: {name: web}" + NL, "tests: [" + NL,
    "project: {name: web}" + NL + "tests: 3" + NL],
    ids=["no file", "no suite", "not yaml", "not a suite"])
def test_with_no_suite_to_read_the_line_stays(
        bare, monkeypatch, capsys, project):  # noqa: F811
    found = gates_said(bare, monkeypatch, capsys, project)
    assert [c["level"] for c in found if "cannot start pytest" in c[
        "detail"]] == [doctor.FAIL]


class Place(object):
    """a project on a suite that needs no node, and doctor asked about it
    from a folder beside it."""

    def __init__(self, folder, monkeypatch, capsys):
        self.folder, self.patch, self.capsys = folder, monkeypatch, capsys
        self.top = folder / "my [web] app"
        (self.top / "src").mkdir(parents=True)
        (self.top / "src" / "old.test.ts").write_text("!pass")
        self.log = folder / "log.txt"

    def declare(self, where=None, **more):
        """-> the project file written, `more` over its suite's own keys."""
        said = {**VITEST["tests"][0], "control": "src/old.test.ts",
                "start": [sys.executable, STUB, str(self.log)], **more}
        path = where or self.folder / "web.yml"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"project": {"name": "web"}, "tests": [
            {k: v for k, v in said.items() if v is not None}]}),
            encoding="utf-8")
        return path

    def asked(self, *args):
        """-> (the exit code, the checks on the project and its suite, every
        check)."""
        self.patch.setattr(doctor, "pytest_said", lambda *a, **k: (
            False, "x cannot start pytest"))
        code = agentweft(self.patch, "doctor", "--json", *map(str, args))
        found = json.loads(self.capsys.readouterr().out)["checks"]
        return code, [c for c in found if c["what"].startswith(
            ("project", "suite"))], found

    def ran(self):
        return self.log.read_text(encoding="utf-8").splitlines() \
            if self.log.is_file() else []


@pytest.fixture
def web(bare, monkeypatch, capsys):  # noqa: F811
    return Place(bare, monkeypatch, capsys)


def test_a_project_named_from_outside_it_has_its_control_run(web):
    file = web.declare()
    code, said, every = web.asked("--workdir", web.top, "--project", file)
    assert [(c["level"], c["what"]) for c in said] == [
        ("ok", "project"), ("ok", "suite unit")], said
    assert str(file) in said[0]["detail"]
    assert "the control test src/old.test.ts is green" in said[1]["detail"]
    assert len(web.ran()) == 1 and "old.test.ts" in web.ran()[0]
    # no python is asked for pytest once the gates start another runner
    assert not any("cannot start pytest" in c["detail"] for c in every)


@pytest.mark.parametrize("more, level, why", [
    ({"start": ["no-such-runner", "x.mjs"]}, "FAIL", "no-such-runner"),
    ({"start": [sys.executable, "node_modules/vitest/vitest.mjs"]}, "FAIL",
     "node_modules/vitest/vitest.mjs is not in "),
    ({"control": "src/none.test.ts"}, "FAIL", "src/none.test.ts is no file"),
    ({"control": None}, "warn", "names no control:")],
    ids=["no program", "no packages", "no control file", "no control"])
def test_what_keeps_a_suite_from_running_is_said(web, more, level, why):
    code, said, _ = web.asked("--workdir", web.top, "--project",
                              web.declare(**more))
    assert said[-1]["level"] == level and why in said[-1]["detail"], said
    assert code == 1 or level == "warn"
    assert web.ran() == []


def test_a_control_that_is_red_is_a_fail_with_the_line_to_run(web):
    (web.top / "src" / "old.test.ts").write_text("!fail")
    code, said, _ = web.asked("--workdir", web.top, "--project",
                              web.declare())
    assert code == 1 and said[-1]["level"] == "FAIL"
    assert "run src/old.test.ts" in said[-1]["detail"]


def test_the_places_own_file_is_read_with_workdir_alone(web):
    web.declare(web.top / "orchestrate" / "project.yml")
    _, said, _ = web.asked("--workdir", web.top)
    assert "is green" in said[-1]["detail"], said


def test_in_a_project_nobody_named_none_of_its_code_is_started(web):
    """doctor asked in a clone only looks: the file that says what to start
    came with the clone."""
    web.declare(web.top / "orchestrate" / "project.yml")
    web.patch.chdir(web.top)
    _, said, _ = web.asked()
    assert said[-1]["level"] == "ok" and web.ran() == []
    assert "was not run" in said[-1]["detail"] \
        and "--workdir ." in said[-1]["detail"]


def test_a_project_file_that_does_not_read_is_a_fail(web):
    file = web.declare(runner="jest")
    code, said, _ = web.asked("--workdir", web.top, "--project", file)
    assert code == 1 and said[0]["level"] == "FAIL"
    assert "no runner jest" in said[0]["detail"]


@pytest.mark.parametrize("args, why", [
    (("--project", "none.yml"), "is not a file"), (("--project",), "needs"),
    (("--workdir", "none"), "none"), (("--workdir",), "--workdir")])
def test_a_flag_that_names_nothing_is_said(web, args, why):
    assert agentweft(web.patch, "doctor", *args) == 1
    assert why in web.capsys.readouterr().out


def test_a_python_a_flow_starts_for_itself_is_still_named(
        bare, monkeypatch, capsys):  # noqa: F811
    flow = bare / "flows" / "own"
    flow.mkdir(parents=True)
    (flow / "flow.yaml").write_text(OWN, encoding="utf-8")
    (flow / "worker.md").write_text("work" + NL, encoding="utf-8")
    [line] = gates_said(bare, monkeypatch, capsys, json.dumps(VITEST),
                        "--flows", "flows")
    assert line["detail"].startswith("python: ")
