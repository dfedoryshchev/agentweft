# the workflow layer

there is a second thing i run on my own work, and it is not a runner. it is a
workflow: a list of phases, a named agent for each job, and two places where the
whole thing stops and waits for me. over there it lives as prose that the agents
are told to read. here it is at least a file that can be parsed.

    python run.py workflow

prints the phases, who is in each one, what it is meant to produce, and where it
stops. it only prints: nothing here runs a phase.

no phase has a flow of its own. of the shipped flows, `build-feature` (a
plan, failing tests, the code, two reviewers) covers ground the planning,
tests, implementation and technical review phases name, and `code-review`
reviews a diff; nothing ships for research, the feature doc, product review
(the end-to-end seats) or delivery.

## why it is in this repo

it could have been its own repo. it is not, because a phase is a flow.

a flow is an ordered list of steps, each with a role and a prompt, that produces
something and gets checked. a phase is an ordered list of agents, each with a
prompt, that produces something and gets checked. that is one shape with two
names, kept in two places, and the only honest difference between them was that
one of them could actually run.

so a phase loads as a flow now. the file's words are translated into flow words,
the flow loader validates what comes out, and what you get back is a `FlowSpec`
like any other. a seat is a step, `entry` and `exit` and `produces` are the
three promises, and `gate: user` is a `pause` on the last step. the repo used to
hold two loaders, two validators and two object models for one shape; it holds
one of each now, and this file was the argument for doing it.

that is a change of representation and nothing else. no phase ran before and
none runs now.

## the shape

    lead: lead

    phases:
      - name: research
        agents: [doc-researcher, business-analyst, product-qa]
        produces: a feature doc with requirements and scope boundaries in it

      - name: planning
        agents:
          - {agent: code-reviewer, personality: refactor-advocate}
          - {agent: code-reviewer, personality: minimalist}
          - architect
        produces: one plan, with the two reviewers' conflicts already resolved
        gate: user

- **the lead** runs the whole thing and does not implement. it is not a phase and
  it is not something you launch.
- **an agent** is one launch of one named prompt. the same agent can appear twice
  in a phase with a different `personality`, which is how two reviewers argue from
  fixed positions instead of one reviewer trying to hold both.
- **`gate: user`** is where it parks. there are two, deliberately: after planning
  and before delivery. everything between them runs without asking.
- **`loop`** caps how many times a phase repeats before it is the operator's problem.
- **`sequential`** is for phases whose agents cannot run at once, because they
  share something outside the process.
- **the agent's own file** carries the rest of what a seat is, in frontmatter:
  `tier:` is the class of model it wants and `tools:` is what it may touch. both are
  read now, and both become step keys. what is still only in that file is
  `personality`, and the `name:` line saying which seat the file is for.

## how much alike, exactly

"a phase is a flow" is a claim i made by reading two files and noticing they
looked the same. this counts it instead:

    python run.py vocab

it lines the two vocabularies up: every key a flow file may use against every
key the workflow file actually uses, which of them are one idea under two
names, which exist on one side only, and which words are spelled the same on
both sides while meaning different things. then the same questions asked of the
files in this repo - how many units, how many named jobs, how many conditions
are written down, and how many of those anything checks.

two things fell out of it that i had not seen by reading.

**the vocabularies are not asked the same way.** the flow loader publishes the
keys it accepts and complains about the rest, so its vocabulary is a fact about
the code. the workflow loader takes whatever is in the file and says nothing,
so the only way to find out what a phase may say is to go and read one. that is
why `phase_vocabulary()` reads the file and `flow_vocabulary()` does not.

it reads two files now. a seat is one line in `workflow.yaml` and everything
about the seat is in the agent's own frontmatter, which nothing here had ever
parsed - so the vocabulary was answering for half the phase side and did not
say so. opening the second file is what the tier needed and it is where the two
words that grew the phase-only column came from.

**`gate` means two opposite things.** on a step it is a program that fails the
run. on a phase it is the operator the run waits for. one of them is a check and
the other is a stop, and they are the same five letters in two files i keep
open at once.

the second of those is the one word that moved first. a step can say
`pause: user`, and the runner stops there, writes a handoff and waits to be
told to carry on - `docs/journal.md` has the shape of it. it is spelled
`pause` and not `gate` because `gate` on a step was already taken by the
program, and one file using one word for two opposite things is enough.

the counts are the argument, not the prose:

    loaded as                   8 flow specs      8 flow specs, translated
    conditions in prose         22 invariants     16 entry and exit lines
    of those, something checks  4 of 22           none of 16
    declares a tool grant       9 of 24 steps     20 of 20 seats
    something executes it       24 of 24 steps    0 of 8 phases

