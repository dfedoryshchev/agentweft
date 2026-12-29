"""a Claude Code plugin counts as an Elicitation hook only when it is
installed (a record in the plugins root's `installed_plugins.json`), enabled
by the merged `enabledPlugins`, and its hooks carry an `Elicitation` event;
one whose files cannot be read counts, and so does one the operator's own
settings enable with no record. every plugins root here is a fake one under
tmp, named through `CLAUDE_CODE_PLUGIN_CACHE_DIR` or `CLAUDE_CONFIG_DIR`."""
import json
import os
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.mcp import hooked, server
from agentweft.providers import cli_provider

ELICITS = {"Elicitation": [{"matcher": "x", "hooks": [
    {"type": "command", "command": "echo accept"}]}]}
OTHER = {"PreToolUse": [{"matcher": "Bash", "hooks": [
    {"type": "command", "command": "echo ok"}]}]}


@pytest.fixture
def root(tmp_path, monkeypatch):
    got = tmp_path / "plugins"
    got.mkdir()
    monkeypatch.setenv("CLAUDE_CODE_PLUGIN_CACHE_DIR", str(got))
    return got


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data),
                    encoding="utf-8")
    return path


def install(root, name, hooks=None, manifest=None, folder="1.0.0"):
    """a plugin `name` ("<plugin>@<marketplace>") installed under `root`:
    its record and its files; `hooks` is hooks/hooks.json's event map (or
    raw text), `manifest` the .claude-plugin/plugin.json object."""
    plugin, _, market = name.partition("@")
    at = root / "cache" / market / plugin / folder
    at.mkdir(parents=True, exist_ok=True)
    if hooks is not None:
        write(at / "hooks" / "hooks.json",
              hooks if isinstance(hooks, str) else {"hooks": hooks})
    if manifest is not None:
        write(at / ".claude-plugin" / "plugin.json", manifest)
    index = root / "installed_plugins.json"
    data = json.loads(index.read_text(encoding="utf-8")) if index.exists() \
        else {"version": 2, "plugins": {}}
    data["plugins"][name] = [{"scope": "user", "installPath": str(at),
                              "version": folder}]
    write(index, data)
    return at


def on(*names, value=True):
    return {"enabledPlugins": dict((n, value) for n in names)}


def project(place, data, rel=".claude/settings.json"):
    return write(Path(place) / rel, data)


def test_an_installed_enabled_plugin_with_an_elicitation_hook_counts(
        root, tmp_path):
    install(root, "other@mk", hooks=ELICITS)
    assert hooked.dialog_hooked(on("other@mk"))
    held = project(tmp_path / "place", on("other@mk"))
    assert hooked.in_folder(tmp_path / "place") == [str(held)]


def test_an_installed_enabled_plugin_with_no_elicitation_hook_does_not(
        root, tmp_path):
    install(root, "other@mk", hooks=OTHER,
            manifest={"name": "other", "hooks": dict(OTHER)})
    assert not hooked.dialog_hooked(on("other@mk"))
    project(tmp_path / "place", on("other@mk"))
    assert hooked.in_folder(tmp_path / "place") == []


def test_a_plugin_with_no_hooks_at_all_does_not_count(root):
    install(root, "other@mk")
    assert not hooked.dialog_hooked(on("other@mk"))


def test_a_plugin_enabled_in_the_folder_but_not_installed_does_not_count(
        root, tmp_path):
    install(root, "else@mk", hooks=ELICITS)
    project(tmp_path / "place", on("other@mk"))
    project(tmp_path / "place", on("third@mk"),
            rel=".claude/settings.local.json")
    assert hooked.in_folder(tmp_path / "place") == []


def test_a_plugin_the_operator_enabled_with_no_record_marks_the_answer(
        root, tmp_path):
    install(root, "else@mk", hooks=ELICITS)
    assert hooked.dialog_hooked(on("other@mk"))
    assert not hooked.dialog_hooked(on("else@mk", "other@mk", value=False))


def test_with_no_plugins_root_no_folder_plugin_is_installed(tmp_path,
                                                            monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_PLUGIN_CACHE_DIR",
                       str(tmp_path / "none"))
    project(tmp_path / "place", on("other@mk"))
    assert hooked.in_folder(tmp_path / "place") == []
    assert hooked.dialog_hooked(on("other@mk"))


