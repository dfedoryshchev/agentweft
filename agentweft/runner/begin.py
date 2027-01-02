"""a run's setup from its command line: a fresh run, or one carried on."""
import datetime
import ntpath
import os
import sys
import time
from pathlib import Path

from agentweft.roles import resolver

from .config import config, due, steps, where
from agentweft.flow.spec import REVIEWER, lead_of, off_lead, step_id
from agentweft.guardrails import (baseline, briefing, factsguard, redorder,
                                  sacrifice, signoff, skips, snapshot,
                                  suitegates, suites, testledger)
from agentweft.orchestrate import decisions, park, project
from agentweft.providers import connectors

from .handoff import EMPTY, Handoff
from . import investigate
from .prompts import flow_path
from . import prompts
from . import commits
from . import (asking, cachelife, chain, errors, events, fan, leftred,
               manifest, models, resume, router, ruling, sentback, warm)
from . import selection
from . import state
from . import stops
from . import summary
from . import goal
from . import task
from . import tickets
from . import worktrees
from .ending import CAPS, FLAG_OF, cap_of, resume_command
from .gating import NEWLINE
from .run import PLANNER, Run

END_MOVED = "the place has changed since every step passed: "


class Leg(object):
    """what the setup hands the step loop."""

    def __init__(self, **values):
        self.__dict__.update(values)


def first_reader(flow, fm, order, start):
    """-> the first step in `order` that is handed the request, never one
    after `start`. everything from there was done against the request as it
    was, so a request amended by a ruling runs it all again."""
    where = task.places(flow_path(flow), fm)
    for name in order:
        if name == start or "instructions.md" in where or name in where:
            return name
    return start


def wordless(flow, fm, todo):
    """-> (why the run is refused, [what is only said]) for the steps whose
    words cannot be read. the first of `todo` refuses it, unless the budget
    may cut that step. any other is only said: a step before it can end the
    run, as one that refuses the task does."""
    cuts = [s for name in sacrifice.listed(fm)
            for s in sacrifice.steps_of(fm, name)]
    refused, said = "", []
    for s in fm.steps:
        name = step_id(s)
        why = prompts.unread(flow, name, s["role"])
        if why and name in todo[:1] and name not in cuts:
            refused = why + ", which step " + name \
                + " takes its words from, so no step runs"
        elif why:
            said.append(why + ": step " + name + " stops the run if the run"
                        " reaches it")
    return refused, said


# the interpreters this process saw start pytest, so a process that runs
# many legs probes each once
PYTEST_STARTS = set()


def gate_pythons(fm, runs=None):
    """-> (why the leg refuses to start, "" for nothing; `Found.data` of
    each bare python a gate of `fm` starts, kept for the leg). only the
    gates `runs(step, gate)` says the leg can start are read (`gate_runs`),
    and only a bare python: any other first word is the operating system's
    to find when the gate starts it. a gate that runs `<python> -m pytest`
    also has `-m pytest --version` run on it, as doctor does
    (`doctor.pytest_version`): a local process, no model, nothing spent."""
    from agentweft.guardrails.gates import interpreter

    from . import doctor

    out = []
    for python, pytest in doctor.pythons_of(fm, runs):
        if interpreter.taken(python) is None:
            continue
        try:
            found = interpreter.kept(python)
        except interpreter.NoInterpreter as e:
            return str(e), []
        out.append(found.data())
        if not pytest or found.path in PYTEST_STARTS:
            continue
        ok, said = doctor.pytest_said(python, found)
        if not ok:
            return python + " -m pytest: " + said, []
        PYTEST_STARTS.add(found.path)
    return "", out


def on_suites(fm, held, place=None):
    """-> `fm` on the suites a run's project file declares, as `Run` makes
    it, `fm` itself when that file or its place cannot be read: `Run` says
    why, in the words it says it to every caller, and a report of a run that
    ended is still read."""
    import yaml

    try:
        return suites.apply(fm, held or project.hold(where(fm, place)))
    except (ValueError, yaml.YAMLError):
        return fm


def gate_runs(skipped, tests_skipped):
    """-> runs(step, gate): whether a leg can start that gate, as
    `Run.held` decides it: not one the run skips by name, nor a test check
    when it skips tests. every step counts, a resumed leg's done ones too:
    a send-back can return to any of them."""
    def runs(step, gate):
        name = gate.get("gate") if isinstance(gate, dict) else None
        if skipped.get(name):
            return False
        return not (tests_skipped and name in redorder.TEST_GATES)
    return runs


def gate_python_notes(pythons):
    """-> the one line naming each note the resolver kept on the gates'
    python, "" for none."""
    return "; ".join("the gates' " + p["name"] + ": " + "; ".join(p["notes"])
                     for p in pythons if p.get("notes"))


def gate_python_moved(found, now):
    """-> the line for a leg whose gates start another interpreter than the
    run's leg before it, "" when they are the same."""
    was = dict((p.get("name"), p.get("path")) for p in
               ((found.data.get("gate_python") if found else None) or ()))
    moved = [(p["name"], was[p["name"]], p["path"]) for p in now
             if was.get(p["name"]) not in (None, p["path"])]
    return "; ".join("the gates' " + n + " is " + new + " in this leg, " + old
                     + " in the leg before it" for n, old, new in moved)


def undecided(found):
    """whether the run stopped with nothing for a person to judge: it was
    killed, or the provider, the budget or a fault stopped it. carrying it on
    then says nothing about the work, so it has no more send-backs than it
    had. after a gate, a park or a question a person has looked at the work,
    and carrying on gives it its send-backs again (docs/journal.md)."""
    stopped = found.data.get("stopped")
    cause = stopped.get("cause") if isinstance(stopped, dict) else None
    return cause in (None, stops.OUTAGE, stops.BUDGET, stops.EXCEPTION,
                     stops.INTERRUPT, stops.NO_ANSWER, stops.BLOCKED)


def closing_over(found, start, answer):
    """whether `answer` is an `override:` to the one park after the last gate
    (`Run.closing_claim`, marked `closing` in the record of the stop) at
    `start`: the build was done, so the run goes on to its end and no step
    runs again. "put them back" and any other answer take the step's path."""
    stopped = (found.data.get("stopped") if found is not None else None) or {}
    said = stopped.get("runner") or {}
    return answer is not None and said.get("closing") is True \
        and ruling.held_edits(stopped) and stopped.get("step") == start \
        and ruling.kind_of(answer) == ruling.OVERRIDE


def readable(kept):
    """whether a `manifest.tree` read the place through git at all."""
    return bool(kept) and (kept.get("head") is not None
                           or bool(kept.get("dirty")))


def valued(flag):
    """-> the value given after `flag`, "" when it has none, None when the
    flag was not given."""
    if flag not in sys.argv:
        return None
    i = sys.argv.index(flag)
    said = sys.argv[i + 1].strip() if len(sys.argv) > i + 1 else ""
    return "" if said.startswith("-") else said


