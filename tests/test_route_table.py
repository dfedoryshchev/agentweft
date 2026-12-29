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
    (1, {}, dict(connector="claude-sub", connector_from="built-in default",
                 model=None, auth="login")),
    (2, {"step": {"tier": "strong"}},
     dict(connector="claude-sub", model=SHIPPED, model_from="shipped map",
          tier_from="step")),
    (3, {"flow": {"tiers": {"worker": "strong"}}},
     dict(connector="claude-sub", model=SHIPPED, tier_from="flow")),
    (4, {"chosen": {"worker": "strong"}},
     dict(connector="claude-sub", model=SHIPPED, tier_from="run")),
    (5, {"chosen": {"worker": "m-id"}},
     dict(connector="claude-sub", model="m-id",
          model_from="run (pinned id)")),
    (6, {"step": {"tier": "strong"}, "env": {"MODEL_HIGH": "big-id"}},
     dict(refused="env-names-model")),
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
          "env": {"EFFORT": "high", "EFFORT_STRONG": "low"}},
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
    (29, {"flow": {"provider": {"provider": "s1", "effort": "max"}},
          "step": {"tier": "strong"}, "file": {"connectors": {"s1": STUB}}},
     dict(refused="effort-not-taken")),
    (30, {"flow": {"provider": {"provider": "fake"}}, "file": "default"},
     dict(connector=None, connector_from="flow (inline block)",
          auth=connectors.INHERIT)),
    (31, {"flow": {"provider": CLI}, "env": {"MODEL": "m-env",
                                             "MODEL_STRONG": "m-tier",
                                             "EFFORT": "low"}},
     dict(connector=None, model="m-env", model_from="environment",
          effort="low", effort_from="environment")),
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


@pytest.mark.parametrize("case,source,file", CROSS,
                         ids=["%d-%s-%s" % c for c in CROSS])
def test_the_table_is_the_route_and_its_refusals_name_the_step(
        tmp_path, monkeypatch, case, source, file):
    from agentweft.runner import selection

    said = crossed(dict((s[0], s[1]) for s in SPELLINGS)[case], source, file)
    placed(tmp_path, monkeypatch, said)
    fm = flow_of(said)
    world = routing.world()
    want_table, want_bad = [], []
    for sid, a in selection.asks(fm, said.get("chosen"), said.get("efforts"),
                                 said.get("run"), said.get("per") or {}):
        r = routing.route(a, world)
        want_table.append(r.entry())
        want_bad.extend(sid + ": " + text for _, text in r.refused)
    table, bad = selection.resolve(fm, said.get("chosen"),
                                   said.get("efforts"), said.get("run"),
                                   said.get("per") or {})
    assert bad == list(dict.fromkeys(want_bad))
    assert table == want_table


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


# a run


def run_of(tmp_path, monkeypatch, fake_cli, steps, tail, args=(), env=None):
    """-> (exit code, the --model of each call, the table selection.json
    holds by step id, None for no file)."""
    from agentweft.runner import engine

    from test_model_for_role import argv_models
    from test_trace import a_flow, answer, folders

    for name, value in (env or {}).items():
        monkeypatch.setenv(name, value)
    a_flow(tmp_path, monkeypatch, "r", steps, tail=tail, args=list(args))
    cli_ = fake_cli(*[answer("did it\n") for _ in steps])
    code = engine.main()
    runs = folders(tmp_path) if (tmp_path / "runs").exists() else []
    path = runs[0] / "selection.json" if runs else None
    table = None
    if path is not None and path.is_file():
        table = dict((e["step"], e) for e in json.loads(
            path.read_text(encoding="utf-8"))["table"])
    return code, argv_models(cli_.calls), table


ON_SUB = "provider:\n  provider: claude-sub\n"


def test_an_inline_block_naming_a_connector_serves_its_tier_on_it(
        tmp_path, monkeypatch, fake_cli):
    code, models, table = run_of(tmp_path, monkeypatch, fake_cli,
                                 ["worker\ntier: strong"], ON_SUB)
    assert (code, models) == (0, [shipped_strong()])
    assert table["worker.md"]["connector"] == "claude-sub"
    assert table["worker.md"]["model"] == shipped_strong()


