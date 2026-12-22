# settings

every setting agentweft reads, in plain words, for the operator and for an agent guiding them. generated from `agentweft/runner/settings.py` by `python -m agentweft.runner.settings_page --write`; `agentweft settings` prints the same.

a setting is `AGENTWEFT_<NAME>`. a step or a flow that sets it wins; else the shell; else the operator's own `settings.env` (in their agentweft folder: `AGENTWEFT_HOME`, else the user config folder), which `agentweft init` writes with every line commented out at its default; else the default below. a project's own `.env` may set a preference, or another setting no looser than what the run would use without it, and nothing else.

## AGENTWEFT_CO_AUTHOR

- default: `false`
- what it does: whether a commit the claude program makes inside a step keeps the attribution trailer it adds (true keeps it)
- first matters: a commit made in a step
- whose: the operator's to set; a project's `.env` may hold it only at the value in force or tighter

## AGENTWEFT_COMMITS

- default: `none`
- what it does: what a run commits: none leaves every change in the work tree, wip commits after each step, squash makes one commit per task
- first matters: a run's first change to a file
- whose: the operator's to set; a project's `.env` may hold it only at the value in force or tighter

## AGENTWEFT_MAX_CALLS

- default: `25`
- what it does: the model calls one run may make before it parks for the operator; 0 is no cap
- first matters: a run that makes that many calls
- whose: the operator's to set; a project's `.env` may hold it only at the value in force or tighter

## AGENTWEFT_MAX_TOKENS

- default: `0`
- what it does: the tokens one run may spend before it parks for the operator; 0 is no cap
- first matters: a run that spends that many
- whose: the operator's to set; a project's `.env` may hold it only at the value in force or tighter

## AGENTWEFT_MAX_TURNS

- default: `50`
- what it does: the turns one call of the claude program may take before it stops; 0 is no cap
- first matters: a long call
- whose: the operator's to set; a project's `.env` may hold it only at the value in force or tighter

## AGENTWEFT_PERMISSION_MODE

- default: `dontAsk`
- what it does: the permission mode a step with a tool grant runs its program in. dontAsk refuses anything the step's grant did not allow; any other mode can let an action past the grant
- first matters: a step granted a tool
- whose: the operator's to set; a project's `.env` may hold it only at the value in force or tighter

## AGENTWEFT_PROVIDER

- default: `cli`
- what it does: the provider a step on no connector runs on; a connector named in the operator's connectors file is the usual way to pick one
- first matters: a step that names neither
- whose: the operator's to set; a project's `.env` may hold it only at the value in force or tighter

## AGENTWEFT_RETRIES

- default: `3`
- what it does: how many times a failed model call is tried before the step fails
- first matters: a failed call
- whose: a preference a project may set

## AGENTWEFT_SPEC_GLOBS

- default: `TASK.md,SPEC*.md,docs/spec*`
- what it does: the files that say what the project must do (a spec, the requirements), as globs from the top of the project: a run checks its change against them, may add a line to one and parks for the operator rather than rewrite one. a project's own orchestrate/project.yml `spec:` list is read when this is not set. a glob that starts at `/` or a drive, climbs out with `..`, or holds an empty or `.` part refuses the run; a backslash is read as `/` on Windows and refused elsewhere
- first matters: a run that changes a spec
- whose: a preference a project may set

## AGENTWEFT_TESTS_E2E

- default: `false`
- what it does: whether a coding flow writes end-to-end tests, over the flow's own `tests_e2e`
- first matters: a coding flow's test step
- whose: a preference a project may set

## AGENTWEFT_TESTS_INTEGRATION

- default: `auto`
- what it does: whether a coding flow writes integration tests: auto writes them where the project has an entry point, true or false say so outright
- first matters: a coding flow's test step
- whose: a preference a project may set

## AGENTWEFT_TIMEOUT

- default: `300`
- what it does: the seconds one model call may take before it is ended and tried again
- first matters: a slow call
- whose: a preference a project may set

## AGENTWEFT_WORKERS

- default: `3`
- what it does: how many fanned tasks of one step run side by side
- first matters: a step that fans out
- whose: a preference a project may set

## AGENTWEFT_PYTHON

- default: not set
- what it does: the full path of the python a gate's bare `python` (or `python3`, `python3.N`) starts, over the active environment's and the first one on PATH; a value that is not a full path to an interpreter refuses the run
- first matters: a run whose gates start a bare python
- whose: the operator's alone, in the shell or their `settings.env`; no step or flow sets it, and a project's `.env` may not hold it at any value
