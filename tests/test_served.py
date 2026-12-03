"""which model answered a call, against the one it asked for: the adapter's
half of the served-model check (`providers/served.py`).

the transcript records below keep the fields the cli writes, in the shape of
recorded sessions with the model ids replaced: an assistant record's
`requestedModel` beside its `message.model`, a `system` record's `subtype`,
the cli's own `<synthetic>` record for an api error (`isApiErrorMessage`),
and a record of an older cli that wrote no `requestedModel`.
"""
import json

import pytest

from agentweft import providers
from agentweft.providers import cli_provider, schema, served
from agentweft.providers.api_provider import ApiProvider
from agentweft.providers.base import Reply


def turn(asked, answered, mid):
    out = {"type": "assistant", "isSidechain": False,
           "message": {"id": mid, "model": answered, "usage": {}}}
    if asked is not None:
        out["requestedModel"] = asked
    return out


NOTICE = {"type": "system", "subtype": "informational", "level": "notice",
          "content": "the safeguards stopped the response above"}
FELL = {"type": "system", "subtype": "model_refusal_fallback",
        "level": "warning", "content": "switched to another model"}
SYNTHETIC = {"type": "assistant", "isSidechain": False,
             "isApiErrorMessage": True,
             "message": {"id": "s", "model": "<synthetic>", "usage": {}}}

# a session the cli switched models in: the message asked of the big model
# answered by another, written as several records of one message, the
# fallback record, then the turns the cli asked of the other model itself
SWITCHED = ([NOTICE] + [turn("m-big-2", "m-big-1", "a")] * 3 + [FELL]
            + [turn("m-big-1", "m-big-1", "b")] * 2)
# the same page with the fallback record taken out: what a route that swaps
# the model writes, which no record on this machine shows yet
SWAPPED = [r for r in SWITCHED if r is not FELL]


def cli(**opts):
    return cli_provider.CliProvider(**opts)


def test_a_recorded_switch_is_one_provider_fallback_pair():
    p = cli(model="m-big-2")
    said = p.served(Reply("ok"), SWITCHED)
    assert said == [
        {"asked": "m-big-2", "answered_by": "m-big-1",
         "kind": served.FELL},
        {"asked": "m-big-1", "answered_by": "m-big-1",
         "kind": served.SAME}]


def test_the_same_page_with_no_fallback_record_is_a_route_swap():
    said = cli(model="m-big-2").served(Reply("ok"), SWAPPED)
    assert said[0] == {"asked": "m-big-2", "answered_by": "m-big-1",
                       "kind": served.ROUTE}
    assert served.mismatched(said) == [said[0]]


def test_a_session_answered_by_the_model_it_asked_has_no_mismatch():
    records = [turn("m-big-2", "m-big-2", "a"),
               turn("m-big-2", "m-big-2", "a"),
               turn("m-big-2", "m-big-2", "b")]
    said = cli(model="m-big-2").served(Reply("ok"), records)
    assert said == [{"asked": "m-big-2", "answered_by": "m-big-2",
                     "kind": served.SAME}]
    assert served.mismatched(said) == []


def test_the_clis_own_error_record_is_no_model_answering():
    records = [turn("m-big-2", "m-big-2", "a"), SYNTHETIC]
    assert served.pairs_of(records) == [("m-big-2", "m-big-2")]


def test_a_turn_with_no_ask_is_held_to_the_steps_model():
    records = [turn(None, "m-big-2", "a"), turn(None, "m-small-1", "b")]
    said = cli(model="m-big-2").served(Reply("ok"), records)
    assert [s["kind"] for s in said] == [served.SAME, served.UNASKED]


def test_with_nothing_asked_and_nothing_mapped_an_unasked_answer_is_not_judged():
    said = cli().served(Reply("ok"), [turn(None, "m-big-2", "a")])
    assert said == [{"asked": None, "answered_by": "m-big-2", "kind": None}]
    assert served.mismatched(said) == []


def test_no_transcript_reads_the_models_the_reply_names():
    said = cli(model="m-big-2").served(Reply("ok", model="m-big-1, m-big-2"))
    assert said == [{"asked": None, "answered_by": "m-big-1",
                     "kind": served.UNASKED},
                    {"asked": "m-big-2", "answered_by": "m-big-2",
                     "kind": served.SAME}]


def test_no_transcript_and_another_model_alone_is_a_route_swap():
    said = cli(model="m-big-2").served(Reply("ok", model="m-big-1"))
    assert said == [{"asked": "m-big-2", "answered_by": "m-big-1",
                     "kind": served.ROUTE}]


