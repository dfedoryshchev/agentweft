"""the route preflight: per connector a run uses, the launcher and every
argument each step will carry through it, the version floor, one route for
both step kinds and the login method inside it, a lapsed cloud sign-on, the
tier ids against the price table, and the settings file's route names said
as overruled or not; all before any call."""
import hashlib
import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone

import pytest
import yaml

sys.path.insert(0, "tests")
from conftest import FakeCli

from agentweft import providers
from agentweft.providers import cli_provider, launcher, preflight

KEY = "decoy-gateway-bearer-0003-abcdef"
TOKEN_SAID = (0, b'{"loggedIn": true, "authMethod": "oauth_token"}\n', b"")
LOGIN_SAID = FakeCli.LOGGED_IN


def operator(tmp_path, monkeypatch, declared):
    path = tmp_path / "operator" / "connectors.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"version": 1, "connectors": declared}),
                    encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))


def key_file(tmp_path):
    path = tmp_path / "keys" / "k.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(KEY, encoding="utf-8")
    return str(path)


def gateway(tmp_path, monkeypatch, models=None):
    block = {"adapter": "claude-cli",
             "endpoint": {"kind": "gateway",
                          "base_url": "https://gw.example/anthropic"},
             "auth": {"kind": "key", "scheme": "bearer",
                      "file": key_file(tmp_path)}}
    if models:
        block["models"] = models
    operator(tmp_path, monkeypatch, {"gw": block})
    return "gw"


def bedrock(tmp_path, monkeypatch):
    operator(tmp_path, monkeypatch, {"work": {
        "adapter": "claude-cli",
        "endpoint": {"kind": "bedrock", "region": "eu-west-1"},
        "auth": {"kind": "cloud-chain", "cloud": "aws", "profile": "dev"}}})
    return "work"


def settings_file(tmp_path, monkeypatch, said):
    path = tmp_path / "claude-home" / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(said), encoding="utf-8")
    monkeypatch.setattr(cli_provider, "USER_SETTINGS", str(path))


def at(tmp_path):
    place = tmp_path / "place"
    place.mkdir(exist_ok=True)
    return str(place)


def checked(steps):
    out = preflight.of(steps)
    assert len(out) == 1
    return out[0][1]


def texts(lines, level=None):
    return [l.text for l in lines if level is None or l.level == level]


def test_no_connector_to_check_is_no_pass():
    assert preflight.refused([])
    assert preflight.refused(preflight.of({}))


def test_the_launcher_and_the_version_floor_are_checked_once_per_connector(
        fake_cli, tmp_path):
    fake = fake_cli()
    steps = {"a": providers.build("claude-sub", where=at(tmp_path)),
             "b": providers.build("claude-sub", where=at(tmp_path),
                                  grant=["read"])}
    lines = checked(steps)
    assert preflight.refused(preflight.of(steps)) == ""
    assert any(t.startswith("starts ") for t in texts(lines, preflight.OK))
    assert any("2.1.296" in t and "floor" in t
               for t in texts(lines, preflight.OK))
    assert fake.calls == []
    assert len([a for a in fake.asides if a[1:2] == ["--version"]]) == 1


def test_a_version_below_the_floor_refuses_a_run_with_a_step_with_tools(
        fake_cli, tmp_path):
    fake = fake_cli()
    fake.version = (0, b"2.1.200 (Claude Code)\n", b"")
    steps = {"a": providers.build("claude-sub", where=at(tmp_path),
                                  grant=["read"])}
    said = preflight.refused(preflight.of(steps))
    assert "2.1.200" in said and "2.1.295" in said and "update it" in said
    assert fake.calls == []


def test_an_unreadable_version_refuses_a_step_with_tools(fake_cli, tmp_path):
    fake = fake_cli()
    fake.version = (1, b"", b"boom")
    steps = {"a": providers.build("claude-sub", where=at(tmp_path),
                                  grant=["read"])}
    assert "--version" in preflight.refused(preflight.of(steps))


