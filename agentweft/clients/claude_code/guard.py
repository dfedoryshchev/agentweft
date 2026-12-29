"""Claude Code's half of the guard (`agentweft client claude-code guard`,
also `agentweft mcp guard`): its tool names in the guard's classes, its hook
payload read into a Call, and its refuse signal. the rule is
`agentweft.clients.guard`.

Claude Code hands the hook the tool call as JSON on stdin; exit 2 refuses
the call and shows stderr to the model. the plugin's second entry, on the
built-in tools that write (WRITES), refuses with a reason when `agentweft`
cannot start at all (not on the path, a broken install). a tool that only
reads, and agentweft's own, are never refused for the guard's own failure:
a session with no `agentweft` to start keeps them. left open: another tool
while `agentweft` cannot start, and a process Claude Code kills at its
timeout before the guard's timer fires; Claude Code then runs the tool.
"""
import sys
from pathlib import Path

from agentweft.clients import guard as rule
from agentweft.clients.guard import (ANSWERS, DEADLINE_S, LANE, LATE,
                                     RELAYED, base_of, busy, in_lane, key,
                                     names_an_answer, paths_in, ready,
                                     waits_on)

__all__ = ["ANSWERS", "DEADLINE_S", "LANE", "LATE", "RELAYED", "busy",
           "in_lane", "key", "names_an_answer", "ready", "waits_on",
           "REFUSE", "READS", "TASKS", "SESSION", "SKILL", "SKILLS", "OWN",
           "SHELLS", "WRITES", "own_skills", "own_skill", "call_of",
           "verdict", "judged", "main"]

REFUSE = 2
READS = ("Read", "Glob", "Grep", "LS", "NotebookRead", "WebFetch",
         "WebSearch", "TodoWrite", "ToolSearch")
# its controls of its own tasks: a stop of an agentweft task is a cancel the
# server records
TASKS = ("TaskStop", "TaskOutput")
# its tools that touch the session alone, never a file: asking the operator,
# its own task list, MCP resources, language server reads, the lists of its
# scheduled prompts and agents
SESSION = ("AskUserQuestion", "TaskCreate", "TaskUpdate", "TaskList",
           "TaskGet", "ListMcpResourcesTool", "ReadMcpResourceTool", "LSP",
           "CronList", "ListAgents", "WaitForMcpServers")
# a skill's injected shell lines run as it loads, with no tool-use hook in
# front of them, so only the plugin's own skills pass in a held place, each
# matched whole: a skill outside the plugin may itself be given a name that
# starts with the plugin's
SKILL = "Skill"
SKILLS = Path(__file__).resolve().parents[2] / "integrations" / \
    "claude-code" / "skills"
# the server's key in the plugin's .mcp.json and the plugin's name in its
# manifest: Claude Code names the tools mcp__<key>__ when the server is
# configured by hand, mcp__plugin_<name>_<key>__ when the plugin loads it
SERVER = "agentweft"
PLUGIN = "agentweft"
OWN = ("mcp__" + SERVER + "__", "mcp__plugin_" + PLUGIN + "_" + SERVER + "__")
# the server's tools (`server.TOOLS`): another server's own key may open with
# this one's (`agentweft__files`), so its tools do too
TOOLS = ("run_start", "run_wait", "run_answer", "run_cancel", "run_offer")
SHELLS = ("Bash", "PowerShell")
WRITES = SHELLS + ("Edit", "Write", "MultiEdit", "NotebookEdit")
WORDS_READ = "Read, Glob or Grep"


def own_skills():
    """-> the names Claude Code gives the plugin's own skills,
    `<plugin>:<name>`: a folder of SKILLS each, named by its SKILL.md
    frontmatter's `name`, else by the folder."""
    names = set()
    try:
        folders = sorted(SKILLS.iterdir())
    except OSError:
        return names
    for folder in folders:
        try:
            text = (folder / "SKILL.md").read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        name = folder.name
        if text.startswith("---"):
            for line in text.split("---", 2)[1].splitlines():
                k, _, value = line.partition(":")
                if k.strip() == "name" and value.strip():
                    name = value.strip().strip("'\"")
        names.add(PLUGIN + ":" + name)
    return names


def own_skill(call):
    """whether the call loads one of the plugin's own skills."""
    if call.get("tool_name") != SKILL:
        return False
    given = call.get("tool_input")
    name = given.get("skill") if isinstance(given, dict) else None
    return isinstance(name, str) and name in own_skills()


def class_of(raw):
    tool = raw.get("tool_name")
    if not isinstance(tool, str):
        return "other"
    if tool in READS:
        return "read"
    if tool in TASKS or tool in SESSION:
        return "session"
    if tool in [own + name for own in OWN for name in TOOLS]:
        return "own"
    if own_skill(raw):
        return "own_skill"
    if tool in SHELLS:
        return "shell"
    if tool in WRITES:
        return "write"
    return "other"


def call_of(raw):
    """-> the guard's Call for a PreToolUse payload `raw`."""
    if not isinstance(raw, dict):
        return {"tool": None, "cwd": None, "class": "other", "paths": [],
                "command": None}
    kind = class_of(raw)
    given = raw.get("tool_input")
    command = given.get("command") if isinstance(given, dict) else None
    cwd = raw.get("cwd")
    paths = [] if kind == "shell" else paths_in(given, base_of(cwd))
    return {"tool": raw.get("tool_name"), "cwd": cwd, "class": kind,
            "paths": paths,
            "command": command if isinstance(command, str) else None}


def verdict(why):
    if why:
        return {"exit": REFUSE, "stdout": "", "stderr": "agentweft: " + why
                + "\n"}
    return {"exit": 0, "stdout": "", "stderr": ""}


def judged(raw):
    """-> why the PreToolUse payload `raw` is refused, "" when it may
    run."""
    return rule.judged(call_of(raw), WORDS_READ)


def main(stdin=None, stderr=None, secs=DEADLINE_S):
    from . import ClaudeCode

    return rule.run(ClaudeCode(), stdin or sys.stdin, stderr or sys.stderr,
                    secs=secs, judge=lambda raw: judged(raw))
