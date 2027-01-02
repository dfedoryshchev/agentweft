"""what a run writes down as it ends: the journal, the index, the answer."""
import datetime
import json
import re
import sys
import time

from agentweft.guardrails import factsguard, promises, redact

from .config import steps
from .gating import NEWLINE
from .handoff import without
from . import chain
from . import investigate
from . import state
from . import stopping
from . import stops
from . import summary
from . import trace
from .state import load_state, save_state
from .typed import quoted

SEV = ("high", "med", "low")


def is_graded(line):
    return any(line.startswith("[" + s + "]") for s in SEV)


def by_severity(lines):
    out = []
    for s in SEV:
        for line in lines:
            if line.startswith("[" + s + "]"):
                out.append(line)
    for line in lines:
        if not is_graded(line):
            out.append(line)
    return out


def items(text):
    out = []
    for line in text.split("\n"):
        line = line.strip()
        if line.startswith("- "):
            out.append(line[2:])
    return out


def journal(flow_name, status, started, run=None, cause=None, spend=None,
            why=None, saved=None, origin=None, handoff=None, ticks=None,
            record=None):
    """the only place a journal line gets written. there were three, and the
    failure one had drifted into a different column order. the shapes are in
    `stops`, which is also what reads them back.

    `ticks` is `time.monotonic()` at the run's start; the seconds are read
    from it, as a wall clock set back while the run went would print them
    below zero. `started` stays the line's stamp. a leg whose `record` holds
    its seconds (`summary.wall_of`) is said to have taken those, rounded as
    its handoff's head rounds them."""
    from .manifest import add, after_cut

    wall = summary.wall_of(record.data) if record is not None else None
    if wall is not None:
        secs = round(wall)
    elif ticks is None:
        secs = int((datetime.datetime.now() - started).total_seconds())
    else:
        secs = int(time.monotonic() - ticks)
    text = stops.line(started, flow_name, status, secs, run, cause, spend,
                      why, saved, handoff, origin)
    runs = state.RUNS
    runs.mkdir(parents=True, exist_ok=True)
    path = runs / "journal.md"
    unlinked(path)
    add(path, after_cut(path) + text + NEWLINE)


def unlinked(path):
    """take away a link or junction at `path`, never what it points at, so
    the runner's own file there is written as a plain file of its own; say
    so when there was one."""
    if not factsguard.is_link(path):
        return
    factsguard.drop_link(path)
    print(str(path) + " was a link, so it is taken away and written as a"
          " plain file of its own")


# how long a run waits for another's change of the index before it writes its
# own line anyway
INDEX_WAIT = 10.0


def write_index(line):
    from .manifest import alone, written_whole

    index = state.RUNS / "index.md"
    index.parent.mkdir(parents=True, exist_ok=True)
    # the whole file is read, added to and written back: another run ending
    # between the two would lose its line
    with alone(state.RUNS / "index.md.lock", INDEX_WAIT):
        unlinked(index)
        lines = []
        if index.exists():
            lines = [l.rstrip("\r") for l in index.read_bytes().decode(
                "utf-8", "replace").split("\n") if l.strip()]
        lines.append(line)
        lines.sort()
        written_whole(index, ("\n".join(lines) + "\n").encode("utf-8"))


def resume_command(flow, run_id, caps=None, raise_cap=None):
    """the line a person types to carry on after a park.

    it goes in the handoff, so it has to work as printed: the switches this run
    was started with come along, or the command in front of them is one they
    have to debug before they can use it. `caps` are the caps the run was
    given on the command line, repeated as they are; `raise_cap` is the one
    a budget park needs raised, written as `<n>`.
    """
    out = ["agentweft", flow, "--resume", run_id]
    if "--flows" in sys.argv:
        out = out + ["--flows",
                     quoted(sys.argv[sys.argv.index("--flows") + 1])]
    for flag, key in CAPS:
        if key == raise_cap:
            out = out + [flag, "<n>"]
        elif key in (caps or {}):
            out = out + [flag, str(caps[key])]
    return " ".join(out)


