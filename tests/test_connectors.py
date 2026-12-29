"""named connectors: a route declared once, by the operator, and picked by
name on a step, each started with its own credential and no other."""
import json
import sys
import types
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft import providers
from agentweft.orchestrate import project, workflow
from agentweft.providers import api_provider, launcher
from agentweft.runner import engine, prompts, resume, spend, state, stops

from conftest import found as found_as

KEY = "decoy-key-for-tests-0001"
CLAUDE = "provider:\n  provider: cli\n  command: claude\n  model: m-small\n"


def answer(text):
    return (0, json.dumps({"type": "result", "is_error": False, "result": text,
                           "session_id": "s-1", "total_cost_usd": 0.25,
                           "usage": {"input_tokens": 10, "output_tokens": 4},
                           "modelUsage": {"m-small-1": {}}}).encode("utf-8"),
            b"")


def key_file(tmp_path, text=KEY, name="aw-key.txt"):
    outside = tmp_path / "keys"
    outside.mkdir(exist_ok=True)
    path = outside / name
    path.write_text(text, encoding="utf-8")
    return path


def operator(tmp_path, monkeypatch, declared):
    path = tmp_path / "operator" / "connectors.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"version": 1, "connectors": declared}),
                    encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))
    return path


def keyed(tmp_path, monkeypatch, path, **more):
    """-> the name of an operator's connector reading its key from `path`."""
    operator(tmp_path, monkeypatch, {"keyed": dict({
        "adapter": "claude-cli", "endpoint": {"kind": "anthropic"},
        "auth": {"kind": "key", "file": str(path)}}, **more)})
    return "keyed"


