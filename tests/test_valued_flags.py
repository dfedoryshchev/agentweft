"""a --help or -h that is a flag's value stays that value: the run starts as
it always did. so every flag some reader takes a value for is in
`cli.VALUED`, which is what tells a value from a request for help."""
import io
import re
import sys
from contextlib import redirect_stdout
from pathlib import Path

import pytest

sys.path.insert(0, ".")
from agentweft.runner import cli, goal, sizing, task

RUNNER = Path(cli.__file__).resolve().parent
# its value never starts with a dash: `--resume --help` resumes the newest
# run of the flow and asks for help, as on master
OPTIONAL = ("--resume",)
# claude's own flag, named on the usage's start line
NOT_OURS = ("--plugin-dir",)


def read_with_a_value():
    """-> every flag the runner's readers take a value for."""
    out = set(goal.FLAGS) | set(task.FLAGS) | set(sizing.VALUED)
    for path in RUNNER.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        out |= set(re.findall(r'index\("(--[a-z][a-z-]*)"\)', text))
        out |= set(re.findall(r'\bvalue\("(--[a-z][a-z-]*)"', text))
    usage = io.StringIO()
    with redirect_stdout(usage):
        cli.cmd_help()
    out |= set(re.findall(r'(--[a-z][a-z-]*) ["<]', usage.getvalue()))
    return out - set(OPTIONAL) - set(NOT_OURS)


def test_every_flag_read_with_a_value_is_valued():
    assert sorted(read_with_a_value() - set(cli.VALUED)) == []


@pytest.mark.parametrize("argv", [
    ["agentweft", "fix-with-test", "--task", "x", "--goal", "--help"],
    ["agentweft", "fix-with-test", "--task", "x", "--goal-file", "-h"]])
def test_a_help_that_is_a_goals_value_is_no_request_for_help(argv):
    assert cli.asks_help(argv) is False
