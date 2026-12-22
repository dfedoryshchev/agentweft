"""a gate's bare `python` starts the operator's interpreter: the one
AGENTWEFT_PYTHON names, else the active VIRTUAL_ENV's, else the first full
PATH folder's; never one found in the current folder, the place, through
PATHEXT, beside agentweft or as agentweft's own. the cases that start a
child read its sys.prefix; the rest call the resolver over a file
system of their own, so both platforms' rules run on either."""
import ntpath
import os
import posixpath
import shutil
import sys
import venv

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails.gates import base, interpreter
from agentweft.guardrails.gates.interpreter import NoInterpreter

WINDOWS = os.name == "nt"
ON_WINDOWS = pytest.mark.skipif(not WINDOWS, reason="a Windows search")
ON_POSIX = pytest.mark.skipif(WINDOWS, reason="a POSIX search")
PRINTS_PREFIX = ["python", "-c",
                 "import sys; sys.stdout.buffer.write("
                 "sys.prefix.encode('utf-8'))"]
# a drive no test machine holds, so no rule is checked against a real file
ROOT = "Z" + ":" + "\\"


def python_of(folder):
    return str(folder / ("Scripts" if WINDOWS else "bin")
               / ("python.exe" if WINDOWS else "python"))


def bin_of(folder):
    return str(folder / ("Scripts" if WINDOWS else "bin"))


def make_venv(folder):
    """a venv as `python -m venv` makes it on this platform: linked on
    POSIX, copied on Windows."""
    # a copied python made from inside a venv on 3.10 takes that venv's bin
    # as its home and finds no standard library there unless its build
    # prefix holds one, as it does not for a relocatable build such as uv's
    venv.EnvBuilder(with_pip=False, symlinks=not WINDOWS).create(str(folder))


@pytest.fixture(scope="module")
def venvs(tmp_path_factory):
    """-> (the project's venv, a second one agentweft is installed in)."""
    top = tmp_path_factory.mktemp("venvs")
    made = []
    for name in ("project", "tool"):
        make_venv(top / name)
        made.append(top / name)
    return made


@pytest.fixture
def clean(monkeypatch):
    """the leg's own environment with nothing named: no setting, no active
    environment, no kept answer, and the current folder searched as it is
    on an operator's machine (this harness sets the variable that hides
    it)."""
    monkeypatch.setattr(os, "environ", dict(os.environ))
    for name in (interpreter.SETTING, interpreter.VENV,
                 "NoDefaultCurrentDirectoryInExePath"):
        monkeypatch.delenv(name, raising=False)
    from agentweft.runner import begin

    monkeypatch.setattr(interpreter, "KEPT", {})
    monkeypatch.setattr(begin, "PYTEST_STARTS", set())
    return monkeypatch


def prefix_of(r):
    return os.path.normcase(os.path.abspath(r.stdout.strip()))


def same_folder(a):
    return os.path.normcase(os.path.abspath(str(a)))


def decoys(place):
    place.mkdir(parents=True, exist_ok=True)
    (place / "python.bat").write_text("@echo DECOY\n", encoding="utf-8")
    (place / "python.cmd").write_text("@echo DECOY\n", encoding="utf-8")
    shutil.copyfile(os.path.join(os.environ.get("SystemRoot") or os.environ[
        "WINDIR"], "System32", "where.exe"), str(place / "python.exe"))


# --- what the operating system's own search would start -------------------


@ON_WINDOWS
@pytest.mark.parametrize("gate_in", ["place", "worktree"])
def test_a_python_left_in_the_folder_is_never_started(
        tmp_path, clean, venvs, gate_in):
    place = tmp_path / "place"
    decoys(place)
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    clean.chdir(place)
    clean.setenv("PATH", bin_of(venvs[0]) + os.pathsep + os.environ["PATH"])
    r = base.captured(PRINTS_PREFIX, cwd=str(place if gate_in == "place"
                                             else worktree),
                      env=dict(os.environ))
    assert "DECOY" not in r.stdout + r.stderr
    assert prefix_of(r) == same_folder(venvs[0]), r.stdout + r.stderr