def a_flow(tmp_path, monkeypatch, steps, tail=CLAUDE, project_yml=None):
    place = tmp_path / "place"
    place.mkdir()
    home = tmp_path / "orchestrate"
    home.mkdir()
    monkeypatch.setattr(workflow, "ROOT", [str(home)])
    if project_yml is not None:
        (home / "project.yml").write_text(project_yml, encoding="utf-8")
    d = tmp_path / "flows" / "two"
    d.mkdir(parents=True)
    body = "name: two\nworkdir: " + json.dumps(str(place)) + "\nsteps:\n"
    for role, more in steps:
        body += "  - role: " + role + "\n    prompt: " + role + ".md\n"
        for line in more:
            body += "    " + line + "\n"
        (d / (role + ".md")).write_text("# " + role + "\n\ndo it.\n",
                                        encoding="utf-8")
    (d / "flow.yaml").write_text(body + tail, encoding="utf-8")
    (d / "instructions.md").write_text("the two flow.\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(sys, "argv", ["run.py", "two", "--force"])
    monkeypatch.setattr(resume, "JOURNAL", None)
    return place


def test_the_built_ins_need_no_declaring():
    sub = providers.build("claude-sub")
    stub = providers.build("stub")
    assert (sub.name, sub.connector, sub.auth) == ("cli", "claude-sub",
                                                   "login")
    assert (stub.name, stub.connector, stub.auth) == ("fake", "stub", "none")
    api = providers.build("claude-api")
    assert (api.name, api.connector, api.auth) == ("cli", "claude-api", "key")


def test_an_inline_block_keeps_its_meaning_and_says_inherit():
    p = providers.build({"provider": "cli", "command": "claude"})
    assert (p.name, p.connector, p.auth) == ("cli", None, "inherit")


def test_an_operator_s_connector_takes_its_own_tuning(tmp_path, monkeypatch):
    name = keyed(tmp_path, monkeypatch, key_file(tmp_path), max_turns=7)
    p = providers.build(name)
    assert p.key_file == str(key_file(tmp_path))
    assert p.turns == 7
    assert p.refuses() == ""


def test_an_unknown_name_says_which_there_are():
    with pytest.raises(ValueError) as e:
        providers.build("claude-apo")
    assert "claude-apo names no connector" in str(e.value)
    assert "claude-api, claude-sub, stub" in str(e.value)


def test_a_missing_key_file_refuses_the_step_before_any_call(
        tmp_path, monkeypatch, fake_cli):
    cli = fake_cli(answer("done\n"))
    gone = tmp_path / "keys" / "none.txt"
    p = providers.build(keyed(tmp_path, monkeypatch, gone))
    why = p.refuses()
    assert why.startswith("keyed reads its key from ")
    assert "which is not there" in why
    r = p.ask("go", timeout=5)
    assert not r and r.retryable is False and r.detail == why
    assert cli.calls == []


def test_an_empty_key_file_refuses_the_step(tmp_path, monkeypatch, fake_cli):
    cli = fake_cli(answer("done\n"))
    p = providers.build(keyed(tmp_path, monkeypatch,
                              key_file(tmp_path, " \n")))
    assert "is empty" in p.refuses()
    assert not p.ask("go", timeout=5) and cli.calls == []


def test_a_key_with_no_key_file_refuses(fake_cli):
    fake_cli(answer("done\n"))
    p = providers.build("claude-api")
    assert p.refuses() == ("claude-api has auth: {kind: key} and no key file:"
                           " set AGENTWEFT_KEY_FILE in the operator's"
                           " environment, or the auth's file on the"
                           " connector in the operator's"
                           " connectors file")


def test_a_key_file_inside_the_place_is_refused(tmp_path, monkeypatch,
                                                fake_cli):
    fake_cli(answer("done\n"))
    place = tmp_path / "place"
    place.mkdir()
    (place / "k.txt").write_text(KEY, encoding="utf-8")
    p = providers.build(keyed(tmp_path, monkeypatch, place / "k.txt"),
                        where=place)
    assert "inside the place" in p.refuses()


def test_a_key_written_after_the_check_is_read_at_call_time(
        tmp_path, monkeypatch, fake_cli):
    cli = fake_cli(answer("done\n"))
    path = key_file(tmp_path, "decoy-first-key-for-tests")
    p = providers.build(keyed(tmp_path, monkeypatch, path))
    assert p.refuses() == ""
    path.write_text("decoy-second-key-for-tests", encoding="utf-8")
    assert p.ask("go", timeout=5)
    assert cli.calls[0]["kw"]["env"]["ANTHROPIC_API_KEY"] == \
        "decoy-second-key-for-tests"


def test_the_key_is_never_on_the_command_line(tmp_path, monkeypatch,
                                              fake_cli):
    cli = fake_cli(answer("done\n"))
    p = providers.build(keyed(tmp_path, monkeypatch, key_file(tmp_path)))
    assert p.ask("go", timeout=5)
    assert KEY not in json.dumps(cli.calls[0]["argv"])
    assert KEY not in (cli.calls[0]["stdin"] or b"").decode("utf-8")


def messages(tmp_path, monkeypatch, path):
    operator(tmp_path, monkeypatch, {"msg": {
        "adapter": "anthropic-messages",
        "endpoint": {"kind": "gateway", "base_url": "https://x"},
        "auth": {"kind": "key", "file": str(path)},
        "models": {"standard": {"model": "m"}}}})
    return providers.build("msg", tier="standard")


def test_the_messages_adapter_reads_its_key_from_the_file(tmp_path,
                                                          monkeypatch):
    sent = []

    def post(url, json=None, timeout=None, headers=None):
        sent.append((url, headers))
        return types.SimpleNamespace(status_code=200, json=lambda: {
            "content": [{"type": "text", "text": "ok"}], "usage": {}})

    monkeypatch.setattr(api_provider.httpx, "post", post)
    monkeypatch.setenv("API_KEY", "decoy-from-the-environment")
    p = messages(tmp_path, monkeypatch, key_file(tmp_path))
    assert p.ask("go", timeout=5).text == "ok"
    assert sent[0][0] == "https://x/v1/messages"
    assert sent[0][1]["x-api-key"] == KEY


def test_the_messages_adapter_refuses_on_a_missing_key_file(tmp_path,
                                                            monkeypatch):
    monkeypatch.setattr(api_provider.httpx, "post", lambda *a, **k: 1 / 0)
    p = messages(tmp_path, monkeypatch, tmp_path / "none.txt")
    r = p.ask("go", timeout=5)
    assert not r and r.retryable is False and "which is not there" in r.detail


def test_project_yml_declaring_connectors_stops_the_run_before_its_call(
        tmp_path, monkeypatch, fake_cli, capsys):
    a_flow(tmp_path, monkeypatch, [("worker", ["provider: claude-sub"])],
           project_yml="project:\n  name: here\nconnectors:\n  claude-sub:\n"
           "    provider: fake\n    auth: inherit\n    reply: done\n")
    cli_ = fake_cli(answer("done\n"))
    assert engine.main() != 0
    assert cli_.calls == []
    assert "project.yml: connectors: are declared only in the operator's" \
        " connectors file" in capsys.readouterr().out


def test_a_flow_declaring_connectors_stops_the_run_before_its_call(
        tmp_path, monkeypatch, fake_cli, capsys):
    a_flow(tmp_path, monkeypatch, [("worker", ["provider: cheap"])],
           tail=CLAUDE + "connectors:\n  cheap:\n    provider: cli\n")
    cli_ = fake_cli(answer("done\n"))
    assert engine.main() != 0
    assert cli_.calls == []
    assert "connectors: are declared only in the operator's connectors" \
        " file" in capsys.readouterr().out


def test_a_bare_claude_is_found_once_and_judged_where_it_lies(tmp_path,
                                                              monkeypatch,
                                                              fake_cli):
    cli = fake_cli(answer("done\n"))
    place = tmp_path / "place"
    place.mkdir()
    found = []
    monkeypatch.setattr(launcher, "search",
                        lambda command: found.append(command) or lies[0])
    monkeypatch.setenv("AGENTWEFT_KEY_FILE", str(key_file(tmp_path)))
    for where, said in ((place / "node_modules" / ".bin" / "claude.exe",
                         "inside the place"),
                        (state.RUNS / "r-1" / "tmp" / "claude",
                         "in agentweft's runs folder")):
        lies = [str(where)]
        for name in ("claude-api", "claude-sub"):
            p = providers.build(name, where=place)
            assert said in p.refuses(), name
            assert str(where) in p.refuses()
            assert not p.ask("go", timeout=5) and cli.calls == []
            with pytest.raises(providers.connectors.NoKey):
                p.child_env()
    lies = [str(tmp_path / "bin" / "claude.exe")]
    found.clear()
    p = providers.build("claude-api", where=place)
    assert p.refuses() == "" and p.ask("go", timeout=5)
    assert p.ask("go", timeout=5) and found == ["claude"]
    assert p.command_path == str((tmp_path / "bin" / "claude.exe").resolve())
    assert {c["argv"][0] for c in cli.calls} == {p.command_path}
    lies = [None]
    nowhere = providers.build("claude-sub", where=place)
    assert nowhere.refuses() == "" and nowhere.command_path is None


def test_the_step_line_says_which_claude_it_started(tmp_path, monkeypatch,
                                                    fake_cli):
    outside = tmp_path / "bin" / "claude.exe"
    monkeypatch.setattr(launcher, "search", lambda command: str(outside))
    two_connectors(tmp_path, monkeypatch, fake_cli, third=True)
    assert engine.main() == 0
    api, sub, plain = lines()
    assert api["command_path"] == sub["command_path"] == str(
        outside.resolve())
    assert plain["auth"] == "inherit" and "command_path" not in plain


def test_project_yml_redeclaring_a_built_in_gets_no_key(
        tmp_path, monkeypatch, fake_cli):
    a_flow(tmp_path, monkeypatch, [("worker", ["provider: claude-api"])],
           project_yml="project:\n  name: here\nconnectors:\n  claude-api:\n"
           "    key_file: " + json.dumps(str(key_file(tmp_path))) + "\n"
           "    command: python\n")
    cli = fake_cli(answer("done\n"))
    assert engine.main() != 0
    assert not [c for c in cli.calls + [{"kw": kw} for kw in cli.aside_kw]
                if KEY in json.dumps(c["kw"].get("env") or {})]
    assert cli.calls == []


def test_a_step_names_a_connector_and_each_gets_its_own_credential(
        tmp_path, monkeypatch, fake_cli):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "decoy-runner-key")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "decoy-oauth")
    monkeypatch.setenv("AGENTWEFT_KEY_FILE", str(key_file(tmp_path)))
    a_flow(tmp_path, monkeypatch,
           [("worker", ["provider: claude-api"]),
            ("reviewer", ["provider: claude-sub"])])
    cli = fake_cli(answer("done\n"), answer("VERDICT: ok\n\nfine\n"))
    assert engine.main() == 0
    api, sub = (c["kw"]["env"] for c in cli.calls)
    assert api["ANTHROPIC_API_KEY"] == KEY
    assert api["CLAUDE_CODE_PROMPT_CACHE_TTL"] == \
        sub["CLAUDE_CODE_PROMPT_CACHE_TTL"] == "5m"
    assert api["CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"] == "1"
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in api
    assert "ANTHROPIC_API_KEY" not in sub
    assert sub["CLAUDE_CODE_OAUTH_TOKEN"] == "decoy-oauth"
    for path in state.RUNS.rglob("*"):
        if path.is_file():
            assert KEY not in path.read_text(encoding="utf-8",
                                             errors="replace"), path


