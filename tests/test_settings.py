import sys

import pytest

sys.path.insert(0, ".")
from agentweft.runner import settings


def test_the_step_beats_the_flow():
    assert settings.get("workers", step={"workers": 9}, flow={"workers": 2}) == 9


def test_the_flow_beats_the_default():
    assert settings.get("timeout", flow={"timeout": 999}) == 999


def test_the_default_is_the_floor():
    assert settings.get("timeout") == settings.DEFAULTS["timeout"]


def test_an_explicit_zero_is_not_treated_as_absent():
    # `or` would have swallowed this and quietly used the default
    assert settings.get("max_calls", flow={"max_calls": 0}) == 0


def test_an_unknown_key_is_none_rather_than_a_guess():
    assert settings.get("nonsense") is None


def test_a_tests_integration_of_false_in_the_shell_reads_as_false(
        monkeypatch, tmp_path):
    from agentweft.runner import levels

    monkeypatch.setenv("AGENTWEFT_TESTS_INTEGRATION", "false")
    assert levels.levels({}, str(tmp_path))[1][:2] == ("integration", False)
    for word, read in (("false", False), ("no", False), ("0", False),
                       ("true", True), ("on", True), ("auto", "auto")):
        monkeypatch.setenv("AGENTWEFT_TESTS_INTEGRATION", word)
        assert settings.get("tests_integration") == read, word
        assert type(settings.get("tests_integration")) is type(read), word


def test_a_yes_no_setting_the_shell_sets_to_no_such_word_refuses_the_run(
        tmp_path, monkeypatch, capsys):
    from agentweft.runner import engine, prompts

    flow = tmp_path / "flows" / "one"
    flow.mkdir(parents=True)
    (flow / "worker.md").write_text("you are the worker.\n", encoding="utf-8")
    (flow / "flow.yaml").write_text("name: one\nsteps:\n  - role: worker\n"
                                    "    prompt: worker.md\n",
                                    encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    asked = []
    monkeypatch.setattr(engine, "call", lambda prompt, timeout=None, cap=3,
                        step="?", provider=None: (asked.append(step)
                                                  or ("done\n", False)))
    for name, word, takes in (
            ("AGENTWEFT_CO_AUTHOR", "flase", "true or false"),
            ("AGENTWEFT_TESTS_E2E", "maybe", "true or false"),
            ("AGENTWEFT_TESTS_INTEGRATION", "sometimes",
             "true, false or auto")):
        monkeypatch.setenv(name, word)
        monkeypatch.setattr(sys, "argv", ["run.py", "one", "--force"])
        assert engine.main() == 1, name
        assert (name + " should be " + takes + ", not " + repr(word)
                in capsys.readouterr().out), name
        monkeypatch.delenv(name)
    assert asked == []


def test_a_spec_glob_out_of_shape_refuses_the_run_naming_it(
        tmp_path, monkeypatch, capsys):
    from agentweft.runner import engine, prompts

    flow = tmp_path / "flows" / "one"
    flow.mkdir(parents=True)
    (flow / "worker.md").write_text("you are the worker.\n", encoding="utf-8")
    (flow / "flow.yaml").write_text("name: one\nsteps:\n  - role: worker\n"
                                    "    prompt: worker.md\n",
                                    encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    asked = []
    monkeypatch.setattr(engine, "call", lambda prompt, timeout=None, cap=3,
                        step="?", provider=None: (asked.append(step)
                                                  or ("done\n", False)))
    for glob in ("../spec.md", "/etc/*.md", "C" + ":/spec.md", "./docs/spec*",
                 "docs//spec*", "docs/"):
        monkeypatch.setenv("AGENTWEFT_SPEC_GLOBS", "TASK.md, " + glob)
        monkeypatch.setattr(sys, "argv", ["run.py", "one", "--force"])
        assert engine.main() == 1, glob
        assert ("AGENTWEFT_SPEC_GLOBS: " + glob + " should be a glob from the"
                " top of the place" in capsys.readouterr().out), glob
    assert asked == []


def test_a_backslash_in_a_spec_glob_is_refused_only_off_windows(monkeypatch):
    monkeypatch.setenv("AGENTWEFT_SPEC_GLOBS", "docs\\spec*,TASK.md")
    monkeypatch.setattr(settings, "windows", lambda: True)
    assert settings.unread() == []
    monkeypatch.setattr(settings, "windows", lambda: False)
    assert settings.unread() == ["AGENTWEFT_SPEC_GLOBS: docs\\spec* should be"
                                 " a glob from the top of the place"]


def test_a_settings_file_that_is_not_utf8_is_refused_naming_the_line():
    home = settings.operator_home()
    home.mkdir(parents=True)
    path = home / settings.SETTINGS_FILE
    path.write_bytes(b"AGENTWEFT_MAX_CALLS=5\n# caf\xe9, in cp1252\n")
    with pytest.raises(ValueError) as e:
        settings.operator_env()
    assert str(e.value) == str(path) + " line 2 is not UTF-8 text"


def test_a_settings_file_saved_with_a_byte_order_mark_reads_its_first_name():
    home = settings.operator_home()
    home.mkdir(parents=True)
    path = home / settings.SETTINGS_FILE
    path.write_bytes(b"\xef\xbb\xbfAGENTWEFT_MAX_CALLS=5\n")
    assert settings.operator_env() == ([("AGENTWEFT_MAX_CALLS", "5")], path)


def test_a_settings_file_line_whose_name_is_no_name_is_refused():
    home = settings.operator_home()
    home.mkdir(parents=True)
    path = home / settings.SETTINGS_FILE
    for line in ("export AGENTWEFT_MAX_CALLS=5", "AGENTWEFT MAX_CALLS=5",
                 "AGENTWEFT-MAX-CALLS=5", "5AGENTWEFT=1"):
        path.write_text("# mine\n" + line + "\n", encoding="utf-8")
        with pytest.raises(ValueError) as e:
            settings.operator_env()
        assert str(e.value) == str(path) + " line 2 is not NAME=value", line
