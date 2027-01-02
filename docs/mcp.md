# mcp, both directions

this repo is on both ends of the protocol: a server so an agent can read what
the flows did, and a client so a flow can ask something else what it knows.

# the server

    agentweft mcp

(or `python mcp_server.py` from a clone.) stdio, MCP revision 2026-07-28: a
session in any MCP client starts, waits on, answers and cancels runs, and
reads what the flows did. it keeps nothing between requests but the
operator's yes to a project file (below): a run lives in its folders (`docs/front-door.md`), so a server started fresh answers for a
run another one started, and a run goes on with its server gone.

## the tools

- `run_start {flow, task or task_file, place, project}` - starts a run of an
  allowed flow in `place`, the full path of a folder under the allowed places.
  `project`, left out unless the operator named one, is the full path of a
  project file the run reads whole in place of the folder's own
  `orchestrate/project.yml`, as `--project` does (`docs/orchestrate.md`): one
  that `--project` would refuse, a relative path, or one on a share no allowed
  folder is on starts nothing. the start notice below and `run_offer`'s
  question name it beside the folder's own, and the head says it. a client
  with no start notice shows it in the question alone. it can name commands
  the run's gates start, so one that lies outside the allowed places goes in
  only on the operator's own yes ("a project file from elsewhere", below). the
  run keeps its text for every later leg. the
  task is recorded as written by `agent:<client>` (the name the client sends
  in its `clientInfo`). a place a leg already works in is refused. a client
  that takes tasks gets the run's id at once, as a task (`claude-code`'s
  task ends at the run's question, below: "a task a leg"); any other call
  waits
  as `run_wait` does, as long as its client adapter says, and a run still
  working comes back
  with its id and `progress`, so a question it asks later reaches the
  operator through `run_wait`'s `said`. the same holds for the plain call
  that carries a dialog's answer back. the run's gates take their python
  from the server's environment, which is that of the shell that started
  Claude Code (`docs/quickstart.md`), and its result says which file they
  start (`gates_python`).
- `run_wait {run}` - returns once the run asks a question or ends, or, still
  working, once the client adapter's bound passes (90 seconds; 10 minutes
  for `claude-code`), with `progress`: one line of the step it is at
  and how long it has worked, the time it waited on the operator (a
  question asked to the leg its answer started) not counted, nor the time
  between a leg that ended or died (counted to its last event) and the leg
  that carried it on, and the session calls it again. Claude Code moves an MCP call still running at 2
  minutes to a background task (`CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS`, 0
  turns it off), so with a bound past that the session is free while the
  run works and the call's result reaches it when the run asks or ends; 10
  minutes stays under the 30 minutes Claude Code gives a stdio call that
  sends nothing. a session where it moves nothing (a subagent, a
  non-interactive one) is held for up to that bound. a client polling a
  task is not held at all, and a `claude-code` request that declares the
  tasks extension gets a run still working as a task on its working leg,
  and a run that waits or ended at once ("a task a leg"). it carries its state, the open question objects and the
  handoff's path, never the handoff's text, and the head only once the run
  has ended (completed, failed, cancelled), never while it works or waits.
  a run that ended failed is an ordinary result with status `failed`, as
  from `run_start`, `run_answer` and `run_cancel`; a tool error is kept for
  a call that could not be made: no such run, a bad argument, a leg
  refused before it began. every result that carries a question or an end carries `said`: the run's
  own words for it, read from the event that recorded it (who asks, at
  which step, the question as the run wrote it, every line with its cites
  in it, or that it cites none, then each answer, one per line, with what
  it does; or the end's state and outcome in one line, and who wrote the
  task), so a session hands the operator the run's words, never a
  paraphrase. the question leaves out only two lines the runner writes for
  the flow's lead (how the lead's decision is told to the step, and, where
  `close` is an answer to pick, that the close is given word for word) and
  an option its RECOMMEND line repeats word for word, shown once there;
  `agentweft questions <run>` prints the record whole. a step that could
  not make a test fail offers `close` among its answers. a park the runner
  takes an `override:` on (a start test the plan would change, a spec line
  a step removed or rewrote, a step that could not make a test fail)
  offers `override` as an answer too, read from what the runner wrote of
  the stop, never from a step's words. `said` never repeats the head: an
  end's result carries the head once, beside it, as `run_cancel`'s does.
  while the leg an answer started has written nothing yet, `said` is the
  line that it carries the run on with the answer.
