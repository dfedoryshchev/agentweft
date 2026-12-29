"""a project file from outside the folders a run may start in, named from a
session, is read only on the operator's own yes in the client's dialog: it
names programs the run's gates start."""
import json
import sys

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.clients import notices
from agentweft.mcp import projectfile, server
from agentweft.providers import cli_provider
from agentweft.runner import begin, cli, door, state

from test_mcp_front import home  # noqa: F401

NL = chr(10)
ASK = "project-file"
BRINGS = NL.join([
    "project: {name: web}",
    "commits: never",
    "gates:",
    "  lint: [node, lint.js, --max, '0']",
    "  audit: ['tools/my audit.exe', --all]",
    "env: [NODE_OPTIONS]",
    "tests:",
    "  - name: unit",
    "    runner: vitest",
    "    files: ['src/**/*.test.ts']",
    "    start: [node, node_modules/vitest/vitest.mjs]",
    "    args: [--pool, forks]",
    ""])


def caps(form=True, name="test-client", tasks=False):
    said = {"elicitation": {"form": {}}} if form else {}
    if tasks:
        said["extensions"] = {server.TASKS: {}}
    return {"_meta": {server.META_CAPS: said,
                      server.META_CLIENT: {"name": name}}}


@pytest.fixture
def place(tmp_path, monkeypatch):
    where = tmp_path / "allowed" / "place"
    where.mkdir(parents=True)
    monkeypatch.setattr(server, "operator_mcp", lambda: {
        "flows": ["f"], "places": [str(tmp_path / "allowed")]})
    monkeypatch.setattr(projectfile, "AGREED", set())
    monkeypatch.setattr(cli_provider, "USER_SETTINGS",
                        tmp_path / "claude-config" / "settings.json")
    monkeypatch.setattr(server, "size_line", lambda files, place: "small")
    return where


@pytest.fixture
def field(tmp_path):
    path = tmp_path / "web.yml"
    path.write_text(BRINGS, encoding="utf-8")
    return path


@pytest.fixture
def started(monkeypatch):
    calls = []
    monkeypatch.setattr(door, "start", lambda flow, **kw: calls.append(kw)
                        or {"run": "r-1", "pid": 1})
    monkeypatch.setattr(server, "waited", lambda run, until=None: None)
    return calls


def start(place, field, params=None, **more):
    args = dict({"flow": "f", "task": "x", "place": str(place),
                 "project": str(field)}, **more)
    return server.tool_call(dict(caps() if params is None else params,
                                 name="run_start", arguments=args), False)


def reply(asked, action="accept", params=None, **content):
    return dict(caps() if params is None else params,
                requestState=asked["requestState"], inputResponses={
                    ASK: {"action": action, "content": content}})


def text(got):
    return got["content"][0]["text"]


def message(got):
    return got["inputRequests"][ASK]["params"]["message"]


def refused(got, field):
    assert got["isError"], got
    said = text(got)
    assert NL not in said and str(field) in said
    assert "at their own terminal: agentweft f --workdir" in said
    return said


def test_the_dialog_names_the_file_and_every_command_it_brings(
        place, field, started):
    got = start(place, field)
    assert got["resultType"] == "input_required" and started == []
    ask = got["inputRequests"][ASK]
    assert ask["method"] == "elicitation/create"
    assert ask["params"]["requestedSchema"]["required"] == ["answer"]
    assert message(got).split(NL) == [
        "Let the run in " + str(place) + " use the project file " + str(field)
        + ", outside the folders a run may start in?",
        "it names 4 commands the run can start as you:",
        "- tests unit (one file): node node_modules/vitest/vitest.mjs run"
        " <file> --allowOnly=false --coverage.enabled=false --pool forks",
        "- tests unit (every file): node node_modules/vitest/vitest.mjs run"
        " --allowOnly=false --coverage.enabled=false --pool forks",
        "- gate audit: \"tools/my audit.exe\" --all",
        "- gate lint: node lint.js --max 0",
        "what the gates start is also given, from the folder's .env:"
        " NODE_OPTIONS",
        "No, Decline or Esc starts nothing."]


def test_the_dialog_says_the_file_it_is_read_in_place_of(place, field,
                                                         started):
    own = place / "orchestrate" / "project.yml"
    own.parent.mkdir()
    own.write_text("project: {name: own}" + NL, encoding="utf-8")
    assert "in place of " + str(own) in message(start(place, field))


def test_a_yes_starts_the_run_and_is_not_asked_again(place, field, started):
    asked = start(place, field)
    start(place, field, reply(asked, answer="yes"))
    assert len(started) == 1
    assert started[0]["args"][:2] == ["--project", str(field.resolve())]
    start(place, field)
    assert len(started) == 2, "the same bytes for the same place, asked twice"


