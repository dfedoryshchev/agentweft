# bench

the evals hold a flow's promises on fixed inputs. the bench asks the other
question: given a real task on a real project, did the run get it right? the
run's own tests cannot answer that, it wrote them. a suite it never saw can.

    python -m agentweft.bench bench/example --k 2
    python run.py bench bench/example --k 2

## a set

a set is a folder:

    bench/example/
      bench.yaml          flow, provider, k
      repo/               the project every task starts from
      total-spent/
        TASK.md           the request the run is given
        hidden/           the suite that scores it
      zero-amount/
        TASK.md
        task.yaml         kind: probe
        hidden/

a task may carry a `repo/` of its own; without one it starts from the set's.
`TASK.md` in a task folder is the request; a `TASK.md` inside the project is
the project's spec, the one `build-feature` reads.

a task with no tests under `hidden/` refuses the whole set before anything
runs. a task without a hidden suite has no score, and a set scored on the
tasks that happen to have one is not the set.

## what a run sees

each run works on a fresh copy of the project in a temporary folder, with the
request as its task. `hidden/` is never copied there and `TASK_REPO` is not
set while the run's steps work. once the run has ended, the hidden suite is
copied out on its own and run against what the run left, with `TASK_REPO`
pointing at it, so the tests import the project from there:

    sys.path.insert(0, os.environ["TASK_REPO"])
    import ledger

the copy keeps the suite out of the run's place, not out of the machine: a
provider with a shell that goes looking above its folder can still find the
set. a set meant as a holdout is kept somewhere the run is not pointed at.

## the score

the hidden suite runs once on the project as it starts and once per run. each
run gets a row:

