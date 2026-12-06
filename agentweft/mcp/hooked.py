"""whether a Claude Code `Elicitation` hook could answer a run's dialog with
no person: read from the settings Claude Code would run hooks from."""
import re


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