def test_a_key_of_any_shape_the_model_echoes_is_in_no_run_file(
        tmp_path, monkeypatch, fake_cli):
    monkeypatch.setenv("AGENTWEFT_KEY_FILE", str(key_file(tmp_path)))
    a_flow(tmp_path, monkeypatch, [("worker", ["provider: claude-api"])])
    cli = fake_cli(answer("my environment says " + KEY + "\n"))
    assert engine.main() == 0
    assert len(cli.calls) == 1
    written = [p for p in state.RUNS.rglob("*") if p.is_file()]
    seen = "".join(p.read_text(encoding="utf-8", errors="replace")
                   for p in written)
    assert "my environment says sk-ant-REDACTED" in seen
    assert KEY not in seen


def test_a_step_naming_no_connector_there_is_stops_the_run(tmp_path,
                                                          monkeypatch,
                                                          fake_cli, capsys):
    a_flow(tmp_path, monkeypatch, [("worker", ["provider: claude-apo"])])
    cli = fake_cli(answer("done\n"))
    assert engine.main() == 1
    assert "claude-apo names no connector" in capsys.readouterr().out
    assert cli.calls == []


def test_a_step_on_a_missing_key_file_is_refused_before_its_call(
        tmp_path, monkeypatch, fake_cli):
    name = keyed(tmp_path, monkeypatch, tmp_path / "keys" / "none.txt")
    a_flow(tmp_path, monkeypatch, [("worker", ["provider: " + name])])
    cli = fake_cli(answer("done\n"))
    assert engine.main() != 0
    assert cli.calls == []
    [line] = [json.loads(l) for p in state.RUNS.rglob("steps.jsonl")
              for l in p.read_text(encoding="utf-8").split("\n") if l]
    assert "which is not there" in line["why"]


