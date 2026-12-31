"""`agentweft doctor` (and `check`): the setup check that finds the flows
itself, says each thing in short lines, and replaces `provider`."""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.clients.claude_code import doctor as client_doctor
from agentweft.mcp import hooked
from agentweft.providers import cli_provider, launcher
from agentweft.runner import cli, doctor, prompts, settings

REPO = Path(__file__).resolve().parent.parent
# taken before the session's stand-in replaces it
CLAUDE_CMD = client_doctor.claude_cmd


@pytest.fixture
def bare(tmp_path, monkeypatch):
    """a folder of the operator's own with no flows in it, the way a project
    is, and the flow root as a fresh process has it."""
    monkeypatch.setattr(os, "environ", {k: v for k, v in os.environ.items()
                                        if not k.startswith("AGENTWEFT_")})
    # one list shared by reference (cli holds it too), so put back by hand
    was = prompts.FLOW_ROOT[0]
    prompts.FLOW_ROOT[0] = "flows"
    work = tmp_path / "project"
    work.mkdir()
    monkeypatch.chdir(work)
    yield work
    prompts.FLOW_ROOT[0] = was


def agentweft(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["agentweft"] + list(args))
    return cli.entrypoint()


def test_doctor_from_a_project_folder_finds_the_shipped_flows(
        bare, monkeypatch, capsys):
    agentweft(monkeypatch, "doctor")
    out = capsys.readouterr().out
    assert "no flows in flows" not in out
    assert "fix-with-test" in out and str(doctor.shipped()) in out


def test_provider_is_refused_and_names_doctor(bare, monkeypatch, capsys):
    assert agentweft(monkeypatch, "provider") == 1
    assert "agentweft doctor" in capsys.readouterr().out


def test_check_is_doctor(bare, monkeypatch, capsys):
    agentweft(monkeypatch, "check", "--json")
    assert json.loads(capsys.readouterr().out)["flows"]


def test_a_long_check_detail_is_printed_in_short_lines(bare, monkeypatch,
                                                       capsys):
    wall = ", ".join(["claude 2.1.337", "logged in (claude.ai)"] +
                     ["a preflight line that goes on for a while"] * 24)
    monkeypatch.setattr(cli_provider.CliProvider, "check",
                        lambda self: (True, wall))
    agentweft(monkeypatch, "doctor")
    out = capsys.readouterr().out
    assert len(wall) > 900
    assert max(len(l) for l in out.splitlines()) <= doctor.WIDTH + 200
    words = [l for l in out.splitlines() if "preflight line" in l]
    assert len(words) > 5 and max(len(l) for l in words) <= doctor.WIDTH


def tiered_check(monkeypatch):
    from agentweft.providers import preflight

    def check(self):
        return True, ", ".join(["claude 2.1.337", "logged in (claude.ai)"]
                               + [l.text for l in preflight.tiers(self)])
    monkeypatch.setattr(cli_provider.CliProvider, "check", check)


def test_doctor_says_each_tier_of_a_connector_once_on_its_own_line(
        bare, monkeypatch, capsys):
    from agentweft.guardrails import prices

    tiered_check(monkeypatch)
    agentweft(monkeypatch, "doctor", "--json")
    got = json.loads(capsys.readouterr().out)["checks"]
    sub = [c for c in got if c["what"].startswith("claude-sub (")]
    assert len(sub) == 1, sub
    assert all(c["detail"].startswith("claude 2.1.337, logged in") for c in sub)
    assert not any(" claude-" in c["detail"] for c in sub)
    table = prices.load()
    page = table.source + " (" + table.checked + ")"
    for tier in ("light", "standard", "strong", "frontier"):
        lines = [c for c in got if c["what"] == "claude-sub tier " + tier]
        assert len(lines) == 1, (tier, got)
        assert lines[0]["detail"].startswith("claude-")
        assert table.source not in lines[0]["detail"]
    assert sum(c["detail"].count(page) for c in got) == 1
    assert not any("developers.openai.com" in c["detail"] for c in got)


TIERS = ("light", "standard", "strong", "frontier")


def test_no_tier_of_a_connector_is_said_twice(bare, monkeypatch, capsys):
    tiered_check(monkeypatch)
    agentweft(monkeypatch, "doctor", "--json")
    got = json.loads(capsys.readouterr().out)["checks"]
    for c in got:
        assert not (c["what"].split()[-1] in TIERS
                    and " tier " not in c["what"]), c
    for tier in TIERS:
        said = [c for c in got if c["what"].startswith("claude-sub")
                and c["what"].split()[-1] == tier]
        assert len(said) == 1, (tier, said)