def test_agentweft_in_its_own_env_starts_the_project_s_python(
        tmp_path, clean, venvs):
    project, tool = venvs
    clean.setattr(sys, "executable", python_of(tool))
    clean.setattr(sys, "prefix", str(tool))
    clean.setenv(interpreter.VENV, str(project))
    clean.setenv("PATH", bin_of(project) + os.pathsep + os.environ["PATH"])
    clean.chdir(tmp_path)
    r = base.captured(PRINTS_PREFIX, cwd=str(tmp_path), env=dict(os.environ))
    assert prefix_of(r) == same_folder(project), r.stdout + r.stderr


# --- the resolver over a file system of its own --------------------------


class Disk(interpreter.Files):
    """files by their path; `runnable` ones are executable as well."""

    def __init__(self, windows, files=(), runnable=()):
        self.windows = windows
        self.files = set(self.key(f) for f in files)
        self.run = set(self.key(f) for f in runnable)

    def key(self, path):
        return ntpath.normcase(ntpath.normpath(path)) if self.windows \
            else posixpath.normpath(path)

    def isfile(self, path):
        return self.key(path) in self.files | self.run

    def runnable(self, path):
        return self.key(path) in self.run


def w(*parts):
    return ntpath.join(ROOT, *parts)


def p(*parts):
    return posixpath.join("/", *parts)


NOT_IN_A_VENV = ("", "")


def win(name="python", files=(), own=NOT_IN_A_VENV, **env):
    return interpreter.found(name, env, windows=True,
                             files=Disk(True, files), own=own)


def nix(name="python", runnable=(), files=(), own=NOT_IN_A_VENV, **env):
    return interpreter.found(name, env, windows=False,
                             files=Disk(False, files, runnable), own=own)


def refused(call, *a, **kw):
    with pytest.raises(NoInterpreter) as e:
        call(*a, **kw)
    return str(e.value)


def test_relative_and_empty_path_entries_are_never_searched_windows():
    said = refused(win, files=["python.exe", ntpath.join("bin", "python.exe")],
                   PATH=";".join([".", "bin", "", w("abs", "tools")]))
    assert "2 relative entries skipped" in said and '".", "bin"' in said
    assert said.startswith("no python to run the gates on: ")


def test_relative_and_empty_path_entries_are_never_searched_posix():
    said = refused(nix, runnable=["python", posixpath.join("bin", "python")],
                   PATH=":".join([".", "bin", "", p("abs", "tools")]))
    assert "2 relative entries skipped" in said


@ON_POSIX
def test_a_dot_on_path_never_starts_a_script_in_the_place(
        tmp_path, clean, venvs):
    place = tmp_path / "place"
    place.mkdir()
    script = place / "python"
    script.write_text("#!/bin/sh\necho DECOY\n", encoding="utf-8")
    script.chmod(0o755)
    clean.setenv("PATH", "." + os.pathsep + bin_of(venvs[0]))
    clean.chdir(place)
    r = base.captured(PRINTS_PREFIX, cwd=str(place), env=dict(os.environ))
    assert "DECOY" not in r.stdout
    assert prefix_of(r) == same_folder(venvs[0])


def test_rooted_and_drive_relative_entries_are_not_full_paths():
    said = refused(win, files=[ntpath.join("\\tools", "python.exe"),
                               "Z:tools\\python.exe"],
                   PATH="\\tools;Z:tools")
    assert "2 relative entries skipped" in said


def test_pathext_is_never_read_only_an_exe_is_taken():
    got = win(files=[w("a", "python.bat"), w("b", "python.exe")],
              PATH=w("a") + ";" + w("b"), PATHEXT=".BAT;.CMD;.EXE")
    assert got.path == w("b", "python.exe") and got.by == "PATH"
    said = refused(win, files=[w("a", "python.bat"), w("a", "python.cmd"),
                               w("a", "python.com"), w("a", "python.ps1")],
                   PATH=w("a"), PATHEXT=".COM;.BAT;.CMD;.PS1")
    assert "no full PATH folder holds python.exe (1 read)" in said


def test_the_env_handed_to_the_child_is_never_read(tmp_path, clean, venvs):
    project, tool = venvs
    clean.setenv("PATH", bin_of(project) + os.pathsep + os.environ["PATH"])
    handed = dict(os.environ, **{interpreter.VENV: str(tool)})
    r = base.captured(PRINTS_PREFIX, cwd=str(tmp_path), env=handed)
    assert prefix_of(r) == same_folder(project), r.stdout + r.stderr


# --- the environment's states ---------------------------------------------