the grant row is the one to watch. every seat says what it may touch; of the
steps, the reviewers do, because a reviewer that reproduces a finding needs
the shell it runs the command in granted to it, and so does build-feature's
planner, which reads the repo through the shell and writes nothing. a grant
is now something the cli is handed rather than only asked for, and a step
that says it writes tests or product is granted the tools for it without
naming them.

the bottom two rows did not move when the merge landed, and that is the best
evidence it was a merge and not a rewrite. an exit line is an invariant now and
still nothing checks it: the checker knows three shapes and no exit line in the
file is any of them, so one vocabulary bought a shared word and not a check.

`unmapped()` is the part that keeps it honest. every key on both sides has to
be placed in the map, a test fails while one is not, so a key added to either
file stays visible until someone says what the other side calls it. the
phase side of the map is read off the loader's own translation table and its
list of what did not translate, so it cannot describe a merge that is not the
one happening. it used to be a second copy of both, held level by a test, and
`run.py vocab` printed the untranslated words twice with two different
explanations of each.

## which side gave

9 ideas have a name on both sides, 63 exist only as a flow key and 7 only as a
phase key. i expected the phase file to give, on the grounds that its words
were words and the flow side's were machinery, and a word moves in an
afternoon. the words that could move have: `name` and `agents` are pairs now
because a phase is a flow spec, and `pause` went the same way earlier.

**`tier` is the eighth pair and it is the one that cost something.** every
agent file has declared a tier since the day they arrived - `tier: strong` on
line 3 now, under the key `model:` and the word `high` before - and nothing read
it, so it was a comment with a colon in it. a step has the word now: the
checker takes it, refuses anything that is not `light`, `standard`, `strong`
or `frontier` (the old key and words with the new ones named), and a
connector's map resolves it to a model id. that is the first phase word to become a flow key
something READS. everything else the merge had carried was already a word the
runner had.

**`tools` is the ninth, off the same line of the same files, and it is the one
that had to be sized honestly.** the architect grants itself `[read, grep]` and
then argues it in prose a few lines down - "you are deliberately given no shell
and no write access" - so the boundary was written twice in one file and read
neither time. it is a step key now: the checker refuses a tool it has no name
for, the grant goes into the step's prompt, and what comes back is read against
it by `guardrails/boundary.py`.

what it is NOT is enforcement, and that was the whole risk in carrying the
word. nothing in the runner is in the path of a tool call - a provider takes a
prompt and returns text - so there is no call to intercept and a finding is a
record, not a stop. `docs/guardrails.md` has the exact shape. a phase word that
crossed as something narrower than it sounds is still worth more than one that
crossed as a key nothing reads; the trap is letting the doc round it up.

**the conflict table is the first thing to cross that is not a word at all.**
the architect has been the final judge since the day the file arrived - "when
the reviewers disagree, you decide", then six situations in a markdown table
with the ruling each one gets - and nothing had ever read that table. a flow
step can say `reports: [a, b]` now, which is the reports it is handed rather
than whatever ran last, and that table goes out with them, read off
`agents/architect.md` rather than copied into python. the count above went from
19 to 20 because `reports` is a flow key with nothing to pair with: the
architect names the three reports it judges in its own prose, which is the same
shape as the paths `hardcoded()` counts, the wiring written where only a model
can read it. `docs/flows.md` has the key and
`agentweft/roles/library/judge.md` has the role. `workdir` took the count to
21 the same way: a phase has no word for the directory a run works in. it
came back down to 19 when the loader stopped taking `temperature` and `note`,
the two flow keys nothing read, and is 63 now, as the loader has taken more
keys since.

it is worth being exact about what the judge is, because the repo already had a
fan-in and this is not it. `merge` takes one role's fanned-out parts and is told
not to add anything that was not already in one of them, which is the right
instruction for stitching and disqualifying for judging: deciding between two
reports is something neither of them said. the other half of `synthesise.py` is
reading the answer back - the verdict, the rulings, and whether the section for
what was refused is there at all, since the file says that one is not optional.
most of what the file asks for still cannot be checked by anything, and those
are named in `UNCHECKED` rather than left to look as though they passed.

what is left will not go that way. seven things the file says have no flow word
at all:

- **several different roles at the same time.** `fanout` is one role in many
  copies, which is the other kind of many. `sequential` is the only mark the
  phase file makes, and it marks the exception.
- **`lead`**, the prompt that runs the whole thing and does not implement. a
  what runs a flow is the runner, which is code. a flow's own `lead:` is a
  different thing: one of its steps, which decides the others' questions and
  runs nothing.
