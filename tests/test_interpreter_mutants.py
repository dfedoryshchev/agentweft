"""what the resolver of the gates' python says and finds, held exactly:
each case here kills a mutant the resolver's own tests let through."""
import os

import pytest

from agentweft.guardrails.gates import interpreter
from agentweft.guardrails.gates.interpreter import NoInterpreter

NOT_IN_A_VENV = ("", "")


class Disk(object):
    def __init__(self, *runnable):
        self.run = set(runnable)

    def isfile(self, path):
        return path in self.run

    def runnable(self, path):
        return path in self.run


def nix(env, *runnable, own=NOT_IN_A_VENV):
    return interpreter.found("python3", env, windows=False,
                             files=Disk(*runnable), own=own)


def win(env, *files):
    return interpreter.found("python", env, windows=True, files=Disk(*files),
                             own=NOT_IN_A_VENV)


def refused(call, *a, **kw):
    with pytest.raises(NoInterpreter) as e:
        call(*a, **kw)
    assert (e.value.errno, e.value.strerror) == (2, e.value.cause)
    return str(e.value)


OWN = ("/opt/aw", "/usr")
HINT = ("agentweft runs in /opt/aw, which is not active here: activate it"
        " or set AGENTWEFT_PYTHON=/opt/aw/bin/python3")


def test_agentweft_s_own_environment_is_named_beside_the_one_first_on_path():
    got = nix({"PATH": "/usr/bin"}, "/usr/bin/python3", own=OWN)
    assert (got.name, got.path, got.by) == ("python3", "/usr/bin/python3",
                                            "PATH")
    assert got.notes == ["the gates run on /usr/bin/python3 (first on"
                         " PATH); " + HINT]
    assert got.said() == "/usr/bin/python3, first on PATH"


@pytest.mark.parametrize("env, runnable, own, notes", [
    ({"PATH": "/opt/aw/bin"}, "/opt/aw/bin/python3", OWN, []),
    ({"PATH": "/opt/aw/bin"}, "/opt/aw/bin/python3", ("/opt/aw/", "/usr"),
     []),
    ({"PATH": "/opt/aX/bin"}, "/opt/aX/bin/python3", ("/opt/aX", "/usr"),
     []),
    ({"PATH": "/usr/bin"}, "/usr/bin/python3", ("/", "/usr"), []),
    ({"PATH": "/usr/bin"}, "/usr/bin/python3", ("/opt/py", "/opt/py"), []),
    ({"PATH": "/usr/bin", "VIRTUAL_ENV": "/v"}, "/usr/bin/python3", OWN,
     ["VIRTUAL_ENV is /v, which holds no /v/bin/python3"]),
    ({"PATH": "rel:/usr/bin"}, "/usr/bin/python3", NOT_IN_A_VENV,
     ['PATH entries passed over as not full paths: "rel"'])],
    ids=["the hit is in it", "its prefix ends in a slash",
         "its prefix ends in a letter x", "it is the root",
         "it is the base install", "another environment is active",
         "a relative PATH entry"])
def test_no_hint_when_agentweft_s_environment_is_the_gates_or_not_its_own(
        env, runnable, own, notes):
    assert nix(env, runnable, own=own).notes == notes


def test_a_hint_is_cased_as_the_platform_cases_paths():
    got = nix({"PATH": "/opt/aw/bin"}, "/opt/aw/bin/python3",
              own=("/opt/AW", "/usr"))
    assert len(got.notes) == 1 and "agentweft runs in /opt/AW" in \
        got.notes[0]


def test_with_nothing_on_path_the_refusal_ends_on_the_hint_alone():
    said = refused(nix, {"PATH": "/a:/b"}, own=OWN)
    assert said.endswith("(2 read). " + interpreter.FIX + "; " + HINT)
    assert "no full PATH folder holds python3 (2 read)" in said


