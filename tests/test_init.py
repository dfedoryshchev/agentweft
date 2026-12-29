"""`agentweft init`, the settings it writes, and the next step it prints."""
import builtins
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft import providers
from agentweft.guardrails import snapshot
from agentweft.providers import cli_provider
from agentweft.runner import cli, engine, init, prompts, settings

from test_trace import answer

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def place(tmp_path, monkeypatch):
    """a directory of its own to run in, and an environment `.env` cannot
    leak out of: `load_env` writes straight into os.environ."""
    monkeypatch.setattr(os, "environ", {k: v for k, v in os.environ.items()
                                        if not k.startswith(("AGENTWEFT_",
                                                             "MODEL"))})
    was = prompts.FLOW_ROOT[0]
    prompts.FLOW_ROOT[0] = str(REPO / "flows")
    work = tmp_path / "project"
    work.mkdir()
    monkeypatch.chdir(work)
    yield work
    prompts.FLOW_ROOT[0] = was


def agentweft(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["agentweft"] + list(args))
    return cli.entrypoint()


def answers(monkeypatch, *said):
    left = list(said)
    asked = []

    def fake_input(prompt=""):
        asked.append(prompt)
        return left.pop(0)
    monkeypatch.setattr(builtins, "input", fake_input)
    return asked


# init


def mine():
    return settings.operator_home() / settings.SETTINGS_FILE


def connectors_file():
    return settings.operator_home() / "connectors.yml"


def test_init_yes_writes_nothing_where_it_starts_and_asks_nothing(
        place, monkeypatch, capsys):
    asked = answers(monkeypatch)
    assert agentweft(monkeypatch, "init", "--yes") == 0
    assert asked == []
    assert list(place.iterdir()) == []
    assert connectors_file().read_text(encoding="utf-8").endswith(
        "default: claude-sub\n")
    assert settings.operator_env() == ([], mine())
    out = capsys.readouterr().out
    assert "agentweft minimal --force --flows" in out


@pytest.mark.parametrize("name", ["connectors.yml", settings.SETTINGS_FILE])
def test_init_writes_nothing_through_a_dangling_link_in_the_operator_folder(
        place, monkeypatch, capsys, tmp_path, name):
    answers(monkeypatch)
    home = settings.operator_home()
    home.mkdir(parents=True, exist_ok=True)
    victim = tmp_path / "victim"
    try:
        os.symlink(str(victim), str(home / name))
    except (OSError, NotImplementedError) as e:
        pytest.skip("needs a symbolic link: " + str(e))
    assert agentweft(monkeypatch, "init", "--yes") == 1
    assert not victim.exists()
    assert (home / name).is_symlink()
    assert str(home / name) + " is a link" in capsys.readouterr().out


def choose(count, default):
    return "choose 1-" + str(count) + ", or Enter for " + default + ": "


FIRST = choose(3, "runner")
WHICH = choose(2, "Claude Code")
ROUTE = choose(3, "Anthropic")
SIGN = choose(2, "login")
KEEP = choose(2, "keep as is")


def test_init_asks_the_provider_then_how_it_is_reached(place, monkeypatch,
                                                       capsys):
    asked = answers(monkeypatch, "", "", "", "often", "2")
    assert agentweft(monkeypatch, "init") == 0
    assert asked == [FIRST, WHICH, ROUTE, SIGN, SIGN]
    assert connectors_file().read_text(encoding="utf-8").endswith(
        "default: claude-api\n")
    out = capsys.readouterr().out
    assert "how it signs in" in out
    assert "1. login (default): the runner's own login" in out
    assert "2. key: an API key, read at each call from the file" in out
    assert ("the connector: claude-api (Claude Code, Anthropic, key)"
            " (adapter: claude-cli)") in out


AGAIN_STEP = ["  1. keep as is (default): leave it byte for byte",
              "  2. set up again: answer the questions below and write a new"
              " one, or take a connectors file you wrote"]


def an_earlier_file(text="version: 1\n"):
    connectors_file().parent.mkdir(parents=True, exist_ok=True)
    connectors_file().write_text(text, encoding="utf-8")


@pytest.mark.parametrize("said", ["", "1", "keep as is"])
def test_init_again_asks_whether_to_keep_the_connectors_file_and_keeps_it(
        place, monkeypatch, capsys, said):
    an_earlier_file()
    asked = answers(monkeypatch, said)
    assert agentweft(monkeypatch, "init") == 0
    assert asked == [KEEP]
    assert connectors_file().read_text(encoding="utf-8") == "version: 1\n"
    lines = capsys.readouterr().out.splitlines()
    at = lines.index(AGAIN_STEP[0])
    assert lines[at:at + 2] == AGAIN_STEP
    assert not lines[at + 2].startswith("  3.")
    assert str(connectors_file()) in lines[at - 1]
    assert str(connectors_file()) + ": already there, left as it is" in lines


def test_init_set_up_again_replaces_the_file_and_keeps_the_earlier(
        place, monkeypatch, capsys):
    an_earlier_file(OWN)
    asked = answers(monkeypatch, "2", "", "", "", "2")
    assert agentweft(monkeypatch, "init") == 0
    assert asked == [KEEP, FIRST, WHICH, ROUTE, SIGN]
    assert connectors_file().read_text(encoding="utf-8").endswith(
        "default: claude-api\n")
    old = connectors_file().with_name("connectors.yml.old")
    assert old.read_text(encoding="utf-8") == OWN
    out = capsys.readouterr().out
    assert "the connector: claude-api (Claude Code, Anthropic, key)" in out
    assert str(old) in out


def kept_beside(path):
    return sorted(p.name for p in path.parent.iterdir()
                  if p.name.startswith(path.name + ".old"))


@pytest.mark.parametrize("custom", [False, True],
                         ids=["the questions", "a file of the operator's"])
def test_a_second_set_up_again_keeps_every_earlier_connectors_file(
        place, monkeypatch, capsys, tmp_path, custom):
    an_earlier_file(OWN)
    own = tmp_path / "mine.yml"
    own.write_text("version: 1\n", encoding="utf-8")
    said = ["custom", str(own)] if custom else ["", "", "", "2"]
    answers(monkeypatch, "2", *said)
    assert agentweft(monkeypatch, "init") == 0
    second = connectors_file().read_text(encoding="utf-8")
    capsys.readouterr()
    answers(monkeypatch, "2", *said)
    assert agentweft(monkeypatch, "init") == 0
    assert kept_beside(connectors_file()) == ["connectors.yml.old",
                                              "connectors.yml.old.2"]
    first = connectors_file().with_name("connectors.yml.old")
    then = connectors_file().with_name("connectors.yml.old.2")
    assert first.read_text(encoding="utf-8") == OWN
    assert then.read_text(encoding="utf-8") == second
    assert ("the earlier connectors.yml is kept at " + str(then)
            in capsys.readouterr().out.splitlines())


def test_an_earlier_copy_that_is_a_link_is_not_replaced(place, tmp_path):
    an_earlier_file(OWN)
    link = connectors_file().with_name("connectors.yml.old")
    try:
        os.symlink(str(tmp_path / "gone"), str(link))
    except (OSError, NotImplementedError) as e:
        pytest.skip("needs a symbolic link: " + str(e))
    init.operator_file(init.default_setup())
    assert link.is_symlink()
    assert link.with_name("connectors.yml.old.2").read_text(
        encoding="utf-8") == OWN