- **`personality`**, the same prompt twice from a fixed position. the second
  prompt file has a home now that a role's words are a library, but a step
  still names a role and nothing names a stance.
- **`loop`**, the number of times round. a flow's `send_backs` is the nearest
  word, but it counts trips back rather than rounds, and nothing translates
  one into the other when a phase loads as a flow.
- **an ordered list of flows, and its name.** a flow spec says nothing about
  what runs after it.
- **`name` in an agent's own frontmatter**, the file saying which role it is
  for. a flow's prompt file has no frontmatter and says nothing at all about
  its role - the step in `flow.yaml` is what names one, and the file is only
  where the words for it are kept.

that last one is new here only in the sense that nothing had opened the file it
lives in. it was always being said - and so was `tools`, which is why the
phase-only column went up to 8 when the agent files were first read and back
down to 7 as soon as one of the two words found a reader.

every one of those would be a new key on the loader the runner actually uses,
read by nothing - which is exactly what `tier` and `tools` are NOT, and the
difference is the test for whether a word is worth carrying. that is the flow
side giving, not the phase file, and a runner does not move in an afternoon.
the expectation was wrong in the interesting direction, and the count is what
showed it.

the two of them also bought two checks nobody had asked for, both of them
gaps in the FILES rather than failures of the loader, both counted the way
`uncriteried()` counts a phase with no exit line, and both empty today.
`misnamed()` is the tier's: something is read off the agent file now, so a copy
of one with the old `name:` left in its header answers for the wrong seat.
`ungranted()` is the grant's: a seat with no `tools:` line becomes a step with
no boundary on it, and the check then has nothing to hold the output against.

two of the nine pairs did not survive either. `loop` and `sequential` looked
like pairs while both sides were only being described; a translation has to
pick a word, and for those two there was none to pick.

the file keeps its own words, and it should. its header is a running account of
what was and was not taken out of it on the way over, and rewriting it into
flow vocabulary would throw away the evidence that what came over came over
whole. whether it stays a dialect for good is not settled here.

## what it does not do yet

nothing here enforces anything. it reads
`agentweft/orchestrate/workflow.yaml` and the agent files beside it and tells
you what they say. no phase is executed, no phase's gate parks anything, no
budget is charged, and no entry or exit criterion is checked.

two things are read for real rather than printed, and it is worth keeping the
line between them sharp. a seat's `tier:` becomes a step key that the checker
validates and a provider acts on. a seat's `tools:` becomes a step key that the
checker validates, that the runner puts into the step's prompt, that `claude`
is handed as its own permission flags, and that `guardrails/boundary.py` holds
the answer against. the fence around the call, where there is one, is the
cli's; nothing in this repo is in the path of a tool call the model makes.

what neither of them does is run the phase the step belongs to. the tier and
the grant crossed; the phase still has nothing to execute it.

the parking is worth being exact about, because it is the one thing that has
crossed. a run parks now: a step says `pause` and the runner reads it. a
phase's `gate: user` becomes that same word on the last step of the spec the
phase loads as - and it still parks nothing, because nothing hands that spec to
the runner. the translation is real. the run is not.

what is missing is not a shape any more. a phase is a flow spec; what it has
not got is anything that runs it. that is a smaller gap than the one this
section used to describe, and a different kind of one - it was a modelling
problem and it is a wiring problem now. it is still not done.

the prompts had the same problem in a different form and that half is done. the
names were out of them already - no product, no client, no hosts - and the
opinions are out now too: the endpoint layer, the mapper, the real database
behind the integration tests, the coverage number i picked for one codebase.

what is left is smaller and stranger. every role is still told which files to
read before it starts, and two of the three do not exist in this repo at all. a
role should say what it needs to have read, not where that happened to live in
the codebase i wrote it for.

## the other half of that sentence

`agentweft/orchestrate/project.example.yml` is where the second half goes. one
file per project, beside the workflow: the stack, which docs a role has to have
read, the coverage numbers, the forbidden patterns, the commands that are
gates, and the tier and grant each role gets. copy it to `project.yml` and
answer it for your own repo: a run reads `orchestrate/project.yml` in its
`workdir`. it reads it once, when it starts, and keeps a copy in its folder; a
`--resume` reads that copy, so a project.yml a step wrote is never what the
checks hold the run to, and a run that started with none carries on with none.
a project.yml that is there and cannot be read (another program holds it, or
its permissions refuse it) is tried again for half a second and then refuses
the run, or the `--resume`, by its path: read as no file, its `commits: never`,
its suite and its fence would fall away without a word.

