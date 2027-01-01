import json
import sys
from pathlib import Path

from . import doorcli, state, task, tickets
from .config import config, no_folder
from .prompts import FLOW_ROOT, flow_path, mangled


def flows():
    root = Path(FLOW_ROOT[0])
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir()
                  if p.is_dir() and not p.name.startswith("_"))


def finds(name, argv):
    """point FLOW_ROOT at the folder `name` is found in by the one finder
    (`doctor.root_of`); left as it is when --flows names one or no folder
    holds it."""
    from . import doctor, prompts

    if "--flows" in argv:
        return
    root = doctor.root_of(name, argv)
    if root is not None:
        prompts.FLOW_ROOT[0] = str(root)


def missing(name=None):
    """-> what to say when there is no flow to run where the run looked.
    the flows ship in a clone, not in the package, so `flows` is only there
    when the run starts from the top of one."""
    from . import doctor, prompts

    root = prompts.FLOW_ROOT[0]
    known = flows()
    if name and "--flows" not in sys.argv:
        looked = doctor.roots(sys.argv)
        root = ", ".join(str(r) for r in looked) or root
        known = sorted(set(n for r in looked for n in doctor.flows_in(r))) \
            if looked else known
    if name and known:
        return ("no flow called " + name + " in " + root + ". there is: "
                + ", ".join(known))
    said = ("no flow called " + name + " in " + root) if name \
        else "no flows in " + root
    return (said + ": run from the top of a clone of agentweft, or name the"
            " folder with --flows <dir>")


def reserved(name):
    """-> why `name` cannot be a flow, "" when it can. the names of commands
    agentweft is to grow are kept now, so a flow folder never takes one first;
    a case-blind file system finds `Status` for `status`."""
    if name.lower() not in RESERVED:
        return ""
    return (name + " is a name agentweft keeps for a command, so no flow can"
            " have it: rename the folder. kept: " + ", ".join(RESERVED))


def listed_root(argv):
    """-> the folder `list --json` reads: the one --flows names, else the
    one the MCP server reads the flows it starts from, so a session picks
    among the flows `run_start` takes."""
    if "--flows" in argv:
        return Path(FLOW_ROOT[0]).resolve()
    from agentweft.mcp import server

    return server.flows_root()


def flow_entry(name):
    """-> what a session needs of one flow to pick it: its steps, its
    promises, the lead it names (`automation` is false when it names none,
    so every question goes to the operator) and whether it takes a task."""
    from agentweft.flow.spec import lead_of, off_lead

    out = {"name": name}
    if reserved(name):
        out["refused"] = reserved(name)
        return out
    try:
        spec = config(name)
        lost = mangled(name, spec)
    except Exception as e:
        lost = str(e) or type(e).__name__
    if lost:
        out["broken"] = lost[:200]
        return out
    out.update({
        "steps": [s.get("role") for s in spec.steps if isinstance(s, dict)],
        "schedule": spec.get("schedule") or None,
        "takes_task": bool(task.places(flow_path(name), spec)),
        "promises": {"inputs": spec.promises.inputs or "",
                     "outputs": spec.promises.outputs or "",
                     "invariants": list(spec.promises.invariants)},
        "lead": spec.raw.get("lead"),
        "automation": bool(lead_of(spec.raw) or off_lead(spec.raw)),
        "runner_steps": runner_steps(spec)})
    return out


def runner_steps(spec):
    """-> the steps the runner adds to a run of the flow after its own, as
    the flow asks for them: the acceptance checks and the retro, each
    marked as the runner's, the retro `conditional` when it runs only on a
    run that had something to look back at."""
    from . import acceptance, retro

    out = []
    if acceptance.on(spec):
        out.append({"role": acceptance.ROLE, "made_by": "runner",
                    "conditional": False})
    if retro.on(spec):
        out.append({"role": retro.ROLE, "made_by": "runner",
                    "conditional": retro.conditional(spec)})
    return out


def listed_flows(argv):
    """-> (the root read, the flows the server starts, each flow's entry)
    as `list --json` and `list --brief` say them; raises ValueError for a
    root or an `mcp:` block that cannot be read."""
    from agentweft.mcp import server

    root = listed_root(argv)
    starts = server.allowed()
    was = FLOW_ROOT[0]
    FLOW_ROOT[0] = str(root)
    try:
        listed = [dict(flow_entry(n), startable=n in starts)
                  for n in flows()]
    finally:
        FLOW_ROOT[0] = was
    return root, starts, listed


