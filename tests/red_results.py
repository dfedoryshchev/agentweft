from agentweft.guardrails.gates.base import Result
from agentweft.guardrails.gates.redtest_gate import named_test


def red_on(said):
    """-> what a red-test gate gives for the answer `said`, its test red."""
    r = Result("red-test", True, "red, exit 1")
    r.ids = named_test(said).split()
    return [r]