def cap_of(why):
    """-> the cap a budget park's why names, max_calls or max_tokens."""
    return "max_tokens" if "token cap" in why else "max_calls"


CAPS = (("--max-calls", "max_calls"), ("--max-tokens", "max_tokens"))
FLAG_OF = dict((key, flag) for flag, key in CAPS)


def next_run_path(flow):
    """-> runs/<flow>-<day>-<n>.md, n one past the day's highest saved run.

    the run's own folder, <flow>-<day>-<time>, starts with the same stem, so
    counting everything that did made the first run of a day number two.
    """
    runs = state.RUNS
    runs.mkdir(parents=True, exist_ok=True)
    day = datetime.date.today().isoformat()
    stem = flow + "-" + day
    saved = re.compile(re.escape(stem) + r"-(\d+)\.md$")
    taken = [int(m.group(1)) for m in (saved.match(f.name)
                                       for f in runs.iterdir()
                                       if f.is_file()) if m]
    return runs / (stem + "-" + str(max(taken + [0]) + 1) + ".md")


def passes(trail, run, fm):
    """-> every pass the trail closed, in the shape the handoff is built
    from: its gates with their commands, its block, its outcome."""
    out, seqs = [], []
    for entry, outcome in trail.closed:
        if outcome == trace.WARM:
            continue
        seqs.append(entry.seq)
        said = ""
        if entry.file and (trail.folder / entry.file).is_file():
            said = (trail.folder / entry.file).read_text(encoding="utf-8")
        try:
            role = run.role_for(entry.step)
        except KeyError:
            role = entry.step
        commands = summary.gate_commands(fm, entry.step, said, entry.gates)
        out.append(summary.a_pass(entry.step, role,
                                  trace.seconds(entry.attempts), entry.handoff,
                                  summary._gates(entry.gates, commands,
                                                 summary.gate_names(
                                                     fm, entry.step)),
                                  entry.ungated, outcome, said,
                                  facts=summary.facts_of(entry.written or {},
                                                         run.workdir,
                                                         trail.folder),
                                  writes=summary.writes_of(fm, entry.step),
                                  case=(entry.written or {}).get("case")
                                  or entry.case,
                                  went_on=entry.went_on or "",
                                  leads=entry.step == getattr(run, "lead",
                                                             None),
                                  struck=entry.struck))
    return summary.routes(out, seqs)


def show(note):
    """the run's last words: the top of its handoff, then where the whole
    of it is. the path is the last line so a person or a script scrolling up
    from the end finds it first."""
    from . import manifest, question, result

    path, lines = note
    for line in summary.top(lines):
        print(line)
    record = manifest.load(path.parent)
    late = result.handoff_late(record, question.of_record(
        record) is not None) if record else ""
    if late:
        print(late)
    print("handoff: " + str(path))


def remember(flow, run, run_id, ended, saved=None):
    """keep how this run ended for the next run of the flow on the same repo
    and task. `last_run` is the newest saved answer, so a run that stopped
    short keeps the one before it."""
    entry = {"run": run_id, "ended": ended,
             "at": datetime.datetime.now().isoformat(),
             "workdir": str(run.workdir)}
    last = saved or load_state(flow, run.workdir, run.task_text).get(
        "last_run")
    if last:
        entry["last_run"] = last
    save_state(flow, entry, run.workdir, run.task_text)


def gates_ran(folder):
    """-> (gate, step, its place among the step's gates of that name) of each
    gate that ran and passed, as the newest line of each says, in every leg
    up to the run folder `folder`. a gate the run skipped passes too, and
    shows nothing."""
    from . import manifest

    ran = {}
    for leg in manifest.legs(folder)[0]:
        for text in chain.raw(leg):
            try:
                line = json.loads(text)
            except ValueError:
                continue
            if not isinstance(line, dict):
                continue
            for name, n, g in promises.numbered(line.get("gates")):
                ran[(name, line.get("step"), n)] = bool(
                    g.get("ok") and not g.get("skipped"))
    return {gate for gate, shown in ran.items() if shown}