def list_json(argv):
    try:
        root, starts, listed = listed_flows(argv)
    except ValueError as e:
        print(json.dumps({"error": str(e)}))
        return 1
    print(json.dumps({"root": str(root), "starts": starts, "flows": listed},
                     ensure_ascii=False))
    return 0 if listed else 1


def brief_of(f):
    """-> one flow of `list --brief` in one line: what it takes and gives,
    its lead, and that it takes no task where it does not."""
    from agentweft.roles.names import name_of

    p = f["promises"]
    lead = ("lead " + name_of(f["lead"])) if f.get("automation") else \
        "no lead: every question goes to the operator"
    return (f["name"] + ": takes " + " ".join(p["inputs"].split())
            + "; gives " + " ".join(p["outputs"].split()) + "; " + lead
            + ("" if f.get("takes_task") else "; takes no task"))


def list_brief(argv):
    """`list --brief`: the flows `list --json` names startable, one line
    each (`brief_of`)."""
    try:
        _, _, listed = listed_flows(argv)
    except ValueError as e:
        print("error: " + str(e))
        return 1
    shown = [f for f in listed if f.get("startable") and "promises" in f]
    for f in shown:
        print(brief_of(f))
    return 0 if shown else 1


def cmd_list():
    if "--json" in sys.argv:
        return list_json(sys.argv)
    if "--brief" in sys.argv:
        return list_brief(sys.argv)
    if not flows():
        print(missing())
        return 1
    for name in flows():
        if reserved(name):
            print(name + "  REFUSED  " + reserved(name))
            continue
        try:
            spec = config(name)
        except Exception as e:
            print(name + "  BROKEN  " + str(e)[:60])
            continue
        roles = ", ".join(s["role"] for s in spec.steps)
        print(name + "  [" + roles + "]  " + (spec.get("schedule") or "on demand"))
    return 0


def need(n, usage):
    """the args a command cannot run without. forgetting one used to print a
    traceback at you, which reads like the tool broke rather than the call."""
    if len(sys.argv) <= n:
        print("usage: " + usage)
        return False
    return True


def cmd_show():
    if not need(2, "agentweft show <flow>"):
        return 1
    name = sys.argv[2]
    if reserved(name):
        print(reserved(name))
        return 1
    finds(name, sys.argv)
    try:
        spec = config(name)
    except FileNotFoundError:
        print(missing(name))
        return 1
    except ValueError as e:
        print(name + "/flow.yaml is wrong: " + str(e))
        return 1
    if mangled(name, spec):
        print(mangled(name, spec))
        return 1
    print(spec.name)
    if spec.promises.inputs:
        print("  in:  " + spec.promises.inputs)
    if spec.promises.outputs:
        print("  out: " + spec.promises.outputs)
    from agentweft.guardrails import promises
    for i, by in promises.shown_by(spec.steps, spec.promises.invariants):
        print("  always: " + i + ("  (shown by " + ", ".join(by) + ")"
                                  if by else ""))
    if spec.get("verify") is not None:
        print("  verify: " + spec.get("verify"))
    where = task.places(flow_path(name), spec)
    if where:
        print("  task: " + task.MARK + " in " + ", ".join(where))
    if RESOLVED in sys.argv:
        return show_resolved(spec)
    return 0


RESOLVED = "--resolved"


def show_resolved(spec):
    """-> the exit code of printing who would serve each call of a run of
    `spec` with the flags given, and what it would ask; nothing is started
    and nothing is called."""
    from . import models, selection

    try:
        chosen = models.chosen(sys.argv)
        efforts = models.efforts(sys.argv)
        run_default, per = selection.flags(sys.argv)
        wrong = models.unknown(chosen, spec) or \
            models.unknown(efforts, spec) or models.unknown(per, spec)
        if wrong:
            raise ValueError(wrong)
        table, bad = selection.resolve(spec, chosen, efforts, run_default,
                                       per)
    except ValueError as e:
        print(str(e))
        return 1
    if bad:
        print("the run's connectors do not hold: " + "; ".join(bad))
        return 1
    print("  resolved:")
    print("\n".join("  " + line for line in selection.lines(table)))
    return 0


