"""the plugin's guard over the states a run is in: it holds a place's write
tools while a run there works and while it waits on a question, lets them
go once the run is stopped, failed, cancelled or completed, always lets
agentweft's own tools (under the bare and the plugin's server name), the
task controls and the lane's shell lines, typed exactly, through, refuses a
shell line holding an answer's words in any folder, and names a run by the
id its first leg took. no process is started here."""
import inspect
import io
import json
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.mcp import guard, server
from agentweft.runner import door, manifest, stops

PLUGIN = Path(server.__file__).resolve().parents[1] / "integrations" / \
    "claude-code"


def plugin_prefixes():
    name = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(
        encoding="utf-8"))["name"]
    [key] = json.loads((PLUGIN / ".mcp.json").read_text(
        encoding="utf-8"))["mcpServers"]
    return ["mcp__" + key + "__", "mcp__plugin_" + name + "_" + key + "__"]


def record(runs, leg, place, origin=None, resumes=None):
    out = manifest.Manifest.new(runs / leg, leg, "f", "f", ["a.md"],
                                ("d", {}), workdir=str(place), origin=origin,
                                resumes=resumes)
    out.save()
    return out


def ended(rec, how):
    if how == "input_required":
        rec.data["state"] = manifest.STOPPED
        rec.data["stopped"] = {"step": "a.md", "cause": stops.PARKED,
                               "why": "asks"}
    elif how == "failed":
        rec.data["state"] = manifest.STOPPED
        rec.data["stopped"] = {"step": "a.md", "cause": stops.GATE,
                               "why": "red"}
    elif how == "cancelled":
        rec.data["state"] = manifest.STOPPED
        rec.data["stopped"] = {"step": "a.md", "cause": stops.INTERRUPT,
                               "why": "cancelled by operator:cli"}
        rec.data["cancelled"] = {"by": "operator:cli", "proof": "leg-exit"}
    elif how == "completed":
        rec.data["state"] = manifest.FINISHED
    rec.save()


@pytest.fixture
def at(tmp_path, monkeypatch):
    runs = tmp_path / "runs"
    monkeypatch.setattr(door.state, "RUNS", runs)
    place = tmp_path / "place"
    place.mkdir()
    (place / "calc.py").write_text("x = 1\n", encoding="utf-8")
    other = tmp_path / "other"
    other.mkdir()
    return runs, place, other


def guarded(call):
    err = io.StringIO()
    code = guard.main(stdin=io.StringIO(json.dumps(call)), stderr=err)
    return code, err.getvalue()


def edit(place, cwd=None):
    return guarded({"tool_name": "Edit", "cwd": str(cwd or place),
                    "tool_input": {"file_path": str(place / "calc.py")}})


def shell(place, command, cwd=None):
    return guarded({"tool_name": "Bash", "cwd": str(cwd or place),
                    "tool_input": {"command": command}})


@pytest.mark.parametrize("verb", ["run_wait", "run_cancel", "run_answer",
                                  "run_start"])
@pytest.mark.parametrize("form", [0, 1])
def test_agentweft_s_own_tools_pass_under_either_server_name(at, verb, form):
    runs, place, _ = at
    record(runs, "f-1", place)
    tool = plugin_prefixes()[form] + verb
    code, said = guarded({"tool_name": tool, "cwd": str(place),
                          "tool_input": {"run": "f-1"}})
    assert (code, said) == (0, ""), tool


def test_the_plugin_name_is_the_one_claude_code_gives_its_tools():
    assert "mcp__plugin_agentweft_agentweft__" in plugin_prefixes()
    assert sorted(guard.OWN) == sorted(plugin_prefixes())


@pytest.mark.parametrize("tool", ["mcp__other__run_wait",
                                  "mcp__plugin_other_agentweft__run_wait",
                                  "mcp__agentweftx__run_wait"])
def test_another_server_s_tool_of_the_same_name_is_still_held(at, tool):
    runs, place, _ = at
    record(runs, "f-1", place)
    code, said = guarded({"tool_name": tool, "cwd": str(place),
                          "tool_input": {"run": "f-1"}})
    assert code == guard.REFUSE, tool