def test_an_untiered_inline_block_naming_a_connector_is_recorded_on_it(
        tmp_path, monkeypatch, fake_cli):
    code, models, table = run_of(tmp_path, monkeypatch, fake_cli,
                                 ["worker"], ON_SUB)
    assert (code, models) == (0, [None])
    assert table["worker.md"]["connector"] == "claude-sub"
    assert table["worker.md"]["auth"] == "login"


def test_a_tier_on_a_named_built_in_keeps_its_price_as_json(
        tmp_path, monkeypatch, fake_cli):
    code, models, table = run_of(tmp_path, monkeypatch, fake_cli,
                                 ["worker\ntier: strong"],
                                 "provider: claude-sub\n")
    assert (code, models) == (0, [shipped_strong()])
    assert all(isinstance(v, str)
               for v in table["worker.md"]["price"].values())


def test_the_operator_s_environment_provider_is_in_the_table(
        tmp_path, monkeypatch, fake_cli):
    code, models, table = run_of(
        tmp_path, monkeypatch, fake_cli, ["worker\ntier: strong"], "",
        env={"AGENTWEFT_PROVIDER": "claude-sub"})
    assert (code, models) == (0, [shipped_strong()])
    assert (table["worker.md"]["connector"],
            table["worker.md"]["connector_from"]) == ("claude-sub",
                                                      "environment")


def test_a_flow_naming_no_connector_runs_on_the_built_in_default(
        tmp_path, monkeypatch, fake_cli):
    code, models, table = run_of(tmp_path, monkeypatch, fake_cli,
                                 ["worker\ntier: strong"], "")
    assert (code, models) == (0, [shipped_strong()])
    assert (table["worker.md"]["connector"],
            table["worker.md"]["connector_from"],
            table["worker.md"]["auth"]) == ("claude-sub", "built-in default",
                                            "login")


def test_an_unknown_inline_provider_is_refused_before_the_run(
        tmp_path, monkeypatch, fake_cli, capsys):
    code, models, table = run_of(tmp_path, monkeypatch, fake_cli, ["worker"],
                                 "provider:\n  provider: nope\n")
    assert (code, models) == (1, [])
    assert "the run's connectors do not hold: worker.md: unknown provider:" \
        " nope. there is: " in capsys.readouterr().out


def test_an_admitted_inline_model_is_shown_with_its_block(
        tmp_path, monkeypatch, capsys):
    from agentweft.runner import cli, selection

    from test_trace import CLAUDE, a_flow

    a_flow(tmp_path, monkeypatch, "r", ["worker\ntier: strong"], tail=CLAUDE)
    monkeypatch.setattr(sys, "argv", ["run.py", "show", "r", "--resolved"])
    assert cli.cmd_show() == 0
    assert "worker.md  worker  no connector (inherit): tier strong, model" \
        " m-small," in capsys.readouterr().out
    from agentweft.runner.config import config

    entry = selection.resolve(config("r"))[0][0]
    assert (entry["model"], entry["model_from"]) == ("m-small", "block")


@pytest.mark.parametrize("tier", ["strong", "standard"])
def test_an_inline_model_under_a_step_tier_resolves_and_builds(tier):
    from agentweft import providers
    from agentweft.runner import selection

    block = {"provider": "cli", "command": "claude", "model": "opus"}
    fm = spec.load({"name": "p", "provider": block,
                    "steps": [{"role": "worker", "prompt": "x",
                               "tier": tier}]})
    assert selection.resolve(fm)[1] == []
    assert providers.build(block, tier=tier).asks_for() == "opus"


def flags_of(said):
    out = []
    for role, value in (said.get("chosen") or {}).items():
        tier, _ = routing.split(value)
        out += ["--tier-for" if tier else "--model-for", role + "=" + value]
    for role, value in (said.get("efforts") or {}).items():
        out += ["--effort-for", role + "=" + value]
    if said.get("run"):
        out += ["--connector", said["run"]]
    for role, value in (said.get("per") or {}).items():
        out += ["--connector-for", role + "=" + value]
    return out


RUNS = [c for c in CROSS if c[2] == "none" and c[1] != "flow"
        and not (dict((s[0], s[1]) for s in SPELLINGS)[c[0]]).get("call")]


@pytest.mark.parametrize("case,source,file", RUNS,
                         ids=["%d-%s-%s" % c for c in RUNS])