def sessions():
    """-> the help's words on starting a session in each client core has an
    adapter for (`Client.install`), each led by ", or "."""
    from agentweft import clients

    from .init import install_words

    return "".join(", or " + install_words(cls.install)
                   for cls in clients.core() if cls.install)


def cmd_help():
    print("""usage:
  start here: agentweft init, then agentweft doctor, then a flow from a
    terminal""" + sessions() + """
  agentweft init [--yes] [--force]   the connector a first run needs
  agentweft <flow> [--force] [--resume [run-id] [--force-owner "<why>"]]
                   [--flows <dir>]
                   [--workdir <dir>] [--worktree [commit]]
                   [--project <file>]
                   [--task "<text>" | --task-file <path>]
                   [--goal "<text>" | --goal-file <path>]
                   [--answer "<text>" | --answer-file <path>]
                   [--relayed <client>]
                   [--connector <name>] [--connector-for <role>=<name>,...]
                   [--tier-for <role>=<tier>,...]
                   [--model-for <role>=<model>,...]
                   [--effort-for <role>=<level>,...]
                   [--skip <gate>[,<gate>] "<reason>"]
                   [--skip-tests "<reason>"] [--continue <run|commit>]
                   [--max-calls <n>] [--max-tokens <n>]
                   [--on-stop keep|revert-tests] [--keep-warm]
                   [--target <branch>]
                   [--output-format text|json|stream-json]
  agentweft list [--json | --brief]   what flows there are; --json gives
                                  each one's promises and lead, read from
                                  the flows the MCP server starts; --brief
                                  the startable ones, one line each
  agentweft size [<path> ...] [--workdir <dir>] [--since <commit>]
                   [--ranking <file> | --flow <flow>] [--json | --brief]
                                  how big and how risky the change in the
                                  place is, the named paths counted in;
                                  --brief in one line
  agentweft show <flow> [--resolved [flags]]   what one promises; with
                                  --resolved, who serves each call and what
                                  it asks, at $0
  agentweft spend                 what the last runs cost
  agentweft doctor|check [--workdir <dir>] [--project <file>]
                   [--json | --brief]   is this machine set up to
                                  run a flow: the flows it finds, each
                                  provider, each client, the gates' python;
                                  with the project named, whether the runner
                                  its file declares is there and its control
                                  test is green, which runs that test;
                                  --brief only what fails or warns, and a
                                  count
  agentweft settings              every setting in plain words, its default
                                  and where to change it (docs/settings.md)
  agentweft step <flow> <role-or-step> [--workdir <dir>] [--project <file>]
                   [--connector <name>] [--connector-for <role>=<name>,...]
                   [--tier-for <role>=<tier>,...]
                   [--model-for <role>=<model>,...]
                   [--effort-for <role>=<level>,...]
                                  one step, nothing written down; who
                                  serves it is said on stderr, and so is a
                                  commit it made in a project that takes
                                  none (exit 2)
  agentweft workflow              the phase list, and where it stops
  agentweft vocab                 flow words against phase words, counted
  agentweft verify <run-id>       does that run's record still hold
  agentweft status|questions <run> [--json]   where a run is, what it
                                  waits on (docs/front-door.md)
  agentweft events <run> [--since <n>] [--follow]   its events
  agentweft answer <run> [--question <id>] [--option <id>]
                   [--text "..." | --file <path>] [--relayed <client>]
                                  answer it: an option, its words, or the
                                  words alone
  agentweft cancel|resume <run>   close it, or start its next leg
  agentweft report <run> --json   handoff.json
  agentweft patch <run> [--out <file>] [--with-notes]
                                  what the run changed and added, as one
                                  patch, and the git command that takes it
                                  into another tree; --apply applies nothing,
                                  it prints that command and exits 1
  agentweft mcp                   the MCP server on stdio, as the
                                  plugin's .mcp.json starts it
  agentweft client <name> guard|ready|hello|starting
                                  a client adapter's hooks, as its
                                  plugin calls them (`mcp <hook>` is the
                                  older spelling)
  agentweft bench <set> [--k <n>] [--live]   score a flow on tasks
  agentweft bench --compare [--base <sha>]   this commit's scores
                                  against an earlier one's; `agentweft
                                  bench` alone prints every form of it and
                                  its flags
  agentweft worktree [remove <run-id> [--force]]   the runs' own
                                  worktrees, or remove one
  agentweft tests <run-id> --own [--print]   run that run's own tests on the
                                  project's suites again: the ones it wrote,
                                  the ones it showed red and each that failed
                                  in it; --print only their commands
  python rollup.py [--flow x] [--failed]

from a clone, run.py takes the same words as `agentweft`. --help or -h
anywhere prints this. every command reads --flows.

init      asks, top-down by kind and from the adapters installed, how steps
          run (a runner, the default; an API; or custom), then which runner
          or which provider (a URL asks its address and the format it
          speaks), where its model comes from, how it signs in (only the
          kinds that fit) and a model per tier only where the provider has
          no default map; each question says what to type, Enter taking the
          default it names. the adapter the answers resolve to is shown once,
          as (adapter: <name>) in the closing summary. written to
          connectors.yml in the operator's agentweft folder; custom takes the
          path of a connectors file the operator wrote (a path typed at the
          first question is custom too) and copies it there, or points to
          docs/connectors.md and docs/adapters.md and writes nothing; over a
          connectors.yml already there it asks keep as is (the default) or
          set up again; writes every other setting, commented out at its
          default, to settings.env in the same folder; says in one line that
          they stand at their defaults (agentweft settings says each), then
          checks the setup in doctor's brief form, says how to drive runs
          from a client whose program is on PATH, and prints one next step
          (the first FAIL line, when there is one). --yes takes every
          default, keep as is on a re-run; --force writes settings.env
          again, keeping the lines set.
          `agentweft init --help` prints this part alone
--force   ignore the schedule
--resume  pick up a run that did not finish, read from its own manifest: the
          one named, or the newest of that flow. one that died starts again
          at the step that died; one that waits for the operator carries on at
          the step after it. it keeps the task, the models, the place and what
          the run had spent; a flow edited since then needs --force, and
          so does a run whose record no longer holds (see verify). a run
          still running in another live process, or running on another
          host or user, is refused; --force-owner "<why>" carries it on
          anyway, written to decisions.md with who gave it
--workdir the directory the run works in, over the flow's own `workdir`.
          a resumed run stays in the one it started in
--worktree  the run works in a git worktree of its own, made from HEAD (or
          the commit named) under runs/worktrees/<run-id>, and never touches
          the tree it was started from. the flow's `worktree` does the same.
          the worktree is left for the operator; the handoff says where it is,
          how to bring the change back and how to remove it. a resumed run carries
          on in the same one
--project  the project file of the run (docs/orchestrate.md), read whole in
          place of the place's own orchestrate/project.yml. it may lie
          outside the place, so a repo the run must leave as it is needs none
          of its own; the head names it. a resumed run keeps what it said
          when the run started
--project-hash  the sha256 the --project file has to have, or nothing starts:
          a session passes it for a file the operator agreed to (docs/mcp.md)
--task    what this run is for: a bug, a feature, a question. it goes where
          the flow wrote {TASK}, and a flow without one refuses it. a flow
          with one does not start without it. a resumed run keeps the task
          it started with
--task-file  the same, read from a UTF-8 file. for anything longer than a
          line
--goal    the problem the run solves, the why beside the task. kept apart
          from every spec file, so no step can cite it as a spec line.
          --goal-file reads it from a UTF-8 file
--answer  with --resume <run id>: the operator's answer to the question the
          run waits on. the step that asked runs again with it, and the
          question, the answer and who gave it go into decisions.md.
          --answer-file reads a longer answer from a file
--relayed  with --answer: the program that passed the operator's answer on,
          recorded as relayed:<client>
--connector  the connector every call of this run is served by, over the
          operator's rules and the flow's own. a resumed run keeps it
--connector-for  the connector one role's steps are served by, over
          --connector. a resumed run keeps it
--tier-for  the tier one role asks for this run: light, standard, strong
          or frontier, read from its connector's map, over the step's and the
          flow's own. a resumed run keeps the ones it started with
--model-for  the model id one role runs on for this run, over its tier. a
          resumed run keeps the ones it started with
--effort-for  how hard one role's model thinks for this run: low, medium,
          high, xhigh or max, over the step's and the flow's own. a step sent
          back goes again one level higher, up to xhigh. a resumed run keeps
          the ones it started with
--skip    turn the named gates off for this run, each with the reason:
          every step's gate of that name passes as not run, saying why. the
          reason is required and goes into decisions.md and the handoff; a
          name that is no gate, or that no step of the flow has, is refused.
          `tests` names red-test, red-first and the test order checks
--skip-tests  short for --skip tests: run a flow whose steps say what they
          write without any test check, so no red test is needed before
          product code
--continue  carry the red tests of an earlier run of the same place, or of
          the start commit's tests added since <commit> and any test file
          not committed yet (HEAD for those alone), once each is seen to
          still hold
--max-calls / --max-tokens  the cap for this run, over the flow's own; 0
          is no cap. a run that parked at its cap carries on only with it
          raised, and the change is written to decisions.md
--on-stop  what a run that stops short does with the tests it added or
          changed, over the flow's `on_stop`. either way each one left red
          is named in the handoff; `keep` (the default) leaves them, and
          `revert-tests` puts the test files back to their bytes at the start
--keep-warm  a `continue: resume` step whose session has waited close to
          its cache's lifetime gets one cheap call that keeps the cache and
          uses no tool, at most three per session. off unless given
--target  the branch the run's change is for. without it, a run in a
          worktree of its own is for the branch checked out in the
          operator's tree,
          and any other run for the upstream of the branch checked out. a
          run that changed files and got through is signed off only if the
          change still merges onto that branch's head as it is at the end,
          checked with read-only git; a resumed run keeps the one it started
          for. a branch git does not know is refused before the first step""")
    return 0


