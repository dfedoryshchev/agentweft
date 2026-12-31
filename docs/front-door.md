# the front door: a run as states, questions, events and a result

a run is a chain of legs, each one process, and nothing runs between them: a
park ends a leg, and the answer starts the next one. everything below is read
from the run's folders; no daemon, no port.

## the five states

every face says where a run is in the same five words, the task states of
MCP (`runner/taskstate.py`):

| state | means |
|---|---|
| `working` | a leg is running |
| `input_required` | the run waits for the operator: a question, a conflict, a cap, an off-task stop |
| `completed` | it got through; `reason` is `part` (work the request named left undone, or a defect left on the request's own path), `declined` (a step refused, citing the spec) or `no_change`, or none |
| `failed` | `reason` says why: `could_not_start`, `gate`, `route` (a provider's limit or a blocked prompt), `fault` (a crash, or a leg whose process died without saving its stop) |
| `cancelled` | interrupted, or closed with `cancel` |

one table reads them off the run's cause, and the exit code is read from the
state, so the journal, the result and the exit code cannot disagree.

## the question

a run that waits, waits on one question object:

```json
{"id": "<the leg's id>", "kind": "conflict", "from": "patcher", "step": "patcher.md",
 "text": "<the question as the run wrote it>",
 "cites": [{"file": "TASK.md", "line": 3, "quote": "..."}],
 "options": [{"id": "override", "label": "let the request win", "effect": "..."},
             {"id": "request", "label": "keep the spec", "effect": "..."},
             {"id": "you-decide", "label": "the lead decides", "effect": "..."}],
 "recommended": "request",
 "answer": {"option": {"enum": ["override", "request", "you-decide"]}, "text": {"type": "string"}},
 "may_answer": ["operator"], "leads": true}
```

`kind` is `needs`, `conflict`, `pause`, `signoff`, `budget` or `takeover`. an
answer given as an option and a text is composed into the very string
`--resume <run> --answer` takes (`override: <text>`, `request: <text>`, `you
decide`, `put them back`, or the text itself), and read by the same parser.
`you-decide` hands the question to the run's lead; only the operator answers.
`leads` says whether the run's flow names a lead, read from the flow as it is
now: `false` for one that names none, `null` for one that could not be read,
and neither offers `you-decide`.

## the events

with `--output-format json` or `stream-json`, and on every leg a verb below
starts, the run writes `runs/<id>/events.jsonl`, one object a line:

```json
{"v": 1, "seq": 41, "ts": "2026-12-03T12:00:00Z", "run": "<first leg's id>", "leg": 2,
 "type": "step.finished", "step": "worker.md", "data": {"line": 3, "digest": "..."}}
```

`run.started` (with `task_by`: who wrote the task), `leg.started`,
`step.finished`, `gate.result`, `question.asked`, `question.answered` (with
`by`: how the answer came), `leg.ended`, `run.ended`. each is written by the
call that writes the record it stands for and names it: a step's event names
its line of `steps.jsonl` by number and sha256. the numbering runs on across
a run's legs. when a gate of the flow starts a bare `python`, `run.started`
and `leg.started` carry `gate_python`: each such name, the file it starts,
how it was found (`AGENTWEFT_PYTHON`, `VIRTUAL_ENV` or `PATH`) and any
note on it.

## the result

`--output-format json` prints one result object when the leg ends, every
other line going to stderr; `stream-json` prints the events as they are
written and the result last. it is printed on every ending, a refusal before
the run started included:

```json
{"type": "result", "v": 1, "run": "...", "leg": "...", "flow": "fix-with-test",
 "status": "input_required", "reason": null, "exit": 5, "outcome": "...",
 "head": "<the top of handoff.md>", "handoff": {"md": "...", "json": null},
 "questions": [...], "decided_for_you": [], "relayed": [],
 "cost": {"usd": "0.02", "kind": "priced"}, "tokens": {...}, "wall_s": 41,
 "selection": null}
```

`decided_for_you` lists every answer the operator did not give: the lead's
under "you decide", and one given through a dialog an Elicitation hook could
have answered (`operator:dialog-hooked`, docs/mcp.md). `relayed` lists every
answer a client passed on (`relayed:<client>`): the operator's answer,
relayed by that client. `gates_python`, there only for a run whose gates start a bare
`python`, is the newest leg's `gate_python`. `handoff_late`, there only while
the newest text of `handoff.md` could not be written to it, or an update held up
before someone changed the file is kept beside it, is the line that
says so, with what the run cost (docs/journal.md, "the handoff"); `head` is
read from that newest text. a cancelled run has `spent`, what it cost in
words, a call the cancel cut off named beside it since its cost is not known,
and `unanswered`, whether it waited on a question when it was cancelled. the process exits
with `exit`: 0 completed, 1 could not start, 2 stopped, 3 done in part, 4 the
route failed, 5 waiting for the operator, 130 cancelled. on the text face a
failed route and a wait both exit 2, as they always did.

## the verbs

```
agentweft status <run> [--json]
agentweft events <run> [--since <n>] [--follow]
agentweft questions <run> [--json]
agentweft answer <run> [--question <id>] [--option <id>] [--text "..." | --file <path>] [--relayed <client>]
agentweft cancel <run>
agentweft resume <run> [flags]
agentweft report <run> --json
agentweft patch <run> [--out <file>] [--with-notes]
```

`patch` writes what the run changed and added in its place as one patch, to
`change.patch` in its newest leg's folder or the file `--out` names. it is
measured from the place as the run found it, not from a commit: a file that was
uncommitted before the run is in it by the run's own lines, and what the run
committed is in it too. new files are, binary ones, and one that was removed.
it is written as git holds the files, so a CRLF checkout and an LF one take the
same patch. `--out` writes over an earlier patch and over no other file.

each file is listed. what does not come over is named with why:

- files git ignores, such as generated ones, when they were written since the
  run started. folders of packages, builds and caches (`node_modules`, `dist`,
  `build`) are not looked into, and so not named.
- `decisions.md` and `facts/`, which are agentweft's own: `--with-notes` takes
  them in.
- a file that changed after the run ended and that the run never touched.
- a file that may hold a secret and was uncommitted at the start: its text then
  was not kept, so there is nothing to compare with.
- a repo inside the place.
- a file git is told not to look at (`git update-index --skip-worktree` or
  `--assume-unchanged`), when it was written since the run started.
- a rename by letter case alone, on a disk that is blind to case: git sees no
  change there. the text of the file comes over under its old name.

a file the run touched and somebody changed since is in it as it is now, and is
named.

nothing in the patch is hidden, a secret neither: hidden, it would not apply,
or would put `<hidden>` in the file. each file whose lines in it hold what may
be a secret (`docs/gates.md`), or whose name says it does, is named on one
line, so read those before the patch goes anywhere but another tree on the same
machine.

git takes the patch into another tree. the command prints the line, the path of
the patch in it, with `<tree>` for the top folder of that tree, the one that
holds .git. for a folder inside it git takes only the files under that folder,
leaves the others out, says nothing and exits 0:

```
git -C <tree> apply "<the patch file>"
```

the path is in the quotes bash and PowerShell both read as they stand: double
ones, or single ones round a `$` or a backtick. a path that neither pair
carries stands as `<the path, quoted by hand>`, for you to quote. every command
agentweft prints with a path in it does the same.

it goes in hunk by hunk, over a file edited since too, stages nothing, and
changes nothing when a hunk does not fit. a file that was uncommitted when the
run started and that the run changed or removed is named where git needs it: a
tree without it as it was then refuses the whole patch. take it in once: over a tree that has
the change and was edited after, git can lay an added block in a second time.
close editors, dev servers and test watchers there first: git on windows
deletes every file of the patch before it writes the first, so one that another
program holds open stops it half way and the files after it stay deleted,
uncommitted edits in them too. `--check` in front of the patch file tries it
without writing, but does not see a file held open.

a run still at work is refused, and so are another run at work in the place and
a place outside git; a run that waits on an answer gives its work so far.

`--help` or `-h` anywhere on a command line prints the usage and starts
nothing; a `--help` given as a flag's value (`--task --help`) is that value.
from a clone, `python run.py` takes the same words.

a run is named by its first leg's id, or any leg's. a leg's id is reserved
as it is picked (`runs/.legs/<id>.json`, created exclusively), so two starts
in one second take two ids, and an id whose start or answer is refused is let
go. the place a started leg works in is held
(`runs/.legs/place-<hash>.lock`) until that leg ends, which lets it go: a
start, an answer or a resume there is refused meanwhile, for as long as the
leg it names runs by what that leg registered, its pid named on the hold or
not. a hold whose leg died without letting it go is taken over once nothing
that leg started still runs. `answer` and `resume` start the next leg; `cancel` closes the
run, and nothing carries a cancelled run on. `resume` never stands in for an
answer: a run paused for the operator's go is carried on by
`agentweft answer <run> --option go`, and a run waiting at its cap by
`agentweft answer <run> --option raise --text <the new cap>`; `resume`
refuses both, whatever flags it is given, and starts no leg. a run whose
answer was taken by a leg killed before it began still waits on its question,
and `answer` takes it again; an answer or a resume that comes second says
which leg carried the run on meanwhile.

every leg owns its process tree from its first moment, before it starts
anything: on Windows a job object that ends every process in it when the
leg ends, for any reason; elsewhere the session a verb-started leg leads, or,
for a leg started from a terminal, a ledger of the process group of each
call it makes, with a reaper process that ends what is left once the leg is
gone. `cancel` asks the run to stop (`runs/.legs/<run>.stop`, which every
leg of the run listens for; SIGTERM asks a leg too on POSIX). from then on
no leg of the run starts, `answer` and `resume` included, and a leg in
progress ends every process call it is in, in any thread, with everything
each started, each asked to go first where the system has a way to ask
(SIGTERM) and killed half a second later if it still runs, so a git leaves no
`index.lock` (a call to an API ends at its own timeout), saves its stop,
ends whatever is left in its tree and writes its end
(`runs/.legs/<leg id>.end`), which proves the tree empty only when the leg
could show that. a leg still up 30 seconds after the ask ends its own tree;
past that deadline `cancel` and `status` also end from outside the tree of
every leg whose registration (`runs/.legs/<leg id>.tree.json`) still reads
and whose end does not prove it empty. the run is called cancelled only once
every leg of it is shown stopped (an end proving the kind the leg
registered and its process gone, or its tree read empty) and no leg started
to carry it on is still coming up; the result says what showed it in
`proof`: `job`, `session` or `ledger`, or `leg-exit` when only a leg's own
exit is known: a leg that owned no tree, one that registered none, or a run
cancelled before its first leg wrote a record. elsewhere than Windows a
tree is read from /proc where there is one (Linux), else from `ps`
(macOS); a host with neither cannot read a session or ledger tree. a leg
that cannot be shown stopped is never called cancelled: `cancel` says it
still runs, with the pids it still sees, and `status` shows `stopping`, the
ask, and closes the run itself once it can, so a cancel whose caller is
gone still completes. until then the event stream, a leg's JSON result
(which exits 130) and `report --json` say `working` too; the run's
`run.ended` comes when it is closed, with its `proof`. a parked run, and one
a failed leg left to be carried on (a provider's limit), are closed the same
way. a run every step of which has passed is not cancelled while it writes
its handoff, its acceptance checks and its retro: `cancel` says so and the
run reads `completed` once they are written, and an ask its leg hears then
is not taken, a SIGTERM included: the leg writes its end and exits. a cancel
told so takes back the ask it made, so it holds no next leg off. a leg cut
off in that end (killed, the power) reads `failed` with an `outcome` saying
every step passed; `cancel` closes it as any dead leg, and `--resume`
carries it on: it writes the end and runs no step again. a place changed
since the steps passed (a squash of the run's own commits aside) is said
on its output and its head, observed only: "the place has changed since
every step passed: <files>; no gate read those changes". a leg
killed while it writes the end of a park reads as that park once it is
seen dead: `input_required` with its question, which `answer` takes. a
process that
leaves its tree on purpose is outside all this:
elsewhere one that calls setsid or daemonises; on Windows one started
through a service, WMI or the task scheduler, and a step's process that
asks to break away from the job is refused its start. a leg a verb starts
runs on the JSON face, so `answer` and `resume` exit with the code its result
carries (4 for a failed route, 5 for a run waiting again). an answer comes
only through `answer`, which records how it came (`operator:cli`, or
`relayed:<client>` with `--relayed`, for a program that passes the
operator's words on): `resume` refuses
`--answer`, every leg a verb starts is told its answer's source rather than
inheriting one, and `lead` is never a source a caller can name (only the
runner writes it, for a "you decide" it read). the flow's own carry-on
form, `agentweft <flow> --resume <run> --answer ...`, takes the same
`--relayed <client>`: with it the answer is recorded `relayed:<client>` and
refused where the folder's own settings carry a hook, as `answer
--relayed` is; without it, typed at the operator's own terminal, it stays
`operator:cli`, and the plugin's guard refuses it from a session's shell. the answer, and a task given
to `start`, go to the leg in a file beside its pid
(`runs/.legs/<leg id>.answer`, `.task.md`), so a pasted one of any length
arrives byte for byte; an `answer` text the runner would read as another
option (one opening "you decide" is a hand-back, one opening "override:" or
"request:" a ruling) is refused, and each of those is its own option. a
question is one input: `--text` with no `--option` is the option its words
open with where the question offers it (`override:`, `request:`, "you
decide"), else the run's free-words answer, and is refused only on a
question that takes no words (a conflict, a held test edit), which names its
options; an option needs `--text` only where it asks for words (`override`
its why, `request`, `raise` the new cap). `report --json`
prints `handoff.json`, the handoff's facts under a schema (files read and
changed, the gates with their commands, the gates not run, the assumed lines,
the decisions and who made each, what was left unverified, each pass), and
writes it beside `handoff.md`. these names, and `capabilities`, `doctor`,
`check`, `provider`, `mcp` and `acp`, are kept: no flow folder can take one.
