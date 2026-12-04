---
name: agentweft
description: Drive an agentweft run for the operator through agentweft's MCP tools (run_start, run_wait, run_answer, run_cancel) - start a flow on a task in a folder, wait for its question or its end, relay the operator's answer as given, hand back the head and the handoff's path. Use when the operator asks to run an agentweft flow, or names one (fix-with-test, build-feature and the others the server lists).
---

# Driving an agentweft run

agentweft runs a flow (a chain of steps with gates between them) on a task in a
folder. The run decides; you start it, wait, carry questions to the operator and
carry their answers back. Everything the run did is in its folder and its
handoff file.

1. Call `run_start` with three things only: `flow` (one the tool lists), the task
   as the operator said it (`task`, or `task_file` for a long one) and `place`, the
   full path of the folder. Never add or invent anything else: the model, the
   payer and every limit are the operator's settings, not arguments.
2. Where the call returns a task, the client polls it and shows any question as a
   dialog: say one line and stop. Otherwise call `run_wait` and do nothing else
   until it returns; never poll, never read the run's folder while you wait.
3. If it returns `input_required`: show the operator the question exactly as given
   (its text, the cited lines, the options with the recommended one first). Send
   their answer back with `run_answer`: the question's id, the option id they
   picked, and their words. The answer is recorded as relayed by this client. You
   never answer it yourself; "you decide" is the operator's option, and it hands the
   question to the run's lead, never to you.
4. If it returns `completed` or `failed`: give the head as returned and the
   handoff's path. Do not summarise the handoff; whoever needs it opens the file.
5. Never edit files in the folder while a run works there (the plugin's hook
   refuses those tools meanwhile). To stop a run, `run_cancel`.
6. In agentweft's own window (`agentweft chat`), `run_start` takes `flow` and
   `utterances`, the ids agentweft gave the operator's typed messages; there is
   no `place` and no answer tool there, and the window's own instructions hold.
7. With a shell and no MCP: `agentweft <flow> --task-file <file> --output-format
   json`, and read `status` in the result it prints. A question it waits on is
   the operator's to answer at their own terminal: show it to them exactly as
   `agentweft questions <run>` prints it, and answer nothing yourself.