@pytest.mark.parametrize("tool", ["TaskStop", "TaskOutput"])
def test_the_task_controls_pass(at, tool):
    runs, place, _ = at
    record(runs, "f-1", place)
    code, said = guarded({"tool_name": tool, "cwd": str(place),
                          "tool_input": {"task_id": "f-1"}})
    assert (code, said) == (0, "")


# tool names as Claude Code 2.1.337 gives them (its tools reference, and the
# names in the installed binary); none of them writes a file
SESSION_TOOLS = [
    ("Skill", {"skill": "agentweft:agentweft", "args": "status"}),
    ("AskUserQuestion", {"questions": [{
        "question": "Which one?", "header": "pick", "multiSelect": False,
        "options": [{"label": "a", "description": "the first"},
                    {"label": "b", "description": "the second"}]}]}),
    ("TaskCreate", {"subject": "follow the run", "description": "wait"}),
    ("TaskUpdate", {"taskId": "1", "status": "completed"}),
    ("TaskList", {}), ("TaskGet", {"taskId": "1"}),
    ("ListMcpResourcesTool", {"server": "agentweft"}),
    ("ReadMcpResourceTool", {"server": "agentweft",
                             "uri": "flows://run/f-1"}),
    ("LSP", {"operation": "hover", "line": 1, "character": 1}),
    ("CronList", {}), ("ListAgents", {}),
    ("WaitForMcpServers", {"servers": ["agentweft"]})]


@pytest.mark.parametrize("how", ["working", "input_required"])
@pytest.mark.parametrize("tool,given", SESSION_TOOLS,
                         ids=[t for t, _ in SESSION_TOOLS])
def test_a_tool_that_writes_no_file_passes_in_a_held_place(at, tool, given,
                                                           how):
    runs, place, _ = at
    held_as(runs, place, how)
    given = dict(given)
    if tool == "LSP":
        given["filePath"] = str(place / "calc.py")
    code, said = guarded({"tool_name": tool, "cwd": str(place),
                          "tool_input": given})
    assert (code, said) == (0, ""), tool


@pytest.mark.parametrize("tool", ["Agent", "Workflow", "Monitor",
                                  "CronCreate", "EnterWorktree",
                                  "NotebookEdit", "MultiEdit"])
def test_a_tool_that_may_write_or_start_work_is_still_held(at, tool):
    runs, place, _ = at
    held_as(runs, place, "input_required")
    code, _ = guarded({"tool_name": tool, "cwd": str(place),
                       "tool_input": {"prompt": "x"}})
    assert code == guard.REFUSE, tool


@pytest.mark.parametrize("skill", ["agentweft:agentweft", "agentweft:run"])
def test_agentweft_s_own_skill_passes_in_a_held_place(at, skill):
    runs, place, _ = at
    held_as(runs, place, "input_required")
    code, said = guarded({"tool_name": "Skill", "cwd": str(place),
                          "tool_input": {"skill": skill}})
    assert (code, said) == (0, ""), skill


# a skill's injected shell lines run as it loads, before any PreToolUse hook
@pytest.mark.parametrize("given", [
    {"skill": "deploy"}, {"skill": "other:agentweft"},
    {"skill": "agentweft"}, {"skill": "agentweftx:run"},
    {"skill": "agentweft:x"}, {"skill": "agentweft::run"},
    {"skill": "agentweft:run:x"}, {"skill": "agentweft:run "},
    {"skill": "Agentweft:run"}, {"skill": "agentweft:../run"},
    {"skill": ["agentweft:run"]}, {}, "agentweft:run"])
@pytest.mark.parametrize("how", ["working", "input_required"])
def test_another_skill_is_held(at, given, how):
    runs, place, _ = at
    held_as(runs, place, how)
    code, _ = guarded({"tool_name": "Skill", "cwd": str(place),
                       "tool_input": given})
    assert code == guard.REFUSE, given


def test_the_own_skills_are_the_plugin_s_skills_folder():
    folders = sorted(p.name for p in (PLUGIN / "skills").iterdir()
                     if (p / "SKILL.md").is_file())
    assert folders == ["agentweft", "run"]
    assert guard.own_skills() == {"agentweft:agentweft", "agentweft:run"}


