"""which pytest config's addopts a gate's run takes, and how it reads them,
held exactly: each case here kills a mutant the gates' own tests let
through."""
import types

import pytest

from agentweft.guardrails.gates import base


def put(folder, name, text):
    (folder / name).write_text(text, encoding="utf-8")


@pytest.mark.parametrize("text, said", [
    ('[tool.pytest.ini_options]\naddopts = "-q  -x"\n', "-q  -x"),
    ('[tool.pytest.ini_options]\naddopts = ["-q", "-k", "a b"]\n',
     "-q -k 'a b'"),
    ('[tool.pytest]\naddopts = "-p no:x"\n', "-p no:x"),
    ('[tool.pytest.ini_options]\naddopts = 5\n', None),
    ('[tool.pytest.ini_options]\nminversion = "8"\n', ""),
    ('[tool.black]\nline-length = 79\n', False),
    ('[tool]\npytest = "x"\n', False),
    ('[tool.pytest\n', None),
    ('tool = "x"\n', False),
    ('[tool.pytest]\nini_options = "x"\n', "")],
    ids=["a string as written", "a list joined for a shell",
         "the pytest 9 table", "a number", "no addopts",
         "no pytest table", "pytest not a table", "not toml",
         "tool not a table", "ini_options not a table"])
def test_a_pyprojects_pytest_addopts(tmp_path, text, said):
    put(tmp_path, "pyproject.toml", text)
    assert base.toml_addopts(str(tmp_path / "pyproject.toml")) == said


@pytest.mark.parametrize("files, said", [
    ({"pytest.ini": "[pytest]\naddopts = -q\n    -x\n"}, "-q -x"),
    ({"pytest.ini": "[other]\nx = 1\n",
      "setup.cfg": "[tool:pytest]\naddopts = -x\n"}, None),
    ({"pytest.ini": "[pytest]\naddopts = -q\n",
      "pyproject.toml": '[tool.pytest.ini_options]\naddopts = "-x"\n'}, "-q"),
    ({"pyproject.toml": "[tool.black]\nx = 1\n",
      "tox.ini": "[pytest]\naddopts = -x\n"}, "-x"),
    ({"tox.ini": "[tox]\nenvlist = py\n",
      "setup.cfg": "[tool:pytest]\naddopts = -q\n"}, "-q"),
    ({"setup.cfg": "[metadata]\nname = a\n"}, None),
    ({"tox.ini": "addopts = -x\n"}, None),
    ({}, None),
    ({"pytest.ini": "[pytest]\nminversion = 8\n"}, ""),
    ({".pytest.ini": "[other]\nx = 1\n",
      "setup.cfg": "[tool:pytest]\naddopts = -x\n"}, None)],
    ids=["pytest.ini lines joined", "a pytest.ini without its section",
         "pytest.ini before pyproject", "past a pyproject with no table",
         "past a tox.ini with no section", "a setup.cfg with no section",
         "a config with no section header", "no config",
         "a pytest section with no addopts",
         "a .pytest.ini without its section"])
def test_the_first_config_pytest_would_take(tmp_path, files, said):
    for name, text in files.items():
        put(tmp_path, name, text)
    assert base.place_addopts(tmp_path) == said


def failed(**how):
    r = base.Result("g", False, how.pop("detail", "red"))
    for key, value in how.items():
        setattr(r, key, value)
    return r


def test_a_gate_that_says_nothing_of_observing_never_observes():
    r = failed()
    assert base.observing(types.SimpleNamespace(), r) is r
    assert not base.observing(types.SimpleNamespace(), r).ok


def test_an_observed_fail_keeps_its_gate_and_issue():
    out = base.observing(types.SimpleNamespace(observe=True),
                         failed(issue="could not read x"))
    assert out.ok and out.skipped
    assert out.gate == "g"
    assert out.issue == "could not read x"
    assert out.would == ["g: red"]


def test_only_a_result_that_broke_is_the_machines():
    assert base.machines(types.SimpleNamespace(ok=False), "/w") is False
    assert base.machines(failed(broke=True, needs="/opt/tool"), None) is True


@pytest.mark.parametrize("how, said", [
    ({"issue": "could not read x"}, "g could not read x"),
    ({"broke": True, "detail": "could not start x"}, "g could not start x"),
    ({"broke": True, "detail": "no such file"},
     "g could not run: no such file"),
    ({"broke": True, "detail": ""}, "g could not run: it gave no reason"),
    ({}, "")],
    ids=["an issue", "a broke detail that says it",
         "a broke detail that does not", "a broke result with no detail",
         "a plain fail"])
def test_what_a_gate_could_not_do(how, said):
    assert base.issue_of(failed(**how)) == said
