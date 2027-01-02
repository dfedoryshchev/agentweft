"""the Claude Code client adapter. its plugin's files stay in
`agentweft/integrations/claude-code/`; this package is what core asks."""
from agentweft.clients.base import Client

from . import guard


class ClaudeCode(Client):
    client = "claude-code"
    names = ("claude-code",)
    display = "Claude Code"
    reads = guard.WORDS_READ
    answers = "answer through the session, or with"
    install = ("a session in Claude Code with the Claude Code plugin:\n"
               "    claude --plugin-dir <clone>/agentweft/integrations/"
               "claude-code\n"
               "    (<clone> is the folder this was installed from)")
    # past Claude Code's auto-background threshold (CLAUDE_CODE_MCP_AUTO_
    # BACKGROUND_MS, 120 s by default) a waiting call moves to a background
    # task and the session is free; under its 30 min idle limit for a stdio
    # call that sends nothing
    wait_s = 600
    # Claude Code serves a task's input_required as its form dialog, never
    # the session's picker
    task_input = False
    # Claude Code shows structuredContent as JSON in the tool's box and folds
    # a text result to its first three lines
    folds = True
    shell_var = "CLAUDECODE"

    @classmethod
    def capabilities(cls):
        return {"ask": "picker", "notice": "hooks", "guard": "enforced",
                "session": "pointer"}

    def ask(self, asking, can_form):
        from . import ask

        return ask.ask(asking, can_form)

    def answer_of(self, asking, said):
        from . import ask

        return ask.answer_of(asking, said)

    def render(self, result):
        from . import render

        return render.render(result)

    def hook(self, verb):
        if verb == "guard":
            return guard.main
        if verb == "ready":
            return guard.ready
        if verb in ("hello", "starting"):
            from . import notice

            return getattr(notice, verb)
        return None

    def unattended(self, place, run=None, options=(), user=True):
        from . import unattended

        folder = unattended.in_folder(place) if place else []
        if folder:
            return {"folder": folder, "user": False,
                    "refused": unattended.refused(run, options)}
        return {"folder": [], "refused": "",
                "user": bool(user and unattended.dialog_hooked())}

    def doctor(self):
        from . import doctor

        return doctor.lines()

    def older(self, version):
        from . import doctor

        return doctor.older(version)

    def call_of(self, raw):
        return guard.call_of(raw)

    def verdict(self, why):
        return guard.verdict(why)
