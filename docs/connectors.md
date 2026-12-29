# connectors: examples

a connector is declared once, in the operator's connectors file, and picked
by its name (`providers.md`, "the one path"). the file is the one
`AGENTWEFT_CONNECTORS` names, else `connectors.yml` in the operator's folder:
`AGENTWEFT_HOME`, else `agentweft` under `XDG_CONFIG_HOME`, else under
`%APPDATA%` on Windows, else `~/.config/agentweft`. no project holds it: a
clone ships a project's files, and where a credential comes from and where it
goes is the operator's to say. the schema it is held to prints with `python
-m agentweft.providers.schema`. a connector's name, and a role's or a
flow's under `select:`, is text: a bare `1`, `yes` or `2026-01-01` is read by
yaml as a number, true or a date, and is refused: write it in quotes. a block
can take another's keys with a yaml merge (`<<: *name`), and a key it says
itself wins; one key said twice in a block is refused.

each example below is a whole file; the tests load every one of them.

## what `agentweft init` writes

`agentweft init` asks, top-down by kind, how steps run (a runner or an API),
which runner or which provider, where a runner's model comes from (the
endpoint), how it signs in (the auth kinds that fit) and a model per tier
only where the provider has no default map (`quickstart.md`, step 1); the
adapter is resolved from the answers, never asked. a runner on Anthropic is
a built-in (`claude-sub` or `claude-api`) named under `select: default`; any
other answer writes one connector, named for its provider (`anthropic`) or
its endpoint (`gateway`, `bedrock`, `local`), and names it there. what it
writes passes the schema below; a file of the operator's own, for anything
the questions do not ask, is init's `custom` answer.

every option comes from the adapters' classes, core's and those an installed
package declares (`adapters.md`), read with a safe default when a class
says nothing:

| attribute | what init reads from it |
|---|---|
| `kind` | `runner` or `api`; an adapter with neither is not offered, and init says so |
| `plain` | the display name, in the "e.g." of the first question and as a choice |
| `endpoints` | the endpoint kinds it reaches |
| `auth_kinds` | the sign-in kinds, in default order (else `login`, `key`, `none`) |
| `first_party` | the hosts a login may go to; a login is offered only with them |
| `providers` | for an api adapter, the providers it speaks to: `(id, display, default base URL, has default tiers)`; an empty URL is asked, a local server's is offered |
| `provider_endpoints` | the endpoint kind each provider id is reached on (else the id itself when it is a kind the adapter reaches, else `gateway`) |
| `provider_schemes` | how a key goes to a provider id that takes another than the adapter's default (`api-key`) |
| `wire` | the format a URL can speak, offered when a URL is picked |
| `model_routes` | for a runner, `(endpoint kind, display)` its model may come from, with an optional third field, the route's default URL, offered at its URL question |
| `tier_table` / `default_models` | its default map: the shipped tier table's entry, or the map itself |
| `gateway_scheme` | how a key goes to a gateway (`bearer`) |

a sign-in kind the connectors file's own rules refuse for the adapter and
endpoint picked (Codex on a local server takes no key) is not offered.

## a gateway in front of the claude cli

the cli reaches the gateway, which speaks the Messages wire and maps its own
model names. the key is read from its file at each call, never written into a
command line or a run's files, and handed as a bearer token:

```yaml
version: 1
connectors:
  gw:
    adapter: claude-cli
    endpoint: {kind: gateway, base_url: "https://gateway.example/anthropic"}
    auth: {kind: key, scheme: bearer, file: ~/.config/agentweft/gw-key}
    models:
      standard: {model: gw-sonnet}
      strong: {model: gw-opus, answers_as: claude-opus-5-5}
select:
  default: gw
