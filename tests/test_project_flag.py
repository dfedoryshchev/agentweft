"""`--project <file>`: the project file of a run lies outside the place.

the named file is read whole in place of the place's own
orchestrate/project.yml, the head says which file it was, and the text the
run held is what every later leg reads.
"""
import json
import os
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.orchestrate import project
from agentweft.runner import (cli, commits, engine, manifest, prompts,
                              settings)

from test_commit_modes import TESTER, WORKER, a_place, git, head, read
from test_commits_never import code_written, leg, new_test, project_yml
from test_red_order import a_flow

NL = chr(10)
NEVER = "project: {name: web}" + NL + "commits: never" + NL
OWN = "project: {name: the-places-own}" + NL
ACTS = {"tester.md": new_test, "worker.md": code_written}


@pytest.fixture
def place(tmp_path):
    where = a_place(tmp_path / "repo")
    a_flow(tmp_path, "build", TESTER + WORKER)
    return where


@pytest.fixture
def field(tmp_path):
    path = tmp_path / "my projects" / "web.yml"
    path.parent.mkdir()
    path.write_text(NEVER, encoding="utf-8")
    return path


def told(sent):
    return [commits.TOLD in p for _, p in sent]


def test_the_named_file_replaces_the_places_own_whole(place, field, tmp_path,
                                                      monkeypatch):
    project_yml(place, OWN + "spec: [nothing.md]" + NL)
    before = git(place, "status", "--porcelain", "-uall")
    code, sent, folder = leg(tmp_path, monkeypatch, place, {
        "tester.md": lambda w: ""}, "--project", str(field))
    assert told(sent) == [True]
    assert read(folder / "project.yml") == NEVER
    assert git(place, "status", "--porcelain", "-uall") == before


def test_with_no_flag_the_places_own_is_read_and_nothing_is_said(
        place, tmp_path, monkeypatch, capsys):
    project_yml(place, NEVER)
    code, sent, folder = leg(tmp_path, monkeypatch, place, ACTS)
    assert told(sent) == [True, True]
    assert "project file" not in capsys.readouterr().out
    assert "project file" not in read(folder / "handoff.md")
    assert "project" not in json.loads(read(folder / manifest.FILE))


def test_the_head_and_the_console_say_which_file(place, field, tmp_path,
                                                 monkeypatch, capsys):
    code, _, folder = leg(tmp_path, monkeypatch, place, ACTS, "--project",
                          str(field))
    line = "project file: " + str(field.resolve()) \
        + " (--project, in place of the place's own)."
    assert line in capsys.readouterr().out.splitlines()
    top = read(folder / "handoff.md").split("## ")[0]
    assert line in top.splitlines()


def test_a_relative_path_is_read_from_where_the_run_is_started(
        place, field, tmp_path, monkeypatch):
    rel = os.path.join("my projects", "web.yml")
    code, sent, folder = leg(tmp_path, monkeypatch, place, ACTS, "--project",
                             rel)
    assert told(sent) == [True, True]
    assert json.loads(read(folder / manifest.FILE))["project"] == \
        str(field.resolve())


@pytest.mark.parametrize("gone", [False, True])
def test_a_resume_reads_the_text_the_run_held(place, field, tmp_path,
                                              monkeypatch, gone):
    _, _, first = leg(tmp_path, monkeypatch, place, {
        "tester.md": lambda w: ""}, "--project", str(field))
    if gone:
        field.unlink()
    else:
        field.write_text(OWN, encoding="utf-8")
    project_yml(place, OWN)
    code, sent, folder = leg(tmp_path, monkeypatch, place, ACTS, "--resume",
                             first.name)
    assert code == 0
    assert told(sent) == [True, True]
    assert read(folder / "project.yml") == NEVER
    assert "project file: " + str(field.resolve()) in \
        read(folder / "handoff.md")


def test_a_resume_may_name_the_same_file_again_and_no_other(
        place, field, tmp_path, monkeypatch, capsys):
    _, _, first = leg(tmp_path, monkeypatch, place, {
        "tester.md": lambda w: ""}, "--project", str(field))
    other = field.parent / "other.yml"
    other.write_text(OWN, encoding="utf-8")
    capsys.readouterr()
    code, sent, _ = leg(tmp_path, monkeypatch, place, ACTS, "--resume",
                        first.name, "--project", str(other))
    assert code == 1 and sent == []
    assert first.name in capsys.readouterr().out
    code, sent, _ = leg(tmp_path, monkeypatch, place, ACTS, "--resume",
                        first.name, "--project", str(field))
    assert code == 0 and told(sent) == [True, True]


def test_a_run_started_with_none_takes_none_on_a_resume(place, field, tmp_path,
                                                        monkeypatch, capsys):
    _, _, first = leg(tmp_path, monkeypatch, place, {
        "tester.md": lambda w: ""})
    code, sent, _ = leg(tmp_path, monkeypatch, place, ACTS, "--resume",
                        first.name, "--project", str(field))
    assert code == 1 and sent == []


@pytest.mark.parametrize("said, wants", [
    (["--project"], "--project needs a file"),
    (["--project", "--force"], "--project needs a file"),
    (["--project", "nope.yml"], "nope.yml"),
    (["--project", "."], "not a file"),
])
def test_a_file_that_is_not_there_stops_the_run_before_any_step(
        place, tmp_path, monkeypatch, capsys, said, wants):
    project_yml(place, OWN)
    code, sent, _ = leg(tmp_path, monkeypatch, place, ACTS, *said)
    assert code == 1 and sent == []
    assert wants in capsys.readouterr().out


