"""what `agentweft init` says when it copies, refuses or keeps the
operator's own files, and how it fills in a client's install words, held
exactly: each case here kills a mutant init's own tests let through."""
import errno
import os
import sys
from pathlib import Path

import pytest

from agentweft.providers import connectors
from agentweft.runner import init, settings

from conftest import link_file
from test_init import agentweft, mine, place  # noqa: F401

OWN = ("version: 1\nconnectors:\n  mine:\n    adapter: stub\n"
       "    auth: {kind: none}\nselect:\n  default: mine\n")
ROOT = Path(init.__file__).resolve().parents[2]


@pytest.fixture
def home(tmp_path, monkeypatch):
    folder = tmp_path / "deep" / "operator"
    monkeypatch.setattr(settings, "OPERATOR_HOME", [folder])
    return folder


def refused(path):
    with pytest.raises(ValueError) as e:
        init.own_file(path)
    return str(e.value)


def test_no_file_given_says_how_to_write_one():
    assert refused(None) == ("no connectors file given, so nothing was"
                             " written; " + init.HOW_TO + ", and `agentweft"
                             " init` again takes its path")


def test_a_file_that_cannot_be_read_says_why(tmp_path):
    assert refused(tmp_path) == (str(tmp_path) + ": could not be read: "
                                 + os.strerror(errno.EACCES if os.name == "nt"
                                               else errno.EISDIR)
                                 + "; nothing was written. " + init.HOW_TO)


def test_an_empty_file_says_it_is_empty(tmp_path):
    own = tmp_path / "mine.yml"
    own.write_text("# nothing\n", encoding="utf-8")
    assert refused(own) == (str(own) + ": is empty; nothing was written. "
                            + init.HOW_TO)


def test_each_reason_the_schema_refuses_a_file_is_given(tmp_path):
    import yaml

    text = "version: 2\nselect: 3\n"
    own = tmp_path / "mine.yml"
    own.write_text(text, encoding="utf-8")
    bad = connectors.check_file(yaml.safe_load(text))
    assert len(bad) > 1
    assert refused(own) == (str(own) + ": " + "; ".join(bad)
                            + "; nothing was written. " + init.HOW_TO)


@pytest.mark.parametrize("text, default", [
    (OWN, "mine"),
    (OWN.replace("select:\n  default: mine\n", ""), ""),
    (OWN.replace("  default: mine\n", "  {}\n").replace("select:\n",
                                                          "select:"), "")],
    ids=["a default", "no select", "a select with no default"])
def test_a_file_the_schema_takes_gives_its_text_and_default(
        tmp_path, text, default):
    own = tmp_path / "mine.yml"
    own.write_text(text, encoding="utf-8")
    assert init.own_file(own) == (text, default)


def test_a_copy_lands_in_a_folder_init_makes_and_names_its_connector(
        tmp_path, home):
    own = tmp_path / "mine.yml"
    own.write_text(OWN, encoding="utf-8")
    target = home / connectors.FILE
    assert init.copied(own) == ("copied " + str(own) + " to " + str(target)
                                + "\nthe connector: mine")
    assert target.read_text(encoding="utf-8") == OWN


def test_a_copy_that_selects_none_names_the_built_in_default(
        tmp_path, home):
    own = tmp_path / "mine.yml"
    own.write_text(OWN.replace("select:\n  default: mine\n", ""),
                   encoding="utf-8")
    assert init.copied(own).endswith(
        "\nthe connector: " + connectors.DEFAULT + ", the built-in default:"
        " the file selects none")


def test_a_copy_is_never_written_through_a_link(tmp_path, home):
    own = tmp_path / "mine.yml"
    own.write_text(OWN, encoding="utf-8")
    home.mkdir(parents=True)
    elsewhere = tmp_path / "elsewhere.yml"
    target = home / connectors.FILE
    link_file(target, elsewhere)
    with pytest.raises(ValueError) as e:
        init.copied(own)
    assert str(e.value) == (str(target) + " is a link, and init writes only"
                            " a plain file there, so nothing was written:"
                            " take the link away and run init again")
    assert not elsewhere.exists()


def test_settings_already_there_are_left_and_said_so(home):
    path = home / settings.SETTINGS_FILE
    home.mkdir(parents=True)
    path.write_text("AGENTWEFT_X=1\n", encoding="utf-8")
    assert init.settings_file(False) == (
        path, str(path) + ": already there, left as it is")
    assert path.read_text(encoding="utf-8") == "AGENTWEFT_X=1\n"


def test_forced_settings_keep_only_the_lines_the_operator_set(home):
    path = home / settings.SETTINGS_FILE
    home.mkdir(parents=True)
    path.write_text("# a note\n\n  \nAGENTWEFT_X=1\n", encoding="utf-8")
    old = path.with_name(path.name + ".old")
    assert init.settings_file(True) == (
        path, "the earlier " + path.name + " is kept at " + str(old)
        + "\nwrote " + str(path))
    assert old.read_text(encoding="utf-8") == "# a note\n\n  \nAGENTWEFT_X=1\n"
    assert path.read_text(encoding="utf-8") == settings.template(
        ["AGENTWEFT_X=1"], init.gate_python())


