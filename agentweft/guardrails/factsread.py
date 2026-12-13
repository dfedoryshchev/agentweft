"""a step is handed a file's facts the first time it opens the file.

the brief hands a step the facts of the files named before its prompt is
written: the task's, the spec's, the ones the steps before it named. a file
nobody named, opened halfway through the step, came with nothing. so `claude`
is handed this module as a PostToolUse hook on TOOLS
(`providers/cli_provider.py`), in the run's own `--settings`. after a Read,
Edit or Grep call on one file of the place, the hook looks the file up in
the index of the place's facts the runner wrote when the run's folder was
made (`INDEX`), and returns the ones that hold for it, nearest first, as the
call's `additionalContext`, which the cli hands the model with the call's
result.
each file is looked up once a session; a fact the brief handed, or one handed
on an earlier file of the session, is not handed again, and a project-wide
fact is the brief's alone. every lookup is one json line in the run's
`FILE`: the session, the file, the ids handed. the runner reads the lines of
a step's sessions into its line's `facts_attached`.

a step may also read a file through the shell, so the hook stands on Bash
and PowerShell too: the files a call's readers read (`cat`, `head`, `sed`,
`grep`, ...), by the shapes of the shell-write check
(`guardrails/shellwrite.py`, loaded by its path), are opened as a Read
opens them, once a file a session; a redirect target is written, never
opened. an index whose `shell` key is false hands nothing on a shell call.
a Write is noted with the ids its file holds (`held`) and hands none, and a
line names the ids the cap cut (`cut`), so `causes` can count the facts no
call handed: through a Write only, cut by the cap, or behind a shell call
the hook could not read (`unparsed`).

the runner heals the store once, when the run starts, so a fact the index
calls live may be about lines a step of this run has since changed. before
it hands a live fact, the hook hashes its anchored lines again in the place;
lines no longer there, where they were or moved whole, hand the fact as
stale, after the live ones, with a line saying they changed in this run and
that the file as it is now is the truth (`changed` on its log line). a store
it cannot read hands every live fact so marked, as not checked.

a call the hook cannot read, or an error of its own, hands nothing and stops
nothing: the hook adds what a step reads, it checks nothing.

the module runs as a script, by path, in a process of its own, so nothing at
its top level may import from the package; the scope rules are read from
`orchestrate/facts.py` by its path, and that module imports only the standard
library.
"""
import datetime
import importlib.util
import json
import os
import sys
from pathlib import Path

INDEX = "facts-index.json"
FILE = "facts-read.jsonl"
SHELLS = ("Bash", "PowerShell")
TOOLS = ("Read", "Edit", "Grep", "Write") + SHELLS
# an index holding this key as false hands nothing on a shell call
SHELL_KEY = "shell"
HANDED = "--handed"
# about 400 tokens a file: the step has the file itself open already
CAP = 1500
HEAD = ("facts kept by the runner across runs for {path}, the file you just"
        " opened, that your brief did not hand you:")
CHANGED_SAID = ("  changed in this run: the lines this fact is anchored on"
                " ({0}) are not as they were when the run began. the file as"
                " it is now is the truth; the fact is what it said before.")
UNCHECKED_SAID = ("  not checked in this run: the runner could not read the"
                  " facts store to hash this fact's lines again. the file as"
                  " it is now is the truth.")


def arguments(argv):
    """-> (the place, the index, the log, [the ids the brief handed])."""
    out, handed = [], []
    i = 0
    while i < len(argv):
        if argv[i] == HANDED and i + 1 < len(argv):
            handed.extend(x for x in argv[i + 1].split(",") if x)
            i = i + 2
            continue
        out.append(argv[i])
        i = i + 1
    out = out + [""] * (3 - len(out))
    return out[0], out[1], out[2], handed


def by_path(name, file):
    path = Path(__file__).resolve().parents[1] / file
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def scope_rules():
    return by_path("_scope_rules", "orchestrate/facts.py")


def shell_rules():
    """-> the shell-write check's module, whose reader shapes say which
    files a shell call reads (`shellwrite.shell_reads`)."""
    return by_path("_shell_rules", "guardrails/shellwrite.py")


