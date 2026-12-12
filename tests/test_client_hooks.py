"""every command the Claude Code plugin's hooks.json runs resolves to its
client adapter's hook, and the older `agentweft mcp <verb>` spellings reach
the same hook, so a hooks file written before the client spelling keeps
working."""
import json
import sys
from pathlib import Path

import pytest

from agentweft import clients
from agentweft.runner import doorcli

PLUGIN = Path(clients.__file__).resolve().parents[1] / "integrations" / \
    "claude-code"


def commands():
    data = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(
        encoding="utf-8"))["hooks"]
    return [h["command"] for groups in data.values() for g in groups
            for h in g["hooks"]]


def test_each_of_the_four_hook_commands_resolves_to_the_adapter_s_hook():
    seen = []
    for command in commands():
        words = command.split(" || ")[0].split()
        assert words[:2] == ["agentweft", "client"], command
        name, verb = words[2:]
        assert verb in doorcli.HOOKS
        assert callable(clients.found(name)().hook(verb)), command
        seen.append(verb)
    assert sorted(seen) == sorted(doorcli.HOOKS)


@pytest.mark.parametrize("verb", ["guard", "ready", "hello", "starting"])
def test_the_mcp_spelling_runs_the_same_hook(verb, monkeypatch):
    ran = []
    monkeypatch.setattr(doorcli, "hooked_by",
                        lambda name, v: ran.append((name, v)) or 0)
    monkeypatch.setattr(sys, "argv", ["agentweft", "mcp", verb])
    assert doorcli.cmd_mcp() == 0
    monkeypatch.setattr(sys, "argv", ["agentweft", "client", "claude-code",
                                      verb])
    assert doorcli.cmd_client() == 0
    assert ran == [("claude-code", verb)] * 2


def test_a_client_with_no_such_hook_or_no_such_name_says_so(monkeypatch,
                                                            capsys):
    monkeypatch.setattr(sys, "argv", ["agentweft", "client", "mcp", "guard"])
    assert doorcli.cmd_client() == 1
    assert "mcp has no guard hook" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["agentweft", "client", "nosuch",
                                      "hello"])
    assert doorcli.cmd_client() == 1
    assert "there are: claude-code, mcp" in capsys.readouterr().out