def test_no_transcript_and_no_model_named_says_nothing():
    assert cli(model="m-big-2").served(Reply("ok")) == []


def test_an_adapter_that_names_no_answering_model_says_so():
    from agentweft.providers.fake_provider import FakeProvider

    assert FakeProvider(reply="ok").served(Reply("ok")) is None
    assert FakeProvider.capabilities()["served_model"] == "none"


def test_the_http_adapter_pairs_its_body_model_with_the_reply_model():
    p = ApiProvider(model="m-big-2")
    assert p.served(Reply("ok", model="m-big-1")) == [
        {"asked": "m-big-2", "answered_by": "m-big-1", "kind": served.ROUTE}]
    assert p.served(Reply("ok", model="m-big-2"))[0]["kind"] == served.SAME
    assert p.served(Reply("ok")) == []


# asked, answered, whether the two are the same model. every reader of a
# model id answers by this one list
SHAPES = [
    ("m-big-2", "m-big-2", True),
    ("m-big-2", "m-big-1", False),
    ("M-Big-2", "m-big-2", True),
    # an undated id answered by its dated snapshot
    ("m-big-2", "m-big-2-20260101", True),
    # one snapshot is not another
    ("m-big-2-20260101", "m-big-2-20260202", False),
    ("m-big-2-20260101", "m-big-2", False),
    # a shorter id is not a family
    ("m-big", "m-big-2", False),
    ("m-big-2", "m-big-20", False),
    ("m-big-2", "m-big-2-1", False),
    # route id schemes: a region and a vendor in front, a version behind,
    # a snapshot after an @
    ("us.vendor.m-big-2-v1:0", "m-big-2", True),
    ("vendor.m-big-2", "m-big-2", True),
    ("global.vendor.m-big-2-20260101-v1:0", "m-big-2-20260101", True),
    ("m-big-2@20260101", "m-big-2-20260101", True),
    ("us.vendor.m-big-2-v1:0", "m-big-1", False),
    # a dot inside a model's own name is not a prefix
    ("m-4.1", "m-4.1", True),
    ("m-4.1", "1", False),
    # a context-window suffix asks for the same model
    ("m-big-2[1m]", "m-big-2", True),
    ("", "m-big-2", False),
    ("m-big-2", "", False),
    (None, "m-big-2", False),
]


@pytest.mark.parametrize("asked,answered,same", SHAPES)
def test_the_shape_list(asked, answered, same):
    assert served.same(asked, answered) is same


ALIASES = [
    ("opus", "claude-opus-5-5", True),
    ("opus", "claude-opus-4-8", True),
    ("opus", "claude-sonnet-5-5", False),
    ("best", "claude-opus-5-5", True),
    ("sonnet", "claude-sonnet-5-5", True),
    ("haiku", "claude-haiku-5-5", True),
    ("fable", "claude-fable-5-1", True),
    ("opusplan", "claude-sonnet-5-5", True),
    ("opusplan", "claude-haiku-5-5", False),
    ("opus[1m]", "claude-opus-5-5", True),
    ("OPUS", "claude-opus-5-5", True),
    # `default` is the account's default, which names no family
    ("default", "claude-opus-5-5", False),
    ("opus", "us.anthropic.claude-opus-5-5-v1:0", True),
]


@pytest.mark.parametrize("asked,answered,same", ALIASES)
def test_the_cli_adapter_resolves_its_own_aliases(asked, answered, same):
    said = cli(model=asked).served(Reply("ok"), [turn(asked, answered, "a")])
    assert (said[0]["kind"] == served.SAME) is same


def operator_file(tmp_path, monkeypatch, connectors):
    import yaml

    path = tmp_path / "connectors.yml"
    path.write_text(yaml.safe_dump({"version": 1, "connectors": connectors}),
                    encoding="utf-8")
    monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))


@pytest.fixture
def connector_step(tmp_path, monkeypatch):
    def build(models, tier, auth=None):
        operator_file(tmp_path, monkeypatch, {"gw": {
            "adapter": "claude-cli",
            "endpoint": {"kind": "anthropic"},
            "auth": auth or {"kind": "login"},
            "models": models}})
        return providers.build("gw", tier=tier, where=str(tmp_path))
    return build


def test_an_alias_the_route_pins_is_held_to_the_pinned_id(connector_step):
    p = connector_step({"strong": {"model": "gw-big"}}, "strong")
    assert p.served(Reply("ok"), [turn("opus", "gw-big", "a")])[0][
        "kind"] == served.SAME
    assert p.served(Reply("ok"), [turn("opus", "claude-opus-5-5", "a")])[0][
        "kind"] == served.ROUTE


