"""`retro: true` on a flow: one last step after every run that ends, once
the handoff is written. it reads the run's record - why each failed attempt
failed, each gate that could not do its job, each shell write a step went on
after being refused, what each step handed over, where the record holds what
each step's reasons led to (never the reasons' own words), the rulings
written, the files changed, the project's facts that are stale or hold for
those files, and the docs that name a changed file or a name the diff took
out or put in - and writes runs/<run id>/retro.md: what failed, why, which gate or
prompt to change, whether each named doc is current, and a FACTS block of
what the project's facts should become, a doc or test that should change
among them as a nice-to-do ticket on its one file.

the role (`roles/library/retro.md`) is handed this run's facts; the skill
(`skills/retro/`) is the procedure. the FACTS block is the one part the
runner acts on (`runner/upkeep.py`): it writes each fact and ticket that
holds against the record into facts/ and proposes the rest; the runner
changes no other file of the tree for it. when the retro's call could
write, what its go left changed in the tree is read off the files' bytes
and held to a fence (`guardrails/retrofence.py`): a doc or a process note
stays, anything else is put back as it was before the go. none of it
is staged: under `commits: wip` or `squash`, on a run
whose steps all passed, it is one commit of its own, `retro: ...`, after
the task's. a retro that fails is its own line in steps.jsonl, never a
different outcome for the run.
"""
import json
import re
import types
from pathlib import Path

from agentweft.flow.spec import CONDITIONAL, parks_on_fallback, step_id
from agentweft.guardrails import (factsguard, police, retroedits, retrofence,
                                  rulings)
from agentweft.guardrails.budget import REACHED
from agentweft.orchestrate import decisions, facts
from agentweft.providers import connectors
from agentweft.roles import resolver

from . import (asking, duplicates, handoff, investigate, lead, manifest,
               settings, state, stops, summary, trace, upkeep)
from .errors import Fatal, Outage
from .upkeep import Maintained, execute  # noqa: F401

ROLE = "retro"
STEP = ROLE + ".md"
FILE = "retro.md"
# it reads the record it is handed and nothing else, so it gets the narrowest
# grant a step can have, whatever the flow's own steps were granted
GRANT = ["read"]
# on a run it may edit: no shell, since a shell writes where no grant can say,
# and the runner runs the tests the retro leaves itself
EDIT_GRANT = ["read", "grep", "write", "edit"]
EDITS = "retro_edits"
ON, OFF, OBSERVE = "on", "off", "observe"
EDITS_MODES = (ON, OFF, OBSERVE)
WRITERS = ("tests", "product")
NOT_GRANTED = "the retro was not granted edits on this run: "
EDITS_OFF = "the flow says retro_edits: off"
NOT_DONE = "the run did not finish"
NO_START_COMMIT = "the place has no start commit"
NO_WRITER = "no step of the flow writes tests or product"
NO_HOOK = ("its call does not go through the edit tools' hook, so no write"
           " could be refused at the call")
PLACE_UNREAD = "the fence could not read the place before the call"
PLACE_TOO_BIG = "the place is too big for the fence to hold a copy of it"
OBSERVED_NOTE = "observed: put back and kept as proposed"
OBSERVING = ("retro_edits: observe, so the edit is put back and kept as"
             " proposed in " + retrofence.PATCH)
# outcomes of a pass that did what it was asked
FINE = ("ok", "asked", "decided", "escalated", trace.WARM)
# the run waits on the provider, the cap, a person who pressed ctrl-c or a
# ruling, and a retro would spend on the very thing it stopped for. the
# failed attempts carry to the leg that ends the run.
HELD = (stops.OUTAGE, stops.BUDGET, stops.INTERRUPT, stops.PARKED,
        stops.CONFLICT)
# a provider that refused a step outright (no credentials, not allowed to run
# here) refuses the retro the same way; the crashed attempt is still a failed
# one for the leg that carries the run on
HOLDS = HELD + (stops.EXCEPTION, stops.BLOCKED)
# what the handoff says of a retro another model answered under
# `on_fallback: park`
HELD_BACK = ("on_fallback: park holds its facts and tickets: none was kept;"
             " what it proposed is in " + FILE)
CRITICAL_HEAD = "## critical tickets, for the lead"
EDITS_HEAD = "## what the runner did with the edits"
LATER_WORDS = "accept it as later"


def on(fm):
    """whether the flow runs the retro at all: `retro: true`, or
    `retro: conditional` on a run that had something to look back at."""
    said = fm.get("retro")
    return said is True or said == CONDITIONAL


def conditional(fm):
    return fm.get("retro") == CONDITIONAL


def trouble(run, lines, issued, worked, changed, looked):
    """-> "" when a conditional retro has something to look back at, else
    why it does not run: the run changed no file, had no failed attempt, no
    gate issue or refused write, and no question. a place outside git cannot
    say what changed, so it counts as changed."""
    asked = any(l.get("outcome") in ("asked", "decided", "escalated")
                or l.get("cause") in (stops.PARKED, stops.CONFLICT)
                for l, _ in looked)
    if lines or issued or worked or changed is None or changed or asked \
            or unheld(looked) \
            or getattr(getattr(run, "kept", None), "written", None):
        return ""
    return ("conditional, and the run changed no file, had no failed attempt,"
            " no gate issue and no question")


def failed(lines):
    """-> the lines of attempts that failed. a redo that only switched the
    cause step on and a stop that waits for someone are not failures."""
    return [l for l in lines if l.get("outcome") not in FINE
            and l.get("cause") not in HELD
            and not (l.get("outcome") == "redo"
                     and l.get("to") == investigate.STEP)]


def recorded(trail, earlier=None, since=True):
    """-> (line, its run folder) for every line of every leg up to this one,
    first leg first, from the last retro's line on: an attempt one retro has
    looked at is not handed to the next. `since` False keeps every line."""
    out = []
    if earlier is not None:
        for leg in manifest.legs(earlier)[0]:
            path = leg / trace.FILE
            if not path.is_file():
                continue
            for raw in path.read_bytes().decode(
                    "utf-8", "replace").split("\n"):
                try:
                    line = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(line, dict):
                    out.append((line, leg))
    out.extend((entry.written or {}, trail.folder)
               for entry, _ in trail.closed)
    seen = [i for i, (l, _) in enumerate(out) if l.get("step") == STEP]
    return out[seen[-1] + 1:] if seen and since else out


def whys(trail, earlier=None):
    """-> one line per failed attempt not yet looked at, in the order they
    ran: its seq, step, outcome and the why on its line."""
    out = []
    lines = recorded(trail, earlier)
    for line, folder in lines:
        if line not in failed([line]):
            continue
        why = line.get("why")
        kept = line.get("file")
        if not why and kept and (folder / kept).is_file():
            why = summary.redo_why((folder / kept).read_bytes().decode(
                "utf-8", "replace"))
        out.append("- seq " + str(line.get("seq")) + " " + str(line.get("step"))
                   + ", " + str(line.get("outcome")) + ": "
                   + stops.flat(why or "no why was written"))
    return out


def issues(lines):
    """-> one line per gate that could not do its job, on the passes not yet
    looked at: its seq, step and what it could not do."""
    out = []
    for line, _ in lines:
        for g in line.get("gates") or []:
            if isinstance(g, dict) and g.get("issue"):
                out.append("- seq " + str(line.get("seq")) + " "
                           + str(line.get("step")) + ": "
                           + stops.flat(g["issue"]))
    return out


