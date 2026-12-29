"""the hook switches agentweft's own git reads off a place's config, and
what it says when it cannot, held exactly: each case here kills a mutant
the module's own tests let through."""
import subprocess

import pytest

from agentweft.guardrails import owngit

CONFIG = """[hook]
\tfoo = bar
[hook "a"]
\tcommand = run \\"two words\\"\\nand a second line
\tevent = pre-commit
[hook "b"]
\tcommand = other
"""


def a_place(tmp_path, config):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True,
                   capture_output=True)
    with open(tmp_path / ".git" / "config", "a", encoding="utf-8") as f:
        f.write(config)
    return ("-C", str(tmp_path))


def test_every_hook_the_config_names_is_switched_off_once(tmp_path):
    assert owngit.hooks_off(*a_place(tmp_path, CONFIG)) == [
        "-c", "hook.a.enabled=false", "-c", "hook.b.enabled=false"]


def test_a_hook_named_with_an_equals_sign_is_refused_by_its_key(tmp_path):
    with pytest.raises(owngit.Refused) as e:
        owngit.hooks_off(*a_place(tmp_path, '[hook "x=y"]\n\tcommand = z\n'))
    assert str(e.value) == "hook.x=y.command names a hook no -c can switch off"


def test_a_config_git_cannot_read_is_refused_with_git_s_exit(tmp_path):
    with pytest.raises(owngit.Refused) as e:
        owngit.hooks_off(*a_place(tmp_path, "[hook\n"))
    assert str(e.value).startswith(
        "git could not read the config, so no hook in it can be switched off"
        " (exit 128): fatal: bad config line")


@pytest.mark.parametrize("args, leading", [
    (("-C", "x"), ["-C", "x"]),
    (("-q", "status"), ["-q"]),
    (("-C", "x", "-c", "k=v", "status", "-s"), ["-C", "x", "-c", "k=v"])],
    ids=["options alone", "an option with no value", "values then a command"])
def test_the_leading_options_end_at_the_git_command(args, leading):
    assert owngit._leading(args) == leading


@pytest.mark.parametrize("name, said", [
    ("gh_accesstoken", True), ("TOKEN_PATH", True), ("PATH", False)],
    ids=["a lower case name", "the secret part first", "no secret part"])
def test_a_name_says_it_holds_a_secret_by_a_part_of_it(name, said):
    assert owngit.secret_shaped(name) is said


def test_the_environment_given_is_the_one_stripped():
    assert owngit.env({"ANTHROPIC_API_KEY": "k", "HOME": "/h"}) == \
        {"HOME": "/h", "GIT_OPTIONAL_LOCKS": "0"}


def test_a_place_whose_hooks_cannot_be_switched_off_is_refused_by_name(
        tmp_path):
    a_place(tmp_path, '[hook "x=y"]\n\tcommand = z\n')
    with pytest.raises(ValueError) as e:
        owngit.check(tmp_path)
    assert str(e.value).startswith(
        "agentweft runs git in " + str(tmp_path) + " only with every hook"
        " its config declares switched off, and it cannot here:"
        " hook.x=y.command names a hook no -c can switch off. fix that"
        " config,")