def test_each_call_runs_on_the_model_and_connector_its_entry_names(
        tmp_path, monkeypatch, fake_cli, case, source, file):
    from agentweft.runner import engine, prompts, selection

    from test_model_for_role import argv_models
    from test_trace import answer, folders, lines

    said = crossed(dict((s[0], s[1]) for s in SPELLINGS)[case], source, file)
    placed(tmp_path, monkeypatch, said)
    fm = flow_of(said)
    table, bad = selection.resolve(fm, said.get("chosen"),
                                   said.get("efforts"), said.get("run"),
                                   said.get("per") or {})
    d = tmp_path / "flows" / "f"
    d.mkdir(parents=True)
    (d / "flow.yaml").write_text(yaml.safe_dump(fm.raw), encoding="utf-8")
    (d / "worker.md").write_text("# worker\n\ndo it.\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    monkeypatch.setattr(sys, "argv", ["run.py", "f", "--force"]
                        + flags_of(said))
    cli_ = fake_cli(answer("did it\n"))
    code = engine.main()
    if bad:
        assert code == 1 and cli_.calls == []
        return
    entry_of = by_step = dict((e["step"], e) for e in table)
    runs = folders(tmp_path)
    kept = runs[0] / "selection.json"
    if kept.is_file():
        entry_of = dict((e["step"], e) for e in json.loads(
            kept.read_text(encoding="utf-8"))["table"])
        assert entry_of == by_step
    for line in lines(runs[0]):
        if line.get("step") != "worker.md":
            continue
        assert line.get("connector") == entry_of["worker.md"]["connector"]
    worker = entry_of["worker.md"]
    if cli_.calls and worker["connector"] in (None, "claude-sub",
                                              "claude-api"):
        assert argv_models(cli_.calls)[:1] == [worker["model"]]