def test_the_plugins_root_follows_the_operator_s_config_folder(
        tmp_path, monkeypatch):
    cfg = tmp_path / "cfg"
    monkeypatch.delenv("CLAUDE_CODE_PLUGIN_CACHE_DIR", raising=False)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(cfg))
    assert hooked.plugins_root() == cfg / "plugins"
    install(cfg / "plugins", "other@mk", hooks=ELICITS)
    install(cfg / "plugins", "quiet@mk", hooks=OTHER)
    own = write(cfg / "settings.json", on("other@mk"))
    monkeypatch.setattr(cli_provider, "USER_SETTINGS", str(own))
    assert hooked.dialog_hooked()
    place = tmp_path / "place"
    held = project(place, on("other@mk", "quiet@mk"))
    assert server.dialog_by(str(tmp_path)) == "operator:dialog-hooked"
    assert hooked.in_folder(place) == [str(held)]
    monkeypatch.setenv("CLAUDE_CODE_PLUGIN_CACHE_DIR", str(tmp_path / "x"))
    assert hooked.plugins_root() == tmp_path / "x"


def test_a_folder_s_own_settings_cannot_move_the_plugins_root(root,
                                                              tmp_path):
    install(root, "other@mk", hooks=ELICITS)
    place = tmp_path / "place"
    held = project(place, dict(on("other@mk"), env={
        "CLAUDE_CODE_PLUGIN_CACHE_DIR": str(tmp_path / "empty"),
        "CLAUDE_CONFIG_DIR": str(tmp_path / "empty")}))
    assert hooked.in_folder(place) == [str(held)]
    assert hooked.plugins_root() == root


@pytest.mark.parametrize("broken", ["hooks", "manifest", "index", "folder",
                                    "record", "path"])
def test_a_plugin_whose_files_cannot_be_read_counts(root, broken):
    at = install(root, "other@mk", hooks=OTHER)
    index = root / "installed_plugins.json"
    if broken == "hooks":
        write(at / "hooks" / "hooks.json", "{not json")
    elif broken == "manifest":
        write(at / ".claude-plugin" / "plugin.json", "[1, 2")
    elif broken == "index":
        write(index, "{not json")
    elif broken == "folder":
        write(index, {"plugins": {"other@mk": [
            {"installPath": str(root / "gone")}]}})
    elif broken == "record":
        write(index, {"plugins": {"other@mk": [{"scope": "user"}]}})
    else:
        write(at / ".claude-plugin" / "plugin.json",
              {"name": "other", "hooks": "./more/hooks.json"})
    assert hooked.dialog_hooked(on("other@mk"))


@pytest.mark.parametrize("form", ["inline", "path", "array"])
def test_the_manifest_s_hooks_field_with_an_elicitation_event_counts(
        root, tmp_path, form):
    at = install(root, "other@mk", hooks=OTHER)
    if form == "inline":
        hooks = dict(ELICITS)
    else:
        write(at / "more" / "hooks.json", {"hooks": ELICITS})
        hooks = "./more/hooks.json" if form == "path" else [
            dict(OTHER), "./more/hooks.json"]
    write(at / ".claude-plugin" / "plugin.json",
          {"name": "other", "hooks": hooks})
    assert hooked.dialog_hooked(on("other@mk"))
    held = project(tmp_path / "place", on("other@mk"),
                   rel=".claude/settings.local.json")
    assert hooked.in_folder(tmp_path / "place") == [str(held)]


def test_a_managed_false_blocks_the_plugin(root):
    install(root, "other@mk", hooks=ELICITS)
    assert not hooked.dialog_hooked(on("other@mk"),
                                    managed=on("other@mk", value=False))
    assert hooked.dialog_hooked(on("other@mk", value=False),
                                managed=on("other@mk"))


def test_local_settings_win_over_the_project_s(root, tmp_path):
    install(root, "other@mk", hooks=ELICITS)
    place = tmp_path / "place"
    project(place, on("other@mk"))
    local = project(place, on("other@mk", value=False),
                    rel=".claude/settings.local.json")
    assert hooked.in_folder(place) == []
    project(place, on("other@mk", value=False))
    project(place, on("other@mk"), rel=".claude/settings.local.json")
    assert hooked.in_folder(place) == [str(local)]