def test_new_settings_are_written_in_a_folder_init_makes(home):
    path = home / settings.SETTINGS_FILE
    assert init.settings_file(False) == (path, "wrote " + str(path))
    assert path.read_text(encoding="utf-8") == settings.template(
        [], init.gate_python())


class Client(object):
    def __init__(self, display, install):
        self.display, self.install = display, install


def test_a_line_per_client_whose_program_is_on_the_path(monkeypatch):
    from agentweft import clients

    monkeypatch.setattr(clients, "core", lambda: [
        Client("A", "words\nmissing run"),
        Client("B", None),
        Client("C", "words\nthere go\nthere stop"),
        Client("D", "words\nlater go")])
    monkeypatch.setattr(init.shutil, "which",
                        lambda name: "/bin/" + name
                        if name in ("there", "later") else None)
    assert init.client_lines() == ["to drive runs from C: there go",
                                   "to drive runs from D: later go"]


def test_a_client_named_by_one_word_with_options_is_found_by_that_word(
        monkeypatch):
    from agentweft import clients

    monkeypatch.setattr(clients, "core", lambda: [
        Client("A", "words\nthere --flag")])
    monkeypatch.setattr(init.shutil, "which",
                        lambda name: "/bin/x" if name == "there" else None)
    assert init.client_lines() == ["to drive runs from A: there --flag"]


def test_the_first_clone_path_is_the_one_filled_in():
    said = init.placed("a " + init.CLONE + "/agentweft b " + init.CLONE
                       + "/docs")
    assert said == ("a " + init.quoted(str(ROOT) + "/agentweft") + " b "
                    + init.CLONE + "/docs")


def test_install_words_drop_the_line_that_explains_the_clone():
    words = ("one\nrun " + init.CLONE + "/agentweft\nwhere " + init.CLONE
             + " is your clone\nlast")
    assert init.install_words(words) == (
        "one\nrun " + init.quoted(str(ROOT) + "/agentweft") + "\nlast")


def init_says(monkeypatch, capsys, *args):
    monkeypatch.setattr(sys, "argv", ["agentweft", "init"] + list(args))
    code = init.cmd_init()
    return code, capsys.readouterr().out


def test_every_argument_init_does_not_take_is_named(monkeypatch, capsys):
    assert init_says(monkeypatch, capsys, "--yes", "a", "--flows", "f",
                     "b") == (1, "init takes --yes and --force, not a, b"
                                 "\n\n" + init.HELP + "\n")


def test_a_home_that_is_not_a_full_path_is_refused_by_init(
        monkeypatch, capsys):
    monkeypatch.setattr(settings, "OPERATOR_HOME", [])
    monkeypatch.setenv(settings.HOME, "relative/home")
    with pytest.raises(ValueError) as e:
        settings.operator_home()
    assert init_says(monkeypatch, capsys, "--yes") == (1, str(e.value) + "\n")


def test_settings_are_left_without_force_and_rewritten_with_it(
        place, monkeypatch, capsys):
    assert agentweft(monkeypatch, "init", "--yes") == 0
    with open(mine(), "a", encoding="utf-8") as f:
        f.write("# a note of the operator's own\n")
    before = mine().read_text(encoding="utf-8")
    capsys.readouterr()
    assert agentweft(monkeypatch, "init", "--yes") == 0
    out = capsys.readouterr().out
    assert str(mine()) + ": already there, left as it is" in out.splitlines()
    assert init.summary() in out.splitlines()
    assert mine().read_text(encoding="utf-8") == before
    assert agentweft(monkeypatch, "init", "--yes", "--force") == 0
    assert "wrote " + str(mine()) in capsys.readouterr().out.splitlines()
    assert "a note of the operator's own" not in mine().read_text(
        encoding="utf-8")


def built_in():
    block = connectors.BUILT_IN[connectors.DEFAULT]
    return init.Setup(block.get("adapter"), block.get("endpoint"),
                      {"kind": (block.get("auth") or {}).get("kind")})


def test_a_connectors_file_the_environment_names_is_left_and_said_so(
        tmp_path, home, monkeypatch):
    monkeypatch.setenv(connectors.ENV, str(tmp_path / "theirs.yml"))
    assert init.operator_file(built_in()) == (
        connectors.ENV + " names " + str(tmp_path / "theirs.yml") + ", the"
        " connectors file runs read; init leaves it as it is", True)
    assert not home.exists()


def test_with_no_choice_an_earlier_file_is_left_and_no_file_is_nothing(
        home):
    assert init.operator_file(None) == ("", False)
    home.mkdir(parents=True)
    (home / connectors.FILE).write_text(OWN, encoding="utf-8")
    assert init.operator_file(None) == (
        str(home / connectors.FILE) + ": already there, left as it is", True)


def test_a_choice_is_written_in_a_folder_init_makes(home):
    path = home / connectors.FILE
    assert init.operator_file(built_in()) == ("wrote " + str(path), False)
    assert path.read_text(encoding="utf-8") == init.file_text(built_in())