```

with `select: default` it serves every step whose flow names no connector or
block of its own and that no more specific rule of the file picks; without
it, `--connector gw` picks it for every step of one run. what holds:

- a step that acts and a step that only looks get the same route; `agentweft
  doctor` checks it (the route preflight), with no call.
- a login is never sent to a gateway: a connector with `auth: {kind:
  login}` on any `base_url` is refused at load. a `base_url` two url parsers
  could read apart (a backslash, a space, a control character) names no host
  and is refused too.
- the base url and the token come from the connector: the same names in the
  shell or an `.env` reach no step. in the operator's cli settings file the
  base url is overruled by the connector's overlay; a token, custom headers
  or a key helper there are not, so a step that loads that file can be
  handed them, and `agentweft doctor` names each one with the fix.
- `answers_as` says which id the gateway answers with for a model it maps,
  so the call is judged the same model and priced under that id; an id the
  price table lacks runs unpriced, and `agentweft doctor` says so per
  tier.
- a step that edits files on a model that is not claude still rides the
  claude cli, whose vendor does not support that use: agentweft passes it
  through and cannot promise it.

## bedrock, on a cloud profile

the cli signs its calls with the aws profile's own credentials; agentweft
hands it only the names that say where they live (the profile, the region),
never a secret:

```yaml
version: 1
connectors:
  work:
    adapter: claude-cli
    endpoint: {kind: bedrock, region: us-east-1}
    auth: {kind: cloud-chain, cloud: aws, profile: dev}
    models:
      light: {model: us.anthropic.claude-haiku-5-5, answers_as: claude-haiku-5-5}
      strong: {model: us.anthropic.claude-opus-5-5, answers_as: claude-opus-5-5}
select:
  roles:
    reviewer: work
```

here the reviewer runs on bedrock (`select: roles`, which outranks a
connector the flow names); every other step keeps its own pick. the ids are the region's inference profiles, and
bedrock answers with the model's own id, which `answers_as` names. what
holds:

- the credential goes only to `bedrock-runtime.<region>.amazonaws.com`.
- for a profile that signs on through single sign-on, `agentweft doctor`
  reads when the cached login lapses, without a call, and fails a
  lapsed one with `aws sso login --profile dev`; a run does not check it at
  its start.
- a bedrock base url or an aws endpoint name in the operator's cli settings
  file, an aws profile there when the connector names none, and a profile's
  own `endpoint_url`, are not overruled by the connector: the signed calls go
  where they say, which no check here can see, so `agentweft doctor`
  names each one.

## a local server, text steps only

the `anthropic-messages` adapter talks to a server that serves the Messages
wire at `/v1/messages`, with agentweft's own http client; nothing is handed
on a call that carries no credential:

```yaml
version: 1
connectors:
  local:
    adapter: anthropic-messages
    endpoint: {kind: local, base_url: "http://127.0.0.1:8080"}
    auth: {kind: none}
    models:
      standard: {model: local-model}
      strong: {model: local-model}
select:
  default: local
```

the adapter has no model of its own, so every call on it needs a mapped
rung. the shipped steps ask no tier: on this adapter such a step takes the
`standard` rung. the retro asks `frontier` and, on a ladder without it, takes
the strongest rung the ladder maps; here that is `strong`, the same local
model, and with `standard` alone it would be `standard`. that is never
silent: the run's table says it, `agentweft doctor` warns naming the tier
the retro runs on, and the run's head carries one line saying so. a call left
with no model (no `standard` for a step that asks no tier, no rung at all for
the retro) refuses the run before any call, naming the step and the rung to
map; `agentweft show <flow> --resolved` and `agentweft doctor` say the same. to run only the steps that ask
`standard` on it, `select: tiers: {standard: local}` in place of `default`
(it outranks a connector the flow names).

the adapter answers a prompt with text: it edits no file and holds no grant,
so a step with tools on it is not held to its grant (its line says
`enforced: false`). a step that acts belongs on a `claude-cli` connector.

## the built-ins

`claude-sub` (the cli's own subscription login, to the first-party host
only), `claude-api` (an api key from the file `AGENTWEFT_KEY_FILE` names)
and `stub` need no declaring. the operator's file may set only `models`,
`binary`, `takeover` and `cache` on their names; `claude-sub` and `claude-api` answer
a tier from the shipped tier table (`providers/tiers.yaml`) until the file
maps it:

```yaml
version: 1
connectors:
  claude-sub:
    models:
      strong: {model: claude-opus-5-5, effort: high}
```