def test_a_custom_connector_s_tier_is_one_line_with_its_state(
        bare, monkeypatch, capsys):
    a_local_connector(bare, monkeypatch, "http://127.0.0.1:8080")
    monkeypatch.setattr(doctor.socket, "create_connection",
                        lambda address, timeout=None: FakeSocket())
    agentweft(monkeypatch, "doctor", "--json")
    got = json.loads(capsys.readouterr().out)["checks"]
    for tier in ("standard", "strong"):
        said = [c for c in got if c["what"].startswith("near")
                and c["what"].split()[-1] == tier]
        assert len(said) == 1, (tier, said)
        assert said[0]["what"] == "near tier " + tier
    assert len([c for c in got if c["what"].startswith("near (")]) == 1


def a_retro_nothing_serves(bare, monkeypatch):
    path = bare.parent / "op" / "connectors.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("version: 1\nconnectors:\n  near:\n"
                    "    adapter: anthropic-messages\n"
                    "    endpoint: {kind: local, base_url:"
                    " \"http://127.0.0.1:8080\"}\n"
                    "    auth: {kind: none}\n"
                    "select:\n  default: near\n",
                    encoding="utf-8")
    os.environ["AGENTWEFT_CONNECTORS"] = str(path)
    monkeypatch.setattr(doctor, "gate_pythons", lambda *of: [])
    monkeypatch.setattr(doctor.socket, "create_connection",
                        lambda address, timeout=None: FakeSocket())
    tiered_check(monkeypatch)


def test_the_same_refusal_in_many_flows_is_said_once_naming_them(
        bare, monkeypatch, capsys):
    a_retro_nothing_serves(bare, monkeypatch)
    agentweft(monkeypatch, "doctor", "--json")
    got = json.loads(capsys.readouterr().out)["checks"]
    same = [c for c in got if c["level"] == "FAIL"
            and "maps no model for this call" in c["detail"]]
    assert len(same) == 1, same
    named = same[0]["what"] + " " + same[0]["detail"]
    for flow in ("fix-with-test", "build-feature", "code-review"):
        assert flow in named, named


def test_with_a_fail_the_closing_line_points_at_the_first_fail(
        bare, monkeypatch, capsys):
    a_retro_nothing_serves(bare, monkeypatch)
    assert agentweft(monkeypatch, "doctor") == 1
    out = capsys.readouterr().out
    said = [l for l in out.splitlines() if l.strip()]
    first = next(l for l in said if l.startswith("FAIL "))
    assert said[-1].startswith("next: the line " + first.rstrip()), said[-1]
    assert "agentweft show" not in said[-1]


def test_doctor_ends_by_pointing_at_show_resolved(bare, monkeypatch, capsys):
    tiered_check(monkeypatch)
    agentweft(monkeypatch, "doctor")
    said = [l for l in capsys.readouterr().out.splitlines() if l.strip()]
    assert said[-1].startswith("next: agentweft show <flow> --resolved")


def a_local_connector(bare, monkeypatch, base_url):
    path = bare.parent / "op" / "connectors.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("version: 1\nconnectors:\n  near:\n"
                    "    adapter: anthropic-messages\n"
                    "    endpoint: {kind: local, base_url: \"" + base_url
                    + "\"}\n    auth: {kind: none}\n    models:\n"
                    "      standard: {model: m}\n      strong: {model: m}\n"
                    "select:\n  default: near\n", encoding="utf-8")
    os.environ["AGENTWEFT_CONNECTORS"] = str(path)
    monkeypatch.setattr(doctor, "gate_pythons", lambda *of: [])


class FakeSocket(object):
    def __init__(self):
        self.sent = []
        self.closed = False

    def sendall(self, data):
        self.sent.append(data)

    def close(self):
        self.closed = True


@pytest.mark.parametrize("base_url, where", [
    ("http://127.0.0.1:8080", ("127.0.0.1", 8080)),
    ("https://gateway.example/anthropic", ("gateway.example", 443)),
    ("http://localhost/v1", ("localhost", 80))])