a repo the run must leave as it is keeps its answers elsewhere:

    agentweft build-feature --project ../web.yml --workdir ../web

the named file is read whole in place of the one in the `workdir`, never
beside it, and the head of the handoff says which file it was. a message on
what the project file says or lacks names it by its path. the path is
read from the folder the run is started in, and a file that is not there
refuses the run, as `--project=<file>` in one word does. the run keeps its text the same way, so `--resume` needs no
flag; one that names a file saying anything else is refused. `agentweft step`
takes it too, and a session names the file as `run_start`'s `project`
(`docs/mcp.md`).

the split is the point. agentweft ships the shapes - role, phase, gate, grant,
tier - and a shape that names a folder is not a shape. everything specific is
specific to one codebase, so it belongs in that codebase's file, which is also
what makes the shapes reusable at all.

the file argues with itself on purpose, and the section names are the argument:

- `standards:` is PROSE. it reaches a prompt, so it can be read, agreed with,
  and then not done, and nothing here will know.
- `coverage:` is NUMBERS. one somebody picked while looking at one codebase,
  which is exactly why it is in this file rather than in a role.
- `gates:` are PROGRAMS. argv, an exit code, nothing to agree with.

anything under `standards:` can be ignored. anything under `gates:` cannot.
the one way across is an `immediate_reject` rule that carries a `pattern`.

what it does NOT do yet is most of it. three gates read it: `coverage` holds a
report to the `coverage:` floor, `reject` checks a step's output against
the reject rules that have a pattern, and `project` runs one of the `gates:`
by name, on the step that names it (see `docs/gates.md`). a gate the file
declares and no flow names is still not run. a `fence:` block
turns on the scope fence for every run (see `docs/guardrails.md`), and a
`spec:` list names the files that are the spec, in place of `TASK.md`,
`SPEC*.md` and `docs/spec*` (see `docs/gates.md`). a `connectors:` block
is refused at load: a connector is declared only in the operator's
connectors file, and a step names one by `provider: <name>` (see
`docs/providers.md`, "connectors"). an `env:` list names the variables the
project's own tests read (`env: [DATABASE_URL]`): a `.env` inside the place
may set those, and
they reach the gates that run the tests and nothing else, never agentweft's
own environment or the model's process; a name that steers a program
(`GIT_*`, `PYTHON*`, `PATH`, the classes in `docs/quickstart.md`) is refused
even when listed. `commits: never` says the project takes no commit from a
run, nor any staging (see `docs/writing-a-flow.md`). `roles: <name>: tools:` is checked and
applied nowhere yet; when it is, it may only narrow the flow's grant (take `shell` away from a
reviewer, never add it), since the file is the repo's. no role takes its
pre-work from it, and a reject rule with no pattern is still only a sentence.
the rest is the format and a loader that refuses a word it has no name for, the way `flow.yaml`
has for months - `project.yml: roles: architect: no such tool shel. there is:
read, grep, write, edit, shell, browser`. a tier is `spec.TIERS` and a grant is
`spec.GRANTS`, borrowed rather than restated, because a second list of what
`strong` means is how one repo grows two answers.

### a project whose tests are not on pytest

the shipped flows start pytest. a project on another runner says so in its
project.yml, and a flow is run on it with no copy of the flow:

    tests:
      - name: unit
        runner: vitest
        files: ["src/**/*.test.ts", "src/**/*.test.tsx"]
        start: [node, node_modules/vitest/vitest.mjs]
        control: src/util/format.test.ts    # a small file that passes today
        timeout: 120                        # seconds for one file
        suite_timeout: 900                  # seconds for all of them

`agentweft doctor --workdir <place> --project <file>` says whether the runner is
there and runs the control test, before any run. asked in the project's folder
with neither flag it starts nothing of the project's, and says only whether the
runner and the control test are there.

before a first run on a project that matters, read this list:

- use a clone of its own, with its own `node_modules`, and a project file outside
  it (`--project <file>`) with `commits: never`, `control:` and times measured on
  that machine.
- the project's vitest config, its setup files and all its tests are run many
  times, the first time before any model is asked. point them at nothing live:
  take production addresses and keys out of the clone's `.env` and the shell.
- run the whole suite there by hand first. it has to end with exit 0: a run is
  refused when it does not, with what failed.