def below(full, place):
    """-> `full`, a path, from the place when it is a file inside it, ""
    otherwise."""
    full = Path(os.path.realpath(full))
    if not full.is_file():
        return ""
    try:
        return full.relative_to(Path(os.path.realpath(place))).as_posix()
    except ValueError:
        return ""


def target(data, place):
    """-> the path from the place of the one file the call opened, "" for a
    call on a folder, on no file, or outside the place."""
    given = data.get("tool_input") or {}
    raw = given.get("path") if data.get("tool_name") == "Grep" \
        else given.get("file_path") or given.get("notebook_path")
    if not isinstance(raw, str) or not raw:
        return ""
    cwd = data.get("cwd") or os.getcwd()
    return below(os.path.join(cwd, raw), place)


def opened(data, place):
    """-> ([the paths from the place of the files the call opened], whether
    it is a shell call the hook could not read). a shell call opens the
    files its readers read, by the shell-write check's shapes; a redirect
    target is written, never opened."""
    if data.get("tool_name") not in SHELLS:
        rel = target(data, place)
        return ([rel] if rel else []), False
    command = (data.get("tool_input") or {}).get("command")
    if not isinstance(command, str):
        return [], True
    try:
        found, lost = shell_rules().shell_reads(
            command, data.get("cwd") or os.getcwd(),
            data.get("tool_name") == "PowerShell")
    except ValueError:
        return [], True
    rels = [below(p, place) for _, paths in found for p in paths]
    return list(dict.fromkeys(r for r in rels if r)), lost


def seen(log, session):
    """-> (the files looked up in `session`, the ids handed in it). a
    Write's line looks nothing up."""
    files, ids = set(), set()
    for data in lines(log, {session}):
        if not data.get("write") and data.get("path"):
            files.add(data.get("path"))
        ids.update(data.get("facts") or [])
    return files, ids


def lines(log, sessions):
    """-> every line of the log from these sessions."""
    try:
        raw = Path(log).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out = []
    for line in raw.split("\n"):
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("session") in sessions:
            out.append(data)
    return out


def holding(index, rel, skip, rules):
    """-> every index entry that holds for `rel` and is not in `skip`: live
    before stale, nearest first, `important` first within one rank."""
    found = []
    for entry in index.get("facts") or []:
        if entry.get("id") in skip or entry.get("project_wide"):
            continue
        ranks = [r for r in (rules.rank(s, rel)
                             for s in entry.get("scopes") or [])
                 if r is not None]
        if ranks:
            found.append(((not entry.get("live"), min(ranks),
                           not entry.get("important")), entry))
    found.sort(key=lambda p: p[0])
    return [entry for _, entry in found]


def unchanged(place, at, rules):
    """whether the lines of the Anchor `at` are in the place's file as they
    were hashed: where they were, or moved whole to one other place."""
    if rules.escapes(place, at.path):
        return False
    path = Path(place) / at.path
    if not path.is_file():
        return False
    found = rules.text_lines(path)
    n = at.last - at.first + 1
    if at.last <= len(found) and rules.digest(
            found[at.first - 1:at.last]) == at.sha:
        return True
    return sum(1 for i in range(len(found) - n + 1)
               if rules.digest(found[i:i + n]) == at.sha) == 1


def refreshed(place, found, rules):
    """-> (`found` with each live entry whose anchored lines are no longer
    as heal left them at the run's start handed stale, saying so, after the
    live ones; [the ids so marked]). a store that cannot be read marks every
    live entry unchecked."""
    if not any(e.get("live") for e in found):
        return found, []
    try:
        anchors = dict((f.id, rules.anchor_of(f))
                       for f in rules.read(place))
        said = None
    except (OSError, ValueError):
        anchors, said = {}, UNCHECKED_SAID
    out, marked = [], []
    for entry in found:
        at = anchors.get(entry.get("id"))
        if entry.get("live") and (said or at is not None and at.sha
                                  and not unchanged(place, at, rules)):
            entry = dict(entry, live=False, text=(entry.get("text") or "")
                         + "\n" + (said or CHANGED_SAID.format(
                             at.path + ":" + str(at.first) + "-"
                             + str(at.last))))
            marked.append(entry["id"])
        out.append(entry)
    out.sort(key=lambda e: not e.get("live"))
    return out, marked


