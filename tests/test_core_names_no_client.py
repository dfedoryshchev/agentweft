"""the supervisor surface (agentweft/mcp, agentweft/runner and the neutral
modules of agentweft/clients) holds no word a client adapter declares as its
own beyond the pinned count: its display name, its tool names, its hook
event names, its envelope and payload keys, its settings paths. a new hit
fails; a pinned hit that is gone must leave the pin, so the pin only
shrinks."""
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
        text = path.read_text(encoding="utf-8")
        found = {}
        for word, p in PATTERNS:
            n = len(p.findall(text))
            if n:
                found[word] = n
        if found:
            out[path.relative_to(ROOT).as_posix()] = found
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
