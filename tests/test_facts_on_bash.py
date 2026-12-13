"""the on-read hook's backstop: a Bash call that reads a file of the place
with a shell reader (`cat`, `head`, `sed -n`, `grep`, ...) hands its facts
as a Read would, once a file a session. a Write is noted, never handed on,
and the log keeps what a cause reader needs: the facts a Write's file held,
the ones the cap cut, the shell calls the hook could not read."""
import json
import sys

sys.path.insert(0, ".")
from agentweft.guardrails import factsread
from agentweft.providers import cli_provider
from test_facts_on_read import an_index, call, said, settings_of

NL = chr(10)


def shell(place, command, session="s-1", tool="Bash", cwd=None):
    return json.dumps({"hook_event_name": "PostToolUse", "tool_name": tool,
                       "tool_input": {"command": command},
                       "tool_response": {}, "session_id": session,
                       "cwd": str(cwd or place)})


def files(place):
    for rel in ("pkg/cli.py", "pkg/parse.py", "tests/test_a.py",
                "pkg/caf\xe9.py"):
        (place / rel).parent.mkdir(parents=True, exist_ok=True)
        (place / rel).write_text("x = 1" + NL, encoding="utf-8")


def lines_of(log):
    return [json.loads(l) for l in log.read_text(encoding="utf-8")
            .split(NL) if l.strip()]


# the record's shape: a worker read its files with `cat -n` after a `cd` into
# the place, and the hook, on Read / Edit / Grep only, handed nothing
RECORDED = ("cd {0} && cat -n tests/test_a.py && cat -n pkg/cli.py"
            " pkg/parse.py && git diff --stat")


def test_a_recorded_cat_of_a_file_with_facts_hands_them_as_a_read_would(
        tmp_path):
    index, log = an_index(tmp_path)
    files(tmp_path)
    got = said(tmp_path, index, log,
               shell(tmp_path, RECORDED.format(tmp_path.as_posix()),
                     cwd=tmp_path.parent))
    assert got is not None, "a Bash read of a file with facts handed nothing"
    text = got["additionalContext"]
    assert "F-0003" in text and "F-0002" in text and "F-0004" not in text
    assert text.count("F-0002") == 1
    by_path = dict((l["path"], l) for l in lines_of(log))
    assert by_path["pkg/cli.py"]["tool"] == "Bash"
    assert by_path["pkg/cli.py"]["facts"] == ["F-0003", "F-0002"]
    assert by_path["pkg/parse.py"]["facts"] == []
    assert factsread.attached(log.parent, {"s-1"}) == ["F-0003", "F-0002"]


def test_a_file_read_by_bash_then_by_read_hands_once(tmp_path):
    index, log = an_index(tmp_path)
    files(tmp_path)
    assert said(tmp_path, index, log, shell(tmp_path, "head -5 pkg/cli.py"))
    assert said(tmp_path, index, log, call(tmp_path, "pkg/cli.py")) is None
    index, log = an_index(tmp_path / "again")
    files(tmp_path / "again")
    place = tmp_path / "again"
    assert said(place, index, log, call(place, "pkg/cli.py"))
    assert said(place, index, log, shell(place, "cat pkg/cli.py")) is None


def test_a_redirect_target_and_a_command_with_no_reader_hand_nothing(
        tmp_path):
    index, log = an_index(tmp_path)
    files(tmp_path)
    for command in ("git diff pkg/cli.py", "python pkg/cli.py",
                    "wc -l pkg/cli.py", "ls pkg > /dev/null"):
        assert said(tmp_path, index, log, shell(tmp_path, command)) is None, \
            command
    got = said(tmp_path, index, log,
               shell(tmp_path, "cat pkg/parse.py > pkg/cli.py"))
    assert "F-0003" not in got["additionalContext"]
    assert [l["path"] for l in lines_of(log)] == ["pkg/parse.py"]


