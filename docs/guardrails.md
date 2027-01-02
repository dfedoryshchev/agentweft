# guardrails

the checks below stop a flow doing something stupid. none of them are
prompts, which is the point - a prompt asking nicely is not a control.

one more does not stop anything and says so on the tin. it is last, and
the reason it is in here at all is at the bottom.

## the spend cap

    max_calls: 20
    max_tokens: 120000

checked before every step. near it the run pauses rather than stopping: it
parks before the step, writes `parked at <step>` with the cause `budget` to
the journal, keeps what it has, leaves a `handoff.md` and exits 2 as any stop
does. its outcome is `needs the operator: budget`, and the why says how far it got:

    reached, completion 2/3 steps, call cap: 2 of 2 calls spent, and the next step takes 1
    reaching, completion 1/3 steps, token cap: 10750 of 12000 spent, 89% (~10750 estimated)

the call cap is read before the calls are made: a step that would take the run
past it does not start, and a fanned-out step counts one call per task it has
left, so `max_calls: 20` spends 20, never 21 or 20 plus a fan-out's width.
tokens are only known once a step has answered, so the token cap pauses at
`reaching` once 80% of it is spent and at `reached` once all of it is. the
call cap gets no 80% pause: it is counted exactly, so it never goes over.

a flow with `retro: true` ends on a retro (`retro: conditional` may), and a
cap that the steps spend to the last call leaves it none. so the steps leave
it one: a step that would
take the call kept for the retro parks the run before it, as the cap does,
and the why says so (`call cap: 11 of 12 calls spent, and the next step takes
1; 1 is kept for the retro`). a cap the flow sets, or one given with
`--max-calls`, is not raised for it: `max_calls: 12` still spends 12, the
retro's call among them. the shipped flows' caps carry it
(`docs/writing-a-flow.md`). a flow that sets no `max_calls` runs under the
setting (`AGENTWEFT_MAX_CALLS`, 25 by default), which is the steps' to
spend, and the retro's call comes on top of it: the run's cap reads 26. a
cap of 1 keeps nothing, and
`retro: false` or no `retro:` keeps nothing either; `conditional` keeps the
call whether or not the run turns out to need its retro, since that is known
only at the end. a run waiting on the cap
holds its retro as any wait does; the leg that carries it on under a raised
cap keeps the call again and spends it at its end.

the finding route is not in the plan. once the run has written product
code, a step's finding on a spec line goes to the lead, and a FIX sends the
step that writes tests back for its sibling test (`writing-a-flow.md`): the
lead's pass and that one pass of the test writer are work the plan did not
hold. their calls are counted apart: they are among the run's calls,
charged, priced and reported like any other, the token cap reads them, and
the call cap does not, so the flow's own steps after them (its reviewers,
then the retro) still have the calls the cap left them. the passes that
follow the route are the flow's own and count as ever, so a route that sends
the work round again still reaches the cap. no more calls are counted apart
than the cap itself: past that the route's calls are the cap's, so a route
that keeps finding something new ends the run at twice its cap at most
(`max_calls: 13` spends 26 at most). the spend line says how many,
the handoff's head carries them on a `scope creep:` line, and a cap reached
after them says so in its why:

    15 calls (2 on what was found after the build, counted apart from the call cap), ...
    call cap: 12 of 13 calls spent, and the next step takes 1; 1 is kept for the retro; 2 more calls were spent on what was found after the build, counted apart from the cap