def test_answers_as_is_a_key_of_a_tiers_entry():
    rung = {"model": "us.vendor.m-big-2-v1:0", "answers_as": "m-big-2"}
    node = schema.SCHEMA["$defs"]["rung"]
    assert schema.check(rung, node) == []
    assert schema.check(dict(rung, answers_as=["m-big-2", "m-big-3"]),
                        node) == []
    assert schema.check(dict(rung, answers_as=""), node)
    assert schema.check(dict(rung, answers_as=[]), node)


def test_what_the_route_answers_as_is_the_model_asked(connector_step):
    p = connector_step({"strong": {"model": "us.vendor.m-big-2-v1:0",
                                   "answers_as": "gw-name-2"}}, "strong")
    records = [turn("us.vendor.m-big-2-v1:0", "gw-name-2", "a")]
    assert p.served(Reply("ok"), records)[0]["kind"] == served.SAME
    records = [turn("us.vendor.m-big-2-v1:0", "gw-name-3", "a")]
    assert p.served(Reply("ok"), records)[0]["kind"] == served.ROUTE


def test_an_unasked_answer_the_route_maps_is_no_mismatch(connector_step):
    p = connector_step({"light": {"model": "m-small-1"},
                        "strong": {"model": "m-big-2"}}, "strong")
    records = [turn("m-big-2", "m-big-2", "a"), turn(None, "m-small-1", "b"),
               turn(None, "m-other-1", "c")]
    kinds = [s["kind"] for s in p.served(Reply("ok"), records)]
    assert kinds == [served.SAME, served.SAME, served.UNASKED]


FAMILIES = ("ANTHROPIC_DEFAULT_HAIKU_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL",
            "ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_FABLE_MODEL")


def overlay(p):
    argv, _ = p.argv("x")
    return json.loads(argv[argv.index("--settings") + 1])["env"]


def test_a_mapped_route_pins_every_model_name_the_cli_reads(monkeypatch,
                                                           connector_step):
    monkeypatch.setenv("ANTHROPIC_DEFAULT_OPUS_MODEL", "from-the-shell")
    monkeypatch.setenv("CLAUDE_CODE_SUBAGENT_MODEL", "from-the-shell")
    p = connector_step({"light": {"model": "m-small-1"},
                        "standard": {"model": "m-mid-1"},
                        "strong": {"model": "m-big-2"}}, "standard")
    pinned = {"ANTHROPIC_MODEL": "m-mid-1",
              "ANTHROPIC_DEFAULT_MODEL": "m-mid-1",
              "ANTHROPIC_DEFAULT_HAIKU_MODEL": "m-small-1",
              "ANTHROPIC_SMALL_FAST_MODEL": "m-small-1",
              "ANTHROPIC_DEFAULT_SONNET_MODEL": "m-mid-1",
              "ANTHROPIC_DEFAULT_OPUS_MODEL": "m-big-2",
              "ANTHROPIC_DEFAULT_FABLE_MODEL": "m-mid-1",
              "CLAUDE_CODE_SUBAGENT_MODEL": "m-mid-1",
              "CLAUDE_CODE_AUTO_MODE_MODEL": "m-small-1"}
    assert p.pins() == pinned
    env = p.child_env()
    assert {k: env[k] for k in pinned} == pinned
    said = overlay(p)
    assert {k: said[k] for k in pinned} == pinned


def test_a_route_with_no_model_map_pins_nothing():
    p = providers.build("claude-sub", where=None)
    assert p.pins() == {}
    assert not set(FAMILIES) & set(overlay(p))


def test_a_step_on_no_connector_pins_nothing():
    assert cli(model="m-big-2").pins() == {}


def answer(model):
    return (0, json.dumps({"result": "ok", "is_error": False, "num_turns": 1,
                           "usage": {"output_tokens": 1},
                           "modelUsage": {model: {}}}).encode("utf-8"), b"")


def test_the_probe_asks_each_mapped_tier_once_and_pairs_the_answer(
        fake_cli, connector_step):
    connector_step({"light": {"model": "m-small-1"},
                    "strong": {"model": "m-big-2"}}, "strong")
    fake = fake_cli(answer("m-small-1"), answer("gw-other"))
    said = served.probe("gw")
    assert [(r["tier"], r["asked"], r["answered_by"], r["kind"])
            for r in said] == [
        ("light", "m-small-1", "m-small-1", served.SAME),
        ("strong", "m-big-2", "gw-other", served.ROUTE)]
    assert [c["argv"][c["argv"].index("--model") + 1]
            for c in fake.calls] == ["m-small-1", "m-big-2"]


