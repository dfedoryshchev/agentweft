# providers

## the one path

every call a run makes goes through one path:

1. **a connector** names a route to a model: an adapter (the wire the call
   is made on), an endpoint, an auth (which credential, by kind, never its
   value), a model per tier, and what the adapter can do. three are built in
   (`claude-sub`, `claude-api`, `stub`); every other one is declared once, by
   the operator, in the operator's connectors file ("connectors" below), and
   never in a flow or project.yml.
2. **a step picks** a connector by its name (`provider: <name>` on the step
   or the flow), the operator's `select:` rules pick one by flow, role or
   tier, and `--connector` / `--connector-for` pick one for a run; a step
   asks a tier (`light`, `standard`, `strong`, `frontier`) and the
   connector's map answers it with a model id.
3. **one function decides** (`providers/route.py`): every step and every
   call the runner makes itself is resolved once at run start and checked
   whole; a run with a step on a connector prints the table and writes it to
   `runs/<id>/selection.json`, and `python run.py show <flow> --resolved`
   prints it at no cost.
4. **the route preflight** (`providers/preflight.py`, "checking" below)
   proves at no cost what it can about each connector: the program and every
   argument each step will hand it, its version, its login method, a lapsed
   cloud sign-on, the tier ids against the price table. `agentweft
   doctor` prints it.
5. **the adapter** makes the call and says what came back: the answer, what
   it used and cost, and which model answered ("which model answered").

two connectors can serve one flow side by side, and every step's line says
which one paid. connector examples for a gateway, Bedrock and a local server
are in `connectors.md`; writing an adapter, and the conformance check that
proves it fits, is `adapters.md`.

an adapter answers a prompt; that is the whole interface the runner calls:

    ask(prompt, timeout) -> Reply(text, detail, usage, cost, session, model, retryable)
    check() -> (ok, detail)

## the adapters