def workarounds(lines):
    """-> one line per shell write the hook refused a pass not yet looked
    at, which the step then went on past, from its run folder's denials."""
    from agentweft.guardrails import shellwrite

    out = []
    read = {}
    for line, folder in lines:
        sessions = set([line.get("session")] + [
            t.get("session") for t in line.get("tasks") or []
            if isinstance(t, dict)]) - {None}
        if not sessions:
            continue
        if folder not in read:
            read[folder] = refusals(folder / shellwrite.FILE)
        for said in read[folder]:
            if said.get("session") not in sessions:
                continue
            head = ("- seq " + str(line.get("seq")) + " "
                    + str(line.get("step")) + " went on after the")
            tool = str(said.get("tool"))
            if tool in shellwrite.EDITORS:
                out.append(head + " " + tool + " call" + (
                    " to `" + stops.flat(str(said.get("refused"))) + "`"
                    if said.get("refused") else "") + (
                    ", which the edit-tool check could not read,"
                    if said.get("unread") else "") + " was refused")
            elif said.get("unread"):
                out.append(head + " call `" + stops.flat(str(
                    said.get("command"))) + "`, which the shell-write check"
                    " could not read, was refused")
            else:
                out.append(head + " shell write `" + stops.flat(str(
                    said.get("refused") or said.get("command")))
                    + "` was refused")
    return out


def refusals(path):
    if not path.is_file():
        return []
    out = []
    for raw in path.read_text(encoding="utf-8", errors="replace").split("\n"):
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        if isinstance(data, dict):
            out.append(data)
    return out


HANDED = (("did", "did"), ("assumed", "assumed"), ("tried", "tried"),
          ("doubts", "doubts"), ("adjacent", "found beside the change"))
# one item of the record, as long as it needs to be to be read and no longer
ITEM = 240


def handed(lines):
    """-> a line per DID, ASSUMED, TRIED, DOUBTS and ADJACENT item each pass
    not yet looked at handed over, with its seq and step; a defect found
    beside the change says whether it was fixed and by which test."""
    out = []
    for line, _ in lines:
        block = line.get("handoff") or {}
        if not isinstance(block, dict) or line.get("step") == STEP:
            continue
        for key, word in HANDED:
            for item in block.get(key) or []:
                text = item if isinstance(item, str) else str(item)
                if key == "adjacent":
                    found = summary.beside(text)
                    text = found["defect"] + " - " + summary.beside_said(found)
                out.append("- seq " + str(line.get("seq")) + " "
                           + str(line.get("step")) + " " + word + ": "
                           + stops.flat(text)[:ITEM])
    return out


ALIKE = re.compile(r"\b(?:do|does|did|doing)\s+the\s+same\b"
                   r"|\bsame\s+(?:pattern|approach|convention|shape|way)\b",
                   re.I)


def alike(lines):
    """-> a line per DOUBTS item a pass not yet looked at handed over that
    leaves a gap because other functions or places do the same, with its seq
    and step."""
    out = []
    for line, _ in lines:
        block = line.get("handoff")
        if not isinstance(block, dict) or line.get("step") == STEP:
            continue
        for item in block.get("doubts") or []:
            text = stops.flat(item if isinstance(item, str) else str(item))
            if ALIKE.search(text):
                out.append("- seq " + str(line.get("seq")) + " "
                           + str(line.get("step")) + " doubts: " + text[:ITEM])
    return out


def gave_reasons(lines):
    """-> the lines among `lines` of the passes that gave a reason."""
    return [(line, folder) for line, folder in lines
            if line.get("step") != STEP and line.get("outcome") != trace.WARM
            and isinstance(line.get("handoff"), dict)
            and line["handoff"].get("because")]


# the flow steps a run without a flow spec is read against
NO_FLOW = types.SimpleNamespace(steps=[])


def evidence(run, trail, earlier, lines):
    """-> a line per reason a pass not yet looked at gave that led to
    something the record holds, with its seq and step: where the runner
    found it (`summary.held_at`), never the reason's own words."""
    giving = gave_reasons(lines)
    if not giving:
        return []
    fm = getattr(run, "fm", None) or NO_FLOW
    every = [summary.line_pass(line, folder, {}, fm) for line, folder
             in recorded(trail, earlier, False)
             if line.get("step") != STEP and line.get("outcome") != trace.WARM]
    tree = getattr(run, "tree", None)
    try:
        changes = tree.changes() if tree is not None else {}
    except (OSError, ValueError):
        changes = {}
    try:
        decided = list(run.decided())
    except (OSError, ValueError, AttributeError):
        decided = []
    record = summary.record_of(every, changes, decided, getattr(
        getattr(run, "order", None), "proof", None))
    out = []
    for line, folder in giving:
        for cite in summary.evidence(summary.line_pass(line, folder, {}, fm),
                                     record):
            out.append(("- seq " + str(line.get("seq")) + " "
                        + str(line.get("step")) + " -> "
                        + stops.flat(cite))[:ITEM])
    return out


def ruled(run):
    """-> a line per ruling the runner wrote in this run, any leg."""
    kept = getattr(run, "kept", None)
    out = ["- decisions.md " + str(w.get("at")) + "  " + str(w.get("decided"))
           + " (" + str(w.get("by")) + ")"
           for w in (getattr(kept, "written", None) or [])]
    return out or ["- none"]


BEFORE = "already modified before the run"


def changed_files(run):
    """-> the paths git says the run changed, None outside git. a file that
    was already modified before the run started is the place's, not the
    run's, unless its bytes moved since the start (`summary.BY_RUN`)."""
    from .summary import BY_RUN

    tree = getattr(run, "tree", None)
    try:
        found = tree.changes() if tree is not None else {}
    except (OSError, ValueError):
        return None
    if not found.get("git"):
        return None
    return [f[0] for f in found.get("files") or []
            if not str(f[3]).endswith(BEFORE) or BY_RUN in str(f[3])]


def store_of(run):
    store = getattr(run, "facts", None)
    if store is None:
        store = run.facts = factsguard.Store(
            run.workdir, off=factsguard.lane_off(getattr(run, "fm", None)))
    return store


def fact_line(f):
    return ("- " + f.id + " " + ", ".join(f.scopes) + ": " + f.claim
            + (" (stale: " + f.get("stale") + ")" if f.status == facts.STALE
               else ""))


def kept_facts(store, changed):
    """-> (a line per stale fact, a line per live fact that holds for a file
    the run changed)."""
    found = store.read()
    stale = [fact_line(f) for f in found if f.status == facts.STALE]
    live, seen = [], set()
    for path in changed or []:
        for f in facts.lookup(store.root, path, found=found):
            if f.status == facts.LIVE and f.id not in seen:
                seen.add(f.id)
                live.append(fact_line(f))
    return stale, live


EXIT = re.compile(r"\bexit (-?\d+)")


def gate_runs(lines, fm):
    """-> (command, exit code) for each command and red-test gate the passes
    ran, read off their lines and the flow's own gates."""
    out = []
    for line, folder in lines:
        step = line.get("step")
        declared = [g for s in getattr(fm, "steps", []) or []
                    if step_id(s) == step for g in (s.get("gates") or [])]
        if not declared:
            continue
        kept = line.get("file")
        said = (folder / kept).read_text(encoding="utf-8") \
            if kept and (folder / kept).is_file() else ""
        results = [g for g in line.get("gates") or [] if isinstance(g, dict)]
        commands = summary.gate_commands(fm, step, said, results)
        for i, g in enumerate(declared):
            name = g.get("gate")
            if name not in ("command", "red-test") or i >= len(commands) \
                    or not commands[i]:
                continue
            nth = sum(1 for d in declared[:i] if d.get("gate") == name)
            mine = [r for r in results if r.get("gate") == name]
            if nth < len(mine):
                m = EXIT.search(mine[nth].get("detail") or "")
                if m:
                    out.append((commands[i], int(m.group(1))))
    return out