def cmd_step():
    """agentweft step <flow> <role-or-step> - one step, nothing written.

    debugging a prompt meant running the whole flow and paying for all of it.

    a role is enough while it is one step, and a role run twice is the case
    where it is not: `reviewer` is then the first of the pair and the other
    one is only reachable by its own name.
    """
    if not need(3, "agentweft step <flow> <role-or-step>"):
        return 1

    import os

    from agentweft.flow.spec import step_id, steps_named
    from agentweft.roles import resolver

    from . import models, prompts, selection, stops
    from .config import config
    from .engine import Run, given_project, load_env
    from .handoff import Handoff

    workdir = None
    if "--workdir" in sys.argv:
        i = sys.argv.index("--workdir")
        if len(sys.argv) <= i + 1:
            print("--workdir needs a directory")
            return 1
        workdir = sys.argv[i + 1]
    try:
        held = given_project(sys.argv)
        load_env(workdir or ".", held)
    except ValueError as e:
        print(str(e))
        return 1
    flow, name = sys.argv[2], sys.argv[3]
    if reserved(flow):
        print(reserved(flow))
        return 1
    try:
        asked = tickets.taken(task.given(sys.argv), lambda: workdir or ".")
    except ValueError as e:
        print(str(e))
        return 1
    try:
        spec = config(flow)
    except FileNotFoundError:
        print(missing(flow))
        return 1
    except ValueError as e:
        print(flow + "/flow.yaml is wrong: " + str(e))
        return 1
    if mangled(flow, spec):
        print(mangled(flow, spec))
        return 1
    try:
        chosen = models.chosen(sys.argv)
        efforts = models.efforts(sys.argv)
        run_default, per = selection.flags(sys.argv)
        wrong = models.unknown(chosen, spec) or \
            models.unknown(efforts, spec) or models.unknown(per, spec)
        if wrong:
            raise ValueError(wrong)
        routes, bad = selection.routes(spec, chosen, efforts, run_default,
                                       per)
        if bad:
            raise ValueError("the run's connectors do not hold: "
                             + "; ".join(bad))
    except ValueError as e:
        print(str(e))
        return 1
    for s in steps_named(spec.steps, name)[:1]:
        lost = prompts.unread(flow, step_id(s), s["role"])
        if lost:
            print(lost)
            return 1
    table = [r.entry() for r in routes.values()]
    by_role = resolver.resolve(spec.raw, prompts.flow_path(flow),
                               spec.promises.as_prompt())
    try:
        run = Run(flow, spec, by_role, task=asked, workdir=workdir,
                  chosen=chosen, efforts=efforts, routes=routes,
                  connector=run_default, held=held)
    except ValueError as e:
        print(str(e))
        return 1
    named = steps_named(spec.steps, name)
    step = step_id(named[0]) if named else name + ".md"
    ids = [step_id(s) for s in spec.steps]
    if step not in ids:
        print("no step called " + name + " in " + flow + ". there is: "
              + ", ".join(ids))
        return 1
    entry = [r for r in table if r["step"] == step]
    if selection.selects(entry):
        print("\n".join(selection.lines(entry)), file=sys.stderr)
    previous = ""
    if not os.isatty(0):
        previous = sys.stdin.read()
    from .errors import Fatal, Outage

    try:
        out = run.step(step, previous=Handoff("stdin", previous))
    except Outage as e:
        print("provider outage: limit reached, resets " + e.resets)
        return 2
    except Fatal as e:
        print(str(e))
        return 1
    finally:
        moved = run.committed(step)
        if moved:
            print("stopped at " + step + ": " + moved, file=sys.stderr)
    print(out.output)
    return stops.exit_code(stops.GATE) if moved else 0


