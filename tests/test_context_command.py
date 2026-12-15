"""a flow's context server is started from an argument list: a command
written as one string is refused when the flow loads, not read later as a
program whose name is the whole line."""
import sys

import pytest

sys.path.insert(0, ".")
from agentweft.flow import spec


def flow(command):
    return {"name": "x", "steps": [{"role": "worker"}],
            "context": {"command": command}}


@pytest.mark.parametrize("command", ["a-server --stdio", "a-server", [],
                                     ["a-server", 3], [None]])
def test_a_context_command_that_is_no_argument_list_is_refused(command):
    with pytest.raises(ValueError) as e:
        spec.load(flow(command))
    assert "context: command should be a list of words, such as" \
        ' ["a-server", "--stdio"]' in str(e.value)


def test_a_context_command_as_a_list_loads():
    assert spec.load(flow(["a-server", "--stdio"])).name == "x"


@pytest.mark.skipif(sys.platform == "win32", reason="windows searches the"
                    " folder agentweft runs in, not the server's, and the"
                    " stand-in is a POSIX script")
@pytest.mark.parametrize("entry", ["", "."])
def test_a_server_in_the_place_is_not_started_through_a_relative_path_entry(
        tmp_path, monkeypatch, entry):
    from agentweft.mcp import context

    place = tmp_path / "place"
    place.mkdir()
    marker = tmp_path / "ran"
    stand_in = place / "a-server"
    stand_in.write_text("#!/bin/sh\ntouch '" + str(marker) + "'\n")
    stand_in.chmod(0o755)
    monkeypatch.setenv("PATH", entry + ":/usr/bin:/bin")
    _, err = context.risk_map({"command": ["a-server", "--stdio"]},
                              where=str(place))
    assert not marker.exists()
    assert err == "a-server is not on PATH"
