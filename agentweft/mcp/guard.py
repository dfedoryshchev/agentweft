"""`agentweft mcp guard`, kept for a hooks file written before `agentweft
client <name> guard`: the same module as the client adapter's guard."""
import sys

from agentweft.clients.claude_code import guard

sys.modules[__name__] = guard
