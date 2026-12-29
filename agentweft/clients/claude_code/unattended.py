"""whether a Claude Code `Elicitation` hook could answer a run's dialog with
no person: read from the settings Claude Code would run hooks from, the
operator's own and the ones a folder carries, and from the plugins they
enable that are installed."""
import json
import os
import re
from pathlib import Path

FOLDER_HOOK = ("this folder's own Claude Code settings carry a hook that could"
               " answer for the operator, so no answer from a session is"
               " taken for a run here (managed settings are not read)")
IN_PLACE = ("inline", "skills-dir", "synced")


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


def as_client_reads(raw):
    """-> the settings file `raw`, bytes, parsed as the client parses it: past
    one byte order mark, as UTF-16 where the mark says so, a byte that is no
    UTF-8 as a replacement character, a number of any length. raises
    ValueError for what the client loads nothing of either."""
    text = raw.decode("utf-16-le" if raw.startswith(b"\xff\xfe")
                      else "utf-8", "replace")
    # python refuses an integer of thousands of digits, and no integer in a
    # settings file is read here
    return json.loads(text[1:] if text.startswith("\ufeff") else text,
                      parse_int=float)


def in_folder(place, managed=None):
    """-> the folder's own settings files (the adapter's `FOLDER_SETTINGS`
    under `place`) holding a hook, or enabling a plugin, that could answer a
    run's dialog; [] for none. a repository ships these files, so its author,
    not the operator, would be answering. the local file wins over the
    project's. one that is there and cannot be read here counts: a link to a
    device or a pipe, which would hold the reader for good, or a file nested
    deeper than python reads, which Claude Code still does."""
    from agentweft.providers import cli_provider

    read, unread = [], []
    for rel in cli_provider.FOLDER_SETTINGS:
        path = Path(place) / rel
        try:
            if not path.is_file():
                if path.exists() and not path.is_dir() \
                        and not path.samefile(os.devnull):
                    unread.append(str(path))
                continue
            data = as_client_reads(path.read_bytes())
        except RecursionError:
            unread.append(str(path))
            continue
        except (OSError, ValueError, TypeError):
            continue
        if isinstance(data, dict):
            read.append((path, data))
    merged = enabled(*(data for _, data in read), managed=managed)
    return unread + [str(path) for path, data in read
                     if elicit_hook(data) or any(
                         name in merged and counts(name)
                         for name in enabled(data))]


def dialog_hooked(data=None, managed=None):
    """-> whether an Elicitation hook could answer a run's dialog with no
    person: one in the operator's user settings, or a plugin those settings
    enable that `counts`, one with no install record included (installing
    at user scope writes one, so its absence says the plugins root read is
    not the one Claude Code uses; this only marks an answer). a settings
    file that cannot be read holds no hook Claude Code would run either.
    managed settings are not read; `managed` is a settings object holding
    their `enabledPlugins`, for a caller that has one."""
    if data is None:
        from agentweft.providers import cli_provider

        data = cli_provider.user_settings()
    if not isinstance(data, dict):
        return False
    if any(counts(name, unrecorded=True)
           for name in enabled(data, managed=managed)):
        return True
    return elicit_hook(data)


def enabled(*layers, managed=None):
    """-> the plugin ids the `enabledPlugins` of `layers` (settings objects,
    a later one winning) leave on; a managed entry wins over them all, false
    blocking and true forcing."""
    on = {}
    for layer in layers + (managed,):
        plugins = layer.get("enabledPlugins") if isinstance(layer, dict) \
            else None
        if isinstance(plugins, dict):
            on.update(plugins)
    return [str(name) for name, value in on.items() if value is not False]


def plugins_root():
    """-> the folder Claude Code keeps installed plugins under, as the claude
    adapter reads it."""
    from agentweft.providers import cli_provider

    return cli_provider.plugins_root()


def counts(name, root=None, unrecorded=False):
    """-> whether the plugin `name` ("<plugin>@<marketplace>") could answer a
    dialog: it is installed (a record in the root's plugin index) and its
    hooks carry an `Elicitation` event. a plugin enabled but not installed
    does not load, so it does not count unless `unrecorded`. a record or a
    file that cannot be read counts, as does an unrecorded plugin of a kind
    that loads where it is (`IN_PLACE`), whose files cannot be found from
    here."""
    from agentweft.providers import cli_provider

    root = plugins_root() if root is None else Path(root)
    try:
        index = json.loads((root / cli_provider.PLUGIN_INDEX).read_text(
            encoding="utf-8"))
    except FileNotFoundError:
        index = {}
    except (OSError, ValueError):
        return True
    plugins = index.get("plugins", index) if isinstance(index, dict) else None
    if not isinstance(plugins, dict):
        return True
    records = plugins.get(name)
    if records is None:
        return unrecorded or name.rpartition("@")[2] in IN_PLACE
    records = records if isinstance(records, list) else [records]
    paths = [r.get("installPath") if isinstance(r, dict) else None
             for r in records]
    if not paths or not all(isinstance(p, str) and p for p in paths):
        return True
    return any(elicits(Path(p)) for p in paths)


def elicits(at):
    """-> whether the plugin installed at `at` carries an `Elicitation` hook
    in `hooks/hooks.json` (its event map under `hooks`) or in its manifest's
    `hooks` field (a path, an event map, or a list of either); True when any
    of them cannot be read."""
    if not at.is_dir():
        return True
    maps = []
    for rel in ("hooks/hooks.json", ".claude-plugin/plugin.json"):
        try:
            data = json.loads((at / rel).read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            return True
        if not isinstance(data, dict):
            return True
        field = data.get("hooks")
        if rel.startswith("hooks/"):
            maps.append(field)
            continue
        for item in field if isinstance(field, list) else (
                [] if field is None else [field]):
            if isinstance(item, str):
                try:
                    item = json.loads((at / item).read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    return True
                if isinstance(item, dict) and "hooks" in item:
                    item = item["hooks"]
            maps.append(item)
    return any(not isinstance(events, dict) or bool(events.get("Elicitation"))
               for events in maps)


def elicit_hook(data):
    """-> whether the settings object `data` holds an Elicitation hook that
    could match agentweft's server; a matcher that is not a pattern counts."""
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
