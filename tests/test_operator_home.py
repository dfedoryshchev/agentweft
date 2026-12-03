"""the operator's own folder: one resolver, the connectors file found
through it, and `init` writing that file there instead of model lines."""
import os
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft.providers import connectors
from agentweft.runner import cli, prompts, settings

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def unpinned(monkeypatch):
    """the resolver as it runs outside the suite, with every name it reads
    taken out of the environment."""
    monkeypatch.setattr(settings, "OPERATOR_HOME", [])
    for name in ("AGENTWEFT_HOME", "XDG_CONFIG_HOME", "APPDATA"):
        monkeypatch.delenv(name, raising=False)


def test_agentweft_home_comes_first(unpinned, tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTWEFT_HOME", str(tmp_path / "mine"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    assert settings.operator_home() == tmp_path / "mine"


def test_agentweft_home_takes_a_tilde(unpinned, tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTWEFT_HOME", "~/aw-home")
    assert settings.operator_home() == Path.home() / "aw-home"


@pytest.mark.parametrize("said", ["relative/folder", ".", "aw-home"])
def test_a_relative_agentweft_home_is_refused(unpinned, monkeypatch, said):
    monkeypatch.setenv("AGENTWEFT_HOME", said)
    with pytest.raises(ValueError) as e:
        settings.operator_home()
    assert str(e.value) == ("AGENTWEFT_HOME should be a full path (or start"
                            " with ~), not " + repr(said))


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_blank_agentweft_home_is_not_a_folder(unpinned, tmp_path,
                                                monkeypatch, blank):
    monkeypatch.setenv("AGENTWEFT_HOME", blank)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert settings.operator_home() == tmp_path / "xdg" / "agentweft"


def test_xdg_comes_before_appdata(unpinned, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    assert settings.operator_home() == tmp_path / "xdg" / "agentweft"


def test_a_relative_xdg_folder_is_passed_over(unpinned, tmp_path,
                                              monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", "rel/xdg")
    monkeypatch.setattr(settings, "windows", lambda: False)
    assert settings.operator_home() == Path.home() / ".config" / "agentweft"


def test_appdata_on_windows(unpinned, tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setattr(settings, "windows", lambda: True)
    assert settings.operator_home() == tmp_path / "appdata" / "agentweft"


def test_appdata_is_not_read_off_windows(unpinned, tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.setattr(settings, "windows", lambda: False)
    assert settings.operator_home() == Path.home() / ".config" / "agentweft"


def test_the_last_resort_is_the_user_config_folder(unpinned, monkeypatch):
    monkeypatch.setattr(settings, "windows", lambda: False)
    assert settings.operator_home() == Path.home() / ".config" / "agentweft"


def test_a_non_ascii_home_with_a_space(unpinned, tmp_path, monkeypatch):
    home = tmp_path / ("caf" + chr(0xE9) + " home")
    monkeypatch.setenv("AGENTWEFT_HOME", str(home))
    assert settings.operator_home() == home


def test_the_connectors_file_is_found_through_the_one_resolver(
        unpinned, tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTWEFT_CONNECTORS", raising=False)
    home = tmp_path / "home"
    monkeypatch.setenv("AGENTWEFT_HOME", str(home))
    assert connectors.operator_path() is None
    home.mkdir()
    (home / "connectors.yml").write_text("version: 1\n", encoding="utf-8")
    assert connectors.operator_path() == home / "connectors.yml"
    assert not hasattr(connectors, "folder")
    assert not hasattr(connectors, "OPERATOR_FOLDER")


def test_agentweft_connectors_still_names_the_file_alone(
        unpinned, tmp_path, monkeypatch):
    own = tmp_path / "elsewhere.yml"
    own.write_text("version: 1\n", encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(own))
    assert connectors.operator_path() == own


def test_a_place_s_env_naming_the_operator_s_folder_picks_a_credential():
    assert settings.class_of("AGENTWEFT_HOME") == settings.CREDENTIAL
    assert not settings.allowed("AGENTWEFT_HOME", "/tmp/x")


# init


@pytest.fixture
def place(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "environ", {k: v for k, v in os.environ.items()
                                        if not k.startswith(("AGENTWEFT_",
                                                             "MODEL"))})
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(REPO / "flows")])
    work = tmp_path / "project"
    work.mkdir()
    monkeypatch.chdir(work)
    return work


def agentweft(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["agentweft"] + list(args))
    return cli.entrypoint()


def test_init_writes_the_operator_s_connectors_file(place, monkeypatch,
                                                    capsys):
    home = settings.operator_home()
    assert agentweft(monkeypatch, "init", "--yes") == 0
    path = home / "connectors.yml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert data == {"version": 1, "select": {"default": "claude-sub"}}
    assert connectors.check_file(data) == []
    env = (place / ".env").read_text(encoding="utf-8")
    assert "MODEL" not in env
    assert "AGENTWEFT_PROVIDER" not in env
    assert "wrote " + str(path) in capsys.readouterr().out


def test_init_takes_the_connector_it_is_told(place, monkeypatch):
    left = ["claude-api"] + [""] * 20
    monkeypatch.setattr("builtins.input", lambda prompt="": left.pop(0))
    assert agentweft(monkeypatch, "init") == 0
    data = yaml.safe_load((settings.operator_home() / "connectors.yml")
                          .read_text(encoding="utf-8"))
    assert data["select"] == {"default": "claude-api"}


def test_init_leaves_an_operator_file_already_there(place, monkeypatch,
                                                    capsys):
    home = settings.operator_home()
    home.mkdir(parents=True)
    mine = "version: 1\nselect:\n  default: stub\n"
    (home / "connectors.yml").write_text(mine, encoding="utf-8")
    assert agentweft(monkeypatch, "init", "--yes") == 0
    assert (home / "connectors.yml").read_text(encoding="utf-8") == mine
    assert "connectors.yml is already there, left as it is" \
        in capsys.readouterr().out


def test_init_leaves_the_file_agentweft_connectors_names(place, monkeypatch,
                                                         tmp_path, capsys):
    own = tmp_path / "own.yml"
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(own))
    assert agentweft(monkeypatch, "init", "--yes") == 0
    assert not own.exists()
    assert not (settings.operator_home() / "connectors.yml").exists()
    assert "AGENTWEFT_CONNECTORS names " + str(own) \
        in capsys.readouterr().out


def test_the_env_example_names_no_model():
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    assert "MODEL" not in text
    assert "connectors" in text
