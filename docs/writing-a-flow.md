# writing a new flow

copy `flows/_template` and rename it. that is most of it.

    cp -r flows/_template flows/my-flow

it is three files, not six. `planner`, `reviewer` and `verify` come from
`agentweft/roles/library/`, so a flow only writes a role file when it has
something to say that the role does not already say everywhere else.

## 1. say what it is for, in one line

put it at the top of `instructions.md`. if you cannot write that line the flow
is not ready to exist yet. every flow i have deleted failed this test first and
i ignored it.

## 2. write the planner before the worker

the planner reads and decides, the worker does. the temptation is to skip the
planner for a small flow, and every time i have done that the worker starts in
the middle of the input and never recovers.

## 3. keep the shared rules out

do not put "markdown only" in your role prompts. it is already in
`agentweft/skills/output-rules/SKILL.md`, which every role is sent. do not
write the verdict block into your reviewer either; that is in
`agentweft/roles/library/reviewer.md` and it gets appended for you. only put
rules in `instructions.md` that are true for this flow and not for the others.

a test fails if a flow prompt repeats a line the library already says, which
is there because i pasted that block into five files before writing this
sentence.

keep out what a gate already holds, too: that the test file is run after the
step answers, that a misquoted spec line fails the answer, that a case added
after green is shown red or reported as a pin. the gate does it whatever the
prompt says, and its refusal tells the step when it matters. a line goes only
once a test shows the gate firing on the shipped flow, and a line that coaches
(how to make the test fail, why to write the conflict) stays even when a gate
checks the outcome. `tests/test_prompts.py` holds the lines taken out so far.

## 4. give the reviewer something to disagree with

a reviewer that just reads nicely written output agrees with it. the ops-check
reviewer works because its prompt lists the specific things that are NOT
findings. be that specific or skip the reviewer.

## 5. a flow that changes code needs a program to say it worked

two shipped flows change code, and both put the check in a gate, not in a
prompt. `fix-with-test` fixes a bug. `build-feature` builds one from a spec:

    python run.py build-feature --workdir ../my-project --task "calc gets mul(a, b)"
    python run.py build-feature --workdir ../my-project --task-file spec.md

- the planner turns the spec into behaviours a test can check
- the tester writes the failing tests, one per planned behaviour, and nothing
  else: no boundaries, callers or error paths around them yet. a `red-test` gate runs
  the file it names and wants pytest's exit 1, so a test that already passes,
  or a file pytest cannot even import (exit 2), stops the run before any code
  is written
- the worker writes the code, and once the given tests are green it adds the
  cases around the change (`agentweft/fragments/tests.md`). a `command` gate runs the
  whole suite and wants exit 0. a `red-first` gate then runs each new test
  without the code
  (a temporary checkout of the start commit plus the test files) and with it:
  red then green, test by test, or the run stops. a test that fails without
  the code on an `ImportError` for a name the code adds, or on an import or
  name error the code itself raises, counts as red, the worker's own cases
  included (`docs/gates.md`)
- two reviewers, each `on_redo: worker`, send the code back, not the tests.
  the first reads the change against the spec and the tests, the second runs
  the new code on what the tests leave out and holds it to the project's own
  way: the facts handed for its files (`docs/journal.md`), the spec's layout
  and rules, and how the code beside it already does the same thing. a change
  done a way those rule out is a redo, with a `CONVENTION:` line quoting the
  fact or the `file:line` it goes against. a redo from either sends the work
  back, and it comes past both again
- the first reviewer also names, under its verdict, one wrong implementation
  the tests would let pass and the case that fails it. with `on_missed:
  tester` an ok sends that case to the tester, once a run, which adds it, and
  the worker and both reviewers go again behind it. when the suite already
  passes with the case in, the worker does not go again and the second
  reviewer takes the work (`docs/journal.md`)
- `mutants: <n>` on a `writes: product` step (off when absent or 0, as both
  shipped flows leave it) breaks the change in up to n small ways over the
  source lines the run changed once the step's gates pass, and runs the new
  tests and the suite the run started with against each break. each break
  no test fails on is a `SURVIVES: <file>:<line> <the break>` line, and
  tests that fail on exactly the same breaks a `SAME KILLS: <test>, <test>`
  line. once a run, the lines go to the step a reviewer's `on_missed` names
  (the tester), else back to the step itself, with the rule: a case for each
  survivor, one test of each group merged into the others. a mutation run
  that judged nothing (no source line to break, no new test green with the
  change, an error) says `did not run: <why>` on the step's line and sends
  nothing. it runs pytest on a copy of the place, so it takes the flow's
  python tests only

a second reviewer is a second lens, not a second opinion. when a flow runs
more than one reviewer, each says in `lens:` the one line it reads for, no
two say the same, and each is told its own line and the others'. the next
reviewer is handed the work the first one was, not its verdict, in a run
and in a scored eval case alike.
`reviewers: <n>` runs the first n of them, so `reviewers: 1` in a copy of the
flow runs build-feature with the spec reviewer alone:

    - role: reviewer
      prompt: reviewer-runs.md
      on_redo: worker
      lens: "what the tests do not run, and the project's own way: ..."
    reviewers: 2
    small_reviewers: 2

`small_reviewers: <n>` is how many of those run on a change the runner sizes
small. before the first reviewer it reads the change from git, since the run
started, and sizes it with no model (`agentweft/mcp/preflight.py`): its blast
is high when it touches a file the risk map the planner was handed ranks hot,
sets a key in a config file, changes any line of a dependency or build
manifest (`requirements*.txt`, `pyproject.toml`, `package.json`, a lock file,
a `Dockerfile`, a `Makefile`), or adds a command-line flag, however few lines
that is. with no risk map (a flow without `context:`, or a server that gave
none) the blast is unknown, never low, so the change is not small. its logic
lines count code only, the lines a deleted file took out with them, so a
long locale, data or docs file adds none. a change is small with a low
blast, at most 20 logic lines in at most 2 code files and at most one new
public name. a run prints the size as it sizes it and each reviewer it
leaves out, a scored eval run too, and the handoff says the size and why
under "tests and checks", and each reviewer it left out. build-feature
ships with 2, so a small change still gets both; `small_reviewers: 1` in a
copy runs the spec reviewer alone on one. a place outside git is not sized,
and every reviewer runs.

the suite is `python -m pytest -q`, written in its `flow.yaml`. a project
that runs its tests some other way changes that line in a copy of the flow.
a bare `python`, `python3` or `python3.N` as a gate command's first word is
started by the full path of the operator's interpreter (the rule in
`docs/quickstart.md`); a path is started as written. another bare program
(`pytest`, `git`) is left to the operating system's own search, which on
Windows looks in the current folder first, so a flow names `python -m
<tool>` rather than the tool.

the `command` gate that runs the whole suite and wants exit 0 may run it in
parallel, `python -m pytest -q -n auto`, where the project has pytest-xdist
installed: it reads only the exit code, and xdist keeps 0 for a green suite.
the commands with `{test}` in them, the `red-test` and
`red-first` gates, stay without it. they run one test, or a few, and read the
exit code to tell a red test from one that could not run: pytest says 2 for a
test file it cannot import, and under `-n` the same file says 1, the exit of a
red test.

each step says what it writes, and the runner holds the order rather than the
prompt:

    - role: tester
      writes: tests
    - role: worker
      writes: product

`writes:` is one of `tests`, `product`, `spec` or `none`, on every step once
one says it. a `product` step does not start until the red-test gate (`red:
true` and a command, which every `tests` step needs) has seen a test the run
wrote fail. each step is held to what it said: a `tests` step that changes
product code or a spec file, a `product` step that changes a spec file
(unless `spec_files: additions`, or a ruling quotes every line it moved), a
`spec` step that changes anything but a spec file, or a `none` step that
changes anything is sent back once, then the run stops. `--skip-tests "<reason>"` (short for `--skip tests
"<reason>"`) runs without tests and says so; `--continue <run or commit>`
carries tests already written, committed or not. the rules are in `docs/gates.md`, "no
product code before a red test".

