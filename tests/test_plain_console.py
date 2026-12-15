"""a gate reads what a test runner printed as its plain text: escape codes a
shell that asks for colour (`PY_COLORS=1`, `FORCE_COLOR=1`) puts around it
are taken out, and output that is not utf-8 (a python child writing to a
pipe in the console's code page) is read in that code page, so a non-ascii
id holds its letter. only what the gate captured is made plain: the child
still sees the operator's colour variables, and a test that asserts on its
own escape codes is not touched. on real pytest runs in git places."""
import locale
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.guardrails import snapshot
from agentweft.guardrails.gates import base
from agentweft.guardrails.gates.command_gate import CommandGate
from agentweft.guardrails.gates.redfirst_gate import RedFirstGate
from agentweft.runner import asking

NL = chr(10)
ESC = chr(27)
JUNIT = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
         "--junitxml={results}", "{test}"]
ALONE = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
         "{test}"]
COLOURS = [{"PY_COLORS": "1"}, {"FORCE_COLOR": "1"}]
SHELLS = [{}] + COLOURS
E_ACUTE = chr(0xE9)
CAFE = "caf" + E_ACUTE


def git(where, *args):
    subprocess.run(["git", "-C", str(where), "-c", "user.email=t@t", "-c",
                    "user.name=t", "-c", "commit.gpgsign=false"] + list(args),
                   check=True, capture_output=True)


def write(place, files):
    for rel, text in files.items():
        (place / rel).parent.mkdir(parents=True, exist_ok=True)
        (place / rel).write_text(text, encoding="utf-8")


def a_place(tmp_path, files):
    place = tmp_path / "place"
    write(place, files)
    git(place, "init", "-q")
    git(place, "add", "-A")
    git(place, "commit", "-q", "-m", "start")
    return place


def shell(monkeypatch, env):
    for name in ("PY_COLORS", "FORCE_COLOR", "NO_COLOR"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)


class Fm(object):
    steps = [{"gates": [{"gate": "red-first", "command": JUNIT,
                         "results": "junit"}]}]


class Run(object):
    fm = Fm()


@pytest.mark.parametrize("env", SHELLS, ids=["plain", "PY_COLORS",
                                             "FORCE_COLOR"])
def test_the_sibling_proof_reads_a_red_test_in_any_shell(tmp_path,
                                                         monkeypatch, env):
    shell(monkeypatch, env)
    place = a_place(tmp_path, {"a.py": "def f():" + NL + "    return 2" + NL})
    run = Run()
    run.start = snapshot.take(place)
    run.workdir = str(place)
    write(place, {"tests/test_new.py": "import a" + NL + NL + "def test_x():"
                  + NL + "    assert a.f() == 1" + NL})
    assert asking.sibling_red(run, "tests/test_new.py::test_x",
                              ["a.py:2"]) == ("assertion", "")


def red_first(place, start, cmd):
    g = RedFirstGate(command=cmd, **({"results": "junit"} if cmd is JUNIT
                                     else {}))
    g.start, g.order, g.earlier, g.said_by = start, None, [], []
    return g.run("TEST: tests/test_new.py::test_x")


@pytest.mark.parametrize("cmd", [ALONE, JUNIT], ids=["alone", "junit"])
@pytest.mark.parametrize("env", SHELLS, ids=["plain", "PY_COLORS",
                                             "FORCE_COLOR"])
def test_a_test_red_on_its_own_broken_import_could_not_run_in_any_shell(
        tmp_path, monkeypatch, env, cmd):
    shell(monkeypatch, env)
    place = a_place(tmp_path, {"a.py": "X = 1" + NL})
    start = snapshot.take(place)
    write(place, {"tests/test_new.py": "def test_x():" + NL
                  + "    import nowhere_at_all" + NL + "    assert True" + NL})
    r = red_first(place, start, cmd)
    assert not r.ok
    assert r.detail.startswith("tests/test_new.py::test_x errors without the"
                               " fix (ModuleNotFoundError)"), r.detail


