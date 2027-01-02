"""the supervisor skill is thin text over programs: every command it names is
one `agentweft` takes and runs with --help at $0, every tool and argument it
names is one the server lists, and the programs it leans on say what it
claims they say: `list --json` each flow's promises and lead, `size` the
change's size and blast, a second run in one place refused."""
import io
import json
import re
import subprocess
import sys
from contextlib import redirect_stdout
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.mcp import guard, server
from agentweft.roles import names
from agentweft.runner import cli, door, prompts, sizing

REPO = Path(__file__).resolve().parent.parent
PLUGIN = REPO / "agentweft" / "integrations" / "claude-code"
SKILL = PLUGIN / "skills" / "agentweft" / "SKILL.md"
MCP_SUBS = ("guard", "ready", "hello", "starting")


def skill():
    return SKILL.read_text(encoding="utf-8").replace("\r\n", "\n")


def ran(argv, monkeypatch):
    monkeypatch.setattr(sys, "argv", list(argv))
    out = io.StringIO()
    with redirect_stdout(out):
        code = cli.entrypoint()
    return code, out.getvalue()


def commands(text):
    """-> every `agentweft ...` command the text names, as its words."""
    return [m.split() for m in re.findall(r"`(agentweft\s[^`]+)`", text)]


def wrong_commands(text, usage):
    """-> each command `text` names that agentweft does not take, or names
    with a flag its usage does not list."""
    out = []
    for words in commands(text):
        verb = words[1]
        if verb.startswith("<") or words[1:] in (["--help"], ["-h"]):
            continue
        if verb not in cli.COMMANDS:
            out.append(" ".join(words))
        elif verb == "mcp":
            if len(words) > 2 and words[2] not in MCP_SUBS:
                out.append(" ".join(words))
        elif "agentweft " + verb not in usage and "|" + verb not in usage:
            out.append(" ".join(words))
        else:
            out.extend(" ".join(words) for w in words
                       if w.startswith("--") and w not in usage)
    return out


def test_every_command_the_skill_names_is_one_agentweft_takes(monkeypatch):
    usage = ran(["agentweft", "--help"], monkeypatch)[1]
    assert commands(skill())
    assert wrong_commands(skill(), usage) == []
    assert wrong_commands("`agentweft sizes .` `agentweft list --jsn`"
                          " `agentweft mcp serve`", usage) == [
        "agentweft sizes .", "agentweft list --jsn", "agentweft mcp serve"]


def test_every_command_the_skill_names_runs_with_help_at_no_cost(
        monkeypatch):
    for words in commands(skill()):
        if words[1] == "mcp":
            continue
        argv = [w if not w.startswith("<") else "x" for w in words]
        code, out = ran(argv + ["--help"], monkeypatch)
        assert code == 0 and out.startswith("usage:"), words


def test_every_tool_and_argument_the_skill_names_is_one_the_server_lists():
    text = skill()
    tools = dict((t["name"], set(t["inputSchema"]["properties"]))
                 for t in server.tools())
    used = set(re.findall(r"`(run_[a-z]+)", text))
    assert used == set(tools)
    calls = re.findall(r"`(run_[a-z]+)\(([^)]*)\)`", text)
    assert calls
    for name, args in calls:
        for arg in (a.strip() for a in args.split(",") if a.strip()):
            assert arg in tools[name], (name, arg)


def test_the_skill_never_teaches_an_answer_or_a_pick_for_the_operator():
    text = skill()
    for line in text.split("\n"):
        low = line.lower()
        if "override:" in low or "you decide" in low:
            assert "never" in low, line
    flat = " ".join(text.split())
    said = [s for s in re.split(r"(?<=\.) ", flat)
            if "agentweft answer" in s or "agentweft mcp" in s
            or "--answer" in s]
    assert said
    for sentence in said:
        assert sentence.startswith("Never type "), sentence


def item(n):
    text = skill()
    return text[text.index("\n" + str(n) + ". "):
                text.index("\n" + str(n + 1) + ". ")]


