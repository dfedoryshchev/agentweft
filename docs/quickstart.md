# quickstart

from a clone to a green run, then to a real task. the first two steps need no
key and cost nothing.

## 1. install it and answer init

    python -m venv .venv
    source .venv/bin/activate          (linux, macos)
    source .venv/Scripts/activate      (windows, git bash)
    .venv\Scripts\activate             (windows, cmd or powershell)
    pip install -e .
    agentweft init

run these from the top of the clone, with only the activate line for the
shell in use. `-e` keeps the run records in `runs/` beside `run.py`, where `rollup.py` and the mcp server read them; a plain
`pip install .` writes them inside the installed package instead. the flows
and the examples are read from the directory a command starts in.

`init` asks for the connector a flow that names none runs on, written to
`connectors.yml` in the operator's agentweft folder (`AGENTWEFT_HOME`, a full
path; else `$XDG_CONFIG_HOME/agentweft`, else `%APPDATA%\agentweft` on
Windows, else `~/.config/agentweft`). the questions go top-down by kind, and
every option is built from the adapters installed, never from a fixed list
of products. each question says what to type: `choose 1-3, or Enter for
runner:` takes a number or the word, and Enter takes the default it names.
the first is how steps run, and the path of a connectors file typed there is
taken as custom with that file:

    how steps run
      1. runner (default): e.g. Claude Code, Codex; a program on this machine runs each step and edits the files
      2. API: e.g. Anthropic, OpenAI, OpenRouter; agentweft calls the model over http, for text steps, no file edits
      3. custom: a connectors file you wrote, for anything these questions do not ask
    choose 1-3, or Enter for runner:

the names after "e.g." are the installed adapters' own (`plain` on each
class, the first three), so an adapter an installed package declares shows
up there too. custom is only here, and skips every question after it.

a runner then asks which runner (Claude Code, the default, or Codex; said,
not asked, when one is installed), and where its model comes from, offering
only the routes that runner takes: for Claude Code, Anthropic (the default),
a gateway (its URL asked next) or Bedrock (its region and AWS profile); for
Codex, OpenAI (the default) or a local Ollama server (its URL asked next,
`http://localhost:11434/v1` offered). an API
asks which provider: the ones the installed API adapters speak to
(Anthropic, OpenAI, OpenRouter, Azure OpenAI, Ollama, vLLM), or a URL, which
asks its address and then the format it speaks (the Anthropic Messages API
or the OpenAI-compatible chat API); an address on this machine or a private
network is a local server, anything else a gateway. a provider with no
default address (Azure OpenAI) asks it; a local one (Ollama, vLLM) offers its
usual address, which Enter takes.

then how it signs in, offering only what fits: `login` (the runner's own
login) only to the runner's own hosts, `key` (read from a file at each call;
for Claude Code direct to Anthropic it is the file `AGENTWEFT_KEY_FILE`
names, and to a gateway it goes as a bearer token), a cloud chain only on
Bedrock, no credential only to a local server or a URL (the default for a
local server; Codex on a local server takes nothing else), and any kind an
installed package declares under `agentweft.auth` wherever a key fits. a
question with one answer that fits is said, not asked.

last, a model per tier, only where the provider has no default map: Bedrock
always, a gateway (Enter takes the wire's own ids on a URL or a runner's
gateway), OpenRouter, Azure OpenAI and a local server (`standard`, which a
step that asks no tier runs on, needs a name, so with no default it is asked
first, then light, strong and frontier; a tier left blank stays unmapped). Anthropic and OpenAI bring their own map, written without a
question. a runner on Anthropic writes the built-in
`claude-sub` (login) or `claude-api` (key); anything else writes a connector
of its own, and what init writes always passes the connectors schema. the
closing summary names the connector, the runner or provider, where it
connects and how it signs in, and the adapter the answers resolved to, once,
as `(adapter: claude-cli)`.

`custom` asks for the path of a connectors file the operator wrote; one the
schema takes is copied to `connectors.yml` in that folder, and anything else
(no path, a file that is not there, one that is not YAML, one the schema
refuses) is said, writes nothing and exits 1: `connectors.md` and
`adapters.md` say how to write one. a model per tier is mapped in the same
connectors file (`providers.md`).

