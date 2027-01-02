# agentweft

a software factory for coding agents. it takes a bug or a feature spec and a
repo, and hands back a tested change. one agent writes the failing test,
another writes the code, and for a feature two more review it. between them it
runs the checks itself: the new test has to fail without the change, the whole
suite has to pass with it (a test that was red before the run is named, not
held against it), and changing what an older test checks needs the operator's
ruling, or their word that the lead may decide. a step whose check fails goes
again once; when it fails again, or a question is not the run's to settle, the
run stops and says why.

underneath is a harness: a runner and its checks. a flow is a folder: a spec
that says what it promises, and a markdown file for each role it has something
to tell. the runner runs the roles in order, keeps a record a stopped run is
picked up from, checks the output against the promises, and stops at the cap
on calls, and on tokens where the flow or the run sets one. the coding flows
are two of the ones that ship; the others review a diff, read logs, and write
digests, summaries, release notes and audits. several runs can go side by
side, each in a git worktree of its own (`--worktree`).

the specs are the warp, the agents are the weft.

## why

a flow that calls a model four times can go wrong in four places and tell you
about none of them. what this is really for is the boring half: knowing what
ran, what it produced at each step, what it cost, whether it kept its own
promises, and being able to pick it up when it dies halfway.

it started as a pile of prompts i was pasting into a terminal twice a week.

## five minutes

from the top of the clone, in a virtual environment of its own:

    python -m venv .venv
    source .venv/bin/activate          (linux, macos)
    source .venv/Scripts/activate      (windows, git bash)
    .venv\Scripts\activate             (windows, cmd or powershell)
    pip install -e .
    agentweft list --flows examples
    agentweft minimal --force --flows examples

type only the activate line for the shell in use.
`pip install -e .` puts the `agentweft` command on the environment's path:
every command a run prints names it, the carry-on line for a run waiting on
a question included. the examples run on a fake provider, so that works with
no key and no setup. `docs/quickstart.md` goes further.

before a run that calls a model:

    agentweft init

it asks how the models are reached (a program on this machine such as Claude
Code or Codex, or an API) and how that signs in, writes the answers to
agentweft's own config folder, checks the setup and prints the next command.
`agentweft init --yes` asks nothing and takes Claude Code under its own login.

then a flow is pointed at a task, instead of a copy of the flow per task:

    agentweft fix-with-test --workdir ../my-project --task "add(1, 2) returns -1"
    agentweft fix-with-test --workdir ../my-project --task-file bug.md
    agentweft build-feature --workdir ../my-project --task "add mul(a, b) to calc.py"
    agentweft build-feature --workdir ../my-project --task-file spec.md

a `--task-file` path is read from the folder agentweft starts in, not from
`--workdir`: a spec kept in the project is `--task-file ../my-project/spec.md`.

the gates of those two flows run the project's own tests: vitest, or any command
that ends in exit 0 when its tests pass, one or several of them, where its
project file says so (`docs/quickstart.md`, "a project that is not on pytest"),
else `python -m pytest`, on the operator's python: the file `AGENTWEFT_PYTHON` names, else the active
environment's (`VIRTUAL_ENV`), else the first `python` in a folder of `PATH`
given as a full path; never one found in the project folder, and never
agentweft's own interpreter unless one of those three names it. with the
environment above active, that is the `.venv` one, which has no pytest until
it is added: `pip install pytest` there, and whatever the project's tests
import. a run whose gates have no
python, or one that cannot start pytest, refuses to start and says why,
before anything is spent. `agentweft doctor` says which python the gates
start and whether it can start pytest, and which model a step asks for and
whether the price table lists it.

both flows take `--task` or `--task-file`. the text goes where the flow wrote
`{TASK}` (`docs/flows.md`). `fix-with-test`
writes a failing test for a bug, then the patch. `build-feature` writes the
failing tests for a spec, then the code, with the whole suite run before its
two reviewers see it: one reads it against the spec, one runs what the tests
do not.

which model each role runs on is a switch on the run, not an edit to the flow:

    agentweft code-review --force --task-file change.diff --tier-for reviewer=light --model-for worker=opus

a tier per role with `--tier-for`, a model id with `--model-for`;
`docs/providers.md` has the order they win in,
and every step's line in `steps.jsonl` records what it was asked to run on.

## from Claude Code

a run can be started and answered from a Claude Code session too, through a
plugin in the clone. with the environment above active, from the project's
folder:

    claude --plugin-dir "<clone>/agentweft/integrations/claude-code"

`agentweft init` prints that line with the clone's folder filled in, when
`claude` is on the path. then, in the session:

    /agentweft:run fix-with-test add(1, 2) returns -1

the first word is the flow and the rest is the task, as typed. or ask in plain
words for an agentweft run: the session picks the flow, shows the task, and
is told to start nothing until `start it` is picked. a question the run asks
comes back into the session, and the answer goes to the run as given. the end
comes back too, with the path of the handoff. while the run works or waits,
the plugin's hook refuses the session's own edits in that folder.

without an `mcp:` block in the operator's connectors file, a session may start
five flows (`fix-with-test` and `build-feature` among them), in the folder it
was started in or one under it. `docs/mcp.md` has how to change both.

## what a flow looks like

    flows/weekly-digest/
      flow.yaml       the spec: steps, promises, limits
      planner.md      what this flow asks of the role
      worker.md
      merge.md
      reviewer.md
      instructions.md rules for this flow only