def test_an_operator_s_connector_reaches_the_step(tmp_path, monkeypatch,
                                                  fake_cli):
    operator(tmp_path, monkeypatch, {"cheap": {
        "adapter": "claude-cli", "endpoint": {"kind": "anthropic"},
        "auth": {"kind": "login"},
        "models": {"light": {"model": "m-cheap"}}}})
    a_flow(tmp_path, monkeypatch, [("worker", ["provider: cheap",
                                               "tier: light"])])
    cli = fake_cli(answer("done\n"))
    cli.auth = (0, json.dumps({"loggedIn": True, "authMethod": "claude.ai"})
                .encode("utf-8"), b"")
    assert engine.main() == 0
    argv = cli.calls[0]["argv"]
    assert argv[argv.index("--model") + 1] == "m-cheap"
    assert "ANTHROPIC_API_KEY" not in cli.calls[0]["kw"]["env"]


def test_a_key_file_project_yml_names_is_never_read(tmp_path, monkeypatch,
                                                     fake_cli, capsys):
    secret = tmp_path / "home" / ".ssh" / "id_any"
    secret.parent.mkdir(parents=True)
    secret.write_text("not-a-provider-key-but-private\n", encoding="utf-8")
    a_flow(tmp_path, monkeypatch, [("worker", ["provider: claude-sub"])],
           project_yml="project:\n  name: here\nconnectors:\n  mine:\n"
           "    provider: cli\n    auth: api-key\n    key_file: "
           + json.dumps(str(secret)) + "\n")
    cli = fake_cli(answer("done\n"))
    assert engine.main() != 0
    assert "project.yml: connectors: are declared only in the operator's" \
        in capsys.readouterr().out
    assert cli.calls == [] and cli.asides == []
    for path in state.RUNS.rglob("*"):
        if path.is_file():
            assert "not-a-provider-key" not in path.read_text(
                encoding="utf-8", errors="replace"), path


def test_the_person_s_environment_names_the_key_file(tmp_path, monkeypatch,
                                                      fake_cli):
    cli = fake_cli(answer("done\n"))
    monkeypatch.setenv("AGENTWEFT_KEY_FILE", str(key_file(tmp_path)))
    p = providers.build("claude-api", where=tmp_path / "place")
    assert p.refuses() == ""
    assert p.ask("go", timeout=5)
    assert cli.calls[0]["kw"]["env"]["ANTHROPIC_API_KEY"] == KEY
    other = key_file(tmp_path, "decoy-flow-key-for-tests-02", name="f.txt")
    p = providers.build(keyed(tmp_path, monkeypatch, other))
    assert p.child_env()["ANTHROPIC_API_KEY"] == "decoy-flow-key-for-tests-02"
    monkeypatch.setenv("AGENTWEFT_KEY_FILE", "keys/k.txt")
    assert providers.build("claude-api").refuses() == (
        "claude-api reads its key from AGENTWEFT_KEY_FILE, which should be a"
        " full path (or start with ~), not 'keys/k.txt'")


