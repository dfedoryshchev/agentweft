"""kept for the callers that read the unattended-answer check here: the same
module as the client adapter's."""
import sys

from agentweft.clients.claude_code import unattended

sys.modules[__name__] = unattended
