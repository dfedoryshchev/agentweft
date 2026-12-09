"""the flow CLI, show and doctor find a flow in one order: the folder
--flows names, else ./flows, the folder run_start reads (the operator's
flows_root, else the shipped flows) and the shipped flows. size --flow reads
the flow run_start would run for that name, and a flow run_start does not
hold where the CLI finds it. a flow found nowhere exits non-zero and names
where it looked."""
import sys

sys.path.insert(0, ".")
from test_manifest_resume import asking

from agentweft.mcp import server
from agentweft.runner import cli, doctor, engine, prompts, stops

NL = chr(10)


def a_root(where, name="mine"):
    flow = where / name
    flow.mkdir(parents=True)
    (flow / "flow.yaml").write_text(
        "name: " + name + NL + "steps:" + NL + "  - role: worker" + NL
        + "    prompt: worker.md" + NL, encoding="utf-8")
    (flow / "worker.md").write_text("you work." + NL, encoding="utf-8")
    return where


def from_a_project(tmp_path, monkeypatch):
    root = a_root(tmp_path / "myflows")
    monkeypatch.setattr(server, "operator_mcp", lambda: {
        "flows": ["mine"], "flows_root": str(root)})
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.chdir(project)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    return root


def test_a_flow_runs_from_a_project_folder_with_no_flows_of_its_own(
        tmp_path, monkeypatch):
    from_a_project(tmp_path, monkeypatch)
    asked = asking(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["run.py", "mine"])
    assert engine.main() == stops.EXIT_OK
    assert [s for s, _ in asked] == ["worker.md"]


def test_show_finds_the_flow_from_a_project_folder(tmp_path, monkeypatch,
                                                   capsys):
    from_a_project(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["agentweft", "show", "mine"])
    assert cli.entrypoint() == 0
    assert capsys.readouterr().out.startswith("mine")


def test_the_cli_size_and_doctor_read_one_finder(tmp_path, monkeypatch):
    root = from_a_project(tmp_path, monkeypatch)
    assert doctor.root_of("mine", []).resolve() == root.resolve()
    assert root.resolve() in [r.resolve() for r in doctor.roots([])]


def test_a_flow_of_the_project_s_own_folder_comes_first(tmp_path,
                                                        monkeypatch):
    from_a_project(tmp_path, monkeypatch)
    a_root(tmp_path / "project" / "flows")
    assert doctor.root_of("mine", []).resolve() == \
        (tmp_path / "project" / "flows").resolve()


def test_size_reads_the_flow_run_start_would_run(tmp_path, monkeypatch):
    from agentweft.mcp import context
    from agentweft.runner import sizing

    from_a_project(tmp_path, monkeypatch)
    own = a_root(tmp_path / "project" / "flows")
    with open(own / "mine" / "flow.yaml", "a", encoding="utf-8") as f:
        f.write("context:" + NL + "  command: [\"a-server\"]" + NL
                + "  tool: hotspots" + NL)
    monkeypatch.setattr(context, "risk_map", lambda block, where=None: (
        "the project's own copy", ""))
    assert sizing.ranking_of(["agentweft", "size", "--flow", "mine"],
                             tmp_path / "project") == (
        None, "mine has no context server to rank the files")


def test_size_reads_a_flow_run_start_does_not_hold_where_the_cli_finds_it(
        tmp_path, monkeypatch):
    from agentweft.mcp import context
    from agentweft.runner import sizing

    from_a_project(tmp_path, monkeypatch)
    own = a_root(tmp_path / "project" / "flows", "theirs")
    with open(own / "theirs" / "flow.yaml", "a", encoding="utf-8") as f:
        f.write("context:" + NL + "  command: [\"a-server\"]" + NL
                + "  tool: hotspots" + NL)
    monkeypatch.setattr(context, "risk_map", lambda block, where=None: (
        "ranked", ""))
    assert sizing.ranking_of(["agentweft", "size", "--flow", "theirs"],
                             tmp_path / "project") == ("ranked", "")


def test_a_flow_found_nowhere_exits_non_zero_and_says_where_it_looked(
        tmp_path, monkeypatch, capsys):
    root = from_a_project(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["run.py", "nosuch"])
    assert engine.main() == 1
    said = capsys.readouterr().out
    assert "no flow called nosuch" in said
    assert str(root) in said