def test_the_runner_s_own_call_is_built_from_its_entry(tmp_path,
                                                       monkeypatch):
    from agentweft.runner import prompts, selection
    from agentweft.runner.run import Run

    raw = {"name": "f", "provider": "claude-sub", "retro": True,
           "steps": [{"role": "worker", "prompt": "worker.md"}]}
    d = tmp_path / "flows" / "f"
    d.mkdir(parents=True)
    (d / "flow.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    (d / "worker.md").write_text("# worker\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(prompts, "FLOW_ROOT", ["flows"])
    fm = spec.load(raw)
    chosen = {"retro": "strong"}
    got, bad = selection.routes(fm, chosen)
    assert bad == [] and got["retro.md"].model == shipped_strong()
    run = Run("f", fm, {}, workdir=str(tmp_path), chosen=chosen)
    assert run.by_step["retro.md"].asks_for() == shipped_strong()


DECIDES = ("mapped", "default_name", "block_of", "serving", "shipped",
           "resolve", "inline_refused")
ENV_NAMES = ("AGENTWEFT_PROVIDER", "MODEL", "EFFORT")
DECIDERS = ("agentweft/providers/route.py",)
ENV_ALLOWED = ()


def env_read(node):
    """-> the name `node` reads from `os.environ` / `os.getenv` as a
    literal, None for none."""
    import ast

    key = None
    if isinstance(node, ast.Subscript) and isinstance(
            node.value, ast.Attribute) and node.value.attr == "environ":
        key = node.slice
    elif isinstance(node, ast.Call) and node.args and isinstance(
            node.func, ast.Attribute) and (
                node.func.attr == "getenv" or (
                    node.func.attr == "get"
                    and isinstance(node.func.value, ast.Attribute)
                    and node.func.value.attr == "environ")):
        key = node.args[0]
    if isinstance(key, ast.Constant) and isinstance(key.value, str):
        return key.value
    return None


def deciding(path, tree):
    """-> each `<path>:<line>` of `tree` that decides a route outside the
    route function: a deciding name of `connectors` called as its attribute
    or imported from it, the settings' provider, or the environment's
    provider, model or effort read."""
    import ast

    imported, aliases = {}, {"connectors"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for a in node.names:
                if (node.module or "").split(".")[-1] == "connectors":
                    imported[a.asname or a.name] = a.name
                if a.name == "connectors":
                    aliases.add(a.asname or a.name)
    out = []
    for node in ast.walk(tree):
        said = env_read(node)
        if said and (said in ENV_NAMES or said.startswith(
                ("MODEL_", "EFFORT_"))) and path not in ENV_ALLOWED:
            out.append(path + ":" + str(node.lineno))
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        first = node.args[0] if node.args else None
        provider = isinstance(first, ast.Constant) and \
            first.value == "provider"
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
            if (f.value.id in aliases and f.attr in DECIDES) or (
                    f.value.id == "settings" and f.attr in ("get", "from_env")
                    and provider):
                out.append(path + ":" + str(node.lineno))
        elif isinstance(f, ast.Name) and imported.get(f.id) in DECIDES:
            out.append(path + ":" + str(node.lineno))
    return out


def test_only_the_route_function_decides_a_route():
    import ast
    from pathlib import Path

    found = []
    for path in sorted(Path("agentweft").rglob("*.py")):
        if path.as_posix() in DECIDERS:
            continue
        found += deciding(path.as_posix(),
                          ast.parse(path.read_text(encoding="utf-8")))
    assert found == []
    assert not hasattr(connectors, "block_of")


@pytest.mark.parametrize("source", [
    "from agentweft.providers.connectors import mapped\nmapped('a', {}, 'x')\n",
    "from ..providers import connectors as c\nc.serving({}, 'f', 'r', None)\n",
    "from . import connectors\nconnectors.shipped('claude-sub')\n",
    "from .connectors import resolve as r\nr('a', {})\n",
    "import os\nos.environ['AGENTWEFT_PROVIDER']\n",
    "import os\nos.environ.get('MODEL_STRONG')\n",
    "import os\nos.getenv('EFFORT')\n",
    "from agentweft import settings\nsettings.get('provider')\n"])
def test_the_guard_catches_every_door_spelling(source):
    import ast

    assert deciding("agentweft/x.py", ast.parse(source)) == ["agentweft/x.py:2"]


def test_a_provider_reads_no_model_or_effort_from_the_environment(
        monkeypatch):
    from agentweft.providers import base

    for name in ("MODEL", "MODEL_HIGH", "MODEL_STRONG", "EFFORT",
                 "EFFORT_HIGH"):
        monkeypatch.setenv(name, "from-env")
    assert base.model_for({"tier": "high"}) == ""
    assert base.model_for({}) == ""
    assert base.effort_for({"tier": "strong"}) == ""
    assert base.model_for({"model": "m"}) == "m"
    r = routed(None, monkeypatch, {"flow": {"provider": CLI},
                                   "chosen": {"worker": "high"}})
    assert (r.tier, r.model, r.model_from) == (None, "high",
                                               "run (pinned id)")


@pytest.mark.parametrize("word,tier", [("high", "strong"),
                                       ("mid", "standard"), ("low", "light")])
def test_model_for_refuses_an_old_tier_word_naming_the_tier(word, tier):
    from agentweft.runner import models

    with pytest.raises(ValueError) as e:
        models.chosen(["--model-for", "worker=" + word])
    assert str(e.value) == ("--model-for takes a model id; " + word + " is an"
                            " old tier word: --tier-for worker=" + tier)


@pytest.mark.parametrize("name", ["MODEL", "EFFORT", "MODEL_HIGH",
                                  "EFFORT_STRONG", "model_light"])
def test_a_place_s_model_or_effort_name_is_refused_naming_the_fix(name):
    from agentweft.runner import settings

    assert not settings.allowed(name, "x")
    said = settings.refusal(name, "/p/.env")
    assert said == name + " is set by /p/.env, inside the place: it " \
        + settings.TIERED_FIX


def test_a_name_that_only_starts_like_a_model_is_not_told_so():
    from agentweft.runner import settings

    assert settings.refusal("MODEL_PATH", "/p/.env").endswith(
        settings.NOT_READ.format("project.yml"))


TABLE_READERS = ("agentweft/providers/preflight.py",
                 "agentweft/providers/served.py",
                 "agentweft/runner/doctor.py")


def table_reads(path, tree):
    """-> each `<path>:<line>` of `tree` that names `route.tier_table`, as
    the module's attribute (any dotted chain ending in `route`, an alias of
    it, or a `getattr` of it) or imported by name, called or not."""
    import ast

    imported, aliases = set(), {"route"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for a in node.names:
                if (node.module or "").split(".")[-1] == "route" and \
                        a.name == "tier_table":
                    imported.add(a.asname or a.name)
                if a.name == "route":
                    aliases.add(a.asname or a.name)
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[-1] == "route" and a.asname:
                    aliases.add(a.asname)

    def is_route(value):
        if isinstance(value, ast.Name):
            return value.id in aliases
        return isinstance(value, ast.Attribute) and value.attr == "route"

    out = []
    for node in ast.walk(tree):
        hit = (isinstance(node, ast.Attribute) and node.attr == "tier_table"
               and is_route(node.value)) or (
                   isinstance(node, ast.Name) and node.id in imported
                   and isinstance(node.ctx, ast.Load)) or (
                   isinstance(node, ast.Call)
                   and isinstance(node.func, ast.Name)
                   and node.func.id == "getattr" and len(node.args) > 1
                   and is_route(node.args[0])
                   and isinstance(node.args[1], ast.Constant)
                   and node.args[1].value == "tier_table")
        if hit and path + ":" + str(node.lineno) not in out:
            out.append(path + ":" + str(node.lineno))
    return out


def test_only_the_listed_readers_take_the_shipped_tier_table():
    """tier_table hands the shipped map as is: a module that picks a model
    off it decides a route the guard above cannot see, so its callers are a
    fixed list of readers that only list or price the rungs."""
    import ast
    from pathlib import Path

    found = set()
    for path in sorted(Path("agentweft").rglob("*.py")):
        if path.as_posix() in DECIDERS:
            continue
        if table_reads(path.as_posix(),
                       ast.parse(path.read_text(encoding="utf-8"))):
            found.add(path.as_posix())
    assert found == set(TABLE_READERS)


@pytest.mark.parametrize("source", [
    "from ..providers import route\nroute.tier_table('claude-sub')\n",
    "from agentweft.providers import route as r\nr.tier_table('x')\n",
    "from .route import tier_table\ntier_table('x')\n",
    "from .route import tier_table as t\nt('x')\n",
    "import agentweft.providers.route as r\nr.tier_table('x')\n",
    "import agentweft.providers.route\n"
    "agentweft.providers.route.tier_table('x')\n",
    "from ..providers import route\nf = route.tier_table\n",
    "from ..providers import route\ngetattr(route, 'tier_table')('x')\n"])
def test_the_table_guard_catches_every_spelling(source):
    import ast

    assert table_reads("agentweft/x.py", ast.parse(source)) == \
        ["agentweft/x.py:2"]


def test_the_guard_passes_an_unrelated_call():
    import ast

    for source in ("import os\nos.environ.get('HOME')\n",
                   "d = {}\nd.get('provider')\n",
                   "def resolve(a):\n    return a\nresolve(1)\n"):
        assert deciding("agentweft/x.py", ast.parse(source)) == []


@pytest.mark.parametrize("endpoint,shown", [
    (None, "unpriced"), ({"kind": "openai"}, "2"),
    ({"kind": "gateway", "base_url": "https://gw.example/v1"}, "3")])
def test_the_table_shows_no_price_for_a_call_it_then_leaves_unpriced(
        tmp_path, monkeypatch, endpoint, shown):
    from agentweft.guardrails import prices
    from agentweft.providers.base import Reply, Usage

    section = ("    source: s\n    checked: c\n    models:\n"
               "      m-1: {input: %d, output: 9, cache_read: 1}\n")
    path = tmp_path / "prices.yaml"
    path.write_text("source: s\nchecked: c\nmodels: {}\nendpoints:\n"
                    "  openai:\n" + section % 2 + "  gateway:\n"
                    + section % 3, encoding="utf-8")
    monkeypatch.setenv("PRICES", str(path))
    block = {"adapter": "codex-cli", "models": {"standard": {"model": "m-1"}}}
    if endpoint:
        block["endpoint"] = endpoint
        block["auth"] = {"kind": "key", "file": str(tmp_path / "k")}
    r = routing.route(
        routing.Ask(own_call=True, step_provider="mine", said="standard",
                    said_from="step"),
        routing.World(connectors.merged({"mine": block}), {}))
    assert r.refused == []
    said = r.price if isinstance(r.price, str) else r.price["input"]
    reply = Reply("x", usage=Usage({"input_tokens": 1000000,
                                    "output_tokens": 0}, requests=1))
    reply.model, reply.endpoint = "m-1", (endpoint or {}).get("kind")
    charged = prices.of_reply(prices.load(), reply)
    assert (charged.usd is None) == (said == "unpriced"), charged.missing
    assert said == shown