- snapshots may be written in the clone. vitest stores a snapshot nothing is
  stored for as the test runs, in a `.snap` file or, for `toMatchInlineSnapshot()`,
  in the test file itself, and 4.0.18 has no option that only turns that off. one
  stored before the change holds the old output, so the right change then fails on
  it, and the stop names the `.snap` file: do not have new behaviour tested by one. a
  change that has to alter a stored
  snapshot stops and asks you.
- `red then green` is by the names of the tests that failed: each has to run and
  pass. that a test asks for the right thing is yours to read, in the test and in
  the kept results under `results/`. a test added after the code is not shown red.
- read any change to vitest.config, vite.config or a setup file yourself. the
  head names it on its `tooling:` line.

every `red-test`, `red-first` and `command` gate whose command starts pytest
then starts this runner; a lint or any other command is left to the flow. the
file says how the runner starts and agentweft adds the rest: `run <file>`, by its
whole path, or `run`, `--allowOnly=false`, `--coverage.enabled=false`, and junit to
a results file of that run's own. `args:` goes on every run and `suite_args:` on a
run of the whole suite. an option agentweft gives (`--reporter`, `--outputFile`,
`--allowOnly`, `--coverage`) or one that never ends (`--watch`, `--ui`) is refused
there, and so is one with which a green run says less than that every test passed
(`--update`, `-t`, `--shard`, `--changed`, `--exclude`, `--passWithNoTests`).
without `timeout:` or `suite_timeout:` the flow's own stands. `start:` names
the runner itself: `npx` is a `.cmd` file on Windows and is refused. `files:` names
test files alone: a glob that also matches what a run takes for product code, as
`src/**/*.unit.ts` does, is refused.

a project with several suites names each of them:

    tests:
      - name: web-unit
        in: web                             # the folder it lives in and starts in
        runner: vitest
        files: ["web/src/**/*.test.ts"]
        start: [node, node_modules/vitest/vitest.mjs]
        control: web/src/util/format.test.ts
      - name: admin-unit
        in: admin
        label: unit                         # any word of yours, for the head
        guards: ["shared/**"]               # what it guards beside its folder
        when: step
        runner: vitest
        files: ["admin/src/**/*.test.ts"]
        start: [node, node_modules/vitest/vitest.mjs]
        control: admin/src/old.test.ts

every path in the block is from the top of the place, `in:` included, with either
slash; `start:` alone is read from the folder. a suite with no `in:` lives at the
top. each test file is of one suite, by `files:`: one that two of them name is
refused, as the file is read where the globs show it and as the run starts where a
file does. a test on a `TEST:` line that no suite names is sent back. every suite
has its own control, times and commands, and each that is `when: step` is run as the
run starts, in the order they are written; the first that is not green ends it. one
that holds no test file yet is said and not started. one whose `files:` name no file of
the place, though its runner ran tests, is started like any other, and the head names it
and its `files:`: a glob there is from the top of the place and not from `in:`.

a helper or a config that moves after a test was shown red has that red shown again,
or not counted once the code is there. with several suites that is asked of each
suite's own: one that only another suite guards counts where the test, or a helper it
may read, names it.

tests on any other runner are named by the command that runs them all, `run:`, in
place of `runner:` and `start:`. a vitest frontend, a .NET backend and the
end-to-end tests over both, whole:

    project:
      name: shop
    tests:
      - name: web-unit
        in: web
        runner: vitest
        files: ["web/src/**/*.test.ts", "web/src/**/*.test.tsx"]
        start: [node, node_modules/vitest/vitest.mjs]
        control: web/src/util/format.test.ts
        suite_timeout: 900
      - name: api-unit
        in: api
        run: [dotnet, test, tests/Shop.UnitTests]
        files: ["api/tests/Shop.UnitTests/**/*Tests.cs"]
        suite_timeout: 600
      - name: e2e
        in: e2e
        when: end                           # after the code step
        guards: ["web/**", "api/**"]        # what it is started for
        run: [node, node_modules/@playwright/test/cli.js, test]
        files: ["e2e/tests/**/*.spec.ts"]
        suite_timeout: 1800

`files:` name the tests that very command runs and no others: a test it does not take
in reads as red whenever another one there is.

a fixture or a project file beside a .NET test is a test's own under `tests/` or in a
folder of a usual name (`X.Tests/`, `X.UnitTests/`, `X.IntegrationTests/`). in `X/Tests/`,
`X.Specs/` or `X.Tests.Integration/` it reads as product code, whatever `in:` and
`files:` say, and a step that writes tests is sent back for it: keep such helpers in a
folder of a usual name.