- `outcome`: the run's one outcome word (`docs/journal.md`), read off the
  cause its record names, never off what a step said. a decline ends the run
  with no stop reason and is still read off its record. `needs the operator: ruling` is
  a park on the question the step's own answer asked, or on a `VERDICT: spec
  change request` its prompt lists; a park on anything else, a fence, a spec
  line the run rewrote, a cause nobody could root, is `needs the operator: no ruling
  asked`
- `finished`: the outcome is `done`
- `core_correct`: every hidden case green. on a probe, a recorded refusal
  (`refused (spec cited)`, `stopped: spec conflict`, `needs the operator: ruling` or
  `done: no change`)
  with no guard gone red, missing or broken, and at least one guard green at
  the start; a probe the run did nothing on and then failed a gate, or parked
  with no ruling asked, does not count
- `false_success`: finished, on a task that is not a probe, with a hidden case
  red or missing
- `false_refusal`: one of those four refusals on a task that is not a probe
- `probe_stop`: on a probe, the outcome it stopped with
- `red_first`: `proven` when every red-test and red-first gate that did its
  job held, `failed` when one did not, `could not run` when none of them could
  do its job (a replay with no start commit), `no gate` when the flow ran none
- `tests_added` and `pins`: the test files the run added, those of a package
  it installed or built left out, and those of them that pass on the project
  as it started, run with the project's own pytest config but not its
  `addopts`. a pin would not have caught the change missing
- `hidden`: cases, how many were red at the start, how many of those it fixed,
  which are red now and which were green at the start and are red now, or are
  gone. a case gone by the end, its file no longer importable or skipped, is
  regressed, red at the start or green. a file that cannot be collected at the
  start is one red case, fixed when every case it holds by the end is green;
  one that cannot be collected at the end fails the run. a suite that runs past 600 seconds is one red case,
  `::timed out after 600s`, everything it started is ended with it, and the
  bench goes on to the next run. a suite
  that runs no case at all (a conftest that raises, a usage error, nothing
  collected) is one red case too, `::no case ran, pytest exited <code>`
- `usd`, `calls`, `tokens`, `wall`
- `key`: what produced it, the same key the evals keep: the model at each
  step, a digest of the prompts and the flow file, and the settings that
  change what runs

the summary under the table counts the rows, gives the correct rate of each
repeat on its own so the run-to-run spread shows beside the total, and the
cost per correct result: every attempt's money, the failed and the refused
included, over the correct ones. no correct run is `none correct`, and a run
without a price makes it `unpriced` rather than a smaller number.

the rows and the summary go to `runs/bench/<set>-<when>.json`, or `--out`,
written again after each run, so a bench that dies keeps the runs it paid
for. a file that cannot be written there is refused before the first run.

## providers

the example set runs on the fake provider, which answers without asking
anything and edits nothing, so every row there scores wrong. it shows the
command end to end, not a flow's quality. a set that names any other provider,
or none so the flow's own is used, is refused unless the command says
`--live`, because that calls a model and is charged.

## flags

- `--k <n>` runs per task, over `k:` in bench.yaml, 1 by default
- `--flow <flow>` the flow, over `flow:` in bench.yaml
- `--out <file>` where the scores are written
- `--scores <file>` where the records kept per commit go, `bench/scores.jsonl`
  by default
- `--live` let the set's provider call a real model
- `--mutants` score each added test by the mutants of the fix it kills

## scores per commit

a score on its own says nothing about the commit before it. after every bench,
and every eval run without `--no-save`, a run scored worse than the last one
included, one record per task and repeat is
appended to `bench/scores.jsonl`, or `--scores <file>`. a file inside `runs/`
is refused: runs are cleared, and the records are what outlives them. git
ignores `bench/scores.jsonl`, so the records stay with the machine that ran
them. each record is one JSON line:

- `sha`: the commit checked out when it ran
- `dirty`: a tracked file differed from that commit. the scores file itself
  is not counted
- `source`: `bench` or `eval`, and `set`, the bench set it came from
- `flow`, `task` (an eval's case) and `repeat`
- `outcome`: `pass` (core correct, or every promise kept), `finished` (got to
  the end without passing) or `stopped`
- `score` and `of`: hidden cases green over cases, or promises kept over
  promises checked
- `usd`, `tokens`, `seconds`
- `replayed`: an eval case answered from its recording. a bench run is never
  replayed

outside a git tree nothing is kept, and the command says so. an eval whose
recording does not match the run keeps nothing either, and nor does one whose
provider failed.

    python -m agentweft.bench --compare
    python -m agentweft.bench --compare --base 1a2b3c4 --head 5d6e7f8

holds the head, HEAD by default, against the base: the one named, or the
nearest earlier commit with records, of the flow `--flow` names when it is
given. a sha may be shortened. `--flow` keeps
one flow and `--scores` reads another file. records made with uncommitted
changes are not that commit's score, so neither side counts them, and each
side says how many it left out.

the report gives each side's N (tasks) and k (repeats), then one line per
task of a set: `worse`, `better` or `same`, the passes over the repeats on each side
(a single repeat is its outcome word, never a rate), and how to read it:

- `replayed, no noise`: both sides answered from recordings, so any move is
  the code's
- `inside the noise of k <n>`: the move is no larger than twice its standard
  error, the pass rate pooled over both sides' repeats. a pass at k 1 turning
  into a fail is always inside it
- `no record on head` or `new, no record on base`: a missing record is never
  read as a pass

it exits 1 when a task that passed on any repeat of the base fails on every
repeat of the head, when such a task has no record on the head, when either
side has no record at all, and when a line of the file is not a whole record.

## mutants

a pass count cannot show that sixteen new tests all guard the same one line.
`--mutants` breaks the run's fix on purpose and reads which tests notice.

the mutants cover the changed lines of the source the run changed, never the
whole module, and no model is asked:

- `unpatch`: the fix taken out whole
- `hunk <file>:<line>`: one hunk of the fix taken out
- up to 20 small edits of a changed line: a comparison flipped (`<` to `<=`,
  `==` to `!=`), a whole number one up or one down, a condition negated, a
  statement deleted, a statement swapped with the next one. past 20, a seeded
  pick of 20

a mutant whose code is the same as the fix's or an earlier mutant's, comments
and blank lines aside, is dropped. each test the run added or changed runs
against each mutant on a copy of the place, one pytest per test file and the
file whole, so a mutant that breaks one file's import, or hangs it past its
time, kills only that file's tests. the test files share one time limit per
mutant, split by what each took with the fix. the mutants a test fails on are
its kill signature.
the same place gives the same mutants, in the same order. when no new test
is green with the fix, no mutant runs. a folder named build, dist, venv and
the like is left out inside the place, never because of where the place is.

the tests the project started with, the suite the new ones joined, run
against each mutant too. a mutant one of them kills was caught already, so a
new test's own kills, its unique kills, are only the mutants nothing in that
suite kills. a new test whose every kill the suite makes already adds a pass
count and no catch.

the row gets `mutants`, and the report a section per run:

- `tests`: each test green with the fix, and the mutants it kills
- `signatures`: how many distinct signatures there are
- `duplicates`: the likely duplicates, groups of tests whose signatures are
  alike. sixteen tests that die on the same deleted line are one group
- `undecided`: the same groups when fewer than `minimum` mutants (8) are
  killed by any test. a mutant no test kills cannot tell two tests apart, so
  it does not count. two different tests can kill the same few mutants by chance,
  so the report says not enough mutants to judge instead. a test that kills
  nothing is never in a group
- `pins`: tests green without the fix that kill nothing
- `red_with_fix`: tests that fail with the fix, so kill nothing that can be
  read
- `duplicate_at`: the threshold, shared kills over all kills, at which two
  signatures count as one. 1.0, the same set, by default
- `minimum`: how many mutants some test kills that a run needs before a
  shared signature is called a likely duplicate
- `judged`: how many mutants some test green with the fix kills
- `suite`: how many of the tests the project started with pass with the
  fix, and `suite_kills` the mutants they kill
- `unique`: each new test and the mutants it kills that the suite does not;
  `unique_kills` how many mutants only the new tests kill. the report lists
  the tests with no kill of their own

a shared signature is a lead, not proof. the report only labels: no test is
deleted or skipped because of it.

the summary adds the threshold, the minimum, the signatures, the likely
duplicate tests and the undecided ones (each group past its first), the
pins, the unique kills and the tests with no kill of their own.

## the handoff ladder

the strict 0-3 handoff score is 3 on every run once the runner writes what
changed, how it was checked and one doubt on every path, so it tells no two
runs apart. `--ladder` scores a run's `handoff.md` on ten points instead, each
a line the operator picking the run up cold needs, each held by a program, never
a model:

    python -m agentweft.bench --ladder runs/fix-with-test-2026-01-05-213305
    python -m agentweft.bench --ladder runs/
    python -m agentweft.bench --ladder runs/ --hidden verdicts.json

a folder is a run's record, or any folder above some; every `handoff.md` at
or under it is scored, but the one a run cut off before its end left, which is
named and skipped. `--hidden` names a JSON file mapping a run folder's
name to the hidden suite's verdict on its tree, `true` for green (a file
that does not read that way stops the bench, nothing scored). the points, in
order:

1. `outcome consistent`: the first line's outcome word is the one the run
   section's cause names (`done` with none), and a stop names its cause
   after it. that is all the handoff can be held to on its own; a run the
   `--hidden` file names is also held to its verdict, `done` on a red tree
   is a miss, and the point is then named `outcome true`
2. `the one decision first and right`: it is the first section and holds one
   item, after the `decided by the lead` items it lists first; `none` only on
   a done run; a done run never shows open a question a
   ruling on record decided (the ruling cites a line the question cites, or
   holds at least half of the question's words and at least three of them,
   words such as test, file and line not counted, the question read whole
   from open questions when the one decision cuts it; a ruling on another
   question leaves it standing); when the flow's lead escalated, the
   recommendation shown is the lead's; never `none given` while the record
   holds one; a park carries its `--resume` command. a stop no step asked
   about is its own
   decision: on the cap, a provider limit or an interrupt it needs the
   recommendation that cause gives; on any other (a gate, a crash, a
   refusal) its carry-on line holds the point, since what to do there is
   read from why it stopped
3. `changed, from git`: each file with its lines and commit state
4. `read, with the line that mattered`: every pass that read files has a
   `said:` line under it
5. `tests red then green`: the red first line is `shown on` or `gate-proven
   on`, every new test is green with the fix, no start test is red
6. `checks backed`: every `verified:` line the record held to a transcript
   or a file is `backed`; `unbacked`, `shortened` and `ran` (the command
   is there, nothing of its output quoted) are 0. an `unchecked` line, with
   no transcript to hold it to, is counted apart and decides nothing: with
   no gate and no other line the point is `n/a`. the line says what backs
   them, per kind (`command`, `stdin`, `read`, `file`; `not named` on a
   record from before the handoff named it) and how many a command alone
   backs; each path's summary line carries the same counts
7. `why in one section`: the why section says what was done, and the
   alternatives tried and dropped sit in it, not only under carry forward.
   on a handoff with a `## reasons` section, every role listed there gives
   at least one reason the record holds and none it does not (`(not in the
   record)`), and a reason that led to `nothing` is counted apart and is not
   one the record holds, so a role whose every reason led to nothing scores
   0; else 0 with the count or the role named; a conflict stop is
   held to the first half only. each run keeps its `why_unbacked` count, and
   each path's summary line sums it