def test_a_windows_separator_and_a_non_ascii_name_are_read(tmp_path):
    index, log = an_index(tmp_path)
    files(tmp_path)
    data = json.loads(index.read_text(encoding="utf-8"))
    data["facts"].append({"id": "F-0005", "scopes": ["pkg/caf\xe9.py"],
                          "live": True, "important": False,
                          "project_wide": False,
                          "text": "- F-0005 pkg/caf\xe9.py: a fact"})
    index.write_text(json.dumps(data), encoding="utf-8")
    got = said(tmp_path, index, log, shell(tmp_path, "cat \"pkg\\cli.py\""))
    assert "F-0003" in got["additionalContext"]
    got = said(tmp_path, index, log, shell(tmp_path, "sed -n '1,9p' "
                                           "'pkg/caf\xe9.py'"))
    assert "F-0005" in got["additionalContext"]
    got = said(tmp_path, index, log,
               shell(tmp_path, "Get-Content pkg\\parse.py", tool="PowerShell"))
    assert got is None
    assert "pkg/parse.py" in [l["path"] for l in lines_of(log)]


def test_a_shell_call_the_hook_cannot_read_hands_nothing_and_is_counted(
        tmp_path):
    index, log = an_index(tmp_path)
    files(tmp_path)
    assert said(tmp_path, index, log, shell(tmp_path, "cat $F")) is None
    assert said(tmp_path, index, log, shell(tmp_path, "echo 'open")) is None
    unread = [l for l in lines_of(log) if l.get("unparsed")]
    assert len(unread) == 2 and all(l["facts"] == [] for l in unread)
    assert factsread.causes(log.parent, {"s-1"})["unparsed"] == 2
    assert said(tmp_path, index, log, call(tmp_path, "pkg/cli.py"))


def test_a_write_is_noted_with_what_its_file_holds_and_hands_nothing(
        tmp_path):
    index, log = an_index(tmp_path)
    files(tmp_path)
    assert said(tmp_path, index, log, call(tmp_path, "pkg/cli.py",
                                           tool="Write")) is None
    [line] = lines_of(log)
    assert line["tool"] == "Write" and line["facts"] == []
    assert line["held"] == ["F-0003", "F-0002"]
    assert factsread.causes(log.parent, {"s-1"})["write_only"] == [
        "F-0002", "F-0003"]
    got = said(tmp_path, index, log, call(tmp_path, "pkg/cli.py"))
    assert "F-0003" in got["additionalContext"]
    assert factsread.causes(log.parent, {"s-1"})["write_only"] == []


def test_the_facts_the_cap_cut_are_noted_and_counted(tmp_path):
    index, log = an_index(tmp_path)
    files(tmp_path)
    data = json.loads(index.read_text(encoding="utf-8"))
    data["facts"].append({"id": "F-0009", "scopes": ["pkg/cli.py"],
                          "live": False, "important": False,
                          "project_wide": False,
                          "text": "- F-0009 pkg/cli.py: " + "y" * 1490})
    index.write_text(json.dumps(data), encoding="utf-8")
    got = said(tmp_path, index, log, shell(tmp_path, "cat pkg/cli.py"))
    assert "F-0009" not in got["additionalContext"]
    [line] = lines_of(log)
    assert line["cut"] == ["F-0009"]
    found = factsread.causes(log.parent, {"s-1"})
    assert found["cut_by_cap"] == ["F-0009"]
    assert found["bash"] == ["F-0003", "F-0002"]
    assert factsread.causes(log.parent, {"s-2"}) == {
        "bash": [], "write_only": [], "cut_by_cap": [], "unparsed": 0}


def test_an_index_that_switches_the_shell_off_hands_nothing_on_bash(
        tmp_path):
    index, log = an_index(tmp_path)
    files(tmp_path)
    data = json.loads(index.read_text(encoding="utf-8"))
    data[factsread.SHELL_KEY] = False
    index.write_text(json.dumps(data), encoding="utf-8")
    assert said(tmp_path, index, log, shell(tmp_path, "cat pkg/cli.py")) \
        is None
    assert said(tmp_path, index, log, call(tmp_path, "pkg/cli.py"))


def test_the_hook_stands_on_the_shell_and_write_too(tmp_path):
    p = cli_provider.CliProvider(command="claude")
    p.grant, p.where = ["read", "grep", "shell"], str(tmp_path)
    p.denials = tmp_path / "denials.jsonl"
    p.facts_read = {"place": str(tmp_path), "index": "i.json",
                    "log": "l.jsonl"}
    p.facts_handed = []
    [post] = settings_of(p.argv("x")[0])["hooks"]["PostToolUse"]
    assert post["matcher"].split("|") == list(factsread.TOOLS)
    assert set(("Read", "Edit", "Grep", "Write", "Bash", "PowerShell")) \
        == set(factsread.TOOLS)
