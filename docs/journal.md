# the journal, and picking a run back up

## what gets written

every run appends a `running` line to `runs/journal.md` before its first
step, and one more line when it ends:

    2026-01-22 09:14  weekly-digest  running  0s  weekly-digest-2026-01-22-091402
    2026-01-22 09:14  weekly-digest  ok  42s  weekly-digest-2026-01-22-091402  weekly-digest-2026-01-22-1.md  5 calls, 600 tokens counted (input 500, output 100), $0.0010 priced, reported $0.0010 (cli x5)  weekly-digest-2026-01-22-091402/handoff.md
    2026-01-22 18:02  ops-check  failed at reviewer.md  11s  ops-check-2026-01-22-180207  gate failed  3 calls, ~900 tokens estimated, unpriced: no model named x3 (cli x3)  regex: no line starts with "- ["  ops-check-2026-01-22-180207/handoff.md
    2026-01-22 18:40  ops-check  parked at planner.md  9s  ops-check-2026-01-22-184011  parked  1 call, ~300 tokens estimated, unpriced: no model named x1 (cli x1)  waiting for the operator  ops-check-2026-01-22-184011/handoff.md

nothing prunes `runs/`. a run folder is safe to delete by hand once nothing
waits on it (no park to carry on); a run that made its own worktree is
removed with `python run.py worktree remove <run-id>` first, which refuses
one a run works in, and one holding work no branch has, unless given
`--force`.

the columns are split by two spaces: when the run started, the flow, how it
ended, how long it took, the run id. a finished run then has the file it
saved and what it spent; a stopped run has its cause, what it spent and why.
the last column on either points at the run's handoff, `runs/<run
id>/handoff.md`, the file to read about the run (below); a resumed run's
lines end with one more, `resumes <run-id>` (see "when a run dies").
what it spent is counted, estimated or mixed, then its money: what the price
table makes of it and what the provider said (see "the spend cap" and "what it
cost in money" in `guardrails.md`). `python run.py spend` prints the last
twenty lines that say, then those runs per flow and per provider, read from
their `steps.jsonl`; a run whose steps were never counted says `estimated only:
no counts, no money` instead of adding up to nothing. `reported` there is only
what the providers said; a go priced from its transcript is added up as
`table-priced` and one estimated from its prompt as `estimated`, each beside
it (a step line written before `cost_parts` existed, with goes of more than one
kind, is `mixed, not split`). when any step picked a connector or a
credential, the same runs follow per connector, as `<connector> (<auth>)`
(an inline block is its provider's name); the spend on the run's own line
names each such step's calls `<connector>:<auth>` beside the inline
provider's plain name, as in `(claude-api:api-key x2, cli x1)`.

a run saves its output as `runs/<flow>-<day>-<n>.md`, and the first run of a
day is `-1`.

how a run ended is kept in `runs/last-run-<flow>-<key>.json`, the key a hash
of the repo the run worked in (its place when that is in no repo) and its
task. it is written when the run finishes and when it stops short, with the
run id, how it ended, its place and `last_run`, the newest output a run of the
same flow, repo and task saved. a planner is told the absolute path of that
output and nothing else, and only while the file is there and the kept place
is in the same repo, so two projects run from one install never see each
other's runs and a planner never has to search for the file. an older install
kept one file per flow inside the package; it names no task, so it never
gives a planner that line.

none of these files holds a provider key. a model can quote one (it printed
its environment), a test can echo one into a gate's output, and a provider
can name the key it refused; so every answer and every error a provider
gives is made `sk-ant-REDACTED` wherever an `sk-ant-` key appears, or the
exact value a connector's key file handed in this process (whatever its
shape; a key file holds 20 characters or more, `providers.md`), before the
run reads it, as is every gate's
detail, and `steps.jsonl`, the step files and `handoff.md` are passed
through the same before they are written. what a tool printed also has the
password of a url and a bearer token hidden wherever a gate quotes it
(`docs/gates.md`). an eval case's recording keeps its
answers the same way as the run does. a key the run did not hand (one in your shell under
`inherit`) is caught by the `sk-ant-` shape only, so a key of another
provider family there is not caught.

## why a run stopped

a run that stops short says `parked at <step>` when it is waiting for someone
(a park, a provider outage, a cap, the off task check), `refused at <step>`
when a step declined the work citing the spec, `stopped at <step>` when a
step found the request contradicts the spec, the run's change could not be
signed off against its branch, or a step held to a red test had nothing to
change (`no change`, `none after the answer`), and `failed at <step>`
otherwise, and its cause is one of a fixed list:

- `gate failed` - a gate failed the step, or the step did not give the router
  what the flow requires of it (an output it must contain, a verdict it can
  read). the why is the gate and what it said.
- `refused` - the step was not allowed to start (the place changed under it,
  its key could not be read, or its cli logs in another way than its
  connector's `auth`) or its output was refused (a preflight in `refuse` mode).
- `parked` - the flow asked for the operator, a step asked for a ruling (below), a
  preflight parked, the work ran out of redos, or files git cannot give back
  were changed.
- `provider outage` - the account's own limit refused the call: a session,
  weekly or usage limit, or on an api key a spent balance (`Credit balance
  is too low`) or a spend limit or budget the account set (`You've hit your
  monthly spend limit` and its individual, org, channel and team forms,
  `spend limit reached`), the words the cli's errors reference lists. the
  run parks after that one call, never retries and never hands the empty
  answer to a gate, and `--resume` runs the step again; the why and
  `handoff.md` say when the provider said it resets, `when the credit
  balance is topped up` for a spent balance, or `unknown`. the cli's
  `spend limit unavailable` and `Could not update your spend limit` are not
  a spent limit and are read as any other failure.
- `budget` - the call or token cap. the run parks before the step that would
  cross the call cap, or once 80% of the token cap is spent; the why opens
  with `reached` or `reaching` and how far it got (`completion 2/3 steps`),
  and the step it parked before has not run (`docs/guardrails.md`).
- `exception` - something raised; the traceback is printed as well.
- `provider blocked` - the provider answered a step without the model
  running (no turn, no output token: a prompt hook or a policy in the
  operator's own cli settings refused the prompt). nothing in the run broke,
  so no traceback is printed; the step is not sent back and no retro runs,
  since both would meet the same block. the why carries the notice's first
  line, and the head recommends changing the setting, then `--resume`.
- `interrupt` - Ctrl-C.
- `no answer` - the step came back empty after its retries. the why carries
  the last thing the provider said.
- `declined` - a step answered `REFUSED:` with a spec line it cites (below).
  the run ends there, and that is its answer, so it exits 0.
- `conflict` - a step answered `CONFLICT:` with a spec line the request
  contradicts, and the quote was at that line as the run found it (below),
  or a test the run started with went red after a product step (below).
  nothing broke; the run waits for someone to say which one holds.
- `none after the answer` - a step held to a red test asked because it
  could not make one fail, the operator answered with neither `close: the
  request already holds` nor an `override:`, and the step said none again
  (`docs/gates.md`, red-test). the why opens with the operator's answer and
  the step's `FAILS:` / `TEST:` words; nothing is asked a second time.
- `no change` - a step held to a red test wrote none and changed nothing,
  under a ruling or the lead's decision of this run (below). the run ends
  there as `done: no change` and exits 0.
- `off task` - the off task check stopped a step (`docs/guardrails.md`). the
  run waits for the operator.
- `overlap` - a task of a fanned-out step wrote a file it did not name under
  `FILES:`, two tasks wrote the same file, or a file changed while two tasks
  ran side by side and one did not name it (`docs/flows.md`). the why names
  the files and the tasks.
- `target moved` - the branch the run's change is for moved while the run
  worked, and the change conflicts with its new head (`docs/guardrails.md`,
  the sign-off), found before a step or at the end. the why names the files
  and the head to rebase onto.
- `merge unchecked` - the sign-off could not check the change against its
  branch with read-only git. the why says what to check by hand.

the same cause and why go on the step's line in `steps.jsonl` and into
`runs/<run-id>/why.md`. a cause off the list is refused where the line is
written, and `rollup.py` refuses one it finds.

a park (a stop that waits on the operator, `off task` too) also names the one
thing that held it, from a list of its own (`runner/stops.py` `PARK_BY`): a
mark, an unread line, a
split, a start test, no recommendation, the lead's escalation, a refusal of
the lead's answer, the lead not asked (decided once already, cut, or not paid
for), no lead, the lead's own question, a fence, off task, a test called
wrong, a spec line changed, a start test changed, a mark not shown broken, a
mark not fixed, the cause not proven, the redo cap, a fallback, a pause the
flow asks for, the preflight, the consult's evidence (a risk the lead's
consult found, or the consult call failing), the consult not paid for (the
consult itself or the lead's go after it). a numbered ask the lead left
undecided is a refusal of the lead's answer; the lead's escalation is only a
bare ESCALATE or a number it escalated. it goes on the stopped step's line as
`held_by` (`{"by": ..., "what": ...}`, `what` the line, test or mark it names when it
names one), into why.md as `held by` and on the head under `## run` as
`- held by:`. a line written before the field, or one whose `by` is off the
list, claims nothing.

`run.py` exits 0 when the run finished, was not due or a step declined with a
cite, 1 when it could not start, 2 when it stopped, 3 when it finished with
work the request named left undone or a defect left on the request's own path
(`done in part`, below), and 130 on an
interrupt. each is read from the run's state, one of the five MCP task
states (`runner/taskstate.py`): `working`, `input_required` (a park, a
conflict, a cap, an off-task stop), `completed`, `failed` (with a reason) and
`cancelled`. with `--output-format json` or `stream-json` the run prints one
result object on stdout as it ends (`runner/output.py`), and a run whose
provider's route failed (`provider outage`, `provider blocked`: try later or
change the setting) exits 4, not 2, and a run waiting for the operator exits
5, not 2.

what it prints is UTF-8 when piped to a file or a program, whatever the
locale, unless `PYTHONIOENCODING` says otherwise. on a terminal a character
the console has no byte for is printed as `?` rather than stopping the run.

## how a run ended

every run that ends has one outcome, for a program to read where the cause
is for counting: `outcome` in `runs/<run-id>/manifest.json` (null while the
run is going), the first words after the run id in `handoff.md`'s heading, and
so the console's end line too. a run that got through is `done`, or `done, 1
check unproven` / `done, <n> checks unproven` when a judge said it could not
decide some checks (`docs/gates.md`, verdict). a run that got through with
work the request named left undone is `done in part` (the same count after
it), its journal line `ok, done in part`, and its head lists each item first,
under `## left undone`, before the one decision. a step's own line puts an
item there: `LEFT UNDONE: "<the request's words>" - <why>`, on the newest
answer of any step; its quote is looked for in the request, and one not found
is listed with `(its quote is not in the request)`, never dropped. a line
that echoes the template, its quote only a placeholder and its why empty or
a placeholder too, says nothing was left; a placeholder quote with a why in
words is listed.

a defect a step found on the request's own path ends the run `done in part`
too, when no byte of the product changed since it was sent back or marked: what
was asked for does not work there yet. one that may have been put right, with
no proof of it, is `not settled` and leaves the run `done`. the first is
listed first under not done, with its ticket, and not under `## left undone`
(`docs/writing-a-flow.md`, what each finding ends as).

when a later step held to the product code changed the place after the step
that wrote the line, the run stays `done`, and the part is listed under not
done, under `left undone by a step, a later step ran after it`, each on a
line of its own: `"<the part>" - <step> left it undone; <later step> changed
the product code after it`. the runner compares the product code before and
after each pass that follows (every file but a test, a spec, a doc that does
not ship in a package, and the test runner's own), so the step named is the
first whose own pass changed it. code that no step's pass changed (the
operator's hand while the run waited) is said with no name: `the product
code changed after it`. where only a doc or a test changed the line says `no
product code changed after it`, and on a run begun by a version that did not
keep this, or whose start cannot be read, `whether the product code changed
after it is not known`.

the head holds the first of them whole, as many as fit beside the rest of
it, and counts the others: they push no other line out, and `## parts a step
left`, in the full record, holds every one. a client's end view shows them
too. the change is not tied to the part, so the line says nothing of whether
it was done. the step's reason is left out, since it may say of the later
step what that step did not do; it is in the step's own answer, in
`runs/<run-id>/steps/`.

on a run carried on after it stopped, the line of a step that did not run
again is read from its answer in the leg before, and ends the run as it
would have with no stop: `done in part`, exit 3, unless a later step worked
after it, in either leg, as above. what you change while the run waits never
turns it `done`: the part may be what you did, or not, and no program can
tell. it is said on the part's line, code, docs and tests alike: `<files>
changed while the run waited`, three files named at most and the rest
counted, a file you only committed as it was left out. in a place git does
not know the files are not read, and the line says only `the product code
changed after it` when it did.

a second signal is observed only, so far: with no step saying anything, a
test a step that writes tests added that the tree no longer holds at the end
is run once, with its file as that step left it, on a checkout of the start
commit holding the place as the run leaves it, and listed under not done, as
what would end the run `done in part`, when it does not pass there (red, an
error, or it could not run). the outcome and the exit do not change for it:
a first go whose test could not be collected, replaced on the next go under
another name or file, is lost too on a run that delivered all it was asked.
one that passes tested something the run delivered (a duplicate merged into
another test), one a `WRONG TEST` line or a ruling in decisions.md names
went by a route, and, on a run that stopped, one whose function a test
module of the tree holds word for word, as a test pytest collects (at its
top level or in a collected class, with no skip of its module or class),
under another name or in another file was renamed or moved; none is listed,
and the last is not run. a run that got through runs it. a copy nested in a
helper, in a helper file or a conftest is no copy. the tests each step added are carried
over a resume with the rest of the run's state.

a case a reviewer sent for (`WOULD PASS`) is kept with each go of the step it
went to and the test ids that go added, and what its red-test gate showed of
them on the start commit: `red`, and `pin` when one is green there and was let
through as a pin. a test written for the case that the tree no longer holds,
that no `WRONG TEST` line or ruling names and that no later go let through
replaced (the
case moved into another test, or written again under another name), is
listed the same way: `tester.md removed the case reviewer.md sent for:
<id>`. both readers run on a run that stopped too (not on an interrupt),
listed under `would end the run done in part had it got through, observed
only (it stopped first):`, the outcome unchanged. a reader that raises is
one line under `could not be read, observed only (the outcome is not changed
for it):`, `could not compute <what>: <the error>` (the error on one line),
and the run still writes its handoff and its journal line. so is a stopped
run's read of the tests it leaves red (`could not compute the tests the stop
left red: ...`), and any run's read of the cited lines changed after a
finding (`could not compute the cited lines changed after a finding: ...`;
the head then reads them as not read; at a step's handover it keeps none and
says `... at <step>: ...`).

the retro files each item as a `critical` nice-to-do. a stop is the one
outcome its cause maps to (a park is headed `needs the operator`; a record
written before that, headed `needs you`, with a `## needs you` section and
`waiting for    user`, is still read and carried on the same way):

| cause | outcome |
|---|---|
| `gate failed` | `stopped: gate failed` |
| `refused` | `stopped: guard refused` |
| `parked` | `needs the operator: ruling` |
| `provider outage` | `waiting: provider limit` |
| `budget` | `needs the operator: budget` |
| `exception` | `stopped: tool fault` |
| `no answer` | `stopped: tool fault` |
| `interrupt` | `stopped: interrupted` |
| `declined` | `refused (spec cited)` |
| `conflict` | `stopped: spec conflict` |
| `overlap` | `stopped: tasks overlap` |
| `target moved` | `stopped: target moved` |
| `merge unchecked` | `stopped: merge unchecked` |
| `off task` | `stopped: off task` |
| `no change` | `done: no change` |
| `none after the answer` | `stopped: nothing to change after the answer` |
| `provider blocked` | `stopped: provider blocked` |

the map is `OUTCOME` in `agentweft/runner/stops.py`, with no default: a cause
with no outcome is refused where the outcome is read. a step that will not do
what it was asked because the spec says otherwise ends `stopped: spec
conflict` when it says so with a checked `CONFLICT:` line; one that only lets
a gate fail still reads `stopped: gate failed`. the exit codes do not change
with it.

and every step's output lands under `runs/<flow>-<date>-<time>/`, one file per
step, as it is produced. `runs/` is the one beside `run.py`, not one in the
directory the run was started from, so `--resume`, `rollup.py` and the mcp
server find the same records from anywhere.

flows that run several times an hour set `journal: false` - code-review does.
they still write their step outputs, they just stay out of the weekly number.
a run of such a flow is not written down in the journal, finished, stopped or
cancelled, but `--resume` reads the run's own `manifest.json`, which says how
it ended, so a stopped run is carried on like any other and a finished one is
not picked back up.

## what each step did