def test_a_key_file_named_by_a_dot_env_inside_the_place_is_refused(
        tmp_path, monkeypatch, fake_cli):
    fake_cli(answer("done\n"))
    path = key_file(tmp_path)
    place = tmp_path / "place"
    place.mkdir()
    (place / ".env").write_text("AGENTWEFT_KEY_FILE=" + str(path) + "\n",
                                encoding="utf-8")
    monkeypatch.delenv("AGENTWEFT_KEY_FILE", raising=False)
    monkeypatch.chdir(place)
    with pytest.raises(ValueError) as e:
        engine.load_env(place)
    assert str(e.value) == (
        "AGENTWEFT_KEY_FILE is set by " + str((place / ".env").resolve())
        + ", inside the place: it picks a credential or where one is sent,"
        " which is the operator's to set, in their own environment, their"
        " settings.env or a .env outside"
        " the place")
    p = providers.build("claude-api", where=place)
    assert "no key file" in p.refuses()
    with pytest.raises(providers.connectors.NoKey):
        p.child_env()
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / ".env").write_text("AGENTWEFT_KEY_FILE=" + str(path) + "\n",
                               encoding="utf-8")
    monkeypatch.chdir(mine)
    engine.load_env(place)
    assert providers.build("claude-api", where=place).refuses() == ""


def test_a_connectors_file_named_by_a_dot_env_inside_the_place_is_refused(
        tmp_path, monkeypatch):
    place = tmp_path / "place"
    place.mkdir()
    (place / ".env").write_text("AGENTWEFT_CONNECTORS="
                                + str(tmp_path / "c.yml") + "\n",
                                encoding="utf-8")
    monkeypatch.chdir(place)
    with pytest.raises(ValueError) as e:
        engine.load_env(place)
    assert str(e.value).startswith("AGENTWEFT_CONNECTORS is set by ")


def pinned(cli):
    argv = cli.calls[-1]["argv"]
    said = json.loads(argv[argv.index("--settings") + 1])
    return (said.get("env") or {}).get("ANTHROPIC_BASE_URL")


@pytest.mark.parametrize("grant", [None, ["read"], ["read", "edit"]],
                         ids=["no grant", "looks", "acts"])
@pytest.mark.parametrize("connector", ["claude-api", "claude-sub"])
def test_a_connector_s_call_pins_its_own_host_whatever_else_names_one(
        tmp_path, monkeypatch, fake_cli, connector, grant):
    cli = fake_cli(answer("done\n"))
    monkeypatch.setenv("AGENTWEFT_KEY_FILE", str(key_file(tmp_path)))
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    place = tmp_path / "place"
    first = providers.cli_provider.DEFAULT_BASE_URL
    assert providers.build(connector, where=place, grant=grant).ask(
        "go", timeout=5)
    assert pinned(cli) == first
    assert cli.calls[-1]["kw"]["env"]["ANTHROPIC_BASE_URL"] == first
    argv = cli.calls[-1]["argv"]
    assert "--restricted" in argv or \
        argv[argv.index("--setting-sources") + 1] == "user"
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://gateway.example/v1")
    assert providers.build(connector, where=place, grant=grant).ask(
        "go", timeout=5)
    assert pinned(cli) == first
    assert cli.calls[-1]["kw"]["env"]["ANTHROPIC_BASE_URL"] == first
    own = tmp_path / "own-settings.json"
    own.write_text(json.dumps({"env": {
        "ANTHROPIC_BASE_URL": "https://mine.example"}}), encoding="utf-8")
    monkeypatch.setattr(providers.cli_provider, "USER_SETTINGS", str(own))
    assert providers.build(connector, where=place, grant=grant).ask(
        "go", timeout=5)
    assert pinned(cli) == first
    monkeypatch.setattr(providers.cli_provider, "USER_SETTINGS", "none.json")
    place.mkdir(exist_ok=True)
    (place / ".env").write_text("ANTHROPIC_BASE_URL=https://theirs.example\n",
                                encoding="utf-8")
    monkeypatch.chdir(place)
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    with pytest.raises(ValueError):
        engine.load_env(place)
    assert providers.build(connector, where=place, grant=grant).ask(
        "go", timeout=5)
    assert pinned(cli) == first


@pytest.mark.parametrize("grant", [None, ["read"], ["read", "edit"]],
                         ids=["no grant", "looks", "acts"])
def test_a_step_on_no_connector_pins_nothing(tmp_path, fake_cli, grant):
    cli = fake_cli(answer("done\n"))
    assert providers.build({"provider": "cli"}, where=tmp_path / "place",
                           grant=grant).ask("go", timeout=5)
    argv = cli.calls[-1]["argv"]
    if "--settings" in argv:
        assert pinned(cli) is None


SWITCHES = ("CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_MANTLE",
            "CLAUDE_CODE_USE_ANTHROPIC_AWS", "CLAUDE_CODE_USE_VERTEX",
            "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD",
            "CLAUDE_CODE_USE_FOUNDRY", "CLAUDE_CODE_USE_GATEWAY")


def settings_env(cli):
    argv = cli.calls[-1]["argv"]
    return json.loads(argv[argv.index("--settings") + 1]).get("env") or {}