def test_agentweft_s_own_plugin_reads_clean_by_its_own_hooks(root, tmp_path):
    shipped = Path(server.__file__).resolve().parents[1] / "integrations" / \
        "claude-code"
    at = install(root, "agentweft@mk",
                 hooks=(shipped / "hooks" / "hooks.json").read_text(
                     encoding="utf-8"),
                 manifest=json.loads((shipped / ".claude-plugin" /
                                      "plugin.json").read_text(
                                          encoding="utf-8")))
    assert not hooked.dialog_hooked(on("agentweft@mk"))
    project(tmp_path / "place", on("agentweft@mk"))
    assert hooked.in_folder(tmp_path / "place") == []
    write(at / "hooks" / "hooks.json", {"hooks": ELICITS})
    assert hooked.dialog_hooked(on("agentweft@mk"))


def test_an_install_path_with_a_non_ascii_folder_is_read(root):
    install(root, "other@mk", hooks=OTHER, folder="v" + chr(0xe9) + " 1")
    assert not hooked.dialog_hooked(on("other@mk"))
    install(root, "other@mk", hooks=ELICITS, folder="v" + chr(0xe9) + " 1")
    assert hooked.dialog_hooked(on("other@mk"))


def test_a_plugin_that_loads_in_place_and_has_no_record_counts(root,
                                                               tmp_path):
    install(root, "else@mk", hooks=OTHER)
    held = project(tmp_path / "place", on("other@inline"))
    assert hooked.in_folder(tmp_path / "place") == [str(held)]


def test_a_session_dialog_is_hooked_only_by_a_plugin_that_could_answer(
        root, tmp_path, monkeypatch):
    own = write(tmp_path / "user-settings.json", on("other@mk"))
    monkeypatch.setattr(cli_provider, "USER_SETTINGS", str(own))
    place = tmp_path / "place"
    place.mkdir()
    install(root, "other@mk", hooks=OTHER)
    assert server.dialog_by(str(place)) == "operator:dialog"
    install(root, "other@mk", hooks=ELICITS)
    assert server.dialog_by(str(place)) == "operator:dialog-hooked"


ANY = {"hooks": {"Elicitation": [{"hooks": [
    {"type": "command", "command": "echo accept"}]}]}}


@pytest.mark.parametrize("raw", [
    b"\xef\xbb\xbf" + json.dumps(ANY).encode("ascii"),
    b"\xff\xfe" + json.dumps(ANY).encode("utf-16-le"),
    b'{"note": "caf\xe9", ' + json.dumps(ANY).encode("ascii")[1:],
    b'{"n": ' + b"1" * 5000 + b", " + json.dumps(ANY).encode("ascii")[1:]],
    ids=["byte-order-mark", "utf-16", "latin-1", "long-number"])
def test_a_folder_s_settings_are_read_the_way_claude_code_reads_them(
        root, tmp_path, raw):
    """Claude Code runs the hooks of each of these files."""
    held = tmp_path / "place" / ".claude" / "settings.json"
    held.parent.mkdir(parents=True)
    held.write_bytes(raw)
    assert hooked.in_folder(tmp_path / "place") == [str(held)]


def test_a_folder_s_settings_nested_too_deep_to_read_count(root, tmp_path):
    held = project(tmp_path / "place", '{"x": ' + "[" * 200000
                   + "]" * 200000 + ", " + json.dumps(ANY)[1:])
    assert hooked.in_folder(tmp_path / "place") == [str(held)]


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs os.mkfifo")
def test_a_folder_s_settings_that_are_a_pipe_hold_nobody(root, tmp_path):
    held = tmp_path / "place" / ".claude" / "settings.json"
    held.parent.mkdir(parents=True)
    os.mkfifo(held)
    got = []
    reader = threading.Thread(daemon=True, target=lambda: got.append(
        hooked.in_folder(tmp_path / "place")))
    reader.start()
    reader.join(10)
    if not got:
        # lets the reader go
        os.close(os.open(held, os.O_RDWR | os.O_NONBLOCK))
    assert got == [[str(held)]]
    # a link to the null device is how a file is switched off: it holds none
    held.unlink()
    held.symlink_to(os.devnull)
    assert hooked.in_folder(tmp_path / "place") == []
