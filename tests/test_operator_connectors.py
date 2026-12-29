"""connectors are declared once, in the operator's own connectors file, under a
schema; a flow or project.yml only names one, and an old spelling is refused
with the new one named."""
import json
import subprocess
import sys
import types
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft import providers
from agentweft.flow import spec
from agentweft.orchestrate import project
from agentweft.providers import api_provider, connectors
from agentweft.runner import settings

KEY = "decoy-key-for-tests-0002-abcdef"


def operator_file(tmp_path, monkeypatch, body, version=1):
    path = tmp_path / "operator" / "connectors.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = dict(body)
    if version is not None:
        data = dict({"version": version}, **data)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))
    return path


def key_file(tmp_path, text=KEY):
    path = tmp_path / "keys" / "k.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


MINE = {"adapter": "claude-cli", "endpoint": {"kind": "anthropic"},
        "auth": {"kind": "login"},
        "models": {"strong": {"model": "m-strong", "effort": "high"},
                   "standard": {"model": "m-standard"}}}


def test_a_connector_in_the_operator_s_file_reaches_a_step(tmp_path,
                                                           monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"mine": MINE}})
    p = providers.build("mine", tier="strong", where=tmp_path)
    argv, _ = p.argv("go")
    assert argv[argv.index("--model") + 1] == "m-strong"
    assert argv[argv.index("--effort") + 1] == "high"
    assert (p.adapter, p.connector, p.auth) == ("claude-cli", "mine", "login")
    mid = providers.build("mine", tier="standard", where=tmp_path)
    argv, _ = mid.argv("go")
    assert argv[argv.index("--model") + 1] == "m-standard"
    assert "--effort" not in argv


def test_a_named_model_wins_over_the_connector_s_map(tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"mine": MINE}})
    conf = providers.connectors.resolve(
        "mine", providers.connectors.merged(
            providers.connectors.declared())["mine"])
    conf["model"] = "m-asked"
    argv, _ = providers.build(conf, where=tmp_path).argv("go")
    assert argv[argv.index("--model") + 1] == "m-asked"


def test_a_tier_the_connector_does_not_map_is_refused(tmp_path, monkeypatch):
    path = operator_file(tmp_path, monkeypatch, {"connectors": {"mine": MINE}})
    with pytest.raises(ValueError) as e:
        providers.build("mine", tier="light")
    assert str(e.value) == ("mine maps no light model: map it under models:"
                            " in the operator's connectors file ("
                            + str(path) + "), or"
                            " name another connector")


def test_the_runner_s_three_old_tier_words_are_gone_from_connectors():
    assert not hasattr(connectors, "tier_word")
    assert not hasattr(connectors, "OLD_TIERS")


def test_select_default_names_the_connector_a_flow_that_names_none_runs_on(
        tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {
        "connectors": {"mine": MINE},
        "select": {"default": ["mine", "claude-api"]}})
    p = providers.build({}, where=tmp_path)
    assert (p.connector, p.auth) == ("mine", "login")