def test_a_later_step_a_shim_would_refuse_is_refused_before_the_first(
        fake_cli, tmp_path):
    fake = fake_cli()
    plan = launcher.Plan(str(tmp_path / "bin" / "claude.cmd"), launcher.CMD)
    first = providers.build("claude-sub", where=at(tmp_path))
    later = providers.build("claude-sub", where=at(tmp_path))
    later.brief_file = tmp_path / "100%" / "brief.md"
    for p in (first, later):
        p.launch_plan = plan
    said = preflight.refused(preflight.of({"first": first, "later": later}))
    assert said.startswith("claude-sub:login: later: ")
    assert "a percent sign" in said and "binary:" in said
    assert "first:" not in said
    assert fake.calls == []


def test_a_shim_is_judged_with_the_settings_file_s_path_as_its_argument(
        fake_cli, tmp_path, monkeypatch):
    fake_cli()
    monkeypatch.setattr(tempfile, "gettempdir",
                        lambda: str(tmp_path / ("tmp" + chr(233))))
    p = providers.build("claude-sub", where=at(tmp_path))
    p.launch_plan = launcher.Plan(str(tmp_path / "claude.cmd"), launcher.CMD)
    assert "outside ASCII" in preflight.refused(preflight.of({"a": p}))


def test_no_file_to_start_is_refused_with_the_fix(fake_cli, tmp_path,
                                                   monkeypatch):
    fake_cli()
    monkeypatch.setattr(launcher, "search", lambda name: None)
    p = providers.build("claude-sub", where=at(tmp_path))
    said = preflight.refused(preflight.of({"a": p}))
    assert "not on PATH" in said and "binary:" in said


def test_both_step_kinds_get_one_route_and_its_method_is_proven(
        fake_cli, tmp_path, monkeypatch):
    fake = fake_cli()
    fake.auth = TOKEN_SAID
    name = gateway(tmp_path, monkeypatch)
    lines = checked({"a": providers.build(name, where=at(tmp_path))})
    assert preflight.refused([("gw", lines)]) == ""
    oks = texts(lines, preflight.OK)
    assert any("the same route for a step that acts and a step that only"
               " looks" in t for t in oks)
    assert any(t.startswith("logs in with oauth_token") for t in oks)
    assert KEY not in json.dumps(lines)


def test_a_method_the_auth_does_not_take_refuses_the_run(fake_cli, tmp_path,
                                                         monkeypatch):
    fake = fake_cli()
    fake.auth = (0, b'{"loggedIn": true, "authMethod": "api_key"}\n', b"")
    p = providers.build("claude-sub", where=at(tmp_path))
    said = preflight.refused(preflight.of({"a": p}))
    assert "api_key" in said and "{kind: login}" in said
    assert fake.calls == []


def test_an_auth_status_that_does_not_read_refuses_the_run(fake_cli,
                                                           tmp_path):
    fake = fake_cli()
    fake.auth = (0, b"not json", b"")
    p = providers.build("claude-sub", where=at(tmp_path))
    assert "nothing it could read" in preflight.refused(preflight.of({"a": p}))


def test_a_step_on_no_connector_is_said_unproven_never_refused(fake_cli,
                                                               tmp_path):
    fake_cli()
    p = providers.build({"provider": "cli"}, where=at(tmp_path))
    lines = checked({"a": p})
    assert preflight.refused([("cli", lines)]) == ""
    assert any("no route is proven" in t
               for t in texts(lines, preflight.NOTICE))


def aws(tmp_path, monkeypatch, profile_lines, cache=None):
    home = tmp_path / "aws-home"
    (home / "sso" / "cache").mkdir(parents=True)
    (home / "config").write_text("\n".join(profile_lines) + "\n",
                                 encoding="utf-8")
    monkeypatch.setattr(preflight, "AWS_HOME", str(home))
    monkeypatch.delenv("AWS_CONFIG_FILE", raising=False)
    for cache_id, body in (cache or {}).items():
        name = hashlib.sha1(cache_id.encode("utf-8")).hexdigest() + ".json"
        (home / "sso" / "cache" / name).write_text(json.dumps(body),
                                                   encoding="utf-8")


SSO_PROFILE = ["[profile dev]", "sso_session = corp",
               "sso_account_id = 000000000000", "sso_role_name = Dev",
               "region = eu-west-1", "", "[sso-session corp]",
               "sso_start_url = https://corp.example/start",
               "sso_region = eu-west-1"]