what a role IS lives once, in `agentweft/roles/library/`, and is appended to
whichever flow uses it. a flow with nothing to add to a role does not need a
file for it.

    name: weekly-digest
    steps:
      - role: planner
        prompt: planner.md
      - role: worker
        prompt: worker.md
        fanout: true
      - role: reviewer
        prompt: reviewer.md
        gates:
          - gate: length
            max_lines: 40
    promises:
      inputs: the .md files in the inbox modified in the last 7 days
      outputs: three lists - what changed, needs me, can wait
      invariants:
        - no file appears in two lists
        - every line names a file
    max_calls: 21

## the ideas that survived

- **a flow is a spec.** the invariants are handed to every role, so the thing
  doing the work and the thing checking it are told the same rule in the same
  words - and then checked afterwards, because being told is not being checked.
- **the checker did not write the work.** the reviewer's prompt says so. it
  can send the work back, twice at most, and then it has to look at what came
  back.
- **gates are programs, not prompts.** a regex either matched or it did not.
  the `command` gate runs anything with a cli, so a check does not have to be
  code in here.
- **a step says which class of model, not which one.** `tier: strong` on the
  reviewer and `tier: standard` on the planner. the ids live in the connector's
  map, because a version string in a flow file is right for about a quarter.
- **a declared tool scope goes to the cli that enforces it.** with `claude`,
  `tools: [read, grep]` becomes the cli's own permission flags (`--tools`,
  `--permission-mode dontAsk` and the rest, `docs/providers.md`), the run
  record keeps what was passed, and a cli too old to hold the flags is refused
  before the step. the grant also goes out in the prompt and what comes back
  is held against it. agentweft is still not in the path of a tool call: the
  cli enforces, this passes config and keeps the record. any other command
  gets the prompt and the check only.
- **every run is written down.** one line per run, every step's output on disk,
  and a run that dies can be picked up where it fell over.
- **nothing costs money without a cap.** every run has a ceiling on calls, the
  flow's own or the default of 25, and one on tokens where the flow or the run
  sets it, and it stops there, mid flow, keeping what it has.
  it is charged what the provider counted, every retry included, and a total
  with an estimate in it says so. a dated price table you can edit turns the
  tokens into money, printed beside what the provider said it cost; a model
  the table does not list says it has no price instead of costing nothing.
- **the run looks back at itself, and its docs may follow.** a retro reads
  the record after the handoff and keeps why each change was made as facts
  with checked evidence. on a finished run of a flow that writes tests or
  code it may also edit the docs, tests and process notes the run left stale:
  each edit names its why and its evidence, is held to a fence by its bytes,
  goes to the lead for a confirm or reject where the flow has one (else it
  is said as not reviewed by one), and is one commit or one patch to undo. `retro_edits: observe`, the default, puts every edit back and keeps
  it as a proposal, but an added test the lead confirms that runs green; `on` keeps what passed (`docs/guardrails.md`).

## a repo you did not write

a run works in a folder a clone or a step wrote, never in something you
vouched for, so the folder may give the run text and tests, and a few listed
preferences, and nothing else. the models read its `CLAUDE.md` and
`.claude/rules/` as text agentweft hands them; `claude` itself loads only
your own settings, so the repo's settings hooks, `env` block, key helper and
`.mcp.json` servers never start. its `.env` may set a preference or the
variables its `project.yml` says its tests read, which reach only the
gates; anything else, a credential, a `PATH`, a git or python steering name,
stops the run before any process starts. its `project.yml` declares no
connectors: a `connectors:` block there refuses the run at load, and a step
names one of the operator's by `provider: <name>`, so nothing in the repo
picks a key, a command, a host, a login or the stub's canned answers.
agentweft's own git runs with the repo's fsmonitor and hooks off, the hooks
its config declares
(`hook.<name>.command`) included, and refuses a repo whose config git cannot
read or whose hooks it cannot switch off; no step's edit tool writes into
`.git`. what it can still do: run its own code in its tests (the gates run
them, without your provider credentials), and put words in front of a model,
which is the review's lane, not a setting. details and the floors:
`docs/providers.md` "what a place may hand the cli", `docs/quickstart.md`,
`docs/gates.md`.

## docs

- `docs/quickstart.md` - `agentweft init`, a green run, then a real task
- `docs/flows.md` - how a flow is put together
- `docs/writing-a-flow.md` - adding one
- `docs/gates.md` - checks that are programs
- `docs/guardrails.md` - spend caps, prices and promises
- `docs/bench.md` - a flow scored on tasks by a suite it never sees
- `docs/providers.md` - cli, http, fake
- `docs/mcp.md` - reading the runs from an agent, and feeding a flow context
- `docs/journal.md` - the journal, the per-step trace, the rollup, and --resume
- `docs/architecture.md` - what the code is doing
- `docs/orchestrate.md` - the workflow layer, and why it is in here

## where it came from

this is extracted and sanitized from a private system i have been running on my
own work since 2025. the shapes are the same; the specifics are not. the flows
here are generic versions of ones that do real jobs against folders and logs
that are none of your business.

it does not reimplement tools. it orchestrates agents that already have them -
a cli, or anything speaking mcp - and governs what they are allowed to do:
budgets, promises, gates, and a preflight that can refuse an edit inside a hot
blast radius or stop the run for the operator to make it. that is the deliberate scope, not a gap.

which is also why a step's `tools:` is not a sandbox of its own. the tool call
happens somewhere this is not, so the grant is declared, said, handed to the
cli when the cli is `claude`, and checked against the answer. the fence, where
there is one, is the cli's permission layer; what agentweft adds is the record
of what was asked for and what was passed, and a doc that blurred those two
would be the worst thing in here.

it is one person's tool that got useful. it is not a framework, it does not
want to be, and if you need something with a plugin system you want a different
project.