def command_gate(place):
    g = CommandGate(command=[sys.executable, "-m", "pytest", "-q", "-p",
                             "no:cacheprovider"])
    g.where = place
    return g.run("")


@pytest.mark.parametrize("env", SHELLS, ids=["plain", "PY_COLORS",
                                             "FORCE_COLOR"])
def test_a_failed_suite_names_its_red_ids_in_any_shell(tmp_path, monkeypatch,
                                                       env):
    shell(monkeypatch, env)
    place = tmp_path / "place"
    write(place, {"tests/test_a.py": "def test_one():" + NL + "    assert 0"
                  + NL + NL + "def test_two():" + NL + "    assert 1" + NL
                  + NL + "def test_three():" + NL + "    assert 0" + NL})
    r = command_gate(place)
    assert not r.ok
    # the child's own plugins (pytest-randomly) may run the file in any order
    assert sorted(r.failing) == ["tests/test_a.py::test_one",
                                 "tests/test_a.py::test_three"], r.detail
    assert ESC not in r.detail


def test_a_non_ascii_id_holds_its_letter_whatever_the_child_prints_in(
        tmp_path, monkeypatch):
    shell(monkeypatch, {})
    monkeypatch.delenv("PYTHONUTF8", raising=False)
    monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    place = tmp_path / "place"
    name = "test_caf" + E_ACUTE
    write(place, {"tests/test_a.py": "def " + name + "():" + NL
                  + "    assert 0" + NL})
    r = command_gate(place)
    assert r.failing == ["tests/test_a.py::" + name], r.failing
    assert chr(0xFFFD) not in r.detail


def test_the_child_still_sees_the_operators_colour_variables(tmp_path,
                                                            monkeypatch):
    shell(monkeypatch, {"FORCE_COLOR": "1", "NO_COLOR": "1"})
    place = tmp_path / "place"
    write(place, {"tests/test_a.py": "import os" + NL + NL
                  + "def test_env():" + NL
                  + "    assert os.environ.get('FORCE_COLOR') == '1'" + NL
                  + "    assert os.environ.get('NO_COLOR') == '1'" + NL})
    assert command_gate(place).ok


def test_a_tests_own_escape_codes_are_left_to_it(tmp_path, monkeypatch):
    shell(monkeypatch, {})
    place = tmp_path / "place"
    write(place, {"tests/test_a.py": "def test_codes(capsys):" + NL
                  + "    print(chr(27) + '[31mred' + chr(27) + '[0m')" + NL
                  + "    said = capsys.readouterr().out" + NL
                  + "    assert said.startswith(chr(27) + '[31m')" + NL})
    assert command_gate(place).ok


@pytest.mark.parametrize("raw, said", [
    (b"plain\n", "plain\n"),
    (ESC.encode() + b"[1m" + ESC.encode() + b"[31m1 failed" + ESC.encode()
     + b"[0m in 0.1s\r\n", "1 failed in 0.1s\n"),
    (CAFE.encode("utf-8"), CAFE),
    (CAFE.encode(locale.getpreferredencoding(False)), CAFE),
    (b"a\rb\r\nc", "a\nb\nc"),
    (b"", ""),
    (None, ""),
    ("already text " + ESC + "[0m", "already text "),
], ids=["plain", "colour and crlf", "utf-8", "code page", "line ends",
        "empty", "none", "text"])
def test_plain_reads_bytes_as_text_without_escape_codes(raw, said):
    assert base.plain(raw) == said


def test_one_line_not_in_utf_8_leaves_the_utf_8_lines_as_they_are():
    raw = ("FAILED tests/test_a.py::test_" + CAFE + " - assert 0" + NL
           ).encode("utf-8") + b"printed: \xff" + NL.encode()
    lines = base.plain(raw).split(NL)
    assert lines[0] == "FAILED tests/test_a.py::test_" + CAFE + " - assert 0"
    assert lines[1].startswith("printed: ")