- **claude-cli** (provider `cli`) - shells out to a command, `claude` unless you say
  otherwise. how this started and still what i run. the command is started in
  the run's place (`workdir`, see `flows.md`), so it reads and edits files
  there. `claude` is called as `claude -p --output-format json` (plus
  `--model` and `--effort`, see tiers) with the prompt on stdin, because Windows caps a
  command line at about 32k characters. it is never passed `--continue`, and
  `--resume` only for a step with `continue: resume` (`writing-a-flow.md`):
  `--resume <id> --fork-session --session-id <new id>`, a copy of the step's
  last session under an id chosen before the call. a fresh step is passed no
  session flags at all. what a carried-on call reports was read off
  `claude` 2.1.301, one fresh call and one `--resume --fork-session` of it:
  `usage` is that call's own, while `modelUsage` and `total_cost_usd` run on
  from the session it was copied from. so the reply's `usage` is kept as it
  came, and its `models` and `cost` are the reported ones less the
  session's earlier figures; a figure below the earlier one is kept as it
  came, and a cost with no earlier figure to take out is None. the copy's
  transcript starts with the earlier session's rows, message ids unchanged,
  so the checks that read a transcript (a VERIFIED claim's command, what a
  pass read, shell traps, a go that never answered) leave those rows out.
  it is also handed
  `--settings` with the cli's model switch off and the commit and pull
  request attribution off (both below), and a step with `tools` gets its
  grant as flags (below). any other command is
  called as `<command> -p <prompt>` and its stdout is the answer, as before,
  grant or none. output is read as UTF-8 either way.

  the call is over when its answer is: for `claude`, once the json result has
  arrived (it then gets a few seconds to exit on its own), for any other
  command once it exits. a shell it moved to the background and left running
  would otherwise hold its output open and keep the step waiting to its
  timeout. so the command runs in a process group of its own (on Windows, a
  job object, which also holds a shell whose parent has exited), and whatever
  is still running when the call is over, or when it times out, is ended.
  how many that was is the reply's `killed`, and `background_killed` on the
  step's line (`journal.md`).

  a task the cli moved to the background (a shell command past its own
  timeout) keeps the cli open after the model's last turn, with no result
  printed: in print mode it waits for that work and wakes the session with
  its result, so a still transcript is not an ended one. a `claude` step is
  started with `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS` set under the step's
  timeout (a fifth of it before the timeout, at least 30 seconds and never
  past half of it; an operator's lower value is kept), a chosen figure that
  tells the cli to end that work itself and print its result. the variable
  sits behind a flag of the cli's own, and that it takes effect has not been
  checked here. as a fallback, when the timeout comes with the model's final
  message in the transcript (`end_turn`, no tool call in it, nothing after
  it), that message is the step's answer, never a retry, its usage read back
  from the transcript (`cost_from: transcript`). the console and the step's
  line say `ended`: the session was ended after its reply, and how many
  processes were still running. such a reply keeps no session, so a
  `continue:` step starts its next pass fresh from the handoff.
- **anthropic-messages** (provider `api`) - plain http, no sdk. on no connector it reads `API_KEY` and
  `API_URL` from the environment; its model is its connector's map or the
  `model` its block names, never the environment (see tiers). the model id is
  never written down in the source, because a version string in a file is a
  thing that rots quietly and then surprises you. a step with `continue:
  resume` is sent its earlier messages and answers with the new prompt, the
  new prompt marked `cache_control` with the lifetime the run chose for the
  call (`"ttl": "5m"` or `"1h"`; the hour outside a run); the messages live as long as the process. a 200 whose body is not json is
  no answer: its status and the body's first characters are the reason. a
  redirect is never followed, so no credential reaches the host it names.
- **openai-chat** (provider `openai`) - plain http, no sdk, the Chat
  Completions wire: OpenAI itself, OpenRouter, Azure's v1 door, Ollama, vLLM
  and any server that speaks it. a text adapter like anthropic-messages: it
  sends the step's messages and reads one choice's text back, and runs only
  on a connector ("OpenAI-compatible servers and Codex" below).
- **codex-cli** (provider `codex`) - OpenAI's Codex CLI, `codex exec
  --json`, started in the run's place with the prompt on stdin, so it reads
  and edits files there. its JSONL events are read for the final message and
  the usage (same section).
- **stub** (provider `fake`) - replays canned text. see below.

## what an answer carries

a text the model never wrote is not an answer. `claude -p` prints a result
even when nothing reached the model: a `UserPromptSubmit` hook in the
operator's own cli settings that refused the prompt, a wrapper in front of
the binary, the cli's own notice. such a result exits 0 with `is_error:
false`, and its text may echo the prompt, the role's answer template
included, which a gate would read as claims. so a result that printed
`num_turns: 0` and counted no output token is the cli answering without the
model (`cli_provider.no_model_ran`, read before a carried-on call's turn
count is dropped): no text, not retried, the first line of what it printed in
the reason, and the step is not sent back. a cli that prints no `num_turns`
is read as before. the run stops on it as a tool fault. a `claude` call that
exits 0 and prints no result object (nothing, plain text, or a result cut
off before its end) is no answer either: the reason says so with the first
line it printed. a command other than `claude` is read as before, its stdout
the answer.

besides the text:

- `usage` - the tokens the provider counted. `usage.raw` is its block exactly
  as sent; beside it are the OpenTelemetry GenAI totals (`as_otel()` gives the
  `gen_ai.usage.*` names). their `input_tokens` INCLUDES cache reads and cache
  writes, which anthropic's own `input_tokens` does not, so the two differ by
  the cache. `cache_read_input_tokens` and `cache_creation_input_tokens` are
  parts of that total, not additions to it. `usage.requests` is how many
  requests the block sums: 1 from the api provider, None from `claude`, whose
  block covers every request its session made.
- `cost` - USD, as the provider stated it. `claude` reports `total_cost_usd`;
  the api provider reports none. it is kept beside the money the price table
  gives (`guardrails.md`), never in place of it.
- `session` - `claude`'s `session_id`, or for a step that carries its
  session on, the id its call wrote.
- `kept` - for a call made to be carried on, what its session used as a
  whole (`usage`, `models`, `cost`, as reported), which the next call's is
  taken from; None otherwise.
- `model` - the model that answered: the keys of `claude`'s `modelUsage`
  (comma-joined when more than one did), or the api response's `model`.
- `models` - when more than one model answered a `claude` call, the usage of
  each, from `modelUsage`, so each is priced at its own rates; None otherwise.
- `retryable` - whether going again can help, from the http status behind a
  failure (429, 5xx), a timeout, or a missing binary; None when unknown.
  the runner goes again only on True, asks once on False, and reads the
  failure's words only when it is None: words it does not know read as worth
  going again, and a message the provider's safeguards flagged
  (`safeguards flagged`) reads as not, since the same prompt is flagged again
  and each go is charged for all of it.
- `retry_after` - the seconds a 429 or 503 asked to be left before going
  again (its `Retry-After`), set by openai-chat only; None otherwise. the
  runner waits the longer of its own wait and the asked one, the asked one
  cut to 60s (`engine.LONGEST_WAIT`).
- `killed` - how many processes a cli call left running that were ended with
  it; None from a provider that starts none.
- `metered` - where the usage of a go `claude` never answered for came from;
  None for every go that answered. a call that timed out printed nothing, so
  its session's transcript is read back: the file under the cli's projects
  folder started in the call's window whose first message is the prompt (no
  session id was printed to find it by). its requests are summed, one per
  message, and `metered` is `"transcript"`. with no such file the go is
  `"estimate"` and `guess` is the prompt's length in tokens, at four
  characters a token. a call that exited with an error and printed no result
  is read back the same way, and left unestimated when there is no
  transcript, because it most likely never reached a model.

any of these is None when the provider did not say. that is not zero: **fake**,
a command other than `claude`, and an error that came back without a usage
block all report nothing, and `reply.counted` is False for them. a `claude`
error that did report usage keeps it, because the attempt was still paid for.

## inline blocks: what remains of them

a step or flow may still write a provider block inline, which names no
credential and no endpoint: `{provider: cli, command: <program>}` for a
program of the operator's own (called as `<command> -p <prompt>`), and the
stub's scripted replies. such a step runs on no connector: it is handed the
run's environment as it is, the route preflight proves no route for it, and
its line says so. a block may not say `auth`, `endpoint`, `models` or any
other key that picks a credential or where it goes; those are a connector's.

## connectors

a connector is a named route to a model: an adapter (the wire the call is
made on), an endpoint, an auth (which credential, by kind, never its value),
a model per tier, and what the adapter can do. it is declared once, by the
operator,
and a step picks it by that name, beside the step's tier:

    steps:
      - role: planner
        prompt: planner.md
        provider: claude-sub
        tier: standard
      - role: worker
        prompt: worker.md
        provider: claude-api

three are built in and need no declaring:

    claude-sub   adapter: claude-cli, endpoint: {kind: anthropic}, auth: {kind: login}
    claude-api   adapter: claude-cli, endpoint: {kind: anthropic}, auth: {kind: key}
                 (reads the file AGENTWEFT_KEY_FILE names)
    stub         adapter: stub, auth: {kind: none}

every other connector is declared in THE OPERATOR'S connectors file, never in
a flow or in `project.yml`: the file `AGENTWEFT_CONNECTORS` names, else
`connectors.yml` in the operator's agentweft folder (`AGENTWEFT_HOME`, a full path;
else `$XDG_CONFIG_HOME/agentweft`, else `%APPDATA%\agentweft` on Windows, else
`~/.config/agentweft`). `agentweft init` writes it there when it is not there
yet, with the one connector a flow that names none runs on under `select:
default:` (`--yes` takes the built-in `claude-sub`, and the file is then
`version: 1` and that line). a file the operator writes may declare more:

    version: 1
    connectors:
      cheap:
        adapter: claude-cli
        endpoint: {kind: anthropic}
        auth: {kind: login}
        models:
          light:    {model: <a model id>}
          standard: {model: <a model id>, effort: medium}
      mine:
        adapter: claude-cli
        endpoint: {kind: anthropic}
        auth: {kind: key, file: ~/.config/agentweft/other-key}
        max_turns: 30
      local:
        adapter: anthropic-messages
        endpoint: {kind: local, base_url: http://127.0.0.1:8080}
        auth: {kind: none}
        models:
          standard: {model: <a model id>}
    select:
      default: cheap

the file is held to a JSON Schema shipped with agentweft (`python -m
agentweft.providers.schema` prints it) and read when a run starts; a file
that does not fit refuses the run, the file and every complaint named. the
adapters are `claude-cli` (the `claude` command), `anthropic-messages` (the
http api, the **api** provider above) and `stub`. `claude-cli` takes the
`anthropic` endpoint, a `gateway` (with a `base_url`) or `bedrock` (with a
`region`), and a `login`, `key` or `cloud-chain` auth; `anthropic-messages`
takes `anthropic`, `gateway` or `local` (with a `base_url`; the request goes
to `<base_url>/v1/messages`) and a `key` or `none` auth, never a login; the
stub goes nowhere and carries nothing. a key is handed as `x-api-key` (the
default) or, with `scheme: bearer`, as `Authorization: Bearer` (to `claude`
as `ANTHROPIC_AUTH_TOKEN`). a gateway on `claude-cli`:

    connectors:
      gw:
        adapter: claude-cli
        endpoint: {kind: gateway, base_url: https://gateway.example/anthropic}
        auth: {kind: key, scheme: bearer, file: ~/.config/agentweft/gw-token}
        models:
          strong: {model: <the gateway's model id>}

and Amazon Bedrock through the AWS credential chain, named by where the
login lives and never by a secret (`cloud: aws` is the one cloud built):

    connectors:
      work:
        adapter: claude-cli
        endpoint: {kind: bedrock, region: eu-west-1}
        auth: {kind: cloud-chain, cloud: aws, profile: dev}

where a credential may go is decided in one place (`providers/egress.py`),
asked once a call by every adapter: a `login` goes only to the adapter's own
first-party host (`api.anthropic.com`), and no key or kind widens that, so a
connector with a login on any endpoint but `{kind: anthropic}` is refused
when the file is read, a `base_url` naming that host included; a login, key
or cloud chain is handed to `claude` only, never to another `command:`. a
`base_url` holding a backslash, a space or a control character names no host
and is refused. a `key` goes only to the host and port of the connector that
declares it (`https://h` and `https://h:443` are one place, `https://h:8443`
another), and over plain `http` only to a loopback host (`localhost`,
`127.0.0.0/8`, `::1`): a key connector whose `base_url` is `http` to any
other host is refused when the file is read; a
`cloud-chain` only to its cloud's endpoint for the declared region
(`bedrock-runtime.<region>.amazonaws.com`); `none` carries nothing. an http
call never follows a redirect with the credential on it. `models` maps the tier words `light`,
`standard`, `strong` and `frontier` to a model id and, if you like, an
effort. a step that asks a tier its connector does not map is refused, never
sent to another; a model a step names by id wins over the map. `claude-sub`
and `claude-api` map all four from the shipped tier table
(`agentweft/providers/tiers.yaml`, full model ids); `models` set on a
built-in's name overrides that table tier by tier, and the tiers it leaves out
still come from the table. a step that asks no tier is handed no map and runs
on the cli's own default. on an `anthropic-messages` connector, which has no
model of its own, such a step takes the `standard` rung instead; the retro,
on any connector whose ladder lacks its default tier, takes the strongest
rung the ladder maps, said on the run's table, as a warning by `agentweft
doctor` and in one line of the run's head. a call there left with no model
(no `standard` mapped, or no rung at all for the retro) is refused before any
call, naming the step and the rung to map. on a
built-in's name the operator's file may set only
`models`, `binary`, `takeover` and `cache`.

`cache: 5m | 1h` on a `claude-cli` or `anthropic-messages` connector is how
long the prompt cache of its calls is asked to live, where neither the step
nor the flow says; unsaid, each run chooses per call ("the prompt cache",
below). any other word, and the key on an adapter that asks for no lifetime,
refuses the file. a provider block written inline refuses any other word too,
whichever provider it names.

`models` is a LADDER, cheapest first, of as many rungs as you like; the
mapping keyed by tier above is its short form, one rung per tier. each rung
has a name and a model, and may carry an effort, the efforts its model takes,
and one tier mark; a tier reaches the rung that carries its mark, and an
unmarked rung is never what a tier asks for:

    models:
      - {name: small,    model: <id>, effort: low,    tier: light}
      - {name: mid,      model: <id>, effort: medium, tier: standard}
      - {name: mid-deep, model: <id>, effort: high}
      - {name: big,      model: <id>, effort: high,   tier: strong,
         efforts: [low, medium, high, xhigh, max]}
      - {name: top,      model: <id>, effort: medium, tier: frontier}

the file is refused when two rungs share a name, a mark sits on two rungs,
the marks are out of order (light, standard, strong, frontier, cheapest
first), or a rung's effort is not one of its `efforts`.

`takeover: auto | ask | never` (the default `ask`) on a connector says
whether a run may move a step onto it by itself, after the operator's answer, or only
when it was chosen at the start.

`select:` names who serves a step, each value one connector or an ordered
list (the first serves, the rest stand by):

    select:
      default: [claude-sub, claude-api]
      tiers: {light: cheap}
      roles: {reviewer: claude-api}
      flows:
        code-review: {default: mine, roles: {reviewer: claude-sub}}

the most specific rule wins, in this order: the flow and the role, the flow
and the tier, the flow's default, the role, the tier, the default. a rule
naming a connector the operator's file and the built-ins lack, or one name
twice, is refused. who serves a step, highest first: the run's
`--connector-for role=<name>`, then `--connector <name>`, then the operator's
rules other than `default`, then a connector the step or the flow names (by
name, or as the `provider:` of an inline block, whose other keys go over the
connector's), then the operator's `select: default` (the first, when it is a
list), then `AGENTWEFT_PROVIDER` in the operator's environment (the table says
`environment`); with none of them the built-in `claude-sub` serves it (the
table says `built-in default`). a step runs under `inherit` (below) only
when its inline block, or `AGENTWEFT_PROVIDER`, names a provider and no
connector. the calls the runner makes itself (the retro, a lead's consult)
are served by the run's connector: `--connector`, the flow's, the
operator's default, or the built-in one.

every call of a run is resolved ONCE, before the first call and at $0: the
connector and the ones standing by, adapter, host and auth kind, tier, model
id, effort and the effort a send-back raises it to, its rates in the price
table (or `unpriced`) and how its cost is known, and where the connector, the
tier, the model, the effort and the auth came from. one function decides each
call's route, and the provider each call runs on is made from the same route,
so the table says what runs. the whole table is checked first, and one refusal lists
every call that fails: a connector no file declares, a provider an inline
block names that there is not, a tier its connector's
ladder does not mark, an effort the rung's model does not take, a
model or effort name in the environment of a connector step. every run
prints the table and writes it to
`runs/<id>/selection.json` (`"v": 1`, each entry keyed by the step id
`steps.jsonl` uses, with the digest of the connectors file). a resume keeps the run's
`--connector` and `--connector-for`, and refuses a different one; a
connectors file whose digest changed since the run started needs `--force`,
as an edited flow does.

    python run.py show code-review --resolved --connector claude-api --tier-for reviewer=strong

prints the same table and starts nothing.

when a step's connector fails for a reason that is the route's (an outage,
a credential that no longer holds, a route error past the retries), the next
connector standing by may take it, at the same tier: `takeover: never` does
not move, `ask` asks a typed question (kind `takeover`, options `move`,
`wait`, `stop`, one recommended: `move` when the model id is the same, `wait`
when it is not), `auto` onto the same model id is observed for now (it says
`would_move` and asks as `ask` does), and `auto` onto another model asks. a
connector outside the step's set is never moved to, and a refusal, a blocked
reply, a failed gate or a send-back never moves anything. the decision and
its question are built (`runner/selection.py`). a step that hits an outage
at its start reads the decision, observing: its step line keeps it as
`takeover` (`{"cause", "decision", "to", "why", "observing"}`, an `ask`
marked `would_ask`), the console says it, and the run parks for the limit
as before; the question is not asked and the move is not made yet.

a flow or `project.yml` that declares `connectors:` is refused at load: where
a credential comes from and where it goes is the operator's to say, and
`project.yml` is the repo's file, which a clone ships and a step can write for
the next run. an old spelling in the operator's file is refused with the new
one named:
`provider: cli` (`adapter: claude-cli`; `api` is `anthropic-messages`, `fake`
is `stub`), `auth: subscription` (`auth: {kind: login}`), `auth: api-key` and
`key_file:` (`auth: {kind: key, file: <full path>}`), `auth: inherit`
(removed: every connector declares its credential). an inline block
(`provider: {provider: cli, ...}`) may name no `auth`, `key_file` or
`endpoint`: a credential is declared only on a connector.

the key file of a connector with `auth: {kind: key}` is the auth's `file`,
said in the operator's connectors file, else the file `AGENTWEFT_KEY_FILE`
names: set it in the operator's shell, or in `settings.env` in the operator's
agentweft folder (`agentweft init` writes it, every line commented out). a
`.env` inside the place is the project's file, so a key file named there
refuses the run before any process starts, with that `.env` named
(`quickstart.md`).

a credential goes to the `claude` cli and to the **api** provider's own
request, and to no other command. a connector names no `command`: a
`claude-cli` connector starts `claude`, or the file its `binary:` names (a
full path, or one starting with `~`; the operator's file may set it on a built-in's
name too):

    connectors:
      claude-sub:
        binary: ~/.local/bin/claude.exe

every start of the program (the model call, `--version`, `claude auth
status`) starts one file, found once per step and resolved
(`providers/launcher.py`): the connector's `binary:`; a `command:` written as
a path (relative to the place); else the first folder on `PATH` holding an
executable of the name, in `PATH` order, where on Windows a `.cmd` or `.bat`
shim counts only when no folder holds a `claude.exe`, and a `.ps1` script is
never started (the step is refused, the fix named). nothing found refuses the
step before any call (`claude is not on PATH`). the file found is the one the
credential rules judge: a connector with `login` or `key` whose file lies
inside the place (`node_modules/.bin/claude.exe`) or in agentweft's runs
folder (a run's `tmp` is the steps' scratch, and it outlives the run) is
refused before its call, since a step could have written it, and its step
line names the file as `command_path` (`journal.md`), so a `PATH` that moved
shows. a `binary:` on an `anthropic-messages` or stub connector, or one that
is not a full path, refuses the file; an inline block names its program with
`command:` and takes no `binary:`.

every argument a step built reaches the program as it was built, and so does
the prompt on stdin. an executable is started directly with its argument
list, which holds that for any argument. Windows runs a `.cmd` or `.bat` shim
through cmd, which expands `%VAR%` and splits a line on `&`, `|`, `<`, `>`
and line breaks, so a shim is started only for a call whose every argument
is made of letters, digits, spaces and ``_ . , : ; / \ = + @ * ( ) [ ] { } #
$ ~ ' ` ? -``: the classes a round trip through a shim forwarding `%*`
brought back unchanged (the Windows tests run that round trip; a double
quote came back too, but it turns cmd's quoting over for the arguments after
it). on a shim the `--settings` json goes in a file of its own for that call
(`--settings` takes a file or a json string), deleted when the call ends. a
call holding anything else (a percent sign, an ampersand, a double quote, a
character outside ASCII in a path) is refused before it starts, with the
argument's class and the fix: `binary:` on the connector, set to the
executable (the native install's `claude.exe`), or that install.

every `claude` step loads the operator's own settings only, never the place's
(below, "a grant reaches the cli"). a step on a connector gets its route from
the connector and from nothing else: every `ANTHROPIC_*BASE_URL` name the
operator's shell
holds is taken out of its process, the connector's own is put in
(`https://api.anthropic.com` for the `anthropic` endpoint, the `base_url` of
a gateway; for bedrock `CLAUDE_CODE_USE_BEDROCK=1`, `AWS_REGION` and the
auth's `AWS_PROFILE`), and the same names are stated again in the
`--settings` the step is started with, whether it acts, looks or has no
grant, since the command line ranks above every settings file but the
operator's organisation's managed ones and a step that acts loads the
operator's own settings file's `env` block over its environment. so a base URL
in the operator's shell or settings file reaches no connector's step. under
`inherit` nothing is pinned: a key exported in the operator's shell reaches
the step as it always did, and the operator's own settings decide where it
goes.

`auth` decides the credential the step's process is handed, and no other:

- `login`: `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN` are taken
  out, and with them the switches the cli would log in with ahead of its
  login (`CLAUDE_CODE_USE_BEDROCK`, `_MANTLE`, `_ANTHROPIC_AWS`, `_VERTEX`,
  `_ANTHROPIC_GOOGLE_CLOUD`, `_FOUNDRY`, the gateway mode's `_GATEWAY` with
  its `CLAUDE_CODE_GATEWAY_TOKEN` and `_FILE_DESCRIPTOR`, `ANTHROPIC_PROFILE`
  and the federation pair), every cloud route's names (below, "what the
  command's process holds") and the cloud keys (`AWS_ACCESS_KEY_ID`,
  `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`, `AWS_BEARER_TOKEN_BEDROCK`,
  `AZURE_CLIENT_SECRET`, `AZURE_CLIENT_CERTIFICATE_PASSWORD`), so `claude`
  falls to its own subscription login (`CLAUDE_CODE_OAUTH_TOKEN` stays: it
  is that login). a step that acts loads the operator's own settings file,
  whose `env` block the cli writes over the environment it was started with,
  so every one of those switches is also set to `""` in the `--settings` the
  step is started with, which sits above that settings file: the cli reads an
  empty switch as off, so a route the operator's file switches on is off for
  the step.
- `key`: the same names and both login tokens
  (`CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_CODE_OAUTH_REFRESH_TOKEN`) are taken
  out, and `ANTHROPIC_API_KEY` is the key read from the key file when the call
  starts, never before, never on the command line, never written into the
  run's files. a call made outside a run gets
  `CLAUDE_CODE_PROMPT_CACHE_TTL` from its connector's `cache:`, else from the
  operator's environment when that sets the name to `5m` or `1h`, else `1h`,
  written over any other value there; a run's call gets
  the one the run chose, as on every other auth ("the prompt cache", below).
  the name is checked against the
  cli's env-vars reference (it needs 2.1.242 or later; a
  `FORCE_PROMPT_CACHING_5M` listed in `AGENTWEFT_PROVIDER_ENV` overrides it).
