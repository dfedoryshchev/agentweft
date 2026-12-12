"""the Claude Code client adapter. its plugin's files stay in
`agentweft/integrations/claude-code/`; this package is what core asks."""
from agentweft.clients.base import Client

from . import guard


class ClaudeCode(Client):
    client = "claude-code"
    names = ("claude-code",)
    display = "Claude Code"
    reads = guard.WORDS_READ

    @classmethod
    def capabilities(cls):
        return {"ask": "form", "notice": "hooks", "guard": "enforced",
                "session": "pointer"}

    def hook(self, verb):
        if verb == "guard":
            return guard.main
        if verb == "ready":
            return guard.ready
        if verb in ("hello", "starting"):
            from . import notice

            return getattr(notice, verb)
        return None

    def call_of(self, raw):
        return guard.call_of(raw)

    def verdict(self, why):
        return guard.verdict(why)