def test_the_probe_asks_each_marked_rung_of_a_ladder_once(
        fake_cli, connector_step):
    connector_step([{"name": "small", "model": "m-small-1", "tier": "light"},
                    {"name": "mid", "model": "m-mid-1"},
                    {"name": "big", "model": "m-big-2", "tier": "strong"}],
                   "strong")
    fake = fake_cli(answer("m-small-1"), answer("m-big-2"))
    said = served.probe("gw")
    assert [(r["tier"], r["asked"], r["answered_by"], r["kind"])
            for r in said] == [
        ("light", "m-small-1", "m-small-1", served.SAME),
        ("strong", "m-big-2", "m-big-2", served.SAME)]
    assert [c["argv"][c["argv"].index("--model") + 1]
            for c in fake.calls] == ["m-small-1", "m-big-2"]


def test_the_probe_of_a_connector_with_no_map_asks_once(fake_cli):
    fake = fake_cli(answer("m-big-2"))
    said = served.probe("own", connectors={"own": {
        "adapter": "claude-cli", "endpoint": {"kind": "anthropic"},
        "auth": {"kind": "login"}}})
    assert [(r["tier"], r["asked"], r["answered_by"]) for r in said] == [
        (None, None, "m-big-2")]
    assert len(fake.calls) == 1


def test_the_probe_of_a_built_in_says_the_shipped_rungs_were_not_asked(
        fake_cli):
    fake = fake_cli(answer("m-big-2"))
    said = served.probe("claude-sub")
    [call] = [r for r in said if r["answered_by"]]
    assert (call["tier"], call["asked"]) == (None, None)
    [note] = [r for r in said if not r["answered_by"]]
    assert note["kind"] is None and note["asked"] is None
    assert "light, standard, strong, frontier" in note["detail"]
    assert "not asked" in note["detail"] and "every=True" in note["detail"]
    assert len(fake.calls) == 1


def test_the_probe_asks_each_shipped_rung_when_asked_to(fake_cli):
    from agentweft.providers import connectors

    tiers = ("light", "standard", "strong", "frontier")
    ids = [connectors.shipped("claude-sub")[t]["model"] for t in tiers]
    fake = fake_cli(*[answer(m) for m in ids])
    said = served.probe("claude-sub", every=True)
    assert [(r["tier"], r["asked"], r["kind"]) for r in said] == [
        (t, m, served.SAME) for t, m in zip(tiers, ids)]
    assert [c["argv"][c["argv"].index("--model") + 1]
            for c in fake.calls] == ids


def test_a_partial_map_on_a_built_in_says_the_shipped_rungs_it_leaves(
        fake_cli):
    from agentweft.providers import connectors

    own = {"claude-sub": {"models": {"strong": {"model": "m-big-2"}}}}
    fake = fake_cli(answer("m-big-2"))
    said = served.probe("claude-sub", connectors=own)
    [call] = [r for r in said if r["answered_by"]]
    assert (call["tier"], call["asked"]) == ("strong", "m-big-2")
    [note] = [r for r in said if not r["answered_by"]]
    assert "light, standard, frontier" in note["detail"]
    assert "strong" not in note["detail"]
    assert len(fake.calls) == 1

    ids = {t: connectors.shipped("claude-sub")[t]["model"]
           for t in ("light", "standard", "frontier")}
    fake = fake_cli(answer(ids["light"]), answer(ids["standard"]),
                    answer("m-big-2"), answer(ids["frontier"]))
    said = served.probe("claude-sub", connectors=own, every=True)
    assert [(r["tier"], r["asked"]) for r in said] == [
        ("light", ids["light"]), ("standard", ids["standard"]),
        ("strong", "m-big-2"), ("frontier", ids["frontier"])]


def test_the_probe_says_why_a_call_failed(fake_cli):
    fake_cli((1, b"", b"boom"))
    said = served.probe("claude-sub")[0]
    assert said["answered_by"] is None and "boom" in said["detail"]


def test_the_probe_refuses_a_login_the_cli_does_not_use(fake_cli):
    fake = fake_cli(answer("m-big-2"))
    fake.auth = (0, b'{"loggedIn": true, "authMethod": "api_key"}\n', b"")
    said = served.probe("claude-sub")[0]
    assert said["answered_by"] is None and "api_key" in said["detail"]
    assert fake.calls == []
