"""the client adapter conformance kit (`python -m agentweft.conformance
--client`): core's two adapters pass it, an adapter an installed package
declares passes it without reading agentweft's internals, and the kit fails
an adapter that puts a writing tool among the readers (check 4) or answers
an empty pick for the operator (check 2)."""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path

import pytest

from agentweft.clients.claude_code import ClaudeCode
from agentweft.clients.claude_code import guard as cc_guard
from agentweft.clients.claude_code import ask as cc_ask
from agentweft.conformance import __main__ as kit_main
from agentweft.conformance import clients as kit
from agentweft.providers import connectors

FIXTURES = Path(kit.FIXTURES) / "claude-code"


def failed(report):
    return [(c["id"], c["invariant"], c["fixture"], c["detail"])
            for c in report["checks"] if c["result"] != "ok"]


@pytest.mark.parametrize("name", ["claude-code", "mcp"])
def test_core_s_adapters_pass(name):
    report = kit.run(name)
    assert report["passed"], failed(report)
    assert {c["invariant"] for c in report["checks"]} >= {0, 1, 4, 6, 7, 8}


class Plugged(ClaudeCode):
    client = "plugged-client"
    names = ("plugged-client",)
    display = "a plugged client"


class Point(object):
    def __init__(self, name, group, value):
        self.name, self.group, self.value = name, group, value

    def load(self):
        return self.value


@pytest.fixture
def installed(monkeypatch):
    points = [Point("plugged-client", "agentweft.clients", Plugged)]
    monkeypatch.setattr(connectors, "entry_points", lambda group=None: [
        p for p in points if p.group == group])
    return points


def test_an_installed_adapter_passes_with_its_own_fixtures(installed):
    report = kit.run("plugged-client", str(FIXTURES))
    assert report["passed"], failed(report)
    out = io.StringIO()
    with redirect_stdout(out):
        code = kit_main.main(["--client", "plugged-client", "--fixtures",
                              str(FIXTURES)])
    assert code == 0 and "plugged-client: passed" in out.getvalue()


def test_a_writing_tool_listed_as_a_reader_fails_check_4(installed,
                                                         monkeypatch):
    monkeypatch.setattr(cc_guard, "READS", cc_guard.READS + ("Edit",))
    report = kit.run("plugged-client", str(FIXTURES))
    assert ("guard:class", 4, "guard-write.json") in [
        f[:3] for f in failed(report)]


class Preselects(Plugged):
    def answer_of(self, asking, said):
        if not (said or {}).get("picked"):
            return asking["options"][0]["id"], ""
        return cc_ask.answer_of(asking, said)


def test_an_adapter_that_answers_an_empty_pick_fails_check_2(monkeypatch):
    points = [Point("plugged-client", "agentweft.clients", Preselects)]
    monkeypatch.setattr(connectors, "entry_points", lambda group=None: [
        p for p in points if p.group == group])
    report = kit.run("plugged-client", str(FIXTURES))
    assert 2 in {f[1] for f in failed(report)}


def test_a_name_no_adapter_has_is_refused():
    out = io.StringIO()
    with redirect_stdout(out):
        code = kit_main.main(["--client", "nosuch"])
    assert code == 2 and "nosuch is not a client adapter" in out.getvalue()


def test_every_client_fixture_fits_its_schema():
    from agentweft.conformance import schema

    for path in sorted(Path(kit.FIXTURES).glob("*/*.json")):
        fixture = json.loads(path.read_text(encoding="utf-8"))
        assert schema.check(fixture, schema.CLIENT_FIXTURE) == [], path.name
        assert fixture["client"] == path.parent.name
