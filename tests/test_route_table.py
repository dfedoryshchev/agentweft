"""every spelling a call's route can take, read by the one function that
decides it (`providers/route.py`), and every reader of a route held to it."""
import json
import sys

import pytest
import yaml

sys.path.insert(0, ".")
from agentweft.flow import spec
from agentweft.providers import connectors
from agentweft.providers import route as routing

STUB = {"adapter": "stub", "auth": {"kind": "none"},
        "models": {"light": {"model": "m-light"},
                   "strong": {"model": "m-strong", "effort": "high",
                              "efforts": ["low", "medium", "high"]}}}
MAP = {"connectors": {"claude-sub": {"models": {"strong": {
    "model": "claude-opus-4-7"}}}}}
DEFAULT = {"select": {"default": "claude-sub"}}
FILES = {"none": None, "map": MAP, "default": DEFAULT}
CLI = {"provider": "cli", "command": "claude"}
SMALL = dict(CLI, model="m-small")
SHIPPED = "shipped"

# (its number in the table of spellings, what is written, what the route is)
SPELLINGS = [
    (1, {}, dict(connector=None, model=None, auth="inherit")),
    (2, {"step": {"tier": "strong"}}, dict(refused="tier-unserved")),
    (3, {"flow": {"tiers": {"worker": "strong"}}},
     dict(refused="tier-unserved")),
    (4, {"chosen": {"worker": "strong"}}, dict(refused="tier-unserved")),
    (5, {"chosen": {"worker": "m-id"}},
     dict(connector=None, model="m-id", model_from="run (pinned id)")),
    (6, {"chosen": {"worker": "high"}, "env": {"MODEL_HIGH": "big-id"}},
     dict(connector=None, model="big-id", model_from="environment")),
    (7, {"step": {"tier": "strong"}, "env": {"AGENTWEFT_PROVIDER":
                                            "claude-sub"}},
     dict(connector="claude-sub", connector_from="environment",
          model=SHIPPED, model_from="shipped map", auth="login")),
    (8, {"flow": {"provider": {"provider": "nope"}}},
     dict(refused="unknown-provider")),
    (9, {"flow": {"provider": CLI}},
     dict(connector=None, connector_from="flow (inline block)", model=None)),
    (10, {"flow": {"provider": CLI}, "step": {"tier": "strong"}},
     dict(refused="tier-unserved")),
    (11, {"flow": {"provider": SMALL}},
     dict(connector=None, model="m-small", model_from="block")),
    (12, {"flow": {"provider": SMALL}, "step": {"tier": "strong"},
          "env": {"EFFORT_STRONG": "high"}},
     dict(connector=None, model="m-small", model_from="block",
          effort="high", effort_from="environment")),
    (13, {"flow": {"provider": SMALL}, "chosen": {"worker": "strong"}},
     dict(refused="tier-unserved")),
    (14, {"flow": {"provider": SMALL},
          "step": {"tier": "strong", "provider": CLI}},
     dict(refused="tier-unserved")),
    (15, {"flow": {"provider": {"provider": "claude-sub"}}},
     dict(connector="claude-sub", model=None, auth="login",
          connector_from="flow (inline block over claude-sub)")),
    (16, {"flow": {"provider": {"provider": "claude-sub"}},
          "step": {"tier": "strong"}},
     dict(connector="claude-sub", model=SHIPPED, model_from="shipped map")),
    (17, {"flow": {"provider": {"provider": "claude-sub", "model": "m-x"}},
          "step": {"tier": "strong"}},
     dict(connector="claude-sub", model="m-x", model_from="block",
          auth="login")),
    (18, {"flow": {"provider": "stub"}},
     dict(connector="stub", connector_from="flow", model=None, auth="none")),
    (19, {"flow": {"provider": "claude-sub"}, "step": {"tier": "strong"}},
     dict(connector="claude-sub", model=SHIPPED, priced=True)),
    (20, {"flow": {"provider": "claude-sub"}, "step": {"tier": "strong"},
          "file": "map"},
     dict(connector="claude-sub", model="claude-opus-4-7",
          model_from="operator map", priced=True)),
    (21, {"flow": {"provider": "s1"}, "step": {"tier": "standard"},
          "file": {"connectors": {"s1": STUB}}},
     dict(refused="tier-unmapped")),
    (22, {"flow": {"provider": "nope"}}, dict(refused="unknown-connector")),
    (23, {"file": "default"},
     dict(connector="claude-sub", connector_from="operator rule (default)")),
    (24, {"flow": {"provider": {"provider": "fake"}},
          "file": {"select": {"roles": {"worker": "stub"}}}},
     dict(connector="stub", connector_from="operator rule (role)")),
    (25, {"run": "stub", "flow": {"provider": SMALL}},
     dict(connector="stub", connector_from="run", model=None)),
    (26, {"per": {"worker": "stub"}},
     dict(connector="stub", connector_from="run")),
    (27, {"flow": {"provider": "claude-sub", "retro": True},
          "chosen": {"retro": "strong"}, "call": "retro.md"},
     dict(connector="claude-sub", tier="strong", model=SHIPPED)),
    (28, {"flow": {"provider": "s1"}, "chosen": {"worker": "strong"},
          "efforts": {"worker": "max"},
          "file": {"connectors": {"s1": STUB}}},
     dict(refused="effort-not-taken")),
]


