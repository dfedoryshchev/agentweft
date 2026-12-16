"""`agentweft init`'s questions, built top-down from kinds and from the
adapters installed: how steps run, which runner or which provider, where a
runner's model comes from, how it signs in, and a model per tier only where
the provider has no default map; what it writes passes the connectors
schema."""
import builtins
import os
import re
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft import tiers
from agentweft.providers import (api_provider, base, cli_provider,
                                 connectors, fake_provider)
from agentweft.runner import doctor, init

from test_init import agentweft, an_earlier_file, connectors_file, place  # noqa: F401

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def quiet(monkeypatch):
    """no setup check at the end: these tests are about the questions."""
    monkeypatch.setattr(doctor, "checked", lambda argv: ([], {}))


def answering(monkeypatch, *said):
    left = list(said)
    asked = []

    def fake_input(prompt=""):
        asked.append(prompt)
        if not left:
            raise AssertionError("asked once more: " + prompt)
        return left.pop(0)
    monkeypatch.setattr(builtins, "input", fake_input)
    return asked


def written():
    return yaml.safe_load(connectors_file().read_text(encoding="utf-8"))


def blocks(out):
    """-> [(question, [option line])] for every numbered question in `out`."""
    lines = out.splitlines()
    got = []
    for n, line in enumerate(lines):
        if line.startswith("  1. "):
            opts = [line]
            for more in lines[n + 1:]:
                if not more.startswith("  ") or not more[2:3].isdigit():
                    break
                opts.append(more)
            got.append((lines[n - 1], opts))
    return got


def words(opts):
    return [l.split(". ", 1)[1].split(" (default)")[0].split(":")[0]
            for l in opts]


def choose(count, default):
    return "choose 1-" + str(count) + ", or Enter for " + default + ": "


def adapter_of(name):
    return connectors.ADAPTERS[name]


FIRST = choose(3, "runner")
WHICH = choose(2, "Claude Code")
ROUTE = choose(3, "Anthropic")
SIGN = choose(2, "login")
SHIPPED = tiers.load()["connectors"]["claude-sub"]["models"]
# the providers question with core's two API adapters installed: Anthropic,
# OpenAI, OpenRouter, Azure OpenAI, Ollama, vLLM, then a URL
OPENAI, AZURE, OLLAMA, A_URL = "2", "4", "5", "7"
GW = "https://gw.example/v1"


