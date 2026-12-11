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

`init` asks for the connector a flow that names none runs on, written to
`connectors.yml` in the operator's agentweft folder (`AGENTWEFT_HOME`, a full
path; else `$XDG_CONFIG_HOME/agentweft`, else `%APPDATA%\agentweft` on
Windows, else `~/.config/agentweft`). every question marks its default, which
Enter takes; a number or the word picks. the first is how agentweft talks to
the model, and the path of a connectors file typed there is taken as custom
with that file:

    how agentweft talks to the model
      1. Claude Code CLI (default): runs the operator's installed claude, which edits files
      2. Messages API: agentweft's own http client for text steps, no file edits
      3. custom: a connectors file the operator wrote, for a gateway, Bedrock, a local server or the operator's own adapter

(the adapter names, `claude-cli` and `anthropic-messages`, are in `agentweft
init --help`; an adapter an installed package declares is offered after
them.) then where it connects: Anthropic (the default), a gateway (its URL
asked next), Bedrock (its region and profile) or a local server (its URL,
`http://127.0.0.1:8080` by default), as the adapter takes them. then how it
signs in, offering only what fits: `login` (the installed `claude` under its
own login) only direct to Anthropic, `key` (read from a file at each call;
direct to Anthropic on the Claude Code CLI it is the file `AGENTWEFT_KEY_FILE`
names), a cloud chain only on Bedrock, no credential (the default for a local
server), and any kind an installed package declares under `agentweft.auth`
wherever a key fits. a question with one answer that fits is said, not
asked. last, for an adapter with no model of its own (the Messages API), a
model per tier: Enter takes Anthropic's ids, except on a local server, where
`standard` (which a step that asks no tier runs on) needs a name and a tier
left blank stays unmapped. the Claude Code CLI, direct to Anthropic, writes
the built-in `claude-sub` (login) or `claude-api` (key); anything else writes
a connector of its own, and what init writes always passes the connectors
schema.

`custom` asks for the path of a connectors file the operator wrote; one the
schema takes is copied to `connectors.yml` in that folder, and anything else
(no path, a file that is not there, one that is not YAML, one the schema
refuses) is said, writes nothing and exits 1: `connectors.md` and
`adapters.md` say how to write one. a model per tier is mapped in the same
connectors file (`providers.md`).

run again over a `connectors.yml` already there, init asks first what to do
with it: `1. keep as is (default)`, `2. set up again`, `3. custom`. keep
leaves it byte for byte; set up again asks the questions above, and it or
custom writes the new file and keeps the earlier beside it as
`connectors.yml.old`. a file `AGENTWEFT_CONNECTORS` names is left as it is,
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

`agentweft init --yes` takes every default and asks nothing (the Claude Code
CLI, direct to Anthropic, under its login; on a re-run, keep as is), and is
the one
to use where nothing can answer (a script, a pipe that ends early): there init
stops at the question left unanswered, writes nothing and says so; Ctrl+C at
a question does the same. `agentweft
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

it ends with the setup check and one next step, the $0 run of step 2; when
the check has a FAIL line, the next step names that line instead.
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
model a step asks for and whether the price table lists it (one line per tier
a connector maps, the price table named once), whether a gateway's or local
server's host and port take a TCP connect (nothing is sent on it: no model
call, no credential), the Claude Code
a session drives runs from, and which `python` the coding flows' gates start
and whether it can start pytest. a step its connector cannot serve is named
with the rung to map. it ends by pointing at `agentweft show <flow>
--resolved`, which says each step's connector, tier and model. `--json`
prints the same checks for a program, the gates' python under
`gates_python`.

the coding flows' gates run `python -m pytest` in the project. a bare
`python` (or `python3`, `python3.N`) as a gate's first word starts, by its
full path, the first of:

- the file `AGENTWEFT_PYTHON` names, in the shell or the operator's
  `settings.env` (a project's `.env` may not set it): a full path to an
  existing interpreter, an `.exe` on Windows. a value that is not one refuses
  the run rather than fall back to a guess
- the active environment's interpreter (`VIRTUAL_ENV`, set by activating it)
- the first `python` in a folder of the operator's `PATH` given as a full
  path (on Windows only `python.exe`; `PATHEXT` is not read)

never one found in the project folder or the current folder, and never the
one agentweft itself runs on. with the `.venv` active, that is the `.venv`
one. it needs pytest and whatever the project's tests import: `pip install
pytest` there first. a run whose gates find no python, or a python that cannot
start pytest, refuses to start and says why, before any call is paid for. the
gates `--skip` turns off need no python; on a resume the steps already done
still count, since a step sent back can run their gates again.

doctor answers for the shell it is run in. a run a Claude Code session starts
reads the environment of the shell that started Claude Code, so start it from
the shell where the project's environment is active, or set
`AGENTWEFT_PYTHON`. every run records which file its gates start
(`gate_python` on its manifest and start events, `gates_python` on its result
object), and a leg whose python carries a note (another file first on
`PATH`, agentweft running in an environment that is not active) says it in one
line as it starts.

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