def test_with_no_operator_file_a_flow_that_names_none_is_the_built_in(
        tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", "")
    p = providers.build({}, where=tmp_path)
    assert (p.name, p.connector, p.auth) == ("cli", "claude-sub", "login")


def test_the_built_ins_say_their_new_auth():
    sub, api, stub = (providers.build(n)
                      for n in ("claude-sub", "claude-api", "stub"))
    assert (sub.adapter, sub.auth) == ("claude-cli", "login")
    assert (api.adapter, api.auth) == ("claude-cli", "key")
    assert (stub.adapter, stub.auth) == ("stub", "none")


def test_a_flow_that_declares_connectors_is_refused_with_where_they_go():
    raw = {"name": "x", "steps": [{"role": "worker", "prompt": "w.md"}],
           "connectors": {"cheap": {"provider": "cli"}}}
    said = [b for b in spec.check(raw) if b.startswith("connectors:")]
    assert said == ["connectors: are declared only in the operator's"
                    " connectors file (AGENTWEFT_CONNECTORS, else"
                    " connectors.yml in the operator's folder: AGENTWEFT_HOME,"
                    " else the user config folder); a"
                    " flow names one by `provider: <name>`"]


def test_project_yml_that_declares_connectors_is_refused():
    raw = {"project": {"name": "here"},
           "connectors": {"cheap": {"provider": "cli"}}}
    assert project.check(raw) == [
        "connectors: are declared only in the operator's connectors file"
        " (AGENTWEFT_CONNECTORS, else connectors.yml in the operator's folder:"
        " AGENTWEFT_HOME, else the user config folder); project.yml names one"
        " by `provider: <name>` on a step"]


OLD = [
    ({"provider": "cli"}, "provider: is not a connector key; name the"
     " adapter: `adapter: claude-cli`"),
    ({"provider": "api"}, "provider: is not a connector key; name the"
     " adapter: `adapter: anthropic-messages`"),
    ({"provider": "fake"}, "provider: is not a connector key; name the"
     " adapter: `adapter: stub`"),
    ({"adapter": "claude-cli", "endpoint": {"kind": "anthropic"},
      "auth": "subscription"},
     "auth: subscription is an old spelling; write `auth: {kind: login}`"),
    ({"adapter": "claude-cli", "endpoint": {"kind": "anthropic"},
      "auth": "api-key"},
     "auth: api-key is an old spelling; write `auth: {kind: key, file:"
     " <full path>}`"),
    ({"adapter": "claude-cli", "endpoint": {"kind": "anthropic"},
      "auth": "inherit"},
     "auth: inherit is removed: every connector declares its credential,"
     " `auth: {kind: login}`, `{kind: key, file: <full path>}` or"
     " `{kind: none}`"),
    ({"adapter": "claude-cli", "endpoint": {"kind": "anthropic"},
      "auth": {"kind": "key"}, "key_file": "/k"},
     "key_file: is an old spelling; write `auth: {kind: key, file: <full"
     " path>}`"),
    ({"adapter": "claude-cli", "endpoint": {"kind": "anthropic"},
      "auth": {"kind": "login"}, "command": "claude"},
     "command: is not a connector key"),
]


@pytest.mark.parametrize("block, said", OLD)
def test_an_old_spelling_in_the_operator_s_file_names_the_new_one(
        tmp_path, monkeypatch, block, said):
    path = operator_file(tmp_path, monkeypatch, {"connectors": {"m": block}})
    with pytest.raises(ValueError) as e:
        providers.build("m")
    assert str(e.value).startswith(str(path) + ": connectors: m: ")
    assert said in str(e.value)


@pytest.mark.parametrize("was", [["cli"], {"kind": "cli"}])
def test_an_old_provider_key_of_any_shape_names_the_file(tmp_path,
                                                         monkeypatch, was):
    path = operator_file(tmp_path, monkeypatch, {"connectors": {"gw": {
        "adapter": "claude-cli", "auth": {"kind": "login"},
        "provider": was}}})
    with pytest.raises(ValueError) as e:
        providers.build("gw")
    assert str(e.value).startswith(str(path) + ": connectors: gw: ")
    assert "provider: is not a connector key" in str(e.value)


@pytest.mark.parametrize("block, said", [
    ({"provider": "cli", "auth": "subscription"}, "auth"),
    ({"provider": "cli", "key_file": "/k"}, "key_file"),
])
def test_a_credential_in_an_inline_block_is_refused(block, said):
    with pytest.raises(ValueError) as e:
        providers.build(block)
    assert str(e.value) == (
        said + ": a credential is declared only on a connector in the"
        " operator's connectors file; name the connector with"
        " `provider: <name>`")


@pytest.mark.parametrize("body, said", [
    ({}, "version: is required"),
    ({"version": 2, "connectors": {}}, "version: should be 1"),
    ({"version": 1, "connectors": {}, "routes": {}},
     "routes: is not a key of the connectors file"),
    ({"version": 1, "connectors": []}, "connectors: should be a mapping"),
    ({"version": 1, "connectors": {"m": dict(MINE, adapter="nope")}},
     "connectors: m: adapter: should be one of anthropic-messages,"
     " claude-cli, codex-cli, openai-chat, stub"),
    ({"version": 1, "connectors": {"m": dict(MINE, models={"high": {
        "model": "x"}})}},
     "connectors: m: models: high: is not a tier; the tiers are light,"
     " standard, strong, frontier"),
    ({"version": 1, "connectors": {"m": dict(MINE, models={"strong": {
        "model": "x", "effort": "huge"}})}},
     "connectors: m: models: strong: effort: should be one of"),
    ({"version": 1, "connectors": {"m": dict(MINE, auth={
        "kind": "key", "file": "keys/k.txt"})}},
     "connectors: m: auth: file: should be a full path"),
    ({"version": 1, "connectors": {"stub": {"adapter": "claude-cli"}}},
     "connectors: stub: is a built-in connector; the operator's file may set"
     " only"
     " models, binary, takeover, cache on it"),
    ({"version": 1, "connectors": {"m": MINE}, "select": {"default": "zz"}},
     "select: default: zz names no connector"),
])
def test_a_wrong_operator_file_is_refused_with_its_reason(tmp_path,
                                                          monkeypatch, body,
                                                          said):
    path = operator_file(tmp_path, monkeypatch, body, version=None)
    with pytest.raises(ValueError) as e:
        connectors.declared()
    assert str(e.value).startswith(str(path) + ": ")
    assert said in str(e.value)


@pytest.mark.parametrize("text", ["", "connectors: [\n", "- a list\n"])
def test_an_empty_or_unparseable_operator_file_is_refused(tmp_path,
                                                          monkeypatch, text):
    path = tmp_path / "connectors.yml"
    path.write_text(text, encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))
    with pytest.raises(ValueError) as e:
        connectors.declared()
    assert str(e.value).startswith(str(path) + ": ")