def test_every_shell_line_item_9_teaches_passes_the_guard_s_lane():
    taught = re.findall(r"`(agentweft\s[^`]+)`", item(9))
    assert len(taught) >= 9
    during = re.findall(r"`(agentweft\s[^`]+)`", item(8))
    assert during
    for line in taught + during:
        typed = " ".join(line.split()).replace("<run>", "f-1").replace(
            "<n>", "3")
        assert guard.in_lane(typed), typed
        assert not guard.names_an_answer(typed), typed


ITEMS = (
    "Print nothing beside the picker: the question shows once, in the"
    " picker.",
    "Never answer a run's question yourself, never pick \"you decide\" or the"
    " `override` option for the operator, and never type an `override:` the"
    " operator did not write: relay only what the operator chose.",
    "the question is theirs alone. Answer only through `run_answer`. Never"
    " type `agentweft answer`, `--answer` or `agentweft mcp` in a shell: the"
    " guard refuses any shell line holding those words, in any folder.",
    "8. At the end (`completed`, `failed`, `cancelled`): print `show` once,"
    " as it is, every line and blank line, changing nothing and indenting"
    " nothing: the outcome line, what was done, what waits on the operator,"
    " what they must know, and the handoff's path. At an end the text under the result's"
    " first line is `show` itself, with no data around it: print it once,"
    " never a second time. An end that comes back to your own `run_cancel`,"
    " or to a `run_wait` that came back at once, is shown to the operator"
    " whole in that tool's box and nothing follows it: say nothing after it,"
    " neither `show` nor a line of your own, and never promise that more will"
    " come. An end that comes as a task's result is printed as"
    " above. A run that ended `failed` is a result like any other."
    " Nothing comes"
    " before it: no lead-in or summary line of your own. Add nothing of your"
    " own: no summary, no reading of how it went, no verdict, no list of"
    " what to do next other than item 11's one line. The head and the"
    " handoff are for agents: never print either, whole or in part, unless"
    " the operator asks for details; then Read the handoff file at the path"
    " `show` names and answer from it. The run's work is the run's: never"
    " call it yours (\"my fix\","
    " \"my change\"). For detail while a run works, `agentweft events <run>"
    " --since <n>` prints its events.",
    "9. While a run works or waits in a folder, the guard refuses every edit"
    " and shell line there except these, typed exactly, one per call, no"
    " pipe, no quotes but the path's own, nothing added: `agentweft status"
    " <run>`, `agentweft"
    " status <run> --json`, `agentweft questions <run>`, `agentweft events"
    " <run>`, `agentweft events <run> --since <n>`, `agentweft list --json`,"
    " `agentweft doctor --json`, `agentweft --help`, `agentweft cancel"
    " <run>`. Read files with Read, Glob and Grep, never `cat` or `ls`. Leave"
    " git until the run has ended. To follow it use `run_wait(run)`; to stop"
    " it, `run_cancel(run)`. Always name the run by the id `run_start`"
    " returned. When the guard refuses an edit, say so in one line, and"
    " never offer to cancel the run so that you can make the edit yourself.",
    "11. After a run ends, never offer to change the code yourself, even when"
    " the folder is free. If `show` names work left undone (left undone,"
    " tests left red), offer the flow that fits it, sized as in steps"
    " 3-4, in one line with nothing after it, and start nothing until the"
    " operator agrees.",
    "Uncommitted changes already in the folder are the start notice's to"
    " name: the start notice says they exist and that the run starts on top"
    " of them. Never say where they came from.",
    "The task may restate the operator's words but settles nothing they left"
    " open: a value, a behaviour or a case the operator never ruled stays"
    " open in the task for the run to ask about, never filled in by you from"
    " a guess or from an earlier line that was not their ruling.",
    "12. The `by` on an answer is the run's record of how the answer came, not"
    " a finding: never tell the operator a hook answered, and never ask the"
    " operator a run's question before the run asks it.")


def test_a_part_a_later_step_worked_after_is_no_reason_to_offer_a_run():
    said = " ".join(item(11).split())
    assert "whether the product code changed `after it`, is something for the" \
        " operator to look at, not a reason to offer a run" in said
    assert "Offer one only for a part whose line does not hold the words" \
        " `after it`, or for a test left red (its line reads `<test>: red`" \
        " or `<test>: error`) when `show` gives no `to carry on:` line: with that line the run" \
        " itself is what goes on, and a new one pays for its finished steps" \
        " again." in said