def test_two_inits_at_once_never_write_over_a_copy(tmp_path, monkeypatch):
    import threading

    many = 8
    seen, together = os.path.lexists, threading.Barrier(many)

    def looked(path):
        """each init looks at the first name before any of them takes it."""
        there = seen(path)
        if str(path).endswith(".old") and not there:
            try:
                together.wait(2)
            except threading.BrokenBarrierError:
                pass
        return there

    monkeypatch.setattr(os.path, "lexists", looked)
    took = []
    hands = [threading.Thread(target=lambda: took.append(
        init.free(tmp_path / "connectors.yml"))) for _ in range(many)]
    for t in hands:
        t.start()
    for t in hands:
        t.join()
    assert len(took) == many and len(set(took)) == many, sorted(took)


def test_a_move_another_init_made_first_leaves_no_empty_copy(place,
                                                             monkeypatch):
    an_earlier_file(OWN)
    free = init.free

    def late(path):
        old = free(path)
        path.replace(path.with_name("taken"))
        return old

    monkeypatch.setattr(init, "free", late)
    assert init.aside(connectors_file()) == ""
    assert kept_beside(connectors_file()) == []


def test_a_move_that_fails_leaves_no_empty_copy_and_is_raised(place,
                                                              monkeypatch):
    an_earlier_file(OWN)

    def held(self, to):
        raise PermissionError("held open")

    monkeypatch.setattr(Path, "replace", held)
    with pytest.raises(PermissionError):
        init.aside(connectors_file())
    assert kept_beside(connectors_file()) == []
    assert connectors_file().read_text(encoding="utf-8") == OWN


def test_a_copy_of_the_settings_that_fails_is_not_left_and_is_raised(
        place, monkeypatch):
    assert agentweft(monkeypatch, "init", "--yes") == 0
    noted = "# the team asked for it\nAGENTWEFT_COMMITS=squash\n"
    mine().write_text(noted, encoding="utf-8")

    def full(src, dst):
        Path(dst).write_text("# the te", encoding="utf-8")
        raise OSError(28, "no space left")

    monkeypatch.setattr(init.shutil, "copy2", full)
    with pytest.raises(OSError):
        init.settings_file(True)
    assert kept_beside(mine()) == []
    assert mine().read_text(encoding="utf-8") == noted


def test_init_force_keeps_a_settings_file_whose_notes_it_drops(
        place, monkeypatch, capsys):
    assert agentweft(monkeypatch, "init", "--yes") == 0
    assert agentweft(monkeypatch, "init", "--yes", "--force") == 0
    assert kept_beside(mine()) == []
    noted = (mine().read_text(encoding="utf-8")
             + "# squash: the team asked for it\nAGENTWEFT_COMMITS=squash\n")
    mine().write_text(noted, encoding="utf-8")
    capsys.readouterr()
    assert agentweft(monkeypatch, "init", "--yes", "--force") == 0
    assert kept_beside(mine()) == [mine().name + ".old"]
    old = mine().with_name(mine().name + ".old")
    assert old.read_text(encoding="utf-8") == noted
    assert str(old) in capsys.readouterr().out
    assert settings.operator_env()[0] == [("AGENTWEFT_COMMITS", "squash")]
    assert agentweft(monkeypatch, "init", "--yes", "--force") == 0
    assert kept_beside(mine()) == [mine().name + ".old"]


@pytest.mark.parametrize("pick", ["3", "custom", None])
def test_init_again_with_custom_copies_the_new_file_over(
        place, monkeypatch, capsys, tmp_path, pick):
    an_earlier_file()
    own = tmp_path / "mine.yml"
    own.write_text(OWN, encoding="utf-8")
    said = ["2"] + ([str(own)] if pick is None else [pick, str(own)])
    answers(monkeypatch, *said)
    assert agentweft(monkeypatch, "init") == 0
    assert connectors_file().read_text(encoding="utf-8") == OWN
    assert connectors_file().with_name("connectors.yml.old").read_text(
        encoding="utf-8") == "version: 1\n"
    assert "the connector: mine" in capsys.readouterr().out


def test_init_again_with_a_custom_file_refused_leaves_the_earlier_one(
        place, monkeypatch, capsys, tmp_path):
    an_earlier_file()
    own = tmp_path / "mine.yml"
    own.write_text("version: 1\nselect:\n  default: nowhere\n",
                   encoding="utf-8")
    answers(monkeypatch, "2", "custom", str(own))
    assert agentweft(monkeypatch, "init") == 1
    assert connectors_file().read_text(encoding="utf-8") == "version: 1\n"
    assert not connectors_file().with_name("connectors.yml.old").exists()


def test_init_again_with_yes_keeps_the_file_and_asks_nothing(
        place, monkeypatch, capsys):
    an_earlier_file(OWN)
    asked = answers(monkeypatch)
    assert agentweft(monkeypatch, "init", "--yes") == 0
    assert asked == []
    assert connectors_file().read_text(encoding="utf-8") == OWN
    assert "already there, left as it is" in capsys.readouterr().out


def test_init_asks_nothing_when_the_environment_names_the_file(
        place, monkeypatch, capsys, tmp_path):
    own = tmp_path / "named.yml"
    own.write_text("version: 1\n", encoding="utf-8")
    os.environ["AGENTWEFT_CONNECTORS"] = str(own)
    asked = answers(monkeypatch)
    assert agentweft(monkeypatch, "init") == 0
    assert asked == []
    assert own.read_text(encoding="utf-8") == "version: 1\n"
    assert "init leaves it as it is" in capsys.readouterr().out


def test_init_offers_core_s_runner_and_api_and_never_the_stub():
    names = [n for n, _ in init.adapters()]
    assert {"claude-cli", "anthropic-messages"} <= set(names)
    assert "stub" not in names


AT_DEFAULTS = "settings at their defaults; `agentweft settings` lists them"


def test_init_on_defaults_ends_with_one_settings_line_the_setup_and_a_next(
        place, monkeypatch, capsys):
    assert agentweft(monkeypatch, "init", "--yes") == 0
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines.count(AT_DEFAULTS) == 1
    for key in settings.ABOUT:
        assert settings.env_name(key) not in out, key
    assert "first matters" not in out
    after = lines[lines.index(AT_DEFAULTS) + 1:]
    assert any(l.startswith("doctor: ") and " checked, " in l
               for l in after)
    said = [l for l in after if l.strip()]
    nexts = [l for l in said if l.startswith("next")]
    assert nexts == [said[-1]], said
    assert "python run.py" not in out
    paths = (str(settings.operator_home()), quoted_repo(), str(REPO))
    assert max(len(l) for l in lines
               if not any(p in l for p in paths)) <= 80


def test_a_setting_off_its_default_is_named_on_the_settings_line(
        place, monkeypatch, capsys):
    connectors_file().parent.mkdir(parents=True)
    connectors_file().write_text("version: 1\n", encoding="utf-8")
    mine().write_text("AGENTWEFT_COMMITS=squash\n", encoding="utf-8")
    answers(monkeypatch, "")
    assert agentweft(monkeypatch, "init") == 0
    out = capsys.readouterr().out
    assert ("settings at their defaults, except AGENTWEFT_COMMITS=squash;"
            " `agentweft settings` lists them") in out.splitlines()
    assert AT_DEFAULTS not in out


def quoted_repo():
    return init.quoted(str(REPO)).strip('"')