def shipped_strong():
    return connectors.shipped("claude-sub")["strong"]["model"]


def placed(tmp_path, monkeypatch, said):
    """sets the environment and the operator's file a spelling names."""
    for name, value in (said.get("env") or {}).items():
        monkeypatch.setenv(name, value)
    body = said.get("file")
    body = FILES.get(body, body) if isinstance(body, str) else body
    if body is not None:
        path = tmp_path / "op" / "connectors.yml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(dict({"version": 1}, **body)),
                        encoding="utf-8")
        monkeypatch.setenv("AGENTWEFT_CONNECTORS", str(path))


def flow_of(said):
    step = dict({"role": "worker", "prompt": "worker.md"},
                **(said.get("step") or {}))
    return spec.load(dict({"name": "f", "steps": [step]},
                          **(said.get("flow") or {})))


def asks(fm, said):
    """-> {step id: Ask} for every call of a run of `fm` with the flags the
    spelling names."""
    from agentweft.runner import selection

    return dict((sid, a) for sid, a in selection.asks(
        fm, said.get("chosen"), said.get("efforts"), said.get("run"),
        said.get("per") or {}))


def routed(tmp_path, monkeypatch, said):
    placed(tmp_path, monkeypatch, said)
    fm = flow_of(said)
    world = routing.world()
    got = asks(fm, said)
    return routing.route(got[said.get("call") or "worker.md"], world)


def held(r, want):
    if "refused" in want:
        assert [code for code, _ in r.refused][:1] == [want["refused"]], \
            r.refused
        return
    assert r.refused == []
    for key, value in want.items():
        if key == "priced":
            assert isinstance(r.price, dict)
            continue
        if value == SHIPPED:
            value = shipped_strong()
        assert getattr(r, key) == value, (key, r.entry())


@pytest.mark.parametrize("case,said,want", SPELLINGS,
                         ids=[str(s[0]) for s in SPELLINGS])
def test_each_spelling_routes_as_the_table_says(tmp_path, monkeypatch, case,
                                                said, want):
    r = routed(tmp_path, monkeypatch, said)
    json.dumps(r.entry())
    held(r, want)


TIER_SOURCES = {"none": {}, "step": {"step": {"tier": "strong"}},
                "flow": {"flow": {"tiers": {"worker": "strong"}}},
                "run": {"chosen": {"worker": "strong"}},
                "pinned": {"chosen": {"worker": "claude-opus-4-7"}}}
