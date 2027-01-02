# how a flow is put together

(adding one: `writing-a-flow.md`. the journal and --resume: `journal.md`.)

a flow is a folder under `flows/`. nothing outside that folder knows anything
about it, which is the point: adding a flow should not mean editing python.

the folder's name is the flow's name, and a few names are kept for commands
agentweft is to grow: `status`, `events`, `questions`, `answer`, `cancel`,
`resume`, `report`, `capabilities`, `doctor`, `check`, `provider`, `mcp`, `acp`,
`settings`, `size`, `client`, in any case. a flow folder with one of them is
refused by a run, `show` and `step`, and `list` marks it.

## the files

    flows/weekly-digest/
      flow.yaml          what the steps are and how long they get
      planner.md         what this flow asks of the role, and nothing else
      worker.md
      merge.md
      reviewer.md
      instructions.md    rules that apply to this flow only. may be left out

## the task a run is given

a flow that works on whatever it is pointed at says where that goes by writing
`{TASK}` in its own words:

    # worker

    this step writes the failing test; a later step makes the fix.

    the bug, as it was reported:

    {TASK}

the flow's own instruction comes first, and the line right above `{TASK}` only
labels what follows: an order there reads as part of the request, and a step
then quotes it as the operator's words.

then one flow serves every bug:

    python run.py fix-with-test --task "add(1, 2) returns -1"
    python run.py fix-with-test --task-file bug.md

`code-review` writes it in `instructions.md`, so the diff to review reaches
its worker and the reviewer that holds each finding to a line of it:

    git diff main > change.diff
    python run.py code-review --task-file change.diff

nothing in that flow changes the diff, so its reviewer is told that
`VERDICT: redo` sends the findings back to be done again, and that a defect
in the diff is a finding to keep under `VERDICT: ok`.

`--task-file` is read as UTF-8, a byte order mark dropped. the text goes in
exactly where `{TASK}` is and nowhere else: in a step's own file it reaches
that step, in `instructions.md` it reaches every step. a fanned-out flow that
names it in `planner.md` hands it to the planner, and the workers get the
plan. `{INBOX}` and friends are put in first, so a task that quotes one keeps
it as written. `{TASK}`, `{BRIEF}`, `{SPEC_AT_START}`, `{SPEC_DIFF}` and
`{PLAN}` are
then put in together, in one pass over the step's own words, so a task, a
quoted line or a spec line that holds one of those spellings reaches the step
as it was written.

the run is refused, before anything is called or written, when:

- the flow has no `{TASK}` and a task was given: it would go nowhere
- the flow has one and no task was given: a worker told "the bug, as it
  was reported:" with no bug under it answers anyway
- both switches are given, or the task is empty, or the file is missing or
  not UTF-8

the task is kept as `runs/<id>/task.md`, every `steps.jsonl` line names it
(`"task_file": "task.md"`, null for a run without one), and a parked run's
`handoff.md` carries its first line. `--resume` carries on with it, so the
command in the handoff needs no `--task`; a resume told a different one is
refused. `python run.py show <flow>` says which files take it.

the mcp `run_start` tool takes an optional `task`, an eval case gives one as
`task:` in case.yaml or a `task.md` beside it, and `cron.py` skips a flow that
takes a task, saying so, since it has none to give.

## the goal beside the task