run again over a `connectors.yml` already there, init asks first what to do
with it: `1. keep as is (default)` or `2. set up again`. keep leaves it byte
for byte; set up again asks the questions above (custom among them), and
writes the new file, keeping the earlier beside it as
`connectors.yml.old`, or as `.old.2`, `.old.3` and on where that name is
taken: no earlier copy is written over, and init says which name it took. a file `AGENTWEFT_CONNECTORS` names is left as it is,
and init asks nothing about it.

every other setting keeps its default. init writes each into `settings.env`
in the same folder, commented out under its plain words, and says in one line
that they stand at their defaults, naming any that does not; `agentweft
settings` says each and where to change it: take the `#` off a line and
change the value.
every run reads that file before it starts; a value set in the shell wins over
it, and a flow file that sets `max_calls`, `max_tokens` or `tests_e2e` itself
wins over both. `docs/settings.md` (or `agentweft settings`) says what each
setting does, generated from the code. init writes nothing into the folder it
is started in.

`agentweft init --yes` takes every default and asks nothing (the built-in
`claude-sub`: Claude Code on Anthropic, under its login; on a re-run, keep
as is), and is
the one
to use where nothing can answer (a script, a pipe that ends early): there init
stops at the question left unanswered, writes nothing and says so; Ctrl+C at
a question does the same. `agentweft
init --help` prints what it asks and takes. a `settings.env` already there is
left alone; `--force` writes it again and keeps every line set in it. a
comment of the operator's own is not carried over: the file that held one is
kept beside it as `settings.env.old`, under the same rule.

`.env` is read in the folder agentweft starts in, and judged by that folder
(a `.env` that is a link counts where it sits, not where it points). when
that folder is the place the run works on, inside it, or anywhere in the git
repo the place is in (the root above a `--workdir packages/app`), the `.env`
is the project's file (a clone ships one, a step can write one), and it may
set only:

- the preferences: `AGENTWEFT_TIMEOUT`, `_RETRIES`, `_WORKERS`,
  `_TESTS_E2E`, `_TESTS_INTEGRATION`, `_SPEC_GLOBS` (`project.yml`'s `spec:`
  is the project's too), `PYTHONIOENCODING` (a model or effort name, alone or
  per tier, is refused there, naming the connectors file's `models:` and the
  run flags)
- any other of agentweft's own settings at what the run would have used
  anyway (the value in the operator's environment or `settings.env`, else the
  default), or a cap tighter than that
- the names `env:` in `project.yml` declares (the variables the project's own
  tests read, `orchestrate.md`): those reach the gates that run the tests,
  never agentweft's own environment, its git or the model's process