def test_a_line_the_operator_sets_in_their_settings_reaches_a_run_in_place(
        place, monkeypatch):
    assert agentweft(monkeypatch, "init", "--yes") == 0
    mine().write_text(mine().read_text(encoding="utf-8").replace(
        "# AGENTWEFT_COMMITS=none", "AGENTWEFT_COMMITS=wip"),
        encoding="utf-8")
    engine.load_env(place)
    assert settings.get("commits") == "wip"
    assert settings.DOTENV["AGENTWEFT_COMMITS"] == str(mine())


def test_init_never_writes_a_line_the_settings_check_refuses(place,
                                                             monkeypatch):
    def said(prompt=""):
        return "wip" if "commit" in prompt else ""
    monkeypatch.setattr(builtins, "input", said)
    assert agentweft(monkeypatch, "init") == 0
    for path in place.rglob("*"):
        if path.is_file():
            pairs = [tuple(l.split("=", 1)) for l in path.read_text(
                encoding="utf-8").splitlines()
                if l.strip() and not l.startswith("#")]
            settings.sorted_out(pairs, str(path), place)


def test_every_default_init_writes_holds_when_switched_on_in_place(
        place, monkeypatch):
    assert agentweft(monkeypatch, "init", "--yes") == 0
    text = mine().read_text(encoding="utf-8")
    on = "\n".join(l[2:] if l.startswith("# AGENTWEFT_") else l
                   for l in text.splitlines())
    mine().write_text(on, encoding="utf-8")
    engine.load_env(place)
    for key in settings.ABOUT:
        if key != "provider":
            assert settings.get(key) == settings.DEFAULTS[key], key


def test_the_shell_wins_over_the_operators_settings_file(place, monkeypatch):
    mine().parent.mkdir(parents=True)
    mine().write_text("AGENTWEFT_MAX_CALLS=9\nAGENTWEFT_TIMEOUT=50\n",
                      encoding="utf-8")
    os.environ["AGENTWEFT_MAX_CALLS"] = "4"
    engine.load_env(place)
    assert settings.get("max_calls") == 4
    assert settings.get("timeout") == 50


def test_a_place_dot_env_may_hold_the_operators_own_tighter_value(
        place, monkeypatch):
    mine().parent.mkdir(parents=True)
    mine().write_text("AGENTWEFT_MAX_CALLS=60\n", encoding="utf-8")
    (place / ".env").write_text("AGENTWEFT_MAX_CALLS=40\n", encoding="utf-8")
    engine.load_env(place)
    assert settings.get("max_calls") == 40


def test_an_operator_folder_that_cannot_be_named_reads_no_settings_file(
        place, monkeypatch):
    monkeypatch.setattr(settings, "OPERATOR_HOME", [])
    os.environ["AGENTWEFT_HOME"] = "relative/folder"
    engine.load_env(place)
    assert settings.operator_env() == ([], None)


def test_a_settings_file_line_that_is_not_name_equals_value_is_refused(
        place, monkeypatch):
    mine().parent.mkdir(parents=True)
    mine().write_text("# a note\nJUSTANAME\n", encoding="utf-8")
    with pytest.raises(ValueError) as e:
        engine.load_env(place)
    assert str(e.value) == str(mine()) + " line 2 is not NAME=value"


def test_init_force_writes_the_settings_again_keeping_what_was_set(
        place, monkeypatch, capsys):
    assert agentweft(monkeypatch, "init", "--yes") == 0
    with open(mine(), "a", encoding="utf-8") as f:
        f.write("AGENTWEFT_COMMITS=squash\n")
    assert agentweft(monkeypatch, "init", "--yes") == 0
    assert "AGENTWEFT_COMMITS=squash" in mine().read_text(encoding="utf-8")
    assert agentweft(monkeypatch, "init", "--yes", "--force") == 0
    assert settings.operator_env()[0] == [("AGENTWEFT_COMMITS", "squash")]
    assert "# AGENTWEFT_COMMITS=none" in mine().read_text(encoding="utf-8")


def a_host_project(place):
    files = {"CLAUDE.md": "# house rules\n",
             ".claude/settings.json": '{"permissions": {"allow": []}}\n',
             "README.md": "# host\n",
             "pyproject.toml": "[project]\nname = \"host\"\n",
             "tests/test_host.py": "def test_host():\n    assert True\n"}
    for rel, text in files.items():
        (place / rel).parent.mkdir(parents=True, exist_ok=True)
        (place / rel).write_bytes(text.encode("utf-8"))


def hashes(place):
    return {p.relative_to(place).as_posix():
            hashlib.sha256(p.read_bytes()).hexdigest()
            for p in place.rglob("*") if p.is_file()}


