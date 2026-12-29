"""the error paths of the shell-write hook: a call it cannot read whole (a
quote, a backquote or a substitution left open, a command that is not text,
an edit with no path) is refused and noted as unread; a heredoc left open
still has its body read; a retro write whose journal is missing, cut or not
UTF-8 is refused with no copy kept; and a transcript it cannot read counts no
trap. no model and no network: each call is the hook's own json."""
import json
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import shellwrite
from agentweft.runner import handoff
from conftest import link_file


def place_of(tmp_path):
    where = tmp_path / "place"
    where.mkdir()
    subprocess.run(["git", "init", "-q", str(where)], check=True)
    (where / "a.md").write_text("a\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(where), "add", "a.md"], check=True,
                   capture_output=True)
    return where


def denials_of(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    return run / shellwrite.FILE


def bash(command, cwd, tool="Bash"):
    return json.dumps({"session_id": "s-1", "tool_name": tool,
                       "tool_input": {"command": command}, "cwd": str(cwd)})


def edit(path, cwd, tool="Write", **given):
    given = dict(given)
    if path is not None:
        given["file_path"] = str(path)
    return json.dumps({"session_id": "s-1", "tool_name": tool,
                       "tool_input": given, "cwd": str(cwd)})


def lines(path):
    return [json.loads(l) for l in path.read_text("utf-8").splitlines()]


@pytest.mark.parametrize("command", [
    "echo $'no end",
    "echo `ls",
    "echo $(ls",
    "echo $(printf 'a' ",
])
def test_a_command_left_open_is_refused_as_unread_and_noted(tmp_path,
                                                            command):
    where = place_of(tmp_path)
    denials = denials_of(tmp_path)
    code, said = shellwrite.decide([str(denials)], bash(command, where))
    assert code == 2
    assert said == shellwrite.UNREAD.format("ValueError")
    [line] = lines(denials)
    assert line["unread"] == "ValueError" and line["refused"] == ""


def test_a_heredoc_left_open_still_has_its_body_read(tmp_path):
    where = place_of(tmp_path)
    denials = denials_of(tmp_path)
    code, said = shellwrite.decide(
        [str(denials)], bash("bash <<EOF\necho hi > notes.md", where))
    assert code == 2 and "`echo hi > notes.md`" in said
    assert not (where / "notes.md").exists()


def test_backquotes_in_an_unquoted_heredoc_run_and_are_read(tmp_path):
    where = place_of(tmp_path)
    code, said = shellwrite.decide(
        [str(denials_of(tmp_path))],
        bash("cat <<EOF\n`echo hi > notes.md`\nEOF", where))
    assert code == 2 and "`echo hi > notes.md`" in said


def test_a_quote_holding_a_paren_does_not_end_its_substitution(tmp_path):
    where = place_of(tmp_path)
    code, said = shellwrite.decide(
        [str(denials_of(tmp_path))],
        bash("echo $(printf $'a)b' > notes.md)", where))
    assert code == 2 and "notes.md" in said


def test_an_escaped_backquote_does_not_end_its_command(tmp_path):
    where = place_of(tmp_path)
    code, said = shellwrite.decide(
        [str(denials_of(tmp_path))],
        bash("echo `echo a\\` b > notes.md`", where))
    assert code == 2 and "notes.md" in said


@pytest.mark.parametrize("command", [
    "env -- tee notes.md",
    "env -i tee notes.md",
    "sudo -u bob -- tee notes.md",
    "env -u HOME sh -c 'echo hi > notes.md'",
])
def test_a_wrapper_s_options_and_its_double_dash_hide_no_writer(tmp_path,
                                                                command):
    where = place_of(tmp_path)
    code, _ = shellwrite.decide([str(denials_of(tmp_path))],
                                bash(command, where))
    assert code == 2


def test_a_redirect_with_no_target_is_refused(tmp_path):
    where = place_of(tmp_path)
    code, said = shellwrite.decide([str(denials_of(tmp_path))],
                                   bash("echo hi >", where))
    assert code == 2 and "`echo hi >`" in said


@pytest.mark.parametrize("command", [
    "cp -t docs a.md",
    "cp --target-directory=docs a.md",
    "mv a.md b.md -t",
])
def test_a_copy_into_a_folder_named_by_option_is_refused(tmp_path, command):
    where = place_of(tmp_path)
    code, _ = shellwrite.decide([str(denials_of(tmp_path))],
                                bash(command, where))
    assert code == 2


def test_a_copy_whose_target_folder_is_a_sink_writes_nothing(tmp_path):
    where = place_of(tmp_path)
    assert shellwrite.writes("cp -t /dev/null a.md", str(where)) == ""


@pytest.mark.parametrize("command", [7, None, ["tee", "x.md"]])
def test_a_command_that_is_not_text_is_refused_as_unread(tmp_path, command):
    where = place_of(tmp_path)
    denials = denials_of(tmp_path)
    raw = json.dumps({"session_id": "s-1", "tool_name": "Bash",
                      "tool_input": {"command": command}, "cwd": str(where)})
    assert shellwrite.decide([str(denials)], raw) == (
        2, shellwrite.UNREAD.format("TypeError"))
    [line] = lines(denials)
    assert line["unread"] == "TypeError" and line["command"] == ""


@pytest.mark.parametrize("flag, value", [
    (shellwrite.KEEP_ALL, ".git"),
    (shellwrite.KEEP, "decisions.md"),
])
@pytest.mark.parametrize("path", [None, "", 7])
def test_an_edit_with_no_path_is_refused_as_unread_under_any_fence(
        tmp_path, flag, value, path):
    where = place_of(tmp_path)
    denials = denials_of(tmp_path)
    given = {} if path is None else {"file_path": path}
    raw = json.dumps({"session_id": "s-1", "tool_name": "Edit",
                      "tool_input": given, "cwd": str(where)})
    assert shellwrite.decide([str(denials), flag, str(where / value)],
                             raw) == (2, shellwrite.UNREAD.format("TypeError"))
    [line] = lines(denials)
    assert line["unread"] == "TypeError" and line["tool"] == "Edit"


def retro_argv(denials, where, opened):
    return [str(denials), shellwrite.PLACE, str(where), shellwrite.RETRO,
            shellwrite.JOURNAL, str(opened)]


def opened_journal(tmp_path, body=b""):
    opened = tmp_path / "journal"
    opened.mkdir()
    (opened / shellwrite.JOURNAL_FILE).write_bytes(body)
    return opened


@pytest.mark.parametrize("body, kind", [
    (None, "FileNotFoundError"),
    (b'{"path": "a.md", "kind": "fi\n', "JSONDecodeError"),
    (b'{"path": "caf\xe9.md", "kind": "absent"}\n', "UnicodeDecodeError"),
])
def test_a_retro_write_whose_journal_is_gone_cut_or_not_utf8_is_refused(
        tmp_path, body, kind):
    where = place_of(tmp_path)
    denials = denials_of(tmp_path)
    if body is None:
        opened = tmp_path / "journal"
        opened.mkdir()
    else:
        opened = opened_journal(tmp_path, body)
    code, said = shellwrite.decide(retro_argv(denials, where, opened),
                                   edit(where / "a.md", where, content="b"))
    assert code == 2
    assert said == shellwrite.NO_COPY.format(
        shellwrite.path_snippet(str(where / "a.md")), kind)
    [line] = lines(denials)
    assert line["retro"] == "journal"
    assert not (opened / shellwrite.PRE).exists()
    assert (where / "a.md").read_text(encoding="utf-8") == "a\n"


def test_two_files_of_the_same_bytes_keep_one_copy_and_two_lines(tmp_path):
    where = place_of(tmp_path)
    (where / "b.md").write_text("a\n", encoding="utf-8")
    denials = denials_of(tmp_path)
    opened = opened_journal(tmp_path)
    for name in ("a.md", "b.md"):
        assert shellwrite.decide(retro_argv(denials, where, opened),
                                 edit(where / name, where, content="b")) \
            == (0, "")
    kept = lines(opened / shellwrite.JOURNAL_FILE)
    assert [k["path"] for k in kept] == ["a.md", "b.md"]
    assert kept[0]["sha256"] == kept[1]["sha256"]
    assert [p.name for p in (opened / shellwrite.PRE).iterdir()] == [
        kept[0]["sha256"]]


def test_a_second_word_handed_the_hook_is_not_its_denials_file(tmp_path):
    where = place_of(tmp_path)
    denials = denials_of(tmp_path)
    stray = tmp_path / "stray.jsonl"
    code, _ = shellwrite.decide([str(denials), str(stray)],
                                bash("tee notes.md", where))
    assert code == 2
    assert len(lines(denials)) == 1 and not stray.exists()


def test_a_reader_with_one_operand_it_cannot_name_is_noted_as_unparsed(
        tmp_path):
    where = place_of(tmp_path)
    denials = denials_of(tmp_path)
    code, said = shellwrite.decide(
        [str(denials), shellwrite.PLACE, str(where), shellwrite.DENY_READS],
        bash("cat a.md $X", where))
    assert code == 2 and "`a.md`" in said
    [line] = lines(denials.parent / shellwrite.READS_FILE)
    assert line["paths"] == ["a.md"] and line["unparsed"] is True
    assert line["observed"] is False


def test_a_reader_fed_a_process_substitution_reads_only_its_named_file(
        tmp_path):
    where = place_of(tmp_path)
    denials = denials_of(tmp_path)
    code, _ = shellwrite.decide(
        [str(denials), shellwrite.PLACE, str(where), shellwrite.DENY_READS],
        bash("cat <(ls) a.md", where))
    assert code == 2
    [line] = lines(denials.parent / shellwrite.READS_FILE)
    assert line["paths"] == ["a.md"] and "unparsed" not in line


def test_a_git_call_with_no_verb_throws_nothing_away(tmp_path):
    where = place_of(tmp_path)
    assert shellwrite.undoes("git -C sub", str(where), [str(where)]) == ""
    assert shellwrite.undoes("GIT_DIR=x git", str(where)) == ""


def test_no_session_has_no_transcript_to_count_traps_in():
    assert shellwrite.recovered(None) is None
    assert shellwrite.recovered("") is None


@pytest.mark.parametrize("command", [
    "if true; then tee notes.md; fi",
    "while :; do cp a.md b.md; done",
    "until false; do sed -i s/a/b/ a.md; done",
    "if true; then :; else truncate -s 0 a.md; fi",
    "! tee notes.md",
    "if true; then git reset --hard; fi",
])
def test_a_writer_led_by_a_shell_keyword_is_still_refused(tmp_path, command):
    where = place_of(tmp_path)
    denials = denials_of(tmp_path)
    code, said = shellwrite.decide([str(denials)], bash(command, where))
    assert code == 2, said
    assert len(lines(denials)) == 1


@pytest.fixture
def projects(tmp_path, monkeypatch):
    folder = tmp_path / "projects" / "a-place"
    folder.mkdir(parents=True)
    monkeypatch.setattr(handoff, "PROJECTS", str(tmp_path / "projects"))
    monkeypatch.setattr(handoff, "HOMES", [])
    return folder


TRAP = {"type": "assistant", "message": {"id": "m1", "role": "assistant",
        "content": [{"type": "text", "text": "the heredoc turned my \\n into"
                     " a newline"}]}}


def test_a_transcript_row_that_is_no_object_is_read_past_when_traps_are_counted(
        projects):
    (projects / "s-2.jsonl").write_text(
        "[1, 2]\n7\nnull\n\"text\"\n" + json.dumps(TRAP) + "\n",
        encoding="utf-8")
    assert shellwrite.recovered("s-2") == 1


@pytest.mark.parametrize("shape", ["folder", "dangling link"])
def test_a_transcript_that_cannot_be_read_counts_no_trap(projects, tmp_path,
                                                         shape):
    path = projects / "s-3.jsonl"
    if shape == "folder":
        path.mkdir()
    else:
        link_file(path, tmp_path / "nowhere.jsonl")
    assert shellwrite.recovered("s-3") is None