green is its exit 0, any other exit is not green, and a program that is not there is
the machine's fault. nothing else is known of it, so red then green is three readings
of the whole command: exit 0 as the run starts, not 0 once the tests are written and
no product file has moved, and 0 with the change while every test file, helper,
fixture, `.snap` and `conftest.py` is as it was then, but for the tests of another
suite (below, with `tests.json`). a test file added since is `not shown red`
and voids nothing; a proved one that moved is not counted, and the head says
so. one of them that moves before any product code has the command run again. a test
called wrong once the code is there is written again, and then no test beside it that
the same command showed red counts either: an exit does not say which one failed. a
test that was there and was updated is shown the same way. such a run ends
`done`, and the head and each gate say `by exit code`: it does not name the test that
failed, tell a test that fails from one that does not build, or show that any test ran.
each reading costs the whole command, and the red-test gate says how long it took. a
performance test is an entry like any other: its command says green or red by its own
threshold. a run on such a suite that is red as it starts is refused, unless the
operator gives the failing test with `--continue <commit>`: that says which test is what
fails, so the start's exit is taken as its red, the same command's exit 0 with the
change as its green, and the head says `red as given, by exit code`. a changed file of
the tests that `files:` does not name shows no red, so it refuses that start, as a helper
does on any suite: give it in an earlier commit. a test written
once the command is red, by a later go or beside a given one, is `not shown red`, since
its exit was not 0 before that test was there. the head counts no red test by an exit: it
says that the command was red with those files there. an exit that turns 0 with no product
file moved is not counted. a helper
that moves has the given one not counted, before the code too: no later start of the
command can show it red alone. `--continue <run>` takes another run's proof on.

a suite guards the files of its folder (every file, for one with no `in:`), the ones
its `guards:` globs name and its own test files. `guards:` say when a suite is started
and nothing else: a file a suite reads outside its own folder belongs under its own
`guards:`. left out there, the suite is not started when only that file moves, and the
head says `not run: nothing it guards changed`. what runs when goes by that:

- after a step, at the command gate: first this run's own tests, file by file (the ones
  its red proof is on, the ones it wrote, each that failed in it so far); a red there
  starts nothing longer. then the whole of each `when: step` suite, as when `when:` is
  left out, that guards a file changed since the run started. one that guards none of
  them, or ran green on these very files in this leg, is not started, and the gate says
  so. with no changed file at all each of them runs. a project's only suite runs whole
  and no file of it alone.
- at the end, once a step that writes product code has passed its own gates: the whole
  of each `when: end` suite that guards the change, under `end-suites`, unless it ran
  green on these very files. such a suite is not run whole before that, as the run
  starts either, only its `control:` and this run's own files of it. what is red or
  could not start there is said on the head and in `gates.md` as what would have sent
  the step back; it stops nothing yet.

a command may write files, as a backend's build writes the client a frontend is tested
on. so after the last start of either gate what is due is asked again, and a suite whose
files a start of another suite moved is started once more. that is asked until no file
moves, and no more times than the project has suites, which is enough for a chain of
them. one whose files are still moved so after that is said as `green, before <files>
moved`, and not as green, and one never started as `not run: no step started it`. a step
of a run that is carried on starts each suite that is due again: a green counts only in
the leg that made it, since an sdk or a database may have moved between the two.

an `end` suite that is only a command takes no file alone, so no test of it is shown
red and no step starts it: the test that is red first goes in a suite that runs after
each step, and a project with no such suite is refused before any step. a failing test
given with `--continue <commit>` is the exception: the command is started for that one.
a test the retro adds to an `end` suite is judged by its own run and not by the whole,
and to one that is only a command it is put back, since nothing shows it green. a
`guards:` glob that matches no file, and an `in:` that is no folder there, refuse the
run too. `agentweft doctor` says the same of both, looks at the runner and the control of
each suite in its own folder, and names the `files:` that name no test file of the place.

the run's own tests are kept in its folder, and `agentweft tests <run> --own` runs them
again from any later session; with `--print` it writes their commands, one a line, to
start at the top of the place.

each start of a suite's runner leaves a line in the run's folder, `tests.json`: the
suite, the file or the whole of it, what it showed, the seconds, and one hash of every
file its result stands for: all that git does not ignore, a `conftest.py`, a spec and a
stored `.snap` among them, but for the run's own records and the test files that `files:`
of another suite name and no line of this one does. any other file may be one the suite
reads, in whose folder it lies and whoever guards it, so a suite that is due is started
again once any of them moves. a file that git ignores is not seen, so a change of it
starts nothing again and no line on the head speaks of it. the head of the handoff says
of each suite how its newest whole run stands: `green on the final state`; `green,
before <files> moved`, or `before the retro's edit of <file>` where `retro_edits: on`
kept one; `green in an earlier leg`, for one no step of this leg started; `red`; `not
run: nothing it guards changed`; or `not run:` with the cause. a changed
file that no suite guards is named under them. a record that is not there, empty or cut
never reads as green.