# the flags whose words go into a run's record, and how many each takes
RECORDED = {"--goal": 1, "--task": 1, "--answer": 1, "--model-for": 1,
            "--effort-for": 1, "--target": 1, "--continue": 1,
            "--worktree": 1, "--skip-tests": 1, "--skip": 2}
NOT_TEXT = (" holds a byte that is not UTF-8, and a run's record is written"
            " in UTF-8")


def not_text(said):
    """whether `said` holds a byte of the command line or of a file's name
    that is not UTF-8, which python hands over as half a character."""
    try:
        str(said).encode("utf-8")
    except UnicodeEncodeError:
        return True
    return False


def unwritable(flow, argv, place):
    """-> the line that refuses words no record of the run could hold, by the
    flag or the folder they are in, "" when each can be written."""
    for flag, takes in RECORDED.items():
        if flag in argv:
            i = argv.index(flag)
            if any(not_text(w) for w in argv[i + 1:i + 1 + takes]):
                return flag + NOT_TEXT
    for flag, called, folder in (
            ("--flows", "the flows folder", prompts.FLOW_ROOT[0]),
            ("--workdir", "the place", place)):
        try:
            folder = str(Path(folder).resolve())
        except (OSError, ValueError):
            # no folder at all, which is refused where it is looked for
            continue
        if not_text(folder):
            return (flag if flag in argv else called) + " " + folder + NOT_TEXT
    return "the flow's name " + flow + NOT_TEXT if not_text(flow) else ""


def project_kept(folder, place=None):
    """-> the project file the run in `folder` held, under the path it was
    named by when that was --project."""
    found = manifest.load(folder)
    file = found.data.get("project") if found is not None else None
    return project.kept(folder, place, file if isinstance(file, str) else None)


def given_project(argv):
    """-> the project file --project names, or the one the run --resume
    carries on was given with it; None when the place's own is read. raises
    ValueError for a file that cannot be read, and for `--project=<file>`,
    which no flag here takes: passed over, the run would start on the place's
    own."""
    from .cli import VALUED

    joined = [word for before, word in zip(argv, argv[1:])
              if word.startswith(project.FLAG + "=") and before not in VALUED]
    if joined:
        raise ValueError(joined[0] + " is not read: write it as "
                         + project.FLAG + " "
                         + (joined[0][len(project.FLAG) + 1:] or "<file>"))
    if project.FLAG in argv:
        i = argv.index(project.FLAG)
        said = argv[i + 1].strip() if len(argv) > i + 1 else ""
        if not said or said.startswith("-"):
            raise ValueError(project.FLAG + " needs a file")
        if not_text(os.path.abspath(said)):
            raise ValueError(project.FLAG + NOT_TEXT)
        held = project.hold(file=said)
        if project.AGREED in argv and held.sha256() not in argv[
                argv.index(project.AGREED) + 1:][:1]:
            raise ValueError(project.FLAG + ": " + str(held.path) + " was"
                             " changed after the operator agreed to it, so"
                             " nothing started: start the run again")
        return held
    if "--resume" not in argv:
        return None
    i = argv.index("--resume")
    run_id = argv[i + 1] if len(argv) > i + 1 else ""
    if not run_id or run_id.startswith("-"):
        ids = [] if no_name(argv[1]) else resume.runs_for(argv[1])
        run_id = ids[-1] if ids else ""
    if no_name(run_id) or not (state.RUNS / run_id).is_dir():
        return None
    held = project_kept(state.RUNS / run_id)
    return held if held.named else None


def relayed_wrong(client, answer, found, run):
    """-> why `--relayed <client>` cannot carry this answer on, "" when it
    can: it names the program that relays the operator's answer, goes
    with an answer, and is refused, as `agentweft answer --relayed` is,
    where the run's folder carries a hook in its own settings."""
    from agentweft import clients
    from agentweft.mcp.server import named

    if not client or not named(client):
        return ("--relayed names the program that passes the operator's"
                " answer on")
    if answer is None:
        return "--relayed goes with --answer: it says who passed the answer on"
    workdir = (found.data.get("workdir") if found else "") or ""
    return clients.refused_in(workdir, found.origin if found else run) \
        if workdir else ""


def carried(name, run, fm):
    """-> (the red proof `--continue <name>` carries, "") or (None, why).
    a name that is a run of this place carries that run's proof, anything
    else is read as a commit the start commit's tests were added after."""
    folder = state.RUNS / name
    try:
        a_run = folder.is_dir()
    except OSError:
        a_run = False
    if a_run:
        was = resume.text_of(folder / "workdir").strip() \
            if (folder / "workdir").is_file() else ""
        if not was or Path(was).resolve() != Path(run.workdir).resolve():
            return None, name + " did not work in " + str(run.workdir)
        broke = chain.verify(folder).broken
        if broke:
            return None, name + "'s record does not hold: " + broke
        return redorder.carry_run(folder, name, run.start)
    return redorder.carry_commit(run.start, name, redorder.test_command(fm))


def on_test_path(fm):
    """-> whether a run of the flow puts its place on a test run's
    PYTHONPATH: for a red-test or red-first gate with a command (the gate,
    and each check that runs its tests again), for a step that writes product
    code (the start tests run against it after) and for `baseline: on`."""
    return baseline.mode(fm) == baseline.ON or any(
        s.get("writes") == "product" or any(
            g.get("gate") in redorder.TEST_GATES and g.get("command")
            for g in s.get("gates") or []) for s in fm.steps)


def answers_to(ended, again, leads):
    """-> the lines naming each answer that decides the park `ended` (a
    leg's record of its stop), `again` the command that carries it on: a
    hand-back among them only when the flow names a lead to take it. after
    none again only the close option and an override settle it: another
    answer, a hand-back too, goes to the same step and stops again."""
    if ended.get("cause") == stops.NONE_AGAIN:
        return ["  " + again + said for said in
                (' --answer "' + ruling.CLOSE + '"', park.OVERRIDE)]
    if ended.get("cause") == stops.CONFLICT:
        out = [park.OVERRIDE, park.REQUEST]
    elif ruling.held_edits(ended):
        if ruling.textless_edits(ended):
            return ["  " + again + park.STANDS]
        out = [park.STANDS, park.PUT_BACK]
    else:
        out = [park.ANSWER]
    if leads:
        out.append(park.YOU_DECIDE)
    return ["  " + again + said for said in out]


def caps_given(argv):
    """-> {cap: value} for every cap argv sets, over the flow's own."""
    out = {}
    for flag, key in CAPS:
        if flag not in argv:
            continue
        i = argv.index(flag)
        value = argv[i + 1] if len(argv) > i + 1 else ""
        if not value.isdecimal():
            raise ValueError(flag + " needs a whole number, 0 for no cap")
        out[key] = int(value)
    return out


RUN_ID = "AGENTWEFT_RUN_ID"
# a run id adds a stamp to its flow's name and the files beside its folder add
# a suffix to the id, so a name stays well under the 255 bytes a folder takes
LONGEST = 200