a flow whose one step writes the test and the change together says so:

    red_proof: own-step

then a `product` step that carries its own `red-first` gate (a command with
`{test}`) starts with no red proof held, and that gate is the proof: each
new test runs on the start commit, red without the change and green with
it. a `product` step without such a gate is refused as the flow loads, and
`red_proof:` takes no other value.

a test that was red before the run touched anything is not the run's doing,
and `baseline:` says when the runner finds those out:

    baseline: auto    # once a test comes back red (the default)
    baseline: "on"    # as the run starts
    baseline: "off"   # never

it runs the start tests on the start state, keeps what each did in
`runs/<id>/baseline.json`, and caches it by start commit under the runs root,
so a second run on the same commit runs nothing. a red test is run again up
to three times and one that turns green is called flaky. the handoff names a
test red at the start as `red when the run started`. as with `verify:`, an
unquoted `on` or `off` is read as true or false, which the loader reads as on
and off (`docs/gates.md`, "the suite as the run found it").

`fix-with-test` is the same shape with one step fewer: the worker's `red-test`
gate wants the new test red, and the patcher's gates want it green, replay
each new test without the patch (`red-first`) and run the whole suite
(`command`). a promise you write should be one of those: "the new test fails on
the unpatched code" is a gate, "the test is written before the patch" is a
sentence a model is asked to agree with. `python run.py show <flow>` prints
each promise with the gate that shows it, and one with none beside it is only
asked for.

when every promise is a program, a judge at the end has nothing left to check
and a way to fail correct work, so `verify:` at the top of the flow switches it:

    verify: "off"     # the verify steps are declared and not run
    verify: judge     # they run as written

`fix-with-test` ships `verify: "off"`, with its verify step left in the file
asking only whether the patch is the smallest one, the one thing no program
there shows. a flow that does not say runs its verify steps as written.
`verify: judge` with no step of role `verify` is refused when the flow loads.
quote the `"off"`: unquoted, yaml reads it as false, which is read as off too,
but anything that reads the file without the loader sees `false`.

some repos must never get a commit nobody typed, so a run commits nothing
unless the flow says so:

    commits: none     # never commit (the default)
    commits: wip      # commit after each step, on a branch of the run's own
    commits: squash   # that, then one commit for the task at the end

`AGENTWEFT_COMMITS` sets the mode for a flow that names none, and anything
but those three words is refused. a resume refuses a mode other than the one
the run started with.

`none` says what the run does, and a step can still run `git commit` itself:
the shipped `build-feature` asks its tester to. a repo that takes no commit
from a step either says so in its project.yml (`docs/orchestrate.md`):

    commits: never    # in orchestrate/project.yml, the only word it takes

every step is then told to commit nothing and to stage nothing. HEAD, the
branch it is on, every branch and every tag are read after each step, at any
stop and at the end, and
one that moved, is new or is gone stops the run (`gate failed`, the `commits`
check), named with its commits. the step is not sent back and the runner
undoes nothing: what becomes of the commit is the operator's to say, and it
may be the operator's own, made while the step worked. carrying on runs the
step again from the repo as it is then, so a commit the operator made, or
left, between two legs is never held against a step. a commit a step made and
took back is not seen. a fetch stops nothing: it moves no branch here, and a
tag it brought is known as fetched. a branch checked out in another work tree
of the repo is that tree's own to commit on, so a move of it, or a new one, is
said on the console and stops nothing either: a run with `--worktree` leaves
the operator's tree free to commit in. a repo of its own under the place is
read too, once its HEAD or the branch it is on moves: one at most two folders
down, or a submodule `.gitmodules` names, that was there as the run started,
the first twenty of them in the first two thousand folders. one deeper, in `node_modules` or in a folder that
opens on a dot is not looked for, nor is one a step made. one whose `.git` file
names a folder on a network share the place is not on is not read, so that no
host is asked, and is named on stderr as the run starts. `agentweft step`
reads the repo the same way: it prints the answer, says the commit on stderr
and exits 2. in a place outside git only the repos under it are read. a flow
that asks for `wip` or `squash` there is refused before its first step.

the index is held the same way, since it can be your own mark of what you have
reviewed: its entries (path, mode, blob, stage, the assume-unchanged,
skip-worktree and intent-to-add flags) are read as the leg starts and beside
HEAD after each step, and a step that ran `git add`, `reset`, `rm --cached`,
`stash` or a `checkout` of a path stops the run with each file named, and, for
an entry it took away or replaced, the mode and blob to put back. file times
git notes in the index are no change, and an edit of a file you had staged is
none until it is staged again. staging of your own while a step works is said
too: leave it and carry the run on, which goes on from the index as it is
then. the repos under the place have their indexes read with them, but not
another work tree's. agentweft itself writes no entry of that index: it reads
the place with git's optional locks off, and the merge it tries at the end is
built in an index of its own.

`wip` and `squash` start the run on `agentweft/<run id>`, never the branch you
started it on, and nothing is ever pushed. a cancelled run, once closed, puts
a place still on its branch back on the branch it started from, unless
another run works there by then, a tracked file there has changes or the run
committed anything that branch lacks (its commits can hold your own files whole, as below): then it is
left, and the head says so, naming what those commits hold; the result
object says it in `place`, so a run that wrote no head says it too. a leg that
is gone and whose list of processes cannot be read does not hold the cancel
open past its deadline: nothing is ended on a guess, and the head and `unread`
in the result object name the file. a
commit holds what the run
changed: a file already loose when the run started stays out while its bytes
are what they were, and so does a change you had staged. a file you had
changed that a step then changes, or one you edit while the run goes on, is
committed whole, your edits with the run's. no hook of the repo's runs for the
run's git commands, and with `commit.gpgsign` on, a signer that cannot sign
refuses the run before its first step. the commits are authored as git
config's `user.name` and `user.email` in the place, and with either missing
the run refuses before its first step. so it does with a merge, cherry-pick,
revert or rebase in progress there, which switching to the run's branch would
drop. every gate reads the files by content from the start snapshot, so a flow
gives the same verdict in all three modes; the commits add the order they were
made in to the handoff (`docs/journal.md`, "the run's own commits").