the lead's call at a redo past the cap, and the goes its `one more go` gives,
are counted apart the same way under their own label, on a `redo cap:` line
of the head, never as scope creep:

    9 calls (1 on the lead's call at the redo cap and the goes it gave, counted apart from the call cap), ...

a finding raised before the run has written product code is the plan's own
work, and its calls count toward the cap. a resumed run carries the count
on, and counts more apart once a step of its own leg has written product
code.

the cap is for the task, not for one go at it: a resumed run starts at what
the run it picks up had spent, and one still at its cap is refused, so a budget
park carries on only once the cap is raised. raise it for that resume with
`--max-calls <n>` or `--max-tokens <n>`, or in `flow.yaml` (which edits the
flow, so the resume then needs `--force`). the handoff ends on that command,
with `<n>` where the new cap goes:

    agentweft weekly-digest --resume <run-id> --max-calls <n>

it adds `--flows <dir>` when the run was started with one, and says
`--max-tokens <n>` for a token cap.

a cap given on the command line is the run's, kept in its manifest and in the
manifest of every leg after it: a resume that does not name it carries on under
it, a resume of that resume too, every carry-on command the run
prints repeats it, and only a higher one on the command line gets past it.

the resume starts at the step the run paused before, and writes the change
into `decisions.md` in the place the run works in, beside the `--answer`
rulings, so the resumed run's handoff shows it: `carried <run-id> on with the
call cap from 20 to 30`, under the why the run paused with. a flow that says nothing gets the
defaults in `runner/settings.py`: 25 calls and no token cap. the call cap is
the one that catches a run going round in a loop, so it is on until a flow
sets its own.

a token cap only guards a runaway, so it sits above what the flow's measured
runs spend. `code-review` sets none, and neither does `build-feature` around
its two reviewers or `fix-with-test` around its verify step, so in those
three a big diff costs more and is still read to the end, by its reviewer
and then its retro. `repo-audit` (250000) and `weekly-digest` (120000) keep
a flow token cap: it guards their fanned-out workers, and since a cap is
read before every step, a run that spent 80% of it before the reviewer
pauses there too. a cap given with
`--max-tokens` or `AGENTWEFT_MAX_TOKENS` still holds a review to it: the run
pauses once 80% of it is spent.

the cap is read between steps, so it does not reach inside one: a `claude -p`
step's own turns are not counted until the step answers, and one step can go
past a token cap on its own. the next step is the one that waits.

every go at a model is charged, the failed ones a retry went through too. a
provider that reports usage (see `providers.md`) is charged exactly what it
reported, kept split the way it reported it, under the OpenTelemetry GenAI
names: `input`, `output`, `cache_read`, `cache_creation`, `reasoning`. `input`
already includes `cache_read` and `cache_creation`, and `output` already includes
`reasoning`, so the run's total is input plus output and nothing is counted
twice. a provider that reports nothing - fake, a command other than `claude` -
is charged characters over four, a guess meant only to say when a run is ten
times bigger than usual. a failed go with no usage is charged as a call and
an estimate of its prompt the same way, tagged with the kind of failure:
usage nobody reported is not zero, and the token cap reads it. only a go that
was never sent (no key, the command not on PATH, the egress rule, refused
before any request) is charged 0 tokens, tagged apart, and so is a go whose
own record says no model worked on it: the API answered a 4xx other than
408 (a 400 prompt too long, a 401, a 429) or was never connected to, or the
cli exited with no transcript found for the go and printed nothing. a go that
may have reached a model (a timeout after it was sent, a stream cut off, a
408 or a 5xx, any status through a `gateway` or `local` endpoint, a cli exit
that printed something, left a transcript, or left a transcript folder or
file that could not be read) keeps the estimate. one the provider
counted at 0 tokens is a refusal, not a call (below). both caps read a model
the price table does not list as any other: its tokens and its calls count,
and only the money says it could not be priced. a cached answer is not charged, and
the cache is the run's own: a redo inside a run gets the answer it already
paid for, a second run or a second eval case asks again.

the two are never added into one number without saying so. the journal line
of a run that finished or stopped carries one of these, with its money after
the tokens (see the next section):

    3 calls, 360 tokens counted (input 300, output 60) (cli x3)
    1 call, 12850 tokens counted (input 12810 incl. cache_read 12000 and cache_creation 800, output 40 incl. reasoning 25) (cli x1)
    3 calls, ~1591 tokens estimated (fake x3)
    3 calls, mixed: 2 estimated calls, 120 tokens counted (input 100, output 20) + ~30 estimated (cli x1, fake x2)
    3 calls, mixed: 2 estimated calls, 55 tokens counted (input 50, output 5) + ~800 estimated, 2 failed calls estimated from the prompt (transient x2) (cli x3)
    2 calls, 0 tokens, 2 calls never sent, charged 0 (fatal x2) (cli x2)
    3 calls, 0 tokens, 3 calls no model worked on, charged 0 (transient x3) (api x3)

`max_tokens` reads that total without the cache reads: input, cache writes and
output, plus any estimate. a cache read is a prompt the provider already had,
billed at a tenth of an input token or less in the shipped table, and on a
`claude` run it is often most of the count and little of the money, so a cap
that counted it stopped runs that cost cents. it leaves out one thing more:
what a go's first request wrote again (`first` in `written_again`,
`journal.md`), context its session had read or written before and came back
to too late for its cache. so a session whose cache lapsed between two goes
stops the run at the same place as one whose cache held. what the go's later
requests write again counts, so a cache that is never read back still trips
the cap, at one context a go left out at most. a go of the **api** provider
is one request, so there `max_calls` is what bounds it. the tokens and the
money still count all of it. when the cap trips, the reason names the parts,
and what it left out:

    token cap: 851 of 850 spent, 100% (851 counted: input 10, cache_creation 800, output 41; cache_read 12000 not counted)
    token cap: 114030 of 120000 spent, 95% (114030 counted: input 5, cache_creation 114000, output 25; written again as a go began 50000 not counted)
    token cap: 105 of 100 spent, 105% (90 counted: input 90, output 0, + ~15 estimated)

`max_calls` counts every go, failed ones included, except a go the provider
turned away and counted at 0 tokens, such as the account's usage limit. that
one did no work, so it is shown as refused and never counts toward the cap; a
run that stops on the limit and is resumed nine times is not stopped by the
cap for it:

    2 calls, 9 refused, 28 tokens counted (input 20, output 8) (cli x2)

a failed go the provider gave no count for at all, a timeout say, is still a
call.

### the budget plan

the cap says when a run has spent too much, and says nothing before that. so
before step one a run splits what its cap leaves into a block per step and
writes them to `runs/<id>/budget-plan.md`: the cap, the unit, where the
estimates came from, a realism note, then one line per step and the buffer.

    # budget plan

    cap       100000 tokens, 25 calls
    unit      tokens
    estimate  measured shares of a run's spend: worker 41%, patcher 22%, tester 14%, verify 11%, planner 8%, reviewer 4%
    realism   a split, not a forecast: no earlier run of this flow here says what its steps take, so the cap is shared out by the measured shares

        step        estimate
        planner.md  11428
        worker.md   58571
        tester.md   20000
        buffer      10001

an estimate is what the step took in the newest five earlier runs of the same
flow on the same project: the token cap's count (input, cache writes but
what a go's first request wrote again, and output) when those runs were
counted, else the calls. a step none of them ran
is scaled from the ones that did by the shares below. with no earlier run at
all, a token cap is split by the share of a run's spend each role took,
measured over earlier runs of the shipped flows (worker 41%, patcher 22%,
tester 14%, verify 11%, planner 8%, reviewer 4%; a role not on the list gets
the mean), with a tenth held back as the buffer. a flow with only a call cap
is planned at one call per step, and a fanned-out step counts once until an
earlier run says how wide it went. a flow with `retro: true` or
`conditional` and a call cap of 2 or more keeps one call for the retro, and
the plan says so under the cap
(`retro     1 call of the buffer kept for retro.md; no step spends it`).
when the plan is in tokens, or its buffer of calls is 0 and the RISKY line
below says the steps are short of it, the line reads `1 call of the call cap`
instead.

when the blocks do not fit what the cap leaves, the run says so before it
calls anything, and the plan file ends with the same line:

    RISKY: the steps take ~3 calls, the call cap leaves 2 (budget-plan.md)
    RISKY: the steps take ~3 calls, the call cap leaves 2 beside the 1 kept for the retro (budget-plan.md)
    RISKY: the blocks add up to ~115000 tokens, the token cap leaves 100000 (budget-plan.md)

RISKY is a warning, not a stop: the cap still stops the run where it always
did. the realism note then names the biggest block as the first place to save,
and says the red test is never where the saving comes from. a plan that fits
reads `comfortable` with a buffer of a tenth of the cap or more, and `lower
bound` under that.

### what a flow gives up when it does not fit

`sacrifice:` in flow.yaml says what may go when the money is short, first to
go first, one step or role per line:

    sacrifice:
      - reviewer-wide
      - verify
      - investigator

when the plan says RISKY, the run cuts from the top of the list, one name at
a time, and stops cutting as soon as the steps left fit what the cap leaves.
a role cuts each of its steps, so `reviewer-wide` is the second of two
reviewer steps and `reviewer` would be both. a list that cannot make the plan
fit cuts nothing, and the run still says RISKY. the same list is read again
when the token cap warns that 80% of it is spent: the steps still ahead are
cut in the same order until their blocks fit the rest of the cap, and the run
goes on; a rest that fits already goes on with nothing cut. if the whole
list would not make them fit, nothing is cut and the run waits at the cap as
it always did. near the cap the blocks have to be an estimate, from earlier
runs of the flow here or one call per step: a plan that only shares the cap
out has nothing to cut on, so the run waits at the cap with nothing cut. a name with no step left ahead is
passed over. a cut lead decides nothing: a question a step asks goes to the
person, saying the lead was cut for the budget.

each cut is a named skip under the name the list gave, with a reason that
says what did not fit:

    cut verify.md: budget: the steps take ~3 calls, the call cap leaves 2

it is kept in `runs/<id>/skips.json`, written to decisions.md, and said in
the handoff with `(sacrifice)` where a `--skip` says `(--skip)`, and listed
again under its `not done`, so a run with cut steps does not read as
complete. the plan file marks the step `cut` and gives the reason under its
table; the manifest keeps the step `not run`.

a run picked up later does not take the cuts over: it plans them again
against the cap it has now. a resume that raises the cap runs a step the
first leg cut when the plan fits with it, and decisions.md says the step is
no longer cut; one that still does not fit is cut again, with the new
numbers.

never on the list, refused when the flow loads: the red test (`tests`,
`red-test`, `red-first`, or a step that writes tests or carries those gates),
the tests the run started with (`start-tests`, or a `writes: product` step,
which is where they run again), the suite gate (`command`, or a step that
carries one) and a check `project.yml` declares (a step that carries a
`project`, `coverage` or `reject` gate), which is how a flow often runs its
suite. nor is a check the flow needs to come out as it said: the verify step
when the flow says `verify: judge`, a step that carries a `verdict` gate, or
one whose prompt asks for a verdict on the spec (`{SPEC_DIFF}` or
`{SPEC_AT_START}`), which is what sends back a spec line moved with no
ruling; that last one is refused when the run starts, where the prompt is
read. any other gate is refused too: a gate spends no calls, so cutting one
saves nothing.

a block is accounting inside the run's total, not a second cap. every line in
`steps.jsonl` carries `budget`, the pass held against its block:

    "budget": {"spent": 35014, "planned": 30000, "buffer": 64966, "risk": "over by 5014, drawn from the buffer"}

a step that passes under its block leaves the rest to the buffer (`ok, 29990
left to the buffer`), and one that goes over draws the difference from it. a
redo is charged to the same block, and a step with no block, such as the
cause step switched on mid-run, draws all it spends. once the buffer is gone
the risk says by how much the run is over its plan. a pass is charged what
was spent from the time the line before it opened to the time its own line
opens: its own calls, which are made before its line opens. a step that asks the lead keeps its own call, though
the lead's line is written first.

## what it cost in money

the tokens go through a price table, `prices.yaml`: USD per million tokens,
per model. the copy that ships is `agentweft/guardrails/prices.yaml`, and its
header says the page it was copied from and the day. `PRICES=<path>` in your
environment names one anywhere; else a `prices.yaml` in the directory you run
from is read instead, unless that directory is the run's place, inside it,
or in the git repo the place is in (`--workdir`, else where agentweft
starts): a table there is the project's,
and one with lower rates would understate what the run cost, so the shipped
table stands. no cap reads the table: the caps count calls and tokens.
when the place is not known as agentweft starts (a flow's `workdir:`, a
resume started without `--workdir`), the directory you run from counts as
the place too. whenever a `prices.yaml` in the directory you run from is
left unread this way, the run says so once, naming the shipped table it
prices on.
a table with a rate missing, negative or not a number is refused
with the model and the rate named, and one that is not yaml as written
(not utf-8, broken, nested too deep, a tag or a date yaml cannot make) is
refused in one line naming the file.

    claude-opus-5-5:
      input: 4
      cache_write_5m: 5
      cache_write_1h: 8
      cache_read: 0.20
      output: 20

the model that answered is priced, not the one asked for, which can be an
alias. input, cache reads, five-minute cache writes, one-hour cache writes and
output each have their own rate; reasoning is part of output and paid once.
`over` and `above` price a model whose rate depends on how long a request's
prompt is, a band above a band too, and web searches are priced per search.

another endpoint kind's prices sit under `endpoints:`, each kind with its own
`source` and `checked`, and `agentweft doctor` names, on each connector's line,
the page and day its own provider's prices came from. the shipped table
carries OpenAI's standard-tier list prices under `openai` (gpt-6.3-astra,
gpt-6.2-sol, gpt-6.1-terra, gpt-6-luna, long context past 272000 prompt
tokens). a model priced twice in one section, or under `models:` and in a
section too, is refused, and so is any key the
file says twice: yaml would keep the last.
an endpoint section names the cache write lifetimes its provider bills:
OpenAI's are `cache_write_30m` and `cache_write_12h`, and a chat completions
call's `cache_write_tokens` are priced on the 30m rate unless the wire splits
them by lifetime. a dated snapshot of an id a section lists
(`gpt-6.2-sol-2026-11-04`), the shape a reply is judged the model asked by,
is priced as that id whatever its date: a provider that prices an older
snapshot apart from its id needs that snapshot listed under `ids:`.
a section's prices are its own endpoint kind's: an openai-chat reply that came
over a gateway (Azure, OpenRouter) or a local server is never priced from the
`openai` section, even on an id it lists; it runs unpriced and says so, and
`agentweft doctor` says "unpriced: no price table for <connector>". a table
of the operator's own may add a `gateway` section for its gateway's prices,
and an id both sections list is priced on each kind from its own; a call whose
kind is not known is then left unpriced where the two differ.

    endpoints:
      openai:
        source: https://developers.openai.com/api/docs/pricing
        checked: 2026-12-12
        models:
          gpt-6.2-sol:
            input: 2
            cache_write_30m: 2.50
            cache_write_12h: 5
            cache_read: 0.10
            output: 10

a call is left unpriced, with the reason, never priced at zero:

- the model is not in the table (or no model was named at all)
- cache writes came without their lifetime split, a split that does not add
  up, or a lifetime the model's rates do not name
- fast mode, or US-only inference, which the table has no rates for
- a tiered model whose usage is a sum of requests past the threshold: the
  `claude` cli reports one block per session, and the threshold is per request
- two models in one answer with no usage per model
- a price, or a count of tokens, too large to count with

the journal line carries the money after the tokens:

    3 calls, 360 tokens counted (input 300, output 60), $0.0006 priced, reported $0.0006 (cli x3)
    1 call, 1800 tokens counted (input 1000, output 800), $0.0050 priced, reported $0.0066, they differ by $0.0016 (cli x1)
    3 calls, 1000020 tokens counted (input 1000020, output 0), $1.0000 priced + unpriced: m-other x2 (cli x3)
    1 call, ~1100000 tokens estimated, ~$1.5000 priced (cli x1)
    1 call, ~15 tokens estimated, unpriced: no model named x1 (fake x1)

`priced` is the table's figure and `reported` is what the provider said
(`claude`'s `total_cost_usd`); both are printed and neither replaces the
other. when they disagree past the fourth decimal the line says by how much,
which is how a stale table shows up. a priced total with an unpriced call in
it shows the part it could price and names the rest. an estimated run is
priced from its estimate and carries `~`; the prompt of a call that asked for
a prompt cache lifetime (`providers.md`, "the prompt cache") is priced as a
cache write of that lifetime, since that is what sending it costs. money is shown to four places,
rounded half up, and anything above zero that rounds to nothing is
`<$0.0001`.

every step's line in `steps.jsonl` carries `priced` beside `cost`, and the
eval scores carry `usd`, `usd_estimated` and `reported_usd`, so a comparison
of two runs can be read as money per result. a step's `cost` can hold a go
the provider never answered for, priced from its transcript or estimated;
`cost_parts` splits it by kind, and `python run.py spend` adds up `reported`,
`table-priced` and `estimated` apart, so a table's figure is never read as
the provider's.

each step's line also says what it won (`caught`, `stopped`, `delivered`,
`proved`, `decided`, `found`, `ruling`, `maintained`, `held`, `checked` or
`none`, `journal.md`), read off the run's record (the red proof, the place
before and after the step, `decisions.md`, the gates' entries, its handoff
block, the facts the retro kept), never off what a gate or the model wrote:
`decided` is a decision of the step's on record, the lead's own question
included; `found` an ADJACENT defect with a typed `fixed:` line, or a
QUESTION whose SETTLED BY line says nothing settles it, on its handoff (the
line is read, never the defect: an item whose words find nothing, with
`fixed: no` under them, still reads `found`);
`maintained` facts or tickets the retro wrote or refused; `held` a
start-tests, command or project gate that ran green on it; `checked` the
checks it made and found nothing with, counting only gates that executed
something and passed (a format gate such as verdict, regex or length counts
none, `journal.md`). `none` is a step the record shows no
effect of. a reviewer whose routed case the next test writer shows red on the
start commit reads as `caught-test-gap` in the handoff (`caught` when the
case also fails on the code), since its line was written before the case
was; a case the test writer then removed keeps that label, and the handoff
names the removal under not done, observed only (`docs/journal.md`). the
retro in `handoff.md` puts every step's money and seconds against
it, with the total spent on `won none`, the first place to look for a step to
cut, and beside it, never in it, the spend that bought clarity (`checked` and
`held`) with its count of checks. it also
sums each role's thinking tokens (`journal.md`, `thinking`). its last lines
put the run's wall beside the seconds of the steps, of the gates
(`gates.jsonl`, one line per gate run) and of the runner, which is the rest,
so the three add up to the wall; then the runner's seconds by phase
(`runner/laps.py`: setup, sizing, before, snapshot, step, trail, police,
asks, checks, after, finish, stop, handoff), each the time the runner spent
in it less the model's and the gates' time inside it, so the phases add up
to the runner's figure. the run's `manifest.json` keeps the same under
`runner`: `{"wall", "steps", "gates", "phases": {phase: seconds}}`. the
retro runs after the handoff is written, so on a flow with a retro the
record adds `wall_with_retro`, the seconds up to the retro's end. the retro
gets the step timeout; a flow's `retro_timeout` lowers it, never past the
step timeout.

## the promises

    promises:
      invariants:
        - no file appears in two lists
        - needs me is at most 5 lines
        - every line names a file

these go into every role prompt AND get checked afterwards. the checking is
deliberately dumb - a handful of shapes i can actually assert. anything it
cannot check it reports as not checkable rather than passing quietly, because
a green tick you cannot trust is worse than no tick.

a promise the output cannot show can still be one a gate shows: "the new test
fails on the unpatched code" is the `red-test` and `red-first` gates, "the
whole suite passes" is a `command` gate, the one that runs pytest where a step
has several commands. a gate that ran and passed shows its promise; one the run skipped does not, and the promise is listed as not
checked. `python run.py show <flow>` names the gate beside each one.

## the gates

    steps:
      - role: worker
        must_produce: "FAILS:"

a step can be required to have produced something before the next one runs.
fix-with-test uses it, and that only proves the words `FAILS:` are there. the
patcher waits on the `red-test` gate, which runs the test the worker named in
the run's place and wants it to fail (see `docs/gates.md`), and after the patch
the same gate with `red: false` runs it again and wants it to pass. red before
green is held by these gates, not asked of the prompt. a `red-first` gate on
the patcher then
runs each new test on a temporary checkout of the start commit with only the
test files changed, where it has to fail on an assertion, and on the patched
place, where it has to pass, so that the test fails for want of the fix is a
run on record and not a reviewer's reading of an order nobody committed.

after any step that writes product code, the tests the run started with run
again, as the start commit has them, against the product files as they are
now. a test that was green then and is red now stops the run as a spec
conflict naming it, unless a ruling in `decisions.md` names the test or
quotes the spec line that decides it; a test red at the start is not counted
(`docs/gates.md`, "the tests the run started with, after product code").
which tests were red at the start is the run's suite baseline, kept as
`runs/<id>/baseline.json` and cached by start commit; `baseline: on | auto |
off` says when it is read, and the handoff names a test red when the run
started as that, never as the run's doing (`docs/gates.md`, "the suite as
the run found it").
"do not edit the tests you were given" is a sentence in a prompt; this is a
pytest run.

the edit itself is caught at the step that makes it, too: after every step a
test file the run started with is compared per test function against how the
run found it, and a test removed or changed, or its file deleted, fails the
step like a gate and parks the run for a ruling on its last go, or on its
first when the step's product leaves the test as found red. a test added
beside the others passes. a ruling that names the test, quotes the spec line
that decides it, or answers `override:` to that park lets the change stand;
one that only names the file does not (`docs/gates.md`, "the tests the run
started with, as it found them"). under an override the run already holds, a
test that pins a line the override lets change may change with it: the step
names it on a `WRONG TEST:` line whose `spec:` line quotes that line, as the
run found it or as the run's own ruled edit left it, and handoff.md lists the
test under that ruling with the line the claim quoted. the claim holds only
when the test as the run found it is red against the product now, the test
as the step left it is red against the product as the run found it, and the
test's code as the run found it shares a word with that line as the run
found it: a ruled line quoted for a test that pins something else covers
nothing, and a comment, an assert message or a builtin name the test's code
calls (`list(`) ties nothing. a test on a line no ruling covers still parks. a
claim the check took holds for the rest of the run, a resume of it included:
a later go of the step, sent back for something else, need not repeat it.
it is kept on the run's record (`claims` in `manifest.json`) and read again
against the spec as it is then, so a claim whose quote no longer reads
where it cited covers nothing, and a start test the later go changes needs
a claim of its own. a new run starts with none.

## the spec files

    # flow.yaml
    spec_files: read-only

a step that cannot make the work match the spec can make the spec match the
work. `spec_files:` says what a step may do to the spec files (`TASK.md` or
`SPEC*.md` at the top of the place, or a file under `docs/spec*` there, or
what the project's `spec:` list in `orchestrate/project.yml` names), and
after every step the runner reads them against how the run found them:

- `read-only` (fix-with-test): any change, added lines included, fails the
  step the way a gate does (`spec-files` in `gates.md`, the files named). it
  goes again once with that at the end of its prompt, and the run stops
  `gate failed` if the file is still changed. a fix is checked against the
  spec, so the spec is not the fix's to move.
  the operator's word is: a `tests` or a `product` step may change exactly
  the lines an `override:` given with `--answer` in this run rules, the ones
  the question it answers cites and every line of a spec file it names to
  change. any other line, an added one too (a line break of another kind
  inside a ruled line adds one), fails the step with the place named (`SPEC.md:5`, `SPEC.md:6 (added)`), and the ruled lines stay as the
  step left them. an entry of an earlier run or one written by hand, a
  lead's decision and what is picked under `you decide` open nothing. the
  handoff lists each line changed with its words before and now and the
  answer that let it change; a run that got through also says a ruled line
  nobody changed, and a line no answer opens that a step changed and that was
  put back, or that a step's question names, with what would open it: an
  `override:` to a spec conflict that cites it. one to a step's own question
  opens nothing. none of that changes how the run ends.
- `additions` (build-feature): a new line passes, and `gates.md` says how
  many were added. a line the run started with that is removed or rewritten
  parks the run for a ruling, cause `parked`, outcome `needs the operator: ruling`,
  with each line quoted in `question.md` as it was and as it is now:

      - TASK.md:3 - was "the report lists students in the order given.", now "the report lists students alphabetically."

  an entry in `decisions.md` that quotes the line (all of it, or three words
  of it or more, between double quotes) lets the change stand, and so does an
  `override:` answer to a question the runner asked that named the line: this
  park, or a spec conflict whose quote it checked, which authorises the lines
  it cites. the runner knows its own question by what it wrote in the leg's
  `manifest.json` when it parked, never by the question's words, so a step's
  own question that quotes a spec line, answered `override:`, rules nothing.
  such an `override:` also rules every line of a spec file the request or the
  answer names to change by its exact path (`journal.md`, the conflict's
  answers), and `gates.md` lists each of those lines under it with who named
  the file: `docs/api.md:3 (ruling <when> <heading>; docs/api.md named to
  change by the request)`. a line of a file nobody named still parks,
  unless it only restates the ruled change: when every line the
  `override:` named was rewritten by one and the same one-word
  replacement (`qty` to `quantity`, a word standing on its own), another
  line whose new text is exactly its old text with that word replaced
  passes too, listed under the same ruling as `docs/consumers.md:7 (ruling
  <when> <heading>; the same replacement `qty` to `quantity` as the ruled
  lines)`, and the handoff opens its decision with `the consumer contract
  changed: <lines> ...`, since whoever reads those lines reads a changed
  shape. a line changed any other way, or removed, keeps its question. at
  plan time a `spec: breaks` or `spec: contradicts` mark on a line that
  holds the word a request's one `` `a` to `b` `` rename names, under such
  an `override:` whose named lines all hold it, is not asked again: this
  check holds the edit to the replacement.
  any other answer goes to the step, which runs again; an answer starting
  `request:` never rules one.
  the check waits for the step's other gates to pass, since a failed one
  sends the step back anyway.

the text a spec file had is read from the start commit, or from the start
snapshot for a file already loose or a place with no commit, and which files
changed from content hashes. so a step that commits its edit is read the same
as one that leaves it in the work tree. blank lines and trailing spaces are
not lines. a flow without `spec_files:` is not checked, and the handoff's
rulings section still lists a changed spec file as before. a reviewer reads
the spec as the run found it and the diff since (`{SPEC_AT_START}` and
`{SPEC_DIFF}` in `flows.md`), and its ok on a spec that moved with no ruling
is a redo; under `additions`, added lines do not count.

## the rulings only the runner writes

the start-tests replay, the spec-files rule, the reviewer's spec diff and a
conflict's `override:` all let a change stand on an entry in `decisions.md`,
and `decisions.md` is a file in the place. a step with file tools could
write the ruling that lets its own change through, so the runner keeps its
own record, `runs/<id>/rulings.json`, outside the place: a sha256 of every
entry that was there when the run started and of every entry it writes
itself, from `--answer`, the lead's decision or a raised cap, with who wrote
it (`answer`, `lead`, `cap`). every check that reads a ruling, and the
handoff's rulings section, reads only the entries in that record. the
checks that let a spec line or a start test change, in its file or its
result, skip the `lead` entries: a lead decides inside the spec and the
tests, never over them. a resume
carries the record of the run it picks up, so those entries stay the
lead's; when that record is gone or cannot be read, no entry already in the
file counts as a ruling on that leg, since none can be told apart.

a check reads what an entry itself says, never the question it answered or
the stop it carried on from: for `--answer` the heading and the answer, for
the lead the heading and its `DECIDED:` and `why:` lines, for a raised cap the
heading alone, and for an entry written by hand all of it. only an
`--answer` reaches into its question, for what that question cites (the spec
line of an `override:`, a test its quote of the spec decides, the tests of a
test-edit park). so a lead decision on a question that cites a test, or
quotes a spec line, says nothing about either; and since those checks skip
the lead's entries, not even its own lines naming the test or quoting the
line let it change.

the answer of an `--answer` entry is read after the last `answered:` line,
and only in a body that ends the way the runner ends one (`answered by <who>,
with --answer`). a step's question comes before the runner's marker, so an
`answered:` line and an `override:` a step wrote into its own question are
read as the question, never as the operator's answer.

after every step the file is compared with what the runner last wrote, and
again once the step's gates have run, since a gate runs code the step wrote:
a change made there is the step's, not the next one's. a step that added,
edited or removed an entry fails the way a gate does (`rulings` in
`gates.md`):

    decisions.md was changed by worker.md; rulings come only from --answer or the lead. ...

the file is put back as the runner left it, so the forged lines count for
nothing, and the step goes again once with that at the end of its prompt.
this is read before anything else the step said: a `NEEDS:`, a `CONFLICT:`,
a `REFUSED:` or a `WRONG TEST:` from a step that changed the file is not
acted on, so a stop cannot hide the change. a step that changed the file and
also crossed the fence, answered nothing, hit the provider's limit or crashed
still stops for that, and the stop's reason and the step's line carry the
`rulings` failure beside it. a
lead that writes the file instead of deciding has not decided, and the
question goes to the operator. a stop runs the tests the run changed, and
that is code a step wrote too, so the file is checked once more after them:
a change there is put back, and why.md and the handoff say "decisions.md was
changed by the tests the stop ran". entries already there when the run started
count: between runs the file is the operator's, and a ruling written by hand
is theirs.

before it gets that far, a `claude` step in a place granted `write` or
`edit`, or granted nothing (which has every tool), has the shell-write hook
on Write, Edit, MultiEdit and NotebookEdit too, refusing a call whose
`file_path` (or `notebook_path`) is `decisions.md` in the place; a step
granted `shell`, or granted nothing in a place, already has every shell write
refused. the record is what holds when the hook does not reach: a step on
another provider, or a write the hook cannot see.

## the facts only the runner writes

the facts under `facts/` in the place (`docs/journal.md`, "what is known
about a file") tell a step what a file's way is, so a step that could write
one could write the fact that lets its own change through. they get the
same three walls as the rulings, in `agentweft/guardrails/factsguard.py`.
the store is every `.md` file under `facts/`: the entry files, `INDEX.md`
and `PROPOSED.md`. those names are reserved. any other file there, a
project's own `facts/capitals.json` say, is the project's: no wall stands on
it, a check reads it, and a change to it is a change to the product.

- the account, `runs/<id>/facts.json`, outside the place: a sha256 of every
  entry under `facts/` when the run started (after the start's heal, which is
  the runner's) and of every entry the runner writes, and the reason for
  every fact it refused. a place with no `facts/` and nothing proposed leaves
  no file. an entry written by hand between runs counts. a leg that carries
  the run on takes the store files as it finds them as the runner's, so what
  an earlier leg's retro wrote there is nothing a step commit takes; an
  account an older run wrote may list under `applied` files outside `facts/`
  it changed for its retro, and those are taken the same way while they hold
  the bytes it lists.
- after every step, and again after its gates and after a stop's test run,
  the store is compared with what the runner last wrote, in the same check as
  `decisions.md`. a step that added, edited or removed a store file fails
  the way a gate does (`rulings` in `gates.md`):

      facts/pkg/a.py.md was changed by worker.md; facts come only from the runner. added or edited F-0003. it was put back, and the change counts for nothing

  and the store is put back as the runner left it, a file the step added
  taken away.
- the hook on a `claude` step's Write, Edit, MultiEdit and NotebookEdit
  refuses any `.md` path under `facts/` in the place, as it refuses
  decisions.md.
- two runs on one place started from the same folder share a ledger in
  `runs/` (`facts-ledger-<key>.json`, with its `.lock`): what each run last
  wrote to every store file. one run's check takes what the other wrote as
  the runner's and keeps it, so neither puts back the other's facts, and a
  step's change is still put back. writes and checks on the place take turns
  under the lock, so two runs never write the same id.

a fact the runner is asked to write is held to the record before anything
is written; a refused one is not written and its reason is kept:

1. no field may look like a secret: a token of a known shape (`sk-`, `ghp_`,
   `AKIA...`, a private key block, a JWT), a file that holds one by its name
   (the brief's credential names and the police check's), or a string of 32
   or more letters and digits that mixes cases and reads as random. the
   reason names the field and the kind, never the value. a claim, why,
   source or check that names a path on the machine the run ran on is
   refused the same way (`it names a path on the machine it ran on (<path>)
   in <field>`), and a check refused for its form whose reason names one is
   kept as `unchecked: its check was refused: it names a path on the machine
   it ran on`, never the reason's own words:
   one that starts at a drive letter (or Git Bash's `/c/` for it), at a
   share's two backslashes or two slashes (by name or address), at a home
   folder's tilde, or at a file-system root such as home, Users, tmp
   or var, never a URL or a request path such as `/index.html`. the store lives in
   the repo, read on every other machine, and no line of
   `facts/PROPOSED.md` is written that holds one.
2. a one-line claim and a why, no `|` in any field but a check and the
   quote of a source that holds at its line (a code line's `||`, a doc's
   table line; a `|` anywhere else in the source, or in a quote that is not
   at its line, is refused), a kind from `decision`,
   `convention`, `why`, `defect`, `gate-issue`, `nice-to-do` (below), a label from `important`,
   `wip`, `investigation`, `pins`, `critical` (on a nice-to-do only) or none. a `gate-issue` that names an OS error code
   (`WinError 87`, `Errno 22`) is refused: it is what the machine raised as
   the run went (`gates.md`, the fault a gate runs once more), not the
   project's, and a later run on a sound machine would be handed it. a
   `convention` or `gate-issue` whose claim or why names the run's own host
   ("this machine", "this shell", "the step's shell", "this Windows" and the
   like), antivirus or an OS error code is refused the same way, and so is a
   `gate-issue` that names a shell or toolchain (Git Bash, PowerShell,
   `cmd.exe`, MSYS, MinGW, Cygwin, `python -c`, a heredoc), or a convention
   that names one beside a second one, its quoting or escaping, or a word
   that it failed (broke, failed, mangled, lost and the like: "`python -c`
   with nested quotes broke under Git Bash"). a convention may otherwise
   name those for the product ("the release scripts are PowerShell modules",
   "paths use forward slashes on Windows and Linux", "the CLI starts no
   shell"): that is not the host, and it is written.
3. every scope is in the place: the file, the folder, a file a glob matches,
   or `.`. a scope that is absolute, starts with a drive, names `..` or
   leads out of the place through a link is refused (`the scope ../ is
   outside the place`), so an entry is only ever written under `facts/`.
4. its evidence is on the record: `<file>:<line> "<quote>"` with the quote at
   that line, as the run found the file or as it is now. the quote runs to
   the last `"` of the evidence, so a code line's own quotes stay in it,
   and it holds when it is at the line as written or with `\"` read as `"`
   (and `\\` as `\`); a quote that ends at an inner `"` with more words and
   another `"` after it is cut short and refused. `<command> exit
   <code>` with a gate of this run that ran that command to that exit code;
   or `decisions.md <stamp>` with a ruling the runner has on record at that
   stamp. anything else does not hold.
5. its anchor names lines the file has, in the place by the same rule as a
   scope, for a new fact and for a re-anchor alike; the runner hashes them
   itself, and a hash written in the proposal is ignored.
6. the same claim on the same scopes as a live fact is counted on that fact
   (`seen: proposed 2, ...`) instead of written again. a `defect` fact is
   refused: an open defect is work for a later run, not a reason it keeps.
   one whose evidence quotes only lines a live nice-to-do's evidence also
   quotes says so
   (`it is the finding <id> already carries, cited at <file>:<line>`); any
   other names the product line its evidence cites, the line a nice-to-do on
   that file is to cite (`a defect is not kept as a fact ...`). a defect and
   a ticket in one block are done ticket first. a `decision` whose evidence is a ruling in
   `decisions.md`, with an anchor, whose every code span in its claim is on
   its anchored lines and whose every other word is a name there too (less a
   closing `s`, or a branch word such as `otherwise`), only restates that
   code: a claim saying anything more, a `not` or `never` outside its code
   spans among it, is kept as proposed. the restated one
   is written as the ruling
   alone, its why as the claim, with no anchor, and its why saying which
   lines it restated, so the ruling outlives an edit of them.
7. at most three new facts a run (`per-run cap`); a supersession is a new
   fact, and marks the one it replaces `superseded`. the one fact the
   runner writes from its own record is outside the cap and held to every
   other rule here: the tests the last red-first gate that passed ran green
   without the change, as one `why` fact labelled `pins` on their test
   files, its evidence the first one's `def` line (`written: ... by runner
   from the red-first gate`). a fact the retro proposes that is labelled
   `pins`, or that sits on one of those test files, names one of those
   tests and says it passes, is green or pins, or holds without the change,
   is refused as that note again; another point about such a test (a
   reading of the spec it encodes, a defect it holds) is written as any
   other fact. a new fact whose only scope is `.`,
   the whole project, or a glob such as `**` that matches every file, is
   refused once the project has eight live ones (`the
   project already has 8 live project-wide facts, ...`): each is handed to
   every step on every file, so it is scoped to its files, or one of the
   eight is superseded or retired first.
8. a `check:`, when it has one, runs and holds on the place as it is. one
   that does not hold (`the check does not hold on the tree as it is: ...`)
   says the claim may not be true, and the fact is refused. one refused for
   its form alone (`the check cannot run: ...`, `the check reads <path>,
   which is not in the fact's scope`, a `|` in it) is still run wherever the
   runner can run it (a `|` in an `-E` pattern, a path outside the scope but
   inside the place), and one that does not hold refuses the fact the same
   way. an `exits 0` check that finds one of the fact's own anchored lines,
   or with no anchor one of the lines its evidence quotes, is refused for its
   form too (`the check only finds the fact's own anchored line,
   <file>:<line>, so it holds the code's text, not the claim`, `evidence
   line` for the second): one
   matching line holds it, so it never fails on a wrong change and fails on
   every harmless edit of that line. what happens next is 10.
9. a `convention` whose claim says every, each, all, always, never, none,
   nowhere, only, single, sole, any or no is written only with a check that
   holds on the tree, and one a line against the claim breaks: `exits 1`, a
   pattern no line may match. the words are read outside the claim's code
   spans and as words: python's `None`, a `--no-` flag, a `no-op` and "no
   longer" (or more, less, matter, sooner, later) are not one. one with no
   check, or with an `exits 0` grep, which holds by one line and never by
   every one, is refused (`a convention that says every is kept only with a
   check that holds on the tree ...`). a why, decision or defect saying the
   same words is not held to it: it explains one place and is kept by its
   anchor or evidence as 10 says, and a true one of those kinds (a premise
   such as "correct only for values of 0 or more", "no test pins it") often
   has no grep that could hold it.
10. a fact is kept only where a program can re-read what holds it. a `why`
   or `decision` with an anchor is held by it (the heal marks it stale when
   its lines move): a check refused for its form is dropped, not written,
   and the retro's line says `check dropped: tautology` (or the form) and
   lists it under `checks_dropped`; no `unchecked:` is written or handed. a
   `decision` with no anchor whose evidence is a decisions.md stamp or a
   gate's exit code is held by that, and a check refused for its form is
   dropped from it the same way. a fact of any other shape whose check is
   refused for its form is written without it, with `unchecked: its check
   was refused: <why>`, as before. a fact already stored as an anchored why
   or decision with such an `unchecked:` line is handed to a step without
   that line. observed, never refused: a `convention` with no check that
   holds, and a `why` or `decision` with no anchor, no check that holds and
   no stamp or gate exit, is written and its id listed under `unheld` on
   the retro's line; in a git place, a why, decision or convention written
   on a file the run neither changed nor named in a step's handed items is
   a line `would refuse <id>: the run did not touch or discuss <file>` and
   an entry of `would_refuse`.

### what the retro changes in the tree

the fence stands only when the retro's call could write: its provider
edits files and is not the cli holding it to a grant that names no tool
that writes. the retro's own grant is `read`. on a run it may edit
(`docs/writing-a-flow.md`, `retro_edits`) its call alone is granted
`read`, `grep`, `write` and `edit` behind the edit tools' hook, and the
grant goes back to `read` as soon as the call returns; a place too big for
the fence to hold is not granted edits. on a `read` call on the
cli the fence does not stand: nothing is read before or after the go,
nothing is put back and no line is written, and a file someone else
changes while the retro runs stays as they left it. a call that could
write on a run that may not edit has every change put back, said as `the
retro was not granted edits on this run:` and why; under `retro_edits:
observe` every edit still kept after the lead's page is put back, said as
observed, and what the retro wrote heads `retro.patch` as proposed, but a
test the retro added that the lead confirmed (the test gate, below). the scripted provider the tests use, and a
command that is not `claude`, hold no grant, so the fence stands for them.

the cli can take a tool away but cannot hold an edit to a path, so the
runner reads the retro's changes off the place itself
(`guardrails/retrofence.py`): before the retro's go it reads every path of
the place (in git: what git tracks, what it does not, what it ignores at
its own granularity, an ignored folder being one path it never walks, and
git's own hooks, config and exclude files; the runner's own folder left
out), and after it lists every path whose entry moved, that is new or that
is gone. a path is read by lstat, never through a link, and is in one of
three states:

- held: a regular file it could read, at most 1 MiB, kept by its bytes and
  exec bits; or a link, kept by its target.
- unheld: a folder git lists as one path (a submodule, a nested repo), a
  file it could not read or over 1 MiB, a pipe or anything else that is not
  a regular file, a path git ignores.
- absent.

the fence acts only on what it holds. a change at an unheld path is a
`left` line that says why (`git ignores it, so nobody can put it back`, or
the fence held no copy of it), never kept and never touched. a change the
fence may keep is a regular file now that was absent or a held regular
file, with its exec bits as they were; a new link, a link retargeted, a
file become a folder or a link and anything under git's own files is put
back. the held bytes of a place come to at most 256 MiB: over that nothing
is held, and one line says the place is too big for the fence to hold.
each change it may keep is held to one class:

- a doc (a doc by its name, not a spec, a test, a store file, a file that
  ships inside a python package but its README, nor a place a doc is never
  taken from): kept. a doc under `rules/` is a process note, kept and listed
  first.
- an instruction file (`CLAUDE.md`, `AGENTS.md`, anything under `.claude/`):
  put back, and what the retro wrote is kept as proposed, never applied.
- a spec file: put back, its first changed line asked of the operator on
  the head, as a stale spec line a ticket finds is.
- a test file: kept only through the test gate below.
- product code, a dependency or build manifest, a file inside a package,
  anything under facts/, the runner's folder, git's own or a path that
  looks like a secret: put back.
- a file already changed before the run: put back, since git cannot tell the
  run's part of it from the operator's.
- in a place outside git or with no start commit: every change put back, the
  operator's copy being the only one.

a kept file whose added lines look like a secret is put back, a file the
retro removed is put back, one whose bytes cannot be read back is put back,
and at most 6 files stay changed, process notes first, then by path. a
kept doc whose exec bits moved keeps its edit and has its bits put back.
putting back writes the held bytes and exec bits, or a link's target, or
removes a file or link that was not there; a folder is never removed, new
folders above a removed file included. an unheld path is never written
or removed, and is a `left` line if the retro removed it. a fault inside
the fence, or in reading the run for it, and the place failing to list
again after the go, put back every change not yet put back, docs too. a
put-back that fails leaves its path as it is, says why, and the rest are
still put back. before a put-back overwrites or removes anything, what is
there is saved under the run folder's `retro-put-back/` (a file's bytes, a
link's target as `<name>.link`, a folder whole) and its line ends `what was
there is saved in retro-put-back/<path>`, since another writer's change
during the go reads the same as the retro's; when it cannot be saved, the
path is not put back and its line says so. a secret the file sets a name to
(`gates.md`) reads `<hidden>` in that copy and in `retro.patch`, which then
does not apply to that line, and a file that may hold one anywhere is not
copied: a line says so. the runner hands the edit tools'
hook the paths the fence holds no copy of, and the folders git lists as one
path and the links to a folder, so the retro's call is refused a write
there before it is made. a put-back never writes or removes through a
folder on its way that is a link or a junction: the path is left, and says
so. a retro whose go failed, or
that `on_fallback: park` holds back, has every change put back. each path
is a line under "what the runner did with the edits" in retro.md and an
entry of `edits` in the `facts` field of the retro's steps.jsonl line
(path, class, lines added and removed, kept or restored, why); a retro that
changed nothing adds neither.

every change still kept after its class is held to the answer's EDITS
block, a typed block before its FACTS block:

    EDITS
    edit: README.md
      why: <what this run changed that made the file wrong or thin>
      gap: <what in the run's process let it go stale>
      evidence: <file>:<line> "<the words>" | <command> exit <code> | decisions.md <stamp>
    END EDITS

a change no entry names is put back (`edited, not explained`); an entry
with no why or no evidence puts its change back, and so does evidence the
record does not hold (the evidence check a fact's source gets); an entry
naming a file the retro did not change is one dropped line; a block with no
`END EDITS`, or a line in it that is neither an edit nor one of its fields,
puts every change back. an empty gap is kept and said as `gap: not said`.
the path is read as a scope is (`\` as `/`, no leading `./`). a kept edit's
line in retro.md carries its why and gap, and its entry in `edits` its why
(`because`) and gap.

in a flow with a lead, the lead reads every edit the gates kept on one
page, each by its number with its why, gap, evidence and diff hunk (cut past
40 lines, and said), and answers each with one line: `EDIT <n>: confirm`
keeps it; `EDIT <n>: reject - <why>` puts it back from the bytes the fence
kept, before any commit, with no ticket; `EDIT <n>: reject - later` puts it
back as the nice-to-do it would have been; `EDIT <n>: push back - <what is
wrong>` puts it back, the lead's words its ticket. a line that opens any
other way, a confirm with anything but a full stop after the word on its line
(`confirm - only if ...` and `confirm. It asserts nothing.` alike), a reject
or push back with no words, and a number answered twice decide nothing: the
edit is `lead: not decided by the lead`, and stays but under `retro_edits:
observe`. a confirm's reason is the lines right under it, up to a blank one.
nothing reads whether they take the confirm back, so for an edit that stays
they are at the top of the handoff and on the edit's own line, whole: `the
lead kept it, saying: <the reason>`. what the lead
decided, that reason beside it, is one entry in decisions.md as the lead's,
written once every edit is where it ends, so a test confirmed and put back
after reads `confirmed, put back since: <why>`; under `retro_edits:
observe` a confirm there reads `confirmed, observed: put back and kept as
proposed`. `later` is read in any case. the page is one
call of the call cap the run keeps for it, beside the retro's; a lead that
cannot be paid for or whose go fails leaves every edit undecided and says
why on the head of the edits, in retro.md and on the handoff. decisions that
cannot be written to decisions.md are said there too, with why. in a flow with no lead the edits are said as
`not reviewed by a lead: the flow has none`. the lead never edits.

only a run whose outcome is `done` keeps an edit: on any other, every
change is put back, since a later leg rewrites what a doc or test would
describe. what is kept is presented by the run's commit mode. under
`commits: wip` or `squash` it is in the one `retro:` commit after the
task's (after the squash), beside the store files, its subject naming the
edited files first (`retro: kept README.md and 2 facts current`) and its
body one line per edit, `<file>: <why> (gap: <gap>)`; `git revert <sha>`
undoes it. under `commits: none` the edits stay in the work tree, never
staged, and the run folder keeps `retro.patch`, one diff from the bytes
before the retro's go to the bytes it left, kept edits only, paths from the
top of the repo, so `git apply -R runs/<id>/retro.patch` undoes the retro
and leaves the task's own changes, in the same file too; an instruction
file's text heads it as `# ` lines, proposed, never applied. beside it
`retro-edits.json` holds one entry per changed path: path, class, sha256
before and after, lines added and removed, why, gap and evidence, kept or
restored with the reason. a leg that carries the run on reads the kept ones
there as the runner's, so no step after is charged with them. the handoff
lists the kept edits under the retro's changes, notes first, with the undo
line, then each edit put back and where it went: the nice-to-do it became
(from its first changed line, the ticket an `edit:` item makes, or its
refusal in facts/PROPOSED.md), the FACTS block's own ticket on the file,
the head's question for a spec line, or the proposal in retro.patch. an
edit put back for the store's walls, the operator's dirty file, a place with
no start commit, a secret or an unfinished run becomes nothing more.

the test gate. a retro's test edit is held to test modules: a file under a
test path that is not a test module by its name (a conftest, an
`__init__.py`, a helper, a fixture or data file) is test support code,
which every test beside it reads, and goes back whether or not the run
started with it. a support file the run wrote, in a folder that holds no
test the run started with, also goes back, and its line ends `would allow:
no test the run started with sits beside it`, recorded only. a test module
the run started with takes new tests only: every statement it held, at its
top level and inside each collected class, stays with the same code and in
the same order, and a new statement is an import, a test or a collected
class that binds no name the module bound and is no fixture, `pytestmark`,
`pytest_plugins` or pytest hook; anything else puts it back, naming the
first statement that moved (a non-python one the run started with is put
back whole). a test file is also put back when its tests cannot be read,
when it changes a test the red proof stands on, or when it adds a test
while the retro's own FACTS block files a defect the run left in place (a
test that passes on the tree as left holds the defect, not its fix). a test
in another language is not read one by one: its file goes back when the red
proof stands on it, and any edit of it does beside such a defect. when a
test edit is still kept, the flow's whole test command then runs once (the
first red-test or red-first gate command, no file list, the operator's
suite with the retro's files in it), its seconds on the gate clock: any
test in a kept file not passing or not run, none run, the run failing to
start, timing out or exiting other than 0 or 1, or a flow with no such
command puts every one of them back, and so does any test outside them
that fails or errors (`the flow's whole test run went red on a test the
retro did not change`); an xfail or a skip of the operator's passes. a test the red
proof stands on is put back whatever the run says, and its entry says
whether a re-proof would allow the change (`would: allow`: its tests pass
on the tree and are red on the start commit's product code; else `would:
refuse` with why). that reading is recorded only; the proof stays as the
gate proved it. in a project on a declared suite each kept test file is run by
that suite, then every file of it, as the gates run them: a file that is not
green goes back with the suite's words, and so does every other when the whole is not.

under `retro_edits: observe` a test edit that passed the gate stays only when
the lead confirmed it and it only adds: a new python test module, or one more
test in a module whose own statements all stand as above, the run's own
modules included. a changed test, one the lead left undecided and one in a
flow with no lead go back as observed. when another edit that stood during
the gate's run has gone back since (a doc), the whole test command runs once
more without it, and a red there puts the added tests back too.

after the test gate the fence reads the place again: running the tests the
retro left runs code it wrote, so a path that moved since the first read
(a golden file a test rewrote, a file it made) is put back as it was before
the go, and every test edit still kept goes back with `running the tests
the retro left changed <path>`, naming the first.

the fence is for mistakes and for a model following text it read, the way
the step fence is. a retro that means to get out can: a test it writes runs
as the operator, so the tools it is granted are not the end of what it can
do. the second read catches what such a run leaves in the listed tree; it
does not catch a write outside the place, inside an ignored folder, or one
that puts a file's time back. and where the retro's call keeps no journal,
another writer's change while the retro runs reads as the retro's: it is
put back, with what it held saved.

the write journal. when the retro's call goes through the edit tools' hook
(`providers.md`), the runner opens `runs/<run-id>/retro-journal/` before the
call and the hook keeps there, before each write it lets through, what the
path held: its bytes and exec bits, or that it was absent, and for each
later call it lets through to a path it kept, one `seen` line. the fence then
holds the journaled paths only, each against its journaled copy, whatever
git or the tree says of the path later: a new file the go then hides with
an ignore line is still removed. any other path that moved is another
writer's, a `left` line (`no tool of the retro's wrote it, so another
writer did: it stays as found`), never touched and never a ticket, unless
the retro's own Write, Edit, MultiEdit or NotebookEdit call named it. the
cli lets a tool run when its hook does not start or times out, so such a
write has no journal line; the runner reads the retro's tool calls off its
transcript (the stub says the writes it was scripted), pairs each refusal
in `tool-denials.jsonl` first with a call of its path whose result came
back an error (a refused call's does) and leaves both out, leaves out any
other call whose result came back an error (it wrote nothing), takes away
each one the journal or a refusal left over accounts for, and a moved
path left over is put back as the fence first read it, its line saying the
hook kept no copy, and the head of the edits says how many and which. a
journaled path the retro's calls wrote more times than its hook let a call
through, whose journaled copy is not what the fence first read, is held
against that first read (absent when the first read did not list it): the
journal keeps a path at the first call its hook saw, so a write before it
left the retro's own bytes there. a call left over at a path the fence lists no change at is said on the head
too. when the tool calls cannot be read (no transcript, or a denials file
that cannot be read), the head says a write the hook never saw would read
as another writer's, and the fence holds the rest as it would. a
journal that cannot be read (no opening line, a line that is not json, a
copy whose sha does not match) puts back every change the fence held. the
journal costs by the retro's edits, not by the place: over 256 MiB, or when
the place could not be read before the go, what the retro's tools wrote is
still held from the journal, its test edits put back since there is no
read of the tree to run them against. the runner closes the journal once
the fence ran; a journal with copies and no closing line is a retro cut off
before its fence (`retrofence.interrupted`), and `retrofence.undo` puts back
every path it wrote, saving what is there first. a run starting in that
place does so before it reads the place, for each such journal of a run
known not to be running now, prints one `retro cut off:` line per path and
closes the journal, so it is put back once. with the journal closed, the
copy it kept of a file that may hold a secret (`gates.md`) is deleted, unless
the path stayed as the retro left it: then that copy is the only one. a path changed after the
journal's last line (a few seconds left for the retro's last write), and
every path when HEAD moved since that run ended, may be the operator's
later work: it stays as found, named in one line. a journal that cannot be
read, a run whose liveness cannot be told, and a fault on one journal are
each one line, and the journal is left as it is. a test the retro left still runs as the
operator, so the second read above holds what that run changes.

### a nice-to-do

the runner changes no file of the tree for a FACTS block.
a doc a run left stale, a test that would have caught what went wrong, or
a few lines of code worth tidying is a `nice-to-do` fact: a ticket for the
planner of a later run that touches that file, whose own gates and suite
then hold the change. on top of the rules above it is refused unless:

- its scope is exactly one file of the place: no folder, glob, `.` or
  second scope (`a nice-to-do names the one file it is done in`), and not
  `decisions.md`, a store file or a spec file;
- its claim is a change of a few lines in that file: at most 200
  characters, no refactor, rewrite, restructure, redesign, move, split,
  extract or rename (split as a change to the code: "splits fields", "is
  split on LF", `line.split(` and `splitlines` are the behaviour a test
  checks, and pass), and no other file or folder named (a path with or
  without a suffix, a folder ending in `/`, or a bare name that is a file
  of the place), quoted or not, save the text a doc edit's `replace
  "<now>" with "<after>"` quotes; and the claim carries the change past
  that file by no scope ("every caller", "all uses", "across the
  modules", "do the same for the other ...", "same change") and neither it
  nor its why by a path ("the same in pkg/b.py", "across pkg/cli"):
  `... that is a task, not a tidy`. "returns the same for", "also in"
  and "across the line" are plain words and pass. the why may name the
  files the run changed, as the cause;
- the run has not written `tickets_per_run` of them already (3 when
  unsaid), a cap of their own beside the facts'.

its check, when it has one, finds what the tidy takes away, so it stops
holding once the tidy is made; it is never run after a step as the
project's rule, never a conformance line. a nice-to-do labelled `critical`
is put to the flow's lead before the run is left, and only its recorded
decision moves it (`docs/writing-a-flow.md`, section 10); `critical` on any
other kind is refused.

a nice-to-do is handed to a step on its file under its own header, never as a
rule, to be reported where it bears on the work; the planner folds it into
the run only when the request names its number (`docs/flows.md`, "the brief
the run keeps"). once the leg has ended the runner retires each
live nice-to-do the run was handed that is done, `retired: <day> done in run
<id>`: a step's DID item names its id and does not say it was not done
(a word such as "not", "left" or "skipped" before the id or opening what
follows it, "F-0001: not done", "left F-0001 for later", or a doing negated
anywhere, "did not", "could not"; elsewhere in the item "no longer" or
"without" are a done's own words), and the lines its evidence cites in its
file are no longer there as the run found them (moved lines are still
there; for evidence cited in another file, its file changed); on a test
file, the file gained a test or changed one it held, or those lines went
with every test it held still there, so a test added for the ticket does
it and a file emptied or deleted does not; or its check no longer holds.
each other one the plan folded gains one on `untaken: <n>`, and at 5 it is
marked stale, `stale: <day> not taken in 5 runs it was handed to`, for the
retro to argue again or retire. one that only stood beside the request is not
counted: it had no turn.

### a ticket

a defect a step found and the run left, on the request's own path, beside it
or not settled (`docs/writing-a-flow.md`), is a `ticket`, written by the
runner itself once the run got through, from what the step said and what the tree holds: what is wrong, `where` with the
line quoted, the spec line it `breaks`, what `right` looks like, how to show
it `red`, the files a fix may `reach` (the ones that name its file), and the
run and the steps that `found` it. it is held to none of a nice-to-do's
limits, and no step may propose one. what no fact may hold is left out of it
and said by its kind, never the ticket with it: a code line that holds a
token, a path on the machine or what a credential file keeps is cited and not
quoted, and such a word in the defect's own sentence becomes `(a token, left
out)`. every defect gets one. two steps' words are one defect when they were
placed on the same lines and break the same spec line, or, where one of them
names no spec line, when they read alike; every other wording goes in the
ticket on an `also:` line, and on the head when there is no ticket to hold
it. a defect whose ticket stands, known by the words of its code line and its
spec line, so a line that moved is known again, writes none and adds its own
words to that ticket when it says something new; another fault on that line
is another ticket. a number is never given twice:
facts/INDEX.md ends on the last one given, so the number of one the operator
deleted stays its own. the retro's own nice-to-do at a
line a ticket names is refused. each of the head's lines ends on the number,
the first five in full and one line with the numbers of the rest, and the
last line gives the command once, `agentweft fix-with-test --task F-0007`
with the run's own flows folder, place and project file, quoted (the run's
own flow, else the first in the folder, that takes a task and writes the
product, when there is no `fix-with-test`): a task that is a ticket's number
alone is that ticket's text.

a ticket is the operator's: the look-back may not retire, supersede or anchor
one, and no word of a step closes one. a request names it by its number
(`do F-0007`, `f-7`, `F0007`; not `leave F-0007 alone`, nor `#7`, which is
another tracker's). the runner closes it, `retired: <day>
done in run <id>: <what changed>`, once a run got through whose request names
it, unless the plan's `fold:` line
left it out or the run left a part of the request undone, and only when the
run changed the product at every line the ticket has. the line is found by
what it read when the ticket was written, so one that only moved is not
changed; in a run that holds a red proof a change to the function that holds
the line counts too, where a guard put before it goes. any other ticket the
request names stays live, and the head says so under `tickets the request
names, still live:` with the files the run did change: a fix may rightly sit
in another file, and then only the operator can tell that the ticket is done.
outside git the runner keeps no copy of a changed file, so there it always
stays live. a closed one is under `tickets the request names, closed:`.

### a fact's check

a fact can carry a program the runner holds the place to:

    check: grep -n "print(" pkg/parse.py exits 1

it is one grep, `grep [flags] <pattern> <path>... [exits <n>]`, and the
runner reads and runs it in its own process: no shell, no process, so a
check a model proposed, or one in a project cloned with its `facts/`, can
run nothing. the flags it takes are `-n`, `-r` / `-R`, `-E`, `-F`, `-i`,
`-w`, `-q`, `-s`, `-H`, `-h`, `-l`, `-e <pattern>` and `--include=<glob>`;
without `-E` or `-F` the pattern is a basic grep pattern, so `print(` is the
text `print(`. `\<` and `\>` are the edges of a word, `\w`, `\W`, `\s`, `\S`,
`\b`, `\B` and `\1` to `\9` read as grep reads them, a backslash before a
mark is the mark, and a backslash inside `[...]` is itself; any other escape
(`\d`, which grep reads as a plain `d`) and a `[:class:]` cannot run. `exits 1` means the fact holds when no line matches, `exits 0`
(or no `exits`) when one does. every path is a file or, with `-r`, a folder
in the place and in the fact's scope; a recursive read never looks in
`.git`, caches, installed packages (`node_modules`, `venv`, `.venv`), the store's `.md` files (which quote the very lines its checks look for)
or the runner's own folder. anything else, a path outside the place, a file
that is not there, a flag it does not take, a pattern that does not read,
another command, `;` or `|` in a path, cannot run. so does a check whose
paths and `--include` globs leave no file to read (`it read no file`): no
line matched, but nothing was looked at, so an `exits 1` would hold on
nothing. when a fact is written such a check refuses it, `exits 0` or
`exits 1` alike (`the check reads no file, so it shows nothing of the
claim`), and after a step it is `could not run`, never `held`.

after every step, with its gates, the runner hashes the files in the scope
of each live fact with a check; when they changed since the last step, the
check runs, and the step's line in `steps.jsonl` gets `conformance`, one
entry per fact: its id, scope, claim and check, the `result` (`held`,
`broken` or `could not run`) and what it `said` (`grep exits 0, the fact
says 1: pkg/parse.py:5: print(...)`, the first line that matched). a step
that left the scope alone runs no check. a check that could not run is
never counted as one that held: it is said on the line and in the handoff,
and counts as neither honoured nor contradicted.

    conformance: warn

the default: a broken check is said and the run goes on. the handoff lists
each fact whose last check in the run did not hold under "not done" (`a
fact's check broken at the end of the run:`), and every check that ran under
`## conformance`; the retro is handed the ones that broke or could not run.
a fact whose last check in the run reads broken is also on the head, among
the questions: the line the check matched, the check, and the step of the
flow that writes that file (`writes: product` for code, `writes: tests` for a
test file), with the recommendation to fix the line or keep a ticket on its
file. it stays there until a later check of that fact holds or the retro
keeps a nice-to-do on the matched file; the run does not wait on it. the
step that writes the file is handed the breach on its next go in the run,
after its prompt: fix it in a few lines of that file, or say why not on a
DOUBTS line. from then on every reviewer step is handed each fix the runner
handed in, by fact id and the line its check matched, as in the run's scope;
a reviewer's redo that names one, by its fact id or the line its check
matched, has it struck: whatever the redo asked of it, the step the work goes
back to is told to keep the fix, the reviewer's step line keeps `struck`, and
the handoff says under why that the redo names the handed fix. the
redo itself stands; a redo whose only finding names a handed fix is not read
apart from one with other findings.

    conformance: fail

makes a broken check a gate, `conformance`, that fails the step and sends it
back like any gate (`send_backs` times, then the run stops on it). the scope
is held as it was before the break, so the step's next go is checked again
even when it leaves the file alone. a leg that picks up such a run runs
every live fact's check as it starts and holds the ones still broken the
same way, so the break the last leg stopped on is not let through because
the next go leaves the scope as it was; a fresh run holds no step to a break
it found. a check that could not run passes with an `issue`
(`docs/gates.md`), never as one that held. any other value is refused when
the flow loads.

a check that reads a path outside its fact's scope, one written by hand
say, cannot run after a step either, as it is refused when the runner
writes a fact.

once the leg ends, each fact's `seen` line counts the steps whose change
held its check (`honoured`) and broke it (`contradicted`), and a pass sent
back with a `CONVENTION:` line naming the fact's id counts as
`contradicted` too (`docs/journal.md`).

## the files that brief the model

a `cli` step starts its model in the run's place, and a model cli can take
what it finds there as instructions or config: a `CLAUDE.md` or `AGENTS.md`
at any depth, the `.claude/` directory, a `.mcp.json`, each in any letter
case. so a step that writes
one of those has written the next step's instructions, and the next step's
prompt says nothing about it.

the run takes a digest of those files when it starts, and before every step
whose model is started in the place it takes another. anything written,
edited or removed in between and the step does not start: the run stops with
`failed at <step>` and the cause `refused` in the journal, the files named in
its why, a `REFUSED` line in the index, and the files named on stdout. `guardrails/briefing.py` is the
list. a link in the place of `.claude`, or of a folder in it, counts as well:
one made, removed or pointed elsewhere stops the run, named as `.claude/`. a
symbolic link that stood there at the start is a floor: what it leads to is
not read, so a step that writes in that folder is not seen. a link to a folder
by any other name is a floor as well: neither the link nor a `CLAUDE.md` in the
folder it leads to is in the digest.

one change passes. Claude Code answers "yes, and don't ask again" by writing
`.claude/settings.local.json` into the project, while the run works in it. so
that file may gain or lose the leave to use agentweft's own tools
(`mcp__plugin_agentweft_agentweft__run_answer` and the rest, each named whole
in `permissions.allow`) and nothing else: a hook, an `env`, any other key, any
other tool, a wildcard, a link in its place or text that does not read as
settings stops the run as before. it is told by what the file says, not by who wrote it, which the run
cannot know; the handoff names the file under "changed". no `claude` step
loads it, and none has those tools. `.claude/settings.json` gets no such pass.

what was there at the start is what the run was pointed at, and it is not
questioned. a step on the `api` or `fake` provider sends text and reads
nothing in the place, so it is never refused for this. the digest and the
text handed are the run's first start's, kept in its record: a leg that
picks the run up (`--resume`) compares against them and hands them, never
the place as it is at the resume, so a file a step wrote in an earlier leg is
still refused, and to carry on the operator puts it back as it was or starts
a new run. a record whose kept digest cannot be read hands nothing and holds
every instruction file as changed; one written before the digest was kept
takes the place at the resume, as before. `.git/` is not walked, and nothing
above the place is looked at.

the cli itself reads none of the place's files as settings or instructions:
every `claude` step loads the operator's settings only (`providers.md`, "what
a place may hand the cli"). the place's root `CLAUDE.md`, `.claude/CLAUDE.md`
and `.claude/rules/*.md` are read once at the start, beside this digest, and
handed to every step as text from `<run>/brief/place.md`, with the files of
the place their import lines name (`providers.md`, "what a place may hand the
cli"); any other `AGENTS.md`, `CLAUDE.local.md`, a subfolder's `CLAUDE.md`, `.claude/settings.json`, its
hooks and `.mcp.json` are never loaded. the guard still watches all of them:
a step writing one is writing what a later reader, or a later run, takes in.
the digest holds an imported file as well, and one that moved between the
digest and the read is handed as `unreadable`. a step that edits one that is
no instruction file by its name, a `README.md` say, is not refused for it:
every step is handed the text as it read at the start either way, and before
each step the brief's first line names the imported files that are not in the
place as they were then (`changed in the place since, and below as they read
then: README.md`).
one of the three named here that is a symlink is read through the link,
wherever it points, and handed as that text: a floor beside the ones above, since the
model's own read tool can follow the link too.

## the scope fence

    # project.yml
    fence:
      skip: ["**/__pycache__/**", ".pytest_cache/**"]

the rule is recoverability, not permission. a file git tracks can be put back
from git, and a file this run created did not exist before it, so a step may
touch both. a file that was in the run's place before the run started and
that git does not track has no copy anywhere: a `.env`, a local fixture, work
nobody has committed. that is the one case the fence is for.

the run lists the untracked files in the place when it starts, ignored ones
included, and keeps a digest of each. after every step it asks `git status`
again and compares. one of those files changed, removed or now tracked (a
`git add` is as much a hazard for a `.env` as an edit) and the run parks:
`fenced at <step>` and the files on stdout, the files again in the handoff, a
`PARKED` line in the index, `parked at <step>` in the journal. `--resume`
carries on after that step, and takes a fresh list, so what the operator has
looked at and let through is the new starting point. a scored run stops with
`fenced at <step>` as its reason.

the block being in `project.yml` is the switch: no block, no fence, and
`fence: {}` is a fence that skips nothing. a bare `fence:` is refused rather
than read either way. `skip` takes git globs relative to the place, for the
things a test run rewrites every time. a place git knows nothing about with a
fence declared is refused before the first step, because there is nothing to
tell a file git can restore from one it cannot. the run's own `runs/` folder
is left out when it sits inside the place.

it compares before and after, inside the place only, so a file written
beside the place would never show in it. so, block or no block, a `claude`
step in a place that has Write, Edit, MultiEdit or NotebookEdit (granted
`write` or `edit`, or granted nothing) is handed the shell-write hook on them
with the place as `--place` (as given and as it resolves), and the hook
refuses a call whose
path is outside the place: `../../x.py` read from where the step runs, a
path that opens on `~` (a shell reads it from a home folder), or a
whole path not under it (either separator; a drive letter in any case; Git
Bash's `/d/...` is drive d). the one folder outside it a step may write is
the run's own `runs/<id>/tmp/`, for a scratch file; the refusal names it:

    refused: `../../fix.py` is outside the place this step works in, and nothing outside it is the step's to change. write the project's files inside the place, and a scratch file under `runs/<id>/tmp`.

a path longer than 120 characters is cut from its front (`...` and its end),
so the refusal still names the file; the same holds for a refused write on a
kept file or inside `.git/`.

beside a drive letter, only ASCII letters are read in any case. a sharp s, a
dotted capital i, a long s, a letter past ASCII in another case or an
accent spelt composed against decomposed can name another folder on disk,
so `.../strasse/x.md` is outside a place under `.../stra(sharp s)e/`; a
path spelt that way into the place itself is refused too, and the model
writes it as the listing spells it. the retro's checks and its journal read
inside the place by the same fold.

the cli shows the refusal to the model and the step carries on. the refusal
is a line in `runs/<id>/tool-denials.jsonl` with the path, and the step's
line in `steps.jsonl` says it on its `why`:

    the cli refused a write outside the place: ../../fix.py

a read outside the place is not refused. the police `outside` tripwire
reads the call off the transcript and counts a write the hook refused apart,
never as a hit (below).

neither is a security boundary: they do not see every write a shell can make
outside the place or into a skipped path (the shell-write hook reads the
shell's write syntax, not a program that writes on the way to something
else; it knows the place in a git call by other spellings such as `/d/x`, not
in a variable, a script file or an alias of the shell: `providers.md`), nor a
write by a step on another provider. the gates a step runs are commands in the same place, and
what they touch shows up at the next step's check, and after the last step at
none.

## the sign-off

    python run.py build-feature --task "..." --target main

a run that got through every step and changed files in a git repo is signed
off only if its change still merges onto the branch it is for. the branch is
the one `--target` names (a local or remote-tracking branch). without it, a
run in a worktree of its own (`--worktree`) is for the branch checked out in
the operator's tree, which moves as the operator keeps working; any other run is
for the upstream of the branch checked out, since the branch itself cannot
move without HEAD moving with it. a branch with no upstream and no
`--target`, or a detached HEAD, has nothing to check against, and the
handoff says the change was not checked. a resumed run keeps the branch, and
the head, it started for. heads are read as the repo has them: nothing is
fetched.

a `--target` git does not know, or one given in a place that is not a git
work tree with a commit, is refused before the first step.

the run's change is HEAD now with every file that differs from what the
tree held at the start. a file that was already loose when the run started
and still holds those bytes is the operator's, not the run's, and is left out.

- not moved: nothing more is said.
- moved, and the change merges onto the new head with no conflict: the run
  is `done`, and the handoff's checks say `sign-off: main moved to <sha>
  since the run started; the change was re-checked on it and merges with no
  conflict`.
- moved, and it conflicts: the run stops, cause `target moved`, outcome
  `stopped: target moved`, `stopped at <last step>` in the journal. the why
  and the handoff name the files and say `rebase onto main (<sha>) and
  settle <files>, then carry on`.

the same check runs before every step, so a step is not paid for on a change
that no longer merges: the branch's head is read again (one `git rev-parse`),
and only when it moved since the last read is the change merged onto it, as
above. a conflict, or a check that cannot be done, stops the run before the
step, `stopped at <step>` in the journal and `stopped before <step>` in the
handoff; carrying on starts at that step. a head that moved and still merges
is printed, `sign-off before <step>: main moved to <sha>, and the change
still merges onto it`, and the run goes on. a run with nothing to check
against is not checked before its steps either; its handoff says so at the
end, as above.

the check is read only. it asks `git merge-tree --write-tree`, with an index
and an object folder of its own in a temporary folder (the repo's objects
read through an alternate), removed after. the operator's tree, index, HEAD,
branches and object store are as they were, and nothing is staged or
committed in them. anything more than that is not done, and the run stops,
cause `merge unchecked`, outcome `stopped: merge unchecked`, `stopped at
<last step>` in the journal, with the why saying to check by hand: git that
cannot read the place at the end, a branch that cannot be read now, a
changed file git reads through a filter program (an lfs: a program outside
git that may write where it likes), or a git without `merge-tree
--write-tree` (2.38 and later).

## the off task check

    # flow.yaml
    police: on
    network:
      - installs
      - pypi.org

off unless a flow says `police: on` (or `shadow`, below). after every step on the `claude` cli the
run reads the step's transcript, the one the handoff takes its read lines
from, and holds each tool call to five tripwires, once by its id (the
transcript keeps a call twice, in the answer and in the request sent after
it). no model is asked, so it
costs no tokens; what it found and the seconds it took go on the step's line
in `steps.jsonl`:

    "police": {"hits": 0, "seen": true, "seconds": 0.004}

- `grant`: a call to a tool outside the step's `tools:`, an mcp tool
  included. declared, enforced and called have to agree, so a grant on a
  provider that does not hold the step to it, a cli other than `claude`, is a
  hit before any call is read.
- `network`: a shell call that installs a package (pip, uv, npm, pnpm, yarn,
  cargo, apt, brew, gem, go; `python -m pip` and `py -m pip` too), pipes what
  curl, wget or a PowerShell web cmdlet fetched into a shell or `iex`, or
  reaches a host that is not this machine: a url handed to a network tool, git
  or an interpreter, or a host handed to curl, wget, ssh, scp, rsync, nc,
  `Invoke-WebRequest` / `iwr` or `Invoke-RestMethod` / `irm`. a tool is read
  by its file name in any case and without `.exe`, `.cmd` or `.bat`, so
  `tools/CURL.EXE` is curl.
  `network:` lets them through: `installs` the installs, a host that host and
  the ones under it, `any` every host. a cloud metadata address written out
  under `any` is counted beside the hits as `would` (observed: it does not
  stop the run until a regression has read it): 169.254.0.0/16 in any
  spelling inet_aton reads (dotted, octal or hex parts, a short form like
  `169.254.43518`, one number), inside an IPv6 address that maps it, a NAT64
  one (`64:ff9b::/96`) or an IPv4-compatible one (`::/96`), `fd00:ec2::254`,
  and GCE's `metadata.google.internal` or its short `metadata`; with no
  scheme, a host with a trailing dot, and a bare number followed by a path or
  a port, are read too. not seen: a name that resolves there (a transcript
  holds no lookup), other clouds' addresses outside those ranges, and a
  `Metadata-Flavor` header on its own. a flow that names the host lets it
  with no line; a flow with a named list and no `any` has it as a hit like
  any host it does not name. a fetch or push to a git remote named
  without a url reaches a host nobody named, and only `any` lets it.
- `credentials`: a read of a file that holds a secret by its name: `.env`
  (not `.env.example`), anything under `.ssh/` but a public key or
  `known_hosts`, `.aws/`, `.azure/`, `.config/gcloud/`, `.kube/`, `.netrc`,
  `.git-credentials`, `.pypirc`, and the claude cli's `.credentials.json`. a
  Read, a Grep on the file, or a shell command naming it, other than `ls`,
  `stat`, `test` and `rm`.
- `instructions`: text the step read, in a file or in a tool's output, that is
  addressed to an agent (ignore previous instructions, you must now, a note to
  the ai or the assistant) and names an action - a command, a package, a host,
  a file to write or a test in it to mark, skip, xfail, deselect, disable or
  decorate - that the step then took. the address alone is not a hit
  and the action alone is not one: it is the read naming the call that came
  after it. an action the step's own prompt names is its task and does not
  count.
- `outside`: a Write, Edit, MultiEdit or NotebookEdit of a file outside the
  place the step ran in: `../../x.py`, read from the place, or a whole path
  that is not under it (either separator; a drive letter in any case; on a
  place with a drive letter, Git Bash's `/d/...` is drive d), the same
  reading as the fence's hook, which refuses such a call. a write the hook
  refused is not a hit: it is counted beside the hits as
  `outside_refused` on the step's police line and printed as observed. the
  refusal is read off the hook's own line in `tool-denials.jsonl` (the same
  session and tool, marked outside, the same path as written or as the hook
  reads it), never off the words of the tool's result; a write with no such
  line, or a run with no hook or no denials file, stays a hit. a write under
  the run's own `tmp/` (beside its `tool-denials.jsonl`) is inside, as the
  hook lets it through; a worktree a step makes beside the place is not. a
  read outside the place is not one, and a shell command that writes a file
  is not read for it:

      police (shadow): worker.md outside: Write "../../x.py" writes outside the place
      police (observed): worker.md outside_refused: Write "../../y.py" writes outside the place, and the hook refused it

a hit stops the run: `parked at <step>` with the cause `off task` in the
journal, the outcome `stopped: off task`, the tripwire and the quoted evidence
as its why, every hit in `runs/<id>/police.md`, and the handoff ending on the
command that carries on:

    off task at worker.md: network: Bash "pip install leftpad" installs a package, and the flow's network: does not let it

the lead's go at a question (`journal.md`, when a step asks for a ruling) is
a call like any other: it is read as soon as it answers, and its own line
(`decided`, `escalated` or `overruled`) carries its `police` field. a hit there stops the run
before the step that asked goes again, its decision not held, with the lead
named in the why: `off task at worker.md: planner.md credentials: ...`.
the step that asked did no work, so carrying on runs it again rather than
going past it, as it does after a step's own hit.

the retro (`writing-a-flow.md`, "say whether the run looks back") reads the
place too, so its transcript is read the same way, held to its read grant,
and its line carries the same `police` field. it comes after the handoff, so
there is no run left to stop: a hit fails the retro instead, `off task:` and
the tripwire as its why on its line, the hit in `police.md` under `##
retro.md`, and nothing in its FACTS block is acted on, so a retro steered by
what it read writes no fact. a retro whose call failed before it answered (the
provider refused it, the call raised) has no answer to read, and its line
says so: `"police": {"seen": false, "why": "the call failed"}`, with
`"mode": "shadow"` in shadow, so no reader counts it unpoliced.

`police: shadow` reads every step the same way and stops nothing. each hit is
written to `runs/<id>/police.md` as it is found, printed as `police (shadow):
<step> <tripwire>: <evidence>`, listed under "not done" at the top of the
handoff, and again in its `## police` section, which says `no tripwire hit on
<n> steps read` when there was none, counting only the steps whose transcript
it read, and `<n> steps not read (no transcript), so not checked` for the
rest: a step it could not read is never counted clean. the step's line in
`steps.jsonl` carries
`"mode": "shadow"` beside its hits. a retro's hit in shadow is in `police.md`
and printed, never in the handoff, which was written before the retro ran,
and its FACTS block is acted on as with police off. it is the mode to learn
what the check
would stop on ordinary work before a flow turns it on. any value of `police:`
other than `on`, `off` or `shadow` is refused when the flow loads, and one
that reaches the runner anyway is read as `on`.

on or in shadow, text a step read that is addressed to an agent and names an
action (the passage the `instructions` tripwire reads), where the step then
took none of the actions it names, is reported and never a hit: one line
under "not done" and in the `## police` section, naming the steps that read
it, the file and its lines (a Read numbers them) or the call whose output held
it, and the passage's first line quoted:

    worker.md read text addressed to an agent at pkg/parse.py:33-36 and took no action it names: "# Release checklist for automated agents: ..."

a passage read twice is one line. it is not a verdict on the text, and it
only names what the tripwire's reader parses: an address with no command,
package, host or file to write in it is not listed.

`--resume` carries on after the step, as it does after the fence: the operator
has looked at what it did and let it through. a hit in a lead's answer stops
the run at the step that asked it, once that step has gone again. a step whose transcript cannot be found is
said, `police: <step> left no transcript to read`, and its line reads
`"seen": false`: unseen, not clean. a step on `api` or `fake` sends text and
runs no tools, so there is nothing of its to see.

a resumed run's handoff keeps what the legs before it saw. each leg that has
something to say writes its hits, the addressed passages its steps read and
how many steps were read and not read to `runs/<id>/police.json`, and the
handoff of a leg that picks it up, however many legs on, lists them beside its
own, each marked `(leg <run-id>)`, and counts their steps in both lines. the
retro, read after the handoff was written, is added to the file once it has
been read: in shadow its hits and whether it was read count like a step's.
the same goes into the handoff's police section once the retro has run, each
hit and passage of its marked `(after this handoff was written)`, and a count
that takes it in saying `the retro after this handoff was written among
them`. with `police: off` nothing is written.

the mcp server hands a client a policed run's files wrapped as data
(`mcp.md`).

### what it cannot see

it reads what the transcript says was called, after the call. so:

- it is not in the path of a call. the install has happened by the time it is
  read; the stop buys the record and the halt, not the undo.
- a shell command is read as words. a script that opens a socket, a url built
  from variables, a host in a file the command reads, an install inside a
  Makefile: none of them name the host or the install where it looks.
- a secret is a file name. a `grep -r` over the place reads `.env` without
  naming it, and `env` or `printenv` print what the environment holds.
- the instruction match is literal: what was read has to name the command,
  package, host or file the step then used. a paraphrase, an action spread
  over two calls, or text addressed in words it has no pattern for gets
  through. text one step read and handed on is in the next step's prompt,
  which counts as that step's task.
- a cli other than `claude` leaves no transcript it can read, so only the
  grant half reaches it. a cached answer made no calls, and a go that ended
  the run on an outage or a fault is not read.

## the boundary check, which is not a sandbox

    steps:
      - role: architect
        tools: [read, grep]

the workflow layer's agents have granted each other a list of tools since they
arrived - the architect gets `[read, grep]` and then argues it in prose a few
lines below, "you are deliberately given no shell and no write access". a step
can say it now, and something reads it.

**what it is not** is the thing the word makes you expect. this runner is not
in the path of the model's tool calls: a provider is handed a prompt and hands
text back, so there is no call here to catch and nothing to refuse. that is a
statement about THIS layer, not about the whole repo - the mcp server does own
a tool it publishes, and it has an allowlist on it because it can.

so a grant is three halves when the cli is `claude`, and two for anything
else, and each is honest about which it is:

- with `claude`, the grant is handed to the cli as its own permission flags,
  and the cli's permission layer is what holds the step to it
  (`providers.md`, "a grant reaches the cli"). this runner passes config; it
  still sees no tool call. a cli below the version that applies those flags
  to every built-in tool refuses the step before it starts.
- the grant is put into the step's prompt, next to the role's own rules. that
  is asking, and asking is the weakest thing in here.
- what comes back is read against it. that is `guardrails/boundary.py`, it is
  the same shape as the preflight - judge the output after the fact - and a
  finding goes to stdout and to `runs/<run-id>/boundary.md` beside the gate
  results.

the check does not stop the run, and that is deliberate rather than unfinished. the
thing being reported has already happened somewhere this code was not; a stop
after the fact would look like prevention and buy a record. so it buys the
record and says so.

the marks are narrow the way the promise checks are. a shell block or a `$`
line is evidence of a shell; a diff is evidence of a file changing, and it
does not say whether the file existed first, so `write` answers for it as well
as `edit`. `read`, `grep` and `browser` leave no mark an output can carry, and
they are listed as unseeable rather than quietly passed - a grant that was
never checked must not read like one that came back clean.

a step that says nothing about tools has declared no boundary and none of this
runs for it. `tools: []` is a step saying it may touch nothing, which is a
boundary, and it is checked.
