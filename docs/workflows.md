# workflows: the ways to run agentweft

two ways in, one run underneath. a run is the same chain of legs, gates and
records whichever way it was started (`docs/front-door.md`); what differs is
who wrote its task and how its questions reach the operator.

| way | start | the task is | a question reaches the operator as |
|---|---|---|---|
| a session (the supervisor) | `/agentweft:run <flow> <task>`, or the session's model calling `run_start` (the plugin, `docs/mcp.md`) | the session's model's words (`agent:<client>`) | a dialog, or the session relays it (`relayed:<client>`) |
| a terminal | `agentweft <flow> --task "..."` | typed on the command line (`operator:cli`) | the run's exit and `agentweft questions <run>`; answered with `agentweft answer` |

## a session drives the run

the agent session the operator already works in (Claude Code, or any MCP
client) is the supervisor: it scopes the work with the operator, starts the
run through agentweft's MCP server with the task it wrote, waits, shows each
question as the run wrote it and relays the operator's answer, then hands
back the run's head and the handoff's path. it never answers a run's
question and never edits the folder while a run works there. a leg runs
apart from the session, so closing the session leaves the run going.

the plugin's `agentweft` skill is thin text over three commands, so the
session sizes and picks by calling programs, never by its own reading:
`agentweft doctor --brief` once a session (one line per check that fails or
warns, then a count), `agentweft list --brief` (the flows the server starts,
one line each: what it takes and gives, the lead it names or that there is
none, so every question goes to the operator, and whether it takes a task;
`--json` of either carries the whole record for a program), and `agentweft size <path> ...
--workdir <place> --json` (the change in the place since a commit, the named
paths counted in, one outside the place refused, judged small or not and high, low or unknown blast, one
reason a line; `--brief` says it in one line: small or not, the blast, the
logic lines and the files, or, for files nothing has changed yet, that: `not
called small: nothing has changed yet in 1 file, and unknown blast, as there is
no risk map to read`, and `small so far` only where the whole record says
small, never for more code files than a small change has; a risk map from
`--ranking <file>` or a flow's `context:`
server with `--flow <flow>`, found where `run_start` reads the flows, the
operator's `mcp: flows_root:` else the ones beside this install, then a
`flows` folder where it is started). it says in one line which flow and why, shows
the task it will send, starts one run per folder (a second start there is
refused), and never answers a question, picks "you decide" or sends an
`override:` for the operator. at the end it prints the head exactly as
returned with nothing of its own, and for work left undone offers a flow,
never an edit of its own; a part a step left that a later step worked after
is only for the operator to look at (docs/journal.md, "how a run ended"). a
test holds the skill to commands agentweft takes and tools and arguments the server lists.

in Claude Code the plugin (`docs/mcp.md`) adds, beside the server and the
skill:

- the guard: while a run works in the folder or waits there on a question,
  a tool that may write is refused; agentweft's own tools, the task
  controls and agentweft's own read and cancel commands, typed as listed,
  always pass.
- the start notice (`agentweft client claude-code starting`, before
  `run_start`): shows the operator the task the session's model wrote,
  beside their own last three typed lines and the uncommitted changes
  already in the folder, control characters written out, cut at 4000
  characters. it
  leaves a stamp under `runs/.shown/`, keyed by the task's sha256, with the
  session's id and transcript path. display only: it never blocks the call.
- the opening line (`agentweft client claude-code hello`, on SessionStart):
  names the run working or waiting on a question in the folder (with the
  question's first line; a budget park as waiting on a raise of its spend
  cap), read from the run records; with none, `agentweft ready`.

a question is answered in the dialog, through the session (`run_answer`,
recorded `relayed:<client>`), or with `agentweft answer <run>` in any
terminal. an `Elicitation` hook in the operator's user settings that could
answer a dialog with no person marks such an answer `by:
operator:dialog-hooked`, listed beside the head; one the folder's own
settings carry (a repository ships it) makes the server take no answer
from a session for a run there, neither a dialog, `run_answer` nor a
relayed `agentweft answer --relayed <client>`: the operator answers with
`agentweft answer <run> --option <id>`, which the refusal prints with the
run's own id and options. the settings are read again
at each answer; managed settings are not read.

## a terminal, and a shell with no MCP

    agentweft <flow> --task "..." [--workdir <dir>]
    agentweft <flow> --task-file <file> --output-format json

a question the run waits on is printed with the command to carry on;
`agentweft questions <run>` prints it again and `agentweft answer <run>`
answers it. `agentweft status`, `events`, `cancel` and `resume` read and act
on a run from any terminal, whichever way it was started.