def cmd_workflow():
    """agentweft workflow - print the phase list i brought over.

    it reads and it prints. a phase loads as a flow spec now, and that changed
    nothing about running one: the runner executes a flow it is asked for, and
    nothing asks it for these. this is so the file is at least visible from the
    outside instead of being a diagram i remember.
    """
    from agentweft.orchestrate import workflow

    wf = workflow.load()
    print(wf.name + "  (lead: " + wf.lead + ")")
    for phase in wf.phases:
        seats = ", ".join(str(a) for a in phase.agents)
        line = "  " + phase.name + "  [" + seats + "]"
        if phase.loop > 1:
            line += "  x" + str(phase.loop)
        if phase.sequential:
            line += "  one at a time"
        print(line)
        if phase.entry:
            print("      in:  " + phase.entry)
        if phase.produces:
            print("      ->   " + phase.produces)
        if phase.exit:
            print("      out: " + phase.exit)
        if phase.gate:
            print("      STOPS, waits for " + phase.gate)
    return 0


def cmd_vocab():
    """agentweft vocab - the flow vocabulary against the phase one.

    the docs say a phase is a flow. this prints the arithmetic behind that:
    what both sides have a name for, what only one of them does, the two words
    that mean different things depending on which file you are in, and what
    the merge could not carry across.
    """
    from agentweft.orchestrate import compare

    for line in compare.report():
        print(line)
    return 0