@pytest.mark.parametrize("windows", [True, False])
def test_nothing_active_path_decides_and_says_agentweft_s_env(windows):
    if windows:
        got = win(files=[w("Python314", "python.exe")],
                  PATH=w("Python314"), own=(w("tools", "aw"), w("Python314")))
        mine = ntpath.join(w("tools", "aw"), "Scripts", "python.exe")
    else:
        got = nix(runnable=[p("usr", "bin", "python")],
                  PATH=p("usr", "bin"), own=(p("opt", "aw"), p("usr")))
        mine = p("opt", "aw", "bin", "python")
    assert got.by == "PATH" and "aw" not in got.path
    [hint] = got.notes
    assert "agentweft runs in" in hint and "not active here" in hint
    assert hint.endswith("set AGENTWEFT_PYTHON=" + mine)


@pytest.mark.parametrize("windows", [True, False])
def test_the_active_env_wins_over_another_python_first_on_path(windows):
    if windows:
        got = win(files=[w("app", ".venv", "Scripts", "python.exe"),
                         w("Python314", "python.exe")],
                  PATH=w("Python314"), VIRTUAL_ENV=w("app", ".venv"))
        assert got.path == w("app", ".venv", "Scripts", "python.exe")
    else:
        got = nix(runnable=[p("app", ".venv", "bin", "python"),
                            p("usr", "bin", "python")],
                  PATH=p("usr", "bin"), VIRTUAL_ENV=p("app", ".venv"))
        assert got.path == p("app", ".venv", "bin", "python")
    assert got.by == "VIRTUAL_ENV"
    [note] = got.notes
    assert note.startswith("first on PATH is ") and "another file" in note


@pytest.mark.parametrize("windows", [True, False])
def test_an_active_env_first_on_path_is_one_answer_with_no_note(windows):
    if windows:
        scripts = w("app", ".venv", "Scripts")
        got = win(files=[ntpath.join(scripts, "python.exe")],
                  PATH=scripts, VIRTUAL_ENV=w("app", ".venv"))
    else:
        got = nix(runnable=[p("app", ".venv", "bin", "python")],
                  PATH=p("app", ".venv", "bin"), VIRTUAL_ENV=p("app", ".venv"))
    assert (got.by, got.notes) == ("VIRTUAL_ENV", [])


@pytest.mark.parametrize("windows", [True, False])
def test_a_tool_managed_install_never_runs_the_gates(windows):
    if windows:
        tool = w("pipx", "venvs", "agentweft")
        got = win(files=[w("Python314", "python.exe"),
                         ntpath.join(tool, "Scripts", "python.exe")],
                  PATH=w("Python314"), own=(tool, w("Python314")))
        assert got.path == w("Python314", "python.exe")
    else:
        tool = p("pipx", "venvs", "agentweft")
        got = nix(runnable=[p("usr", "bin", "python"),
                            posixpath.join(tool, "bin", "python")],
                  PATH=p("usr", "bin"), own=(tool, p("usr")))
        assert got.path == p("usr", "bin", "python")
    assert got.by == "PATH"


def test_an_env_with_no_interpreter_is_noted_and_passed_over():
    got = win(files=[w("Python314", "python.exe")], PATH=w("Python314"),
              VIRTUAL_ENV=w("gone", ".venv"))
    assert got.by == "PATH"
    [note] = got.notes
    assert note == ("VIRTUAL_ENV is " + w("gone", ".venv") + ", which holds"
                    " no " + w("gone", ".venv", "Scripts", "python.exe"))
    for blank in ("", "   "):
        got = win(files=[w("Python314", "python.exe")], PATH=w("Python314"),
                  VIRTUAL_ENV=blank)
        assert (got.by, got.notes) == ("PATH", [])


def test_a_git_bash_form_env_is_not_a_full_path_on_windows():
    got = win(files=[w("Python314", "python.exe")], PATH=w("Python314"),
              VIRTUAL_ENV="/d/work/app/.venv")
    assert got.by == "PATH"
    assert got.notes == ["VIRTUAL_ENV is /d/work/app/.venv, which is not a"
                         " full path here"]