def pins_of(lines):
    """-> (the tests the last red-first gate that passed in `lines` ran green
    without the change, in its order, the seq and step of its pass); no
    tests when no such gate passed or it ran none green."""
    out = ([], None, None)
    for line, _ in lines:
        for g in line.get("gates") or []:
            if isinstance(g, dict) and g.get("gate") == "red-first" \
                    and g.get("ok") and isinstance(g.get("tests"), list):
                out = ([t["test"] for t in g["tests"] if isinstance(t, dict)
                        and t.get("before") == "green"
                        and isinstance(t.get("test"), str)],
                       line.get("seq"), line.get("step"))
    return out


def record_of(run, trail, earlier):
    """-> the factsguard.Record a FACTS block is held to."""
    try:
        stamps = [d.at.strftime(decisions.STAMP) for d in run.decided()]
    except (OSError, ValueError, AttributeError):
        stamps = []
    return factsguard.Record(run.workdir, start=getattr(run, "start", None),
                             ran=gate_runs(recorded(trail, earlier, False),
                                           getattr(run, "fm", None)),
                             stamps=stamps)


ALIKE_HEAD = ("new tests this run wrote that look alike, a lead read at no"
              " model cost (in one file, their bodies share at least 80% of"
              " their tokens, every string and number counted as one): read"
              " them; where a group checks one behaviour, keep one nice-to-do"
              " on its test file naming its tests, to merge them into one"
              " parametrized test. one such ticket this run, whatever the"
              " groups:")


def parts(looked, rulings, changed, stale, live, cap, docs=(),
          tickets=factsguard.TICKETS, led=(), alike_tests=()):
    """-> (heading, lines) for each part of the record after the failed
    attempts, gate issues and refused writes. `changed` is None outside
    git; `docs` is the docs that name what changed (`retroedits.named`);
    `led` is where the record holds what each step's reasons led to
    (`evidence`); `alike_tests` the groups of new tests that look alike
    (`duplicates.lines`)."""
    return [("what each step handed over, from steps.jsonl:", handed(looked)),
            ("doubts that leave a gap because other functions or places do"
             " the same, from steps.jsonl: read each function or place named"
             " or implied, and name it by file and line in the claim, or say"
             " in one line that the pattern does not hold there:",
             alike(looked)),
            ("what each step's reasons led to, as the runner found it in the"
             " record:", list(led)),
            ("rulings written in this run, from decisions.md:", rulings),
            ("files this run changed, from git:",
             ["- " + p for p in changed] if changed else
             ["- nothing changed in the tree" if changed is not None
              else "- not a git checkout, so what changed is not recorded"]),
            ("docs that name a file or a name this run changed, each to"
             " confirm current or keep a ticket on:", list(docs)),
            ("test coverage a step named as missing, from steps.jsonl: each"
             " the run's tests left uncovered is a nice-to-do on its test"
             " file, or on the code it tests when there is none yet; one"
             " they cover needs nothing:", coverage_named(looked)),
            (ALIKE_HEAD, list(alike_tests)),
            ("facts marked stale, to re-anchor, retire or supersede:", stale),
            ("facts on record for the files this run changed:", live),
            ("fact checks a step's change broke or that could not run,"
             " from steps.jsonl. one still broken stays on the handoff's head"
             " for the operator until it holds or a nice-to-do on the file its"
             " check matched carries it:", unheld(looked)),
            ("new facts this run may write:", ["- " + str(cap)]),
            ("nice-to-do tickets this run may write:",
             ["- " + str(tickets)])]