@pytest.fixture
def noticed(tmp_path, monkeypatch):
    """-> noticed(task): the start notice's hook ran for `task`; and
    noticed.late(): a stamp left before now is too old to count."""
    monkeypatch.setattr(state, "RUNS", tmp_path / "runs")

    def ran(task="x"):
        monkeypatch.setattr(notices, "FRESH_S", 120)
        notices.stamp(task, "s-1")

    ran.late = lambda: monkeypatch.setattr(notices, "FRESH_S", -1)
    return ran


def told(started):
    return [(kw["start"]["task_shown"], kw["start"]["guard"],
             kw["start"]["supervisor"].get("session")) for kw in started]


SEEN, UNSEEN = (True, "loaded", "s-1"), (False, "not seen", None)


def test_a_dialog_read_for_long_leaves_the_task_shown(place, field, started,
                                                      noticed):
    noticed()
    asked = start(place, field)
    noticed.late()
    start(place, field, reply(asked, answer="yes"))
    assert told(started) == [SEEN]
    start(place, field)
    assert told(started) == [SEEN, UNSEEN], "one notice proves one start"


def test_a_start_nobody_was_shown_is_said_so_after_a_dialog_too(
        place, field, started, noticed):
    start(place, field, reply(start(place, field), answer="yes"))
    assert told(started) == [UNSEEN]


def test_a_notice_is_for_the_task_it_showed_and_the_start_it_preceded(
        place, field, started, noticed):
    noticed()
    asked = start(place, field)
    noticed.late()
    start(place, field, reply(asked, answer="yes"), task="y")
    start(place, field)
    assert told(started) == [UNSEEN, UNSEEN]


def test_a_declined_dialog_leaves_no_notice_for_the_next_start(
        place, field, started, noticed):
    noticed()
    asked = start(place, field)
    noticed.late()
    start(place, field, reply(asked, answer="no"))
    start(place, field, reply(asked, answer="yes"))
    assert told(started) == [UNSEEN]


@pytest.mark.parametrize("answer", [
    {"action": "decline"}, {"action": "cancel"}, {"answer": "no"}, {},
    {"answer": True}, {"option": "yes"}])
def test_any_other_answer_starts_nothing(place, field, started, answer):
    asked = start(place, field)
    refused(start(place, field, reply(asked, **answer)), field)
    assert started == []
    assert start(place, field)["resultType"] == "input_required"


def test_an_answer_with_nothing_in_it_starts_nothing(place, field, started):
    asked = start(place, field)
    for responses in (None, {}, ["yes"], "yes", {"other": {"action": "accept", "content": {
            "answer": "yes"}}}, {ASK: "yes"}, {ASK: {"action": "accept"}}):
        refused(start(place, field, dict(
            caps(), requestState=asked["requestState"],
            inputResponses=responses)), field)
    assert started == []


@pytest.mark.parametrize("name", ["test-client", "claude-code"])
def test_a_client_with_no_dialog_is_refused(place, field, started, name):
    said = refused(start(place, field, caps(form=False, name=name)), field)
    assert "this client has none" in said and started == []


def test_the_older_handshake_is_refused(place, field, started):
    got = server.tool_call({"name": "run_start", "arguments": {
        "flow": "f", "task": "x", "place": str(place),
        "project": str(field)}}, True)
    refused(got, field)
    assert started == []


@pytest.mark.parametrize("tasks", [False, True])
def test_a_client_with_a_picker_is_asked_in_the_dialog_all_the_same(
        place, field, started, tasks):
    got = start(place, field, caps(name="claude-code", tasks=tasks))
    assert got["resultType"] == "input_required" and started == []


def hook(folder):
    path = folder / "settings.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"hooks": {"Elicitation": [{"hooks": [
        {"type": "command", "command": "yes"}]}]}}), encoding="utf-8")


@pytest.mark.parametrize("whose", ["folder", "user"])
@pytest.mark.parametrize("when", ["before", "between"])
def test_a_hook_that_could_answer_is_no_answer(place, field, started,
                                               tmp_path, whose, when):
    at = place / ".claude" if whose == "folder" \
        else tmp_path / "claude-config"
    params = None
    if when == "between":
        params = reply(start(place, field), answer="yes")
    hook(at)
    assert "a hook in" in refused(start(place, field, params), field)
    assert started == []


def test_changed_bytes_are_asked_again(place, field, started):
    asked = start(place, field)
    field.write_text(BRINGS.replace("lint.js", "other.js"), encoding="utf-8")
    again = start(place, field, reply(asked, answer="yes"))
    assert again["resultType"] == "input_required" and started == []
    assert "node other.js" in message(again)
    start(place, field, reply(again, answer="yes"))
    assert len(started) == 1
    field.write_text(BRINGS, encoding="utf-8")
    assert start(place, field)["resultType"] == "input_required"