anything else refuses the run before any process starts, with the file and
the name: a looser guard, a credential or where one is sent, `PATH`, a home
folder, a proxy, every `GIT_*`, `PYTHON*`, `LD_*` and `DYLD_*` name,
`NODE_OPTIONS`, `BASH_ENV`, `AGENTWEFT_PYTHON` and `VIRTUAL_ENV` (declared
or not: they pick the python the gates start), and any name agentweft does
not read and `project.yml` does not declare. a line that is not `NAME=value` refuses too.
the place is the folder `--workdir` names, else the one agentweft starts in
(a place a flow file or a carried-on run names is not known that early, so
a `.env` beside the operator is read as the project's). a `.env` in a folder
of the operator's own, outside the place and outside its repo, is the
operator's: every name in it is applied. so keep the rest in `settings.env`
or the operator's shell, or run agentweft from a folder of the operator's own
with `--workdir`.

it ends with the setup check in its brief form (`doctor: N checked, N FAIL,
N warn`), printing in full only the checks that are not ok, then, when
`claude` is on PATH, the line that drives runs from Claude Code (`claude
--plugin-dir` and the plugin's folder; the client a run is driven from is
told by the session, never asked), and one next step, the $0 run of step 2;
when the check has a FAIL line, the next step names that line instead.
installed with `-e` and run anywhere else, it adds `--flows` and the clone's
folder, so the command works from there. the folder is printed with forward
slashes and in double quotes, so the line pastes as it is into bash, cmd or
powershell.

## 2. a green run, without a model

    agentweft minimal --force --flows examples

the examples use the `fake` provider, which replays canned text, so this works
on a fresh clone with nothing set up. it ends on `done`. `two-step` and `watch`
are two of the others (`agentweft list --flows examples` names them all); the
fake provider's reviewers pass what they are handed, so none sends work back.

    agentweft list
    agentweft show minimal --flows examples

print the flows and what one promises. every command reads `--flows`, and
`agentweft` with nothing after it prints the help.

## 3. a real task

    agentweft doctor

checks the setup without spending anything (init ends by running it): the
flows it finds on its own, whether each configured provider is usable, the
model a step asks for and whether the price table lists it (one line per tier
a connector maps; the page and day its own provider's prices were copied
from, once, as `prices from <page> (<day>)`; a connector whose provider has
no section in the table said `unpriced: no price table for <connector>`, and
one whose models its provider's section lacks said unpriced too, neither
naming another provider's page),
whether a gateway's or local
server's host and port take a TCP connect (nothing is sent on it: no model
call, no credential), the Claude Code
a session drives runs from, and which `python` the coding flows' gates start
and whether it can start pytest. a step its connector cannot serve is named
with the rung to map. it ends by pointing at `agentweft show <flow>
--resolved`, which says each step's connector, tier and model, or, when a
check failed, at the first FAIL line. `--json`
prints the same checks for a program, the gates' python under
`gates_python`.

the coding flows' gates run `python -m pytest` in the project, or vitest or a
test command of its own where its project file says so ("a project that is not
on pytest", below). a bare
`python` (or `python3`, `python3.N`) as a gate's first word starts, by its
full path, the first of:

- the file `AGENTWEFT_PYTHON` names, in the shell or the operator's
  `settings.env` (a project's `.env` may not set it): a full path to an
  existing interpreter, an `.exe` on Windows. a value that is not one refuses
  the run rather than fall back to a guess
- the active environment's interpreter (`VIRTUAL_ENV`, set by activating it)
- the first `python` in a folder of the operator's `PATH` given as a full
  path (on Windows only `python.exe`; `PATHEXT` is not read)

never one found in the project folder or the current folder, and never
agentweft's own interpreter unless one of those three names it. with the
`.venv` active, that is the `.venv` one. it needs pytest and whatever the
project's tests import: `pip install pytest` there first. a run whose gates
find no python, or a python that cannot
start pytest, refuses to start and says why, before any call is paid for. the
gates `--skip` turns off need no python; on a resume the steps already done
still count, since a step sent back can run their gates again.

doctor answers for the shell it is run in. a run a Claude Code session starts
reads the environment of the shell that started Claude Code, so start it from
the shell where the project's environment is active, or set
`AGENTWEFT_PYTHON`. doctor's `shell` line names that shell and the
`agentweft` and `python` a session started from it finds on `PATH`, and
warns when that `agentweft` is missing or another install's; only in a shell
Claude Code itself opened is a missing one ok, where agentweft's environment is
active and the session has its full path. on Windows, Git
Bash and PowerShell keep `PATH` apart: an environment activated in one is not
active in the other, so start `claude` from the shell where `agentweft
doctor` says ok on that line. the session itself types agentweft's full path,
which the plugin's server gives it, since Git Bash may not find the name
there. every run records which file its gates start
(`gate_python` on its manifest and start events, `gates_python` on its result
object), and a leg whose python carries a note (another file first on
`PATH`, agentweft running in an environment that is not active) says it in one
line as it starts.

then point a coding flow at the project with what is to be done:

    agentweft fix-with-test --workdir ../my-project --task "add(1, 2) returns -1"
    agentweft build-feature --workdir ../my-project --task-file spec.md

`fix-with-test` writes a failing test for the bug, then the patch.
`build-feature` writes the failing tests for a spec, then the code. both take
`--task` or `--task-file`. the file is read from the folder agentweft starts
in, not from `--workdir`. a flow
says where the task goes by writing `{TASK}` in its own words; one that has no
`{TASK}` refuses a task, and one that has it will not start without one.
`docs/flows.md` has the rest.

a run writes two things into the project it works on, meant to be committed
with it: `decisions.md` (each ruling and why) and `facts/` (what is known
about a file, kept by the retro) at the top of the folder it works in. a
flow's `lane: off` keeps its runs out of `facts/` (`docs/writing-a-flow.md`).

### a project that is not on pytest

the project says so in a project file, and the same flows start its runner in
place of pytest. vitest is the one other runner whose results are read; tests on
any other are named by the command that runs them all, and a project may name
several suites (`docs/orchestrate.md`, "a project whose tests are not on
pytest"). the file goes in the
project as `orchestrate/project.yml`, or, for a repo that must stay as it is,
in a folder outside it, here `../my-web.yml`:

```yaml
project:
  name: my-web
commits: never          # a step that commits or stages stops the run
tests:
  - name: unit
    runner: vitest
    files: ["src/**/*.test.ts", "src/**/*.test.tsx"]
    start: [node, node_modules/vitest/vitest.mjs]
    control: src/util/format.test.ts    # a small test file that passes today
    timeout: 120                        # seconds for one file
    suite_timeout: 900                  # seconds for all of them
```

have the run work in a clone of its own, `../my-web`, with the project's
packages installed there: a clone holds what is committed, and a checkout made
with `--worktree` has no `node_modules`, so a run there is refused. then:

    agentweft doctor --workdir ../my-web --project ../my-web.yml
    agentweft build-feature --workdir ../my-web --project ../my-web.yml --task-file ticket.md
    agentweft patch <run>

doctor says whether the runner is there and whether the control test runs
green: `suite unit`, and `the control test src/util/format.test.ts is green`. it
runs that file, so the project's vitest config and setup files too; without
`--workdir` and `--project` it runs nothing of the project. the run itself runs
the control test and the whole suite before its first step, and refuses to
start, with nothing spent, when either is not green; the suite is run again
after each pass that writes code. so give `suite_timeout:` a few times what one
whole run takes.

`<run>` is the run's id, the name of its folder in `runs/`. `patch` writes what
the run changed and added as one patch, new and binary files too, and prints
the `git apply` line that takes it into another tree, here `../my-own-tree`.
what that does to open edits there, and what to close first, is in
`docs/front-door.md`, "the verbs".

what does not come over: files git ignores, so generated ones have to be made
again in that tree; `decisions.md` and `facts/`, which are agentweft's own. what
else is left out is named as it runs.

what is not checked: types, lint and the build. the shipped flows start none of
them, so a run that ends on `done` says nothing of them. to have one checked,
declare its command in the project file:

```yaml
gates:
  types: [node, node_modules/typescript/bin/tsc, --noEmit]
```

a `tsconfig.json` with `"files": []` and only `references` in it makes that
command check nothing and exit 0. name the config that holds the code then: `[node, node_modules/typescript/bin/tsc, -p,
tsconfig.app.json, --noEmit]`. put a type error in once and see the command
fail before a run leans on it.

copy the folder `flows/build-feature` to `../my-flows/build-feature`, and in the
copy's `flow.yaml` add this under the `gates:` of the step `role: worker`:

```yaml
      - gate: project
        name: types
        timeout: 300
```

and run it with `--flows ../my-flows`. the step that writes the code is sent
back when the command does not exit 0. `docs/orchestrate.md` has the rest of the
file, and what to read before a first run on a project that matters.

## 4. when it stops halfway

    agentweft fix-with-test --resume

picks up the last run of that flow from its own manifest, so the steps that
already succeeded are not paid for twice.

to work on one prompt without running the flow around it:

    agentweft step fix-with-test worker --workdir ../my-project

that reads stdin, writes nothing down, and prints what came back.

## 5. what it cost

    agentweft spend

the last runs, one line each, then the same runs per flow and per provider:
tokens, the money the price table gives them, and what the provider said they
cost. the table is `agentweft/guardrails/prices.yaml`, dated; `PRICES=<path>`
in the operator's environment, or a `prices.yaml` where agentweft runs when that folder is
neither the run's place nor in its repo, wins over it. `python rollup.py` is the wider view, and takes
`--flow x` and `--failed`.

a flow with `journal: false` writes no line for either. `minimal` sets it, so
after step 2 alone `spend` says `no runs yet` and `python rollup.py` says
`no journal yet`; the runs of steps 3 and 4 are the ones counted.

## next

- `docs/writing-a-flow.md` - adding a flow of the operator's own
- `docs/gates.md` - checks that are programs, not prompts
- `docs/guardrails.md` - spend caps and promises
- `docs/providers.md` - what the `cli` provider hands `claude`