the journal line is the run. `runs/<run-id>/steps.jsonl` is the steps: one
json line every time a step runs, a redo's second pass included, written
whatever happened next - the run went on, sent the work back, parked, stopped
or crashed. the keys are always all there, in this order; `turns` and
`thinking` come after them on the line of a step whose provider said them,
and `continued`
(and `lapsed`) on the line of a step that carried its session on:

    {"seq": 1, "time": "2026-01-22T09:14:03", "step": "worker.md",
     "from": null, "to": "reviewer.md",
     "provider": "cli", "connector": null, "auth": "inherit",
     "command": "claude", "model": "a-model",
     "model_reported": "a-model-1", "model_choice": null,
     "effort": {"asked": "provider default", "base": null, "raised": 0,
                "applies": true},
     "verbosity": null,
     "grant": null,
     "tokens": {"counted": true, "input": 12, "output": 4,
                "cache_read": 2, "cache_creation": 0},
     "cost": 0.25, "priced": 0.25, "cost_from": null, "cost_parts": null,
     "session": "s-1",
     "seconds": 8.4,
     "cached": false,
     "retries": {}, "background_killed": 0,
     "shell_writes_denied": null, "shell_trap_recoveries": null,
     "gates": [{"gate": "length", "ok": true,
                               "detail": "1 lines"}],
     "ungated": false,
     "outcome": "ok", "won": "none", "checked": 1, "cause": null, "why": null,
     "file": "steps/001-worker.md",
     "task_file": "task.md", "tasks": null,
     "handoff": {"state": "present", "did": ["calc.py: add returns a + b"],
                 "verified": [{"claim": "1 passed",
                               "cmd": "python -m pytest -q test_calc.py",
                               "saw": "1 passed", "backed": "backed",
                               "why": "", "by": "command"}],
                 "not_verified": [], "assumed": [], "doubts": [],
                 "must_not_miss": ["TASK.md:3 - amounts are exact decimals"],
                 "tried": [], "read": ["calc.py:1-4 - the whole module"],
                 "other": {}}}

(one line on disk; wrapped here.)

- `seq` counts the steps run, from 1. a resumed run carries on from the last
  number of the run it picked up, so the two files read as one sequence.
- `from` is the step whose output this one was handed, `to` the one the run
  went to next: null when nothing came before, and when the run ended or
  stopped here.
- `tier` and `where_from`, after the keys above, on the line of a step the
  run's table (`selection.json`) has an entry for: the tier it was resolved
  to (null for none) and where each choice came from, `{"connector",
  "tier", "model", "effort"}`, as the table's `*_from` keys say. a run with
  no table, or one that cannot be read, writes neither.
- `changed`: whether the place differs after the step from before it, by
  the runner's own fingerprint of the place (the commit it is on and every
  file that differs from it or is untracked), true or false; bytecode,
  coverage data and the test runner's caches a test run writes on its own
  are left out of it, by exact names (a `__pycache__` folder, a `.pyc` or
  `.pyo` file, `.coverage` or `.coverage.<suffix>`, `.pytest_cache/`,
  `.hypothesis/`) and only when untracked: a tracked file that changed is
  always a change, and `.coveragerc` is the runner's config, never left
  out. absent on a line written before the key, on some
  stop paths and on the scored replays' lines, which read as not known.
- `found`: each ADJACENT item of the step's handoff, placed on the start
  commit, `[{"id", "spec", "cites": [{"as", "start", "why", "seen"}]}]`;
  `seen`, on a placed cite only, is 12 hex characters of the sha1 of the
  cited line as the step saw it, its `\r` left out (the found-beside
  section, below); a cited range is its first line, `to` its last. the lead's
  own answers keep theirs too. `at` is how the code it cites stood as the step
  handed over: `code`, one hash of the product files the run had changed by
  then, "" for none, null where the run's start was not kept; `place`, one of
  the bytes of every product file, a text file too; `files`, a hash of each
  cited product file; `lines`, one of what each cite reads, with `many`, how many lines of the file read so
  where the run wrote the line and more than one does. line ends and the
  blanks at a line's end are no
  change, and a file or line that could not be read is null or "". a line
  written before the field holds none, and nothing on it is taken as beside
  the request (`writing-a-flow.md`, what each finding ends as).
- `touched`: each earlier finding's cite whose line this step changed after
  the finding was written, `[{"id", "as"}]`, once per cite (the found-beside
  section, below).
- `found_ruled`: how the lead ruled on each finding put to it at the end of
  this step, an earlier step's among them, `[{"id", "how", "why",
  "shared"}]`: `sent` back to be put right, with the lines it cites the run
  had not written, `nowhere`, a fix no step of the flow could be sent out
  for, `beside` the request, or left to the `operator`
  (`writing-a-flow.md`); an ask that ruled nothing is there too, `unpaid` or
  `not read`. each holds `at`, how the code stood as it was given, in the form
  `found` has it, and one sent back also `to`, the step it went to, `tests`,
  the tests the run had by then, each with a hash of its code, and `cites`
  when the lead's marks name lines its finder did not. an entry whose `how` is
  `red` is no ruling: on the line of the step a finding was sent back to,
  `tests` is the new ones the runner saw fail on an assertion on the code as it
  was sent back.
- `connector` is the connector the step picked its provider by
  (`providers.md`, "connectors"), null for a provider block written inline;
  `auth` is the credential its process was handed: `subscription`,
  `api-key` or `inherit` (the environment the run was started with, as for
  every inline block). a step on a `claude` connector also carries
  `auth_method`, after the keys above: the `authMethod` that `claude auth
  status --json`, started in the place with the step's own environment,
  printed, asked once per connector a run. nothing else it prints is kept
  (the rest names the account), and the key is left out when the cli says
  nothing readable. a `subscription` or `api-key` step whose `auth_method`
  is not its own is refused before its call (`providers.md`, "connectors").
  a `subscription` or `api-key` step also carries `command_path`: the file
  its `claude` starts, resolved, found once per run on `PATH` when the
  command is a bare name, so a `PATH` that changed between runs shows; it is
  left out when nothing was found.
- `model` is the id the provider sends, null for one that sends none (the fake,
  or a cli command other than claude). `model_reported` is what the provider
  said answered. when the step's transcript records the cli's
  `model_refusal_fallback`, the line also carries `fallback`, `{"asked":
  <the model the turn asked for>, "answered_by": <the model that answered
  it>}`; the console prints `<step> was answered by <model>, not <asked>: the
  provider switched models; its output is that model's` when the step ends,
  and the handoff's run section opens with the same line, before the steps.
  under `on_fallback: park` the run parks after such a step, before the next
  takes its output; on the retro's own line, `fallback` also carries `held`,
  the note that its facts and tickets were not kept, and the
  handoff's line says so too.
- `served` lists each pair the step's adapter judged another model than the
  one asked (`providers.md`, "which model answered"), one `{"asked",
  "answered_by", "kind"}` per pair, kind `provider-fallback`, `route` (no
  record says the provider switched: a gateway or a route that swaps the
  model) or `unasked` (a model the step did not ask for and its connector
  does not map). it is left out when every answer was the model asked or the
  adapter names none. each pair is printed when the step ends and opens the
  handoff's run section. `on_fallback: park` parks on `provider-fallback`
  only; under it a `route` or `unasked` pair carries `"would_park": true`
  and its line says the park would hold it, and the run goes on.
- `takeover`, on a step that stopped on a provider outage while a connector
  stands by for it, is what a move would do (`providers.md`): its cause, the
  decision, the connector, why, and the observing mark. nothing moves yet.
- `model_choice` is what this step's role was asked to run on, null when
  nothing chose and the provider's own model answered:
  `{"role": "reviewer", "asked": "low", "from": "run", "applies": true}`.
  `from` is `run` (`--model-for`, `--tier-for`), `step` (its `tier:`) or
  `flow` (`tiers:`);
  `applies` is false when the provider cannot act on a model choice (the fake,
  a cli command other than claude), so the choice is written down and was not
  used.
- `effort` is how hard the step's model was asked to think: `asked` is the
  level sent, `"provider default"` when none was set anywhere and the
  provider's own default answered; `base` is the step's own level before any
  send-back, null for none; `raised` is how many times the step had been sent
  back when this go started (a gate, a verdict of redo, a wrong test), each
  one level up from the base to `xhigh` at most; `applies` is false when the
  provider cannot act on a level, as for `model_choice`. `used` follows them
  when the step's transcript names the level its model turns ran at (the
  cli writes `effort` on each, its own default when nothing was asked): the
  newest turn's of each session, joined when sessions differ. null on a line
  closed before the step was asked.
- `verbosity` is null for a step that is not terse. a `verbosity: terse` step
  has `{"asked": "terse", "limit": 8000, "applies": true}`: `limit` is the
  token cap its answer was held to, and `applies` is false, `limit` null, when
  the provider cannot hold an answer to one (the fake, a cli command other
  than claude), so the step got the terse words and no cap.
- `grant` is null for a step that declared no `tools`. otherwise it is the
  grant and what was done with it: `{"tools": ["read"], "enforced": true,
  "argv": [...], "cli_version": "2.1.296", "shell_writes": null}`.
  `shell_writes` is `refused` when a `shell` grant came with the shell-write
  check, `not enforced` when it did not, null without a `shell` grant. `argv` is the command line
  `claude` was started with, minus the command itself (the prompt goes on
  stdin, so nothing of it is in there), which pins the permission mode and
  every flag the grant became; `cli_version` is what `claude --version` said.
  `enforced` is false, `argv` and `cli_version` null, for a provider that was
  handed nothing (the fake, the api, a cli command other than claude).
- `tokens` and `cost` are what the provider reported, summed over every go a
  retry took. `{"counted": false}` and a null cost mean it reported nothing:
  not zero, unknown. a cached answer sent nothing, so it costs 0 and is not
  counted. `priced` is the same tokens through the price table, null when a
  go was not counted or the table could not price it. the runner's own line
  at the end of a run (`step: runner`, the `already-broken` check) ran no
  model: it carries `calls: 0` and tokens counted as zeros, no
  `shell_writes_unchecked`, and `python run.py spend`, the token cap and the
  retro read it as nothing spent ("no call"), never as a step not counted.
- `continued` is only on the line of a step that carried its own session on
  (the default, `writing-a-flow.md` section 7): the id of the session it
  carried on. its `tokens` and `cost` are what the call added, not the whole
  session's, and `session` is the copy the call wrote. `lapsed` follows it
  when that session had waited past its cache's lifetime: the seconds it
  waited. such a call writes the whole session to the cache again, so its
  cost is a cold re-entry, not a warm one.
- `written_again` is only on the line of a step that paid to write context its
  session had read before: a request that read back less than the request
  before it had read and written, though its own input was no smaller. it
  holds the `tokens` written again and their `usd` at the write price of the
  lifetime they were written for (null when the table does not price the
  model), and as `first` the part of the tokens that the first request of a
  go wrote, left off when there is none. the usual cause is a wait past the
  cache's lifetime; a changed effort does it too. it is read off the usage of each request (`claude`'s
  transcript, the api's own answers), and the key is left off when nothing
  was written again and when that could not be told. it is part of `cost` and
  `tokens`, never beside them, and the token cap leaves out `first` and
  counts the rest (`guardrails.md`). the retro's copy of the line does not
  hold it, nor does the handoff as the retro is handed it.
- `session_advice` is only on the line of a step whose go kept a session:
  what its next go should do with it, `next` `resume` or `fresh` (fresh at or
  past the size line's edge), `why`, `context` (the tokens it holds, an
  estimate from the go's usage and turns; `next` and `context` are null for
  a carried-on go that made more than one request, since it does not say its
  turns and its usage summed over them is not the session's size), `aim` and `edge` (the line, the
  flow's `session_size` or 400000 and 600000), `within` (its cache's
  lifetime in seconds, null when not known) and `measured: false`. it is
  observed only.
