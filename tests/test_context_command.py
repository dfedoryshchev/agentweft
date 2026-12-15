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