def finish(flow, fm, run, out, started, run_id, pick_up, leave, record=None,
           origin=None, signed=(), ticks=None):
    """the end of a run that got through every step. -> the exit code:
    `stops.EXIT_PART` when it left requested work undone (`leave` keeps it
    on `run.left_undone`) or a defect on the request's own path
    (`run.own_defect`), else `stops.EXIT_OK`. the record says finished
    only after `leave` has written the handoff and run the acceptance
    checks and the retro: a reader that sees it finished sees all of that.

    what is saved and printed is the last step's answer without its HANDOFF
    block: the block is on the step's line and in handoff.md, which `leave`
    writes and which is the run's last word.
    """
    stopping.finishing()
    body = without(out.output)
    broken = promises.failures(body, fm.promises.invariants)
    for inv, detail in broken:
        print("promise broken: " + inv + " (" + detail + ")")
        write_index("BROKE  " + flow + "  " + inv)
    gated = dict((inv, by) for inv, by in promises.shown_by(
        fm.steps, fm.promises.invariants,
        gates_ran(state.RUNS / run_id)) if by)
    skipped = [inv for inv in promises.unchecked(body, fm.promises.invariants)
               if inv not in gated]
    for inv in skipped:
        print("promise not checked: " + inv)

    shown = body
    aside = investigate.for_the_person(run.produced.get(investigate.STEP, ""))
    if aside:
        shown = shown.rstrip("\n") + "\n\n" + aside + "\n"
    path = next_run_path(flow)
    while True:
        try:
            f = open(path, "x", encoding="utf-8")
        except FileExistsError:
            # another run of the flow ending now took the number, or a disk
            # blind to case holds it under another spelling: step on by one
            stem, n = path.stem.rsplit("-", 1)
            path = path.with_name(stem + "-" + str(int(n) + 1) + ".md")
            continue
        break
    f.write(redact.redact(shown))
    f.close()
    print("saved " + str(path) + " (run " + (origin or run_id) + ")")

    remember(flow, run, run_id, "ok", saved=path.name)

    write_index(path.name + "  " + flow + "  " + str(len(steps(flow))) + " steps")

    if flow == "weekly-digest":
        for section in body.split("## "):
            if not section.strip():
                continue
            name = section.split("\n")[0]
            print("## " + name)
            for it in items(section):
                print("  - " + it)
            print("")
    elif flow == "ops-check":
        for line in by_severity(items(body)):
            print("- " + line)
    else:
        print(shown)

    if record is not None:
        record.done_in(run.workdir, state.RUNS)
        record.save(run.budget)

    run.committer.finish(flow, run.task_text,
                         sorted((run.order.proof or {}).get("tests") or {}))
    for line in signed:
        print(line[2:])
    note = leave(signed=signed)
    if record is not None:
        record.finish()
        record.save(run.budget)
    # last, so that anything above that raises is this run's only end line
    # rather than a second one after an `ok`.
    # code-review runs per diff, several times an hour. it drowns the weekly
    # rollup and none of it is interesting a day later.
    part = getattr(run, "left_undone", None) or getattr(run, "own_defect",
                                                        False)
    if fm.get("journal", True):
        status = "ok"
        if pick_up:
            status = "ok (resumed)"
        if broken:
            status = "ok, " + str(len(broken)) + " promise(s) broken"
        if skipped:
            status = status + ", " + str(len(skipped)) + " promise(s) not checked"
        if part:
            status = status + ", " + stops.PART
        journal(fm["name"], status, started, run=run_id, saved=path.name,
                spend=run.budget.summary(), origin=origin,
                handoff=run_id + "/" + summary.FILE, ticks=ticks,
                record=record)
    show(note)
    return stops.EXIT_PART if part else stops.EXIT_OK
