"""`agentweft mcp guard`: the plugin's guard hook. before any tool of a
session runs, it refuses one that may change files under a place a run
holds: a tool in that folder, a path the call names under it, a shell
command that names it from elsewhere. a run holds its place while it works
and while it waits on the operator's answer, since it carries on from the
files as it left them; stopped, failed, cancelled or completed, it holds
nothing. a refusal names the run by its first leg's id, the one `run_start`
returned. tools that only read, Claude Code's task controls, its tools that
touch the session alone (a question to the operator, its task list), the
plugin's own skills and agentweft's own tools under either name Claude Code
gives them go through, and so does
a shell line that is, character for character, one of LANE: agentweft's own
read and cancel commands, typed as listed. nothing in a line is parsed:
the hook is not told which shell reads it (bash, Git Bash, PowerShell, a
native command line behind it), and those split a line differently.

in any folder, it also refuses a line holding an answer's words
(`names_an_answer`), in the `command` of any tool, since more tools than
the shells run one (Monitor): `agentweft` or `run.py` beside `answer` or a
stand-alone `mcp`, or `mcp_server`, read after every quote, escape,
separator and non-ASCII character is taken out, so no quoting or splitting
hides them. the one exception is the relayed form, RELAYED, matched whole.
a run's question is the operator's at their terminal, and an agentweft
server of the session's own would answer as their dialog.

what no check on the line can hold: a word built while the line runs (a
variable joined to a word, `$'\\x61nswer'`, a PowerShell string sum), a
script, alias or function, a program shadowing `agentweft` on the PATH, and
a shell command that reaches a place without naming it. LANE is not open to
any of these (a built word never matches it whole); the answer rule is.

it guards the session, never the run: the run's own gates do not lean on
it, and a session with hooks off loses this and no guarantee. Claude Code
hands the hook the tool call as JSON on stdin; exit 2 refuses the call and
shows stderr to the model. it fails closed for a tool that may write: a
guard that raises refuses it, one past its own deadline (DEADLINE_S, under
the hook's timeout) refuses, and the plugin's second entry, on the built-in
tools that write (WRITES), refuses with a reason when `agentweft` cannot
start at all (not on the path, a broken install). a tool that only reads,
and agentweft's own, are never refused for the guard's own failure: a
session with no `agentweft` to start keeps them. left open: another tool
while `agentweft` cannot start, and a process Claude Code kills at its
timeout before the guard's timer fires; Claude Code then runs the tool.
"""
import json
import os
import re
import sys
import threading
from pathlib import Path

REFUSE = 2
DEADLINE_S = 20
READS = ("Read", "Glob", "Grep", "LS", "NotebookRead", "WebFetch",
         "WebSearch", "TodoWrite", "ToolSearch")
# Claude Code's controls of its own tasks: a stop of an agentweft task is a
# cancel the server records
TASKS = ("TaskStop", "TaskOutput")
# Claude Code's tools that touch the session alone, never a file: asking the
# operator, its own task list, MCP resources, language server reads, the
# lists of its scheduled prompts and agents
SESSION = ("AskUserQuestion", "TaskCreate", "TaskUpdate", "TaskList",
           "TaskGet", "ListMcpResourcesTool", "ReadMcpResourceTool", "LSP",
           "CronList", "ListAgents", "WaitForMcpServers")
# a skill's injected shell lines run as it loads, with no tool-use hook in
# front of them, so only the plugin's own skills pass in a held place, each
# matched whole: a skill outside the plugin may itself be given a name that
# starts with the plugin's
SKILL = "Skill"
SKILLS = Path(__file__).resolve().parents[1] / "integrations" / \
    "claude-code" / "skills"
# the server's key in the plugin's .mcp.json and the plugin's name in its
# manifest: Claude Code names the tools mcp__<key>__ when the server is
# configured by hand, mcp__plugin_<name>_<key>__ when the plugin loads it
SERVER = "agentweft"
PLUGIN = "agentweft"
OWN = ("mcp__" + SERVER + "__", "mcp__plugin_" + PLUGIN + "_" + SERVER + "__")
SHELLS = ("Bash", "PowerShell")
WRITES = SHELLS + ("Edit", "Write", "MultiEdit", "NotebookEdit")
RUN_ID = "[A-Za-z0-9][A-Za-z0-9._-]{0,63}"
NUMBER = "[0-9]{1,6}"
NAME = "[A-Za-z0-9][A-Za-z0-9_-]{0,63}"
# free text cannot be anchored, so a relayed answer's `--text` goes through
# run_answer only
RELAYED = re.compile("agentweft answer " + RUN_ID + " --option " + NAME
                     + " --relayed " + NAME)
