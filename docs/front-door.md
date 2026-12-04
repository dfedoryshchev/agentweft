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
| `completed` | it got through; `reason` is `part` (work the request named left undone), `declined` (a step refused, citing the spec) or `no_change`, or none |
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
 "may_answer": ["operator"]}
```

`kind` is `needs`, `conflict`, `pause`, `signoff`, `budget` or `takeover`. an
answer given as an option and a text is composed into the very string
`--resume <run> --answer` takes (`override: <text>`, `request: <text>`, `you
decide`, `put them back`, or the text itself), and read by the same parser.
`you-decide` hands the question to the run's lead; only the operator answers.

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
a run's legs.

## the result

`--output-format json` prints one result object when the leg ends, every
other line going to stderr; `stream-json` prints the events as they are
written and the result last. it is printed on every ending, a refusal before
the run started included:

```json
{"type": "result", "v": 1, "run": "...", "leg": "...", "flow": "fix-with-test",
 "status": "input_required", "reason": null, "exit": 5, "outcome": "...",
 "head": "<the top of handoff.md>", "handoff": {"md": "...", "json": null},
 "questions": [...], "decided_for_you": [], "cost": {"usd": "0.02", "kind": "priced"},
 "tokens": {...}, "wall_s": 41, "selection": null}
```

`decided_for_you` lists every answer the operator did not give in person:
the lead's under "you decide", one relayed by a client, and one given through
a dialog an Elicitation hook could have answered (`operator:dialog-hooked`,
the lead's window, docs/workflows.md). the process exits
with `exit`: 0 completed, 1 could not start, 2 stopped, 3 done in part, 4 the
route failed, 5 waiting for the operator, 130 cancelled. on the text face a
failed route and a wait both exit 2, as they always did.

## the verbs

```
python run.py status <run> [--json]
python run.py events <run> [--since <n>] [--follow]
python run.py questions <run> [--json]
python run.py answer <run> [--question <id>] --option <id> [--text "..." | --file <path>] [--relayed <client>]
python run.py cancel <run>
python run.py resume <run> [flags]
python run.py report <run> --json
```

a run is named by its first leg's id, or any leg's. a leg's id is reserved
as it is picked (`runs/.legs/<id>.json`, created exclusively), so two starts
in one second take two ids, and the place a started leg works in is held
(`runs/.legs/place-<hash>.lock`) until that leg's process is gone: a start,
an answer or a resume there is refused meanwhile. `answer` and `resume`
start the next leg; `cancel` closes the run, and nothing carries a cancelled
run on. a leg in progress is asked to stop (`runs/.legs/<leg id>.cancel`,
which every leg listens for, and SIGTERM on POSIX): it ends the call it is
in with everything that call started and saves its stop. a leg that has not
stopped after 30 seconds is killed with its process tree; the run is called
cancelled only once its leg is gone, and a leg that cannot be stopped is
said so, not called cancelled. a parked run, and one a failed leg left to be
carried on (a provider's limit), are closed the same way. a leg a verb starts
runs on the JSON face, so `answer` and `resume` exit with the code its result
carries (4 for a failed route, 5 for a run waiting again). an answer comes
only through `answer`, which records how it came (`operator:cli`, or
`relayed:<client>` with `--relayed`, for a program that passes the
operator's words on): `resume` refuses
`--answer`, every leg a verb starts is told its answer's source rather than
inheriting one, and `lead` is never a source a caller can name (only the
runner writes it, for a "you decide" it read). the answer, and a task given
to `start`, go to the leg in a file beside its pid
(`runs/.legs/<leg id>.answer`, `.task.md`), so a pasted one of any length
arrives byte for byte; an `answer` text the runner would read as another
option (one opening "you decide" is a hand-back, one opening "override:" or
"request:" a ruling) is refused, and each of those is its own option. `report --json`
prints `handoff.json`, the handoff's facts under a schema (files read and
changed, the gates with their commands, the gates not run, the assumed lines,
the decisions and who made each, what was left unverified, each pass), and
writes it beside `handoff.md`. these names, and `capabilities`, `doctor`,
`mcp`, `acp`, `chat` and `window`, are kept: no flow folder can take one.
