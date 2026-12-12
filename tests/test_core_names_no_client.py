"""the supervisor surface (agentweft/mcp, agentweft/runner and the neutral
modules of agentweft/clients) holds no word a client adapter declares as its
own: its display name, its tool names, its hook event names, its envelope
and payload keys, its settings paths. what is not a client's word though it
reads as one is named in OTHERS with the reason; what is left to move is in
the pin beside this file, which only shrinks. the old `agentweft.mcp`
modules the client adapter's moved out of are imports and nothing else."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIN = Path(__file__).with_name("core_client_words.json")
SURFACE = ("agentweft/mcp", "agentweft/runner", "agentweft/clients")

DISPLAY = ("Claude Code",)
NAMES = ("claude-code",)
TOOLS = ("Read", "Glob", "Grep", "LS", "NotebookRead", "WebFetch",
         "WebSearch", "TodoWrite", "ToolSearch", "TaskStop", "TaskOutput",
         "AskUserQuestion", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet",
         "ListMcpResourcesTool", "ReadMcpResourceTool", "LSP", "CronList",
         "ListAgents", "WaitForMcpServers", "Skill", "Bash", "PowerShell",
         "Edit", "Write", "MultiEdit", "NotebookEdit", "Monitor",
         "mcp__", "mcp__plugin_")
EVENTS = ("PreToolUse", "SessionStart", "Elicitation")
KEYS = ("systemMessage", "hookSpecificOutput", "hookEventName",
        "additionalContext", "tool_name", "tool_input", "transcript_path",
        "session_id", "isMeta", "task-notification")
SETTINGS = ("enabledPlugins", "installed_plugins", ".claude-plugin",
            "hooks.json", "/tasks")
WORDS = DISPLAY + NAMES + TOOLS + EVENTS + KEYS + SETTINGS

# the model CLI is a model adapter (`providers/cli_provider.py`), not a
# client: its name, and the tools a model step calls in it, are the run's
MODEL_CLI = "Claude Code CLI"
MODEL_TOOLS = "the tools a model step calls in the model CLI"
OTHERS = {
    ("agentweft/runner/handoff.py", "Read"): MODEL_TOOLS,
    ("agentweft/runner/handoff.py", "Grep"): MODEL_TOOLS,
    ("agentweft/runner/handoff.py", "Glob"): MODEL_TOOLS,
    ("agentweft/runner/handoff.py", "Bash"): MODEL_TOOLS,
    ("agentweft/runner/retro.py", "Write"): MODEL_TOOLS,
    ("agentweft/runner/retro.py", "Edit"): MODEL_TOOLS,
    ("agentweft/runner/retro.py", "MultiEdit"): MODEL_TOOLS,
    ("agentweft/runner/retro.py", "NotebookEdit"): MODEL_TOOLS,
    ("agentweft/runner/output.py", "Claude Code"):
        "the model CLI's output format the run's own mirrors",
    ("agentweft/runner/chain.py", "Read"): "chain.py's own class, no tool",
    ("agentweft/clients/__init__.py", "claude-code"):
        "core's adapter table, as pyproject's entry points declare it",
}
SHIMS = ("guard", "notice", "hooked")


def pattern(word):
    right = "(?![A-Za-z0-9_])" if word[-1].isalnum() else ""
    flags = re.I if word in DISPLAY else 0
    return re.compile("(?<![A-Za-z0-9_])" + re.escape(word) + right, flags)


PATTERNS = [(w, pattern(w)) for w in WORDS]


def surface():
    for top in SURFACE:
        folder = ROOT / top
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.py")):
            yield path


def hits():
    out = {}
    for path in surface():
        name = path.relative_to(ROOT).as_posix()
        text = re.sub(re.escape(MODEL_CLI), "", path.read_text(
            encoding="utf-8"), flags=re.I)
        found = {}
        for word, p in PATTERNS:
            n = len(p.findall(text))
            if n and (name, word) not in OTHERS:
                found[word] = n
        if found:
            out[name] = found
    return out


def test_no_client_word_in_core_beyond_the_pin():
    pinned = json.loads(PIN.read_text(encoding="utf-8"))
    now = hits()
    new = []
    gone = []
    for path in sorted(set(now) | set(pinned)):
        have, kept = now.get(path, {}), pinned.get(path, {})
        for word in sorted(set(have) | set(kept)):
            if have.get(word, 0) > kept.get(word, 0):
                new.append("%s: %s %d > pinned %d" % (
                    path, word, have.get(word, 0), kept.get(word, 0)))
            elif have.get(word, 0) < kept.get(word, 0):
                gone.append("%s: %s %d < pinned %d" % (
                    path, word, have.get(word, 0), kept.get(word, 0)))
    assert not new, "a client's word in core: " + "; ".join(new)
    assert not gone, "shrink the pin: " + "; ".join(gone)


def test_the_pin_names_only_words_the_test_reads():
    pinned = json.loads(PIN.read_text(encoding="utf-8"))
    for path, found in pinned.items():
        assert path.startswith(SURFACE), path
        assert set(found) <= set(WORDS), path


def test_every_other_use_still_stands():
    for (path, word), why in OTHERS.items():
        text = (ROOT / path).read_text(encoding="utf-8")
        assert pattern(word).search(text), (path, word, why)


def test_core_reads_no_client_module_through_the_old_names():
    old = re.compile(r"agentweft\.mcp import [^\n]*\b(" + "|".join(SHIMS)
                     + r")\b|agentweft\.mcp\.(" + "|".join(SHIMS) + r")\b")
    for path in surface():
        assert not old.search(path.read_text(encoding="utf-8")), path.name


def test_the_old_mcp_modules_are_imports_alone():
    for name in SHIMS:
        text = (ROOT / "agentweft" / "mcp" / (name + ".py")).read_text(
            encoding="utf-8")
        code = text.split('"""')[-1]
        lines = [l for l in code.split("\n") if l.strip()]
        assert lines[0] == "import sys", name
        assert re.fullmatch(r"from agentweft\.clients\.claude_code import"
                            r" \w+", lines[1]), name
        assert re.fullmatch(r"sys\.modules\[__name__\] = \w+", lines[2]), name
        assert len(lines) == 3, name