STUB = "\n    adapter: stub\n    auth: {kind: none}\n"


@pytest.mark.parametrize("text, said", [
    ("version: 1\nconnectors:\n  1:" + STUB,
     "connectors: 1: a connector's name should be text"),
    ("version: 1\nconnectors:\n  yes:" + STUB,
     "connectors: True: a connector's name should be text"),
    ("version: 1\nconnectors:\n  2026-01-01:" + STUB,
     "connectors: 2026-01-01: a connector's name should be text"),
    ("version: 1\nselect:\n  roles:\n    1: stub\n",
     "select: roles: 1: a role's name should be text"),
    ("version: 1\nselect:\n  flows:\n    ~: {default: stub}\n",
     "select: flows: None: a flow's name should be text"),
], ids=["number", "yes", "date", "role", "flow"])
def test_a_name_yaml_reads_as_no_text_is_refused_naming_it(tmp_path,
                                                           monkeypatch, text,
                                                           said):
    path = tmp_path / "connectors.yml"
    path.write_text(text, encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))
    with pytest.raises(ValueError) as e:
        connectors.declared()
    assert str(e.value).startswith(str(path) + ": ")
    assert said in str(e.value)


def test_a_named_operator_file_that_is_not_there_is_refused(tmp_path,
                                                            monkeypatch):
    gone = tmp_path / "nowhere" / "connectors.yml"
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(gone))
    with pytest.raises(ValueError) as e:
        connectors.declared()
    assert str(e.value) == ("AGENTWEFT_CONNECTORS names " + str(gone)
                            + ", which is not there")


def test_a_named_operator_file_that_is_a_folder_is_said_to_be_one(
        tmp_path, monkeypatch):
    folder = tmp_path / "connectors.yml"
    folder.mkdir()
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(folder))
    with pytest.raises(ValueError) as e:
        connectors.declared()
    assert str(folder) in str(e.value)
    assert "folder" in str(e.value) and "not there" not in str(e.value)


def test_a_connectors_file_and_key_file_in_a_non_ascii_folder_with_a_space(
        tmp_path, monkeypatch):
    folder = tmp_path / ("caf" + chr(0xE9) + " files")
    folder.mkdir()
    key = folder / "k.txt"
    key.write_text(KEY, encoding="utf-8")
    path = folder / "connectors.yml"
    path.write_text(yaml.safe_dump({"version": 1, "connectors": {"k": {
        "adapter": "claude-cli", "endpoint": {"kind": "anthropic"},
        "auth": {"kind": "key", "file": str(key)}}}},
        allow_unicode=True), encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))
    p = providers.build("k")
    assert p.key_file == str(key)
    assert providers.connectors.key_of(p) == KEY


def test_the_operator_s_folder_is_read_when_no_file_is_named(tmp_path,
                                                             monkeypatch):
    monkeypatch.delenv("AGENTWEFT_CONNECTORS", raising=False)
    home = tmp_path / "home"
    monkeypatch.setattr(settings, "OPERATOR_HOME", [home])
    assert connectors.declared() == {}
    home.mkdir()
    (home / "connectors.yml").write_text(yaml.safe_dump(
        {"version": 1, "connectors": {"mine": MINE}}), encoding="utf-8")
    assert "mine" in connectors.declared()


def test_a_built_in_takes_the_operator_s_model_map(tmp_path, monkeypatch):
    operator_file(tmp_path, monkeypatch, {"connectors": {"claude-sub": {
        "models": {"strong": {"model": "m-own"}}}}})
    p = providers.build("claude-sub", tier="strong", where=tmp_path)
    argv, _ = p.argv("go")
    assert argv[argv.index("--model") + 1] == "m-own"
    assert p.auth == "login"