`--goal "<text>"` or `--goal-file <path>` (UTF-8, a byte order mark dropped)
says what problem the run solves, the why beside the spec's what. it is kept
as `runs/<id>/goal.md`, apart from the task and from every spec file, so no
step can cite a goal sentence as a spec line. with a goal, every step the
runner calls ends its own words with it once ("THE GOAL. the problem this run
solves ..."), asked to name the part of its work that drives it and the one
thing it was handed that it doubts most; the business analyst consult is
handed it beside the request; the handoff's carry forward section names its
first line. the retro and a lead that runs no step of the route are not
handed it. `--resume` carries the goal the run started with, and refuses
another. an empty goal is no goal, and with none nothing is added to any
prompt.

## the spec as the run found it

a reviewer called after a step edited the spec, and handed only the spec as
it is now, reviews the change against the edit it was there to catch. so a
step's own words can name two more values, filled each time the step is
called:

- `{SPEC_AT_START}`: every spec file (`TASK.md`, `SPEC*.md`, `docs/spec*`
  from the top of the place, or the project's `spec:` list) as the run found
  it, under its path, read from
  the start commit, or from the start snapshot for a file already loose, and
  never from the work tree
- `{SPEC_DIFF}`: what has changed in them since, as a unified diff, or
  `(no change: ...)`

a flow whose prompts name either takes the start snapshot even without
`spec_files:`. the reviewers that ship with `build-feature` and
`code-review` read them.

- `{PLAN}`: the `- behaviour:` lines of the answer of the flow's lead step,
  each with the indented lines under it, as written and outside code fences
  (on a resume after the lead ran, read from the leg it ran in). a flow whose
  lead runs no step of its route, or that names none, gets "(no plan step in
  this flow ...)", and a plan with no such line says so, never an empty
  section. both reviewers of `build-feature` read it, so each planned
  behaviour is checked for code and a test.

a step whose own words name one of them and ask for a verdict is held to it:
an `ok` while the spec has moved is a redo, unless each line that moved,
added, removed or rewritten, is quoted by an entry in `decisions.md` (the
same quote that lets a spec line change, `guardrails.md` "the spec files").
in a flow with `spec_files: additions` an added line is allowed, so only a
removed or rewritten one counts there; under `read-only`, or with no
`spec_files:`, every moved line does. the reviewer's answer goes back with the lines named, `TASK.md:4` and so on,
and the step it sends back to puts the spec back or asks for a ruling. a
reviewer's own redo stays its own.

## the brief the run keeps

every step starts in a fresh session, and a handoff that only names the files
it read sends the next step to read them again. so the run keeps a brief and
every step's rules carry it as `{BRIEF}`, with the words to start from it and
open a file only for what it does not show, for lines about to change, or for
a quote in doubt:

- rules: each MUST NOT MISS line as it stands now (`docs/journal.md`), with
  the `path:line` it names quoted
- facts: each step's first DID line, and each VERIFIED claim the step's
  transcript backs, with the command it was checked with; a claim with no
  transcript to check it against, or with no output quoted, is not a fact
  here
- lines read: each READ line, `path:lines - what mattered`, with those lines
  quoted from the place as it is when the step starts, 12 at most per line.
  only a file git tracks, or one the run made, is quoted: one that was there
  untracked when the run started (an ignored `.env`, a local file nobody
  committed), one git ignores when the brief quotes it (a `.env` the run
  made), or anything in a folder git ignores or does not track, is named
  without its lines, since the brief goes into every later prompt and onto
  disk. a file that may hold a credential is never quoted, whether git tracks
  it or not: one named like one (`.env`, `.env.*`, `*.env`, `.envrc`,
  `.netrc`, `.pgpass`, `.pypirc`, `.npmrc`, `.git-credentials`,
  `.htpasswd`, `.dockercfg`, `.my.cnf`, `.s3cfg`, `.boto`, `.vault-token`,
  `.vault_pass`, `credentials` (alone, `.json`, `.toml`, `.yml`, `.yaml`),
  `auth.json`, `api-token.json`, `secrets.json`, `local.settings.json`,
  `appsettings.json`, `appsettings.*.json`, `launchSettings.json`,
  `web.config`, `app.config`, `web.*.config`, `connectionStrings.config`,
  `nuget.config`, `*.pubxml`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.ppk`,
  `*.jks`, `*.keystore`, `*.kdbx`, `*.tfstate`, an ssh key, `id_rsa`, and a
  backup of any of them, `id_rsa.old`), one in an ssh or
  cloud credentials folder, and anything under `.git/`, judged by where a
  link leads. a `.env.example` (`.sample`, `.template`, `.dist`,
  `.defaults`), another `id_` name and a `.key` named for a language in a
  folder of translations are quoted, unless the file holds a token of a known
  shape; so are an `appsettings.example.json` and the `auth.json` or
  `secrets.json` of a folder of translations. the line that names
  it stays, with `(not quoted: it may hold a secret)` under it, and so for
  every line of a file agentweft puts in a prompt: a fact's anchored lines,
  what a fact's check found, a cited line handed to a consult and a line of
  the project's docs; in a file of any other name the brief leaves out only
  the lines that hold a token of a known shape, a connection string with its
  password written out or a secret a name is set to (`gates.md`), or are part
  of a private key, each marked the same way

a step gets what the steps before it in the flow's order found, so a step
asked again with nothing new above it still gets the same prompt and the
cached answer. a step sent back replaces what its earlier go said. the brief
is capped at 8000 characters, about 2k tokens; what does not fit is named at
its end. the whole of it is kept as `brief.md` in the run's folder. a run
picked up with `--resume` builds it again from what the earlier legs' steps
handed over, as their `steps.jsonl` lines kept it.

the brief opens with the project's facts (`journal.md`, "what is known about
a file") for the files the step is handed: the paths the task names, the spec
files, the paths the steps before it named on their MUST NOT MISS, DID and
READ lines, and a fanned task's own FILES. so the first step is handed the
facts of what the task names, and a later step that an earlier READ line
sent to `pkg/cli.py` is handed the facts of `pkg/cli.py`, of `pkg/` and of
the project. each comes as one line: its id, scope, kind and label, and its
claim, whole or not at all (`providers.md` says how a claim is read off its
entry). once every fact that fits has its line, the whys of the ones to hold
to take the room left, in the same order. one line under them says that the
whole of a fact, its source, its anchored lines and why its check was refused
(`unchecked:`) too, is in its file under `facts/`. a fact the request names by its number (`F-0007`), and a ticket the
plan folded, comes whole at once, with its why, its source and, when it is
live, its anchored lines quoted from the place as it is now (the same rules for
what may be quoted), or as its line when that does not fit. live ones come
first, and among them the operator's rulings: a decision whose source names a
`decisions.md` stamp no lead's entry has too, or one the runner did not write,
and a convention or a why whose `written` line names another than the runner.
the line says whose word it is (`the operator's`, `per the operator`,
`the operator's or a lead's`, `a lead's`, `a step's`, `unsigned`). then the nearest first: a file's own, then each folder up from it, then
the globs, then the project's; within one of those `important` ones come
first, then the most honoured. at most two project-wide facts (scoped `.`,
or a glob such as `**` that matches every file) are handed to
one step, the rest named by id and file for the step to open. a stale one
comes after them, marked on its line `possibly stale` with why and the day, or
`changed in this run` when the run itself changed the lines it is about.
they are handed under five headers, by what they are: the project's way to
hold to (a decision, a convention, a why), the claims nobody ruled (a decision
whose source names a `decisions.md` stamp no entry there has, or one the
runner wrote whose source names no stamp, step or run; one with no
`written: ... by runner` line is the operator's and stands as written), never a
rule and marked `nobody ruled it`, here and on a read, what is open on those
files (a fact labelled `investigation`, an open question no ruling settled, or
`pins`, tests that pass without the change they came with), handed as open
and never as a rule, known trouble (a defect left as it was, a gate that
could not do its job), and the tickets standing beside the request (a
nice-to-do, and a defect an earlier run left, `guardrails.md`, "a ticket"),
each in that order. none of those is the run's work unless the request names
its number: they are handed to be reported where they bear on it. the
planner touches no file, so it is also handed the live tickets the request
names, then those on a file the request or the text of a spec file names, the
three first at most and 2000 characters of
them, a cap of their own past the facts'; a later step is handed that way only
the ones the plan folded, or, in a flow with no planner, the ones the request
names. the
planner, `planner.md`, takes the ones the request names into the plan on one
line (no other step's is read), `fold: F-0003`; the line goes
in `steps.jsonl` as `folded` (only tickets it was handed and the request
names) and `fold_why`, and
every step after it is handed those marked `(folded into this run's plan)`:
the step that changes the file does each with its change and names its id
on a DID line; the run's reviewers hold one like any planned behaviour.
a step that writes no tests may also name test coverage it sees missing, one
line each, `coverage: <file> - <what no test checks>` (the build-feature
planner is told it may): the line goes on its line in `steps.jsonl` as
`coverage`, every step whose grant is `writes: tests` after it is handed the
list at the end of its prompt to steer its cases, its own cases standing,
and the retro is handed it to keep a nice-to-do for what the run's tests
left uncovered.
every step that writes tests (`writes: tests` or `writes_tests: true`) is
also handed, at the end of its prompt, the tests already near the change
(`runner/testmap.py`), at no model cost: each test whose file mirrors a
product file the task or the planner's answer names (`test_<name>`,
`<name>_test`, `<name>.test`) or imports it, nearest first, by tier from its
folder or file name (`integration`, `e2e`, else unit), python tests by id, a
javascript test by its title, capped at 40 ids and 1500 characters with the
rest named by file. the tester, the fix worker and the patcher are told a
case a listed test already checks is an update of that test (a new
parametrize case or a new function in its file, named with its id); the
test-edits check passes such a case added to a start test as `extends`
(`gates.md`). handoff.md says what came of it under `changed:`, as `tests:
added <n> to files the run started with / added <m> in new files / changed
<k> the run started with / in files <files>`: python tests added to a test
file the start commit held, tests written into a file the run made, and
tests the start commit held that the run changed (each listed under the
rulings), read by test id from the start commit and the tree.
when the run's red proof is a supplied one (a red-test gate saw a test the
run started with, unchanged, fail, and it fails on an assertion on the start
commit too: the handoff's `red before any product code: ... supplied`), each
later step that writes tests is also told that test is the proof of the
fix, named by its id, and to add a case only for a boundary or an error path
it does not name. the runner reads that from the proof record, never from a
step's words.
they are capped at 2000 characters inside the brief's 8000; the ones that do
not fit are named by id and the file they are in, for the step to open, in at
most 300 characters, and the rest of them counted. a
place with no facts gets the brief it got before.

after the facts come the project's own docs for those files: first the files
`project.yml` lists under `read_first` for the step's role, by path (one not
in the place marked so; one outside it, or a path on the machine, counted and
never named), then each doc of the place that names a file the step is
handed, with the lines that name it quoted from the place as it is now. the
doc nearest the file comes first: beside it, then each folder up, then the
rest, instruction files first within one of those. at most 3 docs and 1500
characters of them; the rest are named on one line of at most 300
characters, the ones past it counted. a quoted line that names a path on the
machine is not quoted. `decisions.md` is not one of those docs: its rulings
reach the step under their own header. with `lane: off` no doc is searched; `read_first`
still reaches the step. the docs handed go on the step's line as
`docs_handed`.

`brief: false` on the flow, or on one step, sends no brief and no facts: the
step starts from the handoff of the step before it, and opens the files
itself. a step's
own `brief:` wins over the flow's. on is the default, and the run keeps
`brief.md` either way.

## flow.yaml

    name: weekly-digest
    steps:
      - role: planner
        prompt: planner.md
        tier: standard
      - role: worker
        prompt: worker.md
        fanout: true
      - role: merge
        prompt: merge.md
      - role: reviewer
        prompt: reviewer.md
        tier: strong
        tools: [read, grep]
    schedule: sunday
    timeout: 420
    retries: 3
    workers: 4

a key nothing reads is refused when the flow loads, with the key it was
probably meant to be: at the top, on a step, inside `promises`, `context`,
`preflight`, and on a gate, where an unknown gate name is refused with the list
of the ones there are. a misspelt gate used to load and fail only after its
step had run and been paid for.

`steps` runs in order. each step gets the previous step's output appended to
its prompt unless it says otherwise, which is the whole chaining mechanism.
on top of it goes the previous step's HANDOFF block, parsed: the constraints
in force, what it assumed and doubts, what it verified and how, what it read
(see "what each step hands over" in `journal.md`).

`role` is what a step IS and `prompt` is only where its words are kept, so one
role can be two steps with a file each. that is how a flow runs a reviewer
twice from two fixed positions - one told to cut, one told to say what is
missing. that is a shape a flow can take, not a measured gain: no run here
has compared two fixed positions with one reviewer. both steps get the
role's contract out of `agentweft/roles/library/`; what differs is the flow's
own file. a pair like that wants a step after it that ends the argument, which
is `reports` below.
`examples/personas` is the whole shape in four steps.

`tier` on a step is a class of work - `light`, `standard`, `strong` or
`frontier`, cheapest first - and never a model id. the planner is cheap and the
reviewer is not, and that is a fact about the steps rather than about whichever
model is current this quarter. which id a tier resolves to is the connector's
map (`providers.md`, "tiers"), and a `provider:` block whose `provider:` names
a connector is on that connector; a step on no connector that asks a tier is
refused, naming the connectors file, unless its `provider:` block names a
`model`, which answers the tier (a tier from the run drops that model, so it
is still refused there). a step that says nothing gets whatever
the flow's provider is configured with, which is the normal case. `tiers:` at
the top of the flow gives a tier to a role at every step it runs, under a
step's own `tier`, and `--tier-for` or `--model-for` on the run is over both
(`providers.md`, "a model per role"). the old key `model:` and the old words
`high`, `mid` and `low` are refused, each with the one it became.
`python run.py show <flow> --resolved` prints who would serve each call and
what it would ask, at $0 (`providers.md`, "connectors").

`agentweft/providers/tiers.yaml` is the tier table: each tier mapped to a full
model id per built-in connector, and the ask each shipped flow's roles start
from, with the record that ask stands on or `unmeasured`. `python -m
agentweft.tiers check` holds it (every id priced, each the newest of its
family the price table prices, every tier mapped, the ladder cheapest first,
every shipped flow and role named) and the suite runs it. a model of a mapped
family newer than its tier's id that the price table does not price runs
unpriced and moves no tier until its price is in the table: `agentweft
doctor` says so for a step that asks for it, and `spend` once per such model that answered a
step or a fanned step's task, with how many answers it gave (`notice: <model>
is newer than <id>, the model the <tier> tier maps, ...`). a
run reads its map: a tier asked of `claude-sub` or `claude-api` takes the id
the table names, unless the operator's file maps that tier on the built-in's
name. a run reads one default ask, the retro's: `frontier` in every shipped
flow, a stated default its evidence says nothing has measured yet. it is the
retro's ask when the run's `--tier-for retro=<tier>` or `--model-for` names
none; on a connector whose ladder marks no `frontier` it takes the strongest
mark the ladder has, whatever tier that is, and says so on the run's table
(`fell from frontier: <name> maps no frontier, so the strongest it maps`), as
a warning in `agentweft doctor` and in one line of the run's head; on a
ladder with no mark at all it takes the provider's own model, said the same
three ways (`fell from frontier: <name> maps no tier` on the table, `runs on
the provider's own model` in the doctor warning, `ran on the provider's own
model` on the head), and on an adapter with no model of its own that refuses
the run;
on no connector, or in a flow the table does not name, it asks nothing. a
`frontier` the run asks for is never moved: an unmapped one is refused. the
other default asks record what the provider picked and are not read.

`provider` on a step is a provider block, or the name of a connector beside
its `tier`: `claude-sub`, `claude-api`, `stub`, or one the operator's
connectors file declares; a flow or `project.yml` names a connector and never
declares one (`providers.md`, "connectors").
two steps of one run may name two connectors, each started with its own
credential.

`effort` on a step is how hard its model thinks: `low`, `medium`, `high`,
`xhigh` or `max`. `efforts:` at the top of the flow gives a level to a role,
under a step's own `effort`, and `--effort-for` on the run is over both. a
step sent back goes again one level higher (`providers.md`, "how hard the
model thinks").

`sacrifice:` at the top of the flow is what a run gives up, in order, when
its budget plan does not fit the cap: steps or roles, one per line, never one
that guards the tests (`guardrails.md`, "what a flow gives up when it does
not fit"). two more shapes are known and refused when the flow loads, because
only measured runs can say what they cost in quality: an entry `{down:
<role>, rungs: <n>, floor: <tier>}`, which would move a role down its
connector's ladder instead of cutting it, and `presets: {<name>: <k>}` at the
top, a named cut point at the list's first k entries. until a measured line
backs them the list holds cuts only.

`verbosity` on a step is how much it says back: `normal`, the same as saying
nothing, or `terse`, which adds `agentweft/fragments/terse.md` to the step's
prompt and caps its answer (`writing-a-flow.md`, "say how hard a step thinks
and how much it says"). a terse step that may write a file is refused when the
flow loads.

`tools` on a step is what it may touch: any of `read`, `grep`, `write`,
`edit`, `shell`, `browser`, and the checker refuses a word that is not one of
those. it is not a sandbox of agentweft's own, and `guardrails.md` is exact
about the difference - the grant is put into the step's prompt, handed to
`claude` as the cli's own permission flags (`providers.md`), and the step's
answer is read back against it. a step with no `tools:` that says it writes
tests, product or spec is granted by that ("what a step writes", below). a
step that says neither, or says `writes: none` and no `tools:`, has declared
no boundary, nothing is passed and nothing is checked; `tools: []` is a step
saying it may touch nothing, which is a boundary: `claude` gets no tools at
all, and the answer is checked. every shipped reviewer, and build-feature's
planner, is granted `[read, grep, shell]`, so it can run the command that
reproduces a finding or reads the project's history.

`police: on` at the top of the flow reads what each step did with its tools
off its transcript once it answers, and stops the run off task on a call
outside its grant, an install, a host that is not this machine, a secret
file, or an instruction it read and then followed. `network:` says which
installs and hosts a shell call may reach: `installs`, `any`, or a host per
line. off unless a flow says on. `police: shadow` reads the same and stops
nothing: every hit is written to `police.md` and the handoff, and the run
goes on (`guardrails.md`, "the off task check").

`investigate:` puts one step in front of the flow's own, `investigator.md`,
which finds the cause of the task and everything it reaches before anything is
written. `off` is the default and the flow exactly as it was. `cause` asks for
`CAUSE:` (the line and why), `SITES:` (every place sharing the cause, one
`file:function` a line, no code), `FEEDS:` (the commands and callers the
change feeds), `RELATED:` (other defects seen on the way), `ROOTED: yes|no`,
`RULED OUT:` and `REPRO:` (the command actually run). `plan` asks for all of
that plus `TESTS:` per affected command and `DECISIONS:` for the operator. the
step is granted `[read, grep, shell]`, must produce `CAUSE:`, and stops the
run there when no site has a file and a function or there is no `ROOTED:`
line. `ROOTED: no, <what is unknown>` parks the run for the operator instead of
fixing a guess; editing that step's output and resuming is how to hand it the
missing piece. every step after it is handed the labelled lines and nothing
else, in place of the raw answer. `RELATED:` and `DECISIONS:` never reach the
fix: they are added to the run's saved output. it takes the task, so a flow
with `investigate:` on takes one. a flow file that writes `{SCOPE}` gets
what a patch may touch there: what the test reaches when nothing was
investigated, the named sites when something was (`fix-with-test/patcher.md`).

`auto` is `cause` held back until the flow's first own step shows it needs
one: its red test failing a second time, or its handoff naming more than one
cause under `DID:`. then the step runs once, the first step runs again with
the labelled lines, and the run's `decisions.md` says what switched it on. a
run that never shows either never pays for the step, and a red test that
fails again after it stops the run as it would without it.

`verify:` is `judge` or `off`. `judge` runs the flow's steps of role `verify` as
written, `off` takes them out when the flow loads, and a flow that does not
say runs them as written. it is for a flow whose promises are all gates on the
steps before, where the judge can only fail what the programs passed:
`fix-with-test` ships `verify: "off"` (`gates.md` has the why, and
`writing-a-flow.md` how to write promises a gate can show).

`fanout: true` on a step means the step before it produced a list of tasks,
and every task gets its own call instead of the whole list going to one
worker. the results are joined in the order of the list, so a fanout step
almost always wants a merge step after it. a task is a block, one item per
line:

    TASK: <what to do>
    FILES:
    - <a file it touches>
    - <another>

it runs to the next `TASK:` line or the first blank line, and the worker is
handed the block as it is. lines with a `|` in them are not tasks any more. a
list with no task stops the run at the step that wrote it, `failed at <that
step>` with `no tasks:` at the start of the why, and `--resume` asks that step
again.

the tasks work in one place, so FILES is what keeps them apart. tasks that
name no file in common run side by side, up to `workers` at a time. tasks
that name the same file, directly or through a third task, run one after
another in plan order. a path is compared as the place spells it:
`src/../a.py` is `a.py`, and on windows and macos `A.py` is `a.py`. a FILES
list after a blank line still belongs to the task above it, when that task
has none.

the runner hashes the place before and after each task, and after the fan it
stops the run, cause `overlap`, outcome `stopped: tasks overlap`, naming each
file and task:

- a task wrote a file it did not name (`task 2 wrote c.py, which it did not
  name`).
- a file was written by two tasks, in turn (`a.py was written by task 1 and
  task 3`).
- a file changed while two tasks ran side by side and one of them did not
  name it (`a.py changed while task 1 and task 2 ran side by side, and task 2
  did not name it`). the hashes cannot say which of the two wrote it, so it is
  not put on the one that named it. a fanned step whose tasks write files
  therefore wants `workers: 1`: one task at a time, every change is its own
  task's. side by side is for tasks that read.

a file is written when its bytes changed; one written back as it was is not
seen. files git ignores, bytecode and the run's own `runs/` folder are left
out. a run that stopped in the fan (on an overlap, a crash or an outage) is
carried on against the place as the fan first found it: a file that changed
since then and that no task names stops the carried-on run too, until it is
taken out or a task names it.

`reports: [worker, reviewer]` on a step names the steps whose output it is
handed, instead of only the one before it. it is the other kind of many:
`fanout` is one role in copies and `merge` stitches those copies back together,
while a step with `reports` is given several different roles' work and has to
decide between them. each report arrives under the name of the step that wrote
it, because a judge that cannot tell whose report is whose can only average
them. the conflict table out of `agentweft/orchestrate/agents/architect.md`
goes with them, and `agentweft/roles/library/judge.md` is what the role itself
is told.

a name in that list is a ROLE or a STEP. a role stands for every step that
declared it, a step stands for itself and is its prompt file without the
`.md`, and in a flow whose files are named after their roles the two are the
same word. so `reports: [reviewer]` over one reviewer is the one report it has
always been, and over a pair of them it is both, under a name each - which is
the only form a judge can do anything with. `reports: [reviewer-minimalist]`
names one of the pair. the same step named twice arrives once. a name that is
neither a role nor a step earlier in the same flow is refused by the checker.

`writes:` on a step is what it writes, one of:

- `tests`: test files only.
- `product`: product code and tests. the spec files too under
  `spec_files: additions`, which then holds what it adds, or when a ruling
  in `decisions.md` quotes every spec line that moved. under `spec_files:
  read-only` both may change the spec lines an `override:` of the same run
  rules, and no other (`guardrails.md`, "the spec files").
- `spec`: the spec files only, created or changed: `TASK.md`, `SPEC*.md`
  and `docs/spec*` from the top of the place, or the project's `spec:` list
  in `orchestrate/project.yml`, or the `spec_globs` setting (`gates.md`).
  an analyst or planner that writes the spec down. not allowed with
  `spec_files: read-only`.
- `none`: nothing.

the runner holds the order: a product step does not start before the run
holds a red test (`docs/gates.md`, "no product code before a red test"). and
it holds each step to what it said. the tests, the spec files and the
product code are hashed before the step's first go and after each go, by
content and never by time, so a commit hides nothing. a step that changed
what it did not say it writes fails its `writes` check with the files named:
it goes back once to put them back, and the run stops `gate failed` if they
are still changed. a test runner's own files (`conftest.py`, `pytest.ini`,
`.coverage*`, `.hypothesis/`, `.pytest_cache/`) are none of the three and
never count. a report a test run writes counts like any other file unless git
ignores it. a step with no `writes:` is not checked.

a step with no `tools:` of its own is granted by what it writes. `tests` and
`product` get `read, grep, write, edit, shell`: writing code and running its
tests, no browser. a shell can write any file, so with `claude` the
shell-write hook refuses its writes and files are written with the write
tools (`providers.md`, "a shell step writes files with the write tool"). a `spec`
step gets `read, grep, write, edit`: no shell and no browser. `none` gets no
grant, so the host decides, as for a step with no `writes:`; give it a
`tools:` line to fence it. with the `claude` cli a grant is a fence, the
other tools are not there (`docs/providers.md`). the cli cannot hold an edit
to a path, so which files is said in the step's prompt, the spec globs one a
line, and checked after the step as above. a `tools:` on the step is used
instead.

`writes_tests: true` on a step means it writes the tests around the change
once the change is green, and it is sent `agentweft/fragments/tests.md` after
its own words: every behaviour, input class, output shape, error path, caller
and option pair the change reaches, each case once, expected values from the
spec and never from running the code, and a `NEEDS:` line for a case the spec
does not decide. the levels go in as values, one line each: unit always;
integration from `tests_integration` at the top of the flow - `true`, `false`,
or `auto` (the default), which is on where the project has an entry point
(`[project.scripts]` in `pyproject.toml`, a `__main__.py` at the top or in a
package one level down, or a `main.py`); e2e from `tests_e2e`, off unless the
flow turns it on. a level that is off is named in the prompt as one not to
write. `fix-with-test` marks its patcher, `build-feature` its worker. the step
that writes the first tests is not marked: the fix-with-test worker writes the
minimum that fails for the reason the report gives, and the build-feature
tester one test per planned behaviour and nothing beyond them. the
fix-with-test worker still looks for every place the symptom can come from
before it writes that test, following the input through the code and probing it
(a probe never sets what a test expects), and names each cause it finds; the
patcher fixes and tests each named cause or says in a doubt why not. those
first tests are what the request is checked against the spec on, so a run that
stops on a `CONFLICT:` stops before anything is spent on cases for a request
that may be wrong. the cases written after green are replayed by the
`red-first` gate, which reports each one as red without the change or as a pin
(`docs/gates.md`).

`schedule` is checked before anything runs. `python run.py weekly-digest
--force` ignores it.

`workdir` is the directory the run works in, and `--workdir <dir>` on the
command line beats it. a run that names neither works where `run.py` was
started, and a relative path is resolved against that same directory. it is
made absolute once, before the first step is asked anything, and a place that
is not a directory stops the run right there. the run holds the result as
`Run.workdir` and writes it to `runs/<run-id>/workdir`, so `--resume` carries
on in the place the run started in, whatever the flow file says by then; a
resume told `--workdir` somewhere else is refused. the `command` gate runs its
command there, so a suite in that directory is a gate on its exit code, and
the `cli` provider starts its command there, so a model that edits files edits
the place and not whatever directory `run.py` happened to be started from.
that last part has a guard of its own, in `guardrails.md`.
`runs/` is not part of the place: it is always the one beside `run.py` in the
agentweft checkout, whichever directory the run was started from or works in,
so a run pointed at another repo leaves no run records in that repo's tree.
a `pip install .` without `-e` has no checkout beside it, and keeps them
inside the installed package.

`worktree: true`, or `--worktree` on the command line, makes the run work in a
git worktree of its own instead of the place. before the first step the run
adds a detached `git worktree` of HEAD (or of the commit named:
`--worktree <commit>`, `worktree: <commit>`) under
`runs/worktrees/<run-id>`, with the repo's hooks off, and the place inside it
becomes `Run.workdir`. every step, every gate, the start snapshot and the
changed-file record then read that worktree, so nothing the run does reaches
the tree it was started from, byte for byte. the loose changes in that tree
are not carried over: the run starts from a commit. the worktree's path and
the commit it was made from go into the manifest, and the handoff names both
with the commands that bring the change back: `agentweft patch <run>`, which
prints the git command that takes it into another tree and stages nothing, or
a branch there, merged where you work (with `commits: wip` or `squash` the
worktree is already on the run's branch, and the handoff merges that one). a run that ends before
its record is written removes the worktree it made. a resume carries on in the same worktree; `--worktree`
on a resume of a run that did not start in one is refused. the worktree is
left for you to read: `python run.py worktree` lists them, and
`python run.py worktree remove <run-id>` removes one, refusing while a run
works in it, and while it holds a file not committed or a commit no branch
holds (`--force` removes it anyway). without the key or the flag a run works in the place, as above.

## what each role is for

- **planner** reads the source and decides what the work is. it does not do
  the work. keeping it honest about that is most of the prompt.
- **worker** does the work from the plan.
- **merge** stitches fanout results back into one thing.
- **judge** is handed several reports that disagree and answers with one
  verdict. it is not merge with more inputs: merge is told to add nothing that
  was not already in one of the parts, and deciding between two reports is
  exactly something neither of them said.
- **reviewer** did not write the output and says so in its prompt. it can
  answer `VERDICT: redo`, and then the work is done again - through the same
  steps, fanout included - and handed back to the reviewer. twice at most: a
  redo after that parks the run at the reviewer for the operator, the same park a
  `pause` gives (see `journal.md`), with the reason in its `handoff.md`.
  the verdict is the first line of the answer, read whatever its case and
  without a closing full stop. a step whose prompt carries the verdict block
  (a reviewer, a judge) and answers anything but ok or redo, or has no verdict
  line, stops the run there with what it said quoted: only redo is acted on,
  so anything else would walk on as if it were ok. a step that was never
  told to give a verdict goes on without one.

## the rules every role gets

`agentweft/fragments/` is concatenated onto every role prompt in every flow.
that is where "markdown only", "no preamble" and "never invent a number" live.
if a rule is true for every flow it belongs there, not copied into four files.

## the words a role gets in every flow

`agentweft/roles/library/` is the same idea one level down. fragments are what
every role is told; the library is what one role is told wherever it turns up - a
reviewer answers with a verdict line, a merge adds nothing that was not in the
parts, a planner does not do the work, a verify does not improve what it was
handed.

the flow's own file is read first and the library's words are appended after
it, which is where every flow had already been putting them by hand. the
verdict block was pasted into five reviewers and missing from the sixth, which
is the argument for the whole thing in one sentence.

a role the library has words for does not need a file in the flow at all: with
nothing to add, the library IS the prompt. that is why `flows/_template` ships
one role file instead of four. a role it says nothing about - `worker` is the
honest example, since almost all of what a worker is told is about the flow it
is in - is the flow's own text and nothing else.