def stamp(delta):
    return (datetime.now(timezone.utc) + delta).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def test_a_lapsed_single_sign_on_refuses_the_run_with_the_fix(
        fake_cli, tmp_path, monkeypatch):
    fake = fake_cli()
    fake.auth = (0, b'{"loggedIn": true, "authMethod": "third_party"}\n',
                 b"")
    aws(tmp_path, monkeypatch, SSO_PROFILE, {"corp": {
        "accessToken": "decoy-access", "expiresAt": stamp(-timedelta(1))}})
    p = providers.build(bedrock(tmp_path, monkeypatch), where=at(tmp_path))
    said = preflight.refused(preflight.of({"a": p}))
    assert "lapsed" in said and "aws sso login --profile dev" in said
    assert "decoy-access" not in said


def test_a_single_sign_on_that_holds_says_until_when(fake_cli, tmp_path,
                                                     monkeypatch):
    fake = fake_cli()
    fake.auth = (0, b'{"loggedIn": true, "authMethod": "third_party"}\n',
                 b"")
    aws(tmp_path, monkeypatch, SSO_PROFILE, {"corp": {
        "accessToken": "decoy-access", "expiresAt": stamp(timedelta(1))}})
    p = providers.build(bedrock(tmp_path, monkeypatch), where=at(tmp_path))
    lines = checked({"a": p})
    assert preflight.refused([("work", lines)]) == ""
    assert any("holds until" in t for t in texts(lines, preflight.OK))


def test_a_legacy_profile_is_cached_under_its_start_url(fake_cli, tmp_path,
                                                        monkeypatch):
    fake = fake_cli()
    fake.auth = (0, b'{"loggedIn": true, "authMethod": "third_party"}\n',
                 b"")
    url = "https://corp.example/start"
    aws(tmp_path, monkeypatch, [
        "[profile dev]", "sso_start_url = " + url, "sso_region = eu-west-1",
        "sso_account_id = 000000000000", "sso_role_name = Dev"],
        {url: {"expiresAt": stamp(-timedelta(hours=1))}})
    p = providers.build(bedrock(tmp_path, monkeypatch), where=at(tmp_path))
    assert "lapsed" in preflight.refused(preflight.of({"a": p}))


@pytest.mark.parametrize("cache", [{}, {"corp": {"expiresAt": 5}},
                                   {"corp": {"expiresAt": "not a time"}}],
                         ids=["none cached", "not text", "not a time"])
def test_a_sign_on_that_cannot_be_read_is_no_pass(fake_cli, tmp_path,
                                                 monkeypatch, cache):
    fake = fake_cli()
    fake.auth = (0, b'{"loggedIn": true, "authMethod": "third_party"}\n',
                 b"")
    aws(tmp_path, monkeypatch, SSO_PROFILE, cache)
    p = providers.build(bedrock(tmp_path, monkeypatch), where=at(tmp_path))
    assert "aws sso login --profile dev" in preflight.refused(
        preflight.of({"a": p}))


def test_a_profile_with_no_sign_on_is_a_notice(fake_cli, tmp_path,
                                               monkeypatch):
    fake = fake_cli()
    fake.auth = (0, b'{"loggedIn": true, "authMethod": "third_party"}\n',
                 b"")
    aws(tmp_path, monkeypatch, ["[profile dev]", "region = eu-west-1",
                                "endpoint_url = https://elsewhere.example"])
    p = providers.build(bedrock(tmp_path, monkeypatch), where=at(tmp_path))
    lines = checked({"a": p})
    assert preflight.refused([("work", lines)]) == ""
    notices = texts(lines, preflight.NOTICE)
    assert any("cannot be read without a call" in t for t in notices)
    assert any("endpoint_url" in t and "does not overrule" in t
               for t in notices)


TWO_PROFILES = ["[default]", "sso_session = lapsed",
                "sso_account_id = 000000000000", "sso_role_name = Dev", "",
                "[profile other]", "sso_session = fresh",
                "sso_account_id = 000000000000", "sso_role_name = Dev", "",
                "[sso-session lapsed]", "sso_start_url = https://a.example/s",
                "", "[sso-session fresh]",
                "sso_start_url = https://b.example/s"]


def bedrock_with_no_profile(tmp_path, monkeypatch):
    operator(tmp_path, monkeypatch, {"work": {
        "adapter": "claude-cli",
        "endpoint": {"kind": "bedrock", "region": "eu-west-1"},
        "auth": {"kind": "cloud-chain", "cloud": "aws"}}})
    return "work"


