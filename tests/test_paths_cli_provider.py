"""the error paths of the claude-cli adapter: a transcript that is cut, not
UTF-8, a link that loops or a file taken away is read for what it holds and
never as a reply it is not; a program whose version does not read, that is
gone before its login is asked, or that runs out of time is refused or
reported with why, and never passes. the programs here are shell stubs in
tmp_path: no model, no network."""
import json
import os
import subprocess
import sys
import time

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft import providers
from agentweft.providers import cli_provider, launcher
from agentweft.runner import handoff
from conftest import link_file

GATEWAY = "https://gw.example/anthropic"
SHELL = pytest.mark.skipif(os.name == "nt", reason="the stand-in program is a"
                           " shell script, which windows does not start")


@pytest.fixture
def projects(tmp_path, monkeypatch):
    folder = tmp_path / "projects"
    (folder / "a-place").mkdir(parents=True)
    monkeypatch.setattr(handoff, "PROJECTS", str(folder))
    monkeypatch.setattr(handoff, "HOMES", [])
    return folder / "a-place"


@pytest.fixture
def stubs(tmp_path, monkeypatch):
    """-> a function writing a shell program on a PATH of its own, started
    by the adapter as a real process."""
    where = tmp_path / "bin"
    where.mkdir()
    monkeypatch.setenv("PATH", str(where))
    monkeypatch.setattr(launcher, "search", launcher.on_path)
    monkeypatch.setattr(cli_provider, "subprocess", subprocess)

    def stub(name, body):
        path = where / name
        path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
        path.chmod(0o755)
        return path
    return stub


def place(tmp_path):
    out = tmp_path / "place"
    out.mkdir(exist_ok=True)
    return out


def user(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def assistant(text, id="m1", stop="end_turn", usage=None):
    message = {"id": id, "role": "assistant", "stop_reason": stop,
               "content": [{"type": "text", "text": text}]}
    if usage is not None:
        message["usage"] = usage
    return {"type": "assistant", "message": message}


def transcript(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows),
                    encoding="utf-8")
    return path


def gateway(tmp_path, monkeypatch):
    key = tmp_path / "keys" / "k.txt"
    key.parent.mkdir(parents=True)
    key.write_text("decoy-gateway-bearer-0004-abcdef", encoding="utf-8")
    path = tmp_path / "operator" / "connectors.yml"
    path.parent.mkdir(parents=True)
    path.write_text(yaml.safe_dump({"version": 1, "connectors": {"gw": {
        "adapter": "claude-cli",
        "endpoint": {"kind": "gateway", "base_url": GATEWAY},
        "auth": {"kind": "key", "scheme": "bearer", "file": str(key)}}}}),
        encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))
    return "gw"


def test_no_place_keeps_no_file_and_names_no_path():
    assert cli_provider.kept_in(None) == []
    assert cli_provider.whole_in(None) == []
    assert cli_provider.places_in(None) == []


def test_a_transcript_not_utf8_and_cut_keeps_only_the_rows_it_can_read(
        tmp_path):
    path = tmp_path / "s.jsonl"
    path.write_bytes(json.dumps(user("go")).encode("utf-8") + b"\n"
                     + b"[1, 2]\n7\n\xff\xfe not json\n"
                     + b'{"type": "user", "message": {"content": "caf\xe9"}}\n'
                     + b'{"type": "assistant", "mess')
    rows = cli_provider.rows_of(path)
    assert rows[0] == user("go")
    assert len(rows) == 2 and rows[1]["message"]["content"] == "caf\ufffd"


def test_a_transcript_with_no_user_message_has_no_first_prompt():
    assert cli_provider.first_prompt([]) is None
    assert cli_provider.first_prompt([
        {"type": "user", "message": "go"}, assistant("hi")]) is None


def test_requests_whose_usage_is_not_a_block_are_not_counted():
    rows = [assistant("a", usage="lots"), assistant("b", id="m2", usage=None),
            {"type": "assistant", "message": "m3"}]
    assert cli_provider.spent_in(rows) is None


def test_usage_with_cache_writes_not_split_out_says_no_split():
    out = cli_provider.summed([
        {"input_tokens": 3, "cache_creation_input_tokens": 10,
         "output_tokens": True, "cache_read_input_tokens": "9",
         "server_tool_use": {"web_search_requests": 2}},
        {"input_tokens": 4, "cache_creation": {
            "ephemeral_5m_input_tokens": 5}}])
    assert out["input_tokens"] == 7
    assert out["output_tokens"] == 0 and out["cache_read_input_tokens"] == 0
    assert out["cache_creation_input_tokens"] == 10
    assert "cache_creation" not in out
    assert out["server_tool_use"] == {"web_search_requests": 2}


def test_a_transcript_link_that_loops_is_passed_by_and_strictly_not_sure(
        projects):
    since = time.time()
    loop = projects / "loop.jsonl"
    link_file(loop, loop)
    assert cli_provider.started_for("go", since) is None
    with pytest.raises(OSError):
        cli_provider.started_for("go", since, strict=True)
    assert cli_provider.no_transcript("go", since) is False