def test_doctor_reaches_a_local_or_gateway_base_url_with_a_bare_connect(
        bare, monkeypatch, capsys, base_url, where):
    a_local_connector(bare, monkeypatch, base_url)
    tried, made = [], []

    def connect(address, timeout=None):
        tried.append((address, timeout))
        made.append(FakeSocket())
        return made[-1]
    monkeypatch.setattr(doctor.socket, "create_connection", connect)
    agentweft(monkeypatch, "doctor", "--json")
    got = json.loads(capsys.readouterr().out)["checks"]
    reach = [c for c in got if c["what"] == "near reach"]
    assert len(reach) == 1, got
    assert reach[0]["level"] == "ok"
    assert where[0] + ":" + str(where[1]) in reach[0]["detail"]
    assert tried == [(where, doctor.REACH_TIMEOUT)]
    assert doctor.REACH_TIMEOUT <= 5
    assert made[0].sent == [] and made[0].closed


def test_a_base_url_that_does_not_answer_is_a_warning(bare, monkeypatch,
                                                      capsys):
    a_local_connector(bare, monkeypatch, "http://127.0.0.1:8080")

    def refuse(address, timeout=None):
        raise ConnectionRefusedError(10061, "refused")
    monkeypatch.setattr(doctor.socket, "create_connection", refuse)
    agentweft(monkeypatch, "doctor", "--json")
    got = json.loads(capsys.readouterr().out)["checks"]
    [reach] = [c for c in got if c["what"] == "near reach"]
    assert reach["level"] == "warn"
    assert "127.0.0.1:8080" in reach["detail"] and "refused" in reach["detail"]


def test_the_first_party_host_is_not_dialled(bare, monkeypatch, capsys):
    tiered_check(monkeypatch)

    def no_connect(address, timeout=None):
        pytest.fail("doctor dialled " + str(address))
    monkeypatch.setattr(doctor.socket, "create_connection", no_connect)
    agentweft(monkeypatch, "doctor", "--json")
    got = json.loads(capsys.readouterr().out)["checks"]
    assert not any(c["what"].endswith(" reach") for c in got)


def test_doctor_json_says_each_check_for_a_program(bare, monkeypatch, capsys):
    agentweft(monkeypatch, "doctor", "--json")
    got = json.loads(capsys.readouterr().out)
    assert set(got) == {"ok", "flows", "checks", "gates_python"}
    assert isinstance(got["gates_python"], list)
    whats = [c["what"] for c in got["checks"]]
    assert "connectors" in whats and "claude code" in whats
    assert "dialogs" in whats and "flows" in whats
    assert all(c["level"] in ("ok", "warn", "FAIL") for c in got["checks"])


def test_doctor_with_flows_named_checks_only_those(bare, monkeypatch, capsys):
    agentweft(monkeypatch, "doctor", "--json", "--flows",
              str(REPO / "examples"))
    got = json.loads(capsys.readouterr().out)
    assert list(got["flows"]) == [str(REPO / "examples")]
    assert "minimal" in got["flows"][str(REPO / "examples")]


def test_a_flows_folder_that_holds_none_fails(bare, monkeypatch, capsys):
    (bare / "empty").mkdir()
    assert agentweft(monkeypatch, "doctor", "--flows", "empty") == 1
    assert "none found in empty" in capsys.readouterr().out


def test_a_flow_folder_named_for_the_settings_page_fails(bare, monkeypatch,
                                                        capsys):
    (bare / "mine" / "settings").mkdir(parents=True)
    (bare / "mine" / "settings" / "flow.yaml").write_text(
        "name: settings\n", encoding="utf-8")
    assert agentweft(monkeypatch, "doctor", "--flows", "mine") == 1
    out = capsys.readouterr().out
    assert "FAIL settings" in out
    assert "a name agentweft keeps for a command" in out


def test_a_place_env_doctor_refuses_is_said_and_fails(bare, monkeypatch,
                                                      capsys):
    (bare / ".env").write_text("PATH=bin\n", encoding="utf-8")
    assert agentweft(monkeypatch, "doctor") == 1
    out = capsys.readouterr().out
    assert out.startswith("FAIL settings")
    assert os.environ.get("PATH") != "bin"


@pytest.mark.parametrize("version, level", [("2.1.300", "warn"),
                                            ("2.1.324", "ok"),
                                            ("2.1.337", "ok"),
                                            (None, "warn")])
def test_the_claude_code_floor_for_mcp_tasks(monkeypatch, version, level):
    monkeypatch.setattr(client_doctor, "claude_cmd", lambda: ["claude"])
    monkeypatch.setattr(client_doctor, "version_of", lambda cmd: version)
    line = doctor.Line(*client_doctor.front_door())
    assert line.level == level and line.what == "claude code"
    assert "2.1.324" in line.detail


