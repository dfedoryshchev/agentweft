"""doctor names the agentweft and the python a Claude Code session started
from this shell finds on its PATH, and which shell that is: Git Bash and
PowerShell keep PATH apart, so an environment active in one is not in the
other."""
import os
import stat
import sys
from pathlib import Path

sys.path.insert(0, ".")
from agentweft.runner import doctor

EXE = ".exe" if sys.platform == "win32" else ""


def program(folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / (name + EXE)
    p.write_text("", encoding="utf-8")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return p


def environ(*folders, **more):
    out = {"PATH": os.pathsep.join(str(f) for f in folders)}
    if sys.platform == "win32":
        out["PATHEXT"] = os.environ.get("PATHEXT", ".EXE")
    out.update(more)
    return out


def names(line, *paths):
    """whether `line` names each of `paths`, as the OS compares names (on
    Windows the extension comes back in PATHEXT's case)."""
    said = os.path.normcase(line.detail)
    return all(os.path.normcase(str(p)) in said for p in paths)


def test_this_install_on_path_is_ok_and_named_with_the_shell(tmp_path):
    scripts = tmp_path / "venv" / "Scripts"
    found = program(scripts, "agentweft")
    py = program(scripts, "python")
    line = doctor.shell_line(environ(scripts, MSYSTEM="MINGW64"),
                             scripts=scripts, executable=py)
    assert line.level == doctor.OK and line.what == "shell"
    assert "Git Bash" in line.detail
    assert names(line, found, py)


def test_a_name_the_session_s_own_shell_would_not_find_is_said(tmp_path):
    scripts = tmp_path / "venv" / "Scripts"
    found = program(scripts, "agentweft")
    py = program(scripts, "python")
    before = tmp_path / "before"
    before.mkdir()

    def said(**more):
        return doctor.shell_line(environ(scripts, **more), scripts=scripts,
                                 executable=py)
    line = said(MSYSTEM="UCRT64", ORIGINAL_PATH=str(before))
    assert line.level == doctor.OK
    assert "ORIGINAL_PATH" in line.detail and "the name alone" in line.detail
    assert '"' + found.as_posix() + '"' in line.detail.replace(".EXE", ".exe")
    for more in ({"ORIGINAL_PATH": str(before)}, {"MSYSTEM": "UCRT64"},
                 {"MSYSTEM": "UCRT64", "ORIGINAL_PATH": str(scripts)}):
        assert "ORIGINAL_PATH" not in said(**more).detail, more


def test_it_warns_where_there_is_no_full_path_to_give(tmp_path):
    scripts = tmp_path / "a$b"
    program(scripts, "agentweft")
    line = doctor.shell_line(
        environ(scripts, MSYSTEM="UCRT64", ORIGINAL_PATH=str(tmp_path)),
        scripts=scripts, executable=program(scripts, "python"))
    assert line.level == doctor.WARN
    assert line.detail.endswith("run `unset ORIGINAL_PATH` before you start"
                                " claude")


def test_a_session_s_own_shell_with_the_environment_active_is_ok(tmp_path):
    """doctor asked by a session whose shell lost the environment's folder
    from PATH: a recorded run was told to activate what was active."""
    venv = tmp_path / "venv"
    found = program(venv / "Scripts", "agentweft")
    system = program(tmp_path / "system", "python")

    def said(env, scripts=venv / "Scripts", **more):
        return doctor.shell_line(environ(
            system.parent, MSYSTEM="MINGW64", VIRTUAL_ENV=str(env),
            **dict({"CLAUDECODE": "1"}, **more)),
            scripts=scripts, executable=venv / "Scripts" / ("python" + EXE))
    line = said(venv)
    assert line.level == doctor.OK
    assert '"' + found.as_posix() + '"' in line.detail.replace(".EXE", ".exe")
    assert names(line, venv) and "activate" not in line.detail
    # the plugin's server and hooks start `agentweft` by name, so a terminal
    # of the operator's that does not find it starts nothing
    line = said(venv, CLAUDECODE="")
    assert line.level == doctor.WARN
    assert "finds no agentweft on PATH" in line.detail
    # another environment active, or no full path to give, is as before
    other = tmp_path / "other"
    other.mkdir()
    assert said(other).level == doctor.WARN
    bad = tmp_path / "a$b"
    program(bad / "Scripts", "agentweft")
    assert said(bad, bad / "Scripts").level == doctor.WARN
    assert "finds no agentweft on PATH" in said(bad, bad / "Scripts").detail


def test_no_agentweft_on_path_warns_and_says_what_to_put_there(tmp_path):
    scripts = tmp_path / "venv" / "Scripts"
    program(scripts, "agentweft")
    empty = tmp_path / "empty"
    empty.mkdir()
    line = doctor.shell_line(environ(empty), scripts=scripts,
                             executable=scripts / ("python" + EXE))
    assert line.level == doctor.WARN
    assert "no agentweft" in line.detail
    assert names(line, scripts)
    assert line.detail.endswith("the shell that starts claude")


def test_another_install_first_on_path_warns_naming_both(tmp_path):
    scripts = tmp_path / "venv" / "Scripts"
    program(scripts, "agentweft")
    other = program(tmp_path / "other", "agentweft")
    line = doctor.shell_line(environ(other.parent, scripts),
                             scripts=scripts,
                             executable=scripts / ("python" + EXE))
    assert line.level == doctor.WARN
    assert names(line, other, scripts)


def test_a_python_on_path_other_than_agentweft_s_own_is_named(tmp_path):
    scripts = tmp_path / "venv" / "Scripts"
    program(scripts, "agentweft")
    system = program(tmp_path / "system", "python")
    line = doctor.shell_line(environ(system.parent, scripts),
                             scripts=scripts,
                             executable=scripts / ("python" + EXE))
    assert names(line, system, scripts / ("python" + EXE))


def test_on_windows_without_git_bash_the_shell_is_powershell_or_cmd(
        tmp_path, monkeypatch):
    monkeypatch.setattr(doctor.sys, "platform", "win32")
    assert "PowerShell" in doctor.shell_name({"PATH": ""})
    assert doctor.shell_name({"MSYSTEM": "MINGW64"}) == "Git Bash"


def test_the_shell_line_is_one_of_doctor_s_checks(monkeypatch):
    seen = []
    monkeypatch.setattr(doctor, "shell_line",
                        lambda *a, **k: seen.append(1) or doctor.Line(
                            doctor.OK, "shell", "x"))
    lines, _ = doctor.checked(["agentweft", "doctor"])
    assert seen and any(l.what == "shell" for l in lines)