CODES = (routing.UNKNOWN_CONNECTOR, routing.UNKNOWN_PROVIDER,
         routing.INLINE_CREDENTIAL, routing.TIER_UNSERVED,
         routing.TIER_UNMAPPED, routing.EFFORT_NOT_TAKEN,
         routing.ENV_NAMES_MODEL)


def crossed(said, source, file):
    """-> the spelling `said` with its tier asked from `source` and the
    operator's file `file`, everything else as written."""
    out = dict(said, file=file if file != "none" else said.get("file"))
    step = dict(said.get("step") or {})
    step.pop("tier", None)
    flow = dict(said.get("flow") or {})
    flow.pop("tiers", None)
    chosen = dict((r, v) for r, v in (said.get("chosen") or {}).items()
                  if r != "worker")
    more = TIER_SOURCES[source]
    step.update(more.get("step") or {})
    flow.update(more.get("flow") or {})
    chosen.update(more.get("chosen") or {})
    out.update(step=step, flow=flow, chosen=chosen)
    if file != "none" and isinstance(said.get("file"), dict):
        out["file"] = dict(said["file"], **FILES[file])
    return out


CROSS = [(s[0], source, file) for s in SPELLINGS for source in TIER_SOURCES
         for file in FILES]


@pytest.mark.parametrize("case,source,file", CROSS,
                         ids=["%d-%s-%s" % c for c in CROSS])
def test_every_route_is_json_and_every_refusal_is_typed(
        tmp_path, monkeypatch, case, source, file):
    said = crossed(dict((s[0], s[1]) for s in SPELLINGS)[case], source, file)
    r = routed(tmp_path, monkeypatch, said)
    entry = r.entry()
    assert list(entry) == list(routing.Route.KEYS)
    json.loads(json.dumps(entry))
    assert entry["price"] == "unpriced" or all(
        isinstance(v, str) for v in entry["price"].values())
    for code, text in r.refused:
        assert code in CODES and text
    if not r.refused:
        assert r.model is None or isinstance(r.model, str)
        assert (r.connector is None) == (r.auth == connectors.INHERIT)


def door_of(said):
    """-> (config, tier) a `build` call makes of a spelling, None for one a
    build cannot say: a run's flag, a rule by role or tier, a pinned id, an
    effort asked, a call the runner makes itself."""
    from agentweft.runner import models

    if said.get("run") or said.get("per") or said.get("call") or \
            said.get("efforts"):
        return None
    if isinstance(said.get("file"), dict) and \
            (said["file"].get("select") or {}).get("roles"):
        return None
    fm = flow_of(said)
    step = fm.steps[0]
    asked, source = models.choose(step, fm, said.get("chosen"))
    if source == "run" or (asked and not models.is_tier(asked)):
        return None
    return (step.get("provider") or fm.get("provider") or {}), asked or ""


DOOR = [c for c in CROSS if door_of(crossed(
    dict((s[0], s[1]) for s in SPELLINGS)[c[0]], c[1], c[2])) is not None]


@pytest.mark.parametrize("case,source,file", DOOR,
                         ids=["%d-%s-%s" % c for c in DOOR])
def test_build_is_a_door_onto_the_same_route(tmp_path, monkeypatch, case,
                                             source, file):
    from agentweft import providers

    said = crossed(dict((s[0], s[1]) for s in SPELLINGS)[case], source, file)
    r = routed(tmp_path, monkeypatch, said)
    config, tier = door_of(said)
    refused = [t for code, t in r.refused if code != routing.ENV_NAMES_MODEL]
    if refused:
        with pytest.raises(ValueError) as e:
            providers.build(config, tier=tier)
        assert str(e.value) == refused[0]
        return
    p = providers.build(config, tier=tier)
    assert (p.connector, p.auth) == (r.connector, r.auth)
    if p.chooses_model():
        assert (p.asks_for() or None) == r.model
    if r.effort_from in ("connector", "environment"):
        assert p.own_effort() == r.effort
    if r.connector is not None and not r.refused:
        assert routing.construct(r).opts == p.opts