def no_name(name):
    """whether `name` is not one folder's name: empty, `.` or `..`, a path,
    one from a drive (`C:x`), longer than LONGEST bytes, or holding a control
    character such as a line break, which the line-based journal and index
    would split on."""
    return not name or name in (".", "..") or "/" in name or "\\" in name \
        or any(ord(c) < 32 or ord(c) == 127 for c in name) \
        or os.path.isabs(name) or ntpath.splitdrive(name)[0] != "" \
        or len(name.encode("utf-8", "surrogateescape")) > LONGEST


def given_wrong():
    """-> why the run id RUN_ID gives is refused, or ""."""
    given = os.environ.get(RUN_ID)
    if given and no_name(given):
        return RUN_ID + " is not a run id: a run id names one folder in " \
            + str(state.RUNS) + ", in at most " + str(LONGEST) \
            + " bytes on one line"
    return ""


# `.legs/<id>.json` files this process made to reserve an id: each goes once
# the run's folder holds the id, so a run on the text face leaves none behind
RESERVED = []
# folders made only to hold those files: a run that stops before its folder
# exists must not leave an empty runs folder where there was none
MADE = []


def new_run_id(flow, started):
    """-> <flow>-<day>-<time>, the flow's name cut when it is long
    (`resume.stem_of`), with -2, -3 on it when a run of the same flow
    started in the same second: a resume is quick, and the two would have
    shared a folder. `.legs/<id>.json` is created exclusively as the id is
    picked, so two runs picking at once step on to -2. a face that starts a
    leg picks the id first and names it in RUN_ID, taken while no manifest
    is under it. raises ValueError, naming the folder, where none can be
    made."""
    from .door import unwritten

    given = os.environ.get(RUN_ID) or ""
    stem = resume.stem_of(flow)
    if given.startswith((flow + "-", stem + "-")) \
            and Path(given).name == given \
            and not factsguard.is_link(state.RUNS / given) \
            and not (state.RUNS / given / manifest.FILE).exists():
        return given
    base = stem + "-" + started.strftime("%Y-%m-%d-%H%M%S")
    run_id, n = base, 1
    while True:
        if not os.path.lexists(str(state.RUNS / run_id)):
            path = state.RUNS / ".legs" / (run_id + ".json")
            try:
                made = [d for d in (state.RUNS, path.parent)
                        if not d.exists()]
                try:
                    path.parent.mkdir(parents=True, exist_ok=True)
                except FileExistsError as e:
                    # a file of that name, which no other id gets past
                    raise ValueError(unwritten(path.parent, e))
                MADE.extend(d for d in made if d not in MADE)
                with open(path, "x", encoding="utf-8") as f:
                    f.write("{}")
                RESERVED.append(path)
                return run_id
            except FileExistsError:
                pass
            except FileNotFoundError:
                # another run let go of `.legs` as it was made: make it again
                continue
            except OSError as e:
                if errors.disk_full(e):
                    raise
                # windows says this of a folder that has the name
                if not os.path.lexists(str(path)):
                    raise ValueError(unwritten(path.parent, e))
        n = n + 1
        run_id = base + "-" + str(n)


def let_go_ids():
    """drop the ids this process reserved, and the folders it made only to
    hold them when they hold nothing else."""
    while RESERVED:
        try:
            RESERVED.pop().unlink()
        except OSError:
            pass
    while MADE:
        try:
            MADE.pop().rmdir()
        except OSError:
            pass


def prices_wrong():
    """-> the line that refuses a run whose price table cannot be read, ""
    when it can: each call is priced once it ends, by then paid for."""
    from agentweft.guardrails import prices

    try:
        prices.load()
    except OSError as e:
        return ("the price table " + str(prices.where_from()) + " can't be"
                " read (" + (e.strerror or type(e).__name__) + "), so no"
                " step runs")
    except ValueError as e:
        return str(e) + ", so no step runs"
    return ""


# the counts a run reads as whole numbers before its first step
COUNTS = ("max_calls", "max_tokens", "retries", "timeout")


def counts_wrong(flow, fm):
    """-> the line that names a count the run reads that int() cannot, ""
    when it can read each."""
    from . import settings

    for key in COUNTS:
        said = settings.get(key, flow=fm)
        try:
            int(said)
            continue
        except (TypeError, ValueError):
            pass
        where = (flow + "/flow.yaml " + key) if fm.get(key) is not None \
            else settings.env_name(key)
        return where + " should be a whole number, not " + repr(said)
    return ""


def begin(unrecorded):
    """-> the leg to run, or an exit code; the id it reserved is let go once
    the run's folder holds it or nothing will."""
    try:
        return set_up(unrecorded)
    finally:
        let_go_ids()


