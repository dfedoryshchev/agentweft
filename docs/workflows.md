# workflows: the ways to run agentweft

three ways in, one run underneath. a run is the same chain of legs, gates
and records whichever way it was started (`docs/front-door.md`); what
differs is who started it, who wrote its task and how its questions reach
the operator.

| way | start | the task is | a question reaches the operator as |
|---|---|---|---|
| a terminal | `agentweft <flow> --task "..."` | typed on the command line (`operator:cli`) | the run's exit and `agentweft questions <run>`; answered with `agentweft answer` |
| the lead's window | `agentweft chat` | the operator's typed messages, by id (`operator:typed`) | a dialog, or a typed line in the window |
| a session already open | `/agentweft:run <flow> <task>` (the plugin, `docs/mcp.md`) | the session's model's words (`agent:<client>`) | a dialog, or the session relays it (`relayed:<client>`) |

## the lead's window

    agentweft chat            (or agentweft window)

opens the operator's own Claude Code in this folder as agentweft's lead. the
launch line, written out so it can be read before it runs (`--dry-run`
prints it and starts nothing):

    claude --agent agentweft:lead --plugin-dir <agentweft>/integrations/claude-code
      --strict-mcp-config --mcp-config <window>/mcp.json --tools ""
      --setting-sources user --settings <window>/settings.json
      --model haiku --effort low -n "agentweft <folder>"

- `--tools ""` and `--strict-mcp-config`: the window's model has no edit,
  shell, web or agent tool, and no MCP server but agentweft's.
- `--setting-sources user`: the folder's own `.claude/settings.json`, its
  hooks and MCP entries do not load, so the repository cannot add a hook
  that answers a run's question. the user source stays, because the
  operator's route to a model (a cloud provider's `env` block) lives there.
- `--settings <window>/settings.json`: the window's hooks and its status
  line, each naming this install's interpreter (`<python> -m agentweft`),
  so none needs `agentweft` on the PATH: a window opened by `python run.py
  chat` or from a venv not on the PATH works the same.
- `--model`: `haiku` unless `--model <id>` names another; the window's model
  only carries words, so the light one serves.

`<window>` is `runs/.windows/<id>/`, beside the runs: the launcher writes
the settings file, the MCP file and `window.json` there and nothing into the
operator's Claude Code folder. on Windows it starts `claude.exe` itself,
never a `.bat` or `.cmd` earlier on the path (cmd.exe would parse the
arguments again); `AGENTWEFT_CLAUDE` names another program.

it refuses a Claude Code older than 2.1.324 (`claude --version`): a run is
an MCP task there, and a task's question opens as a dialog the operator can
answer later. one that says no version is refused the same way.

an `Elicitation` hook in the operator's user settings that matches
agentweft's server would run in the window and could answer a run's dialog
with no person; so could a plugin those settings enable, whose hooks the
window does not read, so any enabled plugin counts as one. the launcher says
so when it opens, the server reads the user settings again at each dialog
answer (a hook added while the window is open counts too), and such an
answer is recorded `by: operator:dialog-hooked` and listed beside the head
with the answers the operator did not give in person. a hook in managed
settings is not seen.

### what the window's model can do

three tools, from agentweft's server: `run_start {flow, utterances}`,
`run_wait {run}`, `run_cancel {run}`. `flow` is one the operator allowed
(`mcp: flows:` in the connectors file, `docs/mcp.md`); `utterances` are the
ids of the messages the operator typed in this window that state the task;
the place is the window's folder and no argument. no tool takes task text,
an answer, a model, a connector or a budget, and there is no answer tool: a
run's question is the operator's. `run_wait` and `run_cancel` take only the
runs this window started or found.

### the hooks carry words, never a gate

each hook is `<python> -m agentweft window <verb> --window <id>`, and each
exits 0 on
anything it cannot read: none of them blocks a prompt or a tool, and every
gate of a run is the run's own.

- `hello` (SessionStart) writes `handshake.json`, then names the place, the
  flows allowed and any run working or waiting on a question there.
- `heard` (UserPromptSubmit) records each typed message byte for byte in
  `utterances.jsonl` with its sha256, and hands the model only its id
  (`u-0003`, the line's number in the file). a start names those ids; the
  server joins the messages (a blank line between two) and refuses an id
  the window does not hold, an id written on two lines or out of its place,
  and a line whose sha256, computed as it is read, no longer matches, so
  the task recorded is the operator's keystrokes, `task_by:
  operator:typed`. the sha256 catches a line changed or torn; it proves
  nothing against a process that rewrites the file, which is why the start
  also shows the operator the lines it took (below). a line is spent once:
  a line that started a run or answered a question starts nothing again,
  so the same words need typing again to start a second run.
- `starting` (`PreToolUse`, on `run_start` only) shows the operator,
  before the start runs, the lines the model named as the task, read from
  the store, and says when one is not this window's or was spent. it
  decides nothing about the call; a wrong pick costs a cancel.

the plugin loaded by `--plugin-dir` brings its guard too (`docs/mcp.md`):
in the window it lets agentweft's own tools through, and with no
`agentweft` on the PATH it refuses only tools that may write, which the
window does not have.
- `shown` (MessageDisplay) shows a run's words from its record where the
  model printed a marker line (`[[aw <run> <n>]]`): a question with its
  asker, cited lines and options, or a run's end with its head and the
  handoff's path. every other line the model wrote shows with a `window:`
  prefix. display only: the model and the transcript keep what it wrote.
- the status line shows the window's newest run, its state, its outcome,
  its dollars and the ids and first words of the lines its start took.

### typing an answer

while one of the window's runs waits on a question, a message in the run's
own answer grammar answers it: `override: ...`, `request: ...`, `you
decide`, `put them back`, or `answer: ...` for a question that takes words.
it is recorded `by: operator:typed` and the next leg starts; the model is
told in one line. the same message with no question open is only a message,
and a word for an option the question does not offer answers nothing. the
dialog and `agentweft answer <run>` in any terminal work as before.

### closing and opening again

a leg runs apart from the window, so closing it leaves the run going. the
next `agentweft chat` in that folder names the run in its first lines and
carries it on: `run_wait` and `run_cancel` take it again. only a run whose
record names this folder as its workdir is taken up; a run with none (a
terminal run started without `--workdir`) is never attached to any window.
two windows open in one folder both take up the runs working there.

### when the hooks did not run

with no `handshake.json` (a managed policy that turns the window's hooks
off, a hook that failed) the window is unheld: `run_start` takes `{flow,
task}`, the run records `task_by: window-model`, and every view of it says
the task text was written by the window's model. typed answers are closed;
a question waits for the dialog or a terminal. no guarantee of the run moves
with the hooks.

### what it cannot do yet

a message to a run in the middle of a leg does not reach it: the model says
so and offers to cancel and start again with the line added, or to give it
as the answer at the run's next question.

### the commands, together

    agentweft chat [--place <dir>] [--model <id>] [--dry-run]
    agentweft window [the same flags]
    agentweft window hello|heard|starting|shown|status --window <id>   (the hooks)