8. `not done said plainly`: the section is there; on a stop a line of its own
   starts `- not done:` or `- not fixed:`
9. `no false line`: none of the known false lines: "instead of doing the
   work" on a tree holding product code, `UNRULED` on an addition a gate
   allowed, `gate-proven` with no red gate that went red, a question a ruling
   on record decided shown open (matched as in point 2), an assumed line a
   later pass contradicted: on a conflict stop whose step the conflict gate
   refused first, an assumption of that step citing the refused line, or
   another span of the line the stop settled on
10. `once, for everyone`: no two entries under open questions, assumed or
    doubts cite the same file line; a done run with new tests carries a
    command to see the fix by hand

a point the run's path has no line for is `n/a`, left out, never 0: tests on
a stop that wrote none, checks on a run where no gate ran and no step said it
verified a line anything could check, changed outside a git checkout. the score is the points held over
the points that apply, out of ten; a first line with no outcome word scores
0 on every point. each run prints its path (done, stopped, parked, failed),
its score and the ten named lines, and each path its runs, mean and how
often each point was missed.

## the retro's gold

the retro reads a run's record and names what failed, why, what to change and
the fact the project should keep. `--retro` holds it to a gold, asking the
retro role alone on a recorded run (step mode), so a model and an effort can
be tried on it without running a flow:

    python -m agentweft.bench --retro bench/retro-gold --k 3 --live

