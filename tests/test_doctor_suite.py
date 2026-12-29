"""the setup check reads each flow as a run in the folder would: on the suite
its project file declares, so a project on another runner is not failed for
having no pytest."""
import json
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.runner import doctor
from test_doctor import agentweft, bare  # noqa: F401

NL = chr(10)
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


def test_a_python_a_flow_starts_for_itself_is_still_named(
        bare, monkeypatch, capsys):  # noqa: F811
    flow = bare / "flows" / "own"
    flow.mkdir(parents=True)
    (flow / "flow.yaml").write_text(OWN, encoding="utf-8")
    (flow / "worker.md").write_text("work" + NL, encoding="utf-8")
    [line] = gates_said(bare, monkeypatch, capsys, json.dumps(VITEST),
                        "--flows", "flows")
    assert line["detail"].startswith("python: ")
