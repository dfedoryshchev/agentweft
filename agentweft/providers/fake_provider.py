import json
import threading
from pathlib import Path

from .base import Provider, Reply, register

# the runner's own last step, which a case seldom scripts: unscripted, it
# answers that there is nothing to change and no fact to keep
RETRO = "retro.md"
NOTHING_TO_KEEP = "## change first\n- none\n\nFACTS\nEND FACTS\n"


def write_into(where, writes, hook=None):
    """leave each file of `writes` ({path: content}) in the place, the way a
    model working there would. with no place, or a path that leads out of
    it, nothing is written: the tree the command was started in is never
    the place. with `hook`, the shell-write check's arguments, each file is
    first put to the check as a Write call, and one it refuses is not
    written. -> the writes made."""
    if not writes:
        return writes
    if where is None:
        raise ValueError("an answer that writes files needs a place to write"
                         " them, so " + ", ".join(sorted(writes))
                         + " was not written")
    place = Path(where).resolve()
    targets = []
    for name, content in writes.items():
        target = (place / name).resolve()
        if target != place and place not in target.parents:
            raise ValueError(str(name) + " is outside the place, so it was "
                             "not written")
        if hook is not None and refused(hook, place / name, place):
            continue
        targets.append((name, target, content))
    for _, target, content in targets:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(str(content).encode("utf-8"))
    return {name: content for name, _, content in targets}


def refused(hook, path, place):
    """whether the shell-write check refuses a Write of `path`, as the cli
    would before the tool ran."""
    from agentweft.guardrails import shellwrite

    call = json.dumps({"session_id": None, "tool_name": "Write",
                       "cwd": str(place),
                       "tool_input": {"file_path": str(path)}})
    return shellwrite.decide(hook, call)[0] != 0


@register
class FakeProvider(Provider):
    """replays canned text.

    every test that touched a step used to monkeypatch subprocess.run, which
    meant the tests knew how the call was made. and anyone cloning this could
    not run a single example without a key, which is a bad first five minutes.

    `replies` answers each step from a list of its own, in order, the last
    one again once the list runs out. an answer there is the text or
    {say, writes}, and `writes` are files left in the place before the
    step's gates look at it. a retro it has no list for is answered
    NOTHING_TO_KEEP, whatever else it would say. the retro's writes pass the
    check the cli's retro call is held by first (`cli_provider.retro_hook`),
    so a write the cli would refuse is not made, and one it lets through
    has what the file held kept in the retro's journal first.
    """

    name = "fake"
    adapter = "stub"
    kind = None
    # for the retro's call, the paths its fence could not hold, the repos of
    # their own inside the place and the journal folder, as the cli is
    # handed them; `journaled` is the journal once the retro's call ran
    retro_keep = ()
    retro_whole = ()
    retro_journal = None
    journaled = None
    # each Write the retro's call asked for, as the cli's transcript holds
    # its tool calls; None until a retro asks
    retro_calls = None

    @classmethod
    def capabilities(cls):
        return {"edits_files": True, "grants": "none", "sessions": "none",
                "effort": False, "usage": "none", "cost": "unknown",
                "served_model": "none"}

    def __init__(self, **opts):
        Provider.__init__(self, **opts)
        self.now = threading.local()
        self.gone = {}
        self.lock = threading.Lock()

    def at(self, step, task):
        self.now.step = step

    def scripted(self):
        replies = self.opts.get("replies") or {}
        step = getattr(self.now, "step", None)
        if step not in replies:
            return None
        listed = replies[step]
        if not isinstance(listed, list):
            listed = [listed]
        with self.lock:
            go = self.gone.get(step, 0)
            self.gone[step] = go + 1
        said = listed[min(go, len(listed) - 1)]
        if isinstance(said, dict):
            return said.get("say") or "", said.get("writes") or None
        return said, None

    def ask(self, prompt, timeout=None):
        scripted = self.scripted()
        retro = getattr(self.now, "step", None) == RETRO
        if retro:
            self.journaled = self.retro_journal
            self.retro_calls = []
        if scripted is not None:
            text, writes = scripted
            if retro and writes:
                self.retro_calls = [("Write", str(Path(self.where) / name))
                                    for name in writes]
                from .cli_provider import retro_hook

                writes = write_into(self.where, writes, retro_hook(
                    self.where, self.denials, self.retro_keep,
                    self.retro_whole, self.retro_journal))
            else:
                write_into(self.where, writes)
            return Reply(text, writes=writes)
        if retro:
            return Reply(NOTHING_TO_KEEP)
        canned = self.opts.get("reply")
        if canned:
            return Reply(canned)
        path = self.opts.get("file")
        if path and Path(path).exists():
            return Reply(Path(path).read_text(encoding="utf-8"))
        return Reply(self.opts.get("default", "VERDICT: ok\n\nnothing to report\n"))

    def hooked(self):
        """-> the edit tools, which the retro's writes are put to first, as
        the cli's hook stands on them."""
        from agentweft.guardrails import shellwrite

        return list(shellwrite.EDITORS)

    def edit_calls(self, sessions):
        """-> the retro's Write calls, as `CliProvider.edit_calls` reads them
        off a transcript; None before a retro asked."""
        return None if self.retro_calls is None else list(self.retro_calls)

    def check(self):
        return True, "fake, answers without asking anything"