LANE = tuple(re.compile(p) for p in (
    "agentweft --help", "agentweft -h",
    "agentweft status", "agentweft status --json",
    "agentweft status " + RUN_ID, "agentweft status " + RUN_ID + " --json",
    "agentweft questions " + RUN_ID,
    "agentweft events " + RUN_ID,
    "agentweft events " + RUN_ID + " --since " + NUMBER,
    "agentweft list", "agentweft list --json",
    "agentweft doctor", "agentweft doctor --json",
    "agentweft cancel " + RUN_ID)) + (RELAYED,)
DROPPED = re.compile("[^a-z0-9 _./-]")
BLANKS = re.compile("[\t\r\n]")
ALONE_MCP = re.compile("(?<![a-z0-9])mcp(?![a-z0-9])")


def busy(path, holding=None):
    """-> (run, leg or None, state) of the run holding `path` or a folder
    above it, None when none does: a leg holding the place is working, else
    the run's state as `door.holds` reads it."""
    from agentweft.runner import door, taskstate

    try:
        here = Path(path).resolve()
    except (OSError, ValueError):
        return None
    holding = door.holds() if holding is None else holding
    for p in [here] + list(here.parents):
        by = door.holder_run(p)
        if by is not None:
            run, leg = by
            return (run or "(a leg starting)", leg if leg != run else None,
                    taskstate.WORKING)
        if p in holding:
            run, state = holding[p]
            return run, None, state
    return None


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            for s in strings(v):
                yield s
    elif isinstance(value, list):
        for v in value:
            for s in strings(v):
                yield s


def targets(call):
    """-> the folders a tool call touches: the session's, and every value
    the call gives that reads as a path. an unreadable call is judged by
    the folder the hook runs in, which is the session's."""
    if not isinstance(call, dict):
        return [os.getcwd()]
    out = [call.get("cwd") or os.getcwd()]
    if call.get("tool_name") in SHELLS:
        return out
    for said in strings(call.get("tool_input")):
        said = said.strip()
        if not said or "\n" in said or len(said) > 1000:
            continue
        p = Path(said)
        if p.is_absolute() or "/" in said or "\\" in said:
            out.append(str(p if p.is_absolute() else Path(out[0]) / p))
    return out


def folded(text):
    return os.path.normcase(text.replace("\\", "/")).replace("\\", "/")


def held(holding):
    """-> {place: (run, leg or None, state)} for every place a run holds
    (`door.holds`) or a leg holds."""
    from agentweft.runner import door, taskstate

    out = dict((p, (run, None, state)) for p, (run, state) in holding.items())
    legs = Path(door.state.RUNS) / door.LEGS
    for lock in legs.glob("place-*.lock") if legs.is_dir() else []:
        try:
            place = json.loads(lock.read_text(encoding="utf-8")).get("place")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(place, str) and place:
            by = door.holder_run(place)
            if by is not None:
                run, leg = by
                out[Path(place)] = (run or "(a leg starting)",
                                    leg if leg != run else None,
                                    taskstate.WORKING)
    return out


def named(command, holding):
    """-> (run, leg or None, state) of the run holding a place `command`
    names, None for none."""
    said = folded(command)
    for place, by in held(holding).items():
        if folded(str(place)) in said:
            return by
    return None


def key(command):
    """-> the line lowercased, a tab or line break as a space, and every
    character but `a-z 0-9 space _ . / -` taken out: more than any shell in
    play removes from a word, so a word it reads is a run of letters here."""
    return DROPPED.sub("", BLANKS.sub(" ", command.lower()))


def names_an_answer(command):
    """whether a shell line holds an answer's words (`agentweft` or
    `run.py` with `answer` or a stand-alone `mcp`, or `mcp_server`) in its
    key, unless the raw line is RELAYED whole."""
    if RELAYED.fullmatch(command):
        return False
    said = key(command)
    if "mcp_server" in said:
        return True
    return ("agentweft" in said or "run.py" in said) and \
        ("answer" in said or ALONE_MCP.search(said) is not None)