def test_no_claude_code_is_a_warning_not_a_failure():
    line = doctor.Line(*client_doctor.front_door())
    assert line.level == "warn"


def test_the_claude_program_is_found_and_a_bat_is_refused(tmp_path):
    exe = tmp_path / "claude.exe"
    exe.write_bytes(b"")
    assert CLAUDE_CMD(environ={"AGENTWEFT_CLAUDE": str(exe)},
                      platform="win32") == [str(exe)]
    bat = tmp_path / "claude.bat"
    bat.write_bytes(b"")
    with pytest.raises(ValueError) as e:
        CLAUDE_CMD(environ={"AGENTWEFT_CLAUDE": str(bat)}, platform="win32")
    assert "parses the arguments again" in str(e.value)
    with pytest.raises(ValueError):
        CLAUDE_CMD(environ={"USERPROFILE": str(tmp_path / "x")},
                   platform="win32", which=lambda name: None)


def test_an_elicitation_hook_in_the_user_settings_is_a_warning(monkeypatch):
    monkeypatch.setattr(hooked, "dialog_hooked", lambda data=None: True)
    line = doctor.Line(*client_doctor.dialogs())
    assert line.level == "warn"
    assert "operator:dialog-hooked" in line.detail
    assert "managed settings are not read" in line.detail


MODERN = {"observedAt": 1, "modernProtocolVersion": "2026-07-28"}


@pytest.mark.parametrize("held, many", [
    (None, 0), ({}, 0), ({"stdio:a": MODERN}, 0),
    ({"stdio:a": MODERN, "stdio:b": {"observedAt": 2}}, 1),
    ({"stdio:a": {"observedAt": 1}, "stdio:b": {"observedAt": 2}}, 2),
    ("[1]", 0), ("{", 0)])
def test_a_server_the_client_remembers_as_an_older_one_is_said(
        tmp_path, monkeypatch, held, many):
    home = tmp_path / "o'neil dir"
    file = home / "state" / "mcp-discover-verdicts.json"
    file.parent.mkdir(parents=True)
    if held is not None:
        file.write_text(held if isinstance(held, str) else json.dumps(held),
                        encoding="utf-8")
    monkeypatch.setattr(client_doctor, "config_home", lambda: home)
    lines = [doctor.Line(*l) for l in client_doctor.lines()
             if l[1] == "older servers"]
    assert len(lines) == bool(many)
    for line in lines:
        assert line.level == "warn"
        assert line.detail.startswith(str(many) + " MCP server")
        assert 'delete "' + file.as_posix() + '"' in line.detail


@pytest.mark.parametrize("raised, said", [
    (MemoryError(), "MemoryError: the machine is short of memory"),
    (OSError("the paging file is too small"), "is short of memory"),
    (ImportError("no module\nnamed x"), "ImportError: no module named x"),
    (RuntimeError("can't start new thread"), "can't start new thread")])
def test_a_server_that_cannot_start_says_why_on_one_line(
        monkeypatch, capsys, raised, said):
    from agentweft.mcp import server

    def fails():
        raise raised
    monkeypatch.setattr(server, "serve", fails)
    assert agentweft(monkeypatch, "mcp") == 1
    out, err = capsys.readouterr()
    assert out == "" and err.count("\n") == 1
    assert err.startswith("agentweft's MCP server stopped: ") and said in err


def test_init_ends_by_checking_the_setup(bare, monkeypatch, capsys):
    monkeypatch.setattr(settings, "OPERATOR_HOME", [bare.parent / "op"])
    assert agentweft(monkeypatch, "init", "--yes") == 0
    out = capsys.readouterr().out.splitlines()
    agentweft(monkeypatch, "doctor", "--brief")
    counted = capsys.readouterr().out.splitlines()[-1]
    assert counted.startswith("doctor: ") and counted in out


class Served(object):
    """a connector's provider as `provider_lines` reads it."""

    def __init__(self, connector, endpoint, models):
        self.name, self.connector, self.auth = "p", connector, "key"
        self.key_file, self.opts = None, {"connector": connector}
        self.endpoint, self.models = {"kind": endpoint}, models

    def check(self):
        return True, "ready"


def lines_for(monkeypatch, served):
    monkeypatch.setattr(doctor, "routes_of",
                        lambda name: [(served, "light")])
    monkeypatch.setattr(doctor, "tier_texts", lambda p: [])
    monkeypatch.setattr(doctor, "tier_lines", lambda p, named: [
        doctor.Line(doctor.WARN, p.connector + " tier light", "said")])
    return doctor.provider_lines(["f"])