a gate you add and do not yet trust to end a run can carry `observe: true`:
it runs, and a fail it would have made is listed on the handoff as what would
have stopped the run, while the step goes on (`docs/gates.md`, "a gate that
observes"). `red-test` and `red-first` always decide.

## 6. say how many times the work can go back

a reviewer's `VERDICT: redo` sends the work back, and so does a failed gate.
both stop somewhere and hand the run to you, and `send_backs` in `flow.yaml`
says where:

    send_backs: 3

it is a whole number, 0 or more, and anything else is refused when the flow
loads. it counts two things. a verdict's trips are counted for the whole run,
and a failed gate's per step, so a gate failing on one step never spends
another step's goes. leave it out and a verdict sends the work back twice and
a gate once, which is how every shipped flow runs. the stop says which cap it
hit and its value: `the work has gone back 3 times already (send_backs: 3)`.
in a flow with a lead, a verdict that still asks for a redo at the cap goes to
the lead once before the run parks: `one more go` sends the work back once
past the cap (its calls counted apart from `max_calls`, the decision in
decisions.md, and a park after it says the cap and the extra go apart:
`send_backs: 2, and one more go planner.md gave`); `let it through` is
observed only for now: the step line keeps it as `would_let` with the lead's
why, the handoff lists it under not done, and the run parks as before; an
escalation, or an answer that is neither, parks as before. under the operator's `you decide`
the lead is not offered the escalation. a park like this takes no `--answer`;
`--answer "you decide"` on it is taken as carrying it on.

the verdicts a step may give are the `VERDICT:` lines its file lists, and an
answer outside them fails the step. a judge that should be able to say the
request is really a change to the spec gets one more line in its file:

    VERDICT: spec change request

answered, it parks the run for a ruling with the judge's reason, the lines
after the verdict, instead of sending anything back.

## 7. a step that goes again carries its own session on

a step that goes again (a send-back, a failed gate, the lead's question or
decision, a carried-on run) carries its own session from its last call in
the run on by default: the call after the first is sent only what is new
since its last answer, and what it read before comes from the cache.
`continue:` on a step, or on the flow for every step, says otherwise:

    - role: worker
      prompt: worker.md
      continue: fresh  # <the measurement that showed fresh pays here>

- `resume` (the default) carries the step's session on.
- `fresh` asks the step with its whole prompt every time. a shipped flow
  says it only with the measured reason in a comment beside it, and a test
  holds that.

sessions are kept per step, never per role: the two reviewers of a flow
each carry their own on and never read the other's. a call the runner makes
itself (a consult, the retro, the acceptance checks) carries no step's
session on.

each go that kept a session leaves its advice for the next on its line in
`steps.jsonl` (`session_advice`): `resume`, or `fresh` once the session
holds the edge of the size line or more, with the tokens it holds (read off
the go's usage and turns, an estimate; not known, and no advice, for a
carried-on go that does not say its turns), the line, and how long its cache
lives. the line is 400000 tokens to aim under and 600000 for the edge, not
measured; a flow sets its own:

    session_size: {aim: 300000, edge: 500000}

the advice is observed only: no step is started fresh on it.

each call is a copy of the session before it (`claude --resume <id>
--fork-session`), never the session itself, so a call that fails goes again
from the same point. the id of every session is chosen before its call
(`--session-id`) and kept in the run's `manifest.json` under `sessions`, so
`--resume` of a run that stopped carries the step's session on too. the run
is charged only what the call added (`providers.md`), and a VERIFIED claim
or a READ line is held only to what this go did, not to the session it was
copied from. the step's line names the session it carried on as
`continued`.

the step starts fresh, with the whole prompt and the handoff, when its model
is not the one the session ran on, or when the words before what is new have
changed (an amended task, an edited role file, a brief that grew because a
step before it ran again), and when the session was kept more than a day
before (a stopped run carried on days later), which the console says. a
session kept past its cache's lifetime but within the day still carries on;
its line says `lapsed` (`journal.md`), since that call pays for the whole
session again. a different effort, such as
the level a send-back raises it to, carries on. a fanned-out step runs its
tasks side by side and never carries a session on: its own `continue:
resume` is refused when the flow loads, and the default leaves it fresh. a provider that cannot carry a session on, such as `fake`, asks the
step fresh. an eval case records which sessions its steps went on from, and
its replay sends the same carried-on prompts. the api provider keeps a step's
messages for as long as the run runs and marks each prompt for the cache; a run
carried on in a new process starts its api steps fresh.

how long the prompt cache of a call lives is chosen per call: five minutes, or
an hour under `--keep-warm` and for a step that waits longer than five minutes
on its own gate's command (`providers.md`, "the prompt cache", says when and
what each costs). a flow says it for every call, or a step for its own:

    - role: worker
      prompt: worker.md
      cache: 1h  # it waits ten minutes on a device test, several times a go

`5m` and `1h` are the only two words; anything else refuses the flow. an hour
costs 1.6 times what five minutes does for every token written, so say it
where the session does wait.

a step that waits a long while for its next call can lose its cache before
it gets there. `--keep-warm` sends a session that has waited its cache's
lifetime less five minutes (less one minute for a five-minute cache) one
cheap call: a copy of the session that is never kept, at the effort the
session was made at (a call at another level is not shown to read the
cache the session wrote, so it is never asked at one), with the step's
tools listed and a hook that refuses every one of them, so it touches nothing
in the place. at most three per session, only within the run's caps, and
charged like any other call, to the step it keeps warm: its tokens and cost
are on that step's next line, or on a line of its own with `outcome` `warm`
when the step is not asked again (`journal.md`), so the run's spend is the
sum of its lines. under it every session it may warm is written for the hour,
unless `cache:` or the operator's environment says otherwise. the lifetime is
read from where the session's cache writes went: the shorter one where its
last go read back what an earlier one wrote for another, its last go's own
where that go read nothing back and wrote it all anew; a session whose lifetime is not known is never warmed,
and one already past its lifetime is left to the step's own next call. when
the run ends, a warm call still in flight is ended and charged before the
run is written down. it is off by default: whether a warm call costs less
than the cache it keeps has not been shown. a run that stopped to wait for
you has no process left to warm anything with.

## 8. say who decides first

a step that cannot go on without a decision asks with a `NEEDS:` line, and the
run parks for you. `lead` names a step that is asked first:

    lead: planner

