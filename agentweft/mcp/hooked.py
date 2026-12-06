"""whether a Claude Code `Elicitation` hook could answer a run's dialog with
no person: read from the settings Claude Code would run hooks from, the
operator's own and the ones a folder carries."""
import json
import re
from pathlib import Path

# the folder's own settings files Claude Code reads hooks and plugins from
PLACE_FILES = (".claude/settings.json", ".claude/settings.local.json")
FOLDER_HOOK = ("this folder's own Claude Code settings carry a hook that could"
               " answer for the operator, so no answer from a session is"
               " taken for a run here (managed settings are not read)")


def refused(run=None, options=()):
    """-> FOLDER_HOOK and the command that answers `run` in a terminal, its
    option named when the question has one, else the ones it takes."""
    if not run:
        return (FOLDER_HOOK + ": the operator answers in a terminal with"
                " `agentweft answer <run> --option <id>`")
    ids = [str(o) for o in options]
    option = ids[0] if len(ids) == 1 else "<" + (" or ".join(ids) or "id") \
        + ">"
    text = ' --text "<the answer>"' if "answer" in ids else ""
    return (FOLDER_HOOK + ": the operator answers in a terminal with"
            " `agentweft answer " + str(run) + " --option " + option + text
            + "` (`agentweft questions " + str(run) + "` shows the question)")


def in_folder(place):
    """-> the folder's own settings files (`PLACE_FILES` under `place`)
    holding a hook or an enabled plugin that could answer a run's dialog;
    [] for none. a repository ships these files, so its author, not the
    operator, would be answering."""
    out = []
    for rel in PLACE_FILES:
        path = Path(place) / rel
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            continue
        if isinstance(data, dict) and dialog_hooked(data):
            out.append(str(path))
    return out


def dialog_hooked(data=None):
    """-> whether an Elicitation hook could answer a run's dialog with no
    person: one in the operator's user settings, or any plugin those
    settings enable, whose hooks are not read here, so each counts as one
    (agentweft's own plugin excepted: it has none). a matcher that is not a
    pattern counts as one. a file that cannot be read holds no hook Claude
    Code would run either. hooks of managed settings are not seen."""
    if data is None:
        from agentweft.providers import cli_provider

        data = cli_provider.user_settings()
    plugins = data.get("enabledPlugins") if isinstance(data, dict) else None
    for name, on in (plugins.items() if isinstance(plugins, dict) else ()):
        if on is not False and not str(name).startswith("agentweft@"):
            return True
    hooks = data.get("hooks") if isinstance(data, dict) else None
    groups = (hooks if isinstance(hooks, dict) else {}).get(
        "Elicitation") or []
    for group in groups if isinstance(groups, list) else [groups]:
        matcher = group.get("matcher") if isinstance(group, dict) else None
        if not matcher or matcher == "*":
            return True
        try:
            if re.search(matcher, "agentweft"):
                return True
        except (re.error, TypeError):
            return True
    return False