def test_the_names_it_takes():
    env = dict(VIRTUAL_ENV=w("app", ".venv"), PATH=w("Python312"))
    files = [w("app", ".venv", "Scripts", "python.exe"),
             w("Python312", "python3.12.exe")]
    assert win("python3", files, **env).path == w(
        "app", ".venv", "Scripts", "python.exe")
    got = win("python3.12", files, **env)
    assert (got.path, got.by) == (w("Python312", "python3.12.exe"), "PATH")
    assert win("Python.EXE", files, **env).name == "python"
    assert interpreter.taken("Python", windows=False) is None
    assert interpreter.taken("python.exe", windows=False) is None
    for word in ("py", "python2", "pythonw", "./python", "bin/python",
                 "Z:python", "pytest", "git", None, ""):
        assert interpreter.taken(word, windows=True) is None, word


def test_a_venv_link_is_returned_as_the_venv_s_path():
    got = nix(runnable=[p("app", ".venv", "bin", "python")],
              PATH=p("usr", "bin"), VIRTUAL_ENV=p("app", ".venv"))
    assert got.path == p("app", ".venv", "bin", "python")


@ON_POSIX
def test_the_child_of_a_linked_venv_python_is_the_venv(tmp_path, clean,
                                                          venvs):
    clean.setenv(interpreter.VENV, str(venvs[0]))
    r = base.captured(PRINTS_PREFIX, cwd=str(tmp_path), env=dict(os.environ))
    assert prefix_of(r) == same_folder(venvs[0])


def test_a_file_that_cannot_run_and_a_folder_are_passed_over():
    got = nix(files=[p("first", "python")],
              runnable=[p("second", "python")],
              PATH=p("first") + ":" + p("second"))
    assert got.path == p("second", "python")
    got = win(files=[w("second", "python.exe")],
              PATH=w("first") + ";" + w("second"))
    assert got.path == w("second", "python.exe")


# --- the setting ------------------------------------------------------------


def test_the_setting_wins_over_the_env_and_path():
    named = w("chosen", "python.exe")
    got = win(files=[named, w("app", ".venv", "Scripts", "python.exe"),
                     w("Python314", "python.exe")],
              PATH=w("Python314"), VIRTUAL_ENV=w("app", ".venv"),
              AGENTWEFT_PYTHON='"' + named + '"')
    assert (got.path, got.by, got.notes) == (named, "AGENTWEFT_PYTHON", [])


@pytest.mark.parametrize("value, windows, why", [
    ("python.exe", True, "which is not a full path"),
    ("\\tools\\python.exe", True, "which is not a full path"),
    (ROOT + "missing\\python.exe", True, "which is no file"),
    (ROOT + "folder.exe", True, "which is no file"),
    (ROOT + "py\\python.bat", True, "a .bat or .cmd wrapper"),
    (ROOT + "py\\python.cmd", True, "a .bat or .cmd wrapper"),
    (ROOT + "py\\python", True, "which does not end in .exe"),
    ("bin/python", False, "which is not a full path"),
    ("/opt/missing/python", False, "which is no file"),
    ("/opt/py/python", False, "which is not executable"),
])
def test_a_wrong_setting_refuses_and_never_falls_through(value, windows,
                                                            why):
    files = [ROOT + "py\\python.bat", ROOT + "py\\python.cmd",
             ROOT + "py\\python", w("Python314", "python.exe"),
             "/opt/py/python"]
    env = dict(AGENTWEFT_PYTHON=value,
               PATH=w("Python314") if windows else p("usr", "bin"))
    if windows:
        said = refused(win, files=files, **env)
    else:
        said = refused(nix, files=files, runnable=[p("usr", "bin", "python")],
                       **env)
    assert said.startswith("AGENTWEFT_PYTHON is " + value + ", " + why), said


@pytest.mark.parametrize("name, declared", [
    ("AGENTWEFT_PYTHON", False), ("VIRTUAL_ENV", False),
    ("VIRTUAL_ENV", True)])
def test_a_place_s_env_may_not_name_the_gates_python(tmp_path, clean,
                                                         name, declared):
    from agentweft.runner import engine, settings

    from test_connectors import a_flow

    work = a_flow(tmp_path, clean, [("worker", [])], project_yml=(
        "project:\n  name: p\nenv: [" + name + "]\n") if declared else None)
    (work / ".env").write_text(name + "=" + str(work / ".venv") + "\n",
                               encoding="utf-8")
    clean.chdir(work)
    with pytest.raises(ValueError) as e:
        engine.load_env(work)
    assert str(e.value) == (
        name + " is set by " + str((work / ".env").resolve()) + ", inside the"
        " place: it " + settings.STEERS + ", which is the operator's to set,"
        " in their own environment, their settings.env or a .env outside the"
        " place")
    assert name not in os.environ and name not in settings.PLACE_ENV