def test_a_skill_is_named_by_its_frontmatter_else_its_folder(tmp_path,
                                                            monkeypatch):
    for folder, head in (("one", "---\nname: fancy\n---\n"),
                         ("two", "---\ndescription: d\n---\n"),
                         ("three", "no frontmatter\n")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "SKILL.md").write_text(head, encoding="utf-8")
    (tmp_path / "empty").mkdir()
    monkeypatch.setattr(guard, "SKILLS", tmp_path)
    assert guard.own_skills() == {"agentweft:fancy", "agentweft:two",
                                  "agentweft:three"}


def held_as(runs, place, how):
    rec = record(runs, "f-1", place)
    if how != "working":
        ended(rec, how)


GIT = "git --no-optional-locks "
SHELLS = ["Bash", "PowerShell"]
LANE_LINES = [
    "agentweft --help", "agentweft -h", "agentweft status",
    "agentweft status --json", "agentweft status f-1",
    "agentweft status f-1 --json", "agentweft questions f-1",
    "agentweft events f-1", "agentweft events f-1 --since 3",
    "agentweft list", "agentweft list --json", "agentweft doctor",
    "agentweft doctor --json", "agentweft cancel f-1",
    "agentweft answer f-1 --option go --relayed claude-code"]


def shell_as(tool, place, command, cwd=None):
    return guarded({"tool_name": tool, "cwd": str(cwd or place),
                    "tool_input": {"command": command}})


@pytest.mark.parametrize("tool", SHELLS)
@pytest.mark.parametrize("how", ["working", "input_required"])
@pytest.mark.parametrize("command", LANE_LINES)
def test_a_lane_line_in_a_held_place_passes(at, command, how, tool):
    runs, place, _ = at
    held_as(runs, place, how)
    code, said = shell_as(tool, place, command)
    assert (code, said) == (0, ""), command


def test_the_lane_spells_its_classes_out_in_ascii():
    for pattern in guard.LANE:
        assert not re.search(r"\\[wdsWDSbB]", pattern.pattern), \
            pattern.pattern
        assert pattern.pattern.isascii()
    assert guard.RELAYED in guard.LANE


def test_the_relayed_form_takes_the_flags_the_answer_command_reads():
    from agentweft.runner import doorcli

    read = inspect.getsource(doorcli.cmd_answer)
    for flag in re.findall(r"--[a-z]+", guard.RELAYED.pattern):
        assert 'value("' + flag + '")' in read, flag


@pytest.mark.parametrize("tool", SHELLS)
@pytest.mark.parametrize("how", ["working", "input_required"])
@pytest.mark.parametrize("command", [
    "agentweft size calc.py", "agentweft.exe status f-1",
    GIT + "status", GIT + "log --oneline -3", GIT + "diff",
    GIT + "diff -- calc.py", GIT + "show HEAD", GIT + "rev-parse HEAD",
    GIT + "branch", GIT + "branch --show-current", "ls", "ls -la", "dir",
    "pwd", "cat calc.py", "type calc.py", "Get-Content calc.py",
    "Get-ChildItem", "cat.exe calc.py", GIT + "log | cat",
    "cat calc.py | Get-Content",
    "/opt/bin/cat calc.py",
    "cat a#b | rm calc.py", "cat a#b | agentweft answer f-1 --option yes",
    "cat a#b | agentweft fix-with-test --task x",
    GIT + "diff --src-prefix=a#b --output=calc.py",
    GIT + "diff --out\\put=calc.py", GIT + "diff -\\-output=calc.py",
    GIT + 'diff a\\" --output=calc.py \\"',
    'cat a\\" | agentweft answer f-1 --option yes \\"',
    GIT + "diff \u2018--output=calc.py\u2019",
    GIT + "diff x\u00a0--output=calc.py",
    GIT + "diff 'a\" --output=calc.py \"b'", GIT + "diff *",
    GIT + "diff --% %X%",
    "agentweft status f-1 ", " agentweft status f-1",
    "agentweft  status f-1", "agentweft status f-1\n",
    "agentweft status f-1\r", "agentweft status f-1\nrm calc.py",
    "agentweft status f-1 #x", "agentweft status -f",
    "agentweft status f-1;ls", "agentweft status f\u20101",
    "agentweft status \uff11", "AGENTWEFT status f-1",
    "agentweft events f-1 --since 3x", "agentweft cancel f-1 --all",
    "agentweft status f-1 | cat", "agentweft list --json | cat",
    "agentweft answer f-1 --option go --relayed claude-code --text x"])