def test_item_6_says_a_followed_run_comes_back_as_one_line():
    six = " ".join(item(6).split())
    assert ("A run still working that this session already follows comes"
            " back as one line saying it works: say that line and end your"
            " turn; its question or its end still comes back by itself.") in six


def test_item_7_asks_a_refused_words_question_again_in_words():
    seven = " ".join(item(7).split())
    assert ("When it refuses an answer to an `ask.words`, say why in one line"
            " and print the same `ask.words.say` again.") in seven


def test_item_7_asks_every_part_in_one_call_and_answers_them_in_one():
    seven = " ".join(item(7).split())
    assert "call AskUserQuestion once, with one question per entry of" \
        " `ask.pickers`, in their order, each built as above; never cut it" \
        " to the first part." in seven
    assert "`run_answer(run, question, parts)`" in seven


def test_item_7_prints_a_words_question_as_given_and_never_owns_its_lean():
    seven = " ".join(item(7).split())
    assert "print `ask.words.say` as it is, every line, and end your turn;" \
        " send the operator's next message as `picked`." in seven
    assert "never recommend an answer as your own" in seven
    assert "ask.words.question` as one line" not in seven


def test_item_7_prints_the_follow_up_lines_last_and_whole():
    seven = " ".join(item(7).split())
    assert ("key of `ask.picker.then_words`, print what it holds as it is,"
            " every line, with nothing of your own before or after it, and"
            " end your turn") in seven


def test_item_7_asks_the_picker_as_given_with_no_wording_of_its_own():
    from agentweft.clients.claude_code import ask
    from agentweft.runner import question, ruling

    seven = " ".join(item(7).split())
    for name in ("`ask.picker`", "`ask.picker.then_words`",
                 "`run_answer(run, question, picked, words)`"):
        assert name in seven, name
    assert "ask.show" not in seven
    labels = [label for label, _ in question.LABELS.values()
              if " " in label] + [ruling.CLOSE] + list(ask.PLAIN.values())
    for label in labels + list(ask.THEN.values()):
        assert label not in seven, label
    assert "first line of `said`" not in seven


TOOL_NAMES = ("run_offer", "run_start", "run_wait", "run_answer",
              "run_cancel", "AskUserQuestion")


def test_no_tool_name_in_what_the_operator_reads():
    four = " ".join(item(4).split())
    assert "`start it` (start the run with exactly this task)" in four
    said = re.findall(r"`[^`]*` \(([^()]*)\)", four)
    said += re.findall(r"question is `([^`]*)`", four)
    assert len(said) >= 3, said
    for words in said:
        for name in TOOL_NAMES:
            assert name not in words, words


def test_tool_output_is_quoted_never_reworded():
    three = " ".join(item(3).split())
    assert "Whatever a command or a tool prints that you pass on, quote as" \
        " printed, never reworded into another claim: `unknown blast` stays" \
        " `unknown blast`, never \"no blast radius\"." in three
    flat = " ".join(skill().split())
    assert "no blast radius" not in flat.replace(
        "never \"no blast radius\"", "")


def test_sizing_reads_the_brief_line():
    three = " ".join(item(3).split())
    assert "`agentweft size <path> ... --workdir <place> --brief`" in three
    assert "never size by eye" in three


def test_the_start_offer_is_the_program_s_and_its_line_is_never_restated():
    three = " ".join(item(3).split())
    four = " ".join(item(4).split())
    assert "`run_offer(flow, task, place, files)`" in three
    assert "Never run the sizer yourself for a start" in three
    assert "never restate that line, in the picker or around it" in three
    assert "the size line" not in four
    assert "never the size, which the picker carries" in four
    assert "built from `run_offer`'s `ask.picker` exactly" in four
    assert "call `run_offer` again" in four