def test_the_first_question_is_how_steps_run_by_kind(place, monkeypatch,
                                                     capsys, quiet):
    asked = answering(monkeypatch, "", "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    assert asked == [FIRST, WHICH, ROUTE, SIGN]
    out = capsys.readouterr().out
    [(q1, how), (q2, runners), (q3, routes), (q4, signs)] = blocks(out)
    assert q1 == "how steps run"
    assert how[0].startswith("  1. runner (default): e.g. Claude Code, Codex;")
    assert how[1].startswith("  2. API: e.g. Anthropic, OpenAI, OpenRouter;")
    assert how[2] == "  3. custom: " + init.CUSTOM_SAID
    assert (q2, words(runners)) == ("which runner", ["Claude Code", "Codex"])
    assert q3 == "where Claude Code's model comes from"
    assert words(routes) == ["Anthropic", "a gateway", "Bedrock"]
    assert q4 == "how it signs in"
    assert written() == {"version": 1, "select": {"default": "claude-sub"}}


ALL_PATHS = [
    ["", "", "", ""],
    ["", "", "", "2"],
    ["", "", "2", GW, "", "", "", "", ""],
    ["", "", "3", "", "", "m-standard", "", "", ""],
    ["2", "1", ""],
    ["2", A_URL, GW, "", "2", "", "", "", ""],
    ["2", A_URL, "http://127.0.0.1:4000", "", "", "m", "", "", ""],
    ["2", OPENAI, ""],
    ["2", AZURE, "https://acme.openai.azure.com/openai/v1", "", "m", "", "",
     ""],
    ["2", OLLAMA, "", "", "m", "", "", ""],
    ["", "2", "", ""],
]


@pytest.mark.parametrize("said", ALL_PATHS)
def test_no_adapter_id_is_ever_a_choice_and_the_summary_names_it_once(
        place, monkeypatch, capsys, quiet, said):
    answering(monkeypatch, *said)
    assert agentweft(monkeypatch, "init") == 0
    out = capsys.readouterr().out
    ids = list(connectors.ADAPTERS)
    for _, opts in blocks(out):
        for line in opts:
            assert not any(i in line for i in ids), line
    adapter = (written().get("connectors") or {"x": {"adapter": "claude-cli"}})
    [block] = adapter.values()
    said_once = "(adapter: " + block["adapter"] + ")"
    assert out.count(block["adapter"]) == 1, out
    assert said_once in [l for l in out.splitlines()
                         if l.startswith("the connector: ")][0]


@pytest.mark.parametrize("said", ALL_PATHS)
def test_every_prompt_says_what_to_do(place, monkeypatch, capsys, quiet,
                                      said):
    asked = answering(monkeypatch, *said)
    assert agentweft(monkeypatch, "init") == 0
    got = blocks(capsys.readouterr().out)
    choices = [a for a in asked if a.startswith("choose ")]
    assert len(choices) == len(got)
    for prompt, (_, opts) in zip(choices, got):
        assert prompt == choose(len(opts), words(opts)[0]), (prompt, opts)
    for prompt in asked:
        assert "[" not in prompt, prompt
        assert re.search(r", or Enter for .+: $|\(needed: .+\): $",
                         prompt), prompt


class AcmeRunner(base.Provider):
    name = adapter = "acme-runner"
    kind = "runner"
    plain = "Acme Runner"
    endpoints = ("anthropic",)
    auth_kinds = ("login",)
    first_party = ("api.anthropic.com",)
    model_routes = (("anthropic", "its own login"),)

    @classmethod
    def capabilities(cls):
        return {"edits_files": True, "grants": "enforced", "sessions": "none",
                "effort": False, "usage": "none", "cost": "unknown",
                "served_model": "none"}


def test_the_e_g_names_and_the_runners_come_from_the_installed_adapters(
        place, monkeypatch, capsys, quiet):
    monkeypatch.setattr(init, "plugged_adapters",
                        lambda: [("acme-runner", AcmeRunner)])
    asked = answering(monkeypatch, "", "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    got = blocks(capsys.readouterr().out)
    assert got[0][1][0].startswith(
        "  1. runner (default): e.g. Claude Code, Codex, Acme Runner;")
    assert got[1][0] == "which runner"
    assert words(got[1][1]) == ["Claude Code", "Codex", "Acme Runner"]
    assert asked[1] == choose(3, "Claude Code")


@pytest.mark.parametrize("said, offered", [
    (["", "", "1"], ["login", "key"]),
    (["", "", "2", GW], ["key"]),
    (["", "", "3", "", ""], ["cloud-chain"]),
    (["2", "1"], ["key"]),
    (["2", A_URL, GW, ""], ["key", "none"]),
    (["2", A_URL, "http://127.0.0.1:8080", ""], ["none", "key"]),
    (["2", OPENAI], ["key"]),
    (["2", OLLAMA, ""], ["none", "key"]),
    (["", "2", "1"], ["login", "key"]),
    (["", "2", "2", ""], ["none"]),
])
def test_only_the_sign_in_kinds_that_fit_are_offered(place, monkeypatch,
                                                     said, offered):
    seen = []

    def caught(question, options, files=False):
        if question == "how it signs in":
            seen.append([w for w, _ in options])
            raise KeyboardInterrupt()
        return real(question, options, files)
    real = init.ask
    monkeypatch.setattr(init, "ask", caught)
    answering(monkeypatch, *said)
    assert agentweft(monkeypatch, "init") == 130
    assert seen == [offered]


class Keyring(object):
    kind = "keyring"

    def credential(self, auth):
        return "k" * 40


def an_auth_plug(monkeypatch):
    monkeypatch.setattr(init, "auth_plugs", lambda: ["keyring"])
    real = connectors.declared_under

    def declared(group, name):
        if group == connectors.AUTH_GROUP and name == "keyring":
            return Keyring
        return real(group, name)
    monkeypatch.setattr(connectors, "declared_under", declared)
    monkeypatch.setitem(connectors.AUTH_PLUGS, "keyring", Keyring())


def test_an_installed_auth_plug_is_offered_where_a_key_fits(
        place, monkeypatch, capsys, quiet):
    an_auth_plug(monkeypatch)
    answering(monkeypatch, "", "", "2", GW, "keyring", "", "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    signs = [o for q, o in blocks(capsys.readouterr().out)
             if q == "how it signs in"][0]
    assert [l.split(".", 1)[1].split()[0].rstrip(":") for l in signs] == [
        "key", "keyring"]
    data = written()
    [name] = data["connectors"]
    assert data["connectors"][name]["auth"] == {"kind": "keyring"}
    assert connectors.check_file(data) == []


def test_no_auth_plug_is_offered_on_bedrock(place, monkeypatch, capsys,
                                            quiet):
    an_auth_plug(monkeypatch)
    answering(monkeypatch, "", "", "3", "", "", "m", "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    assert "how it signs in: cloud-chain, the one that fits" in \
        capsys.readouterr().out
    assert written()["connectors"]["bedrock"]["auth"] == {
        "kind": "cloud-chain", "cloud": "aws"}


def test_anthropic_brings_its_own_models_so_none_is_asked(place,
                                                          monkeypatch,
                                                          quiet):
    asked = answering(monkeypatch, "2", "1", "")
    assert agentweft(monkeypatch, "init") == 0
    assert not any(" model" in a for a in asked), asked
    block = written()["connectors"]["anthropic"]
    assert block["adapter"] == "anthropic-messages"
    assert block["endpoint"] == {"kind": "anthropic"}
    assert block["models"] == SHIPPED
    assert block["auth"]["kind"] == "key"
    assert block["auth"]["file"].endswith("anthropic-key")


def test_openai_brings_its_own_models_so_none_is_asked(place, monkeypatch,
                                                       quiet):
    asked = answering(monkeypatch, "2", OPENAI, "")
    assert agentweft(monkeypatch, "init") == 0
    assert not any(" model" in a for a in asked), asked
    data = written()
    block = data["connectors"]["openai"]
    assert block["adapter"] == "openai-chat"
    assert block["endpoint"] == {"kind": "openai"}
    assert block["models"] == adapter_of("openai-chat").default_models
    assert block["auth"]["kind"] == "key"
    assert block["auth"]["file"].endswith("openai-key")
    assert connectors.check_file(data) == []


def test_azure_has_no_default_url_so_its_url_is_asked(place, monkeypatch,
                                                      quiet):
    url = "https://acme.openai.azure.com/openai/v1"
    asked = answering(monkeypatch, "2", AZURE, "", url, "", "m", "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    urls = [a for a in asked if "URL" in a]
    assert len(urls) == 2 and "needed" in urls[0], asked
    data = written()
    block = data["connectors"]["azure"]
    assert block["adapter"] == "openai-chat"
    assert block["endpoint"] == {"kind": "gateway", "base_url": url}
    assert block["auth"]["kind"] == "key"
    assert block["auth"]["scheme"] == "api-key"
    assert block["models"] == {"standard": {"model": "m"}}
    assert connectors.check_file(data) == []


def test_ollama_is_a_local_server_its_url_offered_and_no_credential_first(
        place, monkeypatch, capsys, quiet):
    asked = answering(monkeypatch, "2", OLLAMA, "", "", "m", "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    assert "type Ollama's URL, or Enter for http://localhost:11434/v1: " \
        in asked
    signs = [o for q, o in blocks(capsys.readouterr().out)
             if q == "how it signs in"][0]
    assert words(signs) == ["none", "key"]
    data = written()
    block = data["connectors"]["ollama"]
    assert block["endpoint"] == {"kind": "local",
                                 "base_url": "http://localhost:11434/v1"}
    assert block["auth"] == {"kind": "none"}
    assert block["models"] == {"standard": {"model": "m"}}
    assert connectors.check_file(data) == []


def test_codex_is_a_runner_signing_in_with_its_own_login_or_a_key(
        place, monkeypatch, capsys, quiet):
    asked = answering(monkeypatch, "", "2", "", "")
    assert agentweft(monkeypatch, "init") == 0
    out = capsys.readouterr().out
    got = dict(blocks(out))
    assert words(got["where Codex's model comes from"])[0] == "OpenAI"
    assert words(got["how it signs in"]) == ["login", "key"]
    assert asked[2] == choose(2, "OpenAI")
    assert ("the connector: openai (Codex, OpenAI, login) (adapter:"
            " codex-cli)") in out.splitlines()
    data = written()
    block = data["connectors"]["openai"]
    assert block["adapter"] == "codex-cli"
    assert block["endpoint"] == {"kind": "openai"}
    assert block["auth"] == {"kind": "login"}
    assert connectors.check_file(data) == []


def test_codex_on_a_local_server_takes_no_credential_and_offers_its_url(
        place, monkeypatch, capsys, quiet):
    asked = answering(monkeypatch, "", "2", "2", "", "m", "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    assert "how it signs in: none, the one that fits" in \
        capsys.readouterr().out
    assert asked[3] == ("type the server's URL, or Enter for"
                        " http://localhost:11434/v1: ")
    data = written()
    block = data["connectors"]["local"]
    assert block["adapter"] == "codex-cli"
    assert block["endpoint"] == {"kind": "local",
                                 "base_url": "http://localhost:11434/v1"}
    assert block["auth"] == {"kind": "none"}
    assert connectors.check_file(data) == []


def test_an_auth_plug_is_offered_only_where_the_rules_take_a_key(
        place, monkeypatch, capsys, quiet):
    an_auth_plug(monkeypatch)
    answering(monkeypatch, "", "2", "2", "", "m", "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    assert "how it signs in: none, the one that fits" in \
        capsys.readouterr().out
    data = written()
    assert data["connectors"]["local"]["auth"] == {"kind": "none"}
    assert connectors.check_file(data) == []


def test_a_runner_on_bedrock_asks_a_model_per_tier_standard_needed(
        place, monkeypatch, quiet):
    asked = answering(monkeypatch, "", "", "3", "eu-west-1", "dev", "", "m",
                      "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    tiered = [a for a in asked if " model" in a]
    assert len(tiered) == 5
    assert "needed" in tiered[0] and tiered[0] == tiered[1]
    block = written()["connectors"]["bedrock"]
    assert block["adapter"] == "claude-cli"
    assert block["endpoint"] == {"kind": "bedrock", "region": "eu-west-1"}
    assert block["auth"] == {"kind": "cloud-chain", "cloud": "aws",
                             "profile": "dev"}
    assert block["models"] == {"standard": {"model": "m"}}


def test_a_runner_on_a_gateway_offers_the_shipped_models_and_a_bearer_key(
        place, monkeypatch, quiet):
    asked = answering(monkeypatch, "", "", "2", GW, "", "", "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    tiered = [a for a in asked if " model" in a]
    for tier, prompt in zip(init.TIERS, tiered):
        assert SHIPPED[tier]["model"] in prompt
    data = written()
    block = data["connectors"]["gateway"]
    assert block["models"] == SHIPPED
    assert (block["auth"]["kind"], block["auth"]["scheme"]) == (
        "key", connectors.BEARER)
    assert connectors.check_file(data) == []


def test_a_url_needs_its_address_and_one_with_no_host_is_asked_again(
        place, monkeypatch, quiet):
    asked = answering(monkeypatch, "2", A_URL, "", "not a url", GW, "", "",
                      "", "", "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    assert len([a for a in asked if "URL" in a]) == 3
    assert written()["connectors"]["gateway"]["endpoint"] == {
        "kind": "gateway", "base_url": GW}


def test_a_url_on_this_machine_needs_a_standard_model_and_no_credential(
        place, monkeypatch, quiet):
    asked = answering(monkeypatch, "2", A_URL, "http://127.0.0.1:8080", "",
                      "", "", "my-model", "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    standard = [a for a in asked if "standard" in a]
    assert standard[0] == standard[1] and "needed" in standard[0]
    block = written()["connectors"]["local"]
    assert block["adapter"] == "anthropic-messages"
    assert block["endpoint"] == {"kind": "local",
                                 "base_url": "http://127.0.0.1:8080"}
    assert block["auth"] == {"kind": "none"}
    assert block["models"] == {"standard": {"model": "my-model"}}


PATHS = ALL_PATHS + [
    ["", "", "2", GW, "~/keys/gw", "", "", "", ""],
    ["", "", "3", "eu-west-1", "dev", "", "m", "", ""],
    ["2", A_URL, GW, "", "1", "", "", "", "", ""],
    ["2", A_URL, "http://127.0.0.1:4000", "", "2", "", "", "m", "m2", "m3"],
    ["2", A_URL, GW, "2", "1", "", "", "m", "", ""],
    ["2", "3", "", "", "m", "", ""],
    ["2", "6", "", "", "", "m", "", ""],
    ["", "2", "2", "", "", "m", "", ""],
]


@pytest.mark.parametrize("said", PATHS)
def test_whatever_init_writes_passes_the_connectors_schema(
        place, monkeypatch, quiet, said):
    left = list(said)

    def fake_input(prompt=""):
        if not left and "needed" in prompt:
            return "m"
        return left.pop(0) if left else ""
    monkeypatch.setattr(builtins, "input", fake_input)
    assert agentweft(monkeypatch, "init") == 0
    data = written()
    assert connectors.check_file(data) == []
    assert connectors.operator() == data


class Acme(base.Provider):
    name = "acme"
    adapter = "acme"
    kind = "api"
    plain = "Acme wire"
    wire = "acme-wire"
    endpoints = ("local",)
    auth_kinds = ("none",)
    needs_model = True
    first_party = ()

    @classmethod
    def capabilities(cls):
        return {"edits_files": False, "grants": "none", "sessions": "none",
                "effort": False, "usage": "none", "cost": "unknown",
                "served_model": "none"}


def test_a_url_asks_the_format_it_speaks_among_the_installed_wires(
        place, monkeypatch, capsys, quiet):
    monkeypatch.setitem(connectors.ADAPTERS, "acme", Acme)
    monkeypatch.setitem(base.registry, "acme", Acme)
    monkeypatch.setattr(init, "plugged_adapters", lambda: [("acme", Acme)])
    asked = answering(monkeypatch, "2", A_URL, "http://127.0.0.1:9000", "3",
                      "acme-small", "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    out = capsys.readouterr().out
    wire = [o for q, o in blocks(out) if q == "the format it speaks"][0]
    assert words(wire) == ["Anthropic Messages API",
                           "OpenAI-compatible chat API", "Acme wire"]
    assert "how it signs in: none, the one that fits" in out
    assert asked[3] == choose(3, "Anthropic Messages API")
    data = written()
    block = data["connectors"]["local"]
    assert block["adapter"] == "acme"
    assert block["auth"] == {"kind": "none"}
    assert block["models"] == {"standard": {"model": "acme-small"}}
    assert connectors.check_file(data) == []


class Kindless(Acme):
    name = adapter = "kindless"
    plain = "Kindless wire"
    kind = None


def test_an_installed_adapter_with_no_kind_is_left_out_saying_why(
        place, monkeypatch, capsys, quiet):
    monkeypatch.setattr(init, "plugged_adapters",
                        lambda: [("kindless", Kindless)])
    asked = answering(monkeypatch, "", "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    out = capsys.readouterr().out
    assert "Kindless wire" not in blocks(out)[0][1][0]
    assert init.LEFT_OUT.format(adapter="Kindless wire") in out
    assert asked[0] == FIRST
    assert written() == {"version": 1, "select": {"default": "claude-sub"}}


def test_the_re_init_menu_is_keep_or_set_up_again_only(
        place, monkeypatch, capsys, quiet):
    an_earlier_file()
    asked = answering(monkeypatch, "3", "2", "", "", "", "2")
    assert agentweft(monkeypatch, "init") == 0
    assert asked == [choose(2, "keep as is"), choose(2, "keep as is"), FIRST,
                     WHICH, ROUTE, SIGN]
    [(q, opts)] = blocks(capsys.readouterr().out)[:1]
    assert [l.split(":")[0] for l in opts] == ["  1. keep as is (default)",
                                               "  2. set up again"]
    assert written() == {"version": 1, "select": {"default": "claude-api"}}
    assert connectors_file().with_name("connectors.yml.old").is_file()


REINIT_SCREEN = [
    "<home>/connectors.yml is already there; what init does with it",
    "  1. keep as is (default): leave it byte for byte",
    "  2. set up again: answer the questions below and write a new one, or"
    " take a connectors file you wrote",
    "  one of: keep as is, set up again, or its number"]


def test_the_re_init_screen_with_3_refused_is_held_whole(
        place, monkeypatch, capsys, quiet):
    an_earlier_file()
    answering(monkeypatch, "3", "2", "", "", "", "2")
    assert agentweft(monkeypatch, "init") == 0
    home = str(connectors_file().parent) + os.sep
    out = [l.replace(home, "<home>/") for l in
           capsys.readouterr().out.splitlines()]
    assert out[:out.index("how steps run")] == REINIT_SCREEN


def test_yes_takes_every_default(place, monkeypatch, quiet):
    asked = answering(monkeypatch)
    assert agentweft(monkeypatch, "init", "--yes") == 0
    assert asked == []
    assert written() == {"version": 1, "select": {"default": "claude-sub"}}


@pytest.mark.parametrize("stop", [KeyboardInterrupt, EOFError])
@pytest.mark.parametrize("before", [["2"], ["2", A_URL], ["2", A_URL, "x"],
                                    ["", "", "2"], ["", "", "3", ""]])
def test_a_stop_at_any_new_question_writes_nothing(place, monkeypatch,
                                                   capsys, stop, before):
    left = list(before)

    def said(prompt=""):
        if not left:
            raise stop()
        return left.pop(0)
    monkeypatch.setattr(builtins, "input", said)
    assert agentweft(monkeypatch, "init") != 0
    out = capsys.readouterr().out
    assert "Traceback" not in out
    assert out.rstrip().splitlines()[-1] == (
        init.CANCELLED if stop is KeyboardInterrupt else init.NO_ANSWERS)
    assert not connectors_file().exists()


PLUGIN = "agentweft/integrations/claude-code"


@pytest.mark.parametrize("on_path", [True, False])
def test_with_claude_on_path_init_suggests_the_plugin(place, monkeypatch,
                                                      capsys, quiet,
                                                      on_path):
    monkeypatch.setattr(init.shutil, "which",
                        lambda name: "/bin/" + name if on_path else None)
    assert agentweft(monkeypatch, "init", "--yes") == 0
    lines = capsys.readouterr().out.splitlines()
    said = [l for l in lines if l.startswith("to drive runs from Claude"
                                             " Code: claude --plugin-dir ")]
    if not on_path:
        assert said == []
        return
    [line] = said
    path = line.split("--plugin-dir ", 1)[1].strip('"')
    assert path.endswith(PLUGIN)
    assert (Path(path) / ".claude-plugin" / "plugin.json").is_file()
    assert lines.index(line) < [n for n, l in enumerate(lines)
                                if l.startswith("next")][-1]


def test_the_closing_check_is_the_brief_line_and_only_what_is_not_ok(
        place, monkeypatch, capsys):
    lines = [doctor.Line(doctor.OK, "connectors", "fine and long"),
             doctor.Line(doctor.FAIL, "claude-sub (cli, login)",
                         "claude is not on PATH"),
             doctor.Line(doctor.WARN, "claude code", "old")]
    monkeypatch.setattr(doctor, "checked", lambda argv: (lines, {}))
    assert agentweft(monkeypatch, "init", "--yes") == 0
    out = capsys.readouterr().out.splitlines()
    assert doctor.brief(lines)[-1] in out
    assert lines[1].text().splitlines()[0] in out
    assert lines[2].text().splitlines()[0] in out
    assert lines[0].text() not in out
    assert not any("fine and long" in l for l in out)


STANDARD_FIRST = [
    "type the standard model (needed: a step that asks no tier runs on it): ",
    "type the light model, or Enter for none: ",
    "type the strong model, or Enter for none: ",
    "type the frontier model, or Enter for none: "]
VLLM = "6"
API_HEAD = [
    "how steps run",
    "  1. runner (default): e.g. Claude Code, Codex; a program on this"
    " machine runs each step and edits the files",
    "  2. API: e.g. Anthropic, OpenAI, OpenRouter; agentweft calls the model"
    " over http, for text steps, no file edits",
    "  3. custom: a connectors file you wrote, for anything these questions"
    " do not ask",
    "which provider",
    "  1. Anthropic (default): at https://api.anthropic.com",
    "  2. OpenAI: at https://api.openai.com/v1",
    "  3. OpenRouter: at https://openrouter.ai/api/v1",
    "  4. Azure OpenAI: its URL asked next",
    "  5. Ollama: at http://localhost:11434/v1",
    "  6. vLLM: at http://localhost:8000/v1",
    "  7. a URL: a gateway or a server the operator runs; its address and"
    " the format it speaks asked next"]
API_ASKED = [FIRST, choose(7, "Anthropic")]
KEYED = ["how it signs in: key, the one that fits"]
NONE_OR_KEY = ["how it signs in", "  1. none (default): no credential",
               "  2. key: an API key, read from a file at each call"]


def key_file(name):
    return "type the key file, or Enter for <home>/" + name + "-key: "


# each API screen the operator confirmed by hand, whole: (answers, the
# prompts, the lines after the provider list up to the written file, the
# summary line)
API_SCREENS = {
    "anthropic": (["2", "1", ""], [key_file("anthropic")], KEYED,
                  "the connector: anthropic (Anthropic Messages API,"
                  " Anthropic, key) (adapter: anthropic-messages)"),
    "openai": (["2", OPENAI, ""], [key_file("openai")], KEYED,
               "the connector: openai (OpenAI-compatible chat API, OpenAI,"
               " key) (adapter: openai-chat)"),
    "openrouter": (["2", "3", "", "m", "", "", ""],
                   [key_file("openrouter")] + STANDARD_FIRST, KEYED,
                   "the connector: openrouter (OpenAI-compatible chat API,"
                   " OpenRouter, key) (adapter: openai-chat)"),
    "azure": (["2", AZURE, "https://acme.openai.azure.com/openai/v1", "",
               "m", "", "", ""],
              ["type Azure OpenAI's URL (needed: the address the calls go"
               " to): ", key_file("azure")] + STANDARD_FIRST, KEYED,
              "the connector: azure (OpenAI-compatible chat API, Azure"
              " OpenAI, key) (adapter: openai-chat)"),
    "ollama": (["2", OLLAMA, "", "", "m", "", "", ""],
               ["type Ollama's URL, or Enter for http://localhost:11434/v1: ",
                choose(2, "none")] + STANDARD_FIRST, NONE_OR_KEY,
               "the connector: ollama (OpenAI-compatible chat API, Ollama,"
               " none) (adapter: openai-chat)"),
    "vllm": (["2", VLLM, "", "", "m", "", "", ""],
             ["type vLLM's URL, or Enter for http://localhost:8000/v1: ",
              choose(2, "none")] + STANDARD_FIRST, NONE_OR_KEY,
             "the connector: vllm (OpenAI-compatible chat API, vLLM, none)"
             " (adapter: openai-chat)"),
    "a URL": (["2", A_URL, "http://127.0.0.1:4000", "", "", "m", "", "", ""],
              ["type its URL (needed: the address the calls go to): ",
               choose(2, "Anthropic Messages API"), choose(2, "none")]
              + STANDARD_FIRST,
              ["the format it speaks", "  1. Anthropic Messages API (default)",
               "  2. OpenAI-compatible chat API"] + NONE_OR_KEY,
              "the connector: local (Anthropic Messages API, a URL, none)"
              " (adapter: anthropic-messages)"),
}


RUNNER_SCREEN = API_HEAD[:4] + [
    "which runner",
    "  1. Claude Code (default)",
    "  2. Codex",
    "where Claude Code's model comes from",
    "  1. Anthropic (default)",
    "  2. a gateway: its URL asked next",
    "  3. Bedrock: its region and AWS profile asked next",
    "how it signs in",
    "  1. login (default): the runner's own login (a subscription or a"
    " console login), nothing to hand it",
    "  2. key: an API key, read at each call from the file AGENTWEFT_KEY_FILE"
    " names",
    "wrote <home>/connectors.yml",
    "the connector: claude-sub (Claude Code, Anthropic, login) (adapter:"
    " claude-cli)"]


def test_the_runner_screen_by_kind_is_held_whole(place, monkeypatch, capsys,
                                                  quiet):
    asked = answering(monkeypatch, "", "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    assert asked == [FIRST, WHICH, ROUTE, SIGN]
    home = str(connectors_file().parent) + os.sep
    out = [l.replace(home, "<home>/") for l in
           capsys.readouterr().out.splitlines()]
    end = [n for n, l in enumerate(out) if l.startswith("the connector: ")][0]
    assert out[:end + 1] == RUNNER_SCREEN


@pytest.mark.parametrize("name", list(API_SCREENS))
def test_each_api_screen_the_operator_confirmed_is_held_whole(
        place, monkeypatch, capsys, quiet, name):
    said, prompts, after, summary = API_SCREENS[name]
    asked = answering(monkeypatch, *said)
    assert agentweft(monkeypatch, "init") == 0
    home = str(connectors_file().parent) + os.sep
    out = [l.replace(home, "<home>/") for l in
           capsys.readouterr().out.splitlines()]
    assert [a.replace(home, "<home>/") for a in asked] == API_ASKED + prompts
    assert out[:out.index("wrote <home>/connectors.yml")] == API_HEAD + after
    assert out[out.index("wrote <home>/connectors.yml") + 1] == summary


PRICE_PAGES = ("platform.claude.com", "developers.openai.com")


def shown_source(model):
    from agentweft.guardrails import prices

    page, _, day = prices.load().source_of(model).partition(", checked ")
    return page + " (" + day + ")"


def test_the_openai_setup_names_openai_s_price_page_and_no_other(
        place, monkeypatch, capsys):
    answering(monkeypatch, "2", OPENAI, "")
    assert agentweft(monkeypatch, "init") == 0
    screen = capsys.readouterr().out
    agentweft(monkeypatch, "doctor")
    standard = adapter_of("openai-chat").default_models["standard"]["model"]
    said = shown_source(standard)
    assert said.startswith("https://developers.openai.com/api/docs/pricing (")
    for out in (screen, capsys.readouterr().out):
        flat = " ".join(out.split())
        assert flat.count("prices from " + said) == 1, out
        assert "platform.claude.com" not in out, out
        assert "the price table in force (" not in flat, out


def standard_when_needed(monkeypatch, *said):
    left = list(said)

    def fake_input(prompt=""):
        if not left and "needed" in prompt:
            return "m"
        return left.pop(0) if left else ""
    monkeypatch.setattr(builtins, "input", fake_input)


@pytest.mark.parametrize("said, provider", [
    (["2", AZURE, "https://acme.openai.azure.com/openai/v1"], "azure"),
    (["2", OLLAMA], "ollama"),
    (["2", A_URL, "http://127.0.0.1:4000"], "local"),
])
def test_a_provider_with_no_price_table_names_no_other_provider_s_page(
        place, monkeypatch, capsys, said, provider):
    monkeypatch.setattr(doctor, "reach", lambda p: None)
    standard_when_needed(monkeypatch, *said)
    assert agentweft(monkeypatch, "init") == 0
    capsys.readouterr()
    agentweft(monkeypatch, "doctor")
    out = capsys.readouterr().out
    flat = " ".join(out.split())
    assert flat.count("unpriced: no price table for " + provider) == 1, out
    for page in PRICE_PAGES:
        assert page not in out, out
    for beside in ("the price table in force", "an alias is priced",
                   "add the id", "not in the price table", "answers_as"):
        assert beside not in flat, out


def test_azure_on_an_id_openai_lists_is_still_unpriced(place, monkeypatch,
                                                       capsys):
    monkeypatch.setattr(doctor, "reach", lambda p: None)
    left = ["2", AZURE, "https://acme.openai.azure.com/openai/v1"]

    def fake_input(prompt=""):
        if not left and "needed" in prompt:
            return "gpt-6.2-sol"
        return left.pop(0) if left else ""
    monkeypatch.setattr(builtins, "input", fake_input)
    assert agentweft(monkeypatch, "init") == 0
    agentweft(monkeypatch, "doctor")
    out = capsys.readouterr().out
    assert "gpt-6.2-sol" in out, out
    assert "unpriced: no price table for azure" in " ".join(out.split()), out
    for page in PRICE_PAGES:
        assert page not in out, out


@pytest.mark.parametrize("said, name", [
    (["2", AZURE, "https://acme.openai.azure.com/openai/v1", ""], "azure"),
    (["2", OLLAMA, "", ""], "ollama"),
    (["2", VLLM, "", ""], "vllm"),
    (["2", A_URL, "http://127.0.0.1:4000", "", ""], "local"),
    (["", "", "3", "eu-west-1", "dev"], "bedrock"),
])
def test_with_no_default_map_the_standard_model_is_asked_first(
        place, monkeypatch, quiet, said, name):
    left = list(said)
    asked = []

    def fake_input(prompt=""):
        asked.append(prompt)
        if left:
            return left.pop(0)
        return "m" if "standard" in prompt else ""
    monkeypatch.setattr(builtins, "input", fake_input)
    assert agentweft(monkeypatch, "init") == 0
    assert [a for a in asked if " model" in a] == STANDARD_FIRST, asked
    block = written()["connectors"][name]
    assert block["models"] == {"standard": {"model": "m"}}
    assert connectors.check_file(written()) == []


def test_the_tiers_asked_after_standard_are_written_in_tier_order(
        place, monkeypatch, quiet):
    answering(monkeypatch, "2", OLLAMA, "", "", "m", "l", "", "f")
    assert agentweft(monkeypatch, "init") == 0
    models = written()["connectors"]["ollama"]["models"]
    assert list(models) == ["light", "standard", "frontier"]
    assert models == {"light": {"model": "l"}, "standard": {"model": "m"},
                      "frontier": {"model": "f"}}


def test_the_adapters_declare_the_kinds_init_reads():
    assert (cli_provider.CliProvider.kind,
            cli_provider.CliProvider.plain) == ("runner", "Claude Code")
    assert [k for k, _ in cli_provider.CliProvider.model_routes[:3]] == [
        "anthropic", "gateway", "bedrock"]
    assert (api_provider.ApiProvider.kind, api_provider.ApiProvider.plain,
            api_provider.ApiProvider.wire) == (
        "api", "Anthropic Messages API", "anthropic-messages")
    assert api_provider.ApiProvider.providers[0] == (
        "anthropic", "Anthropic", "https://api.anthropic.com", True)
    assert not getattr(fake_provider.FakeProvider, "kind", None)


def test_init_names_no_adapter_in_its_code():
    text = (REPO / "agentweft" / "runner" / "init.py").read_text(
        encoding="utf-8")
    for name in connectors.ADAPTERS:
        assert '"' + name + '"' not in text, name
    assert "WORDS" not in text