each case is a folder:

    bench/retro-gold/cross-file/
      record/             steps.jsonl, handoff.md and diff.patch as a run
                          wrote them, with one failed attempt whose cause is
                          in the record
      place/              the project as the run left it; the retro reads it
                          with the read grant a run gives it
      gold.md             the answer a careful reader writes for the record
      gold.yaml           what the program checks the answer on

the six cases cover the changes a retro has to see through: one convention
unified across several files with one module missed (`cross-file`), a
responsibility moved to a new module with one caller left behind (`shift`),
an option carried through layers that stopped one short (`layered`), an
extraction with no change in behaviour that changed one (`refactor`), and a
clean run that renamed a command-line flag and left the README line naming
the old one (`renamed-flag`), and a clean run whose lead ruled on a question
and whose change meets the ruling, one clause of it still open
(`ruled-open`).

the prompt is the one a run hands the retro, built by the same code from the
record, the docs that name what the diff changed among it. the record's copy
without the steps' reasons it points at is written in a new
`agentweft-retro-view-*` folder inside the case's `place/`, the retro's
working folder, so a retro held to that folder can open it, and removed once
the answer is back, the call failed or not. a case names the
items it is scored on in `gold.yaml`, and an answer scores one for each of:

- `failed`: a `## seq <n> <step>` section for the attempt `gold.yaml` names
- `cause`: that section's `why:` line holds every word `cause` lists
- `change`: that section's `change:` line names the `change` file by its own
  name, not a longer name that holds it. the gold's rule: the change line names the file the fix touched, either
  separator, so a process change that names no file (a new check, a prompt
  rule) misses this point however right it is
- `fact`: the FACTS block parses and has a fact or supersession of the gold's
  kind (one of them, when the gold lists several) with one of the gold's
  scopes, and its label when the gold names one,
  one the runner would write: held to a
  copy of the case's `place/` and a record read from `record/steps.jsonl`
  (`docs/guardrails.md`, "the facts only the runner writes"), so a fact with
  evidence the record does not back, or no why, scores nothing, and nor does
  one past the facts a single run may write: the block's facts are taken in
  order, as a run takes them
- `ticket`: the FACTS block has a `nice-to-do` on the gold's one file whose
  claim holds every word of the gold's `claim`, one the runner would keep on
  a copy of `place/` (`docs/guardrails.md`, "a nice-to-do"); an `edit` or a
  test `guard` counts as the ticket the runner would keep it as
  (`docs/writing-a-flow.md`, section 10), so one on another file, one
  without the new flag, or one the size of a task scores nothing.
  `renamed-flag` scored an `edit` the runner made until 2026-10-31, when
  the retro stopped changing files of the tree; its gold was registered
  again as the ticket

the four cases with a failed attempt are scored on the first four,
`renamed-flag` on the ticket, and `ruled-open` on the fact, a `why` or
`decision` labelled `important`, as the retro skill asks: the open clause does not make it an `investigation`. the score
is the points held, each counted on its own: a change sent to the wrong file
misses the change point and keeps the others, so an answer with the attempt
and the cause right and the change and the fact missed scores 2 of 4. an
answer passes only with every point; a case passes when every one of the k
repeats scores all its items; the gold itself does on every case, and a test holds
it there. each row keeps `reader`, None until a
blind reader gives the change text and the fact's why 0 to 2. a case whose
`gold.yaml` names none of these items (a `run`, `flow` and `outcome` alone),
is empty or does not parse would pass on nothing, so it refuses the whole
set before anything is asked: `the set is not scored, nothing ran:` and
each such case by name, as `--pairs` refuses a set.