def test_a_line_outside_the_lane_in_a_held_place_is_refused(
        at, command, how, tool):
    runs, place, _ = at
    held_as(runs, place, how)
    code, said = shell_as(tool, place, command)
    assert code == guard.REFUSE, command


@pytest.mark.parametrize("how", ["working", "input_required"])
def test_a_command_that_is_not_a_line_gets_no_lane(at, how):
    runs, place, _ = at
    held_as(runs, place, how)
    code, said = guarded({"tool_name": "Bash", "cwd": str(place),
                          "tool_input": {"command": ["agentweft", "status",
                                                     "f-1"]}})
    assert code == guard.REFUSE


@pytest.mark.parametrize("how", ["working", "input_required"])
@pytest.mark.parametrize("command", [
    "agentweft status f-1 > x.txt", "agentweft status f-1 >> x.txt",
    "echo > calc.py", "echo x", GIT + "log | tee x.txt", "rm calc.py",
    GIT + "branch new-one", GIT + "branch -D main", "git checkout -- calc.py",
    "git -c core.pager=less log", "git -C . status",
    GIT + "-c core.pager=less log", GIT + "-C . status",
    GIT + "diff --output=x.patch", "git commit -m x", "cat 'calc.py",
    "python -m pytest", "agentweft fix-with-test --task x",
    "agentweft resume f-1", "agentweft init --yes", "agentweft mcp",
    "agentweft answer f-1 --option go", "ls; rm calc.py",
    "cat $(rm calc.py)", "Get-ChildItem | Remove-Item",
    "FOO=1 " + GIT + "status",
    'cat "$(rm -f calc.py)"', 'cat "`rm calc.py`"',
    "ls calc.py | cat {Remove-Item calc.py}",
    'git log --format="$(touch x)"', GIT + 'log --format="$(touch x)"',
    'agentweft status "$(rm x)"',
    'cat "$(agentweft answer f-1 --option yes)"',
    "cat @(Remove-Item calc.py)", "cat <(rm calc.py)", "cat < calc.py",
    "cat calc.py >(rm calc.py)", "ls && cat calc.py", "ls || cat calc.py",
    "ls; cat calc.py", "ls & cat calc.py", "(cat calc.py)",
    "cat $HOME/calc.py",
    "git status", "git log", "git diff", "git show HEAD",
    GIT + "status && " + GIT + "diff",
    "/tmp/cat calc.py", "../cat calc.py", "./ls", ".\\ls",
    "/usr/bin/git --no-optional-locks status",
    "bin\\Get-Content.exe calc.py"])
def test_a_shell_line_that_may_write_or_answer_in_a_held_place_is_refused(
        at, command, how):
    runs, place, _ = at
    held_as(runs, place, how)
    code, said = shell(place, command)
    assert code == guard.REFUSE, command