def set_up(unrecorded):
    """-> the exit code when the run ends before its first step, else the
    Leg the step loop goes on from."""
    if "--flows" in sys.argv:
        i = sys.argv.index("--flows")
        if len(sys.argv) <= i + 1:
            print("--flows needs a directory")
            return 1
        prompts.FLOW_ROOT[0] = sys.argv[i + 1]
    flow = sys.argv[1]
    pick_up = None
    resuming = "--resume" in sys.argv
    if resuming:
        i = sys.argv.index("--resume")
        named_run = sys.argv[i + 1] if len(sys.argv) > i + 1 else ""
        if not named_run.startswith("-"):
            pick_up = named_run or None
    from .cli import finds, reserved

    if reserved(flow):
        print(reserved(flow))
        return 1
    if no_name(flow):
        print(flow + " is not a flow name: a flow is named by its folder in"
              " the flows folder, not by a path")
        return 1
    if pick_up is not None and no_name(pick_up):
        print(pick_up + " is not a run id: a run id names one folder in "
              + str(state.RUNS))
        return 1
    if given_wrong():
        print(given_wrong())
        return 1
    finds(flow, sys.argv)
    try:
        fm = config(flow)
    except FileNotFoundError:
        from .cli import missing

        print(missing(flow))
        return 1
    except ValueError as e:
        print(flow + "/flow.yaml is wrong: " + str(e))
        return 1
    skipped, wrong = skips.given(sys.argv)
    wrong = wrong or skips.unused(skipped, fm)
    if wrong:
        print(wrong)
        return 1
    skipped = skips.widened(skipped, fm)
    carry = valued("--continue")
    if carry is not None and not carry:
        print("--continue needs the run or the commit whose tests it carries")
        return 1
    target = valued("--target")
    if target is not None and not target:
        print("--target needs the branch the run's change is for")
        return 1
    if leftred.given(sys.argv) is not None and \
            leftred.given(sys.argv) not in leftred.CHOICES:
        print(leftred.FLAG + " takes one of: " + ", ".join(leftred.CHOICES))
        return 1
    if carry and resuming:
        print("--continue starts a run on an earlier one's tests; --resume"
              " carries a run on. one or the other")
        return 1
    found = None
    overridden = None
    if resuming:
        ids = resume.runs_for(flow)
        if pick_up is None and ids:
            print("--resume names no run, so it takes the newest run of "
                  + flow + ": " + ids[-1] + " (--resume <run id> names"
                  " another)")
        pick_up = pick_up or (ids[-1] if ids else None)
        if pick_up is None:
            print("no run of " + flow + " to pick up")
            return 1
        if not (state.RUNS / pick_up).is_dir():
            print("no run called " + pick_up + " in " + str(state.RUNS))
            return 1
        found = manifest.load(state.RUNS / pick_up)
        if found is None and os.path.lexists(
                str(state.RUNS / pick_up / manifest.FILE)):
            print(pick_up + "'s " + manifest.FILE + " can't be read (cut short"
                  " or not a run's record), so nothing of it is picked up:"
                  " a run carries on only from a record kept whole")
            return 1
        if resume.finished(pick_up, found):
            print(pick_up + " finished. there is nothing to pick up")
            return 1
        legs = events.legs_of(pick_up) if found is not None else []
        if legs and legs[-1].name != pick_up and resume.finished(
                legs[-1].name, manifest.load(legs[-1])):
            print(pick_up + " was carried on to its end by " + legs[-1].name
                  + ", so the run finished. there is nothing to pick up")
            return 1
        forced = valued(manifest.FORCE_OWNER)
        if forced == "":
            print(manifest.FORCE_OWNER + " needs why the run is carried on"
                  " past its owner check, which is written to decisions.md")
            return 1
        elsewhere = ""
        if found:
            # never forced here: a live holder's refusal is what the
            # takeover below prints and records
            elsewhere = manifest.driven_elsewhere(found) or \
                manifest.hold(found)
            moved = manifest.owner_moved(found)
            if moved:
                print(moved)
        if elsewhere and forced is None:
            print(elsewhere)
            return 1
        if forced is not None and not elsewhere:
            print(manifest.FORCE_OWNER + " changes nothing: nothing refused"
                  " carrying " + pick_up + " on")
        if elsewhere:
            if not_text(forced):
                print(manifest.FORCE_OWNER + NOT_TEXT)
                return 1
            manifest.hold(found, force=True)
            print(elsewhere)
            print("carried on: " + manifest.FORCE_OWNER + " was given")
            overridden = ("carried " + pick_up + " on past its owner check",
                          elsewhere + ". " + manifest.FORCE_OWNER
                          + " given by " + ruling.who() + ": " + forced)
    elif valued(manifest.FORCE_OWNER) is not None:
        print(manifest.FORCE_OWNER + " changes nothing: it goes with --resume"
              " <run id>")
    answer, wrong = ruling.answer_of(sys.argv)
    if wrong:
        print(wrong)
        return 1
    if answer is not None and not resuming:
        print("--answer goes with --resume <run id>: it answers the question"
              " a parked run asked")
        return 1
    if valued("--relayed") is not None:
        wrong = relayed_wrong(valued("--relayed"), answer, found, pick_up)
        if wrong:
            print(wrong)
            return 1
    question = found.question if found else None
    if found:
        ended = found.data.get("stopped") or {}
        if ended.get("cause") in (stops.DECLINED, stops.NO_CHANGE):
            print(pick_up + " ended " + stops.status(ended["cause"],
                                                     ended.get("step"))
                  + ": " + str(ended.get("why"))
                  + ". that is its answer; there is nothing to pick up")
            return 1
    leads = lead_of(fm) or off_lead(fm)
    if found and question is not None and (
            answer is None or (ruling.handed_back(answer) and not leads)):
        if answer is None:
            print(pick_up + " is waiting for a ruling. "
                  + ended.get("step") + " asked:")
        else:
            print(pick_up + " is waiting for a ruling, and this flow names no"
                  " lead to decide it, so the answer " + ruling.YOU_DECIDE
                  + " decides nothing and the run stays parked. "
                  + ended.get("step") + " asked:")
        print("")
        print(question)
        print("")
        print("answer it with")
        print("\n".join(answers_to(
            ended, resume_command(flow, pick_up, found.data.get("caps")),
            leads)))
        return stops.exit_code(stops.PARKED)
    if ruling.carries_on(found, answer):
        print(pick_up + " parked for the operator to carry it on, and takes"
              " no answer: " + ruling.YOU_DECIDE + " is taken as carrying it"
              " on")
        answer = None
    if answer is not None and question is None:
        print(pick_up + " is not waiting for a ruling, so --answer has nothing"
              " to answer")
        return 1
    if found and ended.get("cause") == stops.NONE_AGAIN and \
            ruling.handed_back(answer):
        print(pick_up + " stopped when " + str(ended.get("step")) + " said"
              " none again, and only the close option or an override settles"
              " that: " + ruling.YOU_DECIDE + " would hand the lead the same"
              " question, so it decides nothing and the run stays parked.")
        print("")
        print("answer it with")
        print("\n".join(answers_to(
            ended, resume_command(flow, pick_up, found.data.get("caps")),
            leads)))
        return stops.exit_code(stops.NONE_AGAIN)
    # only a conflict's answer is read for override: or request:, since a free
    # answer to any other question may well start with "request:" and mean
    # nothing by it; a free answer is read for a hand-back alone
    conflicted = answer is not None and \
        (found.data.get("stopped") or {}).get("cause") == stops.CONFLICT
    kind = ruling.kind_of(answer) if conflicted else None
    if kind == ruling.REQUEST:
        # Run sets the project's spec list only once it is made, after this
        try:
            snapshot.project_globs = project.kept(
                state.RUNS / pick_up, found.data.get("workdir")
                or resume.workdir(pick_up)).spec()
        except ValueError as e:
            print(str(e))
            return 1
    named = ruling.specs_named(answer, question) \
        if kind == ruling.REQUEST else []
    if named and not ruling.said_back(state.RUNS / pick_up, answer):
        print("a request: keeps the spec, and this one names "
              + ", ".join(named) + ". to change " + named[0] + " answer"
              " override: <the new rule>; to keep it, give the same answer"
              " again and it is taken as given")
        return 1
    picking = None
    if conflicted and kind is None and ruling.handed_back(answer):
        picking = asking.CONFLICT_PICK
    elif conflicted and kind is None:
        print(pick_up + " stopped on a spec conflict, so the answer says which"
              " one holds: --answer \"override: <the new rule>\" lets the"
              " request win, --answer \"request: <what to do instead>\" keeps"
              " the spec, and --answer \"" + ruling.YOU_DECIDE + "\" hands"
              " the pick to the flow's lead")
        return 1
    if answer is not None and found is not None and \
            ruling.held_edits(found.data.get("stopped")) and \
            not ruling.textless_edits(found.data.get("stopped")) and \
            ruling.handed_back(answer):
        picking = asking.EDITS_PICK
    elif answer is not None and found is not None and \
            ruling.held_edits(found.data.get("stopped")) and \
            not ruling.decides_edits(answer, found.data.get("stopped")):
        print(pick_up + " parked on tests " + str(ended.get("step"))
              + " changed, and the answer neither lets the change stand nor"
              " puts them back, so it decides nothing and the run stays"
              " parked. it asked:")
        print("")
        print(question)
        print("")
        print("answer it with")
        print("\n".join(answers_to(
            ended, resume_command(flow, pick_up, found.data.get("caps")),
            leads)))
        return stops.exit_code(stops.PARKED)
    try:
        if prompts.mangled(flow, fm):
            raise ValueError(prompts.mangled(flow, fm))
        asked = task.settle(flow, task.places(flow_path(flow), fm),
                            tickets.taken(
                                task.given(sys.argv),
                                lambda: where(fm, valued("--workdir"))),
                            (found.task if found else
                             task.saved(state.RUNS / pick_up))
                            if pick_up else None,
                            pick_up)
        if kind == ruling.REQUEST:
            asked = ruling.amended(asked, answer)
        aim = goal.settle(goal.given(sys.argv), goal.saved(
            state.RUNS / pick_up) if pick_up else None, pick_up)
        chosen = models.chosen(sys.argv)
        kept = {}
        if pick_up:
            kept = dict(found.data.get("models") or {}) if found \
                else models.load(state.RUNS / pick_up)
        if pick_up and chosen and chosen != kept:
            print(pick_up + " was started with " + (models.said(kept) or
                                                    "no models chosen")
                  + ", not " + models.said(chosen)
                  + ". a run carries on with the models it started with")
            return 1
        chosen = chosen or kept
        wrong = models.unknown(chosen, fm)
        if wrong:
            raise ValueError(wrong)
        efforts = models.efforts(sys.argv)
        had = models.load(state.RUNS / pick_up, models.EFFORT_FILE) \
            if pick_up else {}
        if pick_up and efforts and efforts != had:
            print(pick_up + " was started with " + (models.said(had) or
                                                    "no efforts chosen")
                  + ", not " + models.said(efforts)
                  + ". a run carries on with the efforts it started with")
            return 1
        efforts = efforts or had
        wrong = models.unknown(efforts, fm)
        if wrong:
            raise ValueError(wrong)
        run_default, per = selection.flags(sys.argv)
        wrong = models.unknown(per, fm)
        if wrong:
            raise ValueError(wrong)
        was = selection.load(state.RUNS / pick_up) if pick_up else None
        kept_flags = (was or {}).get("flags") or {}
        kept_flags = (kept_flags.get("connector"),
                      kept_flags.get("connector_for") or {})
        if pick_up and (run_default or per) and \
                (run_default, per) != kept_flags:
            print(pick_up + " was started on the connectors it started with;"
                  " a run carries on with them, so --connector and"
                  " --connector-for are not taken on a resume")
            return 1
        if pick_up:
            run_default, per = kept_flags
        routes, bad = selection.routes(fm, chosen, efforts, run_default, per)
        table = [r.entry() for r in routes.values()]
        if bad:
            raise ValueError("the run's connectors do not hold: "
                             + "; ".join(bad))
    except ValueError as e:
        print(str(e))
        return 1
    by_role = resolver.resolve(fm.raw, flow_path(flow), fm.promises.as_prompt())
    if not pick_up and not due(fm) and "--force" not in sys.argv:
        print(flow + " is not due today, use --force")
        return stops.EXIT_OK
    named = None
    if "--workdir" in sys.argv:
        i = sys.argv.index("--workdir")
        if len(sys.argv) <= i + 1:
            print("--workdir needs a directory")
            return 1
        named = sys.argv[i + 1]
    tree_base = worktrees.asked(fm, sys.argv)
    made = (found.data.get("worktree") if found else None) or None
    started_in = ""
    if pick_up:
        if worktrees.FLAG in sys.argv and not made:
            print(pick_up + " did not start in a worktree of its own. a run"
                  " carries on where it started")
            return 1
        tree_base = None
        started_in = (found.data.get("workdir") if found else "") \
            or resume.workdir(pick_up)
    try:
        held_project = given_project(sys.argv)
        if pick_up:
            named_now, held_project = held_project, project_kept(
                state.RUNS / pick_up, started_in)
            if project.FLAG in sys.argv and \
                    named_now.text != held_project.text:
                raise ValueError(
                    pick_up + " did not start with what " + str(named_now.path)
                    + " says now. a run carries on with the project file it"
                    " started with: leave " + project.FLAG + " out")
    except ValueError as e:
        print(str(e))
        return 1
    order = steps(flow)
    wrong = unwritable(flow, sys.argv, started_in or named
                       or fm.get("workdir") or ".")
    if wrong:
        print(wrong)
        return 1
    if held_project is None and tree_base is None:
        try:
            held_project = project.hold(where(fm, named))
        except ValueError as e:
            print(str(e))
            return 1
    shape = manifest.flow_digest(flow_path(flow))
    notes = [overridden] if overridden else []
    start = investigate.held(fm, order)[0]
    end_cut = False
    if pick_up:
        start = resume.start_at(pick_up, investigate.held(fm, order, found),
                                found)
        if start is None and found is not None and found.all_passed:
            passed = [s for s in order if (found.step(s) or {}).get(
                "state") in manifest.DONE]
            end_cut = bool(passed)
            start = passed[-1] if passed else None
        if start is None:
            print("nothing left to run in " + pick_up)
            return stops.EXIT_OK
        if kind == ruling.REQUEST:
            start = first_reader(flow, fm, order, start)
        edited = manifest.changed(found.data.get("flow_files"), shape[1]) \
            if found else []
        if edited and "--force" not in sys.argv:
            print(flow + " has changed since " + pick_up + " stopped ("
                  + ", ".join(edited) + "). the rest of it would run on a "
                  "different flow than the part that ran; --force carries on "
                  "anyway")
            return 1
        if edited:
            notes.append(("carried " + pick_up + " on over an edited flow",
                          ", ".join(edited) + " changed since " + pick_up
                          + " stopped, and --force was given."))
        changed = selection.moved(was)
        if changed and "--force" not in sys.argv:
            print(changed + "; --force carries on anyway")
            return 1
        if changed:
            notes.append(("carried " + pick_up + " on over an edited"
                          " connectors file", changed + ", and --force was"
                          " given."))
        broke = chain.verify(state.RUNS / pick_up).broken
        if broke and "--force" not in sys.argv:
            print(pick_up + "'s record does not hold: " + broke + ". what it"
                  " says ran is not what ran; --force carries on anyway")
            return 1
        if broke:
            notes.append(("carried " + pick_up + " on over a broken record",
                          "runs/" + pick_up + "/steps.jsonl: " + broke
                          + ", and --force was given."))
    held_skips = dict(sacrifice.uncut(fm, skips.load(state.RUNS / pick_up))[0]
                      if pick_up else {})
    held_skips.update(skipped)
    tests_skipped = skipped.get(skips.TESTS) or (
        redorder.load(state.RUNS / pick_up)[0] if pick_up else "")
    # a resume that runs no step again makes no call to price
    asks = not (end_cut or closing_over(found, start, answer))
    priced = prices_wrong() if asks else ""
    if priced:
        print(priced)
        return 1
    if asks:
        held_back = investigate.held(fm, order, found)
        wrong, lacking = wordless(flow, fm, [
            s for s in order[order.index(start):] if s in held_back])
        if wrong:
            print(wrong)
            return 1
        for line in lacking:
            print(line)
    refused, pythons = gate_pythons(
        on_suites(fm, held_project, started_in or named),
        gate_runs(held_skips, tests_skipped))
    if refused:
        print(refused)
        return 1
    if gate_python_notes(pythons):
        print(gate_python_notes(pythons), file=sys.stderr)
    started = datetime.datetime.now()
    ticks = time.monotonic()
    clock = ticks
    try:
        run_id = new_run_id(flow, started)
    except ValueError as e:
        print(str(e))
        return 1
    from . import stopping, tree

    origin = found.origin if found else run_id
    if stopping.held(origin):
        print(origin + " is being cancelled, so no leg of it starts")
        return 1
    stopping.listen(run_id, origin)
    tree.own(run_id, origin)

    def undo(code):
        """-> code, once a checkout this run made and never used is gone."""
        if tree_base:
            worktrees.discard(made)
        return code

    try:
        if started_in and named and where(fm, named) != Path(started_in):
            print(pick_up + " was working in " + started_in + ", not "
                  + named + ". a run carries on where it started")
            return 1
        if tree_base:
            inside, made = worktrees.make(fm, named, run_id, tree_base)
            unrecorded.append(made)
            named = str(inside)
            held_project = held_project or project.hold(where(fm, named))
        from agentweft.guardrails import owngit, starttests

        unread = owngit.check(where(fm, started_in or named))
        if unread:
            print(unread, file=sys.stderr)
        split = starttests.split_path(where(fm, started_in or named)) \
            if on_test_path(fm) else ""
        if split:
            raise ValueError("refused before any step: " + split)
        ledger = testledger.Ledger()
        began = suitegates.ready(
            ledger.on(on_suites(fm, held_project, started_in or named)),
            gate_runs(held_skips, tests_skipped),
            where(fm, started_in or named), bool(pick_up), bool(carry),
            bool(tree_base))
        if pick_up:
            from .asking import restore_kept

            for rel in restore_kept(state.RUNS / pick_up, started_in or named):
                print(rel + " is put back as the run left it: " + pick_up
                      + " stopped while a sibling check had it rewritten")
        from . import retro

        try:
            cut = retro.cut_off(where(fm, started_in or named))
        except Exception as e:
            cut = ["not looked for: " + type(e).__name__ + ": " + str(e)]
        for line in cut:
            print("retro cut off: " + line)
        if counts_wrong(flow, fm):
            raise ValueError(counts_wrong(flow, fm))
        run = Run(flow, fm, by_role, workdir=started_in or named, task=asked,
                  chosen=chosen, efforts=efforts, routes=routes,
                  connector=run_default, held=held_project)
        fm = run.fm
        run.ledger.lines += ledger.lines
        suitegates.keep_start(run.start, began)
        run.goal = aim
        if decisions.linked(run.workdir):
            raise ValueError(decisions.linked(run.workdir))
        unheld = run.unheld_calls()
        if unheld:
            raise ValueError("refused before any step: " + "; ".join(
                sid + ": " + why for sid, why in unheld))
        if pick_up and run.start is not None:
            # a snapshot taken now would count the tests the first run wrote
            # as already there
            run.start = snapshot.load(state.RUNS / pick_up) or \
                snapshot.Snapshot(run.workdir, why="resumed, start state not"
                                  " kept")
            run.order.start = run.start
        if pick_up:
            applied = factsguard.applied_in(
                manifest.legs(state.RUNS / pick_up)[0])
            applied.update(factsguard.store_files(run.facts.root))
            if run.start is not None:
                run.start.kept_out(applied)
            run.tree.seed(run.start)
            if run.start is not None and run.start.hashed:
                stood_in = run.start.stood_in()
                if stood_in:
                    notes.append((
                        "the start of " + pick_up + " is read with "
                        + ", ".join(stood_in) + " as the place holds "
                        + ("it" if len(stood_in) == 1 else "them") + " now",
                        "each " + snapshot.NOT_KEPT + "." + (
                            "" if run.suites else " a check on the start"
                            " state runs with what is there now.")))
                    print(notes[-1][0] + ": " + notes[-1][1])
            if run.fence is not None:
                run.fence.kept_out(applied)
        if pick_up and fm.get("conformance") == "fail":
            run.facts.hold_broken()
        run.committer = commits.Committer(
            run.commits, run.start,
            commits.load(state.RUNS / pick_up) if pick_up else None)
    except ValueError as e:
        print(str(e))
        return undo(1)
    if found and "signoff" in found.data:
        run.signoff = found.data["signoff"]
        meant = (run.signoff or {}).get("target")
        if target and target != meant:
            print(pick_up + " was started for " + (meant or "no branch")
                  + ", not " + target + ". a run carries on for the branch"
                  " it started for")
            return undo(1)
    else:
        run.signoff = signoff.mark(run.workdir, target,
                                   origin=made["repo"] if made else None)
        if target and run.signoff is None:
            print("--target " + target + ": " + str(run.workdir) + " is not"
                  " a git work tree with a commit, so there is no branch to"
                  " sign the change off against")
            return undo(1)
        if target and not run.signoff["head"]:
            print("--target " + target + ": git knows no branch or commit of"
                  " that name in " + str(run.workdir))
            return undo(1)
    run.skipped = {}
    run.worktree = made
    uncut = []
    if pick_up:
        run.order.skip, run.order.proof = redorder.load(state.RUNS / pick_up)
        run.order.rewritten = redorder.rewritten(state.RUNS / pick_up)
        run.skipped, uncut = sacrifice.uncut(
            fm, skips.load(state.RUNS / pick_up))
        lost = run.order.recheck()
        if lost:
            print("the red proof " + pick_up + " held is dropped: " + lost)
    run.skipped.update(skipped)
    if skipped.get(skips.TESTS):
        run.order.skip = skipped[skips.TESTS]
        notes.append(("tests skipped for this run", run.order.skip + NEWLINE
                      + ("given with --skip red-first, read as --skip tests:"
                         if run.order.skip.endswith(skips.WIDE)
                         else "given with --skip tests:")
                      + " the red-test and red-first gates and the test order"
                      " checks did not run."))
    for names, reason in skips.grouped(skipped):
        notes.append((", ".join(names) + " skipped for this run", reason
                      + NEWLINE + "given with --skip " + ",".join(names)
                      + ": each step's " + " and ".join(names) + " gate"
                      + ("s" if len(names) > 1 else "")
                      + " did not run, and each says so in the record."))
    if carry:
        run.order.proof, why = carried(carry, run, fm)
        if why:
            print("nothing carried from " + carry + ": " + why)
            return undo(1)
        notes.append(("tests carried from " + run.order.proof["from"],
                      "given with --continue " + carry + ": "
                      + ", ".join(sorted(run.order.proof["tests"]))))
    try:
        given = caps_given(sys.argv)
    except ValueError as e:
        print(str(e))
        return undo(1)
    # a cap given on the command line is the run's, not one leg's: a resume
    # without it would carry on under the flow's, past the one it parked on
    held = dict((found.data.get("caps") or {}) if found else {})
    held.update(given)
    for key, value in held.items():
        setattr(run.budget, key, value)
    if "max_calls" in held and fm.get("max_calls") is None:
        run.budget.lead_page = False
    run.caps = held
    raised = None
    if found:
        run.budget.restore(found.spend)
        waits = run.budget.ahead()
        if waits:
            flag = FLAG_OF[cap_of(waits[1])]
            if cap_of(waits[1]) in held:
                print(pick_up + " is at its cap (" + waits[1] + "). " + flag
                      + " was given on the command line and holds until a"
                      " higher one is: carry on with " + resume_command(
                          flow, pick_up, held, raise_cap=cap_of(waits[1])))
            else:
                print(pick_up + " is at its cap (" + waits[1] + "). carry on"
                      " with --resume " + pick_up + " --max-calls <n> or"
                      " --max-tokens <n>, or raise max_calls or max_tokens in "
                      + flow + "/flow.yaml and add --force")
            return 1
        moved = run.budget.moved(found.spend)
        if moved:
            raised = ruling.capped(pick_up, moved, (found.data.get(
                "stopped") or {}).get("why"))
    route = router.Router(fm)
    run.ups = route.ups
    try:
        run.committer.begin(run_id)
    except ValueError as e:
        print(str(e))
        return undo(1)
    stands = None
    if picking:
        ended = found.data.get("stopped") or {}
        said, why = asking.hand_back_pick(run, picking, ended.get("step")
                                          or start, question)
        if said is None:
            print(pick_up + " was answered " + ruling.YOU_DECIDE + ", and the"
                  " flow's lead picked neither of the park's answers: " + why
                  + ". so the run stays parked")
            stands, answer = ended, None
        else:
            answer = said
            kind = ruling.kind_of(answer) if conflicted else None
            if kind == ruling.REQUEST:
                asked = ruling.amended(asked, answer)
                run.task_text = asked
                start = first_reader(flow, fm, order, start)
    out = EMPTY
    came_from = None
    closing = False
    todo = order[order.index(start):]
    origin = None
    earlier = []
    if pick_up:
        origin = found.origin if found else pick_up
        before = order[:order.index(start)]
        earlier = summary.passes_of(
            state.RUNS / pick_up,
            dict((step_id(s), s["role"]) for s in fm.steps), fm)
        for p in earlier:
            run.keep(p["role"], p["block"])
            run.brief.add(p["step"], None, p["role"], p["block"])
        run.answered_asks = summary.answered_asks(
            earlier, summary.answered_legs(run.decided(), run_id)
            + ([pick_up] if answer is not None else []))
        if before:
            came_from = before[-1]
            # a reviewer with a lens is handed the work, never the verdict
            # of the reviewer before it, a resume between them included
            given_by = came_from
            if run.lens_for(start):
                for s in reversed(before):
                    given_by = s
                    if run.role_for(s) != REVIEWER:
                        break
            entry = found.step(given_by) if found else None
            source = (entry or {}).get("in") or pick_up
            out = Handoff(run.role_for(given_by),
                          resume.step_output(source, given_by),
                          meta={"rulings": run.rulings()},
                          carried=list(run.constraints),
                          asked=list(run.questions),
                          answered=list(run.answered_asks))
            if entry and entry.get("digest") and \
                    manifest.of_text(out.output) != entry["digest"]:
                print(given_by + " was edited after " + source
                      + " wrote it; the rest of the run works from the edit")
                notes.append((given_by + " was edited by hand before " + run_id
                              + " carried on",
                              "runs/" + source + "/" + given_by + " is not "
                              "what " + given_by + " produced, and what "
                              "comes after it works from the edited file."))
        last, kept_at = found.last_tree() if found else (None, None)
        by_hand = []
        unmoved = False
        unread = True
        if last:
            now = manifest.tree(run.workdir, state.RUNS)
            moved = manifest.moved(last, now,
                                   run.workdir if end_cut else None)
            unread = not (readable(last) and readable(now))
            unmoved = not moved and not unread
            run.place_moved = bool(moved) and not unread
            if moved and unread:
                print("the place could not be read through git, then or now,"
                      " so whether it changed since " + pick_up + " stopped"
                      " is not known")
            elif moved and end_cut:
                from . import front

                # observed only until a regression reads these as true: the
                # end's own retro commit and writes read as a move here too
                said = (END_MOVED + ", ".join(moved)
                        + "; no gate read those changes")
                run.end_moved = [front.Observed(said, front.WOULD_STOP)]
                print(said)
            elif moved and found.data.get("tree"):
                by_hand = manifest.files_moved(run.workdir, last, now)
                print("the place has changed since " + pick_up + " stopped: "
                      + ", ".join(moved))
            elif moved:
                print(pick_up + " never stopped (it was cut off), and the"
                      " place has changed since "
                      + ("its last passed step, " + kept_at if kept_at
                         else "it started")
                      + ", which the cut step may have left: "
                      + ", ".join(moved))
        if found and start == run.fan and not (found.step(start) or {}).get(
                "digest"):
            run.reuse = manifest.tasks_done(state.RUNS / pick_up, start)
        if start == run.fan:
            run.fan_start = fan.load(state.RUNS / pick_up)
        if investigate.on(fm) and investigate.STEP not in todo:
            entry = found.step(investigate.STEP) if found else None
            run.produced[investigate.STEP] = resume.step_output(
                (entry or {}).get("in") or pick_up, investigate.STEP)
        planner = lead_of(fm)
        if planner and planner not in todo:
            entry = found.step(planner) if found else None
            run.plan_kept = resume.step_output(
                (entry or {}).get("in") or pick_up, planner)
        if PLANNER in before:
            entry = found.step(PLANNER) if found else None
            run.fold_kept(resume.step_output(
                (entry or {}).get("in") or pick_up, PLANNER), earlier)
        closing = end_cut or closing_over(found, start, answer)
        if closing and not unmoved and not end_cut:
            closing = False
            print(("the place could not be read to tell whether it is as it"
                   " was when " if unread else "the place is not as it was"
                   " when ") + pick_up + " stopped after its last gate, so "
                  + start + " runs again and its gates read it")
        if closing:
            entry = found.step(start) or {}
            out = Handoff(run.role_for(start), resume.step_output(
                entry.get("in") or pick_up, start),
                meta={"rulings": run.rulings()},
                carried=list(run.constraints), asked=list(run.questions),
                answered=list(run.answered_asks))
            came_from = start
            run.held_claims = dict((t, start) for t in ruling.asked_edits(
                found.data.get("stopped")))
            print(pick_up + " was cut off after every step passed, before"
                  " its end was written, so its end runs now: no step runs"
                  " again" if end_cut else "the build was done before " + pick_up
                  + " parked, so the override closes it: no step runs again")
        run.said_before = dict(
            (s, resume.step_output(((found.step(s) if found else None)
                                    or {}).get("in") or pick_up, s))
            for s in before + ([start] if closing else []))
        print("picking " + pick_up + " up at " + start)
    seen = state.last_output(flow, run.workdir, asked)
    folder = state.RUNS / run_id
    folder.mkdir(parents=True, exist_ok=True)
    run.folder = folder
    if found:
        digest, files, why = briefing.carried(found.data.get("brief"))
        if why:
            print(why)
        if digest is not None:
            run.briefed, run.handed = digest, files
    run.keep_in(folder, origin)
    if run.suites:
        run.ledger.keep_in(folder, state.RUNS / pick_up if pick_up else None)
    if pick_up:
        from . import undone
        from .asking import carry_state, keep_state
        run.kept.carry(state.RUNS / pick_up)
        carry_state(run)
        if undone.waited(run, by_hand) and not getattr(run, "state_unread",
                                                       None):
            keep_state(run)
    run.kept.keep_in(folder)
    run.facts.keep_in(folder)
    run.committer.keep_in(folder)
    manifest.written_whole(folder / "workdir",
                           str(run.workdir).encode("utf-8"))
    if run.start is not None and run.start.hashed:
        run.start.save(folder)
    if run.suite == baseline.ON and run.suite_baseline() is None:
        print("no suite baseline: " + (run.baseline or {}).get(
            "why", "the run skips tests"))
    if redorder.ordered(fm) or run.order.skip or run.order.proof:
        run.order.save(folder)
    if run.skipped:
        skips.save(folder, run.skipped)
    project.keep(folder, run.project)
    if asked is not None:
        task.save(folder, asked)
    if aim is not None:
        goal.save(folder, aim)
    models.save(folder, chosen)
    models.save(folder, efforts, models.EFFORT_FILE)
    selection.save(folder, selection.document(table, flow, run_default, per))
    print("selection (runs/" + run_id + "/" + selection.FILE + "):")
    print("\n".join(selection.lines(table)))
    noticed = connectors.env_notice() if selection.selects(table) else ""
    if noticed:
        print(noticed)
    chain.wrote(folder)
    if found:
        record = found.carried(folder, run_id, order, shape,
                               workdir=str(run.workdir))
        if kind == ruling.REQUEST:
            record.data["task"] = asked
            for name in order[order.index(start):]:
                record.mark(name, manifest.NOT_RUN)
        if closing:
            record.mark(start, manifest.PASSED,
                        (found.step(start) or {}).get("in") or pick_up,
                        out.output)
    else:
        record = manifest.Manifest.new(folder, run_id, flow, fm["name"], order,
                                       shape, task=asked, models=chosen,
                                       workdir=run.workdir, origin=origin,
                                       resumes=pick_up)
        if not pick_up and events.start_said():
            record.data["start"] = events.start_said()
        for name in order[:order.index(start)]:
            record.mark(name, manifest.PASSED, pick_up)
    if found:
        route.ups.update(found.data.get("raised") or {})
        sent = sentback.carry(run, route, found, start) \
            if undecided(found) else None
        if sent:
            if start == run.fan:
                run.plan = out
            out, came_from = sent
    record.data["raised"] = route.ups
    sentback.keep(record, run, route, getattr(run, "case_for", None))
    # the id's stamp is local time, which a move to another zone puts back
    record.data["began"] = round(started.timestamp(), 3)
    record.data["brief"] = briefing.kept(run.briefed, run.handed)
    record.data["flows"] = str(Path(prompts.FLOW_ROOT[0]).resolve())
    if run.project.named:
        record.data["project"] = str(run.project.path)
        print(run.project.said())
    if run.suites:
        print(suites.said(run.suites, run.start))
        none = suites.unnamed(run.suites, run.start) \
            if run.start is not None and run.start.hashed else ""
        if none:
            print(none)
    if held:
        record.data["caps"] = held
    if made:
        record.data["worktree"] = made
    moved = gate_python_moved(found, pythons)
    if moved:
        print(moved)
    if pythons:
        record.data["gate_python"] = pythons
    else:
        record.data.pop("gate_python", None)
    record.started_in(run.workdir, state.RUNS)
    run.record = record
    run.sessions = dict(record.data.get("sessions") or {})
    run.keeps_warm = warm.wanted(sys.argv)
    said = cachelife.operators(run)
    if said:
        print(said)
    if run.keeps_warm:
        warm.Warmer(run).start()
    record.data["signoff"] = run.signoff
    record.save(run.budget)
    del unrecorded[:]
    for decided, why in notes:
        decisions.record(folder, decided, why)
    if raised:
        # a raised cap is a person letting the run spend more, a ruling like
        # an --answer, so it is kept where the handoff reads the rulings
        run.rule(*raised, by="cap")
    if answer is not None:
        asker = (found.data.get("stopped") or {}).get("step") or start
        files = ruling.files_to_change(answer, run.request(),
                                       run.spec_paths()) \
            if kind == ruling.OVERRIDE and not picking and ruling.asked_lines(
                found.data.get("stopped")) else {}
        shut = fm.get("spec_files") == "read-only" and bool(
            picking or ruling.handed_back(answer))
        handed = ruling.handed_scope(found.data.get("stopped"), lead_of(fm),
                                     shut) if ruling.handed_back(answer) else ""
        by = ruling.picked_by(run.lead, ruling.who()) if picking \
            else ruling.who()
        run.rule(ruling.decided(asker, answer),
                 ruling.why(asker, pick_up, question, answer, by, kind, files,
                            also=handed, shut=shut), by="answer")
        page = state.RUNS / pick_up / asker
        stood = asking.stopped_decided(run, asker, page.read_text(
            encoding="utf-8"), pick_up) if kind is None \
            and asker == lead_of(fm) and ruling.handed_back(answer) \
            and page.is_file() \
            and not ruling.held_edits(found.data.get("stopped")) else ""
        if kind == ruling.REQUEST:
            run.amended(asker, ruling.told(question, answer, kind))
            print("ruled: the request is amended, and the run starts again at "
                  + start)
        elif closing:
            print("ruled: the change to the tests stands, and the run goes on"
                  " to its end")
        else:
            run.tell(start, stood + ruling.told(
                question, answer, kind, files, lead=leads, step=start, shut=shut,
                also=handed, change=not picking and run.writes_for(start) in (
                    "tests", "product") and bool(run.spec_opened())))
            print("ruled: " + start + " runs again with the answer")
    if pick_up and start not in run.ruled:
        # the go the last answer was handed to may have been cut off
        run.ruled[start] = ruling.earlier(run.told.get(start))
    return Leg(flow=flow, fm=fm, run=run, route=route, record=record,
               folder=folder, run_id=run_id, started=started, ticks=ticks,
               clock=clock, made=made, origin=origin, earlier=earlier, asked=asked,
               pick_up=pick_up, order=order, todo=todo, start=start,
               found=found, seen=seen, out=out, came_from=came_from,
               uncut=uncut, stands=stands, closing=closing)