def capped(found):
    """-> (the entries of `found`, in order, under CAP characters, the ones
    the cap cut)."""
    out, cut, used = [], [], 0
    for entry in found:
        size = len(entry.get("text") or "") + 1
        if used + size > CAP:
            cut.append(entry)
            continue
        out.append(entry)
        used = used + size
    return out, cut


def note(log, session, rel, tool, ids, more=None):
    line = {"time": datetime.datetime.now().isoformat(timespec="seconds"),
            "session": session, "path": rel, "tool": tool, "facts": ids}
    line.update(more or {})
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


def decide(argv, raw):
    """-> what to print on stdout for one PostToolUse call, "" for
    nothing. a Write is noted with the ids its file holds (`held`), and
    hands none."""
    place, index_path, log, handed = arguments(argv)
    data = json.loads(raw)
    tool = data.get("tool_name")
    if tool not in TOOLS or not (place and index_path and log):
        return ""
    rels, lost = opened(data, place)
    session = data.get("session_id") or ""
    if lost:
        note(log, session, None, tool, [], {"unparsed": True})
    files, ids = seen(log, session)
    rels = [r for r in rels if r not in files]
    if not rels:
        return ""
    index = json.loads(Path(index_path).read_text(encoding="utf-8"))
    if tool in SHELLS and index.get(SHELL_KEY) is False:
        return ""
    rules = scope_rules()
    skip = set(handed) | ids
    if tool == "Write":
        for rel in rels:
            note(log, session, rel, tool, [], {"write": True, "held": [
                e["id"] for e in holding(index, rel, skip, rules)]})
        return ""
    said = []
    for rel in rels:
        found, marked = refreshed(place, holding(index, rel, skip, rules),
                                  rules)
        entries, cut = capped(found)
        more = {}
        if cut:
            more["cut"] = [e["id"] for e in cut]
        changed = [e["id"] for e in entries if e["id"] in marked]
        if changed:
            more["changed"] = changed
        note(log, session, rel, tool, [e["id"] for e in entries], more)
        skip.update(e["id"] for e in entries)
        if entries:
            said.extend([HEAD.format(path=rel)] + [e["text"]
                                                   for e in entries])
    if not said:
        return ""
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PostToolUse",
        "additionalContext": "\n".join(said)}})


def causes(folder, sessions):
    """-> what the log says of these sessions' facts that were not handed:
    {"bash": the ids handed on a shell call, "write_only": the ids a
    Write's file held that no call handed, "cut_by_cap": the ids the cap
    cut that no call handed, "unparsed": the shell calls the hook could not
    read}."""
    found = lines(Path(folder) / FILE, sessions)
    handed = set(i for d in found for i in d.get("facts") or [])
    bash = []
    for d in found:
        if d.get("tool") in SHELLS:
            bash.extend(i for i in d.get("facts") or [] if i not in bash)
    held = set(i for d in found if d.get("write") for i in d.get("held")
               or [])
    cut = set(i for d in found for i in d.get("cut") or [])
    return {"bash": bash, "write_only": sorted(held - handed),
            "cut_by_cap": sorted(cut - handed),
            "unparsed": sum(1 for d in found if d.get("unparsed"))}


def attached(folder, sessions):
    """-> the ids the hook handed in these sessions, in the order handed,
    from the run folder's log."""
    path = Path(folder) / FILE
    out = []
    if not path.is_file():
        return out
    for raw in path.read_text(encoding="utf-8", errors="replace").split("\n"):
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("session") in sessions:
            out.extend(i for i in data.get("facts") or [] if i not in out)
    return out


def main():
    try:
        said = decide(sys.argv[1:], sys.stdin.buffer.read().decode(
            "utf-8", errors="replace"))
    except Exception:
        said = ""
    if said:
        sys.stdout.write(said + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
