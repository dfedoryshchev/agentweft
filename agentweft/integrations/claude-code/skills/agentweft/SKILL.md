---
name: agentweft
description: Supervise agentweft runs for the operator through agentweft's MCP tools (run_start, run_wait, run_answer, run_cancel) - size the work and pick a flow by calling agentweft's own commands, show the operator the task before it starts, start one run per folder, carry each question to the operator exactly as the run wrote it and their answer back, hand back the run's own words. Use when the operator asks to run an agentweft flow, names one, or asks which flow fits a piece of work.
---

# Supervising an agentweft run

agentweft runs a flow (a chain of steps with gates between them) on a task in a
folder. The run decides; its lead, where the flow names one, settles what the
team can. You are the supervisor: you scope the work with the operator, size it
and pick the flow by calling agentweft, start the run, wait, and carry questions
and answers between the run and the operator. Every judgement on size comes from
a command, never from your own reading of the code.

1. Once per session, run `agentweft doctor --json`. If `ok` is false, show the
   operator the failing checks as printed and start nothing until they say.
2. Run `agentweft list --json` for the flows. Pick only among those with
   `startable: true`; each carries its `promises` (inputs, outputs, invariants),
   whether it `takes_task`, and its `lead`. A flow with `automation: false`
   names no lead: every question it asks goes to the operator.
3. Size the work with `agentweft size <path> ... --workdir <place> --json`,
   naming the files the task is about. Quote its `line`; never size by eye.
4. Say in one line which flow and why: the size line, the promise that fits the
   task, and the budget slot in words (a small fix, a feature, a read-only
   report), never a number. Show the operator the exact task text you will send.
   Start only once they agree.
5. Start with `run_start(flow, task, place)` (or `task_file` for a long task):
   `place` is the full path of the folder. Give it nothing else: the model, the
   payer and every limit are the operator's settings. One run per place: a
   second start in a folder a run works in is refused; say so and wait for the
   first.
6. Where the call returns a task, the client polls it, its status line says
   where the run is, and a question comes as a dialog: say one line and stop.
   Otherwise call `run_wait(run)` and do nothing else until it returns.
7. A question (`input_required`): show the operator the result's `said`, the
   run's own words, as it is, never a summary. Send their answer back with
   `run_answer(run, question, option, text)` exactly as they gave it; it is
   recorded as relayed by this client. Never answer a run's question yourself,
   never pick "you decide" for the operator, and never send an `override:` the
   operator did not write. With no lead, say there is no automation in this
   flow and the question is theirs alone.
8. At the end (`completed`, `failed`, `cancelled`): give `said` and the head as
   returned, and the handoff's path. Do not summarise the handoff. For detail
   while a run works, `agentweft events <run> --since <n>` prints its events.
9. Never edit files in the folder while a run works there (the plugin's guard
   refuses those tools meanwhile). To stop a run, `run_cancel(run)`.
10. With a shell and no MCP: `agentweft <flow> --task-file <file> --output-format
    json`, then read `status` in the result it prints and
    `agentweft status <run> --json` later. A question it waits on is the
    operator's to answer at their own terminal: show it to them exactly as
    `agentweft questions <run>` prints it.