def cmd_doctor():
    from .doctor import cmd_doctor as doctor

    return doctor()


def cmd_settings():
    from .settings_page import main

    return main([])


def cmd_provider():
    print("provider is now doctor, which checks the setup and finds the flows"
          " itself: agentweft doctor")
    return 1


def cmd_spend():
    """the last twenty runs that say what they spent, finished and stopped
    alike since a run that stopped short was paid for all the same, then the
    same runs per flow and per provider."""
    from . import spend

    for line in spend.report(state.RUNS):
        print(line)
    return 0


def cmd_verify():
    """agentweft verify <run id> - does the run's record still hold.

    reads its steps.jsonl back against the chain each line carries, the head
    the manifest kept and the files the last line names, and says the first
    line that was edited, dropped or put out of order. exit 1 when it breaks
    or there is nothing to check.
    """
    if not need(2, "agentweft verify <run id>"):
        return 1
    from . import chain

    run_id = sys.argv[2]
    folder = state.RUNS / run_id
    try:
        a_run = folder.is_dir()
    except OSError:
        a_run = False
    if not a_run:
        print("no run called " + run_id + " in " + str(state.RUNS))
        return 1
    found = chain.verify(folder)
    if found.broken:
        print(run_id + ": broken: " + found.broken)
        return 1
    if found.unchained:
        print(run_id + ": " + str(found.lines) + " lines written before the"
              " record was chained, so there is nothing to check them by")
        return 1
    if not found.lines:
        print(run_id + ": no steps.jsonl lines to check")
        return 1
    print(run_id + ": holds, " + str(found.lines) + " lines, head "
          + found.head[:16])
    return 0


def cmd_worktree():
    from . import worktrees

    return worktrees.cmd()


def cmd_tests():
    from . import owntests

    return owntests.cmd()


# the commands that look in the folder `--flows` names; `size` does only for
# the flow it is given
READ_FLOWS = ("list", "show", "step", "doctor", "check", "vocab")