def test_the_messages_adapter_posts_to_its_declared_endpoint(tmp_path,
                                                             monkeypatch):
    sent = []

    def post(url, json=None, timeout=None, headers=None):
        sent.append((url, json["model"], sorted(headers)))
        return types.SimpleNamespace(status_code=200, json=lambda: {
            "content": [{"type": "text", "text": "ok"}], "usage": {}})

    monkeypatch.setattr(api_provider.httpx, "post", post)
    monkeypatch.setenv("API_KEY", "decoy-from-the-environment-000")
    monkeypatch.setenv("API_URL", "http://elsewhere.invalid/")
    operator_file(tmp_path, monkeypatch, {"connectors": {"msg": {
        "adapter": "anthropic-messages", "endpoint": {"kind": "anthropic"},
        "auth": {"kind": "key", "file": str(key_file(tmp_path))},
        "models": {"standard": {"model": "m-msg"}}}}})
    p = providers.build("msg", tier="standard")
    assert p.ask("go", timeout=5).text == "ok"
    assert sent == [("https://api.anthropic.com/v1/messages", "m-msg",
                     ["anthropic-version", "content-type", "x-api-key"])]


def test_every_adapter_declares_its_capabilities():
    for name, cls in connectors.ADAPTERS.items():
        caps = cls.capabilities()
        assert cls.adapter == name
        assert set(caps) == set(connectors.CAPABILITIES), name
    assert connectors.ADAPTERS["claude-cli"].capabilities()["grants"] == \
        "enforced"
    assert connectors.ADAPTERS["anthropic-messages"].capabilities()[
        "edits_files"] is False


def test_the_schema_is_a_json_schema_document():
    from agentweft.providers import schema

    doc = json.loads(schema.text())
    assert doc["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert doc["properties"]["version"] == {"const": 1}
    assert set(doc["$defs"]["connector"]["properties"]["models"][
        "propertyNames"]["enum"]) == {"light", "standard", "strong",
                                      "frontier"}


def test_the_schema_prints_with_no_warning():
    from agentweft.providers import schema

    repo = Path(__file__).resolve().parent.parent
    run = subprocess.run([sys.executable, "-W", "default", "-m",
                          "agentweft.providers.schema"],
                         capture_output=True, text=True, cwd=str(repo),
                         timeout=60)
    assert (run.returncode, run.stderr) == (0, "")
    assert json.loads(run.stdout) == json.loads(schema.text())


def test_the_check_reads_every_keyword_the_schema_uses():
    from agentweft.providers import schema

    seen = set()

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                seen.add(key)
                if key in ("properties", "$defs"):
                    for sub in value.values():
                        walk(sub)
                elif isinstance(value, dict):
                    walk(value)

    walk(schema.SCHEMA)
    assert seen - {"default", "connectors", "select", "version"} <= \
        schema.KNOWN


VENDOR = ("is_claude(", "ANTHROPIC_", "CLAUDE_", "sk-ant-", "PreToolUse")
ADAPTER_HOME = "agentweft/providers/cli_provider.py"
# the client adapter for Claude Code speaks its client's own hook events and
# settings (PreToolUse, CLAUDE_CODE_*), which is what a client adapter is for
CLIENT_HOME = "agentweft/clients/claude_code/"
# the modules outside the claude adapter that still name the vendor. a line
# goes when its module stops; the list never grows
FIT_ALLOWED = {"agentweft/guardrails/owngit.py",
               "agentweft/guardrails/redact.py",
               "agentweft/guardrails/shellwrite.py",
               "agentweft/runner/handoff.py",
               "agentweft/runner/settings.py"}


def offenders():
    out = set()
    for path in sorted(Path("agentweft").rglob("*.py")):
        name = path.as_posix()
        if name == ADAPTER_HOME or name.startswith(CLIENT_HOME):
            continue
        text = path.read_text(encoding="utf-8")
        if any(word in text for word in VENDOR):
            out.add(name)
    return out


def test_no_vendor_name_spreads_past_the_modules_that_hold_one_today():
    found = offenders()
    assert not found - FIT_ALLOWED, (
        "outside the claude adapter, these name the vendor: "
        + ", ".join(sorted(found - FIT_ALLOWED)))
    assert not FIT_ALLOWED - found, (
        "these no longer name the vendor; take them off FIT_ALLOWED: "
        + ", ".join(sorted(FIT_ALLOWED - found)))