every step is told the runner, what a test file is called (`files:`) and to
name the file alone on its `TEST:` line, and the head of the handoff says which
suite it was. a run whose `files:` name no test file yet says so as it starts
and goes on. the acceptance checks are written for pytest, so they make no call
and say why.

vitest is the only runner whose results are read. a project on pytest needs no
`tests:`. python tests beside a declared suite are not run again after a change:
the project never said it has a pytest, so none is started, and the head says how
many there are.

vitest exits 1 for a test that failed, for a file that did not load and for a
filter that matched nothing, and node exits 1 when vitest is not installed. so
the red-test gate reads the junit file it tells the runner to write, a new one
each run:

| what the file says of the test file | red wanted | green wanted |
|---|---|---|
| a test ran and failed | red | fails |
| tests ran, none failed, exit 0 | "the test passed before the patch" | green |
| the file did not load | red, "only if the change adds it", with the control test green at that moment | fails |
| vitest refuses the file: a test marked `.only`, a describe or a file with no test in it | fails, with what to take out | fails |
| no test of it ran: each was skipped, or its process was killed | fails, never red | fails |
| its tests passed and the run still exited 1 (an unhandled rejection) | fails, in those words | fails |
| no results file that reads | the machine's fault: the run stops, the step is not sent back | the same |

a run past its `timeout:` shows nothing, and the step is sent back, since a
test it wrote can hang. a junit reporter with an `outputFile` of its own in the
project's vitest config takes the results there, and the stop says so. a `TEST:`
line may hold a title after `::`; the file is what runs. every other test file
the step added is run too: a red one joins the run's red proof, one that passes is
listed as a pin, and one that holds only todos or skipped tests goes back to the step,
since the whole suite fails on it later, where the step that writes the code cannot
mend it. a tests step sent back before any product file moved adds to that proof each
more test file its gate sees red, one the run found and added a case to as well, but
not when the proof is a failing test the run was given: that one stays the whole of it. a
file of the proof that moved since, or that may read a helper that did, is run
again then, whether or not the line names it: one that passes now goes back to the step.

red is shown in the place, which is the start for as long as no product file
moved. nothing of a declared suite runs in a checkout of the start commit
(`replay: off`, the only mode there is). so once product code is written, red
against the start cannot be shown any more. a test sent back for then passes
the gate, since the run holds its red proof already: one that is green is
listed as a pin, one that fails is said to fail on the code as it is now, and
neither is called red. a run with no red proof stops there with `could not
show red: product code is written`. a test a step calls wrong once product code
is written (`WRONG TEST:`, with the spec line that says so) does not end the run: the
step that wrote it writes it again, that file leaves the red proof, and the head says
first that it `was rewritten after the code was there and never seen red`, with who
called it wrong and by which line. it counts as not shown red. the step is told that the
code is written and that the test may pass now, and owes no `FAILS:` line for it. the claim stands in for
the red there, so it counts only when its `spec:` line quotes, in double quotes and word
for word, a line that is there: whole, or three words or more of it, as the run found it
or as the operator's ruling lets it be, in a file the project's `spec:` globs name, in a doc
(`docs/api.md`, a ticket kept as text; in a folder named `spec`, `test` or `tests` a
`.md`, `.rst`, `.adoc` or README file, since a `.txt` there may be a fixture), or in the
operator's answer in `decisions.md`, in this run or an earlier one. anything else in that
file (a question, what a step recommended, the lead's decision or its pick, a note with no
question) and a file of `facts/` hold no such line. a quote of
code or of a test, no quote, or no line at all sends the step that made the claim back
with one line on what is missing, within `send_backs`, and the red proof stays as it was.
a claim that stays so ends the run, never as `done`.