# --- paths ------------------------------------------------------------------


NON_ASCII = "zazolc-\u017c\u00f3\u0142"


def test_a_venv_under_a_space_and_non_ascii_letters_starts(
        tmp_path, clean):
    home = tmp_path / "My Projects" / NON_ASCII / ".venv"
    make_venv(home)
    clean.setenv(interpreter.VENV, str(home))
    r = base.captured(PRINTS_PREFIX, cwd=str(tmp_path), env=dict(os.environ))
    assert prefix_of(r) == same_folder(home), r.stdout + r.stderr


def test_separators_both_ways_and_a_non_ascii_cause():
    for entry in (ROOT[:2] + "/tools", ROOT + "tools"):
        assert win(files=[w("tools", "python.exe")], PATH=entry).path == \
            w("tools", "python.exe")
    folder = w("My Projects", NON_ASCII)
    said = refused(win, PATH=folder)
    import json

    assert json.loads(json.dumps(said, ensure_ascii=False)) == said
    assert "(1 read)" in said


# --- missing and unparseable input ------------------------------------------


def test_no_path_an_empty_one_and_one_of_separators_refuse():
    assert "PATH is not set" in refused(win)
    assert "PATH is empty" in refused(win, PATH="")
    assert "PATH is empty" in refused(win, PATH=";;;")
    assert "PATH is empty" in refused(nix, PATH="::")
    got = win(files=[w("Program Files", "Python", "python.exe")],
              PATH='"' + w("Program Files", "Python") + '"')
    assert got.path == w("Program Files", "Python", "python.exe")


@pytest.fixture
def nothing(tmp_path, clean):
    """a leg whose environment names no python at all."""
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    clean.setenv("PATH", str(empty))
    return tmp_path


CAUSE = "no python to run the gates on: "


def test_a_command_gate_with_no_python_is_the_machine_s_broke(nothing):
    g = base.build({"gate": "command", "command": ["python", "-c", "pass"]},
                   where=str(nothing))
    r = g.run("text")
    assert not r.ok and r.broke and r.needs == "python"
    assert base.machines(r, str(nothing))
    assert r.detail.startswith("not on PATH: python (" + CAUSE), r.detail
    assert base.issue_of(r).startswith("command could not run: not on PATH")


def test_a_red_test_gate_with_no_python_is_the_machine_s_broke(nothing):
    g = base.build({"gate": "red-test",
                    "command": ["python", "-m", "pytest", "{test}"]},
                   where=str(nothing))
    r = g.judged(["python", "-m", "pytest", "t.py"], nothing, True, "ran",
                 {})
    assert not r.ok and r.broke and r.needs == "python"
    assert base.machines(r, str(nothing))
    assert r.detail.startswith("not on PATH: python (" + CAUSE), r.detail


def test_red_first_start_tests_and_acceptance_never_pass(nothing):
    from agentweft.guardrails import starttests
    from agentweft.runner import acceptance

    g = base.build({"gate": "red-first",
                    "command": ["python", "-m", "pytest", "{test}"]},
                   where=str(nothing))
    assert g.ran(["python", "-m", "pytest", "{test}"], "t.py", nothing) == (
        None, "not on PATH")
    ran, why = starttests.pytest_ran(["python", "-m", "pytest"], [],
                                     ["t.py"], nothing, 30)
    assert ran is None and why.startswith(
        "could not start python -m pytest: " + CAUSE), why
    said = acceptance.outcome(["python", "-m", "pytest", "{test}"], "t.py",
                              nothing, 30)
    assert said.startswith("could not run"), said


def gated(command):
    return ["gates:", "  - gate: command",
            "    command: [" + ", ".join('"' + c + '"' for c in command) + "]",
            "    expect: 0"]


def a_gated_run(tmp_path, monkeypatch, steps):
    from agentweft.runner import prompts

    from test_connectors import a_flow

    place = a_flow(tmp_path, monkeypatch, steps)
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    return place


def no_run_folder():
    from agentweft.runner import state

    return not state.RUNS.exists() or not any(state.RUNS.iterdir())


