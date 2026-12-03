"""a step on a connector reads no model or effort from the environment; its
tier is its connector's map or a refusal naming the connectors file; a run
asks a role's tier with --tier-for and a model id with --model-for."""
import sys

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft import providers
from agentweft.providers import api_provider, cli_provider, connectors
from agentweft.runner import models

ENV_NAMES = ("MODEL", "EFFORT", "MODEL_STRONG", "EFFORT_LIGHT", "MODEL_HIGH",
             "EFFORT_MID", "MODEL_FRONTIER", "MODEL_LOW")
MINE = {"adapter": "claude-cli", "endpoint": {"kind": "anthropic"},
        "auth": {"kind": "login"},
        "models": {"strong": {"model": "m-strong", "effort": "high"}}}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def operator_file(tmp_path, monkeypatch, body):
    path = tmp_path / "op" / "connectors.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(dict({"version": 1}, **body)),
                    encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))
    return path


def test_a_connector_with_no_map_refuses_a_tier_naming_the_file(
        tmp_path, monkeypatch):
    path = operator_file(tmp_path, monkeypatch, {"connectors": {
        "bare": {k: v for k, v in MINE.items() if k != "models"}}})
    monkeypatch.setenv("MODEL_STRONG", "from-the-shell")
    monkeypatch.setenv("MODEL", "from-the-shell")
    with pytest.raises(ValueError) as e:
        providers.build("bare", tier="strong", where=tmp_path)
    assert str(e.value) == (
        "bare maps no strong model: map it under models: in the operator's"
        " connectors file (" + str(path) + "), or name another connector")


def test_a_built_in_with_no_operator_map_reads_no_tier_from_the_env(
        tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_STRONG", "from-the-shell")
    monkeypatch.setenv("MODEL", "from-the-shell")
    p = providers.build("claude-sub", tier="strong", where=tmp_path)
    assert p.opts["model"] == connectors.shipped("claude-sub")["strong"][
        "model"]


def test_the_refusal_names_the_file_agentweft_connectors_names(
        tmp_path, monkeypatch):
    path = operator_file(tmp_path, monkeypatch, {"connectors": {"mine": MINE}})
    with pytest.raises(ValueError) as e:
        providers.build("mine", tier="light", where=tmp_path)
    assert "(" + str(path) + ")" in str(e.value)


@pytest.mark.parametrize("name", ["MODEL_STRONG", "MODEL_HIGH",
                                  "EFFORT_LIGHT", "EFFORT_MID"])
def test_a_connector_step_refuses_a_per_tier_name_in_the_env(
        tmp_path, monkeypatch, name):
    operator_file(tmp_path, monkeypatch, {"connectors": {"mine": MINE}})
    monkeypatch.setenv(name, "x")
    p = providers.build("mine", tier="strong", where=tmp_path)
    assert p.refuses() == (
        name + " is set in the shell, and a step on a connector reads no"
        " model or effort from the environment: unset it; a model per tier is"
        " mapped under models: in the operator's connectors file ("
        + str(connectors.file_named()) + ")")


@pytest.mark.parametrize("name", ["MODEL", "EFFORT"])
def test_a_bare_model_or_effort_name_is_a_notice_never_a_refusal(
        tmp_path, monkeypatch, name):
    """other tools set MODEL or EFFORT (a CI job, a shell profile): it is
    no refusal of every connector run, only said once."""
    operator_file(tmp_path, monkeypatch, {"connectors": {"mine": MINE}})
    monkeypatch.setenv(name, "x")
    p = providers.build("mine", tier="strong", where=tmp_path)
    assert p.refuses() == ""
    assert connectors.env_notice() == (
        name + " is set in the shell; a step on a connector does not read it")


def test_a_per_tier_name_from_the_place_s_env_file_says_so(tmp_path,
                                                          monkeypatch):
    from agentweft.runner import settings
    operator_file(tmp_path, monkeypatch, {"connectors": {"mine": MINE}})
    monkeypatch.setenv("MODEL_HIGH", "x")
    monkeypatch.setitem(settings.DOTENV, "MODEL_HIGH", "/p/.env")
    p = providers.build("mine", tier="strong", where=tmp_path)
    assert p.refuses().startswith("MODEL_HIGH is set in /p/.env, and a step")


def test_every_such_name_set_is_said_once(tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"mine": MINE}})
    monkeypatch.setenv("MODEL", "x")
    monkeypatch.setenv("EFFORT_MID", "y")
    monkeypatch.setenv("MODEL_LOW", "y")
    p = providers.build("mine", tier="strong", where=tmp_path)
    assert p.refuses().startswith("EFFORT_MID, MODEL_LOW are set in the"
                                  " shell, and")