def diff_of(run, changed):
    """-> the change to the files in `changed` as `git diff` prints it, from
    the start commit to the tree as left, a file git does not track as all
    added; "" when there is no start to diff from."""
    tree = getattr(run, "tree", None)
    start = getattr(getattr(run, "start", None), "start", None) \
        or getattr(tree, "start", None)
    if tree is None or not getattr(tree, "git", False) or not start:
        return ""
    out = summary._diff(tree.root, "--unified=0", start, "--",
                        *changed) or ""
    tracked = set(summary._lines(summary._git(
        tree.root, "ls-files", "--", *changed)))
    for path in changed:
        if path in tracked:
            continue
        try:
            text = (tree.root / path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        out = out + "\n" + "\n".join("+" + l for l in text.split("\n"))
    return out


def named_docs(run, changed, store):
    """-> the lines for the docs of the place that name a file the run
    changed or a name its diff took out or put in; [] when the lane is
    off or nothing changed."""
    if store.off or not changed:
        return []
    gone, put = retroedits.names_of(diff_of(run, changed))
    try:
        return retroedits.named(store.root, relative(run, changed),
                                gone + put, own=store.own)
    except OSError:
        return []


def relative(run, changed):
    """-> `changed`, paths from the top of the repo, as paths from the
    place, the ones outside it left out."""
    tree = getattr(run, "tree", None)
    root, place = getattr(tree, "root", None), getattr(tree, "place", None)
    if root is None or place is None:
        return list(changed)
    out = []
    for rel in changed:
        try:
            out.append((Path(root) / rel).resolve().relative_to(
                Path(place).resolve()).as_posix())
        except ValueError:
            continue
    return out


def alike_found(run):
    """-> the groups of the run's new tests that look alike
    (`duplicates.groups`), [] with no start snapshot to tell them from."""
    start = getattr(run, "start", None)
    if start is None or not getattr(start, "hashed", False):
        return []
    try:
        return duplicates.groups(run.workdir, start.new_test_ids())
    except (OSError, ValueError):
        return []


def coverage_named(lines):
    """-> one line per test coverage a pass not yet looked at named as
    missing, with its seq and step."""
    return ["- seq " + str(line.get("seq")) + " " + str(line.get("step"))
            + ": " + stops.flat(str(n.get("file"))) + " - "
            + stops.flat(str(n.get("what")))
            for line, _ in lines for n in line.get("coverage") or []
            if isinstance(n, dict)]


def unheld(lines):
    """-> one line per fact check a pass not yet looked at broke or could
    not run, with its seq and step."""
    return ["- seq " + str(line.get("seq")) + " " + str(line.get("step"))
            + ": " + str(c.get("fact")) + " " + str(c.get("result")) + ": "
            + stops.flat(str(c.get("check"))) + (" - " + stops.flat(
                str(c["said"])) if c.get("said") else "")
            for line, _ in lines for c in line.get("conformance") or []
            if c.get("result") != "held"]


VIEW = "retro-view"


def view(folder, into=None):
    """-> the path of a copy of the run folder's steps.jsonl with no step's
    own reasons in it, nor what it paid to write context again, written
    under `into` (`<folder>/retro-view` when None) with each answer file a
    line names beside it, the BECAUSE section of every block in it taken out
    (`handoff.without_because`), and the gate record as it is.
    the run's own files keep the reasons."""
    out = Path(into) if into is not None else Path(folder) / VIEW
    out.mkdir(parents=True, exist_ok=True)
    kept = []
    path = Path(folder) / trace.FILE
    raw = path.read_bytes().decode("utf-8", "replace") if path.is_file() \
        else ""
    for text in raw.split("\n"):
        try:
            line = json.loads(text)
        except ValueError:
            continue
        if not isinstance(line, dict):
            continue
        if isinstance(line.get("handoff"), dict) \
                and line["handoff"].get("because"):
            line["handoff"] = dict(line["handoff"], because=[])
        line.pop("written_again", None)
        name = line.get("file")
        if isinstance(name, str) and (Path(folder) / name).is_file():
            copy = out / name
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_text(handoff.without_because(
                (Path(folder) / name).read_text(encoding="utf-8")),
                encoding="utf-8")
        kept.append(json.dumps(line, ensure_ascii=False))
    (out / trace.FILE).write_text("".join(k + "\n" for k in kept),
                                  encoding="utf-8")
    for name in (trace.GATES, "gates.md"):
        if (Path(folder) / name).is_file():
            (out / name).write_bytes((Path(folder) / name).read_bytes())
    return out / trace.FILE


def prompt(run_id, flow, outcome, folder, lines, issued=(), worked=(),
           more=(), record=None, edits=""):
    """-> the role, the skill, then this run's record. `more` is
    (heading, lines) for each further part of it. the handoff is handed
    without the steps' own reasons (`summary.without_reasons`): what each
    led to is in the record as the runner found it (`evidence`). `record`
    is the copy of steps.jsonl the retro is pointed at for every pass in
    full (`view`), `<folder>/retro-view/steps.jsonl` when None; the
    handoff's pointers to the answers and the record name that copy.
    `edits` is whether the retro may edit (`edits_said`), "" to leave it
    unsaid."""
    text = (resolver.role_prompt(STEP).rstrip("\n") + "\n\n"
            + resolver.skill(ROLE).strip("\n") + "\n\n"
            + "this run:\n- run: " + run_id + "\n- flow: " + flow
            + "\n- outcome: " + outcome + "\n"
            + ("- you may edit: " + edits + "\n" if edits else "") + "\n"
            + "why each failed attempt failed, from steps.jsonl:\n"
            + "\n".join(lines or ["- none failed"]) + "\n")
    if issued:
        text = (text + "\ngates that could not do their job, from steps.jsonl:"
                "\n" + "\n".join(issued) + "\n")
    if worked:
        text = (text + "\nrefused tool calls a step went on past, from "
                + "tool-denials.jsonl:\n" + "\n".join(worked) + "\n")
    for heading, said in more:
        if said:
            text = text + "\n" + heading + "\n" + "\n".join(said) + "\n"
    for name, path in (("why.md", folder / "why.md"),
                       (summary.FILE, manifest.newest_handoff(folder))):
        if path.is_file():
            said = path.read_text(encoding="utf-8")
            if name == summary.FILE:
                said = summary.without_again(summary.without_reasons(said))
                if record is None or Path(record).parent == folder / VIEW:
                    run = "runs/" + run_id + "/"
                    said = said.replace(run + "steps/", run + VIEW
                                        + "/steps/").replace(
                        run + trace.FILE, run + VIEW + "/" + trace.FILE)
            text = text + "\n" + name + ":\n\n" + said.rstrip("\n") + "\n"
    return text + "\nevery pass in full: " + str(
        record if record is not None else folder / VIEW / trace.FILE) + "\n"


def held(run, stopped):
    """-> why the retro does not run after this stop, or ""."""
    cause = (stopped or {}).get("cause")
    if cause in HOLDS:
        return "the run stopped on " + cause
    waits = run.budget.ahead(retro=True)
    if waits and waits[0] == REACHED:
        return waits[1]
    return ""


def refused(run):
    """-> why the retro may not start, the way a step may not: its model
    would start in a place a step left an instruction file in."""
    check = getattr(run, "refused", None)
    return check(STEP) if callable(check) else ""


def ask(run, text, used):
    return run.ask(text, STEP, used)


def after(run, trail, run_id, flow, outcome, folder, stopped=None,
          earlier=None):
    """run the retro over the failed attempts, gate issues and refused tool
    calls no retro has looked at yet, this leg's and the legs' before it
    (`earlier`, the run this one picked up), when there are any. nothing it
    does or raises reaches the run's outcome."""
    used = getattr(run, "by_step", {}).get(STEP, getattr(run, "provider",
                                                         None))
    was = getattr(used, "grant", None)
    try:
        look_back(run, trail, run_id, flow, outcome, folder, stopped, earlier)
    except (Exception, KeyboardInterrupt) as e:
        print("retro failed, the run's outcome stands: " + type(e).__name__
              + ": " + str(e))
    finally:
        if used is not None:
            used.grant = was


def look_back(run, trail, run_id, flow, outcome, folder, stopped, earlier):
    from .engine import Answer

    skip = held(run, stopped) or refused(run)
    if skip:
        print("retro not run: " + skip)
        return
    lines = whys(trail, earlier)
    looked = recorded(trail, earlier)
    issued, worked = issues(looked), workarounds(looked)
    changed = changed_files(run)
    if conditional(getattr(run, "fm", None) or {}):
        skip = trouble(run, lines, issued, worked, changed, looked)
        if skip:
            print("retro not run: " + skip)
            return
    store = store_of(run)
    touched = len(store.touched)
    pinned, pin_line = upkeep.pins(store, record_of(run, trail, earlier),
                                   pins_of(recorded(trail, earlier, False)),
                                   run_id)
    stale, live = kept_facts(store, changed)
    store.alike = [] if store.off else alike_found(run)
    used = run.by_step.get(STEP, run.provider)
    mode = getattr(run, "retro_edits", None) or edits_mode(
        getattr(run, "fm", None) or {})
    had = getattr(used, "grant", None)
    not_granted, before = armed(run, used, outcome)
    text = prompt(run_id, flow, outcome, folder, lines, issued, worked,
                  parts(looked, ruled(run), changed, stale, live,
                        0 if store.off else store.cap,
                        named_docs(run, changed, store),
                        0 if store.off else store.tickets,
                        evidence(run, trail, earlier, looked),
                        duplicates.lines(store.alike)),
                  record=view(folder), edits=edits_said(not_granted, mode))
    writes = could_write(used)
    used.retro_keep, used.retro_whole = retrofence.unheld(before)
    opened = retrofence.open_journal(
        folder, run.workdir, head=manifest.tree(run.workdir).get("head")) \
        if writes else None
    used.retro_journal, used.journaled = opened, None
    tried = trace.Attempt()
    used.at(STEP, None)
    if hasattr(run, "read_auth"):
        run.read_auth(used)
    tried.effort = run.effort_for(STEP, used)
    used.going = tried.effort["base"] and tried.effort["asked"]
    print("started " + STEP)
    said, why, seen, answered = "", None, None, False
    try:
        answer = tried.answered(ask(run, text, used))
        answered = True
        said = answer[0]
        if not answer[1]:
            run.charge(text, answer, connectors.label(used),
                       used.asks_for())
            seen, why = policed(run, used, tried, text, folder)
    except (Outage, Fatal) as e:
        run.charge(text, tried.answered(Answer("", False, e.replies,
                                               e.retries)),
                   connectors.label(used), used.asks_for())
        why = type(e).__name__ + ": " + str(e)
    except (Exception, KeyboardInterrupt) as e:
        why = type(e).__name__ + ": " + str(e)
    # a pinned provider serves the lead's pages after this call too
    used.grant = had
    if not answered:
        seen = unpoliced(run)
    if not said and not why:
        why = "nothing came out of " + STEP
    done = Maintained()
    held_back = HELD_BACK if not why and parks_on_fallback(
        getattr(run, "fm", None)) and trace.fell_back(
            trace.fallback([tried])) else None
    fenced = retrofence.Fenced()
    if writes:
        try:
            gate, explained, record = test_gate(run, said), upkeep.edits_of(
                said), record_of(run, trail, earlier)
            broke = ""
        except Exception as e:
            gate = explained = record = None
            broke = retrofence.FAULT + type(e).__name__ + ": " + str(e)
        journal = opened if getattr(used, "journaled", None) else None
        called, denied = calls_of(used, tried, run.workdir) \
            if journal is not None else (None, None)
        fenced = retrofence.hold(before, refuse=broke or (
            "the retro's go failed" if why else
            "on_fallback: park holds the retro's changes" if held_back else
            retrofence.UNDONE if outcome != stops.DONE else
            NOT_GRANTED + not_granted if not_granted else ""),
            tests=gate, explained=explained, record=record, folder=folder,
            journal=journal, called=called, denied=denied)
        if journal is not None and called is None:
            retrofence.said_too(fenced, retrofence.CALLS_UNREAD)
        if opened is not None:
            retrofence.close_journal(opened, fenced)
        if gate is not None and hasattr(trail, "gate_seconds"):
            trail.gate_seconds += gate.seconds
    paged = None
    if fenced.kept() and not why and not held_back:
        try:
            paged = reviewed(run, folder, fenced, before, run_id)
        except Exception as e:
            for item in fenced.kept():
                item["lead"] = lead.UNDECIDED
            retrofence.said_too(fenced, PAGE_UNREAD + type(e).__name__
                                + ": " + str(e))
    if mode == OBSERVE:
        gate = gate if writes else None
        ran = gate.seconds if gate is not None else 0
        observed(fenced, before, gate)
        if gate is not None and hasattr(trail, "gate_seconds"):
            trail.gate_seconds += gate.seconds - ran
    if paged is not None:
        try:
            paged = paged[0], page_ruled(run, fenced, paged[1], run_id)
        except Exception as e:
            paged = paged[0], None
            retrofence.said_too(fenced, PAGE_UNRULED + type(e).__name__
                                + ": " + str(e))
    if not why and not held_back:
        done = kept_up(run, trail, earlier, store, said, run_id)
    went = fall_back(store, record_of(run, trail, earlier), fenced, done,
                     run_id) if not why and not held_back else {}
    for item in fenced.stale:
        if all(item["at"] != s["at"] for s in done.stale):
            done.stale.append(item)
            done.present = True
    if pin_line:
        done.present = True
        done.lines.insert(0, pin_line)
        done.pins = pinned.id if pinned is not None else ""
    led, passes, settled = escalated(run, folder, store, done, run_id) \
        if not why and not held_back else ([], [], [])
    if paged is not None:
        passes.insert(0, paged)
    run.ticketed = [s for id in done.tickets
                    for s in getattr(store.held(id), "scopes", None) or []]
    files = upkeep.files_changed(done, store.touched[touched:], store.root)
    edits = [e["path"] for e in fenced.kept()]
    kept = committed(run, [p for p, _ in files] + edits, done, fenced) \
        if files or edits else None
    patch = retrofence.write_out(fenced, before, folder)
    entry = trail.open(STEP, [tried], used, None, output=said or None)
    entry.police = seen
    entry.held = held_back
    if said:
        entry.past_end = summary.past_end(
            said, getattr(run, "workdir", None)) or None
    if done.present or fenced.entries:
        entry.facts = done.record()
        if kept and kept[0]:
            entry.facts["commit"] = kept[0]
        if fenced.entries:
            entry.facts["edits"] = fenced.record()
    trail.close(entry, "failed" if why else "ok", why=why, planned=False)
    for out, decided in passes:
        asking.lead_pass(trail, run, out, STEP, decided)
    if why:
        print("retro failed, the run's outcome stands: " + why)
        if not pin_line:
            return
    if held_back:
        print(STEP + ": " + held_back)
    told = done.said()
    edited = fenced.lines()
    if not why:
        (folder / FILE).write_text(
            (said if not told else said.rstrip("\n") + "\n" + "\n"
             + upkeep.DONE_HEAD + "\n\n" + "\n".join(told) + "\n")
            + ("" if not edited else "\n" + EDITS_HEAD + "\n\n"
               + "\n".join(edited) + "\n"),
            encoding="utf-8")
    for line in told:
        print("facts: " + line[2:])
    for line in edited:
        print("retro edits: " + line[2:])
    changes = []
    if files or fenced.entries:
        changes = ([upkeep.COMMITTED if kept and kept[0] else upkeep.CHANGES,
                    ""] + ([kept[1]] if kept and kept[1] else [])
                   + handed_edits(fenced, went, kept[0] if kept else None,
                                  patch, run_id)
                   + [line for _, line in files])
        for line in changes[2:]:
            print("retro changed: " + line[2:])
    for line in led:
        print("critical: " + line.strip().lstrip("- "))
    now = manifest.newest_handoff(folder)
    if (told or changes or led) and now.is_file():
        manifest.written_whole(folder / summary.FILE, (
            now.read_text(encoding="utf-8")
            + ("\n" + "\n".join(changes) + "\n" if changes else "")
            + ("\n" + upkeep.SECTION + "\n\n" + "\n".join(told) + "\n"
               if told else "")
            + ("\n" + CRITICAL_HEAD + "\n\n" + "\n".join(led) + "\n"
               if led else "")).encode("utf-8"))
    if stopped:
        first_on_head(folder, settled)
    if not why:
        print("retro: " + str(folder / FILE))


def cut_off(place):
    """-> a line for each path put back or left, under `place`, from the
    journal of a retro whose fence never ran (`retrofence.interrupted`) in
    a run known not to be running now, what was there saved first in that
    run's folder; each such journal is closed after, so it is put back
    once. a path changed since the retro's last write is left, and every
    path when HEAD moved since that run ended. a journal that cannot be
    read, a run whose liveness cannot be told, and a fault on one journal
    each get a line and are left as they are."""
    try:
        here = Path(place).resolve()
        found = sorted(Path(state.RUNS).glob(
            "*/" + retrofence.JOURNAL + "/" + retrofence.JOURNAL_FILE))
    except OSError:
        return []
    out = []
    for path in found:
        where, folder = path.parent, path.parent.parent
        try:
            out.extend(folder.name + ": " + line
                       for line in cut_off_one(where, folder, here))
        except Exception as e:
            out.append(folder.name + ": " + CUT_OFF_FAULT + type(e).__name__
                       + ": " + str(e))
    return out


CUT_OFF_UNREAD = "its journal could not be read, so nothing was put back: "
CUT_OFF_LIVE = ("whether its run is still going cannot be told, so nothing"
                " was put back")
CUT_OFF_FAULT = "putting back its cut-off retro failed, so it is left: "


def cut_off_one(where, folder, here):
    """-> the lines for one journal folder `where` of the run `folder`, []
    when it is not this place's or not cut off."""
    from . import door

    try:
        opened, _, _ = retrofence.journal_of(where)
    except retrofence.JournalUnread as e:
        try:
            raw = (Path(where) / retrofence.JOURNAL_FILE).read_text(
                encoding="utf-8").splitlines()
            first = json.loads(raw[0]) if raw else {}
            mine = Path(first.get("opened")).resolve() == here
        except (OSError, ValueError, TypeError, AttributeError):
            return []
        return [CUT_OFF_UNREAD + str(e)] if mine else []
    if opened.resolve() != here or not retrofence.interrupted(where):
        return []
    live = door.up(folder.name)
    if live is not False:
        return [CUT_OFF_LIVE] if live is None else []
    # a squash moves HEAD after the manifest's last tree and before the
    # retro, so the journal's own head is read first
    was = retrofence.journal_head(where)
    if was is None:
        ended = manifest.load(folder)
        was = ((ended.last_tree()[0] if ended is not None else None)
               or {}).get("head")
    now = manifest.tree(here).get("head") if was else None
    fenced = retrofence.undo(where, folder=folder,
                             head_moved=bool(was and now and was != now))
    out = [("left " if e["gate"] == retrofence.LEFT else "put back ")
           + e["path"] + ": " + e["why"] for e in fenced.entries]
    if fenced.note:
        out.append(fenced.note)
    retrofence.close_journal(where, fenced)
    return out


def could_write(used):
    """-> whether the retro's call on `used` could change a file of the
    place: a provider that edits files, unless the cli holds it to a grant
    that names no tool that writes."""
    from agentweft.providers import cli_provider

    able = used.capabilities()
    if not able.get("edits_files"):
        return False
    held = able.get("grants") == "enforced" and used.hands_to(
        used.command or "")
    return not (held and cli_provider.looks_only(used.grant))


def fence_before(run, used):
    """-> the fence's Before of the place for the retro's call on `used`,
    None when that call could not write (nothing is read) or the place
    cannot be read."""
    if not could_write(used):
        return None
    return retrofence.keep(run.workdir, own=state.RUNS,
                           start=getattr(run, "start", None))


def edits_mode(fm):
    """-> on, off or observe: what the flow's `retro_edits:` lets the
    retro's edits do, AGENTWEFT_RETRO_EDITS for a flow that names none,
    observe when neither says. yaml reads a bare on or off as true or
    false, which is the same answer."""
    how = settings.get(EDITS, flow=fm if hasattr(fm, "get") else None)
    how = ON if how is True else OFF if how is False else how or OBSERVE
    if how not in EDITS_MODES:
        raise ValueError(EDITS + " should be one of " + ", ".join(EDITS_MODES)
                         + ", not " + repr(how))
    return how


def steps_of(fm):
    steps = getattr(fm, "steps", None)
    if steps is None and hasattr(fm, "get"):
        steps = fm.get("steps")
    return [s for s in steps or () if isinstance(s, dict)]


def writes_work(fm):
    """whether a step of the flow says it writes tests or product: a step
    that says `writes: none` or `spec` declares what it writes too, and
    leaves no work of the run's for a doc or test to fall behind."""
    return any(s.get("writes") in WRITERS for s in steps_of(fm))


def pages(fm, head):
    """whether the flow's lead `head` reads the retro's edits on a page of
    its own after it: a retro that may edit, in a flow with a lead."""
    return bool(on(fm or {}) and head and writes_work(fm)
                and edits_mode(fm or {}) != OFF)


def edit_refusal(run, outcome):
    """-> why the retro's call is not granted edits on this run, "" when
    it is: the flow does not say retro_edits: off, the run's outcome is
    done, a step of the flow writes tests or product, and the place has a
    start commit, which a flow with no such step may have taken none of."""
    fm = getattr(run, "fm", None) or {}
    if (getattr(run, "retro_edits", None) or edits_mode(fm)) == OFF:
        return EDITS_OFF
    if outcome != stops.DONE:
        return NOT_DONE
    if not writes_work(fm):
        return NO_WRITER
    if not getattr(getattr(run, "start", None), "start", None):
        return NO_START_COMMIT
    return ""


def holds_hook(used):
    """whether the retro's call on `used` goes through the edit tools'
    hook, which refuses at the call a write the fence could not put back."""
    hooked = getattr(used, "hooked", None)
    try:
        return callable(hooked) and "Write" in hooked()
    except Exception:
        return False


def armed(run, used, outcome):
    """-> (why the retro is not granted edits or "", the fence's Before or
    None). when it is, its call on `used` is granted EDIT_GRANT for this
    call; a call that does not go through the edit tools' hook, or a place
    the fence cannot read, keeps the grant it had. a call that could write
    anyway still has its Before, so what it wrote is put back."""
    why = edit_refusal(run, outcome)
    was = getattr(used, "grant", None)
    if not why:
        used.grant = list(EDIT_GRANT)
    if not why and not holds_hook(used):
        why = NO_HOOK
    before = fence_before(run, used) if not why else None
    if not why and before is None:
        why = PLACE_UNREAD
    if not why and before.over:
        why = PLACE_TOO_BIG
    if why:
        used.grant = was
        before = fence_before(run, used)
    return why, before


def test_gate(run, said):
    """-> what the fence's test gate reads for this run: its start
    snapshot, the flow's test command, the ids its red proof stands on, and
    the defect fact the answer files, if any."""
    from agentweft.guardrails import redorder, suitegates

    fm = getattr(run, "fm", None)
    proof = getattr(getattr(run, "order", None), "proof", None) or {}
    ids = suitegates.held(run.order) if proof.get("seen") else \
        proof.get("ids") or list(proof.get("tests") or {})
    return retrofence.Tests(
        start=getattr(run, "start", None),
        cmd=redorder.test_command(fm) if hasattr(fm, "steps") else None,
        proven=ids, defect=defect_of(said))


def defect_of(said):
    """-> how the answer's first defect fact is named, "" for none."""
    items, _ = upkeep.parse(said)
    for verb, _, fields in items or ():
        if verb == "fact" and fields.get("kind", "").strip() == upkeep.DEFECT:
            seq = upkeep.SEQ.match(fields.get("source") or "")
            return "the defect fact from " + (
                "seq " + seq.group(1) + (" " + seq.group(2) if seq.group(2)
                                          else "") if seq
                else "the retro on " + ", ".join(fields.get("scope") or []))
    return ""


def committed(run, paths, done, fenced=None):
    """-> (the sha of the retro's own commit or None, a line on it or "").
    under `commits: none` nothing is committed. otherwise the retro's files
    and the edits the fence kept are one commit after the task's, made only
    once every step has passed: a run that stops short goes on in a leg
    whose step commits would come after it."""
    from . import commits

    who = getattr(run, "committer", None)
    if who is None or who.how == commits.NONE:
        return None, ""
    if who.order is None:
        return None, ("- not committed: the run stopped before every step"
                      " passed, and the leg that carries it on commits after"
                      " it; left unstaged")
    subject = message(done, fenced)
    body = "\n".join(e["path"] + ": " + (e.get("because") or "no why given")
                     + " (gap: " + (e.get("gap") or retrofence.NO_GAP) + ")"
                     for e in (fenced.kept() if fenced is not None else []))
    try:
        sha = who.retro([(Path(store_root(run)) / p) for p in paths],
                        subject + ("\n\n" + body if body else ""))
    except ValueError as e:
        return None, "- not committed: " + str(e) + "; left unstaged"
    if not sha:
        return None, ""
    return sha, ("- " + sha[:12] + " " + subject + ", on " + str(who.branch))


def store_root(run):
    return getattr(getattr(run, "facts", None), "root", None) or run.workdir


def message(done, fenced=None):
    """-> the retro commit's subject: what it kept current, the files the
    retro edited named first."""
    n = len(done.written) + len(done.changed) + len(done.counted)
    names = [e["path"] for e in fenced.kept()] if fenced is not None else []
    if not names:
        said = str(n) + " fact" + ("" if n == 1 else "s") if n \
            else "the facts' proposals"
        return "retro: kept " + said + " current"
    if n:
        names.append(str(n) + " fact" + ("" if n == 1 else "s"))
    said = names[0] if len(names) == 1 else \
        ", ".join(names[:-1]) + " and " + names[-1]
    return "retro: kept " + said + " current"


def edits_said(not_granted, mode):
    """-> the prompt's line on whether the retro may edit."""
    if not_granted:
        return "no, " + not_granted
    if mode == OBSERVE:
        return ("yes, observed: a test you add stays when the lead confirms it"
                " and the flow's tests run green with it; every other edit the"
                " runner keeps is then put back and kept as proposed in "
                + retrofence.PATCH)
    return "yes"


def adds_test(fenced, e):
    """whether the edit `e` only adds tests to a test file, the one class
    that stays under `retro_edits: observe` once the lead confirms it."""
    return e["class"] == retrofence.TEST and not retrofence.adds_only(
        fenced.was.get(e["path"]), fenced.has.get(e["path"]), e["path"])


def observed(fenced, before, tests=None):
    """under `retro_edits: observe`, put back every edit still kept after
    the gates and the lead's page but a test the retro added and the lead
    confirmed, what the retro wrote kept as proposed in retro.patch. such a
    test stays only while the flow's tests, run by the test gate's `tests`,
    are green with the others gone (`retrofence.run_again`)."""
    for e in fenced.kept():
        if tests is not None and e.get("lead") == lead.CONFIRMED \
                and adds_test(fenced, e):
            continue
        if fenced.has.get(e["path"]) is not None:
            fenced.proposed[e["path"]] = fenced.has[e["path"]]
        retrofence.restore(fenced, before, e, OBSERVING)
    try:
        retrofence.run_again(fenced, before, tests)
    except Exception as err:
        for e in fenced.kept():
            retrofence.restore(fenced, before, e, retrofence.FAULT
                               + type(err).__name__ + ": " + str(err))


NOT_REVIEWED = "not reviewed by a lead: the flow has none"
PAGE_UNREAD = "the lead did not read the edits: "
PAGE_UNRULED = "what the lead decided of the edits is not in decisions.md: "


def reviewed(run, folder, fenced, before, run_id):
    """the flow's lead reads every edit the fence kept on one page and
    answers each: confirmed stays; rejected, rejected for later and pushed
    back are put back from the bytes the fence kept, before any commit; an
    edit it did not answer stays, not decided by it. a flow with no lead
    leaves each not reviewed. -> (the lead's Handoff, [(the edit, what is
    decided of it, the lead's words)] for `page_ruled`), or None when no
    lead went."""
    kept = fenced.kept()
    head = getattr(run, "lead", None)
    if head is None:
        for e in kept:
            e["lead"] = lead.NO_LEAD
        return None
    unread = "" if before is not None else \
        "the fence holds no first read to put an edit back to"
    waits = run.budget.ahead(1, retro=True) if not unread else None
    if waits:
        unread = waits[1]
    out = None
    if not unread:
        hunks = dict((e["path"], "".join(retrofence.hunks(
            e["path"], fenced.was.get(e["path"]), fenced.has.get(e["path"]))
            or [])) for e in kept)
        page = lead.edits_page(kept, hunks)
        try:
            out, held = asking.lead_go(run, head, {}, page, folder)
        except (Exception, KeyboardInterrupt) as e:
            out, held = None, type(e).__name__ + ": " + str(e)
        unread = held
    if unread:
        for e in kept:
            e["lead"] = lead.UNDECIDED
        retrofence.said_too(fenced, PAGE_UNREAD + unread)
        return (out, []) if out is not None else None
    verdicts = lead.edits_read(out.output, len(kept))
    observing = getattr(run, "retro_edits", None) == OBSERVE
    said = []
    for n, e in enumerate(kept, 1):
        verdict, words = verdicts.get(n, (lead.UNDECIDED, ""))
        e["lead"] = verdict
        if verdict == lead.UNDECIDED:
            continue
        if verdict == lead.CONFIRMED:
            e["lead_said"] = words
        said.append((e, "EDIT " + str(n) + " " + e["path"] + ": " + verdict
                     + (", " + OBSERVED_NOTE if observing
                        and verdict == lead.CONFIRMED
                        and not adds_test(fenced, e) else ""), words))
        if verdict == lead.REJECTED:
            retrofence.restore(fenced, before, e, lead.REJECTED_BY + words)
        elif verdict == lead.LATER_EDIT:
            retrofence.restore(fenced, before, e, lead.LATER_BY + (
                words or "no reason given"))
        elif verdict == lead.PUSHED:
            e["pushed"] = words
            retrofence.restore(fenced, before, e, lead.PUSHED_BY + words)
    return out, said


def page_ruled(run, fenced, said, run_id):
    """put what the lead decided on its page (`reviewed`) in decisions.md as
    the lead's, once every edit is where it ends: one confirmed and put back
    since says so and why. -> the decisions for the lead's step line, None
    for none."""
    if not said:
        return None
    told = "; ".join(
        verdict + (", put back since: " + " ".join(e["why"].split())
                   if e["lead"] == lead.CONFIRMED
                   and e["gate"] != retrofence.KEPT
                   and OBSERVED_NOTE not in verdict else "")
        + (" - " + words if words else "") for e, verdict, words in said)
    run.rule(*lead.recorded(
        run.lead, STEP, "the retro of run " + run_id, "the retro's kept"
        " edits, " + ", ".join(e["path"] for e in fenced.entries
                               if e.get("lead")), told,
        "read on one page after the run"), by=rulings.LEAD)
    return told


def handed_edits(fenced, went, sha, patch, run_id):
    """-> the handoff's lines for the retro's edits: what the fence says of
    them all, each kept one with its why, gap and the lead's verdict, process
    notes first, the line that undoes them, then each put back or left with
    its reason and where it went."""
    out = ["- " + fenced.note] if fenced.note else []
    kept = sorted(fenced.kept(), key=lambda e: (e["class"] != retrofence.NOTE,
                                                e["path"]))
    if any(e.get("lead") == lead.NO_LEAD for e in kept):
        out.append("- " + NOT_REVIEWED)
    for e in kept:
        out.append("- " + e["path"] + " (+" + str(e["added"]) + " -"
                   + str(e["removed"]) + "): "
                   + (e.get("because") or "no why given") + "; gap: "
                   + (e.get("gap") or retrofence.NO_GAP)
                   + ("; lead: " + e["lead"] if e.get("lead")
                      and e["lead"] != lead.NO_LEAD else "")
                   + ("; " + lead.kept_saying(e) if lead.kept_saying(e)
                      else ""))
    if kept and sha:
        out.append("- undo: git revert " + sha[:12])
    elif kept and patch is not None:
        out.append("- undo: git apply -R runs/" + run_id + "/"
                   + retrofence.PATCH)
    for e in fenced.entries:
        if e["gate"] == retrofence.KEPT:
            continue
        out.append(("- left " if e["gate"] == retrofence.LEFT
                    else "- put back ") + e["path"] + " (+"
                   + str(e["added"]) + " -" + str(e["removed"]) + "): "
                   + e["why"]
                   + ("; " + went[e["path"]] if went.get(e["path"]) else ""))
    return out


# what the fence puts back that no ticket may carry: the store's walls, a
# file that is the person's, and an edit that held a secret
NO_TICKET = (retrofence.REFUSED, retrofence.DIRTY, retrofence.NO_START)


def fall_back(store, record, fenced, done, run_id):
    """-> {path: where the edit went} for each edit the fence put back: the
    nice-to-do today's retro would have written for it, from its first
    changed line (`upkeep.edit`), or the line in facts/PROPOSED.md; a spec
    line is asked on the head; an instruction file's text is proposed in
    retro.patch. one the FACTS block already ticketed is left to that
    ticket."""
    out = {}
    if store.off:
        return out
    filed = set(s for id in done.tickets
                for s in getattr(store.held(id), "scopes", None) or [])
    for e in fenced.entries:
        path = e["path"]
        if e["gate"] == retrofence.KEPT:
            continue
        if e["class"] == retrofence.SPEC:
            out[path] = "asked on the head"
            continue
        if e["class"] == retrofence.INSTRUCTION:
            if path in fenced.proposed:
                out[path] = "proposed in " + retrofence.PATCH
            continue
        if e["class"] in NO_TICKET or e["why"].startswith(
                (retrofence.SECRET, NOT_GRANTED)) or e["why"] in (
                    retrofence.UNDONE, retrofence.NOT_JOURNALED):
            continue
        if e.get("lead") == lead.REJECTED:
            out[path] = "rejected by the lead, no ticket"
            continue
        if path in filed:
            out[path] = "the FACTS block's ticket carries it"
            continue
        fields = retrofence.ticket_fields(fenced, path, e.get("pushed")
                                          or e.get("because") or e["why"])
        before = list(done.tickets)
        done.present = True
        upkeep.edit(store, record, path, fields, done,
                    "change put back to " + path, run_id)
        new = [i for i in done.tickets if i not in before]
        out[path] = ("ticket " + new[0]) if new else (
            "not a ticket: " + done.refused[-1][1] if done.refused else "")
    return out


def calls_of(used, tried, place):
    """-> (the paths below the place the retro's Write, Edit, MultiEdit and
    NotebookEdit calls named, read off its provider's own tool calls; the
    ones of them its hook refused, from the run's denials file, each
    refusal first paired with a call of its path whose result came back an
    error, as a refused call's does, and dropped with it). (None, None)
    when the provider read no tool calls, or they or the denials file could
    not be read."""
    from agentweft.guardrails import shellwrite

    read = getattr(used, "edit_calls", None)
    failed = getattr(used, "failed_edit_calls", None)
    sessions = trace.sessions([tried])

    def below(path):
        if not isinstance(path, str) or not path:
            return None
        _, rel = shellwrite.within(shellwrite.as_written(path, str(place)),
                                   [str(place)])
        return rel or None
    try:
        found = read(sessions) if read is not None else None
        if found is None:
            return None, None
        called = [r for r in (below(p) for _, p in found) if r]
        where = getattr(used, "denials", None)
        lines = shellwrite.refusals(Path(where).parent, sessions or {None}) \
            if where else []
        denied = [r for r in (below(d.get("path") or d.get("refused"))
                              for d in lines
                              if d.get("tool") in shellwrite.EDITORS) if r]
        errored = failed(sessions) if failed is not None else []
        if errored is None:
            return None, None
        for rel in (below(p) for _, p in errored):
            if rel in denied:
                denied.remove(rel)
    except Exception:
        return None, None
    return called, denied


FAILED_CALL = "the call failed"


def unpoliced(run):
    """-> the police line of a retro whose call failed before it answered:
    there is no answer to read, and the line says so rather than leave a
    reader to count the call unpoliced. None with police off."""
    mode = getattr(run, "policing", police.OFF)
    if mode == police.OFF:
        return None
    line = {"seen": False, "why": FAILED_CALL}
    if mode == police.SHADOW:
        line["mode"] = police.SHADOW
    return line


def policed(run, used, tried, text, folder):
    """-> (the police line for the retro's go, why it failed or None): it
    reads the place like a step, so the check reads its transcript like a
    step's. with police on a hit fails the retro and nothing it proposed is
    acted on; in shadow the hit is written down and changes nothing. police
    off reads nothing."""
    mode = getattr(run, "policing", police.OFF)
    if mode == police.OFF:
        return None, None
    seen = police.report(STEP, used, getattr(used, "grant", None) or GRANT,
                         trace.sessions([tried]),
                         getattr(run, "network", None), text)
    police.add(folder, seen, mode == police.SHADOW)
    run.retro_seen = seen
    line = seen.line()
    if mode == police.SHADOW:
        line["mode"] = police.SHADOW
    if not seen.seen:
        print("police: " + STEP + " left no transcript to read, so what it"
              " did with its tools was not checked")
    if not seen.hits:
        return line, None
    with open(folder / police.FILE, "a", encoding="utf-8") as f:
        f.write("## " + STEP + "\n" + police.as_note([seen]))
    if mode == police.SHADOW:
        for hit in police.hit_lines([seen]):
            print("police (shadow): " + hit)
        return line, None
    return line, "off task: " + police.why(seen.hits)


def escalated(run, folder, store, done, run_id):
    """-> (the handoff's lines for each critical nice-to-do the retro wrote,
    the lead's (Handoff, decided) for each go it took, each decision as
    `first_on_head` puts it). each goes to the
    flow's lead, who re-iterates now or accepts it as later; its decision
    is recorded in decisions.md as the lead's, and the ticket is then
    `important` (first for the next planner on its file) or unlabelled. a
    flow with no lead, or a lead that does not decide, leaves it critical
    and the person's. nothing in the tree changes for it either way."""
    lines, passes, ruled = [], [], []
    head = getattr(run, "lead", None)
    for id in done.tickets:
        fact = store.held(id)
        if fact is None or fact.label != facts.CRITICAL:
            continue
        lines.append("- " + id + " (" + ", ".join(fact.scopes) + "): "
                     + fact.claim)
        if head is None:
            lines.append("  the flow has no lead, so it is the operator's: "
                         + lead.NOW + " or " + LATER_WORDS)
            done.escalated.append({"id": id, "decided": None})
            continue
        out, _, passed = asking.to_lead(
            run, STEP, lead.ticket_question(fact), {}, "the retro of run "
            + run_id, folder, pick=lead.ticket_pick(head))
        decided = None if passed else run.led.get(lead.key(
            lead.ticket_question(fact)))
        if out is not None:
            passes.append((out, decided))
        done.escalated.append({"id": id, "decided": decided})
        if decided is None:
            why = (out.meta.get("passed") if out is not None else "") \
                or passed.split("\n\n")[-1]
            lines.append("  not decided by the lead (" + why + "), so it is"
                         " the operator's: " + lead.NOW + " or "
                         + LATER_WORDS)
            continue
        store.change(id, (lambda f: f.put("label", "important"))
                     if decided == lead.NOW else (lambda f: f.drop("label")))
        lines.append("  the lead, " + head + ", decided: " + decided + " - "
                     + lead.read(out.output)[1] + " (on record in "
                     + decisions.FILE + ")")
        ruled.append(decided + ", on " + id + " (" + ", ".join(fact.scopes)
                     + "): " + fact.claim + " - " + lead.read(out.output)[1]
                     + " (on record in " + decisions.FILE + ")")
    return lines, passes, ruled


AFTER_STOP = "the lead ruled after the stop: "


def first_on_head(folder, ruled):
    """put each ruling the lead made after the run stopped (`escalated`) at
    the top of the handoff, right under its heading: the retro and the lead
    run after the head is written, and a ruling the operator reads only at
    the foot would leave the head telling them what the lead already
    settled."""
    now = manifest.newest_handoff(folder)
    if not ruled or not now.is_file():
        return
    lines = now.read_text(encoding="utf-8").split("\n")
    at = 2 if len(lines) > 2 and lines[1] == "" else 1
    manifest.written_whole(folder / summary.FILE, "\n".join(lines[:at] + [
        AFTER_STOP + r.rstrip(".") + "." for r in ruled]
        + lines[at:]).encode("utf-8"))


def scoped(run, trail, earlier, store, done):
    """observing: a line per why, decision or convention written whose
    scope is neither a file the run changed nor one a step's handed item
    names (`handed`); nothing is refused for it. outside git what changed
    is not known, so nothing is said."""
    found = changed_files(run)
    if found is None:
        return
    changed = set(relative(run, found))
    said = "\n".join(handed(recorded(trail, earlier, False)))
    for id in list(done.written):
        fact = store.held(id)
        if fact is None or fact.kind not in factsguard.HELD_KINDS:
            continue
        for scope in fact.scopes:
            if scope in changed or re.search(
                    r"(?<![\w./-])" + re.escape(scope) + r"(?![\w-])", said):
                continue
            done.would.append({"id": id, "scope": scope})
            done.lines.append("- would refuse " + id + ": the run did not"
                              " touch or discuss " + scope)


def kept_up(run, trail, earlier, store, said, run_id):
    """-> what the runner did with the answer's FACTS block. a fault of its
    own is said in the block's note, never raised: the retro's outcome is
    the answer it gave. a flow whose lane is off acts on none of it."""
    if store.off:
        done = Maintained()
        if upkeep.parse(said) != (None, ""):
            done.present = True
            done.lines.append("- the flow's lane is off, so the FACTS block"
                              " was not acted on")
        return done
    try:
        done = upkeep.maintain(store, record_of(run, trail, earlier), said,
                               run_id)
        scoped(run, trail, earlier, store, done)
        return done
    except (OSError, ValueError, KeyError, TypeError) as e:
        done = Maintained()
        done.present = True
        done.fault = type(e).__name__ + ": " + str(e)
        return done