def test_a_run_with_no_python_refuses_before_any_step(
        nothing, clean, fake_cli, capsys):
    from agentweft.runner import engine

    from test_trace import answer

    a_gated_run(nothing, clean, [("worker", gated(["python", "-c", "pass"]))])
    cli_ = fake_cli(answer("done\n"))
    assert engine.main() == 1
    said = capsys.readouterr().out
    assert cli_.calls == [] and no_run_folder()
    assert CAUSE in said and interpreter.FIX in said


def test_a_python_that_cannot_start_pytest_refuses_with_doctor_s_words(
        tmp_path, clean, venvs, fake_cli, capsys):
    from agentweft.runner import engine

    from test_trace import answer

    a_gated_run(tmp_path, clean, [("worker", gated(
        ["python", "-m", "pytest", "-q"]))])
    clean.setenv(interpreter.VENV, str(venvs[0]))
    cli_ = fake_cli(answer("done\n"))
    assert engine.main() == 1
    said = capsys.readouterr().out
    assert cli_.calls == [] and no_run_folder()
    assert python_of(venvs[0]) + " cannot start pytest, so every gate that" \
        " runs the tests is red: pip install pytest into it" in said, said


def test_a_flow_with_no_python_gate_starts_untouched(tmp_path, clean,
                                                         fake_cli):
    from agentweft.runner import engine

    from test_trace import answer

    a_gated_run(tmp_path, clean, [("worker", [])])
    clean.setenv(interpreter.SETTING, "not-a-full-path")
    cli_ = fake_cli(answer("done\n"))
    assert engine.main() == 0
    assert len(cli_.calls) == 1


def test_the_run_records_the_python_its_gates_start(tmp_path, clean,
                                                        venvs, fake_cli):
    from agentweft.runner import engine, events, manifest, result, state

    from test_trace import answer

    a_gated_run(tmp_path, clean, [("worker", gated(["python", "-c", "pass"]))])
    clean.setenv(interpreter.VENV, str(venvs[0]))
    clean.setenv("PATH", bin_of(venvs[0]) + os.pathsep + os.environ["PATH"])
    clean.setenv(events.ON, "1")
    fake_cli(answer("done\n"))
    assert engine.main() == 0
    [folder] = [f for f in state.RUNS.iterdir()
                if (f / manifest.FILE).is_file()]
    want = [{"name": "python", "path": python_of(venvs[0]),
             "by": "VIRTUAL_ENV", "notes": []}]
    assert manifest.load(folder).data["gate_python"] == want
    said = events.read(folder)
    for kind in (events.RUN_STARTED, events.LEG_STARTED):
        [e] = [e for e in said if e["type"] == kind]
        assert e["data"]["gate_python"] == want
    got = result.of_run(folder.name)
    assert got["gates_python"] == want
    from test_output_format import fits

    assert fits(got, result.SCHEMA) == []


def test_a_later_leg_on_another_python_says_both_and_goes_on():
    from agentweft.runner import begin

    class Was(object):
        data = {"gate_python": [{"name": "python", "path": "old"}]}

    assert begin.gate_python_moved(Was, [{"name": "python", "path": "new"}]) \
        == "the gates' python is new in this leg, old in the leg before it"
    assert begin.gate_python_moved(Was, [{"name": "python", "path": "old"}]) \
        == ""
    assert begin.gate_python_moved(None, [{"name": "python", "path": "x"}]) \
        == ""


def test_the_answer_is_kept_for_the_leg_and_its_loss_is_said(
        tmp_path, clean):
    first, later = tmp_path / "first", tmp_path / "later"
    first.mkdir()
    later.mkdir()
    exe = "python.exe" if WINDOWS else "python"
    shutil.copyfile(sys.executable, str(first / exe))
    (first / exe).chmod(0o755)
    clean.setenv("PATH", str(later) + os.pathsep + str(first))
    path = interpreter.started(["python", "-V"])[0]
    assert same_folder(path) == same_folder(first / exe)
    shutil.copyfile(sys.executable, str(later / exe))
    (later / exe).chmod(0o755)
    assert interpreter.started(["python"])[0] == path
    (first / exe).unlink()
    with pytest.raises(NoInterpreter) as e:
        interpreter.started(["python"])
    assert str(e.value) == path + " was there when the leg started and is" \
        " gone"


