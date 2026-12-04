# workflows: the ways to run agentweft

## the lead's window

    agentweft chat            (or agentweft window)

opens the operator's own Claude Code in this folder as agentweft's lead. the
launch line, written out so it can be read before it runs (`--dry-run`
prints it and starts nothing):

    claude --agent agentweft:lead --plugin-dir <agentweft>/integrations/claude-code
      --strict-mcp-config --mcp-config <window>/mcp.json --tools ""
      --setting-sources user --settings <window>/settings.json
      --model haiku --effort low -n "agentweft <folder>"

- `--tools ""` and `--strict-mcp-config`: the window's model has no edit,
  shell, web or agent tool, and no MCP server but agentweft's.
- `--setting-sources user`: the folder's own `.claude/settings.json`, its
  hooks and MCP entries do not load, so the repository cannot add a hook
  that answers a run's question. the user source stays, because the
  operator's route to a model (a cloud provider's `env` block) lives there.
- `--settings <window>/settings.json`: the window's three hooks and its
  status line.
- `--model`: `haiku` unless `--model <id>` names another; the window's model
  only carries words, so the light one serves.

`<window>` is `runs/.windows/<id>/`, beside the runs: the launcher writes
the settings file, the MCP file and `window.json` there and nothing into the
operator's Claude Code folder. on Windows it starts `claude.exe` itself,
never a `.bat` or `.cmd` earlier on the path (cmd.exe would parse the
arguments again); `AGENTWEFT_CLAUDE` names another program.

it refuses a Claude Code older than 2.1.324 (`claude --version`): a run is
an MCP task there, and a task's question opens as a dialog the operator can
answer later. one that says no version is refused the same way.

an `Elicitation` hook in the operator's user settings that matches
agentweft's server would run in the window and could answer a run's dialog
with no person. the launcher says so when it opens, and every answer given
through a dialog in that window is recorded `by: operator:dialog-hooked`.