@pytest.mark.parametrize("blank", ["", "  "])
def test_a_blank_name_is_not_a_setting(tmp_path, monkeypatch, blank):
    operator_file(tmp_path, monkeypatch, {"connectors": {"mine": MINE}})
    monkeypatch.setenv("MODEL", blank)
    assert providers.build("mine", tier="strong", where=tmp_path).refuses() \
        == ""


def test_a_name_that_only_starts_like_one_is_not_refused(tmp_path,
                                                         monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"mine": MINE}})
    monkeypatch.setenv("MODELS_DIR", "x")
    monkeypatch.setenv("MODEL_PATH", "x")
    assert providers.build("mine", tier="strong", where=tmp_path).refuses() \
        == ""


def test_a_connector_step_with_no_tier_asks_no_model_from_the_env(
        tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL", "from-the-shell")
    monkeypatch.setenv("EFFORT", "max")
    p = providers.build("claude-sub", where=tmp_path)
    assert p.asks_for() is None
    assert p.own_effort() == ""
    argv, _ = p.argv("go")
    assert "--model" not in argv and "--effort" not in argv


def test_the_map_still_answers_a_connector_step(tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"mine": MINE}})
    argv, _ = providers.build("mine", tier="strong", where=tmp_path).argv("go")
    assert argv[argv.index("--model") + 1] == "m-strong"
    assert argv[argv.index("--effort") + 1] == "high"


def test_a_four_word_tier_on_no_connector_is_refused(tmp_path):
    with pytest.raises(ValueError) as e:
        providers.build({"provider": "cli"}, tier="strong", where=tmp_path)
    assert str(e.value) == (
        "tier strong is mapped by a connector, and this step runs on none:"
        " name one under select: default in the operator's connectors file ("
        + str(connectors.file_named()) + ")")


def test_a_step_on_no_connector_reads_no_per_tier_name(tmp_path,
                                                       monkeypatch):
    monkeypatch.delenv("MODEL", raising=False)
    monkeypatch.setenv("MODEL_LOW", "low-in-replay")
    monkeypatch.setenv("MODEL_LIGHT", "light-in-replay")
    p = providers.build({"provider": "cli"}, where=tmp_path)
    assert p.asks_for() is None
    assert p.refuses() == ""


def test_the_messages_adapter_reads_no_model_from_the_env(monkeypatch):
    monkeypatch.setenv("MODEL", "from-the-shell")
    monkeypatch.setenv("MODEL_HIGH", "from-the-shell")
    monkeypatch.setenv("EFFORT", "high")
    monkeypatch.setenv("API_KEY", "k" * 40)
    p = api_provider.ApiProvider(tier="high")
    assert p.asks_for() is None
    assert p.own_effort() == ""
    ok, said = p.check()
    assert not ok
    assert said == ("no model: map one per tier under models: in the"
                    " operator's connectors file ("
                    + str(connectors.file_named())
                    + "), or name one on the step")


def test_the_messages_adapter_takes_a_model_named_on_its_block():
    p = api_provider.ApiProvider(model="m-named", effort="low")
    assert p.asks_for() == "m-named"
    assert p.own_effort() == "low"


# the run's flags


def test_tier_for_takes_the_four_words():
    argv = ["run.py", "f", "--tier-for", "worker=light,reviewer=frontier"]
    assert models.chosen(argv) == {"worker": "light", "reviewer": "frontier"}


@pytest.mark.parametrize("typed, said", [
    ("worker=high", "--tier-for: worker=high is an old tier word; write"
                    " strong"),
    ("worker=low", "--tier-for: worker=low is an old tier word; write light"),
    ("worker=gpt-x", "--tier-for: worker should be one of light, standard,"
                     " strong, frontier"),
])
def test_tier_for_refuses_anything_else(typed, said):
    with pytest.raises(ValueError) as e:
        models.chosen(["run.py", "f", "--tier-for", typed])
    assert str(e.value) == said


def test_model_for_takes_a_model_id_and_refuses_a_tier():
    assert models.chosen(["run.py", "f", "--model-for", "worker=m-1"]) == \
        {"worker": "m-1"}
    with pytest.raises(ValueError) as e:
        models.chosen(["run.py", "f", "--model-for", "worker=strong"])
    assert str(e.value) == ("--model-for takes a model id; strong is a tier:"
                            " --tier-for worker=strong")


def test_a_role_given_to_both_flags_is_refused():
    with pytest.raises(ValueError) as e:
        models.chosen(["run.py", "f", "--model-for", "worker=m-1",
                       "--tier-for", "worker=light"])
    assert str(e.value) == "worker is given twice"


def test_a_tier_for_word_is_a_tier_to_the_runner():
    assert models.is_tier("frontier")
    assert models.is_tier("light")
    assert not models.is_tier("m-1")


def test_a_run_s_tier_reaches_the_connector_s_map(tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"mine": MINE}})
    p = providers.build("mine", tier="strong", where=tmp_path)
    assert isinstance(p, cli_provider.CliProvider)
    assert p.asks_for() == "m-strong"