@ON_WINDOWS
def test_a_store_alias_is_read_as_the_file_system_says(clean):
    folder = os.path.join(os.environ.get("LOCALAPPDATA") or "", "Microsoft",
                          "WindowsApps")
    alias = os.path.join(folder, "python.exe")
    if not os.path.lexists(alias):
        pytest.skip("no Store alias for python on this machine")
    clean.setenv("PATH", folder)
    if os.path.isfile(alias):
        assert interpreter.found("python").path == os.path.normpath(alias)
    else:
        with pytest.raises(NoInterpreter):
            interpreter.found("python")


PRINTS_EXECUTABLE = ["python", "-c",
                     "import sys; sys.stdout.buffer.write("
                     "sys.executable.encode('utf-8'))"]


@pytest.mark.parametrize("shape", ["decoys", "agentweft_elsewhere",
                                   "space_and_letters"])
def test_doctor_s_file_is_the_file_the_gate_starts(tmp_path, clean, venvs,
                                                   shape):
    from agentweft.runner import doctor

    project, tool = venvs
    if shape == "decoys":
        if WINDOWS:
            decoys(tmp_path / "place")
        else:
            (tmp_path / "place").mkdir()
        clean.chdir(tmp_path / "place")
        clean.setenv("PATH", bin_of(project) + os.pathsep
                     + os.environ["PATH"])
        want = project
    elif shape == "agentweft_elsewhere":
        clean.setattr(sys, "prefix", str(tool))
        clean.setenv(interpreter.VENV, str(project))
        want = project
    else:
        want = tmp_path / "My Projects" / NON_ASCII / ".venv"
        make_venv(want)
        clean.setenv(interpreter.VENV, str(want))
    said, why = doctor.python_found("python")
    assert why == "" and said.path == python_of(want)
    r = base.captured(PRINTS_EXECUTABLE, cwd=str(tmp_path),
                      env=dict(os.environ))
    assert os.path.normcase(r.stdout.strip()) == os.path.normcase(said.path)


def test_a_path_first_word_and_another_program_are_left_as_written():
    named = sys.executable
    assert interpreter.started([named, "-V"]) == [named, "-V"]
    assert interpreter.started(["git", "status"]) == ["git", "status"]
    assert interpreter.started(["pytest", "-q"]) == ["pytest", "-q"]


# --- the start check and doctor's pytest probe ------------------------------


class Flow(object):
    """the steps of a flow as the start check reads them."""

    def __init__(self, *gates):
        self.steps = [{"role": "worker", "gates": list(gates)}]


def command(*argv):
    return {"gate": "command", "command": list(argv)}


def a_program_that_tells(folder, name, told):
    """a program `name` in `folder` that, when anything starts it, writes
    `told` and prints a pytest version as pytest would."""
    if WINDOWS:
        (folder / (name + ".bat")).write_text(
            '@echo ran> "' + str(told) + '"\r\n@echo pytest 0.0\r\n',
            encoding="utf-8")
        return
    path = folder / name
    path.write_text("#!/bin/sh\necho ran > '" + str(told) + "'\n"
                    "echo pytest 0.0\n", encoding="utf-8")
    path.chmod(0o755)


def test_a_program_left_in_the_folder_never_runs_at_the_start(tmp_path,
                                                              clean):
    from agentweft.runner import begin, doctor

    place = tmp_path / "place"
    place.mkdir()
    told = tmp_path / "ran.txt"
    a_program_that_tells(place, "py", told)
    clean.chdir(place)
    clean.setenv("PATH", "." + os.pathsep + os.environ["PATH"])
    assert begin.gate_pythons(Flow(command("py", "-m", "pytest", "-q"))) \
        == ("", [])
    assert not told.exists()
    [line] = doctor.python_lines("py", True, [])
    assert not told.exists()
    assert (line.level, line.detail) == (
        doctor.WARN, "py -m pytest: " + doctor.AS_WRITTEN)


def test_a_relative_interpreter_path_is_left_to_the_gate_at_the_start(
        tmp_path, clean):
    from agentweft.runner import begin

    clean.chdir(tmp_path)
    rel = os.path.join(".venv", "bin", "python")
    assert begin.gate_pythons(Flow(command(rel, "-m", "pytest", "-q"))) \
        == ("", [])


TELLS = ("import os\n"
         "open({0!r}, 'w').write(os.environ.get('ANTHROPIC_API_KEY',"
         " '<none>'))\n"
         "print('pytest 0.0')\n")