it is a step or a role of the flow (a role means its first step), or `none`,
which is the same as leaving it out, or `architect` or `ba` when no step of
the flow plays that role. a flow with no lead has no automation: every
question goes to you, and its park says so. a fanned-out step cannot lead, and any other name
that is no step is refused when the flow loads. a lead that is no step runs
only when a step asks: it has no page of its own and raises no question, it
answers under its role's name (`architect.md`) with read and grep alone, a
file it changes sends the question to you, and since it has read nothing of
the run its prompt holds the request and where the spec is. its go is read
by the reader below and priced on its own line; the off task check does not
read it. any lead, before the question, is handed what the run has done
since its own page: the last answer of each step after it on the route
(every step, for a lead that is no step), the asker's last, and the gate
table so far, each answer cut past 60 lines and the whole past 24000
characters, each cut said. the lead decides with
`DECIDED: <option>` and a `why:` line under it, and the step that asked runs
again with the decision. an answer that asks several questions, each on a
`NEEDS:` line of its own, has every one handed to the lead, numbered; the
lead answers `DECIDED <n>:` with a `why:` line under each, every decision is
its own entry in `decisions.md` (and in the run's `rulings.json`, with its
number), and the step runs again with all of them. a number the lead leaves
neither decided nor escalated (`ESCALATE <n>: <why>`) is asked once more;
any still not decided parks the whole ask for you, the undecided numbers
named and nothing recorded. before any of that, the runner tells a step the
lead's own ASSUMED item when the step's question rests on the very spec line
the item rests on, with no call at all: every spec-file cite of the question
is a single line the item cites in its choice or its `why:`, a line the file
had when the run started (a code-file cite in the question is where the step
would change, and is not read). the step runs again told the item, and
`decisions.md` gets an entry in the lead's form, "answered by <lead>'s
ASSUMED <n>" (in `rulings.json` as `by: assumed`, with the step and the
item). it checks the line is the same and the item is the lead's, never that
the item answers the question: that is the lead's choice, printed on the
handoff for you to overrule. a range on either side, a line past the end of
the file, a file that was not there, a cite in a file that is not a spec
file, an item of a step that is not the lead, and a flow with no lead answer
nothing. it goes to the lead as above when a spec line of the question is not
the item's, when the item has already answered a question of this step once
in the run (however the new one is worded), and when it carries three words
in a row of the item's `if wrong:`, since then it asks about the item itself.
an `ESCALATE:`, a decision with no `why:`, or a
second ask of the same question comes to you, and so does what the step
acting on a decision does to a spec line or a test the run started with: a
decision is judged by what that step changes, not by the files it names. pick the step that already reads the spec for the whole flow:
build-feature, ops-check, repo-audit and weekly-digest lead with their
planner, and so does the template a new flow is copied from. no shipped flow
turns the consult below on. a flow with no planner leads with a role no
step plays, asked only when a step asks: fix-with-test, whose first step
writes the test and no step reads the whole spec, and code-review name
`lead: architect`; release-notes and summarise-and-check name `lead: ba`.
a flow you write with `lead: none` has no automation: its steps' questions
park for you while no product file differs from the start (a question asked
after that is said on the head as a stop the run would have made, and the
run goes on), and an answer of `you decide` to such a park decides nothing
(the run keeps waiting for you and says no lead is named). in a flow with
no lead and no step that says `writes: product`, a step's `QUESTION:` stops
nothing: you read it with its recommendation after the run. a
CONFLICT line and a question that names a
test the run started with never reach it. the lead also decides a ticket the retro
marks critical (section 10). a `QUESTION:` the lead's own handoff asks is
never left open: its `RECOMMEND:` is the lead's decision, on record in
`decisions.md` as the lead's, handed to every later step with the question it
answers (each ruling on record is, an earlier run's too), and listed first
under the handoff's one decision as decided by the lead, for you to
overrule. a line under it says what settles it, kept as the decision's
reason and never its gate,

    SETTLED BY: TASK.md:12 "the line, word for word"

(the shared handoff template asks every step for this line under each
`QUESTION:`, `none` when nothing it was given answers it; a question the
request's own words answer cites them by name as `SETTLED BY: the request
"<its words>"`; the files the runner writes into the place, `decisions.md`
and the facts store, are never cited as a place line, but your answer in
it is, by its line or its entry's stamp). the record names that line when
it is in the place and says what the quote says (three words of it or
more, the cited lines one paragraph), and says nothing sent the question
up when it does not; the runner never checks that a line answers the
question. the decision rules no spec line and no test: what the step acting
on it changes is held as above. the question parks the run at the lead for
you only on a risk the runner finds on the page: a plan that marks a
behaviour `spec: breaks <file>:<line>` or `spec: contradicts
<file>:<line>` on a line no answer of the run already ruled on (every such
mark listed in one park, under the question), a question, cite or SETTLED
BY naming a test the run started with (the test question, naming the test,
where an `override:` naming it lets the change stand), a `SPLIT:` line
under it giving two readings of the request's words or of one spec line
(`SPLIT: the request "<its words>" reads as <one>, or as <the other>`), or
`RECOMMEND: none` (a recommendation that leaves the answer to you, such as
`The person names a date`, counts as none). a gap two readings of which
would change what is built and that the lead does not type as a SPLIT is
decided and listed first. a mark typed kept, `spec: breaks
<spec file>:<line>, kept` (one line of a spec file the run started with,
nothing after `kept`), is the lead's own decision, its recommendation
leaving the line as it is, but only in a flow whose `spec_files:` is
`additions` or `read-only`: there the spec files' check holds that line
unchanged to the end and a lead's entry never lets it change, and only on a
plan whose QUESTION cites that same line, whose decision goes on record; on
a plan that asks none or asks about another line, and in any other flow, it
parks like a plain `spec: breaks`, as
does `, changed`. a `spec:
breaks` mark parks the run with no
question too, but one in the second form, `spec: breaks <file>:<line>,
already at <code file>:<line> "<quote>"`: by its own words the code broke
that line before the run, so it is beside the request, asks you nothing and
parks nothing, whether or not its quote is on a line of that file. the head
says it, and the steps after the plan are told to leave it as it is, a
behaviour `fix: <file>:<line> for <the path>` for it included. a plain
`spec: breaks` of the same spec line on the same page says the request
breaks it too, and is asked like any other.

a run changes what the request needs and nothing else. what a step finds
beside it (an ADJACENT item, that mark) and off the request's own path (which
items the lead rules on is below) is changed by nobody and stops nothing:
the head lists each defect once under `found beside the request, not
changed:`, two steps' words for one defect joined with none of them lost
(`guardrails.md`, "a ticket"), with whether it lies
on the same user flow, those first. that is a program's reading: its file is
one the request names or the run changed, or a file the run changed names
it. a product file the run changed that neither the request nor the plan
names (the planner's page, or in a flow with none the pages of the steps
before the first that writes the product), nor the handoff block of a step
that ran before that one, is said under `changed, and not named by the
request or by a step before the change (it stops nothing):` with the reason
its step gave. one named there only as found beside the request says so, and
one a step only read counts as not named.

a run an older version stopped on such a mark, to be fixed, is carried on
as that version began it. in it, the test writer names
the sibling's test on a `SIBLING TEST:` line, one line per test when the
marks sit on several code lines, and once its red-test gate passes the
runner runs each named test alone in a checkout of the start commit, with
the run's test changes laid in. each mark is proved by the first named test
that does all of the below for its code line; a mark none of them proves
parks alone, with why each test does not, and the marks proved beside it
keep their test. the marks are read at the first step whose red-test gate
passes, whichever step that is: in a flow with a lead, keep the step that
names `SIBLING TEST:` its only red-test step, or a red-test step before it
that names none takes the waiting marks off as not shown broken. a test
must be one this run added, and
red there on an assertion or on an error raised in a product file the run
started with, and that run must execute the named code line (any line of
the statement holding it), seen by a line probe python loads at its start
from a folder put first on the test command's PYTHONPATH: a `sibling-red`
check on the test writer's line, the kind and where it was raised in its
detail. red on a missing name or on an error raised in the test file (a new
function, a new parameter) is a test of the new path, and so is a test red
by its assertion that never reaches the named line (a new branch of the
marked function, a new keyword's error caught in the test); that, a pass, a
test the run started with, a test that cannot run alone, a named line in a
file that is not python, a test command whose python does not load the
probe (`python -E`, `-I`, `-S`, or a runner that sets its own
`PYTHONPATH`: the line is then never seen, and the mark parks with "ran
where no line probe loaded"; before python 3.12 a test command that sets
its own trace, as coverage does, hides the line too, and the mark parks as
never reached), or no such line parks on the mark as a plain `breaks`
there, before any code is written. the check reads only that the line ran,
never why: a test of the new path whose run passes through a line the
sibling path shares (a common error writer, the argument parser, the top of
`main`) reaches the marked line on its way, and passes the check as a
sibling's test would. the test's assert lines, printed in the handoff, are
where that shows, for you to read.
before the run ends, the mark is shown fixed by the newest red-first record
of its test: the red-first gate ran it red without the change and green with
it, and every file of the test tree (as bytes: the test's own file and every
other test module, helper and data file), the conftest.py and pytest.ini
files over it, and the product files are still as that gate ran them. no
test runs then, and the line ends `read off the red-first gate of <step>`.
with no such record (any test-tree file changed after it, a case added
beside the test included, or no red-first gate ran on it), the test as the
run leaves it is run on the start commit again the same way, and it must
pass on the code as the run leaves it; the line then ends `run again at the
end`. either way the runner's own line holds an
`already-broken` check and the handoff lists the item first under the
defects fixed beside the change, with the test's assert lines. where the fix
lives is the lead's to decide, and no check puts a function back: a fix in
the marked function, in a helper it calls or in the function that calls it
is shown the same way. a test gone from the tree, one that does not pass at
the end, or one no longer red on the start commit is observed only: the
handoff lists it under not done, as `would stop the run, observed only (the
outcome is not changed for it):` `the runner could not show <spec line>
already broken at <file>:<line> fixed: <why>`, the runner's `already-broken`
line carries the same words after `would stop the run, observed only: `,
and the outcome, the journal word and the exit stay as they are. the runner checks the test runs the named line and fails on the start
commit for its outcome and passes now; never that the test asserts what the
spec line says. a run folder written by an older version that stopped while a
function was put back holds a copy under `kept/`; a resume of it puts back
only that file, only from that copy and only when the file still holds what
that check wrote; otherwise it leaves the file and says where the copy is.
a fresh run in the same place does not look. a mark
still held when the run ends with no test of the run that showed it broken
parks as a plain `breaks` too, never passes. the marks a run holds, the
marks taken off as not shown broken, the ASSUMED items that answered a step
and the findings put to the lead are kept in the run's `rulings.json` and
carried by a resume: a mark proved before a park is shown fixed on the
resumed leg, a resume of a run that stopped at the end on a mark carries on
with your answer as the ruling on it and neither proves the mark again nor
writes `already-broken`, and a carried record that cannot be read parks
the resumed run at its end.

a breach on the path the request itself builds or changes stays in the run,
whoever finds it and however late. every ADJACENT item says so on a line of
its own, `on the request's path: yes` or `no`, and at the end of each step,
once its gates passed, the lead rules on every finding no word holds on:

- one marked `yes`, a step's own `fixed: yes` on it or not; one with no mark
  (the older form) or a mark that says neither; and one that cites a code line
  that cannot be read;
- one marked `no` before the run changed a product file, once it has;
- one marked `no` that cites a product file this run changed. how the code
  reaches the line is not looked for: the lead reads the change;
- one it ruled `beside`, once a product file the finding cites changed after
  that, or, when it cites none, any product file.

an item marked `no` in a file the run did not change, found once the code is
there, goes to nobody and costs no pass, and so does one that cites no line of
the product (a readme, a test, words alone). an item of the lead's own is its word
as it writes it, `beside` unless it marks it `yes`, and it is not asked about
its own `yes` before there is code. all of them go in one numbered ask that
says why each is asked, so a step costs one pass at most; one finding is asked
about twice at most, whatever its marks were, and then the head says it is not
settled. two items are one finding when they cite the same code lines, by where
those were when the run started, and the same spec lines, or, with no spec line
on one or only some of them shared, in words that read alike; two items of one
page are one only when their words read alike too. the later takes the ruling
on the earlier, unless it is marked `yes` and the earlier was not. one sent back is not sent back again. the
items of a go cut short by a question and of the leg a resumed run carries on
are read the same way. a DOUBTS line that names a question the
lead decided by its first words goes in the same ask. a flow that writes no
product asks none of
them, and one with no lead has nobody to ask: the head says what nobody ruled
on. the step ran on the tree as it is now, so
its cites are read there, and on the start commit only where the file as
it is now has no such line; the ask prints each cited line with `(as the
file is now)` or `(as the run found it)` after it. the lead answers each
with `FIX <n>: <spec line> for <the path>` and the `spec: breaks ...,
already at ...` marks under it, `DECIDED <n>:` with a `why:`, `STALE <n>:
<spec file>:<line> "<the line>" -> "<the line as it should read>"` when the
code is right and the spec line is out of date, or `ESCALATE <n>:`. every
mark under a FIX is read, up to the next numbered answer or the first line
after a blank one that is no mark, and so is every FIX block of one number:
a lead that writes one block per mark has the marks of each read under that
number, a mark written twice held once, under the first block's FIX line
(so a later block's mark on another spec line is observed as one its FIX
line does not name). a mark whose quote is on the code line
it names as the run found it is held there; one whose quote is on that line
only as the file is now is held at the line the file's own line map gives
for it as the run found the file: the same line where the change left its
block as it was (however often its text repeats in the file, as a column of
raise lines does), or the line the change rewrote in place (a line added
beside a changed one is not; a line's end, CRLF or LF, is no change). only a
line the run added is held by its quote, at the one line of the file as the
run found it that holds it, and not where several do. so its sibling test is
run on the start commit where the breach was. the mark is held whichever line of the
file it names: a fix at the line the breach starts from (one print site for
several raises) is the lead's to choose. under the runner's `already-broken`
line, every such mark carries `the lead's fix for what was found at
<file>:<line>, ... (finding <id>, ...)`, the lines the finding cited (`no
code line` when it cited none, as for a doubt that disputes a decision) and
the ids of the findings it answered (the step line's seq and the item's
number). the mark is held at its line as the run found the file and the
finding cites the file as the step saw it, so the head joins them by id,
never by a cite's text. the sibling probe that proves such a mark also
runs its test over the start lines the finding's cites were placed on, and
the `already-broken` line carries `its test on the start commit reaches:
<lines>; does not reach: <lines>`. a finding whose every cite was placed
and is reached by the test of a fixed mark held for it is shown fixed by
that effect, under `also fixed beside the change:`; any other stays under
`found beside the request, not changed:` with `; the runner's check shows
<spec line> fixed at <file>:<line> as the run found the file (<test>)` and
each cite's fate (`reached`, `not reached`, `not placed: <why>`), or, with
no reading of the lines, `it does not place the lines cited here on that
file, so it does not say this is fixed`. this reading feeds the head only
and never stops a run. under the one decision, each finding the lead
answered with a FIX is listed as `- the lead's fix for what was found:
<the finding> (<roles>)` with each of its marks' fates under it: `held and
fixed: <spec line> already broken at <file>:<line> (shown by <test>)` (or,
when that test is red at the end of the run, `held, shown by <test>, which
is red at the end of the run: <spec line> already broken at <file>:<line>`,
and the finding stays under not fixed), `held and not shown broken: <mark>:
<why>` and `not placed: <mark>: <why>`. a
mark sends the run back to the step held to a red test, for a test of the
request's own path that fails on the code as it is now. such marks are held
for no proof on the start commit, where that path is not, so what is said
above of a held mark's fate is read on an older run's record only. a fault
that breaks no line of the spec, a crash say, is marked
`FIX <n>: the request for <the path>` with `spec: breaks the request, already
at <file>:<line> "<the line>"` under it. a decision goes
on record as the lead's; one on a disputed decision that names, or whose why
names, a test the run started
with is sent up as the test question with the decision as its
recommendation; a stale line that is the finding's spec line, reads as
quoted when the run started and gets a new text is listed on the head
among the questions, with the line and the text proposed, and the run goes
on without waiting on it. only the lead's escalation of a disputed decision
parks; what a step found never does. the run has
built and its gates passed, so an answer the runner cannot take never stops
it: a mark in no `already at` form, a quote on neither tree, a quote on no
line or on several lines of the file as the run found it, a mark in a test,
spec or runner's file, a FIX line naming another spec line than its mark,
a FIX with no mark, a stale line that does not hold and an answer in no
taught form are each listed under not done as `would stop the run,
observed only (the outcome is not changed for it):` `the runner could not
take <lead>'s answer to what <step> found: <the one cause>`, and the
finding is not ruled on. a mark held this way that
its sibling test does not show broken (no `SIBLING TEST:` line, a test
that does not reach the line or is not red on the start commit), or that
no test of the run showed broken by the end, is taken off and listed the
same way (`<the mark> is taken off as not shown broken: <why>`), where a
mark the plan held parks.
a lead the run cannot pay for leaves the finding not ruled on and the run
goes on. once the run has written product code, the lead's pass on a
finding and the one pass it sends the test writer on are work the plan did
not hold: their calls are counted apart from the call cap, so the flow's own
steps after them still have the calls the cap left them (`guardrails.md`,
the spend cap).

what each finding ends as is read once, on the tree the run leaves
(`runner/fate.py`), from its typed mark, the lead's answers and how the code
it cites stood when each was given: a word given on code that has changed
since is no word. the first that matches holds:

- **found**: the flow has no step that writes the product, so a finding is
  what the run is for; under `found, and this flow changes no product:`.
- **fixed**: it was sent back, the only finding of its round, and all of this
  holds: a line it or the lead's mark cites changed after that; a test the
  round added was seen failing on an assertion on the code as it was sent back
  and is green at the end; no step names the finding again after the change.
  the runner runs the round's new tests once, as the step that wrote them
  ends, to see that: a missing name or a file that does not load is no such
  failure, and only python tests are run so. it is under why, `found late on
  the request's own path, sent back and put right:`, with the line, the step
  that changed it and the test, and by itself a line this run had not written:
  a shared line may change for the request's own path, and every other path
  through it changes with it. a step's own `fixed: yes` proves nothing,
  whatever test it names or wrote: the item ends like any other, with `said
  fixed, shown by <test>, which nothing the runner saw ties to it` on its line.
- **left on the request's own path**: the lead called for a fix, or its finder
  marks it `yes` and nobody ruled on it, and no product file changed by a byte
  since, a text file included, with every line it cites read. first under not
  done, as `on the request's own path, and not fixed:`, with why. a run that
  got through with one ends `done in part`, exit 3 (`journal.md`, "how a run
  ended"), and is not stopped for it; nothing else ends a run so.
- **beside**: ruled so on the code as it ends, or marked `no` in a file the run
  never changed, before the code was written included, or marked `no` and
  citing no line of the product. no word holds on a line that could not be
  read, the lead's own included. under `found beside the request, not
  changed:`, with whose word that is and when it was given.
- **not settled**: everything else, second under not done, as `not settled,
  may lie on the request's own path:`, with why: the code changed since it was
  sent back or marked `yes` and nothing proves it put right (`<test> was added
  and is green, not proven`, or a fix in the caller of the line it cites), a
  step names it again after the change, a step says it fixed it, its finder
  marks it `yes` after the lead ruled on it, its finder did not say, a line it
  cites cannot be read, it was marked or ruled beside before the file it cites
  changed, the lead left it to the operator, or the record does not hold how
  the code stood. the run stays `done`, exit 0.

every one but fixed gets its ticket. the head's first line counts
the ones left on the request's own path and the ones not settled (`done in
part, with 1 defect left on the request's own path and 2 not settled`), and
the one decision then reads `nothing holds the run; 3 lines below wait on
the operator`.
two steps' items on one defect are one line, under the state that asks more of
you.

the retro may not ticket a spec file: a change to one is the operator's. its
nice-to-do (or doc edit) on a spec file whose evidence quotes one line of it
as it reads now is refused as a ticket and put on the head after the run, in
the same form: the line, and the line as it would read (for a `replace "<now>"
with "<after>"` claim) or the claim. the run's outcome stands.

the lead may ask an architect or a business analyst before it decides its own
question, by a line under the `QUESTION:`, `CONSULT: architect <the one thing
it needs>` or `CONSULT: ba <the one thing it needs>`, and `consults` caps how
many a run makes, one per question:

    consults: 2

0, the default, turns it off, and no shipped flow turns it on, and only the
lead is taught the `CONSULT:` line, only when the cap is above 0. a consult
answers under its role's file (`architect.md`), so `consults:` above 0 in a
flow with a `ba` or `architect` step is refused when the flow loads. the
preset in `flows/_preset` is such a flow: build-feature's work with a business
analyst and an architect as steps after the planner, each ending on a typed
line its regex gate reads (`REQUEST: one reading`, `DESIGN: <file> owns
<what>`), with `consults: 0`; no list of the shipped flows names it, and it
runs by its folder's name, `_preset`, which is also its `name:`, so the tier
table gives its seats and its retro their defaults as it does a shipped
flow's. the two roles are
in no step of the route, read only, and decide nothing. the page is read for
every risk above first, so a question that names a test the run started with,
sits beside an unruled spec mark, carries a `SPLIT:` line or a line the runner
cannot read parks as it would have, with no consult; so does one whose
`RECOMMEND:` hands the answer to you. the consult is handed the question, each
line it cites as the run found it, the request, the lead's recommendation and
the rulings in force, and answers `FOUND:`, one to three `from: <file>:<line>
"<the line>"` lines, one `RISK:` line (`none`, `spec <file>:<line> "<line>"`,
`test <file>::<name>`, `split the request "<its words>" reads as <one>, or as
<the other>`, or `person <what only you hold>`) and, when the lead
recommended, `AGREES: yes` or `AGREES: no <its answer>`. a `RISK:` other than
`none` parks the question with what the consult found under it (a start test
as the test question), and a `split` that names no two readings (`split
none`, `split -`) parks it as well; a `RISK:` line in no taught form, two of
them or none, an empty answer, a consult the run cannot pay for and one that changed a file
park it too. with `RISK: none` the lead goes once more, the answer last in its
prompt and the `from:` lines it gave checked against their lines, and its
final page is read as any lead page is; a page that leaves the question out
parks it. a checked `from:` line is the reason recorded beside the decision
when its own `SETTLED BY` gives none, a `from:` line not on its line is
dropped and said, and an `AGREES: no` goes on the record beside the decision,
never parks. the consult has its own line in `steps.jsonl`, `won` `evidence`
(its risk sent the question to you), `cite` (its line became the decision's
reason) or `none`; the questions consulted on are kept in `rulings.json` and
carried by a resume, so a question is never consulted twice.

a question another step asks the lead, and the lead's decision of it, are
read by the reader the lead's own question goes through: a NEEDS that names a
test the run started with, or carries a typed `SPLIT:` line beside it whose
quote is in the request or on its spec line, whatever characters it holds and
however few its words, or cannot be read (one in no taught form parks
unread), goes to you with no lead call; a `SPLIT:` that quotes nothing, or
words that are not there, goes to the lead, on the question and said as not
checked. a decision
that names a start test comes to you as the test question, the decision its
recommendation, before any step acts on it. a question names a test only by
the test itself: its id (`tests/test_cli.py::test_one`, a test or a test
class of that file as the run found it), a cite whose lines hold a test there (its decorators
included), or a test module named whole. a cite of a fixture's or a helper's
lines, `conftest.py`, a helper module or `__init__.py` of the test tree
names no test, so the lead is asked and the handoff lists the mention under
`would hold a question from the lead, observed only`; a change the decision
then makes to such a file is the test-edits check's. a cite past a file's
end, a file that cannot be read back or does not parse, and a data file of
the test tree are still the test question. a
question or
a mark you already answered in this run, with
`--answer`, is not asked again: a mark whose every cited line a mark of the
same kind you answered cited is passed over, however it is worded around the
cite, and a mark on a line you were not asked about still parks; a question
asked again in the same words is passed over, and one asked in other words is
the lead's to decide like any other, its record naming your answer as the
reason when its SETTLED BY line quotes your answer in `decisions.md`, the
entry `--answer` wrote in this run, by line or by the entry's stamp: a line
of your answer itself, never the entry's heading or the question it
repeats. a line of your answer quoted whole counts however short, so a
one-word answer can; any other quote of it needs three words. a mark on a
line a `request:` answer of yours held is passed over too. in a flow that
names a lead, the park offers a second form: an answer that opens with `you
decide` hands the call back: the step that asked makes it, and a later decision of
the lead's with no other reason names the line of `decisions.md` your
answer starts on. a mark on a line you were not asked about still parks,
and any other answer decides only the question it was given to. how it reads in a run is in
[the journal](journal.md#when-a-step-asks-for-a-ruling).

## 9. say how hard a step thinks and how much it says

two keys on a step trim what its model spends:

    - role: planner
      effort: low
      verbosity: terse
      tools: [read, grep]

`effort` is how hard the step's model thinks: `low`, `medium`, `high`,
`xhigh` or `max`. it is over the tier's level and under `--effort-for`
(`providers.md`, "how hard the model thinks"). the api sends it as
`output_config.effort`, `claude` as `--effort`, and a command that is not
`claude` cannot act on it: its line says `"applies": false`.

`verbosity` is how much the step says back: `normal`, which is the same as
leaving it out, or `terse`. a terse step gets `agentweft/fragments/terse.md` after its
rules and a token cap: 8000, or 16000 at `high` and above, where thinking
needs the room. that is a quarter of the api provider's own default cap, not
of whatever cap the step would have had. a lower cap already set stays: a
`max_tokens` in the provider block on the api, a
`CLAUDE_CODE_MAX_OUTPUT_TOKENS` in the run's environment on `claude`.

the api sends the cap as `max_tokens`, so it holds the answer and the
thinking before it. `claude` gets it as `CLAUDE_CODE_MAX_OUTPUT_TOKENS`, which
holds every model turn of the step, a tool call's input included, so a file
written through a tool could be cut off inside that call. a terse step is
therefore refused when the flow loads if it may write a file: `writes:
tests`, `product` or `spec`, a `tools:` list with `write` or `edit`, or no
`tools:` and no `writes: none` at all. a command that is not `claude` gets the
words and no cap, which its line says. an answer cut off at the cap fails the
step when the provider reports `stop_reason` `max_tokens`. keep `terse` for
steps whose answer is short by nature: a plan, a verdict, a list.

any other word in either key is refused when the flow loads.

a step is answered by the model it asked for or by none: every `claude` call
runs with the cli's model switch off (`providers.md`, "the model switch").
when a step's transcript still shows another model answered it, the run says
so first, on the console as the step ends and at the top of the handoff's run
section. what it does next is the flow's:

    on_fallback: park

`flag`, the default, says so and goes on. `park` stops the run after that
step, before the next is handed its output, waiting for you the way a
`pause: user` step does: read what the step produced, edit it if it needs
it, and `--resume` carries on from there. a step whose verdict sends the work
back, and the flow's last step, have nothing after them to hold and are only
flagged. a retro another model answered under `park` has none of its FACTS
block acted on: no fact or ticket is written, the handoff's line
says they are held, and `retro.md` keeps what it proposed. any other word is
refused when the flow loads.

    acceptance: true

asks for one acceptance check per requested item (both shipped flows say
it; a flow that says nothing makes no such call). after the last step of a
run that got through, before the retro, the runner makes one call of its
own, never a step of the route: its model is handed the flow's
`acceptance.md` with the spec as the run found it, and the request, never
the brief or what a step wrote or ran. in a run the operator answered it is
also handed each answer, which settles what it was asked, and each spec line
changed where an answer lets it: the line now in its place with the one before,
or that the file has no such line now, and each time that what binds is what
the file says now, never that a rule is gone. it writes `ITEM: "<the request's
words>"` with a fenced test file under it per item. the runner counts the
items itself (each ITEM whose quote, three words or more, is in the request,
plus each numbered or bulleted request line no ITEM claims, said as not
claimed (a quote claims the lines inside it, else the shortest line that
holds it and is not claimed yet)), then runs each check with the flow's red-test command in two
checkouts no step saw: the start commit, where it has to fail (exit 1, or
exit 2 for a check that cannot import a name the request adds), and the
place as it is now, where it has to pass (exit 0, with at least one test
run: a check that skips every test could not run). where the run started over
uncommitted work, a check that flips so is run once more on the place as the
run found it (that work laid over the start commit); green there, it is said
as `already held at the run's start`, never met. an item is met only so, and
the call's own line in `steps.jsonl` says `<n> of <m> requested items met`.
a standing line of the task (`the spec is TASK.md`, `standard library only`,
`pytest for tests`) and a bullet that only opens the numbered list under it
(right under it, or past a blank line when the bullet ends in `:`) are not
items. a check green at the start and red now says its item is not
met; one that reads the same on both, or could not run (it does not reach a
module the project has, say), leaves its item `not shown`, never not met. it
is observed: the count is in the handoff's full record and not on its head,
and the outcome and the exit code are never changed for it. a count it could not make (no start commit, no red-test command, a
project whose `tests:` name another runner than pytest, the call cap reached,
a failed call, an empty answer, nothing counted, an error) says `did not run: <why>`
on that line, is in the head's count of gates as `1 counted nothing (acceptance:
<why>)`, and never stops the run. a run that stops makes no such call. no step may be called `acceptance` or
read `acceptance.md`.

## 10. say whether the run looks back

every failed attempt already has a why on its line in `steps.jsonl`, and
`retro:` adds one last step that reads them. every shipped flow, and the
template, says

    retro: true

so the retro is on by default in what ships; a flow opts out with
`retro: false`, and a flow that says nothing runs none. `retro:
conditional` runs it only after a run that had something to look back at:
it changed a file (one that was already modified before the run does not
count; outside git the run cannot tell and it counts), had a failed
attempt, a gate that could not do its job, a refused write or a fact's
check that broke or could not run, or asked a question (a ruling written, a step that asked or was decided for, a park).
any other run prints `retro not run: conditional, and the run changed no
file, had no failed attempt, no gate issue and no question` and spends
nothing on it.

once the handoff is written, every run that ends hands the retro role
(`agentweft/roles/library/retro.md`) its record, with the retro skill
(`agentweft/skills/retro/SKILL.md`) as the procedure: the why line of each failed
attempt (a gate that failed, a send-back, a stop), each gate that could not
do its job (an `issue`, `docs/gates.md`) and each shell write a step went on
past after the hook refused it, by seq and step; each step's DID, ASSUMED,
TRIED and DOUBTS lines; a DOUBTS line that leaves a gap because other
functions or places do the same or follow the same pattern again under a
heading of its own, which sends the retro to read them and name each by file
and line (the part is there only when a step wrote such a line); and each
defect it found beside the change (its
ADJACENT items, `docs/journal.md`, "what each step hands over") with whether
it was fixed and by which test, a defect left not fixed being the retro's
`nice-to-do` on the product file, its evidence the line the defect is at
(a `defect` fact is refused); for each reason a step gave (its BECAUSE items) whose `led
to:` the record holds, by seq and step, only where the runner found it: a
test id, the diff of a file and its lines, `decisions.md <stamp>`, the
step's own TRIED, ASSUMED, QUESTION, WOULD PASS or CATCH lines, or the
`DECIDED:` line a lead answered with when its decision went on record; never
the reason's own words, and a reason that led to nothing or to what the
record does not hold is not handed at all, so a fact's `why` rests on
evidence the retro can cite (a file line, a test, a ruling); the rulings
written in the run; the files git says
it changed; the docs that name one of those files or a name the diff took
out or put in (a flag, a function, a class), with the lines that name them,
at most 6 docs and 4000 characters, the ones left out at the cap named on
one line of at most 300 characters, the ones past it counted; the test
coverage a step named as missing (`docs/flows.md`, "the brief the run
keeps"), each to keep as a nice-to-do when the run's tests left it
uncovered; the new python tests of the run that look alike, a lead the
runner reads at no model cost (`agentweft/runner/duplicates.py`: in one file, so one
tier, their bodies share at least 80% of their tokens, every string and
number counted as one), one line per group, and the nice-to-do that names
two or more tests of a group is kept once a run, a second one refused,
whether a fact, a test guard or a doc edit makes it, and kept without a
check, `unchecked: a merge ticket` (a check is one grep and its exit code,
which cannot count, and a merge keeps one of the names it greps for); the
project's facts that are stale or hold for those files
(`docs/journal.md`, "what is known about a file"); how many new facts, and
how many nice-to-do tickets, it may write; `why.md` when the run stopped
short; and `handoff.md`, with the steps' reasons taken out of it (the
operator's copy keeps them in full). for every pass in full it is pointed at
`runs/<run-id>/retro-view/steps.jsonl`, a copy of the run's steps.jsonl
with no BECAUSE item on any line and each answer file a line names copied
beside it with the BECAUSE section of every block in it taken out, and the
gate record as it is;
the handoff it is handed names that copy, and the run's own steps.jsonl and
answers keep the reasons. a clean run is
handed `- none failed` and the rest, so the retro keeps the facts and the
docs even when nothing went wrong. it writes `runs/<run-id>/retro.md`: per
failed attempt what failed, why, and which gate, prompt or `flow.yaml` key
to change for the file the fix touched, the one change to make first, a `## docs` line per named doc,
`current`, `edited` or `ticket`, an EDITS block when it changed a file, and
one FACTS block. it is granted `read` and nothing else, whatever the flow's
steps are granted, but on a run it may edit (below).

the FACTS block is the one part the runner acts on (`agentweft/runner/upkeep.py`):
a `fact`, a `supersede`, a `re-anchor` and a `retire` are done once each
holds against the record (`docs/guardrails.md`, "the facts only the runner
writes"), a new fact written as `by runner from retro`. the runner changes
no other file of the tree for it, and a retro that may not edit changes
none: a doc, rules or instruction file the run showed wrong, and a test
that would have caught what went wrong, is a `nice-to-do` fact, a ticket on its one file for the
planner of a later run that touches that file, whose own gates then hold
the change (`docs/guardrails.md`, "a nice-to-do"). an `edit` (file, `now`,
`after`, `because`; an older `doc` item reads the same) an answer still
gives is kept as that ticket once it can be one: its file is in the place,
`now` is on one of its lines, and the claim `replace "<now>" with "<after>"`
passes a ticket's size rule; its why is the `because`, its evidence the line
`now` is on. a test `guard` (`where`, `what`) is kept as the ticket `add a
test: <what>` on its `where` file once that file is in the place, its
evidence its own `source:` or the source of the fact it names by id. one
that cannot be a ticket (no file, a file not there, a claim the size of a
task, no evidence) goes to `facts/PROPOSED.md` with the reason. a test guard
for a defect the run left in place is never a ticket: one whose `guard:`
names a `defect` fact on record by its id, or the `seq <n> <step>` a
`defect` fact of the same block cites as its source (read with case,
leading zeros and a step's `.md` set aside: `seq 08 Reviewer-runs` is
`seq 8 reviewer-runs.md`, `F-2` is `F-0002`), passes on the tree only by
holding the defect, so it goes to `facts/PROPOSED.md` with that reason. a
gate or `flow.yaml` key guard is a line for the operator. `facts/PROPOSED.md`
keeps nothing else but the guards a recurring fact is owed. the runner
renders `facts/INDEX.md`, a line per live fact and the stale ones apart.

    retro_edits: on

lets the retro edit on a run that may: its outcome is `done`, the place has
a start commit, a step of the flow says `writes: tests` or `writes:
product` (`none` and `spec` do not count), its call goes through the edit
tools' hook (`claude` at the floor, or the scripted provider), and the
fence could read the place before the call. there its call is granted
`read`, `grep`, `write` and `edit`, no shell, and the record it is handed
says `you may edit: yes`; anywhere else it keeps `read`, is told why, and
what it writes anyway is put back. the fence, the EDITS block, the test
gate and the lead's page that hold each edit are in `docs/guardrails.md`,
"what the retro changes in the tree". `retro_edits: observe`, what a flow
that names none gets and so what the shipped flows run, puts back every
edit still kept after the gates and the lead's page, keeps what the retro
wrote in `retro.patch` as proposed, and turns it into the nice-to-do it
would have been; a test the retro added stays when the lead confirms it and
the flow's whole test run is green with it, which costs one more run of the
whole suite after the work is done whenever another edit beside that test
went back (no model call; at most the gate's timeout). `retro_edits: off` keeps `read` on every run.
`AGENTWEFT_RETRO_EDITS` sets it for a flow that names none; yaml reads a
bare `on` or `off` as true or false, which is the same answer.

a nice-to-do labelled `critical` (one without which the run's work should
not be taken as done) goes to the flow's lead (section 8) once the block is
acted on, as a question with two options, `re-iterate now` and `accept as
later`. the lead's `DECIDED:` opens on one option's exact words; with a
`why:` it is recorded in `decisions.md` as its decision, and the ticket
becomes `important`, first for the planner of the next run on its file, or
loses its label. the handoff lists each under "critical tickets, for the
lead" with what was decided. a flow with no lead, a lead that escalates,
gives no why, or whose `DECIDED:` opens any other way ("no need to re-iterate
now"), goes on past the option other than after a `:`, `-`, `,`, `;` or `.`
("re-iterate now is not needed"), takes it back after one ("re-iterate now:
no") or names both options, leaves the ticket `critical` and the decision
yours. the runner changes nothing in the
tree for it either way; the lead's go is its own line after the retro's.

none of it is staged. under `commits: none` the handoff ends on "the
retro's changes (unstaged, the operator's to stage)": a line per store file with
why. under `commits: wip` or `squash`, on a run whose steps all passed, they
are one commit of their own after the task's, `retro: kept <n> facts
current`, and the section says "in their own commit, the operator's to review" with
its sha; a run that stopped short leaves them unstaged and says so, since
the leg that carries it on commits after it, and that leg takes the store
files as it finds them as the runner's, nothing for a step commit.

what the runner did with each item, each refusal with its reason, goes at
the end of `retro.md` under "what the runner did with the FACTS block", at
the end of `handoff.md` under "the retro's proposals", and on the retro's
line in `steps.jsonl` as `facts` (`written`, `tickets`, `counted`,
`changed`, `refused`, `proposed`, `owed`, and `escalated`, each critical
ticket with what the lead decided, null when it did not). a block that does not parse
writes nothing and says so in one line; an answer with no block changes no
fact and no file.

    facts_per_run: 3

caps the new facts one run writes (3 when unsaid); the same claim on the
same scope as a live fact is counted on it (`seen: proposed 2, ...`), once a
run. a `gate-issue` or `defect` fact counted again climbs: in two runs it is
`important`, in three a guard is proposed for it marked `recurring`, from
four on the handoff lists it as hardening owed every run until it is
retired.

    tickets_per_run: 3

caps the nice-to-do tickets one run's retro has the runner write, beside
the facts (3 when unsaid); one past the cap is refused with the reason.

    lane: off

keeps the flow's runs out of the project's facts altogether: no heal at the
start, no fact handed to a step, nothing the retro proposes acted on (its
`retro.md` ends `the flow's lane is off, so the FACTS block was not acted
on`), and the retro is told it may write 0. a step is still held to leaving
`facts/` as it found it. `lane: project`, the default, keeps them in the
place (`docs/journal.md`, "what is known about a file"). yaml reads a bare
`off` as false, and false is off too. with the lane off no fact's check runs
either.

    conformance: fail

a fact can carry a `check:`, one grep the runner runs itself after every
step that changes a file in the fact's scope (`docs/guardrails.md`, "a
fact's check"). by default, `conformance: warn`, a broken check is said on
the step's line and in the handoff, it stays on the head until fixed or
ticketed, the step that writes the file is handed it on its next go, and
the run goes on; `fail` makes it a
gate that sends the step back, and a resumed leg is held to a break the
last leg left. a check that cannot run is never counted as one that held:
it is said, and under `fail` the gate passes with an `issue`.

the rest of what it writes is advice, never a gate. a retro that errors or
comes back empty is a `retro.md` line in `steps.jsonl` with `outcome:
failed` and the why; one that cannot even write that line only prints why.
either way the run's outcome, exit code and journal status stay what they
were. its line has its cost and seconds like any step's and `won: none`; it
is not in the budget plan (`budget` is null), it comes after the handoff, so
the handoff's spend and chain leave it out while the journal line and
`manifest.json` count it, and a resumed run's handoff counts it among the
passes it picked up.

a run that stops to wait (for a ruling, the operator, the provider's limit, the
budget or an interrupt), or one at its call cap, holds its retro and prints
`retro not run:` and why. under `retro: true` or `conditional` the steps
leave the retro one
call of a cap of 2 or more, so a run gets to its cap only by a wait or a cap
of 1 (`docs/guardrails.md`, the call cap); a flow whose lead reads the
retro's edits on a page (a lead, a step that writes tests or product, and
`retro_edits` not off) and that names `retro_edits` itself leaves two of a
cap of 3 or more, the second for that page; one that sets `max_calls` and
names no `retro_edits` keeps the one call, and its lead reads the page only
when the cap still has room for it. the shipped flows that set a call cap
carry those calls in it, over what their steps take: build-feature 14 (it
names `retro_edits: observe`, its lead's page among them), fix-with-test
10, ops-check 9, code-review 7, weekly-digest 21, repo-audit 27. a flow of
your own with a retro does the same: give `max_calls` one more than the
steps need, two with such a page and `retro_edits` named. a flow that sets no `max_calls`
(release-notes, summarise-and-check, the template) leaves the built-in cap
to its steps and gets the retro's call, and the page's, on top of it; a cap
the operator sets for it (the `max_calls` setting, or `--max-calls N` for the
run) keeps no call for the page, which is asked only when that cap still has
room: under the setting the run gets N + 1 calls, the retro's on top, and
under the flag N, the retro's among them. its failed attempts are not lost:
the leg that
carries the run on hands them to its own retro, with its own. an attempt one
retro was handed is not handed to the next, and a stop that waited is not a
failed attempt. a run a tool fault stopped (`exception`: the provider refused
the call outright, no credentials say, or the runner itself raised) holds it
too, with `retro not run: the run stopped on exception`: a provider that
refused a step refuses the retro the same way. its crashed attempt is still a
failed one for a leg that carries the run on. the retro is held the way a
step would be refused: a place
where a step left an instruction file (`docs/guardrails.md`, "the files that
brief the model") gets `retro not run: CLAUDE.md changed in ...`, since the
retro's model would start there and read it. `retro:` is true, false or
`conditional`; anything else is refused when the flow loads, and so is a step
whose role is `retro` or that reads `retro.md`. a scored eval case of the
flow runs it the same way (`evals/README.md`).

## 11. run it three times before you trust it

    python run.py my-flow --force

the first run tells you the prompt is wrong. the second tells you the output
shape is wrong. the third is the first one worth reading.