@pytest.mark.parametrize("env, why", [
    ({}, "VIRTUAL_ENV is not set; PATH is not set"),
    ({"PATH": ":"}, "VIRTUAL_ENV is not set; PATH is empty"),
    ({"PATH": "rel:/a"}, "VIRTUAL_ENV is not set; no full PATH folder"
     ' holds python3 (1 read, 1 relative entries skipped: "rel")'),
    ({"PATH": "rel:/a", "VIRTUAL_ENV": "/v"}, "VIRTUAL_ENV is /v, which"
     ' holds no /v/bin/python3; no full PATH folder holds python3 (1 read,'
     ' 1 relative entries skipped: "rel")')],
    ids=["no PATH", "an empty PATH", "nothing on PATH",
         "an environment that holds none"])
def test_with_nothing_to_run_the_refusal_says_why_in_these_words(env, why):
    assert refused(nix, env) == ("no python3 to run the gates on:"
                                 " AGENTWEFT_PYTHON is not set; " + why
                                 + ". " + interpreter.FIX)


@pytest.mark.parametrize("env", [
    {"PATH": "::/usr/bin"}, {"PATH": "/usr/bin", "AGENTWEFT_PYTHON": '""'}],
    ids=["an empty PATH entry", "a setting of two quotes"])
def test_an_empty_entry_or_setting_is_passed_over(env):
    got = nix(env, "/usr/bin/python3")
    assert (got.path, got.by) == ("/usr/bin/python3", "PATH")


@pytest.mark.parametrize("call, named, wrong", [
    (nix, "python3", "which is not a full path"),
    (win, "C:\\x\\py.bat", "a .bat or .cmd wrapper, which parses the"
     " arguments again")],
    ids=["not a full path", "a windows wrapper"])
def test_a_wrong_setting_is_refused_in_these_words(call, named, wrong):
    assert refused(call, {"AGENTWEFT_PYTHON": named}) == (
        "AGENTWEFT_PYTHON is " + named + ", " + wrong + ": set it to the"
        " full path of the interpreter the gates start")


@pytest.mark.parametrize("env, files, path, by", [
    ({"Path": "C:\\Py"}, ["C:\\Py\\python.exe"], "C:\\Py\\python.exe",
     "PATH"),
    ({"agentweft_python": "C:/Py/python.exe"}, ["C:/Py/python.exe"],
     "C:\\Py\\python.exe", "AGENTWEFT_PYTHON"),
    ({"virtual_env": "C:/v"}, ["C:/v\\Scripts\\python.exe"],
     "C:\\v\\Scripts\\python.exe", "VIRTUAL_ENV"),
    ({"Path": "\\\\srv\\py"}, ["\\\\srv\\py\\python.exe"],
     "\\\\srv\\py\\python.exe", "PATH"),
    ({"Path": "//srv/py"}, ["//srv/py\\python.exe"],
     "\\\\srv\\py\\python.exe", "PATH")],
    ids=["PATH in any case", "the setting in any case",
         "VIRTUAL_ENV in any case", "a share", "a share with slashes"])
def test_on_windows_a_name_in_any_case_is_read_and_its_path_normalized(
        env, files, path, by):
    got = win(env, *files)
    assert (got.name, got.path, got.by) == ("python", path, by)
    assert got.notes == []


def test_on_windows_path_s_hit_in_another_case_is_the_same_file():
    got = win({"Path": "C:\\V\\Scripts", "VIRTUAL_ENV": "C:\\v"},
              "C:\\v\\Scripts\\python.exe",
              "C:\\V\\Scripts\\python.exe")
    assert (got.by, got.notes) == ("VIRTUAL_ENV", [])


def test_a_kept_interpreter_is_found_in_the_environ_given_on_disk(
        tmp_path, monkeypatch):
    monkeypatch.setattr(interpreter, "KEPT", {})
    name = "python3.exe" if os.name == "nt" else "python3"
    (tmp_path / "a" / name).mkdir(parents=True)
    (tmp_path / "b").mkdir()
    exe = tmp_path / "b" / name
    exe.write_text("")
    exe.chmod(0o755)
    path = str(tmp_path / "a") + os.pathsep + str(tmp_path / "b")
    assert interpreter.kept("python3", {"PATH": path}).path == str(exe)