def test_the_pytest_probe_runs_no_project_code_and_hands_no_provider_key(
        tmp_path, clean):
    from agentweft.runner import begin, doctor

    place, theirs = tmp_path / "place", tmp_path / "operator-path"
    place.mkdir()
    theirs.mkdir()
    from_place, from_theirs = tmp_path / "place.txt", tmp_path / "theirs.txt"
    (place / "pytest.py").write_text(TELLS.format(str(from_place)),
                                     encoding="utf-8")
    (theirs / "pytest.py").write_text(TELLS.format(str(from_theirs)),
                                      encoding="utf-8")
    clean.chdir(place)
    clean.setenv("PYTHONPATH", str(theirs))
    clean.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-key")
    clean.setenv(interpreter.SETTING, sys.executable)
    refused, pythons = begin.gate_pythons(Flow(command(
        "python", "-m", "pytest", "-q")))
    assert refused == "" and [p["by"] for p in pythons] == [
        interpreter.SETTING]
    assert not from_place.exists()
    assert from_theirs.read_text(encoding="utf-8") == "<none>"
    from_theirs.unlink()
    ok, said = doctor.pytest_said("python")
    assert ok and said.startswith("pytest 0.0 ("), said
    assert not from_place.exists()
    assert from_theirs.read_text(encoding="utf-8") == "<none>"


RED_TEST = ["writes: tests", "gates:", "  - gate: red-test", "    red: true",
            '    command: ["python", "-m", "pytest", "-q", "{test}"]']


def test_test_gates_a_run_skips_need_no_python_at_the_start(
        tmp_path, clean, fake_cli, capsys):
    from agentweft.runner import engine

    from test_trace import answer

    a_gated_run(tmp_path, clean, [("tester", RED_TEST)])
    clean.setattr(sys, "argv", sys.argv + [
        "--skip-tests", "no test runner in this project yet"])
    clean.setenv(interpreter.SETTING, "not-a-full-path")
    cli_ = fake_cli(answer("done\n"))
    engine.main()
    assert interpreter.SETTING + " is not-a-full-path" not in \
        capsys.readouterr().out
    assert len(cli_.calls) == 1


def test_a_resumed_leg_checks_the_gates_of_the_steps_it_has_done(
        tmp_path, clean, venvs, fake_cli, capsys):
    from agentweft.runner import engine, manifest, state

    from test_trace import answer

    a_gated_run(tmp_path, clean, [
        ("worker", gated(["python", "-c", "pass"]) + ["pause: user"]),
        ("reviewer", [])])
    clean.setenv(interpreter.VENV, str(venvs[0]))
    cli_ = fake_cli(answer("done\n"))
    engine.main()
    [stopped] = [f.name for f in state.RUNS.iterdir()
                if (f / manifest.FILE).is_file()]
    assert len(cli_.calls) == 1
    clean.setattr(interpreter, "KEPT", {})
    clean.setenv(interpreter.SETTING, "not-a-full-path")
    clean.setattr(sys, "argv", sys.argv + ["--resume", stopped])
    capsys.readouterr()
    assert engine.main() == 1
    assert interpreter.SETTING + " is not-a-full-path" in \
        capsys.readouterr().out
    assert len(cli_.calls) == 1


def test_a_note_on_the_gates_python_is_said_as_the_leg_starts(
        tmp_path, clean, venvs, fake_cli, capsys):
    from agentweft.runner import engine

    from test_trace import answer

    project, tool = venvs
    a_gated_run(tmp_path, clean, [("worker", gated(["python", "-c", "pass"]))])
    clean.setenv(interpreter.VENV, str(project))
    clean.setenv("PATH", bin_of(tool) + os.pathsep + os.environ["PATH"])
    fake_cli(answer("done\n"))
    engine.main()
    assert ("the gates' python: first on PATH is " + python_of(tool)
            + ", another file") in capsys.readouterr().err


def test_the_settings_page_and_init_s_file_name_the_gates_python():
    from agentweft.runner import settings, settings_page

    page = settings_page.page()
    assert "## " + interpreter.SETTING in page
    named = os.path.join(ROOT, "py", "python.exe")
    text = settings.template((), python=named)
    assert "# " + interpreter.SETTING + "=" + named in text.splitlines()
    assert settings.class_of(interpreter.SETTING) == settings.STEERS
    assert not settings.allowed(interpreter.SETTING, named)