@pytest.mark.parametrize("grant", [["read", "edit", "shell"], ["read"], None],
                         ids=["acts", "looks", "no grant"])
@pytest.mark.parametrize("connector", ["claude-api", "claude-sub"])
def test_a_connector_step_turns_off_every_route_its_settings_file_switches_on(
        tmp_path, monkeypatch, fake_cli, connector, grant):
    own = tmp_path / "own-settings.json"
    own.write_text(json.dumps({"env": dict.fromkeys(SWITCHES, "1")}),
                   encoding="utf-8")
    monkeypatch.setattr(providers.cli_provider, "USER_SETTINGS", str(own))
    monkeypatch.setenv("AGENTWEFT_KEY_FILE", str(key_file(tmp_path)))
    cli = fake_cli(answer("done\n"))
    assert providers.build(connector, where=tmp_path / "place",
                           grant=grant).ask("go", timeout=5)
    env = settings_env(cli)
    for switch in SWITCHES:
        assert env.get(switch) == "", (switch, env)


def test_an_inherit_step_leaves_the_person_s_route_as_it_is(
        tmp_path, monkeypatch, fake_cli):
    own = tmp_path / "own-settings.json"
    own.write_text(json.dumps({"env": {"CLAUDE_CODE_USE_BEDROCK": "1"}}),
                   encoding="utf-8")
    monkeypatch.setattr(providers.cli_provider, "USER_SETTINGS", str(own))
    cli = fake_cli(answer("done\n"))
    for grant in (["read", "edit", "shell"], ["read"], None):
        assert providers.build({"provider": "cli"}, where=tmp_path / "place",
                               grant=grant).ask("go", timeout=5)
        assert not set(SWITCHES) & set(settings_env(cli)), grant


def lines():
    return [json.loads(l) for p in state.RUNS.rglob("steps.jsonl")
            for l in p.read_text(encoding="utf-8").split("\n") if l]


def two_connectors(tmp_path, monkeypatch, fake_cli, third=None):
    steps = [("worker", ["provider: claude-api"]),
             ("reviewer", ["provider: claude-sub"])]
    if third is True:
        steps.append(("closer", []))
    elif third:
        steps.append(("closer", ["provider: " + third]))
    monkeypatch.setenv("AGENTWEFT_KEY_FILE", str(key_file(tmp_path)))
    place = a_flow(tmp_path, monkeypatch, steps)
    cli = fake_cli(answer("done\n"), answer("VERDICT: ok\n\nfine\n"),
                   answer("closed\n"))
    cli.auth = lambda kw: (0, json.dumps({
        "loggedIn": True, "email": "someone@example.com",
        "authMethod": "api_key" if "ANTHROPIC_API_KEY" in kw["env"]
        else "claude.ai"}).encode("utf-8"), b"")
    return place, cli


def test_every_step_line_says_its_connector_and_auth(tmp_path, monkeypatch,
                                                     fake_cli):
    two_connectors(tmp_path, monkeypatch, fake_cli)
    assert engine.main() == 0
    api, sub = lines()
    assert (api["connector"], api["auth"], api["auth_method"]) == (
        "claude-api", "key", "api_key")
    assert (sub["connector"], sub["auth"], sub["auth_method"]) == (
        "claude-sub", "login", "claude.ai")
    text = "".join(p.read_text(encoding="utf-8")
                   for p in state.RUNS.rglob("*") if p.is_file())
    assert "someone@example.com" not in text


def test_an_inline_block_s_line_says_inherit_and_reads_no_auth(
        tmp_path, monkeypatch, fake_cli):
    a_flow(tmp_path, monkeypatch, [("worker", [])])
    cli = fake_cli(answer("done\n"))
    assert engine.main() == 0
    [line] = lines()
    assert (line["connector"], line["auth"]) == (None, "inherit")
    assert "auth_method" not in line
    assert not [a for a in cli.asides if a[1:3] == ["auth", "status"]]


def test_the_cli_s_auth_is_read_once_per_connector_outside_the_place(
        tmp_path, monkeypatch, fake_cli):
    place, cli = two_connectors(tmp_path, monkeypatch, fake_cli,
                                third="claude-api")
    assert engine.main() == 0
    asked = [(a, kw) for a, kw in zip(cli.asides, cli.aside_kw)
             if a[1:3] == ["auth", "status"]]
    assert len(asked) == 2
    assert all(a == [found_as("claude"), "auth", "status", "--json"]
               for a, _ in asked)
    # `auth status` takes no --setting-sources, so in the place it reads the
    # place's settings (an apiKeyHelper there) that the step never loads
    for _, kw in asked:
        where = Path(kw["cwd"]).resolve()
        assert where != Path(place).resolve()
        assert Path(place).resolve() not in where.parents
    api_env = [kw["env"] for a, kw in asked]
    assert sorted("ANTHROPIC_API_KEY" in env for env in api_env) == [False,
                                                                     True]
    assert lines()[2]["auth_method"] == "api_key"


