"""a client adapter: what one client of agentweft's sessions (the program a
person drives runs from) decides about presentation, kept out of core. core
says what: ask the operator this, show this notice, guard this folder,
render this result; the adapter says how, in its client's own words, tool
names and hook shapes. it chooses presentation and never trust: it returns
no `by`, it cannot widen the flows or the places a run may use, and every
route it picks is one the transport would have allowed that request anyway.

the shapes it reads and returns are in `schema.py`, each with "v": 1.
"""

CAPABILITIES = {"ask": ("picker", "form", "data"),
                "notice": ("hooks", "none"),
                "guard": ("enforced", "none"),
                "session": ("pointer", "none")}
# the classes a guard's Call puts a tool in; "other" is what a tool the
# adapter does not list gets, and core treats it as able to write
CLASSES = ("read", "session", "own", "own_skill", "shell", "write", "other")


class Client(object):
    # the name it is declared under in the `agentweft.clients` entry points
    client = None
    # every clientInfo name, as the record keeps it (`server.named`), this
    # adapter answers to
    names = ()
    # what product text calls it
    display = ""
    # how long a waiting call holds before it answers "still working"; None
    # for the transport's own bound
    wait_s = None
    # whether a run started from this client comes back as an MCP task where
    # the request declares the tasks extension; False keeps the bounded
    # plain wait
    tasks = True
    # whether a task asks the run's question through `input_required`; False
    # ends the task at the question, its result carrying what `ask` gives,
    # and the answer carries the run on as a new task, one per leg
    task_input = True
    # whether the structured half travels as text below the one line
    # (`server.FOLD`), for a client that shows a structured half as JSON in
    # place of the line
    folds = False
    # the words a guard's refusal names for reading files meanwhile
    reads = "a tool that only reads"
    # where, besides the terminal, the client shows a waiting question again,
    # as the form's last line words it ("from <screen>, or "); "" for none
    later = ""
    # the ways to answer a waiting question `said` names before the
    # terminal's command; None for core's own (`said.ANSWERS`)
    answers = None
    # the usage's words on starting a session in this client, after "then a
    # flow from a terminal, or "; "" for none
    install = ""
    # the environment variable the client sets in each shell it opens, by
    # which doctor knows one from the operator's own; "" for none
    shell_var = ""

    @classmethod
    def capabilities(cls):
        return {"ask": "data", "notice": "none", "guard": "none",
                "session": "none"}

    def hook(self, verb):
        """-> the callable behind `agentweft client <name> <verb>` (guard,
        ready, hello, starting), -> an exit code; None for a hook the
        client does not have. a notice hook (hello, starting) takes
        `stdin` and `stdout`, byte streams, the process's own by default."""
        return None

    def asks(self, who, step, first):
        """-> the first line of a question asked as a form: who asks, at
        which step, and the question's own first line."""
        return who + " at " + step + " asks: " + first

    def ask(self, asking, can_form):
        """-> the Ask for `asking`: the form where the request can show one,
        else the question objects as data."""
        return {"route": "form"} if can_form else {"route": "data"}

    def answer_of(self, asking, said):
        """-> (option or None, text) for what came back to `asking`, None
        for a decline."""
        return None

    def notice(self, kind, facts, raw):
        return {"envelope": None, "stamp": None}

    def call_of(self, raw):
        """-> the guard's Call for a hook payload `raw`: a client with no
        pre-tool hook reads none, so every call is "other" in the folder the
        guard runs in."""
        return {"tool": None, "cwd": None, "class": "other", "paths": [],
                "command": None}

    def verdict(self, why):
        """-> the client's refuse signal for `why`, its pass for ""."""
        if why:
            return {"exit": 2, "stdout": "", "stderr": "agentweft: " + why
                    + "\n"}
        return {"exit": 0, "stdout": "", "stderr": ""}

    def render(self, result):
        """-> the Rendered for a Result: the one line core built for the
        operator, the full view for the model."""
        return {"text": result["line"], "structured": result["view"]}

    def unattended(self, place, run=None, options=(), user=True):
        """-> what could answer a run's question with no person: the files
        under `place` (None for none) that carry such a hook, and the
        refusal said for `run` (its option ids `options`) when they do;
        else whether the operator's own settings do, read only when `user`.
        """
        return {"folder": [], "user": False, "refused": ""}

    def doctor(self):
        """-> the doctor's lines for this client, (level, name, text)
        each."""
        return []

    def older(self, version):
        """-> what the operator is told when this client, at `version`,
        opened the server with the older handshake though it speaks the
        newer: what is lost and the way out; "" for nothing to say."""
        return ""
