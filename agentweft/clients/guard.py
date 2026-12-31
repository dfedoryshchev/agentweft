"""the guard's rule, for any client with a hook that runs before a tool call
and can refuse it. the client's adapter reads its hook payload into a Call
(`base.Client.call_of`: the tool's class, the paths it names, its command
line) and writes the verdict back in its own refuse signal; the judgement is
here.

it refuses a call that may change files under a place a run holds: a tool
in that folder, a path the call names under it, a shell command that names
it from elsewhere. a run holds its place while it works and while it waits
on the operator's answer, since it carries on from the files as it left
them; stopped, failed, cancelled or completed, it holds nothing. a refusal
names the run by its first leg's id, the one `run_start` returned. tools
that only read, the client's tools that touch the session alone, the
client's controls of its own tasks, its own copies of agentweft's skills and
agentweft's own tools go through, and so does a shell line that is,
character for character, one of LANE: agentweft's own read and cancel
commands, typed as listed, by the name or by this install's own full path as
its server gives it (`typed.program`). nothing in a line is parsed: the hook
is not told which shell reads it, and shells split a line differently.

in any folder, it also refuses a line holding an answer's words
(`names_an_answer`), in the command of any tool: `agentweft` or `run.py`
beside `answer` or a stand-alone `mcp`, or `mcp_server`, read after every
quote, escape, separator and non-ASCII character is taken out, so no quoting
or splitting hides them. the one exception is the relayed form, RELAYED,
matched whole. a run's question is the operator's at their terminal, and an
agentweft server of the session's own would answer as their dialog.

what no check on the line can hold: a word built while the line runs (a
variable joined to a word, `$'\\x61nswer'`, a string sum), a script, alias
or function, a program shadowing `agentweft` on the PATH, and a shell
command that reaches a place without naming it. LANE is not open to any of
these (a built word never matches it whole); the answer rule is.

it guards the session, never the run: the run's own gates do not lean on
it, and a session with hooks off loses this and no guarantee. it fails
closed for a tool that may write: a guard that raises refuses it, and so
does one past its own deadline (DEADLINE_S, under the hook's timeout).
"""
import json
import os
import re
import threading
from pathlib import Path

DEADLINE_S = 20
# the classes that pass in a held place
PASS = ("read", "session", "own", "own_skill")
RUN_ID = "[A-Za-z0-9][A-Za-z0-9._-]{0,63}"
NUMBER = "[0-9]{1,6}"
NAME = "[A-Za-z0-9][A-Za-z0-9_-]{0,63}"
# free text cannot be anchored, so a relayed answer's `--text` goes through
# run_answer only
RELAYED = re.compile("agentweft answer " + RUN_ID + " --option " + NAME
                     + " --relayed " + NAME)
LANE = tuple(re.compile(p) for p in (
    "agentweft --help", "agentweft -h",
    "agentweft status " + RUN_ID, "agentweft status " + RUN_ID + " --json",
    "agentweft questions " + RUN_ID,
    "agentweft events " + RUN_ID,
    "agentweft events " + RUN_ID + " --since " + NUMBER,
    "agentweft list", "agentweft list --json", "agentweft list --brief",
    "agentweft doctor", "agentweft doctor --json", "agentweft doctor --brief",
    "agentweft cancel " + RUN_ID)) + (RELAYED,)
DROPPED = re.compile("[^a-z0-9 _./-]")
BLANKS = re.compile("[\t\r\n]")
ALONE_MCP = re.compile("(?<![a-z0-9])mcp(?![a-z0-9])")


def busy(path, holding=None):
    """-> (run, leg or None, state) of the run holding `path` or a folder
    above it, None when none does: a leg holding the place is working, else
    the run's state as `door.holds` reads it. a path on a share no held
    place is on is under none, and is never resolved."""
    from agentweft.guardrails.shellwrite import share_of
    from agentweft.runner import door, taskstate

    holding = door.holds() if holding is None else holding
    share = share_of(str(path))
    if share and share not in [share_of(str(p)) for p in held(holding)]:
        return None
    try:
        here = Path(path).resolve()
    except (OSError, ValueError):
        return None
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


def base_of(cwd):
    return cwd or os.getcwd()


def paths_in(given, base):
    """-> every value of a call's input that reads as a path, a relative
    one under `base`."""
    out = []
    for said in strings(given):
        said = said.strip()
        if not said or "\n" in said or len(said) > 1000:
            continue
        p = Path(said)
        if p.is_absolute() or "/" in said or "\\" in said:
            out.append(str(p if p.is_absolute() else Path(base) / p))
    return out


def targets(call):
    """-> the folders a Call touches: the session's, and the paths it
    names. an unreadable call is judged by the folder the hook runs in,
    which is the session's."""
    return [base_of(call.get("cwd"))] + list(call.get("paths") or [])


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


def refusal(by, where, tool, reads):
    run, leg, state = by
    from agentweft.runner import taskstate

    who = "run " + run + (" (leg " + leg + ")" if leg else "")
    meanwhile = (" meanwhile read files with " + reads + "; agentweft"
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


def judged(call, reads):
    """-> why the Call `call` is refused, "" when it may run; `reads` is
    what the refusal names for reading files meanwhile."""
    if call.get("class") in PASS:
        return ""
    from agentweft.runner import door, typed

    tool, command = call.get("tool"), call.get("command")
    shell = call.get("class") == "shell"
    if isinstance(command, str):
        line = typed.by_name(command)
        if names_an_answer(line):
            return ANSWERS
        if shell and in_lane(line):
            return ""
    holding = door.holds()
    for where in targets(call):
        by = busy(where, holding)
        if by:
            return refusal(by, str(where), str(tool or "this tool"), reads)
    if shell and isinstance(command, str):
        by = named(command, holding)
        if by:
            return refusal(by, "a folder this command names", str(tool),
                           reads)
    return ""


LATE = ("the guard did not finish in time, so it lets no tool through;"
        " agentweft status shows the runs")


def overdue(client, stderr, secs):
    """refuse from a timer once `secs` have gone by, so the guard answers
    before a client that runs the tool when it kills a hook at its
    timeout."""
    said = client.verdict(LATE)

    def late():
        try:
            stderr.write(said["stderr"])
            stderr.flush()
        finally:
            os._exit(said["exit"])

    timer = threading.Timer(secs, late)
    timer.daemon = True
    timer.start()
    return timer


def ready():
    """-> 0 once everything the guard reads with imports here."""
    from agentweft.runner import door

    return 0 if door.holds and door.holder_run else 1


def run(client, stdin, stderr, stdout=None, secs=DEADLINE_S, judge=None):
    """judge the hook payload on `stdin` through `client`'s adapter (or
    `judge`, raw payload -> why) and write its verdict; -> the exit code it
    says."""
    timer = overdue(client, stderr, secs) if secs else None
    try:
        try:
            raw = json.loads(stdin.read() or "null")
        except ValueError:
            raw = None
        try:
            why = judge(raw) if judge is not None else \
                judged(client.call_of(raw), client.reads)
        except Exception as e:
            why = ("the guard could not read where runs work ("
                   + type(e).__name__ + "), so it lets no tool through;"
                   " agentweft status shows the runs")
    finally:
        if timer is not None:
            timer.cancel()
    said = client.verdict(why)
    if said["stdout"] and stdout is not None:
        stdout.write(said["stdout"])
    if said["stderr"]:
        stderr.write(said["stderr"])
    return said["exit"]