def nowhere(name, argv):
    """-> why the folders argv names for command `name` can be none, "" for a
    command that does not look there."""
    why = ""
    if name in READ_FLOWS or (name == "size" and "--flow" in argv):
        why = no_folder("--flows", argv)
    if name == "step":
        why = why or no_folder("--workdir", argv)
    return why


def command(name):
    """-> the exit code of one of COMMANDS. `--flows` is read here, so it
    names the folder for every command and not only for a run."""
    from .engine import console, cut_short

    # these two answer another program and end with it; the others do their
    # work whether or not anyone reads what they print
    console(keep=name not in ("mcp", "client"))
    if "--flows" in sys.argv:
        i = sys.argv.index("--flows")
        if len(sys.argv) <= i + 1:
            print("--flows needs a directory")
            return 1
        FLOW_ROOT[0] = sys.argv[i + 1]
    if nowhere(name, sys.argv):
        return refused(name, nowhere(name, sys.argv))
    code = COMMANDS[name]()
    return 1 if cut_short() and not code else code


def refused(name, why):
    """-> 1, once `why` is said the way the command answers: an object for a
    program that asked for one."""
    if "--json" not in sys.argv:
        print(why)
        return 1
    said = {"error": why}
    if name in ("doctor", "check"):
        said.update(ok=False, flows=[], checks=[], gates_python=[])
    print(json.dumps(said, ensure_ascii=False))
    return 1


HELP = ("--help", "-h")
VALUED = ("--flows", "--workdir", "--task", "--task-file", "--connector",
          "--connector-for", "--tier-for", "--model-for", "--effort-for",
          "--skip-tests", "--continue", "--max-calls", "--max-tokens",
          "--on-stop", "--target", "--output-format", "--force-owner",
          "--answer", "--answer-file", "--since", "--option", "--text",
          "--file", "--question", "--relayed", "--base", "--k", "--skip",
          "--ranking", "--flow", "--goal", "--goal-file", "--project",
          "--project-hash", "--out")


def asks_help(argv):
    """-> whether the words after the program ask for help: --help or -h
    anywhere, but not as a flag's value (`--skip` takes two)."""
    rest = list(argv[1:])
    for n, word in enumerate(rest):
        if word not in HELP:
            continue
        before = rest[n - 1] if n else ""
        if before in VALUED or (n > 1 and rest[n - 2] == "--skip"):
            continue
        return True
    return False


def helped(argv):
    """-> the exit code of printing the usage when `argv` asks for help,
    None when it does not; nothing is started either way."""
    if not asks_help(argv):
        return None
    if len(argv) > 1 and argv[1] == "init":
        return cmd_init()
    return cmd_help()


def entrypoint():
    """what `agentweft` on the path calls."""
    from . import output
    from .engine import main as _main

    said = helped(sys.argv)
    if said is not None:
        return said
    fmt, wrong = output.format_of(sys.argv)
    if wrong:
        print(wrong)
        return 1
    if len(sys.argv) > 1 and sys.argv[1] in COMMANDS:
        return command(sys.argv[1])
    if fmt != "text":
        return output.run(fmt, _main)
    return _main()


def cmd_patch():
    from .patch import cmd_patch as patch

    return patch()


def cmd_size():
    from .sizing import cmd_size as size

    return size()


def cmd_bench():
    from agentweft.bench import __main__ as bench

    return bench.main(sys.argv[2:])


def cmd_init():
    from .init import cmd_init as init

    return init()


COMMANDS = {"init": cmd_init, "list": cmd_list, "show": cmd_show,
            "help": cmd_help, "spend": cmd_spend,
            "step": cmd_step, "provider": cmd_provider, "doctor": cmd_doctor,
            "check": cmd_doctor, "settings": cmd_settings,
            "workflow": cmd_workflow,
            "vocab": cmd_vocab, "verify": cmd_verify, "bench": cmd_bench,
            "worktree": cmd_worktree, "tests": cmd_tests, "size": cmd_size,
            "patch": cmd_patch, "--help": cmd_help, "-h": cmd_help}
COMMANDS.update(doorcli.COMMANDS)
RESERVED = ("status", "events", "questions", "answer", "cancel", "resume",
            "report", "capabilities", "doctor", "check", "provider", "mcp",
            "acp", "settings", "size", "client")