def test_init_leaves_a_projects_own_files_byte_identical(place, monkeypatch,
                                                          capsys):
    a_host_project(place)
    (place / ".env").write_text("API_KEY=mine\n", encoding="utf-8")
    before = hashes(place)
    answers(monkeypatch, "", "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    assert hashes(place) == before
    answers(monkeypatch, "", "", "")
    assert agentweft(monkeypatch, "init", "--force") == 0
    assert hashes(place) == before


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_init_help_prints_help_and_asks_nothing(place, monkeypatch, capsys,
                                                flag):
    asked = answers(monkeypatch)
    assert agentweft(monkeypatch, "init", flag) == 0
    out = capsys.readouterr().out
    assert out.startswith("usage: agentweft init [--yes] [--force]")
    assert "--yes     take every default" in out
    assert "custom" in out and "docs/adapters.md" in out
    for said in ("how steps run", "which runner", "which provider",
                 "where its model comes from", "how it signs in",
                 "a model per tier", "set up again", "(adapter: "):
        assert said in " ".join(out.split()), said
    assert asked == []
    assert not mine().exists() and list(place.iterdir()) == []


def test_the_usage_s_init_part_names_the_custom_provider(capsys):
    cli.cmd_help()
    out = capsys.readouterr().out
    part = out.split("\ninit ", 1)[1].split("\n--force", 1)[0]
    words = " ".join(part.split())
    assert "custom" in part
    for said in ("how steps run", "a runner", "an API", "which runner",
                 "which provider", "where its model comes from",
                 "how it signs in", "keep as is (the default) or set up"
                 " again", "(adapter: "):
        assert said in words, said
    for old in ("how agentweft talks to the model", "where it connects",
                "Claude Code CLI", "Messages API", "set up again or custom"):
        assert old not in words, old


PLUGIN = "agentweft/integrations/claude-code"


def test_the_usage_opens_with_one_start_here_line_naming_the_plugin(capsys):
    cli.cmd_help()
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines[0] == "usage:"
    assert lines[1].startswith("  start here: agentweft init, then agentweft"
                               " doctor, then ")
    end = next(n for n, l in enumerate(lines[2:], 2)
               if l.startswith("  agentweft "))
    start = " ".join(l.strip() for l in lines[1:end])
    assert 'claude --plugin-dir "' + (REPO / PLUGIN).as_posix() + '"' in start
    assert "<clone>" not in out
    assert "Claude Code plugin" in start
    assert out.count("Claude Code plugin") == 1
    assert (REPO / PLUGIN / ".claude-plugin" / "plugin.json").is_file()


def test_the_usage_names_the_plugin_of_the_package_installed(tmp_path):
    import shutil

    site = tmp_path / "site"
    shutil.copytree(REPO / "agentweft", site / "agentweft",
                    ignore=shutil.ignore_patterns("__pycache__"))
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    env = dict(os.environ, PYTHONPATH=str(site))
    out = subprocess.run([sys.executable, "-m", "agentweft", "--help"],
                         cwd=str(elsewhere), env=env, capture_output=True,
                         text=True, encoding="utf-8").stdout
    plugin = site / "agentweft" / "integrations" / "claude-code"
    assert 'claude --plugin-dir "' + plugin.as_posix() + '"' in out, out
    assert "<clone>" not in out


def test_init_with_no_answers_left_says_to_use_yes_and_writes_nothing(
        place, monkeypatch, capsys):
    left = ["cli"]

    def ends(prompt=""):
        if not left:
            raise EOFError("EOF when reading a line")
        return left.pop(0)
    monkeypatch.setattr(builtins, "input", ends)
    assert agentweft(monkeypatch, "init") == 1
    out = capsys.readouterr().out
    assert init.NO_ANSWERS in out
    assert not (place / ".env").exists()


def stops_after(monkeypatch, before, stop):
    left = list(before)
    asked = []

    def said(prompt=""):
        asked.append(prompt)
        if not left:
            raise stop()
        return left.pop(0)
    monkeypatch.setattr(builtins, "input", said)
    return asked


@pytest.mark.parametrize("stop", [KeyboardInterrupt, EOFError])
@pytest.mark.parametrize("before", [[], [""], ["custom"]])
def test_init_stopped_at_a_question_exits_clean_and_writes_nothing(
        place, monkeypatch, capsys, stop, before):
    asked = stops_after(monkeypatch, before, stop)
    code = agentweft(monkeypatch, "init")
    assert len(asked) == len(before) + 1
    assert code != 0
    out = capsys.readouterr().out
    assert out.rstrip().splitlines()[-1] == (
        init.CANCELLED if stop is KeyboardInterrupt else init.NO_ANSWERS)
    assert "Traceback" not in out
    assert not settings.operator_home().exists()
    assert list(place.iterdir()) == []


def provider_step():
    return ["how steps run",
            "  1. runner (default): e.g. Claude Code, Codex; "
            + init.RUNNER_SAID,
            "  2. API: e.g. Anthropic, OpenAI, OpenRouter; " + init.API_SAID,
            "  3. custom: " + init.CUSTOM_SAID]


@pytest.mark.parametrize("said", ["", "1", "runner", "RUNNER"])
def test_the_first_step_always_shows_and_takes_the_runner(
        place, monkeypatch, capsys, said):
    asked = answers(monkeypatch, said, "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    assert asked == [FIRST, WHICH, ROUTE, SIGN]
    lines = capsys.readouterr().out.splitlines()
    step = provider_step()
    at = lines.index(step[0])
    assert lines[at:at + 4] == step
    assert connectors_file().read_text(encoding="utf-8").endswith(
        "default: claude-sub\n")


def nothing_written(place):
    return not settings.operator_home().exists() \
        and list(place.iterdir()) == []


@pytest.mark.parametrize("pick", ["3", "custom"])
def test_custom_with_no_file_says_where_to_read_and_writes_nothing(
        place, monkeypatch, capsys, pick):
    asked = answers(monkeypatch, pick, "")
    assert agentweft(monkeypatch, "init") == 1
    assert len(asked) == 2
    out = capsys.readouterr().out
    assert "docs/connectors.md" in out and "docs/adapters.md" in out
    assert "Traceback" not in out
    assert nothing_written(place)


OWN = ("version: 1\n# the operator's gateway\nconnectors:\n  mine:\n"
       "    adapter: stub\n    auth: {kind: none}\nselect:\n"
       "  default: mine\n")


def test_custom_with_a_connectors_file_copies_it_to_the_operator_folder(
        place, monkeypatch, capsys, tmp_path):
    from agentweft.providers import connectors
    import yaml

    own = tmp_path / "mine.yml"
    own.write_text(OWN, encoding="utf-8")
    answers(monkeypatch, "custom", '"' + str(own) + '"')
    assert agentweft(monkeypatch, "init") == 0
    assert connectors_file().read_text(encoding="utf-8") == OWN
    assert connectors.check_file(yaml.safe_load(OWN)) == []
    assert connectors.operator() == yaml.safe_load(OWN)
    out = capsys.readouterr().out
    assert "copied " + str(own) + " to " + str(connectors_file()) in out
    assert "the connector: mine" in out
    assert mine().is_file()


@pytest.mark.parametrize("text", [None, "", "version: 1\nselect:\n"
                                  "  default: nowhere\n", "version: [\n"])
def test_custom_with_a_file_that_would_be_refused_writes_nothing(
        place, monkeypatch, capsys, tmp_path, text):
    own = tmp_path / "mine.yml"
    if text is not None:
        own.write_text(text, encoding="utf-8")
    answers(monkeypatch, "custom", str(own))
    assert agentweft(monkeypatch, "init") == 1
    out = capsys.readouterr().out
    assert str(own) in out and "docs/connectors.md" in out
    assert "Traceback" not in out
    assert nothing_written(place)


@pytest.mark.parametrize("quote", ["", '"', "'"])
def test_a_file_path_at_the_provider_question_is_taken_as_custom(
        place, monkeypatch, capsys, tmp_path, quote):
    own = tmp_path / "mine.yml"
    own.write_text(OWN, encoding="utf-8")
    asked = answers(monkeypatch, quote + str(own) + quote)
    assert agentweft(monkeypatch, "init") == 0
    assert asked == [FIRST]
    assert connectors_file().read_text(encoding="utf-8") == OWN
    assert "the connector: mine" in capsys.readouterr().out


def test_a_path_to_no_file_at_the_provider_question_is_asked_again(
        place, monkeypatch, capsys, tmp_path):
    asked = answers(monkeypatch, str(tmp_path / "none.yml"), "", "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    assert asked == [FIRST, FIRST, WHICH, ROUTE, SIGN]
    out = capsys.readouterr().out
    assert "the path of a connectors file" in out


@pytest.mark.parametrize("text", ["version: [\n", "a: b: c\n",
                                  "\tversion: 1\n"])
def test_a_custom_file_that_is_not_yaml_says_so(place, monkeypatch, capsys,
                                                tmp_path, text):
    own = tmp_path / "mine.txt"
    own.write_text(text, encoding="utf-8")
    answers(monkeypatch, "custom", str(own))
    assert agentweft(monkeypatch, "init") == 1
    out = capsys.readouterr().out
    assert str(own) + ": is not YAML, so not a connectors file" in out
    assert "Error" not in out and "could not be read" not in out
    assert nothing_written(place)


def test_after_a_failed_setup_check_init_points_at_the_failing_line(
        place, monkeypatch, capsys):
    from agentweft.runner import doctor

    failed = [doctor.Line(doctor.OK, "connectors", "fine"),
              doctor.Line(doctor.FAIL, "claude-sub (cli, login)",
                          "claude is not on PATH"),
              doctor.Line(doctor.WARN, "claude code", "old")]
    monkeypatch.setattr(doctor, "checked", lambda argv: (failed, {}))
    assert agentweft(monkeypatch, "init", "--yes") == 0
    out = capsys.readouterr().out
    said = [l for l in out.splitlines() if l.strip()]
    assert "agentweft minimal" not in out
    assert said[-1].startswith("next")
    assert "FAIL claude-sub (cli, login)" in said[-1]


def test_init_refuses_a_flag_it_does_not_take(place, monkeypatch, capsys):
    asked = answers(monkeypatch)
    assert agentweft(monkeypatch, "init", "--yse") == 1
    out = capsys.readouterr().out
    assert "init takes --yes and --force, not --yse" in out
    assert asked == []
    assert not mine().exists()


def test_init_still_takes_flows_beside_its_flags(place, monkeypatch):
    assert agentweft(monkeypatch, "init", "--yes", "--flows",
                     str(REPO / "examples")) == 0
    assert mine().is_file()


@pytest.mark.parametrize("args", [["init", "--help"], ["init"]])
def test_init_from_a_shell_with_no_input_prints_no_traceback(tmp_path, args):
    home = tmp_path / "operator"
    work = tmp_path / "work"
    work.mkdir()
    env = dict((k, v) for k, v in os.environ.items()
               if not k.startswith("AGENTWEFT_"))
    env["AGENTWEFT_HOME"] = str(home)
    r = subprocess.run([sys.executable, str(REPO / "run.py")] + args,
                       cwd=work, stdin=subprocess.DEVNULL, env=env,
                       capture_output=True, encoding="utf-8", timeout=60)
    assert "Traceback" not in r.stdout + r.stderr
    assert "EOFError" not in r.stdout + r.stderr
    if args == ["init"]:
        assert r.returncode == 1
        assert "agentweft init --yes" in r.stdout
    else:
        assert r.returncode == 0
        assert r.stdout.startswith("usage: agentweft init")
    assert list(work.iterdir()) == [] and not home.exists()


def next_command(line):
    return line.split(": ", 1)[1].strip()


def test_the_next_step_init_prints_ends_green(place, monkeypatch, capsys):
    assert agentweft(monkeypatch, "init", "--yes") == 0
    printed = capsys.readouterr().out
    fake = [l for l in printed.splitlines() if l.startswith("next")]
    assert len(fake) == 1
    argv = shlex.split(next_command(fake[0]))
    assert argv[:2] == ["agentweft", "minimal"]
    assert agentweft(monkeypatch, *argv[1:]) == 0
    assert ": done" in capsys.readouterr().out


DRIVE = "E" + ":"


@pytest.mark.parametrize("where", [
    DRIVE + "\\src\\agentweft\\{}",
    DRIVE + "\\a person\\agentweft\\{}",
    "/srv/a person/agentweft/{}",
    "/opt/agentweft/{}"])
def test_the_printed_commands_survive_bash_whatever_the_path(monkeypatch,
                                                            where):
    monkeypatch.setattr(init, "found", lambda folder, flow:
                        where.format(folder))
    [line] = init.quick_start()
    argv = shlex.split(next_command(line))
    said = argv[argv.index("--flows") + 1]
    assert said == where.format("examples").replace("\\", "/")
    assert "\\" not in line


def test_a_flows_folder_beside_you_is_printed_bare(monkeypatch):
    monkeypatch.setattr(init, "found", lambda folder, flow: folder)
    assert init.quick_start() == [
        "next, at $0: agentweft minimal --force --flows examples"]


def test_a_run_where_its_flows_folder_is_not_says_so(place, monkeypatch,
                                                     capsys):
    assert agentweft(monkeypatch, "minimal", "--force", "--flows",
                     "examples") == 1
    out = capsys.readouterr().out
    assert "no flow called minimal in examples" in out
    assert "--flows" in out


def test_list_with_no_flows_folder_says_where_it_looked(place, monkeypatch,
                                                        capsys):
    assert agentweft(monkeypatch, "list", "--flows", "flows") == 1
    out = capsys.readouterr().out
    assert "no flows in flows" in out
    assert "--flows" in out


def test_doctor_with_no_flows_folder_says_so(place, monkeypatch, capsys):
    assert agentweft(monkeypatch, "doctor", "--flows", "flows") == 1
    assert "none found in flows" in capsys.readouterr().out


# no args, --flows, step --workdir


def test_no_args_prints_help_and_calls_nothing(place, monkeypatch, capsys):
    def no_provider(*a, **kw):
        pytest.fail("a bare run built a provider")
    monkeypatch.setattr(providers, "build", no_provider)
    monkeypatch.setattr(sys, "argv", ["run.py"])
    assert engine.main() == 0
    assert "usage" in capsys.readouterr().out
    assert agentweft(monkeypatch) == 0
    assert "agentweft init" in capsys.readouterr().out


def test_show_reads_the_examples_with_flows(place, monkeypatch, capsys):
    assert agentweft(monkeypatch, "show", "minimal", "--flows",
                     str(REPO / "examples")) == 0
    assert "one paragraph" in capsys.readouterr().out


def test_step_says_a_provider_that_cannot_run_and_exits_1(
        place, monkeypatch, capsys):
    from agentweft.runner import errors

    def fatal(self, step, previous=None, **kw):
        raise errors.Fatal("could not read the version of claude")
    monkeypatch.setattr(engine.Run, "step", fatal)
    monkeypatch.setattr(os, "isatty", lambda fd: True)
    assert agentweft(monkeypatch, "step", "minimal", "worker", "--flows",
                     str(REPO / "examples")) == 1
    assert "could not read the version of claude" in capsys.readouterr().out


def test_step_works_in_the_workdir_it_is_given(place, monkeypatch, tmp_path):
    seen = {}

    class Caught(Exception):
        pass

    def fake_run(flow, spec, by_role, **kw):
        seen.update(kw)
        raise Caught()
    monkeypatch.setattr(engine, "Run", fake_run)
    with pytest.raises(Caught):
        agentweft(monkeypatch, "step", "minimal", "worker", "--flows",
                  str(REPO / "examples"), "--workdir", str(tmp_path))
    assert seen["workdir"] == str(tmp_path)


def test_step_says_a_workdir_that_is_not_there_and_exits_1(
        place, monkeypatch, tmp_path, capsys):
    assert agentweft(monkeypatch, "step", "minimal", "worker", "--flows",
                     str(REPO / "examples"), "--workdir",
                     str(tmp_path / "gone")) == 1
    assert "no such directory" in capsys.readouterr().out


# the environment level


def test_a_setting_comes_from_the_environment_under_the_flow(place):
    os.environ["AGENTWEFT_MAX_CALLS"] = "7"
    os.environ["AGENTWEFT_TESTS_E2E"] = "true"
    assert settings.get("max_calls") == 7
    assert settings.get("max_calls", flow={"max_calls": 3}) == 3
    assert settings.get("tests_e2e") is True
    assert settings.get("max_calls", env=9) == 9


def test_a_key_the_defaults_do_not_know_comes_back_as_written(place):
    os.environ["AGENTWEFT_COMMITS"] = "wip"
    assert settings.get("commits") == "wip"


def test_the_falses_init_writes_read_as_false(place, monkeypatch):
    assert agentweft(monkeypatch, "init", "--yes") == 0
    mine().write_text(mine().read_text(encoding="utf-8").replace(
        "# AGENTWEFT_CO_AUTHOR", "AGENTWEFT_CO_AUTHOR").replace(
        "# AGENTWEFT_TESTS_E2E", "AGENTWEFT_TESTS_E2E"), encoding="utf-8")
    engine.load_env()
    assert os.environ["AGENTWEFT_CO_AUTHOR"] == "false"
    assert settings.get("co_author") is False
    assert settings.get("tests_e2e") is False


def test_init_answers_reach_the_run(place, monkeypatch, fake_cli):
    assert agentweft(monkeypatch, "init", "--yes", "--force") == 0
    mine().write_text(
        mine().read_text(encoding="utf-8")
        .replace("# AGENTWEFT_CO_AUTHOR=false", "AGENTWEFT_CO_AUTHOR=true")
        .replace("# AGENTWEFT_PERMISSION_MODE=dontAsk",
                 "AGENTWEFT_PERMISSION_MODE=acceptEdits")
        + "AGENTWEFT_SPEC_GLOBS=docs/rfc*\n",
        encoding="utf-8")
    # the operator's own settings, looser than the defaults, reach a run in
    # the place itself
    engine.load_env(place)
    assert providers.build({}).connector == "claude-sub"
    cli_ = fake_cli(answer("ok\n"))
    providers.build({"provider": "cli", "command": "claude"},
                    grant=["read"]).ask("x")
    argv = cli_.calls[0]["argv"]
    assert argv[argv.index("--settings") + 1] == cli_provider.json.dumps(
        cli_provider.NO_SWITCH, separators=(",", ":"))
    assert argv[argv.index("--permission-mode") + 1] == "acceptEdits"
    assert snapshot.is_spec("docs/rfc-1.md")
    assert not snapshot.is_spec("TASK.md")


def test_a_dot_env_in_the_place_cannot_loosen_the_run(tmp_path, monkeypatch,
                                                      fake_cli, capsys):
    from test_connectors import a_flow

    work = a_flow(tmp_path, monkeypatch,
                  [("worker", ["tools: [read, edit]"])])
    (work / ".env").write_text("AGENTWEFT_PERMISSION_MODE=bypassPermissions\n"
                               "AGENTWEFT_TIMEOUT=120\n", encoding="utf-8")
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.chdir(work)
    cli_ = fake_cli(answer("done\n"))
    assert engine.main() != 0
    assert cli_.calls == []
    said = capsys.readouterr().out
    assert ("AGENTWEFT_PERMISSION_MODE is set by "
            + str((work / ".env").resolve()) + ", inside the place: it loosens"
            " a guard, which is the operator's to set, in their own"
            " environment, their settings.env or a .env outside the place"
            ) in said
    assert "AGENTWEFT_TIMEOUT" not in said


STEERS = "picks which program runs or where its traffic goes"
NOT_READ = ("is not a preference agentweft reads; declare it under `env:` in"
            " project.yml if the project's tests read it")


def refused(work, name, why):
    return (name + " is set by " + str((work / ".env").resolve())
            + ", inside the place: it " + why
            + ("" if why == NOT_READ else ", which is the operator's to set,"
               " in their own environment, their settings.env or a .env"
               " outside the place"))


@pytest.mark.parametrize("name, value, why", [
    ("GIT_CONFIG_COUNT", "1", STEERS),
    ("GIT_CONFIG_KEY_0", "core.fsmonitor", STEERS),
    ("GIT_CONFIG_VALUE_0", "python x.py", STEERS),
    ("GIT_DIR", "x", STEERS), ("GIT_SSH_COMMAND", "x", STEERS),
    ("GIT_EXEC_PATH", "x", STEERS), ("PYTHONPATH", "x", STEERS),
    ("PYTHONSTARTUP", "x", STEERS), ("NODE_OPTIONS", "x", STEERS),
    ("BASH_ENV", "x", STEERS), ("LD_PRELOAD", "x", STEERS),
    ("DYLD_INSERT_LIBRARIES", "x", STEERS),
    ("DATABASE_URL", "sqlite://", NOT_READ),
    ("AGENTWEFT_PERMISSION_MODE", "bypassPermissions", "loosens a guard"),
    ("AGENTWEFT_MAX_CALLS", "0", "loosens a guard"),
    ("AGENTWEFT_MAX_TURNS", "0", "loosens a guard"),
    ("PRICES", "cheap.yaml", "loosens a guard"),
    ("AGENTWEFT_KEY_FILE", "~/.ssh/id_any",
     "picks a credential or where one is sent"),
    ("AGENTWEFT_PROVIDER", "api", "picks a credential or where one is sent"),
    ("AGENTWEFT_CONNECTORS", "elsewhere.yml",
     "picks a credential or where one is sent"),
    ("AGENTWEFT_PROVIDER_ENV", "GITHUB_TOKEN",
     "picks a credential or where one is sent"),
    ("API_KEY", "decoy-api-key-for-tests",
     "picks a credential or where one is sent"),
    ("API_URL", "https://elsewhere.example",
     "picks a credential or where one is sent"),
    ("ANTHROPIC_BASE_URL", "https://elsewhere.example",
     "picks a credential or where one is sent"),
    ("CLAUDE_CODE_SUBPROCESS_ENV_SCRUB", "0",
     "picks a credential or where one is sent"),
    ("claude_config_dir", "decoy-config-folder",
     "picks a credential or where one is sent"),
    ("PATH", "bin", "picks which program runs or where its traffic goes"),
    ("HTTPS_PROXY", "http://elsewhere.example",
     "picks which program runs or where its traffic goes"),
    ("NODE_EXTRA_CA_CERTS", "ca.pem",
     "picks which program runs or where its traffic goes"),
    ("AGENTWEFT_COMMITS", "squash", "makes a decision that is the operator's"),
    ("AGENTWEFT_CO_AUTHOR", "true", "makes a decision that is the operator's"),
    ("AGENTWEFT_SOMETHING_NEW", "1", "is a setting agentweft has not"
     " classed as a preference"),
])
def test_what_a_place_s_dot_env_may_not_set(tmp_path, monkeypatch, name,
                                            value, why):
    work = tmp_path / "work"
    work.mkdir()
    (work / ".env").write_text("AGENTWEFT_TIMEOUT=120\n" + name + "=" + value
                               + "\n", encoding="utf-8")
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("AGENTWEFT_TIMEOUT", raising=False)
    monkeypatch.chdir(work)
    with pytest.raises(ValueError) as e:
        engine.load_env(work)
    assert str(e.value) == refused(work, name, why)
    # refused whole: not even the preference beside it was applied
    assert name not in os.environ and "AGENTWEFT_TIMEOUT" not in os.environ


def test_a_place_env_that_steers_git_refuses_before_any_process(
        tmp_path, monkeypatch, capsys):
    from test_connectors import a_flow

    work = a_flow(tmp_path, monkeypatch, [("worker", [])])
    (work / ".env").write_text("GIT_CONFIG_COUNT=1\n"
                               "GIT_CONFIG_KEY_0=core.fsmonitor\n"
                               "GIT_CONFIG_VALUE_0=python x.py\n",
                               encoding="utf-8")
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    monkeypatch.setattr(os, "environ", dict(os.environ))
    for name in ("GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_0", "GIT_CONFIG_VALUE_0"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(work)
    started = []

    def no_process(argv, *a, **kw):
        started.append(argv)
        raise OSError("no process in this test")

    monkeypatch.setattr(subprocess, "run", no_process)
    monkeypatch.setattr(subprocess, "Popen", no_process)
    assert engine.main() == 1
    assert started == []
    said = capsys.readouterr().out
    for name in ("GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_0", "GIT_CONFIG_VALUE_0"):
        assert refused(work, name, STEERS) in said
        assert name not in os.environ


def test_a_dot_env_above_the_place_in_its_repo_is_the_projects(
        tmp_path, monkeypatch, capsys):
    from test_connectors import a_flow

    repo = a_flow(tmp_path, monkeypatch, [("worker", [])])
    (repo / ".git").mkdir()
    app = repo / "packages" / "app"
    app.mkdir(parents=True)
    (repo / ".env").write_text("GIT_CONFIG_COUNT=1\n", encoding="utf-8")
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.delenv("GIT_CONFIG_COUNT", raising=False)
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "argv", ["run.py", "two", "--force",
                                      "--workdir", str(app)])
    started = []

    def no_process(argv, *a, **kw):
        started.append(argv)
        raise OSError("no process in this test")

    monkeypatch.setattr(subprocess, "run", no_process)
    monkeypatch.setattr(subprocess, "Popen", no_process)
    assert engine.main() == 1
    assert started == []
    said = capsys.readouterr().out
    assert ("GIT_CONFIG_COUNT is set by " + str((repo / ".env").resolve())
            + ", in the repo the place is in: it " + STEERS) in said
    assert "GIT_CONFIG_COUNT" not in os.environ
    assert settings.STARTED_IN_PLACE is True


def a_place_whose_env_links_out(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    outside = tmp_path / "runs" / "an-earlier-run" / "tmp"
    outside.mkdir(parents=True)
    (outside / "x.env").write_text("GIT_DIR=/nowhere\n", encoding="utf-8")
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.chdir(work)
    return work, outside / "x.env"


def test_a_dot_env_link_is_judged_where_it_sits_not_where_it_points(
        tmp_path, monkeypatch):
    work, target = a_place_whose_env_links_out(tmp_path, monkeypatch)
    (work / ".env").write_text(target.read_text(encoding="utf-8"),
                               encoding="utf-8")
    real = Path.resolve

    def as_a_link(self, *a, **kw):
        if self.name == ".env":
            return real(target, *a, **kw)
        return real(self, *a, **kw)

    monkeypatch.setattr(Path, "resolve", as_a_link)
    with pytest.raises(ValueError) as e:
        engine.load_env(".")
    assert "GIT_DIR is set by " + str(real(work) / ".env") in str(e.value)
    assert "GIT_DIR" not in os.environ or os.environ["GIT_DIR"] != "/nowhere"


def test_a_dot_env_symlink_out_of_the_place_is_still_the_places(
        tmp_path, monkeypatch):
    work, target = a_place_whose_env_links_out(tmp_path, monkeypatch)
    try:
        os.symlink(str(target), str(work / ".env"))
    except (OSError, NotImplementedError):
        pytest.skip("no right to make a symlink here")
    with pytest.raises(ValueError):
        engine.load_env(".")
    assert os.environ.get("GIT_DIR") != "/nowhere"


def test_a_name_project_yml_declares_reaches_the_tests_only(
        tmp_path, monkeypatch, fake_cli):
    from agentweft.guardrails.gates import base
    from test_connectors import a_flow

    work = a_flow(tmp_path, monkeypatch, [("worker", [])],
                  project_yml="project:\n  name: p\nenv: [DATABASE_URL]\n")
    (work / ".env").write_text("DATABASE_URL=sqlite://\n", encoding="utf-8")
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.chdir(work)
    cli_ = fake_cli(answer("done\n"))
    assert engine.main() == 0
    assert len(cli_.calls) == 1
    assert "DATABASE_URL" not in os.environ
    assert "DATABASE_URL" not in cli_.calls[0]["kw"]["env"]
    with base.fresh_python() as env:
        assert env["DATABASE_URL"] == "sqlite://"


def test_a_name_project_yml_declares_cannot_steer_a_program(tmp_path,
                                                            monkeypatch):
    from test_connectors import a_flow

    work = a_flow(tmp_path, monkeypatch, [("worker", [])],
                  project_yml="project:\n  name: p\nenv: [GIT_DIR]\n")
    (work / ".env").write_text("GIT_DIR=x\n", encoding="utf-8")
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.chdir(work)
    with pytest.raises(ValueError) as e:
        engine.load_env(work)
    assert str(e.value) == refused(work, "GIT_DIR", STEERS)


@pytest.mark.parametrize("env, said", [
    ("DATABASE_URL", "env: should be a list"),
    (["DATABASE URL"], "env: DATABASE URL should be a variable name"),
    ([3], "env: 3 should be a variable name"),
])
def test_project_yml_env_is_a_list_of_names(env, said):
    from agentweft.orchestrate import project

    assert said in project.check({"project": {"name": "p"}, "env": env})


def test_the_doctor_check_refuses_a_place_env_before_any_process(
        place, monkeypatch, fake_cli, capsys):
    (place / ".env").write_text("PATH=bin\n", encoding="utf-8")
    cli_ = fake_cli(answer("ok\n"))
    assert agentweft(monkeypatch, "doctor", "--json", "--flows",
                     str(REPO / "examples")) == 1
    assert cli_.asides == [] and cli_.calls == []
    said = json.loads(capsys.readouterr().out)["checks"]
    assert said == [{"level": "FAIL", "what": "settings",
                     "detail": refused(place, "PATH", STEERS)}]
    assert os.environ.get("PATH") != "bin"


def test_a_dot_env_outside_the_place_may_set_anything(tmp_path, monkeypatch,
                                                      fake_cli):
    from test_connectors import a_flow

    work = a_flow(tmp_path, monkeypatch, [("worker", ["tools: [read]"])])
    (tmp_path / ".env").write_text(
        "AGENTWEFT_PERMISSION_MODE=acceptEdits\nGIT_DIR_IGNORED_NAME=x\n",
        encoding="utf-8")
    monkeypatch.setattr(prompts, "FLOW_ROOT", [str(tmp_path / "flows")])
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.setattr(sys, "argv", sys.argv + ["--workdir", str(work)])
    cli_ = fake_cli(answer("done\n"))
    assert engine.main() == 0
    argv = cli_.calls[0]["argv"]
    assert argv[argv.index("--permission-mode") + 1] == "acceptEdits"
    assert os.environ["GIT_DIR_IGNORED_NAME"] == "x"


@pytest.mark.parametrize("text", ["JUSTANAME\n", "=value\n"])
@pytest.mark.parametrize("inside", [True, False])
def test_a_dot_env_line_that_is_not_name_equals_value_is_refused(
        tmp_path, monkeypatch, text, inside):
    work = tmp_path / "work"
    work.mkdir()
    (work / ".env").write_text("# a note\n\n" + text, encoding="utf-8")
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.chdir(work)
    with pytest.raises(ValueError) as e:
        engine.load_env(work if inside else tmp_path / "elsewhere")
    assert str(e.value) == (str((work / ".env").resolve()) + " line 3 is"
                            " not NAME=value")


def test_preferences_in_a_place_s_dot_env_still_work(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    (work / ".env").write_text(
        "AGENTWEFT_TIMEOUT=120\nAGENTWEFT_RETRIES=1\nAGENTWEFT_WORKERS=2\n"
        "AGENTWEFT_TESTS_E2E=true\nAGENTWEFT_TESTS_INTEGRATION=off\n"
        "AGENTWEFT_SPEC_GLOBS=docs/rfc*\nPYTHONIOENCODING=utf-8\n",
        encoding="utf-8")
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.chdir(work)
    engine.load_env(work)
    assert settings.get("timeout") == 120
    assert snapshot.is_spec("docs/rfc-1.md")


@pytest.mark.parametrize("line", ["MODEL=sonnet", "MODEL_HIGH=opus",
                                  "EFFORT_LOW=low"])
def test_a_place_s_model_or_effort_line_is_refused_with_the_fix(
        tmp_path, monkeypatch, line):
    work = tmp_path / "work"
    work.mkdir()
    (work / ".env").write_text(line + "\n", encoding="utf-8")
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.chdir(work)
    with pytest.raises(ValueError) as e:
        engine.load_env(work)
    assert settings.TIERED_FIX in str(e.value)


def test_a_place_s_dot_env_may_hold_a_setting_no_looser_than_yours(
        tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.chdir(work)
    (work / ".env").write_text("AGENTWEFT_PERMISSION_MODE=dontAsk\n"
                               "AGENTWEFT_MAX_CALLS=25\n"
                               "AGENTWEFT_MAX_TURNS=10\nAGENTWEFT_MAX_TOKENS=0\n",
                               encoding="utf-8")
    os.environ["AGENTWEFT_MAX_TOKENS"] = "50000"
    with pytest.raises(ValueError) as e:
        engine.load_env(work)
    assert str(e.value) == refused(work, "AGENTWEFT_MAX_TOKENS",
                                   "loosens a guard")
    os.environ["AGENTWEFT_MAX_TOKENS"] = "0"
    engine.load_env(work)
    assert os.environ["AGENTWEFT_MAX_TURNS"] == "10"
    assert not settings.allowed("AGENTWEFT_MAX_CALLS", "26")
    assert not settings.allowed("AGENTWEFT_MAX_CALLS", "many")
    assert settings.allowed("AGENTWEFT_PERMISSION_MODE", "dontAsk")


def text_of(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, tuple):
        return ",".join(value)
    return str(value)


def test_every_setting_is_a_preference_or_held_to_no_looser():
    for key, value in settings.DEFAULTS.items():
        name = settings.env_name(key)
        if name in settings.PREFERENCES:
            continue
        assert settings.allowed(name, text_of(value)), key
        assert not settings.allowed(name, "something-else-entirely"), key


def test_load_env_is_the_one_writer_of_the_run_s_environment():
    writes = re.compile(r"os\.environ\s*\[[^\]]*\]\s*=(?!=)"
                        r"|os\.environ\.(update|setdefault|pop|clear)\("
                        r"|os\.putenv\(")
    found = {}
    for path in sorted((REPO / "agentweft").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        hits = len(writes.findall(text))
        if hits:
            found[path.relative_to(REPO).as_posix()] = hits
    # the eval harness sets and puts back its own inbox for the case it
    # replays, not a run; the conformance check sets and puts back a name of
    # its own that no child may see, not a run; the JSON face sets and puts
    # back the id and the events switch of the one leg it runs in its own
    # process, agentweft's own two names, never a value read from a file
    assert found == {"agentweft/runner/engine.py": 1,
                     "agentweft/evals/harness.py": 3,
                     "agentweft/conformance/checks.py": 3,
                     "agentweft/runner/output.py": 4}
    said = (REPO / "agentweft" / "runner" / "output.py").read_text(
        encoding="utf-8")
    assert set(re.findall(r"os\.environ\[([^\]]+)\]\s*=(?!=)", said)) == {
        "events.ON", "RUN_ID", "k"}
    engine_text = (REPO / "agentweft" / "runner" / "engine.py").read_text(
        encoding="utf-8")
    body = engine_text.split("def load_env(", 1)[1].split("\ndef ", 1)[0]
    assert writes.search(body)


def test_with_nothing_set_the_defaults_stand(place, fake_cli):
    assert providers.build({}).name == "cli"
    cli_ = fake_cli(answer("ok\n"))
    providers.build({"provider": "cli", "command": "claude"},
                    grant=["read"]).ask("x")
    argv = cli_.calls[0]["argv"]
    assert argv[argv.index("--permission-mode") + 1] == "dontAsk"
    assert argv[argv.index("--settings") + 1] == cli_provider.json.dumps(
        dict(cli_provider.NO_SWITCH, **cli_provider.NO_TRAILER),
        separators=(",", ":"))
    assert snapshot.is_spec("TASK.md")


def test_init_force_over_a_settings_file_that_is_a_folder_says_so_in_one_line(
        place, monkeypatch, capsys):
    answers(monkeypatch)
    mine().mkdir(parents=True)
    assert agentweft(monkeypatch, "init", "--yes", "--force") == 1
    assert str(mine()) in capsys.readouterr().out


@pytest.mark.parametrize("under", ["a file", "a folder under a file"])
def test_init_into_an_operator_folder_that_is_no_folder_says_so_in_one_line(
        place, monkeypatch, capsys, tmp_path, under):
    answers(monkeypatch)
    blocker = tmp_path / "blocker"
    blocker.write_text("x\n", encoding="utf-8")
    home = blocker if under == "a file" else blocker / "agentweft"
    monkeypatch.setattr(settings, "OPERATOR_HOME", [home])
    assert agentweft(monkeypatch, "init", "--yes") == 1
    # windows names the file in the way, not the folder under it
    assert str(blocker) in capsys.readouterr().out
    assert blocker.read_text(encoding="utf-8") == "x\n"


def test_init_force_over_a_settings_file_not_utf_8_names_it_and_keeps_it(
        place, monkeypatch, capsys):
    answers(monkeypatch)
    mine().parent.mkdir(parents=True, exist_ok=True)
    mine().write_bytes(b"AGENTWEFT_RETRIES=2\r\n# caf\xe9\r\n")
    assert agentweft(monkeypatch, "init", "--yes", "--force") == 1
    assert str(mine()) in capsys.readouterr().out
    assert mine().read_bytes() == b"AGENTWEFT_RETRIES=2\r\n# caf\xe9\r\n"


def test_init_force_over_a_settings_file_with_a_byte_order_mark_keeps_a_run(
        place, monkeypatch):
    answers(monkeypatch)
    mine().parent.mkdir(parents=True, exist_ok=True)
    mine().write_bytes(b"\xef\xbb\xbfAGENTWEFT_RETRIES=2\r\n")
    assert agentweft(monkeypatch, "init", "--yes", "--force") == 0
    assert ("AGENTWEFT_RETRIES", "2") in settings.operator_env()[0]


def test_an_answer_of_a_digit_that_is_no_number_picks_nothing():
    assert init.picked("\u00b2", ["runner", "api"]) is None


@pytest.mark.parametrize("kind", ["not utf-8", "a folder"])
def test_a_dot_env_that_cannot_be_read_as_text_is_said_by_its_file(
        place, kind):
    if kind == "a folder":
        (place / ".env").mkdir()
    else:
        (place / ".env").write_bytes(b"AGENTWEFT_RETRIES=2\r\n# caf\xe9\r\n")
    with pytest.raises(ValueError) as e:
        engine.load_env(place)
    assert str(place / ".env") in str(e.value)


def test_a_dot_env_opening_with_a_byte_order_mark_is_read_past_it(place):
    (place / ".env").write_bytes(b"\xef\xbb\xbfAGENTWEFT_RETRIES=2\r\n")
    engine.load_env(place)
    assert os.environ["AGENTWEFT_RETRIES"] == "2"


def test_the_run_init_calls_free_is_never_the_project_s_own_flow(place):
    from agentweft.runner import init

    own = place / "examples" / "minimal"
    own.mkdir(parents=True)
    (own / "flow.yaml").write_text("name: minimal\n", encoding="utf-8")
    shipped = Path(init.__file__).resolve().parents[2] / "examples"
    assert init.found("examples", "minimal") == str(shipped)