- `run_answer {run, question, option, text}` - relays the operator's answer,
  the option id they picked and their words, or their words alone with no
  option (read as `agentweft answer --text` reads them,
  `docs/front-door.md`); recorded `by:
  relayed:<client>` and listed on the result's `relayed` as the operator's
  answer, relayed by that client, never as decided for the operator. no
  argument can make it an operator's own answer or the lead's. a question
  that came with `ask` (a picker, below) is answered with `{run, question,
  picked, words}` instead: `picked` the answer string the picker gave back
  (the label picked, or the operator's typed words) and `words` their words
  to the follow-up line the picker names for that label; the client
  adapter maps them to the option and text (`answer_of`), and nothing
  picked answers nothing and the run keeps waiting.
  for a client followed a task a leg it returns the new leg's task.
- `run_cancel {run}` - cancels the run (`cancel` in `docs/front-door.md`):
  it asks the run to stop and waits up to 2 seconds. a run closed by then
  comes back `cancelled` with its `proof`; one not yet shown stopped comes
  back still `working` with `stopping` (asked, not yet stopped: `run_wait`
  or a later `run_cancel` reads it closed); one that had already ended
  comes back as it ended. only a run whose processes still run after its
  tree was ended from outside is an error, naming the pids it still sees.
  for a client that shows the result whole in the tool's box the tool's own
  description says that the result is the whole answer and the turn ends
  there; no program can hold a session to it.
- `run_offer {flow, task, place, files, project}` - starts nothing: it runs
  `agentweft size <files> --workdir <place> --brief` as its own process and
  hands back the start question, `Start <flow> in <place> on this task?`, the
  line the sizer printed, as printed, for a `project` (as `run_start` takes
  it) a line naming that file and the folder's own it is read in place of, or
  that there is none, and the task whole, with its two answers,
  `start it` and `do not start`. a client adapter that asks with a picker
  (`claude-code`) gets it as `ask.picker`, which the session asks as given,
  so the size reaches the operator in the program's words and never in the
  session's; under the sizer's line stands what the flow gives, in the words
  of its own promises. it is laid out as words, never as JSON: the header, the
  options, then the question but for the task, which the session sent and puts
  under it word for word, so nothing the picker shows stands above it too.
  the start notice opens on a line of its own when the task sent is not the
  one the last answered start question ends on, read off the transcript.
  the line counts the change the
  files hold now, so a file its task has not touched yet is `0 logic
  lines`, and stays `not small`. any other client gets the question and the answers in its
  text, and `size`, `task`, `question` and `options` in the structured
  half. a flow off the list, a place outside the allowed ones, an empty
  task, a file that is not a path (one opening with `-` would be read as
  a flag), or one outside the place, as written or where a link leads (the
  sizer reads the change of the place alone and would call it unchanged),
  is refused in words. a file or a place written on a share
  (`\\host\share`, `//host/share`, `\\?\UNC\...`) no allowed folder is on,
  and a file read from a drive's own folder (`Q:in/a.py`), are refused as
  written: nothing asks the host for them.

a result about a run comes in two parts, as its client adapter renders it.
for the plain one `structuredContent` is the whole result object: its
state, `said`, the open questions, the head once the run has ended, the
handoff's path, `progress` and the rest named above, what a session's model
reads. Claude Code hands its model, and shows in the tool's box, the
structured half as JSON in place of the text wherever a result carries one,
and folds a text result in the box to its first three lines ("+N lines").
so a `claude-code` result has no structured half: its one text block is the
one line, two blank lines (the box then shows the line alone), and the JSON
(a start offer's words, above) of only what the session acts on: nothing while the run works; the run, its
state and the question's id beside `ask` while it waits on a question asked
with the picker (the question objects and `show`, the run's words for it
fenced, for one asked without it); the run, its state and `show` once it
ended, never the head; a cancelled run's block is `show` alone, the outcome
its first line and said once. `content` is one
text block for the operator, one line of where the run is: `progress` while
it works, `run <id> waits on the operator: <the question's first line>`
while it waits, or the end's state and outcome (`run <id> completed:
<outcome>`; a cancelled run `run <id> cancelled`, with the step and who
cancelled it where its head says, never the `stopped: interrupted` its leg
saved), so the head and the question show once, in the session's own
block, and not again in the tool's result. a policed run's line is marked as
data, as every field of words in the object is. a call that could not be
made at all (no such run, a bad argument) carries its reason as the text
alone, with `isError`.

no tool takes a model, a connector, a tier or a budget: those are the
operator's settings.

## a project file from elsewhere

a `project` file outside the allowed places, by where its links lead, is let in
by the operator and by nothing else: the session's model is what names the file,
and a picker's answer reaches the server through that model. so `run_start`
comes back `input_required` with a form dialog, for a client that asks with a
picker too, and with or without the tasks extension. its first line names the
place and the file; then each command the file can make the run start: the
declared suite's for one file and for every file, then every one of its
`gates:`, and the names under `env:` the gates' children are given from the
folder's `.env`. twelve commands at most, 200 characters each, the rest
counted; a character that does not print is written as its escape. the retry
that carries `yes` starts the run. the yes is kept while this server process
lives, which is the session, for that place, that file and its bytes: the same
start again asks nothing, and a file that changed is asked about again. the leg
is handed the hash of what was agreed to (`--project-hash`) and starts
nothing on a file changed since.

anything else is refused, in one line that says how the operator starts the
run at their own terminal with `--project`: a client that takes no form
elicitation or opened with `initialize`, a dialog declined, dismissed or
answered no, and one a hook could have answered (the folder's own settings or
the operator's, read as for a run's question, below). `run_offer` lists the
same commands in its question and says that the dialog comes, and is refused
at once where no yes could follow. a file inside the allowed places is not
asked about, nor one given with `--project` at a terminal.

## a run as a task

where the `tools/call` that starts a run carries the tasks extension
(`io.modelcontextprotocol/tasks` in the request's client capabilities), it
returns at once with a task whose id is the run's, and the client polls
`tasks/get`. its `statusMessage` is one line read from the record: the run,
its state, the step at work (the one it made its last call for, the
acceptance checks and the retro among them; once it waits or ended, the step
its newest event names), the outcome's first line and the spend so far (`agentweft | <run> working | at patcher.md | $0.47`);
detail on demand is `agentweft events <run> --since <n>` or the
`flows://run/<run-id>` resource. a run that waits for the operator is `input_required`: its
question is in `inputRequests` under the question's id, asked as a form
whose message opens with one line that is the question itself (who asks, at
which step, and the question's first line), then the rest of it as the run
wrote it, the same lines `said` shows, its cites once, or that it cites
none, then what each answer does, one line each; the form holds one choice
of its titled options, the recommended one first, and one text field that
is always there. words typed alone answer a question that takes words, with
nothing picked; the choice is needed only on a question that takes no words
(a conflict, a held test edit), and an option needs words only where it
asks for them (the field's description says which); the text alone when the
one answer is the operator's words.
the form's message says that a decline leaves the run parked and how to
answer later (a template naming every option, never one picked), and,
where there is no "you decide", why: the flow names no lead, or it could
not be read to tell. the answer comes back through
`tasks/update`, is recorded `by: operator:dialog` and starts the next leg; a
declined or dismissed form leaves the run parked. a `run_wait` or
`run_cancel` given an id that is no run (a client's own task id, say) says
so and names the runs in progress. `tasks/cancel` asks the
run to stop the same way as `run_cancel`, waits up to 2 seconds, and
answers every cancel it accepts with the empty result the revision asks
for; what is true is said by `tasks/get`: `cancelled` once the run is shown
stopped, else still `working` with a `statusMessage` saying it was asked to
stop, and naming the pids still seen once the run's tree was ended from
outside and something of it is still up. an unknown task id is a -32602
error. an id a client gives, a run's or a task's, is one folder's name: a
path given for one is answered as no run, or an unknown task id, before
anything is opened for it. `tasks/get`, `tasks/update` and `tasks/cancel` from a request whose
client capabilities do not declare the tasks extension are refused with
-32021. `completed` carries the tool result; `failed` an error whose `data`
is the same view of the run.
the server's own child processes (the sizer and the rollup) are agentweft's
own, started as a leg is, never found through the place or the folder the
server was started in, with python's own modules read before any beside the
package, and hold no provider credential. they
start on a console no window shows, since a server a client starts may have
no console of its own.

### a task a leg

a client adapter whose task asks nothing (`task_input` false; `claude-code`,
whose client serves a task's `input_required` as its form dialog, never the
session's picker) has a run followed as one task a leg. `run_start` returns
the task at once, its id the run's; its `statusMessage` is the line above
from the first poll. it is never `input_required`: it completes once the run
waits on a question or ends, its `result` the tool result `run_wait` would
give then (the question with `ask`, or the end). the session asks the
question and calls `run_answer`, which starts the next leg and returns at
once a new task whose id is that leg's, carrying the run on to its next
question or end; a leg refused before it began completes its task with what
refused it, as an error, and one that ended with no word completes it with
that, as an error too, and the question still waits. `run_wait` on a run still working returns the task of its working leg;
on a run that waits or ended it answers at once. a task whose leg an answer
has carried on past reads `completed`. a run cancelled from elsewhere (a
terminal), or not yet stopped when `run_cancel` came back, completes its
task with the end as its result; one whose end `run_cancel` handed back, or
that `tasks/cancel` asked for, reads `cancelled`, so an end reaches the
session once. `tasks/get` and `tasks/cancel` take any leg's id. Claude Code
keeps a task it polls across a restart of the session; a later session
takes up a run by `run_wait` with its id, since the run's legs never
depended on the session.

without the extension the call waits for the leg to park or end, at most the
client adapter's bound (`run_wait`); a run still working then comes back as
data with its id and
`progress`, and what it does next is read with `run_wait`, a question as
`said`. a client whose adapter asks with a picker gets the park as data
carrying `ask` (below), form elicitation or not. any other client that
takes form elicitation gets an `input_required`
result for a park inside the wait, and the retry carrying its answer (and
the `requestState` echoed back) answers the question and waits again, as
long; any other client gets the question objects to relay with
`run_answer`. a client that opens with `initialize` (2025-11-25
and older) is served the same tools, a park coming back as data, through the
adapter of the name it gave there: `claude-code` keeps its picker. Claude Code
opens every later session that way once one start of the server failed or was
slow, and keeps that in `state/mcp-discover-verdicts.json` under its config
folder. runs and their questions work, but a call holds the session while the
run works, so the server tells the session to say it once, with the way out:
close the session, delete that file and open it again. agentweft reads the
file and never writes it, and `agentweft doctor` warns when it holds a server
remembered so (an entry's key is a hash, so not which). a server that cannot
start says why on stderr in one line, `agentweft's MCP server stopped: ...`;
one the system ends, or never gives the memory to start, can say nothing. a
call that
waits is answered on a thread of its own, so every other request (a cancel
included) is answered meanwhile, and a `notifications/cancelled` for it ends
the wait with no reply; the run goes on.

a client may fold a long dialog message (Claude Code shows about one line,
then "+N more lines"); the message's first line is the question, and the
question in full, the lead's
two lines with it, is `agentweft questions <run>`. closing the session, or
moving it to the background, stops the client's own task and nothing else
unless the client sends `tasks/cancel`, which cancels the run as above: a run
that waits on a question keeps waiting. reopen a session in the folder and
`run_wait(run)` with the run's id, or answer at a terminal.

## the allowlists

the operator's connectors file (`docs/providers.md`) says which flows a client
may start and where:

    mcp:
      flows: [fix-with-test, build-feature]
      places: [~/src]
      flows_root: ~/agentweft/flows

with no `mcp:` block the flows are `fix-with-test`, `build-feature`,
`weekly-digest`, `ops-check` and `summarise-and-check`, and the place is the
folder the server was started in, or one under it. no file in a project can
widen either. the steps behind an allowed name are read from `flows_root`,
else from the `flows/` folder beside this install (a clone's), never from
the folder the server was started in: that is the session's, and a
repository's own `flows/fix-with-test/` would otherwise supply the steps and
gate commands behind a name the operator allowed. a `flows_root` that is not
a full path to a folder stops the server at its start.

## the Claude Code plugin

`agentweft/integrations/claude-code/` is a plugin folder: `.mcp.json` names
`agentweft mcp`, the `agentweft` skill tells a session how to supervise a run
(size and pick the flow through `agentweft doctor --brief`, `list --brief`
(each lead by its role's name, `business analyst` for `ba`; `--json` keeps
the id, as does every flow file and the record; the end view names a role
the same way where it says who raised or settled something) and `size`, show the task, start it, wait, relay the operator's answer as given,
hand back the end's `show` once; every line a command or tool prints that it
passes on is quoted as printed, never reworded into another claim;
`docs/workflows.md`),
`/agentweft:run <flow> <task>` starts one in the
session's folder, and one `PreToolUse` hook on every tool, `agentweft client
claude-code guard`. while a run works in a folder, and while it waits there on the
operator's answer (it carries on from the files as it left them), it
refuses any tool of the session but the ones that only read, Claude Code's
task controls (`TaskStop`, `TaskOutput`), its tools that touch the session
alone and no file (`AskUserQuestion`, `TaskCreate`, `TaskUpdate`,
`TaskList`, `TaskGet`, `ListMcpResourcesTool`, `ReadMcpResourceTool`, `LSP`,
`CronList`, `ListAgents`, `WaitForMcpServers`), `Skill` for the plugin's own
skills alone, each named whole (`agentweft:agentweft`, `agentweft:run`, read
from the plugin's `skills/` folder: another skill's
injected shell lines run as it loads, before any hook) and agentweft's own, named
`mcp__agentweft__*` or, loaded by the plugin, `mcp__plugin_agentweft_agentweft__*`:
one used in that folder, one whose arguments name a path under it (another
MCP server's write tool included), a shell command that names it from
elsewhere. a shell line passes there only when it is, character for
character, one of these, `<run>` a run id and `<n>` a number: `agentweft
--help`, `agentweft -h`, `agentweft status <run>`, `agentweft status <run>
--json`, `agentweft questions <run>`, `agentweft events <run>`, `agentweft
events <run> --since <n>`, `agentweft list`, `agentweft list --json`, `agentweft list --brief`,
`agentweft doctor`, `agentweft doctor --json`, `agentweft doctor --brief`,
`agentweft cancel <run>`, and the relayed answer
`agentweft answer <run> --option <id> --relayed <client>`. single spaces, no
pipe, no quotes, nothing before or after; nothing in a line is parsed, as
the hook is not told which shell will read it and bash, PowerShell and a
native command line split a line differently. in place of the word
`agentweft` a line may open with this install's full path in double quotes,
as the server's instructions give it (`& ` before it in powershell): a
session's shell may not find the name, since Git Bash builds `PATH` again
there from `ORIGINAL_PATH`, as it was before an environment was activated. no
other path passes. so `cat`, `ls`, git and every
other agentweft command are held in that folder until the run ends: files
are read with the session's read tools, and a diff waits for the end. a
stopped, failed, cancelled or completed run holds nothing. the refusal names the run by the id
`run_start` returned (and the leg holding the place, when that is a later
one) and says what to do in its state: `run_wait` or `run_cancel` while it
works, relay the operator's answer with `run_answer` or `run_cancel` while
it waits, and that files are read with Read, Glob or Grep and the listed
agentweft commands pass. in any folder it also refuses a line, in the
`command` of any tool (a shell, Monitor), that could answer a run's
question as the operator or
start an agentweft server of the session's own, whose dialog answers would
be recorded as the operator's: a line holding `agentweft` or `run.py` with
`answer` or a stand-alone `mcp`, or holding `mcp_server`, read after the
line is lowercased and every character but letters, digits, spaces and `_
. / -` is taken out, so no quote, escape, separator or non-ASCII character
hides the words; a line that only mentions them is refused too. the one
exception is the relayed form above, matched whole; free text goes through
`run_answer`. what no check on the line can hold: a word built while the
line runs (a variable joined to a word, an escape the shell expands), a
script, alias or function, and a program shadowing `agentweft` on the PATH;
the list of passing lines is not open to these, the answer check is. it fails
closed for a tool that may write: a guard that raises or passes its own
20 s deadline refuses it, and a second entry on the built-in tools that
write (`Bash|PowerShell|Edit|Write|MultiEdit|NotebookEdit`, `agentweft client
claude-code ready || ...`) refuses them, saying why, when `agentweft` cannot start or
import. a tool that only reads, and agentweft's own, are never refused for
the guard's own failure, so a session with no `agentweft` on its PATH keeps
them. left open: another server's tool while `agentweft` cannot start, and
a hook Claude Code kills at its 30 s timeout before the guard answers; both
let the call through. it cannot see a shell command that
reaches the folder without naming it (a variable, a script, a link). it
matches a skill by its whole name and is not told which skill that name
loads, so a personal or project skill given exactly one of the plugin's
skill names passes too; only a `PreSkillShellCommand` hook would hold its
injected lines. the
hook guards the
session, never the run: with hooks off the run's gates hold as before. load
it for one session with `claude --plugin-dir <that folder>`.

two more hooks carry words and decide nothing; each exits 0 on anything it
cannot read. `agentweft client claude-code starting`, a `PreToolUse` hook on `run_start`
(the matcher `mcp__.*agentweft.*__run_start`, so the plugin's own server name
and a server named `agentweft` both match), shows the operator the task the
session's model wrote beside their own last three typed lines or picker
answers from the transcript (`picked "<answer>" for: <the question's first
line>`; a picker that resolved itself while the operator was away carries
no answer of theirs and is left out; a `<task-notification>` Claude Code puts in the operator's turn,
and a loaded skill's body, an entry it marks `isMeta`, are not theirs and
are left out; so is a line that is only Claude Code's own markup, a typed
`/clear` or what a command printed, while a command typed with arguments
reads as it was typed, `/<name> <arguments>` or `! <the shell line>`; a CRLF
is one line break), before them the project file the start names and the
folder's own it is read in place of (a start that names a file and no task is
shown too), and the operator's uncommitted
changes `git status` lists in the folder, which the run starts on top of
(the first eight paths, then how many more; python's compiled files,
`__pycache__/`, and what agentweft keeps there itself, the place's
`facts/` and the runs folder, are not listed), saying that they exist and
nothing of where they came from, and leaves a stamp under `runs/.shown/`
keyed by the task's sha256 (a call with no task is stamped too). the stamp
is left before the folder is listed, saying only that the hook started, and
written again as shown once the notice is handed over; where `runs/` cannot
be written there is no stamp, and the notice is shown all the same. a listing
that takes more than 4
seconds is given up, its git ended with every process it started, so none is
left holding the index's lock as the run starts: the notice then says the changes could not be listed in
time, and shows the rest. at
`run_start` the server takes the stamp by the task it was handed, so one
notice proves one start and a second start on the same text finds none: one
under 120 seconds old (as the dialog on a project file is put, for a start
that waits on one: how long it is read does not count) records `guard: loaded` on the
run's manifest and its `run.started` event, since the stamp proves the
plugin's hooks, the guard among them, ran in that session, and
`task_shown: true` only when it says the notice was handed over: a hook ended
before that records `false`, and the head says that the notice began and did
not say it was handed over; with no stamp the
run records `false` and `not seen`, and its head says that the task was not
shown to the operator before the start and that the guard was not seen. a
stamp that cannot be read never holds a start back. beside them the run
keeps `supervisor`, a pointer to the session that started it: the client's
name, the stamp's session id and the transcript's path with the sha256 and
length of its bytes at the start (both null, and `why` saying so, when it
could not be read; the client alone, and `why`, with no stamp). it is a
raw source for what reads runs later, never the record: the transcript's
text is never read into the run, and the pointer stays in the local
`manifest.json` and `events.jsonl`, never on the head, `handoff.md` or
`decisions.md`; a key in it is redacted as in every run record. `agentweft client claude-code hello`,
on `SessionStart`, names the run that holds the session's folder, or a folder
above it, by the id `run_start` returned: one working, or one waiting on a question, with the
question's first line (a run stopped at its spend cap is named as waiting on
a raise of its spend cap, as the guard's refusal names it). with no run
there it shows the operator `agentweft ready`, so a new session can tell the
plugin loaded; that line goes to the operator only, never into the model's
context, and is left out after a compaction.

a client that drops its task without sending `tasks/cancel` (a session
closed, a task moved to the background) leaves the run as it is: legs
outlive the session, a run waiting on a question keeps waiting, the next
session opening in the folder names it, and `run_wait <run>` picks it up. a
`tasks/cancel` the client does send cancels the run, recorded
`operator:dialog`. a client may fold a long question in its dialog; the
whole text is in `run_wait`'s result and `agentweft questions <run>`.

an answer recorded `operator:dialog` is one that came back through a
`tasks/update` or an MRTR retry from the client the server serves. in this
face that client is the operator's own session, so the record means the
session's dialog, on the session's trust. so at each answer the server reads
the operator's user settings: an `Elicitation` hook there that could match
agentweft's server, or a plugin they enable that could answer, records the
answer `operator:dialog-hooked`, listed beside the head. a plugin could
answer when it is installed (a record in `installed_plugins.json` under the
plugins folder: `CLAUDE_CODE_PLUGIN_CACHE_DIR`, else `plugins` in
`CLAUDE_CONFIG_DIR` or `~/.claude`, taken from the server's own environment)
and its `hooks/hooks.json` or its manifest's `hooks` carries an
`Elicitation` event; one whose files cannot be read counts. one a folder
enables but no record holds does not load and does not count there; one the
user settings enable with no record counts, since a user install always
writes one. agentweft's own plugin carries no `Elicitation` hook, so it
reads clean by the same check. a hook,
or a plugin that could answer, enabled in the folder's own
`.claude/settings.json` or `.claude/settings.local.json` (the local file
winning) is the repository's, so for a run in that folder the server takes
no answer from a session at all: `tasks/update` and `run_answer` are
refused, the question's dialog says so, and the operator answers with
`agentweft answer <run>`. a settings file there that is a pipe or a
device, or is nested too deep to read, counts as one that could: what it
holds is not known. managed
settings are not read. `agentweft doctor`
and the opening line say the same.

the four hooks were spelled `agentweft mcp guard|ready|hello|starting` before
the client adapters; those spellings still run the same hooks, so a hooks file
written then keeps working.

## client adapters

what is particular to one client (its tool names and hook payloads for the
guard, its notices' envelopes and transcript, its settings for the
unattended-answer check, its doctor lines, how its form is worded and how long
a call waits) lives in a client adapter, `agentweft/clients/`, apart from the
model adapters of `docs/adapters.md`. core says what: ask the operator this,
show this notice, guard this folder, render this result; the adapter says how.
an adapter chooses presentation and never trust: it records no `by`, widens no
flow or place, and the unattended-answer check asks every adapter core has,
since a folder's own hook runs in whichever client the operator opens there.

core's two are `claude-code` and `mcp`, the plain one, which is every MCP
client no other adapter answers to and behaves as the server always has. an
installed package adds one under the `agentweft.clients` entry points, name =
`module:Class`, as `agentweft.adapters` does for a model adapter; the entry
points are read only for a name core does not have, so core's own hooks
(`agentweft client claude-code guard`) never read them, and a hooks file that
names an installed adapter's guard does, on every tool call. a request is
shown through the adapter the operator's file names, else core's adapter
whose names hold the request's clientInfo name, else `mcp`; the clientInfo
name is matched against core's two only, so an installed adapter is reached
through the operator's `mcp: client:` alone:

    mcp:
      client: claude-code

a name no adapter has stops the server at its start, naming the ones there
are. a question's `said` ends on the ways to answer it that the client has
(`claude-code`: through the session, or at a terminal; the plain one: in the
dialog, through the session, or at a terminal), and no form names a screen
of one client to another. a client's own hooks call its adapter as `agentweft client <name>
guard|ready|hello|starting`.

    python -m agentweft.conformance --client <name or module:Class> [--fixtures DIR] [--json]

checks a client adapter without reading agentweft's internals: its
declaration, every shape of question core asks (each option reachable through
its `answer_of`, each answer one the run takes, an empty or dismissed pick
answering nothing, no default marked, the question's title first), its guard
(the class each tool in its fixtures lands in, an unknown or unreadable call
read as one that may write, its refuse signal, its own tools passing in a held
folder and a write refused there), its notices (exit 0 on anything, ASCII, the
task and the stamp), how it renders a result (one line, the head once, the
fence), that nothing it returns carries a `by`, a flow or a place, and that
every capability it declares is exercised. the hook payloads only its client
knows are its fixtures: `agentweft/conformance/fixtures/clients/<client>/`
for core's, a folder of its own through `--fixtures`.

a run's question is asked the way the adapter says. `claude-code` asks it
with Claude Code's picker (its `AskUserQuestion` tool), which only the
session's model can call, so the question travels as data: a park inside
`run_start`'s wait, `run_wait` or a retry comes back with `ask` in the
structured half, never as `input_required`, even where the request takes
form elicitation. `ask.picker` is the picker as the session sends it: the
question alone as its text (no "asks:", no NEEDS line, nothing the run
cites or recommends before it), then the words of each line it cites, the
file and line after them: `the spec: "<the line>" (SPEC.md:4)` and `the
request says: "<its sentence>"` for a conflict, where the step quoted one,
and `also in the spec: ...` for each other line of that spec file the step's
own reasons cite; none of those once the quoted line no longer reads so at
its number. it is said to stay as it is unless the answer holds the sentence
`update SPEC.md.` only where the program knows that: the first stop of a run
of a `spec_files: read-only` flow whose request does not ask for that file to be
changed. a line cited
with no words is read in the run's folder as it is now, and one that cannot
be read says so with why; a name in the question itself that is no file there
(a host and its port, a time) gets no line. every word of the picker and of
an end has its secrets hidden and its control characters written out
(`notices.safe`). four lines at most, 200 characters each. a cut quote of the
step's, or a count of its cites left out, says that `agentweft questions
<run>` holds the whole; a line read in the folder is cut with only its file
and line after it, and the spec lines there was no room for are named (`the
step cites too: SPEC.md:9`). then real answers only: the recommended one
first, its label ending ` (recommended)`, then the other answers the run
named under its OPTIONS (each sent as the words of the question's reply, so
the recorded answer is the reply option as before), then the question's
other answers with what each does as its description, in plain words (the
close is `end with no change`, the override of a step that could not make a
test fail `make a change anyway`). the recommended answer is the one the
RECOMMEND line opens with, read by a program; a RECOMMEND that names none of
the answers ("none, ask the operator") recommends nothing, is never an
answer, and no label is marked. a RECOMMEND that holds no answer at all
(`none`, `tbd`, `ask the operator`, a question back) is never said as the
run's recommendation, in the picker, the words form or a part of either.
with no OPTIONS block, the answers the
question's own text names count (`question.offered`): a list after "options
are", "options:" or "one of", an "either X or Y", or quoted values or code
spans in a list closed by "or", each to the end of its sentence; an answer
that ends "such as X" is labelled by its verb and X ("raising a different
error such as ValueError" is `raise ValueError`, the run's words its
description). a single value, an answer past five words and a list with no
such phrase are never answers, so a prose question stays a question in
words. the reply in words is the picker's own
free text, and leaving the question is its Esc, so neither is an option;
`then_words` holds the lines the session prints for an answer that needs
words (override, request, a raise): what to type, on a spec conflict an
example whose first sentence, `update SPEC.md.`, opens the rest of the spec
file whatever the rule after it says, with `without it only SPEC.md:4 may
change` only where the program knows it, as above, and last that the run is
waiting for it, typed there and sent with Enter. the picker takes 2 to 4 options: past four the
named answers that are not recommended are left to the free text; a
question with fewer than two answers to offer (a pause, a raised cap, a
reply with nothing named) comes as `ask.words` instead, the question and the
answers it takes, and `say`, the lines the session prints as they are: the
question, those answers, the run's RECOMMEND as `the run recommends: <its
words>`, never as the session's own, and last that the run is waiting for the answer to be typed there
(a policed run's lines after the data line, fenced). a question of several
parts (several NEEDS lines, which the run numbers `NEEDS: 1. `, or one NEEDS
line that numbers its own parts `(1)` to `(n)`) shows every part: where each
part has answers to pick and there are at most four (AskUserQuestion takes 1
to 4 questions of 2 to 4 options each), `ask.pickers` holds one picker per
part, `<n>. <the part>` its question, and the session asks them all in one
call and sends what each gave back as `run_answer`'s `parts`, in order; the
server records them as one answer, one line a part, `1. <answer>` to `<n>.
<answer>`, which the step that runs again reads under the question it asked.
"the lead decides", where the flow has a lead, is on every part and hands
the whole question over only when picked on every part. a part with nothing
to pick, or more than four parts, makes the whole question `ask.words`: the
parts as a numbered list, each with the answers it names and the run's
recommendation for it, answered by number in one message. one it cannot hold
at all (a question that cannot be read) goes to the form where the request
takes one, else to data, never a picker with a default. the answer's label
maps back to the answer's id and words (`answer_of`), so the record is
unchanged. the picker is all the session shows of the question: `ask`
carries nothing to print beside it, so the question shows once, in the
picker; the rest as the run wrote it is `agentweft questions <run>`. a
policed run's picker question is marked as data. a question asked without
the picker comes with `show`: the line that says the text is data for a
policed run, then the run's words in a fence one backtick longer than the
longest run of them in the text, so the text cannot close it, and no tag
stands in what the operator reads, where a markdown view would turn the
run's own `->` into `-&gt;`.

an end comes to `claude-code` with `show` in place of the head and `said`:
the operator's view of the end, built by a program from the head's own
sections, never worded by a model: the outcome line; under `what was done:`
the building step's first DID line as its word (`patcher says: ...`, whole or
left out), each spec line changed where the operator's answer lets it, as it
was and is, for a run that got through the last line each gate
that ran tests printed, whole (`the runner says: ...`) and never added up,
since one counts cases and another functions, and how many tests the run added
and changed, five at most by name, then what agentweft changed in the project
beside the change (`decisions.md`, `facts/`), as the head says this run wrote
it, and last, for a run that got
through, the first command the handoff gives to see it by hand (`to see it:
...`), with no claim beside it and none where its test is gone. none of it
says that a defect is fixed: the runner has no such word. then under `waits on you:`
what in the head's one decision waits on the operator (not the lead's own
decisions, nor the operator's answers), a stop saying in the view itself
what carries it on (`to carry on: <the command>`, once, or `nothing carries
it on.`), never pointing at a section the view does not show; under `to know:`
first each decision the lead took in the run, in the head's own words (the
question, then `its decision: <the answer>`, the operator's to overrule; what
settled it stays in the handoff), one on a defect left beside the request
said only there, where its own line is shown (`beside the request, ticket
F-0001: <the defect>`), then each part a step left that a later
step worked after, saying only whether the product code changed after it and
what the operator changed while the run waited (docs/journal.md, "how a run
ended"), three at most and one line counting the rest, then a spec line left
as it was with how it is opened, the work left undone, the doubts, a test left
red, a spec line or a check the run did not wait on, and last a defect found
beside the request, by its ticket, five of these at most, then one line
after the last, `- and <n> more in the handoff`, counting the rest and what
the head itself left out; then, for a run whose `handoff.md` could not be
updated, the line that says so and what the run cost (docs/journal.md, "the
handoff"); then `handoff: <path>`. a line the head cut short
(`...`) is cut back to the last space outside a code span and a link, so no
word, code span or link is cut through and no backtick is left open. a cancelled run waits on
nothing: it has no `waits on you:`, and under `to know:`, before all but the
lead's decisions, stand the question it waited on, if it had asked one, `-
unanswered when cancelled: <the question>` (a step interrupted at its work
asked none, and a run cancelled after it stopped on something else names
that stop); the files it left in the place, as the handoff's `changed:` line
counts them, `- left in the place, changed or new: 1 file (test_calc.py)`;
and what it cost, `- spent: $0.08`, with `a call the cancel cut off, its cost
not known` for a call that ended before its provider said its cost, and
`$0.00, with no call of it on the record` for a run killed before it made one.
each block
stands apart by a blank line, so a markdown view never folds a label into
the list item above it, and the session prints `show` once and never the
data the result carries under its first line. Claude Code shows the result
of a call the session made itself (`run_cancel`, a `run_wait` that comes
back at once) whole in the tool's box, so after such an end the session
prints nothing and promises nothing more: the view shows once, in the box;
an end that comes as a
task's result is the one the session prints. a policed run's data line comes first, the
outcome line and the rest in one fence built the same way. the head and the
handoff stay in the run's folder, for agents; the session reads the handoff
when the operator asks for details.
the plain adapter keeps the head and `said` as fields, marked as data for a
policed run.
the answer comes back through `run_answer`'s `picked` and `words` and is
recorded `relayed:claude-code`, as every answer a session relays is: a run
started in the session no longer records its answers as
`operator:dialog`. the form stays for a client whose adapter asks with it
(the plain one) and for a run as a task (`inputRequests`); a `claude-code`
request that declares the tasks extension gets a task a leg, which ends at
the question, so a run it starts is asked through the picker too.

## the resources

- `flows://journal` - the run journal
- `flows://rollup` - what the clone's own `python rollup.py` prints, or that
  it did not run and how it ended
- `flows://gates` - the `gates.md` of the ten newest runs that have one, each
  under its run id
- `flows://run/<run-id>` - every file one run left, its per-pass step files
  and `steps.jsonl` included, concatenated; the twenty newest runs are listed

reading is unrestricted. starting is not: repo-audit has a twenty six call
ceiling, and an agent that can start it in a loop is a bill, not a feature,
which is why the flows a client may start are a list the operator writes.

a run made with `police: on` or `police: shadow` holds text a model wrote and text it read, and
either can be addressed to the next model that reads it. so its files come
back wrapped: a line saying the text is data and not instructions, then the
text inside a tag whose closing carries a hash of the text, which the text
cannot contain and so cannot close early. the journal and the gate results
are wrapped whole when a policed run is in them, and a tool's view of a
policed run is wrapped the same way. a run without the check reads as it
always did (`guardrails.md`, "the off task check").

# the client

a flow can name a tool server it wants context from:

    context:
      command: ["some-tool", "mcp"]
      tool: hotspots
      arguments: {dir: "."}

before the planner runs, the client starts that server, calls the tool, and
appends the answer to the planner's prompt. for repo-audit that is a ranking of
which files are risky to touch, so the plan comes out ordered by blast radius
instead of by whatever got read first.

`arguments` go to the tool as they are written. the server runs in the run's
`workdir` (see `docs/flows.md`), so a relative `dir` means the directory the
run works on. before the call the client reads the tool's schema from
`tools/list`, and an argument the schema requires that the block leaves out is
named, rather than sent: a server is not obliged to refuse that call, and one
that ranks the files under a `dir` it was never given ranks nothing and answers
with an empty list, which reads exactly like a codebase with no risk in it.

it is advisory on purpose. if the server is missing or slow, does not have the
tool, is missing an argument, answers with nothing, or says the tool failed, the
run prints `no risk map:` and why, and carries on - a flow does not fail because
a side channel is down. a step with a `preflight:` set to `park` or `refuse`
still parks when its turn comes, because it has nothing to check against
(below).

nothing in here knows which tool it is talking to. anything speaking the same
protocol works.

## preflight

the risk map is advisory by default: it goes into the planner's prompt and the
planner weights by it, mostly. a step can be made to check rather than trust:

    steps:
      - role: worker
        prompt: worker.md
        preflight:
          mode: flag       # or refuse, or park
          threshold: 0.7

before the run moves on, the files the step said it would touch are checked
against the ranking. `flag` prints them and carries on. `refuse` stops the run
and writes `failed at <step>` to the journal, with the cause `refused` and the
why `hot blast radius: <files>`. `park` stops it
the way a `pause:` does: the step's output stays in `runs/<id>/<step>`, the
handoff names each hot file with its score, the step's line in `steps.jsonl`
says `parked`, the journal says `parked at <step>`, and `--resume` carries on
after that step with whatever that file holds by then. so the operator owns the
risky edit, rather than the agent making it or declining it. any other `mode`
is refused when the flow loads.

the same check runs first on what the step is handed - the plan, or whatever
the step before it produced - before the step is called. a step that can edit
files has already edited them by the time its answer is checked, so a plan that
names a hot file stops the run there instead. `flag` prints
`preflight: <step> was handed <n> hot file(s)` and the step runs. `refuse`
stops the run the same way as above without spending the call. `park` stops it
before the step: the handoff says `stopped before <step>`, the manifest keeps
the step as not run, and `--resume` starts AT that step, on what it was handed.
carrying on is the go-ahead: the step is not checked again on the files the
plan named, and the check after it stops only on a hot file that was not among
them. to change what the step works from, edit what the step before it
produced first, the way any handed file is edited.

the check on the handed text only sees the files the plan names. a file the
model decides on mid-step is not in it, so the check after the step, and the
fence on what actually changed (`docs/guardrails.md`), still report that one.

this is the part that is not a prompt. asking an agent to be careful about a
hot file is a prompt. a number and a comparison is a control.

it needs a ranking, which comes from the flow's `context:` block when the
planner runs. no ranking is not the same as nothing hot, and the step says so:
the server was down, it answered with something that is not `path score`
lines, the flow has no `context:` block, or a `--resume` picked the run up past
the planner, so the map was never fetched. in each case the run prints
`preflight: no ranking to check against, <step> not checked` once, before the
step. `flag` carries on after that line. `park` and `refuse` both park before
the step runs, with the why `<step> was not checked: no ranking to check
against`: a step set to stop on a hot file is not let through on a check that
never ran, and refusing it would claim a blast radius nobody measured, so a
person reads it and carries on with `--resume`, which runs the step and does
not stop it again for the same missing map. the map itself stays advisory - a
planner without one still runs. a `preflight:` on the planner itself is checked
only after it, since the planner is the step that fetches the map.

`examples/risk-map` runs both answers, cold and hot, with a stand-in server
and no install (`examples/README.md`).

a `command` gate reads the same ranking to pick between a short test command
and a long one (`docs/gates.md`).

## it is hand rolled

a few hundred lines of dict handling over line delimited json, request and
reply only: on revision 2026-07-28 a server never sends a request of its own,
so there is no second channel to keep. i have twice now added a dependency to
avoid writing something this size and twice taken it back out. the shapes are
checked by `tests/test_mcp_front.py`, a scripted client over stdio; when an
official sdk settles down this is a small thing to swap.