def test_while_the_picker_is_open_the_session_says_nothing_beyond_it():
    seven = " ".join(item(7).split())
    picker = seven[:seven.index("A question with no `ask`")]
    assert "While the picker is open, say nothing beyond it: no lean toward" \
        " an answer, no reading of the question, and no other way to answer" \
        " it." in picker
    for pointer in ("agentweft answer", "terminal", "--text", "--option"):
        assert pointer not in picker.replace(
            "Never type `agentweft answer`", ""), pointer


def test_the_skill_says_how_a_command_is_typed_before_the_first_one():
    flat = " ".join(skill()[:skill().index("\n1. ")].split())
    assert "with the full path its server's instructions give in place of" \
        " the word `agentweft`" in flat
    assert "a session's shell may not find the name" in flat


def test_the_supervisor_s_own_json_stays_out_of_the_session():
    for n, command in ((1, "`agentweft doctor --brief`"),
                       (2, "`agentweft list --brief`")):
        said = " ".join(item(n).split())
        assert said.startswith(str(n) + ". Once per session"), said
        assert command in said and "--json" not in said, said


def test_list_brief_is_one_line_per_startable_flow(monkeypatch):
    whole = listed(monkeypatch, "--flows", str(REPO / "flows"))
    code, out = ran(["agentweft", "list", "--brief", "--flows",
                     str(REPO / "flows")], monkeypatch)
    assert code == 0, out
    lines = out.rstrip("\n").split("\n")
    startable = [f for f in whole["flows"] if f.get("startable")]
    assert len(lines) == len(startable)
    for line, f in zip(lines, startable):
        assert line.startswith(f["name"] + ": "), line
        assert f["promises"]["inputs"] in line
        assert ("lead " + names.name_of(f["lead"])) in line \
            if f["automation"] else \
            "no lead: every question goes to the operator" in line
    assert all(f["automation"] for f in startable), \
        "every shipped flow names a lead"


def test_doctor_brief_says_only_what_is_wrong_and_a_count(monkeypatch):
    from agentweft.runner import doctor

    lines = [doctor.Line(doctor.OK, "flows", "8 in flows"),
             doctor.Line(doctor.WARN, "gates", "pytest is old"),
             doctor.Line(doctor.FAIL, "connectors", "no such file\nat all")]
    monkeypatch.setattr(doctor, "checked", lambda argv, pythons=None: (
        lines, []))
    monkeypatch.setattr(sys, "argv", ["agentweft", "doctor", "--brief"])
    out = io.StringIO()
    with redirect_stdout(out):
        code = doctor.cmd_doctor()
    assert code == 1
    assert out.getvalue().split("\n") == [
        "warn gates: pytest is old", "FAIL connectors: no such file at all",
        "doctor: 3 checked, 1 FAIL, 1 warn", ""]
    monkeypatch.setattr(doctor, "checked", lambda argv, pythons=None: (
        lines[:1], []))
    out = io.StringIO()
    with redirect_stdout(out):
        code = doctor.cmd_doctor()
    assert code == 0 and out.getvalue() == "doctor: 1 checked, 0 FAIL, 0 warn\n"


def test_the_skill_never_guesses_where_uncommitted_changes_came_from():
    four = " ".join(item(4).split())
    assert "git" not in four and "may have left" not in four
    assert "the start notice says they exist" in four


def test_a_question_without_ask_is_printed_from_show_too():
    seven = " ".join(item(7).split())
    assert "A question with no `ask`" in seven
    tail = seven[seven.index("A question with no `ask`"):]
    assert "print `show` as it is" in tail
    assert "fenced" not in seven and "backtick" not in seven


def test_the_end_is_printed_from_show_with_no_fence_rule_of_its_own():
    eight = " ".join(item(8).split())
    assert "print `show` once, as it is" in eight
    assert "backtick" not in eight and "fenced" not in eight


def test_every_start_goes_through_the_picker_with_the_exact_task():
    four = " ".join(item(4).split())
    assert "AskUserQuestion, every time, before every start" in four
    assert "the exact task text you will send, whole" in four
    assert "Start only once they pick `start it`." in four


def test_the_skill_holds_the_end_and_hands_off_items_word_for_word():
    flat = " ".join(skill().split())
    for item in ITEMS:
        assert item in flat, item[:40]
    assert "Do not summarise the handoff" not in flat


