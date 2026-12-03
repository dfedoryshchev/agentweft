"""the conformance check: proof that an adapter written by someone who never
read agentweft's source fits the socket.

    python -m agentweft.conformance <adapter name or module:Class>
        [--fixtures DIR] [--json]

it builds the adapter the way a run does (a connector, the one route
function), hands it a transport that records what the wire got and plays a
fixture's reply back, and checks the invariants no wire may skip
(`checks.INVARIANTS`). stdlib and agentweft only, no network, no model. exit
0 when every check holds, 1 otherwise, 2 for a command line naming no adapter
it can load; `--json` prints the report, held by `schema.REPORT`. the fixture
format is `schema.FIXTURE`; the shipped sets cover the wires core speaks
(`fixtures/claude-cli`, `fixtures/anthropic-messages`), and an adapter for
another wire brings its own folder.
"""
