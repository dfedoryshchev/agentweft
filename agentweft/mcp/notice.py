"""`agentweft mcp hello` and `agentweft mcp starting`, kept for a hooks file
written before `agentweft client <name> hello|starting`: the same module as
the client adapter's notices."""
import sys

from agentweft.clients.claude_code import notice

sys.modules[__name__] = notice