@pytest.fixture(autouse=True)
def root_kept():
    was = prompts.FLOW_ROOT[0]
    prompts.FLOW_ROOT[0] = "flows"
    yield
    prompts.FLOW_ROOT[0] = was


def listed(monkeypatch, *flags):
    code, out = ran(["agentweft", "list", "--json"] + list(flags),
                    monkeypatch)
    assert code == 0, out
    return json.loads(out)


def test_list_json_carries_each_flows_promises_and_lead(monkeypatch):
    got = listed(monkeypatch, "--flows", str(REPO / "flows"))
    by = dict((f["name"], f) for f in got["flows"])
    assert {"build-feature", "fix-with-test"} <= set(by)
    for f in got["flows"]:
        assert set(f["promises"]) == {"inputs", "outputs", "invariants"}, f
        assert "lead" in f and "automation" in f and "startable" in f, f
    assert (by["build-feature"]["lead"], by["build-feature"]["automation"]) \
        == ("planner", True)
    assert (by["fix-with-test"]["lead"], by["fix-with-test"]["automation"]) \
        == ("architect", True)
    assert by["fix-with-test"]["takes_task"] is True
    assert by["fix-with-test"]["promises"]["outputs"]
    assert got["starts"] == server.allowed()


def test_list_json_reads_the_flows_the_server_starts(monkeypatch, tmp_path):
    flow = tmp_path / "flows" / "mine"
    flow.mkdir(parents=True)
    (flow / "flow.yaml").write_text(
        "name: mine\nsteps:\n  - role: worker\n    prompt: worker.md\n",
        encoding="utf-8")
    (flow / "worker.md").write_text("you work. {TASK}\n", encoding="utf-8")
    monkeypatch.setattr(server, "operator_mcp", lambda: {
        "flows": ["mine"], "flows_root": str(tmp_path / "flows")})
    got = listed(monkeypatch)
    assert got["root"] == str((tmp_path / "flows").resolve())
    [mine] = got["flows"]
    assert "broken" not in mine, mine
    assert (mine["name"], mine["startable"], mine["lead"],
            mine["automation"]) == ("mine", True, None, False)