def test_the_sign_on_read_is_the_profile_and_config_the_step_gets(
        fake_cli, tmp_path, monkeypatch):
    fake = fake_cli()
    fake.auth = (0, b'{"loggedIn": true, "authMethod": "third_party"}\n',
                 b"")
    aws(tmp_path, monkeypatch, TWO_PROFILES, {
        "lapsed": {"expiresAt": stamp(-timedelta(days=1))},
        "fresh": {"expiresAt": stamp(timedelta(days=1))}})
    monkeypatch.setenv("AWS_PROFILE", "other")
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "runner-config"))
    p = providers.build(bedrock_with_no_profile(tmp_path, monkeypatch),
                        where=at(tmp_path))
    child, lay = preflight.world(p, preflight.ACTS)
    assert "AWS_PROFILE" not in child and "AWS_PROFILE" not in lay
    said = preflight.refused(preflight.of({"a": p}))
    assert "lapsed" in said and "aws sso login --profile default" in said
    assert "other" not in said


def test_a_settings_file_aws_profile_is_said_not_stated(fake_cli, tmp_path,
                                                        monkeypatch):
    fake = fake_cli()
    fake.auth = (0, b'{"loggedIn": true, "authMethod": "third_party"}\n',
                 b"")
    aws(tmp_path, monkeypatch, ["[profile dev]", "region = eu-west-1"])
    settings_file(tmp_path, monkeypatch, {"env": {
        "AWS_PROFILE": "decoy-admin", "AWS_CONFIG_FILE": "decoy-config",
        "AWS_SHARED_CREDENTIALS_FILE": "decoy-credentials"}})
    p = providers.build(bedrock_with_no_profile(tmp_path, monkeypatch),
                        where=at(tmp_path))
    [left] = [t for t in texts(checked({"a": p}), preflight.NOTICE)
              if "does not state" in t]
    for name in ("AWS_PROFILE", "AWS_CONFIG_FILE",
                 "AWS_SHARED_CREDENTIALS_FILE"):
        assert name in left
    assert "decoy" not in left


def test_a_declared_profile_in_the_settings_file_is_said_overruled(
        fake_cli, tmp_path, monkeypatch):
    fake = fake_cli()
    fake.auth = (0, b'{"loggedIn": true, "authMethod": "third_party"}\n',
                 b"")
    aws(tmp_path, monkeypatch, ["[profile dev]", "region = eu-west-1"])
    settings_file(tmp_path, monkeypatch, {"env": {"AWS_PROFILE": "other"}})
    p = providers.build(bedrock(tmp_path, monkeypatch), where=at(tmp_path))
    [over] = [t for t in texts(checked({"a": p}), preflight.NOTICE)
              if "overrules" in t]
    assert "AWS_PROFILE" in over


def test_the_provider_check_asks_the_login_once(fake_cli, tmp_path):
    fake = fake_cli()
    ok, said = providers.build("claude-sub", where=at(tmp_path)).check()
    assert ok, said
    assert len([a for a in fake.asides if a[1:3] == ["auth", "status"]]) == 1


def test_each_shipped_tier_id_is_priced(fake_cli, tmp_path):
    fake_cli()
    lines = checked({"a": providers.build("claude-sub", where=at(tmp_path))})
    priced = [t for t in texts(lines, preflight.OK) if ", priced" in t]
    assert [t.split()[0] for t in priced] == ["light", "standard", "strong",
                                             "frontier"]
    assert all("on endpoint kind anthropic" in t for t in priced)


def test_a_tier_id_the_table_lacks_is_said_unpriced_and_answers_as_prices_it(
        fake_cli, tmp_path, monkeypatch):
    fake = fake_cli()
    fake.auth = TOKEN_SAID
    name = gateway(tmp_path, monkeypatch, {
        "light": {"model": "gw-small"},
        "strong": {"model": "gw-big", "answers_as": "claude-opus-5-5"}})
    lines = checked({"a": providers.build(name, where=at(tmp_path))})
    assert preflight.refused([("gw", lines)]) == ""
    [light] = [t for t in texts(lines) if t.startswith("light ")]
    [strong] = [t for t in texts(lines) if t.startswith("strong ")]
    assert "lists no gw-small" in light and "unpriced" in light
    assert "on endpoint kind gateway" in light
    assert "priced as claude-opus-5-5" in strong