def in_lane(command):
    return any(p.fullmatch(command) for p in LANE)


WAITS_ON = {"budget": "a raise of its spend cap"}


def waits_on(asked):
    """-> what a run waiting on the operator waits on, read off its open
    question object (`door.questions`): a budget park asks for a raise of
    its cap, every other stop asks a question."""
    kind = asked.get("kind") if isinstance(asked, dict) else None
    return WAITS_ON.get(kind, "a question")


def asked_of(run):
    from agentweft.runner import door

    try:
        return (door.questions(run) or [None])[0]
    except Exception:
        return None


def refusal(by, where, tool):
    run, leg, state = by
    from agentweft.runner import taskstate

    who = "run " + run + (" (leg " + leg + ")" if leg else "")
    meanwhile = (" meanwhile read files with Read, Glob or Grep; agentweft"
                 " status " + run + ", agentweft events " + run + " and the"
                 " other listed agentweft read and cancel commands, typed"
                 " exactly, pass.")
    if state == taskstate.INPUT:
        return (who + " is waiting on " + waits_on(asked_of(run)) + " in "
                + where + "; "
                + tool + " may change files under it, and the run carries on"
                " from the files as it left them. relay the operator's answer"
                " with run_answer, or cancel it (run_cancel " + run + ")"
                " first." + meanwhile)
    return (who + " is working in " + where + "; " + tool + " may change"
            " files under it. follow it with run_wait " + run + " or stop it"
            " with run_cancel " + run + " first." + meanwhile)


ANSWERS = ("a run's question is the operator's to answer at their own"
           " terminal, and an agentweft server started here would answer as"
           " their dialog. use run_answer to relay their answer, or show"
           " them the question (agentweft questions <run>).")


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
                key, _, value = line.partition(":")
                if key.strip() == "name" and value.strip():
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


def judged(call):
    """-> why the call is refused, "" when it may run."""
    tool = call.get("tool_name") if isinstance(call, dict) else None
    if isinstance(tool, str) and (tool in READS or tool in TASKS
                                  or tool in SESSION or tool.startswith(OWN)
                                  or own_skill(call)):
        return ""
    from agentweft.runner import door

    given = call.get("tool_input") if isinstance(call, dict) else None
    command = given.get("command") if isinstance(given, dict) else None
    if isinstance(command, str) and names_an_answer(command):
        return ANSWERS
    if tool in SHELLS and isinstance(command, str) and in_lane(command):
        return ""
    holding = door.holds()
    for where in targets(call):
        by = busy(where, holding)
        if by:
            return refusal(by, str(where), str(tool or "this tool"))
    if tool in SHELLS and isinstance(command, str):
        by = named(command, holding)
        if by:
            return refusal(by, "a folder this command names", str(tool))
    return ""


LATE = ("the guard did not finish in time, so it lets no tool through;"
        " agentweft status shows the runs")


def overdue(stderr, secs):
    """refuse from a timer once `secs` have gone by: Claude Code runs the
    tool when it kills a hook at its timeout, so the guard answers first."""
    def late():
        try:
            stderr.write("agentweft: " + LATE + "\n")
            stderr.flush()
        finally:
            os._exit(REFUSE)

    timer = threading.Timer(secs, late)
    timer.daemon = True
    timer.start()
    return timer


def ready():
    """-> 0 once everything the guard reads with imports here."""
    from agentweft.runner import door

    return 0 if door.holds and door.holder_run else 1


def main(stdin=None, stderr=None, secs=DEADLINE_S):
    stdin = stdin or sys.stdin
    stderr = stderr or sys.stderr
    timer = overdue(stderr, secs) if secs else None
    try:
        try:
            call = json.loads(stdin.read() or "null")
        except ValueError:
            call = None
        try:
            why = judged(call)
        except Exception as e:
            why = ("the guard could not read where runs work ("
                   + type(e).__name__ + "), so it lets no tool through;"
                   " agentweft status shows the runs")
    finally:
        if timer is not None:
            timer.cancel()
    if why:
        stderr.write("agentweft: " + why + "\n")
        return REFUSE
    return 0