@pytest.mark.parametrize("command", [
    'cat "$(agentweft answer f-1 --option yes)"',
    "cat `agentweft answer f-1 --option yes`",
    "& {agentweft answer f-1 --option go}",
    "Invoke-Command -ScriptBlock { agentweft answer f-1 --option go }",
    "cat @(agentweft answer f-1 --option go)",
    'eval "agentweft answer f-1 --option go"',
    'iex "agentweft mcp"',
    "agentweft an\\swer f-1 --option yes",
    "agentw\\eft answer f-1 --option yes", "agentweft m\\cp",
    "ls a#b; agentweft answer f-1 --option yes", "ls a#b && agentweft mcp",
    "agentweft " + chr(0x2018) + "answer" + chr(0x2019) + " f-1 --option yes",
    "agentweft an" + chr(0xad) + "swer f-1",
    "agentweft " + chr(0x212a) + "answer f-1",
    "agentweft an`swer f-1", "agentweft an^swer f-1",
    'agentweft "an"swer f-1', 'agent""weft answer f-1',
    "agentweft" + chr(0xa0) + "answer f-1", "agentweft\tanswer f-1",
    'agentweft fix-with-test --resume f-1 --ans""wer yes',
    "agentweft answer f-1 --option go --relayed codex; rm x",
    'agentweft answer f-1 --option go --relayed codex --text "x"',
    "agentweft answer f-1 --option go --relayed",
    "agentweft answer f-1 --option go --relayed codex\n",
    "AGENTWEFT ANSWER f-1 --option go --relayed codex",
    "python run.py answer f-1 --option go --relayed codex",
    "agentweft.exe mcp < req.json", "python -m tools.mcp_server",
    'python -c "from agentweft.mcp import server; server.serve()"',
    "echo agentweft answers questions"])
@pytest.mark.parametrize("tool", SHELLS)
def test_an_answer_in_the_line_s_text_is_refused_in_any_folder(
        at, command, tool):
    _, _, other = at
    code, said = shell_as(tool, other, command)
    assert code == guard.REFUSE, command
    assert "operator's to answer" in said
    assert "run_answer" in said and "agentweft questions <run>" in said


@pytest.mark.parametrize("command", ["agentweft answer f-1 --option yes",
                                     "agentweft mcp"])
def test_an_answer_through_any_tool_that_runs_a_line_is_refused(at, command):
    _, _, other = at
    code, said = guarded({"tool_name": "Monitor", "cwd": str(other),
                          "tool_input": {"command": command,
                                         "description": "x",
                                         "timeout_ms": 1000}})
    assert code == guard.REFUSE, command
    assert "operator's to answer" in said


@pytest.mark.parametrize("command", LANE_LINES + [
    "agentweft answer f-1 --option go --relayed codex",
    "git log --grep agentweft", "python -m pytest tests/test_agentweft.py",
    "agentweft list --json | python -c \"import json, sys;"
    " print({r['run'] for r in json.load(sys.stdin)})\"",
    "agentweft list --json | python -c \"import json, sys;"
    " print(len(json.load(sys.stdin)))\"",
    "agentweft size calc.py --json",
    "agentweft fix-with-test --task-file t.md --output-format json",
    'agentweft status "$RUN"'])
def test_a_line_that_answers_nothing_is_not_taken_for_an_answer(at, command):
    runs, place, other = at
    record(runs, "f-1", place)
    code, said = shell(other, command)
    assert (code, said) == (0, ""), command


@pytest.mark.parametrize("how,refused", [
    ("working", True), ("input_required", True), ("completed", False),
    ("cancelled", False), ("failed", False)])
def test_edits_are_held_while_a_run_works_or_waits_and_let_go_after(
        at, how, refused):
    runs, place, other = at
    rec = record(runs, "f-1", place)
    if how != "working":
        ended(rec, how)
    code, said = edit(place)
    assert (code == guard.REFUSE) is refused, (how, said)
    code, said = edit(place, cwd=other)
    assert (code == guard.REFUSE) is refused, (how, said)
    code, said = shell(place, "rm " + str(place / "calc.py"), cwd=other)
    assert (code == guard.REFUSE) is refused, (how, said)
    if refused:
        assert "f-1" in said


def test_a_waiting_run_s_refusal_says_relay_or_cancel(at):
    runs, place, _ = at
    ended(record(runs, "f-1", place), "input_required")
    code, said = edit(place)
    assert code == guard.REFUSE
    assert "waiting on a question" in said
    assert "relay the operator's answer with run_answer" in said
    assert "answer it" not in said and "run_cancel" in said
    assert "run_wait" not in said


