"""the quickstart's part on a project that is not on pytest, done as it is
printed: its project file, its three commands and its gate in a copy of the
flow, on a stand-in for vitest and canned answers."""
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.flow import reader
from agentweft.orchestrate import project
from agentweft.runner import cli, prompts, stops
from test_commit_modes import git, read
from test_readme_install import section
from test_suite_flows import CODE, FLOWS, OK, PLAN, TESTER, WORKER, web  # noqa: F401
from test_suite_gates import A, STUB, put

TITLE = "### a project that is not on pytest"
QUICKSTART = Path(__file__).resolve().parents[1] / "docs" / "quickstart.md"
ANSWERS = {"planner.md": [PLAN], "tester.md": [TESTER], "worker.md": [WORKER],
           "reviewer.md": [OK], "reviewer-runs.md": [OK]}
WRITES = {"tester.md": [[(A, "!load count")]], "worker.md": [[CODE]]}


def part():
    lines = section(QUICKSTART.read_text(encoding="utf-8"), "3. a real task")
    return lines[lines.index(TITLE) + 1:]


def blocks():
    """-> the yaml of the part: the project file, a gate for it, a gate for
    the flow."""
    return [b.split("```")[0] for b in "\n".join(part()).split("```yaml\n")[
        1:]]


def commands():
    return [shlex.split(l) for l in part() if l.startswith("    agentweft ")]


def test_the_project_file_reads_as_it_is_printed():
    file, gate, _ = blocks()
    held = project.Held(Path("my-web.yml"), file + gate, named=True)
    found = held.read()
    [suite] = found.tests()
    assert held.commits() == "never" and suite["control"] and \
        suite["suite_timeout"] > suite["timeout"]
    assert found.gate("types")[:1] == ["node"]


def test_the_three_commands_take_the_words_they_print():
    asked = commands()
    assert [c[1] for c in asked] == ["doctor", "build-feature", "patch"]
    for c in asked:
        flags = {w for w in c if w.startswith("--")}
        assert flags <= set(cli.VALUED), c


@pytest.fixture
def printed(web):  # noqa: F811
    """the web project laid out under the names the page uses, and the page's
    own project file with this machine's stand-in for the runner."""
    said = reader.read(blocks()[0])
    [suite] = said["tests"]
    suite["start"] = [sys.executable, STUB, str(web.log)]
    put(web.place, suite["control"], "!pass")
    git(web.place, "add", ".")
    git(web.place, "-c", "user.email=t@t", "-c", "user.name=t", "commit",
        "-qm", "the page's control test")
    git(web.tmp, "clone", "-q", str(web.place), str(web.tmp / "my-own-tree"))
    web.place.rename(web.tmp / "my-web")
    web.place = web.tmp / "my-web"
    (web.tmp / "my-web.yml").write_text(yaml.safe_dump(said),
                                        encoding="utf-8")
    web.control = suite["control"]
    here = web.tmp / "agentweft"
    here.mkdir()
    web.patch.chdir(here)
    return web


def test_the_page_done_as_it_is_printed(printed, capsys):
    web = printed  # noqa: F811
    doctor, _, patch = commands()
    web.patch.setattr(sys, "argv", doctor)
    cli.entrypoint()
    out = " ".join(capsys.readouterr().out.split())
    assert "suite unit" in out
    assert "the control test " + web.control + " is green" in out
    code, _ = web.run("build-feature", ANSWERS, WRITES, "--project",
                      "../my-web.yml", "--workdir", "../my-web", "--task", "count the words", again=True)
    page = read(web.folder() / "handoff.md")
    assert code == stops.EXIT_OK, page
    capsys.readouterr()
    web.patch.setattr(sys, "argv", [web.folder().name if w == "<run>" else w
                                    for w in patch])
    code, out = cli.entrypoint(), capsys.readouterr().out
    assert code == 0, out
    [line] = [l for l in out.splitlines() if l.startswith("  git -C <tree>")]
    own = web.tmp / "my-own-tree"
    subprocess.run([str(own) if w == "<tree>" else w
                    for w in shlex.split(line)], check=True)
    assert read(own / CODE[0]).strip() == CODE[1] and (own / A).is_file()
    assert not (own / "decisions.md").exists()
    assert git(own, "diff", "--cached", "--name-only") in ("", None)


@pytest.mark.parametrize("exits, ends", [(0, True), (1, False)])
def test_the_gate_in_a_copy_of_the_flow_holds_the_code_step(
        printed, exits, ends):
    web = printed  # noqa: F811
    copy = web.tmp / "my-flows" / "build-feature"
    shutil.copytree(FLOWS / "build-feature", copy)
    flow = read(copy / "flow.yaml")
    worker = flow.index("  - role: worker")
    at = flow.index("    gates:\n", worker) + len("    gates:\n")
    (copy / "flow.yaml").write_text(flow[:at] + blocks()[2] + flow[at:],
                                    encoding="utf-8")
    file = web.tmp / "my-web.yml"
    said = yaml.safe_load(read(file))
    said["gates"] = {"types": [sys.executable, "-c",
                               "raise SystemExit(%d)" % exits]}
    file.write_text(yaml.safe_dump(said), encoding="utf-8")
    web.patch.setattr(prompts, "FLOW_ROOT", [str(copy.parent)])
    code, asked = web.run("build-feature", ANSWERS, WRITES, "--project",
                          "../my-web.yml", "--workdir", "../my-web",
                          "--task", "count the words", again=True)
    assert ("reviewer.md" in asked) is ends
    assert ("PASS" if ends else "FAIL") + " project - types" \
        in read(web.folder() / "gates.md")
