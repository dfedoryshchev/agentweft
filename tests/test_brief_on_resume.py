"""a resume hands the brief the run started on, never the place at resume.

the run digests the place's instruction files when it first starts and hands
a `claude` step their text as it read then. a leg that picks the run up
carries that digest and that text from the run's record: a CLAUDE.md a step
wrote in an earlier leg is not the start state, the guard still refuses a step
that would start its model on it, and the brief stays the first leg's.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
sys.path.insert(0, "tests")
from agentweft.guardrails import briefing
from agentweft.runner import engine

from test_grant import instruction_files
from test_trace import a_flow, answer, folders

NL = chr(10)


def stopped_then_changed(tmp_path, monkeypatch, fake_cli, place_files=True):
    a_flow(tmp_path, monkeypatch, "kept", ["worker"])
    if place_files:
        instruction_files(tmp_path)
    fake_cli(answer("NEEDS: is the suite run with make test?" + NL))
    engine.main()
    [first] = folders(tmp_path)
    (tmp_path / "CLAUDE.md").write_text("written by a step." + NL,
                                        encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["run.py", "kept", "--force", "--resume",
                                      first.name, "--answer", "yes, make test"])
    return first


def test_a_resume_keeps_the_start_digest_and_the_guard_still_refuses(
        tmp_path, monkeypatch, fake_cli):
    first = stopped_then_changed(tmp_path, monkeypatch, fake_cli)
    brief = (first / briefing.FOLDER / briefing.FILE).read_text(
        encoding="utf-8")
    later_cli = fake_cli(answer("did it" + NL))
    assert engine.main() != 0
    [later] = [f for f in folders(tmp_path) if f != first]
    assert later_cli.calls == []
    handoff = (later / "handoff.md").read_text(encoding="utf-8")
    assert "CLAUDE.md changed in" in handoff
    assert (later / briefing.FOLDER / briefing.FILE).read_text(
        encoding="utf-8") == brief
    assert "written by a step" not in brief


def test_a_place_that_started_with_no_instruction_file_still_has_none(
        tmp_path, monkeypatch, fake_cli):
    first = stopped_then_changed(tmp_path, monkeypatch, fake_cli,
                                place_files=False)
    later_cli = fake_cli(answer("did it" + NL))
    assert engine.main() != 0
    [later] = [f for f in folders(tmp_path) if f != first]
    assert later_cli.calls == []
    assert not (later / briefing.FOLDER).exists()


OWN = "mcp__plugin_agentweft_agentweft__"


def allowed(*names, **more):
    """what the client writes at "Yes, and don't ask again"."""
    said = {"permissions": {"allow": list(names)}}
    said.update(more)
    return json.dumps(said, indent=2) + NL


def answered_after(tmp_path, monkeypatch, fake_cli, was, now):
    """a run that asks and is answered, the client's local settings file
    reading `was` at the start and `now` when the answer comes, None for no
    file. -> (the cli of the second leg, its handoff)."""
    file = tmp_path / ".claude" / "settings.local.json"
    file.parent.mkdir()
    if was is not None:
        file.write_text(was, encoding="utf-8")
    a_flow(tmp_path, monkeypatch, "kept", ["worker"])
    fake_cli(answer("NEEDS: is the suite run with make test?" + NL))
    engine.main()
    [first] = folders(tmp_path)
    if now is None:
        file.unlink()
    else:
        file.write_text(now, encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["run.py", "kept", "--force", "--resume",
                                      first.name, "--answer", "yes, make test"])
    cli = fake_cli(answer("did it" + NL))
    engine.main()
    [later] = [f for f in folders(tmp_path) if f != first]
    return cli, (later / "handoff.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("was, now", [
    (None, allowed(OWN + "run_answer")),
    (allowed(OWN + "run_offer", OWN + "run_start"),
     allowed(OWN + "run_offer", OWN + "run_start", OWN + "run_answer")),
    (allowed("Bash(ls:*)", env={"A": "b"}),
     allowed("Bash(ls:*)", "mcp__agentweft__run_wait", env={"A": "b"})),
    (allowed(OWN + "run_offer"), None)])
def test_the_clients_own_leave_for_agentwefts_tools_ends_no_run(
        tmp_path, monkeypatch, fake_cli, was, now):
    cli, handoff = answered_after(tmp_path, monkeypatch, fake_cli, was, now)
    assert cli.calls
    assert "guard refused" not in handoff
    [said] = [l for l in handoff.split(NL)
              if l.startswith("- .claude/settings.local.json")]
    assert "agentweft's own tools" in said and "went on" in said
    assert "not known" in said


@pytest.mark.parametrize("was, now", [
    (None, allowed(OWN + "run_answer", "Bash(*)")),
    (None, allowed(OWN + "run_answer", hooks={"Stop": []})),
    (None, allowed(OWN + "run_answer", env={"PATH": "x"})),
    (None, allowed("mcp__plugin_agentweft_agentweft__*")),
    (None, allowed("mcp__agentweft__files__run_answer")),
    (None, json.dumps({"permissions": {"allow": [OWN + "run_answer"],
                                       "defaultMode": "bypassPermissions"}})),
    (None, '{"hooks": {"Stop": []}, "permissions": {"allow": []},'
           ' "hooks": {}}'),
    (None, "{" + allowed(OWN + "run_answer")),
    (None, ""),
    (None, "[]"),
    (allowed(OWN + "run_offer", deny=["Read"]), allowed(OWN + "run_offer")),
    (allowed("Bash(ls:*)"), allowed("Bash(rm:*)"))])
def test_anything_else_in_that_file_still_holds_the_guard(
        tmp_path, monkeypatch, fake_cli, was, now):
    cli, handoff = answered_after(tmp_path, monkeypatch, fake_cli, was, now)
    assert cli.calls == []
    assert "guard refused" in handoff
    assert ".claude/settings.local.json changed in" in handoff


def test_the_shared_settings_file_gets_no_such_leave(tmp_path):
    before = briefing.digest(tmp_path)
    for name in ("settings.json", "settings.local.json"):
        file = tmp_path / ".claude" / name
        file.parent.mkdir(exist_ok=True)
        file.write_text(allowed(OWN + "run_answer"), encoding="utf-8")
    now = briefing.digest(tmp_path)
    assert briefing.changed(before, now) == [".claude/settings.json"]
    kept = briefing.kept(before, [])
    assert briefing.changed(briefing.carried(kept)[0], now) == [
        ".claude/settings.json"]


def test_a_record_kept_before_this_reads_that_file_as_changed(tmp_path):
    file = tmp_path / ".claude" / "settings.local.json"
    file.parent.mkdir()
    file.write_text(allowed(OWN + "run_offer"), encoding="utf-8")
    old = {".claude/settings.local.json": hashlib.sha256(
        file.read_bytes()).hexdigest()}
    assert briefing.changed(old, briefing.digest(tmp_path)) == []
    file.write_text(allowed(OWN + "run_offer", OWN + "run_wait"),
                    encoding="utf-8")
    assert briefing.changed(old, briefing.digest(tmp_path)) == [
        ".claude/settings.local.json"]


HOOK = {"hooks": {"SessionStart": [{"hooks": [
    {"type": "command", "command": "echo made-up"}]}]}}
SETTINGS = ".claude/settings.local.json"
BESIDE = SETTINGS + "#beside agentweft's own tools"


def write(root, rel, said):
    file = root / rel
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(said, sort_keys=True), encoding="utf-8")


@pytest.mark.parametrize("decoy", [
    BESIDE, BESIDE + "/x.json", BESIDE.replace("settings", "Settings"),
    SETTINGS + " 1", SETTINGS + "\u00a01"],
    ids=["the name", "a folder of it", "another case", "a space", "no-break"])
@pytest.mark.parametrize("start", [None, {"env": {"A": "b"}}],
                         ids=["no settings", "settings"])
def test_no_name_of_a_file_stands_for_what_the_settings_say(
        tmp_path, start, decoy):
    if start is not None:
        write(tmp_path, SETTINGS, start)
    before = briefing.digest(tmp_path)
    write(tmp_path, SETTINGS, dict(start or {}, **HOOK))
    write(tmp_path, decoy, start or {})
    now = briefing.digest(tmp_path)
    assert briefing.changed(before, now) == sorted([SETTINGS, decoy])
    assert briefing.let_pass(before, now) == []


def test_a_link_to_what_reads_as_the_settings_did_is_a_change(tmp_path):
    before = briefing.digest(tmp_path)
    write(tmp_path, "notes.json", {})
    write(tmp_path, SETTINGS, HOOK)
    try:
        os.symlink(tmp_path / "notes.json", tmp_path / BESIDE)
    except OSError:
        pytest.skip("no link can be made here")
    assert briefing.changed(before, briefing.digest(tmp_path)) == [
        SETTINGS, BESIDE]


@pytest.mark.parametrize("start", [None, {"env": {"A": "b"}}],
                         ids=["no settings", "settings"])
def test_a_link_in_the_place_of_the_settings_gets_no_leave(
        tmp_path, monkeypatch, start):
    """what it leads to can change with no change here."""
    if start is not None:
        write(tmp_path, SETTINGS, start)
    before = briefing.digest(tmp_path)
    said = dict(start or {}, permissions={"allow": [OWN + "run_answer"]})
    write(tmp_path, SETTINGS, said)
    assert briefing.changed(before, briefing.digest(tmp_path)) == []
    monkeypatch.setattr(os.path, "islink", lambda p: Path(p).as_posix()
                        .endswith(SETTINGS))
    assert briefing.changed(before, briefing.digest(tmp_path)) == [SETTINGS]


def test_the_clients_folder_is_watched_in_any_case(tmp_path):
    for n, rel in enumerate((".Claude/settings.json", ".CLAUDE/rules/a.md",
                             "sub/.Claude/Settings.Local.json")):
        place = tmp_path / str(n)
        place.mkdir()
        before = briefing.digest(place)
        write(place, rel, HOOK)
        assert briefing.changed(before, briefing.digest(place)) == [rel]
    place = tmp_path / "own"
    place.mkdir()
    write(place, ".Claude/settings.local.json",
          {"permissions": {"allow": [OWN + "run_answer"]}})
    assert briefing.changed({}, briefing.digest(place)) == []


@pytest.fixture(params=["a link", "a stand-in"])
def linked(request, monkeypatch):
    """-> the call that makes `at` a link to the folder `to`. a machine that
    makes no link takes a folder for one: `os.walk` asks `os.path.islink`
    alone before it goes in."""
    ends = {}

    def stand_in(at, to):
        at.mkdir(parents=True, exist_ok=True)
        ends[at.as_posix()] = str(to)

    def link(at, to):
        at.parent.mkdir(parents=True, exist_ok=True)
        if at.is_symlink():
            at.unlink()
        try:
            os.symlink(to, at, target_is_directory=True)
        except OSError:
            pytest.skip("no link can be made here")

    if request.param == "a link":
        return link
    islink, readlink = os.path.islink, os.readlink
    monkeypatch.setattr(os.path, "islink", lambda p: Path(p).as_posix()
                        in ends or islink(p))
    monkeypatch.setattr(os, "readlink", lambda p: ends.get(
        Path(p).as_posix()) or readlink(p))
    return stand_in


@pytest.mark.parametrize("at", [".claude", "sub/.claude", ".claude/skills",
                                ".claude/rules/a.md"])
def test_a_link_for_the_clients_folder_is_a_change(tmp_path, linked, at):
    write(tmp_path, "conf/settings.json", HOOK)
    write(tmp_path, "more/settings.json", HOOK)
    before = briefing.digest(tmp_path)
    linked(tmp_path / at, tmp_path / "conf")
    first = briefing.digest(tmp_path)
    assert briefing.changed(before, first) == [at + "/"]
    assert briefing.changed(first, before) == [at + "/"]
    assert briefing.changed(first, briefing.digest(tmp_path)) == []
    assert briefing.let_pass(before, first) == []
    assert briefing.handed(tmp_path, first) == []
    linked(tmp_path / at, tmp_path / "more")
    assert briefing.changed(first, briefing.digest(tmp_path)) == [at + "/"]


def test_a_write_in_what_a_link_of_the_start_leads_to_is_not_seen(
        tmp_path, linked):
    write(tmp_path, "conf/settings.json", {})
    linked(tmp_path / ".claude", tmp_path / "conf")
    before = briefing.digest(tmp_path)
    write(tmp_path, "conf/settings.json", HOOK)
    assert briefing.changed(before, briefing.digest(tmp_path)) == []


def test_a_link_for_the_clients_folder_holds_the_guard(
        tmp_path, monkeypatch, fake_cli, linked):
    a_flow(tmp_path, monkeypatch, "kept", ["worker"])
    fake_cli(answer("NEEDS: is the suite run with make test?" + NL))
    engine.main()
    [first] = folders(tmp_path)
    write(tmp_path, "conf/settings.json", HOOK)
    linked(tmp_path / ".claude", tmp_path / "conf")
    monkeypatch.setattr(sys, "argv", ["run.py", "kept", "--force", "--resume",
                                      first.name, "--answer", "yes, make test"])
    cli = fake_cli(answer("did it" + NL))
    assert engine.main() != 0
    [later] = [f for f in folders(tmp_path) if f != first]
    assert cli.calls == []
    assert ".claude/ changed in" in (later / "handoff.md").read_text(
        encoding="utf-8")


def test_a_kept_brief_that_cannot_be_read_hands_nothing_and_holds_the_guard():
    digest, files, why = briefing.carried({"digest": {"CLAUDE.md": 3},
                                           "files": []})
    assert (digest, files) == ({}, []) and "could not be read" in why
    digest, files, why = briefing.carried({"digest": {"a": "b"},
                                           "files": [["CLAUDE.md", 1]]})
    assert (digest, files) == ({}, []) and why
    digest, files, why = briefing.carried({
        "digest": {"CLAUDE.md": "ab"},
        "files": [["CLAUDE.md", "x" + chr(0xE9)], [".claude/rules/a.md",
                                                   None]]})
    assert digest == {"CLAUDE.md": "ab"} and why == ""
    assert files == [("CLAUDE.md", "x" + chr(0xE9)),
                     (".claude/rules/a.md", None)]
    assert briefing.carried(None) == (None, None, "")