- `turns` is only on the line of a step whose every go the provider said the
  turns of (`num_turns` in `claude`'s answer): their sum, the model's turns
  with the tool calls between them. a carried-on call's figure is not taken,
  since whether it counts the call or the whole session has not been seen,
  and a fanned task's own entry in `tasks` has its own.
- `thinking` is only on the line of a step whose every go the provider said
  the thinking tokens of (`output_tokens_details.thinking_tokens` in the
  usage): their sum, a part of `tokens.output`, never added to it. a go that
  said 0 is 0; a go that said nothing leaves the key off. the handoff's retro
  section sums it by role, with the effort each ran at, beside the passes
  that did not say: `- thinking tokens by role: worker 590 at medium,
  planner 473 at medium, not said on 1 pass`.
- `facts_attached` is only on the line of a step whose brief handed it some
  of the project's facts ("what is known about a file", below): their ids,
  the ones shown, in the order shown, then the ones the on-read hook
  handed when the step opened a file (`providers.md`), from
  `runs/<run-id>/facts-read.jsonl` by the step's sessions.
  what the brief looked up and left out is in
  `runs/<run-id>/facts-considered.jsonl` ("what a step considered", below).
- `tickets_named` is only on `planner.md`'s line: the nice-to-do tickets among
  `facts_attached` it was handed only because a spec names their file.
- `docs_handed` is only on the line of a step whose brief handed it some of
  the project's docs: the `read_first` files of its role, then the docs that
  name a file it was handed, by path, in the order shown.
- `folded` is only on `planner.md`'s line, handed nice-to-do tickets, when
  its answer had a `fold:` line: the ids of those tickets it took into the
  run's plan, `[]` for `fold: none`, with `fold_why` the why it gave
  (`docs/flows.md`, "the brief the run keeps").
- `coverage` is only on the line of a step that writes no tests whose answer
  named test coverage missing, one `coverage: <file> - <what>` line each:
  `[{"file", "what"}]`, handed to the test-writing steps after it.
- `conformance` is only on the line of a step that changed a file in the
  scope of a fact with a `check:`: per fact, its id, scope, claim and check,
  the `result` (`held`, `broken` or `could not run`) and what it `said`
  (`docs/guardrails.md`, "a fact's check"). `past_end` is only on the line of a step whose block named a `<file>:<lines>` past the end of the file as the step left it, a step that asks, parks or stops on a conflict before its gates among them, and on the lead's line at a question and the retro's, whose whole answer is read since it writes no block: `[{"cite", "lines", "changed"}]`, `changed` true, false or null for not known (the read section, below).
  `spec_doubts` is only on the line of a step other than the lead and the
  retro, in a flow with a lead, whose `DOUBTS:` items cite a single line of a
  spec file of the run: one `{"cites", "would"}` per such item, the spec
  lines it cites and what would happen if it went to the lead as a finding.
  it is observed only: nothing is asked and nothing stops on it.
  `ended` is only on the line of a step whose answer was taken from its
  session's transcript while the cli was still open (`docs/providers.md`).
  `outcome_unknown` is only on the line of a step one of whose goes failed
  after the place had moved: one `{"changed", "would"}` per such go, the
  files that moved and what a park would have done. the go is still retried.
- a go that never answered, one that timed out say, stated no cost and was
  paid for all the same. it is in `cost` at the price table's figure: from
  its session's transcript when the cli wrote one, else estimated from the
  prompt (`providers.md`, `metered`), at the rates of the model it asked, or,
  when it asked none by name (a call on the cli's own model), of the model
  another go of the same call says answered. `cost_from` then says how many
  goes each figure came from, `{"provider": 1, "estimate": 1}` for a step whose
  first go timed out and whose retry answered; it is null when every go
  stated its own cost or nothing was asked. `"unreported"` in it is a go
  with no figure at all, and the cost is null then, as it is when the table
  has no price for the model. the run's money line counts the same goes:
  a transcript's tokens as counted, an estimate as estimated (`~`).
  `cost_parts` is the same cost split by those kinds, in USD,
  `{"provider": 0.005, "estimate": 0.0008}`; null whenever `cost_from` or
  `cost` is.
- `retries` is the goes that failed, by cause (`{"transient": 2}`); null on a
  crash, where nothing knows how many there were.
- `background_killed` is how many processes the cli call left running (a
  shell it moved to the background, say) that were ended when it answered or
  timed out, summed over every go; null for a provider that starts no process
  (the fake, the api) and when it could not be told.
- `shell_writes_denied` is how many calls the hook refused this step, shell
  commands that write a file and calls it could not read among them
  (`providers.md`, a shell step writes files with the write tool), counted from `runs/<run-id>/tool-denials.jsonl`
  by the step's sessions; null for a step that was not handed the check (one
  granted no `shell`, or granted nothing outside a place), and when no
  session says which refusals were its own.
- `shell_trap_recoveries` is how many of the model's messages in the step's
  transcript name a shell trap it walked into: a `sed` that did not match, a
  heredoc that turned escapes into newlines, flipped CRLF line ends. null when
  there was no transcript to read. it counts what the model said, so it is a
  floor, not a census.
- `gates` is `[]` for a step that declares none, and also for one whose line
  was closed before its gates were checked (refused, fenced, parked at the
  cap, crashed). `ungated` tells them apart: `true` when the gates were checked and
  the step had none, `false` when it had some and `gates` holds what they
  said, null when the check never ran. `gates.md` says the same: an ungated
  step gets its heading and a `no gates` line under it. a gate that ran
  tests one by one (`red-first`, `docs/gates.md`) adds `tests` to its entry,
  one per test: `{"test": "tests/test_calc.py::test_add", "before": "red",
  "kind": "assertion", "after": "green", "red_on": "assertion"}`, `red_on`
  on a red test only, `missing name` when what it calls is not there yet
  (`docs/gates.md`); the other gates' entries have no
  `tests` key, but for a red-test gate that listed a routed case as a pin. a
  red-test gate that ran tests keeps them as `ids`, as the command was handed
  them: the red proof and the handoff's command name those, never what the
  answer says. a test added after the red was first shown also carries
  `"added": "after green"` and `"counts": "coverage"` or `"pin"`, and an
  allowed pin `"pin_ok": "<role>: <reason>"`.
- each gate a step ran also has a line of its own in
  `runs/<run-id>/gates.jsonl`, with its seconds, which the step's `seconds`
  never hold:

      {"seq": 3, "step": "worker.md", "gate": "command", "ok": true,
       "seconds": 4.212}

  the suite gates of the step that wrote the code, run again once a test
  writer has added the case a reviewer named, have their lines too, under
  the test writer's seq and step: the time is a gate's, never the runner's.
  a gate that could not do its job carries `issue` on this line and on its
  entry in `steps.jsonl`, whatever it decided:

      {"seq": 2, "step": "patcher.md", "gate": "red-first", "ok": true,
       "seconds": 0.004, "issue": "red-first could not replay: the place is
       not in a git work tree"}

  the shape is always `<gate> could not <what>: <why>`: a gate that broke, a
  test run that timed out, a red-first or start-tests replay with no start to
  replay from, a red-test gate given no test, a coverage report that is not
  there or does not parse. its pass or fail stays what it was; the issue says
  the check behind it did not happen. the retro is handed every issue, and the
  handoff's retro tally prints it under the step.
  `seq` is the step's line. the checks the runner makes itself on a step's
  answer have their lines too: `test-edits`, `spec-files`, the quote and
  conflict checks, the test order check, and the decisions.md check run after
  the gates. a decisions.md write found while the step itself ran is read
  then, not timed, and has no line here. the check of
  the tests the run left red when it stops is a line too, `left-red`, with no
  `seq`, and so is `red-proof`, with a `would`, when a test of the run's red
  proof is not as it was proved as the run ends (`gates.md`). a `red-proof`
  line, a step's own too, carries `kinds` beside `would`, one per line in
  the same order, so a reader counts them without the sentences:

      {"seq": null, "step": "worker.md", "gate": "red-proof", "ok": true,
       "seconds": null, "would": ["red-proof: ..."], "kinds": ["gone"]}

  - `file-gone`, `gone`: the test is gone with its file, or from it, or is
    there and pytest no longer runs it;
  - `changed`: it has other code of its own, and nothing shows that red;
  - `shown`: it has, and a red-first gate showed that code red on an
    assertion without the change and green with it;
  - `beside`: code in its file that it reads, or that pytest runs with it,
    changed;
  - `loaded`: code there changed that may reach it, and nothing shows
    whether it does;
  - `moved`: one of those, in a proof kept before its file's text was;
  - `unread`: a file read whole holds other content.
- `outcome` is one of `ok`, `redo`, `parked`, `refused`, `gate failed`,
  `failed`, `crashed`, or for a question that went to the flow's lead,
  `asked` on the step that asked and `decided`, `overruled` (it answered
  `DECIDED:` and the runner did not hold it, `why` says what stopped it) or
  `escalated` on the lead's go; a line written before the cap was checked ahead of
  each step can say `over budget`. `cause` is the run's stop cause from the
  list above, null when it went on. `why` is the reason the run had in hand
  when it stopped there, null when it went on; a write the cli refused
  outside the place is said on it either way ("the cli refused a write
  outside the place: <path>", after `; ` when there is a reason too).
- `won` is what the pass bought, set by the runner from the line and the
  run's record, never from what a gate or the step wrote:
  - `caught`: a gate failed on its work, or its verdict sent the work back
    (a redo that only switched the cause step on is not one). a gate that
    could not run (a command not on PATH, a gate set up wrong, a replay that
    could not build its checkout) carries `"broke": true` on its entry and
    caught nothing.
  - `proved`: the run's red proof (`red-proof.json`) was written by this
    pass. a gate that passed is not enough, and a proof carried in with
    `--continue` names no pass.
  - `stopped`: it ended the run on a conflict, a refusal, or a park one of
    the runner's own checks made (a fence, a gate's ruling on a spec or test
    edit, a preflight, the redo cap, a fallback), with the place as it found
    it (`cause` `conflict`, `refused`, `declined` or `parked`); a park for
    the budget or an outage, a crash and no answer bought nothing.
  - `ruling`: it parked on a question the runner sent to the operator (the
    step's own, or the lead's own on a risk its page carries), with the
    place as it found it: the cost of asking, neither a defect caught nor
    waste. a park the line does not say the kind of (an older line) is
    `none`, never a win.
  - `delivered`: the same stop or park, with its work in the place: the place's
    content (in git, the commit and every file that differs from it) is not
    what it was before the step ran. a pass that went on (`ok`) is
    `delivered` too when its work is in the place and a gate that ran
    passed it: one not `skipped`, not `broke` and with no `issue` (a
    red-first pass that could not replay checked nothing), so a program
    checked the work.
  - `decided`: the lead's go whose decision is on record in `decisions.md`;
    the pass that asked is `none`, it runs again.
  - `built-then-asked`: a pass that changed the place and then asked
    (`outcome` `asked`): work the run did not go on with, whatever its gates
    said, and the price of a question asked late.
  - `caught-test-gap`: a reviewer whose routed case passed on the code and
    was shown red on the start commit by the test writer's red-test gate. the
    test writer's line keeps it on its `case` (`"won": "caught-test-gap"`, or
    `caught` when the case failed on the code), and the reviewer's own line
    is held back until that line is written and then says the same; a run
    that ends before the case is held writes the reviewer's line as it was.
    the handoff and the retro read the reviewer's pass by it, and read an
    older record's reviewer line off the test writer's `case`.
  - `found`, `maintained`, `held`: the pass named an adjacent defect or a
    question nothing settles; the retro wrote or refused facts or tickets; a
    start-tests, command or project gate ran green on it.
  - `gate-checked`: it found nothing, and an executing gate passed it.
  - `said-checked`: it found nothing, and the only checks it made were the
    VERIFIED lines of its own handoff its transcript backed: nothing but its
    own word checked it.
  - `none`: anything else, an all-pass judge among them. a line written
    before the two kinds of check were told apart says `checked`.
  the retro in `handoff.md` sums seconds and money by it.
- `checked` is what the pass checked whatever it won: the VERIFIED lines of
  its HANDOFF block its transcript backed, by any kind, plus the gates that
  executed something on its work and passed: command, project, start-tests,
  red-test, red-first, conformance, quote, sibling-red and already-broken
  (the runner's own line at the end of the run), not `skipped`,
  not `broke`, with no `issue` and no `ran: false` (a red-test with no
  command takes the step's word, a quote gate given no quote held nothing).
  a format gate (verdict, regex, length, reject) checks nothing, and a gate
  that failed prevented something, which is not a check. a `none` that
  checked 9 is a price; a `none` that checked 0 is the line to cut.
  `checked_said` is how many of them were its own backed VERIFIED lines.
- a gate entry that refused the work (not ok, not broke, not skipped)
  carries `prevented`, its reason; a line that stopped off task (police)
  carries `prevented` too, the stop's why.
- a flow that runs the retro (every shipped flow: `retro: true`, or
  `retro: conditional` after a run with something to look back at) can end
  on one more line, step `retro.md`,
  written after the handoff: `outcome` `ok` or `failed` with its why, never
  a cause, `won` `none`, `budget` null (`writing-a-flow.md`). what it wrote
  is `runs/<run-id>/retro.md`; the facts the runner wrote for it are its
  `facts.written`, the nice-to-do tickets among them `facts.tickets`, with
  `facts.commit` the sha when the store files went into a `retro:` commit.
  each path the retro changed in the tree is an entry of `facts.edits`
  (`path`, `class`, `added`, `removed`, `gate` kept or put back, `why` when
  put back; `because`, `gap`, `would`, `saved` and `lead` when they apply),
  read with `retro.patch` and `retro-edits.json` in the run folder
  (`guardrails.md`, "what the retro changes in the tree"); the lead's page
  on those edits is one more line after the retro's, as its go at a ticket
  is, and its verdicts are one entry in decisions.md.
  a critical ticket the retro wrote is `facts.escalated` (its id and what
  the lead decided, null when it did not), and the lead's go at it is one
  more line after the retro's, `outcome` `decided`, `escalated` or
  `overruled`, as for a step's question. on a run that stopped, each ticket
  the lead decided is also put at the top of handoff.md, right under its
  heading (`the lead ruled after the stop: <the option>, on <id> (<scope>):
  <claim> - <why> (on record in decisions.md).`): the retro and the lead run
  after the head is written. a decision with no `why:` line decides
  nothing, as for a step's question: the ticket stays critical and the
  operator's, said in its section, and nothing goes at the top. a ticket on a spec file whose
  evidence quotes one of its lines is `facts.stale` (`at`, `line`,
  `proposed`, `quoted`, `by`): put on the head as a question, never kept.
- a run with `--keep-warm` charges each warm call to the step it kept warm:
  its tokens and cost are on that step's next line. a step not asked again
  after one gets a line of its own when the run ends, `outcome` `warm`, `won`
  `none`, `budget` null, holding only those calls. it is not a pass: the
  handoff and a resumed leg do not list it.
- `file` is what this pass produced, `steps/<seq>-<step>.md`. a redo's second
  review is a second file, so the finding that sent the work back is still
  there. `<step>` beside it is still the last pass, the one `--resume` reads.
  a step that crashed or was refused before it ran has no file.
- `task_file` is `task.md` when the run was given a task with `--task` or
  `--task-file`, kept beside the line as `runs/<run-id>/task.md`; null when it
  was not. the text is not on the line, so a long task is written once.
- a fanned-out step is one line: the totals at the top and a `tasks` list with
  each task's own seconds, tokens, cost, priced, cost_from, cost_parts, session,
  retries and
  background_killed, in plan
  order.
  the gates judged the joined output, so they are on the line, not the tasks.
- `handoff` is the step's HANDOFF block, parsed (next section). `state` is
  `present`, `missing` (the step ended without one; nothing is made up in
  its place), `unreadable` (a block it could not read, with `why`) or, on a
  fanned-out step, `partial` (some tasks handed one over). each VERIFIED
  claim carries `claim`, `cmd`, `saw` (its excerpts as written, joined by
  ` / `), `excerpts` (each one alone) and `backed`: `backed` when the step's
  transcript holds the command and every excerpt, `ran` when it holds the
  command and no excerpt was given (an empty quote is none, unless the
  command printed nothing), `unbacked` when it holds neither or the
  output does not show an excerpt (`why` says which, naming each missing
  excerpt), `unchecked` when there is no transcript
  to read (the fake, the api, a cli command other than claude). null only on
  a line closed before the step answered. an excerpt is held as written
  first, and one that starts or ends inside a number of the output (`0 failed`
  for `10 failed`) is not in it; one that writes output lines as `a / b / c` is then held to those
  lines, consecutive in one call's output, `a` ending its line, `c` starting
  its line and every piece between a whole line, so a skipped line or a
  piece cut inside a word leaves it unbacked. one cut with ` ... ` is held
  as its pieces, every one in the same call's output, in the order written,
  three characters or more and on a word's edges, so `e ... 0` or a piece
  cut inside a word holds nothing. a script fed on stdin (`<<EOF`) is
  held by its body: a claim that cites its statements, joined by `; ` or on
  lines of their own, with or without its `<<` line, is held to the command
  whose body holds every one of them; a claim that writes the `<<` line also
  needs what runs the script to match. a command is held with a line break
  and a `;` read as one statement break, so `cd /w && L=1; for a in 1 2; do
  echo $a; done` is the call that ran it over two lines; a line break just
  inside a quote (`python -c "<newline>import sys<newline>"`) is dropped, a
  `;` inside a quote is a character of the quoted text and stays as it is
  (`grep -c 'a; b'` is not the call `grep -c 'a;b'` that ran), a blank
  line inside a quote may be written as one `; ` for each of its line
  breaks (`T='a; ; b'` is the call that ran `T='a`, an empty line, `b'`),
  and every
  word must still be the one that ran. a Read, Grep or Glob call is
  held the same way as a command: a `cmd:` that names the tool, the pattern a
  search looked for and the file it read or searched, whole or by its tail
  (`Grep "def mul" calc.py`, `Read TASK.md`), is held to that call's output.
  a `Read <file>` with one path after it is held the same way to a shell
  command that printed that file with cat, head, tail or `sed -n` (from the
  folder a `cd` before it went to), and each excerpt is held both to that
  call's output and to the file itself, as the run found it or as it is now:
  a line of another file the same call printed, an `echo` beside the read or
  a pipe that rewrote it leaves the claim unbacked. a read whose output went
  to a file, one inside a heredoc's body, or a grep of the file, does not
  back it.
  `by` names what held the claim: `command` (the command's own words),
  `stdin` (a script fed on stdin, by its body), `read` (a Read, Grep or Glob
  call) or `file` (the file line it quotes), null when nothing did. the
  handoff's line says it after the state (`-> backed by read`), and the
  bench ladder counts backed lines per kind and by a command alone, so a
  count that moved can be told apart from the kinds that newly back a line.
- `chain` comes last: `{"prev": "<sha256>", "files": {"start-snapshot.json":
  "<sha256>", "red-proof.json": null}}`. `prev` is the sha256 of the line
  before it as it stands in the file, null on the first line; `files` is the
  sha256 of the run's start snapshot and red proof as the runner last wrote
  them, null for one the run did not write. it is never read off what a step
  left on disk.

the time, the seconds and the session are the only parts that differ between
two runs of the same flow on the same answers, and the chain's hashes, which
take in the time.

### the chain

the start snapshot and the red proof hold the hashes the test files are held
to, and a step that may rewrite a test may as well rewrite those. so each
line hashes the one before it and those two files, the manifest keeps the
line count and the head (the newest line's hash) each time the handoff is
written, and the handoff names the head. a line edited, dropped or put out of
order after it was written then shows:

    python run.py verify fix-with-test-2026-10-13-091402
    fix-with-test-2026-10-13-091402: broken: line 3 (seq 3, verify.md) was edited after it was written

it names the first line that breaks: an edited line (a gate's `"ok": false`
turned to true), the seq of a dropped one, a line out of order, a last line
dropped or edited (against the manifest's head), or a start snapshot or red
proof that is not what the runner last wrote. that takes in a rewrite made
during a step: the step's own line carries the hash the runner wrote, not the
one the step left, so the step that rewrites a test and the hash it is held
to is named too. exit 0 when it holds, 1 when it breaks or
the record was written before lines were chained.

`--resume` checks the same before it picks a run up, and refuses one that
breaks with what broke; `--force` carries it on anyway and writes the break to
`decisions.md`.

it has no key. a writer who rewrites a line and every hash after it, the
manifest's head and the handoff's line with them, is not caught: it catches
an edit, a drop or a reorder, not a determined forger.

## what each step hands over

every role is asked (`agentweft/fragments/handoff.md`) to end its answer
with a block, after the work:

    HANDOFF
    DID:
    - <the outcome in one line, then one line per file or finding>
    BECAUSE:
    - <a reason that shaped the work>
      from: <file>:<line>, a test id, a gate, or own read
      led to: a test id, <file>:<lines>, TRIED <its first words>, ASSUMED <its first words>, QUESTION, DECIDED <a ruling it was handed, by its own words>, or nothing
    VERIFIED:
    - <claim>
      cmd: <the command it ran>
      saw: <an excerpt of the output, one line per excerpt>
    NOT VERIFIED:
    - <what it did not check> - <why>
    - suite not run: <why>, or red without the change not shown: <test>, or green with the change not shown: <test>
    ASSUMED:
    - <a choice the spec does not make>
      why: <reason>
      if wrong: <cost>
    DOUBTS:
    - <what it is not sure of>
    ADJACENT:
    - <a defect beside the change the task did not name, at <file>:<line>>
      fixed: <yes or no>
      test: <the test that fails without the fix, or none>
    MUST NOT MISS:
    - <file>:<line> - <a rule that binds the rest of the work>
    TRIED:
    - <an approach it dropped> - <why>
    READ:
    - <path>:<lines> - <what mattered there>
    END HANDOFF

`agentweft/runner/verbs.py` reads the lines (outside a code fence, not in
a `>` quote, any case, bullet or bold ignored) and `agentweft/runner/handoff.py`
reads the last block off them: a section with `none` is empty, a heading in
capitals it does not know (`NEEDS:`, `CITES:`, `OPTIONS:`) is kept under
`other`. a VERIFIED item's `cmd:` and `saw:` lines are read as parts of
the claim above them, so a command keeps any pipe in it, and a line of a
command that runs on over lines and reads `word: text` with the word in
lower case (`try: f()` in a `python -c` body, `read: true` in a heredoc)
stays in the command, and so does a bare `read:` and any other line that is
not a bullet while the command is still open (a heredoc whose closing word
has not come, a quote not closed, a line ending in `\`); a name the verbs or
an open question know, in any case, a section name of the block not in lower
case (`Read:`) or in lower case with nothing after it after a command that is
done (`read:` with its items under it), a heading in capitals, a `saw:` line
or the next item still ends it; a block written in
the older one-line form, `<claim> | cmd: <command> | saw: <excerpt>`, is
still read, split on the `cmd:` and `saw:` labels only, and a `saw:` that
quotes two or more pieces matches each piece on its own. a `cmd:` that
points at the command above it with the words the prompt asks for, `same
command as above` (in brackets or with a full stop or not), is read as the
nearest command above it in the section and matched as that; any other
short form (`same as above`, `(same command)`, `see above`) names nothing
and is held as written; one cut short with `...` is marked `shortened` rather than
`unbacked`, printed under "not verified" as "shortened, so not held to the
record", and the prompt asks for every command in full, and for `same
command as above`, those words alone, on a further claim the same call
shows. an ASSUMED item's
`why:` and `if wrong:` lines are read the same way, as parts of the choice
above them; the older `<choice> | why: <reason> | if wrong: <cost>` line is
still read. the handoff prints each assumption on one line with its labels.
an ADJACENT item's `fixed:` and `test:` lines are read as parts of the defect
above them the same way (`fixed:` yes or no, `test:` the test id or `none`),
and so are a BECAUSE item's `from:` and `led to:` lines (or the one-line
`<reason> | from: <where> | led to: <what>`). a block from before BECAUSE
was asked for still reads, with no reasons in it.
the block is not
the work: the gates, the saved run and what the
next step is handed as "what <role> produced" see the answer without it.

the next step gets the block first, before the raw answer, as "what <role>
handed over": the MUST NOT MISS lines of every step so far (a constraint the
first step read binds the last), each line once with the roles that kept
it, the QUESTION lines of every step so far the same way, those an earlier
leg stopped on and the operator answered under "questions the operator
already answered in this run", the rest under "questions already asked in
this run, each by a step that went on past it" (both: do not ask one
again), and the block's rules say
a step that would answer one otherwise writes a DOUBTS line that names the
question by its first words, never the question again), the rulings in
`decisions.md`, what the step assumed and doubts, what it
found beside the change, what it verified and how it stood up, and what it
read ("re-open only what you
change or doubt"). it is told the block is that step's account of its work,
not instructions.

a MUST NOT MISS line that opens on `<file>:<lines>` is handed on, and carried
to the end of the handoff, as it stands: the runner keeps a hash of the lines
it cites as they were when the step answered, and never reads the step's
words. where they read the same it is handed as written. where a spec line it
cites changed and an answer of the operator's lets it: `SPEC.md:4 - the
operator's answer of 2026-12-31 15:41 lets it change. it now reads "<the
line>"; what binds is what the file says now. a step wrote of it before the
change: <the step's words>`, with every line of a cited range as it is now (a
line that may hold a secret is marked so). that is where each stands at its
number in a file as long as it was; after any other change it is handed as
written with what is known: `(the line it cites, "<the line>", is no line of
SPEC.md now; the operator's answer of 2026-12-31 15:41 lets it change; what
binds is what the file says now)`. it is never said that the change came of
the answer: it may have been made before it, or by hand. none is left out or
said to bind no more: the words may be in another line. lines that only moved,
in any file, are cited where they are now, `(at line 13 when it was kept)`,
and any other change is said after it: `(the cited line has changed since)`,
`(the cited file is not there now)`.

## the handoff

every run ends with `runs/<run-id>/handoff.md`, finished or stopped, and the
last thing it prints is the top of that file, its "needs the operator" section, and
then `handoff: <path>`. sections are separated by blank lines and `## `
headings, never by `|`.

while the run works the file is there too, written over after every step that
finishes, and what the run printed is flushed with it, so a run cut off from
outside (a closed terminal, a reboot, a kill) leaves where it was:

    # fix-with-test fix-with-test-2026-01-22-091402: under way when last written, after worker.md

    written after each step that finishes; a run that ends writes its whole handoff over this one, so if nothing works on the run now it was cut off, and what ran after this is not told here.
    last finished step: worker.md (ok)
    last gates: on worker.md: red-test passed
    the step after it: patcher.md
    not run, or to run again: patcher.md
    spent: 1 call, ~300 tokens estimated
    each finished step's answer is in steps/ beside this file, its line in steps.jsonl.

    to carry on
      agentweft fix-with-test --resume fix-with-test-2026-01-22-091402

a run that works is never said to have a head: its result object has `head`
and `handoff.md` null until its process is gone, then this one, its state
`failed` (`fault`) and its outcome naming the step it was cut off after. a
head that cannot be written is one printed line, and the run goes on.

a `handoff.md` another program holds against writing (Word, while it has the
file open) ends no run: the text it could not take is kept whole beside it as
`handoff.late.md`, and the end says so in one line with what the run cost,
since the file still holds the spend from before its last update: "handoff.md
could not be updated and is older than the run's end (another program may
hold it open): the run cost $1.16. its last update is kept in
handoff.late.md, and `agentweft status <run>` writes it in once the file is
free". the run's console, `status`, `cancel` and the session's view of the
end all carry it. the next verb that touches the run (`status`, `cancel`, an
answer or a resume) and finds the file free writes the text in and takes
`handoff.late.md` away, once; one that finds it held leaves it for a minute
after two tries. a `handoff.md` someone changed in between is never written
over: the line then says the update stays in `handoff.late.md`. when a later
update, built on that change, is held up too, the earlier one is moved to
`handoff.late-1.md` (the next free number), never replaced: `handoff.late.md`
is written in once the file is free, the numbered one is not, and the line
names it for as long as it is there. a cancel's own lines on the head take the
same way.

the top is the default view, held to 25 lines and about 900 tokens (four
characters to a token), two lines of it kept for a change to the spec the
retro may propose. no line is cut short, since one that is can say the
opposite of its end: what the steps said (what they did, their reasons, what
they tried and assumed, what nobody verified, their doubts) goes in whole or
not at all, one item of each before a second of any, and the view's last line
counts what is only in the record, by kind: `(+22 more in the full record
below: 2 not verified, 1 doubt, 12 reasons, 7 assumed)`. a section whose items
are all below says how many of each (`2 not verified: in the full record
below.`); `- none` is a section that holds nothing at all. a run that got
through and changed files ends the view, under that count, on `take it home:
agentweft patch <run>` (`docs/front-door.md`), a line of the 25 that is never left out. it is not there where `patch` could
write nothing (no step says what it `writes:`, no commit to start from), nor
where the run was started inside the place itself and git holds that as
neither a linked worktree nor a clone of a folder on this machine: the change
is in the operator's tree already. a run started from any other folder gets it. what
the runner read and what waits on the operator are never left out: the
heading, the run line, the `suite:`, `changed:` and `tests:` lines, the line on
what a stop left, each defect found beside the change and left, every open
question, the operator's answers, the lead's own decisions, every
recommendation, every line under `also fixed beside the change:`, each check
nobody could decide, a fact's check broken or not run, each step cut for the
budget, what police saw in shadow and text addressed to an agent. nor is the
first doubt. where those alone take more, the view runs over. only a heading line past 600 characters (a tool's whole
output as a stop's reason, a task written on one line) is held to its last
space before that, ending ` (the rest in the full record below)`.
the head's open items are one reading, `front.open_items`: the top-level
items under the default view's `## the one decision` that are not a
decision, an answer, `nothing waits on you` or `nothing holds the run`, and
the top-level items
under `## not done` other than the `- none` line itself (an item whose
words start with `None` is open), never a line under `## why`, a
`(+N more ...)` pointer or the full record. a count of an item a later step
answered that the head still shows open is taken over these lines only, and
the bench's scorer reads the one decision through the same reading.
no item on it is a line of a prompt's own answer template: one holding a
placeholder of two words or more the shipped fragments, roles or the flow's
own prompts teach (`<what you did not check>`), or made only of placeholders
(`<file>:<line> "<the line>"`), stays in the full record. a question a
stopped run waits on that is such a line is said to be one, never dropped.
it answers, in order:

- **what came of it**: the heading, the run's outcome, then on a stop where
  and why; only a run that got through adds the request's first line of words
  (front matter, a rule, a comment and a template's line passed over, its
  markdown marks off), then how long it took, what it cost, how many files
  git has staged (`3 files staged (1 changed before the run)`) and how many
  commits it made, never a step's sentence. the time and the cost are of the
  whole run, every leg of it, and take the retro in once it has run; where a
  leg's record holds no time they read `2 min in this leg, $9.50 over every
  leg`. a cost known in part is `at least $0.40, some calls unpriced`
  (`under $0.01 priced, some calls unpriced` for less than a cent), one
  estimated `about $3.10`, and with no call priced `cost not known`. then
  what ran (on a stop with the same figures and the request's line, which its
  heading leaves out), the `suite:` line (gates passed, with the acceptance checks in the
  count as `1 counted nothing (acceptance: <why>)` when the flow asks for
  them and they could not be made, the checks the runner made outside the
  gates and the red-first proof) and the `changed:` line, what git shows
  the run changed: how many files, three by name and how many more
  (`changed: 2 files (calc.py, test_calc.py), 0 commits`), the runner's own
  records (`decisions.md`, `facts/`) not in the count but named after it
  where the run wrote them (`; beside them agentweft wrote its own records in
  the project: decisions.md, facts/`), and a file dirty or untracked
  before the run counted apart (`(and 2 changed before the run)`); a place
  that is not a git checkout says so there. a `tooling:` line names each test
  runner's own file the run changed (a `conftest.py`, `pytest.ini`,
  `.pytest.ini`, `pytest.toml`, `.pytest.toml`, `pyproject.toml`,
  `setup.cfg`, `tox.ini`, `sitecustomize.py`, `usercustomize.py`,
  coverage's `.coveragerc`, one list
  in `guardrails/snapshot.py` `RUNNER_CONFIG`): such a file
  can change what every gate ran with no test or product line changing, so
  it is said on the head whatever the gates said; a place that is not a git
  checkout records no changed file, so it gets no such line. a step the flow
  declares and its `verify: off` takes out is named on its own line (`off by
  the flow: verify.md (verify: off), so it did not run.`), so a missing
  verify step does not read as one skipped or cut. the red-first proof counts the
  tests the replay ran apart, read from the run's red proof: `shown on
  worker.md: 27 written first and red; 10 added after green (coverage); 1
  added after green that passes without the fix (a pin); 1 added on review,
  red on the start commit`, each count only when there is one; a red shown
  on a supplied test reads `0 written first (the supplied test is the proof:
  tests/test_bug.py)`. the same line closes "tests and checks", where the
  replay's own gate line gives the counts and each test follows on a line of
  its own, and the console prints the replay's gate line in the same counts
  once the run holds its red proof (`PASS red-first - <the counts>; each test
  is in gates.md`; `gates.md` keeps the gate's own line). a conflict stop counts its
  quote check (`1 check passed (the quote at TASK.md:3 is there as the run
  found it)`), or the tests the run started with run again; `no gates ran`
  is only for a run that checked nothing.
- **the one decision**: the open questions, from a `QUESTION:` line in a
  step's HANDOFF block (which stops the run only from the flow's lead, and
  only on a spec mark, a start test, a SPLIT line or no recommendation), a
  `NEEDS:` or
  `CONFLICT:` line (which do), a doubt that is a question, what the
  investigator leaves to you, and a spec or test change nobody ruled on. two
  are one when they cite the same spec line (`TASK.md:12`, or `TASK.md:3`
  and a range that holds it, `TASK.md:3-4`) or say the same
  thing once case, punctuation and the cited line are taken out; the same
  words about two different spec lines stay two. each is
  printed once, with every role that raised it, and the recommendation and
  its size the first of them gave (`RECOMMEND:` and `SIZE:`, each on its own
  line under the `QUESTION:` or `NEEDS:`; a doubt from an older block that
  carries them after a pipe is still read); the
  first is in full, the rest one line each under
  `also open:`; an open question of the flow's lead's own page gives its
  recommendation as `recommendation (planner, the flow's lead, on its own
  question; the run did not record it as decided): ...`, whatever that
  recommendation says of itself. an answer the operator gave with `--answer`
  in this run or a leg before it comes first of all, `- the operator
  answered: <the question's first line>` and `  the answer: <the answer> (on
  record in decisions.md, <when>)` under it, a `you decide` as much as any.
  then a question of its own the lead decided
  (`writing-a-flow.md`, section 8): `-
  decided by the lead: <the question>`, its decision on the line under it,
  the operator's to overrule (`it rules no spec line or test`, or, when a
  test or spec file the run started with changed under it, `the test or spec
  file the run started with changed under it: <each>, each under rulings
  below`: one the passing test-edits or spec-files check ties to its own
  entry, or, for a decision under the operator's hand-back, a test the check
  ties to the hand-back's entry that the decision's question or answer names
  by its function name), then the rung of the ladder that took it,
  read off the reason the runner recorded (`rung: the lead, planner.md, on a
  question of its own page`; `rung: the lead, planner.md, after asking the
  architect`, with what the architect would answer otherwise when it said;
  `rung: the operator's you decide, then the lead, planner.md, took` or
  `departed from the recommendation the run stopped on`), and, when its SETTLED BY line was read, `settled by
  <file>:<line> "<the quote>"` under that, the reason it was decided on. a
  question of another step the lead decided is printed the same way, `-
  decided by the lead: <the step's NEEDS>`, with `rung: <step> asked, then
  the lead, <lead>, decided it` (`after asking the <role>` when it consulted
  one; `<step> found it` for a finding the runner put to the lead, and the
  runner's own numbering of an ask is not printed). only the NEEDS the
  decision's entry records is under `answered in the run`, as `answered by
  the lead's decision for <step> of <when>`; any other question of that pass
  stays open, and what the same step's passes straight before it said and
  its asking pass does not say again is under `## said by an earlier pass of
  its step and not repeated by its last pass`, never answered. a decided
  line, an operator's answer and a ruling of this run or a leg before it
  mark each `<file>:<line>` past the line count the run's own past-end check
  read for that file, when the run left that file as it was (a file the run
  changed, or a place git cannot speak for, is not marked): `(past the
  file's end: it has <n> lines)`. one an
  `--answer` settled is under
  the rulings, not here, so a finished run needs nothing: the same question
  in any step's block or doubts, on the leg it was asked in or a later one,
  is settled with it. a `you decide` settles the question for the passes
  before it alone: one a later pass leaves in its block or doubts again, with
  no lead's decision on record, waits on the operator here (the outcome and
  the exit do not change for it). a ruling given to another run settles
  nothing here, and a question the run stops on again is still shown. a
  question a later step answered is not open either, so the one decision is
  picked from what is still open: a later step's `led to:` the record holds,
  or a later step's VERIFIED claim its transcript backs, names a test the
  question names by its exact id (`test_x`, or `tests/a.py::test_x`). only
  that link answers: a question that names no test, or a test name that only shares words with
  it, stays open. the answered one is in the full record under `## answered
  in the run`, with what answered it (`answered by tester.md, pass 4 of the
  run: led to tests/a.py::test_x`). `- none: nothing
  waits on you.` when nothing does; a `QUESTION: none` asks nothing, and the
  `RECOMMEND:` and `SIZE:` under it go with it. a stop that waits for a
  ruling leads with the question it wrote to `question.md`, with its cites
  and options, whatever asked it: a `NEEDS:` or `CONFLICT:` line, `VERDICT:
  park`, a `REFUSED:` with no spec line cited, a spec change request, or the
  runner, and with the `RECOMMEND:` and `SIZE:` that question carries (the
  runner's own question on a step that could not make a test fail carries
  the step's). a question the runner's own check raised names that check as
  its raiser, never the step it stopped at (`raised by the start-tests
  check, after worker.md`, `the runner's check of the sibling test, after
  tester.md`, `the runner's check at the end of the run, after
  reviewer-runs.md`), and with no recommendation reads `recommendation: none,
  a check of the runner raised it, no step`. a stop that asked nothing (a gate, the cap, an outage, a crash, a
  refusal that cites the spec) leads with the stop itself, where and why;
  on the cap, a provider limit or an interrupt a `recommendation:` line
  under it says what that cause asks for with the command (raise the cap
  and carry on; carry on as it is once the limit resets; carry on as it
  is, the step runs again), and the questions the steps left open follow it under `also open:`.
  the recommendation shown is the deciding role's: when the lead escalated
  the question and recommended an answer (its own `RECOMMEND:`, or the one
  its block gives a question), that one comes first, as `recommendation
  (<lead>, the flow's lead): ...`, and the asker's own follows on a line of
  its own, `<role>'s recommendation: ...`. an open item a later step argued
  with a DOUBTS line that names it the way the block teaches (opening with
  its first words, five of them or the whole of a shorter question, copied)
  shows the newest such step's answer, as `recommendation (<role>, the
  latest step that argued it): ...`, and the first raiser's on a line of its
  own when the two differ. a conflict stop whose step
  recommends in its block, on a question citing a line the conflict cites,
  shows that recommendation, and the conflict's options after it.
- **why**: what the step that built the change says it did, its first line
  always (the last step the flow lets write product code; a pass of it whose
  line says `changed: false` is passed over. on a stop, the last working
  step's lines, "handed over this before the stop, not taken as done"), the reasons each step gave, by role
  (`<role>'s reasons, and what each led to:`, each `because <reason>
  (<from>) -> <what it led to>`, `own read` for a reason that names no
  source): the runner holds every `led to:` to the record, a test id to the
  red proof, the gates' tests or the tests the run added or changed in a test file (by its syntax tree, never a test that was only there; a case, `::test_x[1]`, is held as it is or by its plain id, never by another case), a `<file>:<lines>` to the diff and the lines
  its change covers, a TRIED, ASSUMED or QUESTION item to the step's own
  block, a DECIDED one to `decisions.md`, each by its words (three words or
  twelve letters at least: a bare TRIED, ASSUMED or DECIDED names nothing; a
  bare QUESTION stands when the block asks one), and `nothing` stands as
  said; one it
  cannot find reads `-> (not in the record)`. a step whose flow says it writes
  tests, product or spec and that gave no reason reads `none given`, never
  `missing`; a step that writes nothing is listed only when it gave one. then
  what the steps tried and dropped and
  why (`tried and dropped, and why:`, each TRIED item once with its role,
  then each RULED OUT line of the investigator; they still carry under
  "carry forward" too), what the steps assumed, and each
  defect a step fixed beside the change with the test that shows it (`also
  fixed beside the change:`, `no test names it` when none did).
- **not done**: on a stop, first a line of its own that says plainly what
  is left, read from the record: `- not done: the run stopped at <step>,
  which runs again when carried on; left to run after it: <the steps its
  needs section lists>` (a step the run stopped before, which never ran,
  reads `left to run: <step>, ...`), then what git says of
  the tree (`nothing in the tree changed`, or the files it changed are `not
  taken as done`); a refusal that cites the spec says `the work the task
  asked for` is not done, and a stop with no step left after it points at
  needs the operator. a finished run has no such line. then what was not verified (a
  line a later step answered, by the same typed link as a question, is left
  out here and kept in the full record's `## not verified` with ` - answered
  by ...` after it; so is a line keyed on one of the three standard checks
  that a gate of the run, on its step or a later one, made: `suite not run:`
  by the last command gate when it passed, `red without the change not
  shown:` by the newest red-first replay when it passed and showed red each
  test the line names by its whole id (file and test, a `\` read as `/`), each
  test file it names by showing red every test it replayed in that file (a
  product file the line names is no test), and each test it names by a bare
  function name; a test of the same name in another file answers nothing,
  `green with the change not shown:` by that replay, read the same way, or the
  last command gate, ` - answered by the command gate on patcher.md, pass 2
  of the run: exit 0 (<command>)`; the key is read where the line opens,
  never from its words; the suite a reviewer's case made the runner run
  again, after the gates of the test writer's pass that added it, is the
  newest run of the suite once it ran, ` - answered by the suite run again
  once the case was in, on tester.md, pass 5 of the run: PASS command - exit
  0`, and a `red without the change not shown:` line naming its tests by id or
  bare name is answered by a passing red-test gate that ran each of them on
  the start commit, on its step or a later one), the gates' unproven checks,
  and the doubts left as they are, each once: by its words, or by the spec
  line it cites, with the roles that raised it, and how many times when one
  role raised it again after a send-back, so a doubt that was not fixed says
  so (a question one pass asks twice, on its NEEDS line and in its block, was
  raised once). a later step's reason is never an answer: when one of another role
  names the asking role (`the worker`, `worker's`), leads to a test the
  record holds with the suite passing at or after that step, and points at
  the item by a shared backquoted name or, the role's only item open, a word
  of four letters or more of the item's matter, the item stays open with a
  pointer after it (` - a later step's reason may speak to this, not
  checked: patcher.md, pass 2 of the run, led to <test>`). a not-verified
  line or a doubt of a pass that its step's last pass of the run does not
  say again is listed under `## said by an earlier pass of its step and not
  repeated by its last pass`, neither open nor answered (a last pass that
  handed over no block keeps it open). a step that asked, was answered by the
  operator and ran again on the answer in the next leg is read the same way:
  what its asking pass noted and the pass after the answer does not say again
  is said earlier. after any other end of a leg what a step said stands. every positive word on the head
  (answered, decided by, fixed, shown by, held and fixed) is printed from
  one wording table after one reading of the tree the run leaves proved
  it, and a claim it does not prove prints the table's under-claim. that
  reading holds a test red when the stop leaves it red, when the newest
  red-first replay did not see it green with the change, or when the newest
  record that holds it (a red-first replay, or the runner's `already-broken`
  line for a sibling test) holds it not green; green only when that newest
  record holds it green, by its whole id, and nothing reads it red. the
  runner checks every spec line it holds as already broken again at each
  finish, so only its newest `already-broken` record is read: one it could
  not show fixed there holds that line's test not green, and is no reading
  of it, so it hides no older one. on a stopped run whose red tests were not
  read, no record older than the last step that wrote product or test code
  holds anything, a red-first replay as well as the runner's, and no gate
  record older than it answers a `suite not run` or `green with the change
  not shown` line; a test such a record saw not green proves no answer or
  step's fix (`said fixed, shown by <test>, not held green at the end of the
  run`), and is not read red at the end either. the runner's own words for a
  held line's test
  (`green on the code as the run leaves it`) print only while that reading
  proves it. no line
  reads as answered by a test red at the end; such an item stays open. a
  decision is proved by its entry on record only: a test its words name
  denies nothing. first of all,
  each doubt and not-verified line a step hands on carries an id in the next
  step's brief (`[worker.n1]`, `[worker.d1]`), and a later step's typed
  `ANSWERS: <id> by <test id>` answers it while that reading holds the test
  green at the end, or `ANSWERS: <id> by
  <file>:<line>` by a backed VERIFIED item of that step citing it (` -
  answered by reviewer.md, pass 4 of the run: ANSWERS worker.n1 by <test>,
  green with the change on the red-first gate on worker.md, pass 3 of the
  run`, or on the runner's already-broken check); an id nobody handed on, a
  test not held green by either record and a line in no such
  form are `answers the runner did not take:`, listed in the full record under
  `## not verified`, and on the head where they fit, and the item stays open.
  then each
  defect a step found and left (`on the request's own path, and not fixed:`
  before anything else not done, then `not settled, may lie on the request's
  own path:`, and further down `found beside the request, not changed:`;
  what each ends as is in `writing-a-flow.md`); the runner places each code line a step's ADJACENT item cites
  on the start commit when the step hands over, through the file's own line
  map, and keeps it on the step line (`found`: the item's id, its spec lines,
  each cite with its start line or why it is not placed: added by the run, past
  the file's end, not in the place as the run found it, a test, spec or
  runner's file). a defect whose every cited code line is placed on a line the
  runner's own check showed fixed (`already-broken`, its sibling test red on
  the start commit and green at the end, the spec line the same when the
  defect cites one) is that fix, and the step joins the roles on its line under
  `also fixed beside the change:`; the two meet only in the start commit's
  numbering, never by the number a sentence holds, and a defect with no
  placement on record joins nothing. a defect a step says it fixed (`fixed:
  yes`) whose named test is red at the end of the run (the same end-state
  reading the answers above take) stays here as `said fixed, shown by
  <test>, which is red at the end of the run`, never under also fixed; a
  spec line the runner's own check showed fixed whose test that reading
  does not hold green at the end stays here too, as `held, shown by <test>,
  which is red at the end of the run` (or `not held green at the end of the
  run` when nothing holds it either way). two
  steps' items are one defect only
  when their words and their placed start lines are the same. each placed
  cite also keeps a short hash of the line as the step saw it (`seen`); at
  each later step's handover the runner follows that start line to the tree
  as it is then, and a line that no longer reads as the finding saw it, or is
  gone, goes on that step's line (`touched`: the finding's id and the cite),
  once, for the first step it changed under. a line moved unchanged is not
  a change: when the one line of the file that reads as the finding saw it
  is still there (and the file as the run found it held at most one), it is
  that line. a defect left not fixed then
  says `<file>:<line> changed by <step> after this was written, not shown
  fixed`, and only while the line, read again on the tree the run leaves,
  still does not read as the finding saw it (a line put back or written
  back says nothing): the line changed, never that the defect is fixed,
  which only the runner's check below says. a file renamed reads as gone. a leg picked up from an earlier run follows
  only its own steps' findings. that check reads the newest red-first record of the test (red
  without the change and green with it, the test and the product files still
  as that gate ran them: every file of the test tree as bytes, the test's own
  file and every other test module included, and the conftest.py and
  pytest.ini files over it; a case added beside the test moves it)
  and runs no test; with no such record it runs the test again, and a mark
  it cannot show fixed so is listed under `would stop the run, observed only
  (the outcome is not changed for it):` as `the runner could not show
  <spec line> already broken at <file>:<line> fixed: <why>`, the outcome,
  the journal word and the exit unchanged; one shown fixed at some of its
  lines only stays here, with
  `; fixed at <file>:<line> (<file>:<line> as the run found it) (shown by
  <test>) by the runner's check; not shown fixed at <file>:<line>`, a line not
  placed saying why. a mark the lead held for a finding raised after the
  build shows the finding whose id it carries fixed only by effect: when
  every cite of the finding was placed and the mark's test, red on the start
  commit and green as the run leaves it (the reading above: a test the stop
  leaves red is no proof), reaches each of their start lines there
  (`its test on the start commit reaches: ...` under the runner's line). any
  other such finding stays here with `; the runner's check shows <spec line>
  fixed at <file>:<line> as the run found the file (<test>)` and each cite's
  fate (`reached`, `not reached`, `not placed: <why>`), or, where the mark
  carries no such reading, `it does not place the lines cited here on that
  file, so it does not say this is fixed` (`docs/writing-a-flow.md`). this
  reading feeds the head only. under the one decision, after the lead's
  decisions, each finding the lead answered with a fix is listed with each
  of its marks' fates (`held and fixed`, or `held, shown by <test>, which
  is red at the end of the run` when the reading above does not hold the
  mark's test green, `held and not shown broken`, `not placed`); a finding
  it decided takes no mark and is listed as decided,
  the finding left as its step wrote it; and each fact
  whose check the run's last look at it
  found broken or could not run (`a fact's check broken at the end of the
  run:`, `docs/guardrails.md`, "a fact's check").
- **product gaps**, when there are any: each spec line an open question turns
  on, and each spec file the run changed. in a flow with `spec_files:
  read-only`, each line an `override:` of this run let change, with its words
  before and now and when the answer was given, or that nobody changed it,
  and each line still as it was that a step changed and that was put back, or
  that a step's question names, with what would open it.

then `## full record`, which names `runs/<run-id>/steps/` and
`steps.jsonl`, and every section in the runner's order: what it needs from
you (a `NEEDS:` or `REFUSED:` a step wrote, with its cites and options, and on
any stop what ran, what is left and the command to carry on), what the step
the head opens "why" with did that the head had no room for (`## did, beside
what the head says`, only when there is such a line), what the steps
assumed (each as a question), the open questions the default view does not
print in full (`## open questions`, when there are any: each wording once
with the roles that asked it, so a question joined to another by its spec
line, cut to its width or past the cut is still on record), the questions a
later step answered (`## answered in the run`, when there are any: each with
the role that asked it and what answered it; the link is a later `led to:`
or backed VERIFIED line naming the same test, and which reading of the
question that step took is never compared, so the led-to text is printed for
you to read), what they doubt
that is not a question (each once by its words), what they found beside the
change (`## found beside the change`, only when a step found something: each
defect once by its words, with the roles that named it, as the last of them
left it: `fixed, shown by <test>`, `fixed, no test names it` or `not fixed`;
a test whose file is not among the files the run changed adds `; its file
did not change in this run`), every reason the steps gave (`## reasons`,
when the why section lists one: each line once by its role, then `-
why_unbacked: <n>`, the reasons the record does not hold, which "not
verified" also lists as "reasons the record does not show"; these are for
you: the retro is handed this file with every one of those lines taken out,
and in their place where the record holds what each reason led to, in the
runner's words), each fact
check a step's change set off
(`## conformance`, only when one ran: `- <step>: <id> (<scope>) held`,
`broken` or `could not run`, the check and what it said), what changed,
what was read, what was tested (each VERIFIED claim with its command; a
command behind more than one claim is printed once, `cmd [c1]: <command>`,
and each later claim names it, `cmd: c1, printed above`), what a ruling is
owed on, what was not verified, what
the next session must keep (each line once, as it stands at the end, with the
roles that kept it),
what went wrong on the way, and what the run was.
the whole file looks like the example at the end of this section.

what the runner knows is written from the runner, never from a step's text:
the files that changed and the commits (git, against the tree at run start,
each file `+added -removed` and `committed`, `uncommitted` or `untracked`),
every gate's verdict with the command behind it (that gate's own, matched by
the gate's name and place among the step's gates, never by position in the
list), each check the runner made outside the gates (no command; `- <step>:
PASS quote check - <what it found>`), the
red-first proof (the
newest `red-first` gate that replayed something: `shown on <step>` with each
new test's line, `red without the fix (assertion), green with it`, or `red
without the fix on a missing name (ImportError), green with it` with a line
after them counting those, `red on a missing name, not on an assertion: 2 of
5 red without the fix`, a case
added after green ending `; added after green, coverage` or `; added after
green, pins current behaviour, not counted as coverage`, or the failure; else the `red-test` gate's own record: `gate-proven`, `claimed,
nothing was run` or `not proven by a gate`, and on a flow whose steps say
what they write and whose red-proof record holds no proof, `not held: the
red-test gate on <step> went red (...), but the run holds no red proof`
rather than `gate-proven`; where every pass that went red there had a question
come up, `red on <step> (...); a question came up there, and the run holds no
red proof`), the test order on a flow whose
steps say what they write (`- test order: red before any product code:
red-test on worker.md (test_calc.py)`, `tests carried from run <run-id>` or
`tests carried from <sha>`, or `tests skipped: <reason> (--skip tests)`, which
the suite line repeats), each gate skipped by name with its reason (`- regex
skipped: <reason> (--skip)`, also on the suite line), the rulings on record
(the entries of `decisions.md` in the place that the runner wrote or found
there when the run started),
the spend. a start test (in a test file the start commit held; one the run
wrote, committed or not, never is) prints the test-edits check's own
verdict, read once on the tree the run leaves with the call the check makes
(`Run.edits_ruled` over `testedits.changes`, then `testedits.verdicts`), so
the head never reads a change its own way: `- start test <test> <- ruling
<stamp>` for a change a ruling covers, with the WRONG TEST cite or
the override after it; `- start test <test> (<how>) <- UNRULED: no ruling
covers it` for one none covers (the check's own word: changed, removed,
deleted with its file, the code its tests share changed, no longer parses,
`<n> lines removed or rewritten` for a file read by line), each also a
`rule on start test <test> (<how>)` point in the one decision, unless the
run waits on the test-edits question that names it (one question per
risk); `- start test <test>: extended by <n> cases, every case it had kept
with its id (test-edits), no ruling needed` for a test that only gained
parametrize cases; `- start test <file> +a -d: <n> tests added; every test
it started with and the code they share read as they were (test-edits), no
ruling needed` for a file that only gained tests (`<n> lines added; every
line it started with read as it was` for a file read by line, `no test
added` when it gained none). the `+a -d` is git's count joined on the
file's whole path from the top of the repo, left out when the join misses,
and left out for a file already modified before the run, whose count is
not the run's alone: that line says `(already modified before the run)`
instead. when the check's verdicts
were not read (no start snapshot, the read failed) a changed start test
file prints `the test-edits check did not read them at the end, so whether
a ruling is owed is not said`, and a file git counts under a test folder
that no verdict names (data, a file the snapshot did not hold) prints `under
a test folder, not read by the test-edits check`: neither is ever `no ruling
needed`. a decision that only names the file rules nothing, as the check
reads it. the `tests:` line counts as changed the test ids the verdicts
name. a spec file (`TASK.md` or `SPEC*.md` at the top of the place, or a
file under `docs/spec*` there, or what the project's `spec:` list names; a
`*` never crosses a `/`) changed at all names the `decisions.md` entry
behind it or prints `UNRULED`: the ruling the spec-files check tied its
removed or changed lines to, and otherwise the entry that names it; a
`request:` answer rules nothing, so it is never the entry named, whichever
run wrote it; a spec file with lines added and none removed in a flow with
`spec_files: additions`, which allows exactly that, is not owed a ruling
and is not in the one decision. a step that claims the operator agreed, approved or
ruled ("the user approved", "as agreed") with none on record is printed under "rulings" as "authority
claimed, no ruling on record"; an open question ("nobody has ruled", "not
approved yet") is not a claim. a VERIFIED claim the transcript does not show
is printed under "not verified" as "claims the record does not show".

five sections are written by the runner alone:

- **changed**: each file with `+added -removed`, how it stands, and the lines
  the change covers (from `git diff --unified=0`; an untracked file is all of
  its lines), then what `git status --short` and `git log --oneline
  <start>..HEAD` print, line for line. "nothing is committed" is a claim about
  a moment; the two commands' output, taken when the handoff is written and
  again once the retro has written its facts, is
  the record; a file the retro changed past the ones the head counts ends on
  `(by the retro)`, and the head says `1 commit more, by the retro`. then a
  line per `def` or `class` the run added to a python
  file that is not a test and that nothing in the product's python refers
  to by name, one its own decorator may hand on (a route, a command, a
  handler) left out: `- not called from the product: calc.py:9 def unused, nothing
  calls it (worker.md)`, or `only tests call it`, ending with the steps that
  changed that file. it is a new entry point a library hands its users or a
  feature never wired in; the suite passes on both, and the line does not
  say which, only that nothing calls it. a common name used elsewhere hides
  one, so what is named is a floor. a line the run added that asks whether a
  test runs it (`PYTEST_CURRENT_TEST`, `"pytest" in sys.modules`) is named the
  same way: it can make a test pass that the product fails.
- **read**: per pass, the files and ranges its session's transcript shows it
  read (a Read call by offset and limit, a `cat`, `head`, `tail` or `sed -n`
  target in a shell call; a target holding `$`, a backquote or `%NAME%` is a
  name the shell fills in, never listed as a file), with the step's own READ
  lines under it as `said:`.
  a READ line is held to every file it names at its head (`a.py, b.py - why`,
  the lines and closing punctuation left off; a line that starts with a
  command, `git diff <sha> of src/ and TASK.md - why`, names the words
  before its ` - ` that hold a `/` or a `.`, never the command word, and a
  `<folder>/` among them is covered by a file inside it): each must be one the pass
  read, one a search printed lines of (a `grep` or `rg` in a shell call, or a
  Grep call that shows content: one search of one file alone in its call by
  any line it printed; otherwise a file its output names, when every
  statement that printed was a search, or a numbered line of the call's one
  `-n` search of one file), one whose patch a `git diff`, `show` or `log`
  printed, or one a `git show <rev>:<file>` printed, alone, into a reader or into a search that reads its pipe
  (`git show HEAD:a.py | grep -n x`). a search that printed nothing (`No matches found`, `-m 0`, grep's
  own complaint or git's, the cli's `(Bash completed with no output)` or a bare `Exit code N`), prints only
  counts or names (an option by any start of its name, `--coun` too), or whose output goes to a file or
  into anything but a reader, holds nothing; nor does another program's line in the call that names the
  file. a file only a shell command of the pass names to a reader, as the shell-read hook kept it in `shell-reads.jsonl`,
  follows as `in shell commands, by the files they name:`, and a READ line on it is `said, only named in a shell command:`:
  what the command printed of it is not claimed. a READ line that names a file none of those calls covered is `said, not in its transcript:`. a pass
  with no transcript says so. last comes `cites past a file's last line:`, each `<file>:<lines>` the step's block named (a VERIFIED item by its claim alone) whose last line is past the end of the file as the place held it when the step answered, before any gate ran (a step that asks, parks or stops on a conflict before its gates is read the same way), with the file's line count, and `after this step, which changed the file` (or `which may have changed the file` when neither the snapshot taken before the step nor git can say) when it changed under the step; a file not in the place is not read. the lead's go at a question is read the same way, with `which may have changed the file`, since the place was last looked at before the step that asked; the retro's cites, read off its whole answer, come once it has run, as a line of their own: `- retro.md cites past a file's last line: ...`.
- **tests and checks**: each new test's red-first record, ending `- encodes
  TASK.md:12 (patcher)` when a step's line names the test and a spec line.
- **see the fix by hand**: on a run that finished holding a red proof shown
  by a gate in it, the command for each test the red-first replay showed
  red without the fix and green with it, without the results file the gate
  reads and with the id quoted for the shell it runs in (or, with no
  replay, the command the red-test gate ran red), then the commit the run
  started at,
  where the same command with the proved test files fails; one no longer in
  the place is said to be gone, and a command that names only a test that is
  gone has no test to run. with no replay, a proved test switched off inside
  its own file is said to run no longer, never to fail there. it is read from
  the red proof and the gate record, never from a step; a run with no proof,
  or one that stopped, has no such section.
- **retro**: per pass, its seconds and cost, its outcome when it was not ok,
  each gate it failed, its retries (`limit events`, `refused calls`,
  `retried after transient`), refused shell writes, shell-trap recoveries and
  leftover processes ended, all from `steps.jsonl`, and what it won (`won`
  on the step line); then one line per send-back with the reviewer's reason;
  then the money and seconds summed by what each pass won, `won none` always
  among them; `prevented: k refusals (<gate>: n, ...)` when a gate or police
  refused anything; `USD on steps that won nothing and checked nothing: $x of
  $y` (the waste), `USD on steps checked only by their own word that found
  nothing: $w` (said-checked passes: a sanity check no program confirmed,
  printed apart so it can be proved or cut), `USD on the lead's plan, checked
  only by its own word: $p` (the lead's said-checked pass), and `USD on steps
  that bought clarity, checked n and held h: $z` (held and gate-checked
  passes: a price, not waste), each ending `, cost not stated on k` when k of its passes
  did not state one; `upkeep, not waste:` the retro's spend, never counted
  in the waste (police makes no model call, so it costs nothing here);
  `written again: $x, context the same session had read before` when a pass
  paid for any (`written_again` on the step line, said beside that pass's cost
  too, and by `agentweft spend` per flow, provider and connector); and
  the total, which is the sum
  of the steps. a pass that won `none` reads `won none, checked n`, and the
  retro reads its own product, `won facts n, tickets t (r refused)`: the
  facts written, the nice-to-do tickets written, and every item refused. a
  pass whose cost
  was not stated is counted and named, never added in as nothing. last, the
  run's wall beside its steps, its gates and the runner: `- wall 41.0s:
  steps 29.3s, gates 9.2s, runner 2.5s`. a step's seconds are its model's
  time; a gate's are in `gates.jsonl`; the runner's are the rest (snapshots,
  commits, the end-of-run checks that are not gates), so the three add up to
  the wall of this run, not of the runs it picked up. fanned tasks that ran
  at once can sum past the wall; the line then says the steps are summed and
  leaves the runner out. the retro runs after the handoff is written, and
  reads it, so once it has run its own line goes in after the other passes,
  marked `(after this handoff was written)`, the sums by what was won and the
  total are taken again with it, and "run"'s `spend:` line is the run's whole
  spend, ending `the retro's call included`. the wall stays the run's
  without the retro.

    ## changed
    - calc.py +1 -1 (committed), lines 2
    - notes.md +1 -1 (uncommitted), lines 3
    - git status --short:
         M notes.md
    - git log --oneline 44b0532..HEAD:
        47b60ab fix add

    ## read
    - worker.md read: calc.py:1-2; TASK.md:1-3
      said: calc.py:1-2 - add subtracts
      said, not in its transcript: docs/old.md:1-9 - the old notes

    ## retro
    - worker.md 12.0s ($0.2500), won none, checked 0: no events
    - reviewer.md 4.1s ($0.2500), won caught: sent back
    - worker.md 9.3s ($0.2500), won none, checked 0: no events
    - reviewer.md 3.9s ($0.2500), won said-checked 3: no events
    - reviewer.md sent the work back: notes.md still says three
    - won caught: 1 pass, 4.1s, $0.2500
    - won said-checked: 1 pass, 3.9s, $0.2500
    - won none: 2 passes, 21.3s, $0.5000
    - USD on steps that won nothing and checked nothing: $0.5000 of $1.0000
    - USD on steps checked only by their own word that found nothing: $0.2500
    - USD on the lead's plan, checked only by its own word: $0.0000
    - USD on steps that bought clarity, checked 0 and held 0: $0.0000
    - total: 4 passes, 29.3s, $1.0000
    - wall 41.0s: steps 29.3s, gates 9.2s, runner 2.5s

    # fix-with-test fix-with-test-2026-10-13-091402: done - add(1, 2) returns -1. 41s, $0.21, nothing staged, 0 commits

    fix-with-test ran worker.md -> patcher.md.
    suite: 4 of 4 gates passed; red first: shown on patcher.md: 1 written first and red.
    changed: 2 files, 0 commits (from git, below).

    ## the one decision
    - Should add(None, 1) raise, or count None as zero (TASK.md:4)?
      raised by worker, reviewer, 3 times; cites TASK.md:4
      recommendation: raise TypeError, as sub does (size: one line in calc.py)

    ## why
    patcher did:
    - add returns a + b; it subtracted
    - calc.py: the one line in add

    ## not done
    doubts, left as they are:
    - nothing else calls add, so no caller was checked (patcher)

    ## product gaps
    - TASK.md:4 - the one decision turns on it

    ## full record
    every line the run left, section by section; ...

    ## assumed - tell me if wrong
    ...
    ## run
    - steps: worker.md 12.0s -> patcher.md 15.1s
    - spend: 2 calls, ...
    - done
    - record: runs/fix-with-test-2026-10-13-091402/steps.jsonl, gates.jsonl, gates.md, steps/
    - chain: 2 lines, head 3f1c9a07be52d4e8 (agentweft verify fix-with-test-2026-10-13-091402)

a run that picks another up (`--resume`) folds the earlier run's passes in:
their blocks' constraints and doubts carry, and "run" says what was picked
up. a resume of a resume folds in every earlier leg, followed back through
each manifest's `resumes` to the first: the steps' blocks, the gate records
and the red-first proof of each leg, every pass marked with its leg
(`red first: gate-proven on worker.md in leg 1 (...)`). a leg whose folder
is gone is said under "not verified" instead of read. with `investigate:` on, the investigator's CAUSE, SITES, FEEDS and RULED
OUT lines go under "carry forward", its REPRO under "tests and checks", its
RELATED under "doubts" and its DECISIONS under "needs the operator".

## the week

    python rollup.py

reads the journal for the last 7 days: runs, stops and average duration per
flow, stops per cause, and any run that wrote `running` and never wrote how it
ended (the process was killed). `--failed` keeps only the runs that stopped.

## when a run dies

    python run.py weekly-digest --resume weekly-digest-2026-01-22-091402

picks that run up from its own folder. `runs/<run-id>/manifest.json` is
written when a run starts, after every step that passes and when it ends, and
says:

- each step's state, `passed`, `parked`, `parked for a ruling`, `failed`,
  `redo` or `not run`, which
  run's folder holds what it produced last, and a digest of that
- what the run has spent so far
- how many times each step has been sent back, under `raised`, which a
  resume carries on counting from
- `went_back`, the send-backs counted against the flow's caps (`sent_back`
  the redos, `missed` the wrong implementations a reviewer named that were
  sent on, `gate_tries` per step, `wrong_tries` per test), with the reason of
  each still owed: `told`, the words at the end of the next prompt of a step
  sent back, by step, and `case`, the case a reviewer sent the test writer for
  that is not held yet (null for none). the three are written together as each
  go starts, and a reviewer's redo is no fourth: its page is in the run's
  folder. a resume of a run that stopped with nothing for the operator to judge
  takes all of them up
- `began`, when the leg started, in seconds since the epoch, which puts the
  runs of a flow in order
- a digest of every file in the flow folder
- the place's HEAD and the files git calls changed, a digest each
- the task, the models chosen, the place, `origin` (the run the task started
  as) and `resumes` (the run this one picked up)
- `outcome`, how the run ended (above), null while it runs
- `passed`, the place's HEAD and changed files as the leg started and then
  as its last passed step left it (`step` null for the start), which a resume
  of a run that was cut off and never stopped compares the place with
- `owner`, the host, user, process and the process's start time (`born`)
  driving the run, which `--resume` reads to refuse a leg still running on
  another host or user, or in a live process on this one

the resume starts at the first step nothing passed for, and hands it whatever
the step before it produced. that is why the step outputs are on disk -
without them resume could tell you where it died and nothing more.

- the spend carries on: the new run starts at what the old one had spent, so
  the cap is the task's, not each leg's. a run still at its cap is refused
  until the cap is raised, with `--max-calls <n>` / `--max-tokens <n>` on the
  resume or in `flow.yaml`; a cap given on the command line stays in force on
  every leg until a higher one is given. the change goes into `decisions.md`
  in the place, and the run carries on at the step it paused before.
- a flow edited since the stop is refused, naming the files, unless `--force`
  is given; then the edit goes into `decisions.md` in the new run's folder.
- a step output edited by hand since it was written is what the rest works
  from, and that goes into the same `decisions.md`.
- `--skip <gate> "<reason>"`, `--skip-tests "<reason>"` and `--continue <run
  or commit>` are each written into that `decisions.md` too, as `<gate>
  skipped for this run` or `tests skipped for this run` with the reason, or
  `tests carried from ...` with the test files. the start snapshot, the red
  proof and the skips (`start-snapshot.json`, `red-proof.json`,
  `skips.json`) are carried
  into the new run's folder, so the order and the red-first replay compare
  against the place as the first run found it (`docs/gates.md`). the snapshot
  and the red proof hold a file that may hold a secret by its sha256 and the
  sha256 of each of its tests, and not its text.
- a place whose HEAD or changed files are not what they were at the stop is
  named before anything runs. it is not refused: the operator carrying on may
  have changed it on purpose.
- a fanned-out step writes each task to `tasks.jsonl` as it finishes. if the
  step died part way, the resume runs only the tasks with nothing written, and
  a task whose plan line was edited counts as not done.
- a run stopped with nothing for the operator to judge (a provider's limit, a
  call it blocked, the budget, a fault, a step with no answer, an interrupt,
  a kill) goes on with the send-backs it had left. one stopped by a gate, or
  parked, gets them again.
- a run that finished is not picked up again: `--resume` says so and runs
  nothing.

    python run.py weekly-digest --resume

picks up the newest run of that flow, and says there is nothing to pick up when
that one finished. `--resume` followed by another switch (`--resume --force`)
is the same thing, not a run called `--force`.

a provider outage is written as a park, but the step it parked on got no
answer, so carrying on runs that step again. a run from before there was a
manifest is read off its own journal lines, and one with no end line starts at
the first step with no output on disk.

the resumed run has an id of its own, and every journal line it writes ends
with `resumes <run-id>`, the run the task started as, however many times it has
been picked up since:

    2026-01-22 09:20  weekly-digest  ok (resumed)  12s  weekly-digest-2026-01-22-092011  weekly-digest-2026-01-22-2.md  6 calls, ...  resumes weekly-digest-2026-01-22-091402

its spend is the whole task's so far, every leg included.

a run that stops without waiting for anyone (a gate, the cap, a crash) leaves
its `handoff.md` too (above): its "needs the operator" section carries the cause, what
ran, what is left, the step that runs again, and the command that carries on,
which is also the file's last line.

## when a run stops on purpose

a step can say who the run waits for once it is done:

    steps:
      - role: planner
        prompt: planner.md
        pause: user
      - role: worker
        prompt: worker.md

the planner runs, its output is written, its gates are checked, and then the
run stops. the journal says `parked at planner.md` where a death says `failed
at planner.md`, and the run's `handoff.md` (above) opens with a "needs the operator"
section:

    # park-demo park-demo-2026-08-27-173348: needs the operator: ruling at planner.md - waiting for the operator

    park-demo ran planner.md in 0.0s.
    ...

    ## needs the operator
    waiting for    the operator
    stopped after  planner.md

    nothing failed. planner.md finished and its checks passed. the flow
    asks for the operator here, so the rest of it has not run.

    ran
      planner.md      0.0s

    left
      worker.md

    what planner.md produced is beside this file, as planner.md.
    read it before carrying on. that file is what the next step gets handed,
    so editing it is how the operator changes what the rest of the run works from.
    this park takes no --answer: the command below alone carries it on.

    to carry on
      agentweft park-demo --resume park-demo-2026-08-27-173348

`--resume` is the same switch either way, and it does the two different things
the two ways of stopping deserve: a run that died starts again AT the step that
died, because that step produced nothing, and a run that parked carries on AT
THE STEP AFTER the one it parked on, because that step finished and the only
thing missing was the operator.

the file the handoff points at is the whole gate. the next step is handed
whatever is in it at the moment you carry on, so reading it and leaving it
alone is approval, and editing it is a correction the rest of the run works
from.

`pause` on the last step of a flow does nothing: the run finishes, and its
handoff has no "needs the operator" section. there is nothing behind that step for a
person to hold up.

## when a step asks for a ruling

a step that cannot do its work without someone deciding something answers
with a question on a line of its own, with what it cites and the options it
sees under it:

    NEEDS: keep amounts as strings, or make them numbers?
    CITES:
    - TASK.md:158 - the JSON amount is a string with 2 decimals
    OPTIONS:
    - A: keep the spec
    - B: change it

(`VERDICT: park` as the first line does the same, with the next line as the
question.) the run parks there, before that step's gates run: a step that
stopped to ask has produced nothing to gate. a step that changed the place
before it asked did produce something, so its gates run on that first, and
the "needs the operator" section says it did the work, then asked, and whether those
gates passed or which one failed. a step that asked without changing
anything itself, after the run's earlier steps (or its own earlier go) left a
product file changed since the run started, is not said to have asked
instead of doing the work: the section says `the run did the work, then
<step> asked for a ruling: the place holds its change to <files>.`, read off
the start snapshot, whichever step asked (a `WRONG TEST:` claim on a test the
run started with included). the run parks either way, but for one case: a
step that changed the place, whose gates all passed on that change with
nothing held for a ruling, and whose question has a `RECOMMEND:` that
changes no product code (it keeps things as they are, or its `SIZE:` names
no code or only doc or spec lines: `one doc line`, or lines of a doc file it
names, `one line in docs/api.md`; a SIZE that names a code file, lines
with no file, a file that is not a doc kind under docs/ (`docs/conf.py`), a
path that climbs (`..`) or a `.txt` at the top (`requirements.txt`), prices
code), did its work, and the
answer waits on nothing the run has left to do. the run goes on past it,
the gates not run again, whether or not a lead escalated the question: the
question stays in the step's answer, its line in `steps.jsonl` keeps it as
`went_on`, and the handoff shows it as the one decision with its
recommendation, so it reaches you on a run that ends `done`. when a later
step stops the run, its question is the one decision, shown with that
step's own recommendation, and the question the run went on past is listed
under it as `also open`. otherwise the
journal
says `parked at <step>`, `why.md` says `kind       ruling`, the step is
`parked for a ruling` in the manifest, the question is in
`runs/<run-id>/question.md`, and the handoff's "needs the operator" section shows it
and ends with the command that answers it:

    agentweft fix-with-test --resume <run-id> --answer "numbers"

`--answer-file <path>` takes a longer answer from a file, and in a flow that
names a lead an answer that opens with `you decide` hands the call back
(`gates.md`): on a park of the lead's own page, the page's recommendations go
on record as its decisions before it goes again, and the tests or spec lines
the question it stopped on cites may change; on a conflict or a test-edits park the
lead picks one of the park's two answers, which lets change only what the
park cites, whatever its why says. in a flow with no lead it decides
nothing and the run stays parked. the resume runs the
step that asked again, AT that step and not after it, on what it was handed
before, with the question and the answer at the very end of its prompt. a step
that asks more than once in a run, of you or of the lead, is handed every
answer it was given, each under its question, the newest last, and an answer
that amended the request among them: where two speak of one thing the later one
holds. a leg that carries on with no answer of its own, as after a provider's
limit, hands the step it starts at the ones it was given. the question, the
answer and who gave it go into `decisions.md` in the place the run works in, so the ruling sits beside the code it changes and the handoff
lists it as on record. the runner also keeps its own record of every entry
it writes, with a sha256 and who wrote it (`answer`, `lead`, `cap`), as
`runs/<run-id>/rulings.json`; an entry in `decisions.md` that is neither in
it nor there when the run started rules nothing, and a step that changes the
file fails as a `rulings` gate with the file put back ("the rulings only the
runner writes" in `guardrails.md`). `--resume` on that run without an answer runs nothing:
it prints the question and the command, and exits 2. an `--answer` to a run
that asked nothing is refused.

a question can say what the step would pick and what that costs, each on a
line of its own under it:

    RECOMMEND: the date error first, the way parse() checks it now
    SIZE: zero code lines

a question whose recommended answer changes no code is the step's call, not
a stop. the runner prices the answer the `RECOMMEND:` picks, not the other
one: a `SIZE:` that prices each answer on its own (`none if left; one line
in importer.py if a lone CR counts`) is read on the one answer the
recommendation says in its own words: every word of that answer's condition
is in the `RECOMMEND:`, and both or neither are negated. when it says none of
the answers, or more than one, every answer is priced, and the question parks
unless none of them needs code: a tie or a guess is never read as the cheap
one. a recommendation to leave things as they are (`leave it`, `keep it as it is`)
costs nothing whatever the other answer would. when the recommended answer
changes no code (zero, none, no code, or one test and nothing else, each
part of the SIZE read on its own) the runner takes the question out of the
answer and puts it in the block as a doubt, `<question> assumed:
<recommend> (size: <size>)`. the step is taken as done and goes on through
its gates, and the handoff lists the doubt; the answer as the step gave it,
question and all, is kept beside its step file as `<step>.asked.md`. a
recommended answer that counts lines of code, no `RECOMMEND:`, or a `CITES:`
line (a gap in the spec, which the operator rules on) parks as above; so does a
stop question whose only `RECOMMEND:` and `SIZE:` belong to a `QUESTION:` in
the block. the order two errors are reported in,
when the spec fixes neither, is the usual case: the step follows the code's
own convention and says so under ASSUMED.

the line is read the way every labelled line is (`agentweft/runner/verbs.py`):
its key in any case, behind a bullet or in bold; never inside a code fence or
a `>` quote, so a test that asserts on the string "NEEDS:" asks nothing.

a flow with a lead (`lead: <step>` in `flow.yaml`; build-feature's is the
planner) asks its lead before it asks you. a question from any other step
goes to the lead with the question, its CITES and its OPTIONS at the very end
of the lead's prompt, and the lead answers on lines of its own:

    DECIDED: numbers
    why: TASK.md:158 is about the JSON, and the code works in numbers

the decision goes into `decisions.md` as the lead's (`planner.md decided for
worker.md: numbers`, with the question and the why under it), and the step
that asked runs again with it at the very end of its prompt. in
`steps.jsonl` the asking step's line is `asked` with `to` naming the lead,
holding what its gates said when they ran before the lead was asked,
and the lead's go is a line of its own, `decided`. the run parks for you
instead when the lead answers `ESCALATE: <why>` or neither line (its go
`escalated`), or answers `DECIDED:` with no `why:` line or after changing
`decisions.md` itself (its go `overruled`, with why on the line). the lead's
go is held to the off task check like any step's (`guardrails.md`), its own
line carrying the `police` field; a hit that stops the run stops it there,
before the asking step goes again. a
decision is judged by what the step acting
on it changes, not by the files it names: one that cites `TASK.md:3` or a
test and changes nothing stands. a lead decides inside the spec and the
tests, never over them, so its entry never counts as the ruling that lets a
spec line or a start test change: when the step acting on it rewrites or
removes a spec line, edits a test the run started with (even one the
decision names), or turns a test green at the start red, the run stops
there for you, the way it would with no decision. that holds in every later
run too: a lead's entry already in `decisions.md` when a run starts still
lets no spec line change, and a `CONFLICT:` on a line its why quotes stops
that run. an entry you wrote by hand, and an earlier `--answer`, still rule
the lines they quote. a question gets one round
with the lead, so
the same `NEEDS:` asked again after the lead decided it parks too. the
question in `question.md` then says why the lead did not decide it. a flow
with `lead: none` or no `lead:`, and a question the lead itself asks, park
at once; fix-with-test's lead is the architect role, which no step plays and
which runs only when a step asks. a spec conflict never goes to the lead
on its own: which of the request and the spec holds is yours, unless you
answer `you decide`, which hands the pick to the lead inside the lines the
conflict cites.

a step can also decline:

    REFUSED: TASK.md:12 "a refund is income"

when the cited file is in the place and has that line, the run ends `refused
at <step>`, outcome `refused (spec cited)`, exit 0: the step's answer is that
the spec says no, and nothing is owed. the steps after it do not run. a
refusal that cites nothing, or a line that is not there, is read as a question
and parks for a ruling instead. the runner refusing to START a step is a
different thing, the `refused` cause, and that is a stop. a step held to a
red test that wrote none and changed nothing, after your `request:`, a plain
answer to its question or the flow's lead picking `close: the request already
holds`, ends `stopped at
<step>`, cause `no change`, outcome `done: no change`, exit 0, with that
ruling or decision as the reason (`docs/gates.md`, red-test).

a step can say a test it was given is wrong, on lines of its own:

    WRONG TEST: tests/test_calc.py::test_mul
    why: 2 times 3 is 6, and the test wants 5
    spec: TASK.md:3 "mul(a, b) returns a times b"

a test that was not in the place when the run started (the start snapshot) is
the run's own: it goes back to the step that wrote it, with the claim at the
very end of its prompt, and that step's gates have to show it red again before
the work walks on, on the start commit when the step that made the claim
had already written code (`docs/gates.md`, red-test; a declared suite cannot, and
the head says so first, `docs/orchestrate.md`); the step's line in `steps.jsonl` is a `redo` with `to`
naming the writer. it goes back `send_backs` times per test, once by default,
and a second claim on the same test parks for a ruling (on a declared suite, whose
titles are not read, on the same test file once code is written). a test the run started
with never goes back: the claim parks for a ruling, quoted in `question.md`. a
`spec:` line that is not there is read as a question too, but on a declared suite once
code is written the step goes back for it first, as for any claim there that quotes no
line of a spec or a doc (`docs/orchestrate.md`). the test may be named by its path from
the place, by its whole path or with backslashes, through a link inside the place, and on
Windows in any case or by a short name: each is the one file. a claim on a test outside the place is not taken, and goes back to who made it.

one answer may name several tests, each on its own `WRONG TEST:` line with its
`why:` and `spec:` lines under it. the tests one step wrote go back to it
together, in one round, every claim at the end of its prompt. the claims are
judged together: one that has to be a ruling (a test the run started with, a
`spec:` line that is not there, a test that has gone back as often as
`send_backs` allows) parks the answer, and nothing goes back. claims on tests
the run started with park once, on one question naming every such test and
citing each spec line once. an `override:` to that question lets every test
it named change at the test-edits check, and a later claim on another start
test quoting only lines that question's claims quoted is covered by it too,
with no question of its own, when the claim ties it the way any claim under
an override does (`docs/gates.md`, test-edits): the test as the run found it
is red against the product now, the test as the step left it is red against
the product as the run found it, and its code as the run found it reads a
word of those lines (a name or a string it uses; a comment, a docstring, an
assert message or a builtin reads nothing). a test still green as found, a
rewrite the old product passes, one that reads nothing of the line (a
behaviour the step broke besides), a claim on another line and a `request:`
answer cover nothing. a start test changed with no claim is never listed
under a ruling by the run alone: the run parks on the test-edits question,
one question naming every such test with what the run found about each (red
or green as found, a word of a ruled line its code reads, a rewrite red on the
start product), and the operator's `override:` to it lists each test it named
`(named in the override to the test-edits question)`.

a reviewer step with `on_missed: <role>` names, under its verdict, the
likeliest wrong implementation the tests as they are would let pass, and the
case that would fail it (`runner/wouldpass.py`):

    WOULD PASS: mul returns a + b, which mul(2, 2) cannot tell from a times b
    CATCH: mul(2, 5) is 10

or `WOULD PASS: none` (with its reason beside it when that speaks only of the
tests). under a verdict that lets the work through, the line
goes to the nearest step before the reviewer with that role, the one that
wrote the tests, at the very end of its prompt, and its red-test gate shows
the new case red on the start commit before the work walks on. the reviewer's
line in `steps.jsonl` is `routed`, not a redo, with `to` naming that step;
it is written once the test writer's line that holds the case is, and its
`won` is that case's (below), or what it was when the run ends before the
case is held. the test writer's line
that ends the case keeps `case` (the reviewer's `seq` and `step`, and `red`:
true when a suite gate of the step that wrote the code failed with the case
in and the new tests, run on their own with the flow's pytest, failed too;
false when the suite passed or they did not fail, a file that does not
collect among them; null when they could not run on their own, as tests in
another language; `suite`, how the suite of the step that wrote the code
ran once the case was in, `ok` and what each gate said, when it ran), and
`won`, what the reviewer's pass bought: `caught`
when `red` is true, `caught-test-gap` when it is false and the test writer's
red-test gate showed the case red on the start commit, absent otherwise (a
case green there too is a pin, which shows no gap). the
handoff and the retro read the reviewer's pass by it. the steps after
it go again in the flow's order, the one that wrote the code told the case
may pass already, so the suite holds the code to the case too. the case has
to be a test: when no test id is new since the reviewer named it and none
the writer had written has new code (a new assert or a parametrize value in
one counts, and so does a changed test file in another language), the test
writer goes once more, told it added none (its line in `steps.jsonl` a
`redo` to itself), and when the next go adds none either, `gates.md` and the
line's `why` say `no case added`, and the one that wrote the code goes again
in the flow's order, told what the reviewer named and that no case holds it.
with a new test in, the runner runs that step's suite gates (its `command`
gates): when they pass, the code already holds to the case, so that step
does not go again and the run goes on from the step after the reviewer,
handed what the reviewer was. the test writer's line in `steps.jsonl` says
so in its `why`, and `gates.md` keeps what the suite said. a suite gate that
fails, is skipped or could not run sends the work round as above. once a run:
a second line is read and goes nowhere. a redo's line waits for the verdict
that lets the work through.

the runner asks one of its own when a step in a flow with `spec_files:
additions` removes or rewrites a line of the spec the run started with
(`docs/guardrails.md`, "the spec files"). the run parks after that step's
gates, cause `parked`, outcome `needs the operator: ruling`, `gates.md` has a failed
`spec-files` line, and `question.md` quotes each line as it was and as it is
now (`TASK.md:3 - was "...", now "..."` or `now removed`); the leg's
`manifest.json` keeps those lines in `stopped.runner`. `--answer
"override: <why the change holds>"` lets the lines that record names change,
never a line a step's own question quoted, and the step runs again to read
the ruling; any other answer is told to the step, which has to
put the lines back or park again. in a `read-only` flow the same edit is a
failed gate instead, but for a line an `override:` of this run rules: the
step goes again once, then the run stops `gate failed`.

## when the request contradicts the spec

a step that finds the request asks for what a line of the spec rules out
answers two lines, each on its own:

    CONFLICT: TASK.md:3 "the report lists students alphabetically"
    request: list them in roster order

a request that adds to the spec is not one. an option, flag, field or command
that leaves what a line requires true whenever it is not used extends that
line: with `- Fields are separated by commas.` in TASK.md, `--delimiter ;`
used only when given adds to it, and making the comma a semicolon contradicts
it. a conflict asks, for the same inputs and options a line already covers,
for something other than what the line requires. a line that forbids or
requires something in every case, with `never`, `always`, `only` or `must`,
already covers every option: with `- An amount is never 0.`, an
`--allow-zero` option that accepts 0 when given contradicts it, though the
line still holds whenever the option is not used. the build-feature planner
marks each behaviour `spec: allows`, `spec: adds to`, `spec: nothing in the
spec` or `spec: contradicts` with the line, and only a `contradicts` may end
the plan with a CONFLICT line. the flow takes additions to its spec files
(`spec_files: additions`), so the line for the new option can be written in,
as a new line: the steps are told to add under the line an option extends and
never to rewrite it, since a rewritten line waits for a ruling even when it
still says what it said.
the runner reads one mark: an answer that marks a behaviour `spec:
contradicts` and has no CONFLICT line fails the step like a gate (`conflict`
in `gates.md`), naming the marked lines, and the step goes again once with
that at the end of its prompt, to type the contradiction as a CONFLICT line
or mark the behaviour another way. a second such answer stops the run on the
gate. a marked line an earlier step's answer already holds is that step's,
so a later step that quotes it, the plan line as it was handed on, is not
sent back for it; a line it marks itself is. which mark a behaviour gets is
the prompts' rule; the runner stops on a
CONFLICT line whose quote is there, whoever wrote it.

the `request:` line counts only straight after the CONFLICT line. the older
one-line form, `| <the request's words>` after the quote, is still read. the cite may be a range (`TASK.md:51-53`), and the quote is read as one line
across it, with runs of spaces counted as one. a quote that starts at the
cited line and runs on, unbroken, into the lines after it in the same
paragraph, a sentence the file wraps, is read the same way: the question
then cites the lines it covers (`TASK.md:61-64`), and an `override:` may
change those. a range whose quote stands on fewer of its lines is narrowed
to them: `TASK.md:1-4` quoting line 3 alone asks about `TASK.md:3`, and an
`override:` lets that line change, not the range. when the quote stands in
more than one place in the range, the question cites the whole range. a
quote that starts at another line, skips one or runs past a blank line is
not there. the runner checks the quote is
at that line as the run found it: from the start snapshot, so `git show
<start>:<file>` or the bytes of a file that was already loose, never the file
as a step left it. a step cannot make its own cite true by editing the spec
first.

a request that contradicts several spec lines gets a CONFLICT line for each,
the `request:` line under the first. the run stops once, on one question
citing every line (`the request contradicts docs/api.md:3 and
docs/api.md:4`), and each quote is checked the same way: one that is not
there fails the step. an `override:` then lets each cited line change, so
the next go does not stop again on the second one. a CONFLICT line on a
line a ruling the run holds already covers is passed over; the `request:`
words under it still go into the question the other lines stop on.

when the quote is there, the run stops before that step's gates: the journal
says `stopped at <step>` with cause `conflict`, the outcome is `stopped: spec
conflict`, exit 2, and the question is in `question.md` and in the handoff's
"needs the operator" section with the commands that answer it, the third
only in a flow that names a lead:

    agentweft build-feature --resume <run-id> --answer "override: <the new rule>"
    agentweft build-feature --resume <run-id> --answer "request: <what to do instead>"
    agentweft build-feature --resume <run-id> --answer "you decide"

- `override:` lets the request win. the step that stopped runs again, with
  the answer at the end of its prompt and the line `this authorises changing
  TASK.md:3, and nothing else`. in a flow with `spec_files: read-only` a
  `tests` or a `product` step is told one sentence more: `change that line so
  that it says what was ruled, and no other`. a spec file the request or the answer names
  to change, by its exact path in a sentence that asks for it (`update
  docs/api.md and rules/api-shape.md to say so`, never a folder, a glob or a
  sentence with a no or a not), is added to that line. a list of names stops
  at its clause: it holds spec paths only. the first name after the verb is
  its object whatever follows (`update docs/api.md as needed`, `the
  docs/api.md file`, `update docs/api.md examples`, `update docs/api.md and
  tests to match`). a name reached after a comma or `and` may be the subject
  of a clause of its own, and a verb cannot be told from a noun by its
  spelling, so it stays named only before the sentence's end, another joint
  or a word that goes on with it (`to`, `accordingly`, `as well`, `as
  needed`, `where`, `if`, ...): `update docs/api.md and rules/x.md went
  stale` and `..., which stays the reference` name docs/api.md only. a name
  that comes after `the change` (a noun, not the verb) is not asked to
  change, and neither is one no verb asks for (`update the handler and
  docs/api.md stays as it is`). the
  added words are `and every line of docs/api.md and rules/api-shape.md`,
  and a later CONFLICT on a line of one of them carries on instead of
  stopping again. the request is read as it
  was given, without the words a `request:` answer added.
- `request:` keeps the spec. the words are added under the request, which
  stays word for word above them, and the run starts again from its first
  step that is handed the request: in fix-with-test a conflict at the patcher
  goes back to the worker, because the test was written against the request
  as it was. a `request:` that names a spec file the conflict cites (one the
  spec globs name; a cited code or test file is taken as given) is said back
  once, before anything runs (`a request: keeps the spec, and this one names
  docs/api.md. to change docs/api.md answer override: ...`); the same answer
  given again is taken as it is.

either goes into `decisions.md` with the question. an answer that starts with
neither word is refused for a conflict, since it would not say which one
holds.

a quote that is not at the line, a cite of a file that was not there when the
run started, or a line that is not `<file>:<line> "<quote>"` fails the step
the way a gate does (`conflict` in `gates.md`): it goes again once with what
was wrong, then the run stops `gate failed`.

the same stop comes from the runner when a step that writes product code
turns red a test that was green when the run started, run as the start commit
has it (`docs/gates.md`). the why names the test and its assertion:

    spec conflict: tests/test_report.py::test_alphabetical was green when the run started and is red now: AssertionError: assert ['b', 'a'] == ['a', 'b']

the test id is the one pytest gave it, read from its results file, so a
parametrized case is named whole whatever its id holds
(`tests/test_report.py::test_alphabetical[b - a]`, `[two names]`).
`gates.md` has it as a failed `start-tests` line, and the question lists each
such test. `override:` lets the change stand only if it names each test or
quotes the spec line that decides it: the step runs again, and its replay
reads the ruling. `request:` keeps the tests, as above.

## the tests a stop leaves red

a stop can be right and still leave a test failing in the tree: the worker
appended a red test to a supplied file, then the patcher stopped on a
conflict. git only says the file changed. so on every stop, whatever the
cause, the runner runs the tests the run added or changed since it started
(the start snapshot) once each, with the flow's first one-test command, in a
fresh python and with no model asked. each that is not green is named, in the
handoff's "needs the operator" section and so on the console, and the `changed:` line
counts them:

    changed: 1 file, 0 commits (from git, below); 1 test the run added or changed is red.
    ...
    left red when the run stopped (run once after the stop):
    - tests/test_export.py::test_amount_is_a_number: red (assertion)
    nothing was reverted; --on-stop revert-tests puts the test files back to their bytes at the start.

a leg asked to stop (a cancel) starts no process from then on, so its stop
runs none of them: it names each test the run added or changed as not run,

    the run added or changed 5 tests and was asked to stop before they were run, so whether they pass is not known: ...

and its `left-red` line in gates.jsonl says `"ok": false` with the issue
`not run: the run was asked to stop`, never a pass. the cancel's own
journal line, written when the run is closed, takes the leg's start and
what the run spent only when the leg died before it wrote its own end; a
leg that stopped to wait on the operator or wrote its own stop line
already carries both, so the
cancel's line then says cancelled, stamped at the close, with no seconds
of the wait and no spend counted twice.

nothing is reverted by default: the red test is often the most useful thing
the run made. `on_stop: revert-tests` in flow.yaml, or `--on-stop
revert-tests` for one run (over the flow's), writes each test file the run
changed back to its bytes at the start and deletes each one it added, after
the tests ran, and the handoff names the files. a file whose start bytes the
snapshot cannot give back (outside git) is left and named. outside git, or in
a repo with no commit, there is no start to tell a changed test from its
neighbours, so every test in a changed file is run. a stop that changed no
test, or whose new tests all pass, says nothing about it.

a test the run started with is run too when the stop's question names it
(`tests/test_stats.py::test_mean_text`, as a `WRONG TEST:` claim on a start
test is quoted): a fix that turns a wrong start test red leaves it red now,
and the reader of the summary should not have to find that in the question.
each that is not green is listed under its own heading in "needs the operator", and
the `suite:` line says so, before `red first`:

    suite: 1 of 1 gates passed; red now: tests/test_old.py::test_old (a test the run started with); red first: ...
    ...
    red now, tests the run started with that the stop names (run once after the stop):
    - tests/test_old.py::test_old: red (assertion)

one that was red when the run started says so, as the run's own red tests do.
it is never reverted: the run did not change it.

## the run's own commits

a run commits nothing unless its flow says `commits: wip` or `commits:
squash` (`docs/writing-a-flow.md`). with one of those it starts on a branch
of its own, `agentweft/<run id>`, and after each step that changed a file it
commits what that step changed as `wip(<flow>): <step>`.
`runs/<id>/commits.json` keeps the branch, the commit it started from, the
branch it was started on and each step's commit with its files. `squash`
folds the step commits into one once every step has passed, its subject the
flow and the task's first line, its body the step commits it replaced,
its tree the last step commit's, renames and deletions included; your files
and your index are left as they are. a run
that stops keeps its step commits, and `--resume` carries on on the same
branch and squashes at its end; a resume with the place on another branch
refuses and names the run's. so does a step commit when the place has
left the run's branch mid-run, and a squash then is skipped, the handoff
naming the branch the place was on (or what git said, when it could not
squash): your branch is never committed on or
reset.

the handoff's tests and checks get one more line:

    - commits: wip on agentweft/build-2026-01-22-091402: tester.md 3f1c0a9e2b7d, worker.md 9a0e44c1d5b2, started from main; tests in 3f1c0a9e2b7d before the first product code in 9a0e44c1d5b2

the second half is the order as the commits show it: the first commit that
holds one of the red proof's test files, and the first that holds product
code. it is evidence beside the gates and no gate reads it, so a run gives
the same verdict whether it commits or not.

## reading it from an agent

`python mcp_server.py` exposes the journal, the weekly rollup, the gate results
and every recent run as resources. see `docs/mcp.md`. that turned out to be the
half of mcp i use.

## why, not just what

the journal says a run failed at the reviewer. it cannot say why the reviewer
is there, or why the retry count is three. `agentweft/orchestrate/decisions.py`
keeps that: one entry per decision, the decision as a heading and the reason
under it.

    # decisions

    ## 2026-09-24 14:03  keep three retries

    the provider's limit resets each minute, and three spans it.

it is a file in the codebase being worked on, not under `runs/`, so it goes
through review and history like the code it explains. `record(root, decided,
why)` appends to `<root>/decisions.md` and refuses an entry with no why;
`read(root)` gives every entry back, oldest first. a line of a why that has
the form of an entry's heading, a pasted entry say, is written with a
backslash before it and read back without, and one whose date is no date is
text. entries are never
rewritten - a decision that turned out wrong gets a later one saying so.

the runner writes one in a resumed run's own folder, when it carried on over
an edited flow or an edited step output, and one in the place for every
`--answer` to a step's question (above). it reads the one in the place: every
step is handed the entries on record, and the run's `handoff.md` lists them
and holds a changed pre-existing test or spec file against them.

## what is known about a file

decisions.md is one flat list. `agentweft/orchestrate/facts.py` keeps the
other half: what is known about one file, one folder or the whole project,
and why, keyed to where it holds. it sits beside decisions.md, under
`<root>/facts/`:

    facts/pkg/parse.py.md     the facts of pkg/parse.py
    facts/pkg/_folder.md      the facts of everything under pkg/
    facts/_project.md         the facts of the whole project, and the globs

one entry, newline sections, never a `|`:

    ## F-0007 live
    scope: pkg/parse.py
    kind: convention
    label: important
    claim: every user-facing error is raised, never printed here
    why: the spec's one-line stderr rule; a print here broke it in one run
    anchor: pkg/parse.py:12-19 sha256:<the hash of those lines>

the status is `live`, `stale`, `superseded` or `retired`. a scope is a file
path, a folder ending in `/`, a glob (`**` crosses folders, `*` does not) or
`.` for the project, one per `scope:` line, as many as hold; backslashes read
as `/`. `lookup(root, path)` hands back the live and stale facts that hold
for a path, nearest first: the file's own, then each folder up from it, then
the globs, then the project's. where an entry sits under `facts/` is for a
person to find it; every entry is read.

at the start of every run, before the run takes its start snapshot, the
runner heals the store: each anchored fact has its lines hashed again (line
ends read as `\n`, so a CRLF checkout hashes the same). the same text where
it was is nothing; the same text in exactly one other place moves the anchor
there (`healed: <day> moved 12-19 to 30-37`); anything else marks it `stale`
with the day and why (`stale: <day> lines changed since it was anchored`).
a fact whose file is gone is `stale` on the first run that finds it gone and
`retired` on the second. a stale fact whose lines read as anchored again is
`live` once more. each change is printed as `facts: F-0007 moved: ...`. a
fact with no anchor is never stale by content. nothing else in an entry is
rewritten.

between runs the files are yours to edit. a line you write inside an entry
that is not a `key: value` field, a note or a list say, stays where you put
it whenever the runner writes that file again (a heal, a count, a new fact
beside it); only the blank lines that end an entry are the runner's. a
decision you write is handed as the project's way with no `source:` needed;
one whose source names a `decisions.md` stamp no entry there has is handed as
a claim nobody ruled.

no step writes a fact. the runner writes them, from the FACTS block of a
flow's retro (`docs/writing-a-flow.md`, section 10), each held to the record
first (`docs/guardrails.md`, "the facts only the runner writes"), with its
`source` and `written: <stamp> by runner from retro`. two more files sit
beside the entries and hold none: `facts/INDEX.md`, which the runner renders
after every write it makes, a line per live fact by scope and the stale ones
apart, and `facts/PROPOSED.md`, the retro's guards and doc changes that
could not be kept as a nice-to-do ticket, each with why, and the guards a
recurring fact is owed, for the operator. no other file of the tree is changed
for the retro (`docs/writing-a-flow.md`, section 10). every `.md` file
under `facts/` is the store's, those two names included; any other file
there is the project's own and the runner leaves it alone.

a step is handed the facts for the files it is handed, in its brief
(`docs/flows.md`, "the brief the run keeps"), and its line in `steps.jsonl`
names them as `facts_attached`. once the leg has ended, after its retro, the
runner adds to each fact's `seen: ... attached <n>` the steps of the leg that
were handed it: a count written while steps run would be a change to the
place under them. a fact with a `check:` is held to it after every step
that changes its scope (`docs/guardrails.md`, "a fact's check"), and the
same end of the leg adds `honoured` for each step whose change kept it and
`contradicted` for each that broke it, and retires a nice-to-do the leg did
or counts one it was handed and did not take (`docs/guardrails.md`, "a
nice-to-do").

in the shipped build-feature flow the second reviewer reads the facts it is
handed as the project's documented way: a change that departs from one, or
from the spec's layout or the code beside it, is a redo with a `CONVENTION:`
line quoting what it goes against (`docs/writing-a-flow.md`). a pass that
sends the work back on its own `VERDICT: redo` with a `CONVENTION:` line
that names a fact by its id adds one to that fact's `contradicted` at the end
of the leg, once per pass whatever the number of lines; a `CONVENTION:` line
on any other pass counts for nothing.

### what a step considered

`runs/<run-id>/facts-considered.jsonl` is only there when the place had live
or stale facts as the run began. it has one line per go of a step, a task of a
fanned step its own, joined to the step's line in `steps.jsonl` by `seq` and to
`facts-read.jsonl` by `sessions`. a go the provider never answered has its line
too. it is a record for the operator: no run reads it back, no step is handed it
and no gate looks at it. it holds no fact's words, only ids, paths, numbers and
the words here:

    {"seq": 4, "step": "worker.md", "task": null, "sessions": ["<id>"],
     "store": 77, "brief": true, "sent": true, "prompt": 33810, "chars": 1910,
     "files": [["pkg/parse.py", "task"], ["TASK.md", "spec"]], "files_more": 0,
     "facts": [["F-0041", 0, "handed", "why"], ["F-0007", 2, "cut"]],
     "facts_more": 0,
     "docs_cut": ["docs/data.md"], "docs_more": 0}

- `store` is how many facts `facts-index.json` holds. one that is in the index
  and on no line was reached by no file, unless `facts_more` counts some.
- `brief` is false for a step with the brief off, which looks nothing up.
  `sent` is false for a go that carried its own session on: the brief was in
  that session already.
- `prompt` is the characters sent, `chars` the ones of the facts shown with
  their headers, as the brief's cap counts them.
- `files` is each file the go was handed and what named it first: `task`,
  `spec`, `steps` (a step before it) or `own` (a fanned task's own FILES).
- `facts` is each fact those files reached, in the order the brief takes them:
  the id, how near it holds (0 the file itself, 1 its folder and one more for
  each folder up, 1000000 a glob, 1000001 the project, null for a ticket
  handed by name) and what became of it, `handed`, `cut` at the size cap or
  `project`, one past the two project-wide facts a brief shows. after that
  comes `changed` when this run changed the lines it is anchored on, `stale`,
  or `by-name`, where it holds, and for one handed with more than its claim
  `why` or `whole`.
- `docs_cut` is the project's docs that name one of the files and were left out
  at the docs' cap.
- a line holds at most 64 files, 200 facts and 64 docs. `files_more`,
  `facts_more` and `docs_more` count the rest.
- `unread` is only there, `true`, when the facts could not be looked up: an
  empty `facts` then says nothing of what holds.

a line that cannot be written is said once on the console and ends nothing.

## what it does not do

a resumed run writes its own journal lines, so a task that stopped and was
picked up shows once per leg; the `resumes` column is what ties them together.

a step stopped while it was being redone is told on resume why it goes again,
the review that sent it back or what its gate said, when a provider's limit, a
kill, the budget or a fault stopped it. after a gate, a park or an answer it is
handed the step before it in the flow, not the review, and the redo count
starts again.