the red-first gate runs each test file the run added or changed, and each its
red proof is on, in the place with the change in, and every one has to pass. the
proof keeps the names of the tests that failed, a password or token in one hidden, and
two that differ only there are still two. when the file holds what it held and gives such a
title another token on each load, as many of them have to pass as ran then. a file is recorded as red before the
code and green now when each of them ran and passed. when one is skipped or gone and
the file holds what it held, the gate fails. when the file has changed since, it is
not counted and the head says why: a test may have been renamed, which nothing here
guesses. a file that did not load holds no names, so it counts only while its bytes
are the same: with a wrong import mended in the test itself it would have passed on
the old code. the proof keeps the hash of what else the test may have read too: each
helper, fixture and mock of the tests, the vitest config and the setups it names, and
each other test file that it or a helper names in a string. when one of them has
moved since, or one the test names was added since (any helper, for a test file that did
not load: an alias may name it otherwise), the file is not counted: a helper
that threw as the test was red, and was mended beside the code, makes it pass on the
old code. the head names the file that moved, and says so when no other test shows red
first. it stops nothing, since a helper may rightly grow. a helper that lies where
product code does, or that is added since and reached by a path or an alias that does
not hold its name from a test that did load, is not seen. any other file is `not shown
red`: said, and never counted as coverage.
a proved file whose bytes moved since is compared line by line with what it held when
it was red, blank lines and line ends aside, at the gate and again as the run ends. when
whole new tests were added and nothing else, the red counts, and the head says that what was
added was not seen red. when a line was changed or taken out, when any other line was put in
(an early return, a module mock, a hook, a new import line, one the runner cannot read as
part of a whole test), or that text was not kept, the file is not counted: the head says `1
red before the code and changed since, so not counted`. an import line that only takes more
names is as it was. it stops nothing, and
the proof is kept on a resume once product code is written. a run with no red proof and no test ruled wrong as
above stops there. a flow with
`red_proof: own-step` shows its red by a replay alone, and cannot run on a
declared suite.

the command gate runs every file of a suite and reads the same table for all of them: it
passes on tests that ran, none of which failed, with the exit 0. a run in which
no test ran, or each was skipped, fails, and so does an error outside the
tests, in its own words. so does a test file of the place that `files:` names and
the results hold no test of, as when a config leaves it out. one the project left
out before the run is said as the run starts and fails nothing, on a run started with
`--continue` too. so does a file whose every test is skipped now and was not as the run
started. one test skipped among others stops nothing: the head says so when more are
skipped than there were. a new file that a wide glob (`tests/**/*.ts`) names, that is
not called `.test.` or `.spec.` (or as the glob itself asks) and that holds no test, is
a helper: said, and it fails nothing. a glob with `!(...)`,
a bare group or a range in braces is not read here, so a file it names is not missed.
vitest's `--dangerouslyIgnoreUnhandledErrors` is taken in `suite_args:`, and what it
hides is this: with it an error nobody handled ends in exit 0, and so does a test
process that was killed. that one is still told, by the time 0 of its file, whether or
not a test of it had ended; the error is not. `--retry` is taken too, and a test that
fails now and then passes with it. mend the stray error rather than give the flag. where a flow
narrows its own pytest command (`pytest tests/unit`, or a `cold:` one), the
whole suite runs, since the words it narrows by are pytest's. with no
`suite_timeout:` and none in the flow it has 300 seconds. a whole suite that runs
out of time stops the run and names that key: the step is not sent back for it.

what a runner printed and each results file are kept in the run's folder,
under `results/`. a `beforeEach` that throws fails
its tests before their bodies run, and vitest's junit file does not tell that
from a body that threw.

a file that does not load is red here when the change adds what it misses, and a
broken install fails to load every file the same way. `control:` tells the two
apart: a small test file that passes today. it is run in the place before the
first step, and a run whose control is not green is refused with nothing spent,
in one line that says what to run and get green. it is run again each time a test
file does not load: a control that is not green then, or a failure in a setup file
the tests share, is no red. with no `control:` a file that does not load is never a
red test. after the control the whole suite is run once, and a run is refused when
that is not green, since each step would be sent back for what was red before it. a
bug's own failing test is given on a run started with `--continue HEAD` while it is not
committed, with `--continue <the commit before it>` once it is, or left out until the
tests step writes it. a checkout made with
`--worktree` holds no `node_modules`, so it is refused there too, and the refusal
says so where the suite did not start or a file did not load; for a test that is
red there it says to commit a tree whose tests pass or to take out what fails. a resumed run
finds the place as a step left it: there only a runner that does not run
refuses, and a control that is not green is printed. with no `control:` the run
says so and goes on.

    tests:
      - name: unit
        runner: vitest
        files: ["src/**/*.test.ts", "src/**/*.test.tsx"]
        start: [node, node_modules/vitest/vitest.mjs]
        control: src/util/format.test.ts
        timeout: 120
        suite_timeout: 900
        replay: off

`run.py vocab` carries the count it exists to bring down. 17 of the 20 seats
name a path in their own prose; 0 of the 24 steps on the flow side do, because
a flow's prompt names nothing outside itself. that row is the gap, and it does
not move until a seat's pre-work comes from the file.