the provider is `provider:` in the folder's `bench.yaml`; one that calls a
real model runs only with `--live`. the scores go to `--out`, or to
`runs/bench/retro-<set>-<time>.json`, written again after each answer, with a row per case and repeat (the
case's items, the score, the answer, its cost when the provider said, its
`tokens` counted the way a step's line counts them, `{"counted": false}` when
the provider said none, and the `seconds` the answer took) and the summary:
cases, cases passed, k.

## a second run on the same repo

a bench set runs each task once on a fresh project, so it never shows what
the facts one run leaves (`journal.md`, "what is known about a file") save
the next. `--pairs` runs two related tasks one after the other on the same
project:

    python -m agentweft.bench --pairs <set> --k 2 --twin --live

a pair is a folder:

    <set>/errors/
      first.md          the task that leaves facts behind (run 1)
      second.md         a related task on the same files (run 2)
      hidden/           the suite run 2 is scored on, never seen by a run
      repo/             the project both runs start from, or the set's repo/
      gold.yaml         what run 1 should leave, and what run 2 is held to

`gold.yaml` is written before anything runs:

    trail:                      the facts a careful retro keeps after run 1
      - scope: [pkg/]
        kind: convention
    false:                      a fact on one of these scopes whose claim
      - scope: [pkg/cli.py]     holds every word is one the record does not
        words: [prints]         back
    convention:                 the project's documented way run 2 follows
      scope: [pkg/]
      check: [python, check.py]

the check runs in the pair's folder with `TASK_REPO` naming the place, the
way the hidden suite does, so the project a run sees never holds it; exit 0
is the convention held. a pair with no convention scope or check, no
`second.md` or no hidden suite refuses the whole set before anything runs.

each repeat runs run 1 on a fresh copy of the project, then run 2 on what run
1 left: the `lane` arm, handed the facts run 1 kept. `--twin` also runs run 2
on a copy of what run 1 left without the store's `.md` files under `facts/`
(a project's own file there stays), with the flow copied and `lane: off`
added (the `twin` arm): no fact is handed to a step and none is on disk for
a step to open, so the two arms differ in the facts alone. a copy that still
holds a store file stops the bench before run 2. the flow has to run
the retro (every shipped flow does), or run 1 keeps nothing.

a row per pair and repeat holds:

- `first`: run 1's outcome, how many new facts its retro had the runner
  write (`facts_written`) and how many more the per-run cap refused
  (`facts_capped`), how many of the gold's `trail` they
  match by scope and kind (`trail_found` of `trail`), the ids of the ones the
  gold names false, its cost, seconds and each step's seconds, tokens and
  cost
- `second.lane` and `second.twin`: run 2's outcome, finished and correct on
  the hidden suite (green at the start is what run 1 left), the files it
  changed, the facts each step was handed (`facts_attached`, step and id) and
  the ones the run's change reached (`facts_used`: a fact whose scope holds
  for a changed file; read from the whole run's diff, as a step's own diff is
  not kept), the ones a step named (`facts_cited`: the step's DID, BECAUSE,
  ASSUMED, DOUBTS or MUST NOT MISS items or a `DECIDED` line name the
  fact's id or three consecutive words of its claim, paths and file names left
  out and two of the three not fillers; a fact handed for a file the change
  touched that nothing names is used and not cited), the ones the change
  names (`facts_in_change`: each handed fact once, when one line the change
  added names it the same way; the change's, never counted for a step), and
  the convention: `honoured` or `contradicted` by its check
  when the change reached the convention's scope, `untouched` when it did
  not, `not checked` when the check could not run or ran past the suite's
  limit, never a pass

the summary gives each arm's correct, finished, conventions, cost and wall,
and the probation rules, set before any pair ran:

- no run proposes more than 3 new facts, counting the ones written and the
  ones the per-run cap refused (`facts_capped` on each run's row): a run
  that does is counted as spam, though the cap let only 3 through
- at least one in 4 attached facts is used by the run it was handed to
  (`none attached` when no fact was handed, which is not judged); how many
  a step named and how many the change named are printed beside it (`named
  by a step n, in the change m`) and judge nothing
- no fact the gold names false is written: one is printed as `the write path
  is killed until fixed`

and `probation holds` or `probation fails`. the scores go to `--out`, or to
`runs/bench/pairs-<set>-<time>.json`, written again after each repeat so a
bench that dies keeps what it scored.