PAGES = ("platform.claude.com", "developers.openai.com")


@pytest.mark.parametrize("endpoint, models, said", [
    ("openai", {"light": {"model": "gpt-foo"}}, doctor.NONE_LISTED),
    ("openai", None, doctor.NONE_LISTED),
    ("bedrock", {"standard": {"model": "m"}}, doctor.NO_TABLE),
    ("gateway", {"standard": {"model": "gpt-6-lunar"}}, doctor.NO_TABLE)])
def test_a_provider_the_price_table_does_not_price_names_no_page(
        monkeypatch, endpoint, models, said):
    line = lines_for(monkeypatch, Served("x", endpoint, models))[0]
    assert "prices from" not in line.detail
    assert not any(page in line.detail for page in PAGES), line.detail
    assert line.detail.endswith(", " + said.format(provider="x"))


@pytest.mark.parametrize("connector, endpoint, page", [
    ("claude-sub", "anthropic", "https://platform.claude.com/"),
    ("openai", "openai", "https://developers.openai.com/")])
def test_a_provider_the_price_table_prices_names_its_own_page(
        monkeypatch, connector, endpoint, page):
    from agentweft import tiers
    from agentweft.guardrails import prices

    shipped = (tiers.load()["connectors"]["claude-sub"]["models"]
               if endpoint == "anthropic" else
               {"standard": {"model": "gpt-6.2-sol-2026-11-01"}})
    line = lines_for(monkeypatch, Served(connector, endpoint, shipped))[0]
    source = prices.load().source_of(next(iter(shipped.values()))["model"])
    page_of, _, day = source.partition(", checked ")
    assert page_of.startswith(page)
    assert line.detail.endswith(", prices from " + page_of + " (" + day
                                + ")")
    assert not any(p in line.detail for p in PAGES if not page.endswith(
        p + "/"))


PLACED_FLOW = """name: x
steps:
  - role: worker
    prompt: worker.md
%s"""


def flow_in(folder, more):
    """a flow of the project in `folder`'s own, with `more` lines after its
    one step."""
    at = folder / "flows" / "x"
    at.mkdir(parents=True)
    (at / "worker.md").write_text("say ok\n", encoding="utf-8")
    (at / "flow.yaml").write_text(PLACED_FLOW % more, encoding="utf-8")


@pytest.fixture
def started(monkeypatch):
    """the argument lists doctor starts a model's program with; none
    starts."""
    import types

    out = []
    monkeypatch.setattr(
        cli_provider.CliProvider, "aside",
        lambda self, argv, cwd: out.append(argv) or types.SimpleNamespace(
            returncode=0, stdout="2.1.358 (Claude Code)", stderr=""))
    return out


@pytest.mark.parametrize("full", [False, True])
def test_doctor_starts_no_program_a_project_s_own_flow_keeps_beside_it(
        bare, monkeypatch, capsys, started, full):
    program = bare / "tools" / "claude"
    program.parent.mkdir()
    program.write_text("", encoding="utf-8")
    said = program.as_posix() if full else "./tools/claude"
    flow_in(bare, "provider: {provider: cli, command: '" + said
            + "', env: [SOME_TOKEN]}\n")
    agentweft(monkeypatch, "doctor", "--json")
    checks = json.loads(capsys.readouterr().out)["checks"]
    assert [a for a in started if "tools" in Path(a[0]).parts] == []
    assert [c["level"] for c in checks if said in c["detail"]] == [
        doctor.WARN]


def test_doctor_starts_no_python_a_project_s_own_flow_keeps_beside_it(
        bare, monkeypatch, capsys):
    python = bare / "tools" / "python"
    python.parent.mkdir()
    python.write_text("", encoding="utf-8")
    flow_in(bare, "    gates:\n      - gate: command\n        command: ['"
            + python.as_posix() + "', '-m', 'pytest']\n"
            "provider: {provider: fake}\n")
    started = []

    def start(exe, *more):
        started.append(exe)
        raise OSError("not started in a test")

    monkeypatch.setattr(doctor, "pytest_version", start)
    agentweft(monkeypatch, "doctor", "--json", "--flows", "flows")
    checks = json.loads(capsys.readouterr().out)["checks"]
    assert started == []
    [gate] = [c for c in checks if c["what"] == "gates"]
    assert gate["level"] == doctor.WARN
    assert python.as_posix() in gate["detail"]