- `key` with `scheme: bearer`: as `key`, with the key handed as
  `ANTHROPIC_AUTH_TOKEN` and no `ANTHROPIC_API_KEY`.
- `cloud-chain`: as `login` takes the names out, both login tokens with
  them, and puts in only the route the connector names: the cloud switch, the
  region and the profile. a cloud key in the operator's shell is never handed; the
  chain finds the login where the profile says it lives.
- `none`: nothing is carried (the stub, or an `anthropic-messages` connector
  to a local server).
- `inherit`, which no one writes: a step on no connector (an inline block
  naming a provider and no connector) gets the
  credentials the run holds, under "what the command's process holds", and
  the subprocess scrub only on a cloud route or a name the operator lists for
  every step.

which `claude` steps are started with `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1`:

- a step on a connector (a built-in or one in the operator's connectors file); when the
  run's own environment already sets the name, its value is kept.
- a step whose `auth` is `key` always gets `1`.
- any other step on a cloud route that is switched on (in the operator's
  environment or settings file's `env` block), or run while `AGENTWEFT_PROVIDER_ENV`
  lists a name: the route's names and a listed key reach `claude` ("what the
  command's process holds"), and the scrub keeps the keys among them out of
  the commands the model runs. a value the run's environment sets is kept, so
  `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=0` turns it off.
- a provider block written inline that names no connector gets nothing
  otherwise: it runs as it did before connectors.

the cli then takes credentials out of the environment of the shell commands,
hooks and stdio MCP servers it starts, so a key the step was handed, or one
exported in the operator's shell, does not reach a command the model runs; the cli
keeps it for its own calls. the cli knows a credential by its name or the
shape of its value, takes `CLAUDE_CONFIG_DIR` out too, and leaves
`GITHUB_TOKEN`, `GH_TOKEN`, the proxy names and `GIT_CONFIG_*` in place (its
env-vars reference, "What the subprocess environment scrub removes"). of a
cloud route's names, the cli's own lists (read in the cli this was checked
against; its reference names only examples) take out the cloud keys and the
names that point at a login file (`GOOGLE_APPLICATION_CREDENTIALS`,
`AWS_CONFIG_FILE`, `AWS_SHARED_CREDENTIALS_FILE`, `CLOUDSDK_CONFIG`,
`AZURE_CONFIG_DIR`, `AZURE_FEDERATED_TOKEN_FILE`,
`AZURE_CLIENT_CERTIFICATE_PATH`), and leave a profile, a region and a tenant
or client id, so the model's shell can still name the profile the cli uses.
on linux the scrub also runs the shell's commands in a process namespace of
their own, where `ps` and `kill` do not see the host's processes. so
`claude-sub` and an inline block with the same settings do not give the
model's shell the same environment: under the connector a test that reads a
`DATABASE_URL` with a password, an `NPM_TOKEN`, or a nested `claude` that
needs `CLAUDE_CONFIG_DIR` loses it. the inline block is left without the
scrub on purpose: it is how a step whose tests need those variables keeps
them (a name the block's `env:` lists turns no scrub on), and an inline
block that carries a key, a cloud route or a name you list for every step
still gets the scrub.

the key file is a full path (or starts with `~`) outside the place, so that no
run commits it, a step quotes it from the tree or a gate's command finds it
there: a key file inside the place is refused. outside is not unreadable: a
step's read tools are not fenced to the place, which is why the key is also
redacted wherever it shows up (below). a step
whose key file is missing or empty is refused before its call, with the
path in the reason, and the run stops there; nothing falls back to another
login. an `anthropic-messages` connector takes `auth: {kind: key}` the same
way, reading the file instead of `API_KEY`, and posts to its own endpoint,
never to `API_URL`; it has no login. the stub has no login, so its auth is
`none`.

two connectors in one run never see each other's credential: the key is read
from its file into the one call's environment and is never put in the
runner's own, and a `login` step strips any key the run was started with.

every step's line in `steps.jsonl` says its `connector` and `auth`, and a
step on a `claude` connector the cli's own `authMethod`, read once per
connector a run (`journal.md`); the run's spend line and `python run.py
spend` split the calls the same way, so the record says which credential
paid for each step.

the `authMethod` is also checked against the connector's `auth` before the
step's first call, and a step whose cli would log in another way is refused,
with both named:

- `login` runs only on `claude.ai` (the `/login` subscription), or on
  `oauth_token` while the step's environment holds `CLAUDE_CODE_OAUTH_TOKEN`
  (a `claude setup-token` subscription token). anything else is refused:
  `api_key` (a key in an `env` block of the operator's settings, or one saved
  by an earlier Console login), `api_key_helper` (an `apiKeyHelper`),
  `oauth_token` with no such token (a named or federation profile), or
  `third_party` (a cloud provider switch in the settings). the cli ranks
  each of those above its login, and none is an environment name the strip
  can reach.
- `key` runs only on `api_key`; `claude.ai`, `oauth_token` or
  `api_key_helper` there means the key never reached the cli. with `scheme:
  bearer` it runs only on `oauth_token`, which is what the cli prints for an
  `ANTHROPIC_AUTH_TOKEN` (read on 2.1.330); the step's process then holds
  that token and no login token, so the word cannot be the login's.
- `cloud-chain` runs only on `third_party` (read on 2.1.330 with
  `CLAUDE_CODE_USE_BEDROCK=1`; the cli also prints `apiProvider: bedrock`).
- the method is read with `claude auth status --json` started in the
  step's own process world, the route and the credential included, so what
  it prints is what that step would log in with.
- a status that could not be read (not logged in, not JSON, no
  `authMethod`) is refused too: nothing says which credential would pay.
- `inherit` and `none` are never refused, and nothing is checked for a
  command other than `claude`, which is handed no credential, or for an
  `anthropic-messages` connector, which sends the key file's key itself.

the values are the ones the cli prints today (2.1.323: `claude.ai`,
`api_key`, `api_key_helper`, `oauth_token`, `third_party`, `none`); a value
a later cli adds is refused until this list names it.

### OpenAI-compatible servers and Codex

two adapters reach models outside the claude family, one on each side: an
http api (`openai-chat`) and a runner that edits files (`codex-cli`).

**openai-chat** takes endpoint kind `openai` (OpenAI's own door,
`https://api.openai.com/v1`, no `base_url`), `gateway` or `local` (with a
`base_url` that ends where the wire's paths start; the request goes to
`<base_url>/chat/completions`), and auth `key` or `none`, never a login. a key
goes as `Authorization: Bearer` (the default, `scheme: bearer`) or, with
`scheme: api-key`, in Azure's `api-key` header; `x-api-key` is refused at
load. it goes only to its own connector's host and port, and over plain
`http` only to a loopback host, like every key:

    connectors:
      openai:
        adapter: openai-chat
        endpoint: {kind: openai}
        auth: {kind: key, file: ~/.config/agentweft/openai-key}
        models:
          standard: {model: <an OpenAI model id>}
          strong:   {model: <an OpenAI model id>, effort: high}
      openrouter:
        adapter: openai-chat
        endpoint: {kind: gateway, base_url: https://openrouter.ai/api/v1}
        auth: {kind: key, file: ~/.config/agentweft/openrouter-key}
        models:
          standard: {model: <a vendor/model id OpenRouter lists>}
      azure:
        adapter: openai-chat
        endpoint: {kind: gateway, base_url: https://<resource>.openai.azure.com/openai/v1}
        auth: {kind: key, scheme: api-key, file: ~/.config/agentweft/azure-key}
        models:
          standard: {model: <the deployment name>}
      ollama:
        adapter: openai-chat
        endpoint: {kind: local, base_url: http://localhost:11434/v1}
        auth: {kind: none}
        models:
          standard: {model: <a model the server has pulled>}
      vllm:
        adapter: openai-chat
        endpoint: {kind: local, base_url: http://localhost:8000/v1}
        auth: {kind: none}
        models:
          standard: {model: <the model the server serves>}

Azure is reached through its v1 door (`/openai/v1`, no `api-version`); the
older door with a deployment in the path and a dated `api-version` is not
built. what each call carries and what comes back:

- the model is the connector's map. for OpenAI itself `agentweft init`
  writes the ladder the adapter declares (`default_models`: light
  `gpt-6-luna`, standard `gpt-6.2-sol`, strong `gpt-6.3-astra`, from OpenAI's
  models page; no frontier rung, as OpenAI lists nothing above its flagship,
  so a frontier ask runs on strong and says so); every other server maps its
  own (`agentweft doctor` says a tier a connector lacks). the three ids are
  OpenAI's published model ids as read on 2026-12-12 at
  https://developers.openai.com/api/docs/models, and their prices are the
  ones the shipped table copied from https://developers.openai.com/api/docs/pricing
  that day; neither was checked by a live call.
- an effort reaches the wire as `reasoning_effort` with the step's own word
  (`low` to `max`, the levels OpenAI's reference lists). a model that takes
  none answers with an error, which is the step's error; a server that
  ignores the field is not caught from here.
- no token cap is sent unless the connector sets `max_tokens` or the step is
  terse: a model's own limit may be below any figure chosen here. the cap
  goes as `max_completion_tokens`.
- `finish_reason: length` is cut, `content_filter` and a message's `refusal`
  are refused, never an answer. a reply that asks for a tool
  (`tool_calls`) is no answer: this adapter sends no tools, images or
  streaming, and a step that needs tools runs on a runner adapter.
- usage: the wire's `prompt_tokens` holds its cached reads and its cache
  writes (`cached_tokens`, `cache_write_tokens`), so each is counted apart
  inside the input total, the writes on the 30-minute lifetime unless the
  wire splits them; `reasoning_tokens` are the reasoning output. the block as
  sent is kept under `usage.raw.wire`.
- cost: none is reported. the shipped price table holds OpenAI's list prices
  for gpt-6.3-astra, gpt-6.2-sol, gpt-6.1-terra and gpt-6-luna
  (`guardrails.md`, "what it cost in money"), their dated snapshots priced
  as the listed id; a call answered by any other id runs unpriced and says
  so, never as free.
- the answering `model` is judged against the one asked: a dated snapshot of
  it (`<id>-2026-01-02`) is the same model, any other is a route.
- a 429 whose error is a billing one (`insufficient_quota`, or the codes
  `credit_balance_exhausted` and the spend and usage limits OpenAI's error
  guide lists) parks the run as a provider outage; a plain rate limit is worth
  going again, after the longer of the runner's own wait (2s, then 4s) and
  what the server's `Retry-After` asks (in seconds or as an HTTP date, never
  more than 60s).
- a step that carries its session on is sent its earlier turns, kept in the
  process's memory, as on anthropic-messages.

**codex-cli** starts the `codex` program (`binary:` names its file, as on
claude-cli) once a call:

    codex exec --json --skip-git-repo-check --ephemeral --ignore-user-config
      --sandbox <mode> -c approval_policy=never -c web_search=<mode>
      -c analytics.enabled=false [--model <id>]
      [-c model_reasoning_effort=<level>] [--oss --local-provider ollama] -

with the prompt on stdin (`-`). it takes endpoint kind `openai` with auth
`login` (Codex's own ChatGPT sign-in, `codex login`) or `key`, and kind
`local` with auth `none` (an Ollama server, through Codex's own local route):

    connectors:
      codex:
        adapter: codex-cli
        endpoint: {kind: openai}
        auth: {kind: login}
        models:
          standard: {model: <a model id Codex takes>}
      codex-key:
        adapter: codex-cli
        endpoint: {kind: openai}
        auth: {kind: key, file: ~/.config/agentweft/openai-key}
      codex-local:
        adapter: codex-cli
        endpoint: {kind: local, base_url: http://localhost:11434/v1}
        auth: {kind: none}
        models:
          standard: {model: <a model the Ollama server has>}

- **the route.** no `config.toml` of the operator's is loaded
  (`--ignore-user-config`), so nothing there moves a call or adds a server;
  a repository's own `.codex/config.toml` may not name a base url or a
  provider (Codex refuses those keys from a project's file). a `login` keeps
  the operator's `CODEX_HOME` and is handed no key; it runs only when `codex
  login status` says `Logged in using ChatGPT`, and its calls go to
  chatgpt.com. a `key` is handed as `CODEX_API_KEY`, which `codex exec` ranks
  above any stored login, with `CODEX_HOME` set to a folder of its own; its
  calls go to api.openai.com. `local` sets `CODEX_OSS_BASE_URL` to the
  `base_url`. Codex's own analytics are off on every route (left on, they
  post to ab.chatgpt.com, `local` included). `OPENAI_API_KEY`,
  `OPENAI_BASE_URL` and the other names Codex reads a credential or a route
  from are taken out of every step's process.
- **the grant.** Codex's fences are its sandbox and its web search, and it
  always has a shell: a step that may write (`write` or `edit`) runs in
  `workspace-write` and must be granted `shell` too, or it is refused before
  any call; every other grant runs `read-only`, where a command can read and
  cannot write. `browser` turns web search on (`live`), else it is off.
  a step with no grant runs `workspace-write` with web search on. approvals
  are off: `codex exec` rejects every request for one anyway, and the
  command's failure goes back to the model.
- **what comes back.** the last `agent_message` of the turn is the answer;
  `turn.completed`'s usage is read with the cached input inside the input
  total. `turn.failed` is an error with Codex's words, and an account limit
  in them (a usage limit, no credits left, a spend cap, an exceeded quota)
  parks the run as an outage, with the time Codex says it resets. a reply
  the server's content filter stopped (`reason: content_filter`) is final:
  the same input is stopped again, so the run does not go again. an
  `error` event with no `turn.failed` is Codex retrying: it is the error
  only when no turn completes after it. Codex retries inside one call
  before agentweft sees a failure (up to five reconnects of a stream and
  four retries of a request, its defaults), and these cannot be turned
  off from the command line: the keys exist only per provider under
  `model_providers`, and Codex refuses them on its built-in `openai` and
  `ollama` providers. output with no completed turn is
  never an answer; its error names the first line Codex wrote to stderr
  that is not a `WARNING`.
- **not reported.** Codex's events name no answering model, so none is
  claimed (`served_model: none`); a reroute Codex announces (`model
  rerouted: a -> b`) is said as the provider's own switch. no cost is
  reported: a call is priced by the model id it asked for when the price
  table lists it, and runs unpriced when it asked for none or its usage
  holds cache writes. no refusal is told apart from an answer: Codex drops
  a refusal, so the turn completes with no message.
- **not built yet.** sessions (`codex exec resume` and `fork` exist; a step
  on codex-cli starts fresh and keeps none, `--ephemeral`), a turn or token
  cap (`max_turns` and `max_tokens` are refused at load), a gateway endpoint.
- **the local route pulls.** on `local`, Codex first reads `/v1/models`,
  `/api/version` (it refuses an Ollama older than 0.13.4) and `/api/tags`
  at the server, then sends the step to the Responses API there (`POST
  /v1/responses`, streamed, no auth header). a model the server lacks is
  pulled (`POST /api/pull`) before the step's first token. a step that
  asks for no model refuses the run before its first step, since Codex
  would ask for its local default, `gpt-oss:20b`, and pull it: map a model
  under `models:` on the connector, or ask for a tier or `--model-for`.
- **no version floor** is held: a `codex` that lacks a flag or a config key a
  step carries refuses the call itself, so the step fails, never runs
  unfenced. the flags, the events and the `local` route were checked
  against codex 0.177.4 (npm `@openai/codex`) with a local stub standing in
  for the server; the `openai` routes were not. the words `codex login
  status` prints were checked against Codex's source at that version, not
  against a real login.

### on an api key

three more things hold whichever connector a step runs on, and matter most
on an api key:

- a gate's command, the run of the start tests and the sign-off's git start
  without any `ANTHROPIC_` name, either login token or `API_KEY`
  (`gates.md`), so a test the model wrote never sees the key its step was
  handed.
- a spent balance (`Credit balance is too low`) or a spend limit the
  account set parks the run as a provider outage, resumable with
  `--resume` once the balance is topped up, never a failed step
  (`journal.md`, "why a run stopped").
- an `sk-ant-` key in an answer, an error or a gate's output is made
  `sk-ant-REDACTED` before the run reads it, and in every recording and
  record file (`journal.md`, "what gets written"); so is the exact value a
  key file handed in this process, whatever its shape (a gateway's bearer
  token, a proxy's key), one that line breaks cut in pieces too. a key file holding fewer than 20 characters is
  refused before the step's call: every key shape known here is far longer,
  and a value that short is a word often enough that redacting it would blank
  it out of every later line of the process, while leaving it unredacted
  would write a secret into the record.

the prompt cache: writing a context to it for five minutes costs 1.25 times
the input price, for an hour twice, and a context read again after its cache
lapsed is written again whole. a cache lives from the start of the request
that last wrote or read it. left alone the cli asks for the hour on a
subscription and for five minutes on an api key, whatever the step; a run
chooses the lifetime per call instead (`runner/cachelife.py`), from what is
known when the call is made, the first of these that holds:

| what holds | lifetime |
|---|---|
| the step, else the flow, else the connector says `cache:` | what it says |
| the operator's environment sets `CLAUDE_CODE_PROMPT_CACHE_TTL` to `5m` or `1h`, for a call of the cli | what it says; the run says so once as it starts |
| the step waits on a slow command inside its own go (below) | `1h` |
| the run is started with `--keep-warm`, and the call's session is carried on | `1h` |
| anything else | `5m` |

a step waits on a slow command when a `command`, `project` or `red-test` gate
of its own took over five minutes and under an hour in this run. until the
run has timed that gate, the `timeout` the flow gives it speaks: any over 300,
an hour or more included, since a timeout is a ceiling and the command may
still come back within the hour. a `suite_timeout:` or `timeout:` from the
project's own `tests:` says nothing here until the gate is timed. a command timed at an hour or more outlives
the hour's cache too, so the step gets `5m` and the reason says that. a step
runs no command itself, so never waits on one, on a provider with no program
of its own (the **api**), without a shell in its `tools`, or with a timeout of
300 or less. a run carried on in a new process times its gates afresh.

an hour pays only for a session read again five to sixty minutes later in more
than about six goes of ten. over 83 kept runs of `build-feature` and
`fix-with-test` (262 goes) 23 goes were. the nearest was the first go of
`build-feature`'s test writer, sent the case a reviewer found missing: 14 of
23 came back that late, which would save under two cents a run, so it gets no
rule of its own. a step its own gate sent back was back within about two
minutes. at five minutes those runs would have written $34 to the cache in place of $54,
and about $4 of it again after a lapse. they were short runs, with a test
suite of seconds and no wait for the operator inside one; the sessions were not
yet carried on then, so the waits are the ones a carried-on go would have had. a
stopped run the operator carries on hours later writes its context again under
either lifetime.

the cli is handed the choice as `CLAUDE_CODE_PROMPT_CACHE_TTL`, on a login and
on a key alike, and its subagents get five minutes
(`CLAUDE_CODE_SUBAGENT_PROMPT_CACHE_TTL=5m`) unless the operator's environment
sets that name. an `env` block in the operator's own cli
settings file still goes over both. the **api** provider marks a carried-on
step's prompt with the lifetime itself (above). a provider with no such cache
is asked for none, and nothing is said of it. the run's `manifest.json` keeps
each call's choice and why, by step (`cache`).

### what is not supported yet

- shipped tiers for other families. OpenAI's models are reached through
  `openai-chat` and `codex-cli` (above), and their connectors map their own
  models (`agentweft init` writes OpenAI's ladder): the shipped tier table
  holds the claude family only; the price table holds OpenAI's four list
  prices above too.
  each adapter declares its capabilities (`edits_files`, `grants`,
  `sessions`, `effort`, `usage`, `cost`, `served_model`), and a step is not
  yet checked against them before it runs.
- taking a key helper out. `login` takes the key and token
  variables out of the environment, but an `apiKeyHelper`, an `env` block in
  the operator's own settings file (which every step but one that only looks
  loads, `--setting-sources user`), a saved Console key or a profile still ranks
  above the subscription login in the cli; such a step is refused before its
  call (above), never run on it.
- a key's shape. any text of 20 characters or more in the key file is
  handed over as the key; the cli says if it is wrong. the redaction knows
  the `sk-ant-` shape and the values this process handed; a key exported in
  the operator's shell under `inherit` is redacted only when it has the `sk-ant-`
  shape.
- which key paid. `auth_method: api_key` says the cli used an api key, not
  which one: an `env` block setting `ANTHROPIC_API_KEY` in the operator's own settings
  file can replace the key the step was handed (the cli applies such a block
  over the environment it starts with), and the cli prints no key id. the
  step line's `claude-api:key` is the credential agentweft handed; the
  Console's usage page for the key is the truth of what paid.
- the gates take provider credentials out by name: a key copied into a
  variable of another name reaches them.
- a login kept outside the cli's config folder. a step on a route that takes
  no login (`key`, `cloud-chain`) starts the cli with `CLAUDE_CONFIG_DIR` set
  to a folder of its own, `child-home` in the folder of the run's first leg
  (a fresh temporary folder for a call made outside a run), so the login the
  cli saved on this machine (`.credentials.json` in its own folder) is not
  there to fall back to; a stored login found in that folder refuses the step.
  the runner reads that folder's session files back beside the operator's, and
  a session is carried on only inside the folder it was written in: a
  `continue:` from a login step into such a step, or out of one, starts
  fresh. whether the cli still finds a login it keeps in the system's
  keychain (macOS) when started in that folder was not seen here. what no
  program here can hold either: the cli's own internals, and a managed
  settings file of the operator's organisation, which ranks above the command
  line; the method check reads the result of both.

## tiers

naming a provider per step answers "who", and most of the time the question is
"how good does this one have to be". that is a tier:

    steps:
      - role: planner
        prompt: planner.md
        tier: standard
      - role: reviewer
        prompt: reviewer.md
        tier: strong

`light`, `standard`, `strong`, `frontier`, cheapest first, and the checker
refuses anything else - a version string in a flow file is exactly what a tier
exists to avoid. the old key `model:` and the old words `high`, `mid` and
`low` are refused on a step, in a flow's `tiers:` and in `project.yml`, each
with the one it became.

a step on a connector reads its tier from the connector's `models` ladder
("connectors" above) and from nothing else: a step's `tier`, a flow's
`tiers:` and a run's `--tier-for` ask the four words, a run's `--model-for`
with `high`, `mid` or `low` reads its `strong`, `standard` or `light`, and a
tier the ladder does not mark is refused, the connectors file named. it reads no model or effort from
the environment: with one of `MODEL` or `EFFORT` per tier (`MODEL_STRONG`,
`EFFORT_HIGH`, ...) set, names only agentweft ever wrote, the step is refused
before it starts, every such name listed with where it came from (the shell
or the place's `.env`) and the fix, unset it, so a value meant for it is
never dropped without a word. a bare `MODEL` or `EFFORT`, which other tools
set too, is no refusal: the run says once that no step on a connector reads
it.

a step on no connector (no `select: default`, no `provider: <name>`, no inline
block whose `provider:` names a connector, and no `AGENTWEFT_PROVIDER` naming
one) that asks a tier is refused: only a connector maps one. a `model` named
inside a `provider:` block wins over the tier, because naming one has already
answered the question the tier was asking, and the table names that model,
from `block`. such a step that asks no tier reads `MODEL` (and `EFFORT`)
from the operator's own environment, and the table names it, from
`environment`; the per-tier names (`MODEL_HIGH`, `MODEL_STRONG`, ...) are
read nowhere. a place's `.env` setting any of them is refused at load,
naming the connectors file's `models:` and the run flags as the fix.

the tier is a model choice, so it means something to **cli** when the command
is `claude`, which gets the resolved id as
`--model <id>` (no id anywhere, no flag: the cli's own default answers). any
other command is handed as it is, because which flag it takes for a model is
not ours to guess; **fake** answers from a file. those two carry the tier and
do not act on it. the **api** provider sends the id its connector maps, or
the `model` its block names, and reads none from the environment.

it is the same word the workflow layer's agents have always used in their
frontmatter (`docs/orchestrate.md`), and that is not a coincidence - it is
where the word came from.

## a model per role

a flow can give a tier to a role rather than to each step:

    tiers:
      reviewer: light

and a run can say which model each role uses without the flow being edited:

    python run.py code-review --force --task-file change.diff --tier-for reviewer=light --model-for worker=<model id>

`--tier-for` takes `light`, `standard`, `strong` or `frontier`, read from the
role's connector's ladder (an old word is refused with the new one named).
`--model-for` takes a model id, handed to the provider as typed - the flow
file still never holds an id - and refuses one of the four tier words, naming
`--tier-for`, and an old word (`high`, `mid`, `low`), naming the tier to give
`--tier-for` instead. either flag can be given more than once. a role the flow
does not have, a role given twice (across both flags too) or a role with no
value is refused before anything is asked, and the refusal lists the roles
there are. a role run at two steps gets the model at both, and a fanned-out
role at every task. `retro` is a role of every flow that runs the retro
(`--tier-for retro=strong`; `--effort-for retro=high` is the effort its call
is asked, as the table prints it). with no flag, a flow the shipped table
names (the shipped flows that run a retro, read by the flow's name) asks its
default, `frontier`, where the retro runs on a connector; any other flow, or
a retro on no connector, asks nothing and takes the provider's own model
(`flows.md`, "tier").

which one wins, highest first: the run's flags, the step's own `tier:`, the
flow's `tiers:`, then whatever the provider would have used anyway. a tier from
the run also wins over a `model` named inside a `provider:` block on a
connector; on none it is refused, the block's model dropped. a tier from the
step or the flow does not, as above. a resumed run keeps the models it
was started with and refuses a different `--model-for` or `--tier-for`. every step's line in
`steps.jsonl` says what was asked for, where, and whether the provider could
act on it (`docs/journal.md`). `python run.py step` takes `--model-for`,
`--effort-for`, `--connector` and `--connector-for` the same way, so one step
can be tried on another model, level or connector without a copy of the flow;
when a connector serves the step, it says on stderr which one and why (a step
on no connector prints nothing there).

## how hard the model thinks

a tier picks a model; it can also pick how hard that model thinks. the levels
are `low`, `medium`, `high`, `xhigh` and `max`, the words both the cli's
`--effort` and the api's `output_config.effort` take. on a connector a rung of
its ladder carries the level; on a step on no connector, the `effort` its
inline block names, else the operator's own `EFFORT`. a role or a step
can name its own level, in the same three places a model is named:

    python run.py code-review --force --task-file change.diff --effort-for reviewer=high

    efforts:
      reviewer: medium

    steps:
      - role: worker
        prompt: worker.md
        effort: low

highest first: `--effort-for`, the step's `effort:`, the flow's `efforts:`,
then the provider's own (its block or its connector's rung; on no connector
also `EFFORT`). a level that is
not one of the five is refused before anything is asked, and a resumed run
keeps the levels it was started with. `runs/<id>/efforts` is read the same
way on a resume: a level edited into it that is not one of the five is
refused, not handed to the cli.

nothing set anywhere is the default, and then nothing is sent: no `--effort`,
no `output_config`, and the provider's own default answers (on the cli that
is its own resolution - `CLAUDE_CODE_EFFORT_LEVEL`, its settings, then the
model's default, which is `medium` on the current Opus).

**a step sent back thinks harder.** every time the work goes back to a step -
a failed gate sending the step itself again, a verdict of `redo` sending it to
the step before, a step calling a test wrong sending it to the step that wrote
the test - that step's next go is asked one level above its previous one,
counted from its own base, and up to `xhigh` and no further. `max` is only
ever run when it is named. each step counts its own send-backs, so one step
going round twice never raises another, and the count is kept in the run's
`manifest.json`, so a step sent back and then stopped carries on one level up
after `--resume`. a step with no level set anywhere is
not raised: the provider's default is not a level this can count up from.
every line in `steps.jsonl` says which level that go was asked at, the base
it was raised from and how many send-backs raised it (`journal.md`).

`claude` gets the level as `--effort <level>` (checked against
`claude --help` and the cli reference for 2.1.296). the cli ranks its
`CLAUDE_CODE_EFFORT_LEVEL` beside `--effort` without saying which of the two
wins, so a call that names a level starts without that variable. a command
other than `claude` and **fake** carry the level and do not act on it.

the **api** provider sends `"output_config": {"effort": <level>}`. thinking is
spent inside `max_tokens`, so with no `max_tokens` in the provider block the
cap is 64000 at `high` and above and 32000 otherwise. it sends the
`anthropic-version` header with every request.

**a terse step answers under a quarter of that default cap**: 8000, or
16000 at `high` and above. the api sends it as `max_tokens`, unless the
provider block names a lower one. `claude` has no flag for it and gets
`CLAUDE_CODE_MAX_OUTPUT_TOKENS`, unless the run's environment already holds a
lower one; that variable caps every model turn of the step, tool calls
included, not only the last answer. a command other than `claude` and
**fake** get no cap, and the step's line says so (`journal.md`).

an answer cut off at its cap is not a whole answer, and neither is a model
declining to answer, though both come back with a 200: `stop_reason`
`max_tokens` or `refusal`, on the api's response and on `claude`'s json
result alike, fails the step with that reason, and keeps the usage the
attempt was paid for.

## a grant reaches the cli

a step's `tools` (`flows.md`) is handed to `claude` as the cli's own
permission flags, so the cli's permission layer holds the step to it. this
runner still sees no tool call; it passes config and records what it passed.

each grant word is the built-in tools that do what it says:

    read      Read, Glob
    grep      Grep
    write     Write
    edit      Edit, NotebookEdit
    shell     Bash, PowerShell
    browser   WebFetch, WebSearch

and a granted step is started with:

- `--tools <the tools>`, the fence: a tool it does not name is not there.
  `tools: []` is `--tools ""`, no tools at all.
- `--allowedTools <the same tools>`. under `dontAsk` anything that would
  prompt is denied, so a granted Bash or Edit has to be pre-approved to run at
  all. on its own this flag fences nothing; `--tools` does.
- `--permission-mode dontAsk`, always passed, because the mode a `-p` run
  starts in otherwise depends on the host. `AGENTWEFT_PERMISSION_MODE` (in the
  operator's `settings.env` or shell) names another of `claude`'s modes; any mode but
  `dontAsk` stops the denial above from covering what the grant left out.
- `--strict-mcp-config` and `--disallowedTools "mcp__*"`: `--tools` does not
  reach MCP tools, so the place's `.mcp.json` is not loaded and no MCP tool is
  left.
- `--disable-slash-commands`, no skills or commands.
- for a grant that only looks (no `write`, `edit` or `shell`), `--restricted`:
  the command and code running tools and WebFetch are gone unless `--tools`
  names them, the file tools stay inside the working directories, and no user,
  project or local settings file is read. so a model the operator's own
  settings file names (`model` in `~/.claude/settings.json`, or under
  `CLAUDE_CONFIG_DIR`) would not reach it, and it would run on the cli's
  default while every step that acts runs on that model: such a step is
  passed it as `--model`, unless the flow, the connector's map or (on no
  connector) `MODEL` named one already or
  `ANTHROPIC_MODEL` is set, which the cli reads itself. a cloud route that
  file switches on reaches it in the environment ("what the command's
  process holds").
- for a grant that acts, `--setting-sources user` (below).

a step that says it writes and names no `tools:` is granted what that needs
(`flows.md`, "what a step writes"): `writes: tests` and `writes: product`
get `read, grep, write, edit, shell`, `writes: spec` gets `read, grep, write,
edit`. so a working step runs under the fence and `dontAsk` on any host, a
new install whose cli denies writes in `-p` included.

a step with no grant gets none of the fence: one with no `tools:` that says
`writes: none` or nothing about what it writes. the host's own defaults
decide its tools and what it may write (for an operator whose settings say
`acceptEdits` and an allow list, those; for a new install, the cli's default,
which denies writes in `-p`). it is started with `--setting-sources user`
too.

### what a place may hand the cli

in `-p` the cli shows no trust dialog, and on a folder nobody trusted it
still runs the project's settings hooks, applies its `env` block, runs its
`apiKeyHelper` and other helper commands, a project skill's hooks, and
connects every server in its `.mcp.json` without asking (the cli's
permissions reference, "What runs before you trust a folder", whose first
remedy is this flag). a place is a folder a clone or a step wrote, never the
person, so every `claude` step, granted or not, loads only the user source:

- `--setting-sources user` on every step that acts or has no grant;
  `--restricted` on a step that only looks reads no settings file at all.
- what still loads: the operator's own settings file under `~/.claude` or
  `CLAUDE_CONFIG_DIR` (its hooks, `env`, `apiKeyHelper`, user-scope MCP
  servers, the operator's skills) and the operator's organisation's managed
  settings. those are the operator's.
- what never loads from the place: `.claude/settings.json`,
  `settings.local.json`, their hooks, `env` and helpers, `.mcp.json`, project
  skills, commands and subagents, and the instruction files the cli read
  from the project source.
- the instruction files come back as text: when the run starts, the place's
  root `CLAUDE.md`, `.claude/CLAUDE.md` and every `.md` under
  `.claude/rules/` are read once, in that order, each under its path, into
  `<run>/brief/place.md` beside the run's record, and every `claude` step in
  the run is passed it with `--append-system-prompt-file` (appended to the
  cli's own system prompt). a file that cannot be read is named there as
  `unreadable: <path>`, and the step still runs. a place with none of them
  passes no such flag.
- what a step wrote to one of those files after the start is not handed:
  the brief is the start's, and the briefing guard (`guardrails.md`) refuses
  a step whose model would start after one changed.
- an import line in one of them, `@<path>` alone on its line (a list bullet
  before it allowed), hands the file it names too, after those files and
  under its own path, once each. the path is read from the folder of the file
  that imports it, and an imported file's own import lines count, four hops
  at most. only a file of the place is imported: a path or a link that leads
  outside it, one that names no file and a fifth hop stay as written, and a
  line under that file says so, `(not imported, left as written: @<path> -
  <why>)`. nor is one that may hold a secret, judged by the name of the file
  the path opens, never by how it is spelt: a credential's name (`.env`,
  `.npmrc`, `.git-credentials`, a key, a cloud login's folder), anything
  under `.git/`, or a file with a token in it. in a git work tree a file git
  ignores or does not track is not handed either. the line then says `it may
  hold a secret` or `git does not track it` and nothing of the file. imports
  add 40000 characters in all, about 10k tokens (the three kinds above are
  never cut): the file that goes past it is cut at a line's end, one after it
  is not handed, and the same line says so. `- @alice` in a list, no path and
  nothing there by that name, gets no line. a `@` in backticks, in a code
  fence, an indented block or an html comment, or inside a sentence is text,
  and stays as it is.
- not handed, and not loaded either: an `AGENTS.md` no file above imports,
  `CLAUDE.local.md`, and a `CLAUDE.md` in a subfolder, which the cli loaded
  when a tool opened a file under it. a step may still Read any of them.

`--settings '{"disableAllHooks":true}'` is not passed on purpose: it would
turn off a hook the run hands over itself. the opposite is: whenever the run
hands a step a hook, granted or not, its `--settings` carries
`"disableAllHooks": false`, and the command line sits above the user
settings file, so the operator's own settings cannot switch the run's hook off either.
managed settings sit above the command line, so `allowManagedHooksOnly` or a
managed `disableAllHooks` still can, and the run cannot tell. `--bare` is
not passed either: it authenticates only by API key.

the floor is `claude` 2.1.295, the first release in which `--tools` and
`--restricted` also apply to the built-in tools that register after launch;
below it the fence fails open. so a step with a grant asks `claude --version`
once and is refused before it starts, with the version in the reason, when the
cli is older or says something that is not a version. a step without a grant
that works in a place carries the run's hook, and is held to the same floor:
refused, with the version in the reason, when its version reads older; when
the version does not read, it runs, and its line says `shell_writes_denied:
null` with `shell_writes_unchecked: "not checked: cli version unread"`
rather than a count of 0 the run could not stand behind. a step without a
grant and no place carries no hook and is not held to it.

the step's line in `steps.jsonl` keeps the grant, every flag it became (the
command line minus the command; the prompt is on stdin) and the version
(`journal.md`).

### a shell step writes files with the write tool

a `shell` grant is Bash and PowerShell, and both can write any file. that is
where the turns go: a heredoc turns the `\n` escapes it carries into real
newlines, a `sed` that matches nothing changes nothing and says nothing, a
script run on Windows flips every line end in the file, and each costs the
step turns to notice and undo. the Write and Edit tools have none of those.

so a `claude` step granted `shell`, and one in a place granted nothing (it
has every tool, the shell among them), is also handed a PreToolUse hook on
Bash and PowerShell in its `--settings`, next to the attribution setting
below:

    {"hooks": {"PreToolUse": [{"matcher": "Bash|PowerShell",
      "hooks": [{"type": "command", "command": "<python>",
                 "args": ["-I", "<agentweft>/guardrails/shellwrite.py",
                          "runs/<run-id>/tool-denials.jsonl"]}]}]}}

`args` is the exec form: python is spawned with no shell between, so nothing
is quoted differently by platform, and `-I` keeps the script's own folder off
its import path. permission rules cannot do this job, since they match a
command by its prefix and "Bash, but not the Bash that writes" has none.

the hook reads the command and exits 2, which the cli takes as a refusal and
shows the model, for a redirect or a heredoc into a file (`/dev/null`, a
duplicated descriptor such as `2>&1` and the run's own `runs/<run-id>/tmp/`
excepted), `tee`, `cp`,
`mv` and `install`, `sed -i` and `perl -i`, `dd of=`, `truncate`, a
`python -c` or python heredoc that opens a file to write or calls
`write_text`, and PowerShell's `Set-Content`, `Add-Content`, `Out-File` and
`WriteAllText`. the reason names Write and Edit, and a step that cannot make
the change with them says so on a `NEEDS:` line. it reads each command a
`$(...)` or backquotes run as well, and the command a shell is handed by
`-c` or a heredoc (`bash -c '...'`, `sh <<EOF`). it reads quotes as the
shell does, so a `\"` inside double quotes, a `$'...'` or a quote inside a
substitution never turns a read into a refusal, a `<<` inside quotes or an
arithmetic `$((...))` opens no heredoc, an arithmetic `$((3 > 2))` writes
nothing while a command substituted inside one (`$(( $(>f) 1 ))`) is read
like any other, and operators written together (`;>`, `)>`) are read one by one.
a command `eval` builds and a script file a shell runs are not read. a call
it cannot read (a quote left open, input
that is not a call) and an error of its own are refused too: a check that
crashes and lets the call through is no check. it catches the shell's write
syntax and the programs whose job is writing, not every program that writes a
file on the way to something else.

the same hook refuses git that throws away or hides work in the place's tree,
since the runner's record of what a step changed would no longer hold:
`git stash` (but `stash list`, `stash show` and `stash create`), `git
restore`, `git reset`, `git clean` (but with `-n` or `--dry-run`), a `git
checkout` with `--`, `-f` or `-p` or naming a path that is there (`.`
included) or a pattern (a word that opens on `:` or holds `*`, `?` or `[`, so
`git checkout ':/words'`, a commit by its message, is refused too: name it by
its id), a `git switch` with `-f` or `--discard-changes`, and any git call
that sets an alias with `-c alias.<name>`. a checkout of a branch, `-b` /
`-B`, and a help page pass. it reads git's own options (`-C`, `-c`,
`--no-pager`, `--work-tree`, `--git-dir`, and GIT_WORK_TREE / GIT_DIR before
the call, the work tree winning over `-C`; with a git folder and no work tree
named, git works in the folder it runs in, so that counts as well), a command handed to a shell by
`-c` or a heredoc, and git started by `nice`, `timeout`, `stdbuf`, `ionice`,
`nohup`, `chrt`, `taskset`, PowerShell's `Start-Process`, `xargs`, `find
-exec` and `parallel` (the last three may hand a checkout paths it cannot
see, so any such checkout is refused). a `cd` before git is not followed, an
alias already in the place's git config is not read, and git run by `eval`,
`iex` or a script file is not read. the reason names the edit tool. git whose
work tree is outside the place passes; with no place named, every such call
is refused. the hook looks at the paths a command names, one on a network share
among them, before the command runs. on Windows a path that can be read more
than one way (Git Bash's `/d/x`, `/mnt/d/x`, `//?/D:/x`) is read each way, and
a git call is refused when any reading is in the place. a variable in a path
is not filled in, git run by an alias or a function of the shell is not seen,
and the place is not known by a network name of this machine or by a folder
Git Bash mounts.

a write into the system's temp folder is outside the place like any other
and is refused with a reason that names the run's own `runs/<run-id>/tmp/`
instead: `/tmp`, `$TMPDIR`, `$TEMP`, `$TMP`, `$env:TEMP` or the folder by its
path, compared by real paths so a temp dir reached through a link, as macos's
is, counts whichever way it is spelled. on Windows `/tmp` is read as Git
Bash reads it, the user's temp folder; elsewhere it is `/tmp`. a place that
is itself under the temp folder is read as the place first, so a write into
it by its temp path is a shell write into the place, refused as one. a step
that writes nothing and names no tools has every tool, the shell among them,
and gets the hook like any other step in a place.

each refusal is one json line in `runs/<run-id>/tool-denials.jsonl`, with the
session, the tool, the command and the part that writes; a call it could not
read has an empty part that writes and `unread` with the error's kind, and a
write into the temp folder has `outside: true` and its `path`, so the step's
why line names it as a write refused outside the place. the step's line in
`steps.jsonl` counts its own as `shell_writes_denied`, and counts as
`shell_trap_recoveries` the model's messages in its transcript that name one
of the three traps above (`journal.md`).

the same hook reads a call that writes nothing for a shell reader on a file of
the place: `cat`, `tac`, `nl`, `head`, `tail`, `less`, `more`, `sed`, `awk`,
`grep`, `egrep`, `fgrep`, `rg`, `findstr`, and PowerShell's `Get-Content` and
`Select-String`, in each command, a substitution, or a shell handed one by
`-c` or a heredoc, and a `cd` before it moves the folder its paths are read
from. on the PowerShell tool its own names count too (`cat`, `type`, `gc`,
`more`, `sls`), a backslash is a separator, and `Set-Location` / `sl` move
the folder. a reader a launcher runs (`timeout`, `nice`, `stdbuf`, ...) is
read as if run alone; the code `pwsh -Command`, `powershell -c` and
`cmd /c` run is read as PowerShell; an interpreter's inline code
(`python -c`, `node -e`, `ruby -e`, `perl -e`) that opens a file it spells
out reads that file; a `<` into any command reads its file; `rg` with no
file, unless a pipe feeds it, and `grep -r` with none read the folder they
run in. a reader handed files it does not show (`xargs`, `find -exec`,
`parallel`) or inline code that opens a file it does not spell out is
`unparsed`. counting and sorting commands (`wc`, `sort`, `cut`, `diff`,
`od`) are not read. each such command is matched whole against its shape: its options and
their values, its script or pattern (the first operand, unless `-e` or `-f`
names it), its files and a `<` into it. a reader whose file the check
cannot name (a variable, a substitution, a relative path after a `cd` it
cannot follow) is never a pass: it is a line with `unparsed: true`, let run
when observing and refused with `--deny-reads`. a file of the place is one inside the place (the
folder the call runs in when the hook is handed no `--place`), outside its
`.git` and the run's own `runs/<run-id>/tmp/`, that git tracks; a folder
that holds one counts for `grep`, `rg` and `Select-String`. a file git does
not track (a log it ignores, `decisions.md` or a test the run has just
written), a command's own output, `git show` / `git diff`, and a place git cannot read
(every file of it counts) are what the rule leaves to the shell. each such
call is one json line in `runs/<run-id>/shell-reads.jsonl` with the session,
the command, the reader, the first `path` and every one of them (`paths`).
the hook lets the call run and marks the line `observed: true`; handed
`--deny-reads`, it refuses the call instead, with a reason naming Read, Grep,
Edit and Write, and marks it `observed: false`. an error of the read check's
own is a line with `unread`, and refuses the call only with `--deny-reads`.
the lines are not refusals of a write, so `shell_writes_denied` does not
count them; a step's line carries its own as `shell_reads` (how many were
observed, refused and unparsed), and the on-read hook's facts no call
handed as `facts_unhanded` (by cause, `factsread.causes`), each only when it
holds any. nothing yet hands `--deny-reads` to a step, and nothing writes the
index's `shell` key: both wait on a setting.

a `claude` step in a place granted `write` or `edit`, or granted nothing
(which has every tool), gets the same hook on Write, Edit, MultiEdit (an
older name the cli still maps onto Edit) and NotebookEdit, added to the
matcher, with `--keep <place>/decisions.md`, `--keep-all <place>/.git` and
`--place <place>` among its `args`. for those tools it reads `file_path`
(`notebook_path` for NotebookEdit) and refuses a call on a kept file, so a
step cannot write the ruling that lets its own change stand ("the rulings
only the runner writes" in `guardrails.md`), a call on the place's `.git`
or anything under it (its config and hooks run as you on agentweft's next
git, `gates.md`), and a call outside the place and outside the run's own
`runs/<run-id>/tmp/` ("the scope fence" in `guardrails.md`); every other path goes
through. a step in no place, or granted tools that hold neither `shell` nor
`write` nor `edit`, gets no hook.

the retro's call, when its grant holds `write` or `edit`, is handed the same
hook with `--retro` at the end of its `args`, and the paths the runner could
not keep a copy of before the call as more `--keep` and the repos of their
own inside the place (a submodule, a nested repo) as more `--keep-all`. it
then refuses, each with its own reason and a `retro` key on its line in
`tool-denials.jsonl`, what the retro's fence could not put back: a path that
passes a link or a junction on its way (`link`; each part below the place is
read with `lstat`, so a link that leads out of the place is caught though
its spelling stays inside), a target that is there and is no plain file, a
folder, a link or a device (`not a file`), a file over 1 MiB (`over the
cap`), a path git ignores, by `git check-ignore` with agentweft's own git
start (`ignored`), and on Windows a name with a stream, `a.md:b` (`stream`),
a path past 259 characters, which a read fails on as "not found" without
the long-path setting (`too long`), and a name ending in a dot or a space,
which Windows drops so the write lands on another name (`alias`).
a git that cannot answer refuses the call as unread. the call is also handed
`--journal runs/<run-id>/retro-journal`: for each path in the place it lets
an edit tool write, the hook first keeps what the path held (its bytes and
exec bits, or that it is absent) in that journal, the first write to a path
only, and a journal that is not there or cannot take the copy refuses the
write (`journal`), as does a later write spelling a journaled name another
way in case or accents (`spelling`). the retro's fence puts back from it (`guardrails.md`). the
shipped retro is granted `read` only, so it gets no hook and none of this
moves its call. the stub provider puts the retro's scripted writes to the
same check, with the same arguments, before it writes them, and a refused
one is not made. after the call the runner asks the provider for the
retro's edit-tool calls (`edit_calls`): `cli` reads each Write, Edit,
MultiEdit and NotebookEdit call and its path off the session's transcript,
the stub says each write it was scripted, refused or not, and a provider
with neither reads none. a call no journal line or refusal accounts for is a
write the hook never saw, put back by the fence (`guardrails.md`).

a `claude` step in a place with facts (`journal.md`, "what is known about a
file") is also handed a PostToolUse hook on Read, Edit, Grep, Write, Bash
and PowerShell, beside the other hooks in the same `--settings`:

    {"hooks": {"PostToolUse": [{"matcher": "Read|Edit|Grep|Write|Bash|PowerShell",
      "hooks": [{"type": "command", "command": "<python>",
                 "args": ["-I", "<agentweft>/guardrails/factsread.py",
                          "<place>", "runs/<run-id>/facts-index.json",
                          "runs/<run-id>/facts-read.jsonl",
                          "--room", "3000", "--handed", "F-0001,F-0002"]}]}]}}

the runner writes the place's live and stale facts to `facts-index.json` when
the run's folder is made. for the operator, and read by no hook, each also says its
`kind`, `label`, `anchor`, `file`, `seen` counts, day `written` and why it is
`stale`, and `healed` lists what the run's start changed (id and `moved`,
`stale`, `retired` or `back`). after a call on one file of the place, the hook
prints the facts that hold for it as the call's `additionalContext`, which
the cli hands the model with the result, once a file a session, never one the
step's brief handed (`--handed`) or one handed on an earlier file, never a
project-wide one. each is one line (`line` in the index): its id, scope, kind
and label, then its claim. the live ones come before the stale, the operator's
rulings before the rest, and the nearest first among those.

- a claim is handed whole, on one line, or not at all: the words that forbid
  something can stand at its end. it is the entry's `claim:` field with the
  lines below it, as an edit by hand leaves them, up to the entry's next field
  that the runner writes. an entry with
  none says `no claim is written on it, its why: ...`, and a claim that holds a
  token `(not quoted: it may hold a secret)`. a secret the record hides
  (`docs/gates.md`) reads `<hidden>` in it, and the fact keeps its number.
- whose word a decision, a convention or a why is stands before the claim, in
  the brief too: `the operator's` for a decision the runner did not write, or a
  convention or why whose `written` line names another than the runner; `per
  the operator` for a decision a run wrote down citing a `decisions.md` ruling
  of the operator's; `a lead's`, its pick under "you decide" too; `the
  operator's or a lead's` when both have an entry in the minute the stamp
  names; `a step's`; `unsigned` when nothing in the entry says; and `nobody
  ruled it`.
- what a fact is not is on its line too, since no header stands over it:
  `possibly stale` with why and the day, `changed in this run`,
  `not a rule` for an investigation or a pinning note, and `to take only
  if the request names it` for a nice-to-do or a ticket.
- the whole of a fact, its why, its source and why a check of its was refused,
  is in its file under `facts/`,
  which any step that reads files can open. a step is told so once: by its
  brief when that handed it a fact, else with the first ones a read hands it.
- the facts of one file stop at 1500 characters, and all a step's reads
  together at its room, `--room`: 3000 characters, headers in, for a step
  whose grant has `write` or `edit` or that has no grant, 1000 for any other,
  and for a `--room` that is missing or no number. a live fact that is the
  operator's or per the operator may go 600 past it, and one that is still not
  handed is named to the step by its id, one line a file, whatever the room. a step that carries its own
  session on (`continue: resume`) goes on with what the sessions before it in
  the run took and were handed (`--after <session>,...`); a task of a fanned
  step has its own.

each lookup is a line in `facts-read.jsonl` (session, file, ids, `chars` for
the characters handed), and the ids handed join the brief's on the step's
`facts_attached`. the room taken is counted from those lines, one call at a
time, so when a line does not read no fact more is handed, only that line
naming the rulings, and the lookup's own line has `room: unread`. a shell call opens the files its
readers read, by the same shapes the shell-write check matches (above), so a
`cat -n pkg/a.py` hands what a Read of `pkg/a.py` would, and a file read by
the shell and then by Read is handed once; a redirect target is written,
never opened. a shell call the hook cannot read (a quote left open, a file
named by a variable) hands nothing and is a line with `unparsed: true`; an
index whose `shell` key is false hands nothing on a shell call. a Write hands
nothing: its line has `write: true` and the ids its file holds (`held`), and
a line names the facts there was no room for (`cut`), so the facts
no call handed can be counted by cause (`factsread.causes`: through a Write
only, cut by the cap, behind an unread shell call). the store is healed once,
when the run starts, so before it hands a live fact the hook hashes its
anchored lines again in the place: lines no longer there, where they were or
moved whole, hand the fact as stale, after the live ones, saying on its line
that they changed in this run and that the file as it is now is the truth
(`changed` on the log line); the brief a later step is handed does the
same and quotes no lines under it. a store it cannot
read hands every live fact as not checked. a call the hook cannot read hands nothing and stops nothing. a `--restricted` call loads `--settings` too
(`claude --help`), so a step that only looks gets the hook as well; a call
that keeps a cache warm, and the retro, get none.

the step is told both halves in its prompt: that a shell write is refused, and
for a step granted `write` or `edit`, one known trap of those tools: they
store the characters they are given, so a U+2028 or U+2029 meant as an escape
has to be written as its backslash form.

the hook can be switched off from outside the run only by managed settings:
the run passes `"disableAllHooks": false`, which wins over the user, project
and local files, but a managed `disableAllHooks` or `allowManagedHooksOnly`
can still block it, and the run cannot tell. a command other than `claude` is handed no
hook, and its grant records `shell_writes` as `not enforced`.

every flag and setting above is checked against `claude --help` and the
cli's own reference for 2.1.296. a command other than `claude` is handed
none of this, because which flags it takes is not ours to guess, so a step
with a grant (`tools:`, even an empty one) is refused on it before its call:
nothing would hold the program to the grant. the same holds for any adapter
that starts a program and does not say it holds a grant. a step with no grant
runs on it as before, with the prompt and the after-the-fact check only
(`guardrails.md`). an adapter that starts no program (the api ones, the
stub) has no tool to hold and is not refused. codex holds a grant with no
shell only in part (it keeps a shell inside its read-only sandbox, and its
record says `enforced: "in part"`); that counts as held, since the sandbox
keeps every write out, and a codex step that may write with no shell is
refused on its own.

### the attribution trailer

`claude` adds a `Co-Authored-By` trailer to the commits it makes and a line to
the pull requests it opens unless told otherwise. every `claude` call here is
handed `--settings '{"attribution":{"commit":"","pr":"","sessionUrl":false}}'`,
which turns all three off. a run that wants them sets it in the provider
block:

    provider:
      provider: cli
      co_author: true

or every run takes it from `AGENTWEFT_CO_AUTHOR=true` in the operator's
`settings.env` or shell (off unless set). either way the attribution setting
is then left out of `--settings`, so the cli's own default answers. a provider
block that says `co_author: false` wins over that line.

### the model switch

when the cli's safeguards flag a message, its default is to answer it with
another model in the same call: the transcript holds a `system` record with
subtype `model_refusal_fallback`, the turns after it carry the other model in
`message.model`, and the call ends as if nothing happened. the settings
schema of `claude` 2.1.309 documents the key that decides it,
`switchModelsOnFlag`: "When safeguards flag a message, automatically switch to
a different model to keep chatting. When off, your session will pause
instead." every `claude` call here is handed `"switchModelsOnFlag":false` in
its `--settings`, so a step's answer is the model it asked for or none: a
refused call ends on the refusal, which the step reads as its error
(`stop_reason refusal` is `the model declined to answer`) and the run stops
there like any other provider error. how a refused `-p` call prints with the
key off was read from the cli's bundled code, not seen on a run.

a subagent a step starts inside its own call is not held by the key in that
code: its fallback is local to its own reply. so the runner still reads every
step's transcript for the fallback (`journal.md`, `fallback`), and a step
another model answered is never taken quietly: the console prints `<step> was
answered by <model>, not <asked>: the provider switched models; its output is
that model's` when the step ends, the handoff's run section opens with the
same line, and a flow with `on_fallback: park` parks the run there for a
person before a later step takes that output (`writing-a-flow.md`).

### which model answered

each adapter reads its own record of a call into the model it asked for
beside the model that answered (`providers/served.py`). the `claude-cli`
adapter reads the step's transcript, where the cli writes every assistant
record's `requestedModel` beside its `message.model`, one pair per message;
the `anthropic-messages` adapter pairs the request's `model` with the
response's; the stub names no answering model. a record the cli writes
itself (`<synthetic>`, an api error) is no answer. with no transcript to read, the
cli adapter reads the models the result's `modelUsage` names.

a pair is the same model when:

- the two ids are equal, case aside;
- one is the other in a route's id scheme: dotted words in front (a region,
  a vendor: `us.vendor.<id>`), a version behind (`-v1:0`), a snapshot after
  an `@`, a context-window suffix (`[1m]`);
- the asked id is undated and the answer is its dated snapshot
  (`<id>-20260101`); one snapshot is never another, and a shorter id is
  never a family;
- the connector's tier entry says the asked model answers as the other:

      models:
        strong: {model: us.vendor.<id>-v1:0, answers_as: <the id it answers as>}

  (`answers_as` takes one id or a list);
- the asked id is one of the cli's aliases (`opus`, `best`, `sonnet`,
  `haiku`, `fable`, `opusplan`) and the answer is in its family, or, on a
  connector that maps models, the id the connector pins the alias to
  (below). `default` names no family.

any other pair is a mismatch: `provider-fallback` when the transcript holds
the cli's switch record, else `route` (a gateway or route that serves
another model). a model that answered with no ask beside it is held to the
step's model and every id the connector maps, and is `unasked` when it is
none of them; with no model asked and none mapped there is nothing to hold
it to. a route that writes the asked id back as the answering one cannot be
told apart from here.

a `claude-cli` step on a connector that maps models also hands the cli every
model name it reads beside `--model`, in its process and in its
`--settings`, so no call the cli makes on its own leaves with an id the
connector never mapped: `ANTHROPIC_MODEL`, `ANTHROPIC_DEFAULT_MODEL` and
`CLAUDE_CODE_SUBAGENT_MODEL` take the step's model;
`ANTHROPIC_DEFAULT_HAIKU_MODEL` (which also runs the cli's background work),
the deprecated `ANTHROPIC_SMALL_FAST_MODEL` and
`CLAUDE_CODE_AUTO_MODE_MODEL` take the `light` model,
`ANTHROPIC_DEFAULT_SONNET_MODEL` the `standard`, `ANTHROPIC_DEFAULT_OPUS_MODEL`
the `strong` and `ANTHROPIC_DEFAULT_FABLE_MODEL` the `frontier`, each the
step's model when its tier is not mapped (names read from the cli's env-vars
reference, 2.1.332). a model the cli is handed by a subagent's own
definition is not pinned by any of them; the check above still reads it. a
connector with no model map pins nothing.

`served.probe(<connector>)` asks each tier the connector maps one one-word
prompt and pairs what answered with what was asked: a priced call per tier,
and the way to learn the `answers_as` line a route needs. a built-in is
asked each tier the operator's file maps on it (once, untiered, when it maps
none), and its entries end with one naming the shipped rungs left unasked,
since a tiered step on it sends one of them; `every=True` asks those shipped
rungs too, one priced call each. no command runs the probe yet.

the runner keeps every mismatched pair on the step line as `served`
(`journal.md`), prints it when the step ends and opens the handoff's run
section with it. `on_fallback: park` parks on `provider-fallback` alone; a
`route` or `unasked` pair under it is recorded `would_park` and the run goes
on, until a measured run reads those would-parks.

### the runaway guard

every `claude` call that may use a tool is started with `--max-turns 50`,
which the cli's reference describes as a limit on agentic turns, print mode
only, ending the call with an error at the limit. it is there to stop a step
caught in a loop, not to ration one: a budget is `max_calls` and, on the
api, money. a call stopped there comes back with the subtype
`error_max_turns`, is not gone again, and the step fails with "still calling
tools at --max-turns 50, the runaway guard (max_turns)", so the run stops on
it with its tokens counted. the number is set in the provider block or from
`AGENTWEFT_MAX_TURNS` in `.env`; `0` takes the limit off, and anything but a
whole number is refused when the run starts:

    provider:
      provider: cli
      max_turns: 80

a keep-warm call uses no tool and is started without it, and a command other
than `claude` is never handed it.

### what the command's process holds

a model step can be pointed at a repo you did not write, so the command does
not inherit the run's environment. it starts with what any process needs to
start and find its home folder (`PATH`, `HOME` or `USERPROFILE`, `TEMP`, the
locale, `SYSTEMROOT` and friends on Windows), the proxy and certificate names
(`HTTP_PROXY`, `HTTPS_PROXY`, `NO_PROXY`, `NODE_EXTRA_CA_CERTS`,
`SSL_CERT_FILE`), and nothing else. a token in the shell, a cloud key, the
api provider's `API_KEY` and whatever `.env` loaded stay with the runner.

`claude` also gets every name under `ANTHROPIC_` and `CLAUDE_`, because that
is where it reads its own login and settings: `ANTHROPIC_API_KEY`,
`ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_CONFIG_DIR`,
`ANTHROPIC_BASE_URL`, `CLAUDE_CODE_USE_BEDROCK` and the rest. a subscription
login lives in the cli's config folder, not the environment, so it keeps
working. any other command gets none of those: its login is not ours to
guess. the same environment answers `--version` and `claude auth status`, so
the check says what a step will see.

one `CLAUDE_` name never reaches any command, whoever lists it:
`CLAUDE_CODE_DISABLE_UNCHECKED_ACTIONS_ERROR`. from `claude` 2.1.337 a `-p`
call in auto mode that could not check an action ends with `is_error` and
exit 1, and that name turns the stop off. the cli takes it
only from the environment it starts with, never from a settings file, so
taking it out of the process is all a step needs.

`claude` on a cloud route also gets the names that route finds its login
and region by, as the cli's own page for each route names them, and only
while the route's switch is on (the cli reads a switch as on for `1`,
`true`, `yes` or `on`):

- `CLAUDE_CODE_USE_BEDROCK`, `_MANTLE` and `_ANTHROPIC_AWS`: `AWS_PROFILE`,
  `AWS_REGION`, `AWS_DEFAULT_REGION`, `AWS_CONFIG_FILE`,
  `AWS_SHARED_CREDENTIALS_FILE`, `AWS_CA_BUNDLE`.
- `CLAUDE_CODE_USE_VERTEX`: `GOOGLE_APPLICATION_CREDENTIALS`,
  `CLOUDSDK_CONFIG`, `CLOUD_ML_REGION` and every name starting
  `VERTEX_REGION_CLAUDE_`: the cli adds one per model as models ship, and a
  region is no secret, so the prefix covers a model the cli adds later. a
  connector takes them out by the same prefix.
- `CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD`: `GOOGLE_APPLICATION_CREDENTIALS`,
  `CLOUDSDK_CONFIG`.
- `CLAUDE_CODE_USE_FOUNDRY`: `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`,
  `AZURE_AUTHORITY_HOST`, `AZURE_FEDERATED_TOKEN_FILE`,
  `AZURE_CLIENT_CERTIFICATE_PATH`, `AZURE_CONFIG_DIR`.

each of those says where the login lives (a profile, a region, a file, a
host), never a secret: an access key, a session token, a bedrock api key or
a client secret is not handed by a route. a step that acts loads the
operator's settings file and its `env` block itself; a step that only looks starts
`--restricted` and reads no settings file, so a route switched on in that
block alone, or one whose profile and region live only in the run's
environment, would reach it with no profile and no region to log in by. so
the switch of every
route and a switched-on route's names are read from the operator's own settings
file's `env` block first, then the run's environment, the way the cli
writes that block over the shell's values; an empty switch there turns a
shell's route off. nothing else of the block is handed: not a model, not a
key helper, not a key.

a name the command needs beyond that is listed in an inline provider block
in the flow (a connector lists none):

    provider:
      provider: cli
      env: [AWS_PROFILE, AWS_REGION]

or once for every step of every flow in `AGENTWEFT_PROVIDER_ENV`, comma
separated, the names a flow shipped by someone else cannot know (a route's
key, a proxy token). it is the operator's to set: a `.env` inside the place
is refused it, as it is a key file. a secret the operator's route logs in with
reaches a step only this way, and only from the run's environment: one kept
only in the operator's settings file's `env` block reaches the steps that act (the cli loads
the file) and not the ones that only look.

all of this is `auth: inherit`. a connector's `login` or `key`
then takes the credentials out as under "connectors", a listed name
included. a step handed a switched-on route or a listed name also gets the
subprocess scrub ("connectors", which steps get it).

`--bare` would fence the cli harder, but it reads only `ANTHROPIC_API_KEY` or
a key helper and never the subscription login, so it is not passed.

## where a setting comes from

step, then flow, then environment, then the default in `runner/settings.py`.
that order is the same for every setting, including which provider is used, so
a step naming a provider always wins over the flow naming one.

## checking

    agentweft doctor

says whether each configured provider is usable right now, without spending
anything (`check` is the same command; `provider`, its old name, is refused
with this one named). it finds the flows itself: the folder `--flows` names,
else the flows beside the install, then a `flows` folder where it starts. a
tier gets its own line, because a step asking for `strong` on a connector
that does not map it is a working provider block and a broken step. each
check is a short line with its detail wrapped under it; `--json` prints the
same for a program, and the exit is 1 when any check fails.

for `claude` the line says the version, whether it is logged in and how
(`claude auth status --json`, started in the place with the step's
environment, by its exit code and its `authMethod`; the account is never
printed), the model a step would ask for and whether the price table in force
lists it by that name (an alias is priced by the id that answers; an id the
table lacks runs unpriced), or, with none asked, that the cli's default
answers and is named only once a step has answered, and
the effort level, or that the cli's own answers. a
version below the floor fails the check, because every shipped reviewer
carries a grant and would be refused. neither question makes a model call.
the `http` provider's line says its model and the price table's word the
same way.

the claude line also carries the route preflight (`providers/preflight.py`):
`agentweft doctor` prints its checks; a run does not make them at its
start, so nothing refuses a run on them. through a shim, every
argument the connector's call carries as `provider` builds it (no step's
grant or brief); one route for a step that acts and a step that only looks,
read from the environment and the `--settings` overlay each would get; for
an aws cloud chain, whether the cached single sign-on login of the profile a
step that acts gets (its `AWS_PROFILE`, else `default`, read from the config
file that step gets) has lapsed (only `expiresAt` is read from the cache,
the way the aws sdk finds it: the profile's `sso_session`, else its
`sso_start_url`), with `aws sso login --profile <name>` as the fix; each
tier's model id with its endpoint kind and whether the price table in force
prices it under the id the route answers as (`answers_as`, else the id
itself), an id it lacks said to run unpriced; and the route names the
operator's settings file sets (names, never values), each said as overruled
by the connector's overlay or as not overruled, with the fix. a profile's
`endpoint_url`, and a bedrock base url or an aws endpoint name in the
settings file, are not overruled: the cloud-signed calls go where they say,
which no check here can see, so the line names them.

for each interpreter a flow's gates start (a bare `python`, `python3` or
`python3.N` first word, or any `<python> -m pytest ...`), a `gates` line
names the file the gates start and how it was found, by the rule in
`docs/quickstart.md` (`AGENTWEFT_PYTHON`, the active `VIRTUAL_ENV`, else the
first full `PATH` folder's), and for a `-m pytest` gate whether it can start
pytest, from `<python> -m pytest --version`, a local process and no spend,
run in an empty folder of its own without the provider credentials and
without the names the project's `.env` sets for its tests: a
virtual environment with no pytest in it is a red gate on every paid run,
and this says so first. a flow is read as a run in the folder would read it: with
a `tests:` block in `orchestrate/project.yml` its pytest gates start that
suite, so no pytest is asked for. a first word given as a full path is checked as
written, unless the flow is the project's own and the file is too, or is on a
network share: that program, like a model's program such a flow names, is
named in a `warn` line and not started, since a run starts it and doctor is
asked only to look. any other first word that is no bare python (`py`, a
relative path) is the operating system's to find when the gate starts it, so
doctor neither looks it up nor starts it and says so in a `warn` line. a note the
rule kept (an active environment that holds no interpreter, `PATH` entries
passed over as not full paths, another file first on `PATH`, agentweft
running in an environment that is not active) is a `warn` line. it answers
for the environment doctor runs in.