@pytest.mark.parametrize("more", [[], ["--resume"]])
def test_the_equals_form_is_refused_and_never_passed_over(
        place, field, tmp_path, monkeypatch, capsys, more):
    if more:
        _, _, first = leg(tmp_path, monkeypatch, place, {
            "tester.md": lambda w: ""})
        more = more + [first.name]
    capsys.readouterr()
    code, sent, _ = leg(tmp_path, monkeypatch, place, ACTS,
                        "--project=" + str(field), *more)
    said = capsys.readouterr().out
    assert code == 1 and sent == []
    assert "--project " + str(field) in said


def test_a_task_that_opens_with_the_flags_words_is_no_flag():
    for words in ("--project=x is ignored", "--project=x"):
        assert engine.given_project(["agentweft", "build", "--task",
                                     words]) is None


def test_a_bad_file_is_named_by_its_own_path(place, field, tmp_path,
                                             monkeypatch, capsys):
    field.write_text(NEVER + "sweets: many" + NL, encoding="utf-8")
    code, sent, _ = leg(tmp_path, monkeypatch, place, ACTS, "--project",
                        str(field))
    out = capsys.readouterr().out
    assert code == 1 and sent == []
    assert str(field.resolve()) + ": unknown key sweets" in out


def test_a_windows_editors_byte_order_mark_is_read_past(tmp_path):
    path = tmp_path / "web.yml"
    path.write_bytes(b"\xef\xbb\xbf" + NEVER.replace(NL, "\r\n").encode())
    assert project.hold(tmp_path, path).commits() == "never"


@pytest.mark.parametrize("which", ["the place's own", "named", "kept"])
def test_one_another_process_holds_for_a_moment_is_not_read_as_none(
        place, field, tmp_path, monkeypatch, which):
    project_yml(place, NEVER)
    project.keep(tmp_path, project.hold(place))
    opened, left = manifest.opened_shared, [2]

    def shared(path):
        left[0] -= 1
        if left[0] >= 0:
            raise PermissionError(13, "in use", str(path))
        return opened(path)

    monkeypatch.setattr(manifest, "opened_shared", shared)
    held = {"the place's own": lambda: project.hold(place),
            "named": lambda: project.hold(file=field),
            "kept": lambda: project.kept(tmp_path, place)}[which]()
    assert held.commits() == "never" and left == [-1]


def test_a_run_in_a_worktree_reads_the_named_file(place, field, tmp_path,
                                                  monkeypatch):
    seen = []

    def nothing(where):
        seen.append(1)
        return ""

    was = head(place)
    code, sent, folder = leg(tmp_path, monkeypatch, place, {
        "tester.md": nothing}, "--worktree", "--project", str(field))
    assert told(sent) == [True] and head(place) == was


def an_env(tmp_path, monkeypatch, place):
    (place / ".env").write_text("DATABASE_URL=x" + NL, encoding="utf-8")
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.setattr(settings, "PLACE_ENV", {})
    monkeypatch.chdir(place)


def test_the_names_the_named_file_declares_are_the_ones_a_dotenv_may_set(
        place, field, tmp_path, monkeypatch):
    project_yml(place, OWN)
    field.write_text(OWN + "env: [DATABASE_URL]" + NL, encoding="utf-8")
    an_env(tmp_path, monkeypatch, place)
    with pytest.raises(ValueError):
        engine.load_env(place)
    argv = ["agentweft", "build", "--project", str(field)]
    engine.load_env(place, engine.given_project(argv))
    assert settings.PLACE_ENV == {"DATABASE_URL": "x"}


def test_a_resume_with_no_flag_reads_those_names_from_the_run(
        place, field, tmp_path, monkeypatch):
    field.write_text(OWN + "env: [DATABASE_URL]" + NL, encoding="utf-8")
    _, _, first = leg(tmp_path, monkeypatch, place, {
        "tester.md": lambda w: ""}, "--project", str(field))
    field.unlink()
    monkeypatch.setattr(engine.begin.state, "RUNS", tmp_path / "runs")
    an_env(tmp_path, monkeypatch, place)
    for named in ([first.name], []):
        settings.PLACE_ENV.clear()
        engine.load_env(place, engine.given_project(
            ["agentweft", "build", "--resume"] + named))
        assert settings.PLACE_ENV == {"DATABASE_URL": "x"}


def test_the_help_and_the_flags_that_take_a_value_name_it(capsys):
    cli.cmd_help()
    assert "--project <file>" in capsys.readouterr().out
    assert "--project" in cli.VALUED


def test_one_step_reads_the_named_file_too(place, field, tmp_path,
                                           monkeypatch, capsys):
    sent = []

    def fake_call(prompt, timeout=None, cap=3, step="?", provider=None):
        sent.append(prompt)
        return "done", False

    monkeypatch.setattr(engine, "call", fake_call)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(os, "isatty", lambda fd: True)
    monkeypatch.setattr(sys, "argv", [
        "agentweft", "step", "build", "tester", "--workdir", str(place),
        "--flows", str(tmp_path / "flows"), "--project", str(field)])
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    assert cli.cmd_step() == 0
    assert commits.TOLD in sent[0]