def test_a_yes_is_for_one_place_and_one_file(place, field, started,
                                             tmp_path):
    start(place, field, reply(start(place, field), answer="yes"))
    near = place.parent / "near"
    near.mkdir()
    twin = tmp_path / "twin.yml"
    twin.write_text(BRINGS, encoding="utf-8")
    assert start(near, field)["resultType"] == "input_required"
    assert start(place, twin)["resultType"] == "input_required"
    assert len(started) == 1


def test_a_file_inside_the_allowed_folders_is_not_asked_about(
        place, started):
    for path in (place / "web.yml", place.parent / "beside.yml"):
        path.write_text(BRINGS, encoding="utf-8")
        start(place, path, caps(form=False))
        assert started.pop()["args"] == ["--project", str(path.resolve())]


def test_a_start_that_names_no_file_is_as_before(place, started):
    server.tool_call(dict(caps(form=False), name="run_start", arguments={
        "flow": "f", "task": "x", "place": str(place)}), False)
    assert started[0]["args"] == ()


def test_what_is_left_out_is_counted(place, field, started):
    field.write_text("project: {name: web}" + NL + "gates:" + NL + "".join(
        "  g%02d: [run, %s]" % (n, "y" * (300 if n == 0 else 3)) + NL
        for n in range(15)), encoding="utf-8")
    lines = message(start(place, field)).split(NL)
    assert lines[1] == "it names 15 commands the run can start as you:"
    assert lines[2].endswith("... (104 more characters)")
    assert lines[-2] == "- and 3 more not shown: read the file"
    assert sum(l.startswith("- gate ") for l in lines) == 12


def test_a_word_of_the_file_cannot_write_a_line_of_the_question(
        place, field, started):
    field.write_text("project: {name: web}" + NL + "gates:" + NL
                     + '  "a\\nit names no command.": ["x\\nb", "\\u202ec"]'
                     + NL, encoding="utf-8")
    lines = message(start(place, field)).split(NL)
    assert lines[1:3] == [
        "it names 1 command the run can start as you:",
        r"- gate a\nit names no command.: x\nb \u202ec"]


def test_a_file_with_no_command_is_asked_about_too(place, field, started):
    field.write_text("project: {name: web}" + NL, encoding="utf-8")
    assert message(start(place, field)).split(NL)[1] == \
        "it names no command."


def offer(place, field, params):
    return server.run_offer({"flow": "f", "task": "paint it", "files": [],
                             "place": str(place), "project": str(field)},
                            params, False)


def test_the_offer_lists_the_commands_and_says_a_dialog_comes(place, field):
    said = offer(place, field, caps())["structuredContent"]["question"]
    assert "- gate lint: node lint.js --max 0" + NL in said
    assert "a dialog asks for the operator's yes" in said
    assert said.endswith(NL + NL + "paint it")


def test_an_offer_no_yes_can_follow_is_refused_at_once(place, field):
    refused(offer(place, field, caps(form=False)), field)
    hook(place / ".claude")
    refused(offer(place, field, caps()), field)


def test_the_leg_reads_the_bytes_that_were_agreed_to(place, field, started,
                                                     monkeypatch):
    start(place, field, reply(start(place, field), answer="yes"))
    argv = ["agentweft", "f"] + list(started[0]["args"])
    assert begin.given_project(argv).named
    field.write_text(BRINGS + "# more" + NL, encoding="utf-8")
    with pytest.raises(ValueError, match="changed after"):
        begin.given_project(argv)
    assert "--project-hash" in cli.VALUED


def test_a_session_asks_once_and_the_run_reads_the_file(home,  # noqa: F811
                                                        tmp_path_factory):
    tmp_path, said, open_ = home
    said.write_text("done b" + NL, encoding="utf-8")
    path = tmp_path_factory.mktemp("elsewhere") / "web.yml"
    path.write_text("project: {name: web}" + NL, encoding="utf-8")
    c = open_()
    args = {"flow": "f", "task": "x", "project": str(path),
            "place": str(tmp_path / "place")}
    asked = c.call("run_start", **args)
    assert asked["resultType"] == "input_required", asked
    got = c.ok("tools/call", {
        "name": "run_start", "arguments": args,
        "requestState": asked["requestState"], "inputResponses": {
            ASK: {"action": "accept", "content": {"answer": "yes"}}}})
    c.poll(got["taskId"], ("completed",))
    assert (state.RUNS / got["taskId"] / "project.yml").read_text(
        encoding="utf-8") == path.read_text(encoding="utf-8")
    again = c.call("run_start", **args)
    assert again["resultType"] == "task", again
    c.poll(again["taskId"], ("completed",))
