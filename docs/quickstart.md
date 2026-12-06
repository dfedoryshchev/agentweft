# quickstart

from a clone to a green run, then to a real task. the first two steps need no
key and cost nothing.

## 1. install it and answer init

    cd agentweft
    python -m venv .venv
    source .venv/bin/activate          (windows: .venv\Scripts\activate)
    pip install -e .
    agentweft init

run these from the top of the clone. `-e` keeps the run records in `runs/`
beside `run.py`, where `rollup.py` and the mcp server read them; a plain
`pip install .` writes them inside the installed package instead. the flows
and the examples are read from the directory a command starts in.

`init` asks one thing: which provider runs the models and how agentweft
reaches them, the connector a flow that names none runs on. it asks only when
the operator's connectors file does not name one yet: `connectors.yml` in the
operator's agentweft folder (`AGENTWEFT_HOME`, a full path; else
`$XDG_CONFIG_HOME/agentweft`, else `%APPDATA%\agentweft` on Windows, else
`~/.config/agentweft`). today the one provider is claude, reached two ways:
`login` (`claude-sub`) runs the operator's installed `claude` under its own
login, `key` (`claude-api`) hands it the key in the file `AGENTWEFT_KEY_FILE`
names. a model per tier is mapped in the same connectors file
(`providers.md`).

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

`agentweft init --yes` takes the first answer and asks nothing, and is the one
to use where nothing can answer (a script, a pipe that ends early): there init
stops at the question left unanswered, writes nothing and says so. `agentweft
init --help` prints what it asks and takes. a `settings.env` already there is
left alone; `--force` writes it again and keeps every line set in it.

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
`NODE_OPTIONS`, `BASH_ENV`, and any name agentweft does not read and
`project.yml` does not declare. a line that is not `NAME=value` refuses too.
the place is the folder `--workdir` names, else the one agentweft starts in
(a place a flow file or a carried-on run names is not known that early, so
a `.env` beside the operator is read as the project's). a `.env` in a folder
of the operator's own, outside the place and outside its repo, is the
operator's: every name in it is applied. so keep the rest in `settings.env`
or the operator's shell, or run agentweft from a folder of the operator's own
with `--workdir`.

it ends with the setup check and one next step, the $0 run of step 2.
installed with `-e` and run anywhere else, it adds `--flows` and the clone's
folder, so the command works from there. the folder is printed with forward
slashes and in double quotes, so the line pastes as it is into bash, cmd or
powershell.

## 2. a green run, without a model

    agentweft minimal --force --flows examples

the examples use the `fake` provider, which replays canned text, so this works
on a fresh clone with nothing set up. it ends on `done`. `two-step` and `watch`
are the other two; run `two-step` to watch work get sent back for a redo.

    agentweft list
    agentweft show minimal --flows examples

print the flows and what one promises. every command reads `--flows`, and
`agentweft` with nothing after it prints the help.

## 3. a real task

    agentweft doctor

checks the setup without spending anything (init ends by running it): the
flows it finds on its own, whether each configured provider is usable, the
model a step asks for and whether the price table lists it, the Claude Code
a session drives runs from, and whether the `python` the coding flows' gates
call can start pytest. `--json` prints the same for a program.

the coding flows' gates run `python -m pytest` in the project, with the
`python` first on the operator's `PATH`, which is the `.venv` one while it is
active. it needs pytest and whatever the project's tests import: `pip install
pytest` there first, or the first gate is red on a paid run.

then point a coding flow at the project with what is to be done:

    agentweft fix-with-test --workdir ../my-project --task "add(1, 2) returns -1"
    agentweft build-feature --workdir ../my-project --task-file spec.md

`fix-with-test` writes a failing test for the bug, then the patch.
`build-feature` writes the failing tests for a spec, then the code. both take
`--task` or `--task-file`. a flow
says where the task goes by writing `{TASK}` in its own words; one that has no
`{TASK}` refuses a task, and one that has it will not start without one.
`docs/flows.md` has the rest.

a run writes two things into the project it works on, meant to be committed
with it: `decisions.md` (each ruling and why) and `facts/` (what is known
about a file, kept by the retro) at the top of the folder it works in. a
flow's `lane: off` keeps its runs out of `facts/` (`docs/writing-a-flow.md`).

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

## next

- `docs/writing-a-flow.md` - adding a flow of the operator's own
- `docs/gates.md` - checks that are programs, not prompts
- `docs/guardrails.md` - spend caps and promises
- `docs/providers.md` - what the `cli` provider hands `claude`
