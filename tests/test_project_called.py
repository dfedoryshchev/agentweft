"""every message on what the project file says, or lacks, names the file in
force: `project.yml` for the place's own, the path of one named with
`--project`, which is where the person has to look."""
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.flow.spec import check_project_gates
from agentweft.guardrails import fence, gates
from agentweft.orchestrate import project
from agentweft.runner import settings
from test_commit_modes import TESTER, WORKER, a_place, git, read, with_mode
from test_commits_never import commit, leg, new_test
from test_red_order import a_flow

NL = chr(10)
WEB = "project: {name: web}" + NL
LINT = {"gate": "project", "name": "lint"}
REJECT = {"gate": "reject"}
COVERAGE = {"gate": "coverage"}
LACKING = [(LINT, "gates: {types: [tsc]}"), (LINT, "gates: 3"),
           (REJECT, "commits: never"), (REJECT, "gates: 3"),
           (COVERAGE, "commits: never"), (COVERAGE, "gates: 3")]


@pytest.fixture
def held(tmp_path):
    """-> hold(text, named): the project file in force, holding `text`, the
    place's own or one the operator named."""
    def hold(text, named=True):
        path = tmp_path / "field.yml" if named else project.path(tmp_path)
        path.parent.mkdir(exist_ok=True)
        path.write_text(WEB + text + NL, encoding="utf-8")
        return project.hold(tmp_path, file=str(path) if named else None)
    return hold


def names(said, held, named):
    """whether `said` names the file in force and no other."""
    if not named:
        return "project.yml" in said and str(held.path) not in said
    return str(held.path) in said and "project.yml" not in said


@pytest.mark.parametrize("named", [True, False])
@pytest.mark.parametrize("gate, text", LACKING)
def test_a_gate_the_file_does_not_hold_up_names_it(held, tmp_path, gate, text,
                                                   named):
    has = held(text, named)
    r = gates.build(gate, where=tmp_path, project=has).run("done")
    assert r.broke and names(r.detail, has, named), r.detail
    if gate is not COVERAGE:
        [said] = check_project_gates([{"gates": [gate]}], held=has)
        assert names(said, has, named), said


@pytest.mark.parametrize("gate", [
    {"gate": "project"}, {"gate": "reject", "odd": 1},
    {"gate": "coverage", "odd": 1}])
def test_a_gate_written_wrong_names_the_file_its_words_come_from(
        held, tmp_path, gate):
    has = held("commits: never")
    assert names(gates.build(gate, where=tmp_path, project=has).run(
        "done").detail, has, True)


def test_a_fence_that_cannot_be_read_names_it(held, tmp_path):
    has = held("fence: 3")
    with pytest.raises(ValueError) as e:
        fence.at(tmp_path, held=has)
    assert names(str(e.value), has, True)


def test_a_variable_the_project_may_declare_names_it(held, tmp_path):
    has = held("env: [OTHER]")
    with pytest.raises(ValueError) as e:
        settings.sorted_out([("DATABASE_URL", "x")], str(tmp_path / ".env"),
                            tmp_path, has)
    assert names(str(e.value), has, True)


@pytest.mark.parametrize("nested", [False, True], ids=["place", "repo in it"])
def test_the_stop_on_a_commit_names_it(held, tmp_path, monkeypatch, nested):
    where = a_place(tmp_path / "repo")
    a_flow(tmp_path, "build", TESTER + WORKER)
    has = held("commits: never")
    into = where
    if nested:
        into = a_place(where / "lib")
        git(where, "add", "lib")
        git(where, "commit", "-qm", "lib")

    def tests(place):
        said = new_test(place)
        commit(into)
        return said

    _, _, folder = leg(tmp_path, monkeypatch, where, {"tester.md": tests},
                       "--project", str(has.path))
    why = read(folder / "why.md")
    assert "HEAD moved" in why and names(why, has, True), why


def test_a_flow_that_commits_is_refused_with_its_name(held, tmp_path, capsys,
                                                      monkeypatch):
    where = a_place(tmp_path / "repo")
    a_flow(tmp_path, "build", with_mode(TESTER + WORKER, "wip"))
    has = held("commits: never")
    code, sent, _ = leg(tmp_path, monkeypatch, where, {}, "--project",
                        str(has.path))
    [line] = [l for l in capsys.readouterr().out.splitlines()
              if "says commits: never" in l]
    assert (code, sent) == (1, []) and names(line, has, True)