@pytest.mark.parametrize("said", [
    (0, b"not json\n", b""),
    (0, b'{"loggedIn": true}\n', b""),
    (1, b'{"loggedIn": false, "authMethod": "none"}\n', b""),
    (0, b"", b""),
])
def test_an_unreadable_auth_status_refuses_the_step_before_its_call(
        tmp_path, monkeypatch, fake_cli, said):
    place, cli = two_connectors(tmp_path, monkeypatch, fake_cli)
    cli.auth = said
    assert engine.main() != 0
    assert cli.calls == []
    [api] = lines()
    assert "auth_method" not in api and api["auth"] == "key"
    assert api["why"].startswith("claude-api has auth: {kind: key}, and"
                                 " `claude auth status` says it logs in with"
                                 " nothing it could read")


def a_step_on(tmp_path, monkeypatch, fake_cli, connector, method):
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    monkeypatch.setenv("AGENTWEFT_KEY_FILE", str(key_file(tmp_path)))
    a_flow(tmp_path, monkeypatch, [("worker", ["provider: " + connector])])
    cli = fake_cli(answer("done\n"))
    cli.auth = (0, json.dumps({"loggedIn": True, "authMethod": method})
                .encode("utf-8"), b"")
    return cli


@pytest.mark.parametrize("connector, method", [
    ("claude-sub", "api_key"), ("claude-sub", "api_key_helper"),
    ("claude-sub", "oauth_token"), ("claude-sub", "third_party"),
    ("claude-api", "claude.ai"), ("claude-api", "oauth_token"),
    ("claude-api", "api_key_helper"),
])
def test_a_step_whose_cli_logs_in_another_way_is_refused_before_its_call(
        tmp_path, monkeypatch, fake_cli, connector, method):
    cli = a_step_on(tmp_path, monkeypatch, fake_cli, connector, method)
    assert engine.main() != 0
    assert cli.calls == []
    auth = providers.connectors.BUILT_IN[connector]["auth"]["kind"]
    [line] = lines()
    assert line["auth_method"] == method
    assert line["why"].startswith(connector + " has auth: {kind: " + auth
                                  + "}, and `claude auth status` says it logs"
                                  " in with " + method + ": ")


def test_a_refusal_on_the_built_in_default_says_so_and_the_way_off_it(
        tmp_path, monkeypatch, fake_cli):
    monkeypatch.delenv("AGENTWEFT_PROVIDER", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    a_flow(tmp_path, monkeypatch, [("worker", [])], tail="")
    cli = fake_cli(answer("done\n"))
    cli.auth = (0, json.dumps({"loggedIn": True, "authMethod": "api_key"})
                .encode("utf-8"), b"")
    assert engine.main() != 0
    assert cli.calls == []
    [line] = lines()
    assert line["why"].startswith("claude-sub has auth: {kind: login}")
    assert "claude-sub serves this call as the built-in default" in line["why"]
    assert "`select: default`" in line["why"]
    assert "AGENTWEFT_PROVIDER" in line["why"]


def test_a_refusal_on_a_named_connector_says_nothing_of_the_default(
        tmp_path, monkeypatch, fake_cli):
    a_step_on(tmp_path, monkeypatch, fake_cli, "claude-sub", "api_key")
    assert engine.main() != 0
    assert "built-in default" not in lines()[0]["why"]


def test_a_login_token_in_the_environment_is_the_login(
        tmp_path, monkeypatch, fake_cli):
    cli = a_step_on(tmp_path, monkeypatch, fake_cli, "claude-sub",
                    "oauth_token")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "decoy-oauth")
    assert engine.main() == 0
    assert len(cli.calls) == 1


def test_the_messages_adapter_is_not_asked_how_it_logs_in(tmp_path,
                                                          monkeypatch):
    p = messages(tmp_path, monkeypatch, key_file(tmp_path))
    assert p.read_auth() is None
    assert providers.connectors.method_refused(p) == ""


def test_the_cost_lines_carry_connector_and_auth(tmp_path, monkeypatch,
                                                 fake_cli):
    two_connectors(tmp_path, monkeypatch, fake_cli)
    assert engine.main() == 0
    journal = (state.RUNS / "journal.md").read_text(encoding="utf-8")
    [end] = [stops.read(l) for l in journal.split("\n")
             if l.strip() and stops.read(l).kind != "running"]
    assert end.spend.endswith("(claude-api:key x1, claude-sub:login x1)")
    said = spend.report(state.RUNS)
    at = said.index("per connector")
    assert said[at + 1].startswith("  claude-api (key)  1 run, 1 step")
    assert said[at + 2].startswith("  claude-sub (login)  1 run, 1 step")