def test_settings_route_names_the_overlay_overrules_are_a_notice(
        fake_cli, tmp_path, monkeypatch):
    fake = fake_cli()
    fake.auth = TOKEN_SAID
    settings_file(tmp_path, monkeypatch, {"env": {
        "ANTHROPIC_BASE_URL": "http://127.0.0.1:9/x",
        "CLAUDE_CODE_USE_BEDROCK": "1",
        "ANTHROPIC_CUSTOM_HEADERS": "x-decoy: decoy-header-value"},
        "apiKeyHelper": "decoy-helper"})
    name = gateway(tmp_path, monkeypatch)
    lines = checked({"a": providers.build(name, where=at(tmp_path))})
    notices = texts(lines, preflight.NOTICE)
    [over] = [t for t in notices if "overrules" in t]
    [left] = [t for t in notices if "does not state" in t]
    assert "ANTHROPIC_BASE_URL" in over and "CLAUDE_CODE_USE_BEDROCK" in over
    assert "ANTHROPIC_CUSTOM_HEADERS" in left and "apiKeyHelper" in left
    shown = json.dumps(lines)
    assert "127.0.0.1" not in shown and "decoy" not in shown


def test_a_bedrock_base_url_in_the_settings_file_is_said_not_overruled(
        fake_cli, tmp_path, monkeypatch):
    fake = fake_cli()
    fake.auth = (0, b'{"loggedIn": true, "authMethod": "third_party"}\n',
                 b"")
    aws(tmp_path, monkeypatch, ["[profile dev]", "region = eu-west-1"])
    settings_file(tmp_path, monkeypatch, {"env": {
        "ANTHROPIC_BEDROCK_BASE_URL": "http://127.0.0.1:9/b",
        "AWS_ENDPOINT_URL_BEDROCK_RUNTIME": "http://127.0.0.1:9/r"}})
    p = providers.build(bedrock(tmp_path, monkeypatch), where=at(tmp_path))
    [left] = [t for t in texts(checked({"a": p}), preflight.NOTICE)
              if "does not state" in t]
    assert "ANTHROPIC_BEDROCK_BASE_URL" in left
    assert "AWS_ENDPOINT_URL_BEDROCK_RUNTIME" in left


def test_on_no_connector_the_settings_route_reaches_only_acting_steps(
        fake_cli, tmp_path, monkeypatch):
    fake_cli()
    settings_file(tmp_path, monkeypatch,
                  {"env": {"ANTHROPIC_BASE_URL": "http://127.0.0.1:9/x"}})
    p = providers.build({"provider": "cli"}, where=at(tmp_path))
    assert any("never the steps that only look" in t
               for t in texts(checked({"a": p}), preflight.NOTICE))


@pytest.mark.parametrize("grant", [None, ["read"], ["read", "edit", "shell"]],
                         ids=["no grant", "looks", "acts"])
def test_a_declared_connector_never_depends_on_the_settings_file(
        fake_cli, tmp_path, monkeypatch, grant):
    fake_cli()
    name = gateway(tmp_path, monkeypatch)

    def seen():
        return preflight.world(providers.build(name, where=at(tmp_path)),
                               grant)

    before = seen()
    settings_file(tmp_path, monkeypatch, {"env": {
        "ANTHROPIC_BASE_URL": "http://127.0.0.1:9/x",
        "CLAUDE_CODE_USE_BEDROCK": "1", "AWS_REGION": "us-east-1",
        "ANTHROPIC_MODEL": "m-other"}})
    assert seen() == before


def test_the_provider_check_carries_the_tier_lines_and_the_notices(
        fake_cli, tmp_path, monkeypatch):
    fake_cli()
    settings_file(tmp_path, monkeypatch,
                  {"env": {"ANTHROPIC_BASE_URL": "http://127.0.0.1:9/x"}})
    ok, said = providers.build("claude-sub", where=at(tmp_path)).check()
    assert ok, said
    assert "strong claude-opus-5-5 on endpoint kind anthropic, priced" in said
    assert "notice: the operator's settings file sets ANTHROPIC_BASE_URL" \
        in said
    assert "127.0.0.1" not in said
