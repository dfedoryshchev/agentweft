"""a run started through the MCP door can name its project file: the file is
held to what `--project` holds it to, the start question and the start notice
say it beside the folder's own that it is read in place of, and the run keeps
it for the legs after."""
import io
import json
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.clients.claude_code import notice
from agentweft.mcp import server
from agentweft.runner import door, manifest, state

from test_mcp_front import home  # noqa: F401
from test_run_offer import resolved  # noqa: F401

NL = chr(10)
NEVER = "project: {name: web}" + NL + "commits: never" + NL
OWN = "project: {name: the-places-own}" + NL


@pytest.fixture
def place(tmp_path, monkeypatch):
    where = tmp_path / "place"
    where.mkdir()
    monkeypatch.setattr(server, "operator_mcp", lambda: {
        "flows": ["f"], "places": [str(where)]})
    return where


@pytest.fixture
def field(tmp_path):
    path = tmp_path / "my projects" / "web.yml"
    path.parent.mkdir()
    path.write_text(NEVER, encoding="utf-8")
    return path


@pytest.fixture
def started(monkeypatch):
    calls = []
    monkeypatch.setattr(door, "start", lambda flow, **kw: calls.append(kw)
                        or {"run": "r-1", "pid": 1})
    monkeypatch.setattr(server, "waited", lambda run, until=None: None)
    return calls


def start(place, **more):
    return server.run_start(dict({"flow": "f", "task": "x",
                                  "place": str(place)}, **more), {}, False)


def test_the_named_file_goes_to_the_leg_as_the_flag(place, field, started):
    inside = place / "web.yml"
    inside.write_text(NEVER, encoding="utf-8")
    start(place, project=str(inside))
    assert started[0]["args"] == ["--project", str(inside.resolve())]


def test_with_none_named_the_leg_is_started_as_before(place, started):
    start(place)
    assert not started[0].get("args")


@pytest.mark.parametrize("said, wants", [
    ("web.yml", "full path"), ("", "project is the full path"),
    (3, "project is the full path"), (["x"], "project is the full path"),
    ("C:/web \ud800.yml", "UTF-8 cannot hold"),
    ("/web \ud800.yml", "UTF-8 cannot hold")])
def test_a_file_not_named_by_its_full_path_is_refused(place, started, said,
                                                      wants):
    got = start(place, project=said)
    assert got["isError"] and wants in got["content"][0]["text"]
    assert started == []


def test_a_file_the_flag_refuses_is_refused_here(place, field, started):
    for path, text, wants in (
            (field.parent / "nope.yml", None, "is not a file"),
            (field.parent, None, "is not a file"),
            (field, "sweets: many" + NL, "sweets")):
        if text:
            path.write_text(NEVER + text, encoding="utf-8")
        for call in (start(place, project=str(path)),
                     server.run_offer({"flow": "f", "task": "x", "files": [],
                                       "place": str(place),
                                       "project": str(path)}, {}, False)):
            assert call["isError"] and wants in call["content"][0]["text"]
    assert started == []


@pytest.mark.parametrize("path", ["\\\\host.example\\share\\web.yml",
                                  "//host.example/share/web.yml"])
def test_a_file_on_a_share_no_allowed_folder_is_on_is_refused_unopened(
        place, started, resolved, path):  # noqa: F811
    got = start(place, project=path)
    assert got["isError"] and "share" in got["content"][0]["text"]
    assert not [p for p in resolved if "host.example" in p]


def noticed(place, **more):
    out = io.BytesIO()
    notice.starting([], io.BytesIO(json.dumps({
        "session_id": "s-1", "tool_input": dict(
            {"flow": "f", "place": str(place)}, **more)}).encode()), out)
    said = out.getvalue()
    return json.loads(said)["systemMessage"] if said else ""


@pytest.mark.parametrize("task", ["paint it red", "word " * 2000, None],
                         ids=["short", "cut", "none"])
def test_the_start_notice_names_both_files_before_the_run_begins(
        place, field, tmp_path, monkeypatch, task):
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")
    more = {} if task is None else {"task": task}
    said = noticed(place, project=str(field), **more)
    assert str(field) in said
    assert str(place / "orchestrate" / "project.yml") in said
    assert "session's model" in said
    assert "project" not in noticed(place, **more)


def test_the_start_question_names_both_files(place, monkeypatch):
    monkeypatch.setattr(server, "size_line", lambda files, place: "small")

    def asked(**more):
        got = server.run_offer(dict(
            {"flow": "f", "task": "paint it red", "files": [],
             "place": str(place)}, **more), {}, False)
        return got["structuredContent"]["question"]

    own = place / "orchestrate" / "project.yml"
    plain = asked()
    field = place / "web.yml"
    field.write_text(NEVER, encoding="utf-8")
    said = asked(project=str(field))
    line = "project file: " + str(field.resolve())
    assert said == plain.replace("small" + NL, "small" + NL + line + ", and "
                                 + str(own) + " is not there" + NL)
    own.parent.mkdir()
    own.write_text(OWN, encoding="utf-8")
    assert line + ", in place of " + str(own) + NL in asked(
        project=str(field))
    assert asked() == plain, "the folder's own is read as before, unsaid"


def test_a_run_started_so_keeps_the_file_for_the_leg_an_answer_starts(
        home, field):  # noqa: F811
    tmp_path, said, open_ = home
    own = tmp_path / "place" / "orchestrate" / "project.yml"
    own.parent.mkdir()
    own.write_text(OWN, encoding="utf-8")
    c = open_()
    run = c.call("run_start", flow="f", task="x", project=str(field),
                 place=str(tmp_path / "place"))["taskId"]
    c.poll(run, ("input_required",))
    record = manifest.load(state.RUNS / run)
    assert record.data["project"] == str(field.resolve())
    assert (state.RUNS / run / "project.yml").read_text(
        encoding="utf-8") == NEVER
    said.write_text("done b" + NL, encoding="utf-8")
    field.unlink()
    [q] = door.status(run)["questions"]
    got = c.call("run_answer", run=run, question=q["id"], text="red")
    assert not got["isError"], got
    c.poll(run, ("completed",))
    leg = door.status(run)["leg"]
    assert leg != run
    assert (state.RUNS / leg / "project.yml").read_text(
        encoding="utf-8") == NEVER


def test_both_tools_take_it_and_neither_needs_it():
    for tool in server.tools():
        if tool["name"] in ("run_start", "run_offer"):
            schema = tool["inputSchema"]
            assert schema["properties"]["project"]["type"] == "string"
            assert "project" not in schema["required"]


def test_the_skill_says_whose_word_the_file_is():
    from test_supervisor_skill import item

    three, five = (" ".join(item(n).split()) for n in (3, 5))
    assert "`run_offer(flow, task, place, files, project)`" in three
    assert "only when the operator named it" in three
    assert "`run_start(flow, task, place, project)`" in five