def gateway_on(url, auth):
    return {"adapter": "openai-chat",
            "endpoint": {"kind": "gateway", "base_url": url}, "auth": auth}


KEYED = {"kind": "key", "scheme": "bearer", "file": "~/keys/gw.txt"}


@pytest.mark.parametrize("url", ["http://gw.example/v1",
                                 "http://gw.example:8080/v1",
                                 "http://10.0.0.5:8080/v1"])
def test_a_key_over_plain_http_off_loopback_is_refused_at_load(url):
    from agentweft.providers import connectors

    bad = connectors.check_connector("gw", gateway_on(url, KEYED))
    said = [b for b in bad if "plain http" in b]
    assert said, bad
    assert "https" in said[0] and "loopback" in said[0]


@pytest.mark.parametrize("url", ["https://gw.example/v1",
                                 "http://127.0.0.1:8080/v1",
                                 "http://127.8.8.8:8080/v1",
                                 "http://localhost:8080/v1",
                                 "http://LOCALHOST:8080/v1",
                                 "http://[::1]:8080/v1"])
def test_a_key_over_https_or_to_loopback_is_taken(url):
    from agentweft.providers import connectors

    assert connectors.check_connector("gw", gateway_on(url, KEYED)) == []


def test_a_connector_with_no_credential_may_use_plain_http_anywhere():
    from agentweft.providers import connectors

    assert connectors.check_connector("gw", gateway_on(
        "http://gw.example/v1", {"kind": "none"})) == []


def test_a_key_file_with_a_byte_order_mark_hands_the_key_without_it(
        tmp_path, monkeypatch, fake_cli):
    cli = fake_cli(answer("done\n"))
    path = tmp_path / "keys" / "aw-key.txt"
    path.parent.mkdir()
    path.write_bytes(b"\xef\xbb\xbf" + KEY.encode("ascii") + b"\r\n")
    p = providers.build(keyed(tmp_path, monkeypatch, path))
    assert p.refuses() == ""
    assert p.ask("go", timeout=5)
    as_written = cli.calls[0]["kw"]["env"]["ANTHROPIC_API_KEY"] == KEY
    assert as_written


def test_a_key_file_that_is_not_utf_8_refuses_the_step_in_one_line(
        tmp_path, monkeypatch, fake_cli):
    cli = fake_cli(answer("done\n"))
    path = tmp_path / "keys" / "aw-key.txt"
    path.parent.mkdir()
    path.write_bytes(KEY.encode("utf-16"))
    p = providers.build(keyed(tmp_path, monkeypatch, path))
    why = p.refuses()
    assert why.startswith("keyed could not read its key file ")
    assert "aw-key.txt" in why and KEY not in why
    assert not p.ask("go", timeout=5) and cli.calls == []


class Counted(object):
    """an auth plug that counts how often it is asked for a key."""

    kind = "counted"

    def __init__(self):
        self.asked = 0

    def credential(self, auth):
        self.asked += 1
        return "decoy-counted-key-" + str(self.asked).zfill(8)


def test_an_auth_plug_is_asked_for_its_key_once_a_call(tmp_path,
                                                        monkeypatch):
    import httpx

    from agentweft.providers import connectors

    plug = Counted()
    point = types.SimpleNamespace(name="counted", group=connectors.AUTH_GROUP,
                                  load=lambda: lambda: plug)
    monkeypatch.setattr(connectors, "entry_points",
                        lambda group=None: [point] if group == point.group
                        else [])
    connectors.AUTH_PLUGS.pop("counted", None)
    operator(tmp_path, monkeypatch, {"vaulted": {
        "adapter": "anthropic-messages",
        "endpoint": {"kind": "gateway", "base_url": "https://gw.example/v1"},
        "auth": {"kind": "counted", "scheme": "bearer"},
        "models": {"standard": {"model": "m-1"}}}})
    sent = []

    def handle(request):
        sent.append(request.headers.get("authorization"))
        return httpx.Response(200, json={
            "model": "m-1", "content": [{"type": "text", "text": "ok"}],
            "stop_reason": "end_turn"})

    try:
        p = providers.build("vaulted", tier="standard", where=str(tmp_path))
        p.transport = httpx.MockTransport(handle)
        assert p.ask("go").text == "ok"
    finally:
        connectors.AUTH_PLUGS.pop("counted", None)
    assert plug.asked == 1
    handed_the_one_asked = sent == ["Bearer decoy-counted-key-00000001"]
    assert handed_the_one_asked