def test_a_transcript_older_than_the_go_or_of_another_prompt_is_not_its(
        projects):
    since = time.time()
    old = transcript(projects / "old.jsonl", [user("go"), assistant("hi")])
    os.utime(str(old), (since - 600, since - 600))
    transcript(projects / "other.jsonl", [user("something else")])
    assert cli_provider.started_for("go", since) is None
    assert cli_provider.read_back("go", since) is None
    assert cli_provider.no_transcript("go", since) is True


def test_a_transcript_cut_before_its_user_rows_still_reads_its_final_message():
    rows = [assistant("first half", id="m9"), assistant("second", id="m9")]
    assert cli_provider.final_of(rows) == "first half\nsecond"


def test_a_transcript_taken_away_once_found_reads_as_no_final_message(
        projects):
    since = time.time()
    path = transcript(projects / "s1.jsonl", [user("go"), assistant("done")])
    watch = cli_provider.Settles(None, "go", since)
    assert watch.final() == "done"
    assert watch.final() == "done"
    path.unlink()
    assert watch.final() is None


def test_a_file_written_for_one_call_is_taken_away_and_a_missing_one_passed(
        tmp_path):
    written = tmp_path / "settings.json"
    written.write_text("{}", encoding="utf-8")
    cli_provider.gone(str(written))
    assert not written.exists()
    cli_provider.gone(str(written))
    cli_provider.gone(None)


def test_a_command_that_is_not_claude_is_never_warmed_or_asked_its_login(
        tmp_path):
    p = providers.build({"provider": "cli", "command": "sometool"},
                        where=place(tmp_path))
    assert p.warm({"from": "s-1"}) is None
    assert p.read_auth() is None
    assert p.method_refused() == ""
    assert p.holds("s-1") is False


def test_claude_with_no_session_carries_none_on(tmp_path):
    p = providers.build("claude-sub", where=place(tmp_path))
    assert p.holds("") is False and p.holds(None) is False


def test_a_projects_folder_that_cannot_be_read_says_nothing_either_way(
        tmp_path, monkeypatch):
    monkeypatch.setattr(handoff, "PROJECTS", str(tmp_path / ("p" * 300)))
    p = providers.build("claude-sub", where=place(tmp_path))
    assert p.holds("s-1") is True


def test_a_step_on_a_key_route_carries_no_session_of_the_person_s_folder(
        tmp_path, monkeypatch, projects):
    transcript(projects / "s-1.jsonl", [user("go"), assistant("hi")])
    p = providers.build(gateway(tmp_path, monkeypatch), where=place(tmp_path))
    assert p.holds("s-1") is False


def test_a_route_moved_off_its_connector_s_host_hands_no_key_and_starts_nothing(
        tmp_path, monkeypatch, fake_cli):
    cli = fake_cli((0, b"{}", b""))
    p = providers.build(gateway(tmp_path, monkeypatch), where=place(tmp_path))
    p.endpoint = {"kind": "gateway", "base_url": "https://elsewhere.example"}
    reply = p.ask("go", timeout=5)
    assert not reply
    assert "only, never to elsewhere.example" in reply.detail
    assert cli.calls == []


def test_a_powershell_claude_fails_its_check_with_the_fix(tmp_path):
    script = tmp_path / "claude.ps1"
    script.write_text("", encoding="ascii")
    ok, said = providers.build({"provider": "cli",
                                "command": str(script)}).check()
    assert ok is False and "PowerShell" in said and "binary:" in said


@SHELL
def test_a_claude_whose_version_does_not_read_fails_its_check(tmp_path,
                                                              stubs):
    stubs("claude", 'if [ "$1" = "--version" ]; then echo "claude, no build";'
          ' exit 0; fi\necho "{}"')
    ok, said = providers.build("claude-sub", where=place(tmp_path)).check()
    assert ok is False
    assert said == "could not read claude --version: claude, no build"


@SHELL
def test_a_claude_gone_before_its_login_is_asked_fails_its_check(tmp_path,
                                                                 stubs):
    stubs("claude", 'if [ "$1" = "--version" ]; then /bin/rm -f "$0";'
          ' echo "2.1.296 (Claude Code)"; exit 0; fi\n'
          'echo \'{"loggedIn": true, "authMethod": "claude.ai"}\'')
    p = providers.build("claude-sub", where=place(tmp_path))
    ok, said = p.check()
    assert ok is False
    assert "claude 2.1.296" in said
    assert "could not ask whether it is logged in: " in said
    assert "logged in (" not in said


@SHELL
def test_a_command_that_runs_out_of_time_is_a_retryable_timeout(tmp_path,
                                                                stubs):
    stubs("slowtool", "exec /bin/sleep 30")
    p = providers.build({"provider": "cli", "command": "slowtool"},
                        where=place(tmp_path))
    began = time.monotonic()
    reply = p.ask("go", timeout=1)
    assert time.monotonic() - began < 15
    assert not reply
    assert reply.detail == "timed out after 1s"
    assert reply.retryable is True and reply.metered is None


def test_a_login_asked_of_a_claude_not_on_path_is_not_logged_in(tmp_path,
                                                                 stubs):
    p = providers.build("claude-sub", where=place(tmp_path))
    assert p.auth_status() == (None, None, "claude is not on PATH")
    assert p.login() == (False, "claude is not on PATH")