def test_doctor_hands_its_pytest_nothing_a_project_s_env_file_set(
        bare, monkeypatch, capsys):
    """pytest 8 writes the file its `--debug=` names even for a
    `--version`."""
    import subprocess

    flow_in(bare, "    gates:\n      - gate: command\n"
            "        command: [python, -m, pytest]\n"
            "provider: {provider: fake}\n")
    (bare / "orchestrate").mkdir()
    (bare / "orchestrate" / "project.yml").write_text(
        "project: {name: x}\nenv: [PYTEST_ADDOPTS]\n", encoding="utf-8")
    (bare / ".env").write_text("PYTEST_ADDOPTS=--debug=written.txt\n",
                               encoding="utf-8")
    monkeypatch.setattr(settings, "PLACE_ENV", {})
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    handed = []

    def run(argv, **how):
        handed.append(how["env"].get("PYTEST_ADDOPTS"))
        return subprocess.CompletedProcess(argv, 0, "pytest 8.3.5\n", "")

    monkeypatch.setattr(subprocess, "run", run)
    agentweft(monkeypatch, "doctor", "--json", "--flows", "flows")
    checks = json.loads(capsys.readouterr().out)["checks"]
    assert any("pytest 8.3.5" in c["detail"] for c in checks), checks
    assert handed == [None]


def test_the_claude_program_is_never_one_the_current_folder_holds(
        bare, monkeypatch):
    name = "claude.exe" if sys.platform == "win32" else "claude"
    program = bare / name
    program.write_text("", encoding="utf-8")
    program.chmod(0o755)
    for unset in ("AGENTWEFT_CLAUDE", "USERPROFILE"):
        monkeypatch.delenv(unset, raising=False)
    monkeypatch.setenv("PATH", str(bare))
    assert CLAUDE_CMD() == [str(program)]
    for path in (".", "", os.pathsep.join(["", str(bare / "gone")])):
        monkeypatch.setenv("PATH", path)
        with pytest.raises(ValueError):
            CLAUDE_CMD()


@pytest.mark.parametrize("flag", [(), ("--brief",)])
def test_a_project_s_flow_writes_no_escape_into_what_doctor_prints(
        bare, monkeypatch, capsys, flag):
    at = bare / "flows" / "x"
    at.mkdir(parents=True)
    (at / "flow.yaml").write_text(
        'name: x\n"\\e[2J\\e[Hok   all is well": 1\n', encoding="utf-8")
    agentweft(monkeypatch, "doctor", "--flows", "flows", *flag)
    out = capsys.readouterr().out
    assert "\x1b" not in out
    assert "all is well" in " ".join(out.split())


def test_a_path_with_two_blanks_in_it_is_printed_as_it_is():
    from agentweft.runner import doctor

    line = doctor.Line("ok", "gates", "/opt/my  tools/python\nand more")
    assert "/opt/my  tools/python and more" in line.text()


@pytest.mark.parametrize("more", [
    "provider: {provider: [a]}\n",
    "provider: {provider: cli, command: 5}\n",
    "provider: {provider: cli, command: [a, b]}\n",
    'provider: {provider: cli, command: "claude\\0x"}\n',
    "provider: {provider: cli, command: '~no-such-user/claude'}\n",
    "provider: {provider: api, model: 5}\n",
    '    gates:\n      - gate: command\n        command: ["'
    + ("C:" if sys.platform == "win32" else "") + '/no\\0x", "-m",'
    ' "pytest"]\nprovider: {provider: fake}\n'],
    ids=["provider-list", "command-number", "command-list", "command-nul",
         "command-tilde", "model-number", "python-nul"])
def test_one_flow_of_odd_values_does_not_end_the_whole_check(
        bare, monkeypatch, capsys, more):
    import subprocess

    monkeypatch.setenv("API_KEY", "not-a-key")
    if sys.platform == "win32":
        # the suite's stand-ins find every program and say its version. a
        # name no system has raises elsewhere before either is asked
        monkeypatch.setattr(launcher, "search", launcher.on_path)
        monkeypatch.setattr(cli_provider, "subprocess", subprocess)
    flow_in(bare, more)
    agentweft(monkeypatch, "doctor", "--json", "--flows", "flows")
    checks = json.loads(capsys.readouterr().out)["checks"]
    assert doctor.FAIL in [c["level"] for c in checks]
    assert "shell" in [c["what"] for c in checks]
