"""the settings reference: every setting in plain words, generated from
`settings.ABOUT` and `settings.DEFAULTS`, so the page cannot say other than
the code. `agentweft settings` prints it; `python -m
agentweft.runner.settings_page --write` writes `docs/settings.md`, which a
test holds equal to it."""
import sys
from pathlib import Path

from . import settings

DOC = Path(__file__).resolve().parents[2] / "docs" / "settings.md"


def page():
    out = ["# settings",
           "",
           "every setting agentweft reads, in plain words, for the operator"
           " and for an agent guiding them. generated from"
           " `agentweft/runner/settings.py` by `python -m"
           " agentweft.runner.settings_page --write`; `agentweft settings`"
           " prints the same.",
           "",
           "a setting is `AGENTWEFT_<NAME>`. a step or a flow that sets it"
           " wins; else the shell; else the operator's own `" +
           settings.SETTINGS_FILE + "` (in their agentweft folder:"
           " `AGENTWEFT_HOME`, else the user config folder), which"
           " `agentweft init` writes with every line commented out at its"
           " default; else the default below. a project's own `.env` may set"
           " a preference, or another setting no looser than what the run"
           " would use without it, and nothing else.",
           ""]
    for key in sorted(settings.ABOUT):
        what, when = settings.ABOUT[key]
        name = settings.env_name(key)
        kind = "a preference a project may set" if name in \
            settings.PREFERENCES else ("the operator's to set; a project's"
                                       " `.env` may hold it only at the"
                                       " value in force or tighter")
        out += ["## " + name, "",
                "- default: `" + settings.shown(settings.DEFAULTS[key]) + "`",
                "- what it does: " + what,
                "- first matters: " + when,
                "- whose: " + kind, ""]
    for name in sorted(settings.OPERATORS_ONLY):
        what, when = settings.OPERATORS_ONLY[name]
        out += ["## " + name, "",
                "- default: not set",
                "- what it does: " + what,
                "- first matters: " + when,
                "- whose: the operator's alone, in the shell or their `"
                + settings.SETTINGS_FILE + "`; no step or flow sets it, and"
                " a project's `.env` may not hold it at any value", ""]
    return "\n".join(out)


def main(argv):
    if argv == ["--write"]:
        DOC.write_text(page(), encoding="utf-8", newline="\n")
        return 0
    print(page())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
