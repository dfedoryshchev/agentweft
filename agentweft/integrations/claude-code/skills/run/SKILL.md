---
name: run
description: Start an agentweft run of the named flow on the given task in this folder, then follow the agentweft skill to the end of the run.
argument-hint: <flow> <the task>
disable-model-invocation: true
---

Start an agentweft run, then drive it as the `agentweft` skill says.

The flow is the first word of the arguments and the task is the rest, exactly as
typed: $ARGUMENTS

Call `run_start` with that `flow`, that text as `task`, and as `place` the full
path of the folder this session works in. Pick no other flow than the one typed,
and change no word of the task. If the flow is not one `run_start` lists, say so
and list the ones it does; start nothing.

In agentweft's own window (`agentweft chat`), where `run_start` takes
`utterances` instead of a task and a place, give it that flow and the id of the
message these arguments came in.
