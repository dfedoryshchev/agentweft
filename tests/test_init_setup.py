"""`agentweft init`'s questions: how agentweft talks to the model, where it
connects, how it signs in, and a model per tier when the adapter has none of
its own; what it writes passes the connectors schema."""
import builtins
import sys

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft import tiers
from agentweft.providers import base, connectors
from agentweft.runner import doctor, init

from test_init import agentweft, an_earlier_file, connectors_file, place  # noqa: F401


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


CLAUDE_CODE = "Claude Code CLI"
MESSAGES = "Messages API"


def test_the_first_question_is_how_agentweft_talks_to_the_model(
        place, monkeypatch, capsys, quiet):
    asked = answering(monkeypatch, "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    assert asked == ["[" + CLAUDE_CODE + "]: ", "[Anthropic]: ", "[login]: "]
    [(q1, how), (q2, where), (q3, signs)] = blocks(capsys.readouterr().out)
    assert q1 == "how agentweft talks to the model"
    assert how[0].startswith("  1. " + CLAUDE_CODE + " (default): ")
    assert how[1].startswith("  2. " + MESSAGES + ": ")
    assert how[-1].startswith("  3. custom: ")
    assert q2 == "where it connects"
    assert q3 == "how it signs in"
    assert written() == {"version": 1, "select": {"default": "claude-sub"}}


def test_every_question_marks_its_default_and_no_line_has_two_colons(
        place, monkeypatch, capsys, quiet):
    answering(monkeypatch, "2", "2", "https://gw.example/v1", "", "", "", "",
              "", "")
    assert agentweft(monkeypatch, "init") == 0
    got = blocks(capsys.readouterr().out)
    assert len(got) == 3, got
    for question, opts in got:
        assert opts[0].split(":", 1)[0].endswith("(default)"), opts
        assert sum("(default)" in o for o in opts) == 1, opts
        for line in opts:
            assert line.count(": ") <= 1, line


def test_a_free_text_question_marks_its_default(place, monkeypatch, quiet):
    asked = answering(monkeypatch, "2", "3", "", "", "", "m-standard", "",
                      "")
    assert agentweft(monkeypatch, "init") == 0
    texts = [a for a in asked if not a.startswith("[")]
    assert texts, asked
    for prompt in texts:
        assert "(default" in prompt or "(needed" in prompt, prompt


@pytest.mark.parametrize("said, offered", [
    (["", "1"], ["login", "key"]),
    (["", "2", "https://gw.example/v1"], ["key"]),
    (["", "3", "", ""], ["cloud-chain"]),
    (["2", "1"], ["key"]),
    (["2", "2", "https://gw.example/v1"], ["key", "none"]),
    (["2", "3", ""], ["none", "key"]),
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
    answering(monkeypatch, "", "2", "https://gw.example/v1", "keyring")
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
    asked = answering(monkeypatch, "", "3", "", "")
    assert agentweft(monkeypatch, "init") == 0
    assert "[cloud-chain]: " not in asked
    assert written()["connectors"]["bedrock"]["auth"] == {
        "kind": "cloud-chain", "cloud": "aws"}


def test_the_cli_asks_no_model(place, monkeypatch, quiet):
    asked = answering(monkeypatch, "", "2", "https://gw.example/v1", "")
    assert agentweft(monkeypatch, "init") == 0
    assert not any(" model (" in a for a in asked), asked
    assert "models" not in written()["connectors"]["gateway"]


def test_a_key_the_cli_hands_a_gateway_goes_as_a_bearer_token(
        place, monkeypatch, quiet):
    answering(monkeypatch, "", "2", "https://gw.example/v1", "")
    assert agentweft(monkeypatch, "init") == 0
    data = written()
    auth = data["connectors"]["gateway"]["auth"]
    assert (auth["kind"], auth["scheme"]) == ("key", connectors.BEARER)
    assert connectors.check_file(data) == []


def test_the_messages_api_asks_a_model_per_tier_with_the_shipped_defaults(
        place, monkeypatch, quiet):
    asked = answering(monkeypatch, "2", "1", "", "", "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    tiered = [a for a in asked if " model (" in a]
    assert len(tiered) == 4
    shipped = tiers.load()["connectors"]["claude-sub"]["models"]
    for tier, prompt in zip(("light", "standard", "strong", "frontier"),
                            tiered):
        assert tier in prompt and shipped[tier]["model"] in prompt
    block = written()["connectors"]["anthropic-messages"]
    assert block["models"] == shipped
    assert block["auth"]["kind"] == "key"
    assert block["auth"]["file"].endswith("anthropic-messages-key")


def test_a_local_server_needs_a_standard_model_and_leaves_the_rest_unmapped(
        place, monkeypatch, capsys, quiet):
    asked = answering(monkeypatch, "2", "3", "", "", "", "", "my-model", "",
                      "")
    assert agentweft(monkeypatch, "init") == 0
    assert [a for a in asked if "standard" in a][0] == \
        [a for a in asked if "standard" in a][1]
    block = written()["connectors"]["local"]
    assert block["endpoint"] == {"kind": "local",
                                 "base_url": "http://127.0.0.1:8080"}
    assert block["auth"] == {"kind": "none"}
    assert block["models"] == {"standard": {"model": "my-model"}}


def test_a_gateway_url_is_needed_and_one_with_no_host_is_asked_again(
        place, monkeypatch, capsys, quiet):
    asked = answering(monkeypatch, "", "2", "", "not a url",
                      "https://gw.example/v1", "")
    assert agentweft(monkeypatch, "init") == 0
    urls = [a for a in asked if "URL" in a]
    assert len(urls) == 3
    assert written()["connectors"]["gateway"]["endpoint"] == {
        "kind": "gateway", "base_url": "https://gw.example/v1"}


def test_bedrock_asks_a_region_and_a_profile_each_with_a_default(
        place, monkeypatch, quiet):
    answering(monkeypatch, "", "3", "", "dev")
    assert agentweft(monkeypatch, "init") == 0
    block = written()["connectors"]["bedrock"]
    assert block["endpoint"] == {"kind": "bedrock", "region": "us-east-1"}
    assert block["auth"] == {"kind": "cloud-chain", "cloud": "aws",
                             "profile": "dev"}


PATHS = [
    ["", "", ""],
    ["", "", "2"],
    ["", "2", "https://gw.example/v1", ""],
    ["", "2", "https://gw.example/v1", "~/keys/gw"],
    ["", "3", "", ""],
    ["", "3", "eu-west-1", "dev"],
    ["2", "1", "", "", "", "", ""],
    ["2", "2", "https://gw.example/v1", "2", "", "", "", ""],
    ["2", "2", "http://127.0.0.1:4000", "", "", "", "", "", ""],
    ["2", "3", "", "", "", "m", "", ""],
    ["2", "3", "", "2", "", "", "m", "m2", "m3"],
]


@pytest.mark.parametrize("said", PATHS)
def test_whatever_init_writes_passes_the_connectors_schema(
        place, monkeypatch, quiet, said):
    left = list(said)

    def fake_input(prompt=""):
        return left.pop(0) if left else ""
    monkeypatch.setattr(builtins, "input", fake_input)
    assert agentweft(monkeypatch, "init") == 0
    data = written()
    assert connectors.check_file(data) == []
    assert connectors.operator() == data


class Acme(base.Provider):
    name = "acme"
    adapter = "acme"
    plain = "Acme wire"
    endpoints = ("local",)
    auth_kinds = ("none",)
    needs_model = True
    first_party = ()

    @classmethod
    def capabilities(cls):
        return {"edits_files": False, "grants": "none", "sessions": "none",
                "effort": False, "usage": "none", "cost": "unknown",
                "served_model": "none"}


def test_an_installed_adapter_is_offered_and_its_own_choices_asked(
        place, monkeypatch, capsys, quiet):
    monkeypatch.setitem(connectors.ADAPTERS, "acme", Acme)
    monkeypatch.setitem(base.registry, "acme", Acme)
    monkeypatch.setattr(init, "plugged_adapters", lambda: [("acme", Acme)])
    asked = answering(monkeypatch, "3", "", "", "acme-small", "", "")
    assert agentweft(monkeypatch, "init") == 0
    out = capsys.readouterr().out
    how = blocks(out)[0][1]
    assert how[2].startswith("  3. Acme wire: ")
    assert how[3].startswith("  4. custom: ")
    assert "[Anthropic]: " not in asked
    data = written()
    block = data["connectors"]["local"]
    assert block["adapter"] == "acme"
    assert block["auth"] == {"kind": "none"}
    assert block["models"] == {"standard": {"model": "acme-small"}}
    assert connectors.check_file(data) == []


class Nowhere(Acme):
    name = adapter = "nowhere"
    plain = "Nowhere wire"
    endpoints = ()


def test_an_installed_adapter_with_no_endpoint_kind_is_left_out_saying_why(
        place, monkeypatch, capsys, quiet):
    monkeypatch.setattr(init, "plugged_adapters",
                        lambda: [("nowhere", Nowhere)])
    asked = answering(monkeypatch, "", "", "")
    assert agentweft(monkeypatch, "init") == 0
    out = capsys.readouterr().out
    assert "Nowhere wire" not in blocks(out)[0][1][-2]
    assert init.NO_ENDPOINT.format(adapter="Nowhere wire") in out
    assert asked[0] == "[" + CLAUDE_CODE + "]: "
    assert written() == {"version": 1, "select": {"default": "claude-sub"}}


AGAIN = ["  1. keep as is (default)",
         "  2. set up again: ",
         "  3. custom: "]


def test_the_re_init_menu_is_keep_set_up_again_or_custom(
        place, monkeypatch, capsys, quiet):
    an_earlier_file()
    asked = answering(monkeypatch, "2", "", "", "2")
    assert agentweft(monkeypatch, "init") == 0
    assert asked == ["[keep as is]: ", "[" + CLAUDE_CODE + "]: ",
                     "[Anthropic]: ", "[login]: "]
    [(q, opts)] = blocks(capsys.readouterr().out)[:1]
    assert "leaves or writes" not in q
    for line, start in zip(opts, AGAIN):
        assert line.startswith(start), (line, start)
    assert written() == {"version": 1, "select": {"default": "claude-api"}}
    assert connectors_file().with_name("connectors.yml.old").is_file()


def test_yes_takes_every_default(place, monkeypatch, quiet):
    asked = answering(monkeypatch)
    assert agentweft(monkeypatch, "init", "--yes") == 0
    assert asked == []
    assert written() == {"version": 1, "select": {"default": "claude-sub"}}


@pytest.mark.parametrize("stop", [KeyboardInterrupt, EOFError])
@pytest.mark.parametrize("before", [["2"], ["2", "3"], ["2", "3", ""],
                                    ["", "2"], ["", "3", ""]])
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
