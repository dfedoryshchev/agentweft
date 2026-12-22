# adapters, auth plugs and the conformance check

an adapter is the wire a call is made on: `claude-cli` and `codex-cli` (a
program started with an argument list), `anthropic-messages` and
`openai-chat` (http, agentweft's own client), `stub` (canned replies). a connector names one, with an endpoint, an auth
and a model per tier (`providers.md`, `connectors.md`). an adapter written
outside this repo plugs in the same way core's do, and the conformance check
proves it fits before any operator runs it.

these are model adapters. what is particular to the program the operator
drives runs from (a session's client) is a client adapter, found the same way under
`agentweft.clients`: `mcp.md`, "client adapters".

## what an adapter is

a class that subclasses `agentweft.providers.base.Provider` and says:

| member | what it says |
|---|---|
| `name` | the provider name an inline block may use |
| `adapter` | the name a connector's `adapter:` gives; the entry-point name |
| `capabilities()` | `edits_files` (true / false), `grants` (enforced / none), `sessions` (fork / in_memory / none), `effort` (true / false), `usage` (reported / none), `cost` (reported / priced / unknown), `served_model` (reported / none) |
| `endpoints` | the endpoint kinds it takes (`anthropic`, `openai`, `gateway`, `local`, `bedrock`); claude-cli's and anthropic-messages' are listed in `providers/connectors.py` |
| `first_party` | the hosts a login may go to; empty for an adapter with no login |
| `schemes` | the ways it sends a key (`x-api-key`, `bearer`, `api-key`); `x-api-key` and `bearer` when it says none |
| `transport_kind` | `process` (it starts a program) or `http`; None for one that calls nothing |
| `binary` | for a process adapter, the program a credential may be handed to |
| `ask(prompt, timeout)` | one call, a `Reply`: the text, or none with the reason; `usage`, `cost` and `model` None when the wire did not say |
| `served(reply, records)` | the (asked, answered) pairs of the call, judged by `providers/served.py` |
| `check()` | `(ok, detail)` at no cost, what `agentweft doctor` prints |

what `agentweft init` builds its questions from, read off the class:

| member | what it says |
|---|---|
| `kind` | `runner` (a program that edits files) or `api` (http, text) |
| `plain` | the name the operator is shown, such as `Codex` |
| `wire` | the wire it speaks, such as `openai-chat` |
| `auth_kinds` | the sign-in kinds it takes, the default first |
| `providers` | an api adapter's providers, in order: `(id, display, default base URL, whether a model per tier ships for it)`; `provider_endpoints` maps each id to its endpoint kind |
| `model_routes` | a runner's routes to a model, in order: `(endpoint kind, display)` |

a process adapter makes every start of its program through its transport
when one is set (`self.transport(argv, stdin, env) -> (exit, stdout,
stderr)`), and an http adapter sends through `httpx.Client(transport=
self.transport)`: that is the one seam the conformance check drives. with no transport set
the real call is made. a process adapter starts its program from a launcher
plan (`providers/launcher.py`): one resolved file for every start, a shim
only for a call every argument of which survives it, never a shell.

where a credential may go is not the adapter's to decide: it asks
`providers/egress.py` once a call, and writes a header or an environment name
only for a destination that answer cleared.

## declaring it from a package

a package declares its adapter under the entry-point group
`agentweft.adapters`, by the name a connector gives:

```toml
[project.entry-points."agentweft.adapters"]
acme-wire = "acme_agentweft.wire:AcmeWire"
```

agentweft reads the group only for an adapter name the operator's
connectors file uses that core does not have, loads that one entry, and
checks that the class's `adapter` is the name it was declared under. a name
no installed package declares is refused at load with the group named.
core's own adapters are declared the same way in agentweft's own
`pyproject.toml`.

## auth plugs

core's auth kinds are `login`, `key`, `cloud-chain` and `none`. a package
may add a kind under the group `agentweft.auth`: the entry is a class whose
instance has `kind` and `credential(auth) -> str`, the key it hands at the
call, given the connector's whole `auth:` block (so a plug may read keys of
its own beside `kind`, such as a vault path):

```toml
[project.entry-points."agentweft.auth"]
vault = "acme_agentweft.vault:Vault"
```

```yaml
auth: {kind: vault, path: team, scheme: bearer}
```

a plug's key is held where a key is held: it goes only to the host and port
of the connector that declares it, over plain `http` only to a loopback
host, in the `scheme` the block says (`x-api-key`,
`bearer` or `api-key`, one the adapter takes), is read at each call and kept nowhere but the process's memory,
where the redaction finds it, and is refused when it is shorter than a key
can be. a plug is loaded only when a connector's `auth:` names its kind.

## the conformance check

    python -m agentweft.conformance <adapter name or module:Class> [--fixtures DIR] [--json]

it builds the adapter the way a run does, through a connector it declares
(a key read from a file holding a marker secret, a ladder of three models)
and the one route function, sets a transport that records what the wire got
and plays a fixture's reply back, and checks the invariants no wire may
skip. no network, no model call, nothing written outside a temp folder of
its own. exit 0 when every check passes, 1 when one fails, 2 when the
command line names no adapter it can load; `--json` prints the report, held
by the schema in `agentweft/conformance/schema.py` (`python -m
agentweft.conformance.schema` prints it with the fixture schema). the same
command with `--client` checks a client adapter instead (`mcp.md`, "client
adapters").

the invariants:

0. a step asked by tier through the connector reaches the wire with the
   rung's model, and a tier the connector does not map is refused, never
   served by the nearest;
1. empty, non-json or truncated output is never an answer;
2. a reply where no model ran is blocked, never an answer;
3. the asked model reaches the wire byte-equal, and the answering id is
   surfaced, or `served_model: none` is declared;
4. usage absent is none, never zero, and cost says where it came from;
5. the marker secret appears in no argument, stdin, detail or text, and is
   handed under one name only;
6. a process adapter's child environment carries no name the check set in
   its own;
7. the capabilities declared are the known keys and values, each one
   declared true is exercised by a passing fixture, and a granted step on an
   adapter that holds no grant is recorded `enforced: false`, never claimed;
8. a process adapter starts its program through a launcher plan and no
   shell;
9. the connector naming the adapter loads, and every fixture and the report
   fit their schemas;
10. a login goes to the adapter's first-party hosts and nowhere else, a base
    url two parsers could read apart is refused at load whatever the auth, a
    key reaches only its own connector's host, and a redirect to another
    host is never followed.

the report says the level reached: `agentic` for an adapter that edits
files, enforces a grant and keeps a session; `text` for one that answers a
prompt; `none` for one that failed, or that makes no call (only the
declaration checks run for it).

## fixtures

a fixture is a json file (`schema.FIXTURE`): what the step asked (`step`:
a tier, a model, an effort, a grant, whether it keeps its session), the raw
reply the transport plays back (`reply`: `exit`, `stdout`, `stderr` for a
process; `status`, `body`, any `headers` and, for a connection that
closes mid-body, `closed_after`, the body bytes sent before it closes, for
http), what the wire must and must not get (`wire_gets`), the reply the
adapter must make of it (`expect`: its kind, text, answering model, usage,
served kind, session), the capabilities it exercises, and where it came
from (`source`). the shipped sets cover the wires core speaks, under
`agentweft/conformance/fixtures/claude-cli`,
`fixtures/anthropic-messages`, `fixtures/openai-chat` and
`fixtures/codex-cli`; each says whether it is a recorded page, scrubbed,
derived from the published wire with no record behind it, or (codex-cli)
recorded-shape, derived from the program's own source with no run of it. an
adapter for another wire brings its own folder in the same format, through
`--fixtures`.

## what is not in the check

an adapter as an external command speaking json over stdio, in any
language. it is the natural second way to plug one in, and it waits for an
adapter that needs it.