def git(place, *args):
    subprocess.run(["git", "-C", str(place), "-c", "user.name=t", "-c",
                    "user.email=t@t", "-c", "commit.gpgsign=false"]
                   + list(args), check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    place = tmp_path / "place"
    place.mkdir()
    git(place, "init", "-q")
    (place / "calc.py").write_text("def total(xs):\n    return sum(xs)\n",
                                   encoding="utf-8")
    (place / "other.py").write_text("x = 1\n", encoding="utf-8")
    git(place, "add", ".")
    git(place, "commit", "-q", "-m", "start")
    return place


def sized(monkeypatch, *words, code=0):
    got, out = ran(["agentweft", "size"] + list(words) + ["--json"],
                   monkeypatch)
    assert got == code, out
    return json.loads(out)


def test_size_reads_the_change_and_says_why(monkeypatch, repo):
    (repo / "calc.py").write_text(
        "def total(xs):\n    if not xs:\n        return 0\n"
        "    return sum(xs)\n", encoding="utf-8")
    got = sized(monkeypatch, "--workdir", str(repo))
    assert got["read"] is True and got["files"] == 1
    assert got["logic_lines"] == 2
    assert got["blast"] == "unknown"
    assert got["paths"] == [{"path": "calc.py", "kind": "code", "added": 2,
                             "removed": 0}]
    assert got["line"] == sizing.preflight.size_line(got)


def test_size_counts_a_named_path_the_change_has_not_reached(
        monkeypatch, repo):
    got = sized(monkeypatch, "--workdir", str(repo), "other.py",
                "pyproject.toml")
    assert [p["path"] for p in got["paths"]] == ["other.py",
                                                  "pyproject.toml"]
    assert got["files"] == 2


def test_size_reads_a_risk_map_and_a_config_key(monkeypatch, repo,
                                                tmp_path):
    ranking = tmp_path / "ranking.txt"
    ranking.write_text("calc.py 0.9\nother.py 0.1\n", encoding="utf-8")
    got = sized(monkeypatch, "--workdir", str(repo), "--ranking",
                str(ranking), "calc.py")
    assert got["blast"] == "high"
    assert any("ranked 0.9" in w for w in got["why"])
    (repo / "app.ini").write_text("[x]\nkey = 1\n", encoding="utf-8")
    got = sized(monkeypatch, "--workdir", str(repo), "--ranking",
                str(ranking))
    assert got["blast"] == "high"
    assert any("sets a key" in w for w in got["why"])


def test_size_outside_git_is_never_small(monkeypatch, tmp_path):
    got = sized(monkeypatch, "--workdir", str(tmp_path), code=1)
    assert got["read"] is False and got["size"] == "not small"
    assert "not a git work tree" in got["why"][0]


def test_size_finds_the_flow_as_doctor_does_not_from_where_it_starts(
        monkeypatch, repo, tmp_path):
    bare = tmp_path / "bare"
    bare.mkdir()
    monkeypatch.chdir(bare)
    got = sized(monkeypatch, "--workdir", str(repo), "calc.py", "--flow",
                "build-feature")
    assert got["ranking"] == "build-feature has no context server to rank" \
        " the files"
    mine = bare / "flows" / "mine"
    mine.mkdir(parents=True)
    (mine / "flow.yaml").write_text(
        "name: mine\nsteps:\n  - role: worker\n    prompt: worker.md\n",
        encoding="utf-8")
    got = sized(monkeypatch, "--workdir", str(repo), "--flow", "mine")
    assert got["ranking"] == "mine has no context server to rank the files"
    code, out = ran(["agentweft", "size", "--workdir", str(repo), "--flow",
                     "nosuch"], monkeypatch)
    assert code == 1
    assert "no flow called nosuch" in out and "--flows <dir>" in out
    assert "Errno" not in out


def test_size_finds_a_flow_in_the_operators_flows_root_as_run_start_does(
        monkeypatch, repo, tmp_path):
    root = tmp_path / "myflows"
    mine = root / "mine"
    mine.mkdir(parents=True)
    (mine / "flow.yaml").write_text(
        "name: mine\nsteps:\n  - role: worker\n    prompt: worker.md\n",
        encoding="utf-8")
    monkeypatch.setattr(server, "operator_mcp", lambda: {
        "flows": ["mine"], "flows_root": str(root)})
    bare = tmp_path / "bare"
    bare.mkdir()
    monkeypatch.chdir(bare)
    got = sized(monkeypatch, "--workdir", str(repo), "--flow", "mine")
    assert got["ranking"] == "mine has no context server to rank the files"


def test_size_brief_is_one_line_of_the_headline(monkeypatch, repo):
    (repo / "calc.py").write_text(
        "def total(xs):\n    if not xs:\n        return 0\n"
        "    return sum(xs)\n", encoding="utf-8")
    code, out = ran(["agentweft", "size", "--workdir", str(repo), "--brief"],
                    monkeypatch)
    assert code == 0
    assert out == "not small, unknown blast, 2 logic lines, 1 file\n", out
    usage = ran(["agentweft", "--help"], monkeypatch)[1]
    assert wrong_commands("`agentweft size calc.py --workdir . --brief`",
                          usage) == []


def test_size_brief_outside_git_says_why_in_one_line(monkeypatch, tmp_path):
    code, out = ran(["agentweft", "size", "--workdir", str(tmp_path),
                     "--brief"], monkeypatch)
    assert code == 1
    assert out.count("\n") == 1 and out.startswith("not sized: "), out
    assert "not a git work tree" in out


def test_size_with_a_flag_missing_its_value_says_so(monkeypatch, repo):
    code, out = ran(["agentweft", "size", "--workdir"], monkeypatch)
    assert code == 1 and "--workdir needs a value" in out


def test_one_run_per_place_a_second_start_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(door, "in_progress", lambda place: "r-1")
    with pytest.raises(ValueError) as e:
        door.start("fix-with-test", task="x", place=str(tmp_path))
    assert "has a run in progress: r-1" in str(e.value)
    assert "one run per place" in skill().lower()