@pytest.mark.parametrize("how", ["working", "input_required"])
@pytest.mark.parametrize("tool", ["Bash", "Edit"])
def test_a_refusal_in_a_held_place_says_how_to_read_and_what_passes(
        at, how, tool):
    runs, place, _ = at
    held_as(runs, place, how)
    if tool == "Edit":
        code, said = edit(place)
    else:
        code, said = shell(place, "cat calc.py")
    assert code == guard.REFUSE
    assert "Read, Glob or Grep" in said
    assert "agentweft status f-1" in said and "agentweft events f-1" in said


def test_a_budget_park_s_refusal_names_its_cause(at):
    runs, place, _ = at
    rec = record(runs, "f-1", place)
    rec.data["state"] = manifest.STOPPED
    rec.data["stopped"] = {"step": "a.md", "cause": stops.BUDGET, "why": ""}
    rec.save()
    code, said = edit(place)
    assert code == guard.REFUSE
    assert "waiting on a raise of its spend cap" in said, said
    assert "question" not in said
    assert "run_answer" in said and "run_cancel f-1" in said


def test_a_working_run_s_refusal_says_wait_or_cancel(at):
    runs, place, _ = at
    record(runs, "f-1", place)
    code, said = edit(place)
    assert code == guard.REFUSE
    assert "run_wait f-1" in said and "run_cancel f-1" in said


def test_an_older_leg_that_parked_does_not_hold_once_the_run_completed(at):
    runs, place, _ = at
    ended(record(runs, "f-1", place), "input_required")
    ended(record(runs, "f-2", place, origin="f-1", resumes="f-1"),
          "completed")
    code, said = edit(place)
    assert (code, said) == (0, "")


def test_a_second_leg_s_hold_is_named_by_the_run_id(at):
    runs, place, _ = at
    ended(record(runs, "f-1", place), "input_required")
    record(runs, "f-2", place, origin="f-1", resumes="f-1")
    door.hold(place, "f-2", os.getpid())
    code, said = edit(place)
    assert code == guard.REFUSE
    assert "run f-1 " in said and "(leg f-2)" in said


def test_a_hold_taken_before_the_leg_wrote_its_folder_names_the_run(at):
    runs, place, _ = at
    ended(record(runs, "f-1", place), "input_required")
    door.kept("f-2").parent.mkdir(parents=True, exist_ok=True)
    door.write_leg("f-2", {"pid": os.getpid(),
                           "argv": ["f", "--resume", "f-1"]})
    door.hold(place, "f-2", os.getpid())
    code, said = edit(place)
    assert code == guard.REFUSE
    assert "run f-1 " in said and "(leg f-2)" in said


def test_the_next_leg_s_hold_carries_the_run_id(at, monkeypatch):
    runs, place, _ = at
    ended(record(runs, "f-1", place), "input_required")
    monkeypatch.setattr(door, "spawn", lambda *a, **k: os.getpid())
    monkeypatch.setattr(door, "swept", lambda leg: True)
    found = {"run": "f-1", "flow": "f"}
    got = door.next_leg("f-1", found, [], {}, True)
    data = json.loads(door.hold_path(place).read_text(encoding="utf-8"))
    assert (data["run"], data["origin"]) == (got["leg"], "f-1")
    code, said = edit(place)
    assert "run f-1 " in said and "(leg " + got["leg"] + ")" in said


def test_the_first_leg_s_hold_names_the_run_alone(at):
    runs, place, _ = at
    record(runs, "f-1", place)
    door.hold(place, "f-1", os.getpid())
    code, said = edit(place)
    assert code == guard.REFUSE
    assert "run f-1 " in said and "(leg" not in said


def test_holds_reads_working_and_waiting_runs_only(at):
    runs, place, other = at
    record(runs, "f-1", place)
    ended(record(runs, "g-1", other), "input_required")
    third = place.parent / "third"
    third.mkdir()
    ended(record(runs, "h-1", third), "completed")
    got = door.holds()
    assert got == {place.resolve(): ("f-1", "working"),
                   other.resolve(): ("g-1", "input_required")}


def test_a_guard_whose_reader_breaks_still_refuses_a_write(at, monkeypatch):
    _, place, other = at
    monkeypatch.setattr(door, "holds", lambda: 1 / 0)
    code, said = edit(other)
    assert code == guard.REFUSE and "could not" in said
